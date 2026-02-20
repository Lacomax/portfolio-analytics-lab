#!/usr/bin/env python3
"""
Hybrid Market Data Fetcher
==========================
Fetches market data from multiple sources with automatic fallback:
- IBKR: Real-time data (requires TWS/Gateway)
- Yahoo: Free delayed data (15-min delay for stocks)

For scalping, use IBKR. For swing trading, Yahoo is fine.

Usage:
    from src.market_data.hybrid_fetcher import HybridFetcher

    # Auto-select best source (uses config.yaml settings)
    fetcher = HybridFetcher()

    # Force IBKR
    fetcher = HybridFetcher(source='ibkr')

    # Get data
    df = fetcher.fetch('AAPL', interval='5m', period='1d')
"""

import logging
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from enum import Enum
from functools import wraps
from threading import Lock
from typing import Any, TypeVar

import pandas as pd

from src.core.symbol_registry import is_cfd_index, is_forex, is_futures
from src.market_data.ohlcv_cache import OHLCVCache
from src.utils.retry import RetryConfig, retry_with_backoff

# HIGH-2 FIX (2026-01-20): Timeout for yfinance calls to prevent infinite hangs
YAHOO_FETCH_TIMEOUT = 30  # seconds

# Pre-compiled regex pattern for parsing period strings (e.g., "5d", "1mo")
_RE_PERIOD_FORMAT = re.compile(r"(\d+)([a-z]+)")

logger = logging.getLogger(__name__)

# Suppress yfinance's noisy "possibly delisted" ERROR messages.
# These are transient (rate limits, off-hours) and our code handles missing data gracefully.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)


class DataSource(Enum):
    YAHOO = "yahoo"  # Free, 15-min delay
    IBKR = "ibkr"  # Paid, real-time
    AUTO = "auto"  # Auto-select best available


@dataclass
class DataSourceInfo:
    """Information about a data source"""

    name: str
    delay: str
    cost: str
    intervals: list[str]
    realtime: bool
    available: bool


class RateLimiter:
    """Rate limiter with exponential backoff."""

    def __init__(self, max_per_minute: int = 30, backoff_base: float = 1.0) -> None:
        self.max_per_minute = max_per_minute
        self.min_interval = 60.0 / max_per_minute
        self.backoff_base = backoff_base
        self.last_call = 0.0
        self.consecutive_errors = 0

    def wait_if_needed(self) -> None:
        """Wait if necessary to respect rate limit."""
        now = time.time()
        elapsed = now - self.last_call
        if elapsed < self.min_interval:
            wait_time = self.min_interval - elapsed
            time.sleep(wait_time)
        self.last_call = time.time()

    def backoff_wait(self) -> None:
        """Wait with exponential backoff after error."""
        self.consecutive_errors += 1
        wait_time = self.backoff_base * (
            2 ** min(self.consecutive_errors, 5)
        )  # Max 32 seconds
        logger.warning(
            f"Rate limit backoff: waiting {wait_time:.1f}s (attempt {self.consecutive_errors})"
        )
        time.sleep(wait_time)

    def reset_errors(self) -> None:
        """Reset error counter after successful call."""
        self.consecutive_errors = 0


T = TypeVar("T")


