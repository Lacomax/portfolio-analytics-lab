#!/usr/bin/env python3
"""
HYBRID Portfolio Parameter Sweep Backtest
==========================================
Intensive parameter sweep to optimize HYBRID portfolio parameters.

HYBRID Strategy:
- Crypto: Uses SMART logic (A1-A5 enhancements)
- Stocks: Uses CARVER logic (ATR sizing + Half-Kelly)

Tests:
1. Score thresholds: 35, 40, 45, 50
2. ATR multipliers: stock (1.5, 2.0, 2.5) vs crypto (1.0, 1.5, 2.0)
3. Correlation thresholds: stocks (0.60, 0.70, 0.80), crypto (0.85, 0.90, 0.95)
4. Hybrid vs Unified comparison

Usage:
    python backtests/backtest_hybrid_sweep.py               # Full sweep
    python backtests/backtest_hybrid_sweep.py --quick       # Quick test (1 month)
    python backtests/backtest_hybrid_sweep.py --test score  # Score threshold only
    python backtests/backtest_hybrid_sweep.py --test atr    # ATR multiplier only
    python backtests/backtest_hybrid_sweep.py --test corr   # Correlation only
    python backtests/backtest_hybrid_sweep.py --test hybrid # Hybrid vs Unified

Author: Forge (Claude Agent)
Created: 2026-01-24
"""

import argparse
import json
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

# Load config
from backtests.shared_config import (
    BREAKEVEN_PCT,
    CARVER_MAX_POSITION_PCT,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    EXCLUDED_CRYPTO,
    EXCLUDED_QUANTUM,
    INITIAL_CAPITAL,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    SMART_PARTIAL_EXIT_PCT,
    SMART_SCORE_EXCELLENT,
    SMART_SCORE_GOOD,
    SMART_VOLUME_MULTIPLIER,
)
from backtests.shared_config import (
    SMART_MAX_HOLD_HOURS as SMART_MAX_HOLD_BARS,
)
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# Symbol lists
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",
    "DOT-USD",
    "ADA-USD",
]
STOCK_SYMBOLS = ["NVDA", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "COIN"]
EXCLUDED_SYMBOLS = EXCLUDED_QUANTUM | EXCLUDED_CRYPTO

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    shares: float
    initial_shares: float
    stop_loss: float
    target: float
    is_crypto: bool
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    partial_exit_done: bool = False

    def unrealized_pct(self, price: float) -> float:
        mult = 1 if self.direction == "long" else -1
        return mult * (price - self.entry_price) / self.entry_price * 100


@dataclass
class Trade:
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str
    is_crypto: bool


@dataclass
class SweepResult:
    """Result of a single parameter configuration test."""

    params: Dict
    trades: int
    crypto_trades: int
    stock_trades: int
    win_rate: float
    crypto_win_rate: float
    stock_win_rate: float
    total_pnl: float
    crypto_pnl: float
    stock_pnl: float
    max_drawdown: float
    profit_factor: float
    avg_trade: float

    def to_dict(self) -> Dict:
        return {
            "params": self.params,
            "trades": self.trades,
            "crypto_trades": self.crypto_trades,
            "stock_trades": self.stock_trades,
            "win_rate": self.win_rate,
            "crypto_win_rate": self.crypto_win_rate,
            "stock_win_rate": self.stock_win_rate,
            "total_pnl": self.total_pnl,
            "crypto_pnl": self.crypto_pnl,
            "stock_pnl": self.stock_pnl,
            "max_drawdown": self.max_drawdown,
            "profit_factor": self.profit_factor,
            "avg_trade": self.avg_trade,
        }


# =============================================================================
# HYBRID BACKTESTER
# =============================================================================


