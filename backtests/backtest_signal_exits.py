#!/usr/bin/env python3
"""
Signal-Based Exit Strategy Backtest
====================================
Tests different signal-based exit conditions to optimize trailing stop exits.

Exit Conditions Tested:
A) Exit when signal turns neutral (score crosses 0)
B) Exit when signal opposes by 20+ points
C) Exit when signal completely reverses (opposite direction with strong score)
D) Never exit on signal - only price-based stops (baseline)
E) Partial exit on signal weakness, full on reversal

Metrics Measured:
- Win rate change
- Average win/loss size
- Total P&L impact
- Number of whipsaws (premature exits)

Usage:
    python backtests/backtest_signal_exits.py
    python backtests/backtest_signal_exits.py --strategy A
    python backtests/backtest_signal_exits.py --all
"""

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# CONSTANTS
# =============================================================================
INITIAL_CAPITAL = 10000.0
MAX_POSITIONS = 5
MAX_POSITION_PCT = 0.20
COMMISSION_CRYPTO = 0.0014  # 0.14%
BREAKEVEN_PCT = 0.75  # Move to breakeven at 0.75%
ATR_TRAIL_CRYPTO = 1.5  # 1.5x ATR for crypto
ATR_TRAIL_STOCK = 2.0  # 2.0x ATR for stocks

# Test symbols
CRYPTO_SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD", "LINK-USD", "ATOM-USD"]

# Signal thresholds
MIN_ENTRY_SCORE = 40
NEUTRAL_THRESHOLD = 15  # Score < 15 = neutral
WEAK_SIGNAL_THRESHOLD = 25  # Score < 25 = weak


@dataclass
class ExitStrategy:
    """Configuration for different exit strategies."""

    name: str
    description: str
    # Signal-based exit conditions
    exit_on_neutral: bool = False  # Exit if score crosses zero to opposite
    neutral_threshold: int = 0  # Score threshold for "neutral"
    exit_on_weak: bool = False  # Exit if signal weakens below threshold
    weak_threshold: int = 20  # Threshold for "weak" signal
    exit_on_reversal: bool = False  # Exit only on strong reversal
    reversal_threshold: int = 25  # Minimum opposing score for reversal
    partial_exit_on_weak: bool = False  # Take 50% on weakness
    partial_threshold: float = 25  # Score threshold for partial


# Define test strategies
STRATEGIES = {
    "A": ExitStrategy(
        name="A_Neutral_Exit",
        description="Exit when signal turns neutral (crosses 0)",
        exit_on_neutral=True,
        neutral_threshold=0,
    ),
    "B": ExitStrategy(
        name="B_Weak_Exit_20",
        description="Exit when opposing score > 20",
        exit_on_weak=True,
        weak_threshold=20,
    ),
    "C": ExitStrategy(
        name="C_Reversal_Only",
        description="Exit only on strong reversal (opposing > 25)",
        exit_on_reversal=True,
        reversal_threshold=25,
    ),
    "D": ExitStrategy(
        name="D_Price_Only",
        description="Never exit on signal - price stops only (baseline)",
        # All signal-based exits disabled
    ),
    "E": ExitStrategy(
        name="E_Partial_Then_Full",
        description="Partial (50%) on weak signal, full on reversal",
        partial_exit_on_weak=True,
        partial_threshold=20,
        exit_on_reversal=True,
        reversal_threshold=30,
    ),
    "F": ExitStrategy(
        name="F_Conservative_Hold",
        description="Hold unless strong opposing (> 35)",
        exit_on_reversal=True,
        reversal_threshold=35,
    ),
}


@dataclass
class Position:
    """Position tracking."""

    symbol: str
    direction: str
    entry_price: float
    shares: float
    stop_loss: float
    target: float
    entry_time: datetime
    entry_commission: float
    atr: float
    entry_bar: int
    entry_score: float
    highest_price: float = 0.0
    lowest_price: float = float("inf")
    trailing_stop: Optional[float] = None
    at_breakeven: bool = False
    partial_exit_done: bool = False


@dataclass
class Trade:
    """Completed trade record."""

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
    entry_score: float
    exit_score: Optional[float] = None
    was_whipsaw: bool = False  # Premature exit flag


