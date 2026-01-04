#!/usr/bin/env python3
"""
Ultimate Portfolio Test
========================
Tests the best portfolio discovered with all optimizations:

- QUBT: SHORT_ONLY (PF 1.90)
- WKHS: BIDIRECTIONAL (PF 1.85/1.62)
- ARQQ: SHORT_ONLY (PF 1.34)
- LAZR: SHORT_ONLY (PF 1.25)

All optimized parameters applied.

Usage:
    python ultimate_portfolio.py
    python ultimate_portfolio.py --days 90      # Longer test
    python ultimate_portfolio.py --compare      # Compare to old portfolio
"""

import argparse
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

# ULTIMATE Portfolio
ULTIMATE_PORTFOLIO = {
    'QUBT': 'SHORT_ONLY',    # PF 1.90 - BEST!
    'WKHS': 'BIDIRECTIONAL', # Only good for longs
    'ARQQ': 'SHORT_ONLY',    # PF 1.34
    'LAZR': 'SHORT_ONLY',    # PF 1.25
}

# OLD Portfolio for comparison
OLD_PORTFOLIO = {
    'ARQQ': 'BIDIRECTIONAL',
    'LAZR': 'BIDIRECTIONAL',
    'FCEL': 'BIDIRECTIONAL',
    'WKHS': 'BIDIRECTIONAL',
}

# Optimized parameters
PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}


def calculate_adx(df, period=14):
    """Calculate ADX."""
    high_col = 'high' if 'high' in df.columns else 'High'
    low_col = 'low' if 'low' in df.columns else 'Low'
    close_col = 'close' if 'close' in df.columns else 'Close'

    high = df[high_col]
    low = df[low_col]
    close = df[close_col]

    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    up_move = high - high.shift(1)
    down_move = low.shift(1) - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)

    atr = tr.rolling(window=period).mean()
    plus_di = 100 * pd.Series(plus_dm).rolling(window=period).mean() / atr
    minus_di = 100 * pd.Series(minus_dm).rolling(window=period).mean() / atr

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    return dx.rolling(window=period).mean()


def get_regime(adx_value, prices, lookback=20):
    """Get market regime."""
    if pd.isna(adx_value):
        adx_regime = 'CHOPPY'
    elif adx_value >= 40:
        adx_regime = 'STRONG_TREND'
    elif adx_value >= 25:
        adx_regime = 'TRENDING'
    elif adx_value >= 15:
        adx_regime = 'CHOPPY'
    else:
        adx_regime = 'RANGING'

    if len(prices) >= lookback:
        change = (prices.iloc[-1] - prices.iloc[-lookback]) / prices.iloc[-lookback] * 100
        trend = 'BULLISH' if change > 5 else ('BEARISH' if change < -5 else 'NEUTRAL')
    else:
        trend = 'NEUTRAL'

    return f"{adx_regime}_{trend}"


