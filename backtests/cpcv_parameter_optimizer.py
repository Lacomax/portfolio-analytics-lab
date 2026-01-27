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

Usage:
    python backtests/cpcv_parameter_optimizer.py
    python backtests/cpcv_parameter_optimizer.py --quick     # Reduced grid
    python backtests/cpcv_parameter_optimizer.py --workers 4  # Parallel workers

Created: 2026-01-26
"""

import argparse
import json
import logging
import sys
import time
import warnings
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings('ignore')

# Setup path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import yfinance as yf

from src.indicators.core import atr as calculate_atr
from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# LOGGING
# =============================================================================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S'
)
log = logging.getLogger('cpcv_opt')

# Suppress noisy loggers
logging.getLogger('yfinance').setLevel(logging.CRITICAL)
logging.getLogger('peewee').setLevel(logging.CRITICAL)

# =============================================================================
# CONSTANTS
# =============================================================================
INITIAL_CAPITAL = 10_000.0
POSITION_SIZE_PCT = 0.20       # 20% of capital per position
BREAKEVEN_PCT = 0.0075         # Move stop to breakeven at +0.75%
SIGNAL_EVERY_N = 6             # Signal every 6 bars for speed
MIN_BARS_SIGNAL = 50           # Minimum bars for indicators
STOP_ATR_MULT = 2.0            # Fixed stop at 2x ATR

# Commission structure
COMMISSION_CRYPTO_PCT = 0.0014         # 0.14% flat
COMMISSION_STOCK_PER_SHARE = 0.005     # $0.005/share
COMMISSION_STOCK_MIN = 1.00            # Min $1.00
COMMISSION_STOCK_MAX_PCT = 0.01        # Max 1%
SPREAD_PCT_STOCK = 0.0001             # 0.01%
SLIPPAGE_PCT_STOCK = 0.0001           # 0.01%

# CPCV settings
N_FOLDS = 5
PURGE_CRYPTO_BARS = 6    # 6 bars of 4H = 1 day
EMBARGO_CRYPTO_BARS = 3  # Half day
PURGE_STOCK_BARS = 24    # 24 bars of 1H = 1 day
EMBARGO_STOCK_BARS = 12  # Half day

# Tiered trailing (always enabled)
TIERED_TIER1_PCT = 1.5     # At +1.5% profit
TIERED_TIER1_MULT = 1.0    # Tighten to 1.0x ATR
TIERED_TIER2_PCT = 3.0     # At +3% profit
TIERED_TIER2_MULT = 0.75   # Tighten to 0.75x ATR

# Symbols for optimization
CRYPTO_SYMBOLS = ['BTC-USD', 'ETH-USD', 'SOL-USD']
STOCK_SYMBOLS = ['NVDA', 'AAPL', 'BA.L', 'TEF.MC']

# Data periods and intervals
CRYPTO_INTERVAL = '4h'
STOCK_INTERVAL = '1h'
DATA_MONTHS = 12


# =============================================================================
# PARAMETER GRID
# =============================================================================

@dataclass
class ParamSet:
    """A single parameter combination to evaluate."""
    rr_ratio: float           # target = rr_ratio * STOP_ATR_MULT (i.e., target ATR mult)
    min_score: int            # Minimum absolute signal score
    trail_stock: float        # Trailing stop ATR multiplier for stocks
    trail_crypto: float       # Trailing stop ATR multiplier for crypto
    partial_exit_pct: float   # A1 partial exit threshold (%)

    @property
    def target_atr_mult(self) -> float:
        return self.rr_ratio * STOP_ATR_MULT

    def __repr__(self) -> str:
        return (f"RR={self.rr_ratio} Score>={self.min_score} "
                f"Trail_S={self.trail_stock} Trail_C={self.trail_crypto} "
                f"PartExit={self.partial_exit_pct}%")


def build_param_grid(quick: bool = False) -> List[ParamSet]:
    """Build the full or reduced parameter grid."""
    if quick:
        rr_ratios = [1.5, 2.5]
        min_scores = [40, 55]
        trail_stocks = [1.5, 2.5]
        trail_cryptos = [1.0, 2.0]
        partial_exits = [1.5, 3.0]
    else:
        rr_ratios = [1.5, 2.0, 2.5, 3.0]
        min_scores = [40, 45, 50, 55, 60, 70]
        trail_stocks = [1.5, 2.0, 2.5]
        trail_cryptos = [1.0, 1.5, 2.0]
        partial_exits = [1.5, 2.0, 2.5, 3.0]

    grid = []
    for rr, score, ts, tc, pe in product(rr_ratios, min_scores, trail_stocks,
                                          trail_cryptos, partial_exits):
        grid.append(ParamSet(
            rr_ratio=rr,
            min_score=score,
            trail_stock=ts,
            trail_crypto=tc,
            partial_exit_pct=pe,
        ))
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
    asset_class: str           # 'crypto', 'stock', or 'combined'
    oos_sharpe: float = 0.0
    oos_sharpe_std: float = 0.0
    oos_pf: float = 0.0
    oos_wr: float = 0.0
    oos_max_dd: float = 0.0
    oos_total_trades: int = 0
    is_sharpe: float = 0.0     # In-sample Sharpe for overfitting detection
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

    def _calc_commission_crypto(self, shares: float, price: float) -> float:
        """Crypto commission: flat percentage."""
        comm = shares * price * COMMISSION_CRYPTO_PCT
        return max(comm, 0.50)  # Min $0.50

    def _calc_commission_stock(self, shares: float, price: float) -> float:
        """Stock commission: per-share with min/max."""
        comm = shares * COMMISSION_STOCK_PER_SHARE
        comm = max(comm, COMMISSION_STOCK_MIN)
        comm = min(comm, shares * price * COMMISSION_STOCK_MAX_PCT)
        comm += shares * price * (SPREAD_PCT_STOCK + SLIPPAGE_PCT_STOCK)
        return comm

    def simulate(self, df: pd.DataFrame, symbol: str, params: ParamSet,
                 is_crypto: bool) -> List[Trade]:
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
        closes = df['Close'].values
        highs = df['High'].values
        lows = df['Low'].values

        # Precompute ATR
        atr_values = calculate_atr(highs, lows, closes, period=14)

        trail_mult = params.trail_crypto if is_crypto else params.trail_stock
        calc_commission = self._calc_commission_crypto if is_crypto else self._calc_commission_stock

        i = MIN_BARS_SIGNAL
        while i < len(df) - 1:
            # Signal every N bars for speed
            if (i - MIN_BARS_SIGNAL) % SIGNAL_EVERY_N != 0:
                i += 1
                continue

            # Generate signal
            signal_df = df.iloc[:i + 1]
            try:
                signal = self.scorer.generate_signal(signal_df, symbol)
            except Exception:
                i += SIGNAL_EVERY_N
                continue

            if signal is None:
                i += SIGNAL_EVERY_N
                continue

            # Entry filter: quality + parameterized score threshold
            if signal.entry_quality not in ('EXCELLENT', 'GOOD'):
                i += SIGNAL_EVERY_N
                continue
            if abs(signal.score) < params.min_score:
                i += SIGNAL_EVERY_N
                continue

            direction = 'long' if signal.score > 0 else 'short'
            entry_price = closes[i]
            if entry_price <= 0 or np.isnan(entry_price):
                i += SIGNAL_EVERY_N
                continue

            atr_val = atr_values[i] if i < len(atr_values) and not np.isnan(atr_values[i]) else None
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
            if direction == 'long':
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
                current_atr = atr_values[j] if j < len(atr_values) and not np.isnan(atr_values[j]) else atr_val

                if direction == 'long':
                    high_water = max(high_water, bar_high)
                    pnl_pct = (price - entry_price) / entry_price

                    # A1: Partial exit at parameterized threshold
                    if not partial_done and pnl_pct * 100 >= params.partial_exit_pct:
                        partial_done = True
                        # Record the partial exit as half the shares at current price
                        half_shares = remaining_shares * 0.5
                        partial_pnl = (price - entry_price) * half_shares
                        partial_comm = calc_commission(half_shares, price) + calc_commission(half_shares, entry_price)
                        partial_net = partial_pnl - partial_comm
                        trades.append(Trade(
                            entry_price=entry_price,
                            exit_price=price,
                            direction=direction,
                            shares=half_shares,
                            pnl=partial_net,
                            pnl_pct=partial_net / (entry_price * half_shares) * 100,
                            bars_held=j - i,
                            exit_reason='partial_a1',
                        ))
                        remaining_shares -= half_shares

                    # Check stop loss
                    if bar_low <= stop_loss:
                        exit_price = stop_loss
                        exit_reason = 'breakeven_stop' if at_breakeven else 'stop'
                        exit_bar = j
                        break

                    # Check trailing stop
                    if trailing_stop > 0 and bar_low <= trailing_stop:
                        exit_price = trailing_stop
                        exit_reason = 'trailing'
                        exit_bar = j
                        break

                    # Check target
                    if bar_high >= target:
                        exit_price = target
                        exit_reason = 'target'
                        exit_bar = j
                        break

                    # Breakeven
                    if not at_breakeven and pnl_pct >= BREAKEVEN_PCT:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing stop with tiered tightening
                    if at_breakeven:
                        effective_mult = trail_mult
                        pnl_pct_100 = pnl_pct * 100
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            effective_mult = TIERED_TIER2_MULT
                        elif pnl_pct_100 >= TIERED_TIER1_PCT:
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
                        partial_comm = calc_commission(half_shares, price) + calc_commission(half_shares, entry_price)
                        partial_net = partial_pnl - partial_comm
                        trades.append(Trade(
                            entry_price=entry_price,
                            exit_price=price,
                            direction=direction,
                            shares=half_shares,
                            pnl=partial_net,
                            pnl_pct=partial_net / (entry_price * half_shares) * 100,
                            bars_held=j - i,
                            exit_reason='partial_a1',
                        ))
                        remaining_shares -= half_shares

                    # Check stop loss (shorts)
                    if bar_high >= stop_loss:
                        exit_price = stop_loss
                        exit_reason = 'breakeven_stop' if at_breakeven else 'stop'
                        exit_bar = j
                        break

                    # Check trailing stop (shorts)
                    if trailing_stop > 0 and bar_high >= trailing_stop:
                        exit_price = trailing_stop
                        exit_reason = 'trailing'
                        exit_bar = j
                        break

                    # Check target (shorts)
                    if bar_low <= target:
                        exit_price = target
                        exit_reason = 'target'
                        exit_bar = j
                        break

                    # Breakeven for shorts
                    if not at_breakeven and pnl_pct >= BREAKEVEN_PCT:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing stop for shorts with tiered tightening
                    if at_breakeven:
                        effective_mult = trail_mult
                        pnl_pct_100 = pnl_pct * 100
                        if pnl_pct_100 >= TIERED_TIER2_PCT:
                            effective_mult = TIERED_TIER2_MULT
                        elif pnl_pct_100 >= TIERED_TIER1_PCT:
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
                exit_reason = 'end_of_fold'
                exit_bar = len(df) - 1

            # Calculate final P&L for remaining shares
            exit_comm = calc_commission(remaining_shares, exit_price)
            if direction == 'long':
                gross_pnl = (exit_price - entry_price) * remaining_shares
            else:
                gross_pnl = (entry_price - exit_price) * remaining_shares

            net_pnl = gross_pnl - entry_comm - exit_comm
            net_pnl_pct = net_pnl / (entry_price * remaining_shares) * 100 if remaining_shares > 0 else 0.0

            trades.append(Trade(
                entry_price=entry_price,
                exit_price=exit_price,
                direction=direction,
                shares=remaining_shares,
                pnl=net_pnl,
                pnl_pct=net_pnl_pct,
                bars_held=exit_bar - i,
                exit_reason=exit_reason,
            ))

            # Skip past exit bar
            i = exit_bar + 1
            continue

        return trades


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
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else (2.0 if gross_profit > 0 else 0.0)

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

    # Max drawdown
    equity_curve = [INITIAL_CAPITAL]
    for t in trades:
        equity_curve.append(equity_curve[-1] + t.pnl)
    peak = equity_curve[0]
    max_dd = 0.0
    for eq in equity_curve:
        peak = max(peak, eq)
        dd = (peak - eq) / peak * 100 if peak > 0 else 0.0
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
                df, fold_indices, train_fold_ids, test_fold_id,
                purge_bars, embargo_bars,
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
            result.oos_sharpe_std = float(np.std(oos_sharpes)) if len(oos_sharpes) > 1 else 0.0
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
            result.overfitting_ratio = float('inf')
            result.is_overfit = True
        else:
            result.overfitting_ratio = 1.0
            result.is_overfit = False

        return result


# =============================================================================
# DATA DOWNLOADING
# =============================================================================

def download_data(symbols: List[str], interval: str, months: int = DATA_MONTHS) -> Dict[str, pd.DataFrame]:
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
                log.info(f"    {sym}: {len(df)} bars [{df.index[0].strftime('%Y-%m-%d')} -> {df.index[-1].strftime('%Y-%m-%d')}]")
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
    print("=" * 120)
    print(f"  {title}")
    print(f"  Ranked by OOS Sharpe Ratio (annualized) | {len(results)} combinations tested")
    print("=" * 120)
    print(f"{'Rank':>4} | {'R:R':>4} | {'Score':>5} | {'Tr_S':>4} | {'Tr_C':>4} | {'PE%':>4} | "
          f"{'OOS Sharpe':>10} | {'OOS StdSh':>9} | {'OOS PF':>6} | {'OOS WR%':>7} | "
          f"{'OOS MaxDD':>9} | {'Trades':>6} | {'IS Sharpe':>9} | {'IS/OOS':>6} | {'Fit':>4}")
    print("-" * 120)

    for i, r in enumerate(sorted_results[:top_n]):
        overfit_flag = "OFIT" if r.is_overfit else "OK"
        print(f"{i+1:>4} | {r.params.rr_ratio:>4.1f} | {r.params.min_score:>5} | "
              f"{r.params.trail_stock:>4.1f} | {r.params.trail_crypto:>4.1f} | "
              f"{r.params.partial_exit_pct:>4.1f} | "
              f"{r.oos_sharpe:>10.3f} | {r.oos_sharpe_std:>9.3f} | "
              f"{r.oos_pf:>6.2f} | {r.oos_wr:>6.1f}% | "
              f"{r.oos_max_dd:>8.2f}% | {r.oos_total_trades:>6} | "
              f"{r.is_sharpe:>9.3f} | {r.overfitting_ratio:>6.2f} | {overfit_flag:>4}")

    print("-" * 120)

    if sorted_results:
        best = sorted_results[0]
        print(f"\n  BEST: R:R={best.params.rr_ratio} Score>={best.params.min_score} "
              f"Trail_S={best.params.trail_stock} Trail_C={best.params.trail_crypto} "
              f"PartExit={best.params.partial_exit_pct}%")
        print(f"        OOS Sharpe={best.oos_sharpe:.3f} PF={best.oos_pf:.2f} "
              f"WR={best.oos_wr:.1f}% MaxDD={best.oos_max_dd:.2f}%")
        if best.is_overfit:
            print(f"        WARNING: Potential overfitting detected (IS/OOS = {best.overfitting_ratio:.2f})")

    print()


def print_comparison(current_config: dict, best_result: ParamResult, asset_class: str):
    """Print comparison of current vs CPCV-optimized parameters."""
    print(f"\n  --- {asset_class.upper()} Parameter Comparison ---")
    print(f"  {'Parameter':<25} | {'Current':>10} | {'CPCV Optimal':>12} | {'Change':>10}")
    print(f"  {'-'*25}-+-{'-'*10}-+-{'-'*12}-+-{'-'*10}")

    params = best_result.params
    comparisons = [
        ("R:R Ratio", current_config.get('rr_ratio', '3.0/2.0'), f"{params.rr_ratio:.1f}"),
        ("Min Score", current_config.get('min_score', 45), params.min_score),
        ("Trail Stock (ATR)", current_config.get('trail_stock', 2.0), f"{params.trail_stock:.1f}"),
        ("Trail Crypto (ATR)", current_config.get('trail_crypto', 1.5), f"{params.trail_crypto:.1f}"),
        ("Partial Exit %", current_config.get('partial_exit', 2.5), f"{params.partial_exit_pct:.1f}"),
    ]

    for name, current, optimal in comparisons:
        change = "SAME" if str(current) == str(optimal) else f"{current} -> {optimal}"
        print(f"  {name:<25} | {str(current):>10} | {str(optimal):>12} | {change:>10}")


def save_results(all_results: Dict[str, List[ParamResult]],
                 current_params: dict) -> Path:
    """Save optimization results to JSON."""
    output_path = ROOT / 'backtests' / 'cpcv_optimization_results.json'

    def format_results(results: List[ParamResult]) -> List[dict]:
        sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)
        formatted = []
        for i, r in enumerate(sorted_r):
            formatted.append({
                "rank": i + 1,
                "params": {
                    "rr_ratio": r.params.rr_ratio,
                    "min_score": r.params.min_score,
                    "trail_stock": r.params.trail_stock,
                    "trail_crypto": r.params.trail_crypto,
                    "partial_exit_pct": r.params.partial_exit_pct,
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
                "overfitting_ratio": round(r.overfitting_ratio, 4) if not np.isinf(r.overfitting_ratio) else "inf",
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
            })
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
    with open(output_path, 'w') as f:
        json.dump(output, f, indent=2)

    log.info(f"Results saved to {output_path}")
    return output_path


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='CPCV Parameter Optimizer - Robust parameter tuning using '
                    'Combinatorial Purged Cross-Validation'
    )
    parser.add_argument('--quick', action='store_true',
                        help='Use reduced parameter grid for faster testing')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Enable debug logging')
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    print()
    print("=" * 80)
    print("  CPCV Parameter Optimizer (Lopez de Prado)")
    print("  Combinatorial Purged Cross-Validation for Robust Backtesting")
    print("=" * 80)
    print()

    # Build parameter grid
    grid = build_param_grid(quick=args.quick)
    log.info(f"Parameter grid: {len(grid)} combinations {'(quick mode)' if args.quick else '(full mode)'}")

    # Current config values for comparison
    current_params = {
        "rr_ratio": "3.0/2.0 (target 3x ATR / stop 2x ATR)",
        "min_score": 45,
        "trail_stock": 2.0,
        "trail_crypto": 1.5,
        "partial_exit": 2.5,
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

    for asset_class, data in datasets:
        print(f"\n--- CPCV Optimization: {asset_class.upper()} ---")
        log.info(f"Running {len(grid)} parameter combinations for {asset_class}...")

        results = []
        start_time = time.time()

        for idx, param_set in enumerate(grid):
            if (idx + 1) % max(1, len(grid) // 10) == 0 or idx == 0:
                elapsed = time.time() - start_time
                rate = (idx + 1) / elapsed if elapsed > 0 else 0
                eta = (len(grid) - idx - 1) / rate if rate > 0 else 0
                log.info(f"  [{asset_class}] {idx+1}/{len(grid)} "
                         f"({(idx+1)/len(grid)*100:.0f}%) - "
                         f"ETA: {eta:.0f}s - {param_set}")

            result = optimizer.evaluate_param_set(param_set, data, asset_class)
            results.append(result)

        elapsed = time.time() - start_time
        log.info(f"  {asset_class} complete: {len(results)} combinations in {elapsed:.0f}s")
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
            print(f"    OOS Sharpe:        {best_robust.oos_sharpe:.3f} (std={best_robust.oos_sharpe_std:.3f})")
            print(f"    OOS PF:            {best_robust.oos_pf:.2f}")
            print(f"    OOS Win Rate:      {best_robust.oos_wr:.1f}%")
            print(f"    OOS Max DD:        {best_robust.oos_max_dd:.2f}%")
            print(f"    Consistency:       {best_robust.consistency:.0%} folds profitable")
            print(f"    IS/OOS Ratio:      {best_robust.overfitting_ratio:.2f} (< 2.0 = robust)")
        else:
            print(f"\n  {asset_class.upper()} - No robust parameters found (all overfit or insufficient trades)")

    # Overfitting analysis
    print("\n" + "=" * 80)
    print("  OVERFITTING ANALYSIS")
    print("=" * 80)

    for asset_class, results in all_results.items():
        overfit_count = sum(1 for r in results if r.is_overfit)
        total = len(results)
        pct = overfit_count / total * 100 if total > 0 else 0
        print(f"\n  {asset_class.upper()}: {overfit_count}/{total} ({pct:.0f}%) combinations flagged as overfit")
        if overfit_count > 0:
            overfit_results = [r for r in results if r.is_overfit]
            avg_ratio = np.mean([r.overfitting_ratio for r in overfit_results
                                 if not np.isinf(r.overfitting_ratio)])
            print(f"    Avg IS/OOS Sharpe ratio among overfit: {avg_ratio:.2f}")

    # Save results
    output_path = save_results(all_results, current_params)
    print(f"\n  Results saved: {output_path}")
    print()


if __name__ == '__main__':
    main()
