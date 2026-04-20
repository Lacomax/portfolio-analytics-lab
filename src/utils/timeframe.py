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

from src.core.asset_class import AssetClass

_TIMEFRAME_BY_ASSET_CLASS: dict[AssetClass, str] = {
    AssetClass.ASIAN_STOCK: "1h",
    AssetClass.US_STOCK: "5m",
    AssetClass.LEVERAGED_ETF: "5m",
}


def get_timeframe(symbol: str, validated_symbols: dict[str, str]) -> str:
    """Get the appropriate data timeframe for a trading symbol.

    Resolution order:
    1. Explicit mapping in validated_symbols dict (highest priority)
    2. Asset-class dispatch (ASIAN=1h, US/LEVERAGED=5m, everything else=4h)

    Args:
        symbol: Trading symbol (e.g., 'AAPL', 'BTC-USD', 'MES', '8306.T')
        validated_symbols: Dict mapping symbol → timeframe from watchlist

    Returns:
        Timeframe string: '5m', '1h', or '4h'
    """
    if symbol in validated_symbols:
        return validated_symbols[symbol]
    return _TIMEFRAME_BY_ASSET_CLASS.get(AssetClass.for_symbol(symbol), "4h")
