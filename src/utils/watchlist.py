"""
Shared watchlist loader for validated trading symbols.

Loads the 8-key validated_watchlist.json into a flat dict[str, str]
mapping symbol → timeframe. Used by both paper_trader_v4 and ib_live_v4.

Usage:
    from src.utils.watchlist import load_validated_symbols

    symbols = load_validated_symbols()  # {"AAPL": "5m", "BTC-USD": "4h", ...}
"""

from __future__ import annotations

import logging
from pathlib import Path

from src.core.asset_class import AssetClass
from src.utils.file_io import safe_read_json

logger = logging.getLogger(__name__)

# Default watchlist path (project root / data / validated_watchlist.json)
_DEFAULT_WATCHLIST_PATH = Path(__file__).parent.parent.parent / "data" / "validated_watchlist.json"

# Watchlist keys → timeframe mapping (single source of truth)
_WATCHLIST_KEYS: list[tuple[str, str]] = [
    ("validated", "5m"),
    ("validated_4h", "4h"),
    ("validated_europe_4h", "4h"),
    ("validated_asia_1h", "1h"),
    ("validated_emerging_1h", "1h"),
    ("validated_futures_4h", "4h"),
    ("validated_forex_4h", "4h"),
    ("validated_cfds_4h", "4h"),
]


def load_validated_symbols(
    path: Path | None = None,
    *,
    skip_crypto: bool = False,
) -> dict[str, str]:
    """Load validated symbols with their timeframes from watchlist JSON.

    Args:
        path: Path to validated_watchlist.json. Uses default if None.
        skip_crypto: If True, exclude crypto symbols (spot + crypto futures).

    Returns:
        Dict mapping symbol → timeframe (e.g., {"AAPL": "5m", "BTC-USD": "4h"}).
        Returns empty dict on error.
    """
    watchlist_path = path or _DEFAULT_WATCHLIST_PATH
    data = safe_read_json(watchlist_path)
    if not data:
        logger.error(
            "Error loading watchlist from %s: file missing or invalid JSON",
            watchlist_path,
        )
        return {}
    symbols: dict[str, str] = {}
    for key, timeframe in _WATCHLIST_KEYS:
        for sym in data.get(key, []):
            if skip_crypto and AssetClass.for_symbol(sym) is AssetClass.CRYPTO:
                continue
            symbols[sym] = timeframe
    return symbols
