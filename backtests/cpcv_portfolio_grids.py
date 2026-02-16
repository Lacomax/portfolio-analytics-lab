#!/usr/bin/env python3
"""
CPCV Multi-Portfolio Parameter Grids
=====================================
Defines per-portfolio parameter search spaces for the multi-portfolio CPCV optimizer.

Each portfolio has a tailored grid that only varies the parameters relevant to its
entry/exit strategy, keeping the combinatorial explosion manageable (~30K total).

Grid Design Rationale:
  - CONSERVATIVE: Simplest (base filters only) → smallest grid
  - SMART: CON base + A1 partial exit + A4 time exit
  - CARVER: CON base + Kelly sizing fraction
  - HYBRID: Dual-path (separate crypto/stock scores + dynamic R:R)
  - MAX: Per-asset-class everything (CPCV-optimized, largest grid)

Created: 2026-02-09
"""

from dataclasses import dataclass
from itertools import product

# ER (Efficiency Ratio) levels — single axis mapping to both crypto and stock thresholds
# Avoids 3x3=9x explosion by coupling crypto/stock ER into 3 directional levels
ER_LEVELS: list[tuple[float, float]] = [
    (0.15, 0.10),  # loose: crypto=0.15, stock=0.10
    (0.25, 0.20),  # medium: crypto=0.25, stock=0.20
    (0.35, 0.30),  # strict: crypto=0.35, stock=0.30
]
ER_LEVELS_QUICK: list[tuple[float, float]] = [(0.25, 0.20)]  # medium only


@dataclass
class MultiPortfolioParamSet:
    """Extended parameter set covering all portfolio-specific fields.

    Base fields (shared by all portfolios):
      - rr_ratio, min_score, trail_stock, trail_crypto, breakeven_pct, tiered_tier1_pct

    SMART/MAX extensions:
      - partial_exit_pct (A1), max_hold_hours (A4)
      - partial_exit_stock_pct (MAX per-asset-class partial exit)

    CARVER extension:
      - kelly_max_fraction (Half-Kelly cap)

    HYBRID/MAX extensions:
      - min_score_crypto, min_score_stock (separate thresholds)
      - rr_crypto_normal_vol (VIX-adaptive R:R for crypto)
      - rr_stock_normal_vol (VIX-adaptive R:R for stocks)
    """

    # --- Base params (all portfolios) ---
    rr_ratio: float = 2.0
    min_score: int = 45
    trail_stock: float = 2.0
    trail_crypto: float = 1.5
    breakeven_pct: float = 0.75
    tiered_tier1_pct: float = 1.5

    # --- SMART/MAX: Partial exit + time exit ---
    partial_exit_pct: float = 2.5  # A1 threshold (%)
    max_hold_hours: int = 48  # A4 stock time exit (hours)

    # --- MAX: Per-asset-class partial exit ---
    partial_exit_crypto_pct: float = 2.0
    partial_exit_stock_pct: float = 1.5

    # --- CARVER: Kelly fraction ---
    kelly_max_fraction: float = 0.10

    # --- HYBRID/MAX: Separate scores ---
    min_score_crypto: int = 45
    min_score_stock: int = 45

    # --- HYBRID/MAX: Dynamic R:R (VIX-adaptive) ---
    rr_crypto_normal_vol: float = 1.5  # VIX 15-25 crypto R:R
    rr_stock_normal_vol: float = 1.7  # VIX 15-25 stock R:R

    # --- Efficiency Ratio thresholds (Phase 2 filtering) ---
    er_crypto: float = 0.30  # ER threshold for crypto signals
    er_stock: float = 0.20  # ER threshold for stock signals

    def to_dict(self) -> dict:
        """Serialize for JSON output."""
        return {
            "rr_ratio": self.rr_ratio,
            "min_score": self.min_score,
            "trail_stock": self.trail_stock,
            "trail_crypto": self.trail_crypto,
            "breakeven_pct": self.breakeven_pct,
            "tiered_tier1_pct": self.tiered_tier1_pct,
            "partial_exit_pct": self.partial_exit_pct,
            "max_hold_hours": self.max_hold_hours,
            "partial_exit_crypto_pct": self.partial_exit_crypto_pct,
            "partial_exit_stock_pct": self.partial_exit_stock_pct,
            "kelly_max_fraction": self.kelly_max_fraction,
            "min_score_crypto": self.min_score_crypto,
            "min_score_stock": self.min_score_stock,
            "rr_crypto_normal_vol": self.rr_crypto_normal_vol,
            "rr_stock_normal_vol": self.rr_stock_normal_vol,
            "er_crypto": self.er_crypto,
            "er_stock": self.er_stock,
        }

    def __repr__(self) -> str:
        return (
            f"RR={self.rr_ratio} Score>={self.min_score} "
            f"Tr_S={self.trail_stock} Tr_C={self.trail_crypto} "
            f"BE={self.breakeven_pct}% T1={self.tiered_tier1_pct}% "
            f"ER_C={self.er_crypto} ER_S={self.er_stock}"
        )


