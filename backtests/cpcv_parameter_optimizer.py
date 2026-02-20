#!/usr/bin/env python3
"""
CPCV Parameter Optimizer
========================
Finds optimal trading parameters using Combinatorial Purged Cross-Validation
(CPCV) as described by Marcos Lopez de Prado.

Unlike simple grid search which overfits to in-sample data, CPCV evaluates
parameters on truly out-of-sample data across multiple combinatorial paths,
ensuring robust parameter selection.

Method:
  - N=5 folds, k=1 test fold -> C(5,1) = 5 train/test paths
  - Purge window between train/test to prevent information leakage
  - Embargo period after test fold to prevent look-ahead bias
  - For each parameter combination, ALL 5 CPCV paths are evaluated
  - Only OOS (out-of-sample) metrics are reported for ranking
  - Overfitting detection: flag if IS Sharpe / OOS Sharpe > 2.0

Parameters Optimized:
  - R:R ratio (target ATR / stop ATR): [1.5, 2.0, 2.5, 3.0]
  - Min score threshold: [40, 45, 50, 55, 60, 70]
  - Trailing stop ATR multiplier (stocks): [1.5, 2.0, 2.5]
  - Trailing stop ATR multiplier (crypto): [1.0, 1.5, 2.0]
  - Partial exit percentage (A1): [1.5, 2.0, 2.5, 3.0]
  - Breakeven percentage (NEW): [0.5, 0.75, 1.0, 1.25]
  - Tiered trailing Tier1 threshold (NEW): [1.0, 1.5, 2.0]

V4 Parity (2026-02-03):
  This optimizer now uses the SAME entry filters and exit logic as paper_trader_v4.py:

  ENTRY FILTERS (from src/core/entry_filters.py):
  - Position limits: max 10 total, max 2 crypto, max 2 US stocks, max 7 international
  - R:R filter: min 1.2 for stocks, min 1.1 for crypto
  - Efficiency ratio: min 0.2 for stocks, min 0.1 for crypto (Perry Kaufman)
  - Sector concentration: max 2 per sector
  - Leveraged ETF limit: max 1

  EXIT LOGIC (from src/core/exit_engine.py):
  - Tiered trailing: Tier1 at +1.5% -> 1.0x ATR, Tier2 at +3.0% -> 0.75x ATR
  - Breakeven: parameterized (0.5% - 1.25%), approximates dynamic breakeven
  - Time exit: crypto auto-exits after 24 hours
  - Target/Stop: parameterized R:R with 2x ATR stop

  POSITION SIZING (from src/core/position_sizer.py):
  - Equity-based: 20% of CURRENT equity (not fixed $2000)
  - Each parameter combination tracks its own portfolio state (equity, position counts)

  ATR MULTIPLIERS (matches production):
  - Stocks: 2.0x ATR trailing
  - Crypto: 1.5x ATR trailing
  - Leveraged ETFs: 3.0x ATR trailing

  IMPORTANT: The PortfolioState class tracks portfolio state per-parameter combination
  during simulation. This ensures position limits and equity-based sizing work correctly.
  Each parameter combination maintains its own independent portfolio state.

  NOTE: The --legacy flag uses the old simulation method WITHOUT full V4 parity.
  Use the default batch simulation for V4-accurate results.

Usage:
    python backtests/cpcv_parameter_optimizer.py
    python backtests/cpcv_parameter_optimizer.py --quick     # Reduced grid
    python backtests/cpcv_parameter_optimizer.py --workers 4  # Parallel workers

Created: 2026-01-26
Updated: 2026-02-03 (V4 parity)
"""

import argparse
import json
import logging
import os
import time
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path

# M6 FIX: Filter only relevant warning categories instead of suppressing all
warnings.filterwarnings("ignore", category=FutureWarning, module="yfinance")
warnings.filterwarnings("ignore", category=UserWarning, module="pandas")
warnings.filterwarnings("ignore", category=DeprecationWarning, module="yfinance")

# Setup path
ROOT = Path(__file__).resolve().parent.parent
import numpy as np
import pandas as pd
import yfinance as yf

# GPU acceleration: CuPy is a drop-in numpy replacement that runs on NVIDIA GPU.
# LAZY INIT: importing cupy creates a CUDA context (~200 MB per process).
# With 14 ProcessPoolExecutor workers, that's 3 GB of wasted GPU/host memory.
# Defer import until actually needed — fused CUDA kernel in gpu_kernels.py.
GPU_AVAILABLE = False
GPU_MIN_ACTIVE = 48  # Below this, kernel launch overhead > numpy computation
cp = np  # Fallback: use numpy as "cupy"


def _init_gpu() -> bool:
    """Lazy GPU initialization. Call before using CuPy operations."""
    global GPU_AVAILABLE, cp
    if GPU_AVAILABLE:
        return True
    try:
        import cupy as _cp

        cp = _cp
        GPU_AVAILABLE = True
        return True
    except ImportError:
        return False


from src.core.commission import CommissionSchedule, calculate_commission
from src.core.constants import SECTOR_MAP
from src.core.symbol_registry import (
    CORRELATED_PAIRS,
    is_asian,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_leveraged_etf,
    is_us_stock,
)

# src/core imports for parity with paper_trader_v4
from src.core.trading_config import TradingConfig
from src.core.types import Trade
from src.indicators.core import atr as calculate_atr
from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# LOGGING
# =============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("cpcv_opt")

# Suppress noisy loggers
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("peewee").setLevel(logging.CRITICAL)

# =============================================================================
# CONSTANTS (from src/core/trading_config for parity with V4)
# =============================================================================
# Load config once at module level
_CONFIG = TradingConfig.from_config_yaml()
_COMMISSION_SCHEDULE = CommissionSchedule.from_production()

# Trading parameters from config
INITIAL_CAPITAL = 10_000.0
# POSITION_SIZE_PCT is stored as percentage (20.0 = 20%), convert to decimal (0.20)
POSITION_SIZE_PCT = _CONFIG.positions.max_position_pct / 100.0
BREAKEVEN_PCT = (
    _CONFIG.exit.breakeven_pct / 100.0
)  # Config is %, convert to fraction (0.0075)
# NOTE: Standard mode processes symbols independently (per-symbol simulation).
# This means it CANNOT enforce cross-symbol features:
#   - Intra-cycle correlation blocking (BTC+ETH entering same bar)
#   - Cross-symbol position limits (shared portfolio state)
#   - Cross-symbol circuit breakers (daily loss across all symbols)
# For production-accurate results, use --staged mode which runs the unified
# engine with full cross-symbol state tracking.
SIGNAL_EVERY_N = (
    6  # Signal every 6 bars for speed (configurable via set_signal_every_n)
)
MIN_BARS_SIGNAL = 50  # Minimum bars for indicators


def set_signal_every_n(n: int) -> None:
    """Override SIGNAL_EVERY_N at runtime (e.g., from CLI --signal-every-n).

    Must be called before precompute_fold_signals() to take effect.
    """
    global SIGNAL_EVERY_N
    SIGNAL_EVERY_N = max(1, n)


STOP_ATR_MULT = 2.0  # Fixed stop at 2x ATR (standard across all portfolios)

# Commission: using calculate_commission() from src/core for V4 parity
# These legacy constants are only for reference (actual calculation via calculate_commission)
COMMISSION_CRYPTO_PCT = _CONFIG.commissions.crypto.rate_pct  # 0.14%
COMMISSION_STOCK_PER_SHARE = _CONFIG.commissions.stocks.per_share  # $0.005/share
COMMISSION_STOCK_MIN = _CONFIG.commissions.stocks.min_usd  # $1.00
COMMISSION_STOCK_MAX_PCT = _CONFIG.commissions.stocks.max_pct  # 1%
SPREAD_PCT_STOCK = _CONFIG.commissions.stocks.spread_pct  # 0.01%
SLIPPAGE_PCT_STOCK = _CONFIG.commissions.stocks.slippage_pct  # 0.01%

# CPCV settings
N_FOLDS = 5
PURGE_CRYPTO_BARS = 6  # 6 bars of 4H = 1 day
EMBARGO_CRYPTO_BARS = 3  # Half day
PURGE_STOCK_BARS = 24  # 24 bars of 1H = 1 day
EMBARGO_STOCK_BARS = 12  # Half day

# Tiered trailing from config (config already in %, CPCV uses %)
TIERED_TIER1_PCT = _CONFIG.exit.tier1_profit_pct  # 1.5 (%)
TIERED_TIER1_MULT = _CONFIG.exit.tier1_multiplier  # 1.0
TIERED_TIER2_PCT = _CONFIG.exit.tier2_profit_pct  # 3.0 (%)
TIERED_TIER2_MULT = _CONFIG.exit.tier2_multiplier  # 0.75

# =============================================================================
# V4 PARITY: Position limits and filters (from src/core/entry_filters.py)
# =============================================================================
# Position limits (V4 parity - same as production)
MAX_TOTAL_POSITIONS = _CONFIG.positions.max_total  # 10
MAX_CRYPTO_POSITIONS = _CONFIG.positions.max_crypto  # 2
MAX_US_STOCK_POSITIONS = _CONFIG.positions.max_us_stocks  # 2
MAX_INTERNATIONAL_POSITIONS = _CONFIG.positions.max_international  # 7
MAX_STOCKS_TOTAL = _CONFIG.positions.max_stocks  # 9
MAX_PER_SECTOR = _CONFIG.sector_limits.max_per_sector  # 2
MAX_LEVERAGED = _CONFIG.sector_limits.max_leveraged  # 1

# Entry filter thresholds (V4 parity)
MIN_RR_RATIO_STOCK = _CONFIG.risk.min_risk_reward  # 1.2
MIN_RR_RATIO_CRYPTO = _CONFIG.crypto.min_rr_ratio  # 1.1
MIN_EFFICIENCY_RATIO_STOCK = _CONFIG.risk.min_efficiency_ratio  # 0.2
MIN_EFFICIENCY_RATIO_CRYPTO = _CONFIG.crypto.min_efficiency_ratio  # 0.10

# VIX thresholds for dynamic R:R (HYBRID/MAX Phase 2 vectorized check)
VIX_HIGH = _CONFIG.vix.rr_high  # 25.0
VIX_LOW = _CONFIG.vix.rr_low  # 15.0

# Time exit thresholds (V4 parity)
CRYPTO_MAX_HOLD_HOURS = _CONFIG.crypto.max_hold_hours  # 24 hours
CRYPTO_HOURS_PER_BAR = 4  # 4H bars for crypto

# Dynamic breakeven (V4 parity)
BREAKEVEN_BUFFER_MULTIPLIER = _CONFIG.exit.breakeven_buffer_multiplier  # 1.2
BREAKEVEN_CEILING_PCT = _CONFIG.exit.breakeven_ceiling_pct  # 2.0

# SMART/HYBRID time exit: only exit if profit below this % (v3.53.0 parity)
_SMART_TIME_EXIT_MIN_PROFIT = _CONFIG.smart.time_exit_min_profit_pct  # 1.0

# SECTOR_MAP imported from src.core.constants (merged superset of all files)

# Symbols for optimization (expanded for robustness)
# Crypto: 8 symbols — IB-tradeable only (Layer1 + DeFi)
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",  # Major (from original)
    "AVAX-USD",
    "LINK-USD",  # DeFi
    "ADA-USD",
    "DOGE-USD",  # Meme (IB-tradeable)
    "SUI-USD",  # Layer1 (IB-tradeable)
]

# Stocks: 14 symbols (6 US + 8 European) - ALL LONG-only
STOCK_SYMBOLS = [
    # US stocks (1h) - from validated watchlist
    "NVDA",
    "AAPL",
    "MRNA",
    "UPST",
    "QBTS",
    "GE",
    # European stocks (4h) - from validated watchlist
    "BA.L",
    "TEF.MC",
    "RIO.L",
    "RR.L",
    "HSBA.L",
    "SAN.MC",
    "AZN.L",
    "INGA.AS",
]

# Data periods and intervals
CRYPTO_INTERVAL = "4h"
STOCK_INTERVAL = "1h"
DATA_MONTHS = 12

# =============================================================================
# PARAMETER GRID
# =============================================================================


@dataclass
class ParamSet:
    """A single parameter combination to evaluate."""

    rr_ratio: float  # target = rr_ratio * STOP_ATR_MULT (i.e., target ATR mult)
    min_score: int  # Minimum absolute signal score
    trail_stock: float  # Trailing stop ATR multiplier for stocks
    trail_crypto: float  # Trailing stop ATR multiplier for crypto
    partial_exit_pct: float  # A1 partial exit threshold (%)
    breakeven_pct: float = 0.75  # Move stop to breakeven at this profit % (NEW)
    tiered_tier1_pct: float = 1.5  # Tier1 trailing tightening threshold % (NEW)

    @property
    def target_atr_mult(self) -> float:
        return self.rr_ratio * STOP_ATR_MULT

    def __repr__(self) -> str:
        return (
            f"RR={self.rr_ratio} Score>={self.min_score} "
            f"Trail_S={self.trail_stock} Trail_C={self.trail_crypto} "
            f"PE={self.partial_exit_pct}% BE={self.breakeven_pct}% "
            f"T1={self.tiered_tier1_pct}%"
        )


def build_param_grid(quick: bool = False, extended: bool = True) -> list[ParamSet]:
    """Build the full or reduced parameter grid.

    Args:
        quick: Use reduced grid for testing (32 combos)
        extended: Include new parameters (breakeven, tiered). Default True.
                  Set to False to replicate original 864-combo grid.
    """
    if quick:
        rr_ratios = [1.5, 2.5]
        min_scores = [40, 55]
        trail_stocks = [1.5, 2.5]
        trail_cryptos = [1.0, 2.0]
        partial_exits = [1.5, 3.0]
        breakevens = [0.75]  # Keep default for quick mode
        tiered_t1s = [1.5]  # Keep default for quick mode
    elif extended:
        # EXTENDED GRID: 4 * 6 * 3 * 3 * 4 * 4 * 3 = 10,368 combinations
        rr_ratios = [1.5, 2.0, 2.5, 3.0]
        min_scores = [40, 45, 50, 55, 60, 70]
        trail_stocks = [1.5, 2.0, 2.5]
        trail_cryptos = [1.0, 1.5, 2.0]
        partial_exits = [1.5, 2.0, 2.5, 3.0]
        breakevens = [0.5, 0.75, 1.0, 1.25]  # NEW: 4 values
        tiered_t1s = [1.0, 1.5, 2.0]  # NEW: 3 values
    else:
        # ORIGINAL GRID: 4 * 6 * 3 * 3 * 4 = 864 combinations
        rr_ratios = [1.5, 2.0, 2.5, 3.0]
        min_scores = [40, 45, 50, 55, 60, 70]
        trail_stocks = [1.5, 2.0, 2.5]
        trail_cryptos = [1.0, 1.5, 2.0]
        partial_exits = [1.5, 2.0, 2.5, 3.0]
        breakevens = [0.75]  # Fixed at default
        tiered_t1s = [1.5]  # Fixed at default

    grid = []
    for rr, score, ts, tc, pe, be, t1 in product(
        rr_ratios,
        min_scores,
        trail_stocks,
        trail_cryptos,
        partial_exits,
        breakevens,
        tiered_t1s,
    ):
        grid.append(
            ParamSet(
                rr_ratio=rr,
                min_score=score,
                trail_stock=ts,
                trail_crypto=tc,
                partial_exit_pct=pe,
                breakeven_pct=be,
                tiered_tier1_pct=t1,
            )
        )
    return grid


# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class PrecomputedSignal:
    """A signal pre-computed for one bar (parameter-independent).

    V4 Parity: Added efficiency_ratio and risk_reward for entry filter checks.
    Multi-Portfolio: Added portfolio_flags and vix_level for per-portfolio CPCV.
    """

    bar_index: int
    score: float  # abs(signal.score)
    entry_quality: str  # 'EXCELLENT' or 'GOOD' (pre-filtered)
    direction: str  # 'long' or 'short'
    regime_blocked: bool = False  # True if VIX > panic (EXTREME_BEAR)
    calendar_blocked: bool = False  # True if stock on weekend
    # V4 parity: Entry filter fields
    efficiency_ratio: float = 0.5  # Perry Kaufman ER (0-1, higher = trendier)
    risk_reward: float = 2.0  # R:R ratio from signal
    # Multi-portfolio CPCV: precomputed per-portfolio entry flags
    portfolio_flags: dict[str, bool] = field(default_factory=dict)
    vix_level: float = 20.0  # VIX at signal time (for dynamic R:R)
    # Volatility-adaptive stop multiplier (v3.53.0 production parity)
    stop_atr_mult: float = 2.0  # HIGH=2.5, NORMAL=2.0, LOW=1.5


@dataclass
class PrecomputedFold:
    """All pre-computed data for one (symbol, fold) combination."""

    symbol: str
    is_crypto: bool
    closes: np.ndarray  # float64
    highs: np.ndarray  # float64
    lows: np.ndarray  # float64
    atr_values: np.ndarray  # float64
    signals: list[PrecomputedSignal]
    volumes: np.ndarray | None = None  # float64, for A3 volume checks
    fx_rate: float = (
        1.0  # Local currency → USD (v3.53.0: fixes ~100x sizing for GBp stocks)
    )