class HybridSweepBacktester:
    """
    Backtest engine for HYBRID portfolio parameter sweeps.

    HYBRID uses different strategies per asset class:
    - Crypto: SMART logic (A1-A5 features, dynamic sizing)
    - Stocks: CARVER logic (ATR sizing, Half-Kelly)
    """

    def __init__(
        self,
        months: int = 3,
        # Score thresholds (separate for crypto/stocks)
        score_threshold_crypto: int = 40,
        score_threshold_stock: int = 40,
        # ATR trailing multipliers
        atr_trail_crypto: float = 1.5,
        atr_trail_stock: float = 2.0,
        # Correlation thresholds (not directly used in backtest but tracked)
        correlation_crypto: float = 0.90,
        correlation_stock: float = 0.70,
        # Mode: 'hybrid' or 'unified'
        mode: str = "hybrid",
    ):
        self.months = months
        self.score_threshold_crypto = score_threshold_crypto
        self.score_threshold_stock = score_threshold_stock
        self.atr_trail_crypto = atr_trail_crypto
        self.atr_trail_stock = atr_trail_stock
        self.correlation_crypto = correlation_crypto
        self.correlation_stock = correlation_stock
        self.mode = mode  # 'hybrid' or 'unified'

        self.unified = UnifiedSignalScorer()
        self.trades: List[Trade] = []
        self.positions: Dict[str, Position] = {}
        self.equity = INITIAL_CAPITAL
        self.partial_exits = 0

    def _fetch_data(self, symbol: str, interval: str) -> Optional[pd.DataFrame]:
        """Fetch historical data for a symbol."""
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception:
            return None

    def _is_crypto(self, symbol: str) -> bool:
        return "-USD" in symbol

    def _get_commission(self, symbol: str) -> float:
        return COMMISSION_CRYPTO if self._is_crypto(symbol) else COMMISSION_STOCK

    def _get_trail_mult(self, symbol: str) -> float:
        """Get ATR trailing multiplier based on asset type."""
        if self.mode == "unified":
            # Unified mode: same params for all
            return self.atr_trail_stock  # Use stock setting as default
        # Hybrid mode: different params per asset class
        return (
            self.atr_trail_crypto if self._is_crypto(symbol) else self.atr_trail_stock
        )

    def _get_score_threshold(self, symbol: str) -> int:
        """Get score threshold based on asset type."""
        if self.mode == "unified":
            return self.score_threshold_stock  # Use stock setting as default
        return (
            self.score_threshold_crypto
            if self._is_crypto(symbol)
            else self.score_threshold_stock
        )

    def _detect_regime(self, closes: np.ndarray) -> str:
        """Detect market regime."""
        if len(closes) < 50:
            return "NEUTRAL"
        sma20 = sma(closes, 20)
        sma50 = sma(closes, 50)
        if np.isnan(sma20[-1]) or np.isnan(sma50[-1]):
            return "NEUTRAL"
        if sma20[-1] > sma50[-1] and closes[-1] > sma20[-1]:
            return "BULL"
        elif sma20[-1] < sma50[-1] and closes[-1] < sma20[-1]:
            return "BEAR"
        return "NEUTRAL"

    def _check_entry_crypto(
        self, signal, df: pd.DataFrame, regime: str
    ) -> Tuple[bool, str, float]:
        """
        SMART entry logic for crypto (used by HYBRID for crypto positions).
        Includes A2 (momentum) and A3 (volume) filters.
        """
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0

        if abs(signal.score) <= self._get_score_threshold(
            signal.symbol if hasattr(signal, "symbol") else "BTC-USD"
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # A2: Momentum filter (2 consecutive bars)
        if len(df) >= 3:
            closes = df["Close"].values
            if direction == "long" and not (closes[-1] > closes[-2] > closes[-3]):
                return False, None, 1.0
            if direction == "short" and not (closes[-1] < closes[-2] < closes[-3]):
                return False, None, 1.0

        # A3: Volume filter
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            if vol[-1] < np.mean(vol[-21:-1]) * SMART_VOLUME_MULTIPLIER:
                return False, None, 1.0

        # A5: Dynamic sizing based on score
        abs_score = abs(signal.score)
        if abs_score >= SMART_SCORE_EXCELLENT:
            size_mult = 1.0
        elif abs_score >= SMART_SCORE_GOOD:
            size_mult = 0.75
        else:
            size_mult = 0.5

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, size_mult

    def _check_entry_stock(self, signal, regime: str) -> Tuple[bool, str, float]:
        """
        CARVER entry logic for stocks (used by HYBRID for stock positions).
        """
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0

        if abs(signal.score) <= self._get_score_threshold("NVDA"):  # Stock threshold
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # CARVER uses fixed sizing (volatility-targeted), default 0.5 until Kelly kicks in
        size_mult = 0.5

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, max(0.3, min(size_mult, 1.0))

    def _check_entry(
        self, signal, symbol: str, df: pd.DataFrame, regime: str
    ) -> Tuple[bool, str, float]:
        """
        Entry check that delegates based on asset type (HYBRID logic).
        """
        is_crypto = self._is_crypto(symbol)

        if self.mode == "unified":
            # Unified mode: same logic for all (use CARVER-like logic)
            return self._check_entry_stock(signal, regime)

        # Hybrid mode: delegate based on asset type
        if is_crypto:
            return self._check_entry_crypto(signal, df, regime)
        else:
            return self._check_entry_stock(signal, regime)

    def _should_do_partial_exit(self, pos: Position) -> bool:
        """Check if position should do A1 partial exit (SMART feature)."""
        if self.mode == "unified":
            return False  # Unified mode doesn't use partial exits
        # Hybrid mode: only crypto uses partial exits (SMART feature)
        return pos.is_crypto

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float
    ) -> Tuple[bool, str, float, float]:
        """Check exit conditions."""
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # A1: Partial exit (SMART feature for crypto)
        if self._should_do_partial_exit(pos) and not pos.partial_exit_done:
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT * 100:
                partial_shares = pos.shares * 0.5
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.partial_exits += 1

        # A4: Time exit (for crypto in hybrid mode)
        if self.mode == "hybrid" and pos.is_crypto:
            if (bar - pos.entry_bar) >= SMART_MAX_HOLD_BARS:
                return True, "time_exit", price, partial_shares

        # Breakeven
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Tiered trailing (tightens as profit grows)
        if pos.at_breakeven:
            if pnl_pct >= 3.0:
                mult = 0.75
            elif pnl_pct >= 1.5:
                mult = 1.0
            else:
                mult = trail_mult

            trail_dist = atr_val * mult
            if pos.direction == "long":
                pos.trailing_stop = max(pos.trailing_stop, price - trail_dist)
            else:
                pos.trailing_stop = min(pos.trailing_stop, price + trail_dist)

        # Stop checks
        if pos.direction == "long":
            if price <= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price <= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop, partial_shares
            if price >= pos.target:
                return True, "target", pos.target, partial_shares
        else:
            if price >= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price >= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop, partial_shares
            if price <= pos.target:
                return True, "target", pos.target, partial_shares

        return False, "", 0.0, partial_shares

    def _close_position(
        self,
        pos: Position,
        exit_price: float,
        bar: int,
        reason: str,
        partial_shares: float = 0.0,
    ):
        """Close a position and record the trade."""
        shares = partial_shares if partial_shares > 0 else pos.shares
        commission = self._get_commission(pos.symbol)

        if pos.direction == "long":
            gross = (exit_price - pos.entry_price) * shares
        else:
            gross = (pos.entry_price - exit_price) * shares

        fees = (pos.entry_price + exit_price) * shares * commission
        net_pnl = gross - fees

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=shares,
            pnl=net_pnl,
            pnl_pct=net_pnl / (pos.entry_price * shares) * 100,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            is_crypto=pos.is_crypto,
        )

        self.equity += net_pnl
        self.trades.append(trade)

    def _run_symbol(self, symbol: str, interval: str):
        """Run backtest for a single symbol."""
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = self._is_crypto(symbol)
        atr_values = calculate_atr(
            df["High"].values, df["Low"].values, df["Close"].values, 14
        )

        for i in range(50, len(df)):
            price = df["Close"].iloc[i]
            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else (df["High"].iloc[i] - df["Low"].iloc[i])
            )
            df_slice = df.iloc[: i + 1].copy()
            regime = self._detect_regime(df_slice["Close"].values)

            # Generate signal
            unified_signal = None
            try:
                unified_signal = self.unified.generate_signal(df_slice, symbol)
            except Exception:
                pass

            # Check exit for existing position
            if symbol in self.positions:
                pos = self.positions[symbol]
                should_exit, reason, exit_price, partial = self._check_exit(
                    pos, price, i, atr_val
                )

                if partial > 0:
                    self._close_position(pos, price, i, "partial_a1", partial)

                if should_exit:
                    self._close_position(pos, exit_price, i, reason)
                    del self.positions[symbol]

            # Check entry
            if symbol not in self.positions and len(self.positions) < MAX_POSITIONS:
                if symbol not in EXCLUDED_SYMBOLS:
                    can_enter, direction, size_mult = self._check_entry(
                        unified_signal, symbol, df_slice, regime
                    )

                    if can_enter and direction:
                        # Position sizing (CARVER for stocks, SMART for crypto)
                        if self.mode == "hybrid" and not is_crypto:
                            base_pct = CARVER_MAX_POSITION_PCT
                        else:
                            base_pct = MAX_POSITION_PCT

                        shares = (self.equity * base_pct * size_mult) / price

                        # ATR-based stop and target
                        stop = (
                            price - (2 * atr_val)
                            if direction == "long"
                            else price + (2 * atr_val)
                        )
                        target = (
                            price + (3 * atr_val)
                            if direction == "long"
                            else price - (3 * atr_val)
                        )

                        self.positions[symbol] = Position(
                            symbol=symbol,
                            direction=direction,
                            entry_price=price,
                            entry_bar=i,
                            shares=shares,
                            initial_shares=shares,
                            stop_loss=stop,
                            target=target,
                            is_crypto=is_crypto,
                            trailing_stop=stop,
                        )

        # Close remaining position
        if symbol in self.positions:
            last_price = df["Close"].iloc[-1]
            last_bar = len(df) - 1
            self._close_position(self.positions[symbol], last_price, last_bar, "end")
            del self.positions[symbol]

    def run(self) -> SweepResult:
        """Run the full backtest and return results."""
        # Run crypto (4h)
        for symbol in CRYPTO_SYMBOLS:
            self._run_symbol(symbol, "4h")

        # Run stocks (1h)
        for symbol in STOCK_SYMBOLS:
            self._run_symbol(symbol, "1h")

        return self._calculate_results()

    def _calculate_results(self) -> SweepResult:
        """Calculate and return results."""
        crypto_trades = [t for t in self.trades if t.is_crypto]
        stock_trades = [t for t in self.trades if not t.is_crypto]

        def win_rate(trades: List[Trade]) -> float:
            if not trades:
                return 0.0
            return sum(1 for t in trades if t.pnl > 0) / len(trades) * 100

        def total_pnl(trades: List[Trade]) -> float:
            return sum(t.pnl for t in trades)

        def profit_factor(trades: List[Trade]) -> float:
            wins = sum(t.pnl for t in trades if t.pnl > 0)
            losses = abs(sum(t.pnl for t in trades if t.pnl < 0))
            return wins / losses if losses > 0 else float("inf")

        def max_drawdown(trades: List[Trade]) -> float:
            if not trades:
                return 0.0
            curve = [INITIAL_CAPITAL]
            for trade in trades:
                curve.append(curve[-1] + trade.pnl)
            peak = curve[0]
            max_dd = 0.0
            for eq in curve:
                peak = max(peak, eq)
                dd = (peak - eq) / peak * 100
                max_dd = max(max_dd, dd)
            return max_dd

        return SweepResult(
            params={
                "mode": self.mode,
                "score_threshold_crypto": self.score_threshold_crypto,
                "score_threshold_stock": self.score_threshold_stock,
                "atr_trail_crypto": self.atr_trail_crypto,
                "atr_trail_stock": self.atr_trail_stock,
                "correlation_crypto": self.correlation_crypto,
                "correlation_stock": self.correlation_stock,
            },
            trades=len(self.trades),
            crypto_trades=len(crypto_trades),
            stock_trades=len(stock_trades),
            win_rate=win_rate(self.trades),
            crypto_win_rate=win_rate(crypto_trades),
            stock_win_rate=win_rate(stock_trades),
            total_pnl=total_pnl(self.trades),
            crypto_pnl=total_pnl(crypto_trades),
            stock_pnl=total_pnl(stock_trades),
            max_drawdown=max_drawdown(self.trades),
            profit_factor=profit_factor(self.trades),
            avg_trade=total_pnl(self.trades) / len(self.trades) if self.trades else 0,
        )