# =============================================================================
# PORTFOLIO GRID DEFINITIONS
# =============================================================================

# Valid portfolio names (lowercase for internal use)
PORTFOLIO_NAMES = ["conservative", "smart", "carver", "hybrid", "max"]


def _build_conservative_grid(quick: bool = False) -> list[MultiPortfolioParamSet]:
    """CONSERVATIVE grid: base filters only, simplest portfolio.

    Full: 4 * 4 * 3 * 3 * 4 * 3 * 3(ER) = 5,184 combos
    Quick: 2 * 2 * 2 * 2 * 1 * 1 * 1 = 16 combos
    """
    if quick:
        values = {
            "rr_ratio": [1.5, 2.5],
            "min_score": [45, 55],
            "trail_stock": [1.5, 2.5],
            "trail_crypto": [1.0, 2.0],
            "breakeven_pct": [0.75],
            "tiered_tier1_pct": [1.5],
        }
        er_levels = ER_LEVELS_QUICK
    else:
        values = {
            "rr_ratio": [1.5, 2.0, 2.5, 3.0],
            "min_score": [40, 45, 50, 55],
            "trail_stock": [1.5, 2.0, 2.5],
            "trail_crypto": [1.0, 1.5, 2.0],
            "breakeven_pct": [0.5, 0.75, 1.0, 1.25],
            "tiered_tier1_pct": [1.0, 1.5, 2.0],
        }
        er_levels = ER_LEVELS

    grid = []
    for rr, score, ts, tc, be, t1, (er_c, er_s) in product(
        values["rr_ratio"],
        values["min_score"],
        values["trail_stock"],
        values["trail_crypto"],
        values["breakeven_pct"],
        values["tiered_tier1_pct"],
        er_levels,
    ):
        grid.append(
            MultiPortfolioParamSet(
                rr_ratio=rr,
                min_score=score,
                trail_stock=ts,
                trail_crypto=tc,
                breakeven_pct=be,
                tiered_tier1_pct=t1,
                er_crypto=er_c,
                er_stock=er_s,
            )
        )
    return grid


def _build_smart_grid(quick: bool = False) -> list[MultiPortfolioParamSet]:
    """SMART grid: CON base + A1 partial exit + A4 time exit.

    Full: 4 * 4 * 3 * 3 * 4 * 3 * 3 * 3(ER) = 15,552 combos
    Quick: 2 * 2 * 2 * 2 * 2 * 1 * 1 * 1 = 32 combos
    """
    if quick:
        values = {
            "rr_ratio": [1.5, 2.5],
            "min_score": [45, 55],
            "trail_stock": [1.5, 2.5],
            "trail_crypto": [1.0, 2.0],
            "partial_exit_pct": [1.5, 3.0],
            "breakeven_pct": [0.75],
            "max_hold_hours": [48],
        }
        er_levels = ER_LEVELS_QUICK
    else:
        values = {
            "rr_ratio": [1.5, 2.0, 2.5, 3.0],
            "min_score": [40, 45, 50, 55],
            "trail_stock": [1.5, 2.0, 2.5],
            "trail_crypto": [1.0, 1.5, 2.0],
            "partial_exit_pct": [1.5, 2.0, 2.5, 3.0],
            "breakeven_pct": [0.5, 0.75, 1.0],
            "max_hold_hours": [24, 36, 48],
        }
        er_levels = ER_LEVELS

    grid = []
    for rr, score, ts, tc, pe, be, mh, (er_c, er_s) in product(
        values["rr_ratio"],
        values["min_score"],
        values["trail_stock"],
        values["trail_crypto"],
        values["partial_exit_pct"],
        values["breakeven_pct"],
        values["max_hold_hours"],
        er_levels,
    ):
        grid.append(
            MultiPortfolioParamSet(
                rr_ratio=rr,
                min_score=score,
                trail_stock=ts,
                trail_crypto=tc,
                partial_exit_pct=pe,
                breakeven_pct=be,
                tiered_tier1_pct=1.5,  # Fixed for SMART
                max_hold_hours=mh,
                er_crypto=er_c,
                er_stock=er_s,
            )
        )
    return grid


