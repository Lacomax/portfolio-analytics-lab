#!/usr/bin/env python3
"""
CPCV Portfolio Comparison
=========================
Compares all 5 portfolios (CONSERVATIVE, HYBRID, SMART, CARVER, MAX) using
Combinatorial Purged Cross-Validation (CPCV) with real UnifiedSignalScorer signals.

This validates MAX parameters against existing portfolios using production-grade
signal generation and the same CPCV framework used for parameter optimization.

Method:
  - Uses same CPCV infrastructure (5 folds, purge/embargo, IS/OOS metrics)
  - Defines ParamSet for each portfolio based on config.yaml
  - Compares OOS Sharpe, Profit Factor, Win Rate, Max Drawdown
  - Reports consistency across folds

Usage:
    python backtests/cpcv_portfolio_comparison.py
    python backtests/cpcv_portfolio_comparison.py --quick  # Fewer symbols

Created: 2026-01-29
"""

import argparse
import json
import logging
import time
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

# Setup path
ROOT = Path(__file__).resolve().parent.parent
import numpy as np
import pandas as pd
import yfinance as yf

from src.core.commission import CommissionSchedule, calculate_commission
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
log = logging.getLogger("cpcv_compare")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("peewee").setLevel(logging.CRITICAL)

# =============================================================================
# CONSTANTS
# =============================================================================
_CONFIG = TradingConfig.from_config_yaml()
_COMMISSION_SCHEDULE = CommissionSchedule.from_production()

INITIAL_CAPITAL = 10_000.0
POSITION_SIZE_PCT = _CONFIG.positions.max_position_pct / 100.0  # 0.20
STOP_ATR_MULT = 2.0  # Fixed stop at 2x ATR
SIGNAL_EVERY_N = 6  # Signal every 6 bars for speed
MIN_BARS_SIGNAL = 50

# CPCV settings
N_FOLDS = 5
PURGE_CRYPTO_BARS = 6
EMBARGO_CRYPTO_BARS = 3
PURGE_STOCK_BARS = 24
EMBARGO_STOCK_BARS = 12

# VIX thresholds
VIX_PANIC = 35.0

# Symbols (same as CPCV optimizer)
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",
    "ADA-USD",
    "NEAR-USD",
]

STOCK_SYMBOLS = [
    "NVDA",
    "AAPL",
    "MRNA",
    "UPST",
    "QBTS",
    "GE",
    "BA.L",
    "TEF.MC",
    "RIO.L",
    "RR.L",
    "HSBA.L",
    "SAN.MC",
    "AZN.L",
    "INGA.AS",
]

# Quick mode uses fewer symbols
QUICK_CRYPTO = ["BTC-USD", "ETH-USD", "SOL-USD"]
QUICK_STOCKS = ["NVDA", "AAPL", "BA.L", "TEF.MC"]

CRYPTO_INTERVAL = "4h"
STOCK_INTERVAL = "1h"
DATA_MONTHS = 12

# =============================================================================
# PORTFOLIO PARAMETER SETS
# =============================================================================


@dataclass
class PortfolioParams:
    """Parameters for a portfolio strategy."""

    name: str
    min_score: int
    min_score_stock: int  # Stock-specific score (some portfolios have higher)
    rr_ratio: float  # Target ATR / Stop ATR
    rr_ratio_crypto: float  # Crypto-specific R:R
    trail_stock: float  # Trailing stop ATR mult for stocks
    trail_crypto: float  # Trailing stop ATR mult for crypto
    breakeven_pct: float  # Move stop to BE at this profit %
    partial_exit_pct: float  # Take partial at this profit %
    tiered_t1_pct: float  # Tier 1 trailing tightening threshold %

    @property
    def target_atr_mult(self) -> float:
        return self.rr_ratio * STOP_ATR_MULT

    @property
    def target_atr_mult_crypto(self) -> float:
        return self.rr_ratio_crypto * STOP_ATR_MULT


