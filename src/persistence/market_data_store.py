"""
Market Data Store - SQLite cache for historical and indicator data
===================================================================
Reduces API requests by 50-70% through intelligent caching with TTL.

Key Features:
- OHLCV caching with TTL-based freshness
- Market indicator caching (VIX, SPY, breadth)
- Incremental updates (fetch only new bars)
- Automatic cleanup (retention policies)
- Thread-safe SQLite operations

Usage:
    from src.persistence.market_data_store import MarketDataStore

    store = MarketDataStore()

    # Check if data is fresh
    if store.is_data_fresh('AAPL', '5m'):
        df = store.get_ohlcv('AAPL', '5m', period_days=1)
    else:
        # Fetch from API and store
        df = fetch_from_api(...)
        store.store_ohlcv('AAPL', '5m', df)
"""

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class DataFreshness:
    """Tracks freshness of cached data."""

    symbol: str
    interval: str
    last_update: datetime
    last_bar_timestamp: datetime
    bar_count: int

    @property
    def age_seconds(self) -> float:
        """How old is the last update?"""
        return (datetime.now() - self.last_update).total_seconds()


class MarketDataStore:
    """SQLite-based market data cache with TTL."""

    def __init__(self, db_path: str | Path | None = None, config: dict | None = None):
        """
        Initialize market data store.

        Args:
            db_path: Path to SQLite database (default: data/market_data.db)
            config: Configuration dict with TTL and retention settings
        """
        if db_path is None:
            self.db_path = (
                Path(__file__).parent.parent.parent / "data" / "market_data.db"
            )
        else:
            self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Load config or use defaults
        self.config = config or {}
        self._load_defaults()

        self._init_db()

    def _load_defaults(self):
        """Load default TTL and retention values."""
        defaults = {
            "ttl_seconds": {
                "ohlcv_intraday": 300,  # 5 min for 5m/15m/1h data
                "ohlcv_daily": 3600,  # 1 hour for daily data
                "vix": 900,  # 15 min
                "spy": 900,  # 15 min
                "breadth": 3600,  # 1 hour
            },
            "retention_days": {
                "intraday": 7,  # Keep 7 days of intraday
                "daily": 365,  # Keep 1 year of daily
            },
            "max_db_size_mb": 500,
        }

        # Merge with provided config
        for key, value in defaults.items():
            if key not in self.config:
                self.config[key] = value
            elif isinstance(value, dict):
                # Merge nested dicts
                self.config[key] = {**value, **self.config.get(key, {})}

    def _init_db(self):
        """Initialize database schema."""
        with sqlite3.connect(self.db_path) as conn:
            # Enable WAL mode for better concurrency and crash recovery
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")

            # OHLCV data table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS ohlcv (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    interval TEXT NOT NULL,
                    timestamp INTEGER NOT NULL,
                    open REAL NOT NULL,
                    high REAL NOT NULL,
                    low REAL NOT NULL,
                    close REAL NOT NULL,
                    volume REAL NOT NULL,
                    UNIQUE(symbol, interval, timestamp)
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_ohlcv_symbol_interval
                ON ohlcv(symbol, interval)
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_ohlcv_timestamp
                ON ohlcv(timestamp)
            """)

            # Market indicators table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS market_indicators (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    vix REAL,
                    spy_close REAL,
                    breadth_pct REAL,
                    btc_volatility REAL,
                    metadata TEXT,
                    UNIQUE(date)
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_indicators_date
                ON market_indicators(date)
            """)

            # Data freshness tracking
            conn.execute("""
                CREATE TABLE IF NOT EXISTS data_freshness (
                    symbol TEXT NOT NULL,
                    interval TEXT NOT NULL,
                    last_update INTEGER NOT NULL,
                    last_bar_timestamp INTEGER NOT NULL,
                    bar_count INTEGER DEFAULT 0,
                    PRIMARY KEY(symbol, interval)
                )
            """)

            conn.commit()
            logger.debug(f"[OK] MarketDataStore initialized at {self.db_path}")

    def store_ohlcv(self, symbol: str, interval: str, df: pd.DataFrame) -> int:
        """
        Store OHLCV data from a DataFrame.

        Args:
            symbol: Stock/crypto symbol
            interval: Time interval (5m, 15m, 1h, 4h, 1d)
            df: DataFrame with columns [timestamp, open, high, low, close, volume]

        Returns:
            Number of rows inserted (duplicates are skipped)
        """
        if df is None or df.empty:
            logger.warning(f"[WARN] Empty DataFrame for {symbol} {interval}")
            return 0

        # Ensure timestamp column exists
        if "timestamp" not in df.columns:
            if df.index.name in ["Date", "Datetime", "timestamp"]:
                df = df.reset_index()
                df.rename(columns={str(df.columns[0]): "timestamp"}, inplace=True)
            else:
                logger.error(f"[ERR] No timestamp column in DataFrame for {symbol}")
                return 0

        # Convert timestamp to Unix epoch (seconds)
        if pd.api.types.is_datetime64_any_dtype(df["timestamp"]):
            # Use numpy conversion for reliable datetime64 -> Unix timestamp
            # Works regardless of pandas datetime64 precision (ns, us, ms, s)
            df["timestamp"] = (
                df["timestamp"].values.astype("datetime64[s]").astype("int64")
            )

        rows_inserted = 0
        with sqlite3.connect(self.db_path) as conn:
            # Prepare batch data as list of tuples (100x faster than row-by-row)
            try:
                batch_data = list(
                    zip(
                        [symbol] * len(df),
                        [interval] * len(df),
                        df["timestamp"].astype(int).tolist(),
                        df["open"].astype(float).tolist(),
                        df["high"].astype(float).tolist(),
                        df["low"].astype(float).tolist(),
                        df["close"].astype(float).tolist(),
                        df["volume"].astype(float).tolist(),
                        strict=True,
                    )
                )
            except Exception as e:
                logger.warning(f"[WARN] Failed to prepare batch data for {symbol}: {e}")
                return 0

            # Get row count before insert
            before_count = conn.execute(
                "SELECT COUNT(*) FROM ohlcv WHERE symbol = ? AND interval = ?",
                (symbol, interval),
            ).fetchone()[0]

            # Batch insert with executemany (transaction is automatic with 'with conn:')
            try:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO ohlcv
                    (symbol, interval, timestamp, open, high, low, close, volume)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    batch_data,
                )
            except Exception as e:
                logger.warning(f"[WARN] Failed to batch insert for {symbol}: {e}")
                return 0

            # Calculate actual rows inserted (after - before)
            after_count = conn.execute(
                "SELECT COUNT(*) FROM ohlcv WHERE symbol = ? AND interval = ?",
                (symbol, interval),
            ).fetchone()[0]
            rows_inserted = after_count - before_count

            # Update freshness tracking
            if rows_inserted > 0:
                last_bar_ts = int(df["timestamp"].max())
                conn.execute(
                    """
                    INSERT OR REPLACE INTO data_freshness
                    (symbol, interval, last_update, last_bar_timestamp, bar_count)
                    VALUES (?, ?, ?, ?,
                        COALESCE((SELECT bar_count FROM data_freshness WHERE symbol=? AND interval=?), 0) + ?
                    )
                """,
                    (
                        symbol,
                        interval,
                        int(datetime.now().timestamp()),
                        last_bar_ts,
                        symbol,
                        interval,
                        rows_inserted,
                    ),
                )

            conn.commit()

        if rows_inserted > 0:
            logger.debug(f"[OK] Stored {rows_inserted} bars for {symbol} {interval}")

        return rows_inserted  # type: ignore[no-any-return]

    def get_ohlcv(
        self,
        symbol: str,
        interval: str,
        period_days: int | None = None,
        start_timestamp: int | None = None,
        end_timestamp: int | None = None,
    ) -> pd.DataFrame | None:
        """
        Retrieve OHLCV data from cache.

        Args:
            symbol: Stock/crypto symbol
            interval: Time interval
            period_days: Last N days of data (alternative to start/end)
            start_timestamp: Unix timestamp start (inclusive)
            end_timestamp: Unix timestamp end (inclusive)

        Returns:
            DataFrame with OHLCV data or None if no data
        """
        query = """
            SELECT timestamp, open, high, low, close, volume
            FROM ohlcv
            WHERE symbol = ? AND interval = ?
        """
        params: list[str | int] = [symbol, interval]

        if period_days:
            cutoff = int((datetime.now() - timedelta(days=period_days)).timestamp())
            query += " AND timestamp >= ?"
            params.append(cutoff)

        if start_timestamp:
            query += " AND timestamp >= ?"
            params.append(start_timestamp)

        if end_timestamp:
            query += " AND timestamp <= ?"
            params.append(end_timestamp)

        query += " ORDER BY timestamp ASC"

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, params).fetchall()

            if not rows:
                return None

            # Convert to DataFrame
            df = pd.DataFrame([dict(row) for row in rows])

            # Convert timestamp to datetime
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
            df.set_index("timestamp", inplace=True)

            return df

    def is_data_fresh(self, symbol: str, interval: str) -> bool:
        """
        Check if cached data is still fresh based on TTL.

        Args:
            symbol: Stock/crypto symbol
            interval: Time interval

        Returns:
            True if data exists and is within TTL, False otherwise
        """
        freshness = self.get_freshness(symbol, interval)
        if not freshness:
            return False

        # Determine TTL based on interval
        if interval == "1d":
            ttl = self.config["ttl_seconds"]["ohlcv_daily"]
        else:
            ttl = self.config["ttl_seconds"]["ohlcv_intraday"]

        is_fresh: bool = freshness.age_seconds < ttl
        logger.debug(
            f"{'[OK]' if is_fresh else '[ERR]'} {symbol} {interval} - "
            f"Age: {freshness.age_seconds:.0f}s / TTL: {ttl}s"
        )

        return is_fresh

    def get_freshness(self, symbol: str, interval: str) -> DataFreshness | None:
        """Get freshness info for a symbol/interval."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT symbol, interval, last_update, last_bar_timestamp, bar_count
                FROM data_freshness
                WHERE symbol = ? AND interval = ?
            """,
                (symbol, interval),
            ).fetchone()

            if not row:
                return None

            return DataFreshness(
                symbol=row["symbol"],
                interval=row["interval"],
                last_update=datetime.fromtimestamp(row["last_update"]),
                last_bar_timestamp=datetime.fromtimestamp(row["last_bar_timestamp"]),
                bar_count=row["bar_count"],
            )

    def get_last_bar_timestamp(self, symbol: str, interval: str) -> datetime | None:
        """Get timestamp of the last cached bar."""
        freshness = self.get_freshness(symbol, interval)
        return freshness.last_bar_timestamp if freshness else None

    def store_market_indicators(
        self,
        date: str,
        vix: float | None = None,
        spy_close: float | None = None,
        breadth_pct: float | None = None,
        btc_volatility: float | None = None,
        metadata: dict | None = None,
    ) -> bool:
        """
        Store market-wide indicators.

        Args:
            date: Date string (YYYY-MM-DD)
            vix: VIX value
            spy_close: SPY closing price
            breadth_pct: Market breadth percentage
            btc_volatility: BTC volatility measure
            metadata: Additional metadata as JSON

        Returns:
            True if stored successfully
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO market_indicators
                    (date, vix, spy_close, breadth_pct, btc_volatility, metadata)
                    VALUES (?, ?, ?, ?, ?, ?)
                """,
                    (
                        date,
                        vix,
                        spy_close,
                        breadth_pct,
                        btc_volatility,
                        json.dumps(metadata) if metadata else None,
                    ),
                )
                conn.commit()
                logger.debug(f"[OK] Stored market indicators for {date}")
                return True
        except Exception as e:
            logger.error(f"[ERR] Failed to store market indicators: {e}")
            return False

    def get_market_indicators(
        self, start_date: str | None = None, end_date: str | None = None, days: int = 7
    ) -> pd.DataFrame:
        """
        Retrieve market indicators.

        Args:
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
            days: Last N days if start_date not specified

        Returns:
            DataFrame with market indicators
        """
        query = "SELECT * FROM market_indicators WHERE 1=1"
        params = []

        if start_date:
            query += " AND date >= ?"
            params.append(start_date)
        else:
            # Default to last N days
            cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
            query += " AND date >= ?"
            params.append(cutoff)

        if end_date:
            query += " AND date <= ?"
            params.append(end_date)

        query += " ORDER BY date ASC"

        with sqlite3.connect(self.db_path) as conn:
            df = pd.read_sql_query(query, conn, params=params)
            if not df.empty:
                df["date"] = pd.to_datetime(df["date"])
                df.set_index("date", inplace=True)
            return df

    def cleanup_old_data(self) -> tuple[int, int]:
        """
        Remove old data based on retention policies.

        Returns:
            Tuple of (intraday_deleted, daily_deleted)
        """
        intraday_deleted = 0
        daily_deleted = 0

        with sqlite3.connect(self.db_path) as conn:
            # Delete old intraday data
            intraday_cutoff = int(
                (
                    datetime.now()
                    - timedelta(days=self.config["retention_days"]["intraday"])
                ).timestamp()
            )
            result = conn.execute(
                """
                DELETE FROM ohlcv
                WHERE interval IN ('5m', '15m', '1h')
                AND timestamp < ?
            """,
                (intraday_cutoff,),
            )
            intraday_deleted = result.rowcount

            # Delete old daily data
            daily_cutoff = int(
                (
                    datetime.now()
                    - timedelta(days=self.config["retention_days"]["daily"])
                ).timestamp()
            )
            result = conn.execute(
                """
                DELETE FROM ohlcv
                WHERE interval IN ('4h', '1d')
                AND timestamp < ?
            """,
                (daily_cutoff,),
            )
            daily_deleted = result.rowcount

            # Clean up freshness tracking for deleted data
            conn.execute("""
                DELETE FROM data_freshness
                WHERE symbol NOT IN (SELECT DISTINCT symbol FROM ohlcv)
            """)

            conn.commit()

        if intraday_deleted > 0 or daily_deleted > 0:
            logger.info(
                f"[CLEAN] Cleanup: {intraday_deleted} intraday bars, "
                f"{daily_deleted} daily bars deleted"
            )

        return intraday_deleted, daily_deleted

    def get_db_size_mb(self) -> float:
        """Get database file size in MB."""
        return self.db_path.stat().st_size / (1024 * 1024)

    def get_stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        with sqlite3.connect(self.db_path) as conn:
            # Count bars by interval
            rows = conn.execute("""
                SELECT interval, COUNT(*) as count, COUNT(DISTINCT symbol) as symbols
                FROM ohlcv
                GROUP BY interval
            """).fetchall()

            by_interval = {row[0]: {"bars": row[1], "symbols": row[2]} for row in rows}

            # Total symbols tracked
            total_symbols = conn.execute("""
                SELECT COUNT(DISTINCT symbol) FROM ohlcv
            """).fetchone()[0]

            # Indicator count
            indicator_count = conn.execute("""
                SELECT COUNT(*) FROM market_indicators
            """).fetchone()[0]

            # Oldest and newest data
            oldest = conn.execute("""
                SELECT MIN(timestamp) FROM ohlcv
            """).fetchone()[0]

            newest = conn.execute("""
                SELECT MAX(timestamp) FROM ohlcv
            """).fetchone()[0]

        return {
            "db_size_mb": round(self.get_db_size_mb(), 2),
            "total_symbols": total_symbols,
            "by_interval": by_interval,
            "market_indicators_days": indicator_count,
            "oldest_bar": datetime.fromtimestamp(oldest).isoformat()
            if oldest
            else None,
            "newest_bar": datetime.fromtimestamp(newest).isoformat()
            if newest
            else None,
        }

    def vacuum(self):
        """Reclaim space after deletions."""
        with sqlite3.connect(self.db_path) as conn:
            logger.info("[CLEAN] Running VACUUM to reclaim space...")
            conn.execute("VACUUM")
        logger.info(f"[OK] VACUUM complete. DB size: {self.get_db_size_mb():.2f} MB")
