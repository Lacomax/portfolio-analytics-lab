#!/usr/bin/env python3
"""
Per-Symbol Performance Analysis
================================
Analyzes each symbol individually to see if different parameters are needed.

Usage:
    python symbol_analysis.py
"""

import sys
from datetime import datetime
from pathlib import Path

try:
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

SYMBOLS = ['ARQQ', 'LAZR', 'FCEL', 'WKHS']


def analyze_symbol(symbol, days=60, min_score=45):
    """Analyze a single symbol's performance."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = {
        'long': {'wins': 0, 'losses': 0, 'pnl': []},
        'short': {'wins': 0, 'losses': 0, 'pnl': []},
    }

    try:
        df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
        if df is None or len(df) < 150:
            return None

        close_col = 'close' if 'close' in df.columns else 'Close'

        for i in range(100, len(df) - 20):
            subset = df.iloc[:i+1]
            signal = scorer.generate_signal(subset, symbol)

            if abs(signal.score) < min_score:
                continue

            is_long = signal.score > 0
            direction = 'long' if is_long else 'short'

            entry_price = df[close_col].iloc[i]
            future_prices = df[close_col].iloc[i+1:i+16]

            if len(future_prices) < 15:
                continue

            high_since = entry_price
            low_since = entry_price
            exit_price = entry_price
            pnl = 0

            for j, price in enumerate(future_prices):
                if j >= 15:
                    exit_price = price
                    break

                if price > high_since:
                    high_since = price
                if price < low_since:
                    low_since = price

                if is_long:
                    pnl = (price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - price) / entry_price * 100

                if pnl <= -5.0:
                    exit_price = price
                    break

                if pnl >= 1.0:
                    if is_long:
                        trail_level = high_since * (1 - 1.0 / 100)
                        if price <= trail_level:
                            exit_price = price
                            break
                    else:
                        trail_level = low_since * (1 + 1.0 / 100)
                        if price >= trail_level:
                            exit_price = price
                            break

            if is_long:
                pnl = (exit_price - entry_price) / entry_price * 100
            else:
                pnl = (entry_price - exit_price) / entry_price * 100

            pnl -= 0.12

            if pnl > 0:
                results[direction]['wins'] += 1
            else:
                results[direction]['losses'] += 1
            results[direction]['pnl'].append(pnl)

    except Exception as e:
        print(f"Error: {e}")
        return None

    # Calculate metrics
    metrics = {}
    for direction in ['long', 'short']:
        total = results[direction]['wins'] + results[direction]['losses']
        if total > 0:
            win_rate = results[direction]['wins'] / total * 100
            avg_pnl = np.mean(results[direction]['pnl'])
            total_pnl = sum(results[direction]['pnl'])

            gross_profit = sum(p for p in results[direction]['pnl'] if p > 0)
            gross_loss = abs(sum(p for p in results[direction]['pnl'] if p < 0))
            pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

            metrics[direction] = {
                'trades': total,
                'win_rate': win_rate,
                'profit_factor': pf,
                'avg_pnl': avg_pnl,
                'total_pnl': total_pnl,
            }
        else:
            metrics[direction] = None

    return metrics


def main():
    print(f"\n{'='*80}")
    print(f"PER-SYMBOL ANALYSIS - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}\n")

    all_results = {}

    for symbol in SYMBOLS:
        print(f"Analyzing {symbol}...", flush=True)
        metrics = analyze_symbol(symbol, days=60, min_score=45)
        if metrics:
            all_results[symbol] = metrics

    # Print results
    print(f"\n{'='*80}")
    print("LONG TRADES BY SYMBOL")
    print(f"{'='*80}")
    print(f"{'Symbol':<8} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10} {'Total P&L':>12}")
    print("-" * 80)

    for symbol in SYMBOLS:
        if symbol in all_results and all_results[symbol].get('long'):
            m = all_results[symbol]['long']
            indicator = " ★" if m['profit_factor'] >= 1.0 else " ✗"
            print(f"{symbol:<8} {m['trades']:>8} {m['win_rate']:>9.1f}% {m['profit_factor']:>7.2f} {m['avg_pnl']:>9.2f}% {m['total_pnl']:>11.1f}%{indicator}")

    print(f"\n{'='*80}")
    print("SHORT TRADES BY SYMBOL")
    print(f"{'='*80}")
    print(f"{'Symbol':<8} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10} {'Total P&L':>12}")
    print("-" * 80)

    for symbol in SYMBOLS:
        if symbol in all_results and all_results[symbol].get('short'):
            m = all_results[symbol]['short']
            indicator = " ★" if m['profit_factor'] >= 1.2 else ""
            print(f"{symbol:<8} {m['trades']:>8} {m['win_rate']:>9.1f}% {m['profit_factor']:>7.2f} {m['avg_pnl']:>9.2f}% {m['total_pnl']:>11.1f}%{indicator}")

    # Recommendations
    print(f"\n{'='*80}")
    print("RECOMMENDATIONS BY SYMBOL")
    print(f"{'='*80}")

    for symbol in SYMBOLS:
        if symbol not in all_results:
            continue

        long_m = all_results[symbol].get('long')
        short_m = all_results[symbol].get('short')

        long_pf = long_m['profit_factor'] if long_m else 0
        short_pf = short_m['profit_factor'] if short_m else 0

        if short_pf > 1.2 and long_pf < 0.95:
            rec = "SHORT-ONLY (longs lose money)"
        elif short_pf > long_pf * 1.2:
            rec = "SHORT BIAS"
        elif long_pf > short_pf * 1.2:
            rec = "LONG BIAS"
        elif long_pf >= 1.0 and short_pf >= 1.0:
            rec = "BIDIRECTIONAL"
        else:
            rec = "AVOID"

        print(f"{symbol}: {rec}")
        if long_m:
            print(f"  Long PF: {long_pf:.2f}")
        if short_m:
            print(f"  Short PF: {short_pf:.2f}")
        print()

    print(f"{'='*80}")


if __name__ == "__main__":
    main()
