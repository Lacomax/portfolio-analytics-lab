"""Parameter ranges, constraints, and market groups for NSGA-III indicator optimization.

This module defines:
- INDICATOR_PARAMS: The 20 optimizable indicator parameters with ranges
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


# 20 optimizable indicator parameters per market
INDICATOR_PARAMS: list[ParamRange] = [
    # --- Original 9 (widened ranges) ---
    ParamRange("ema_fast", "int", 3, 20, 9),
    ParamRange("ema_medium", "int", 12, 45, 21),
    ParamRange("ema_trend", "int", 25, 100, 50),
    ParamRange("macd_fast", "int", 4, 20, 12),
    ParamRange("macd_slow", "int", 15, 50, 26),
    ParamRange("macd_signal", "int", 3, 18, 9),
    ParamRange("rsi_period", "int", 5, 30, 14),
    ParamRange("bollinger_period", "int", 8, 40, 20),
    ParamRange("bollinger_std", "float", 1.2, 3.5, 2.0),
    # --- New 11 params ---
    ParamRange("atr_adx_period", "int", 7, 28, 14),
    ParamRange("adx_trend_threshold", "float", 15.0, 40.0, 30.0),
    ParamRange("roc_short", "int", 3, 10, 5),
    ParamRange("roc_medium", "int", 8, 20, 10),
    ParamRange("roc_long", "int", 15, 40, 20),
    ParamRange("volume_sma_period", "int", 10, 40, 21),
    ParamRange("obv_ema_period", "int", 10, 40, 20),
    ParamRange("er_period", "int", 5, 20, 10),
    ParamRange("kama_fast", "int", 2, 5, 2),
    ParamRange("kama_slow", "int", 15, 50, 30),
    ParamRange("kama_slope_bars", "int", 3, 10, 5),
]

# Ordering constraints (these must be satisfied)
CONSTRAINTS: list[tuple[str, str, str]] = [
    ("ema_fast", "<", "ema_medium"),  # Fast EMA must be shorter than medium
    ("ema_medium", "<", "ema_trend"),  # Medium must be shorter than trend
    ("macd_fast", "<", "macd_slow"),  # MACD fast must be shorter than slow
    ("roc_short", "<", "roc_medium"),  # Short ROC < medium ROC
    ("roc_medium", "<", "roc_long"),  # Medium ROC < long ROC
    ("kama_fast", "<", "kama_slow"),  # KAMA fast constant < slow constant
]

# NSGA-III defaults (pop_size auto-aligned to Das-Dennis ref_dirs count)
N_OBJECTIVES = 3
DEFAULT_POP_SIZE = 150
DEFAULT_N_GEN = 50
DEFAULT_SEED = 42

# Convergence restart settings
RESTART_PATIENCE = 5  # Gens without improvement before restart
RESTART_TOL = 1e-4  # Min ideal-point delta to count as improvement
RESTART_MAX = 3  # Max restarts per optimization run
RESTART_INJECT_RATIO = 0.5  # Fraction of population replaced with random

# Objective function settings
FORWARD_RETURN_BARS = 6  # Forward return horizon for correlation (6h)
SIGNAL_EVERY_N = 6  # Match production SIGNAL_EVERY_N
MIN_BARS_FOR_SIGNAL = 50  # Minimum bars before generating signals
MIN_HIT_RATE = 0.52  # Pareto filter: better than random
MAX_NOISE = 0.15  # Pareto filter: per-symbol correlation stability
SCORE_THRESHOLD = 30  # Minimum |score| for thresholded hit rate

# Cross-validation settings (temporal K-fold with purge/embargo)
CV_N_FOLDS = 5
CV_PURGE_BARS = 24  # 24 × 1h = 1 day (matches cpcv_parameter_optimizer)
CV_EMBARGO_BARS = 12  # 12 × 1h = 12h
CV_TEST_FOLD = 4  # Most recent fold (holdout default)
CV_OVERFIT_THRESHOLD = 2.0  # IS/OOS ratio above this = flagged
CV_MIN_SIGNAL_BARS_PER_FOLD = 5  # Skip symbols with fewer signal bars per fold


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
        if (key == "validated" or key.startswith("validated_")) and isinstance(value, list):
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