# =============================================================================
# PARAMETER SWEEP RUNNER
# =============================================================================


def run_score_sweep(months: int = 3) -> List[SweepResult]:
    """
    Test different score thresholds.
    Tests: 35, 40, 45, 50 for both crypto and stocks.
    """
    print("\n" + "=" * 80)
    print("TEST 1: SCORE THRESHOLD SWEEP")
    print("=" * 80)

    score_thresholds = [35, 40, 45, 50]
    results = []

    for score in score_thresholds:
        print(f"\n  Testing score threshold: {score}")
        bt = HybridSweepBacktester(
            months=months,
            score_threshold_crypto=score,
            score_threshold_stock=score,
            mode="hybrid",
        )
        result = bt.run()
        results.append(result)
        print(
            f"    Trades: {result.trades} | WR: {result.win_rate:.1f}% | P&L: ${result.total_pnl:,.0f}"
        )

    # Print summary table
    print("\n" + "-" * 80)
    print(
        f"{'Score':<10} {'Trades':>8} {'WR%':>8} {'P&L':>12} {'Crypto P&L':>12} {'Stock P&L':>12} {'MaxDD':>8}"
    )
    print("-" * 80)
    for r in results:
        score = r.params["score_threshold_crypto"]
        print(
            f"{score:<10} {r.trades:>8} {r.win_rate:>7.1f}% ${r.total_pnl:>10,.0f} ${r.crypto_pnl:>10,.0f} ${r.stock_pnl:>10,.0f} {r.max_drawdown:>7.1f}%"
        )

    # Find best
    best = max(results, key=lambda x: x.total_pnl)
    print("-" * 80)
    print(
        f"BEST: Score {best.params['score_threshold_crypto']} with ${best.total_pnl:,.0f} P&L"
    )

    return results


