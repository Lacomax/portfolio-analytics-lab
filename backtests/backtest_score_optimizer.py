#!/usr/bin/env python3
"""
Score Threshold Optimizer
=========================
Tests different score thresholds and component weights to find optimal parameters.

Analysis Goals:
1. Find optimal score thresholds for entry (30, 35, 40, 45, 50, 55, 60)
2. Test asymmetric thresholds (different for long vs short)
3. Analyze score vs outcome relationship
4. Identify "exhaustion" zones (very high scores that underperform)
5. Test component weight adjustments

Usage:
    python backtests/backtest_score_optimizer.py --threshold   # Threshold sweep
    python backtests/backtest_score_optimizer.py --asymmetric  # Asymmetric test
    python backtests/backtest_score_optimizer.py --weights     # Weight optimization
    python backtests/backtest_score_optimizer.py --score-bins  # Score vs outcome analysis
    python backtests/backtest_score_optimizer.py --all         # All tests
"""

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import yfinance as yf

from src.config import get_config
from src.signals.unified_scorer import UnifiedSignalScorer

# Load config
_cfg = get_config()

# =============================================================================
# CONFIGURATION (loaded from config.yaml)
# =============================================================================

INITIAL_CAPITAL = _cfg._raw.get("defaults", {}).get("initial_capital", 10000)
MAX_POSITIONS = _cfg._raw.get("positions", {}).get("max_total", 5)
MAX_POSITION_PCT = _cfg._raw.get("positions", {}).get("max_position_pct", 0.20)
COMMISSION_RATE = (
    _cfg._raw.get("commissions", {}).get("crypto", {}).get("rate_pct", 0.0014)
)
MONTHS = 3  # Backtest duration (not in config - sweep-specific)

# Symbols for testing
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "DOT-USD",
    "AVAX-USD",
    "ATOM-USD",
    "NEAR-USD",
    "LINK-USD",
    "ADA-USD",
    "XRP-USD",
]

STOCK_SYMBOLS = [
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "META",
    "NVDA",
    "AMD",
    "JPM",
    "GS",
    "BAC",
    "XOM",
    "CVX",
    "PFE",
    "JNJ",
    "UNH",
]

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    shares: float
    stop_loss: float
    target: float
    entry_time: datetime
    atr: float
    signal_score: float
    signal_quality: str
    components: Dict[str, float] = field(default_factory=dict)


@dataclass
class Trade:
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    entry_time: datetime
    exit_time: datetime
    pnl: float
    pnl_pct: float
    exit_reason: str
    signal_score: float
    signal_quality: str
    components: Dict[str, float] = field(default_factory=dict)


@dataclass
class BacktestResult:
    config_name: str
    threshold: int
    pnl: float
    trades: int
    wins: int
    losses: int
    win_rate: float
    profit_factor: float
    max_drawdown: float
    avg_score: float
    score_bins: Dict[str, Dict] = field(default_factory=dict)


# =============================================================================
# SIMPLE BACKTESTER
# =============================================================================


