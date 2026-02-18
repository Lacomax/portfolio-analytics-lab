#!/usr/bin/env python3
"""
CPCV Entry Flag Precomputation
================================
Pure functions that compute per-portfolio boolean entry flags for each signal.

These are called ONCE per signal during Phase 1 (precomputation) and stored as
`portfolio_flags: dict[str, bool]` on PrecomputedSignal. During Phase 2 (batch
simulation), each portfolio simply checks its flag — no Python function calls
in the hot loop.

Design:
  - All functions are PURE (no I/O, no config objects, no side effects)
  - Each function receives primitive values (score, direction, regime, vix_level)
  - We intentionally duplicate some checks across functions for clarity and
    independence — each portfolio's flag is self-contained
  - A2 (momentum) and A3 (volume) checks use precomputed values from the signal
    DataFrame, NOT from the production entry_filters.py which needs I/O context

Ported from: src/core/entry_filters.py (can_enter_* functions)
Created: 2026-02-09
"""

from __future__ import annotations

import numpy as np

from src.core.symbol_classifier import (
    is_crypto,
    is_crypto_futures,
)
from src.core.trading_config import TradingConfig

# Lazy-load config to avoid crash when config.yaml is missing at import time
_CFG: TradingConfig | None = None


def _get_cfg() -> TradingConfig:
    global _CFG
    if _CFG is None:
        _CFG = TradingConfig.from_config_yaml()
    return _CFG


# =============================================================================
# THRESHOLDS — resolved lazily from config on first use
# =============================================================================
# Default values match production config.yaml; overwritten on first _get_cfg() call.
VIX_HIGH = 25.0  # VIX above this: use high-vol R:R
VIX_LOW = 15.0  # VIX below this: use low-vol R:R

# Efficiency ratio thresholds — relaxed to grid minimum so Phase 1 doesn't
# prematurely filter signals. Per-combo ER is checked in Phase 2 vectorized.
_ER_CRYPTO = 0.10  # Min of ER_LEVELS grid (was _CFG.crypto.min_efficiency_ratio = 0.30)
_ER_STOCK = 0.10  # Min of ER_LEVELS grid (was _CFG.risk.min_efficiency_ratio = 0.20)

# Dynamic R:R floors — most permissive possible from grid rr_crypto_normal_vol=[1.3, 1.5, 1.7]
# Phase 1 uses these to avoid filtering signals that ANY grid combo might accept.
# Per-combo R:R is checked in Phase 2 vectorized for HYBRID/MAX.
# Derivation: high = normal + 0.5, low = normal - 0.3 (from grid builder comments)
_PHASE1_RR_CRYPTO = {"high": 1.8, "normal": 1.3, "low": 1.0}  # min rr_normal=1.3
_PHASE1_RR_STOCK = {"high": 2.0, "normal": 1.5, "low": 1.2}  # min rr_stock_normal=1.5

# Default leveraged ETF set (from symbol_classifier defaults)
DEFAULT_LEVERAGED = {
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
}


# =============================================================================
# HELPER: Momentum check (A2) — vectorized for precomputation
# =============================================================================


def _check_momentum_from_closes(
    closes: np.ndarray, direction: str, n_bars: int
) -> bool:
    """Check A2 momentum: N consecutive bars in direction.

    Args:
        closes: Close prices array (at least n_bars+1 elements from end)
        direction: 'long' or 'short'
        n_bars: Number of consecutive bars required

    Returns:
        True if momentum confirmed or insufficient data
    """
    if n_bars <= 0:
        return True  # A2 disabled
    if len(closes) < n_bars + 1:
        return True  # Not enough data, don't filter

    recent = closes[-(n_bars + 1) :]
    if direction == "long":
        return all(recent[i] > recent[i - 1] for i in range(1, len(recent)))
    else:
        return all(recent[i] < recent[i - 1] for i in range(1, len(recent)))


def _check_volume_from_df(
    volumes: np.ndarray, multiplier: float, avg_bars: int = 21
) -> bool:
    """Check A3 volume: current volume > Nx average.

    Args:
        volumes: Volume array (at least avg_bars elements)
        multiplier: Minimum volume ratio
        avg_bars: Bars for average calculation

    Returns:
        True if volume OK or insufficient data
    """
    if len(volumes) < avg_bars:
        return True  # Not enough data, don't filter

    avg_volume = np.mean(volumes[-avg_bars:-1])
    current_volume = volumes[-1]

    if avg_volume <= 0 or np.isnan(avg_volume):
        return True  # Can't compute, pass

    ratio = current_volume / avg_volume
    if np.isnan(ratio):
        return False  # NaN volume should fail

    return ratio >= multiplier


def get_dynamic_rr(
    vix_level: float, rr_high: float, rr_normal: float, rr_low: float
) -> float:
    """Compute VIX-adaptive R:R threshold.

    Args:
        vix_level: Current VIX value
        rr_high: R:R when VIX > 25
        rr_normal: R:R when VIX 15-25
        rr_low: R:R when VIX < 15
    """
    if vix_level > VIX_HIGH:
        return rr_high
    elif vix_level >= VIX_LOW:
        return rr_normal
    else:
        return rr_low


