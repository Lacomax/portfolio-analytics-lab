#!/usr/bin/env python3
"""
Backtest High Score Strategies - What to do when score > 80?
============================================================
Previous analysis showed scores 80+ have exhaustion pattern (41% WR vs 70% for 70-79).

This backtest tests 4 strategies for handling high-score signals:
  A: BASELINE - Normal entry (current behavior)
  B: REDUCE_SIZE - Enter with 50% position size
  C: SKIP - Don't enter (treat as exhaustion)
  D: CONTRARIAN - Enter in opposite direction (short when long signal, etc.)

The goal is to find if there's a better approach than the current default.

Created: 2026-01-25 (Phase 1 backtest suite)
"""

import argparse
import json
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    INITIAL_CAPITAL,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
)
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer


class HighScoreStrategy(Enum):
    """Strategy for handling score >= 80 signals."""

    BASELINE = "A_baseline"  # Normal entry (current behavior)
    REDUCE_SIZE = "B_reduce_50pct"  # Enter with 50% size
    SKIP = "C_skip_entry"  # Don't enter
    CONTRARIAN = "D_contrarian"  # Enter opposite direction


def load_validated_symbols() -> Dict[str, List[str]]:
    """Load symbols from validated_watchlist.json."""
    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"

    with open(watchlist_path) as f:
        data = json.load(f)

    symbols = {
        "us_5m": [],
        "crypto_4h": [],
        "europe_4h": [],
        "asia_1h": [],
        "emerging_1h": [],
    }

    for item in data.get("symbols", []):
        symbol = item["symbol"]
        region = item["region"]

        if region == "us":
            symbols["us_5m"].append(symbol)
        elif region == "crypto":
            symbols["crypto_4h"].append(symbol)
        elif region == "europe":
            symbols["europe_4h"].append(symbol)
        elif region == "asia":
            symbols["asia_1h"].append(symbol)
        elif region == "emerging":
            symbols["emerging_1h"].append(symbol)

    return symbols


@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    shares: float
    stop_loss: float
    target: float
    is_crypto: bool
    entry_score: float = 0.0
    was_high_score: bool = False  # Track if this was a 80+ entry
    trailing_stop: float = 0.0
    at_breakeven: bool = False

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
    entry_score: float = 0.0
    was_high_score: bool = False


@dataclass
class HighScoreResult:
    strategy: HighScoreStrategy
    total_trades: int
    high_score_trades: int  # Trades that were score >= 80
    win_rate: float
    high_score_win_rate: float  # WR specifically for 80+ trades
    total_pnl: float
    high_score_pnl: float  # P&L from 80+ trades only
    profit_factor: float
    max_drawdown: float
    sharpe_ratio: float

    def to_dict(self) -> dict:
        return {
            "strategy": self.strategy.value,
            "total_trades": self.total_trades,
            "high_score_trades": self.high_score_trades,
            "win_rate": round(self.win_rate, 2),
            "high_score_win_rate": round(self.high_score_win_rate, 2),
            "total_pnl": round(self.total_pnl, 2),
            "high_score_pnl": round(self.high_score_pnl, 2),
            "profit_factor": round(self.profit_factor, 2),
            "max_drawdown": round(self.max_drawdown, 2),
            "sharpe_ratio": round(self.sharpe_ratio, 3),
        }


def detect_regime(closes: np.ndarray) -> str:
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