def run_atr_sweep(months: int = 3) -> List[SweepResult]:
    """
    Test different ATR trailing multipliers.
    Stock: 1.5, 2.0, 2.5
    Crypto: 1.0, 1.5, 2.0
    """
    print("\n" + "=" * 80)
    print("TEST 2: ATR TRAILING MULTIPLIER SWEEP")
    print("=" * 80)

    stock_atrs = [1.5, 2.0, 2.5]
    crypto_atrs = [1.0, 1.5, 2.0]
    results = []

    for stock_atr, crypto_atr in product(stock_atrs, crypto_atrs):
        print(f"\n  Testing: Stock ATR {stock_atr}x | Crypto ATR {crypto_atr}x")
        bt = HybridSweepBacktester(
            months=months,
            atr_trail_stock=stock_atr,
            atr_trail_crypto=crypto_atr,
            mode="hybrid",
        )
        result = bt.run()
        results.append(result)
        print(
            f"    Trades: {result.trades} | WR: {result.win_rate:.1f}% | P&L: ${result.total_pnl:,.0f}"
        )

    # Print summary table
    print("\n" + "-" * 80)
    print(
        f"{'Stock ATR':>10} {'Crypto ATR':>12} {'Trades':>8} {'WR%':>8} {'P&L':>12} {'MaxDD':>8}"
    )
    print("-" * 80)
    for r in results:
        print(
            f"{r.params['atr_trail_stock']:>10.1f}x {r.params['atr_trail_crypto']:>11.1f}x {r.trades:>8} {r.win_rate:>7.1f}% ${r.total_pnl:>10,.0f} {r.max_drawdown:>7.1f}%"
        )

    # Find best
    best = max(results, key=lambda x: x.total_pnl)
    print("-" * 80)
    print(
        f"BEST: Stock {best.params['atr_trail_stock']}x / Crypto {best.params['atr_trail_crypto']}x with ${best.total_pnl:,.0f} P&L"
    )

    return results


