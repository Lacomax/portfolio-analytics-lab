#!/usr/bin/env python3
"""
Timeframe Optimization Test
============================
Tests different timeframes (5m, 15m, 1h) with optimized settings.

Usage:
    python timeframe_test.py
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

# Best portfolio from combinations test
PORTFOLIO = {
    'QUBT': 'SHORT_ONLY',
    'WKHS': 'BIDIRECTIONAL',
    'ARQQ': 'SHORT_ONLY',
    'LAZR': 'SHORT_ONLY',
}

TIMEFRAMES = ['5m', '15m', '1h']

# Optimal parameters
PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}


def calculate_adx(df, period: int = 14):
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
    adx = dx.rolling(window=period).mean()

    return adx


def get_regime(adx_value, prices, lookback=20):
    """Get combined regime."""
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
        if change > 5:
            trend = 'BULLISH'
        elif change < -5:
            trend = 'BEARISH'
        else:
            trend = 'NEUTRAL'
    else:
        trend = 'NEUTRAL'

    return f"{adx_regime}_{trend}"


def should_trade(regime, is_long, symbol):
    """Check if we should trade."""
    direction_rule = PORTFOLIO.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False

    if 'BULLISH' in regime:
        return False
    if 'RANGING' in regime:
        return False

    return True


def test_timeframe(timeframe, days=60):
    """Test a single timeframe."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    all_trades = []

    for symbol, direction_rule in PORTFOLIO.items():
        try:
            df = fetcher.get_intraday_data(symbol, interval=timeframe, days=days)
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

                current_adx = adx.iloc[i] if i < len(adx) else 20
                prices = df[close_col].iloc[:i+1]
                regime = get_regime(current_adx, prices)

                if not should_trade(regime, is_long, symbol):
                    continue

                entry_price = df[close_col].iloc[i]
                future_prices = df[close_col].iloc[i+1:i+PARAMS['max_bars']+5]

                if len(future_prices) < PARAMS['max_bars']:
                    continue

                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                pnl = 0

                for j, price in enumerate(future_prices):
                    if j >= PARAMS['max_bars']:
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

                    if pnl <= -PARAMS['stop_loss']:
                        exit_price = price
                        break

                    if pnl >= PARAMS['trail_pct']:
                        if is_long:
                            trail_level = high_since * (1 - PARAMS['trail_pct'] / 100)
                            if price <= trail_level:
                                exit_price = price
                                break
                        else:
                            trail_level = low_since * (1 + PARAMS['trail_pct'] / 100)
                            if price >= trail_level:
                                exit_price = price
                                break

                if is_long:
                    pnl = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - exit_price) / entry_price * 100

                pnl -= 0.12

                all_trades.append({
                    'symbol': symbol,
                    'pnl': pnl,
                    'is_win': pnl > 0,
                })

        except Exception as e:
            continue

    if not all_trades:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total * 100

    total_pnl = sum(t['pnl'] for t in all_trades)
    avg_pnl = np.mean([t['pnl'] for t in all_trades])

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'timeframe': timeframe,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"TIMEFRAME OPTIMIZATION TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print(f"Portfolio: {', '.join(PORTFOLIO.keys())}")
    print(f"Parameters: score={PARAMS['min_score']}, stop={PARAMS['stop_loss']}%, trail={PARAMS['trail_pct']}%")
    print(f"{'='*80}\n")

    results = []

    for tf in TIMEFRAMES:
        print(f"Testing {tf}...", flush=True)
        result = test_timeframe(tf, days=60)
        if result:
            results.append(result)
            print(f"  {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['total_pnl']:.1f}% P&L")

    print(f"\n{'='*80}")
    print("TIMEFRAME COMPARISON")
    print(f"{'='*80}")
    print(f"{'TF':<8} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10} {'Total P&L':>12}")
    print("-" * 80)

    best_pf = None
    best_tf = None

    for r in results:
        indicator = ""
        if best_pf is None or r['profit_factor'] > best_pf:
            best_pf = r['profit_factor']
            best_tf = r['timeframe']
            indicator = " ★"

        print(f"{r['timeframe']:<8} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['avg_pnl']:>9.2f}% {r['total_pnl']:>11.1f}%{indicator}")

    print(f"\n{'='*80}")
    print(f"BEST TIMEFRAME: {best_tf} with PF {best_pf:.2f}")
    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