class ScoreOptimizer:
    def __init__(
        self,
        symbols: List[str],
        interval: str = "4h",
        months: int = MONTHS,
        min_score: int = 40,
        min_quality: str = "GOOD",
        custom_weights: Optional[Dict[str, float]] = None,
    ):
        self.symbols = symbols
        self.interval = interval
        self.months = months
        self.min_score = min_score
        self.min_quality = min_quality
        self.custom_weights = custom_weights

        # Initialize scorer with custom weights if provided
        if custom_weights:
            self.scorer = UnifiedSignalScorer(
                weights_trending=custom_weights, weights_ranging=custom_weights
            )
        else:
            self.scorer = UnifiedSignalScorer()

        self.end_date = datetime.now()
        self.start_date = self.end_date - timedelta(days=months * 30)
        self.data: Dict[str, pd.DataFrame] = {}

        # Track all trades with their scores
        self.all_trades: List[Trade] = []

    def load_data(self) -> bool:
        """Load historical data."""
        print(f"  Loading {len(self.symbols)} symbols ({self.interval})...")

        for symbol in self.symbols:
            try:
                df = yf.download(
                    symbol,
                    start=self.start_date,
                    end=self.end_date,
                    interval=self.interval,
                    progress=False,
                )
                if len(df) > 50:
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
                    self.data[symbol] = df
            except Exception:
                pass

        print(f"  Loaded {len(self.data)} symbols")
        return len(self.data) > 0

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        if len(df) < period:
            return 0.0
        high = df["High"].values
        low = df["Low"].values
        close = df["Close"].values
        tr = np.maximum(
            high[1:] - low[1:],
            np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])),
        )
        return float(np.mean(tr[-period:]))

    def _generate_signal(self, symbol: str, df: pd.DataFrame) -> Optional[Dict]:
        if len(df) < 50:
            return None
        try:
            signal = self.scorer.generate_signal(df, symbol)
            if signal is None or signal.direction == "NEUTRAL":
                return None

            return {
                "symbol": symbol,
                "score": float(signal.score),
                "direction": "long" if "LONG" in signal.direction else "short",
                "quality": str(signal.entry_quality),
                "price": float(signal.price),
                "atr": self._calculate_atr(df),
                "stop_loss": float(signal.stop_loss),
                "target": float(signal.target),
                "components": signal.components,
            }
        except Exception:
            return None

    def _quality_acceptable(self, quality: str) -> bool:
        quality_order = {"EXCELLENT": 4, "GOOD": 3, "FAIR": 2, "POOR": 1}
        return quality_order.get(quality, 0) >= quality_order.get(self.min_quality, 0)

    def run(self) -> BacktestResult:
        """Run backtest with current settings."""
        if not self.load_data():
            return BacktestResult(
                config_name=f"score_{self.min_score}",
                threshold=self.min_score,
                pnl=0,
                trades=0,
                wins=0,
                losses=0,
                win_rate=0,
                profit_factor=0,
                max_drawdown=0,
                avg_score=0,
            )

        # Get all timestamps
        all_timestamps = set()
        for df in self.data.values():
            all_timestamps.update(df.index.tolist())
        timestamps = sorted(all_timestamps)

        print(f"  Running {len(timestamps)} bars with threshold={self.min_score}...")

        # Simple portfolio tracking
        cash = INITIAL_CAPITAL
        positions: Dict[str, Position] = {}
        trades: List[Trade] = []
        equity_curve = [INITIAL_CAPITAL]
        score_list = []

        for timestamp in timestamps:
            current_prices = {}
            for symbol, df in self.data.items():
                if timestamp in df.index:
                    current_prices[symbol] = float(df.loc[timestamp, "Close"])

            # Update and exit positions
            for symbol in list(positions.keys()):
                if symbol not in current_prices:
                    continue

                pos = positions[symbol]
                price = current_prices[symbol]
                exit_reason = None
                exit_price = None

                # Check stop/target
                if pos.direction == "long":
                    if price <= pos.stop_loss:
                        exit_reason, exit_price = "STOP_LOSS", pos.stop_loss
                    elif price >= pos.target:
                        exit_reason, exit_price = "TARGET", pos.target
                else:
                    if price >= pos.stop_loss:
                        exit_reason, exit_price = "STOP_LOSS", pos.stop_loss
                    elif price <= pos.target:
                        exit_reason, exit_price = "TARGET", pos.target

                if exit_reason:
                    # Calculate P&L
                    if pos.direction == "long":
                        gross_pnl = (exit_price - pos.entry_price) * pos.shares
                        pnl_pct = (exit_price - pos.entry_price) / pos.entry_price * 100
                    else:
                        gross_pnl = (pos.entry_price - exit_price) * pos.shares
                        pnl_pct = (pos.entry_price - exit_price) / pos.entry_price * 100

                    commission = exit_price * pos.shares * COMMISSION_RATE
                    net_pnl = gross_pnl - commission

                    trade = Trade(
                        symbol=symbol,
                        direction=pos.direction,
                        entry_price=pos.entry_price,
                        exit_price=exit_price,
                        shares=pos.shares,
                        entry_time=pos.entry_time,
                        exit_time=timestamp,
                        pnl=net_pnl,
                        pnl_pct=pnl_pct,
                        exit_reason=exit_reason,
                        signal_score=pos.signal_score,
                        signal_quality=pos.signal_quality,
                        components=pos.components,
                    )
                    trades.append(trade)

                    cash += pos.shares * exit_price - commission
                    del positions[symbol]

            # Look for new entries
            for symbol, df in self.data.items():
                if symbol in positions:
                    continue
                if len(positions) >= MAX_POSITIONS:
                    break
                if timestamp not in df.index:
                    continue

                idx = df.index.get_loc(timestamp)
                if idx < 50:
                    continue

                signal = self._generate_signal(symbol, df.iloc[: idx + 1])
                if signal is None:
                    continue

                # Check thresholds
                if abs(signal["score"]) < self.min_score:
                    continue
                if not self._quality_acceptable(signal["quality"]):
                    continue

                # Position sizing
                equity = cash + sum(
                    p.shares * current_prices.get(p.symbol, p.entry_price)
                    for p in positions.values()
                )
                position_value = min(equity * MAX_POSITION_PCT, cash)
                commission = position_value * COMMISSION_RATE
                available = position_value - commission

                if available <= 0:
                    continue

                shares = available / signal["price"]

                position = Position(
                    symbol=symbol,
                    direction=signal["direction"],
                    entry_price=signal["price"],
                    shares=shares,
                    stop_loss=signal["stop_loss"],
                    target=signal["target"],
                    entry_time=timestamp,
                    atr=signal["atr"],
                    signal_score=signal["score"],
                    signal_quality=signal["quality"],
                    components=signal["components"],
                )

                cash -= shares * signal["price"] + commission
                positions[symbol] = position
                score_list.append(signal["score"])

            # Record equity
            equity = cash + sum(
                p.shares * current_prices.get(p.symbol, p.entry_price)
                for p in positions.values()
            )
            equity_curve.append(equity)

        # Close remaining positions
        for symbol in list(positions.keys()):
            if symbol in current_prices:
                pos = positions[symbol]
                price = current_prices[symbol]

                if pos.direction == "long":
                    gross_pnl = (price - pos.entry_price) * pos.shares
                    pnl_pct = (price - pos.entry_price) / pos.entry_price * 100
                else:
                    gross_pnl = (pos.entry_price - price) * pos.shares
                    pnl_pct = (pos.entry_price - price) / pos.entry_price * 100

                commission = price * pos.shares * COMMISSION_RATE
                net_pnl = gross_pnl - commission

                trade = Trade(
                    symbol=symbol,
                    direction=pos.direction,
                    entry_price=pos.entry_price,
                    exit_price=price,
                    shares=pos.shares,
                    entry_time=pos.entry_time,
                    exit_time=timestamps[-1],
                    pnl=net_pnl,
                    pnl_pct=pnl_pct,
                    exit_reason="END",
                    signal_score=pos.signal_score,
                    signal_quality=pos.signal_quality,
                    components=pos.components,
                )
                trades.append(trade)

        self.all_trades = trades

        # Calculate results
        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]

        total_pnl = sum(t.pnl for t in trades)
        win_rate = len(wins) / len(trades) * 100 if trades else 0

        gross_profit = sum(t.pnl for t in wins) if wins else 0
        gross_loss = abs(sum(t.pnl for t in losses)) if losses else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        # Max drawdown
        peak = INITIAL_CAPITAL
        max_dd = 0
        for eq in equity_curve:
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak * 100
            if dd > max_dd:
                max_dd = dd

        avg_score = np.mean(score_list) if score_list else 0

        # Score bin analysis
        score_bins = self._analyze_score_bins(trades)

        return BacktestResult(
            config_name=f"score_{self.min_score}",
            threshold=self.min_score,
            pnl=total_pnl,
            trades=len(trades),
            wins=len(wins),
            losses=len(losses),
            win_rate=win_rate,
            profit_factor=profit_factor,
            max_drawdown=max_dd,
            avg_score=avg_score,
            score_bins=score_bins,
        )

    def _analyze_score_bins(self, trades: List[Trade]) -> Dict[str, Dict]:
        """Analyze trade outcomes by score ranges."""
        bins = {
            "30-39": {"trades": [], "wins": 0, "losses": 0, "pnl": 0},
            "40-49": {"trades": [], "wins": 0, "losses": 0, "pnl": 0},
            "50-59": {"trades": [], "wins": 0, "losses": 0, "pnl": 0},
            "60-69": {"trades": [], "wins": 0, "losses": 0, "pnl": 0},
            "70-79": {"trades": [], "wins": 0, "losses": 0, "pnl": 0},
            "80-89": {"trades": [], "wins": 0, "losses": 0, "pnl": 0},
            "90-100": {"trades": [], "wins": 0, "losses": 0, "pnl": 0},
        }

        for trade in trades:
            score = abs(trade.signal_score)

            if 30 <= score < 40:
                bin_key = "30-39"
            elif 40 <= score < 50:
                bin_key = "40-49"
            elif 50 <= score < 60:
                bin_key = "50-59"
            elif 60 <= score < 70:
                bin_key = "60-69"
            elif 70 <= score < 80:
                bin_key = "70-79"
            elif 80 <= score < 90:
                bin_key = "80-89"
            elif score >= 90:
                bin_key = "90-100"
            else:
                continue

            bins[bin_key]["trades"].append(trade)
            bins[bin_key]["pnl"] += trade.pnl
            if trade.pnl > 0:
                bins[bin_key]["wins"] += 1
            else:
                bins[bin_key]["losses"] += 1

        # Calculate stats for each bin
        result = {}
        for bin_key, data in bins.items():
            n_trades = len(data["trades"])
            if n_trades > 0:
                result[bin_key] = {
                    "trades": n_trades,
                    "wins": data["wins"],
                    "losses": data["losses"],
                    "win_rate": data["wins"] / n_trades * 100,
                    "pnl": data["pnl"],
                    "avg_pnl": data["pnl"] / n_trades,
                }

        return result