def _build_carver_grid(quick: bool = False) -> list[MultiPortfolioParamSet]:
    """CARVER grid: CON base + Kelly ATR-risk sizing + partial exits.

    Full: 4 * 4 * 3 * 3 * 3 * 3 * 3 * 3(ER) = 11,664 combos
    Quick: 2 * 2 * 2 * 2 * 1 * 2 * 2 * 1 = 64 combos
    """
    if quick:
        values = {
            "rr_ratio": [1.5, 2.5],
            "min_score": [45, 55],
            "trail_stock": [1.5, 2.5],
            "trail_crypto": [1.0, 2.0],
            "breakeven_pct": [0.75],
            "kelly_max_fraction": [0.02, 0.10],
            "partial_exit_pct": [1.5, 3.0],
        }
        er_levels = ER_LEVELS_QUICK
    else:
        values = {
            "rr_ratio": [1.5, 2.0, 2.5, 3.0],
            "min_score": [40, 45, 50, 55],
            "trail_stock": [1.5, 2.0, 2.5],
            "trail_crypto": [1.0, 1.5, 2.0],
            "breakeven_pct": [0.5, 0.75, 1.0],
            "kelly_max_fraction": [0.02, 0.05, 0.10],
            "partial_exit_pct": [1.5, 2.5, 3.5],
        }
        er_levels = ER_LEVELS

    grid = []
    for rr, score, ts, tc, be, kf, pe, (er_c, er_s) in product(
        values["rr_ratio"],
        values["min_score"],
        values["trail_stock"],
        values["trail_crypto"],
        values["breakeven_pct"],
        values["kelly_max_fraction"],
        values["partial_exit_pct"],
        er_levels,
    ):
        grid.append(
            MultiPortfolioParamSet(
                rr_ratio=rr,
                min_score=score,
                trail_stock=ts,
                trail_crypto=tc,
                breakeven_pct=be,
                tiered_tier1_pct=1.5,  # Fixed for CARVER
                kelly_max_fraction=kf,
                partial_exit_pct=pe,
                er_crypto=er_c,
                er_stock=er_s,
            )
        )
    return grid


def _build_hybrid_grid(quick: bool = False) -> list[MultiPortfolioParamSet]:
    """HYBRID grid: Dual-path (crypto: dynamic R:R + A2/A3, stocks: CARVER + dynamic R:R).

    Full: 3 * 3 * 3 * 3 * 4 * 3 * 3 * 3(ER) = 8,748 combos
    Quick: 2 * 2 * 2 * 2 * 1 * 1 * 2 * 1 = 32 combos
    """
    if quick:
        values = {
            "min_score_crypto": [40, 50],
            "min_score_stock": [35, 45],
            "trail_stock": [1.5, 2.5],
            "trail_crypto": [1.0, 2.0],
            "breakeven_pct": [0.75],
            "tiered_tier1_pct": [1.5],
            "rr_crypto_normal_vol": [1.3, 1.7],
        }
        er_levels = ER_LEVELS_QUICK
    else:
        values = {
            "min_score_crypto": [40, 45, 50],
            "min_score_stock": [35, 40, 45],
            "trail_stock": [1.5, 2.0, 2.5],
            "trail_crypto": [1.0, 1.5, 2.0],
            "breakeven_pct": [0.5, 0.75, 1.0, 1.25],
            "tiered_tier1_pct": [1.0, 1.5, 2.0],
            "rr_crypto_normal_vol": [1.3, 1.5, 1.7],
        }
        er_levels = ER_LEVELS

    grid = []
    for sc, ss, ts, tc, be, t1, rr_cn, (er_c, er_s) in product(
        values["min_score_crypto"],
        values["min_score_stock"],
        values["trail_stock"],
        values["trail_crypto"],
        values["breakeven_pct"],
        values["tiered_tier1_pct"],
        values["rr_crypto_normal_vol"],
        er_levels,
    ):
        grid.append(
            MultiPortfolioParamSet(
                rr_ratio=2.0,  # Base R:R (overridden by dynamic for HYBRID)
                min_score=sc,  # Use crypto score as default
                min_score_crypto=sc,
                min_score_stock=ss,
                trail_stock=ts,
                trail_crypto=tc,
                breakeven_pct=be,
                tiered_tier1_pct=t1,
                rr_crypto_normal_vol=rr_cn,
                # Derived: high_vol = normal + 0.5, low_vol = normal - 0.3
                rr_stock_normal_vol=rr_cn + 0.2,  # Stocks slightly higher
                er_crypto=er_c,
                er_stock=er_s,
            )
        )
    return grid