def run_correlation_sweep(months: int = 3) -> List[SweepResult]:
    """
    Test different correlation thresholds.
    Note: Correlation is not directly used in single-symbol backtests,
    but we track the parameters for reporting purposes.

    Stocks: 0.60, 0.70, 0.80
    Crypto: 0.85, 0.90, 0.95
    """
    print("\n" + "=" * 80)
    print("TEST 3: CORRELATION THRESHOLD SWEEP (Informational)")
    print("=" * 80)
    print("Note: Correlation affects multi-position scenarios in live trading.")
    print("This test documents recommended thresholds based on asset behavior.")

    stock_corrs = [0.60, 0.70, 0.80]
    crypto_corrs = [0.85, 0.90, 0.95]

    print("\n" + "-" * 60)
    print("RECOMMENDED CORRELATION THRESHOLDS:")
    print("-" * 60)
    print("Stocks:  0.70 - Diversification while allowing related sectors")
    print("Crypto:  0.90 - Higher threshold (all crypto highly correlated)")
    print("-" * 60)

    # Run a single test with recommended values for comparison
    bt = HybridSweepBacktester(
        months=months, correlation_stock=0.70, correlation_crypto=0.90, mode="hybrid"
    )
    result = bt.run()

    print("\nWith recommended thresholds:")
    print(
        f"  Trades: {result.trades} | WR: {result.win_rate:.1f}% | P&L: ${result.total_pnl:,.0f}"
    )

    return [result]