def get_portfolio_configs() -> Dict[str, PortfolioParams]:
    """Define parameters for each portfolio based on config.yaml."""
    return {
        "CONSERVATIVE": PortfolioParams(
            name="CONSERVATIVE",
            min_score=45,
            min_score_stock=45,
            rr_ratio=1.5,
            rr_ratio_crypto=1.5,
            trail_stock=2.0,
            trail_crypto=1.5,
            breakeven_pct=0.75,
            partial_exit_pct=2.5,
            tiered_t1_pct=1.5,
        ),
        "HYBRID": PortfolioParams(
            name="HYBRID",
            min_score=40,
            min_score_stock=40,
            rr_ratio=1.5,
            rr_ratio_crypto=1.5,
            trail_stock=2.0,
            trail_crypto=1.5,
            breakeven_pct=0.75,
            partial_exit_pct=2.5,
            tiered_t1_pct=1.5,
        ),
        "SMART": PortfolioParams(
            name="SMART",
            min_score=45,
            min_score_stock=45,
            rr_ratio=1.5,
            rr_ratio_crypto=1.5,
            trail_stock=2.0,
            trail_crypto=1.5,
            breakeven_pct=0.75,
            partial_exit_pct=2.5,  # A1: 50% at +2.5%
            tiered_t1_pct=1.5,
        ),
        "CARVER": PortfolioParams(
            name="CARVER",
            min_score=45,
            min_score_stock=45,
            rr_ratio=1.5,
            rr_ratio_crypto=1.5,
            trail_stock=2.0,
            trail_crypto=1.5,
            breakeven_pct=0.75,
            partial_exit_pct=2.5,
            tiered_t1_pct=1.5,
        ),
        "MAX": PortfolioParams(
            name="MAX",
            min_score=45,
            min_score_stock=50,  # Higher for stocks
            rr_ratio=2.0,
            rr_ratio_crypto=3.0,  # Differentiated R:R
            trail_stock=2.5,
            trail_crypto=1.5,  # Wider for stocks
            breakeven_pct=1.25,  # Higher breakeven
            partial_exit_pct=1.5,  # Stock: 1.5%, crypto handled separately
            tiered_t1_pct=1.5,  # Stock tier1, crypto uses 2.0
        ),
    }


# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class Trade:
    """A completed trade."""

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
class PortfolioResult:
    """Aggregated CPCV result for a portfolio."""

    name: str
    oos_sharpe: float = 0.0
    oos_sharpe_std: float = 0.0
    oos_pf: float = 0.0
    oos_wr: float = 0.0
    oos_max_dd: float = 0.0
    oos_total_trades: int = 0
    oos_net_pnl: float = 0.0
    is_sharpe: float = 0.0
    overfitting_ratio: float = 0.0
    consistency: float = 0.0
    fold_results: List[FoldResult] = None

    def __post_init__(self):
        if self.fold_results is None:
            self.fold_results = []


# =============================================================================
# CPCV ENGINE
# =============================================================================