@dataclass
class PortfolioState:
    """
    V4 Parity: Track portfolio state for position limit checks during simulation.

    This replicates the PortfolioSnapshot concept from src/core/types.py but
    is mutable for backtest purposes.
    """

    equity: float = INITIAL_CAPITAL
    num_positions: int = 0
    num_crypto: int = 0
    num_stocks: int = 0
    num_us_stocks: int = 0
    num_international: int = 0
    num_leveraged: int = 0
    num_futures: int = 0
    num_forex: int = 0
    wins: int = 0
    losses: int = 0
    total_win_pnl: float = 0.0
    total_loss_pnl: float = 0.0
    open_symbols: list[str] = field(default_factory=list)
    sector_counts: dict[str, int] = field(default_factory=dict)

    def can_open_position(self, symbol: str) -> tuple[bool, str]:
        """
        Check if we can open a new position (V4 parity with entry_filters.py).

        Returns:
            (can_enter, rejection_reason)
        """
        # Already have position
        if symbol in self.open_symbols:
            return False, "Already have position"

        # Max total positions (European symbols get +1 slot)
        max_pos = (
            MAX_TOTAL_POSITIONS + 1 if is_european(symbol) else MAX_TOTAL_POSITIONS
        )
        if self.num_positions >= max_pos:
            return False, "Max positions reached"

        # Crypto limit (spot + crypto futures share same pool)
        _is_crypto_pool = is_crypto(symbol) or is_crypto_futures(symbol)
        if _is_crypto_pool and self.num_crypto >= MAX_CRYPTO_POSITIONS:
            return False, f"Max crypto positions ({MAX_CRYPTO_POSITIONS})"

        # Futures limit (separate pool from stocks)
        _is_futures_non_crypto = is_futures(symbol) and not is_crypto_futures(symbol)
        if _is_futures_non_crypto:
            max_futures = getattr(_CONFIG.positions, "max_futures", 4)
            if self.num_futures >= max_futures:
                return False, f"Max futures positions ({max_futures})"

        # Forex limit (separate pool)
        if is_forex(symbol):
            max_forex = getattr(_CONFIG.positions, "max_forex", 3)
            if self.num_forex >= max_forex:
                return False, f"Max forex positions ({max_forex})"

        # US stocks limit
        if is_us_stock(symbol) and self.num_us_stocks >= MAX_US_STOCK_POSITIONS:
            return False, f"Max US stock positions ({MAX_US_STOCK_POSITIONS})"

        # International limit
        if is_european(symbol) or is_asian(symbol) or is_emerging(symbol):
            if self.num_international >= MAX_INTERNATIONAL_POSITIONS:
                return (
                    False,
                    f"Max international positions ({MAX_INTERNATIONAL_POSITIONS})",
                )

        # Total stock limit (excludes crypto, futures, forex)
        _is_stock = (
            not is_crypto(symbol)
            and not is_crypto_futures(symbol)
            and not is_futures(symbol)
            and not is_forex(symbol)
            and not is_leveraged_etf(symbol, _CONFIG.leveraged_etfs)
        )
        if _is_stock and self.num_stocks >= MAX_STOCKS_TOTAL:
            return False, "Max total stock positions"

        # Leveraged ETF limit
        if is_leveraged_etf(symbol, _CONFIG.leveraged_etfs):
            if self.num_leveraged >= MAX_LEVERAGED:
                return False, f"Max leveraged ETF positions ({MAX_LEVERAGED})"

        # Sector concentration limit
        sector = SECTOR_MAP.get(symbol)
        if sector and self.sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
            return False, f"Max {sector} positions ({MAX_PER_SECTOR})"

        # Correlation blocking (v3.53.0): block CORRELATED_PAIRS (BTC+ETH, MES+MNQ, etc.)
        correlated = CORRELATED_PAIRS.get(symbol, set())
        for open_sym in self.open_symbols:
            if open_sym in correlated:
                return False, f"Correlated with {open_sym}"

        return True, "OK"

    def open_position(self, symbol: str) -> None:
        """Record opening a position."""
        self.open_symbols.append(symbol)
        self.num_positions += 1

        if is_crypto(symbol) or is_crypto_futures(symbol):
            self.num_crypto += 1
        elif is_futures(symbol):
            self.num_futures += 1
        elif is_forex(symbol):
            self.num_forex += 1
        elif is_leveraged_etf(symbol, _CONFIG.leveraged_etfs):
            self.num_leveraged += 1
        else:
            self.num_stocks += 1
            if is_us_stock(symbol):
                self.num_us_stocks += 1
            elif is_european(symbol) or is_asian(symbol) or is_emerging(symbol):
                self.num_international += 1

        # Update sector count
        sector = SECTOR_MAP.get(symbol)
        if sector:
            self.sector_counts[sector] = self.sector_counts.get(sector, 0) + 1

    def close_position(self, symbol: str, pnl: float) -> None:
        """Record closing a position and update equity."""
        if symbol in self.open_symbols:
            self.open_symbols.remove(symbol)
            self.num_positions -= 1

            if is_crypto(symbol) or is_crypto_futures(symbol):
                self.num_crypto -= 1
            elif is_futures(symbol):
                self.num_futures -= 1
            elif is_forex(symbol):
                self.num_forex -= 1
            elif is_leveraged_etf(symbol, _CONFIG.leveraged_etfs):
                self.num_leveraged -= 1
            else:
                self.num_stocks -= 1
                if is_us_stock(symbol):
                    self.num_us_stocks -= 1
                elif is_european(symbol) or is_asian(symbol) or is_emerging(symbol):
                    self.num_international -= 1

            # Update sector count
            sector = SECTOR_MAP.get(symbol)
            if sector and self.sector_counts.get(sector, 0) > 0:
                self.sector_counts[sector] -= 1

        # Update equity and win/loss tracking
        self.equity += pnl
        if pnl > 0:
            self.wins += 1
            self.total_win_pnl += pnl
        else:
            self.losses += 1
            self.total_loss_pnl += pnl

    def reset(self) -> None:
        """Reset portfolio state for a new fold."""
        self.equity = INITIAL_CAPITAL
        self.num_positions = 0
        self.num_crypto = 0
        self.num_stocks = 0
        self.num_us_stocks = 0
        self.num_international = 0
        self.num_leveraged = 0
        self.num_futures = 0
        self.num_forex = 0
        self.wins = 0
        self.losses = 0
        self.total_win_pnl = 0.0
        self.total_loss_pnl = 0.0
        self.open_symbols = []
        self.sector_counts = {}


@dataclass(slots=True)
class FoldResult:
    """Result from a single CPCV fold."""

    fold_id: int
    sharpe: float = 0.0
    profit_factor: float = 0.0
    win_rate: float = 0.0
    max_drawdown: float = 0.0
    net_pnl: float = 0.0
    trade_count: int = 0
    # Sufficient statistics for path-level pooled aggregation
    sum_ret: float = 0.0  # sum(pnl_pct) across trades
    sum_ret_sq: float = 0.0  # sum(pnl_pct^2) across trades
    gross_profit: float = 0.0  # sum of winning trade PnL
    gross_loss: float = 0.0  # abs(sum of losing trade PnL)
    win_count: int = 0


@dataclass
class ParamResult:
    """Aggregated result for a parameter combination."""

    params: ParamSet
    asset_class: str  # 'crypto', 'stock', or 'combined'
    oos_sharpe: float = 0.0
    oos_sharpe_std: float = 0.0
    oos_pf: float = 0.0
    oos_wr: float = 0.0
    oos_max_dd: float = 0.0
    oos_total_trades: int = 0
    oos_net_pnl: float = 0.0  # Total OOS P&L across all paths
    is_sharpe: float = 0.0  # In-sample Sharpe for overfitting detection
    overfitting_ratio: float = 0.0  # IS/OOS Sharpe ratio
    is_overfit: bool = False
    fold_results: list[FoldResult] = field(default_factory=list)

    @property
    def consistency(self) -> float:
        """Fraction of folds with positive net P&L (profitability-based)."""
        if not self.fold_results:
            return 0.0
        profitable = sum(1 for f in self.fold_results if f.net_pnl > 0)
        return profitable / len(self.fold_results)


# =============================================================================
# V4 PARITY: Entry Filter Functions (from src/core/entry_filters.py)
# =============================================================================


def check_risk_reward(signal: PrecomputedSignal, symbol: str) -> tuple[bool, str]:
    """
    V4 Parity: Check Risk:Reward ratio meets minimum.

    Uses relaxed threshold for crypto (same as src/core/entry_filters.py).
    """
    rr = signal.risk_reward
    is_c = is_crypto(symbol)
    threshold = MIN_RR_RATIO_CRYPTO if is_c else MIN_RR_RATIO_STOCK

    if rr > 0 and rr < threshold:
        return False, f"Poor R:R ({rr:.2f} < {threshold})"
    return True, "OK"


def check_efficiency_ratio(signal: PrecomputedSignal, symbol: str) -> tuple[bool, str]:
    """
    V4 Parity: Check Perry Kaufman Efficiency Ratio (skip choppy markets).

    Same logic as src/core/entry_filters.py.
    """
    er = signal.efficiency_ratio
    is_c = is_crypto(symbol)
    threshold = MIN_EFFICIENCY_RATIO_CRYPTO if is_c else MIN_EFFICIENCY_RATIO_STOCK

    if er < threshold:
        return False, f"Choppy market (ER={er:.2f} < {threshold})"
    return True, "OK"


def calculate_dynamic_breakeven_pct(
    shares: float,
    entry_price: float,
    symbol: str,
    base_breakeven_pct: float,
) -> float:
    """
    V4 Parity: Calculate minimum profit % needed to cover round-trip costs.

    Same logic as src/core/exit_engine._calculate_dynamic_breakeven_pct().
    """
    if entry_price <= 0 or shares <= 0:
        return base_breakeven_pct

    value = shares * entry_price
    if value <= 0:
        return base_breakeven_pct

    # Round-trip commission
    entry_cost = _calc_comm(shares, entry_price, symbol)
    exit_cost = entry_cost  # Approximate
    total_cost = entry_cost + exit_cost

    # Convert to percentage
    cost_pct = (total_cost / value) * 100

    # Apply buffer and cap
    dynamic = cost_pct * BREAKEVEN_BUFFER_MULTIPLIER
    return max(base_breakeven_pct, min(dynamic, BREAKEVEN_CEILING_PCT))


def should_time_exit_crypto(entry_bar: int, current_bar: int) -> bool:
    """
    V4 Parity: Check if crypto position has exceeded max hold time (24h).

    Same logic as src/core/exit_engine._check_time_exit().
    """
    bars_held = current_bar - entry_bar
    approx_hours = bars_held * CRYPTO_HOURS_PER_BAR
    return approx_hours >= CRYPTO_MAX_HOLD_HOURS


# =============================================================================
# TRADE SIMULATOR (Parameterized)
# =============================================================================