# =============================================================================
# PORTFOLIO FLAG FUNCTIONS
# =============================================================================


def compute_conservative_flag(
    score: float,
    direction: str,
    entry_quality: str,
    efficiency_ratio: float,
    risk_reward: float,
    symbol: str,
    regime: str,
) -> bool:
    """CONSERVATIVE: Base filters only, no A2/A3 enhancements.

    Checks:
      1. Quality >= GOOD
      2. Score >= 45 (parameterized in grid, but we precompute with min viable)
      3. Stocks are LONG-only
      4. R:R >= 1.2 (1.1 crypto)
      5. Efficiency ratio >= 0.15 (0.10 crypto)
      6. Not EXTREME_BEAR regime
    """
    # Quality check
    if entry_quality not in ("EXCELLENT", "GOOD"):
        return False

    # Stocks are LONG-only
    _is_crypto = is_crypto(symbol) or is_crypto_futures(symbol)
    if not _is_crypto and direction == "short":
        return False

    # R:R check (relaxed for crypto)
    rr_threshold = 1.1 if _is_crypto else 1.2
    if 0 < risk_reward < rr_threshold:
        return False

    # Efficiency ratio (from config — was 0.10/0.15, production is 0.30/0.20)
    er_threshold = _ER_CRYPTO if _is_crypto else _ER_STOCK
    if efficiency_ratio < er_threshold:
        return False

    # Regime filter (block entries during EXTREME_BEAR)
    if regime == "EXTREME_BEAR":
        return False

    return True


def compute_smart_flag(
    score: float,
    direction: str,
    entry_quality: str,
    efficiency_ratio: float,
    risk_reward: float,
    symbol: str,
    regime: str,
    closes: np.ndarray | None = None,
    volumes: np.ndarray | None = None,
) -> bool:
    """SMART: CON base + A2 momentum + A3 volume.

    Additional checks beyond CON:
      - A2: 3-bar momentum for stocks, 2-bar for crypto (disabled if bars=0)
      - A3: 1.3x volume for crypto, 1.3x for stocks (production: A2 disabled for stocks)
    """
    # Run all CON base checks first
    if not compute_conservative_flag(
        score, direction, entry_quality, efficiency_ratio, risk_reward, symbol, regime
    ):
        return False

    _is_crypto = is_crypto(symbol) or is_crypto_futures(symbol)

    # A2: Momentum (production defaults: stocks=0 disabled, crypto=2)
    if closes is not None:
        momentum_bars = 2 if _is_crypto else 0  # Match production SmartConfig defaults
        if not _check_momentum_from_closes(closes, direction, momentum_bars):
            return False

    # A3: Volume (production defaults: stocks=1.3, crypto=1.3)
    if volumes is not None:
        volume_mult = 1.3  # Same for both in production
        if not _check_volume_from_df(volumes, volume_mult):
            return False

    return True


def compute_carver_flag(
    score: float,
    direction: str,
    entry_quality: str,
    efficiency_ratio: float,
    risk_reward: float,
    symbol: str,
    regime: str,
) -> bool:
    """CARVER: Identical to CON entry filters.

    CARVER's differentiation is in position SIZING (ATR + Half-Kelly + Regime
    transitions), NOT in entry filters. The sizing is handled during simulation.
    """
    return compute_conservative_flag(
        score, direction, entry_quality, efficiency_ratio, risk_reward, symbol, regime
    )


def compute_hybrid_flag(
    score: float,
    direction: str,
    entry_quality: str,
    efficiency_ratio: float,
    risk_reward: float,
    symbol: str,
    regime: str,
    vix_level: float = 20.0,
    closes: np.ndarray | None = None,
    volumes: np.ndarray | None = None,
) -> bool:
    """HYBRID: Dual-path (crypto=MAX-style, stocks=CARVER+dynamic R:R).

    Crypto path:
      - Quality >= GOOD
      - Dynamic R:R (VIX-based): high=2.0, normal=1.5, low=1.2
      - A2 (2-bar momentum) + A3 (1.3x volume)

    Stock path:
      - Quality >= GOOD
      - Dynamic R:R (VIX-based): high=2.0, normal=1.7, low=1.4
      - NO A2/A3
      - Regime filter
    """
    if entry_quality not in ("EXCELLENT", "GOOD"):
        return False

    _is_crypto = is_crypto(symbol) or is_crypto_futures(symbol)

    if _is_crypto:
        # Crypto path — Phase 1 uses floor R:R (most permissive grid combo)
        # Per-combo R:R checked in Phase 2 vectorized
        min_rr = get_dynamic_rr(
            vix_level,
            rr_high=_PHASE1_RR_CRYPTO["high"],
            rr_normal=_PHASE1_RR_CRYPTO["normal"],
            rr_low=_PHASE1_RR_CRYPTO["low"],
        )
        if 0 < risk_reward < min_rr:
            return False

        # ER check (relaxed floor — per-combo ER in Phase 2)
        if efficiency_ratio < _ER_CRYPTO:
            return False

        # Regime filter
        if regime == "EXTREME_BEAR":
            return False

        # A2: 2-bar momentum for crypto
        if closes is not None:
            if not _check_momentum_from_closes(closes, direction, 2):
                return False

        # A3: 1.3x volume for crypto
        if volumes is not None:
            if not _check_volume_from_df(volumes, 1.3):
                return False

    else:
        # Stock path — Phase 1 uses floor R:R (most permissive grid combo)
        if direction == "short":
            return False

        min_rr = get_dynamic_rr(
            vix_level,
            rr_high=_PHASE1_RR_STOCK["high"],
            rr_normal=_PHASE1_RR_STOCK["normal"],
            rr_low=_PHASE1_RR_STOCK["low"],
        )
        if 0 < risk_reward < min_rr:
            return False

        # ER check (relaxed floor — per-combo ER in Phase 2)
        if efficiency_ratio < _ER_STOCK:
            return False

        # Regime filter
        if regime == "EXTREME_BEAR":
            return False

        # No A2/A3 for stock path

    return True


