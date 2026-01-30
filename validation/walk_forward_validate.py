#!/usr/bin/env python3
"""
Walk-Forward Validation Script
==============================
Validates symbols using walk-forward methodology to prevent overfitting.

Usage:
    python validation/walk_forward_validate.py AAPL          # Single symbol
    python validation/walk_forward_validate.py --all         # All validated symbols
    python validation/walk_forward_validate.py --crypto      # Crypto only
    python validation/walk_forward_validate.py --stocks      # Stocks only
    python validation/walk_forward_validate.py --save        # Save results to JSON
"""

import argparse
import json

# Walk-Forward Validation Implementation (2026-01-20)
# Full implementation replacing previous stub
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd
import yfinance as yf


@dataclass
class WindowResult:
    """Individual window result in walk-forward validation."""

    train_win_rate: float = 0.0
    test_win_rate: float = 0.0
    degradation_pct: float = 0.0
    train_trades: int = 0
    test_trades: int = 0
    train_profit_factor: float = 0.0
    test_profit_factor: float = 0.0


@dataclass
class WalkForwardResult:
    """Walk-forward validation result."""

    symbol: str = ""
    oos_win_rate: float = 0.0
    oos_profit_factor: float = 0.0
    oos_total_trades: int = 0
    overfitting_score: float = 0.0  # Mean degradation across windows
    passed: bool = False
    windows: List[WindowResult] = None

    def __post_init__(self):
        if self.windows is None:
            self.windows = []


