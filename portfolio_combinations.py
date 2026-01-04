#!/usr/bin/env python3
"""
Portfolio Combinations Test
============================
Tests different portfolio combinations to find the optimal mix.

Usage:
    python portfolio_combinations.py
"""

import sys
from datetime import datetime
from pathlib import Path
from itertools import combinations

try:
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# Best symbols ranked by short performance
BEST_SHORT_SYMBOLS = ['QUBT', 'WKHS', 'ARQQ', 'LAZR', 'OPEN', 'IONQ', 'RIOT']

# Direction rules (from symbol_analysis.py)
DIRECTION_RULES = {
    'QUBT': 'SHORT_ONLY',
    'WKHS': 'BIDIRECTIONAL',
    'ARQQ': 'SHORT_ONLY',
    'LAZR': 'SHORT_ONLY',
    'OPEN': 'SHORT_ONLY',
    'IONQ': 'SHORT_ONLY',
    'RIOT': 'SHORT_ONLY',
}

PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}


def test_portfolio(symbols, days=60):
    """Test a portfolio combination."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    all_trades = []

    for symbol in symbols:
        direction_rule = DIRECTION_RULES.get(symbol, 'SHORT_ONLY')

        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < PARAMS['min_score']:
                    continue

                is_long = signal.score > 0

                # Direction filter
                if direction_rule == 'SHORT_ONLY' and is_long:
                    continue

                entry_price = df[close_col].iloc[i]
                future_prices = df[close_col].iloc[i+1:i+PARAMS['max_bars']+5]

                if len(future_prices) < PARAMS['max_bars']:
                    continue

                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price

                for j, price in enumerate(future_prices):
                    if j >= PARAMS['max_bars']:
                        exit_price = price
                        break

                    if price > high_since:
                        high_since = price
                    if price < low_since:
                        low_since = price

                    pnl = ((price - entry_price) / entry_price * 100) if is_long else \
                          ((entry_price - price) / entry_price * 100)

                    if pnl <= -PARAMS['stop_loss']:
                        exit_price = price
                        break

                    if pnl >= PARAMS['trail_pct']:
                        if is_long:
                            if price <= high_since * (1 - PARAMS['trail_pct'] / 100):
                                exit_price = price
                                break
                        else:
                            if price >= low_since * (1 + PARAMS['trail_pct'] / 100):
                                exit_price = price
                                break

                pnl = ((exit_price - entry_price) / entry_price * 100) if is_long else \
                      ((entry_price - exit_price) / entry_price * 100)
                pnl -= 0.12

                all_trades.append(pnl)

        except Exception:
            continue

    if len(all_trades) < 50:
        return None

    wins = sum(1 for p in all_trades if p > 0)
    total_pnl = sum(all_trades)

    gross_profit = sum(p for p in all_trades if p > 0)
    gross_loss = abs(sum(p for p in all_trades if p < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else 0

    return {
        'symbols': symbols,
        'trades': len(all_trades),
        'win_rate': wins / len(all_trades) * 100,
        'profit_factor': pf,
        'total_pnl': total_pnl,
        'avg_pnl': np.mean(all_trades),
    }


def main():
    print(f"\n{'='*80}")
    print(f"PORTFOLIO COMBINATIONS TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}\n")

    results = []

    # Test portfolios of size 3, 4, 5
    for size in [3, 4, 5]:
        print(f"\nTesting portfolios of size {size}...")

        for combo in combinations(BEST_SHORT_SYMBOLS, size):
            symbols = list(combo)
            result = test_portfolio(symbols, days=60)
            if result:
                results.append(result)
                print(f"  {'+'.join(symbols)}: PF {result['profit_factor']:.2f}, {result['total_pnl']:.0f}%")

    # Sort by profit factor
    results.sort(key=lambda x: x['profit_factor'], reverse=True)

    print(f"\n{'='*80}")
    print("TOP 10 PORTFOLIOS BY PROFIT FACTOR")
    print(f"{'='*80}")
    print(f"{'Rank':<5} {'Symbols':<35} {'Trades':>8} {'WR':>8} {'PF':>8} {'P&L':>10}")
    print("-" * 80)

    for i, r in enumerate(results[:10], 1):
        symbols_str = '+'.join(r['symbols'])[:33]
        indicator = " ★" if r['profit_factor'] >= 1.6 else ""
        print(f"{i:<5} {symbols_str:<35} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>9.0f}%{indicator}")

    # Best by total P&L
    results.sort(key=lambda x: x['total_pnl'], reverse=True)

    print(f"\n{'='*80}")
    print("TOP 10 PORTFOLIOS BY TOTAL P&L")
    print(f"{'='*80}")
    print(f"{'Rank':<5} {'Symbols':<35} {'Trades':>8} {'WR':>8} {'PF':>8} {'P&L':>10}")
    print("-" * 80)

    for i, r in enumerate(results[:10], 1):
        symbols_str = '+'.join(r['symbols'])[:33]
        indicator = " ★" if r['total_pnl'] >= 2000 else ""
        print(f"{i:<5} {symbols_str:<35} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>9.0f}%{indicator}")

    print(f"\n{'='*80}")


if __name__ == "__main__":
    main()
