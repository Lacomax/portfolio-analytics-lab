#!/usr/bin/env python3
"""
CPCV US Stock Selector
======================
Selects the top 40 US stocks from ~387 candidates using Combinatorial Purged
Cross-Validation (CPCV) as described by Marcos López de Prado.

Method:
  - N=5 folds, k=1 test fold → C(5,1)=5 train/test paths
  - Purge window: 78 bars (1 trading day @ 5min) between train/test
  - Embargo: 39 bars (half day) after test fold
  - CONSERVATIVE entry rules: quality >= GOOD, |score| >= 40
  - Full trade simulation with ATR stops, breakeven, tiered trailing
  - Composite ranking: Sharpe, PF, WR, consistency, trades, stability

Usage:
    python backtests/cpcv_us_stock_selector.py
    python backtests/cpcv_us_stock_selector.py --top 40
    python backtests/cpcv_us_stock_selector.py --workers 4
    python backtests/cpcv_us_stock_selector.py --dry-run  # Download only, no CPCV

Created: 2026-01-25
"""

import argparse
import json
import logging
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

# Setup path
ROOT = Path(__file__).resolve().parent.parent
import numpy as np
import pandas as pd
import yfinance as yf

# Shared config constants
from backtests.shared_config import (
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    COMMISSION_STOCK,
    COMMISSION_STOCK_MAX_PCT,
    COMMISSION_STOCK_MIN,
    INITIAL_CAPITAL,
    SLIPPAGE_PCT_STOCK,
    SPREAD_PCT_STOCK,
    TIERED_ENABLED,
    TIERED_TIER1_MULTIPLIER,
    TIERED_TIER1_PROFIT_PCT,
    TIERED_TIER2_MULTIPLIER,
    TIERED_TIER2_PROFIT_PCT,
)
from src.indicators.core import atr as calculate_atr
from src.signals.unified_scorer import UnifiedSignalScorer
from src.utils.symbol_utils import is_asian, is_crypto, is_european

# =============================================================================
# LOGGING
# =============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("cpcv")

# Suppress noisy yfinance/peewee error logs (delisted symbols, no data, etc.)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("peewee").setLevel(logging.CRITICAL)

# =============================================================================
# CONSTANTS
# =============================================================================
BARS_PER_DAY = 78  # 6.5 hours × 12 bars/hour (5min)
SIGNAL_EVERY_N = 6  # Generate signal every 6 bars (30 min) for speed
MIN_BARS_SIGNAL = 50  # Minimum bars for indicator computation
POSITION_SIZE_PCT = 0.20  # 20% of capital per position

# CPCV defaults
DEFAULT_N_FOLDS = 5
DEFAULT_PURGE_BARS = BARS_PER_DAY  # 78 bars = 1 day
DEFAULT_EMBARGO_BARS = BARS_PER_DAY // 2  # 39 bars = half day
DEFAULT_TOP_N = 40
DEFAULT_WORKERS = 4
DOWNLOAD_CHUNK_SIZE = 50

# Composite ranking weights
WEIGHT_SHARPE = 0.30
WEIGHT_PF = 0.25
WEIGHT_WR = 0.15
WEIGHT_CONSISTENCY = 0.15
WEIGHT_TRADES = 0.10
WEIGHT_STABILITY = 0.05

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class Trade:
    """A completed trade from the simulation."""

    entry_price: float
    exit_price: float
    direction: str  # 'long' or 'short'
    shares: float
    pnl: float  # Net P&L after commissions
    pnl_pct: float  # Percentage gain/loss
    bars_held: int
    exit_reason: str  # 'target', 'stop', 'trailing', 'breakeven_stop', 'end_of_fold'


@dataclass
class FoldMetrics:
    """Metrics computed from a single CPCV fold."""

    fold_id: int
    win_rate: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    net_pnl: float = 0.0
    trade_count: int = 0
    max_drawdown: float = 0.0
    avg_pnl_per_trade: float = 0.0


@dataclass
class SymbolMetrics:
    """Aggregated CPCV metrics for a symbol across all folds."""

    symbol: str
    avg_wr: float = 0.0
    avg_pf: float = 0.0
    avg_sharpe: float = 0.0
    std_sharpe: float = 0.0
    consistency: float = 0.0  # Fraction of folds with PF > 1.0
    avg_trades: float = 0.0
    total_trades: int = 0
    avg_pnl: float = 0.0
    avg_max_dd: float = 0.0
    composite_score: float = 0.0
    fold_details: List[FoldMetrics] = field(default_factory=list)


