#!/usr/bin/env python3
"""
Stop Loss & Trail Optimization
===============================
Tests different stop loss and trailing stop combinations.

Usage:
    python stoploss_trail_optimization.py
"""

import sys
from datetime import datetime
from pathlib import Path

try:
    import pandas as pd
    import numpy as np
    import yfinance as yf
except ImportError:
    print("Error: pandas, numpy, yfinance required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.signals.unified_scorer import UnifiedSignalScorer

# Standard portfolio
PORTFOLIO = {
    'RUM': 'LONG_ONLY',
    'BTDR': 'LONG_ONLY',
    'SNDL': 'LONG_ONLY',
    'BBBY': 'SHORT_ONLY',
    'QUBT': 'SHORT_ONLY',
    'WKHS': 'BIDIRECTIONAL',
}

# Ultimate filters
BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

# Test combinations
STOP_LOSSES = [3.0, 4.0, 5.0, 6.0, 7.0]
TRAIL_PCTS = [0.5, 0.75, 1.0, 1.5, 2.0]
MAX_BARS_OPTIONS = [10, 12, 15, 20]


def get_data(symbol, interval, days):
    """Fetch data."""
    try:
        ticker = yf.Ticker(symbol)
        period = f"{min(days, 60)}d"
        df = ticker.history(period=period, interval=interval)
        if df.empty or len(df) < 100:
            return None
        df = df.rename(columns={
            'Open': 'open', 'High': 'high', 'Low': 'low',
            'Close': 'close', 'Volume': 'volume'
        })
        return df[['open', 'high', 'low', 'close', 'volume']].copy()
    except:
        return None


def get_vix_data(days):
    """Fetch VIX data."""
    try:
        ticker = yf.Ticker('^VIX')
        period = f"{min(days, 60)}d"
        df = ticker.history(period=period, interval='15m')
        if df.empty:
            return None
        df = df.rename(columns={'Close': 'vix'})
        return df[['vix']].copy()
    except:
        return None


def calculate_adx(df, period: int = 14):
    """Calculate ADX."""
    high = df['high']
    low = df['low']
    close = df['close']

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
    """Get regime."""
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


def should_trade_ultimate(regime, is_long, symbol, entry_time, vix_value):
    """Check with ALL ultimate filters."""
    direction_rule = PORTFOLIO.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False
    if direction_rule == 'LONG_ONLY' and not is_long:
        return False

    if 'BULLISH' in regime:
        return False
    if 'RANGING' in regime:
        return False

    try:
        if entry_time.dayofweek not in BEST_DAYS:
            return False
        if entry_time.hour not in BEST_HOURS:
            return False
    except:
        pass

    if vix_value < 15:
        return False

    return True


def test_parameters(stop_loss, trail_pct, max_bars, days=60):
    """Test a specific parameter combination."""
    scorer = UnifiedSignalScorer()
    vix_df = get_vix_data(days)
    all_trades = []

    for symbol, direction_rule in PORTFOLIO.items():
        df = get_data(symbol, "15m", days)
        if df is None or len(df) < 150:
            continue

        adx = calculate_adx(df)

        for i in range(100, len(df) - 25):
            subset = df.iloc[:i+1]
            try:
                signal = scorer.generate_signal(subset, symbol)
            except:
                continue

            if abs(signal.score) < 45:
                continue

            is_long = signal.score > 0

            current_adx = adx.iloc[i] if i < len(adx) else 20
            prices = df['close'].iloc[:i+1]
            regime = get_regime(current_adx, prices)

            entry_time = df.index[i]

            vix_value = 20
            if vix_df is not None:
                try:
                    vix_idx = vix_df.index.get_indexer([entry_time], method='nearest')[0]
                    if vix_idx >= 0 and vix_idx < len(vix_df):
                        vix_value = vix_df['vix'].iloc[vix_idx]
                except:
                    pass

            if not should_trade_ultimate(regime, is_long, symbol, entry_time, vix_value):
                continue

            entry_price = df['close'].iloc[i]
            future_prices = df['close'].iloc[i+1:i+max_bars+5]

            if len(future_prices) < max_bars:
                continue

            high_since = entry_price
            low_since = entry_price
            exit_price = entry_price

            for j, price in enumerate(future_prices):
                if j >= max_bars:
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

                if pnl <= -stop_loss:
                    exit_price = price
                    break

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

            if is_long:
                pnl = (exit_price - entry_price) / entry_price * 100
            else:
                pnl = (entry_price - exit_price) / entry_price * 100

            pnl -= 0.12

            all_trades.append({'pnl': pnl, 'is_win': pnl > 0})

    if not all_trades:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total * 100
    total_pnl = sum(t['pnl'] for t in all_trades)

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'stop_loss': stop_loss,
        'trail_pct': trail_pct,
        'max_bars': max_bars,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"STOP LOSS & TRAIL OPTIMIZATION - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print("Testing parameter combinations...")
    print(f"{'='*80}\n")

    # First test stop loss variations with fixed trail
    print("=== STOP LOSS OPTIMIZATION ===")
    results = []
    for sl in STOP_LOSSES:
        print(f"Testing SL={sl}%...", end=" ", flush=True)
        result = test_parameters(sl, 1.0, 15)
        if result:
            results.append(result)
            print(f"PF {result['profit_factor']:.2f}, {result['win_rate']:.1f}% WR")

    print(f"\n{'SL%':>6} {'Trades':>8} {'WR':>8} {'PF':>8}")
    print("-" * 36)
    for r in sorted(results, key=lambda x: -x['profit_factor']):
        print(f"{r['stop_loss']:>5.1f}% {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f}")

    best_sl = max(results, key=lambda x: x['profit_factor'])['stop_loss']
    print(f"→ Best Stop Loss: {best_sl}%")

    # Then test trail variations with best stop loss
    print("\n=== TRAIL OPTIMIZATION ===")
    results = []
    for trail in TRAIL_PCTS:
        print(f"Testing Trail={trail}%...", end=" ", flush=True)
        result = test_parameters(best_sl, trail, 15)
        if result:
            results.append(result)
            print(f"PF {result['profit_factor']:.2f}, {result['win_rate']:.1f}% WR")

    print(f"\n{'Trail%':>6} {'Trades':>8} {'WR':>8} {'PF':>8}")
    print("-" * 36)
    for r in sorted(results, key=lambda x: -x['profit_factor']):
        print(f"{r['trail_pct']:>5.2f}% {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f}")

    best_trail = max(results, key=lambda x: x['profit_factor'])['trail_pct']
    print(f"→ Best Trail: {best_trail}%")

    # Then test max bars
    print("\n=== MAX BARS OPTIMIZATION ===")
    results = []
    for bars in MAX_BARS_OPTIONS:
        print(f"Testing MaxBars={bars}...", end=" ", flush=True)
        result = test_parameters(best_sl, best_trail, bars)
        if result:
            results.append(result)
            print(f"PF {result['profit_factor']:.2f}, {result['win_rate']:.1f}% WR")

    print(f"\n{'Bars':>6} {'Trades':>8} {'WR':>8} {'PF':>8}")
    print("-" * 36)
    for r in sorted(results, key=lambda x: -x['profit_factor']):
        print(f"{r['max_bars']:>6} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f}")

    best_bars = max(results, key=lambda x: x['profit_factor'])['max_bars']
    print(f"→ Best Max Bars: {best_bars}")

    # Final test with all optimized params
    print(f"\n{'='*80}")
    print("FINAL OPTIMIZED CONFIGURATION")
    print(f"{'='*80}")
    final = test_parameters(best_sl, best_trail, best_bars)
    if final:
        print(f"Stop Loss: {best_sl}%")
        print(f"Trail: {best_trail}%")
        print(f"Max Bars: {best_bars}")
        print(f"Trades: {final['trades']}")
        print(f"Win Rate: {final['win_rate']:.1f}%")
        print(f"Profit Factor: {final['profit_factor']:.2f}")
        print(f"Total P&L: {final['total_pnl']:.1f}%")

        if final['profit_factor'] > 3.04:
            print(f"\n🏆 NEW RECORD! PF {final['profit_factor']:.2f} beats previous 3.04!")

    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