class PortfolioComparator:
    """CPCV-based portfolio comparison using real signals."""

    def __init__(self, n_folds: int = N_FOLDS):
        self.n_folds = n_folds
        self.scorer = UnifiedSignalScorer()
        self.portfolios = get_portfolio_configs()

    def _calc_commission(self, shares: float, price: float, symbol: str) -> float:
        """Calculate commission using src/core."""
        return calculate_commission(
            shares=shares,
            price=price,
            symbol=symbol,
            schedule=_COMMISSION_SCHEDULE,
            leveraged_set=_CONFIG.leveraged_etfs,
        )

    def create_fold_indices(self, n_bars: int) -> List[Tuple[int, int]]:
        """Split data into N chronological folds."""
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
        """Apply purging and embargo for clean train/test splits."""
        test_start, test_end = fold_indices[test_fold]
        test_df = df.iloc[test_start:test_end].copy()

        train_indices = []
        for fold_id in train_folds:
            fold_start, fold_end = fold_indices[fold_id]
            if fold_id == test_fold - 1:
                fold_end = max(fold_start, fold_end - purge_bars)
            if fold_id == test_fold + 1:
                fold_start = min(fold_end, fold_start + embargo_bars)
            if fold_start < fold_end:
                train_indices.extend(range(fold_start, fold_end))

        if not train_indices:
            return pd.DataFrame(), test_df
        train_df = df.iloc[train_indices].copy()
        return train_df, test_df

    def simulate_portfolio(
        self,
        df: pd.DataFrame,
        symbol: str,
        params: PortfolioParams,
        is_crypto_sym: bool,
        regime_map: Optional[Dict[str, str]] = None,
    ) -> List[Trade]:
        """Simulate trades for a portfolio on given data."""
        if len(df) < MIN_BARS_SIGNAL + 10:
            return []

        trades = []
        closes = df["Close"].values
        highs = df["High"].values
        lows = df["Low"].values
        atr_values = calculate_atr(highs, lows, closes, period=14)

        # Get dates for regime lookup
        bar_dates = [
            idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            for idx in df.index
        ]

        # Select parameters based on asset class
        min_score = params.min_score if is_crypto_sym else params.min_score_stock
        trail_mult = params.trail_crypto if is_crypto_sym else params.trail_stock
        rr_ratio = params.rr_ratio_crypto if is_crypto_sym else params.rr_ratio
        target_mult = rr_ratio * STOP_ATR_MULT

        # For MAX, use differentiated partial exit
        if params.name == "MAX":
            partial_pct = 2.0 if is_crypto_sym else 1.5
        else:
            partial_pct = params.partial_exit_pct

        # Tiered thresholds
        tiered_t1 = params.tiered_t1_pct
        tiered_t2 = 3.0  # Fixed tier 2
        if params.name == "MAX":
            if is_crypto_sym:
                tiered_t1 = 2.0
                tiered_t2 = 4.0

        i = MIN_BARS_SIGNAL
        while i < len(df) - 1:
            if (i - MIN_BARS_SIGNAL) % SIGNAL_EVERY_N != 0:
                i += 1
                continue

            # Check regime
            if regime_map and i < len(bar_dates):
                regime = regime_map.get(bar_dates[i], "NEUTRAL")
                if regime == "EXTREME_BEAR":
                    i += SIGNAL_EVERY_N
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

            # Quality filter
            if signal.entry_quality not in ("EXCELLENT", "GOOD"):
                i += SIGNAL_EVERY_N
                continue

            # Score filter
            if abs(signal.score) < min_score:
                i += SIGNAL_EVERY_N
                continue

            direction = "long" if signal.score > 0 else "short"

            # Stocks are LONG-only (matches production)
            if not is_crypto_sym and direction == "short":
                i += SIGNAL_EVERY_N
                continue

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

            # Stops and targets
            if direction == "long":
                stop_loss = entry_price - STOP_ATR_MULT * atr_val
                target = entry_price + target_mult * atr_val
            else:
                stop_loss = entry_price + STOP_ATR_MULT * atr_val
                target = entry_price - target_mult * atr_val

            entry_comm = self._calc_commission(shares, entry_price, symbol)

            # Walk forward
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
                curr_atr = (
                    atr_values[j]
                    if j < len(atr_values) and not np.isnan(atr_values[j])
                    else atr_val
                )

                if direction == "long":
                    high_water = max(high_water, bar_high)
                    pnl_pct = (price - entry_price) / entry_price
                    pnl_pct_100 = pnl_pct * 100

                    # Partial exit
                    if not partial_done and pnl_pct_100 >= partial_pct:
                        partial_done = True
                        half = remaining_shares * 0.5
                        p_pnl = (price - entry_price) * half
                        p_comm = self._calc_commission(
                            half, price, symbol
                        ) + self._calc_commission(half, entry_price, symbol)
                        trades.append(
                            Trade(
                                entry_price=entry_price,
                                exit_price=price,
                                direction=direction,
                                shares=half,
                                pnl=p_pnl - p_comm,
                                pnl_pct=(p_pnl - p_comm) / (entry_price * half) * 100,
                                bars_held=j - i,
                                exit_reason="partial_a1",
                            )
                        )
                        remaining_shares -= half

                    # Stop loss
                    if bar_low <= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "breakeven_stop" if at_breakeven else "stop"
                        exit_bar = j
                        break

                    # Trailing stop
                    if trailing_stop > 0 and bar_low <= trailing_stop:
                        exit_price = trailing_stop
                        exit_reason = "trailing"
                        exit_bar = j
                        break

                    # Target
                    if bar_high >= target:
                        exit_price = target
                        exit_reason = "target"
                        exit_bar = j
                        break

                    # Breakeven
                    be_threshold = params.breakeven_pct / 100.0
                    if not at_breakeven and pnl_pct >= be_threshold:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing with tiered tightening
                    if at_breakeven:
                        eff_mult = trail_mult
                        if pnl_pct_100 >= tiered_t2:
                            eff_mult = 0.75
                        elif pnl_pct_100 >= tiered_t1:
                            eff_mult = 1.0
                        new_trail = high_water - eff_mult * curr_atr
                        trailing_stop = max(trailing_stop, new_trail)
                        if trailing_stop > stop_loss:
                            stop_loss = trailing_stop

                else:  # short
                    high_water = min(high_water, bar_low)
                    pnl_pct = (entry_price - price) / entry_price
                    pnl_pct_100 = pnl_pct * 100

                    # Partial exit for shorts
                    if not partial_done and pnl_pct_100 >= partial_pct:
                        partial_done = True
                        half = remaining_shares * 0.5
                        p_pnl = (entry_price - price) * half
                        p_comm = self._calc_commission(
                            half, price, symbol
                        ) + self._calc_commission(half, entry_price, symbol)
                        trades.append(
                            Trade(
                                entry_price=entry_price,
                                exit_price=price,
                                direction=direction,
                                shares=half,
                                pnl=p_pnl - p_comm,
                                pnl_pct=(p_pnl - p_comm) / (entry_price * half) * 100,
                                bars_held=j - i,
                                exit_reason="partial_a1",
                            )
                        )
                        remaining_shares -= half

                    # Stop loss
                    if bar_high >= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "breakeven_stop" if at_breakeven else "stop"
                        exit_bar = j
                        break

                    # Trailing stop
                    if trailing_stop > 0 and bar_high >= trailing_stop:
                        exit_price = trailing_stop
                        exit_reason = "trailing"
                        exit_bar = j
                        break

                    # Target
                    if bar_low <= target:
                        exit_price = target
                        exit_reason = "target"
                        exit_bar = j
                        break

                    # Breakeven
                    be_threshold = params.breakeven_pct / 100.0
                    if not at_breakeven and pnl_pct >= be_threshold:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing with tiered
                    if at_breakeven:
                        eff_mult = trail_mult
                        if pnl_pct_100 >= tiered_t2:
                            eff_mult = 0.75
                        elif pnl_pct_100 >= tiered_t1:
                            eff_mult = 1.0
                        new_trail = high_water + eff_mult * curr_atr
                        if trailing_stop > 0:
                            trailing_stop = min(trailing_stop, new_trail)
                        else:
                            trailing_stop = new_trail
                        if trailing_stop < stop_loss:
                            stop_loss = trailing_stop

            # End of data
            if exit_price is None:
                exit_price = closes[-1]
                exit_reason = "end_of_fold"
                exit_bar = len(df) - 1

            # Final P&L
            exit_comm = self._calc_commission(remaining_shares, exit_price, symbol)
            if direction == "long":
                gross = (exit_price - entry_price) * remaining_shares
            else:
                gross = (entry_price - exit_price) * remaining_shares

            net = gross - entry_comm - exit_comm
            trades.append(
                Trade(
                    entry_price=entry_price,
                    exit_price=exit_price,
                    direction=direction,
                    shares=remaining_shares,
                    pnl=net,
                    pnl_pct=net / (entry_price * remaining_shares) * 100
                    if remaining_shares > 0
                    else 0,
                    bars_held=exit_bar - i,
                    exit_reason=exit_reason,
                )
            )

            i = exit_bar + 1

        return trades

    def compute_metrics(self, trades: List[Trade], fold_id: int) -> FoldResult:
        """Compute performance metrics from trades."""
        if not trades:
            return FoldResult(fold_id=fold_id)

        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]

        win_rate = len(wins) / len(trades) * 100 if trades else 0

        gross_profit = sum(t.pnl for t in wins)
        gross_loss = abs(sum(t.pnl for t in losses))
        pf = (
            gross_profit / gross_loss
            if gross_loss > 0
            else (2.0 if gross_profit > 0 else 0)
        )

        net_pnl = sum(t.pnl for t in trades)

        # Sharpe
        returns = [t.pnl_pct for t in trades]
        if len(returns) >= 2:
            mean_ret = np.mean(returns)
            std_ret = np.std(returns, ddof=1)
            if std_ret > 0:
                sharpe = mean_ret / std_ret * np.sqrt(min(len(trades) * 4, 252))
            else:
                sharpe = 0
        else:
            sharpe = 0

        # Max drawdown (capped at 100%)
        equity = [INITIAL_CAPITAL]
        for t in trades:
            equity.append(equity[-1] + t.pnl)
        peak = equity[0]
        max_dd = 0
        for eq in equity:
            peak = max(peak, eq)
            if peak > 0:
                dd = min(100, (peak - eq) / peak * 100)
            else:
                dd = 0
            max_dd = max(max_dd, dd)

        return FoldResult(
            fold_id=fold_id,
            sharpe=sharpe,
            profit_factor=pf,
            win_rate=win_rate,
            max_drawdown=max_dd,
            net_pnl=net_pnl,
            trade_count=len(trades),
        )

    def evaluate_portfolio(
        self,
        params: PortfolioParams,
        data: Dict[str, Tuple[pd.DataFrame, bool]],
        regime_map: Optional[Dict[str, str]] = None,
    ) -> PortfolioResult:
        """Run CPCV evaluation for a portfolio."""
        all_oos = []
        all_is = []

        for symbol, (df, is_crypto_sym) in data.items():
            n_bars = len(df)
            fold_indices = self.create_fold_indices(n_bars)
            paths = self.get_cpcv_paths()

            purge = PURGE_CRYPTO_BARS if is_crypto_sym else PURGE_STOCK_BARS
            embargo = EMBARGO_CRYPTO_BARS if is_crypto_sym else EMBARGO_STOCK_BARS

            for train_ids, test_id in paths:
                train_df, test_df = self.apply_purge_embargo(
                    df, fold_indices, train_ids, test_id, purge, embargo
                )

                # OOS
                if len(test_df) >= MIN_BARS_SIGNAL:
                    oos_trades = self.simulate_portfolio(
                        test_df, symbol, params, is_crypto_sym, regime_map
                    )
                    all_oos.append(self.compute_metrics(oos_trades, test_id))

                # IS
                if len(train_df) >= MIN_BARS_SIGNAL:
                    is_trades = self.simulate_portfolio(
                        train_df, symbol, params, is_crypto_sym, regime_map
                    )
                    all_is.append(self.compute_metrics(is_trades, test_id))

        result = PortfolioResult(name=params.name)

        if all_oos:
            sharpes = [f.sharpe for f in all_oos]
            result.oos_sharpe = float(np.mean(sharpes))
            result.oos_sharpe_std = float(np.std(sharpes)) if len(sharpes) > 1 else 0
            result.oos_pf = float(np.mean([f.profit_factor for f in all_oos]))
            result.oos_wr = float(np.mean([f.win_rate for f in all_oos]))
            result.oos_max_dd = float(np.mean([f.max_drawdown for f in all_oos]))
            result.oos_total_trades = sum(f.trade_count for f in all_oos)
            result.oos_net_pnl = sum(f.net_pnl for f in all_oos)
            result.fold_results = all_oos
            result.consistency = sum(1 for f in all_oos if f.sharpe > 0) / len(all_oos)

        if all_is:
            result.is_sharpe = float(np.mean([f.sharpe for f in all_is]))

        # Overfitting
        if result.oos_sharpe > 0 and result.is_sharpe > 0:
            result.overfitting_ratio = result.is_sharpe / result.oos_sharpe
        elif result.is_sharpe > 0 and result.oos_sharpe <= 0:
            result.overfitting_ratio = float("inf")
        else:
            result.overfitting_ratio = 1.0

        return result