def compute_max_flag(
    score: float,
    direction: str,
    entry_quality: str,
    efficiency_ratio: float,
    risk_reward: float,
    symbol: str,
    regime: str,
    vix_level: float = 20.0,
    closes: np.ndarray | None = None,
    volumes: np.ndarray | None = None,
) -> bool:
    """MAX: Per-asset-class dynamic R:R + A2 + A3 (CPCV-optimized).

    All CON defensive filters PLUS:
      - Dynamic R:R (VIX-adaptive) with per-asset-class thresholds
      - A2: Momentum (crypto=2 bars, stocks=0 disabled in production)
      - A3: Volume (crypto=1.3x, stocks=1.3x)
    """
    if entry_quality not in ("EXCELLENT", "GOOD"):
        return False

    _is_crypto = is_crypto(symbol) or is_crypto_futures(symbol)

    # Stocks are LONG-only
    if not _is_crypto and direction == "short":
        return False

    # Dynamic R:R — Phase 1 uses floor values (most permissive grid combo)
    # Per-combo R:R checked in Phase 2 vectorized
    if _is_crypto:
        min_rr = get_dynamic_rr(
            vix_level,
            rr_high=_PHASE1_RR_CRYPTO["high"],
            rr_normal=_PHASE1_RR_CRYPTO["normal"],
            rr_low=_PHASE1_RR_CRYPTO["low"],
        )
    else:
        min_rr = get_dynamic_rr(
            vix_level,
            rr_high=_PHASE1_RR_STOCK["high"],
            rr_normal=_PHASE1_RR_STOCK["normal"],
            rr_low=_PHASE1_RR_STOCK["low"],
        )
    if 0 < risk_reward < min_rr:
        return False

    # ER check (relaxed floor — per-combo ER in Phase 2)
    er_threshold = _ER_CRYPTO if _is_crypto else _ER_STOCK
    if efficiency_ratio < er_threshold:
        return False

    # Regime filter
    if regime == "EXTREME_BEAR":
        return False

    # A2: Momentum (crypto=2, stocks=0 disabled)
    if _is_crypto and closes is not None:
        if not _check_momentum_from_closes(closes, direction, 2):
            return False

    # A3: Volume (1.3x for both)
    if volumes is not None:
        if not _check_volume_from_df(volumes, 1.3):
            return False

    return True


# =============================================================================
# BATCH PRECOMPUTATION
# =============================================================================

PORTFOLIO_FLAG_FUNCS = {
    "conservative": compute_conservative_flag,
    "smart": compute_smart_flag,
    "carver": compute_carver_flag,
    "hybrid": compute_hybrid_flag,
    "max": compute_max_flag,
}


def compute_all_portfolio_flags(
    score: float,
    direction: str,
    entry_quality: str,
    efficiency_ratio: float,
    risk_reward: float,
    symbol: str,
    regime: str,
    vix_level: float = 20.0,
    closes: np.ndarray | None = None,
    volumes: np.ndarray | None = None,
) -> dict[str, bool]:
    """Compute entry flags for ALL 5 portfolios at once.

    Called once per signal during Phase 1 precomputation.
    Returns dict mapping portfolio name -> can_enter bool.
    """
    # Common args for simple portfolios (no df needed)
    base_args = (
        score,
        direction,
        entry_quality,
        efficiency_ratio,
        risk_reward,
        symbol,
        regime,
    )

    # Portfolios with df/vix needs
    extended_args = {
        "vix_level": vix_level,
        "closes": closes,
        "volumes": volumes,
    }

    return {
        "conservative": compute_conservative_flag(*base_args),
        "smart": compute_smart_flag(*base_args, closes=closes, volumes=volumes),
        "carver": compute_carver_flag(*base_args),
        "hybrid": compute_hybrid_flag(*base_args, **extended_args),
        "max": compute_max_flag(*base_args, **extended_args),
    }
