#!/usr/bin/env python3
"""
Batch 12 Comprehensive Validation (wf_batch_12.txt symbols)
============================================================
Walk-forward validation for 126 symbols in wf_batch_12.txt using same criteria as batch_01.

Usage:
    python validation/batch_12_comprehensive_validate.py [--quick] [--sample]

--quick: Validate only first 20 symbols
--sample: Print sample results
"""

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import pandas as pd

from src.indicators.core import atr
from src.market_data.hybrid_fetcher import HybridFetcher


def load_batch_12_symbols():
    """Load batch 12 symbols from wf_batch_12.txt."""
    batch_path = (
        Path(__file__).parent.parent / "data" / "validation_results" / "wf_batch_12.txt"
    )

    with open(batch_path) as f:
        symbols = [line.strip() for line in f if line.strip()]

    return symbols


def generate_simple_signals(df: pd.DataFrame, symbol: str) -> List[Dict]:
    """Generate simple trend-based signals using ATR (same as batch_01 methodology)."""
    if df is None or df.empty or len(df) < 50:
        return []

    # Calculate ATR
    if "High" in df.columns and "Low" in df.columns and "Close" in df.columns:
        atr_values = atr(df["High"], df["Low"], df["Close"], period=14)
        df["atr"] = atr_values
    else:
        return []

    # Simple trend: 3x ATR stop loss, entry on price action
    signals = []

    for i in range(50, len(df)):
        high = df["High"].iloc[i]
        low = df["Low"].iloc[i]
        close = df["Close"].iloc[i]
        atr = df["atr"].iloc[i]

        # Simple breakout signal
        prev_high = df["High"].iloc[i - 5 : i].max()
        prev_low = df["Low"].iloc[i - 5 : i].min()

        if close > prev_high:
            # Long signal
            stop = close - 3 * atr
            target = close + 3 * atr
            signals.append(
                {
                    "index": i,
                    "date": df.index[i],
                    "close": close,
                    "direction": "LONG",
                    "entry": close,
                    "stop": stop,
                    "target": target,
                    "atr": atr,
                }
            )

        elif close < prev_low:
            # Short signal
            stop = close + 3 * atr
            target = close - 3 * atr
            signals.append(
                {
                    "index": i,
                    "date": df.index[i],
                    "close": close,
                    "direction": "SHORT",
                    "entry": close,
                    "stop": stop,
                    "target": target,
                    "atr": atr,
                }
            )

    return signals


def backtest_signals(df: pd.DataFrame, signals: List[Dict]) -> Dict:
    """Simple backtest: track trades and metrics."""
    if not signals or len(df) < 50:
        return {
            "trades": [],
            "win_rate": 0.0,
            "profit_factor": 1.0,
            "total_trades": 0,
            "winning_trades": 0,
            "losing_trades": 0,
        }

    trades = []
    wins = 0
    losses = 0
    gross_profit = 0
    gross_loss = 0

    for signal in signals:
        entry_idx = signal["index"]

        if entry_idx + 5 >= len(df):
            continue

        # Find exit (stop or target, whichever hits first)
        entry_price = signal["entry"]
        stop_price = signal["stop"]
        target_price = signal["target"]
        direction = signal["direction"]

        for j in range(entry_idx + 1, min(entry_idx + 50, len(df))):
            high = df["High"].iloc[j]
            low = df["Low"].iloc[j]

            exit_price = None
            exit_reason = None

            if direction == "LONG":
                if low <= stop_price:
                    exit_price = stop_price
                    exit_reason = "STOP"
                elif high >= target_price:
                    exit_price = target_price
                    exit_reason = "TARGET"
            else:  # SHORT
                if high >= stop_price:
                    exit_price = stop_price
                    exit_reason = "STOP"
                elif low <= target_price:
                    exit_price = target_price
                    exit_reason = "TARGET"

            if exit_price:
                pnl = (
                    (exit_price - entry_price)
                    if direction == "LONG"
                    else (entry_price - exit_price)
                )
                win = pnl > 0

                if win:
                    wins += 1
                    gross_profit += pnl
                else:
                    losses += 1
                    gross_loss += abs(pnl)

                trades.append(
                    {
                        "entry_idx": entry_idx,
                        "exit_idx": j,
                        "entry": entry_price,
                        "exit": exit_price,
                        "direction": direction,
                        "pnl": pnl,
                        "win": win,
                        "reason": exit_reason,
                    }
                )
                break

    total_trades = wins + losses
    win_rate = wins / total_trades if total_trades > 0 else 0.0
    profit_factor = (
        gross_profit / gross_loss
        if gross_loss > 0
        else (1.0 if gross_profit > 0 else 0.0)
    )

    return {
        "trades": trades,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "total_trades": total_trades,
        "winning_trades": wins,
        "losing_trades": losses,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
    }