# =============================================================================
# DATA DOWNLOAD
# =============================================================================


def download_data(
    symbols: List[str], interval: str, months: int = DATA_MONTHS
) -> Dict[str, pd.DataFrame]:
    """Download historical data."""
    data = {}
    end = datetime.now()
    start = end - timedelta(days=months * 30 + 10)

    for sym in symbols:
        try:
            log.info(f"  Downloading {sym} ({interval})...")
            ticker = yf.Ticker(sym)
            df = ticker.history(start=start, end=end, interval=interval)
            if df is not None and len(df) >= MIN_BARS_SIGNAL + 50:
                data[sym] = df
                log.info(f"    {sym}: {len(df)} bars")
            else:
                log.warning(f"    {sym}: insufficient data")
        except Exception as e:
            log.warning(f"    {sym}: failed - {e}")

    return data


def download_vix(months: int = DATA_MONTHS) -> Optional[pd.DataFrame]:
    """Download VIX for regime detection."""
    try:
        end = datetime.now()
        start = end - timedelta(days=months * 30 + 10)
        df = yf.Ticker("^VIX").history(start=start, end=end, interval="1d")
        if df is not None and len(df) > 50:
            log.info(f"  VIX: {len(df)} bars")
            return df
    except Exception as e:
        log.warning(f"  VIX download failed: {e}")
    return None


