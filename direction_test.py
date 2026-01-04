#!/usr/bin/env python3
"""
Direction Bias Analyzer
========================
Tests if long or short trades perform better with this strategy.

Usage:
    python direction_test.py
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


def analyze_direction(symbols, days=60, min_score=45):
    """Analyze performance by direction."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    long_trades = {'wins': 0, 'losses': 0, 'pnl': []}
    short_trades = {'wins': 0, 'losses': 0, 'pnl': []}

    for symbol in symbols:
        print(f"Processing {symbol}...", flush=True)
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

                entry_price = df[close_col].iloc[i]
                is_long = signal.score > 0
                future_prices = df[close_col].iloc[i+1:i+21]

                if len(future_prices) < 15:
                    continue

                # Simulate exit with optimized parameters
                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                pnl = 0

                for j, price in enumerate(future_prices):
                    if j >= 15:  # Optimized max bars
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

                    # Stop loss (5%)
                    if pnl <= -5.0:
                        exit_price = price
                        break

                    # Trail stop (1.0%)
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

                # Final P&L
                if is_long:
                    pnl = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - exit_price) / entry_price * 100

                pnl -= 0.12

                if is_long:
                    if pnl > 0:
                        long_trades['wins'] += 1
                    else:
                        long_trades['losses'] += 1
                    long_trades['pnl'].append(pnl)
                else:
                    if pnl > 0:
                        short_trades['wins'] += 1
                    else:
                        short_trades['losses'] += 1
                    short_trades['pnl'].append(pnl)

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Calculate results
    print(f"\n{'='*70}")
    print("DIRECTION BIAS ANALYSIS")
    print(f"{'='*70}\n")

    for name, trades in [("LONG", long_trades), ("SHORT", short_trades)]:
        total = trades['wins'] + trades['losses']
        if total == 0:
            print(f"{name}: No trades")
            continue

        win_rate = trades['wins'] / total * 100
        avg_pnl = np.mean(trades['pnl'])
        total_pnl = sum(trades['pnl'])

        gross_profit = sum(p for p in trades['pnl'] if p > 0)
        gross_loss = abs(sum(p for p in trades['pnl'] if p < 0))
        pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        print(f"{name} TRADES:")
        print(f"  Total: {total}")
        print(f"  Win Rate: {win_rate:.1f}%")
        print(f"  Profit Factor: {pf:.2f}")
        print(f"  Average P&L: {avg_pnl:.2f}%")
        print(f"  Total P&L: {total_pnl:.1f}%")
        print()

    # Recommendation
    print(f"{'='*70}")
    print("RECOMMENDATION")
    print(f"{'='*70}")

    long_total = long_trades['wins'] + long_trades['losses']
    short_total = short_trades['wins'] + short_trades['losses']

    if long_total > 0 and short_total > 0:
        long_wr = long_trades['wins'] / long_total * 100
        short_wr = short_trades['wins'] / short_total * 100

        long_pf = sum(p for p in long_trades['pnl'] if p > 0) / abs(sum(p for p in long_trades['pnl'] if p < 0)) if any(p < 0 for p in long_trades['pnl']) else float('inf')
        short_pf = sum(p for p in short_trades['pnl'] if p > 0) / abs(sum(p for p in short_trades['pnl'] if p < 0)) if any(p < 0 for p in short_trades['pnl']) else float('inf')

        if short_pf > long_pf * 1.1:
            print(">>> SHORTS outperform LONGS - consider shorting bias")
        elif long_pf > short_pf * 1.1:
            print(">>> LONGS outperform SHORTS - consider long bias")
        else:
            print(">>> Bidirectional trading is optimal - no direction bias")

    print(f"\n{'='*70}")


def main():
    print(f"\n{'='*70}")
    print(f"DIRECTION BIAS TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}\n")

    analyze_direction(SYMBOLS, days=60, min_score=45)


if __name__ == "__main__":
    main()