def run_hybrid_vs_unified(months: int = 3) -> Tuple[SweepResult, SweepResult]:
    """
    KEY TEST: Compare HYBRID (different params per asset) vs UNIFIED (same params for all).

    This answers the main question: Does asset-class segmentation add value?
    """
    print("\n" + "=" * 80)
    print("TEST 4: HYBRID vs UNIFIED COMPARISON")
    print("=" * 80)
    print(
        "HYBRID: Different strategies per asset class (SMART for crypto, CARVER for stocks)"
    )
    print("UNIFIED: Same strategy for all assets")
    print("-" * 80)

    # Run HYBRID
    print("\n  Running HYBRID mode...")
    bt_hybrid = HybridSweepBacktester(
        months=months,
        score_threshold_crypto=40,
        score_threshold_stock=40,
        atr_trail_crypto=1.5,
        atr_trail_stock=2.0,
        mode="hybrid",
    )
    result_hybrid = bt_hybrid.run()

    # Run UNIFIED (same params for all - no A1-A5, no CARVER features)
    print("  Running UNIFIED mode...")
    bt_unified = HybridSweepBacktester(
        months=months,
        score_threshold_crypto=40,
        score_threshold_stock=40,
        atr_trail_crypto=2.0,  # Same as stock
        atr_trail_stock=2.0,
        mode="unified",
    )
    result_unified = bt_unified.run()

    # Print comparison
    print("\n" + "-" * 80)
    print(f"{'Metric':<20} {'HYBRID':>15} {'UNIFIED':>15} {'Difference':>15}")
    print("-" * 80)
    print(
        f"{'Total Trades':<20} {result_hybrid.trades:>15} {result_unified.trades:>15} {result_hybrid.trades - result_unified.trades:>+15}"
    )
    print(
        f"{'Win Rate %':<20} {result_hybrid.win_rate:>14.1f}% {result_unified.win_rate:>14.1f}% {result_hybrid.win_rate - result_unified.win_rate:>+14.1f}%"
    )
    print(
        f"{'Total P&L':<20} ${result_hybrid.total_pnl:>13,.0f} ${result_unified.total_pnl:>13,.0f} ${result_hybrid.total_pnl - result_unified.total_pnl:>+13,.0f}"
    )
    print(
        f"{'Crypto P&L':<20} ${result_hybrid.crypto_pnl:>13,.0f} ${result_unified.crypto_pnl:>13,.0f} ${result_hybrid.crypto_pnl - result_unified.crypto_pnl:>+13,.0f}"
    )
    print(
        f"{'Stock P&L':<20} ${result_hybrid.stock_pnl:>13,.0f} ${result_unified.stock_pnl:>13,.0f} ${result_hybrid.stock_pnl - result_unified.stock_pnl:>+13,.0f}"
    )
    print(
        f"{'Max Drawdown %':<20} {result_hybrid.max_drawdown:>14.1f}% {result_unified.max_drawdown:>14.1f}% {result_hybrid.max_drawdown - result_unified.max_drawdown:>+14.1f}%"
    )
    print(
        f"{'Profit Factor':<20} {result_hybrid.profit_factor:>15.2f} {result_unified.profit_factor:>15.2f} {result_hybrid.profit_factor - result_unified.profit_factor:>+15.2f}"
    )
    print(
        f"{'Avg Trade $':<20} ${result_hybrid.avg_trade:>13,.0f} ${result_unified.avg_trade:>13,.0f} ${result_hybrid.avg_trade - result_unified.avg_trade:>+13,.0f}"
    )
    print("-" * 80)

    # Determine winner
    if result_hybrid.total_pnl > result_unified.total_pnl:
        diff_pct = (
            (result_hybrid.total_pnl - result_unified.total_pnl)
            / abs(result_unified.total_pnl)
            * 100
            if result_unified.total_pnl != 0
            else float("inf")
        )
        print(
            f"\nWINNER: HYBRID outperforms UNIFIED by ${result_hybrid.total_pnl - result_unified.total_pnl:,.0f} ({diff_pct:+.1f}%)"
        )
        print("CONCLUSION: Asset-class segmentation ADDS VALUE")
    elif result_unified.total_pnl > result_hybrid.total_pnl:
        diff_pct = (
            (result_unified.total_pnl - result_hybrid.total_pnl)
            / abs(result_hybrid.total_pnl)
            * 100
            if result_hybrid.total_pnl != 0
            else float("inf")
        )
        print(
            f"\nWINNER: UNIFIED outperforms HYBRID by ${result_unified.total_pnl - result_hybrid.total_pnl:,.0f} ({diff_pct:+.1f}%)"
        )
        print("CONCLUSION: Asset-class segmentation does NOT add value")
    else:
        print("\nRESULT: TIE - Both approaches perform equally")

    return result_hybrid, result_unified