def _build_max_grid(quick: bool = False) -> list[MultiPortfolioParamSet]:
    """MAX grid: Per-asset-class params for everything.

    Reduced from v1 (39,366 combos) to focus on high-impact params.
    Low trade counts per fold make large grids counterproductive —
    most combos are compared on <5 OOS trades (pure noise).

    Reductions from v1:
      - ER levels: 3 → 2 (remove middle, keep loose/strict contrast)
      - partial_exit_stock_pct: 3 → 1 (fixed at 1.5, low-impact param)

    Full: 3 * 3 * 3 * 3 * 3 * 3 * 2 * 3(R:R) * 2(ER) = 8,748 combos
    Quick: 2 * 2 * 2 * 2 * 2 * 2 * 1 * 2 * 1 = 128 combos
    """
    # ER levels: loose and strict only (skip medium to halve grid)
    er_levels_max: list[tuple[float, float]] = [
        (0.15, 0.10),  # loose
        (0.35, 0.30),  # strict
    ]

    if quick:
        values = {
            "min_score_crypto": [40, 50],
            "min_score_stock": [45, 55],
            "trail_stock": [2.0, 3.0],
            "trail_crypto": [1.0, 2.0],
            "breakeven_pct": [0.75],
            "partial_exit_crypto_pct": [1.5, 2.5],
            "tiered_tier1_pct": [1.5],
            "rr_crypto_normal_vol": [1.3, 1.7],
        }
        er_levels_used = ER_LEVELS_QUICK
    else:
        values = {
            "min_score_crypto": [40, 45, 50],
            "min_score_stock": [45, 50, 55],
            "trail_stock": [2.0, 2.5, 3.0],
            "trail_crypto": [1.0, 1.5, 2.0],
            "breakeven_pct": [0.75, 1.0, 1.25],
            "partial_exit_crypto_pct": [1.5, 2.0, 2.5],
            "tiered_tier1_pct": [1.5, 2.0],
            "rr_crypto_normal_vol": [1.3, 1.5, 1.7],
        }
        er_levels_used = er_levels_max

    grid = []
    for sc, ss, ts, tc, be, pec, t1, rr_cn, (er_c, er_s) in product(
        values["min_score_crypto"],
        values["min_score_stock"],
        values["trail_stock"],
        values["trail_crypto"],
        values["breakeven_pct"],
        values["partial_exit_crypto_pct"],
        values["tiered_tier1_pct"],
        values["rr_crypto_normal_vol"],
        er_levels_used,
    ):
        grid.append(
            MultiPortfolioParamSet(
                rr_ratio=2.0,  # Base (overridden by dynamic R:R)
                min_score=sc,
                min_score_crypto=sc,
                min_score_stock=ss,
                trail_stock=ts,
                trail_crypto=tc,
                breakeven_pct=be,
                tiered_tier1_pct=t1,
                partial_exit_crypto_pct=pec,
                partial_exit_stock_pct=1.5,  # Fixed (low-impact param)
                max_hold_hours=48,  # Fixed for MAX stocks
                rr_crypto_normal_vol=rr_cn,
                rr_stock_normal_vol=rr_cn + 0.2,  # Stocks slightly higher
                er_crypto=er_c,
                er_stock=er_s,
            )
        )
    return grid


# =============================================================================
# PUBLIC API
# =============================================================================


def get_grid(portfolio_name: str, quick: bool = False) -> list[MultiPortfolioParamSet]:
    """Factory: get parameter grid for a specific portfolio.

    Args:
        portfolio_name: One of 'conservative', 'smart', 'carver', 'hybrid', 'max'
        quick: Use reduced grid for smoke testing

    Returns:
        List of MultiPortfolioParamSet for that portfolio
    """
    name = portfolio_name.lower()
    builders = {
        "conservative": _build_conservative_grid,
        "smart": _build_smart_grid,
        "carver": _build_carver_grid,
        "hybrid": _build_hybrid_grid,
        "max": _build_max_grid,
    }

    if name not in builders:
        raise ValueError(
            f"Unknown portfolio: {portfolio_name}. Valid: {', '.join(builders.keys())}"
        )

    return builders[name](quick=quick)


def get_all_grid_sizes(quick: bool = False) -> dict[str, int]:
    """Get grid sizes for all portfolios (for reporting)."""
    return {name: len(get_grid(name, quick=quick)) for name in PORTFOLIO_NAMES}