class ParameterizedSimulator:
    """
    Simulates trades using parameterized entry/exit rules.

    Unlike the fixed TradeSimulator in cpcv_us_stock_selector.py, this
    version accepts a ParamSet to vary R:R, score thresholds, trailing
    stops, and partial exit levels.
    """

    def __init__(self):
        self.scorer = UnifiedSignalScorer()

    def _calc_commission(self, shares: float, price: float, symbol: str) -> float:
        """Calculate commission using src/core/commission for V4 parity."""
        return calculate_commission(
            shares=shares,
            price=price,
            symbol=symbol,
            schedule=_COMMISSION_SCHEDULE,
            leveraged_set=_CONFIG.leveraged_etfs,
        )

    def simulate(
        self, df: pd.DataFrame, symbol: str, params: ParamSet, is_crypto: bool
    ) -> list[Trade]:
        """
        Simulate trades on a DataFrame with given parameters.

        NOTE: This is the LEGACY simulation method, used with --legacy flag.
        It does NOT have full V4 parity (no position limits, fixed position sizing).
        For V4-accurate results, use the default batch_simulate_entries() path.

        Args:
            df: OHLCV DataFrame
            symbol: Ticker symbol
            params: Parameter combination to test
            is_crypto: True if crypto symbol

        Returns:
            List of completed Trade objects
        """
        if len(df) < MIN_BARS_SIGNAL + 10:
            return []

        trades = []
        closes = df["Close"].values
        highs = df["High"].values
        lows = df["Low"].values

        # Precompute ATR
        atr_values = calculate_atr(highs, lows, closes, period=14)

        trail_mult = params.trail_crypto if is_crypto else params.trail_stock

        # Use unified commission calculator from src/core
        def calc_commission(shares, price):
            return self._calc_commission(shares, price, symbol)

        i = MIN_BARS_SIGNAL
        while i < len(df) - 1:
            # Signal every N bars for speed
            if (i - MIN_BARS_SIGNAL) % SIGNAL_EVERY_N != 0:
                i += 1
                continue

            # Generate signal
            signal_df = df.iloc[: i + 1]
            try:
                signal = self.scorer.generate_signal(signal_df, symbol)
            except Exception:
                i += SIGNAL_EVERY_N
                continue

            if signal is None:
                i += SIGNAL_EVERY_N
                continue

            # Entry filter: quality + parameterized score threshold
            if signal.entry_quality not in ("EXCELLENT", "GOOD"):
                i += SIGNAL_EVERY_N
                continue
            if abs(signal.score) < params.min_score:
                i += SIGNAL_EVERY_N
                continue

            direction = "long" if signal.score > 0 else "short"
            entry_price = closes[i]
            if entry_price <= 0 or np.isnan(entry_price):
                i += SIGNAL_EVERY_N
                continue

            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else None
            )
            if atr_val is None or atr_val <= 0:
                i += SIGNAL_EVERY_N
                continue

            # Position sizing
            position_value = INITIAL_CAPITAL * POSITION_SIZE_PCT
            shares = position_value / entry_price
            if shares <= 0:
                i += SIGNAL_EVERY_N
                continue

            # Parameterized stops and targets
            if direction == "long":
                stop_loss = entry_price - STOP_ATR_MULT * atr_val
                target = entry_price + params.target_atr_mult * atr_val
            else:
                stop_loss = entry_price + STOP_ATR_MULT * atr_val
                target = entry_price - params.target_atr_mult * atr_val

            entry_comm = calc_commission(shares, entry_price)

            # Walk forward to find exit
            trailing_stop = 0.0
            at_breakeven = False
            high_water = entry_price
            exit_price = None
            exit_reason = None
            exit_bar = None
            partial_done = False
            remaining_shares = shares

            for j in range(i + 1, len(df)):
                price = closes[j]
                bar_high = highs[j]
                bar_low = lows[j]
                current_atr = (
                    atr_values[j]
                    if j < len(atr_values) and not np.isnan(atr_values[j])
                    else atr_val
                )

                if direction == "long":
                    high_water = max(high_water, bar_high)
                    pnl_pct = (price - entry_price) / entry_price

                    # A1: Partial exit at parameterized threshold
                    if not partial_done and pnl_pct * 100 >= params.partial_exit_pct:
                        partial_done = True
                        # Record the partial exit as half the shares at current price
                        half_shares = remaining_shares * 0.5
                        partial_pnl = (price - entry_price) * half_shares
                        partial_comm = calc_commission(
                            half_shares, price
                        ) + calc_commission(half_shares, entry_price)
                        partial_net = partial_pnl - partial_comm
                        trades.append(
                            Trade(
                                symbol=symbol,
                                entry_price=entry_price,
                                exit_price=price,
                                direction=direction,
                                shares=half_shares,
                                pnl=partial_net,
                                pnl_pct=partial_net / (entry_price * half_shares) * 100,
                                bars_held=j - i,
                                exit_reason="partial_a1",
                            )
                        )
                        remaining_shares -= half_shares

                    # Check stop loss
                    if bar_low <= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "breakeven_stop" if at_breakeven else "stop"
                        exit_bar = j
                        break

                    # Check trailing stop
                    if trailing_stop > 0 and bar_low <= trailing_stop:
                        exit_price = trailing_stop
                        exit_reason = "trailing"
                        exit_bar = j
                        break

                    # Check target
                    if bar_high >= target:
                        exit_price = target
                        exit_reason = "target"
                        exit_bar = j
                        break

                    # Breakeven (parameterized)
                    breakeven_threshold = params.breakeven_pct / 100.0
                    if not at_breakeven and pnl_pct >= breakeven_threshold:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing stop with tiered tightening (parameterized)
                    if at_breakeven:
                        effective_mult = trail_mult
                        pnl_pct_100 = pnl_pct * 100
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            effective_mult = TIERED_TIER2_MULT
                        elif pnl_pct_100 >= params.tiered_tier1_pct:
                            effective_mult = TIERED_TIER1_MULT

                        new_trail = high_water - effective_mult * current_atr
                        trailing_stop = max(trailing_stop, new_trail)
                        if trailing_stop > stop_loss:
                            stop_loss = trailing_stop

                else:  # short
                    high_water = min(high_water, bar_low)
                    pnl_pct = (entry_price - price) / entry_price

                    # A1: Partial exit for shorts
                    if not partial_done and pnl_pct * 100 >= params.partial_exit_pct:
                        partial_done = True
                        half_shares = remaining_shares * 0.5
                        partial_pnl = (entry_price - price) * half_shares
                        partial_comm = calc_commission(
                            half_shares, price
                        ) + calc_commission(half_shares, entry_price)
                        partial_net = partial_pnl - partial_comm
                        trades.append(
                            Trade(
                                symbol=symbol,
                                entry_price=entry_price,
                                exit_price=price,
                                direction=direction,
                                shares=half_shares,
                                pnl=partial_net,
                                pnl_pct=partial_net / (entry_price * half_shares) * 100,
                                bars_held=j - i,
                                exit_reason="partial_a1",
                            )
                        )
                        remaining_shares -= half_shares

                    # Check stop loss (shorts)
                    if bar_high >= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "breakeven_stop" if at_breakeven else "stop"
                        exit_bar = j
                        break

                    # Check trailing stop (shorts)
                    if trailing_stop > 0 and bar_high >= trailing_stop:
                        exit_price = trailing_stop
                        exit_reason = "trailing"
                        exit_bar = j
                        break

                    # Check target (shorts)
                    if bar_low <= target:
                        exit_price = target
                        exit_reason = "target"
                        exit_bar = j
                        break

                    # Breakeven for shorts (parameterized)
                    breakeven_threshold = params.breakeven_pct / 100.0
                    if not at_breakeven and pnl_pct >= breakeven_threshold:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing stop for shorts with tiered tightening (parameterized)
                    if at_breakeven:
                        effective_mult = trail_mult
                        pnl_pct_100 = pnl_pct * 100
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            effective_mult = TIERED_TIER2_MULT
                        elif pnl_pct_100 >= params.tiered_tier1_pct:
                            effective_mult = TIERED_TIER1_MULT

                        new_trail = high_water + effective_mult * current_atr
                        if trailing_stop > 0:
                            trailing_stop = min(trailing_stop, new_trail)
                        else:
                            trailing_stop = new_trail
                        if trailing_stop < stop_loss:
                            stop_loss = trailing_stop

            # End of data: close at last price
            if exit_price is None:
                exit_price = closes[-1]
                exit_reason = "end_of_fold"
                exit_bar = len(df) - 1

            # Calculate final P&L for remaining shares
            exit_comm = calc_commission(remaining_shares, exit_price)
            if direction == "long":
                gross_pnl = (exit_price - entry_price) * remaining_shares
            else:
                gross_pnl = (entry_price - exit_price) * remaining_shares

            net_pnl = gross_pnl - entry_comm - exit_comm
            net_pnl_pct = (
                net_pnl / (entry_price * remaining_shares) * 100
                if remaining_shares > 0
                else 0.0
            )

            trades.append(
                Trade(
                    symbol=symbol,
                    entry_price=entry_price,
                    exit_price=exit_price,
                    direction=direction,
                    shares=remaining_shares,
                    pnl=net_pnl,
                    pnl_pct=net_pnl_pct,
                    bars_held=exit_bar - i,
                    exit_reason=exit_reason,
                )
            )

            # Skip past exit bar
            i = exit_bar + 1
            continue

        return trades

    def precompute_fold_signals(
        self,
        df: pd.DataFrame,
        symbol: str,
        is_crypto: bool,
        regime_map: dict[str, str] | None = None,
        vix_daily: dict[str, float] | None = None,
        compute_portfolio_flags: bool = False,
    ) -> PrecomputedFold:
        """Pre-compute all signals and ATR for a fold. Called ONCE per (symbol, fold).

        This is Layer 1 of the optimization: signals depend on (symbol, fold_data,
        bar_index) but NOT on parameters. Pre-computing them avoids 864x redundant
        generate_signal() calls during the parameter sweep.

        Now includes REGIME FILTERING: signals during EXTREME_BEAR (VIX>35) are marked
        as regime_blocked and skipped during simulation.

        Multi-Portfolio Extension:
          When compute_portfolio_flags=True and vix_daily is provided, each signal
          gets portfolio_flags dict computed via cpcv_entry_precompute module.

        Args:
            df: OHLCV DataFrame
            symbol: Ticker symbol
            is_crypto: True if crypto symbol
            regime_map: Dict[date_str] -> regime string
            vix_daily: Dict[date_str] -> VIX close value (for dynamic R:R)
            compute_portfolio_flags: If True, compute per-portfolio entry flags
        """
        closes = df["Close"].values.astype(np.float64)
        highs = df["High"].values.astype(np.float64)
        lows = df["Low"].values.astype(np.float64)
        atr_values = calculate_atr(highs, lows, closes, period=14)

        # Extract volumes for A3 checks (multi-portfolio)
        vol_col = "Volume" if "Volume" in df.columns else "volume"
        volumes = None
        if vol_col in df.columns:
            volumes = df[vol_col].values.astype(np.float64)

        # v3.53.0: Compute FX rate once per symbol for correct international sizing
        fx_rate = 1.0
        if not is_crypto:
            try:
                from src.core.symbol_registry import get_fx_rate

                fx_rate = get_fx_rate(symbol)
            except Exception:
                fx_rate = 1.0

        # Get bar dates for regime lookup and weekday for calendar check
        bar_dates = [
            idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            for idx in df.index
        ]
        bar_weekdays = [
            idx.weekday() if hasattr(idx, "weekday") else 0 for idx in df.index
        ]  # 0=Monday, 6=Sunday

        # Lazy import to avoid circular dependency (only needed for multi-portfolio)
        _compute_all_flags = None
        if compute_portfolio_flags:
            from backtests.cpcv_entry_precompute import compute_all_portfolio_flags

            _compute_all_flags = compute_all_portfolio_flags

        signals = []
        for i in range(MIN_BARS_SIGNAL, len(df) - 1):
            if (i - MIN_BARS_SIGNAL) % SIGNAL_EVERY_N != 0:
                continue
            signal_df = df.iloc[: i + 1]
            try:
                signal = self.scorer.generate_signal(signal_df, symbol)
            except Exception:
                continue
            if signal is None:
                continue
            if signal.entry_quality not in ("EXCELLENT", "GOOD"):
                continue

            # Check regime for this bar
            regime_blocked = False
            regime_str = "NEUTRAL"
            if regime_map and i < len(bar_dates):
                bar_date = bar_dates[i]
                regime_str = regime_map.get(bar_date, "NEUTRAL")
                if regime_str == "EXTREME_BEAR":
                    regime_blocked = True

            # Check calendar: stocks blocked on weekends (crypto trades 24/7)
            calendar_blocked = False
            if not is_crypto and i < len(bar_weekdays):
                if bar_weekdays[i] >= 5:  # Saturday (5) or Sunday (6)
                    calendar_blocked = True

            direction = "long" if signal.score > 0 else "short"

            # Stocks are LONG-only (skip SHORT signals) - matches production behavior
            # SHORT signals on stocks that went UP in 2025-2026 would cause massive losses
            if not is_crypto and direction == "short":
                continue

            # V4 Parity: Extract efficiency_ratio and risk_reward for entry filter checks
            efficiency_ratio = getattr(signal, "efficiency_ratio", 0.5)
            risk_reward = getattr(signal, "risk_reward", 2.0)

            # v3.53.0: Extract volatility-adaptive stop multiplier from signal
            entry_p = closes[i]
            stop_l = getattr(signal, "stop_loss", entry_p - 2.0 * atr_values[i])
            atr_v = (
                atr_values[i]
                if (i < len(atr_values) and atr_values[i] > 0)
                else entry_p * 0.02
            )
            sig_stop_mult = abs(entry_p - stop_l) / atr_v if atr_v > 0 else 2.0
            sig_stop_mult = max(1.5, min(sig_stop_mult, 2.5))  # Clamp to valid range

            # Multi-Portfolio: Look up VIX level for this bar
            vix_level = 20.0  # default
            if vix_daily and i < len(bar_dates):
                vix_level = vix_daily.get(bar_dates[i], 20.0)

            # Multi-Portfolio: Compute per-portfolio entry flags
            portfolio_flags = {}
            if _compute_all_flags is not None:
                sig_closes = closes[: i + 1] if closes is not None else None
                sig_volumes = volumes[: i + 1] if volumes is not None else None
                portfolio_flags = _compute_all_flags(
                    score=abs(signal.score),
                    direction=direction,
                    entry_quality=signal.entry_quality,
                    efficiency_ratio=efficiency_ratio,
                    risk_reward=risk_reward,
                    symbol=symbol,
                    regime=regime_str,
                    vix_level=vix_level,
                    closes=sig_closes,
                    volumes=sig_volumes,
                )

            signals.append(
                PrecomputedSignal(
                    bar_index=i,
                    score=abs(signal.score),
                    entry_quality=signal.entry_quality,
                    direction=direction,
                    regime_blocked=regime_blocked,
                    calendar_blocked=calendar_blocked,
                    efficiency_ratio=efficiency_ratio,
                    risk_reward=risk_reward,
                    portfolio_flags=portfolio_flags,
                    vix_level=vix_level,
                    stop_atr_mult=sig_stop_mult,
                )
            )

        return PrecomputedFold(
            symbol=symbol,
            is_crypto=is_crypto,
            closes=closes,
            highs=highs,
            lows=lows,
            atr_values=atr_values,
            signals=signals,
            volumes=volumes,
            fx_rate=fx_rate,
        )


# =============================================================================
# METRICS CALCULATION
# =============================================================================


def compute_fold_metrics(trades: list[Trade], fold_id: int) -> FoldResult:
    """Compute performance metrics from a list of trades for a single fold."""
    if not trades:
        return FoldResult(fold_id=fold_id)

    wins = [t for t in trades if t.pnl > 0]
    losses = [t for t in trades if t.pnl <= 0]

    win_rate = len(wins) / len(trades) * 100 if trades else 0.0

    gross_profit = sum(t.pnl for t in wins)
    gross_loss = abs(sum(t.pnl for t in losses))
    profit_factor = (
        gross_profit / gross_loss
        if gross_loss > 0
        else (2.0 if gross_profit > 0 else 0.0)
    )

    net_pnl = sum(t.pnl for t in trades)

    # Sufficient statistics for path-level pooled aggregation
    returns = [t.pnl_pct for t in trades]
    sum_ret = sum(returns)
    sum_ret_sq = sum(r * r for r in returns)

    # Per-trade Sharpe (NO annualization — CPCV folds are not time periods)
    if len(returns) >= 2:
        mean_ret = sum_ret / len(returns)
        std_ret = float(np.std(returns, ddof=1))
        sharpe = mean_ret / std_ret if std_ret > 0 else 0.0
    else:
        sharpe = 0.0

    # Max drawdown (capped at 100% - equity can't go below zero in reality)
    equity_curve = [INITIAL_CAPITAL]
    for t in trades:
        equity_curve.append(equity_curve[-1] + t.pnl)
    peak = equity_curve[0]
    max_dd = 0.0
    for eq in equity_curve:
        peak = max(peak, eq)
        if peak > 0:
            dd = min(100.0, (peak - eq) / peak * 100)  # Cap at 100%
        else:
            dd = 0.0
        max_dd = max(max_dd, dd)

    return FoldResult(
        fold_id=fold_id,
        sharpe=sharpe,
        profit_factor=profit_factor,
        win_rate=win_rate,
        max_drawdown=max_dd,
        net_pnl=net_pnl,
        trade_count=len(trades),
        sum_ret=sum_ret,
        sum_ret_sq=sum_ret_sq,
        gross_profit=gross_profit,
        gross_loss=gross_loss,
        win_count=len(wins),
    )


# =============================================================================
# COMMISSION HELPERS (using src/core for V4 parity)
# =============================================================================


def _calc_comm(shares: float, price: float, symbol: str) -> float:
    """Calculate commission using src/core/commission for V4 parity."""
    return calculate_commission(
        shares=shares,
        price=price,
        symbol=symbol,
        schedule=_COMMISSION_SCHEDULE,
        leveraged_set=_CONFIG.leveraged_etfs,
    )


def _vectorized_comm(
    shares_arr: np.ndarray, local_price: float, symbol: str, fx: float
) -> np.ndarray:
    """Vectorized commission for array of share counts.

    Mirrors calc_comm(shares, price) = _calc_comm(shares, price*fx, symbol) / fx.
    O(1) classifier calls + vectorized numpy math over all combos.
    """
    usd_price = local_price * fx
    value = shares_arr * usd_price

    if is_futures(symbol):
        from src.core.symbol_registry import get_contract_spec

        spec = get_contract_spec(symbol)
        if spec:
            return (
                np.maximum(
                    spec.commission_per_side, shares_arr * spec.commission_per_side
                )
                / fx
            )
        return (shares_arr * 1.25) / fx

    if is_forex(symbol):
        from src.core.symbol_registry import get_forex_spec

        forex_spec = get_forex_spec(symbol)
        if forex_spec:
            return (
                np.maximum(
                    forex_spec.commission_min,
                    value * (forex_spec.commission_bps / 10000),
                )
                / fx
            )
        return np.maximum(2.0, value * 0.00002) / fx

    if is_cfd_index(symbol):
        from src.core.symbol_registry import get_cfd_spec

        cfd_spec = get_cfd_spec(symbol)
        if cfd_spec:
            return (value * (cfd_spec.spread_bps / 10000)) / fx
        return (value * 0.0001) / fx

    if is_crypto(symbol) or is_crypto_futures(symbol):
        cfg = _COMMISSION_SCHEDULE.crypto
        return np.maximum(cfg.min_usd, value * cfg.rate_pct) / fx

    # Stocks / Leveraged ETFs
    cfg = (
        _COMMISSION_SCHEDULE.leveraged_etfs
        if is_leveraged_etf(symbol, _CONFIG.leveraged_etfs)
        else _COMMISSION_SCHEDULE.stocks
    )
    if cfg.per_share > 0:
        base = np.maximum(
            cfg.min_usd, np.minimum(shares_arr * cfg.per_share, value * cfg.max_pct)
        )
    elif cfg.rate_pct > 0:
        base = np.maximum(cfg.min_usd, value * cfg.rate_pct)
    else:
        base = np.full_like(shares_arr, cfg.min_usd)
    spread = value * cfg.spread_pct
    typ = _COMMISSION_SCHEDULE.typical_trade_size
    size_ratio = value / typ if typ > 0 else np.ones_like(value)
    slippage = value * (
        cfg.slippage_pct
        + (size_ratio**2) * _COMMISSION_SCHEDULE.quadratic_impact_factor
    )
    return (base + spread + slippage) / fx


EXIT_REASON_MAP = {
    0: "none",
    1: "stop",
    2: "breakeven_stop",
    3: "trailing",
    4: "target",
    5: "end_of_fold",
    6: "time_exit",  # V4 parity: crypto 24h max hold
}

# =============================================================================
# BATCH SIMULATION (Layer 2: numpy vectorized + Layer 3: CuPy GPU)
# =============================================================================