def calculate_regime_map(vix_df: Optional[pd.DataFrame]) -> Dict[str, str]:
    """Calculate regime for each date."""
    if vix_df is None:
        return {}

    regime_map = {}
    for idx, row in vix_df.iterrows():
        date_str = (
            idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        )
        vix_val = row["Close"]
        if vix_val >= VIX_PANIC:
            regime_map[date_str] = "EXTREME_BEAR"
        elif vix_val >= 25:
            regime_map[date_str] = "BEAR"
        elif vix_val <= 15:
            regime_map[date_str] = "BULL"
        else:
            regime_map[date_str] = "NEUTRAL"

    return regime_map


# =============================================================================
# OUTPUT
# =============================================================================


def print_results(results: Dict[str, PortfolioResult]):
    """Print comparison table."""
    print()
    print("=" * 120)
    print("  CPCV PORTFOLIO COMPARISON - Real UnifiedSignalScorer Signals")
    print("=" * 120)

    # Header
    print(
        f"{'Portfolio':<12} | {'OOS Sharpe':>10} | {'OOS PF':>7} | {'OOS WR%':>7} | "
        f"{'Max DD%':>7} | {'Trades':>6} | {'Net P&L':>10} | {'Consist':>7} | {'IS/OOS':>6}"
    )
    print("-" * 120)

    # Sort by OOS Sharpe
    sorted_results = sorted(results.values(), key=lambda r: r.oos_sharpe, reverse=True)

    for r in sorted_results:
        of_flag = "**" if r.overfitting_ratio > 2.0 else ""
        print(
            f"{r.name:<12} | {r.oos_sharpe:>10.3f} | {r.oos_pf:>7.2f} | "
            f"{r.oos_wr:>6.1f}% | {r.oos_max_dd:>6.1f}% | {r.oos_total_trades:>6} | "
            f"${r.oos_net_pnl:>9.2f} | {r.consistency:>6.0%} | {r.overfitting_ratio:>5.2f}{of_flag}"
        )

    print("-" * 120)

    # Best portfolio
    best = sorted_results[0]
    print(f"\n  BEST PORTFOLIO: {best.name}")
    print(f"    OOS Sharpe:     {best.oos_sharpe:.3f} (std={best.oos_sharpe_std:.3f})")
    print(f"    Profit Factor:  {best.oos_pf:.2f}")
    print(f"    Win Rate:       {best.oos_wr:.1f}%")
    print(f"    Max Drawdown:   {best.oos_max_dd:.1f}%")
    print(f"    Net P&L:        ${best.oos_net_pnl:.2f}")
    print(f"    Consistency:    {best.consistency:.0%} folds profitable")

    if best.overfitting_ratio > 2.0:
        print(
            f"    WARNING: Potential overfitting (IS/OOS = {best.overfitting_ratio:.2f})"
        )

    print()