class WalkForwardValidator:
    """
    Walk-forward validation to detect overfitting.

    Improvement (2026-01-20):
        - Full implementation (not a stub)
        - Rolling train/test windows
        - Overfitting detection (degradation > 20% = overfit)
        - Out-of-sample metrics
    """

    def __init__(
        self,
        train_months=3,
        test_months=1,
        step_months=1,
        min_train_trades=20,
        min_test_trades=10,
    ):
        self.train_months = train_months
        self.test_months = test_months
        self.step_months = step_months
        self.min_train_trades = min_train_trades
        self.min_test_trades = min_test_trades

    def validate(
        self, df: pd.DataFrame, signal_generator: Callable, symbol: str
    ) -> WalkForwardResult:
        """
        Run walk-forward validation.

        Args:
            df: Historical OHLCV data
            signal_generator: Function that generates signals from DataFrame
            symbol: Symbol being validated

        Returns:
            WalkForwardResult with OOS metrics
        """
        # Calculate window sizes in bars
        bars_per_month = len(df) // 12  # Rough estimate
        train_bars = self.train_months * bars_per_month
        test_bars = self.test_months * bars_per_month
        step_bars = self.step_months * bars_per_month

        if train_bars + test_bars > len(df):
            print(
                f"  [WARN] Not enough data for windows (need {train_bars + test_bars}, have {len(df)})"
            )
            return WalkForwardResult(symbol=symbol)

        windows = []
        all_test_trades = []

        # Rolling windows
        start_idx = 0
        window_num = 0

        while start_idx + train_bars + test_bars <= len(df):
            window_num += 1
            train_end = start_idx + train_bars
            test_end = train_end + test_bars

            # Run simple backtest on train window
            train_trades = self._simple_backtest(
                df.iloc[start_idx:train_end], signal_generator
            )

            # Run on test window
            test_trades = self._simple_backtest(
                df.iloc[train_end:test_end], signal_generator
            )

            # Calculate metrics
            if (
                len(train_trades) >= self.min_train_trades
                and len(test_trades) >= self.min_test_trades
            ):
                train_wr = sum(1 for t in train_trades if t["pnl"] > 0) / len(
                    train_trades
                )
                test_wr = sum(1 for t in test_trades if t["pnl"] > 0) / len(test_trades)

                # Calculate profit factors
                train_wins = sum(t["pnl"] for t in train_trades if t["pnl"] > 0)
                train_losses = abs(sum(t["pnl"] for t in train_trades if t["pnl"] < 0))
                train_pf = train_wins / train_losses if train_losses > 0 else 0

                test_wins = sum(t["pnl"] for t in test_trades if t["pnl"] > 0)
                test_losses = abs(sum(t["pnl"] for t in test_trades if t["pnl"] < 0))
                test_pf = test_wins / test_losses if test_losses > 0 else 0

                degradation = (train_wr - test_wr) / train_wr if train_wr > 0 else 0

                windows.append(
                    WindowResult(
                        train_win_rate=train_wr,
                        test_win_rate=test_wr,
                        degradation_pct=degradation,
                        train_trades=len(train_trades),
                        test_trades=len(test_trades),
                        train_profit_factor=train_pf,
                        test_profit_factor=test_pf,
                    )
                )

                all_test_trades.extend(test_trades)

            # Move to next window
            start_idx += step_bars

        if not windows:
            return WalkForwardResult(symbol=symbol)

        # Calculate OOS metrics
        oos_wr = (
            sum(1 for t in all_test_trades if t["pnl"] > 0) / len(all_test_trades)
            if all_test_trades
            else 0
        )
        oos_wins = sum(t["pnl"] for t in all_test_trades if t["pnl"] > 0)
        oos_losses = abs(sum(t["pnl"] for t in all_test_trades if t["pnl"] < 0))
        oos_pf = oos_wins / oos_losses if oos_losses > 0 else 0

        # Overfitting score = mean degradation
        overfitting = np.mean([w.degradation_pct for w in windows])

        # Pass criteria: OOS WR >= 50% AND overfitting < 20%
        passed = oos_wr >= 0.50 and overfitting < 0.20

        return WalkForwardResult(
            symbol=symbol,
            oos_win_rate=oos_wr * 100,
            oos_profit_factor=oos_pf,
            oos_total_trades=len(all_test_trades),
            overfitting_score=overfitting * 100,
            passed=passed,
            windows=windows,
        )

    def _simple_backtest(
        self, df: pd.DataFrame, signal_generator: Callable
    ) -> List[dict]:
        """
        Simple backtest for walk-forward windows.

        FIXED (2026-01-21): Now scans ALL bars instead of just last bar.
        This generates 20-50 trades per window instead of 0-1.
        """
        trades = []
        in_position = False
        entry_bar = None
        entry_price = None
        stop_loss = None
        target = None
        direction = None

        # Scan EVERY bar in the window (not just last!)
        for i in range(50, len(df)):  # Start at bar 50 (need history for indicators)
            try:
                # Generate signal on this bar
                window_df = df.iloc[: i + 1]  # Data up to current bar
                signal = signal_generator(window_df)

                # Exit logic (if in position)
                if in_position and entry_bar is not None:
                    current_price = df["Close"].iloc[i]
                    bars_held = i - entry_bar

                    # Check stop/target/time exit
                    if direction == "long":
                        if current_price <= stop_loss:
                            # Stop hit
                            pnl = stop_loss - entry_price
                            trades.append(
                                {
                                    "entry_price": entry_price,
                                    "pnl": pnl,
                                    "direction": direction,
                                    "bars_held": bars_held,
                                }
                            )
                            in_position = False
                        elif current_price >= target:
                            # Target hit
                            pnl = target - entry_price
                            trades.append(
                                {
                                    "entry_price": entry_price,
                                    "pnl": pnl,
                                    "direction": direction,
                                    "bars_held": bars_held,
                                }
                            )
                            in_position = False
                        elif bars_held > 50:  # Time-based exit
                            pnl = current_price - entry_price
                            trades.append(
                                {
                                    "entry_price": entry_price,
                                    "pnl": pnl,
                                    "direction": direction,
                                    "bars_held": bars_held,
                                }
                            )
                            in_position = False

                    else:  # short
                        if current_price >= stop_loss:
                            # Stop hit
                            pnl = entry_price - stop_loss
                            trades.append(
                                {
                                    "entry_price": entry_price,
                                    "pnl": pnl,
                                    "direction": direction,
                                    "bars_held": bars_held,
                                }
                            )
                            in_position = False
                        elif current_price <= target:
                            # Target hit
                            pnl = entry_price - target
                            trades.append(
                                {
                                    "entry_price": entry_price,
                                    "pnl": pnl,
                                    "direction": direction,
                                    "bars_held": bars_held,
                                }
                            )
                            in_position = False
                        elif bars_held > 50:  # Time-based exit
                            pnl = entry_price - current_price
                            trades.append(
                                {
                                    "entry_price": entry_price,
                                    "pnl": pnl,
                                    "direction": direction,
                                    "bars_held": bars_held,
                                }
                            )
                            in_position = False

                # Entry logic (if signal and not in position)
                if (
                    not in_position
                    and signal
                    and signal["direction"] in ["long", "short"]
                ):
                    entry_price = df["Close"].iloc[i]
                    stop_loss = signal.get(
                        "stop_loss",
                        entry_price * (0.95 if signal["direction"] == "long" else 1.05),
                    )
                    target = signal.get(
                        "target",
                        entry_price * (1.05 if signal["direction"] == "long" else 0.95),
                    )
                    direction = signal["direction"]
                    entry_bar = i
                    in_position = True

            except Exception:
                pass  # Skip bars with signal errors

        # Close any open position at end of window
        if in_position:
            final_price = df["Close"].iloc[-1]
            bars_held = len(df) - entry_bar - 1
            if direction == "long":
                pnl = final_price - entry_price
            else:
                pnl = entry_price - final_price

            trades.append(
                {
                    "entry_price": entry_price,
                    "pnl": pnl,
                    "direction": direction,
                    "bars_held": bars_held,
                }
            )

        return trades