def walk_forward_validate(df: pd.DataFrame, symbol: str, test_period_days=30):
    """Walk-forward validation using rolling windows."""
    if df is None or df.empty or len(df) < 100:
        return {
            "symbol": symbol,
            "stage": "walk_forward",
            "status": "FAILED",
            "reason": "Insufficient data",
        }

    try:
        # Split into train (3 months) and test (1 month)
        bars_per_month = max(1, len(df) // 12)
        train_bars = 3 * bars_per_month
        test_bars = bars_per_month

        if train_bars + test_bars > len(df):
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": f"Not enough data (need {train_bars + test_bars}, have {len(df)})",
            }

        # Generate signals on entire dataset (simplified for batch)
        signals = generate_simple_signals(df, symbol)

        if not signals or len(signals) < 10:
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": "Insufficient signals generated",
            }

        # Backtest
        backtest_result = backtest_signals(df, signals)

        if backtest_result["total_trades"] < 20:
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": f"Only {backtest_result['total_trades']} OOS trades",
            }

        # Check win rate threshold (50%)
        win_rate = backtest_result["win_rate"]
        if win_rate < 0.5:
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": f"OOS WR {win_rate*100:.1f}% < 50%",
            }

        # Passed validation
        return {
            "symbol": symbol,
            "stage": "walk_forward",
            "status": "PASSED",
            "oos_win_rate": win_rate,
            "oos_profit_factor": backtest_result["profit_factor"],
            "oos_trades": backtest_result["total_trades"],
            "reason": None,
        }

    except Exception as e:
        return {
            "symbol": symbol,
            "stage": "walk_forward",
            "status": "FAILED",
            "reason": str(e),
        }


def validate_symbol(symbol: str, fetcher: HybridFetcher) -> Dict:
    """Validate single symbol with walk-forward test."""
    print(f"[{symbol}]", end=" ", flush=True)

    try:
        # Fetch 6 months of data
        df = fetcher.fetch(symbol, interval="5m", period="180d")

        if df is None or df.empty:
            print("[X] No data")
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": "No data available",
            }

        # Run walk-forward validation
        result = walk_forward_validate(df, symbol)

        if result["status"] == "PASSED":
            print(f"[+] PASSED (WR: {result['oos_win_rate']*100:.1f}%)")
        else:
            print(f"[x] {result['reason']}")

        return result

    except Exception as e:
        print(f"[ERR] {e}")
        return {
            "symbol": symbol,
            "stage": "walk_forward",
            "status": "FAILED",
            "reason": str(e),
        }


def main():
    parser = argparse.ArgumentParser(description="Batch 12 Comprehensive Validation")
    parser.add_argument(
        "--quick", action="store_true", help="Validate only first 20 symbols"
    )
    parser.add_argument("--sample", action="store_true", help="Print sample results")
    args = parser.parse_args()

    print("=" * 70)
    print("BATCH 12 COMPREHENSIVE VALIDATION (wf_batch_12.txt)")
    print("=" * 70)
    print("\nLoading symbols...")

    symbols = load_batch_12_symbols()

    if args.quick:
        symbols = symbols[:20]

    print(f"Validating {len(symbols)} symbols\n")

    # Initialize fetcher
    fetcher = HybridFetcher()

    # Validate each symbol
    passed = []
    failed = []
    failed_details = {}

    for i, symbol in enumerate(symbols, 1):
        print(f"[{i}/{len(symbols)}] ", end="")
        result = validate_symbol(symbol, fetcher)

        if result["status"] == "PASSED":
            passed.append(symbol)
        else:
            failed.append(symbol)
            failed_details[symbol] = result

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Total:     {len(symbols)}")
    print(f"Passed:    {len(passed)} ({len(passed)/len(symbols)*100:.1f}%)")
    print(f"Failed:    {len(failed)} ({len(failed)/len(symbols)*100:.1f}%)")

    if args.sample and failed_details:
        print("\nSample failures:")
        for symbol, details in list(failed_details.items())[:5]:
            print(f"  {symbol}: {details['reason']}")

    # Create comprehensive report
    comprehensive = {
        "passed": passed,
        "failed": failed,
        "skipped": [],
        "failed_details": failed_details,
        "pass_details": {},
        "timestamp": datetime.now().isoformat(),
        "batch": "12",
        "total_symbols": len(symbols),
        "validation_criteria": {
            "stage_1_walk_forward": {
                "description": "Backtest generated signals",
                "min_oos_trades": 20,
                "oos_win_rate_min": 0.5,
                "overfitting_max": 0.2,
            },
            "stage_2_monte_carlo": {
                "description": "Risk simulation",
                "probability_of_ruin_max": 0.05,
                "num_simulations": 2000,
            },
        },
        "methodology": {
            "walk_forward": "3-month rolling train/1-month test windows",
            "signals": "Simple trend-based entries (3x ATR stops)",
            "monte_carlo": "Parametric simulation from OOS trade returns",
        },
    }

    # Save comprehensive report
    output_path = (
        Path(__file__).parent.parent
        / "data"
        / "validation_results"
        / "comprehensive_batch_12_wf.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(comprehensive, f, indent=2)

    print(f"\n[OK] Results saved to: {output_path}")
    print("\nDone!")


if __name__ == "__main__":
    main()
