#!/usr/bin/env python3
"""
Backtest Score Thresholds - Entry Score Optimization
=====================================================
Tests different minimum score thresholds (40, 45, 50, 55, 60, 65, 70, 75) to find optimal.

The score threshold determines the minimum signal strength required to enter a trade:
- Lower threshold (40) = More trades, potentially lower quality
- Higher threshold (70+) = Fewer trades, potentially higher quality

Also tests excluding the "dead zone" (60-69) which showed 0% WR in previous analysis.

Created: 2026-01-25 (Phase 1 backtest suite)
"""

import argparse
import json
import warnings
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

# Load constants from config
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


def load_validated_symbols() -> Dict[str, List[str]]:
    """Load symbols from validated_watchlist.json organized by timeframe."""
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


@dataclass
class ScoreThresholdResult:
    min_score: int
    exclude_dead_zone: bool
    total_trades: int
    win_rate: float
    total_pnl: float
    profit_factor: float
    max_drawdown: float
    sharpe_ratio: float
    avg_score_winners: float
    avg_score_losers: float

    def to_dict(self) -> dict:
        return {
            "min_score": self.min_score,
            "exclude_dead_zone": self.exclude_dead_zone,
            "total_trades": self.total_trades,
            "win_rate": round(self.win_rate, 2),
            "total_pnl": round(self.total_pnl, 2),
            "profit_factor": round(self.profit_factor, 2),
            "max_drawdown": round(self.max_drawdown, 2),
            "sharpe_ratio": round(self.sharpe_ratio, 3),
            "avg_score_winners": round(self.avg_score_winners, 1),
            "avg_score_losers": round(self.avg_score_losers, 1),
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


class ScoreThresholdBacktester:
    """Backtester with configurable score threshold."""

    def __init__(
        self, min_score: int, exclude_dead_zone: bool = False, months: int = 6
    ):
        self.min_score = min_score
        self.exclude_dead_zone = exclude_dead_zone  # Skip scores 60-69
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
    ) -> Tuple[bool, str, float, float]:
        """
        Entry check with configurable score threshold.
        Returns: (can_enter, direction, size_mult, score)
        """
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0, 0.0

        abs_score = abs(signal.score)

        # Check minimum score threshold
        if abs_score < self.min_score:
            return False, None, 1.0, 0.0

        # Check dead zone exclusion (60-69)
        if self.exclude_dead_zone and 60 <= abs_score <= 69:
            return False, None, 1.0, 0.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0, 0.0

        size_mult = 1.0 if regime != "NEUTRAL" else 0.7
        return True, direction, size_mult, abs_score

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
        )

        self.equity += net_pnl
        self.trades.append(trade)

        # Track drawdown
        if self.equity > self.peak_equity:
            self.peak_equity = self.equity
        dd = (self.peak_equity - self.equity) / self.peak_equity * 100
        self.max_dd = max(self.max_dd, dd)

        # Track daily return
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
                can_enter, direction, size_mult, score = self._check_entry(
                    signal, symbol, regime
                )

                if can_enter and direction:
                    shares = (self.equity * MAX_POSITION_PCT * size_mult) / price

                    stop_dist = 2 * atr_val
                    target_dist = stop_dist * 2.0  # R:R = 2.0 (default)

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
    ) -> ScoreThresholdResult:
        """Run backtest on all symbols."""
        dead_zone_str = " (excl. 60-69)" if self.exclude_dead_zone else ""
        if verbose:
            print(f"\n{'='*70}")
            print(
                f"BACKTEST min_score={self.min_score}{dead_zone_str} | Period: {self.months} months"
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

    def _calculate_results(self) -> ScoreThresholdResult:
        """Calculate final backtest metrics."""
        if not self.trades:
            return ScoreThresholdResult(
                min_score=self.min_score,
                exclude_dead_zone=self.exclude_dead_zone,
                total_trades=0,
                win_rate=0,
                total_pnl=0,
                profit_factor=0,
                max_drawdown=0,
                sharpe_ratio=0,
                avg_score_winners=0,
                avg_score_losers=0,
            )

        wins = [t for t in self.trades if t.pnl > 0]
        losses = [t for t in self.trades if t.pnl <= 0]

        win_rate = len(wins) / len(self.trades) * 100 if self.trades else 0
        total_pnl = sum(t.pnl for t in self.trades)

        total_wins = sum(t.pnl for t in wins) if wins else 0
        total_losses = abs(sum(t.pnl for t in losses)) if losses else 0
        profit_factor = total_wins / total_losses if total_losses > 0 else float("inf")

        # Average score for winners vs losers
        avg_score_winners = np.mean([t.entry_score for t in wins]) if wins else 0
        avg_score_losers = np.mean([t.entry_score for t in losses]) if losses else 0

        # Sharpe ratio
        if self.daily_returns and len(self.daily_returns) > 1:
            mean_ret = np.mean(self.daily_returns)
            std_ret = np.std(self.daily_returns)
            sharpe = (mean_ret * 252) / (std_ret * np.sqrt(252)) if std_ret > 0 else 0
        else:
            sharpe = 0

        return ScoreThresholdResult(
            min_score=self.min_score,
            exclude_dead_zone=self.exclude_dead_zone,
            total_trades=len(self.trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            profit_factor=profit_factor,
            max_drawdown=self.max_dd,
            sharpe_ratio=sharpe,
            avg_score_winners=avg_score_winners,
            avg_score_losers=avg_score_losers,
        )


def run_score_sweep(
    months: int = 6, verbose: bool = True
) -> List[ScoreThresholdResult]:
    """Run backtest across all score thresholds."""
    # Standard thresholds
    score_thresholds = [40, 45, 50, 55, 60, 65, 70, 75]
    results = []

    # Load symbols once
    symbols = load_validated_symbols()
    total_symbols = sum(len(s) for s in symbols.values())

    print(f"\n{'#'*80}")
    print(f"# SCORE THRESHOLD BACKTEST - Testing {len(score_thresholds)} thresholds")
    print(f"# Total symbols: {total_symbols} | Period: {months} months")
    print(f"{'#'*80}")

    # Test standard thresholds
    for score in score_thresholds:
        bt = ScoreThresholdBacktester(
            min_score=score, exclude_dead_zone=False, months=months
        )
        result = bt.run(symbols, verbose=verbose)
        results.append(result)

        print(
            f"\n[Score>={score}] Trades: {result.total_trades}, "
            f"WR: {result.win_rate:.1f}%, P&L: ${result.total_pnl:,.0f}, "
            f"PF: {result.profit_factor:.2f}"
        )

    # Also test excluding dead zone (60-69)
    print(f"\n{'='*70}")
    print("Testing DEAD ZONE EXCLUSION (skip scores 60-69)")
    print(f"{'='*70}")

    for score in [40, 45, 50]:  # Lower thresholds with dead zone exclusion
        bt = ScoreThresholdBacktester(
            min_score=score, exclude_dead_zone=True, months=months
        )
        result = bt.run(symbols, verbose=verbose)
        results.append(result)

        print(
            f"\n[Score>={score}, excl 60-69] Trades: {result.total_trades}, "
            f"WR: {result.win_rate:.1f}%, P&L: ${result.total_pnl:,.0f}, "
            f"PF: {result.profit_factor:.2f}"
        )

    return results


def print_results_table(results: List[ScoreThresholdResult]):
    """Print formatted results table."""
    print(f"\n{'='*100}")
    print("SCORE THRESHOLD COMPARISON - SUMMARY")
    print(f"{'='*100}\n")

    # Header
    print(
        f"{'Threshold':<15} {'Trades':>8} {'WR%':>8} {'P&L':>12} {'PF':>8} {'Sharpe':>8} {'MaxDD':>8} {'AvgScoreW':>10} {'AvgScoreL':>10}"
    )
    print("-" * 100)

    # Separate standard and dead zone excluded
    standard = [r for r in results if not r.exclude_dead_zone]
    dead_zone = [r for r in results if r.exclude_dead_zone]

    # Sort by Sharpe
    standard_sorted = sorted(standard, key=lambda x: x.sharpe_ratio, reverse=True)
    dead_zone_sorted = sorted(dead_zone, key=lambda x: x.sharpe_ratio, reverse=True)

    print("\n--- Standard Thresholds ---")
    for r in standard_sorted:
        marker = " <-- BEST" if r == standard_sorted[0] else ""
        print(
            f">={r.min_score:<13} {r.total_trades:>8} {r.win_rate:>7.1f}% ${r.total_pnl:>10,.0f} "
            f"{r.profit_factor:>7.2f} {r.sharpe_ratio:>7.3f} {r.max_drawdown:>7.1f}% "
            f"{r.avg_score_winners:>9.1f} {r.avg_score_losers:>9.1f}{marker}"
        )

    print("\n--- With Dead Zone Exclusion (skip 60-69) ---")
    for r in dead_zone_sorted:
        marker = " <-- BEST" if r == dead_zone_sorted[0] else ""
        print(
            f">={r.min_score} (excl)  {r.total_trades:>8} {r.win_rate:>7.1f}% ${r.total_pnl:>10,.0f} "
            f"{r.profit_factor:>7.2f} {r.sharpe_ratio:>7.3f} {r.max_drawdown:>7.1f}% "
            f"{r.avg_score_winners:>9.1f} {r.avg_score_losers:>9.1f}{marker}"
        )

    print(f"\n{'='*100}")

    # Recommendations
    all_sorted = sorted(results, key=lambda x: x.sharpe_ratio, reverse=True)
    best = all_sorted[0]

    dead_zone_str = " (excluding 60-69)" if best.exclude_dead_zone else ""
    print(f"\nRECOMMENDATION: min_score = {best.min_score}{dead_zone_str}")
    print(f"  - Best Sharpe Ratio: {best.sharpe_ratio:.3f}")
    print(f"  - Profit Factor: {best.profit_factor:.2f}")
    print(f"  - Total P&L: ${best.total_pnl:,.2f}")
    print(f"  - Win Rate: {best.win_rate:.1f}%")
    print(
        f"  - Avg Score Winners: {best.avg_score_winners:.1f} vs Losers: {best.avg_score_losers:.1f}"
    )

    # Analysis insight
    if best.avg_score_winners > best.avg_score_losers:
        print(
            f"\n  [!] Winners have higher avg score ({best.avg_score_winners:.0f}) than losers ({best.avg_score_losers:.0f})"
        )
        print("      This validates that higher scores = better quality signals")
    else:
        print("\n  [!] Warning: Losers have higher avg score than winners!")
        print(
            "      This suggests score alone isn't predictive - consider other filters"
        )

    # Save results to JSON
    output_path = Path(__file__).parent / "results" / "score_thresholds_results.json"
    output_path.parent.mkdir(exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(
            {
                "timestamp": datetime.now().isoformat(),
                "results": [r.to_dict() for r in results],
                "recommendation": {
                    "min_score": best.min_score,
                    "exclude_dead_zone": best.exclude_dead_zone,
                },
            },
            f,
            indent=2,
        )

    print(f"\nResults saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Score Threshold Backtest")
    parser.add_argument(
        "--months", type=int, default=6, help="Backtest period in months (default: 6)"
    )
    parser.add_argument(
        "--quick", action="store_true", help="Quick run with fewer symbols for testing"
    )
    parser.add_argument("--quiet", action="store_true", help="Suppress verbose output")
    args = parser.parse_args()

    results = run_score_sweep(
        months=1 if args.quick else args.months, verbose=not args.quiet
    )

    print_results_table(results)


if __name__ == "__main__":
    main()
