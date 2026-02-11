#!/usr/bin/env python3
"""
Auto Sector Mapper - Automatic Symbol-to-Sector-Proxy Mapping
==============================================================
Uses yfinance metadata to automatically map symbols to sector ETF proxies.

Created: 2026-01-21
Purpose: Extend sector-aware regime detection to all 408 symbols
"""

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

# Sector mapping table: yfinance sector → sector ETF proxy
YFINANCE_SECTOR_TO_ETF = {
    "Technology": "XLK",
    "Healthcare": "XLV",
    "Financial Services": "XLF",
    "Financials": "XLF",  # Alternative name
    "Energy": "XLE",
    "Basic Materials": "XLB",
    "Materials": "XLB",  # Alternative name
    "Consumer Cyclical": "XLY",
    "Consumer Defensive": "XLP",
    "Industrials": "XLI",
    "Real Estate": "XLRE",
    "Utilities": "XLU",
    "Communication Services": "XLC",
    "Telecommunication Services": "XLC",  # Alternative name
}

# Industry-specific mapping (higher priority than sector)
# These map to specialized ETFs for more granular regime detection
YFINANCE_INDUSTRY_TO_ETF = {
    # Technology sub-sectors
    "Semiconductors": "SOXX",
    "Semiconductor Equipment & Materials": "SOXX",
    "Software": "XLK",
    "Hardware": "XLK",
    # Healthcare sub-sectors
    "Biotechnology": "XBI",
    "Pharmaceuticals": "XLV",
    "Medical Devices": "XLV",
    "Drug Manufacturers": "XLV",
    # Financial sub-sectors
    "Banks": "KBE",
    "Regional Banks": "KBE",
    "Diversified Banks": "KBE",
    "Investment Banking": "XLF",
    "Insurance": "XLF",
    # Industrial sub-sectors
    "Aerospace & Defense": "ITA",
    "Airlines": "JETS",
    # Energy sub-sectors
    "Oil & Gas": "XLE",
    "Renewable Energy": "ICLN",
    # Consumer sub-sectors
    "Retail": "XRT",
    "E-Commerce": "XLY",
}


@lru_cache(maxsize=500)
def auto_map_sector(symbol: str) -> str | None:
    """
    Auto-map symbol to sector proxy ETF using yfinance metadata.

    Uses LRU cache to avoid repeated API calls (cache persists across scans).

    Lookup priority:
    1. Industry (more specific) - e.g., "Semiconductors" → SOXX
    2. Sector (broader) - e.g., "Technology" → XLK

    Args:
        symbol: Stock symbol to map (e.g., "NVDA", "ABBV")

    Returns:
        ETF proxy symbol (e.g., "SOXX", "XLV") or None if mapping fails

    Examples:
        >>> auto_map_sector("NVDA")
        'SOXX'  # Semiconductor industry

        >>> auto_map_sector("ABBV")
        'XLV'  # Healthcare sector

        >>> auto_map_sector("AAPL")
        'XLK'  # Technology sector

    Cache behavior:
        - Cache size: 500 symbols (covers all 408 watchlist symbols)
        - Persists for session lifetime
        - Avoids repeated yfinance API calls during 5-min scan intervals
    """
    try:
        # Lazy import to avoid circular dependency
        import yfinance as yf

        # Fetch ticker metadata
        ticker = yf.Ticker(symbol)
        info = ticker.info

        if not info:
            logger.warning(f"Empty info for {symbol}, cannot auto-map")
            return None

        # Priority 1: Industry (more specific)
        industry = info.get("industry", "")
        if industry:
            # Try exact match
            if industry in YFINANCE_INDUSTRY_TO_ETF:
                proxy = YFINANCE_INDUSTRY_TO_ETF[industry]
                logger.debug(f"Auto-mapped {symbol} → {proxy} (industry: {industry})")
                return proxy

            # Try substring match for partial industry names
            for industry_key, etf in YFINANCE_INDUSTRY_TO_ETF.items():
                if industry_key.lower() in industry.lower():
                    logger.debug(
                        f"Auto-mapped {symbol} → {etf} (industry match: {industry})"
                    )
                    return etf

        # Priority 2: Sector (broader)
        sector = info.get("sector", "")
        if sector and sector in YFINANCE_SECTOR_TO_ETF:
            proxy = YFINANCE_SECTOR_TO_ETF[sector]
            logger.debug(f"Auto-mapped {symbol} → {proxy} (sector: {sector})")
            return proxy

        # No mapping found
        if sector or industry:
            logger.info(
                f"No ETF mapping for {symbol} (sector: {sector}, industry: {industry})"
            )
        else:
            logger.info(f"No sector/industry metadata for {symbol}")

        return None

    except Exception as e:
        logger.warning(f"Auto-mapping failed for {symbol}: {e}")
        return None


def clear_cache():
    """
    Clear the LRU cache (useful for testing or forcing refresh).

    Usage:
        >>> from src.regime.auto_sector_mapper import clear_cache
        >>> clear_cache()
    """
    auto_map_sector.cache_clear()
    logger.info("Auto-mapper LRU cache cleared")


def get_cache_info() -> dict:
    """
    Get LRU cache statistics.

    Returns:
        Dictionary with cache hits, misses, size, and maxsize

    Example:
        >>> info = get_cache_info()
        >>> print(f"Cache hit rate: {info['hits'] / (info['hits'] + info['misses']):.1%}")
    """
    cache_info = auto_map_sector.cache_info()
    return {
        "hits": cache_info.hits,
        "misses": cache_info.misses,
        "size": cache_info.currsize,
        "maxsize": cache_info.maxsize,
    }


if __name__ == "__main__":
    # Quick test of auto-mapping
    logging.basicConfig(level=logging.DEBUG)

    test_symbols = [
        "NVDA",  # Should map to SOXX (semiconductors)
        "ABBV",  # Should map to XLV (pharma)
        "AAPL",  # Should map to XLK (tech)
        "JPM",  # Should map to KBE (bank) or XLF (finance)
        "XOM",  # Should map to XLE (energy)
        "JNJ",  # Should map to XLV (healthcare)
    ]

    print("Auto-Mapper Test")
    print("=" * 60)

    for symbol in test_symbols:
        proxy = auto_map_sector(symbol)
        print(f"{symbol:6} → {proxy or 'NONE'}")

    print("\nCache info:", get_cache_info())
