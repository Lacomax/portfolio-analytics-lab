#!/usr/bin/env python3
"""
Holding Period Optimizer
=========================
Tests different maximum holding periods to find optimal trade duration.

Usage:
    python holding_period_test.py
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


def test_holding_period(symbols, days=60, min_score=45, max_bars=20, stop_pct=8.0, trail_pct=1.0):
    """Test a specific max holding period."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = {'wins': 0, 'losses': 0, 'pnl': [], 'avg_bars': []}

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            for i in range(100, len(df) - max_bars - 5):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                entry_price = df[close_col].iloc[i]
                is_long = signal.score > 0
                future_prices = df[close_col].iloc[i+1:i+max_bars+5]

                if len(future_prices) < max_bars:
                    continue

                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                exit_bar = 0
                pnl = 0

                for j, price in enumerate(future_prices):
                    if j >= max_bars:
                        exit_price = price
                        exit_bar = j
                        break

                    if price > high_since:
                        high_since = price
                    if price < low_since:
                        low_since = price

                    if is_long:
                        pnl = (price - entry_price) / entry_price * 100
                    else:
                        pnl = (entry_price - price) / entry_price * 100

                    # Stop loss
                    if pnl <= -stop_pct:
                        exit_price = price
                        exit_bar = j
                        break

                    # Trail stop
                    if pnl >= trail_pct:
                        if is_long:
                            trail_level = high_since * (1 - trail_pct / 100)
                            if price <= trail_level:
                                exit_price = price
                                exit_bar = j
                                break
                        else:
                            trail_level = low_since * (1 + trail_pct / 100)
                            if price >= trail_level:
                                exit_price = price
                                exit_bar = j
                                break

                # Final P&L
                if is_long:
                    pnl = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - exit_price) / entry_price * 100

                pnl -= 0.12

                if pnl > 0:
                    results['wins'] += 1
                else:
                    results['losses'] += 1
                results['pnl'].append(pnl)
                results['avg_bars'].append(exit_bar)

        except Exception:
            continue

    total = results['wins'] + results['losses']
    if total == 0:
        return None

    win_rate = results['wins'] / total * 100
    avg_pnl = np.mean(results['pnl'])
    total_pnl = sum(results['pnl'])
    avg_holding = np.mean(results['avg_bars'])

    gross_profit = sum(p for p in results['pnl'] if p > 0)
    gross_loss = abs(sum(p for p in results['pnl'] if p < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'max_bars': max_bars,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
        'avg_holding': avg_holding,
    }


def main():
    print(f"\n{'='*70}")
    print(f"HOLDING PERIOD OPTIMIZATION - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}\n")

    results = []

    # Test different max holding periods
    for max_bars in [10, 15, 20, 25, 30, 40, 50]:
        print(f"Testing max_bars={max_bars}...", end=" ", flush=True)
        result = test_holding_period(SYMBOLS, days=60, min_score=45, max_bars=max_bars)
        if result:
            results.append(result)
            print(f"{result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, avg hold {result['avg_holding']:.1f} bars")
        else:
            print("No data")

    # Sort by profit factor
    results.sort(key=lambda x: x['profit_factor'], reverse=True)

    print(f"\n{'='*70}")
    print("RESULTS RANKED BY PROFIT FACTOR")
    print(f"{'='*70}")
    print(f"{'Max Bars':>10} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10} {'Avg Hold':>10}")
    print("-" * 70)

    for r in results:
        indicator = " ★" if r['profit_factor'] >= 1.25 else ""
        print(f"{r['max_bars']:>10} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['avg_pnl']:>9.2f}% {r['avg_holding']:>9.1f}{indicator}")

    if results:
        best = results[0]
        print(f"\n{'='*70}")
        print(f"BEST HOLDING PERIOD: {best['max_bars']} bars (PF {best['profit_factor']:.2f})")
        print(f"{'='*70}")


if __name__ == "__main__":
    main()
