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

Usage:
    python backtests/cpcv_parameter_optimizer.py
    python backtests/cpcv_parameter_optimizer.py --quick     # Reduced grid
    python backtests/cpcv_parameter_optimizer.py --workers 4  # Parallel workers

Created: 2026-01-26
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
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

# Setup path
ROOT = Path(__file__).resolve().parent.parent
import numpy as np
import pandas as pd
import yfinance as yf

# GPU acceleration: CuPy is a drop-in numpy replacement that runs on NVIDIA GPU
try:
    import cupy as cp

    GPU_AVAILABLE = True
except ImportError:
    cp = np  # Fallback: use numpy as "cupy"
    GPU_AVAILABLE = False

from src.core.commission import CommissionSchedule, calculate_commission

# src/core imports for parity with paper_trader_v4
from src.core.trading_config import TradingConfig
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
SIGNAL_EVERY_N = 6  # Signal every 6 bars for speed
MIN_BARS_SIGNAL = 50  # Minimum bars for indicators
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

# Symbols for optimization (expanded for robustness)
# Crypto: 8 symbols (Layer1 + DeFi + Legacy)
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",  # Major (from original)
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",  # Layer1 + DeFi
    "ADA-USD",
    "NEAR-USD",  # Layer1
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


def build_param_grid(quick: bool = False, extended: bool = True) -> List[ParamSet]:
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
class Trade:
    """A completed trade from the simulation."""

    entry_price: float
    exit_price: float
    direction: str
    shares: float
    pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str


@dataclass
class PrecomputedSignal:
    """A signal pre-computed for one bar (parameter-independent)."""

    bar_index: int
    score: float  # abs(signal.score)
    entry_quality: str  # 'EXCELLENT' or 'GOOD' (pre-filtered)
    direction: str  # 'long' or 'short'
    regime_blocked: bool = False  # True if VIX > panic (EXTREME_BEAR)
    calendar_blocked: bool = False  # True if stock on weekend


@dataclass
class PrecomputedFold:
    """All pre-computed data for one (symbol, fold) combination."""

    symbol: str
    is_crypto: bool
    closes: np.ndarray  # float64
    highs: np.ndarray  # float64
    lows: np.ndarray  # float64
    atr_values: np.ndarray  # float64
    signals: List[PrecomputedSignal]


