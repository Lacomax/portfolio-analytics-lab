"""
Shared timeframe resolution for trading symbols.

Centralizes the mapping from symbol → data timeframe ('5m', '1h', '4h')
used by both paper_trader_v4 (scanner) and ib_live_v4.

Usage:
    from src.utils.timeframe import get_timeframe

    tf = get_timeframe("BTC-USD", validated_symbols)  # "4h"
    tf = get_timeframe("AAPL", validated_symbols)      # "5m"
"""

from __future__ import annotations

from src.core.symbol_classifier import (
    is_asian,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_european,
    is_forex,
    is_futures,
)


def _is_international(symbol: str) -> bool:
    """Check if symbol is an international (non-US) stock."""
    intl_suffixes = (
        ".L",
        ".PA",
        ".DE",
        ".MI",
        ".MC",
        ".AS",
        ".SW",  # European
        ".T",
        ".HK",
        ".SI",
        ".NS",
        ".KS",  # Asian
        ".BA",
        ".SN",
        ".JO",
        ".AX",  # Other
    )
    return any(symbol.endswith(s) for s in intl_suffixes)


def get_timeframe(symbol: str, validated_symbols: dict[str, str]) -> str:
    """Get the appropriate data timeframe for a trading symbol.

    Resolution order:
    1. Explicit mapping in validated_symbols dict (highest priority)
    2. Asset type classification fallback

    Args:
        symbol: Trading symbol (e.g., 'AAPL', 'BTC-USD', 'MES', '8306.T')
        validated_symbols: Dict mapping symbol → timeframe from watchlist

    Returns:
        Timeframe string: '5m', '1h', or '4h'
    """
    if symbol in validated_symbols:
        return validated_symbols[symbol]
    if is_crypto(symbol) or is_crypto_futures(symbol):
        return "4h"
    if is_futures(symbol):
        return "4h"
    if is_forex(symbol):
        return "4h"
    if is_cfd_index(symbol):
        return "4h"
    if is_european(symbol):
        return "4h"
    if is_asian(symbol):
        return "1h"
    if _is_international(symbol):
        return "4h"
    return "5m"