# =============================================================================
# TEST FUNCTIONS
# =============================================================================


def test_threshold_sweep(symbols: List[str], interval: str = "4h"):
    """Test different score thresholds."""
    print("\n" + "=" * 80)
    print("SCORE THRESHOLD SWEEP TEST")
    print("=" * 80)

    thresholds = [30, 35, 40, 45, 50, 55, 60]
    results = []

    for threshold in thresholds:
        print(f"\nTesting threshold = {threshold}")
        optimizer = ScoreOptimizer(symbols, interval=interval, min_score=threshold)
        result = optimizer.run()
        results.append(result)

        print(
            f"  P&L: ${result.pnl:+.0f} | Trades: {result.trades} | WR: {result.win_rate:.1f}% | PF: {result.profit_factor:.2f}"
        )

    # Print comparison table
    print("\n" + "=" * 80)
    print("THRESHOLD COMPARISON")
    print("=" * 80)
    print(
        f"{'Threshold':>10} | {'P&L':>10} | {'Trades':>7} | {'WR%':>6} | {'PF':>6} | {'MaxDD':>7} | {'AvgScore':>8}"
    )
    print("-" * 80)

    best_pnl = max(r.pnl for r in results)
    for r in results:
        marker = " <-- BEST" if r.pnl == best_pnl else ""
        print(
            f"{r.threshold:>10} | ${r.pnl:>+8.0f} | {r.trades:>7} | {r.win_rate:>5.1f}% | {r.profit_factor:>5.2f} | {r.max_drawdown:>6.1f}% | {r.avg_score:>7.1f}{marker}"
        )

    return results