def batch_simulate_entries(
    fold: PrecomputedFold, param_grid: list[ParamSet], use_gpu: bool = True
) -> list[list[Trade]]:
    """
    Simulate ALL parameter combos for one pre-computed fold simultaneously.

    V4 Parity Features:
    - Portfolio state tracking per parameter combination (equity, position limits)
    - Equity-based position sizing (20% of CURRENT equity, not fixed $2000)
    - Entry filters: R:R ratio, efficiency ratio, position limits
    - Exit logic: time exit for crypto (24h), dynamic breakeven
    - Sector concentration limits

    Instead of looping 864 times calling simulate() with generate_signal(),
    this walks through price bars ONCE per entry signal while checking all
    parameter combos via numpy/CuPy vectorized operations.

    Args:
        fold: Pre-computed signals and price data for one (symbol, fold).
        param_grid: All parameter combinations to evaluate.
        use_gpu: Whether to use CuPy GPU acceleration (if available).

    Returns:
        List of length n_params, each element is a List[Trade] for that combo.
    """
    n_params = len(param_grid)
    n_bars = len(fold.closes)
    symbol = fold.symbol

    # Step 4: Pre-classify symbol ONCE (avoids repeated classifier calls per combo)
    # NOTE: must happen before `is_crypto = fold.is_crypto` shadows the imported fn
    _sym_is_crypto_pool = is_crypto(symbol) or is_crypto_futures(symbol)
    _sym_is_futures = is_futures(symbol) and not is_crypto_futures(symbol)
    _sym_is_forex = is_forex(symbol)
    _sym_is_us = is_us_stock(symbol)
    _sym_is_intl = is_european(symbol) or is_asian(symbol) or is_emerging(symbol)
    _sym_is_european = is_european(symbol)
    _sym_is_lev = is_leveraged_etf(symbol, _CONFIG.leveraged_etfs)
    _sym_is_stock = not (
        _sym_is_crypto_pool or _sym_is_futures or _sym_is_forex or _sym_is_lev
    )
    _sym_sector = SECTOR_MAP.get(symbol)
    _sym_correlated = CORRELATED_PAIRS.get(symbol, set())
    _sym_max_pos = MAX_TOTAL_POSITIONS + 1 if _sym_is_european else MAX_TOTAL_POSITIONS
    _max_futures = getattr(_CONFIG.positions, "max_futures", 4)
    _max_forex = getattr(_CONFIG.positions, "max_forex", 3)

    _fold_is_crypto = fold.is_crypto

    # v3.53.2: FX-safe commission — convert to USD for commission model, back to local
    # Bug prevention #38: local-currency prices explode quadratic slippage model
    _fx = fold.fx_rate if fold.fx_rate > 0 else 1.0

    def calc_comm(shares, price):
        return _calc_comm(shares, price * _fx, symbol) / _fx

    # Pre-build parameter vectors (n_params,)
    min_scores = np.array([p.min_score for p in param_grid], dtype=np.float64)
    target_mults = np.array([p.target_atr_mult for p in param_grid], dtype=np.float64)
    trail_mults = np.array(
        [p.trail_crypto if _fold_is_crypto else p.trail_stock for p in param_grid],
        dtype=np.float64,
    )
    partial_pcts = np.array([p.partial_exit_pct for p in param_grid], dtype=np.float64)
    # NEW: Extended parameters (breakeven and tiered)
    breakeven_pcts = np.array(
        [p.breakeven_pct / 100.0 for p in param_grid], dtype=np.float64
    )
    tiered_t1_pcts = np.array(
        [p.tiered_tier1_pct for p in param_grid], dtype=np.float64
    )

    # Per-combo state: bar index after which this combo can enter a new trade
    available_after_bar = np.zeros(n_params, dtype=np.int64)

    # V4 PARITY: Per-combo portfolio state for position limits and equity-based sizing
    # Each parameter combination maintains its own independent portfolio state
    portfolio_states: list[PortfolioState] = [PortfolioState() for _ in range(n_params)]

    # Step 1+5: Parallel numpy counter arrays (mirrors PortfolioState, updated incrementally)
    _pos_counts = np.zeros(n_params, dtype=np.int32)
    _crypto_counts = np.zeros(n_params, dtype=np.int32)
    _stock_counts = np.zeros(n_params, dtype=np.int32)
    _us_counts = np.zeros(n_params, dtype=np.int32)
    _intl_counts = np.zeros(n_params, dtype=np.int32)
    _lev_counts = np.zeros(n_params, dtype=np.int32)
    _futures_counts = np.zeros(n_params, dtype=np.int32)
    _forex_counts = np.zeros(n_params, dtype=np.int32)
    _sector_counts = np.zeros(n_params, dtype=np.int32)
    _equities = np.full(n_params, INITIAL_CAPITAL, dtype=np.float64)

    # Results
    all_trades: list[list[Trade]] = [[] for _ in range(n_params)]

    # GPU context: upload fold price data once, reuse for all signals
    gpu_ctx = None
    if use_gpu and GPU_AVAILABLE:
        try:
            from backtests.gpu_kernels import GpuFoldContext

            gpu_ctx = GpuFoldContext(
                fold.closes, fold.highs, fold.lows, fold.atr_values
            )
        except Exception:
            gpu_ctx = None

    # Time exit: crypto 24h = 6 bars (4H bars), non-crypto = no time exit
    _max_hold_bars_scalar = (
        CRYPTO_MAX_HOLD_HOURS / CRYPTO_HOURS_PER_BAR if _fold_is_crypto else 99999.0
    )

    _gpu_signals = 0
    _cpu_signals = 0

    for sig in fold.signals:
        # Skip regime-blocked signals (EXTREME_BEAR / VIX > panic)
        if sig.regime_blocked:
            continue
        # Skip calendar-blocked signals (stocks on weekends)
        if sig.calendar_blocked:
            continue

        bar_idx = sig.bar_index
        entry_price = float(fold.closes[bar_idx])
        atr_val = (
            float(fold.atr_values[bar_idx]) if bar_idx < len(fold.atr_values) else 0.0
        )

        if atr_val <= 0 or np.isnan(atr_val) or entry_price <= 0:
            continue

        # V4 PARITY: Apply entry filters (R:R ratio)
        # ER is now checked in Phase 1 precompute (relaxed thresholds)
        rr_ok, _ = check_risk_reward(sig, symbol)
        if not rr_ok:
            continue

        # Which combos accept this signal AND are available for a new trade?
        # AND pass position limit checks (V4 parity)
        accepts = (sig.score >= min_scores) & (bar_idx >= available_after_bar)

        # V4 PARITY: Vectorized position limit checks (Step 1)
        accepts &= _pos_counts < _sym_max_pos
        if _sym_is_crypto_pool:
            accepts &= _crypto_counts < MAX_CRYPTO_POSITIONS
        elif _sym_is_futures:
            accepts &= _futures_counts < _max_futures
        elif _sym_is_forex:
            accepts &= _forex_counts < _max_forex
        elif _sym_is_lev:
            accepts &= _lev_counts < MAX_LEVERAGED
        elif _sym_is_us:
            accepts &= _us_counts < MAX_US_STOCK_POSITIONS
            accepts &= _stock_counts < MAX_STOCKS_TOTAL
        elif _sym_is_intl:
            accepts &= _intl_counts < MAX_INTERNATIONAL_POSITIONS
            accepts &= _stock_counts < MAX_STOCKS_TOTAL
        elif _sym_is_stock:
            accepts &= _stock_counts < MAX_STOCKS_TOTAL
        if _sym_sector:
            accepts &= _sector_counts < MAX_PER_SECTOR
        # Duplicate + correlation (serial on reduced set after vectorized filter)
        for idx in np.where(accepts)[0]:
            if symbol in portfolio_states[idx].open_symbols:
                accepts[idx] = False
            elif _sym_correlated:
                for s in portfolio_states[idx].open_symbols:
                    if s in _sym_correlated:
                        accepts[idx] = False
                        break

        if not np.any(accepts):
            continue

        active_indices = np.where(accepts)[0]
        n_active = len(active_indices)

        # V4 PARITY: Vectorized equity-based position sizing (Step 2)
        # v3.53.2: Use USD price for sizing (Bug prevention #38)
        usd_price = entry_price * _fx
        act_equities = _equities[active_indices]
        shares_per_combo = (act_equities * POSITION_SIZE_PCT) / usd_price
        entry_comms_per_combo = _vectorized_comm(
            shares_per_combo, entry_price, symbol, _fx
        )

        # Skip combos where position size would be zero or negative
        valid_shares_mask = shares_per_combo > 0
        if not np.any(valid_shares_mask):
            continue

        # APPROXIMATION: Use mean shares across combos for the vectorized bar walk.
        # Each combo has slightly different equity -> different shares, but we use one
        # shared shares value for the bar walk (stops/targets are price-based, not
        # shares-based, so the bar walk exit logic is exact). The P&L calculation
        # at lines ~1848-1908 uses per-combo shares (shares_per_combo[k]), so the
        # only inaccuracy is commission rounding for the shared entry_comm. At $10K
        # equity and typical +-5% equity drift between combos, the shares difference
        # is <0.5% — well within noise. A per-combo bar walk would be N_params slower.
        shares = float(np.mean(shares_per_combo[valid_shares_mask]))
        entry_comm_full = float(np.mean(entry_comms_per_combo[valid_shares_mask]))

        # Gather per-active parameters
        act_target_mults = target_mults[active_indices]
        act_trail_mults = trail_mults[active_indices]
        act_partial_pcts = partial_pcts[active_indices]
        act_breakeven_pcts = breakeven_pcts[active_indices]
        act_tiered_t1_pcts = tiered_t1_pcts[active_indices]

        # Initialize per-active state arrays
        if sig.direction == "long":
            stops = np.full(n_active, entry_price - STOP_ATR_MULT * atr_val)
            targets = entry_price + act_target_mults * atr_val
        else:
            stops = np.full(n_active, entry_price + STOP_ATR_MULT * atr_val)
            targets = entry_price - act_target_mults * atr_val

        remaining_shares = np.full(n_active, shares)

        # GPU path: fused CUDA kernel walks all bars in one launch
        if gpu_ctx is not None and n_active >= GPU_MIN_ACTIVE:
            _gpu_signals += 1
            act_max_hold = np.full(n_active, _max_hold_bars_scalar)
            gpu_result = gpu_ctx.bar_walk(
                start_bar=bar_idx,
                entry_price=entry_price,
                entry_atr=atr_val,
                is_long=(sig.direction == "long"),
                stops=stops,
                targets=targets,
                trail_mults=act_trail_mults,
                partial_pcts=act_partial_pcts,
                breakeven_pcts=act_breakeven_pcts,
                tiered_t1_pcts=act_tiered_t1_pcts,
                max_hold_bars=act_max_hold,
                tiered_t2_pct=TIERED_TIER2_PCT,
                tiered_t2_mult=TIERED_TIER2_MULT,
                tiered_t1_mult=TIERED_TIER1_MULT,
            )
            exit_prices = gpu_result.exit_prices
            exit_bars = gpu_result.exit_bars
            exit_reasons = gpu_result.exit_reasons
            partial_prices = gpu_result.partial_prices
            partial_bars = gpu_result.partial_bars
            remaining_shares *= gpu_result.remaining_pct

        else:
            _cpu_signals += 1
            # CPU path: existing numpy vectorized bar walk (unchanged)
            trailing_stops = np.zeros(n_active)
            at_breakeven = np.zeros(n_active, dtype=bool)
            high_water = np.full(n_active, entry_price)
            partial_done = np.zeros(n_active, dtype=bool)
            active_mask = np.ones(n_active, dtype=bool)

            exit_prices = np.full(n_active, np.nan)
            exit_bars = np.full(n_active, -1, dtype=np.int64)
            exit_reasons = np.zeros(n_active, dtype=np.int8)

            partial_prices = np.full(n_active, np.nan)
            partial_bars = np.full(n_active, -1, dtype=np.int64)

            for j in range(bar_idx + 1, n_bars):
                if not np.any(active_mask):
                    break

                price = float(fold.closes[j])
                bar_high = float(fold.highs[j])
                bar_low = float(fold.lows[j])
                curr_atr = (
                    float(fold.atr_values[j])
                    if (j < len(fold.atr_values) and not np.isnan(fold.atr_values[j]))
                    else atr_val
                )

                # V4 PARITY: Time exit for crypto (24h max hold)
                if _fold_is_crypto and should_time_exit_crypto(bar_idx, j):
                    time_exit_mask = active_mask.copy()
                    if np.any(time_exit_mask):
                        exit_prices[time_exit_mask] = price
                        exit_bars[time_exit_mask] = j
                        exit_reasons[time_exit_mask] = 6  # time_exit
                        active_mask[time_exit_mask] = False
                        continue

                if sig.direction == "long":
                    np.maximum(high_water, bar_high, where=active_mask, out=high_water)
                    pnl_pct = (price - entry_price) / entry_price
                    pnl_pct_100 = pnl_pct * 100.0

                    partial_hit = (
                        active_mask & ~partial_done & (pnl_pct_100 >= act_partial_pcts)
                    )
                    if np.any(partial_hit):
                        partial_done[partial_hit] = True
                        partial_prices[partial_hit] = price
                        partial_bars[partial_hit] = j
                        remaining_shares[partial_hit] *= 0.5

                    hit_stop = active_mask & (bar_low <= stops)
                    if np.any(hit_stop):
                        exit_prices[hit_stop] = stops[hit_stop]
                        exit_bars[hit_stop] = j
                        be_mask = hit_stop & at_breakeven
                        raw_mask = hit_stop & ~at_breakeven
                        exit_reasons[be_mask] = 2
                        exit_reasons[raw_mask] = 1
                        active_mask[hit_stop] = False

                    hit_trail = (
                        active_mask & (trailing_stops > 0) & (bar_low <= trailing_stops)
                    )
                    if np.any(hit_trail):
                        exit_prices[hit_trail] = trailing_stops[hit_trail]
                        exit_bars[hit_trail] = j
                        exit_reasons[hit_trail] = 3
                        active_mask[hit_trail] = False

                    hit_target = active_mask & (bar_high >= targets)
                    if np.any(hit_target):
                        exit_prices[hit_target] = targets[hit_target]
                        exit_bars[hit_target] = j
                        exit_reasons[hit_target] = 4
                        active_mask[hit_target] = False

                    be_eligible = (
                        active_mask & ~at_breakeven & (pnl_pct >= act_breakeven_pcts)
                    )
                    if np.any(be_eligible):
                        stops[be_eligible] = entry_price
                        at_breakeven[be_eligible] = True

                    trail_eligible = active_mask & at_breakeven
                    if np.any(trail_eligible):
                        eff_mults = act_trail_mults.copy()
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            eff_mults[trail_eligible] = TIERED_TIER2_MULT
                        else:
                            tier1_hit = trail_eligible & (
                                pnl_pct_100 >= act_tiered_t1_pcts
                            )
                            eff_mults[tier1_hit] = TIERED_TIER1_MULT
                        new_trail = (
                            high_water[trail_eligible]
                            - eff_mults[trail_eligible] * curr_atr
                        )
                        trailing_stops[trail_eligible] = np.maximum(
                            trailing_stops[trail_eligible], new_trail
                        )
                        stops[trail_eligible] = np.maximum(
                            stops[trail_eligible], trailing_stops[trail_eligible]
                        )

                else:  # short
                    np.minimum(high_water, bar_low, where=active_mask, out=high_water)
                    pnl_pct = (entry_price - price) / entry_price
                    pnl_pct_100 = pnl_pct * 100.0

                    partial_hit = (
                        active_mask & ~partial_done & (pnl_pct_100 >= act_partial_pcts)
                    )
                    if np.any(partial_hit):
                        partial_done[partial_hit] = True
                        partial_prices[partial_hit] = price
                        partial_bars[partial_hit] = j
                        remaining_shares[partial_hit] *= 0.5

                    hit_stop = active_mask & (bar_high >= stops)
                    if np.any(hit_stop):
                        exit_prices[hit_stop] = stops[hit_stop]
                        exit_bars[hit_stop] = j
                        be_mask = hit_stop & at_breakeven
                        raw_mask = hit_stop & ~at_breakeven
                        exit_reasons[be_mask] = 2
                        exit_reasons[raw_mask] = 1
                        active_mask[hit_stop] = False

                    hit_trail = (
                        active_mask
                        & (trailing_stops > 0)
                        & (bar_high >= trailing_stops)
                    )
                    if np.any(hit_trail):
                        exit_prices[hit_trail] = trailing_stops[hit_trail]
                        exit_bars[hit_trail] = j
                        exit_reasons[hit_trail] = 3
                        active_mask[hit_trail] = False

                    hit_target = active_mask & (bar_low <= targets)
                    if np.any(hit_target):
                        exit_prices[hit_target] = targets[hit_target]
                        exit_bars[hit_target] = j
                        exit_reasons[hit_target] = 4
                        active_mask[hit_target] = False

                    be_eligible = (
                        active_mask & ~at_breakeven & (pnl_pct >= act_breakeven_pcts)
                    )
                    if np.any(be_eligible):
                        stops[be_eligible] = entry_price
                        at_breakeven[be_eligible] = True

                    trail_eligible = active_mask & at_breakeven
                    if np.any(trail_eligible):
                        eff_mults = act_trail_mults.copy()
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            eff_mults[trail_eligible] = TIERED_TIER2_MULT
                        else:
                            tier1_hit = trail_eligible & (
                                pnl_pct_100 >= act_tiered_t1_pcts
                            )
                            eff_mults[tier1_hit] = TIERED_TIER1_MULT
                        new_trail = (
                            high_water[trail_eligible]
                            + eff_mults[trail_eligible] * curr_atr
                        )
                        has_existing = trailing_stops[trail_eligible] > 0
                        updated = np.where(
                            has_existing,
                            np.minimum(trailing_stops[trail_eligible], new_trail),
                            new_trail,
                        )
                        trailing_stops[trail_eligible] = updated
                        stops[trail_eligible] = np.minimum(
                            stops[trail_eligible], trailing_stops[trail_eligible]
                        )

            # End of fold: close remaining active positions
            still_active = active_mask
            if np.any(still_active):
                exit_prices[still_active] = fold.closes[-1]
                exit_bars[still_active] = n_bars - 1
                exit_reasons[still_active] = 5

        # V4 PARITY: Track that we opened a position for each active combo
        # This must happen BEFORE we process exits to correctly track position limits
        # Step 5: Vectorized counter increments
        _pos_counts[active_indices] += 1
        if _sym_is_crypto_pool:
            _crypto_counts[active_indices] += 1
        elif _sym_is_futures:
            _futures_counts[active_indices] += 1
        elif _sym_is_forex:
            _forex_counts[active_indices] += 1
        elif _sym_is_lev:
            _lev_counts[active_indices] += 1
        else:
            _stock_counts[active_indices] += 1
            if _sym_is_us:
                _us_counts[active_indices] += 1
            elif _sym_is_intl:
                _intl_counts[active_indices] += 1
        if _sym_sector:
            _sector_counts[active_indices] += 1
        # Keep PortfolioState.open_symbols in sync (for duplicate/correlation checks)
        for _k, idx in enumerate(active_indices):
            portfolio_states[idx].open_position(symbol)

        # Build Trade objects from vectorized results
        for k in range(n_active):
            param_idx = int(active_indices[k])
            ex_price = float(exit_prices[k])
            ex_bar = int(exit_bars[k])
            rem = float(remaining_shares[k])

            # V4 PARITY: Use per-combo shares for accurate P&L
            # (falls back to average if not stored)
            combo_shares = shares_per_combo[k] if k < len(shares_per_combo) else shares
            combo_entry_comm = (
                entry_comms_per_combo[k]
                if k < len(entry_comms_per_combo)
                else entry_comm_full
            )

            total_pnl = 0.0  # Track total P&L for this trade (partial + main)

            # Partial exit trade (if any)
            if partial_bars[k] >= 0:
                half = combo_shares * 0.5
                pp = float(partial_prices[k])
                if sig.direction == "long":
                    p_pnl = (pp - entry_price) * half
                else:
                    p_pnl = (entry_price - pp) * half
                p_comm = calc_comm(half, pp) + calc_comm(half, entry_price)
                p_net = p_pnl - p_comm
                p_pct = p_net / (entry_price * half) * 100
                total_pnl += p_net
                all_trades[param_idx].append(
                    Trade(
                        symbol=symbol,
                        entry_price=entry_price,
                        exit_price=pp,
                        direction=sig.direction,
                        shares=half,
                        pnl=p_net * _fx,  # v3.53.2: USD for cross-symbol aggregation
                        pnl_pct=p_pct,
                        bars_held=int(partial_bars[k]) - bar_idx,
                        exit_reason="partial_a1",
                    )
                )

            # Main exit trade
            exit_comm = calc_comm(rem, ex_price)
            if sig.direction == "long":
                gross = (ex_price - entry_price) * rem
            else:
                gross = (entry_price - ex_price) * rem
            net = gross - combo_entry_comm - exit_comm
            net_pct = net / (entry_price * rem) * 100 if rem > 0 else 0.0
            total_pnl += net
            reason_str = EXIT_REASON_MAP.get(int(exit_reasons[k]), "unknown")

            all_trades[param_idx].append(
                Trade(
                    symbol=symbol,
                    entry_price=entry_price,
                    exit_price=ex_price,
                    direction=sig.direction,
                    shares=rem,
                    pnl=net * _fx,  # v3.53.2: USD for cross-symbol aggregation
                    pnl_pct=net_pct,
                    bars_held=ex_bar - bar_idx,
                    exit_reason=reason_str,
                )
            )

            # V4 PARITY: Update portfolio state after closing position
            # v3.53.2: Convert to USD for equity tracking (Bug prevention #38)
            # Step 5: Incremental counter decrements + equity update
            _pos_counts[param_idx] -= 1
            if _sym_is_crypto_pool:
                _crypto_counts[param_idx] -= 1
            elif _sym_is_futures:
                _futures_counts[param_idx] -= 1
            elif _sym_is_forex:
                _forex_counts[param_idx] -= 1
            elif _sym_is_lev:
                _lev_counts[param_idx] -= 1
            else:
                _stock_counts[param_idx] -= 1
                if _sym_is_us:
                    _us_counts[param_idx] -= 1
                elif _sym_is_intl:
                    _intl_counts[param_idx] -= 1
            if _sym_sector:
                _sector_counts[param_idx] -= 1
            _equities[param_idx] += total_pnl * _fx
            portfolio_states[param_idx].close_position(symbol, total_pnl * _fx)

            # Update per-combo availability
            available_after_bar[param_idx] = ex_bar + 1

    if _gpu_signals or _cpu_signals:
        log.info(
            "  [%s] GPU signals: %d, CPU signals: %d (gpu_ctx=%s, n_combos=%d)",
            symbol,
            _gpu_signals,
            _cpu_signals,
            "ready" if gpu_ctx is not None else "none",
            n_params,
        )

    # Verify numpy counter arrays stayed in sync with PortfolioState objects.
    # Drift here means position limit checks were silently wrong for some combos.
    if __debug__:
        for i in range(n_params):
            ps = portfolio_states[i]
            assert _pos_counts[i] == ps.num_positions, (
                f"Counter drift: _pos_counts[{i}]={_pos_counts[i]} vs "
                f"PortfolioState.num_positions={ps.num_positions} (symbol={symbol})"
            )
            assert abs(float(_equities[i]) - ps.equity) < 0.01, (
                f"Equity drift: _equities[{i}]={_equities[i]:.2f} vs "
                f"PortfolioState.equity={ps.equity:.2f} (symbol={symbol})"
            )

    return all_trades


