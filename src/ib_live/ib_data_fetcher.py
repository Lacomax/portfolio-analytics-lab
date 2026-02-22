"""3-tier OHLCV data fetcher: IB Realtime -> IB Delayed -> Yahoo.

Usage:
    fetcher = IBDataFetcher(connector=ib_connector, yahoo_fetcher=yahoo, log=logger)
    ohlcv = fetcher.fetch_batch(["AAPL", "9984.T"], "1h", "60d")
"""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

import pandas as pd

from src.ib_live.contract_mapper import make_historical_contract, what_to_show

logger = logging.getLogger(__name__)


@dataclass
class TierStats:
    """Per-symbol data tier tracking."""

    symbol: str
    tier: str = "UNKNOWN"
    latency_ms: float = 0.0
    error: str = ""
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class CacheEntry:
    """Cached OHLCV DataFrame with expiry."""

    df: pd.DataFrame
    timestamp: float
    tier: str = "UNKNOWN"


class IBDataFetcher:
    """3-tier OHLCV fetcher: IB Realtime -> IB Delayed -> Yahoo."""

    _DURATION_MAP: ClassVar[dict[str, str]] = {
        "1d": "1 D",
        "5d": "5 D",
        "30d": "30 D",
        "60d": "60 D",
        "90d": "90 D",
        "180d": "180 D",
    }
    _BAR_MAP: ClassVar[dict[str, str]] = {
        "5m": "5 mins",
        "15m": "15 mins",
        "1h": "1 hour",
        "4h": "4 hours",
        "1d": "1 day",
    }

    def __init__(
        self,
        yahoo_fetcher: Any,
        connector: Any | None = None,
        log: logging.Logger | None = None,
        cache_ttl: int = 300,
        pacing_limit: int = 55,
        ib_timeout: int = 15,
        prefer_ib: bool = True,
    ):
        # Store connector reference — read .ib lazily so it picks up
        # the connection established AFTER this object is created.
        self._connector = connector
        self._yahoo = yahoo_fetcher
        self._log = log or logger
        self._cache: dict[tuple[str, str], CacheEntry] = {}
        self._cache_ttl = cache_ttl
        self._pacing_limit = pacing_limit
        self._ib_timeout = ib_timeout
        self._prefer_ib = prefer_ib
        self._pacing_window: deque[float] = deque()
        self._tier_stats: dict[str, TierStats] = {}
        self._cycle_count = 0
        # ib_async is NOT thread-safe: reqHistoricalData must run on the
        # same thread as the IB event loop.  The scanner checks this flag
        # to avoid dispatching fetch_batch into a ThreadPoolExecutor.
        self.thread_safe = False

    @property
    def _ib(self) -> Any | None:
        """Lazy IB connection: reads from connector each call.

        This ensures we pick up the live connection established by
        connect_with_retry() AFTER IBDataFetcher was constructed.
        """
        if self._connector is not None:
            return getattr(self._connector, "ib", None)
        return None

    def fetch(
        self,
        symbol: str,
        period: str = "60d",
        interval: str = "1h",
    ) -> pd.DataFrame | None:
        """Fetch OHLCV for a single symbol (delegates to fetch_batch)."""
        result = self.fetch_batch([symbol], interval=interval, period=period)
        return result.get(symbol)

    def fetch_batch(
        self,
        symbols: list[str],
        interval: str = "5m",
        period: str = "1d",
    ) -> dict[str, pd.DataFrame | None]:
        """Fetch OHLCV for multiple symbols with 3-tier fallback."""
        self._cycle_count += 1
        results: dict[str, pd.DataFrame | None] = {}
        ib_needed: list[str] = []
        yahoo_needed: list[str] = []
        now = time.time()

        # Phase 1: Check cache
        for sym in symbols:
            entry = self._cache.get((sym, interval))
            if entry and (now - entry.timestamp) < self._cache_ttl:
                results[sym] = entry.df
                self._record_tier(sym, f"CACHE({entry.tier})", 0)
            elif self._prefer_ib and self._ib:
                ib_needed.append(sym)
            else:
                yahoo_needed.append(sym)

        # Phase 2: Fetch from IB (with pacing)
        for sym in ib_needed:
            if not self._check_pacing():
                self._log.debug("Pacing limit, Yahoo fallback for %s", sym)
                yahoo_needed.append(sym)
                continue

            df = self._fetch_ib_historical(sym, interval, period)

            if df is not None and len(df) >= 10:
                results[sym] = df
                tier = self._tier_stats.get(sym, TierStats(sym)).tier
                self._cache[(sym, interval)] = CacheEntry(
                    df=df,
                    timestamp=time.time(),
                    tier=tier,
                )
            else:
                yahoo_needed.append(sym)

        # Phase 3: Yahoo fallback
        if yahoo_needed:
            try:
                yahoo_results = self._yahoo.fetch_batch(
                    yahoo_needed,
                    interval=interval,
                    period=period,
                )
                for sym, df in yahoo_results.items():
                    if df is not None and len(df) >= 10:
                        results[sym] = df
                        self._cache[(sym, interval)] = CacheEntry(
                            df=df,
                            timestamp=time.time(),
                            tier="YAHOO",
                        )
                        if sym not in self._tier_stats:
                            self._record_tier(sym, "YAHOO", 0)
            except Exception as e:
                self._log.error("Yahoo batch fetch failed: %s", e)

        self._log_cycle_summary(len(symbols), len(results))
        return results

    def _fetch_ib_historical(
        self,
        symbol: str,
        interval: str,
        period: str,
    ) -> pd.DataFrame | None:
        """Fetch historical bars from IB for one symbol."""
        if not self._ib:
            return None

        contract = make_historical_contract(symbol)
        if contract is None:
            self._record_tier(symbol, "YAHOO", 0, "no contract mapping")
            return None

        duration = self._DURATION_MAP.get(period, "60 D")
        bar_size = self._BAR_MAP.get(interval, "1 hour")
        wts = what_to_show(symbol)

        try:
            self._pacing_window.append(time.time())
            bars = self._ib.reqHistoricalData(
                contract,
                endDateTime="",
                durationStr=duration,
                barSizeSetting=bar_size,
                whatToShow=wts,
                useRTH=False,
                timeout=self._ib_timeout,
            )

            if not bars:
                self._record_tier(symbol, "YAHOO", 0, "empty IB response")
                return None

            # Detect realtime vs delayed
            tier = "IB_REALTIME"
            try:
                mdt = getattr(self._ib, "_marketDataType", None)
                if mdt in (3, 4):
                    tier = "IB_DELAYED"
            except Exception:
                logger.debug("Market data type detection failed", exc_info=True)

            self._record_tier(symbol, tier, 0)
            return self._bars_to_df(bars)

        except Exception as e:
            self._record_tier(symbol, "YAHOO", 0, str(e)[:50])
            self._log.debug("IB historical failed for %s: %s", symbol, e)
            return None

    def _bars_to_df(self, bars: list[Any]) -> pd.DataFrame:
        """Convert IB BarData list to pandas DataFrame matching Yahoo format."""
        data = [
            {
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": int(bar.volume) if bar.volume > 0 else 0,
            }
            for bar in bars
        ]
        df = pd.DataFrame(data)
        timestamps = [bar.date for bar in bars]
        df.index = pd.DatetimeIndex(timestamps)
        df.index.name = "Date"
        return df

    def _check_pacing(self) -> bool:
        """Check if we can make another IB request without pacing violation."""
        now = time.time()
        while self._pacing_window and self._pacing_window[0] < now - 600:
            self._pacing_window.popleft()
        return len(self._pacing_window) < self._pacing_limit

    def _record_tier(
        self,
        symbol: str,
        tier: str,
        latency_ms: float,
        error: str = "",
    ) -> None:
        self._tier_stats[symbol] = TierStats(
            symbol=symbol,
            tier=tier,
            latency_ms=latency_ms,
            error=error,
        )

    def _log_cycle_summary(self, requested: int, fetched: int) -> None:
        tiers: dict[str, int] = {}
        for s in self._tier_stats.values():
            key = "CACHE" if s.tier.startswith("CACHE") else s.tier
            tiers[key] = tiers.get(key, 0) + 1
        errors = sum(1 for s in self._tier_stats.values() if s.error)
        pacing = len(self._pacing_window)

        parts = [f"{k}={v}" for k, v in sorted(tiers.items())]
        self._log.info(
            "[IB Data] Cycle #%d: %s | Pacing=%d/%d | %d/%d%s",
            self._cycle_count,
            " ".join(parts),
            pacing,
            self._pacing_limit,
            fetched,
            requested,
            f" | Errors={errors}" if errors else "",
        )

    def get_tier_report(self) -> dict[str, str]:
        """Return {symbol: tier} for diagnostics."""
        return {s: t.tier for s, t in self._tier_stats.items()}