def run_portfolio_test(portfolio, days=60, use_regime_filter=True, use_direction_rules=True):
    """Run portfolio backtest."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    all_trades = []
    skipped = 0

    for symbol, direction_rule in portfolio.items():
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'
            adx = calculate_adx(df)

            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < PARAMS['min_score']:
                    continue

                is_long = signal.score > 0

                # Direction rule filter
                if use_direction_rules:
                    if direction_rule == 'SHORT_ONLY' and is_long:
                        skipped += 1
                        continue

                # Regime filter
                if use_regime_filter:
                    current_adx = adx.iloc[i] if i < len(adx) else 20
                    prices = df[close_col].iloc[:i+1]
                    regime = get_regime(current_adx, prices)

                    if 'BULLISH' in regime or 'RANGING' in regime:
                        skipped += 1
                        continue

                entry_price = df[close_col].iloc[i]
                future_prices = df[close_col].iloc[i+1:i+PARAMS['max_bars']+5]

                if len(future_prices) < PARAMS['max_bars']:
                    continue

                # Simulate trade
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

                all_trades.append({
                    'symbol': symbol,
                    'direction': 'LONG' if is_long else 'SHORT',
                    'pnl': pnl,
                    'is_win': pnl > 0,
                })

        except Exception:
            continue

    if not all_trades:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    total_pnl = sum(t['pnl'] for t in all_trades)

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'trades': total,
        'skipped': skipped,
        'win_rate': wins / total * 100,
        'profit_factor': pf,
        'total_pnl': total_pnl,
        'avg_pnl': np.mean([t['pnl'] for t in all_trades]),
        'all_trades': all_trades,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=60)
    parser.add_argument('--compare', action='store_true')
    args = parser.parse_args()

    print(f"\n{'='*70}")
    print(f"ULTIMATE PORTFOLIO TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}\n")

    if args.compare:
        print("Testing OLD portfolio (ARQQ, LAZR, FCEL, WKHS - bidirectional)...")
        old_result = run_portfolio_test(OLD_PORTFOLIO, days=args.days,
                                        use_regime_filter=False, use_direction_rules=False)

        print("Testing ULTIMATE portfolio (QUBT, WKHS, ARQQ, LAZR - direction-specific)...")
        new_result = run_portfolio_test(ULTIMATE_PORTFOLIO, days=args.days)

        print(f"\n{'='*70}")
        print("COMPARISON")
        print(f"{'='*70}")
        print(f"{'Metric':<20} {'OLD Portfolio':>18} {'ULTIMATE Portfolio':>18}")
        print("-" * 70)

        if old_result and new_result:
            print(f"{'Trades':<20} {old_result['trades']:>18} {new_result['trades']:>18}")
            print(f"{'Win Rate':<20} {old_result['win_rate']:>17.1f}% {new_result['win_rate']:>17.1f}%")
            print(f"{'Profit Factor':<20} {old_result['profit_factor']:>18.2f} {new_result['profit_factor']:>18.2f}")
            print(f"{'Total P&L':<20} {old_result['total_pnl']:>17.1f}% {new_result['total_pnl']:>17.1f}%")
            print(f"{'Avg P&L/Trade':<20} {old_result['avg_pnl']:>17.2f}% {new_result['avg_pnl']:>17.2f}%")

            pf_imp = new_result['profit_factor'] - old_result['profit_factor']
            pnl_imp = new_result['total_pnl'] - old_result['total_pnl']

            print(f"\n{'='*70}")
            print(f"IMPROVEMENT: PF {pf_imp:+.2f}, P&L {pnl_imp:+.1f}%")
            print(f"{'='*70}")

    else:
        print(f"Portfolio: {', '.join(ULTIMATE_PORTFOLIO.keys())}")
        print(f"Days: {args.days}")
        print(f"Direction Rules:")
        for sym, rule in ULTIMATE_PORTFOLIO.items():
            print(f"  {sym}: {rule}")
        print()

        result = run_portfolio_test(ULTIMATE_PORTFOLIO, days=args.days)

        if result:
            print(f"\n{'='*70}")
            print("RESULTS")
            print(f"{'='*70}")
            print(f"Total Trades: {result['trades']}")
            print(f"Skipped: {result['skipped']}")
            print(f"Win Rate: {result['win_rate']:.1f}%")
            print(f"Profit Factor: {result['profit_factor']:.2f}")
            print(f"Total P&L: {result['total_pnl']:.1f}%")
            print(f"Avg P&L/Trade: {result['avg_pnl']:.2f}%")

            # By symbol
            print(f"\n{'='*70}")
            print("BY SYMBOL")
            print(f"{'='*70}")
            for symbol in ULTIMATE_PORTFOLIO.keys():
                sym_trades = [t for t in result['all_trades'] if t['symbol'] == symbol]
                if sym_trades:
                    sym_wins = sum(1 for t in sym_trades if t['is_win'])
                    sym_pnl = sum(t['pnl'] for t in sym_trades)
                    print(f"{symbol}: {len(sym_trades)} trades, {sym_wins/len(sym_trades)*100:.1f}% WR, {sym_pnl:.1f}% P&L")

            print(f"\n{'='*70}")


if __name__ == "__main__":
    main()