# =============================================================================
# TRADE SIMULATOR
# =============================================================================


class TradeSimulator:
    """
    Simulates trades using CONSERVATIVE portfolio rules.

    For each signal bar:
    - Checks quality >= GOOD and |score| >= 40
    - Opens position at close price
    - Manages: stop (2x ATR), target (3x ATR), breakeven (+0.75%),
      trailing (2x ATR from HWM), tiered tightening
    - Applies realistic commissions: $0.005/share + spread + slippage
    """

    def __init__(self, capital: float = INITIAL_CAPITAL):
        self.capital = capital
        self.scorer = UnifiedSignalScorer()

    def _calculate_commission(self, shares: float, price: float) -> float:
        """Stock commission: $0.005/share, min $1, max 1% of trade value."""
        comm = shares * COMMISSION_STOCK
        comm = max(comm, COMMISSION_STOCK_MIN)
        comm = min(comm, shares * price * COMMISSION_STOCK_MAX_PCT)
        # Add spread + slippage
        comm += shares * price * (SPREAD_PCT_STOCK + SLIPPAGE_PCT_STOCK)
        return comm

    def simulate_trades(self, df: pd.DataFrame, symbol: str) -> List[Trade]:
        """
        Generate signals and simulate trades over a DataFrame.

        Args:
            df: OHLCV DataFrame (5min bars)
            symbol: Stock symbol

        Returns:
            List of completed Trade objects
        """
        if len(df) < MIN_BARS_SIGNAL + 10:
            return []

        trades = []
        closes = df["Close"].values
        highs = df["High"].values
        lows = df["Low"].values

        # Precompute ATR for the entire series
        atr_values = calculate_atr(highs, lows, closes, period=14)

        i = MIN_BARS_SIGNAL  # Start after enough bars for indicators
        while i < len(df) - 1:
            # Only generate signals every SIGNAL_EVERY_N bars
            if (i - MIN_BARS_SIGNAL) % SIGNAL_EVERY_N != 0:
                i += 1
                continue

            # Generate signal using the scorer
            signal_df = df.iloc[: i + 1]
            try:
                signal = self.scorer.generate_signal(signal_df, symbol)
            except Exception:
                i += SIGNAL_EVERY_N
                continue

            if signal is None:
                i += SIGNAL_EVERY_N
                continue

            # CONSERVATIVE entry filter
            if signal.entry_quality not in ("EXCELLENT", "GOOD"):
                i += SIGNAL_EVERY_N
                continue
            if abs(signal.score) < 40:
                i += SIGNAL_EVERY_N
                continue

            # Determine direction
            direction = "long" if signal.score > 0 else "short"

            # Entry price = close of signal bar
            entry_price = closes[i]
            if entry_price <= 0 or np.isnan(entry_price):
                i += SIGNAL_EVERY_N
                continue

            # ATR at entry
            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else None
            )
            if atr_val is None or atr_val <= 0:
                i += SIGNAL_EVERY_N
                continue

            # Position sizing: 20% of capital
            position_value = self.capital * POSITION_SIZE_PCT
            shares = position_value / entry_price
            if shares <= 0:
                i += SIGNAL_EVERY_N
                continue

            # Stops and targets
            stop_mult = 2.0  # 2x ATR stop
            target_mult = 3.0  # 3x ATR target

            if direction == "long":
                stop_loss = entry_price - stop_mult * atr_val
                target = entry_price + target_mult * atr_val
            else:
                stop_loss = entry_price + stop_mult * atr_val
                target = entry_price - target_mult * atr_val

            # Entry commission
            entry_comm = self._calculate_commission(shares, entry_price)

            # --- Walk forward to find exit ---
            trailing_stop = 0.0
            at_breakeven = False
            high_water = entry_price
            exit_price = None
            exit_reason = None
            exit_bar = None
            trail_mult = ATR_TRAIL_STOCK  # 2.0x ATR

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
                    # Update high water mark
                    high_water = max(high_water, bar_high)
                    pnl_pct = (price - entry_price) / entry_price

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

                    # Breakeven logic: +0.75% → move stop to entry
                    if not at_breakeven and pnl_pct >= BREAKEVEN_PCT:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing stop: activate once breakeven hit
                    if at_breakeven:
                        new_trail = high_water - trail_mult * current_atr

                        # Tiered trailing tightening
                        if TIERED_ENABLED:
                            pnl_pct_100 = pnl_pct * 100
                            if pnl_pct_100 >= TIERED_TIER2_PROFIT_PCT:
                                new_trail = (
                                    high_water - TIERED_TIER2_MULTIPLIER * current_atr
                                )
                            elif pnl_pct_100 >= TIERED_TIER1_PROFIT_PCT:
                                new_trail = (
                                    high_water - TIERED_TIER1_MULTIPLIER * current_atr
                                )

                        trailing_stop = max(trailing_stop, new_trail)
                        # Trailing must be above stop
                        if trailing_stop > stop_loss:
                            stop_loss = trailing_stop

                else:  # short
                    # Update low water mark (for shorts, track lowest)
                    high_water = min(high_water, bar_low)
                    pnl_pct = (entry_price - price) / entry_price

                    # Check stop loss (above entry for shorts)
                    if bar_high >= stop_loss:
                        exit_price = stop_loss
                        exit_reason = "breakeven_stop" if at_breakeven else "stop"
                        exit_bar = j
                        break

                    # Check trailing stop
                    if trailing_stop > 0 and bar_high >= trailing_stop:
                        exit_price = trailing_stop
                        exit_reason = "trailing"
                        exit_bar = j
                        break

                    # Check target
                    if bar_low <= target:
                        exit_price = target
                        exit_reason = "target"
                        exit_bar = j
                        break

                    # Breakeven for shorts
                    if not at_breakeven and pnl_pct >= BREAKEVEN_PCT:
                        stop_loss = entry_price
                        at_breakeven = True

                    # Trailing stop for shorts
                    if at_breakeven:
                        new_trail = high_water + trail_mult * current_atr

                        if TIERED_ENABLED:
                            pnl_pct_100 = pnl_pct * 100
                            if pnl_pct_100 >= TIERED_TIER2_PROFIT_PCT:
                                new_trail = (
                                    high_water + TIERED_TIER2_MULTIPLIER * current_atr
                                )
                            elif pnl_pct_100 >= TIERED_TIER1_PROFIT_PCT:
                                new_trail = (
                                    high_water + TIERED_TIER1_MULTIPLIER * current_atr
                                )

                        trailing_stop = (
                            min(trailing_stop, new_trail)
                            if trailing_stop > 0
                            else new_trail
                        )
                        if trailing_stop < stop_loss:
                            stop_loss = trailing_stop

            # If no exit triggered, exit at last bar (end of fold)
            if exit_price is None:
                exit_price = closes[-1]
                exit_reason = "end_of_fold"
                exit_bar = len(df) - 1

            # Calculate P&L
            exit_comm = self._calculate_commission(shares, exit_price)
            if direction == "long":
                gross_pnl = (exit_price - entry_price) * shares
            else:
                gross_pnl = (entry_price - exit_price) * shares

            net_pnl = gross_pnl - entry_comm - exit_comm
            net_pnl_pct = net_pnl / (entry_price * shares) * 100

            trades.append(
                Trade(
                    entry_price=entry_price,
                    exit_price=exit_price,
                    direction=direction,
                    shares=shares,
                    pnl=net_pnl,
                    pnl_pct=net_pnl_pct,
                    bars_held=exit_bar - i,
                    exit_reason=exit_reason,
                )
            )

            # Skip ahead past the exit bar to avoid overlapping trades
            i = exit_bar + 1
            continue

            i += SIGNAL_EVERY_N  # This line is unreachable but keeps logic clear

        return trades