def test_score_bins(symbols: List[str], interval: str = "4h"):
    """Analyze score vs outcome by score ranges."""
    print("\n" + "=" * 80)
    print("SCORE BIN ANALYSIS (Score vs Outcome)")
    print("=" * 80)

    # Run with low threshold to capture all scores
    optimizer = ScoreOptimizer(symbols, interval=interval, min_score=30)
    result = optimizer.run()

    print(f"\nTotal trades: {result.trades}")
    print(f"Overall P&L: ${result.pnl:+.0f}")
    print(f"Overall WR: {result.win_rate:.1f}%")

    print("\n" + "-" * 80)
    print("OUTCOME BY SCORE RANGE")
    print("-" * 80)
    print(
        f"{'Score Range':<12} | {'Trades':>7} | {'Wins':>5} | {'Losses':>6} | {'WR%':>6} | {'P&L':>10} | {'Avg P&L':>9}"
    )
    print("-" * 80)

    for bin_key in ["30-39", "40-49", "50-59", "60-69", "70-79", "80-89", "90-100"]:
        if bin_key in result.score_bins:
            b = result.score_bins[bin_key]
            print(
                f"{bin_key:<12} | {b['trades']:>7} | {b['wins']:>5} | {b['losses']:>6} | {b['win_rate']:>5.1f}% | ${b['pnl']:>+8.0f} | ${b['avg_pnl']:>+7.1f}"
            )

    # Identify sweet spot
    print("\n" + "-" * 80)
    print("ANALYSIS:")

    sweet_spot = None
    best_wr = 0
    exhaustion_detected = False

    for bin_key in ["40-49", "50-59", "60-69", "70-79", "80-89", "90-100"]:
        if bin_key in result.score_bins:
            b = result.score_bins[bin_key]
            if b["trades"] >= 5:  # Minimum sample
                if b["win_rate"] > best_wr:
                    best_wr = b["win_rate"]
                    sweet_spot = bin_key

                # Check for exhaustion (very high scores underperforming)
                if bin_key in ["80-89", "90-100"]:
                    lower_bins = ["50-59", "60-69"]
                    lower_wr = np.mean(
                        [
                            result.score_bins[k]["win_rate"]
                            for k in lower_bins
                            if k in result.score_bins
                        ]
                    )
                    if b["win_rate"] < lower_wr - 5:  # 5% worse
                        exhaustion_detected = True
                        print(
                            f"  [!] EXHAUSTION DETECTED: {bin_key} underperforms ({b['win_rate']:.1f}% vs {lower_wr:.1f}%)"
                        )

    if sweet_spot:
        print(
            f"  [*] SWEET SPOT: Score range {sweet_spot} has best WR ({best_wr:.1f}%)"
        )

    if not exhaustion_detected:
        print("  [*] No significant exhaustion pattern detected at high scores")

    return result


