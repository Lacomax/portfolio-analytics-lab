#!/usr/bin/env python3
"""
Symbol Classification Utilities
================================
Re-exports pure classification functions from src.core.symbol_registry.
Adds config-aware is_leveraged_etf() and display helpers (get_market_prefix).

Usage:
    from src.utils.symbol_utils import is_crypto, is_leveraged_etf, get_market_prefix
"""

import logging

# Re-export all from symbol_registry (canonical source)
from src.core.symbol_registry import (  # noqa: F401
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


# =============================================================================
# MARKET PREFIX FOR DISPLAY (moved from src/telegram/formatters.py to fix
# circular dependency: utils -> telegram -> utils)
# =============================================================================

_EUROPE_SUFFIXES_SHORT = (
    ".L",
    ".MC",
    ".PA",
    ".DE",
    ".MI",
    ".AS",
    ".SW",
    ".LS",
    ".OL",
    ".HE",
    ".AT",
    ".CO",
    ".ST",
)


def get_market_prefix(symbol: str) -> str:
    """Get 2-char market prefix for symbol display.

    Args:
        symbol: Trading symbol

    Returns: 2-char prefix: 'CF', 'FU', 'FX', 'CR', 'EU', 'AS', 'EM', or 'US'
    """
    if symbol.endswith("-CFD"):
        return "CF"
    if symbol.endswith("-FUT"):
        return "FU"
    if symbol.endswith("-FX"):
        return "FX"
    if symbol.endswith("-USD"):
        return "CR"
    if any(symbol.endswith(s) for s in _EUROPE_SUFFIXES_SHORT):
        return "EU"
    if any(symbol.endswith(s) for s in (".T", ".HK", ".SI")):
        return "AS"
    if any(symbol.endswith(s) for s in (".NS", ".KS", ".AX", ".JO", ".SN", ".BA")):
        return "EM"
    return "US"