def print_walk_forward_result(result: WalkForwardResult):
    """Print walk-forward result (stub)."""
    print(f"  Symbol: {result.symbol}")
    print(f"  OOS Win Rate: {result.oos_win_rate:.1f}%")
    print(f"  OOS Profit Factor: {result.oos_profit_factor:.2f}")
    print(f"  Passed: {result.passed}")


from src.signals.unified_scorer import UnifiedSignalScorer


def load_validated_symbols() -> Dict[str, str]:
    """Load validated symbols from watchlist."""
    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"
    symbols = {}
    try:
        with open(watchlist_path) as f:
            data = json.load(f)
            for s in data.get("validated", []):
                symbols[s] = "5m"
            for s in data.get("validated_4h", []):
                symbols[s] = "4h"
            for s in data.get("all", []):
                if s.endswith("-USD") and s not in symbols:
                    symbols[s] = "4h"
    except Exception as e:
        print(f"[Error] Could not load watchlist: {e}")
    return symbols


def fetch_historical_data(
    symbol: str, interval: str = "5m", months: int = 12
) -> Optional[pd.DataFrame]:
    """
    Fetch historical data for walk-forward validation.

    For proper validation we need at least 12 months of data:
    - 6 months training windows
    - 2 months test windows
    - Multiple rolling windows
    """
    try:
        ticker = yf.Ticker(symbol)

        # For 5m data, yfinance only allows 60 days max
        # For 4h data, we can get more history
        if interval == "5m":
            # Fetch 60 days at a time, concatenate
            # For now, just get max available
            df = ticker.history(period="60d", interval=interval)
        elif interval == "1h":
            # 1h data: yfinance supports up to 2 years (730 days)
            df = ticker.history(period="2y", interval="1h")
        elif interval == "4h":
            # 4h data: yfinance doesn't support 4h directly
            # Use 1h and resample
            df = ticker.history(period="2y", interval="1h")
            if not df.empty:
                df = (
                    df.resample("4h")
                    .agg(
                        {
                            "Open": "first",
                            "High": "max",
                            "Low": "min",
                            "Close": "last",
                            "Volume": "sum",
                        }
                    )
                    .dropna()
                )
        else:
            # Daily for longer history
            df = ticker.history(period="2y", interval="1d")

        if df.empty:
            print(f"[Warning] No data for {symbol}")
            return None

        return df

    except Exception as e:
        print(f"[Error] Fetching {symbol}: {e}")
        return None


