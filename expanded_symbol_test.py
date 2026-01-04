#!/usr/bin/env python3
"""
Expanded Symbol Test
=====================
Tests all validated symbols with optimal settings to find the best portfolio.

Usage:
    python expanded_symbol_test.py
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

# All validated symbols
ALL_SYMBOLS = ['IONQ', 'RGTI', 'QUBT', 'ARQQ', 'BITF', 'RIOT', 'LAZR', 'FCEL', 'WKHS', 'LCID', 'OPEN', 'QBTS']


def test_symbol(symbol, days=60, min_score=45):
    """Test a symbol with optimal parameters."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = {'long': [], 'short': []}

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
                        if price <= high_since * (1 - 1.0/100):
                            exit_price = price
                            break
                    else:
                        if price >= low_since * (1 + 1.0/100):
                            exit_price = price
                            break

            if is_long:
                pnl = (exit_price - entry_price) / entry_price * 100
            else:
                pnl = (entry_price - exit_price) / entry_price * 100

            pnl -= 0.12

            direction = 'long' if is_long else 'short'
            results[direction].append(pnl)

    except Exception:
        return None

    # Calculate metrics
    def calc_metrics(pnl_list):
        if len(pnl_list) < 10:
            return None
        wins = sum(1 for p in pnl_list if p > 0)
        total = len(pnl_list)
        win_rate = wins / total * 100
        avg_pnl = np.mean(pnl_list)
        total_pnl = sum(pnl_list)

        gp = sum(p for p in pnl_list if p > 0)
        gl = abs(sum(p for p in pnl_list if p < 0))
        pf = gp / gl if gl > 0 else float('inf')

        return {
            'trades': total,
            'win_rate': win_rate,
            'profit_factor': pf,
            'avg_pnl': avg_pnl,
            'total_pnl': total_pnl,
        }

    return {
        'long': calc_metrics(results['long']),
        'short': calc_metrics(results['short']),
    }


def main():
    print(f"\n{'='*80}")
    print(f"EXPANDED SYMBOL TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}\n")

    all_results = {}

    for symbol in ALL_SYMBOLS:
        print(f"Testing {symbol}...", end=" ", flush=True)
        metrics = test_symbol(symbol)
        if metrics:
            all_results[symbol] = metrics
            long_pf = metrics['long']['profit_factor'] if metrics['long'] else 0
            short_pf = metrics['short']['profit_factor'] if metrics['short'] else 0
            print(f"Long PF: {long_pf:.2f}, Short PF: {short_pf:.2f}")
        else:
            print("No data")

    # Rank by short performance
    print(f"\n{'='*80}")
    print("SYMBOLS RANKED BY SHORT PERFORMANCE (Best for shorting)")
    print(f"{'='*80}")
    print(f"{'Symbol':<8} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Total P&L':>12} {'Recommendation':>15}")
    print("-" * 75)

    short_ranking = []
    for symbol, metrics in all_results.items():
        if metrics['short']:
            short_ranking.append((symbol, metrics['short']))

    short_ranking.sort(key=lambda x: x[1]['profit_factor'], reverse=True)

    for symbol, m in short_ranking:
        long_pf = all_results[symbol]['long']['profit_factor'] if all_results[symbol]['long'] else 0

        if m['profit_factor'] > 1.2 and long_pf < 0.95:
            rec = "SHORT_ONLY"
        elif m['profit_factor'] > 1.2:
            rec = "SHORT_BIAS"
        elif m['profit_factor'] > 1.0:
            rec = "OK"
        else:
            rec = "AVOID"

        indicator = " ★" if m['profit_factor'] >= 1.3 else ""
        print(f"{symbol:<8} {m['trades']:>8} {m['win_rate']:>9.1f}% {m['profit_factor']:>7.2f} {m['total_pnl']:>11.1f}% {rec:>15}{indicator}")

    # Best portfolio recommendation
    print(f"\n{'='*80}")
    print("RECOMMENDED PORTFOLIO")
    print(f"{'='*80}")

    best_shorts = [s for s, m in short_ranking if m['profit_factor'] >= 1.2][:5]
    print(f"Best for SHORT trades: {', '.join(best_shorts)}")

    # Long performers
    long_ranking = []
    for symbol, metrics in all_results.items():
        if metrics['long'] and metrics['long']['profit_factor'] >= 1.0:
            long_ranking.append((symbol, metrics['long']))

    long_ranking.sort(key=lambda x: x[1]['profit_factor'], reverse=True)
    best_longs = [s for s, m in long_ranking][:3]
    print(f"Best for LONG trades: {', '.join(best_longs)}")

    print(f"\n{'='*80}")


if __name__ == "__main__":
    main()
