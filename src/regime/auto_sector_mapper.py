#!/usr/bin/env python3
"""
Auto Sector Mapper - Automatic Symbol-to-Sector-Proxy Mapping
==============================================================
Uses yfinance metadata to automatically map symbols to sector ETF proxies.

Created: 2026-01-21
Purpose: Extend sector-aware regime detection to all 408 symbols
"""

import json
import logging
import time
from pathlib import Path

from src.persistence.store import StateStore

logger = logging.getLogger(__name__)

# TTL cache: {symbol: (result, timestamp)} — caches both positive and negative results
_sector_cache: dict[str, tuple[str | None, float]] = {}
_SECTOR_CACHE_TTL = 86400  # 24 hours (sector mappings are stable)
_NEGATIVE_CACHE_TTL = 21600  # 6 hours (symbols with no sector data, e.g. ETFs)

# StateStore backing (namespace "cache", key "sector").
_CACHE_STORE = StateStore()
_CACHE_NAMESPACE = "cache"
_CACHE_KEY = "sector"
_CACHE_SCHEMA_VERSION = 1

# Legacy disk cache file — kept for one-shot migration only.
_DISK_CACHE_FILE = Path(__file__).parent.parent.parent / "data" / "sector_cache.json"

# IB-format suffixes that will never have Yahoo sector data
_IB_ONLY_SUFFIXES = ("-FUT", "-FX", "-CFD")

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


def _migrate_legacy_cache() -> None:
    """One-shot migration: copy data/sector_cache.json into StateStore, then delete."""
    if not _DISK_CACHE_FILE.exists():
        return
    existing = _CACHE_STORE.read(_CACHE_NAMESPACE, _CACHE_KEY, schema_version=_CACHE_SCHEMA_VERSION)
    if existing is not None:
        # StateStore already has the cache — legacy file is stale.
        try:
            _DISK_CACHE_FILE.unlink()
        except OSError as e:
            logger.debug("Could not remove stale legacy sector cache: %s", e)
        return
    try:
        raw = _DISK_CACHE_FILE.read_text(encoding="utf-8").strip()
        data = json.loads(raw) if raw else {}
    except (json.JSONDecodeError, OSError) as e:
        logger.debug("Skipping migration of corrupt legacy sector cache: %s", e)
        return
    if not isinstance(data, dict):
        return
    _CACHE_STORE.write(_CACHE_NAMESPACE, _CACHE_KEY, data, schema_version=_CACHE_SCHEMA_VERSION)
    logger.info("StateStore migration: sector_cache.json -> cache/sector.json")
    try:
        _DISK_CACHE_FILE.unlink()
    except OSError as e:
        logger.debug("Could not remove legacy sector cache after migration: %s", e)


def _load_disk_cache() -> None:
    """Load persistent disk cache into memory on startup.

    Reads StateStore ``cache/sector`` and populates the in-memory
    ``_sector_cache`` dict. Entries older than ``_SECTOR_CACHE_TTL``
    are silently discarded. Legacy ``data/sector_cache.json`` is
    migrated once on first load.
    """
    _migrate_legacy_cache()

    try:
        data = _CACHE_STORE.read(_CACHE_NAMESPACE, _CACHE_KEY, schema_version=_CACHE_SCHEMA_VERSION)
        if not data:
            return

        now = time.time()
        loaded = 0
        for sym, entry in data.items():
            if not isinstance(entry, dict):
                continue
            etf = entry.get("etf", "")
            ts = entry.get("timestamp", 0.0)
            if etf and (now - ts) < _SECTOR_CACHE_TTL:
                _sector_cache[sym] = (etf, ts)
                loaded += 1

        if loaded:
            logger.info(
                "Loaded %d sector mappings from disk cache (%d expired/skipped)",
                loaded,
                len(data) - loaded,
            )
    except Exception as e:
        logger.debug("Failed to load sector disk cache: %s", e)


def _save_to_disk_cache(symbol: str, etf: str, timestamp: float) -> None:
    """Persist a single sector mapping via StateStore.transact.

    transact() holds one lock across the read-modify-write sequence,
    fixing the TOCTOU bug (#13) that the legacy safe_file_lock +
    read + write dance was prone to.
    """
    try:
        with _CACHE_STORE.transact(
            _CACHE_NAMESPACE, _CACHE_KEY, schema_version=_CACHE_SCHEMA_VERSION
        ) as data:
            data[symbol] = {"etf": etf, "timestamp": timestamp}
    except Exception as e:
        logger.debug("Failed to save sector disk cache entry: %s", e)


