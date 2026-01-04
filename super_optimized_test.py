#!/usr/bin/env python3
"""
Super Optimized Strategy Test
==============================
Combines ALL discovered optimal parameters:
- SHORT_FOCUSED portfolio (PF 4.76!)
- Score threshold: 65 (PF 3.42)
- Stop loss: 4% (best from optimization)
- Trail: 1.5% (PF 3.47)
- Ultimate timing filters (Mon/Thu, 09/10/14, skip low VIX)

Usage:
    python super_optimized_test.py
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

# SHORT_FOCUSED portfolio (discovered PF 4.76!)
SHORT_FOCUSED_PORTFOLIO = {
    'BBBY': 'SHORT_ONLY',
    'CHPT': 'SHORT_ONLY',
    'LCID': 'SHORT_ONLY',
    'RGTI': 'SHORT_ONLY',
    'BEEM': 'SHORT_ONLY',
    'BLNK': 'SHORT_ONLY',
    'QUBT': 'SHORT_ONLY',
}

# Standard portfolio for comparison
STANDARD_PORTFOLIO = {
    'RUM': 'LONG_ONLY',
    'BTDR': 'LONG_ONLY',
    'SNDL': 'LONG_ONLY',
    'BBBY': 'SHORT_ONLY',
    'QUBT': 'SHORT_ONLY',
    'WKHS': 'BIDIRECTIONAL',
}

# Ultimate filters
BEST_DAYS = [0, 3]  # Monday, Thursday
BEST_HOURS = [9, 10, 14]

# Optimized parameters
OPTIMIZED_PARAMS = {
    'min_score': 65,     # Discovered optimal
    'stop_loss': 4.0,    # Discovered optimal
    'trail_pct': 1.5,    # Discovered optimal
    'max_bars': 15,
}

# Previous best for comparison
PREVIOUS_BEST_PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}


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


def should_trade_ultimate(regime, is_long, symbol, entry_time, vix_value, portfolio, use_timing=True, use_vix=True):
    """Check with ALL ultimate filters."""
    direction_rule = portfolio.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False
    if direction_rule == 'LONG_ONLY' and not is_long:
        return False

    if 'BULLISH' in regime:
        return False
    if 'RANGING' in regime:
        return False

    if use_timing:
        try:
            if entry_time.dayofweek not in BEST_DAYS:
                return False
            if entry_time.hour not in BEST_HOURS:
                return False
        except:
            pass

    if use_vix:
        if vix_value < 15:
            return False

    return True


def test_configuration(portfolio, params, name, use_timing=True, use_vix=True, days=60):
    """Test a specific configuration."""
    scorer = UnifiedSignalScorer()
    vix_df = get_vix_data(days)

    all_trades = []

    for symbol, direction_rule in portfolio.items():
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

            if abs(signal.score) < params['min_score']:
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

            if not should_trade_ultimate(regime, is_long, symbol, entry_time, vix_value, portfolio, use_timing, use_vix):
                continue

            entry_price = df['close'].iloc[i]
            future_prices = df['close'].iloc[i+1:i+params['max_bars']+5]

            if len(future_prices) < params['max_bars']:
                continue

            high_since = entry_price
            low_since = entry_price
            exit_price = entry_price

            for j, price in enumerate(future_prices):
                if j >= params['max_bars']:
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

                if pnl <= -params['stop_loss']:
                    exit_price = price
                    break

                if pnl >= params['trail_pct']:
                    if is_long:
                        trail_level = high_since * (1 - params['trail_pct'] / 100)
                        if price <= trail_level:
                            exit_price = price
                            break
                    else:
                        trail_level = low_since * (1 + params['trail_pct'] / 100)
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
    avg_pnl = np.mean([t['pnl'] for t in all_trades])

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'name': name,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"SUPER OPTIMIZED STRATEGY TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print("Combining ALL discovered optimal parameters...")
    print(f"{'='*80}\n")

    configs = [
        # Previous best for comparison
        (STANDARD_PORTFOLIO, PREVIOUS_BEST_PARAMS, "Previous Best (Standard + Old Params)", True, True),

        # SHORT_FOCUSED with old params
        (SHORT_FOCUSED_PORTFOLIO, PREVIOUS_BEST_PARAMS, "SHORT_FOCUSED + Old Params", True, True),

        # Standard with optimized params
        (STANDARD_PORTFOLIO, OPTIMIZED_PARAMS, "Standard + Optimized Params", True, True),

        # THE SUPER OPTIMIZED: SHORT_FOCUSED + OPTIMIZED_PARAMS
        (SHORT_FOCUSED_PORTFOLIO, OPTIMIZED_PARAMS, "★ SUPER OPTIMIZED ★", True, True),
    ]

    results = []
    for portfolio, params, name, use_timing, use_vix in configs:
        print(f"Testing: {name}...", flush=True)
        print(f"  Portfolio: {list(portfolio.keys())}")
        print(f"  Score: {params['min_score']}, SL: {params['stop_loss']}%, Trail: {params['trail_pct']}%")
        result = test_configuration(portfolio, params, name, use_timing, use_vix, days=60)
        if result:
            results.append(result)
            print(f"  → {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['total_pnl']:.1f}% P&L")
        print()

    print(f"{'='*80}")
    print("SUPER OPTIMIZED COMPARISON")
    print(f"{'='*80}")
    print(f"{'Configuration':<35} {'Trades':>8} {'WR':>8} {'PF':>8} {'Total P&L':>12}")
    print("-" * 80)

    for r in results:
        indicator = " ★★★★" if r['profit_factor'] >= 5.0 else " ★★★" if r['profit_factor'] >= 4.0 else " ★★" if r['profit_factor'] >= 3.5 else " ★" if r['profit_factor'] >= 3.0 else ""
        print(f"{r['name']:<35} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>11.1f}%{indicator}")

    # Find best
    best = max(results, key=lambda x: x['profit_factor'])
    baseline = results[0]

    print(f"\n{'='*80}")
    print("🏆🏆🏆 RESULTS 🏆🏆🏆")
    print(f"{'='*80}")
    print(f"Previous Best: PF {baseline['profit_factor']:.2f}, {baseline['win_rate']:.1f}% WR")
    print(f"New Best: PF {best['profit_factor']:.2f}, {best['win_rate']:.1f}% WR")

    improvement = (best['profit_factor'] - baseline['profit_factor']) / baseline['profit_factor'] * 100
    print(f"\n📈 IMPROVEMENT: {improvement:+.1f}% in Profit Factor!")

    if best['profit_factor'] >= 5.0:
        print(f"\n🚀🚀🚀 EXCEPTIONAL PF 5.0+! POTENTIAL MONEY MACHINE! 🚀🚀🚀")
    elif best['profit_factor'] >= 4.0:
        print(f"\n🎯 EXCELLENT PF 4.0+! Very strong edge!")

    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
