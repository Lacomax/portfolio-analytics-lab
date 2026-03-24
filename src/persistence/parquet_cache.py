"""
Parquet-based Historical Data Cache.

Efficient caching of OHLCV data with incremental updates and lock-free reads.
Replaces SQLite cache which had WAL corruption issues (52GB WAL, 2026-01-23).

Advantages over SQLite:
    - ~10x smaller with snappy compression
    - Lock-free reads (columnar format)
    - Simple incremental updates (append + dedupe)
    - No WAL file bloat issues

Directory Structure:
    data/cache/
        ohlcv/
            BTC-USD_4h.parquet
            ETH-USD_4h.parquet
            AAPL_1d.parquet
            *.parquet.lock        # Per-file locks (P2-14)
        metadata/
            freshness.json        # Last update timestamps
            freshness.json.lock   # Metadata lock (P2-13)

Thread Safety (Bug Fixes 2026-02-05):
    - P2-13: Atomic write pattern - write parquet to temp file, then atomic rename
             Prevents partial writes from being read if process crashes mid-write.
             Metadata is updated after parquet rename (safe failure mode: stale metadata
             triggers refetch, no data loss).
    - P2-14: File locking via filelock - prevents V3, V4, and IB trader from
             corrupting cache files when writing to the same symbol simultaneously.
             Each symbol/interval has its own lock file (.parquet.lock).
    - Reads remain lock-free (Parquet files are immutable during read).

Usage:
    cache = ParquetCache()

    # Check if data needs refresh
    if cache.needs_update("BTC-USD", "4h"):
        df = fetcher.fetch("BTC-USD", interval="4h")
        cache.store_ohlcv("BTC-USD", "4h", df)

    # Get cached data
    df = cache.get_ohlcv("BTC-USD", "4h", start="2024-01-01")

Created: 2026-02-01
Updated: 2026-02-05 - P2-13/P2-14 race condition fixes
"""

import json
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
from filelock import BaseFileLock, FileLock, Timeout

logger = logging.getLogger(__name__)

# Lock timeout in seconds - prevent indefinite blocking
LOCK_TIMEOUT_SECONDS = 30


