#!/usr/bin/env python3
"""
Shared price fetching utility with caching.
Used by both paper_trader_v3.py and telegram_daemon.py.

Thread-safe implementation with TTL-based caching.
"""

import logging
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

# HIGH-2 FIX (2026-01-20): Timeout for yfinance calls to prevent infinite hangs
YAHOO_FETCH_TIMEOUT = 30  # seconds

# Try to import yfinance
try:
    import yfinance as yf

    YF_AVAILABLE = True
except ImportError:
    import types as _types

    yf = _types.ModuleType("yfinance")  # stub for type checker
    YF_AVAILABLE = False
    logger.warning("yfinance not available")


def _to_yahoo_ticker(symbol: str) -> str:
    """Translate internal symbol to Yahoo Finance ticker.

    Futures: MES-FUT → ES=F, MCL-FUT → MCL=F (via futures_registry)
    Forex: EURUSD-FX → EURUSD=X (via futures_registry)
    CFDs: IBUS500-CFD → ^GSPC (via futures_registry)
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


class PriceFetcher:
    """
    Centralized price fetching with thread-safe caching.

    Features:
        - TTL-based cache to reduce API calls
        - Thread-safe cache access using locks
        - Graceful error handling for network/data errors
        - Size-limited cache to prevent memory leaks

    Usage:
        fetcher = PriceFetcher(cache_ttl_seconds=30)
        price = fetcher.get_price("AAPL")
        prices = fetcher.get_prices(["AAPL", "MSFT", "GOOGL"])
    """

    # Maximum cache entries (prevents memory leak)
    MAX_CACHE_SIZE = 500

    def __init__(self, cache_ttl_seconds: int = 30):
        """
        Initialize PriceFetcher.

        Args:
            cache_ttl_seconds: Time-to-live for cached prices in seconds.
                              Default is 30 seconds.
        """
        self.cache_ttl = cache_ttl_seconds
        self._cache: dict[str, tuple[float, datetime]] = {}
        self._lock = threading.RLock()  # Reentrant lock for nested calls

    def _enforce_cache_limit(self) -> None:
        """Remove oldest cache entries if exceeds limit. Must be called with lock held."""
        if len(self._cache) > self.MAX_CACHE_SIZE:
            sorted_items = sorted(
                self._cache.items(),
                key=lambda x: x[1][1],  # Sort by timestamp (second element of tuple)
            )
            entries_to_remove = len(self._cache) - self.MAX_CACHE_SIZE
            for symbol, _ in sorted_items[:entries_to_remove]:
                del self._cache[symbol]

    def get_price(self, symbol: str) -> float | None:
        """
        Get current price for a single symbol.

        Args:
            symbol: Stock/crypto symbol (e.g., "AAPL", "BTC-USD")

        Returns:
            Current price as float, or None if unavailable
        """
        if not YF_AVAILABLE:
            return None

        # Check cache (thread-safe)
        with self._lock:
            if symbol in self._cache:
                cached_price, cached_time = self._cache[symbol]
                if (datetime.now(tz=UTC) - cached_time).total_seconds() < self.cache_ttl:
                    return cached_price

        # Translate internal symbols to Yahoo tickers (MCL-FUT → MCL=F, etc.)
        yahoo_symbol = _to_yahoo_ticker(symbol)

        # Fetch from yfinance (outside lock to allow concurrent fetches)
        # HIGH-2 FIX (2026-01-20): Add timeout using ThreadPoolExecutor
        try:

            def fetch_with_timeout() -> Any:
                ticker = yf.Ticker(yahoo_symbol)
                return ticker.history(period="1d", interval="1m")

            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(fetch_with_timeout)
                try:
                    hist = future.result(timeout=YAHOO_FETCH_TIMEOUT)
                except FuturesTimeoutError:
                    logger.warning(f"Yahoo fetch timeout ({YAHOO_FETCH_TIMEOUT}s) for {symbol}")
                    return None

            if not hist.empty:
                # Reject non-current data (holiday/closed market returns previous session)
                last_data_date = hist.index[-1].date()  # pyright: ignore[reportAttributeAccessIssue]
                today = datetime.now(tz=UTC).date()
                if last_data_date < today:
                    logger.debug(
                        "Non-current 1m data for %s: from %s (today=%s)",
                        symbol,
                        last_data_date,
                        today,
                    )
                    return None

                price = float(hist["Close"].iloc[-1])
                # Guard: NaN prices must not be cached (Bug Prevention #11)
                if math.isnan(price):
                    logger.warning("NaN price for %s, not caching", symbol)
                    return None
                # Update cache (thread-safe)
                with self._lock:
                    self._cache[symbol] = (price, datetime.now(tz=UTC))
                    self._enforce_cache_limit()
                return price
        except ConnectionError as e:
            logger.warning(f"Network error fetching {symbol}: {e}")
        except (ValueError, KeyError, IndexError) as e:
            logger.warning(f"Data error fetching {symbol}: {e}")
        except Exception as e:
            logger.debug(f"Error fetching {symbol}: {type(e).__name__}: {e}")

        return None

    def get_prices(self, symbols: list[str]) -> dict[str, float]:
        """
        Get current prices for multiple symbols.

        Args:
            symbols: List of stock/crypto symbols

        Returns:
            Dict mapping symbols to prices (only includes successful fetches)
        """
        if not YF_AVAILABLE or not symbols:
            return {}

        prices: dict[str, float] = {}
        symbols_to_fetch: list[str] = []
        now = datetime.now(tz=UTC)

        # Check cache first (thread-safe)
        with self._lock:
            for symbol in symbols:
                if symbol in self._cache:
                    cached_price, cached_time = self._cache[symbol]
                    if (now - cached_time).total_seconds() < self.cache_ttl:
                        prices[symbol] = cached_price
                        continue
                symbols_to_fetch.append(symbol)

        # Fetch uncached symbols
        for symbol in symbols_to_fetch:
            price = self.get_price(symbol)
            if price is not None:
                prices[symbol] = price

        return prices

    def clear_cache(self) -> None:
        """Clear the price cache (thread-safe)."""
        with self._lock:
            self._cache.clear()

    def get_cache_stats(self) -> dict[str, Any]:
        """
        Get cache statistics.

        Returns:
            Dict with cache size, symbols, and TTL
        """
        with self._lock:
            return {
                "size": len(self._cache),
                "symbols": list(self._cache.keys()),
                "ttl_seconds": self.cache_ttl,
            }


# Global instance for convenience (thread-safe singleton)
_default_fetcher: PriceFetcher | None = None
_fetcher_lock = threading.Lock()


def get_price_fetcher(cache_ttl: int = 30) -> PriceFetcher:
    """
    Get the global PriceFetcher instance (thread-safe singleton).

    Args:
        cache_ttl: Cache time-to-live in seconds (only used on first call)

    Returns:
        Global PriceFetcher instance
    """
    global _default_fetcher
    if _default_fetcher is None:
        with _fetcher_lock:
            # Double-check locking pattern
            if _default_fetcher is None:
                _default_fetcher = PriceFetcher(cache_ttl)
    return _default_fetcher


def fetch_live_prices(symbols: list[str], cache_ttl: int = 30) -> dict[str, float]:
    """
    Convenience function to fetch prices using global fetcher.

    Args:
        symbols: List of stock/crypto symbols
        cache_ttl: Cache time-to-live (only used on first call)

    Returns:
        Dict mapping symbols to prices
    """
    return get_price_fetcher(cache_ttl).get_prices(symbols)


def fetch_live_price(symbol: str, cache_ttl: int = 30) -> float | None:
    """
    Convenience function to fetch single price using global fetcher.

    Args:
        symbol: Stock/crypto symbol
        cache_ttl: Cache time-to-live (only used on first call)

    Returns:
        Current price or None
    """
    return get_price_fetcher(cache_ttl).get_price(symbol)
