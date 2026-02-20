"""Parameter ranges, constraints, and market groups for NSGA-II indicator optimization.

This module defines:
- INDICATOR_PARAMS: The 9 optimizable indicator parameters with ranges
- MARKET_GROUPS: Symbol-to-market mapping (loaded from validated_watchlist.json)
- Constraint helpers for ordering constraints (ema_fast < ema_medium < ema_trend, etc.)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.core.symbol_registry import get_market_group

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class ParamRange:
    """Definition of an optimizable parameter."""

    name: str
    type: str  # "int" or "float"
    low: int | float
    high: int | float
    default: int | float


# 9 core indicator parameters to optimize per market
INDICATOR_PARAMS: list[ParamRange] = [
    ParamRange("ema_fast", "int", 5, 15, 9),
    ParamRange("ema_medium", "int", 15, 35, 21),
    ParamRange("ema_trend", "int", 30, 80, 50),
    ParamRange("macd_fast", "int", 6, 18, 12),
    ParamRange("macd_slow", "int", 18, 40, 26),
    ParamRange("macd_signal", "int", 5, 15, 9),
    ParamRange("rsi_period", "int", 7, 28, 14),
    ParamRange("bollinger_period", "int", 10, 30, 20),
    ParamRange("bollinger_std", "float", 1.5, 3.0, 2.0),
]

# Ordering constraints (these must be satisfied)
CONSTRAINTS: list[tuple[str, str, str]] = [
    ("ema_fast", "<", "ema_medium"),  # Fast EMA must be shorter than medium
    ("ema_medium", "<", "ema_trend"),  # Medium must be shorter than trend
    ("macd_fast", "<", "macd_slow"),  # MACD fast must be shorter than slow
]

# NSGA-II defaults
DEFAULT_POP_SIZE = 80
DEFAULT_N_GEN = 40
DEFAULT_SEED = 42

# Objective function settings
FORWARD_RETURN_BARS = 3  # Forward return horizon for correlation
SIGNAL_EVERY_N = 6  # Match production SIGNAL_EVERY_N
MIN_BARS_FOR_SIGNAL = 50  # Minimum bars before generating signals
MIN_HIT_RATE = 0.52  # Pareto filter: better than random
MAX_NOISE = 0.15  # Pareto filter: per-symbol correlation stability


def load_market_groups() -> dict[str, list[str]]:
    """Load market groups from validated_watchlist.json using get_market_group().

    Returns:
        Dict mapping market name to list of symbols.
    """
    watchlist_path = PROJECT_ROOT / "data" / "validated_watchlist.json"
    if not watchlist_path.exists():
        return {}

    with open(watchlist_path) as f:
        watchlist = json.load(f)

    # Collect all symbols from validated keys
    # Include both "validated" (US stocks) and "validated_*" keys
    all_symbols: list[str] = []
    for key, value in watchlist.items():
        if (key == "validated" or key.startswith("validated_")) and isinstance(
            value, list
        ):
            all_symbols.extend(value)

    # Deduplicate
    all_symbols = sorted(set(all_symbols))

    # Markets to skip (not used in live trading)
    skip_markets = {"crypto"}

    # Group by market
    groups: dict[str, list[str]] = {}
    for sym in all_symbols:
        market = get_market_group(sym)
        if market in skip_markets:
            continue
        groups.setdefault(market, []).append(sym)

    return groups


def check_constraints(params: dict[str, int | float]) -> bool:
    """Check that ordering constraints are satisfied.

    Args:
        params: Dict of param_name to value.

    Returns:
        True if all constraints satisfied.
    """
    for left, op, right in CONSTRAINTS:
        left_val = params.get(left)
        right_val = params.get(right)
        if left_val is None or right_val is None:
            continue
        if op == "<" and not (left_val < right_val):
            return False
    return True