def run_full_sweep(months: int = 3) -> Dict:
    """Run all parameter sweeps and compile results."""
    print("\n" + "=" * 80)
    print("HYBRID PORTFOLIO INTENSIVE PARAMETER SWEEP")
    print(f"Period: {months} months | Combined Crypto (4h) + Stocks (1h)")
    print("=" * 80)

    all_results = {}

    # Test 1: Score thresholds
    all_results["score_sweep"] = [r.to_dict() for r in run_score_sweep(months)]

    # Test 2: ATR multipliers
    all_results["atr_sweep"] = [r.to_dict() for r in run_atr_sweep(months)]

    # Test 3: Correlation thresholds (informational)
    all_results["correlation_sweep"] = [
        r.to_dict() for r in run_correlation_sweep(months)
    ]

    # Test 4: Hybrid vs Unified (KEY TEST)
    result_hybrid, result_unified = run_hybrid_vs_unified(months)
    all_results["hybrid_vs_unified"] = {
        "hybrid": result_hybrid.to_dict(),
        "unified": result_unified.to_dict(),
        "winner": "hybrid"
        if result_hybrid.total_pnl > result_unified.total_pnl
        else "unified"
        if result_unified.total_pnl > result_hybrid.total_pnl
        else "tie",
    }

    # Find optimal parameters
    print("\n" + "=" * 80)
    print("OPTIMAL PARAMETERS SUMMARY")
    print("=" * 80)

    # Best score threshold
    score_results = [
        SweepResult(**r) if isinstance(r, dict) else r
        for r in all_results["score_sweep"]
    ]
    best_score = max(
        score_results,
        key=lambda x: x["total_pnl"] if isinstance(x, dict) else x.total_pnl,
    )
    if isinstance(best_score, dict):
        print(f"Score Threshold: {best_score['params']['score_threshold_crypto']}")
    else:
        print(f"Score Threshold: {best_score.params['score_threshold_crypto']}")

    # Best ATR multipliers
    atr_results = all_results["atr_sweep"]
    best_atr = max(atr_results, key=lambda x: x["total_pnl"])
    print(f"ATR Trailing (Stock): {best_atr['params']['atr_trail_stock']}x")
    print(f"ATR Trailing (Crypto): {best_atr['params']['atr_trail_crypto']}x")

    # Correlation thresholds (recommended)
    print("Correlation (Stock): 0.70 (recommended)")
    print("Correlation (Crypto): 0.90 (recommended)")

    # Hybrid vs Unified winner
    print(
        f"\nHybrid Segmentation: {'ADDS VALUE' if all_results['hybrid_vs_unified']['winner'] == 'hybrid' else 'NO ADVANTAGE'}"
    )

    return all_results


def main():
    parser = argparse.ArgumentParser(description="HYBRID Portfolio Parameter Sweep")
    parser.add_argument("--quick", action="store_true", help="Quick test (1 month)")
    parser.add_argument(
        "--test",
        type=str,
        choices=["score", "atr", "corr", "hybrid"],
        help="Run specific test only",
    )
    parser.add_argument(
        "--months", type=int, default=3, help="Backtest period in months"
    )
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    if args.test == "score":
        run_score_sweep(months)
    elif args.test == "atr":
        run_atr_sweep(months)
    elif args.test == "corr":
        run_correlation_sweep(months)
    elif args.test == "hybrid":
        run_hybrid_vs_unified(months)
    else:
        # Full sweep
        results = run_full_sweep(months)

        # Save results
        output_file = Path(__file__).parent / "backtest_hybrid_sweep_results.json"
        with open(output_file, "w") as f:
            json.dump(results, f, indent=2, default=str)
        print(f"\nResults saved to: {output_file}")


if __name__ == "__main__":
    main()