def rate_limited(
    limiter: RateLimiter,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Decorator to apply rate limiting to a function."""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            limiter.wait_if_needed()
            try:
                result = func(*args, **kwargs)
                limiter.reset_errors()
                return result
            except Exception as e:
                logger.debug(f"Rate limited function error: {type(e).__name__}: {e}")
                limiter.backoff_wait()
                raise

        return wrapper

    return decorator


class HybridFetcher:
    """
    Hybrid market data fetcher supporting multiple sources.

    Uses configuration from config.yaml for IBKR settings and rate limits.
    Automatically falls back to Yahoo if IBKR is unavailable.

    Sources:
        YAHOO: Free, 15-minute delay for stocks, real-time for crypto
        IBKR: Requires subscription, real-time data
    """

    def __init__(
        self,
        source: str | None = None,
        use_config: bool = True,
    ) -> None:
        """
        Initialize the hybrid fetcher.

        Args:
            source: Override source ('ibkr', 'yahoo', 'auto'). If None, uses config.
            use_config: If True, loads settings from config.yaml
        """
        # Load config
        self.ibkr_config: dict[str, Any] = {}
        self.fallback_enabled: bool = True
        self.fallback_log: bool = True
        # FIX (2026-01-23): Yahoo has hard limit of ~360 requests/hour (~6/minute)
        # Reduce from 30 to 5 to stay safely under limit
        self.yahoo_limiter = RateLimiter(max_per_minute=5, backoff_base=2.0)

        # Parquet-based OHLCV disk cache with TTL per timeframe
        self._ohlcv_cache = OHLCVCache()

        if use_config:
            try:
                from src.config import get_config

                cfg = get_config()
                ds_cfg = cfg.data_source

                self.ibkr_config = {
                    "host": ds_cfg.ibkr.host,
                    "port": ds_cfg.ibkr.port,
                    "client_id": ds_cfg.ibkr.client_id,
                    "timeout": ds_cfg.ibkr.timeout,
                    "auto_reconnect": ds_cfg.ibkr.auto_reconnect,
                    "max_reconnect_attempts": ds_cfg.ibkr.max_reconnect_attempts,
                    "readonly": ds_cfg.ibkr.readonly,
                }
                self.fallback_enabled = ds_cfg.fallback_enabled
                self.fallback_log = ds_cfg.fallback_log
                # FIX (2026-01-23): Override config with Yahoo's hard limit (~360 requests/hour)
                # Force to 5/minute even if config says higher
                max_rpm = min(ds_cfg.rate_limit.yahoo_max_per_minute, 5)
                self.yahoo_limiter = RateLimiter(
                    max_per_minute=max_rpm,
                    backoff_base=max(ds_cfg.rate_limit.backoff_base_seconds, 2.0),
                )

                # Use source from config if not overridden
                if source is None:
                    source = ds_cfg.primary

            except Exception as e:
                logger.warning(f"Could not load config, using defaults: {e}")
                source = source or "auto"

        self.source = DataSource(source or "auto")

        # Check available sources
        self._check_sources()

        # Track IBKR connection state
        self._ibkr_connector: Any = None  # IBKRConnector or None
        self._ibkr_connected: bool = False
        self._ibkr_last_check: float = 0.0
        self._ibkr_check_interval: int = 60  # Retry IBKR every 60 seconds if failed

    def _check_sources(self) -> None:
        """Check which data sources are available."""
        self.sources_available: dict[str, bool] = {}

        # Check Yahoo
        try:
            import yfinance  # noqa: F401 - Availability check

            self.sources_available["yahoo"] = True
        except ImportError:
            self.sources_available["yahoo"] = False
            logger.warning("yfinance not installed - Yahoo data unavailable")

        # Check IBKR
        try:
            from src.ibkr.connector import (  # noqa: F401
                IB_ASYNC_AVAILABLE,
                IBKRConnector,
            )

            self.sources_available["ibkr"] = IB_ASYNC_AVAILABLE
            if not IB_ASYNC_AVAILABLE:
                logger.info("ib-async not installed - IBKR data unavailable")
        except ImportError:
            self.sources_available["ibkr"] = False
            logger.info("IBKR connector not available")

        logger.info(
            f"Data sources: IBKR={self.sources_available.get('ibkr')}, Yahoo={self.sources_available.get('yahoo')}"
        )

    def get_source_info(self) -> dict[str, DataSourceInfo]:
        """Get information about available data sources."""
        return {
            "yahoo": DataSourceInfo(
                name="Yahoo Finance",
                delay="15 minutes (stocks), real-time (crypto)",
                cost="FREE",
                intervals=["1m", "2m", "5m", "15m", "30m", "1h", "1d"],
                realtime=False,
                available=self.sources_available.get("yahoo", False),
            ),
            "ibkr": DataSourceInfo(
                name="Interactive Brokers",
                delay="Real-time (streaming)",
                cost="$3-10/month for US stocks",
                intervals=[
                    "1 sec",
                    "5 secs",
                    "1 min",
                    "5 mins",
                    "15 mins",
                    "1 hour",
                    "1 day",
                ],
                realtime=True,
                available=self.sources_available.get("ibkr", False),
            ),
        }

    def is_ibkr_available(self) -> bool:
        """Check if IBKR is available and connected."""
        if not self.sources_available.get("ibkr"):
            return False

        # Check if we have a connected connector
        if self._ibkr_connector and self._ibkr_connected:
            return True

        # Rate-limit IBKR connection checks
        now = time.time()
        if now - self._ibkr_last_check < self._ibkr_check_interval:
            return False

        self._ibkr_last_check = now

        # Try to connect
        try:
            from src.ibkr.connector import IBKRConnector

            self._ibkr_connector = IBKRConnector(
                host=str(self.ibkr_config.get("host", "127.0.0.1")),
                port=int(self.ibkr_config.get("port", 7497)),
                client_id=int(self.ibkr_config.get("client_id", 1)),
                timeout=int(self.ibkr_config.get("timeout", 10)),
                auto_reconnect=False,  # We manage reconnects
            )

            if self._ibkr_connector.connect():
                self._ibkr_connected = True
                logger.info("IBKR connected successfully")
                return True
            else:
                self._ibkr_connected = False
                return False

        except Exception as e:
            logger.warning(f"IBKR connection check failed: {e}")
            self._ibkr_connected = False
            return False

    def fetch(
        self,
        symbol: str,
        interval: str = "5m",
        period: str = "1d",
        source: str | None = None,
    ) -> pd.DataFrame | None:
        """
        Fetch market data with automatic fallback and caching.

        Args:
            symbol: Stock/crypto symbol (e.g., 'AAPL', 'BTC-USD')
            interval: Bar interval (1m, 5m, 15m, 1h, 1d)
            period: Lookback period (1d, 5d, 1mo, etc.)
            source: Override source ('yahoo', 'ibkr')

        Returns:
            DataFrame with OHLCV data (columns: open, high, low, close, volume)
        """
        # Try parquet disk cache first (fast, TTL-based)
        cached = self._ohlcv_cache.get(symbol, interval)
        if cached is not None:
            logger.debug("OHLCV cache hit: %s %s", symbol, interval)
            return cached

        # Determine source
        use_source = source or self.source.value

        if use_source == "auto":
            # Priority: IBKR > Yahoo
            use_source = "ibkr" if self.is_ibkr_available() else "yahoo"

        # Fetch from selected source
        df = None
        if use_source == "ibkr":
            df = self._fetch_ibkr(symbol, interval, period)
            if df is None and self.fallback_enabled:
                if self.fallback_log:
                    logger.info(f"IBKR failed for {symbol}, falling back to Yahoo")
                df = self._fetch_yahoo(symbol, interval, period)
        else:
            df = self._fetch_yahoo(symbol, interval, period)

        # Write to parquet disk cache for next fetch
        if df is not None and not df.empty:
            self._ohlcv_cache.put(symbol, interval, df)

        return df

    # _is_crypto removed: use is_crypto() from src.utils.symbol_utils directly

    def _period_to_days(self, period: str) -> int:
        """
        Convert period string to days.

        Args:
            period: Period string (e.g., '1d', '5d', '1mo', '3mo', '1y')

        Returns:
            Number of days
        """
        period = period.lower().strip()

        # Parse the number and unit using module-level compiled regex
        match = _RE_PERIOD_FORMAT.match(period)
        if not match:
            logger.warning(f"Invalid period format: {period}, defaulting to 1 day")
            return 1

        num = int(match.group(1))
        unit = match.group(2)

        # Convert to days
        if unit in ["d", "day", "days"]:
            return num
        elif unit in ["w", "wk", "week", "weeks"]:
            return num * 7
        elif unit in ["mo", "month", "months"]:
            return num * 30  # Approximate
        elif unit in ["y", "yr", "year", "years"]:
            return num * 365
        else:
            logger.warning(f"Unknown period unit: {unit}, defaulting to {num} days")
            return num

    def fetch_batch(
        self,
        symbols: list[str],
        interval: str = "5m",
        period: str = "1d",
    ) -> dict[str, pd.DataFrame | None]:
        """
        Fetch market data for multiple symbols in a single batch call.

        This is 10-20x faster than individual fetches for large symbol lists.

        Args:
            symbols: List of symbols to fetch
            interval: Bar interval (1m, 5m, 15m, 1h, 1d)
            period: Lookback period (1d, 5d, 1mo, etc.)

        Returns:
            Dict mapping symbol → DataFrame (or None if failed)
        """
        if not symbols:
            return {}

        # Check parquet cache first — only fetch uncached symbols
        results: dict[str, pd.DataFrame | None] = {}
        uncached_symbols: list[str] = []
        for sym in symbols:
            cached = self._ohlcv_cache.get(sym, interval)
            if cached is not None:
                results[sym] = cached
            else:
                uncached_symbols.append(sym)

        if not uncached_symbols:
            logger.info(
                f"Batch cache hit: all {len(symbols)} symbols served from OHLCV cache"
            )
            return results

        logger.info(
            f"Batch fetching {len(uncached_symbols)} symbols "
            f"({len(symbols) - len(uncached_symbols)} cached) ({interval})"
        )

        try:
            import yfinance as yf

            # Filter out IB-only symbols that Yahoo doesn't support.
            # Futures/forex/CFDs in the batch cause HTTP 404 errors AND
            # contaminate the entire yf.download() batch, making valid
            # symbols (AAPL, etc.) fail too with NoneType subscripting.
            yahoo_compatible = [
                s
                for s in uncached_symbols
                if not (is_futures(s) or is_forex(s) or is_cfd_index(s))
            ]
            ib_only = [
                s
                for s in uncached_symbols
                if is_futures(s) or is_forex(s) or is_cfd_index(s)
            ]

            # ── CONCURRENT FETCH: IB-only + Yahoo batch in parallel ──
            # IB-only: individual _fetch_yahoo() calls (4 parallel workers)
            # Yahoo batch: yf.download() for stocks (1 worker)
            # Running concurrently: total = max(IB, Yahoo) ≈ 90s instead of sum
            yahoo_symbols = [self._to_yahoo_ticker(s) for s in yahoo_compatible]
            batch_timeout = min(60 + (len(yahoo_compatible) * 2), 150)
            df_batch = None

            with ThreadPoolExecutor(max_workers=5) as pool:
                # Submit Yahoo batch download (if any yahoo-compatible symbols)
                yahoo_future = None
                if yahoo_compatible:
                    self.yahoo_limiter.wait_if_needed()

                    def fetch_batch_with_timeout():
                        return yf.download(
                            tickers=yahoo_symbols,
                            period=period,
                            interval=interval,
                            group_by="ticker",
                            threads=False,
                            progress=False,
                        )

                    yahoo_future = pool.submit(fetch_batch_with_timeout)

                # Submit IB-only individual fetches (parallel)
                ib_futures = {}
                if ib_only:
                    logger.debug(
                        "Fetching %d IB-only symbols individually (parallel)",
                        len(ib_only),
                    )
                    for s in ib_only:
                        ib_futures[s] = pool.submit(
                            self._fetch_yahoo, s, interval, period
                        )

                # Collect IB-only results (these finish fast, ~2s each)
                for s, fut in ib_futures.items():
                    try:
                        results[s] = fut.result(timeout=30)
                    except Exception:
                        results[s] = None

                # Collect Yahoo batch result
                if yahoo_future:
                    try:
                        logger.debug(
                            "Batch fetch timeout: %ds for %d symbols",
                            batch_timeout,
                            len(yahoo_compatible),
                        )
                        df_batch = yahoo_future.result(timeout=batch_timeout)
                    except FuturesTimeoutError:
                        logger.warning(
                            "Batch fetch TIMEOUT (%ds) for %d symbols"
                            " - returning partial data",
                            batch_timeout,
                            len(yahoo_compatible),
                        )
                        self.yahoo_limiter.backoff_wait()
                        for sym in yahoo_compatible:
                            results.setdefault(sym, None)
                    except Exception as e:
                        logger.warning(
                            "Batch fetch ERROR: %s for %d symbols: %s",
                            type(e).__name__,
                            len(yahoo_compatible),
                            str(e)[:100],
                        )
                        self.yahoo_limiter.backoff_wait()
                        for sym in yahoo_compatible:
                            results.setdefault(sym, None)

            if df_batch is None:
                if yahoo_compatible:
                    logger.warning(
                        "Batch fetch returned None for %d Yahoo symbols",
                        len(yahoo_compatible),
                    )
                for sym in yahoo_compatible:
                    results.setdefault(sym, None)
                return results

            if df_batch.empty:
                logger.warning(
                    "Batch fetch returned EMPTY DataFrame for %d Yahoo symbols",
                    len(yahoo_compatible),
                )
                for sym in yahoo_compatible:
                    results.setdefault(sym, None)
                return results

            # Parse results per symbol with timeout protection (2026-01-23)
            successful: int = 0
            failed: int = 0

            for symbol in yahoo_compatible:
                try:
                    # Use Yahoo ticker for column lookup, internal name for results
                    yahoo_ticker = self._to_yahoo_ticker(symbol)

                    # Handle single vs multiple symbols
                    if len(yahoo_compatible) == 1:
                        df = df_batch.copy()
                        # FIX (2026-01-23): Handle MultiIndex columns for single symbol fetch
                        # yfinance returns columns like [('BP.L', 'Open'), ('BP.L', 'Close'), ...]
                        # Level 0 = ticker name, Level 1 = price type (Open/High/Low/Close/Volume)
                        # We need Level 1 to get the price columns for consistent processing
                        if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                            # Extract price column names (level 1), NOT ticker (level 0)
                            df.columns = df.columns.get_level_values(1)
                            logger.debug(
                                f"Flattened MultiIndex columns for single symbol {symbol}: {list(df.columns)}"
                            )
                    else:
                        # Multi-ticker format: df[(ticker, 'Close')]
                        try:
                            if hasattr(df_batch.columns, "get_level_values"):
                                if (
                                    yahoo_ticker
                                    not in df_batch.columns.get_level_values(0)
                                ):
                                    results[symbol] = None
                                    failed += 1
                                    continue
                                df = df_batch[yahoo_ticker]
                            else:
                                # Fallback for single-level columns
                                if yahoo_ticker not in df_batch.columns:
                                    results[symbol] = None
                                    failed += 1
                                    continue
                                df = df_batch[yahoo_ticker]
                        except Exception as e:
                            logger.debug(f"Column access error for {symbol}: {e}")
                            results[symbol] = None
                            failed += 1
                            continue

                    # Validate data
                    if df is None:
                        results[symbol] = None
                        failed += 1
                        continue

                    # Ensure df is a DataFrame (yfinance sometimes returns tuples for broken symbols)
                    if not hasattr(df, "columns"):
                        logger.warning(
                            f"Invalid data type for {symbol}: {type(df).__name__} instead of DataFrame"
                        )
                        results[symbol] = None
                        failed += 1
                        continue

                    if hasattr(df, "empty") and df.empty:
                        results[symbol] = None
                        failed += 1
                        continue

                    # Standardize columns to lowercase
                    try:
                        df.columns = [c.lower() for c in df.columns]
                    except Exception as e:
                        logger.warning(
                            f"Cannot lowercase columns for {symbol}: {type(e).__name__}: {e}"
                        )
                        results[symbol] = None
                        failed += 1
                        continue

                    # Keep only OHLCV
                    available_cols = [
                        c
                        for c in ["open", "high", "low", "close", "volume"]
                        if c in df.columns
                    ]
                    if not available_cols:
                        results[symbol] = None
                        failed += 1
                        continue

                    df = df[available_cols]

                    # FIX (2026-01-23): Drop NaN rows from multi-symbol batch
                    # When yf.download() fetches multiple symbols, it creates a shared
                    # date index (union of all trading times). This creates NaN for
                    # symbols that don't trade at certain times (e.g., UK stocks during
                    # US-only hours, or crypto during weekends for stocks-only index).
                    # Dropping NaN ensures each symbol only has valid trading bars.
                    df = df.dropna()  # pyright: ignore[reportAttributeAccessIssue]

                    # Clean bad ticks
                    df = self._clean_bad_ticks(df, symbol)  # pyright: ignore[reportArgumentType]

                    if df.empty:
                        results[symbol] = None
                        failed += 1
                    else:
                        results[symbol] = df
                        self._ohlcv_cache.put(symbol, interval, df)
                        successful += 1
                        # FIX (2026-01-23): Better logging for debugging data issues
                        bar_count = len(df)
                        if bar_count < 50:
                            logger.warning(
                                f"Low bar count: {bar_count} bars for {symbol} (may affect ATR/ER calculation)"
                            )
                        else:
                            logger.debug(f"Batch: {bar_count} bars for {symbol}")

                except Exception as e:
                    logger.warning(
                        f"Error parsing batch data for {symbol}: {type(e).__name__}: {str(e)[:80]}"
                    )
                    results[symbol] = None
                    failed += 1

            self.yahoo_limiter.reset_errors()
            logger.info(
                f"Batch fetch completed: {successful}/{len(yahoo_compatible)} fetched, {failed} failed, "
                f"{len(symbols) - len(uncached_symbols)} cached"
            )

            # Fetch IB-only symbols individually (forex/futures/CFDs skipped by Yahoo batch)
            ib_only = [
                s
                for s in symbols
                if results.get(s) is None
                and (is_futures(s) or is_forex(s) or is_cfd_index(s))
            ]
            if ib_only:
                ib_fetched = 0
                for sym in ib_only:
                    try:
                        df = self.fetch(sym, interval=interval, period=period)
                        if df is not None and not df.empty:
                            results[sym] = df
                            ib_fetched += 1
                    except Exception as e:
                        logger.debug(f"IB fetch failed for {sym}: {e}")
                logger.info(f"IB-only fetch: {ib_fetched}/{len(ib_only)} symbols")

            return results

        except Exception as e:
            self.yahoo_limiter.backoff_wait()
            logger.error(
                f"Batch fetch CRITICAL error for {len(uncached_symbols)} symbols: {type(e).__name__}: {str(e)[:150]}"
            )
            for sym in uncached_symbols:
                results.setdefault(sym, None)
            return results

    @staticmethod
    def _to_yahoo_ticker(symbol: str) -> str:
        """Translate internal symbol to Yahoo Finance ticker.

        Futures: uses FUTURES_REGISTRY (e.g., MES-FUT → ES=F, MET-FUT → MET=F)
        Forex: uses FOREX_REGISTRY (e.g., EURUSD-FX → EURUSD=X)
        All other symbols pass through unchanged.
        """
        if symbol.endswith("-FUT"):
            from src.core.symbol_registry import get_contract_spec

            spec = get_contract_spec(symbol)
            if spec:
                return spec.yahoo_ticker
            return symbol

        if symbol.endswith("-FX"):
            from src.core.symbol_registry import get_forex_spec

            fx_spec = get_forex_spec(symbol)
            if fx_spec:
                return fx_spec.yahoo_ticker
            return symbol

        if symbol.endswith("-CFD"):
            from src.core.symbol_registry import get_cfd_spec

            cfd_spec = get_cfd_spec(symbol)
            if cfd_spec:
                return cfd_spec.yahoo_ticker
            return symbol

        return symbol

    def _fetch_yahoo(
        self, symbol: str, interval: str, period: str
    ) -> pd.DataFrame | None:
        """Fetch from Yahoo Finance with rate limiting and timeout."""
        try:
            import yfinance as yf

            # Translate internal symbol to Yahoo ticker
            symbol = self._to_yahoo_ticker(symbol)

            # Apply rate limiting
            self.yahoo_limiter.wait_if_needed()

            # HIGH-2 FIX (2026-01-20): Add timeout using ThreadPoolExecutor
            # yfinance can hang indefinitely on network issues
            def fetch_with_timeout():
                ticker = yf.Ticker(symbol)
                return ticker.history(period=period, interval=interval)

            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(fetch_with_timeout)
                try:
                    df = future.result(timeout=YAHOO_FETCH_TIMEOUT)
                except FuturesTimeoutError:
                    logger.warning(
                        f"Yahoo fetch timeout ({YAHOO_FETCH_TIMEOUT}s) for {symbol}"
                    )
                    self.yahoo_limiter.backoff_wait()
                    return None

            if df.empty:
                logger.warning(f"No data from Yahoo for {symbol}")
                return None

            # Handle multi-index columns FIRST (Yahoo returns MultiIndex for some symbols)
            # yf.Ticker().history() returns (PriceType, Ticker): level 0 = price, level 1 = ticker
            if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                df.columns = df.columns.droplevel(1)

            # Then standardize columns to lowercase
            df.columns = [c.lower() for c in df.columns]

            # Keep only OHLCV
            available_cols = [
                c for c in ["open", "high", "low", "close", "volume"] if c in df.columns
            ]
            df = df[available_cols]

            # Clean bad ticks before returning
            df = self._clean_bad_ticks(df, symbol)  # pyright: ignore[reportArgumentType]

            self.yahoo_limiter.reset_errors()
            logger.debug(f"Yahoo: {len(df)} bars for {symbol} ({interval})")
            return df

        except Exception as e:
            self.yahoo_limiter.backoff_wait()
            logger.error(f"Yahoo fetch error for {symbol}: {e}")
            return None

    @retry_with_backoff(RetryConfig(max_retries=5, base_delay=1.0))
    def _fetch_ibkr(
        self, symbol: str, interval: str, period: str
    ) -> pd.DataFrame | None:
        """
        Fetch from Interactive Brokers with exponential backoff.

        Retry schedule: 0s, 1s, 2s, 4s, 8s delays
        Based on Reddit research: 90% of IBKR socket errors (#110) resolve with retry.
        """
        if not self._ibkr_connected or not self._ibkr_connector:
            return None

        try:
            # Convert interval to IBKR format
            # NOTE: IBKR does NOT support 4 hours bar size! Valid: 1h, 2h, 3h, 8h
            # For 4h data, fetch 1h bars and resample after
            resample_to_4h = False
            interval_map = {
                "1m": "1 min",
                "5m": "5 mins",
                "15m": "15 mins",
                "30m": "30 mins",
                "1h": "1 hour",
                "2h": "2 hours",
                "1d": "1 day",
            }
            ib_interval = interval_map.get(interval)
            if ib_interval is None:
                if interval == "4h" and (
                    symbol.endswith("-FX")
                    or symbol.endswith("-FUT")
                    or symbol.endswith("-CFD")
                ):
                    # Fetch 1h bars and resample to 4h after
                    # Only for derivatives — stocks use Yahoo for 4h
                    ib_interval = "1 hour"
                    resample_to_4h = True
                else:
                    logger.debug(
                        f"IBKR does not support interval {interval}, falling back to Yahoo"
                    )
                    return None

            # Convert period to IBKR format
            period_map = {
                "1d": "1 D",
                "2d": "2 D",
                "5d": "5 D",
                "10d": "10 D",
                "30d": "1 M",
                "60d": "2 M",  # EU/Asia 4h data needs 60 days
                "1mo": "1 M",
                "3mo": "3 M",
                "6mo": "6 M",
                "1y": "1 Y",
            }
            ib_period = period_map.get(period, "5 D")  # Default to 5 days instead of 1

            # Determine security type and exchange
            if symbol.endswith("-FX"):
                # Forex pair via IB CASH on IDEALPRO
                from src.core.symbol_registry import get_forex_spec

                fx_spec = get_forex_spec(symbol)
                if not fx_spec:
                    logger.warning(f"No forex spec for {symbol}")
                    return None
                sec_type = "CASH"
                exchange = "IDEALPRO"
                base_symbol = fx_spec.ib_base
                currency = fx_spec.ib_quote

            elif symbol.endswith("-FUT"):
                # Futures via IB
                from src.core.symbol_registry import get_contract_spec

                fut_spec = get_contract_spec(symbol)
                if not fut_spec:
                    logger.warning(f"No futures spec for {symbol}")
                    return None
                sec_type = "FUT"
                exchange = fut_spec.ib_exchange
                base_symbol = fut_spec.ib_symbol
                currency = fut_spec.currency

            elif symbol.endswith("-CFD"):
                # CFD via IB
                from src.core.symbol_registry import get_cfd_spec

                cfd_spec = get_cfd_spec(symbol)
                if not cfd_spec:
                    logger.warning(f"No CFD spec for {symbol}")
                    return None
                sec_type = "CFD"
                exchange = "SMART"
                base_symbol = cfd_spec.ib_symbol
                currency = cfd_spec.currency

            elif symbol.endswith("-USD"):
                # Crypto - determine exchange (PAXOS vs ZEROHASH)
                sec_type = "CRYPTO"
                currency = "USD"
                base_symbol = symbol.replace("-USD", "")

                # ZEROHASH cryptos (added March-April 2025)
                zerohash_cryptos = {"DOGE", "SOL", "ADA", "XRP", "AVAX", "LINK", "SUI"}
                # PAXOS cryptos (original)

                exchange = "ZEROHASH" if base_symbol in zerohash_cryptos else "PAXOS"

            elif "." in symbol:
                # European/Asian stock
                sec_type = "STK"
                suffix = symbol.split(".")[-1]
                base_symbol = symbol.split(".")[0]

                # LSE symbols that need period suffix in IBKR
                # (BP, BA need "BP.", "BA." but HSBA, RIO, BARC work without)
                lse_period_symbols = {"BP", "BA", "RR", "NG", "VOD", "BT"}
                if suffix == "L" and base_symbol in lse_period_symbols:
                    base_symbol = base_symbol + "."

                # Exchange mapping
                exchange_map = {
                    "L": "LSE",  # London
                    "MC": "SMART",  # Madrid -> SMART routing
                    "PA": "SMART",  # Paris -> SMART routing
                    "MI": "SMART",  # Milan -> SMART routing
                    "DE": "SMART",  # Germany -> SMART routing
                    "AS": "SMART",  # Amsterdam -> SMART routing
                    "SW": "SMART",  # Swiss -> SMART routing
                    "HK": "SEHK",  # Hong Kong
                    "T": "TSEJ",  # Tokyo
                    "SI": "SGX",  # Singapore
                    "NS": "NSE",  # India NSE
                    "AX": "ASX",  # Australia
                    "KS": "KSE",  # Korea
                }
                exchange = exchange_map.get(suffix, "SMART")

                # Currency mapping
                currency_map = {
                    "L": "GBP",
                    "MC": "EUR",
                    "PA": "EUR",
                    "MI": "EUR",
                    "DE": "EUR",
                    "AS": "EUR",
                    "SW": "CHF",
                    "HK": "HKD",
                    "T": "JPY",
                    "SI": "SGD",
                    "NS": "INR",
                    "AX": "AUD",
                    "KS": "KRW",
                }
                currency = currency_map.get(suffix, "USD")
            else:
                # US stock
                sec_type = "STK"
                exchange = "SMART"
                currency = "USD"
                base_symbol = symbol

            # Forex uses MIDPOINT (no trades on OTC), 24/5 market
            # Futures/CFDs use TRADES but trade outside RTH
            if sec_type == "CASH":
                what_to_show = "MIDPOINT"
                use_rth = False
            elif sec_type in ("FUT", "CFD"):
                what_to_show = "TRADES"
                use_rth = False
            else:
                what_to_show = None  # auto-detect in connector
                use_rth = True

            bars = self._ibkr_connector.get_historical_data(
                symbol=base_symbol,
                duration=ib_period,
                bar_size=ib_interval,
                security_type=sec_type,
                exchange=exchange,
                currency=currency,
                what_to_show=what_to_show,
                use_rth=use_rth,
            )

            if not bars:
                logger.warning(f"No data from IBKR for {symbol}")
                return None

            # Convert to DataFrame
            df = pd.DataFrame(bars)
            df = df.rename(columns={"time": "datetime"})
            if "datetime" in df.columns:
                df.set_index("datetime", inplace=True)
            df = df[["open", "high", "low", "close", "volume"]]

            # Resample 1h → 4h if needed (IB doesn't support 4h bar size)
            if resample_to_4h and len(df) > 0:
                df = (
                    df.resample("4h")
                    .agg(
                        {
                            "open": "first",
                            "high": "max",
                            "low": "min",
                            "close": "last",
                            "volume": "sum",
                        }
                    )
                    .dropna(subset=["close"])  # type: ignore[arg-type]
                )
                logger.debug(f"IBKR: resampled 1h→4h: {len(df)} bars for {symbol}")

            # Clean bad ticks before returning
            df = self._clean_bad_ticks(df, symbol)  # pyright: ignore[reportArgumentType]

            logger.debug(f"IBKR: {len(df)} bars for {symbol} ({interval})")
            return df

        except (
            ConnectionError,
            TimeoutError,
            OSError,
            ConnectionResetError,
            BrokenPipeError,
        ) as e:
            # FIX (2026-01-23): Only mark disconnected on actual connection errors
            logger.error(f"IBKR connection error for {symbol}: {e}")
            self._ibkr_connected = False  # Mark as disconnected
            return None
        except Exception as e:
            # Data errors (invalid symbol, parsing) - don't mark as disconnected
            logger.warning(f"IBKR fetch error for {symbol}: {e}")
            return None

    def _clean_bad_ticks(self, df: pd.DataFrame, symbol: str) -> pd.DataFrame:
        """
        Remove bad ticks (outliers) from OHLCV data.

        Bad ticks are corrupted data points that can trigger false signals.
        Example: BTC reported at $1M due to API glitch.

        Method: Remove bars where price deviates >10% from 20-bar rolling median.

        Based on Reddit research: "Bad tick destroyed my account - bot bought
        thinking it was a dip, it was a data error."

        Args:
            df: DataFrame with OHLC data
            symbol: Symbol name (for logging)

        Returns:
            Cleaned DataFrame with bad ticks removed
        """
        if df is None or len(df) < 25:
            return df

        # FIX (2026-01-23): Check for zero volume bars (data quality issue)
        if "volume" in df.columns:
            zero_volume = df["volume"] == 0
            num_zero_vol = zero_volume.sum()
            if num_zero_vol > 0:
                logger.debug(
                    f"Zero volume detection: {num_zero_vol} bar(s) with zero volume in {symbol}"
                )
                # Only remove if it's a small fraction (after-hours data, gaps)
                if num_zero_vol / len(df) < 0.30:
                    df = df[~zero_volume].copy()  # pyright: ignore[reportAssignmentType]
                    logger.debug(
                        f"Removed {num_zero_vol} zero-volume bars from {symbol}"
                    )

        # Calculate rolling median (robust to outliers)
        close = df["close"]
        rolling_median = close.rolling(window=20, center=False).median()

        # FIX (2026-02-03): Guard against zero/NaN in rolling_median
        # Replace zeros with NaN to avoid division by zero
        rolling_median = rolling_median.replace(0, float("nan"))

        # Detect outliers: price deviates >10% from median
        deviation_pct = abs(close - rolling_median) / rolling_median
        outliers = deviation_pct > 0.10  # 10% threshold (NaN comparisons return False)

        # Count outliers
        num_outliers = outliers.sum()
        if num_outliers > 0:
            logger.warning(
                f"Bad tick detection: Removed {num_outliers} outlier(s) from {symbol} "
                f"({num_outliers / len(df) * 100:.1f}% of data)"
            )

            # Remove outlier rows
            df_clean = df[~outliers].copy()

            # If we removed >20% of data, return original (likely not bad ticks but real volatility)
            if num_outliers / len(df) > 0.20:
                logger.warning(
                    f"Too many outliers ({num_outliers / len(df) * 100:.1f}%) - "
                    f"likely real volatility, keeping original data"
                )
                return df

            return df_clean  # pyright: ignore[reportReturnType]

        return df

    def disconnect(self) -> None:
        """Disconnect from IBKR if connected."""
        if self._ibkr_connector and self._ibkr_connected:
            try:
                self._ibkr_connector.disconnect()
            except Exception as e:
                logger.debug(
                    f"IBKR disconnect error (ignored): {type(e).__name__}: {e}"
                )
            self._ibkr_connected = False
            self._ibkr_connector = None

    def get_current_price(self, symbol: str) -> float | None:
        """Get current price for a symbol."""
        df = self.fetch(symbol, interval="1m", period="1d")
        if df is not None and len(df) > 0:
            return float(df["close"].iloc[-1])
        return None

    def __del__(self) -> None:
        """Cleanup on destruction."""
        self.disconnect()

    def __repr__(self) -> str:
        ibkr_status = "connected" if self._ibkr_connected else "disconnected"
        return f"HybridFetcher(source={self.source.value}, ibkr={ibkr_status})"


# Singleton for shared use (thread-safe)
# FIX (2026-01-23): Added thread lock to prevent race conditions
_fetcher: HybridFetcher | None = None
_fetcher_lock = Lock()


def get_hybrid_fetcher() -> HybridFetcher:
    """Get shared HybridFetcher instance (thread-safe)."""
    global _fetcher
    # Double-checked locking pattern for thread safety
    if _fetcher is None:
        with _fetcher_lock:
            if _fetcher is None:
                _fetcher = HybridFetcher()
    return _fetcher


def print_cost_comparison() -> None:
    """Print cost comparison between data sources."""
    print("\n" + "=" * 70)
    print("  DATA SOURCE COST COMPARISON")
    print("=" * 70)

    print("""
  ┌─────────────────────────────────────────────────────────────────────┐
  │                        YAHOO FINANCE (FREE)                         │
  ├─────────────────────────────────────────────────────────────────────┤
  │  Cost:        $0/month                                              │
  │  Delay:       15 minutes for US stocks                              │
  │               Real-time for crypto (BTC-USD, ETH-USD, etc.)         │
  │  Intervals:   1m, 2m, 5m, 15m, 30m, 60m, 1d                         │
  │  Best for:    Swing trading, crypto trading, backtesting            │
  │  Limitation:  Not suitable for scalping stocks                      │
  └─────────────────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────────────────┐
  │                   INTERACTIVE BROKERS (REAL-TIME)                   │
  ├─────────────────────────────────────────────────────────────────────┤
  │  Account:     $0/month (no minimum for cash accounts)               │
  │                                                                     │
  │  MARKET DATA SUBSCRIPTIONS:                                         │
  │  ─────────────────────────────────────────────────────────────────  │
  │  US Stocks (NASDAQ/NYSE):                                           │
  │    • NASDAQ TotalView:     $1.50/month (Level 1)                    │
  │    • NYSE OpenBook:        $1.50/month (Level 1)                    │
  │    • US Securities Bundle: $10/month (all US exchanges)             │
  │                                                                     │
  │  Crypto:                                                            │
  │    • Paxos (BTC, ETH, etc): FREE with IBKR                         │
  │                                                                     │
  │  European Markets:                                                  │
  │    • EUREX (DAX futures):  €1.50/month                              │
  │    • Xetra (German stocks): €1/month                                │
  │    • LSE (UK stocks):      £4/month                                 │
  │                                                                     │
  │  TYPICAL SETUP:                                                     │
  │    US Stocks + Crypto = ~$10/month                                  │
  │                                                                     │
  │  API LIMITS:                                                        │
  │    • 50 concurrent streaming symbols (free)                         │
  │    • 50 historical data requests/second                             │
  └─────────────────────────────────────────────────────────────────────┘
    """)

    print("=" * 70)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    print_cost_comparison()

    print("\n\nTesting data sources...")
    print("-" * 70)

    fetcher = HybridFetcher()
    print(f"Fetcher: {fetcher}")

    # Show available sources
    for _name, info in fetcher.get_source_info().items():
        status = "[OK]" if info.available else "[--]"
        print(f"{status} {info.name}: {info.delay} ({info.cost})")

    print("\n" + "-" * 70)
    print("Fetching sample data (Yahoo)...")

    # Test Yahoo
    df = fetcher.fetch("AAPL", interval="5m", period="1d", source="yahoo")
    if df is not None:
        print(f"\nYahoo AAPL 5m: {len(df)} bars")
        print(df.tail(3))
    else:
        print("Failed to fetch from Yahoo")

    print("\n" + "=" * 70)