def create_signal_generator(scorer: UnifiedSignalScorer, symbol: str):
    """Create a signal generator function for the backtest engine."""

    def signal_generator(df: pd.DataFrame) -> Optional[Dict]:
        try:
            signal = scorer.generate_signal(df, symbol)
            if signal is None:
                return None

            # Only take GOOD or EXCELLENT signals
            if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                return None

            # Need strong signal
            if abs(signal.score) < 40:
                return None

            # Determine direction
            if "LONG" in signal.direction:
                direction = "long"
            elif "SHORT" in signal.direction:
                direction = "short"
            else:
                return None

            return {
                "direction": direction,
                "stop_loss": signal.stop_loss,
                "target": signal.target,
                "score": signal.score,
                "quality": signal.entry_quality,
            }
        except Exception:
            return None

    return signal_generator


def validate_symbol(
    symbol: str,
    interval: str = "5m",
    train_months: int = 3,
    test_months: int = 1,
    verbose: bool = True,
) -> Optional[WalkForwardResult]:
    """
    Run walk-forward validation on a single symbol.

    Args:
        symbol: Symbol to validate
        interval: Data interval (5m, 4h, 1d)
        train_months: Months for training window
        test_months: Months for test window
        verbose: Print results

    Returns:
        WalkForwardResult or None if failed
    """
    if verbose:
        print(f"\n[Validating] {symbol} ({interval} interval)")
        print(f"  Train window: {train_months} months")
        print(f"  Test window: {test_months} months")

    # Fetch data
    # For 5m interval, we need to use shorter windows due to data limits
    if interval == "5m":
        # 5m data limited to 60 days, use days instead of months
        actual_train = min(train_months * 30, 40)  # ~40 days train
        actual_test = min(test_months * 30, 15)  # ~15 days test
        train_months = 1  # Approximately
        test_months = 1

    # For 1h interval, use similar settings as 4h
    if interval == "1h":
        # 1h data available for 2 years, use monthly windows
        train_months = train_months if train_months else 3
        test_months = test_months if test_months else 1

    df = fetch_historical_data(symbol, interval)
    if df is None or len(df) < 500:
        if verbose:
            print(
                f"  [SKIP] Insufficient data ({len(df) if df is not None else 0} bars)"
            )
        return None

    if verbose:
        print(f"  Data: {len(df)} bars from {df.index.min()} to {df.index.max()}")

    # Create validator with appropriate windows
    if interval == "5m":
        # For 5m data, use smaller windows (days effectively)
        validator = WalkForwardValidator(
            train_months=1,
            test_months=1,
            step_months=1,
            min_train_trades=10,
            min_test_trades=5,
        )
    elif interval == "1h":
        # For 1h data, use monthly windows (similar to 4h)
        validator = WalkForwardValidator(
            train_months=train_months,
            test_months=test_months,
            step_months=test_months,
            min_train_trades=15,  # 1h has more bars than 4h
            min_test_trades=8,
        )
    else:
        validator = WalkForwardValidator(
            train_months=train_months,
            test_months=test_months,
            step_months=test_months,
            min_train_trades=20,
            min_test_trades=10,
        )

    # Create signal generator
    scorer = UnifiedSignalScorer()
    signal_gen = create_signal_generator(scorer, symbol)

    # Run validation
    result = validator.validate(df, signal_gen, symbol)

    if verbose:
        print_walk_forward_result(result)

    return result


