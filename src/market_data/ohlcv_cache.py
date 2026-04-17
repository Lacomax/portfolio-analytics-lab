"""Disk-based OHLCV cache with TTL per timeframe.

Stores DataFrames as parquet files in data/ohlcv_cache/.
TTL ensures freshness: 5m=300s, 1h=3600s, 4h=14400s, 1d=86400s.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

TTL_MAP: dict[str, int] = {
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}

MAX_CACHE_MB = 500

# Throttle: run cleanup_lru() once every N successful puts.
# With ~200 symbols x 3 timeframes, one scan cycle produces ~600 puts, so
# cleanup runs ~6 times/cycle at worst. Cheap enough (full-dir scan on ~10k
# files takes <100 ms) to keep cache bounded without user intervention.
CLEANUP_EVERY_N_PUTS = 100


class OHLCVCache:
    """Parquet-based OHLCV disk cache with TTL."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        if cache_dir is None:
            cache_dir = Path(__file__).parent.parent.parent / "data" / "ohlcv_cache"
        self._dir = cache_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        self._puts_since_cleanup = 0

    def _cache_path(self, symbol: str, timeframe: str) -> Path:
        """Build the parquet file path for a symbol/timeframe pair."""
        safe_sym = (
            symbol.replace("/", "_")
            .replace("\\", "_")
            .replace("=", "_")
            .replace("^", "_")
            .replace("..", "_")
        )
        result = self._dir / f"{safe_sym}_{timeframe}.parquet"
        if not result.resolve().is_relative_to(self._dir.resolve()):
            raise ValueError(f"Path traversal detected for symbol: {symbol}")
        return result

    def get(self, symbol: str, timeframe: str) -> pd.DataFrame | None:
        """Return cached DataFrame if fresh, else None."""
        path = self._cache_path(symbol, timeframe)
        if not path.exists():
            return None
        ttl = TTL_MAP.get(timeframe, 3600)
        age = time.time() - path.stat().st_mtime
        if age > ttl:
            return None
        try:
            df = pd.read_parquet(path)
            if df.empty or "close" not in df.columns:
                logger.warning("Cache %s/%s: missing close column, invalidating", symbol, timeframe)
                path.unlink(missing_ok=True)
                return None
            if df["close"].isna().all() or (df["close"] <= 0).all():  # pyright: ignore[reportGeneralTypeIssues]
                logger.warning(
                    "Cache %s/%s: all NaN/zero close prices, invalidating", symbol, timeframe
                )
                path.unlink(missing_ok=True)
                return None
            return df
        except Exception:
            logger.debug("Cache read error for %s/%s", symbol, timeframe, exc_info=True)
            return None

    def put(self, symbol: str, timeframe: str, df: pd.DataFrame | None) -> None:
        """Write DataFrame to parquet cache. Ignores None or empty DataFrames.

        SEC-2 (2026-04-17): triggers throttled ``cleanup_lru()`` every
        ``CLEANUP_EVERY_N_PUTS`` successful writes so the cache stays bounded
        without a background task.
        """
        if df is None or df.empty:
            return
        path = self._cache_path(symbol, timeframe)
        try:
            df.to_parquet(path)
        except Exception:
            logger.debug("Cache write error for %s/%s", symbol, timeframe, exc_info=True)
            return

        self._puts_since_cleanup += 1
        if self._puts_since_cleanup >= CLEANUP_EVERY_N_PUTS:
            self._puts_since_cleanup = 0
            try:
                self.cleanup_lru()
            except Exception:
                logger.debug("cleanup_lru error", exc_info=True)

    def get_or_fetch(
        self,
        symbol: str,
        timeframe: str,
        fetcher: Callable[[], pd.DataFrame | None],
    ) -> pd.DataFrame | None:
        """Return cached data or call fetcher, caching the result."""
        cached = self.get(symbol, timeframe)
        if cached is not None:
            return cached
        fresh = fetcher()
        if fresh is not None and not fresh.empty:
            self.put(symbol, timeframe, fresh)
        return fresh

    def invalidate(self, symbol: str | None = None) -> None:
        """Remove cached files for a symbol, or all if symbol is None."""
        if symbol:
            for tf in TTL_MAP:
                path = self._cache_path(symbol, tf)
                if path.exists():
                    path.unlink(missing_ok=True)
        else:
            for f in self._dir.glob("*.parquet"):
                f.unlink(missing_ok=True)

    def cleanup_lru(self) -> None:
        """Remove oldest parquet files until total size is under MAX_CACHE_MB."""
        files = sorted(self._dir.glob("*.parquet"), key=lambda f: f.stat().st_mtime)
        total_mb = sum(f.stat().st_size for f in files) / (1024 * 1024)
        while total_mb > MAX_CACHE_MB and files:
            oldest = files.pop(0)
            total_mb -= oldest.stat().st_size / (1024 * 1024)
            oldest.unlink(missing_ok=True)
