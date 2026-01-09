#!/usr/bin/env python3
"""
Shared price fetching utility with caching.
Used by both paper_trader_v3.py and telegram_daemon.py.
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Try to import yfinance
try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    YF_AVAILABLE = False
    logger.warning("yfinance not available")


class PriceFetcher:
    """
    Centralized price fetching with caching.
    
    Usage:
        fetcher = PriceFetcher(cache_ttl_seconds=30)
        price = fetcher.get_price("AAPL")
        prices = fetcher.get_prices(["AAPL", "MSFT", "GOOGL"])
    """
    
    def __init__(self, cache_ttl_seconds: int = 30):
        self.cache_ttl = cache_ttl_seconds
        self._cache: Dict[str, Tuple[float, datetime]] = {}
    
    def get_price(self, symbol: str) -> Optional[float]:
        """Get current price for a single symbol."""
        if not YF_AVAILABLE:
            return None
        
        # Check cache
        if symbol in self._cache:
            cached_price, cached_time = self._cache[symbol]
            if (datetime.now() - cached_time).total_seconds() < self.cache_ttl:
                return cached_price
        
        # Fetch from yfinance
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="1d", interval="1m")
            if not hist.empty:
                price = float(hist["Close"].iloc[-1])
                self._cache[symbol] = (price, datetime.now())
                return price
        except ConnectionError as e:
            logger.warning(f"Network error fetching {symbol}: {e}")
        except (ValueError, KeyError, IndexError) as e:
            logger.warning(f"Data error fetching {symbol}: {e}")
        except Exception as e:
            logger.debug(f"Error fetching {symbol}: {type(e).__name__}: {e}")
        
        return None
    
    def get_prices(self, symbols: List[str]) -> Dict[str, float]:
        """Get current prices for multiple symbols."""
        if not YF_AVAILABLE or not symbols:
            return {}
        
        prices: Dict[str, float] = {}
        symbols_to_fetch: List[str] = []
        now = datetime.now()
        
        # Check cache first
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
        """Clear the price cache."""
        self._cache.clear()
    
    def get_cache_stats(self) -> Dict:
        """Get cache statistics."""
        return {
            "size": len(self._cache),
            "symbols": list(self._cache.keys()),
            "ttl_seconds": self.cache_ttl
        }


# Global instance for convenience
_default_fetcher: Optional[PriceFetcher] = None


def get_price_fetcher(cache_ttl: int = 30) -> PriceFetcher:
    """Get the global PriceFetcher instance."""
    global _default_fetcher
    if _default_fetcher is None:
        _default_fetcher = PriceFetcher(cache_ttl)
    return _default_fetcher


def fetch_live_prices(symbols: List[str], cache_ttl: int = 30) -> Dict[str, float]:
    """Convenience function to fetch prices using global fetcher."""
    return get_price_fetcher(cache_ttl).get_prices(symbols)


def fetch_live_price(symbol: str, cache_ttl: int = 30) -> Optional[float]:
    """Convenience function to fetch single price using global fetcher."""
    return get_price_fetcher(cache_ttl).get_price(symbol)