@dataclass
class BacktestResult:
    """Results for a single strategy."""

    strategy: str
    trades: List[Trade] = field(default_factory=list)

    @property
    def total_trades(self) -> int:
        return len(self.trades)

    @property
    def wins(self) -> int:
        return len([t for t in self.trades if t.pnl > 0])

    @property
    def losses(self) -> int:
        return len([t for t in self.trades if t.pnl <= 0])

    @property
    def win_rate(self) -> float:
        return (self.wins / self.total_trades * 100) if self.total_trades > 0 else 0

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def avg_win(self) -> float:
        wins = [t.pnl for t in self.trades if t.pnl > 0]
        return np.mean(wins) if wins else 0

    @property
    def avg_loss(self) -> float:
        losses = [t.pnl for t in self.trades if t.pnl <= 0]
        return np.mean(losses) if losses else 0

    @property
    def profit_factor(self) -> float:
        gross_profit = sum(t.pnl for t in self.trades if t.pnl > 0)
        gross_loss = abs(sum(t.pnl for t in self.trades if t.pnl <= 0))
        return gross_profit / gross_loss if gross_loss > 0 else float("inf")

    @property
    def whipsaw_count(self) -> int:
        return len([t for t in self.trades if t.was_whipsaw])

    @property
    def whipsaw_pct(self) -> float:
        return (
            (self.whipsaw_count / self.total_trades * 100)
            if self.total_trades > 0
            else 0
        )