# =============================================================================
# MULTI-PORTFOLIO BATCH SIMULATION
# =============================================================================


def batch_simulate_portfolio(
    fold: PrecomputedFold,
    param_grid: list,
    portfolio_name: str,
    use_gpu: bool = True,
) -> list[list[Trade]]:
    """Simulate ALL parameter combos for one fold with portfolio-specific logic.

    Extends batch_simulate_entries with:
    - Portfolio flag filtering (only signals where portfolio_flags[name] is True)
    - Per-portfolio score thresholds (min_score_crypto vs min_score_stock)
    - Portfolio-specific time exits (SMART/MAX: stocks have max_hold_hours)
    - Portfolio-specific partial exit thresholds (MAX: per-asset-class)
    - Futures margin-based sizing
    - v3.53.0: Volatility-adaptive stop multiplier per signal (not fixed 2.0x)
    - v3.53.0: Breakeven includes commission per share (matches exit_engine.py)
    - v3.53.0: SMART/HYBRID time exit only if profit < min_profit (keep winners)
    - v3.53.0: FX conversion for international stock sizing (GBp, EUR, JPY)
    - v3.53.0: CORRELATED_PAIRS blocking (BTC+ETH, MES+MNQ, etc.)

    Known structural limitations (cannot be fixed without architectural change):
    1. Circuit breakers: Require cross-symbol portfolio equity tracking (per-fold arch)
    2. Full correlation filter: Only works for predefined CORRELATED_PAIRS, not
       dynamic correlation computed across all open positions
    3. Cooling period: Requires time-aware cross-trade tracking (3 losses > $3 = pause)
    4. Signal-aware trailing: Production re-evaluates signal before exit
    5. Market hours (intraday): Weekend blocking done, but session times not tracked

    Args:
        fold: Pre-computed fold with portfolio_flags populated
        param_grid: List of MultiPortfolioParamSet
        portfolio_name: 'conservative', 'smart', 'carver', 'hybrid', 'max'
        use_gpu: Whether to use CuPy GPU acceleration
    """

    n_params = len(param_grid)
    n_bars = len(fold.closes)
    symbol = fold.symbol

    # Step 4: Pre-classify symbol ONCE (avoids repeated classifier calls per combo)
    _is_crypto_pool = is_crypto(symbol) or is_crypto_futures(symbol)
    _is_futures_non_crypto = is_futures(symbol) and not is_crypto_futures(symbol)
    _is_forex = is_forex(symbol)
    _sym_is_us = is_us_stock(symbol)
    _sym_is_intl = is_european(symbol) or is_asian(symbol) or is_emerging(symbol)
    _sym_is_european = is_european(symbol)
    _sym_is_lev = is_leveraged_etf(symbol, _CONFIG.leveraged_etfs)
    _sym_is_stock = not (
        _is_crypto_pool or _is_futures_non_crypto or _is_forex or _sym_is_lev
    )
    _sym_sector = SECTOR_MAP.get(symbol)
    _sym_correlated = CORRELATED_PAIRS.get(symbol, set())
    _sym_max_pos = MAX_TOTAL_POSITIONS + 1 if _sym_is_european else MAX_TOTAL_POSITIONS
    _max_futures = getattr(_CONFIG.positions, "max_futures", 4)
    _max_forex = getattr(_CONFIG.positions, "max_forex", 3)

    # Futures margin lookup
    futures_margin = None
    if _is_futures_non_crypto:
        try:
            from src.core.symbol_registry import get_contract_spec

            spec = get_contract_spec(symbol)
            if spec:
                futures_margin = spec.margin_per_contract
        except ImportError:
            pass

    # v3.53.2: FX-safe commission — convert to USD for commission model, back to local
    # Bug prevention #38: local-currency prices explode quadratic slippage model
    _fx = fold.fx_rate if fold.fx_rate > 0 else 1.0

    def calc_comm(shares, price):
        return _calc_comm(shares, price * _fx, symbol) / _fx

    # Build parameter vectors
    # Score threshold: use per-asset-class if available (HYBRID/MAX)
    if _is_crypto_pool:
        min_scores = np.array(
            [
                p.min_score_crypto
                if hasattr(p, "min_score_crypto") and p.min_score_crypto > 0
                else p.min_score
                for p in param_grid
            ],
            dtype=np.float64,
        )
    else:
        min_scores = np.array(
            [
                p.min_score_stock
                if hasattr(p, "min_score_stock") and p.min_score_stock > 0
                else p.min_score
                for p in param_grid
            ],
            dtype=np.float64,
        )

    # v3.53.0: rr_ratios instead of target_mults (target = rr * signal's stop_atr_mult)
    rr_ratios = np.array([p.rr_ratio for p in param_grid], dtype=np.float64)

    # Phase 2 vectorized ER thresholds (per-combo, from grid er_level axis)
    if _is_crypto_pool:
        er_thresholds = np.array(
            [p.er_crypto if hasattr(p, "er_crypto") else 0.30 for p in param_grid],
            dtype=np.float64,
        )
    else:
        er_thresholds = np.array(
            [p.er_stock if hasattr(p, "er_stock") else 0.20 for p in param_grid],
            dtype=np.float64,
        )

    # Phase 2 vectorized dynamic R:R thresholds (HYBRID/MAX only)
    # Derivation: high = normal + 0.5, low = normal - 0.3 (from grid builder)
    _has_dynamic_rr = portfolio_name in ("hybrid", "max")
    if _has_dynamic_rr:
        if _is_crypto_pool:
            rr_normal_vols = np.array(
                [
                    p.rr_crypto_normal_vol
                    if hasattr(p, "rr_crypto_normal_vol")
                    else 1.5
                    for p in param_grid
                ],
                dtype=np.float64,
            )
        else:
            rr_normal_vols = np.array(
                [
                    p.rr_stock_normal_vol if hasattr(p, "rr_stock_normal_vol") else 1.7
                    for p in param_grid
                ],
                dtype=np.float64,
            )
        # Pre-compute all three VIX bands (n_params,)
        rr_high_vols = rr_normal_vols + 0.5
        rr_low_vols = rr_normal_vols - 0.3

    # Trailing multiplier
    if is_leveraged_etf(symbol, _CONFIG.leveraged_etfs):
        trail_mults = np.full(n_params, 3.0)  # Leveraged ETFs always 3.0x
    elif _is_crypto_pool:
        trail_mults = np.array([p.trail_crypto for p in param_grid], dtype=np.float64)
    else:
        trail_mults = np.array([p.trail_stock for p in param_grid], dtype=np.float64)

    # Partial exit threshold: per-asset-class for MAX, shared for others
    if portfolio_name == "max":
        if _is_crypto_pool:
            partial_pcts = np.array(
                [p.partial_exit_crypto_pct for p in param_grid], dtype=np.float64
            )
        else:
            partial_pcts = np.array(
                [p.partial_exit_stock_pct for p in param_grid], dtype=np.float64
            )
    elif portfolio_name in ("smart", "carver"):
        # SMART and CARVER use partial exits (production: check_smart_partial_exit)
        partial_pcts = np.array(
            [p.partial_exit_pct for p in param_grid], dtype=np.float64
        )
    elif portfolio_name == "hybrid":
        if _is_crypto_pool:
            # HYBRID crypto uses SMART partial exits (production: check_hybrid_exits → check_smart_exits)
            partial_pcts = np.array(
                [p.partial_exit_pct for p in param_grid], dtype=np.float64
            )
        else:
            # HYBRID stocks: no partial exits (CARVER path, no portfolio-specific check)
            partial_pcts = np.full(n_params, 999.0)
    else:
        # CON: no partial exits (no portfolio-specific exit check in production)
        partial_pcts = np.full(n_params, 999.0)

    breakeven_pcts = np.array(
        [p.breakeven_pct / 100.0 for p in param_grid], dtype=np.float64
    )
    tiered_t1_pcts = np.array(
        [p.tiered_tier1_pct for p in param_grid], dtype=np.float64
    )

    # Time exit: hours to bars conversion
    # SMART: stocks have configurable max_hold_hours, crypto always 24h
    # MAX: stocks 48h, crypto 24h
    # CON/CARVER: crypto 24h, stocks no time exit
    if portfolio_name in ("smart", "max"):
        if _is_crypto_pool:
            max_hold_bars = np.full(
                n_params, CRYPTO_MAX_HOLD_HOURS / CRYPTO_HOURS_PER_BAR
            )
        else:
            # Stock time exit in bars (1h bars for most stocks)
            max_hold_bars = np.array(
                [p.max_hold_hours for p in param_grid], dtype=np.float64
            )
    elif _is_crypto_pool:
        max_hold_bars = np.full(n_params, CRYPTO_MAX_HOLD_HOURS / CRYPTO_HOURS_PER_BAR)
    else:
        max_hold_bars = np.full(
            n_params, 99999.0
        )  # No time exit for stocks in CON/CARVER

    available_after_bar = np.zeros(n_params, dtype=np.int64)
    # Pre-extract kelly fractions for CARVER ATR-risk sizing
    if portfolio_name == "carver":
        kelly_fracs = np.array(
            [p.kelly_max_fraction for p in param_grid], dtype=np.float64
        )

    portfolio_states: list[PortfolioState] = [PortfolioState() for _ in range(n_params)]

    # Step 1+5: Parallel numpy counter arrays (mirrors PortfolioState, updated incrementally)
    _pos_counts = np.zeros(n_params, dtype=np.int32)
    _crypto_counts = np.zeros(n_params, dtype=np.int32)
    _stock_counts = np.zeros(n_params, dtype=np.int32)
    _us_counts = np.zeros(n_params, dtype=np.int32)
    _intl_counts = np.zeros(n_params, dtype=np.int32)
    _lev_counts = np.zeros(n_params, dtype=np.int32)
    _futures_counts = np.zeros(n_params, dtype=np.int32)
    _forex_counts = np.zeros(n_params, dtype=np.int32)
    _sector_counts = np.zeros(n_params, dtype=np.int32)
    _equities = np.full(n_params, INITIAL_CAPITAL, dtype=np.float64)

    all_trades: list[list[Trade]] = [[] for _ in range(n_params)]

    # GPU context: upload fold price data once, reuse for all signals
    gpu_ctx = None
    if use_gpu and GPU_AVAILABLE:
        try:
            from backtests.gpu_kernels import GpuFoldContext

            gpu_ctx = GpuFoldContext(
                fold.closes, fold.highs, fold.lows, fold.atr_values
            )
        except Exception as e:
            log.debug("GPU context creation failed for %s: %s", symbol, e)
            gpu_ctx = None

    _gpu_signals = 0
    _cpu_signals = 0

    for sig in fold.signals:
        # Skip regime-blocked and calendar-blocked signals
        if sig.regime_blocked or sig.calendar_blocked:
            continue

        # Multi-Portfolio: Check portfolio flag (precomputed in Phase 1)
        if sig.portfolio_flags and portfolio_name in sig.portfolio_flags:
            if not sig.portfolio_flags[portfolio_name]:
                continue

        bar_idx = sig.bar_index
        entry_price = float(fold.closes[bar_idx])
        atr_val = (
            float(fold.atr_values[bar_idx]) if bar_idx < len(fold.atr_values) else 0.0
        )

        if atr_val <= 0 or np.isnan(atr_val) or entry_price <= 0:
            continue

        # Which combos accept this signal?
        accepts = (sig.score >= min_scores) & (bar_idx >= available_after_bar)

        # Phase 2: Per-combo ER threshold (vectorized)
        accepts &= sig.efficiency_ratio >= er_thresholds

        # Phase 2: Per-combo dynamic R:R threshold for HYBRID/MAX (vectorized)
        if _has_dynamic_rr and sig.risk_reward > 0:
            vix = sig.vix_level
            if vix > VIX_HIGH:
                min_rr_per_combo = rr_high_vols
            elif vix >= VIX_LOW:
                min_rr_per_combo = rr_normal_vols
            else:
                min_rr_per_combo = rr_low_vols
            accepts &= sig.risk_reward >= min_rr_per_combo

        # V4 PARITY: Vectorized position limit checks (Step 1)
        accepts &= _pos_counts < _sym_max_pos
        if _is_crypto_pool:
            accepts &= _crypto_counts < MAX_CRYPTO_POSITIONS
        elif _is_futures_non_crypto:
            accepts &= _futures_counts < _max_futures
        elif _is_forex:
            accepts &= _forex_counts < _max_forex
        elif _sym_is_lev:
            accepts &= _lev_counts < MAX_LEVERAGED
        elif _sym_is_us:
            accepts &= _us_counts < MAX_US_STOCK_POSITIONS
            accepts &= _stock_counts < MAX_STOCKS_TOTAL
        elif _sym_is_intl:
            accepts &= _intl_counts < MAX_INTERNATIONAL_POSITIONS
            accepts &= _stock_counts < MAX_STOCKS_TOTAL
        elif _sym_is_stock:
            accepts &= _stock_counts < MAX_STOCKS_TOTAL
        if _sym_sector:
            accepts &= _sector_counts < MAX_PER_SECTOR
        # Duplicate + correlation (serial on reduced set after vectorized filter)
        for idx in np.where(accepts)[0]:
            if symbol in portfolio_states[idx].open_symbols:
                accepts[idx] = False
            elif _sym_correlated:
                for s in portfolio_states[idx].open_symbols:
                    if s in _sym_correlated:
                        accepts[idx] = False
                        break

        if not np.any(accepts):
            continue

        active_indices = np.where(accepts)[0]
        n_active = len(active_indices)

        # v3.53.0: Per-signal volatility-adaptive stop multiplier
        sig_stop_mult = sig.stop_atr_mult

        # V4 PARITY: Vectorized position sizing (Step 2)
        # v3.53.0: FX conversion for international stocks (Bug prevention #22)
        usd_price = entry_price * fold.fx_rate
        act_equities = _equities[active_indices]
        max_position_values = act_equities * POSITION_SIZE_PCT  # 20% cap

        if portfolio_name == "carver" and not (
            futures_margin is not None and futures_margin > 0
        ):
            # CARVER ATR-risk sizing: risk kelly_max_fraction of equity per trade
            # v3.53.0: use per-signal stop mult instead of fixed STOP_ATR_MULT
            stop_distance = sig_stop_mult * atr_val
            if stop_distance > 0:
                act_kelly = kelly_fracs[active_indices]
                atr_shares = (act_equities * act_kelly) / stop_distance
                max_shares = max_position_values / usd_price
                shares_per_combo = np.minimum(atr_shares, max_shares)
            else:
                shares_per_combo = max_position_values / usd_price
        elif futures_margin is not None and futures_margin > 0:
            # Futures: margin-based sizing (Bug prevention #23)
            shares_per_combo = np.floor(max_position_values / futures_margin)
        else:
            shares_per_combo = max_position_values / usd_price

        entry_comms_per_combo = _vectorized_comm(
            shares_per_combo, entry_price, symbol, _fx
        )

        valid_shares_mask = shares_per_combo > 0
        if not np.any(valid_shares_mask):
            continue

        # Per-combo shares for accurate simulation; average for backward-compat Trade objects
        shares = float(np.mean(shares_per_combo[valid_shares_mask]))
        entry_comm_full = float(np.mean(entry_comms_per_combo[valid_shares_mask]))

        # v3.53.0: Avg commission per share for breakeven (matches exit_engine.py)
        avg_comm_per_share = (
            float(
                np.mean(
                    entry_comms_per_combo[valid_shares_mask]
                    / shares_per_combo[valid_shares_mask]
                )
            )
            if np.any(valid_shares_mask)
            else 0.0
        )

        # Gather per-active parameters
        act_rr_ratios = rr_ratios[active_indices]
        act_trail_mults = trail_mults[active_indices]
        act_partial_pcts = partial_pcts[active_indices]
        act_breakeven_pcts = breakeven_pcts[active_indices]
        act_tiered_t1_pcts = tiered_t1_pcts[active_indices]
        act_max_hold_bars = max_hold_bars[active_indices]

        # Initialize state arrays (v3.53.0: per-signal stop mult + per-combo R:R targets)
        if sig.direction == "long":
            stops = np.full(n_active, entry_price - sig_stop_mult * atr_val)
            targets = entry_price + act_rr_ratios * sig_stop_mult * atr_val
        else:
            stops = np.full(n_active, entry_price + sig_stop_mult * atr_val)
            targets = entry_price - act_rr_ratios * sig_stop_mult * atr_val

        # Use per-combo shares (preserves equity-based sizing differences across combos)
        remaining_shares = shares_per_combo.copy()
        remaining_shares[~valid_shares_mask] = 0

        # GPU path: fused CUDA kernel walks all bars in one launch
        if gpu_ctx is not None and n_active >= GPU_MIN_ACTIVE:
            _gpu_signals += 1
            gpu_result = gpu_ctx.bar_walk(
                start_bar=bar_idx,
                entry_price=entry_price,
                entry_atr=atr_val,
                is_long=(sig.direction == "long"),
                stops=stops,
                targets=targets,
                trail_mults=act_trail_mults,
                partial_pcts=act_partial_pcts,
                breakeven_pcts=act_breakeven_pcts,
                tiered_t1_pcts=act_tiered_t1_pcts,
                max_hold_bars=act_max_hold_bars,
                tiered_t2_pct=TIERED_TIER2_PCT,
                tiered_t2_mult=TIERED_TIER2_MULT,
                tiered_t1_mult=TIERED_TIER1_MULT,
            )
            exit_prices = gpu_result.exit_prices
            exit_bars = gpu_result.exit_bars
            exit_reasons = gpu_result.exit_reasons
            partial_prices = gpu_result.partial_prices
            partial_bars = gpu_result.partial_bars
            remaining_shares *= gpu_result.remaining_pct

        else:
            _cpu_signals += 1
            # CPU path: existing numpy vectorized bar walk (unchanged)
            trailing_stops = np.zeros(n_active)
            at_breakeven = np.zeros(n_active, dtype=bool)
            high_water = np.full(n_active, entry_price)
            partial_done = np.zeros(n_active, dtype=bool)
            active_mask = np.ones(n_active, dtype=bool)

            exit_prices = np.full(n_active, np.nan)
            exit_bars = np.full(n_active, -1, dtype=np.int64)
            exit_reasons = np.zeros(n_active, dtype=np.int8)

            partial_prices = np.full(n_active, np.nan)
            partial_bars = np.full(n_active, -1, dtype=np.int64)

            for j in range(bar_idx + 1, n_bars):
                if not np.any(active_mask):
                    break

                price = float(fold.closes[j])
                bar_high = float(fold.highs[j])
                bar_low = float(fold.lows[j])
                curr_atr = (
                    float(fold.atr_values[j])
                    if (j < len(fold.atr_values) and not np.isnan(fold.atr_values[j]))
                    else atr_val
                )

                # Time exit check (portfolio-specific)
                # v3.53.0: SMART/HYBRID only exit if profit < min_profit (keep winners)
                bars_held = j - bar_idx
                if portfolio_name in ("smart", "hybrid"):
                    pnl_for_time = (
                        (price - entry_price) / entry_price * 100
                        if sig.direction == "long"
                        else (entry_price - price) / entry_price * 100
                    )
                    time_exit_mask = (
                        active_mask
                        & (bars_held >= act_max_hold_bars)
                        & (pnl_for_time < _SMART_TIME_EXIT_MIN_PROFIT)
                    )
                else:
                    time_exit_mask = active_mask & (bars_held >= act_max_hold_bars)
                if np.any(time_exit_mask):
                    exit_prices[time_exit_mask] = price
                    exit_bars[time_exit_mask] = j
                    exit_reasons[time_exit_mask] = 6  # time_exit
                    active_mask[time_exit_mask] = False
                    if not np.any(active_mask):
                        break

                if sig.direction == "long":
                    np.maximum(high_water, bar_high, where=active_mask, out=high_water)
                    pnl_pct = (price - entry_price) / entry_price
                    pnl_pct_100 = pnl_pct * 100.0

                    partial_hit = (
                        active_mask & ~partial_done & (pnl_pct_100 >= act_partial_pcts)
                    )
                    if np.any(partial_hit):
                        partial_done[partial_hit] = True
                        partial_prices[partial_hit] = price
                        partial_bars[partial_hit] = j
                        remaining_shares[partial_hit] *= 0.5

                    hit_stop = active_mask & (bar_low <= stops)
                    if np.any(hit_stop):
                        exit_prices[hit_stop] = stops[hit_stop]
                        exit_bars[hit_stop] = j
                        exit_reasons[hit_stop & at_breakeven] = 2
                        exit_reasons[hit_stop & ~at_breakeven] = 1
                        active_mask[hit_stop] = False

                    hit_trail = (
                        active_mask & (trailing_stops > 0) & (bar_low <= trailing_stops)
                    )
                    if np.any(hit_trail):
                        exit_prices[hit_trail] = trailing_stops[hit_trail]
                        exit_bars[hit_trail] = j
                        exit_reasons[hit_trail] = 3
                        active_mask[hit_trail] = False

                    hit_target = active_mask & (bar_high >= targets)
                    if np.any(hit_target):
                        exit_prices[hit_target] = targets[hit_target]
                        exit_bars[hit_target] = j
                        exit_reasons[hit_target] = 4
                        active_mask[hit_target] = False

                    be_eligible = (
                        active_mask & ~at_breakeven & (pnl_pct >= act_breakeven_pcts)
                    )
                    if np.any(be_eligible):
                        # v3.53.0: breakeven includes commission (matches exit_engine.py)
                        stops[be_eligible] = entry_price + avg_comm_per_share
                        at_breakeven[be_eligible] = True

                    trail_eligible = active_mask & at_breakeven
                    if np.any(trail_eligible):
                        eff_mults = act_trail_mults.copy()
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            eff_mults[trail_eligible] = TIERED_TIER2_MULT
                        else:
                            tier1_hit = trail_eligible & (
                                pnl_pct_100 >= act_tiered_t1_pcts
                            )
                            eff_mults[tier1_hit] = TIERED_TIER1_MULT
                        new_trail = (
                            high_water[trail_eligible]
                            - eff_mults[trail_eligible] * curr_atr
                        )
                        trailing_stops[trail_eligible] = np.maximum(
                            trailing_stops[trail_eligible], new_trail
                        )
                        stops[trail_eligible] = np.maximum(
                            stops[trail_eligible], trailing_stops[trail_eligible]
                        )

                else:  # short
                    np.minimum(high_water, bar_low, where=active_mask, out=high_water)
                    pnl_pct = (entry_price - price) / entry_price
                    pnl_pct_100 = pnl_pct * 100.0

                    partial_hit = (
                        active_mask & ~partial_done & (pnl_pct_100 >= act_partial_pcts)
                    )
                    if np.any(partial_hit):
                        partial_done[partial_hit] = True
                        partial_prices[partial_hit] = price
                        partial_bars[partial_hit] = j
                        remaining_shares[partial_hit] *= 0.5

                    hit_stop = active_mask & (bar_high >= stops)
                    if np.any(hit_stop):
                        exit_prices[hit_stop] = stops[hit_stop]
                        exit_bars[hit_stop] = j
                        exit_reasons[hit_stop & at_breakeven] = 2
                        exit_reasons[hit_stop & ~at_breakeven] = 1
                        active_mask[hit_stop] = False

                    hit_trail = (
                        active_mask
                        & (trailing_stops > 0)
                        & (bar_high >= trailing_stops)
                    )
                    if np.any(hit_trail):
                        exit_prices[hit_trail] = trailing_stops[hit_trail]
                        exit_bars[hit_trail] = j
                        exit_reasons[hit_trail] = 3
                        active_mask[hit_trail] = False

                    hit_target = active_mask & (bar_low <= targets)
                    if np.any(hit_target):
                        exit_prices[hit_target] = targets[hit_target]
                        exit_bars[hit_target] = j
                        exit_reasons[hit_target] = 4
                        active_mask[hit_target] = False

                    be_eligible = (
                        active_mask & ~at_breakeven & (pnl_pct >= act_breakeven_pcts)
                    )
                    if np.any(be_eligible):
                        # v3.53.0: breakeven includes commission (matches exit_engine.py)
                        stops[be_eligible] = entry_price - avg_comm_per_share
                        at_breakeven[be_eligible] = True

                    trail_eligible = active_mask & at_breakeven
                    if np.any(trail_eligible):
                        eff_mults = act_trail_mults.copy()
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            eff_mults[trail_eligible] = TIERED_TIER2_MULT
                        else:
                            tier1_hit = trail_eligible & (
                                pnl_pct_100 >= act_tiered_t1_pcts
                            )
                            eff_mults[tier1_hit] = TIERED_TIER1_MULT
                        new_trail = (
                            high_water[trail_eligible]
                            + eff_mults[trail_eligible] * curr_atr
                        )
                        has_existing = trailing_stops[trail_eligible] > 0
                        updated = np.where(
                            has_existing,
                            np.minimum(trailing_stops[trail_eligible], new_trail),
                            new_trail,
                        )
                        trailing_stops[trail_eligible] = updated
                        stops[trail_eligible] = np.minimum(
                            stops[trail_eligible], trailing_stops[trail_eligible]
                        )

            # End of fold: close remaining
            still_active = active_mask
            if np.any(still_active):
                exit_prices[still_active] = fold.closes[-1]
                exit_bars[still_active] = n_bars - 1
                exit_reasons[still_active] = 5

        # Track position opens — Step 5: vectorized counter increments
        _pos_counts[active_indices] += 1
        if _is_crypto_pool:
            _crypto_counts[active_indices] += 1
        elif _is_futures_non_crypto:
            _futures_counts[active_indices] += 1
        elif _is_forex:
            _forex_counts[active_indices] += 1
        elif _sym_is_lev:
            _lev_counts[active_indices] += 1
        else:
            _stock_counts[active_indices] += 1
            if _sym_is_us:
                _us_counts[active_indices] += 1
            elif _sym_is_intl:
                _intl_counts[active_indices] += 1
        if _sym_sector:
            _sector_counts[active_indices] += 1
        # Keep PortfolioState.open_symbols in sync (for duplicate/correlation checks)
        for _k, idx in enumerate(active_indices):
            portfolio_states[idx].open_position(symbol)

        # Build Trade objects
        for k in range(n_active):
            param_idx = int(active_indices[k])
            ex_price = float(exit_prices[k])
            ex_bar = int(exit_bars[k])
            rem = float(remaining_shares[k])

            combo_shares = shares_per_combo[k] if k < len(shares_per_combo) else shares
            combo_entry_comm = (
                entry_comms_per_combo[k]
                if k < len(entry_comms_per_combo)
                else entry_comm_full
            )

            total_pnl = 0.0

            if partial_bars[k] >= 0:
                half = combo_shares * 0.5
                pp = float(partial_prices[k])
                p_pnl = (
                    (pp - entry_price) * half
                    if sig.direction == "long"
                    else (entry_price - pp) * half
                )
                p_comm = calc_comm(half, pp) + calc_comm(half, entry_price)
                p_net = p_pnl - p_comm
                p_pct = p_net / (entry_price * half) * 100
                total_pnl += p_net
                all_trades[param_idx].append(
                    Trade(
                        symbol=symbol,
                        entry_price=entry_price,
                        exit_price=pp,
                        direction=sig.direction,
                        shares=half,
                        pnl=p_net * _fx,  # v3.53.2: USD for cross-symbol aggregation
                        pnl_pct=p_pct,
                        bars_held=int(partial_bars[k]) - bar_idx,
                        exit_reason="partial_a1",
                    )
                )

            exit_comm = calc_comm(rem, ex_price)
            gross = (
                (ex_price - entry_price) * rem
                if sig.direction == "long"
                else (entry_price - ex_price) * rem
            )
            net = gross - combo_entry_comm - exit_comm
            net_pct = net / (entry_price * rem) * 100 if rem > 0 else 0.0
            total_pnl += net
            reason_str = EXIT_REASON_MAP.get(int(exit_reasons[k]), "unknown")

            all_trades[param_idx].append(
                Trade(
                    symbol=symbol,
                    entry_price=entry_price,
                    exit_price=ex_price,
                    direction=sig.direction,
                    shares=rem,
                    pnl=net * _fx,  # v3.53.2: USD for cross-symbol aggregation
                    pnl_pct=net_pct,
                    bars_held=ex_bar - bar_idx,
                    exit_reason=reason_str,
                )
            )

            # v3.53.0: Convert PnL to USD for equity tracking (sizing accuracy)
            # Step 5: Incremental counter decrements + equity update
            _pos_counts[param_idx] -= 1
            if _is_crypto_pool:
                _crypto_counts[param_idx] -= 1
            elif _is_futures_non_crypto:
                _futures_counts[param_idx] -= 1
            elif _is_forex:
                _forex_counts[param_idx] -= 1
            elif _sym_is_lev:
                _lev_counts[param_idx] -= 1
            else:
                _stock_counts[param_idx] -= 1
                if _sym_is_us:
                    _us_counts[param_idx] -= 1
                elif _sym_is_intl:
                    _intl_counts[param_idx] -= 1
            if _sym_sector:
                _sector_counts[param_idx] -= 1
            _equities[param_idx] += total_pnl * _fx
            portfolio_states[param_idx].close_position(symbol, total_pnl * _fx)
            available_after_bar[param_idx] = ex_bar + 1

    if _gpu_signals or _cpu_signals:
        log.info(
            "  [%s] GPU signals: %d, CPU signals: %d (gpu_ctx=%s, n_combos=%d)",
            symbol,
            _gpu_signals,
            _cpu_signals,
            "ready" if gpu_ctx is not None else "none",
            n_params,
        )

    # Verify numpy counter arrays stayed in sync with PortfolioState objects.
    # Drift here means position limit checks were silently wrong for some combos.
    if __debug__:
        for i in range(n_params):
            ps = portfolio_states[i]
            assert _pos_counts[i] == ps.num_positions, (
                f"Counter drift: _pos_counts[{i}]={_pos_counts[i]} vs "
                f"PortfolioState.num_positions={ps.num_positions} (symbol={symbol})"
            )
            assert abs(float(_equities[i]) - ps.equity) < 0.01, (
                f"Equity drift: _equities[{i}]={_equities[i]:.2f} vs "
                f"PortfolioState.equity={ps.equity:.2f} (symbol={symbol})"
            )

    return all_trades