def save_results(results: Dict[str, PortfolioResult], output_path: Path):
    """Save results to JSON."""
    output = {
        "comparison_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "method": "CPCV (5-fold, purge/embargo)",
        "portfolios": {},
    }

    for name, r in results.items():
        output["portfolios"][name] = {
            "oos_sharpe": round(r.oos_sharpe, 4),
            "oos_sharpe_std": round(r.oos_sharpe_std, 4),
            "oos_profit_factor": round(r.oos_pf, 4),
            "oos_win_rate": round(r.oos_wr, 2),
            "oos_max_drawdown": round(r.oos_max_dd, 2),
            "oos_total_trades": r.oos_total_trades,
            "oos_net_pnl": round(r.oos_net_pnl, 2),
            "is_sharpe": round(r.is_sharpe, 4),
            "overfitting_ratio": round(r.overfitting_ratio, 4),
            "consistency": round(r.consistency, 2),
        }

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    log.info(f"Results saved to {output_path}")


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(description="CPCV Portfolio Comparison")
    parser.add_argument(
        "--quick", action="store_true", help="Use fewer symbols for faster test"
    )
    args = parser.parse_args()

    print()
    print("=" * 80)
    print("  CPCV Portfolio Comparison")
    print("  Comparing CON, HYBRID, SMART, CARVER, MAX with Real Signals")
    print("=" * 80)
    print()

    # Select symbols
    if args.quick:
        crypto_syms = QUICK_CRYPTO
        stock_syms = QUICK_STOCKS
        log.info("Quick mode: reduced symbols")
    else:
        crypto_syms = CRYPTO_SYMBOLS
        stock_syms = STOCK_SYMBOLS

    # Download data
    log.info("Downloading data...")
    crypto_data = download_data(crypto_syms, CRYPTO_INTERVAL, DATA_MONTHS)
    stock_data = download_data(stock_syms, STOCK_INTERVAL, DATA_MONTHS)

    if not crypto_data and not stock_data:
        log.error("No data downloaded. Aborting.")
        return

    # Prepare data dict
    data = {}
    for sym, df in crypto_data.items():
        data[sym] = (df, True)
    for sym, df in stock_data.items():
        data[sym] = (df, False)

    log.info(f"Data ready: {len(crypto_data)} crypto, {len(stock_data)} stocks")

    # Download VIX for regime
    log.info("Downloading VIX for regime detection...")
    vix_df = download_vix(DATA_MONTHS)
    regime_map = calculate_regime_map(vix_df)

    # Run comparison
    comparator = PortfolioComparator()
    results = {}

    portfolios = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]

    for pf_name in portfolios:
        params = comparator.portfolios[pf_name]
        log.info(f"Evaluating {pf_name}...")
        start = time.time()
        result = comparator.evaluate_portfolio(params, data, regime_map)
        elapsed = time.time() - start
        log.info(
            f"  {pf_name}: {result.oos_total_trades} trades, "
            f"Sharpe={result.oos_sharpe:.3f}, PF={result.oos_pf:.2f} ({elapsed:.0f}s)"
        )
        results[pf_name] = result

    # Print results
    print_results(results)

    # Save results
    output_path = ROOT / "backtests" / "cpcv_portfolio_comparison_results.json"
    save_results(results, output_path)

    print(f"  Results saved: {output_path}")
    print()


if __name__ == "__main__":
    main()