class SignalExitBacktester:
    """Backtest engine for signal-based exit strategies."""

    def __init__(self, strategy: ExitStrategy, months: int = 3):
        self.strategy = strategy
        self.months = months
        self.scorer = UnifiedSignalScorer()

        # Portfolio state
        self.cash = INITIAL_CAPITAL
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []

        # Data
        self.data: Dict[str, pd.DataFrame] = {}

    def load_data(self) -> bool:
        """Load historical data."""
        print(f"  Loading {len(CRYPTO_SYMBOLS)} symbols...")

        end_date = datetime.now()
        start_date = end_date - timedelta(days=self.months * 30 + 10)

        for symbol in CRYPTO_SYMBOLS:
            try:
                df = yf.download(
                    symbol,
                    start=start_date,
                    end=end_date,
                    interval="4h",
                    progress=False,
                )
                if len(df) > 50:
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
                    self.data[symbol] = df
            except Exception as e:
                print(f"  Error loading {symbol}: {e}")

        print(f"  Loaded {len(self.data)} symbols")
        return len(self.data) > 0

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate ATR."""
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
        """Generate signal for a symbol."""
        if len(df) < 50:
            return None
        try:
            signal = self.scorer.generate_signal(df)
            if signal is None:
                return None

            score = float(signal.score)
            direction = str(signal.direction)

            if direction == "NEUTRAL":
                return None

            return {
                "symbol": symbol,
                "score": score,
                "direction": "long" if "LONG" in direction else "short",
                "price": float(signal.price),
                "atr": self._calculate_atr(df),
                "stop_loss": float(signal.stop_loss),
                "target": float(signal.target),
            }
        except Exception:
            return None

    def _should_signal_exit(
        self, position: Position, current_signal: Optional[Dict]
    ) -> Tuple[bool, str, Optional[float]]:
        """
        Check if position should exit based on signal.

        Returns:
            (should_exit, reason, exit_score)
        """
        if current_signal is None:
            # No signal - depends on strategy
            if self.strategy.exit_on_neutral:
                return True, "SIGNAL_NEUTRAL", None
            return False, "", None

        score = current_signal["score"]
        direction = current_signal["direction"]

        # Calculate opposition score
        if position.direction == "long":
            opposing_score = -score if score < 0 else 0
        else:  # short
            opposing_score = score if score > 0 else 0

        # Strategy A: Exit when neutral (score crosses 0)
        if self.strategy.exit_on_neutral:
            if position.direction == "long" and score < self.strategy.neutral_threshold:
                return True, "SIGNAL_NEUTRAL", score
            if (
                position.direction == "short"
                and score > -self.strategy.neutral_threshold
            ):
                return True, "SIGNAL_NEUTRAL", score

        # Strategy B: Exit when weak opposing
        if self.strategy.exit_on_weak:
            if opposing_score >= self.strategy.weak_threshold:
                return True, "SIGNAL_WEAK", score

        # Strategy C/E/F: Exit on strong reversal
        if self.strategy.exit_on_reversal:
            if opposing_score >= self.strategy.reversal_threshold:
                return True, "SIGNAL_REVERSAL", score

        # Strategy E: Partial exit on weak (checked separately in update)

        return False, "", score

    def _should_partial_exit(
        self, position: Position, current_signal: Optional[Dict]
    ) -> Tuple[bool, Optional[float]]:
        """Check if should do partial exit on signal weakness."""
        if not self.strategy.partial_exit_on_weak:
            return False, None

        if position.partial_exit_done:
            return False, None

        if current_signal is None:
            return True, None  # Partial on no signal

        score = current_signal["score"]

        # Check if signal is weakening
        if position.direction == "long":
            if score < self.strategy.partial_threshold:
                return True, score
        else:  # short
            if score > -self.strategy.partial_threshold:
                return True, score

        return False, None

    def _enter_position(
        self, signal: Dict, timestamp: datetime, bar_idx: int
    ) -> Optional[Position]:
        """Enter a new position."""
        if len(self.positions) >= MAX_POSITIONS:
            return None

        symbol = signal["symbol"]
        if symbol in self.positions:
            return None

        equity = self.cash
        position_value = min(equity * MAX_POSITION_PCT, self.cash)
        commission = position_value * COMMISSION_CRYPTO
        available = position_value - commission

        if available <= 0:
            return None

        shares = available / signal["price"]

        position = Position(
            symbol=symbol,
            direction=signal["direction"],
            entry_price=signal["price"],
            shares=shares,
            stop_loss=signal["stop_loss"],
            target=signal["target"],
            entry_time=timestamp,
            entry_commission=commission,
            atr=signal["atr"],
            entry_bar=bar_idx,
            entry_score=signal["score"],
            highest_price=signal["price"],
            lowest_price=signal["price"],
        )

        self.cash -= shares * signal["price"] + commission
        self.positions[symbol] = position
        return position

    def _update_position(
        self, position: Position, price: float, bar_idx: int
    ) -> Tuple[Optional[str], Optional[float]]:
        """Update position with new price. Returns (exit_reason, exit_price)."""
        # Track extremes
        if price > position.highest_price:
            position.highest_price = price
        if price < position.lowest_price:
            position.lowest_price = price

        # Calculate P&L
        if position.direction == "long":
            pnl_pct = ((price - position.entry_price) / position.entry_price) * 100
        else:
            pnl_pct = ((position.entry_price - price) / position.entry_price) * 100

        # Breakeven check
        if pnl_pct >= BREAKEVEN_PCT and not position.at_breakeven:
            comm_per_share = (position.entry_commission * 2) / position.shares
            if position.direction == "long":
                breakeven_price = position.entry_price + comm_per_share
                position.trailing_stop = max(
                    position.trailing_stop or 0, breakeven_price
                )
            else:
                breakeven_price = position.entry_price - comm_per_share
                position.trailing_stop = min(
                    position.trailing_stop or float("inf"), breakeven_price
                )
            position.at_breakeven = True

        # Trailing stop update
        if position.atr > 0 and position.at_breakeven:
            trail_distance = position.atr * ATR_TRAIL_CRYPTO

            if position.direction == "long":
                new_trail = position.highest_price - trail_distance
                if position.trailing_stop is None or new_trail > position.trailing_stop:
                    position.trailing_stop = new_trail
            else:
                new_trail = position.lowest_price + trail_distance
                if position.trailing_stop is None or new_trail < position.trailing_stop:
                    position.trailing_stop = new_trail

        # Check stops
        stop = position.trailing_stop or position.stop_loss
        if position.direction == "long":
            if price <= stop:
                reason = "TRAILING_STOP" if position.at_breakeven else "STOP_LOSS"
                return (reason, stop)
        else:
            if price >= stop:
                reason = "TRAILING_STOP" if position.at_breakeven else "STOP_LOSS"
                return (reason, stop)

        # Check target
        if position.direction == "long" and price >= position.target:
            return ("TARGET", position.target)
        if position.direction == "short" and price <= position.target:
            return ("TARGET", position.target)

        return (None, None)

    def _exit_position(
        self,
        symbol: str,
        exit_price: float,
        exit_reason: str,
        timestamp: datetime,
        exit_score: Optional[float] = None,
        shares_override: Optional[float] = None,
    ) -> Optional[Trade]:
        """Exit a position."""
        if symbol not in self.positions:
            return None

        position = self.positions[symbol]
        shares = shares_override or position.shares

        exit_commission = (shares * exit_price) * COMMISSION_CRYPTO

        if position.direction == "long":
            gross_pnl = (exit_price - position.entry_price) * shares
            pnl_pct = ((exit_price - position.entry_price) / position.entry_price) * 100
        else:
            gross_pnl = (position.entry_price - exit_price) * shares
            pnl_pct = ((position.entry_price - exit_price) / position.entry_price) * 100

        # Pro-rate entry commission for partial exits
        entry_comm = (
            position.entry_commission * (shares / position.shares)
            if shares < position.shares
            else position.entry_commission
        )
        net_pnl = gross_pnl - entry_comm - exit_commission

        # Check if this was a whipsaw (signal exit followed by price continuation)
        was_whipsaw = "SIGNAL" in exit_reason and net_pnl < 0

        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=shares,
            entry_time=position.entry_time,
            exit_time=timestamp,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            exit_reason=exit_reason,
            entry_score=position.entry_score,
            exit_score=exit_score,
            was_whipsaw=was_whipsaw,
        )

        # Update cash
        if position.direction == "long":
            self.cash += (shares * exit_price) - exit_commission
        else:
            self.cash += (shares * position.entry_price) + gross_pnl - exit_commission

        # Update or remove position
        if shares_override and shares_override < position.shares:
            position.shares -= shares
            position.entry_commission -= entry_comm
        else:
            del self.positions[symbol]

        self.trades.append(trade)
        return trade

    def run(self) -> BacktestResult:
        """Run the backtest."""
        if not self.load_data():
            return BacktestResult(strategy=self.strategy.name)

        # Build timeline
        all_timestamps = set()
        for df in self.data.values():
            all_timestamps.update(df.index.tolist())
        timestamps = sorted(all_timestamps)

        print(f"  Running {len(timestamps)} bars for {self.strategy.name}...")

        for bar_idx, timestamp in enumerate(timestamps):
            # Get current prices
            current_prices: Dict[str, float] = {}
            for symbol, df in self.data.items():
                if timestamp in df.index:
                    current_prices[symbol] = float(df.loc[timestamp, "Close"])

            # Update existing positions
            for symbol in list(self.positions.keys()):
                if symbol not in current_prices:
                    continue

                price = current_prices[symbol]
                position = self.positions[symbol]

                # Check price-based exits first
                exit_reason, exit_price = self._update_position(
                    position, price, bar_idx
                )

                if exit_reason:
                    self._exit_position(symbol, exit_price, exit_reason, timestamp)
                    continue

                # Check signal-based exits (if strategy D, skip this)
                if self.strategy.name != "D_Price_Only":
                    # Get current signal
                    df = self.data.get(symbol)
                    if df is not None and timestamp in df.index:
                        idx = df.index.get_loc(timestamp)
                        if idx >= 50:
                            current_signal = self._generate_signal(
                                symbol, df.iloc[: idx + 1]
                            )

                            # Check partial exit first (Strategy E)
                            should_partial, partial_score = self._should_partial_exit(
                                position, current_signal
                            )
                            if should_partial and not position.partial_exit_done:
                                partial_shares = position.shares / 2
                                self._exit_position(
                                    symbol,
                                    price,
                                    "SIGNAL_PARTIAL",
                                    timestamp,
                                    partial_score,
                                    partial_shares,
                                )
                                position.partial_exit_done = True
                                continue

                            # Check full signal exit
                            should_exit, reason, exit_score = self._should_signal_exit(
                                position, current_signal
                            )
                            if should_exit:
                                self._exit_position(
                                    symbol, price, reason, timestamp, exit_score
                                )

            # Look for new entries
            for symbol, df in self.data.items():
                if timestamp not in df.index:
                    continue

                if symbol in self.positions:
                    continue

                idx = df.index.get_loc(timestamp)
                if idx < 50:
                    continue

                signal = self._generate_signal(symbol, df.iloc[: idx + 1])
                if signal and abs(signal["score"]) >= MIN_ENTRY_SCORE:
                    self._enter_position(signal, timestamp, bar_idx)

        # Close remaining positions
        for symbol in list(self.positions.keys()):
            if symbol in current_prices:
                self._exit_position(
                    symbol, current_prices[symbol], "END_OF_BACKTEST", timestamps[-1]
                )

        return BacktestResult(strategy=self.strategy.name, trades=self.trades)


def run_all_strategies(months: int = 3) -> Dict[str, BacktestResult]:
    """Run all exit strategies and compare."""
    results = {}

    for key, strategy in STRATEGIES.items():
        print(f"\n{'='*60}")
        print(f"Strategy {key}: {strategy.description}")
        print(f"{'='*60}")

        backtester = SignalExitBacktester(strategy, months)
        result = backtester.run()
        results[key] = result

    return results


def print_comparison(results: Dict[str, BacktestResult]):
    """Print comparison table."""
    print("\n" + "=" * 100)
    print("SIGNAL-BASED EXIT STRATEGY COMPARISON")
    print("=" * 100)

    # Header
    print(
        f"{'Strategy':<25} | {'Trades':>6} | {'WR':>6} | {'PnL':>10} | {'AvgWin':>8} | {'AvgLoss':>8} | {'PF':>5} | {'Whipsaws':>8}"
    )
    print("-" * 100)

    # Baseline (Strategy D)
    baseline = results.get("D")
    baseline_pnl = baseline.total_pnl if baseline else 0

    for key in ["D", "A", "B", "C", "E", "F"]:
        r = results.get(key)
        if r is None:
            continue

        diff = r.total_pnl - baseline_pnl
        diff_str = f"({diff:+.0f})" if key != "D" else "(baseline)"

        print(
            f"{r.strategy:<25} | "
            f"{r.total_trades:>6} | "
            f"{r.win_rate:>5.1f}% | "
            f"${r.total_pnl:>+8.0f} | "
            f"${r.avg_win:>+7.0f} | "
            f"${r.avg_loss:>+7.0f} | "
            f"{r.profit_factor:>5.2f} | "
            f"{r.whipsaw_pct:>5.1f}% {diff_str}"
        )

    print("-" * 100)

    # Recommendations
    print("\nKEY FINDINGS:")
    if baseline:
        best_pnl = max(results.values(), key=lambda x: x.total_pnl)
        best_wr = max(results.values(), key=lambda x: x.win_rate)
        least_whipsaws = min(results.values(), key=lambda x: x.whipsaw_pct)

        print(f"  Best P&L:        {best_pnl.strategy} (${best_pnl.total_pnl:+.0f})")
        print(f"  Best WR:         {best_wr.strategy} ({best_wr.win_rate:.1f}%)")
        print(
            f"  Least Whipsaws:  {least_whipsaws.strategy} ({least_whipsaws.whipsaw_pct:.1f}%)"
        )

        # Check if signal exits improve on baseline
        signal_strategies = [r for k, r in results.items() if k != "D"]
        better_than_baseline = [
            r for r in signal_strategies if r.total_pnl > baseline_pnl
        ]

        if better_than_baseline:
            print("\n  SIGNAL EXITS THAT BEAT BASELINE:")
            for r in sorted(better_than_baseline, key=lambda x: -x.total_pnl):
                improvement = r.total_pnl - baseline_pnl
                print(f"    - {r.strategy}: +${improvement:.0f} improvement")
        else:
            print("\n  NO SIGNAL EXIT STRATEGY BEAT BASELINE")
            print("  Recommendation: Use price-based exits only (Strategy D)")


def main():
    parser = argparse.ArgumentParser(description="Signal-Based Exit Strategy Backtest")
    parser.add_argument(
        "--strategy",
        choices=["A", "B", "C", "D", "E", "F"],
        help="Run specific strategy",
    )
    parser.add_argument("--all", action="store_true", help="Run all strategies")
    parser.add_argument("--months", type=int, default=3, help="Months of history")
    args = parser.parse_args()

    if args.strategy:
        strategy = STRATEGIES[args.strategy]
        print(f"Running Strategy {args.strategy}: {strategy.description}")
        backtester = SignalExitBacktester(strategy, args.months)
        result = backtester.run()

        print(f"\nResults for {result.strategy}:")
        print(f"  Trades: {result.total_trades}")
        print(f"  Win Rate: {result.win_rate:.1f}%")
        print(f"  Total P&L: ${result.total_pnl:+.2f}")
        print(f"  Avg Win: ${result.avg_win:+.2f}")
        print(f"  Avg Loss: ${result.avg_loss:+.2f}")
        print(f"  Profit Factor: {result.profit_factor:.2f}")
        print(f"  Whipsaws: {result.whipsaw_count} ({result.whipsaw_pct:.1f}%)")
    else:
        results = run_all_strategies(args.months)
        print_comparison(results)


if __name__ == "__main__":
    main()