def test_component_weights(symbols: List[str], interval: str = "4h"):
    """Test different component weight configurations."""
    print("\n" + "=" * 80)
    print("COMPONENT WEIGHT OPTIMIZATION")
    print("=" * 80)

    # Weight configurations to test
    configs = {
        "default": {
            "trend": 0.35,
            "momentum": 0.30,
            "volatility": 0.15,
            "volume": 0.15,
            "reversion": 0.05,
        },
        "trend_heavy": {
            "trend": 0.45,
            "momentum": 0.25,
            "volatility": 0.10,
            "volume": 0.15,
            "reversion": 0.05,
        },
        "momentum_heavy": {
            "trend": 0.25,
            "momentum": 0.45,
            "volatility": 0.10,
            "volume": 0.15,
            "reversion": 0.05,
        },
        "balanced": {
            "trend": 0.25,
            "momentum": 0.25,
            "volatility": 0.20,
            "volume": 0.20,
            "reversion": 0.10,
        },
        "volume_focus": {
            "trend": 0.30,
            "momentum": 0.25,
            "volatility": 0.10,
            "volume": 0.30,
            "reversion": 0.05,
        },
    }

    results = []

    for name, weights in configs.items():
        print(f"\nTesting: {name}")
        optimizer = ScoreOptimizer(
            symbols, interval=interval, min_score=40, custom_weights=weights
        )
        result = optimizer.run()
        result.config_name = name
        results.append(result)

        print(f"  P&L: ${result.pnl:+.0f} | WR: {result.win_rate:.1f}%")

    # Print comparison
    print("\n" + "=" * 80)
    print("WEIGHT CONFIGURATION COMPARISON")
    print("=" * 80)
    print(
        f"{'Config':<15} | {'P&L':>10} | {'Trades':>7} | {'WR%':>6} | {'PF':>6} | {'MaxDD':>7}"
    )
    print("-" * 80)

    best_pnl = max(r.pnl for r in results)
    for r in results:
        marker = " <-- BEST" if r.pnl == best_pnl else ""
        print(
            f"{r.config_name:<15} | ${r.pnl:>+8.0f} | {r.trades:>7} | {r.win_rate:>5.1f}% | {r.profit_factor:>5.2f} | {r.max_drawdown:>6.1f}%{marker}"
        )

    return results