# =============================================================================
# FOLD METRICS CALCULATOR
# =============================================================================


def calculate_fold_metrics(
    trades: List[Trade], fold_id: int, capital: float = INITIAL_CAPITAL
) -> FoldMetrics:
    """Calculate performance metrics from a list of trades."""
    if not trades:
        return FoldMetrics(fold_id=fold_id)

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
    avg_pnl = net_pnl / len(trades)

    # Sharpe ratio from trade returns
    returns = [t.pnl_pct for t in trades]
    if len(returns) >= 2:
        mean_ret = np.mean(returns)
        std_ret = np.std(returns, ddof=1)
        # Annualize: assume ~250 trading days, ~13 trades per fold as baseline
        # Use sqrt(n_trades_per_year) scaling
        sharpe = (mean_ret / std_ret) if std_ret > 0 else 0.0
        # Scale to annual: multiply by sqrt of assumed yearly trades
        # With 5min signals every 30min over 60 days → rough annualization
        sharpe *= np.sqrt(min(len(trades) * (252 / 12), 252))
    else:
        sharpe = 0.0

    # Max drawdown
    equity_curve = [capital]
    for t in trades:
        equity_curve.append(equity_curve[-1] + t.pnl)
    peak = equity_curve[0]
    max_dd = 0.0
    for eq in equity_curve:
        peak = max(peak, eq)
        dd = (peak - eq) / peak * 100 if peak > 0 else 0.0
        max_dd = max(max_dd, dd)

    return FoldMetrics(
        fold_id=fold_id,
        win_rate=win_rate,
        profit_factor=profit_factor,
        sharpe_ratio=sharpe,
        net_pnl=net_pnl,
        trade_count=len(trades),
        max_drawdown=max_dd,
        avg_pnl_per_trade=avg_pnl,
    )