class HighScoreBacktester:
    """Backtester with configurable high-score handling strategy."""

    HIGH_SCORE_THRESHOLD = 80  # Scores >= this are "high"

    def __init__(self, strategy: HighScoreStrategy, months: int = 6):
        self.strategy = strategy
        self.months = months
        self.unified = UnifiedSignalScorer()

        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.equity = INITIAL_CAPITAL
        self.daily_returns: List[float] = []
        self.peak_equity = INITIAL_CAPITAL
        self.max_dd = 0.0

    def _fetch_data(self, symbol: str, interval: str) -> Optional[pd.DataFrame]:
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception:
            return None

    def _get_commission(self, symbol: str) -> float:
        return COMMISSION_CRYPTO if "-USD" in symbol else COMMISSION_STOCK

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if "-USD" in symbol else ATR_TRAIL_STOCK

    def _check_entry(
        self, signal, symbol: str, regime: str
    ) -> Tuple[bool, str, float, float, bool]:
        """
        Entry check with high-score strategy handling.
        Returns: (can_enter, direction, size_mult, score, is_high_score)
        """
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0, 0.0, False

        abs_score = abs(signal.score)
        if abs_score < 40:  # Base minimum
            return False, None, 1.0, 0.0, False

        is_high_score = abs_score >= self.HIGH_SCORE_THRESHOLD
        original_direction = "long" if signal.score > 0 else "short"

        # Apply strategy for high-score signals
        if is_high_score:
            if self.strategy == HighScoreStrategy.SKIP:
                # Strategy C: Skip high-score entries entirely
                return False, None, 1.0, abs_score, True

            elif self.strategy == HighScoreStrategy.REDUCE_SIZE:
                # Strategy B: Enter with 50% size
                size_mult = 0.5
                direction = original_direction

            elif self.strategy == HighScoreStrategy.CONTRARIAN:
                # Strategy D: Enter opposite direction (contrarian)
                direction = "short" if original_direction == "long" else "long"
                size_mult = 1.0

            else:  # BASELINE
                # Strategy A: Normal entry
                direction = original_direction
                size_mult = 1.0
        else:
            # Normal (non-high-score) entry
            direction = original_direction
            size_mult = 1.0

        # Regime filter
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0, abs_score, is_high_score

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, size_mult, abs_score, is_high_score

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float
    ) -> Tuple[bool, str, float]:
        """Check if position should exit."""
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)

        # Breakeven
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Tiered trailing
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
                return True, "stop_loss", pos.stop_loss
            if pos.at_breakeven and price <= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop
            if price >= pos.target:
                return True, "target", pos.target
        else:
            if price >= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss
            if pos.at_breakeven and price >= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop
            if price <= pos.target:
                return True, "target", pos.target

        return False, "", 0.0

    def _close_position(self, pos: Position, exit_price: float, bar: int, reason: str):
        """Close position and record trade."""
        commission = self._get_commission(pos.symbol)

        if pos.direction == "long":
            gross = (exit_price - pos.entry_price) * pos.shares
        else:
            gross = (pos.entry_price - exit_price) * pos.shares

        fees = (pos.entry_price + exit_price) * pos.shares * commission
        net_pnl = gross - fees

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=pos.shares,
            pnl=net_pnl,
            pnl_pct=net_pnl / (pos.entry_price * pos.shares) * 100,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            is_crypto=pos.is_crypto,
            entry_score=pos.entry_score,
            was_high_score=pos.was_high_score,
        )

        self.equity += net_pnl
        self.trades.append(trade)

        # Track drawdown
        if self.equity > self.peak_equity:
            self.peak_equity = self.equity
        dd = (self.peak_equity - self.equity) / self.peak_equity * 100
        self.max_dd = max(self.max_dd, dd)

        self.daily_returns.append(net_pnl / INITIAL_CAPITAL)

    def _run_symbol(self, symbol: str, interval: str):
        """Run backtest on single symbol."""
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = "-USD" in symbol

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
            regime = detect_regime(df_slice["Close"].values)

            # Generate signal
            signal = None
            try:
                signal = self.unified.generate_signal(df_slice, symbol)
            except Exception:
                pass

            # Check exits
            if symbol in self.positions:
                pos = self.positions[symbol]
                should_exit, reason, exit_price = self._check_exit(
                    pos, price, i, atr_val
                )
                if should_exit:
                    self._close_position(pos, exit_price, i, reason)
                    del self.positions[symbol]

            # Check entries
            if symbol not in self.positions and len(self.positions) < MAX_POSITIONS:
                can_enter, direction, size_mult, score, is_high_score = (
                    self._check_entry(signal, symbol, regime)
                )

                if can_enter and direction:
                    shares = (self.equity * MAX_POSITION_PCT * size_mult) / price

                    stop_dist = 2 * atr_val
                    target_dist = stop_dist * 2.0

                    if direction == "long":
                        stop = price - stop_dist
                        target = price + target_dist
                    else:
                        stop = price + stop_dist
                        target = price - target_dist

                    self.positions[symbol] = Position(
                        symbol=symbol,
                        direction=direction,
                        entry_price=price,
                        entry_bar=i,
                        shares=shares,
                        stop_loss=stop,
                        target=target,
                        is_crypto=is_crypto,
                        entry_score=score,
                        was_high_score=is_high_score,
                        trailing_stop=stop,
                    )

        # Close remaining positions at end
        last_price = df["Close"].iloc[-1]
        last_bar = len(df) - 1
        if symbol in self.positions:
            self._close_position(self.positions[symbol], last_price, last_bar, "end")
            del self.positions[symbol]

    def run(
        self, symbols_dict: Dict[str, List[str]], verbose: bool = True
    ) -> HighScoreResult:
        """Run backtest on all symbols."""
        if verbose:
            print(f"\n{'='*70}")
            print(
                f"BACKTEST Strategy={self.strategy.value} | Period: {self.months} months"
            )
            print(f"{'='*70}")

        intervals = {
            "us_5m": "1h",
            "crypto_4h": "4h",
            "europe_4h": "4h",
            "asia_1h": "1h",
            "emerging_1h": "1h",
        }

        total_symbols = sum(len(s) for s in symbols_dict.values())
        processed = 0

        for category, symbols in symbols_dict.items():
            interval = intervals.get(category, "1h")
            if verbose:
                print(f"\n{category.upper()} ({interval}):")

            for symbol in symbols:
                processed += 1
                if verbose:
                    print(
                        f"  [{processed}/{total_symbols}] {symbol}...",
                        end="",
                        flush=True,
                    )
                self._run_symbol(symbol, interval)
                if verbose:
                    print(" done")

        return self._calculate_results()

    def _calculate_results(self) -> HighScoreResult:
        """Calculate final backtest metrics."""
        if not self.trades:
            return HighScoreResult(
                strategy=self.strategy,
                total_trades=0,
                high_score_trades=0,
                win_rate=0,
                high_score_win_rate=0,
                total_pnl=0,
                high_score_pnl=0,
                profit_factor=0,
                max_drawdown=0,
                sharpe_ratio=0,
            )

        wins = [t for t in self.trades if t.pnl > 0]
        losses = [t for t in self.trades if t.pnl <= 0]

        # High-score specific trades
        high_score_trades = [t for t in self.trades if t.was_high_score]
        high_score_wins = [t for t in high_score_trades if t.pnl > 0]

        win_rate = len(wins) / len(self.trades) * 100 if self.trades else 0
        high_score_win_rate = (
            len(high_score_wins) / len(high_score_trades) * 100
            if high_score_trades
            else 0
        )

        total_pnl = sum(t.pnl for t in self.trades)
        high_score_pnl = sum(t.pnl for t in high_score_trades)

        total_wins = sum(t.pnl for t in wins) if wins else 0
        total_losses = abs(sum(t.pnl for t in losses)) if losses else 0
        profit_factor = total_wins / total_losses if total_losses > 0 else float("inf")

        # Sharpe ratio
        if self.daily_returns and len(self.daily_returns) > 1:
            mean_ret = np.mean(self.daily_returns)
            std_ret = np.std(self.daily_returns)
            sharpe = (mean_ret * 252) / (std_ret * np.sqrt(252)) if std_ret > 0 else 0
        else:
            sharpe = 0

        return HighScoreResult(
            strategy=self.strategy,
            total_trades=len(self.trades),
            high_score_trades=len(high_score_trades),
            win_rate=win_rate,
            high_score_win_rate=high_score_win_rate,
            total_pnl=total_pnl,
            high_score_pnl=high_score_pnl,
            profit_factor=profit_factor,
            max_drawdown=self.max_dd,
            sharpe_ratio=sharpe,
        )