def test_asymmetric_thresholds(symbols: List[str], interval: str = "4h"):
    """Test different thresholds for long vs short."""
    print("\n" + "=" * 80)
    print("ASYMMETRIC THRESHOLD TEST (Long vs Short)")
    print("=" * 80)

    # This would require modifying the backtest to use different thresholds
    # For now, we'll analyze existing data for long vs short performance

    optimizer = ScoreOptimizer(symbols, interval=interval, min_score=30)
    result = optimizer.run()

    # Analyze by direction
    long_trades = [t for t in optimizer.all_trades if t.direction == "long"]
    short_trades = [t for t in optimizer.all_trades if t.direction == "short"]

    print(f"\nTotal trades: {len(optimizer.all_trades)}")
    print(f"  Longs: {len(long_trades)}")
    print(f"  Shorts: {len(short_trades)}")

    # Analyze by score bins for each direction
    print("\n" + "-" * 80)
    print("LONG TRADES BY SCORE")
    print("-" * 80)

    long_bins = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0})
    for t in long_trades:
        score = abs(t.signal_score)
        bin_key = f"{int(score // 10) * 10}-{int(score // 10) * 10 + 9}"
        long_bins[bin_key]["trades"] += 1
        long_bins[bin_key]["pnl"] += t.pnl
        if t.pnl > 0:
            long_bins[bin_key]["wins"] += 1

    for bin_key in sorted(long_bins.keys()):
        data = long_bins[bin_key]
        if data["trades"] > 0:
            wr = data["wins"] / data["trades"] * 100
            print(
                f"  {bin_key}: {data['trades']} trades, WR {wr:.0f}%, P&L ${data['pnl']:+.0f}"
            )

    print("\n" + "-" * 80)
    print("SHORT TRADES BY SCORE")
    print("-" * 80)

    short_bins = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0})
    for t in short_trades:
        score = abs(t.signal_score)
        bin_key = f"{int(score // 10) * 10}-{int(score // 10) * 10 + 9}"
        short_bins[bin_key]["trades"] += 1
        short_bins[bin_key]["pnl"] += t.pnl
        if t.pnl > 0:
            short_bins[bin_key]["wins"] += 1

    for bin_key in sorted(short_bins.keys()):
        data = short_bins[bin_key]
        if data["trades"] > 0:
            wr = data["wins"] / data["trades"] * 100
            print(
                f"  {bin_key}: {data['trades']} trades, WR {wr:.0f}%, P&L ${data['pnl']:+.0f}"
            )

    # Recommendations
    print("\n" + "-" * 80)
    print("RECOMMENDATIONS:")

    # Find optimal threshold for each direction
    long_wr_by_thresh = {}
    for bin_key, data in long_bins.items():
        if data["trades"] >= 3:
            thresh = int(bin_key.split("-")[0])
            long_wr_by_thresh[thresh] = data["wins"] / data["trades"] * 100

    short_wr_by_thresh = {}
    for bin_key, data in short_bins.items():
        if data["trades"] >= 3:
            thresh = int(bin_key.split("-")[0])
            short_wr_by_thresh[thresh] = data["wins"] / data["trades"] * 100

    if long_wr_by_thresh:
        best_long_thresh = max(long_wr_by_thresh, key=long_wr_by_thresh.get)
        print(
            f"  Optimal LONG threshold: >= {best_long_thresh} (WR {long_wr_by_thresh[best_long_thresh]:.0f}%)"
        )

    if short_wr_by_thresh:
        best_short_thresh = max(short_wr_by_thresh, key=short_wr_by_thresh.get)
        print(
            f"  Optimal SHORT threshold: >= {best_short_thresh} (WR {short_wr_by_thresh[best_short_thresh]:.0f}%)"
        )

    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(description="Score Threshold Optimizer")
    parser.add_argument("--threshold", action="store_true", help="Threshold sweep test")
    parser.add_argument(
        "--asymmetric", action="store_true", help="Asymmetric threshold test"
    )
    parser.add_argument(
        "--weights", action="store_true", help="Weight optimization test"
    )
    parser.add_argument(
        "--score-bins", action="store_true", help="Score vs outcome analysis"
    )
    parser.add_argument("--all", action="store_true", help="Run all tests")
    parser.add_argument("--crypto", action="store_true", help="Use crypto symbols")
    parser.add_argument("--stocks", action="store_true", help="Use stock symbols")
    args = parser.parse_args()

    # Select symbols
    if args.crypto:
        symbols = CRYPTO_SYMBOLS
        interval = "4h"
    elif args.stocks:
        symbols = STOCK_SYMBOLS
        interval = "1h"
    else:
        symbols = CRYPTO_SYMBOLS  # Default to crypto
        interval = "4h"

    print(f"\n{'='*80}")
    print("SCORE OPTIMIZATION ANALYSIS")
    print(f"{'='*80}")
    print(
        f"Symbols: {len(symbols)} ({'crypto' if args.crypto or not args.stocks else 'stocks'})"
    )
    print(f"Interval: {interval}")
    print(f"Period: {MONTHS} months")

    if args.threshold or args.all:
        test_threshold_sweep(symbols, interval)

    if args.score_bins or args.all:
        test_score_bins(symbols, interval)

    if args.asymmetric or args.all:
        test_asymmetric_thresholds(symbols, interval)

    if args.weights or args.all:
        test_component_weights(symbols, interval)

    # Summary recommendations
    if args.all:
        print("\n" + "=" * 80)
        print("SUMMARY RECOMMENDATIONS")
        print("=" * 80)
        print("""
Based on the analysis, here are the recommended optimizations:

1. SCORE THRESHOLDS:
   - Review threshold sweep results for optimal entry score
   - Higher thresholds = fewer trades but potentially higher quality
   - Sweet spot typically between 40-60 depending on market conditions

2. SCORE BINS:
   - Check for exhaustion pattern at high scores (>80)
   - If high scores underperform, consider capping or reducing weight

3. ASYMMETRIC THRESHOLDS:
   - Long/short may have different optimal thresholds
   - Consider implementing direction-specific filters

4. COMPONENT WEIGHTS:
   - Default weights may not be optimal for your market/timeframe
   - Consider adjusting based on which components predict best
""")


if __name__ == "__main__":
    main()
