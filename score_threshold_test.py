#!/usr/bin/env python3
"""
Score Threshold Optimizer
==========================
Tests different minimum score thresholds to find the optimal entry quality.

Usage:
    python score_threshold_test.py
"""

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

SYMBOLS = ['ARQQ', 'LAZR', 'FCEL', 'WKHS']


def test_score_threshold(symbols, days=60, min_score=35, trail_pct=1.0):
    """Test a specific score threshold."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = {'wins': 0, 'losses': 0, 'pnl': []}

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            for i in range(100, len(df) - 30):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                entry_price = df[close_col].iloc[i]
                is_long = signal.score > 0
                future_prices = df[close_col].iloc[i+1:i+26]

                if len(future_prices) < 20:
                    continue

                # Simulate exit with trail stop
                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                pnl = 0

                for j, price in enumerate(future_prices):
                    if price > high_since:
                        high_since = price
                    if price < low_since:
                        low_since = price

                    if is_long:
                        pnl = (price - entry_price) / entry_price * 100
                    else:
                        pnl = (entry_price - price) / entry_price * 100

                    # Stop loss
                    if pnl <= -8.0:
                        exit_price = price
                        break

                    # Trail stop
                    if pnl >= trail_pct:
                        if is_long:
                            trail_level = high_since * (1 - trail_pct / 100)
                            if price <= trail_level:
                                exit_price = price
                                break
                        else:
                            trail_level = low_since * (1 + trail_pct / 100)
                            if price >= trail_level:
                                exit_price = price
                                break

                    # Time stop
                    if j >= 20:
                        exit_price = price
                        break

                # Calculate final P&L
                if is_long:
                    pnl = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - exit_price) / entry_price * 100

                pnl -= 0.12  # Transaction costs

                if pnl > 0:
                    results['wins'] += 1
                else:
                    results['losses'] += 1
                results['pnl'].append(pnl)

        except Exception:
            continue

    total = results['wins'] + results['losses']
    if total == 0:
        return None

    win_rate = results['wins'] / total * 100
    avg_pnl = np.mean(results['pnl'])
    total_pnl = sum(results['pnl'])

    gross_profit = sum(p for p in results['pnl'] if p > 0)
    gross_loss = abs(sum(p for p in results['pnl'] if p < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'threshold': min_score,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*70}")
    print(f"SCORE THRESHOLD OPTIMIZATION - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}\n")

    results = []

    # Test different thresholds
    for threshold in [25, 30, 35, 40, 45, 50, 55, 60]:
        print(f"Testing min_score={threshold}...", end=" ", flush=True)
        result = test_score_threshold(SYMBOLS, days=60, min_score=threshold)
        if result:
            results.append(result)
            print(f"{result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}")
        else:
            print("No data")

    # Sort by profit factor
    results.sort(key=lambda x: x['profit_factor'], reverse=True)

    print(f"\n{'='*70}")
    print("RESULTS RANKED BY PROFIT FACTOR")
    print(f"{'='*70}")
    print(f"{'Threshold':>10} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10} {'Total P&L':>12}")
    print("-" * 70)

    for r in results:
        indicator = " ★" if r['profit_factor'] >= 1.4 else ""
        print(f"{r['threshold']:>10} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['avg_pnl']:>9.2f}% {r['total_pnl']:>11.1f}%{indicator}")

    if results:
        best = results[0]
        print(f"\n{'='*70}")
        print(f"BEST THRESHOLD: {best['threshold']} (PF {best['profit_factor']:.2f})")
        print(f"{'='*70}")


if __name__ == "__main__":
    main()