# Load disk cache on module import (startup)
_load_disk_cache()


def auto_map_sector(symbol: str) -> str | None:
    """
    Auto-map symbol to sector proxy ETF using yfinance metadata.

    Uses TTL cache (24h positive, 6h negative) to avoid repeated API calls.
    Both successful and failed lookups are cached to prevent hammering Yahoo.

    Skips IB-format tickers (-FUT, -FX, -CFD) that will never
    have Yahoo sector data.

    Lookup priority:
    1. Industry (more specific) - e.g., "Semiconductors" -> SOXX
    2. Sector (broader) - e.g., "Technology" -> XLK

    Args:
        symbol: Stock symbol to map (e.g., "NVDA", "ABBV")

    Returns:
        ETF proxy symbol (e.g., "SOXX", "XLV") or None if mapping fails
    """
    # Skip IB-format tickers that will never have Yahoo sector data
    if any(symbol.endswith(suffix) for suffix in _IB_ONLY_SUFFIXES):
        return None

    # Check TTL cache first (positive results use full TTL, negative use shorter TTL)
    now = time.time()
    if symbol in _sector_cache:
        cached_result, cached_time = _sector_cache[symbol]
        ttl = _SECTOR_CACHE_TTL if cached_result is not None else _NEGATIVE_CACHE_TTL
        if now - cached_time < ttl:
            return cached_result
    try:
        # Lazy import to avoid circular dependency
        import yfinance as yf

        from src.utils.timeout import run_with_timeout

        # Fetch ticker metadata (with timeout to prevent blocking on slow responses)
        info = run_with_timeout(
            lambda: yf.Ticker(symbol).info,
            timeout=5.0,
            default=None,
            label=f"sector_map({symbol})",
        )

        if not info:
            logger.warning(f"Empty info for {symbol}, cannot auto-map")
            _sector_cache[symbol] = (None, now)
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
                        logger.debug(f"Auto-mapped {symbol} -> {etf} (industry match: {industry})")
                        break

        # Priority 2: Sector (broader)
        sector = info.get("sector", "")
        if result is None and sector and sector in YFINANCE_SECTOR_TO_ETF:
            result = YFINANCE_SECTOR_TO_ETF[sector]
            logger.debug(f"Auto-mapped {symbol} -> {result} (sector: {sector})")

        if result is not None:
            _sector_cache[symbol] = (result, now)
            _save_to_disk_cache(symbol, result, now)
            return result

        # No mapping found — cache negative result to avoid repeated lookups
        _sector_cache[symbol] = (None, now)
        if sector or industry:
            logger.info(f"No ETF mapping for {symbol} (sector: {sector}, industry: {industry})")
        else:
            logger.debug(
                f"No sector/industry metadata for {symbol} (cached {_NEGATIVE_CACHE_TTL}s)"
            )

        return None

    except Exception as e:
        # Cache network/API failures too (shorter TTL) to avoid hammering Yahoo
        _sector_cache[symbol] = (None, now)
        logger.warning(f"Auto-mapping failed for {symbol}: {e}")
        return None


def clear_cache() -> None:
    """
    Clear both in-memory and disk caches (useful for testing or forcing refresh).

    Usage:
        >>> from src.regime.auto_sector_mapper import clear_cache
        >>> clear_cache()
    """
    _sector_cache.clear()
    # Also clear disk cache
    if _DISK_CACHE_FILE.exists():
        try:
            from src.utils.file_io import safe_write_json

            safe_write_json(str(_DISK_CACHE_FILE), {})
        except Exception as e:
            logger.debug("Failed to clear disk cache: %s", e)
    logger.info("Auto-mapper TTL cache cleared (memory + disk)")


def get_cache_info() -> dict[str, int | float]:
    """
    Get TTL cache statistics (memory + disk).

    Returns:
        Dictionary with cache size and TTL
    """
    now = time.time()
    valid = sum(1 for _, (__, ts) in _sector_cache.items() if now - ts < _SECTOR_CACHE_TTL)
    disk_size = 0
    if _DISK_CACHE_FILE.exists():
        try:
            from src.utils.file_io import safe_read_json

            disk_data = safe_read_json(str(_DISK_CACHE_FILE), default={}) or {}
            disk_size = len(disk_data)
        except Exception:
            logger.debug("sector cache stats failed", exc_info=True)
    return {
        "size": len(_sector_cache),
        "valid": valid,
        "expired": len(_sector_cache) - valid,
        "disk_size": disk_size,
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
