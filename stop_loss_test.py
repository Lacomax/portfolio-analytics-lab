#!/usr/bin/env python3
"""
Stop Loss Optimizer
====================
Tests different stop loss levels to find the optimal risk management.

Usage:
    python stop_loss_test.py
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


def test_stop_loss(symbols, days=60, min_score=45, stop_pct=8.0, trail_pct=1.0):
    """Test a specific stop loss level."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = {'wins': 0, 'losses': 0, 'pnl': [], 'stopped': 0}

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

                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                pnl = 0
                exit_reason = 'TIME'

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
                    if pnl <= -stop_pct:
                        exit_price = price
                        exit_reason = 'STOP'
                        results['stopped'] += 1
                        break

                    # Trail stop
                    if pnl >= trail_pct:
                        if is_long:
                            trail_level = high_since * (1 - trail_pct / 100)
                            if price <= trail_level:
                                exit_price = price
                                exit_reason = 'TRAIL'
                                break
                        else:
                            trail_level = low_since * (1 + trail_pct / 100)
                            if price >= trail_level:
                                exit_price = price
                                exit_reason = 'TRAIL'
                                break

                    if j >= 20:
                        exit_price = price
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

    # Calculate max drawdown
    cumulative = np.cumsum(results['pnl'])
    rolling_max = np.maximum.accumulate(cumulative)
    drawdowns = rolling_max - cumulative
    max_dd = np.max(drawdowns)

    return {
        'stop_pct': stop_pct,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
        'max_drawdown': max_dd,
        'stopped_pct': results['stopped'] / total * 100,
    }


def main():
    print(f"\n{'='*70}")
    print(f"STOP LOSS OPTIMIZATION - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}\n")

    results = []

    # Test different stop levels
    for stop in [3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 10.0, 12.0, 15.0]:
        print(f"Testing stop_loss={stop}%...", end=" ", flush=True)
        result = test_stop_loss(SYMBOLS, days=60, min_score=45, stop_pct=stop)
        if result:
            results.append(result)
            print(f"{result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['stopped_pct']:.1f}% stopped")
        else:
            print("No data")

    # Sort by profit factor
    results.sort(key=lambda x: x['profit_factor'], reverse=True)

    print(f"\n{'='*70}")
    print("RESULTS RANKED BY PROFIT FACTOR")
    print(f"{'='*70}")
    print(f"{'Stop %':>8} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10} {'Max DD':>10} {'Stopped':>10}")
    print("-" * 75)

    for r in results:
        indicator = " ★" if r['profit_factor'] >= 1.25 else ""
        print(f"{r['stop_pct']:>7.1f}% {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['avg_pnl']:>9.2f}% {r['max_drawdown']:>9.1f}% {r['stopped_pct']:>9.1f}%{indicator}")

    if results:
        best = results[0]
        print(f"\n{'='*70}")
        print(f"BEST STOP LOSS: {best['stop_pct']}% (PF {best['profit_factor']:.2f})")
        print(f"{'='*70}")

        # Also show best risk-adjusted (PF/DD ratio)
        for r in results:
            r['risk_adj'] = r['profit_factor'] / max(r['max_drawdown'], 1)

        results.sort(key=lambda x: x['risk_adj'], reverse=True)
        best_risk = results[0]
        print(f"\nBEST RISK-ADJUSTED: {best_risk['stop_pct']}% (PF/DD = {best_risk['risk_adj']:.3f})")


if __name__ == "__main__":
    main()
