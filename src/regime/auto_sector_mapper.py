#!/usr/bin/env python3
"""
Auto Sector Mapper - Automatic Symbol-to-Sector-Proxy Mapping
==============================================================
Uses yfinance metadata to automatically map symbols to sector ETF proxies.

Created: 2026-01-21
Purpose: Extend sector-aware regime detection to all 408 symbols
"""

import logging
import time

logger = logging.getLogger(__name__)

# TTL cache: {symbol: (result, timestamp)} — only caches non-None results
_sector_cache: dict[str, tuple[str, float]] = {}
_SECTOR_CACHE_TTL = 86400  # 24 hours (sector mappings are stable)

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


def auto_map_sector(symbol: str) -> str | None:
    """
    Auto-map symbol to sector proxy ETF using yfinance metadata.

    Uses TTL cache (24h) to avoid repeated API calls. Only caches
    successful lookups — failed lookups retry on next call.

    Lookup priority:
    1. Industry (more specific) - e.g., "Semiconductors" -> SOXX
    2. Sector (broader) - e.g., "Technology" -> XLK

    Args:
        symbol: Stock symbol to map (e.g., "NVDA", "ABBV")

    Returns:
        ETF proxy symbol (e.g., "SOXX", "XLV") or None if mapping fails
    """
    # Check TTL cache first
    now = time.time()
    if symbol in _sector_cache:
        cached_result, cached_time = _sector_cache[symbol]
        if now - cached_time < _SECTOR_CACHE_TTL:
            return cached_result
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
        result: str | None = None

        industry = info.get("industry", "")
        if industry:
            # Try exact match
            if industry in YFINANCE_INDUSTRY_TO_ETF:
                result = YFINANCE_INDUSTRY_TO_ETF[industry]
                logger.debug(f"Auto-mapped {symbol} -> {result} (industry: {industry})")

            if result is None:
                # Try substring match for partial industry names
                for industry_key, etf in YFINANCE_INDUSTRY_TO_ETF.items():
                    if industry_key.lower() in industry.lower():
                        result = etf
                        logger.debug(
                            f"Auto-mapped {symbol} -> {etf} (industry match: {industry})"
                        )
                        break

        # Priority 2: Sector (broader)
        if result is None:
            sector = info.get("sector", "")
            if sector and sector in YFINANCE_SECTOR_TO_ETF:
                result = YFINANCE_SECTOR_TO_ETF[sector]
                logger.debug(f"Auto-mapped {symbol} -> {result} (sector: {sector})")

        if result is not None:
            _sector_cache[symbol] = (result, now)
            return result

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
    _sector_cache.clear()
    logger.info("Auto-mapper TTL cache cleared")


def get_cache_info() -> dict:
    """
    Get TTL cache statistics.

    Returns:
        Dictionary with cache size and TTL
    """
    now = time.time()
    valid = sum(
        1 for _, (__, ts) in _sector_cache.items() if now - ts < _SECTOR_CACHE_TTL
    )
    return {
        "size": len(_sector_cache),
        "valid": valid,
        "expired": len(_sector_cache) - valid,
        "ttl_hours": _SECTOR_CACHE_TTL / 3600,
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
