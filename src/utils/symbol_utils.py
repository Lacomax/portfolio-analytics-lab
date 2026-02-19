#!/usr/bin/env python3
"""
Symbol Classification Utilities (Compatibility Layer)
=====================================================
Re-exports pure classification functions from src.core.symbol_classifier.
Adds config-aware is_leveraged_etf() that loads from config.yaml.

All pure symbol sets and functions are now defined in src.core.symbol_classifier.
This module re-exports them for backward compatibility with existing importers.

Usage:
    from src.utils.symbol_utils import is_crypto, is_leveraged_etf
"""

import logging

# Re-export everything from the pure symbol_classifier (canonical source)
from src.core.symbol_classifier import (  # noqa: F401
    ASIAN_SYMBOLS,
    CORRELATED_PAIRS,
    CRYPTO_BASE_SYMBOLS,
    CRYPTO_FUTURES_SYMBOLS,
    EMERGING_SYMBOLS,
    EUROPEAN_SYMBOLS,
    get_region,
    is_asian,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_us_stock,
)

logger = logging.getLogger(__name__)


# =============================================================================
# CONFIG-AWARE LEVERAGED ETF DETECTION (impure — loads config)
# =============================================================================


def is_leveraged_etf(symbol: str) -> bool:
    """
    Check if symbol is a leveraged ETF.

    Loads the list from config.yaml as single source of truth.
    Falls back to hardcoded list if config unavailable.

    Args:
        symbol: Trading symbol (e.g., 'SOXL', 'AAPL')

    Returns:
        True if symbol is a leveraged ETF, False otherwise

    Examples:
        >>> is_leveraged_etf('SOXL')
        True
        >>> is_leveraged_etf('AAPL')
        False
    """
    try:
        from src.config import get_config

        _cfg = get_config()
        leveraged_etfs = set(_cfg.leveraged_etfs)
    except Exception as e:
        logger.warning(
            "Config load failed for leveraged ETFs, using hardcoded fallback: %s", e
        )
        # Fallback to hardcoded list if config fails
        leveraged_etfs = {
            "SOXL",
            "SOXS",
            "LABD",
            "LABU",
            "TZA",
            "TQQQ",
            "SQQQ",
            "UVXY",
            "BOIL",
            "JDST",
            "DUST",
            "TNA",
            "SPXL",
            "SPXS",
            "UPRO",
            "SPXU",
            "SVXY",
        }
    return symbol.upper() in leveraged_etfs