# =============================================================================
# CPCV ENGINE
# =============================================================================


class CPCVParameterOptimizer:
    """
    Combinatorial Purged Cross-Validation for parameter optimization.

    For each parameter combination:
    1. Split data into N chronological folds
    2. For each of C(N,1)=5 paths, use 1 fold as test, rest as train
    3. Apply purge/embargo at train-test boundaries
    4. Simulate trades on test fold (OOS) and train folds (IS)
    5. Aggregate OOS metrics across all paths
    6. Detect overfitting: IS Sharpe / OOS Sharpe > 2.0
    """

    def __init__(self, n_folds: int = N_FOLDS):
        self.n_folds = n_folds
        self.simulator = ParameterizedSimulator()

    def create_fold_indices(self, n_bars: int) -> list[tuple[int, int]]:
        """Split data into N equal chronological folds."""
        fold_size = n_bars // self.n_folds
        folds = []
        for k in range(self.n_folds):
            start = k * fold_size
            end = (k + 1) * fold_size if k < self.n_folds - 1 else n_bars
            folds.append((start, end))
        return folds

    def get_cpcv_paths(self) -> list[tuple[list[int], int]]:
        """Generate C(N,1) = N CPCV paths."""
        paths = []
        for test_fold in range(self.n_folds):
            train_folds = [f for f in range(self.n_folds) if f != test_fold]
            paths.append((train_folds, test_fold))
        return paths

    def apply_purge_embargo(
        self,
        df: pd.DataFrame,
        fold_indices: list[tuple[int, int]],
        train_folds: list[int],
        test_fold: int,
        purge_bars: int,
        embargo_bars: int,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Apply purging and embargo to create clean train/test splits."""
        test_start, test_end = fold_indices[test_fold]
        test_df = df.iloc[test_start:test_end].copy()

        train_indices = []
        for fold_id in train_folds:
            fold_start, fold_end = fold_indices[fold_id]

            # Purge: remove bars at end of fold just before test
            if fold_id == test_fold - 1:
                fold_end = max(fold_start, fold_end - purge_bars)

            # Embargo: remove bars at start of fold just after test
            if fold_id == test_fold + 1:
                fold_start = min(fold_end, fold_start + embargo_bars)

            if fold_start < fold_end:
                train_indices.extend(range(fold_start, fold_end))

        if not train_indices:
            return pd.DataFrame(), test_df

        train_df = df.iloc[train_indices].copy()
        return train_df, test_df

    def evaluate_params_on_symbol(
        self,
        symbol: str,
        df: pd.DataFrame,
        params: ParamSet,
        is_crypto: bool,
    ) -> tuple[list[FoldResult], list[FoldResult]]:
        """
        Run CPCV for one symbol with one parameter set.

        Returns:
            (oos_folds, is_folds): OOS and IS fold results
        """
        n_bars = len(df)
        fold_indices = self.create_fold_indices(n_bars)
        paths = self.get_cpcv_paths()

        purge_bars = PURGE_CRYPTO_BARS if is_crypto else PURGE_STOCK_BARS
        embargo_bars = EMBARGO_CRYPTO_BARS if is_crypto else EMBARGO_STOCK_BARS

        oos_folds = []
        is_folds = []

        for train_fold_ids, test_fold_id in paths:
            train_df, test_df = self.apply_purge_embargo(
                df,
                fold_indices,
                train_fold_ids,
                test_fold_id,
                purge_bars,
                embargo_bars,
            )

            # OOS: simulate on test fold
            if len(test_df) >= MIN_BARS_SIGNAL:
                oos_trades = self.simulator.simulate(test_df, symbol, params, is_crypto)
                oos_metric = compute_fold_metrics(oos_trades, fold_id=test_fold_id)
                oos_folds.append(oos_metric)

            # IS: simulate on train folds
            if len(train_df) >= MIN_BARS_SIGNAL:
                is_trades = self.simulator.simulate(train_df, symbol, params, is_crypto)
                is_metric = compute_fold_metrics(is_trades, fold_id=test_fold_id)
                is_folds.append(is_metric)

        return oos_folds, is_folds

    def evaluate_param_set(
        self,
        param_set: ParamSet,
        data: dict[str, tuple[pd.DataFrame, bool]],
        asset_class: str,
    ) -> ParamResult:
        """
        Evaluate a parameter set across all symbols.

        Args:
            param_set: Parameters to test
            data: Dict of symbol -> (DataFrame, is_crypto)
            asset_class: 'crypto', 'stock', or 'combined'

        Returns:
            ParamResult with aggregated metrics
        """
        all_oos_folds = []
        all_is_folds = []

        for symbol, (df, is_crypto_sym) in data.items():
            oos, is_ = self.evaluate_params_on_symbol(
                symbol, df, param_set, is_crypto_sym
            )
            all_oos_folds.extend(oos)
            all_is_folds.extend(is_)

        result = ParamResult(params=param_set, asset_class=asset_class)

        if all_oos_folds:
            oos_sharpes = [f.sharpe for f in all_oos_folds]
            oos_pfs = [f.profit_factor for f in all_oos_folds]
            oos_wrs = [f.win_rate for f in all_oos_folds]
            oos_dds = [f.max_drawdown for f in all_oos_folds]
            oos_trades = sum(f.trade_count for f in all_oos_folds)

            result.oos_sharpe = float(np.mean(oos_sharpes))
            result.oos_sharpe_std = (
                float(np.std(oos_sharpes)) if len(oos_sharpes) > 1 else 0.0
            )
            result.oos_pf = float(np.mean(oos_pfs))
            result.oos_wr = float(np.mean(oos_wrs))
            result.oos_max_dd = float(np.mean(oos_dds))
            result.oos_total_trades = oos_trades
            result.oos_net_pnl = sum(f.net_pnl for f in all_oos_folds)
            result.fold_results = all_oos_folds

        if all_is_folds:
            is_sharpes = [f.sharpe for f in all_is_folds]
            result.is_sharpe = float(np.mean(is_sharpes))

        # Overfitting detection (all 4 quadrants)
        if result.oos_sharpe > 0 and result.is_sharpe > 0:
            result.overfitting_ratio = result.is_sharpe / result.oos_sharpe
            result.is_overfit = result.overfitting_ratio > 2.0
        elif result.is_sharpe > 0 and result.oos_sharpe <= 0:
            result.overfitting_ratio = float("inf")
            result.is_overfit = True
        elif result.is_sharpe <= 0 and result.oos_sharpe <= 0:
            # Both negative: if IS less negative, it overfitted to noise
            if result.oos_sharpe < 0 and result.is_sharpe < 0:
                result.overfitting_ratio = abs(result.is_sharpe / result.oos_sharpe)
                result.is_overfit = result.overfitting_ratio < 0.5
            else:
                result.overfitting_ratio = 1.0
                result.is_overfit = False
        else:
            # IS <= 0, OOS > 0: underperformance in-sample (rare, not overfit)
            result.overfitting_ratio = 0.0
            result.is_overfit = False

        return result

    def precompute_all(
        self,
        data: dict[str, tuple[pd.DataFrame, bool]],
        regime_map: dict[str, str] | None = None,
        vix_daily: dict[str, float] | None = None,
        compute_portfolio_flags: bool = False,
    ) -> dict[tuple[str, int, str], PrecomputedFold]:
        """Pre-compute signals for ALL (symbol, fold) combinations. Called ONCE.

        This is the Layer 1 integration point. For each symbol in the dataset,
        it creates CPCV fold splits and pre-computes signals on each fold.

        Args:
            data: Symbol data (df, is_crypto)
            regime_map: Dict[date_str] -> regime (BULL/BEAR/NEUTRAL/EXTREME_BEAR)
                       Signals during EXTREME_BEAR are marked as regime_blocked
            vix_daily: Dict[date_str] -> VIX close (for dynamic R:R in multi-portfolio)
            compute_portfolio_flags: If True, compute per-portfolio entry flags

        Returns:
            Dict mapping (symbol, test_fold_id, 'oos'/'is') -> PrecomputedFold
        """
        precomputed = {}
        total_signals = 0
        blocked_signals = 0
        n_symbols = len(data)

        for sym_idx, (symbol, (df, is_crypto_sym)) in enumerate(data.items()):
            n_bars = len(df)
            fold_indices = self.create_fold_indices(n_bars)
            paths = self.get_cpcv_paths()

            purge = PURGE_CRYPTO_BARS if is_crypto_sym else PURGE_STOCK_BARS
            embargo = EMBARGO_CRYPTO_BARS if is_crypto_sym else EMBARGO_STOCK_BARS

            for train_fold_ids, test_fold_id in paths:
                train_df, test_df = self.apply_purge_embargo(
                    df, fold_indices, train_fold_ids, test_fold_id, purge, embargo
                )

                # OOS fold
                if len(test_df) >= MIN_BARS_SIGNAL:
                    key = (symbol, test_fold_id, "oos")
                    fold = self.simulator.precompute_fold_signals(
                        test_df,
                        symbol,
                        is_crypto_sym,
                        regime_map=regime_map,
                        vix_daily=vix_daily,
                        compute_portfolio_flags=compute_portfolio_flags,
                    )
                    precomputed[key] = fold
                    total_signals += len(fold.signals)
                    blocked_signals += sum(1 for s in fold.signals if s.regime_blocked)

                # IS fold
                if len(train_df) >= MIN_BARS_SIGNAL:
                    key = (symbol, test_fold_id, "is")
                    fold = self.simulator.precompute_fold_signals(
                        train_df,
                        symbol,
                        is_crypto_sym,
                        regime_map=regime_map,
                        vix_daily=vix_daily,
                        compute_portfolio_flags=compute_portfolio_flags,
                    )
                    precomputed[key] = fold
                    total_signals += len(fold.signals)
                    blocked_signals += sum(1 for s in fold.signals if s.regime_blocked)

            log.info(
                f"  [{sym_idx + 1}/{n_symbols}] {symbol}: "
                f"{len(df)} bars, {total_signals} signals so far"
            )

        log.info(
            f"  Pre-computed {len(precomputed)} folds, "
            f"{total_signals} total entry signals ({blocked_signals} regime-blocked)"
        )
        return precomputed

    def aggregate_batch_results(
        self,
        grid: list[ParamSet],
        batch_results: dict[tuple[str, int, str], list[list[Trade]]],
        data: dict[str, tuple[pd.DataFrame, bool]],
        asset_class: str,
    ) -> list[ParamResult]:
        """Aggregate batch simulation results into ParamResult objects.

        Collects trades from all (symbol, fold) batch results for each parameter
        combo and computes the same aggregated metrics as evaluate_param_set().
        """
        paths = self.get_cpcv_paths()
        symbols = list(data.keys())
        n_params = len(grid)
        results = []

        for param_idx in range(n_params):
            all_oos_folds = []
            all_is_folds = []

            for symbol in symbols:
                for _, test_fold_id in paths:
                    oos_key = (symbol, test_fold_id, "oos")
                    if oos_key in batch_results:
                        trades = batch_results[oos_key][param_idx]
                        all_oos_folds.append(compute_fold_metrics(trades, test_fold_id))

                    is_key = (symbol, test_fold_id, "is")
                    if is_key in batch_results:
                        trades = batch_results[is_key][param_idx]
                        all_is_folds.append(compute_fold_metrics(trades, test_fold_id))

            result = ParamResult(params=grid[param_idx], asset_class=asset_class)

            if all_oos_folds:
                oos_sharpes = [f.sharpe for f in all_oos_folds]
                oos_pfs = [f.profit_factor for f in all_oos_folds]
                oos_wrs = [f.win_rate for f in all_oos_folds]
                oos_dds = [f.max_drawdown for f in all_oos_folds]
                oos_trades = sum(f.trade_count for f in all_oos_folds)

                result.oos_sharpe = float(np.mean(oos_sharpes))
                result.oos_sharpe_std = (
                    float(np.std(oos_sharpes)) if len(oos_sharpes) > 1 else 0.0
                )
                result.oos_pf = float(np.mean(oos_pfs))
                result.oos_wr = float(np.mean(oos_wrs))
                result.oos_max_dd = float(np.mean(oos_dds))
                result.oos_total_trades = oos_trades
                result.fold_results = all_oos_folds

            if all_is_folds:
                is_sharpes = [f.sharpe for f in all_is_folds]
                result.is_sharpe = float(np.mean(is_sharpes))

            # Overfitting detection (same logic as evaluate_param_set)
            if result.oos_sharpe > 0 and result.is_sharpe > 0:
                result.overfitting_ratio = result.is_sharpe / result.oos_sharpe
                result.is_overfit = result.overfitting_ratio > 2.0
            elif result.is_sharpe > 0 and result.oos_sharpe <= 0:
                result.overfitting_ratio = float("inf")
                result.is_overfit = True
            else:
                result.overfitting_ratio = 1.0
                result.is_overfit = False

            results.append(result)

        return results


# =============================================================================
# PARALLEL WORKER (must be top-level for pickle on Windows)
# =============================================================================


def _evaluate_param_worker(args_tuple):
    """
    Worker function for ProcessPoolExecutor.

    Must be a top-level function (not a method) so it can be pickled on Windows.
    Each worker creates its own CPCVParameterOptimizer instance (and thus its
    own UnifiedSignalScorer) to avoid shared state between processes.

    Args:
        args_tuple: (param_set, data_dict, asset_class, n_folds)

    Returns:
        ParamResult for this parameter combination
    """
    param_set, data_dict, asset_class, n_folds = args_tuple
    optimizer = CPCVParameterOptimizer(n_folds=n_folds)
    return optimizer.evaluate_param_set(param_set, data_dict, asset_class)


# =============================================================================
# DATA DOWNLOADING
# =============================================================================

# VIX thresholds for regime detection (standard values)
VIX_COMPLACENT = 15.0
VIX_ELEVATED = 25.0
VIX_PANIC = 35.0


def download_vix_data(months: int = DATA_MONTHS) -> pd.DataFrame | None:
    """Download VIX data for regime detection."""
    try:
        end = datetime.now()
        start = end - timedelta(days=months * 30 + 10)
        ticker = yf.Ticker("^VIX")
        df = ticker.history(start=start, end=end, interval="1d")
        if df is not None and len(df) > 50:
            log.info(f"  Downloaded VIX: {len(df)} bars for regime detection")
            return df
    except Exception as e:
        log.warning(f"  VIX download failed: {e}")
    return None


def calculate_regime_for_dates(vix_df: pd.DataFrame | None) -> dict[str, str]:
    """Calculate regime for each date. Returns dict[date_str] -> regime."""
    if vix_df is None or vix_df.empty:
        return {}

    regime_map = {}
    for idx, row in vix_df.iterrows():
        date_str = (
            idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        )
        vix_val = row["Close"]
        if vix_val >= VIX_PANIC:
            regime_map[date_str] = "EXTREME_BEAR"
        elif vix_val >= VIX_ELEVATED:
            regime_map[date_str] = "BEAR"
        elif vix_val <= VIX_COMPLACENT:
            regime_map[date_str] = "BULL"
        else:
            regime_map[date_str] = "NEUTRAL"

    return regime_map


def download_data(
    symbols: list[str], interval: str, months: int = DATA_MONTHS
) -> dict[str, pd.DataFrame]:
    """Download historical data for symbols."""
    data = {}
    end = datetime.now()
    start = end - timedelta(days=months * 30 + 10)

    for sym in symbols:
        try:
            log.info(f"  Downloading {sym} ({interval}, {months}mo)...")
            ticker = yf.Ticker(sym)
            df = ticker.history(start=start, end=end, interval=interval)
            if df is not None and len(df) >= MIN_BARS_SIGNAL + 50:
                data[sym] = df
                log.info(
                    f"    {sym}: {len(df)} bars [{df.index[0].strftime('%Y-%m-%d')} -> {df.index[-1].strftime('%Y-%m-%d')}]"
                )
            else:
                bars = len(df) if df is not None else 0
                log.warning(f"    {sym}: insufficient data ({bars} bars)")
        except Exception as e:
            log.warning(f"    {sym}: download failed: {e}")

    return data


# =============================================================================
# OUTPUT
# =============================================================================


def print_results_table(results: list[ParamResult], title: str, top_n: int = 20):
    """Print a ranked table of parameter results."""
    # Sort by OOS Sharpe descending
    sorted_results = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)

    print()
    print("=" * 140)
    print(f"  {title}")
    print(
        f"  Ranked by OOS Sharpe Ratio (annualized) | {len(results)} combinations tested"
    )
    print("=" * 140)
    print(
        f"{'Rank':>4} | {'R:R':>4} | {'Score':>5} | {'Tr_S':>4} | {'Tr_C':>4} | {'PE%':>4} | "
        f"{'BE%':>4} | {'T1%':>4} | "
        f"{'OOS Sharpe':>10} | {'OOS PF':>6} | {'OOS WR%':>7} | "
        f"{'OOS MaxDD':>9} | {'Trades':>6} | {'IS/OOS':>6} | {'Fit':>4}"
    )
    print("-" * 140)

    for i, r in enumerate(sorted_results[:top_n]):
        overfit_flag = "OFIT" if r.is_overfit else "OK"
        print(
            f"{i + 1:>4} | {r.params.rr_ratio:>4.1f} | {r.params.min_score:>5} | "
            f"{r.params.trail_stock:>4.1f} | {r.params.trail_crypto:>4.1f} | "
            f"{r.params.partial_exit_pct:>4.1f} | "
            f"{r.params.breakeven_pct:>4.2f} | {r.params.tiered_tier1_pct:>4.1f} | "
            f"{r.oos_sharpe:>10.3f} | "
            f"{r.oos_pf:>6.2f} | {r.oos_wr:>6.1f}% | "
            f"{r.oos_max_dd:>8.2f}% | {r.oos_total_trades:>6} | "
            f"{r.overfitting_ratio:>6.2f} | {overfit_flag:>4}"
        )

    print("-" * 120)

    if sorted_results:
        best = sorted_results[0]
        print(
            f"\n  BEST: R:R={best.params.rr_ratio} Score>={best.params.min_score} "
            f"Trail_S={best.params.trail_stock} Trail_C={best.params.trail_crypto} "
            f"PE={best.params.partial_exit_pct}%"
        )
        print(
            f"        BE={best.params.breakeven_pct}% T1={best.params.tiered_tier1_pct}%"
        )
        print(
            f"        OOS Sharpe={best.oos_sharpe:.3f} PF={best.oos_pf:.2f} "
            f"WR={best.oos_wr:.1f}% MaxDD={best.oos_max_dd:.2f}%"
        )
        if best.is_overfit:
            print(
                f"        WARNING: Potential overfitting detected (IS/OOS = {best.overfitting_ratio:.2f})"
            )

    print()


def print_comparison(current_config: dict, best_result: ParamResult, asset_class: str):
    """Print comparison of current vs CPCV-optimized parameters."""
    print(f"\n  --- {asset_class.upper()} Parameter Comparison ---")
    print(
        f"  {'Parameter':<25} | {'Current':>10} | {'CPCV Optimal':>12} | {'Change':>10}"
    )
    print(f"  {'-' * 25}-+-{'-' * 10}-+-{'-' * 12}-+-{'-' * 10}")

    params = best_result.params
    comparisons = [
        (
            "R:R Ratio",
            current_config.get("rr_ratio", "3.0/2.0"),
            f"{params.rr_ratio:.1f}",
        ),
        ("Min Score", current_config.get("min_score", 45), params.min_score),
        (
            "Trail Stock (ATR)",
            current_config.get("trail_stock", 2.0),
            f"{params.trail_stock:.1f}",
        ),
        (
            "Trail Crypto (ATR)",
            current_config.get("trail_crypto", 1.5),
            f"{params.trail_crypto:.1f}",
        ),
        (
            "Partial Exit %",
            current_config.get("partial_exit", 2.5),
            f"{params.partial_exit_pct:.1f}",
        ),
        (
            "Breakeven %",
            current_config.get("breakeven", 0.75),
            f"{params.breakeven_pct:.2f}",
        ),
        (
            "Tiered T1 %",
            current_config.get("tiered_t1", 1.5),
            f"{params.tiered_tier1_pct:.1f}",
        ),
    ]

    for name, current, optimal in comparisons:
        change = "SAME" if str(current) == str(optimal) else f"{current} -> {optimal}"
        print(f"  {name:<25} | {str(current):>10} | {str(optimal):>12} | {change:>10}")


def save_results(
    all_results: dict[str, list[ParamResult]], current_params: dict
) -> Path:
    """Save optimization results to JSON."""
    output_path = ROOT / "backtests" / "cpcv_optimization_results.json"

    def format_results(results: list[ParamResult]) -> list[dict]:
        sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)
        formatted = []
        for i, r in enumerate(sorted_r):
            formatted.append(
                {
                    "rank": i + 1,
                    "params": {
                        "rr_ratio": r.params.rr_ratio,
                        "min_score": r.params.min_score,
                        "trail_stock": r.params.trail_stock,
                        "trail_crypto": r.params.trail_crypto,
                        "partial_exit_pct": r.params.partial_exit_pct,
                        "breakeven_pct": r.params.breakeven_pct,
                        "tiered_tier1_pct": r.params.tiered_tier1_pct,
                    },
                    "oos_metrics": {
                        "sharpe": round(r.oos_sharpe, 4),
                        "sharpe_std": round(r.oos_sharpe_std, 4),
                        "profit_factor": round(r.oos_pf, 4),
                        "win_rate": round(r.oos_wr, 2),
                        "max_drawdown": round(r.oos_max_dd, 2),
                        "total_trades": r.oos_total_trades,
                        "consistency": round(r.consistency, 2),
                    },
                    "is_sharpe": round(r.is_sharpe, 4),
                    "overfitting_ratio": round(r.overfitting_ratio, 4)
                    if not np.isinf(r.overfitting_ratio)
                    else "inf",
                    "is_overfit": r.is_overfit,
                    "fold_details": [
                        {
                            "fold_id": f.fold_id,
                            "sharpe": round(f.sharpe, 4),
                            "pf": round(f.profit_factor, 4),
                            "wr": round(f.win_rate, 2),
                            "trades": f.trade_count,
                            "pnl": round(f.net_pnl, 2),
                        }
                        for f in r.fold_results
                    ],
                }
            )
        return formatted

    output = {
        "optimization_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "method": "CPCV (Combinatorial Purged Cross-Validation)",
        "reference": "Marcos Lopez de Prado - Advances in Financial Machine Learning",
        "cpcv_config": {
            "n_folds": N_FOLDS,
            "k_test_folds": 1,
            "n_paths": N_FOLDS,
            "purge_bars_crypto": PURGE_CRYPTO_BARS,
            "embargo_bars_crypto": EMBARGO_CRYPTO_BARS,
            "purge_bars_stock": PURGE_STOCK_BARS,
            "embargo_bars_stock": EMBARGO_STOCK_BARS,
        },
        "symbols": {
            "crypto": CRYPTO_SYMBOLS,
            "stocks": STOCK_SYMBOLS,
        },
        "current_config": current_params,
        "results": {},
    }

    for asset_class, results in all_results.items():
        formatted = format_results(results)
        output["results"][asset_class] = {
            "total_combinations": len(results),
            "best_params": formatted[0] if formatted else None,
            "top_10": formatted[:10],
            "full_ranking": formatted,
        }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    log.info(f"Results saved to {output_path}")
    return output_path


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="CPCV Parameter Optimizer - Robust parameter tuning using "
        "Combinatorial Purged Cross-Validation"
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Use reduced parameter grid for faster testing",
    )
    parser.add_argument(
        "--workers",
        "-w",
        type=int,
        default=0,
        help="Parallel workers (0=auto, uses all CPU cores minus 1)",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable debug logging"
    )
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="Use original sequential method (no pre-computation)",
    )
    parser.add_argument(
        "--no-gpu",
        action="store_true",
        help="Force numpy-only, disable CuPy GPU acceleration",
    )
    parser.add_argument(
        "--no-extended",
        action="store_true",
        help="Use original 864-combo grid (no breakeven/tiered params)",
    )
    args = parser.parse_args()

    # Resolve worker count: 0 = auto-detect
    if args.workers <= 0:
        args.workers = max(1, os.cpu_count() - 1)
    log.info(f"Workers: {args.workers} (CPU cores: {os.cpu_count()})")
    if not args.legacy:
        if not args.no_gpu:
            _init_gpu()
        gpu_status = (
            "GPU (CuPy)" if (GPU_AVAILABLE and not args.no_gpu) else "CPU (numpy)"
        )
        log.info(f"Acceleration: Pre-compute + Vectorized batch [{gpu_status}]")

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    print()
    print("=" * 80)
    print("  CPCV Parameter Optimizer (Lopez de Prado)")
    print("  Combinatorial Purged Cross-Validation for Robust Backtesting")
    print("=" * 80)
    print()

    # Build parameter grid
    extended = not args.no_extended
    grid = build_param_grid(quick=args.quick, extended=extended)
    mode_str = "quick" if args.quick else ("extended" if extended else "original")
    log.info(f"Parameter grid: {len(grid)} combinations ({mode_str} mode)")

    # Current config values for comparison
    current_params = {
        "rr_ratio": "3.0/2.0 (target 3x ATR / stop 2x ATR)",
        "min_score": 45,
        "trail_stock": 2.0,
        "trail_crypto": 1.5,
        "partial_exit": 2.5,
        "breakeven": 0.75,
        "tiered_t1": 1.5,
    }

    # Download data
    print("\n--- Downloading Data ---")
    log.info("Downloading crypto data...")
    crypto_data_raw = download_data(CRYPTO_SYMBOLS, CRYPTO_INTERVAL, months=DATA_MONTHS)
    log.info("Downloading stock data...")
    stock_data_raw = download_data(STOCK_SYMBOLS, STOCK_INTERVAL, months=DATA_MONTHS)

    if not crypto_data_raw and not stock_data_raw:
        log.error("No data downloaded. Aborting.")
        return

    # Prepare data dicts with is_crypto flag
    crypto_data = {sym: (df, True) for sym, df in crypto_data_raw.items()}
    stock_data = {sym: (df, False) for sym, df in stock_data_raw.items()}
    combined_data = {**crypto_data, **stock_data}

    log.info(f"Data ready: {len(crypto_data)} crypto, {len(stock_data)} stocks")

    # Download VIX for regime detection
    log.info("Downloading VIX data for regime detection...")
    vix_df = download_vix_data(months=DATA_MONTHS)
    regime_map = calculate_regime_for_dates(vix_df)
    if regime_map:
        regime_counts = {}
        for regime in regime_map.values():
            regime_counts[regime] = regime_counts.get(regime, 0) + 1
        log.info(f"Regime map: {len(regime_map)} days - {regime_counts}")
    else:
        log.warning(
            "No VIX data - proceeding without regime filter (all signals allowed)"
        )

    # Run CPCV optimization
    optimizer = CPCVParameterOptimizer(n_folds=N_FOLDS)
    all_results: dict[str, list[ParamResult]] = {}

    datasets = []
    if crypto_data:
        datasets.append(("crypto", crypto_data))
    if stock_data:
        datasets.append(("stock", stock_data))
    if crypto_data and stock_data:
        datasets.append(("combined", combined_data))

    n_workers = args.workers
    use_gpu = GPU_AVAILABLE and not args.no_gpu

    for asset_class, data in datasets:
        start_time = time.time()

        if not args.legacy:
            # =========================================================
            # FAST PATH: Pre-compute + Vectorized Batch (L1 + L2 + L3)
            # =========================================================
            print(f"\n--- CPCV Optimization: {asset_class.upper()} [FAST] ---")

            # Phase 1: Pre-compute signals (once, ~30-60 seconds)
            log.info(f"  Phase 1: Pre-computing signals for {asset_class}...")
            phase1_start = time.time()
            precomputed = optimizer.precompute_all(data, regime_map=regime_map)
            phase1_time = time.time() - phase1_start
            log.info(f"  Phase 1 complete in {phase1_time:.1f}s")

            # Phase 2: Batch simulate all parameter combos per fold
            log.info(
                f"  Phase 2: Batch simulating {len(grid)} param combos "
                f"across {len(precomputed)} folds..."
            )
            phase2_start = time.time()
            batch_results = {}
            fold_count = 0
            for key, fold_data in precomputed.items():
                batch_results[key] = batch_simulate_entries(
                    fold_data, grid, use_gpu=use_gpu
                )
                fold_count += 1
                if fold_count % 5 == 0 or fold_count == len(precomputed):
                    log.info(f"    Fold {fold_count}/{len(precomputed)} done")
            phase2_time = time.time() - phase2_start
            log.info(f"  Phase 2 complete in {phase2_time:.1f}s")

            # Phase 3: Aggregate results
            log.info("  Phase 3: Aggregating results...")
            results = optimizer.aggregate_batch_results(
                grid, batch_results, data, asset_class
            )

        else:
            # =========================================================
            # LEGACY PATH: Original sequential/parallel method
            # =========================================================
            print(
                f"\n--- CPCV Optimization: {asset_class.upper()} "
                f"[LEGACY, {n_workers} workers] ---"
            )
            log.info(
                f"Running {len(grid)} parameter combinations for "
                f"{asset_class} using {n_workers} parallel workers..."
            )

            if n_workers <= 1:
                results = []
                for idx, param_set in enumerate(grid):
                    if (idx + 1) % max(1, len(grid) // 10) == 0 or idx == 0:
                        elapsed = time.time() - start_time
                        rate = (idx + 1) / elapsed if elapsed > 0 else 0
                        eta = (len(grid) - idx - 1) / rate if rate > 0 else 0
                        log.info(
                            f"  [{asset_class}] {idx + 1}/{len(grid)} "
                            f"({(idx + 1) / len(grid) * 100:.0f}%) - "
                            f"ETA: {eta:.0f}s - {param_set}"
                        )
                    result = optimizer.evaluate_param_set(param_set, data, asset_class)
                    results.append(result)
            else:
                worker_args = [
                    (param_set, data, asset_class, N_FOLDS) for param_set in grid
                ]
                results = []
                completed = 0
                total = len(grid)

                with ProcessPoolExecutor(max_workers=n_workers) as executor:
                    futures = {
                        executor.submit(_evaluate_param_worker, arg): arg
                        for arg in worker_args
                    }
                    for future in as_completed(futures):
                        completed += 1
                        try:
                            result = future.result()
                            results.append(result)
                        except Exception as e:
                            log.error(f"  Worker error: {e}")

                        if completed % max(1, total // 20) == 0 or completed == total:
                            elapsed = time.time() - start_time
                            rate = completed / elapsed if elapsed > 0 else 0
                            eta = (total - completed) / rate if rate > 0 else 0
                            log.info(
                                f"  [{asset_class}] {completed}/{total} "
                                f"({completed / total * 100:.0f}%) - "
                                f"ETA: {eta:.0f}s ({rate:.1f} combos/s)"
                            )

        elapsed = time.time() - start_time
        log.info(
            f"  {asset_class} complete: {len(results)} combinations in {elapsed:.0f}s"
        )
        all_results[asset_class] = results

    # Print results
    for asset_class, results in all_results.items():
        title = f"CPCV Results - {asset_class.upper()}"
        print_results_table(results, title, top_n=15)

    # Print comparisons with current config
    for asset_class, results in all_results.items():
        if results:
            sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)
            # Find best non-overfit result
            best = None
            for r in sorted_r:
                if not r.is_overfit and r.oos_total_trades >= 5:
                    best = r
                    break
            if best is None and sorted_r:
                best = sorted_r[0]
            if best:
                print_comparison(current_params, best, asset_class)

    # Summary of best parameters
    print("\n" + "=" * 80)
    print("  OPTIMIZATION SUMMARY")
    print("=" * 80)

    for asset_class, results in all_results.items():
        sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)
        # Best robust (non-overfit with min trades)
        best_robust = None
        for r in sorted_r:
            if not r.is_overfit and r.oos_total_trades >= 5:
                best_robust = r
                break

        if best_robust:
            p = best_robust.params
            print(f"\n  {asset_class.upper()} - Best Robust Parameters:")
            print(f"    R:R Ratio:         {p.rr_ratio}")
            print(f"    Min Score:         {p.min_score}")
            print(f"    Trail Stock (ATR): {p.trail_stock}")
            print(f"    Trail Crypto (ATR):{p.trail_crypto}")
            print(f"    Partial Exit %:    {p.partial_exit_pct}")
            print(
                f"    OOS Sharpe:        {best_robust.oos_sharpe:.3f} (std={best_robust.oos_sharpe_std:.3f})"
            )
            print(f"    OOS PF:            {best_robust.oos_pf:.2f}")
            print(f"    OOS Win Rate:      {best_robust.oos_wr:.1f}%")
            print(f"    OOS Max DD:        {best_robust.oos_max_dd:.2f}%")
            print(
                f"    Consistency:       {best_robust.consistency:.0%} folds profitable"
            )
            print(
                f"    IS/OOS Ratio:      {best_robust.overfitting_ratio:.2f} (< 2.0 = robust)"
            )
        else:
            print(
                f"\n  {asset_class.upper()} - No robust parameters found (all overfit or insufficient trades)"
            )

    # Overfitting analysis
    print("\n" + "=" * 80)
    print("  OVERFITTING ANALYSIS")
    print("=" * 80)

    for asset_class, results in all_results.items():
        overfit_count = sum(1 for r in results if r.is_overfit)
        total = len(results)
        pct = overfit_count / total * 100 if total > 0 else 0
        print(
            f"\n  {asset_class.upper()}: {overfit_count}/{total} ({pct:.0f}%) combinations flagged as overfit"
        )
        if overfit_count > 0:
            overfit_results = [r for r in results if r.is_overfit]
            avg_ratio = np.mean(
                [
                    r.overfitting_ratio
                    for r in overfit_results
                    if not np.isinf(r.overfitting_ratio)
                ]
            )
            print(f"    Avg IS/OOS Sharpe ratio among overfit: {avg_ratio:.2f}")

    # Save results
    output_path = save_results(all_results, current_params)
    print(f"\n  Results saved: {output_path}")
    print()


if __name__ == "__main__":
    main()