@dataclass
class FoldResult:
    """Result from a single CPCV fold."""

    fold_id: int
    sharpe: float = 0.0
    profit_factor: float = 0.0
    win_rate: float = 0.0
    max_drawdown: float = 0.0
    net_pnl: float = 0.0
    trade_count: int = 0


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
    is_sharpe: float = 0.0  # In-sample Sharpe for overfitting detection
    overfitting_ratio: float = 0.0  # IS/OOS Sharpe ratio
    is_overfit: bool = False
    fold_results: List[FoldResult] = field(default_factory=list)

    @property
    def consistency(self) -> float:
        """Fraction of folds with positive Sharpe."""
        if not self.fold_results:
            return 0.0
        positive = sum(1 for f in self.fold_results if f.sharpe > 0)
        return positive / len(self.fold_results)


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
    ) -> List[Trade]:
        """
        Simulate trades on a DataFrame with given parameters.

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
        regime_map: Optional[Dict[str, str]] = None,
    ) -> PrecomputedFold:
        """Pre-compute all signals and ATR for a fold. Called ONCE per (symbol, fold).

        This is Layer 1 of the optimization: signals depend on (symbol, fold_data,
        bar_index) but NOT on parameters. Pre-computing them avoids 864x redundant
        generate_signal() calls during the parameter sweep.

        Now includes REGIME FILTERING: signals during EXTREME_BEAR (VIX>35) are marked
        as regime_blocked and skipped during simulation.
        """
        closes = df["Close"].values.astype(np.float64)
        highs = df["High"].values.astype(np.float64)
        lows = df["Low"].values.astype(np.float64)
        atr_values = calculate_atr(highs, lows, closes, period=14)

        # Get bar dates for regime lookup and weekday for calendar check
        bar_dates = [
            idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            for idx in df.index
        ]
        bar_weekdays = [
            idx.weekday() if hasattr(idx, "weekday") else 0 for idx in df.index
        ]  # 0=Monday, 6=Sunday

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
            if regime_map and i < len(bar_dates):
                bar_date = bar_dates[i]
                regime = regime_map.get(bar_date, "NEUTRAL")
                if regime == "EXTREME_BEAR":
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

            signals.append(
                PrecomputedSignal(
                    bar_index=i,
                    score=abs(signal.score),
                    entry_quality=signal.entry_quality,
                    direction=direction,
                    regime_blocked=regime_blocked,
                    calendar_blocked=calendar_blocked,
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
        )


# =============================================================================
# METRICS CALCULATION
# =============================================================================


def compute_fold_metrics(trades: List[Trade], fold_id: int) -> FoldResult:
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

    # Sharpe ratio from trade returns
    returns = [t.pnl_pct for t in trades]
    if len(returns) >= 2:
        mean_ret = np.mean(returns)
        std_ret = np.std(returns, ddof=1)
        if std_ret > 0:
            sharpe = mean_ret / std_ret
            # Annualize: scale by sqrt of estimated annual trades
            # Conservative: assume trades per fold extrapolate to yearly
            n_trades = len(trades)
            annualization = np.sqrt(min(n_trades * (252 / 60), 252))
            sharpe *= annualization
        else:
            sharpe = 0.0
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


EXIT_REASON_MAP = {
    0: "none",
    1: "stop",
    2: "breakeven_stop",
    3: "trailing",
    4: "target",
    5: "end_of_fold",
}

# =============================================================================
# BATCH SIMULATION (Layer 2: numpy vectorized + Layer 3: CuPy GPU)
# =============================================================================


def batch_simulate_entries(
    fold: PrecomputedFold, param_grid: List[ParamSet], use_gpu: bool = True
) -> List[List[Trade]]:
    """
    Simulate ALL parameter combos for one pre-computed fold simultaneously.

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
    is_crypto = fold.is_crypto
    n_bars = len(fold.closes)
    symbol = fold.symbol

    # Use src/core commission for V4 parity
    def calc_comm(shares, price):
        return _calc_comm(shares, price, symbol)

    # Pre-build parameter vectors (n_params,)
    min_scores = np.array([p.min_score for p in param_grid], dtype=np.float64)
    target_mults = np.array([p.target_atr_mult for p in param_grid], dtype=np.float64)
    trail_mults = np.array(
        [p.trail_crypto if is_crypto else p.trail_stock for p in param_grid],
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

    # Results
    all_trades: List[List[Trade]] = [[] for _ in range(n_params)]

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

        # Which combos accept this signal AND are available for a new trade?
        accepts = (sig.score >= min_scores) & (bar_idx >= available_after_bar)
        if not np.any(accepts):
            continue

        active_indices = np.where(accepts)[0]
        n_active = len(active_indices)

        # Position sizing (same for all combos — same entry price)
        position_value = INITIAL_CAPITAL * POSITION_SIZE_PCT
        shares = position_value / entry_price
        if shares <= 0:
            continue

        # Entry commission (full shares, matches original logic)
        entry_comm_full = calc_comm(shares, entry_price)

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

        trailing_stops = np.zeros(n_active)
        at_breakeven = np.zeros(n_active, dtype=bool)
        high_water = np.full(n_active, entry_price)
        partial_done = np.zeros(n_active, dtype=bool)
        active_mask = np.ones(n_active, dtype=bool)
        remaining_shares = np.full(n_active, shares)

        exit_prices = np.full(n_active, np.nan)
        exit_bars = np.full(n_active, -1, dtype=np.int64)
        exit_reasons = np.zeros(n_active, dtype=np.int8)

        partial_prices = np.full(n_active, np.nan)
        partial_bars = np.full(n_active, -1, dtype=np.int64)

        # Walk forward through bars — vectorized across all active combos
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

            if sig.direction == "long":
                # Update high-water mark
                np.maximum(high_water, bar_high, where=active_mask, out=high_water)
                pnl_pct = (price - entry_price) / entry_price
                pnl_pct_100 = pnl_pct * 100.0

                # --- Partial exit (A1) ---
                partial_hit = (
                    active_mask & ~partial_done & (pnl_pct_100 >= act_partial_pcts)
                )
                if np.any(partial_hit):
                    partial_done[partial_hit] = True
                    partial_prices[partial_hit] = price
                    partial_bars[partial_hit] = j
                    remaining_shares[partial_hit] *= 0.5

                # --- Stop loss ---
                hit_stop = active_mask & (bar_low <= stops)
                if np.any(hit_stop):
                    exit_prices[hit_stop] = stops[hit_stop]
                    exit_bars[hit_stop] = j
                    be_mask = hit_stop & at_breakeven
                    raw_mask = hit_stop & ~at_breakeven
                    exit_reasons[be_mask] = 2  # breakeven_stop
                    exit_reasons[raw_mask] = 1  # stop
                    active_mask[hit_stop] = False

                # --- Trailing stop ---
                hit_trail = (
                    active_mask & (trailing_stops > 0) & (bar_low <= trailing_stops)
                )
                if np.any(hit_trail):
                    exit_prices[hit_trail] = trailing_stops[hit_trail]
                    exit_bars[hit_trail] = j
                    exit_reasons[hit_trail] = 3
                    active_mask[hit_trail] = False

                # --- Target ---
                hit_target = active_mask & (bar_high >= targets)
                if np.any(hit_target):
                    exit_prices[hit_target] = targets[hit_target]
                    exit_bars[hit_target] = j
                    exit_reasons[hit_target] = 4
                    active_mask[hit_target] = False

                # --- Breakeven update (parameterized per combo) ---
                be_eligible = (
                    active_mask & ~at_breakeven & (pnl_pct >= act_breakeven_pcts)
                )
                if np.any(be_eligible):
                    stops[be_eligible] = entry_price
                    at_breakeven[be_eligible] = True

                # --- Trailing stop update with tiered tightening (parameterized) ---
                trail_eligible = active_mask & at_breakeven
                if np.any(trail_eligible):
                    eff_mults = act_trail_mults.copy()
                    # Tier2 threshold is fixed (pnl_pct is scalar)
                    if pnl_pct_100 >= TIERED_TIER2_PCT:
                        eff_mults[trail_eligible] = TIERED_TIER2_MULT
                    else:
                        # Tier1: per-combo threshold (vectorized comparison)
                        tier1_hit = trail_eligible & (pnl_pct_100 >= act_tiered_t1_pcts)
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
                # Update high-water mark (minimum for shorts)
                np.minimum(high_water, bar_low, where=active_mask, out=high_water)
                pnl_pct = (entry_price - price) / entry_price
                pnl_pct_100 = pnl_pct * 100.0

                # --- Partial exit (A1) ---
                partial_hit = (
                    active_mask & ~partial_done & (pnl_pct_100 >= act_partial_pcts)
                )
                if np.any(partial_hit):
                    partial_done[partial_hit] = True
                    partial_prices[partial_hit] = price
                    partial_bars[partial_hit] = j
                    remaining_shares[partial_hit] *= 0.5

                # --- Stop loss (shorts: bar_high >= stop) ---
                hit_stop = active_mask & (bar_high >= stops)
                if np.any(hit_stop):
                    exit_prices[hit_stop] = stops[hit_stop]
                    exit_bars[hit_stop] = j
                    be_mask = hit_stop & at_breakeven
                    raw_mask = hit_stop & ~at_breakeven
                    exit_reasons[be_mask] = 2
                    exit_reasons[raw_mask] = 1
                    active_mask[hit_stop] = False

                # --- Trailing stop (shorts: bar_high >= trailing) ---
                hit_trail = (
                    active_mask & (trailing_stops > 0) & (bar_high >= trailing_stops)
                )
                if np.any(hit_trail):
                    exit_prices[hit_trail] = trailing_stops[hit_trail]
                    exit_bars[hit_trail] = j
                    exit_reasons[hit_trail] = 3
                    active_mask[hit_trail] = False

                # --- Target (shorts: bar_low <= target) ---
                hit_target = active_mask & (bar_low <= targets)
                if np.any(hit_target):
                    exit_prices[hit_target] = targets[hit_target]
                    exit_bars[hit_target] = j
                    exit_reasons[hit_target] = 4
                    active_mask[hit_target] = False

                # --- Breakeven (parameterized per combo) ---
                be_eligible = (
                    active_mask & ~at_breakeven & (pnl_pct >= act_breakeven_pcts)
                )
                if np.any(be_eligible):
                    stops[be_eligible] = entry_price
                    at_breakeven[be_eligible] = True

                # --- Trailing stop update (shorts: parameterized tiered) ---
                trail_eligible = active_mask & at_breakeven
                if np.any(trail_eligible):
                    eff_mults = act_trail_mults.copy()
                    if pnl_pct_100 >= TIERED_TIER2_PCT:
                        eff_mults[trail_eligible] = TIERED_TIER2_MULT
                    else:
                        # Tier1: per-combo threshold (vectorized comparison)
                        tier1_hit = trail_eligible & (pnl_pct_100 >= act_tiered_t1_pcts)
                        eff_mults[tier1_hit] = TIERED_TIER1_MULT
                    new_trail = (
                        high_water[trail_eligible]
                        + eff_mults[trail_eligible] * curr_atr
                    )
                    # For shorts, first trailing stop set directly; subsequent take min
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

        # Build Trade objects from vectorized results
        for k in range(n_active):
            param_idx = int(active_indices[k])
            ex_price = float(exit_prices[k])
            ex_bar = int(exit_bars[k])
            rem = float(remaining_shares[k])

            # Partial exit trade (if any)
            if partial_bars[k] >= 0:
                half = shares * 0.5
                pp = float(partial_prices[k])
                if sig.direction == "long":
                    p_pnl = (pp - entry_price) * half
                else:
                    p_pnl = (entry_price - pp) * half
                p_comm = calc_comm(half, pp) + calc_comm(half, entry_price)
                p_net = p_pnl - p_comm
                p_pct = p_net / (entry_price * half) * 100
                all_trades[param_idx].append(
                    Trade(
                        entry_price=entry_price,
                        exit_price=pp,
                        direction=sig.direction,
                        shares=half,
                        pnl=p_net,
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
            net = gross - entry_comm_full - exit_comm
            net_pct = net / (entry_price * rem) * 100 if rem > 0 else 0.0
            reason_str = EXIT_REASON_MAP.get(int(exit_reasons[k]), "unknown")

            all_trades[param_idx].append(
                Trade(
                    entry_price=entry_price,
                    exit_price=ex_price,
                    direction=sig.direction,
                    shares=rem,
                    pnl=net,
                    pnl_pct=net_pct,
                    bars_held=ex_bar - bar_idx,
                    exit_reason=reason_str,
                )
            )

            # Update per-combo availability
            available_after_bar[param_idx] = ex_bar + 1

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

    def create_fold_indices(self, n_bars: int) -> List[Tuple[int, int]]:
        """Split data into N equal chronological folds."""
        fold_size = n_bars // self.n_folds
        folds = []
        for k in range(self.n_folds):
            start = k * fold_size
            end = (k + 1) * fold_size if k < self.n_folds - 1 else n_bars
            folds.append((start, end))
        return folds

    def get_cpcv_paths(self) -> List[Tuple[List[int], int]]:
        """Generate C(N,1) = N CPCV paths."""
        paths = []
        for test_fold in range(self.n_folds):
            train_folds = [f for f in range(self.n_folds) if f != test_fold]
            paths.append((train_folds, test_fold))
        return paths

    def apply_purge_embargo(
        self,
        df: pd.DataFrame,
        fold_indices: List[Tuple[int, int]],
        train_folds: List[int],
        test_fold: int,
        purge_bars: int,
        embargo_bars: int,
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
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
    ) -> Tuple[List[FoldResult], List[FoldResult]]:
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
        data: Dict[str, Tuple[pd.DataFrame, bool]],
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

        for symbol, (df, is_crypto) in data.items():
            oos, is_ = self.evaluate_params_on_symbol(symbol, df, param_set, is_crypto)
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
            result.fold_results = all_oos_folds

        if all_is_folds:
            is_sharpes = [f.sharpe for f in all_is_folds]
            result.is_sharpe = float(np.mean(is_sharpes))

        # Overfitting detection
        if result.oos_sharpe > 0 and result.is_sharpe > 0:
            result.overfitting_ratio = result.is_sharpe / result.oos_sharpe
            result.is_overfit = result.overfitting_ratio > 2.0
        elif result.is_sharpe > 0 and result.oos_sharpe <= 0:
            result.overfitting_ratio = float("inf")
            result.is_overfit = True
        else:
            result.overfitting_ratio = 1.0
            result.is_overfit = False

        return result

    def precompute_all(
        self,
        data: Dict[str, Tuple[pd.DataFrame, bool]],
        regime_map: Optional[Dict[str, str]] = None,
    ) -> Dict[Tuple[str, int, str], PrecomputedFold]:
        """Pre-compute signals for ALL (symbol, fold) combinations. Called ONCE.

        This is the Layer 1 integration point. For each symbol in the dataset,
        it creates CPCV fold splits and pre-computes signals on each fold.

        Args:
            data: Symbol data (df, is_crypto)
            regime_map: Dict[date_str] -> regime (BULL/BEAR/NEUTRAL/EXTREME_BEAR)
                       Signals during EXTREME_BEAR are marked as regime_blocked

        Returns:
            Dict mapping (symbol, test_fold_id, 'oos'/'is') -> PrecomputedFold
        """
        precomputed = {}
        total_signals = 0
        blocked_signals = 0

        for symbol, (df, is_crypto) in data.items():
            n_bars = len(df)
            fold_indices = self.create_fold_indices(n_bars)
            paths = self.get_cpcv_paths()

            purge = PURGE_CRYPTO_BARS if is_crypto else PURGE_STOCK_BARS
            embargo = EMBARGO_CRYPTO_BARS if is_crypto else EMBARGO_STOCK_BARS

            for train_fold_ids, test_fold_id in paths:
                train_df, test_df = self.apply_purge_embargo(
                    df, fold_indices, train_fold_ids, test_fold_id, purge, embargo
                )

                # OOS fold
                if len(test_df) >= MIN_BARS_SIGNAL:
                    key = (symbol, test_fold_id, "oos")
                    fold = self.simulator.precompute_fold_signals(
                        test_df, symbol, is_crypto, regime_map=regime_map
                    )
                    precomputed[key] = fold
                    total_signals += len(fold.signals)
                    blocked_signals += sum(1 for s in fold.signals if s.regime_blocked)

                # IS fold
                if len(train_df) >= MIN_BARS_SIGNAL:
                    key = (symbol, test_fold_id, "is")
                    fold = self.simulator.precompute_fold_signals(
                        train_df, symbol, is_crypto, regime_map=regime_map
                    )
                    precomputed[key] = fold
                    total_signals += len(fold.signals)
                    blocked_signals += sum(1 for s in fold.signals if s.regime_blocked)

        log.info(
            f"  Pre-computed {len(precomputed)} folds, "
            f"{total_signals} total entry signals ({blocked_signals} regime-blocked)"
        )
        return precomputed

    def aggregate_batch_results(
        self,
        grid: List[ParamSet],
        batch_results: Dict[Tuple[str, int, str], List[List[Trade]]],
        data: Dict[str, Tuple[pd.DataFrame, bool]],
        asset_class: str,
    ) -> List[ParamResult]:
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


def download_vix_data(months: int = DATA_MONTHS) -> Optional[pd.DataFrame]:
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


def calculate_regime_for_dates(vix_df: Optional[pd.DataFrame]) -> Dict[str, str]:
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
    symbols: List[str], interval: str, months: int = DATA_MONTHS
) -> Dict[str, pd.DataFrame]:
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


def print_results_table(results: List[ParamResult], title: str, top_n: int = 20):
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
            f"{i+1:>4} | {r.params.rr_ratio:>4.1f} | {r.params.min_score:>5} | "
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
    print(f"  {'-'*25}-+-{'-'*10}-+-{'-'*12}-+-{'-'*10}")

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
    all_results: Dict[str, List[ParamResult]], current_params: dict
) -> Path:
    """Save optimization results to JSON."""
    output_path = ROOT / "backtests" / "cpcv_optimization_results.json"

    def format_results(results: List[ParamResult]) -> List[dict]:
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
    all_results: Dict[str, List[ParamResult]] = {}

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
                            f"  [{asset_class}] {idx+1}/{len(grid)} "
                            f"({(idx+1)/len(grid)*100:.0f}%) - "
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
                                f"({completed/total*100:.0f}%) - "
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