class ParquetCache:
    """Parquet-based OHLCV data cache with incremental updates.

    Features:
        - Columnar storage with snappy compression (~10x smaller)
        - Lock-free concurrent reads
        - Incremental updates (fetch only new bars)
        - Staleness tracking via freshness.json

    Thread Safety:
        - Reads are lock-free (Parquet files are immutable during read)
        - Writes use atomic rename for safety
        - Metadata updates use file-level locking
    """

    # Default configuration
    DEFAULT_CACHE_DIR = "data/cache"
    DEFAULT_STALENESS_INTRADAY = 300  # 5 minutes
    DEFAULT_STALENESS_DAILY = 3600  # 1 hour
    DEFAULT_RETENTION_INTRADAY = 60  # 60 days
    DEFAULT_RETENTION_DAILY = 730  # 2 years
    DEFAULT_COMPRESSION = "snappy"

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        staleness_intraday: int | None = None,
        staleness_daily: int | None = None,
        retention_intraday: int | None = None,
        retention_daily: int | None = None,
        compression: str | None = None,
    ):
        """Initialize the Parquet cache.

        Args:
            cache_dir: Root cache directory (default: data/cache)
            staleness_intraday: Max age in seconds for intraday data (default: 300)
            staleness_daily: Max age in seconds for daily data (default: 3600)
            retention_intraday: Days to retain intraday data (default: 60)
            retention_daily: Days to retain daily data (default: 730)
            compression: Parquet compression algorithm (default: snappy)
        """
        # Resolve cache directory relative to project root
        if cache_dir is None:
            project_root = Path(__file__).resolve().parent.parent.parent
            self.cache_dir = project_root / self.DEFAULT_CACHE_DIR
        else:
            self.cache_dir = Path(cache_dir)

        self.ohlcv_dir = self.cache_dir / "ohlcv"
        self.metadata_dir = self.cache_dir / "metadata"

        # Configuration
        self.staleness_intraday = staleness_intraday or self.DEFAULT_STALENESS_INTRADAY
        self.staleness_daily = staleness_daily or self.DEFAULT_STALENESS_DAILY
        self.retention_intraday = retention_intraday or self.DEFAULT_RETENTION_INTRADAY
        self.retention_daily = retention_daily or self.DEFAULT_RETENTION_DAILY
        self.compression = compression or self.DEFAULT_COMPRESSION

        # Ensure directories exist
        self._ensure_directories()

        # Load freshness metadata
        self._freshness: dict[str, dict[str, str | int]] = self._load_freshness()
        self._freshness_lock = threading.Lock()

    def _ensure_directories(self) -> None:
        """Create cache directories if they don't exist."""
        self.ohlcv_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_dir.mkdir(parents=True, exist_ok=True)

    def _get_freshness_path(self) -> Path:
        """Get path to freshness metadata file."""
        return self.metadata_dir / "freshness.json"

    def _get_freshness_lock(self) -> BaseFileLock:
        """Get file lock for freshness metadata.

        P2-3 FIX: Add FileLock to prevent race conditions when multiple
        processes (V3, V4, IB trader) update freshness.json simultaneously.
        """
        lock_path = self._get_freshness_path().with_suffix(".json.lock")
        return FileLock(str(lock_path), timeout=LOCK_TIMEOUT_SECONDS)

    def _load_freshness(self) -> dict[str, dict[str, str | int]]:
        """Load freshness metadata from disk with file locking."""
        path = self._get_freshness_path()
        if path.exists():
            try:
                with self._get_freshness_lock(), path.open() as f:
                    return json.load(f)  # type: ignore[no-any-return]
            except Timeout:
                logger.warning("Timeout acquiring freshness lock, using empty metadata")
            except (OSError, json.JSONDecodeError) as e:
                logger.warning(f"Failed to load freshness metadata: {e}")
        return {}

    def _save_freshness(self) -> None:
        """Save freshness metadata to disk with file locking and atomic write.

        P2-3 FIX: Add FileLock to prevent race conditions when multiple
        processes (V3, V4, IB trader) update freshness.json simultaneously.
        """
        path = self._get_freshness_path()
        temp_path = path.with_suffix(".tmp")

        try:
            with self._freshness_lock:
                freshness_copy = dict(self._freshness)
            with self._get_freshness_lock(), temp_path.open("w") as f:
                json.dump(freshness_copy, f, indent=2, default=str)
            # Atomic rename (works on Windows with Path.replace)
            temp_path.replace(path)
        except Timeout:
            logger.error(f"Timeout acquiring freshness lock for {path}")
        except OSError as e:
            logger.error(f"Failed to save freshness metadata: {e}")
            if temp_path.exists():
                temp_path.unlink()

    def _get_cache_key(self, symbol: str, interval: str) -> str:
        """Generate cache key for symbol/interval combination."""
        # Sanitize symbol for filename (replace special chars)
        safe_symbol = symbol.replace("-", "_").replace(".", "_").replace("^", "")
        return f"{safe_symbol}_{interval}"

    def _get_parquet_path(self, symbol: str, interval: str) -> Path:
        """Get path to Parquet file for symbol/interval."""
        key = self._get_cache_key(symbol, interval)
        return self.ohlcv_dir / f"{key}.parquet"

    def _get_lock_path(self, symbol: str, interval: str) -> Path:
        """Get path to lock file for symbol/interval.

        Lock files are used to prevent multiple processes (V3, V4, IB trader)
        from writing to the same cache file simultaneously (P2-14 fix).
        """
        key = self._get_cache_key(symbol, interval)
        return self.ohlcv_dir / f"{key}.parquet.lock"

    def _acquire_lock(self, symbol: str, interval: str) -> BaseFileLock:
        """Acquire a file lock for the given symbol/interval.

        Returns:
            FileLock instance (caller must use as context manager)

        Note:
            Uses a 30-second timeout to prevent deadlocks.
        """
        lock_path = self._get_lock_path(symbol, interval)
        return FileLock(str(lock_path), timeout=LOCK_TIMEOUT_SECONDS)

    def _is_intraday(self, interval: str) -> bool:
        """Check if interval is intraday (not daily/weekly)."""
        return interval.lower() not in ("1d", "d", "1w", "w", "1mo", "mo")

    def get_staleness_threshold(self, interval: str) -> int:
        """Get max staleness in seconds for given interval."""
        return self.staleness_intraday if self._is_intraday(interval) else self.staleness_daily

    def get_retention_days(self, interval: str) -> int:
        """Get retention period in days for given interval."""
        return self.retention_intraday if self._is_intraday(interval) else self.retention_daily

    # =========================================================================
    # PUBLIC API
    # =========================================================================

    def get_ohlcv(
        self,
        symbol: str,
        interval: str,
        start: datetime | str | None = None,
        end: datetime | str | None = None,
    ) -> pd.DataFrame | None:
        """Get OHLCV data from cache.

        Args:
            symbol: Trading symbol (e.g., "BTC-USD", "AAPL")
            interval: Time interval (e.g., "4h", "1d")
            start: Filter data from this datetime (optional)
            end: Filter data to this datetime (optional)

        Returns:
            DataFrame with OHLCV columns or None if not cached
        """
        path = self._get_parquet_path(symbol, interval)

        if not path.exists():
            logger.debug(f"Cache miss: {symbol}/{interval} (file not found)")
            return None

        try:
            df = pd.read_parquet(path)

            # Ensure datetime index
            if "date" in df.columns:
                df["date"] = pd.to_datetime(df["date"])
                # Make timezone-naive for consistency
                if df["date"].dt.tz is not None:
                    df["date"] = df["date"].dt.tz_convert(None)
                df = df.set_index("date")
            elif not isinstance(df.index, pd.DatetimeIndex):
                logger.warning(f"Cache data has unexpected format: {symbol}/{interval}")
                return None
            elif df.index.tz is not None:
                df.index = df.index.tz_convert(None)

            # Apply date filters
            if start is not None:
                start_dt = pd.to_datetime(start)
                if start_dt.tzinfo is not None:
                    start_dt = start_dt.tz_convert(None)
                df = df[df.index >= start_dt]

            if end is not None:
                end_dt = pd.to_datetime(end)
                if end_dt.tzinfo is not None:
                    end_dt = end_dt.tz_convert(None)
                df = df[df.index <= end_dt]

            logger.debug(f"Cache hit: {symbol}/{interval} ({len(df)} bars)")
            return pd.DataFrame(df)

        except Exception as e:
            logger.error(f"Failed to read cache for {symbol}/{interval}: {e}")
            return None

    def store_ohlcv(
        self,
        symbol: str,
        interval: str,
        df: pd.DataFrame,
        merge: bool = True,
    ) -> int:
        """Store OHLCV data to cache.

        Args:
            symbol: Trading symbol
            interval: Time interval
            df: DataFrame with OHLCV data (must have date column or DatetimeIndex)
            merge: If True, merge with existing data; if False, replace

        Returns:
            Number of bars stored
        """
        if df is None or df.empty:
            logger.warning(f"Empty data for {symbol}/{interval}, not storing")
            return 0

        # Normalize DataFrame format
        df = df.copy()

        # Ensure we have a date column or DatetimeIndex
        if "date" not in df.columns:
            if isinstance(df.index, pd.DatetimeIndex):
                df = df.reset_index()
                df.columns = [c.lower() for c in df.columns]
                # Rename index column to 'date' if needed
                if "index" in df.columns:
                    df = df.rename(columns={"index": "date"})
                elif str(df.columns[0]) != "date":
                    df = df.rename(columns={str(df.columns[0]): "date"})
            else:
                logger.error(f"DataFrame has no date column or DatetimeIndex: {symbol}/{interval}")
                return 0

        # Ensure lowercase column names
        df.columns = [c.lower() for c in df.columns]

        # Ensure date is datetime
        df["date"] = pd.to_datetime(df["date"])

        # Make timezone-naive for consistent storage
        if df["date"].dt.tz is not None:
            df["date"] = df["date"].dt.tz_convert(None)

        # Merge with existing data if requested
        path = self._get_parquet_path(symbol, interval)

        # P2-14 FIX: Acquire file lock to prevent multiple processes
        # (V3, V4, IB trader) from writing to the same cache file simultaneously
        lock = self._acquire_lock(symbol, interval)

        try:
            with lock:
                # Read existing data inside lock to prevent TOCTOU race
                if merge and path.exists():
                    try:
                        existing = pd.read_parquet(path)
                        if "date" in existing.columns:
                            existing["date"] = pd.to_datetime(existing["date"])
                            if existing["date"].dt.tz is not None:
                                existing["date"] = existing["date"].dt.tz_convert(None)
                        else:
                            existing = existing.reset_index()
                            existing.columns = [c.lower() for c in existing.columns]
                            if "index" in existing.columns:
                                existing = existing.rename(columns={"index": "date"})

                        # Merge and deduplicate
                        df = pd.concat([existing, df], ignore_index=True)
                        df = df.drop_duplicates(subset=["date"], keep="last")
                        df = df.sort_values("date")

                    except Exception as e:
                        logger.warning(f"Failed to merge with existing cache: {e}")

                # Apply retention policy
                retention = self.get_retention_days(interval)
                cutoff = datetime.now(tz=UTC) - timedelta(days=retention)
                # Compare with tz-naive pandas datetime64 column
                cutoff_naive = cutoff.replace(tzinfo=None)
                df = pd.DataFrame(df[df["date"] >= cutoff_naive])

                # P2-13 FIX: Atomic write pattern
                # 1. Write parquet to temp file
                # 2. Prepare metadata update
                # 3. Atomic rename parquet (makes data visible)
                # 4. Update metadata (if this fails, data exists but is treated as stale - safe)
                temp_path = path.with_suffix(".tmp")

                try:
                    # Step 1: Write parquet to temp file
                    df.to_parquet(  # pyright: ignore[reportCallIssue]
                        temp_path,
                        engine="pyarrow",
                        compression=self.compression,  # pyright: ignore[reportArgumentType]
                        index=False,
                    )

                    # Step 2: Prepare metadata
                    key = self._get_cache_key(symbol, interval)
                    last_bar = df["date"].max()
                    metadata = {
                        "last_bar_timestamp": last_bar.isoformat(),
                        "last_update": datetime.now(tz=UTC).isoformat(),
                        "bar_count": len(df),
                    }

                    # Step 3: Atomic rename parquet (makes data visible)
                    temp_path.replace(path)

                    # Step 4: Update freshness metadata
                    # Note: If this fails after parquet rename, the parquet file exists
                    # but will be treated as "stale" on next access, triggering a refetch.
                    # This is the safe failure mode (data loss is impossible, worst case is refetch).
                    with self._freshness_lock:
                        self._freshness[key] = metadata
                    self._save_freshness()

                    logger.info(f"Cached {len(df)} bars for {symbol}/{interval}")
                    return len(df)

                except Exception as e:
                    logger.error(f"Failed to write cache for {symbol}/{interval}: {e}")
                    if temp_path.exists():
                        temp_path.unlink()
                    return 0

        except Timeout:
            logger.error(
                f"Timeout acquiring lock for {symbol}/{interval} (another process may be writing)"
            )
            return 0

    def get_last_bar_timestamp(
        self,
        symbol: str,
        interval: str,
    ) -> datetime | None:
        """Get timestamp of last cached bar.

        Args:
            symbol: Trading symbol
            interval: Time interval

        Returns:
            Datetime of last bar, or None if not cached
        """
        key = self._get_cache_key(symbol, interval)
        with self._freshness_lock:
            meta = self._freshness.get(key)

        if meta and "last_bar_timestamp" in meta:
            try:
                return datetime.fromisoformat(str(meta["last_bar_timestamp"]))
            except (ValueError, TypeError):
                pass

        return None

    def needs_update(
        self,
        symbol: str,
        interval: str,
        max_staleness: int | None = None,
    ) -> bool:
        """Check if cached data is stale and needs update.

        Args:
            symbol: Trading symbol
            interval: Time interval
            max_staleness: Max age in seconds (uses default if None)

        Returns:
            True if cache is stale or missing, False if fresh
        """
        key = self._get_cache_key(symbol, interval)
        with self._freshness_lock:
            meta = self._freshness.get(key)

        # No cache exists
        if not meta:
            return True

        # Check last update time
        last_update_str = meta.get("last_update")
        if not last_update_str:
            return True

        try:
            last_update = datetime.fromisoformat(str(last_update_str))
            if last_update.tzinfo is None:
                last_update = last_update.replace(tzinfo=UTC)
        except (ValueError, TypeError):
            return True

        # Compare against staleness threshold
        threshold = max_staleness or self.get_staleness_threshold(interval)
        age = (datetime.now(tz=UTC) - last_update).total_seconds()

        return age > threshold

    def fetch_incremental(
        self,
        symbol: str,
        interval: str,
        fetcher: Callable[[str, str, datetime | None], pd.DataFrame],
        force_full: bool = False,
    ) -> pd.DataFrame | None:
        """Fetch new data incrementally and merge with cache.

        This is the main entry point for updating cached data. It:
        1. Checks if cache needs update
        2. If no cache or force_full, fetches full history
        3. Otherwise, fetches only since last bar
        4. Stores merged data back to cache

        Args:
            symbol: Trading symbol
            interval: Time interval
            fetcher: Callable(symbol, interval, start) -> DataFrame
            force_full: If True, refetch all data ignoring cache

        Returns:
            Updated DataFrame or None on failure
        """
        last_bar = None if force_full else self.get_last_bar_timestamp(symbol, interval)

        if last_bar:
            # Fetch only new data (start from last bar + 1 interval)
            logger.info(f"Incremental fetch for {symbol}/{interval} from {last_bar}")
            # Add small buffer to avoid missing the last bar due to timezone issues
            fetch_start = last_bar - timedelta(hours=1)
        else:
            # Full fetch
            logger.info(f"Full fetch for {symbol}/{interval}")
            fetch_start = None

        try:
            new_df = fetcher(symbol, interval, fetch_start)

            if new_df is None or new_df.empty:
                logger.warning(f"Fetcher returned empty data for {symbol}/{interval}")
                # Return existing cache if available
                return self.get_ohlcv(symbol, interval)

            # Store with merge
            self.store_ohlcv(symbol, interval, new_df, merge=True)

            # Return complete cached data
            return self.get_ohlcv(symbol, interval)

        except Exception as e:
            logger.error(f"Failed to fetch {symbol}/{interval}: {e}")
            # Return existing cache on error
            return self.get_ohlcv(symbol, interval)

    def get_cache_stats(self) -> dict[str, object]:
        """Get cache statistics.

        Returns:
            Dict with cache stats (total files, size, symbols, etc.)
        """
        total_files = 0
        total_size_mb = 0.0
        symbols: list[str] = []
        intervals: set[str] = set()

        if not self.ohlcv_dir.exists():
            return {
                "total_files": total_files,
                "total_size_mb": total_size_mb,
                "symbols": symbols,
                "intervals": list(intervals),
                "oldest_bar": None,
                "newest_bar": None,
            }

        for path in self.ohlcv_dir.glob("*.parquet"):
            total_files += 1
            total_size_mb += path.stat().st_size / (1024 * 1024)

            # Parse filename
            name = path.stem
            parts = name.rsplit("_", 1)
            if len(parts) == 2:
                symbol, interval = parts
                # Convert back to original format
                symbol = symbol.replace("_", "-")
                symbols.append(symbol)
                intervals.add(interval)

        # Get date range from freshness metadata
        oldest = None
        newest = None
        with self._freshness_lock:
            freshness_snapshot = list(self._freshness.values())
        for meta in freshness_snapshot:
            try:
                bar_dt = datetime.fromisoformat(str(meta.get("last_bar_timestamp", "")))
                if oldest is None or bar_dt < oldest:
                    oldest = bar_dt
                if newest is None or bar_dt > newest:
                    newest = bar_dt
            except (ValueError, TypeError):
                pass

        return {
            "total_files": total_files,
            "total_size_mb": round(total_size_mb, 2),
            "symbols": symbols,
            "intervals": list(intervals),
            "oldest_bar": oldest.isoformat() if oldest else None,
            "newest_bar": newest.isoformat() if newest else None,
        }

    def clear_symbol(self, symbol: str, interval: str | None = None) -> int:
        """Clear cached data for a symbol.

        Args:
            symbol: Trading symbol to clear
            interval: Specific interval to clear, or None for all

        Returns:
            Number of files deleted
        """
        deleted = 0
        safe_symbol = symbol.replace("-", "_").replace(".", "_").replace("^", "")

        for path in self.ohlcv_dir.glob("*.parquet"):
            name = path.stem
            if interval:
                key = f"{safe_symbol}_{interval}"
                if name == key:
                    # Acquire lock before deleting to prevent race with writers
                    lock = self._acquire_lock(symbol, interval)
                    try:
                        with lock:
                            if path.exists():  # Re-check after acquiring lock
                                path.unlink()
                                deleted += 1
                            with self._freshness_lock:
                                if key in self._freshness:
                                    del self._freshness[key]
                    except Timeout:
                        logger.warning(
                            f"Timeout acquiring lock for {symbol}/{interval} during clear"
                        )
            elif name.startswith(f"{safe_symbol}_"):
                # Extract interval from key for lock
                parts = name.rsplit("_", 1)
                file_interval = parts[1] if len(parts) == 2 else "unknown"
                lock = self._acquire_lock(symbol, file_interval)
                try:
                    with lock:
                        if path.exists():  # Re-check after acquiring lock
                            path.unlink()
                            deleted += 1
                        with self._freshness_lock:
                            key = name
                            if key in self._freshness:
                                del self._freshness[key]
                except Timeout:
                    logger.warning(f"Timeout acquiring lock for {name} during clear")

        if deleted > 0:
            self._save_freshness()

        return deleted

    def clear_all(self) -> int:
        """Clear all cached data.

        Note: This method does NOT acquire individual locks since it's intended
        for maintenance/reset operations. Callers should ensure no other processes
        are actively using the cache during clear_all().

        Returns:
            Number of files deleted
        """
        deleted = 0

        for path in self.ohlcv_dir.glob("*.parquet"):
            try:
                path.unlink()
                deleted += 1
            except OSError as e:
                logger.warning(f"Failed to delete {path}: {e}")

        # Also clean up any stale lock files
        for lock_path in self.ohlcv_dir.glob("*.parquet.lock"):
            try:
                lock_path.unlink()
            except OSError:
                pass  # Lock file may still be held

        with self._freshness_lock:
            self._freshness = {}
        self._save_freshness()

        return deleted