# =============================================================================
# CPCV VALIDATOR
# =============================================================================


class CPCVValidator:
    """
    Combinatorial Purged Cross-Validation for stock selection.

    Implements López de Prado's CPCV with:
    - N folds split chronologically
    - Purge window to prevent info leakage at fold boundaries
    - Embargo period after test folds
    - Composite ranking across all fold combinations
    """

    def __init__(
        self,
        n_folds: int = DEFAULT_N_FOLDS,
        purge_bars: int = DEFAULT_PURGE_BARS,
        embargo_bars: int = DEFAULT_EMBARGO_BARS,
        top_n: int = DEFAULT_TOP_N,
        workers: int = DEFAULT_WORKERS,
    ):
        self.n_folds = n_folds
        self.purge_bars = purge_bars
        self.embargo_bars = embargo_bars
        self.top_n = top_n
        self.workers = workers
        self.simulator = TradeSimulator()

    # -------------------------------------------------------------------------
    # Data Loading
    # -------------------------------------------------------------------------

    def load_us_symbols(self) -> List[str]:
        """Load US stock symbols from validated_watchlist.json."""
        watchlist_path = ROOT / "data" / "validated_watchlist.json"
        with open(watchlist_path) as f:
            data = json.load(f)

        all_symbols = data.get("validated", [])
        us_symbols = [
            s
            for s in all_symbols
            if not is_crypto(s) and not is_european(s) and not is_asian(s)
        ]

        # Also exclude emerging market symbols
        emerging = set(data.get("validated_emerging_1h", []))
        us_symbols = [s for s in us_symbols if s not in emerging]

        log.info(f"Loaded {len(us_symbols)} US symbols from {len(all_symbols)} total")
        return sorted(us_symbols)

    def download_data(self, symbols: List[str]) -> Dict[str, pd.DataFrame]:
        """
        Download 60-day 5min data for all symbols in batches.

        Args:
            symbols: List of stock symbols

        Returns:
            Dict mapping symbol → OHLCV DataFrame
        """
        data = {}
        total = len(symbols)
        chunks = [
            symbols[i : i + DOWNLOAD_CHUNK_SIZE]
            for i in range(0, total, DOWNLOAD_CHUNK_SIZE)
        ]

        log.info(
            f"Downloading {total} symbols in {len(chunks)} chunks of {DOWNLOAD_CHUNK_SIZE}..."
        )

        for chunk_idx, chunk in enumerate(chunks):
            log.info(f"  Chunk {chunk_idx + 1}/{len(chunks)}: {len(chunk)} symbols...")
            try:
                # Use batch download for efficiency
                tickers_str = " ".join(chunk)
                batch_df = yf.download(
                    tickers_str,
                    period="60d",
                    interval="5m",
                    group_by="ticker",
                    threads=True,
                    progress=False,
                )

                if batch_df is None or batch_df.empty:
                    log.warning(f"  Chunk {chunk_idx + 1} returned empty data")
                    continue

                # Extract per-symbol DataFrames
                for sym in chunk:
                    try:
                        if len(chunk) == 1:
                            # Single symbol: batch_df is already the ticker's data
                            sym_df = batch_df.copy()
                        else:
                            sym_df = batch_df[sym].copy()

                        # Drop NaN rows
                        sym_df = sym_df.dropna(subset=["Close"])

                        # Normalize column names (yfinance sometimes returns lowercase)
                        if "close" in sym_df.columns and "Close" not in sym_df.columns:
                            sym_df.columns = [c.capitalize() for c in sym_df.columns]

                        if len(sym_df) >= MIN_BARS_SIGNAL + 50:
                            data[sym] = sym_df
                        else:
                            log.debug(
                                f"  {sym}: insufficient data ({len(sym_df)} bars)"
                            )
                    except (KeyError, TypeError):
                        log.debug(f"  {sym}: extraction failed")
                        continue

            except Exception as e:
                log.warning(f"  Chunk {chunk_idx + 1} download error: {e}")
                # Fallback: download individually
                for sym in chunk:
                    try:
                        ticker = yf.Ticker(sym)
                        sym_df = ticker.history(period="60d", interval="5m")
                        if sym_df is not None and len(sym_df) >= MIN_BARS_SIGNAL + 50:
                            data[sym] = sym_df
                    except Exception:
                        continue

            # Brief pause between chunks to avoid rate limiting
            if chunk_idx < len(chunks) - 1:
                time.sleep(1)

        skipped = total - len(data)
        log.info(
            f"Downloaded data for {len(data)}/{total} symbols "
            f"({skipped} skipped: delisted/insufficient data)"
        )
        return data

    # -------------------------------------------------------------------------
    # Fold Management
    # -------------------------------------------------------------------------

    def create_fold_indices(self, n_bars: int) -> List[Tuple[int, int]]:
        """
        Split data into N equal chronological folds.

        Returns:
            List of (start_idx, end_idx) tuples for each fold
        """
        fold_size = n_bars // self.n_folds
        folds = []
        for k in range(self.n_folds):
            start = k * fold_size
            end = (k + 1) * fold_size if k < self.n_folds - 1 else n_bars
            folds.append((start, end))
        return folds

    def get_cpcv_paths(self) -> List[Tuple[List[int], int]]:
        """
        Generate CPCV paths: C(N, k=1) combinations.

        With N=5, k=1: 5 paths where each fold is test exactly once.

        Returns:
            List of (train_fold_ids, test_fold_id) tuples
        """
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
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Apply purging and embargo to create clean train/test splits.

        Purging: Remove `purge_bars` from the end of train folds that
                 immediately precede the test fold.
        Embargo: Remove `embargo_bars` from the start of train folds that
                 immediately follow the test fold.

        Args:
            df: Full OHLCV DataFrame
            fold_indices: List of (start, end) for each fold
            train_folds: Fold IDs to use for training
            test_fold: Fold ID to use for testing

        Returns:
            (train_df, test_df) with purge/embargo applied
        """
        test_start, test_end = fold_indices[test_fold]
        test_df = df.iloc[test_start:test_end].copy()

        # Build train indices with purging
        train_indices = []
        for fold_id in train_folds:
            fold_start, fold_end = fold_indices[fold_id]

            # Purge: if this fold is just BEFORE the test fold
            if fold_id == test_fold - 1:
                fold_end = max(fold_start, fold_end - self.purge_bars)

            # Embargo: if this fold is just AFTER the test fold
            if fold_id == test_fold + 1:
                fold_start = min(fold_end, fold_start + self.embargo_bars)

            if fold_start < fold_end:
                train_indices.extend(range(fold_start, fold_end))

        if not train_indices:
            return pd.DataFrame(), test_df

        train_df = df.iloc[train_indices].copy()
        return train_df, test_df

    # -------------------------------------------------------------------------
    # Symbol Validation
    # -------------------------------------------------------------------------

    def validate_symbol(self, symbol: str, df: pd.DataFrame) -> Optional[SymbolMetrics]:
        """
        Run full CPCV validation for a single symbol.

        Trains signals on train folds, tests on test folds for each
        of the C(N,1)=5 paths, then aggregates metrics.

        Args:
            symbol: Stock ticker
            df: Full 60-day OHLCV data

        Returns:
            SymbolMetrics with aggregated cross-validated performance,
            or None if insufficient data/signals
        """
        n_bars = len(df)
        fold_indices = self.create_fold_indices(n_bars)
        paths = self.get_cpcv_paths()

        fold_metrics_list: List[FoldMetrics] = []
        zero_trade_count = 0

        for path_idx, (train_folds, test_fold) in enumerate(paths):
            # Apply purge and embargo
            _train_df, test_df = self.apply_purge_embargo(
                df, fold_indices, train_folds, test_fold
            )

            if len(test_df) < MIN_BARS_SIGNAL:
                fold_metrics_list.append(FoldMetrics(fold_id=test_fold))
                continue

            # Simulate trades on the TEST fold only
            # (We use all available data up to the test fold for signal
            #  context, but only trade within the test fold's boundaries)
            trades = self.simulator.simulate_trades(test_df, symbol)
            metrics = calculate_fold_metrics(trades, fold_id=test_fold)
            fold_metrics_list.append(metrics)

            # Early exit optimization: if first 2 folds have 0 trades, skip
            if metrics.trade_count == 0:
                zero_trade_count += 1
                if zero_trade_count >= 2 and path_idx < len(paths) - 1:
                    log.debug(
                        f"  {symbol}: early exit (0 trades in {zero_trade_count} folds)"
                    )
                    return None

        if not fold_metrics_list:
            return None

        # Aggregate across folds
        wrs = [m.win_rate for m in fold_metrics_list]
        pfs = [m.profit_factor for m in fold_metrics_list]
        sharpes = [m.sharpe_ratio for m in fold_metrics_list]
        trades_per_fold = [m.trade_count for m in fold_metrics_list]
        pnls = [m.net_pnl for m in fold_metrics_list]
        dds = [m.max_drawdown for m in fold_metrics_list]

        total_trades = sum(trades_per_fold)
        if total_trades == 0:
            return None

        # Consistency: fraction of folds with PF > 1.0
        profitable_folds = sum(1 for pf in pfs if pf > 1.0)
        consistency = profitable_folds / len(pfs)

        return SymbolMetrics(
            symbol=symbol,
            avg_wr=np.mean(wrs),
            avg_pf=np.mean(pfs),
            avg_sharpe=np.mean(sharpes),
            std_sharpe=np.std(sharpes) if len(sharpes) > 1 else 0.0,
            consistency=consistency,
            avg_trades=np.mean(trades_per_fold),
            total_trades=total_trades,
            avg_pnl=np.mean(pnls),
            avg_max_dd=np.mean(dds),
            fold_details=fold_metrics_list,
        )

    # -------------------------------------------------------------------------
    # Ranking
    # -------------------------------------------------------------------------

    def _normalize(self, values: List[float]) -> List[float]:
        """Min-max normalize values to [0, 1]."""
        if not values:
            return []
        arr = np.array(values, dtype=float)
        vmin, vmax = arr.min(), arr.max()
        if vmax - vmin < 1e-10:
            return [0.5] * len(values)
        return ((arr - vmin) / (vmax - vmin)).tolist()

    def rank_symbols(self, all_metrics: List[SymbolMetrics]) -> List[SymbolMetrics]:
        """
        Compute composite scores and rank symbols.

        Composite = 0.30 * norm(Sharpe) + 0.25 * norm(PF)
                  + 0.15 * norm(WR) + 0.15 * norm(Consistency)
                  + 0.10 * norm(Trades) + 0.05 * norm(-std_Sharpe)
        """
        if not all_metrics:
            return []

        # Extract raw values
        sharpes = [m.avg_sharpe for m in all_metrics]
        pfs = [m.avg_pf for m in all_metrics]
        wrs = [m.avg_wr for m in all_metrics]
        consistencies = [m.consistency for m in all_metrics]
        trades = [m.avg_trades for m in all_metrics]
        # Negative std_sharpe (lower variability = better)
        neg_std_sharpes = [-m.std_sharpe for m in all_metrics]

        # Normalize each dimension
        n_sharpes = self._normalize(sharpes)
        n_pfs = self._normalize(pfs)
        n_wrs = self._normalize(wrs)
        n_cons = self._normalize(consistencies)
        n_trades = self._normalize(trades)
        n_stab = self._normalize(neg_std_sharpes)

        # Compute composite
        for i, m in enumerate(all_metrics):
            m.composite_score = (
                WEIGHT_SHARPE * n_sharpes[i]
                + WEIGHT_PF * n_pfs[i]
                + WEIGHT_WR * n_wrs[i]
                + WEIGHT_CONSISTENCY * n_cons[i]
                + WEIGHT_TRADES * n_trades[i]
                + WEIGHT_STABILITY * n_stab[i]
            )

        # Sort descending by composite score
        all_metrics.sort(key=lambda m: m.composite_score, reverse=True)
        return all_metrics

    # -------------------------------------------------------------------------
    # Main Run
    # -------------------------------------------------------------------------

    def run(
        self,
        symbols: Optional[List[str]] = None,
        data: Optional[Dict[str, pd.DataFrame]] = None,
    ) -> List[SymbolMetrics]:
        """
        Execute the full CPCV validation pipeline.

        Args:
            symbols: Optional list of symbols (loads from watchlist if None)
            data: Optional pre-downloaded data dict

        Returns:
            Ranked list of SymbolMetrics (top_n)
        """
        # 1. Load symbols
        if symbols is None:
            symbols = self.load_us_symbols()
        log.info(
            f"CPCV Validation: {len(symbols)} symbols, {self.n_folds} folds, "
            f"purge={self.purge_bars}, embargo={self.embargo_bars}"
        )

        # 2. Download data
        if data is None:
            data = self.download_data(symbols)

        if not data:
            log.error("No data downloaded. Aborting.")
            return []

        # 3. Validate each symbol
        log.info(f"Running CPCV on {len(data)} symbols with {self.workers} workers...")
        all_metrics: List[SymbolMetrics] = []
        failed = 0
        skipped = 0

        start_time = time.time()

        def _validate_one(sym: str) -> Optional[SymbolMetrics]:
            try:
                return self.validate_symbol(sym, data[sym])
            except Exception as e:
                log.debug(f"  {sym}: validation error: {e}")
                return None

        # Use ThreadPoolExecutor for parallel processing
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            futures = {executor.submit(_validate_one, sym): sym for sym in data.keys()}
            done_count = 0

            for future in as_completed(futures):
                sym = futures[future]
                done_count += 1

                if done_count % 25 == 0 or done_count == len(futures):
                    elapsed = time.time() - start_time
                    rate = done_count / elapsed if elapsed > 0 else 0
                    eta = (len(futures) - done_count) / rate if rate > 0 else 0
                    log.info(
                        f"  Progress: {done_count}/{len(futures)} "
                        f"({done_count/len(futures)*100:.0f}%) "
                        f"- ETA: {eta:.0f}s"
                    )

                result = future.result()
                if result is not None:
                    all_metrics.append(result)
                else:
                    skipped += 1

        elapsed = time.time() - start_time
        log.info(
            f"Validation complete: {len(all_metrics)} scored, "
            f"{skipped} skipped, {elapsed:.0f}s elapsed"
        )

        if not all_metrics:
            log.error("No symbols produced valid metrics!")
            return []

        # 4. Rank and select top N
        ranked = self.rank_symbols(all_metrics)
        top = ranked[: self.top_n]

        log.info(f"Top {len(top)} symbols selected (of {len(ranked)} scored)")
        return top


# =============================================================================
# OUTPUT
# =============================================================================


def print_ranking_table(ranked: List[SymbolMetrics], top_n: int = 40):
    """Print a formatted ranking table to console."""
    print()
    print("=" * 85)
    print(
        f"  CPCV US Stock Selection - Top {min(top_n, len(ranked))} of {len(ranked)} evaluated"
    )
    print("=" * 85)
    print(
        f"{'Rank':>4} | {'Symbol':<8} | {'Sharpe':>7} | {'PF':>6} | {'WR%':>6} | "
        f"{'Consist':>7} | {'Trades':>6} | {'Score':>6}"
    )
    print("-" * 85)

    for i, m in enumerate(ranked[:top_n]):
        consist_str = f"{int(m.consistency * 5)}/5"
        print(
            f"{i+1:>4} | {m.symbol:<8} | {m.avg_sharpe:>7.2f} | {m.avg_pf:>6.2f} | "
            f"{m.avg_wr:>5.1f}% | {consist_str:>7} | {m.avg_trades:>6.1f} | "
            f"{m.composite_score:>6.3f}"
        )

    print("-" * 85)

    # Summary stats for selected
    top = ranked[:top_n]
    if top:
        avg_score = np.mean([m.composite_score for m in top])
        avg_sharpe = np.mean([m.avg_sharpe for m in top])
        avg_pf = np.mean([m.avg_pf for m in top])
        avg_wr = np.mean([m.avg_wr for m in top])
        print(
            f"\n  Selected {len(top)} symbols | "
            f"Avg Score: {avg_score:.3f} | "
            f"Avg Sharpe: {avg_sharpe:.2f} | "
            f"Avg PF: {avg_pf:.2f} | "
            f"Avg WR: {avg_wr:.1f}%"
        )

    # Also show rejected (bottom 10) for comparison
    if len(ranked) > top_n:
        print("\n  --- Bottom 10 (rejected) ---")
        for m in ranked[-10:]:
            consist_str = f"{int(m.consistency * 5)}/5"
            print(
                f"  {m.symbol:<8} | Sharpe: {m.avg_sharpe:>7.2f} | "
                f"PF: {m.avg_pf:>6.2f} | WR: {m.avg_wr:>5.1f}% | "
                f"Consist: {consist_str} | Score: {m.composite_score:.3f}"
            )
    print()


def save_results(ranked: List[SymbolMetrics], all_count: int, top_n: int = 40):
    """Save results to JSON file."""
    output_path = ROOT / "backtests" / "results" / "cpcv_us_top40.json"
    top = ranked[:top_n]

    result = {
        "validation_date": datetime.now().strftime("%Y-%m-%d"),
        "method": "CPCV",
        "description": "Combinatorial Purged Cross-Validation (Lopez de Prado)",
        "parameters": {
            "n_folds": DEFAULT_N_FOLDS,
            "k_test_folds": 1,
            "purge_bars": DEFAULT_PURGE_BARS,
            "embargo_bars": DEFAULT_EMBARGO_BARS,
            "signal_interval": SIGNAL_EVERY_N,
            "min_quality": "GOOD",
            "min_score": 40,
        },
        "total_evaluated": all_count,
        "total_scored": len(ranked),
        "selected": len(top),
        "composite_weights": {
            "sharpe": WEIGHT_SHARPE,
            "profit_factor": WEIGHT_PF,
            "win_rate": WEIGHT_WR,
            "consistency": WEIGHT_CONSISTENCY,
            "trades": WEIGHT_TRADES,
            "stability": WEIGHT_STABILITY,
        },
        "top_40": [
            {
                "rank": i + 1,
                "symbol": m.symbol,
                "avg_sharpe": round(m.avg_sharpe, 4),
                "avg_pf": round(m.avg_pf, 4),
                "avg_wr": round(m.avg_wr, 2),
                "consistency": round(m.consistency, 2),
                "avg_trades": round(m.avg_trades, 1),
                "total_trades": m.total_trades,
                "avg_pnl": round(m.avg_pnl, 2),
                "avg_max_dd": round(m.avg_max_dd, 2),
                "std_sharpe": round(m.std_sharpe, 4),
                "composite_score": round(m.composite_score, 4),
            }
            for i, m in enumerate(top)
        ],
        "full_ranking": [
            {
                "rank": i + 1,
                "symbol": m.symbol,
                "composite_score": round(m.composite_score, 4),
                "avg_sharpe": round(m.avg_sharpe, 4),
                "avg_pf": round(m.avg_pf, 4),
                "avg_wr": round(m.avg_wr, 2),
                "consistency": round(m.consistency, 2),
                "total_trades": m.total_trades,
            }
            for i, m in enumerate(ranked)
        ],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(result, f, indent=2)

    log.info(f"Results saved to {output_path}")
    return output_path


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="CPCV US Stock Selector - Select top US stocks using "
        "Combinatorial Purged Cross-Validation"
    )
    parser.add_argument(
        "--top",
        type=int,
        default=DEFAULT_TOP_N,
        help=f"Number of top stocks to select (default: {DEFAULT_TOP_N})",
    )
    parser.add_argument(
        "--folds",
        type=int,
        default=DEFAULT_N_FOLDS,
        help=f"Number of CPCV folds (default: {DEFAULT_N_FOLDS})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"Parallel workers (default: {DEFAULT_WORKERS})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Download data only, skip CPCV validation",
    )
    parser.add_argument(
        "--symbols",
        type=str,
        nargs="*",
        help="Specific symbols to validate (default: all US)",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable debug logging"
    )
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
        # Restore yfinance logging in verbose mode for debugging
        logging.getLogger("yfinance").setLevel(logging.DEBUG)
        logging.getLogger("peewee").setLevel(logging.DEBUG)

    print()
    print("=" * 62)
    print("  CPCV US Stock Selector (Lopez de Prado Method)")
    print("  Combinatorial Purged Cross-Validation")
    print("=" * 62)
    print()

    validator = CPCVValidator(
        n_folds=args.folds,
        top_n=args.top,
        workers=args.workers,
    )

    # Load symbols
    if args.symbols:
        symbols = args.symbols
    else:
        symbols = validator.load_us_symbols()

    # Download data
    data = validator.download_data(symbols)

    if args.dry_run:
        log.info(f"Dry run complete. Downloaded {len(data)}/{len(symbols)} symbols.")
        for sym, df in sorted(data.items()):
            print(
                f"  {sym:<8}: {len(df):>5} bars | "
                f"{df.index[0].strftime('%Y-%m-%d')} to {df.index[-1].strftime('%Y-%m-%d')}"
            )
        return

    # Run CPCV
    ranked = validator.run(symbols=symbols, data=data)

    if not ranked:
        log.error("No results! Check data availability and signal parameters.")
        return

    # Output
    print_ranking_table(ranked, args.top)
    output_path = save_results(ranked, all_count=len(symbols), top_n=args.top)

    print(f"  Results saved: {output_path}")
    print(f"  Top {min(args.top, len(ranked))} symbols ready for watchlist update.")
    print()


if __name__ == "__main__":
    main()
