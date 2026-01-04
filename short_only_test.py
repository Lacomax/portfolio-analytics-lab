#!/usr/bin/env python3
"""
Short-Only Mode Test
=====================
Compares short-only vs bidirectional trading.

DISCOVERY: Shorts have PF 1.37, Longs have PF 0.94 (LOSING!)
This tests if filtering to short-only improves overall performance.

Usage:
    python short_only_test.py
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


def run_backtest(symbols, days=60, min_score=45, short_only=False):
    """Run backtest with or without short-only filter."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = {'wins': 0, 'losses': 0, 'pnl': [], 'skipped': 0}

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                is_long = signal.score > 0

                # Short-only filter
                if short_only and is_long:
                    results['skipped'] += 1
                    continue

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
        'mode': 'SHORT_ONLY' if short_only else 'BIDIRECTIONAL',
        'trades': total,
        'skipped': results['skipped'],
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*70}")
    print(f"SHORT-ONLY vs BIDIRECTIONAL TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}\n")

    print("Testing BIDIRECTIONAL mode...")
    bidir = run_backtest(SYMBOLS, days=60, min_score=45, short_only=False)

    print("Testing SHORT-ONLY mode...")
    short = run_backtest(SYMBOLS, days=60, min_score=45, short_only=True)

    print(f"\n{'='*70}")
    print("COMPARISON")
    print(f"{'='*70}")
    print(f"{'Mode':<15} {'Trades':>8} {'Skipped':>10} {'Win Rate':>10} {'PF':>8} {'Total P&L':>12}")
    print("-" * 70)

    if bidir:
        print(f"{'BIDIRECTIONAL':<15} {bidir['trades']:>8} {bidir['skipped']:>10} {bidir['win_rate']:>9.1f}% {bidir['profit_factor']:>7.2f} {bidir['total_pnl']:>11.1f}%")

    if short:
        indicator = " ★" if short['profit_factor'] > (bidir['profit_factor'] if bidir else 0) else ""
        print(f"{'SHORT_ONLY':<15} {short['trades']:>8} {short['skipped']:>10} {short['win_rate']:>9.1f}% {short['profit_factor']:>7.2f} {short['total_pnl']:>11.1f}%{indicator}")

    # Calculate improvement
    if bidir and short:
        pf_imp = short['profit_factor'] - bidir['profit_factor']
        pnl_imp = short['total_pnl'] - bidir['total_pnl']

        print(f"\n{'='*70}")
        print("IMPROVEMENT (Short-Only vs Bidirectional)")
        print(f"{'='*70}")
        print(f"Profit Factor: {pf_imp:+.2f}")
        print(f"Total P&L: {pnl_imp:+.1f}%")

        if pf_imp > 0.1:
            print("\n>>> SHORT-ONLY MODE IS SIGNIFICANTLY BETTER! <<<")
            print(">>> These declining symbols should be SHORTED, not bought <<<")
        elif pf_imp > 0:
            print("\n>>> Short-only shows modest improvement <<<")
        else:
            print("\n>>> Bidirectional remains optimal <<<")

    print(f"\n{'='*70}")


if __name__ == "__main__":
    main()
