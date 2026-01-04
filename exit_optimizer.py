#!/usr/bin/env python3
"""
Exit Strategy Optimizer
========================
Tests different exit strategies to find optimal profit-taking rules.

Tests:
1. Fixed targets (1%, 2%, 3%, 5%, 8%)
2. Trailing stops (0.2%, 0.25%, 0.3%, 0.5%)
3. Time stops (10, 15, 20, 30 bars)
4. Combined strategies

Usage:
    python exit_optimizer.py                # Test all strategies
    python exit_optimizer.py --quick        # Quick mode (fewer symbols)
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from collections import defaultdict

try:
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# Symbols to test
VALIDATED_SYMBOLS = ['IONQ', 'ARQQ', 'LAZR', 'FCEL', 'WKHS']  # Diversified subset


def simulate_exit(entry_price, future_prices, is_long, target_pct=None, trail_pct=None,
                  max_bars=20, stop_pct=8.0):
    """
    Simulate trade exit with given strategy.
    Returns: (exit_price, exit_bar, exit_reason, pnl)
    """
    high_since_entry = entry_price
    low_since_entry = entry_price
    trail_stop = None

    for i, price in enumerate(future_prices):
        if i >= max_bars:
            # Time stop
            pnl = ((price - entry_price) / entry_price * 100) if is_long else \
                  ((entry_price - price) / entry_price * 100)
            return price, i, 'TIME', pnl

        # Update high/low
        if price > high_since_entry:
            high_since_entry = price
        if price < low_since_entry:
            low_since_entry = price

        # Calculate current P&L
        if is_long:
            pnl = (price - entry_price) / entry_price * 100
        else:
            pnl = (entry_price - price) / entry_price * 100

        # Check fixed target
        if target_pct and pnl >= target_pct:
            return price, i, 'TARGET', pnl

        # Check stop loss
        if pnl <= -stop_pct:
            return price, i, 'STOP', pnl

        # Trailing stop logic
        if trail_pct:
            if pnl >= trail_pct:  # Only activate after minimum profit
                if is_long:
                    trail_stop = high_since_entry * (1 - trail_pct / 100)
                    if price <= trail_stop:
                        return price, i, 'TRAIL', pnl
                else:
                    trail_stop = low_since_entry * (1 + trail_pct / 100)
                    if price >= trail_stop:
                        return price, i, 'TRAIL', pnl

    # Exit at end if no other trigger
    last_price = future_prices.iloc[-1] if len(future_prices) > 0 else entry_price
    pnl = ((last_price - entry_price) / entry_price * 100) if is_long else \
          ((entry_price - last_price) / entry_price * 100)
    return last_price, len(future_prices), 'END', pnl


def test_exit_strategy(symbols, days=60, min_score=35, target_pct=None, trail_pct=None,
                       max_bars=20, stop_pct=8.0):
    """Test a specific exit strategy across symbols."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = {'wins': 0, 'losses': 0, 'pnl': [], 'exit_reasons': defaultdict(int)}

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            for i in range(100, len(df) - 50):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                entry_price = df[close_col].iloc[i]
                is_long = signal.score > 0
                future_prices = df[close_col].iloc[i+1:i+51]

                exit_price, exit_bar, exit_reason, pnl = simulate_exit(
                    entry_price, future_prices, is_long,
                    target_pct=target_pct, trail_pct=trail_pct,
                    max_bars=max_bars, stop_pct=stop_pct
                )

                # Apply transaction costs
                pnl -= 0.12

                if pnl > 0:
                    results['wins'] += 1
                else:
                    results['losses'] += 1
                results['pnl'].append(pnl)
                results['exit_reasons'][exit_reason] += 1

        except Exception as e:
            continue

    return results


def analyze_results(results, strategy_name):
    """Calculate metrics for a strategy."""
    total = results['wins'] + results['losses']
    if total == 0:
        return None

    win_rate = results['wins'] / total * 100
    avg_pnl = np.mean(results['pnl'])
    total_pnl = np.sum(results['pnl'])

    # Profit factor
    wins = [p for p in results['pnl'] if p > 0]
    losses = [p for p in results['pnl'] if p < 0]
    pf = sum(wins) / abs(sum(losses)) if losses else float('inf')

    # Sharpe-like metric
    sharpe = avg_pnl / np.std(results['pnl']) * np.sqrt(252) if np.std(results['pnl']) > 0 else 0

    return {
        'strategy': strategy_name,
        'trades': total,
        'win_rate': win_rate,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
        'profit_factor': pf,
        'sharpe': sharpe,
        'exit_reasons': dict(results['exit_reasons'])
    }