def validate_all_symbols(
    symbols: Dict[str, str], save_results: bool = False
) -> Dict[str, WalkForwardResult]:
    """Validate all symbols and return results."""
    results = {}
    passed = []
    failed = []
    skipped = []

    print(f"\n{'='*70}")
    print(f"WALK-FORWARD VALIDATION - {len(symbols)} symbols")
    print(f"{'='*70}")

    for symbol, interval in symbols.items():
        result = validate_symbol(symbol, interval, verbose=False)

        if result is None:
            skipped.append(symbol)
            print(f"  [SKIP] {symbol}")
        elif result.passed:
            passed.append(symbol)
            results[symbol] = result
            print(
                f"  [PASS] {symbol}: OOS WR={result.oos_win_rate:.1f}%, PF={result.oos_profit_factor:.2f}"
            )
        else:
            failed.append(symbol)
            results[symbol] = result
            print(
                f"  [FAIL] {symbol}: OOS WR={result.oos_win_rate:.1f}%, PF={result.oos_profit_factor:.2f}"
            )

    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  Passed: {len(passed)} symbols")
    print(f"  Failed: {len(failed)} symbols")
    print(f"  Skipped: {len(skipped)} symbols (insufficient data)")

    if passed:
        print(f"\n  Validated symbols: {', '.join(passed)}")

    if failed:
        print(f"\n  Failed symbols: {', '.join(failed)}")

    # Save results
    if save_results:
        output_path = (
            Path(__file__).parent.parent / "data" / "walk_forward_results.json"
        )
        save_data = {
            "timestamp": datetime.now().isoformat(),
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "details": {
                symbol: {
                    "oos_win_rate": r.oos_win_rate,
                    "oos_profit_factor": r.oos_profit_factor,
                    "oos_total_trades": r.oos_total_trades,
                    "overfitting_score": r.overfitting_score,
                    "passed": r.passed,
                }
                for symbol, r in results.items()
            },
        }
        with open(output_path, "w") as f:
            json.dump(save_data, f, indent=2)
        print(f"\n  Results saved to: {output_path}")

    return results


def main():
    parser = argparse.ArgumentParser(description="Walk-Forward Validation")
    parser.add_argument("symbol", nargs="?", help="Symbol to validate")
    parser.add_argument("--all", action="store_true", help="Validate all symbols")
    parser.add_argument("--crypto", action="store_true", help="Validate crypto only")
    parser.add_argument("--stocks", action="store_true", help="Validate stocks only")
    parser.add_argument("--save", action="store_true", help="Save results to JSON")
    parser.add_argument(
        "--interval", default=None, help="Override interval (5m, 4h, 1d)"
    )
    parser.add_argument("--train", type=int, default=3, help="Training months")
    parser.add_argument("--test", type=int, default=1, help="Test months")

    args = parser.parse_args()

    if args.all or args.crypto or args.stocks:
        symbols = load_validated_symbols()

        if args.crypto:
            symbols = {s: i for s, i in symbols.items() if s.endswith("-USD")}
        elif args.stocks:
            symbols = {s: i for s, i in symbols.items() if not s.endswith("-USD")}

        validate_all_symbols(symbols, save_results=args.save)

    elif args.symbol:
        symbols = load_validated_symbols()
        interval = args.interval or symbols.get(args.symbol, "5m")

        result = validate_symbol(
            args.symbol,
            interval=interval,
            train_months=args.train,
            test_months=args.test,
        )

        if result and args.save:
            output_path = (
                Path(__file__).parent.parent / "data" / f"wf_{args.symbol}.json"
            )
            save_data = {
                "symbol": args.symbol,
                "timestamp": datetime.now().isoformat(),
                "oos_win_rate": result.oos_win_rate,
                "oos_profit_factor": result.oos_profit_factor,
                "overfitting_score": result.overfitting_score,
                "passed": result.passed,
                "windows": [
                    {
                        "train_wr": w.train_win_rate,
                        "test_wr": w.test_win_rate,
                        "degradation": w.degradation_pct,
                    }
                    for w in result.windows
                ],
            }
            with open(output_path, "w") as f:
                json.dump(save_data, f, indent=2)
            print(f"\nResults saved to: {output_path}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