def run_strategy_comparison(
    months: int = 6, verbose: bool = True
) -> List[HighScoreResult]:
    """Run backtest comparing all high-score strategies."""
    strategies = list(HighScoreStrategy)
    results = []

    # Load symbols once
    symbols = load_validated_symbols()
    total_symbols = sum(len(s) for s in symbols.values())

    print(f"\n{'#'*80}")
    print(f"# HIGH SCORE STRATEGY BACKTEST - Testing {len(strategies)} strategies")
    print("# High score threshold: >= 80")
    print(f"# Total symbols: {total_symbols} | Period: {months} months")
    print(f"{'#'*80}")

    for strategy in strategies:
        bt = HighScoreBacktester(strategy=strategy, months=months)
        result = bt.run(symbols, verbose=verbose)
        results.append(result)

        print(f"\n[{strategy.value}]")
        print(
            f"  Total: {result.total_trades} trades, WR: {result.win_rate:.1f}%, P&L: ${result.total_pnl:,.0f}"
        )
        print(
            f"  High-Score (80+): {result.high_score_trades} trades, WR: {result.high_score_win_rate:.1f}%, P&L: ${result.high_score_pnl:,.0f}"
        )

    return results


def print_results_table(results: List[HighScoreResult]):
    """Print formatted results table."""
    print(f"\n{'='*110}")
    print("HIGH SCORE STRATEGY COMPARISON - SUMMARY")
    print(f"{'='*110}\n")

    # Header
    print(
        f"{'Strategy':<20} {'Trades':>8} {'HS Trds':>8} {'WR%':>7} {'HS WR%':>7} {'P&L':>12} {'HS P&L':>12} {'PF':>7} {'Sharpe':>8}"
    )
    print("-" * 110)

    # Sort by total P&L
    sorted_results = sorted(results, key=lambda x: x.total_pnl, reverse=True)

    for r in sorted_results:
        marker = " <-- BEST" if r == sorted_results[0] else ""
        print(
            f"{r.strategy.value:<20} {r.total_trades:>8} {r.high_score_trades:>8} {r.win_rate:>6.1f}% "
            f"{r.high_score_win_rate:>6.1f}% ${r.total_pnl:>10,.0f} ${r.high_score_pnl:>10,.0f} "
            f"{r.profit_factor:>6.2f} {r.sharpe_ratio:>7.3f}{marker}"
        )

    print(f"\n{'='*110}")

    # Detailed analysis
    print("\n--- ANALYSIS ---\n")

    baseline = next(
        (r for r in results if r.strategy == HighScoreStrategy.BASELINE), None
    )

    for r in sorted_results:
        if r.strategy == HighScoreStrategy.BASELINE:
            print(f"{r.strategy.value}: Baseline (current behavior)")
            print(f"  - High-score entries have {r.high_score_win_rate:.1f}% win rate")
            print(f"  - High-score P&L contribution: ${r.high_score_pnl:,.0f}")
        else:
            diff_pnl = r.total_pnl - baseline.total_pnl if baseline else 0
            diff_str = (
                f"+${diff_pnl:,.0f}" if diff_pnl > 0 else f"-${abs(diff_pnl):,.0f}"
            )
            print(f"{r.strategy.value}: {diff_str} vs baseline")

            if r.strategy == HighScoreStrategy.REDUCE_SIZE:
                print("  - Half-size entries limit risk on potentially exhausted moves")
            elif r.strategy == HighScoreStrategy.SKIP:
                print("  - Completely avoid high-score signals (exhaustion filter)")
            elif r.strategy == HighScoreStrategy.CONTRARIAN:
                print("  - Fade the signal when score is extreme (mean reversion)")

    # Recommendation
    best = sorted_results[0]
    print(f"\n{'='*110}")
    print(f"\nRECOMMENDATION: {best.strategy.value}")
    print(f"  - Total P&L: ${best.total_pnl:,.2f}")
    print(f"  - Win Rate: {best.win_rate:.1f}%")
    print(f"  - High-Score Win Rate: {best.high_score_win_rate:.1f}%")
    print(f"  - Sharpe Ratio: {best.sharpe_ratio:.3f}")

    if baseline and best.total_pnl > baseline.total_pnl:
        improvement = best.total_pnl - baseline.total_pnl
        print(f"\n  [!] This strategy improves over baseline by ${improvement:,.2f}")
    elif baseline:
        print("\n  [!] Baseline is optimal - current behavior is best")

    # Save results to JSON
    output_path = (
        Path(__file__).parent / "results" / "high_score_strategies_results.json"
    )
    output_path.parent.mkdir(exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(
            {
                "timestamp": datetime.now().isoformat(),
                "high_score_threshold": 80,
                "results": [r.to_dict() for r in results],
                "recommendation": best.strategy.value,
            },
            f,
            indent=2,
        )

    print(f"\nResults saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="High Score Strategy Backtest")
    parser.add_argument(
        "--months", type=int, default=6, help="Backtest period in months (default: 6)"
    )
    parser.add_argument(
        "--quick", action="store_true", help="Quick run with fewer symbols for testing"
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress verbose output")
    args = parser.parse_args()

    results = run_strategy_comparison(
        months=1 if args.quick else args.months, verbose=not args.quiet
    )

    print_results_table(results)


if __name__ == "__main__":
    main()