def run_optimization(symbols=None, days=60, quick=False):
    """Run exit strategy optimization."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    print(f"\n{'='*70}")
    print(f"EXIT STRATEGY OPTIMIZER - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Testing {len(symbols)} symbols over {days} days")
    print(f"{'='*70}\n")

    strategies = []

    # Test different fixed targets
    print("Testing fixed targets...")
    for target in [1.0, 2.0, 3.0, 5.0, 8.0]:
        print(f"  Target {target}%...", end=" ", flush=True)
        results = test_exit_strategy(symbols, days, target_pct=target, trail_pct=None)
        metrics = analyze_results(results, f"Target {target}%")
        if metrics:
            strategies.append(metrics)
            print(f"WR: {metrics['win_rate']:.1f}%, PF: {metrics['profit_factor']:.2f}")
        else:
            print("No data")

    # Test different trailing stops
    print("\nTesting trailing stops...")
    for trail in [0.2, 0.25, 0.3, 0.5, 1.0]:
        print(f"  Trail {trail}%...", end=" ", flush=True)
        results = test_exit_strategy(symbols, days, target_pct=None, trail_pct=trail)
        metrics = analyze_results(results, f"Trail {trail}%")
        if metrics:
            strategies.append(metrics)
            print(f"WR: {metrics['win_rate']:.1f}%, PF: {metrics['profit_factor']:.2f}")
        else:
            print("No data")

    # Test different max bars (time stops)
    print("\nTesting time stops...")
    for bars in [10, 15, 20, 30, 50]:
        print(f"  Max {bars} bars...", end=" ", flush=True)
        results = test_exit_strategy(symbols, days, max_bars=bars, trail_pct=0.25)
        metrics = analyze_results(results, f"Max {bars} bars + Trail")
        if metrics:
            strategies.append(metrics)
            print(f"WR: {metrics['win_rate']:.1f}%, PF: {metrics['profit_factor']:.2f}")
        else:
            print("No data")

    # Test combined strategies
    print("\nTesting combined strategies...")
    combos = [
        (3.0, 0.25, 20, "Target 3% + Trail 0.25% + 20 bars"),
        (5.0, 0.25, 20, "Target 5% + Trail 0.25% + 20 bars"),
        (8.0, 0.25, 30, "Target 8% + Trail 0.25% + 30 bars"),
        (5.0, 0.5, 30, "Target 5% + Trail 0.5% + 30 bars"),
    ]
    for target, trail, bars, name in combos:
        print(f"  {name}...", end=" ", flush=True)
        results = test_exit_strategy(symbols, days, target_pct=target, trail_pct=trail, max_bars=bars)
        metrics = analyze_results(results, name)
        if metrics:
            strategies.append(metrics)
            print(f"WR: {metrics['win_rate']:.1f}%, PF: {metrics['profit_factor']:.2f}")
        else:
            print("No data")

    # Sort by profit factor
    strategies.sort(key=lambda x: x['profit_factor'], reverse=True)

    # Print results
    print(f"\n{'='*70}")
    print("RESULTS RANKED BY PROFIT FACTOR")
    print(f"{'='*70}")
    print(f"{'Strategy':<35} {'Trades':>8} {'WR':>8} {'Avg P&L':>10} {'PF':>8}")
    print("-" * 70)

    for s in strategies[:15]:
        indicator = " ★" if s['profit_factor'] >= 1.5 else ""
        print(f"{s['strategy']:<35} {s['trades']:>8} {s['win_rate']:>7.1f}% {s['avg_pnl']:>9.2f}% {s['profit_factor']:>7.2f}{indicator}")

    # Best strategy
    if strategies:
        best = strategies[0]
        print(f"\n{'='*70}")
        print("BEST EXIT STRATEGY")
        print(f"{'='*70}")
        print(f"\nStrategy: {best['strategy']}")
        print(f"Win Rate: {best['win_rate']:.1f}%")
        print(f"Profit Factor: {best['profit_factor']:.2f}")
        print(f"Average P&L: {best['avg_pnl']:.2f}%")
        print(f"Total Trades: {best['trades']}")

        if best['exit_reasons']:
            print(f"\nExit Reasons:")
            for reason, count in sorted(best['exit_reasons'].items(), key=lambda x: -x[1]):
                pct = count / best['trades'] * 100
                print(f"  {reason}: {count} ({pct:.1f}%)")

    print(f"\n{'='*70}")

    return strategies


def main():
    parser = argparse.ArgumentParser(
        description="Optimize exit strategies for trading",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--quick', '-q',
        action='store_true',
        help='Quick mode (fewer symbols)'
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=60,
        help='Days of data (default: 60)'
    )

    args = parser.parse_args()

    if args.quick:
        symbols = ['IONQ', 'LAZR', 'WKHS']
    else:
        symbols = VALIDATED_SYMBOLS

    run_optimization(symbols=symbols, days=args.days, quick=args.quick)


if __name__ == "__main__":
    main()
