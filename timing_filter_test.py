#!/usr/bin/env python3
"""
Timing Filter Test
===================
Tests the impact of trading only during best hours and days.

Based on our analysis:
- Best Hours: 09:00 (PF 3.68), 10:00 (PF 1.81), 12:00 (PF 1.74), 14:00 (PF 1.78)
- Best Days: Monday (PF 2.60), Thursday (PF 1.96), Tuesday (PF 1.88)
- Worst: Wednesday (PF 1.06), 13:00 (PF 1.17)

Usage:
    python timing_filter_test.py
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

# Enhanced portfolio
PORTFOLIO = {
    'RUM': 'LONG_ONLY',
    'BTDR': 'LONG_ONLY',
    'SNDL': 'LONG_ONLY',
    'BBBY': 'SHORT_ONLY',
    'QUBT': 'SHORT_ONLY',
    'WKHS': 'BIDIRECTIONAL',
}

PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}

# Best hours (PF >= 1.5)
BEST_HOURS = [9, 10, 11, 12, 14, 15]
# Avoid hour
AVOID_HOURS = [13]

# Best days (PF >= 1.5)
BEST_DAYS = [0, 1, 3, 4]  # Mon, Tue, Thu, Fri
# Worst day
WORST_DAY = 2  # Wednesday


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


def should_trade(regime, is_long, symbol):
    """Check if we should trade."""
    direction_rule = PORTFOLIO.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False
    if direction_rule == 'LONG_ONLY' and not is_long:
        return False

    if 'BULLISH' in regime:
        return False
    if 'RANGING' in regime:
        return False

    return True


def test_with_timing_filter(use_hour_filter=False, use_day_filter=False, days=60):
    """Test portfolio with timing filters."""
    scorer = UnifiedSignalScorer()
    all_trades = []
    filtered_out = 0

    for symbol, direction_rule in PORTFOLIO.items():
        df = get_data(symbol, "15m", days)
        if df is None or len(df) < 150:
            continue

        adx = calculate_adx(df)

        for i in range(100, len(df) - 20):
            subset = df.iloc[:i+1]
            try:
                signal = scorer.generate_signal(subset, symbol)
            except:
                continue

            if abs(signal.score) < PARAMS['min_score']:
                continue

            is_long = signal.score > 0

            current_adx = adx.iloc[i] if i < len(adx) else 20
            prices = df['close'].iloc[:i+1]
            regime = get_regime(current_adx, prices)

            if not should_trade(regime, is_long, symbol):
                continue

            # Get timing info
            entry_time = df.index[i]
            try:
                hour = entry_time.hour
                day = entry_time.dayofweek
            except:
                continue

            # Apply timing filters
            if use_hour_filter and hour in AVOID_HOURS:
                filtered_out += 1
                continue

            if use_day_filter and day == WORST_DAY:
                filtered_out += 1
                continue

            entry_price = df['close'].iloc[i]
            future_prices = df['close'].iloc[i+1:i+PARAMS['max_bars']+5]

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
        'trades': total,
        'filtered': filtered_out,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"TIMING FILTER TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print(f"Portfolio: {list(PORTFOLIO.keys())}")
    print(f"Avoid Hours: {AVOID_HOURS} (13:00)")
    print(f"Avoid Days: Wednesday")
    print(f"{'='*80}\n")

    scenarios = [
        ("No Filters (Baseline)", False, False),
        ("Skip 13:00 Hour", True, False),
        ("Skip Wednesday", False, True),
        ("Skip Both (13:00 + Wed)", True, True),
    ]

    results = []
    for name, hour_filter, day_filter in scenarios:
        print(f"Testing: {name}...", flush=True)
        result = test_with_timing_filter(hour_filter, day_filter, days=60)
        if result:
            result['name'] = name
            results.append(result)
            print(f"  → {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['total_pnl']:.1f}% P&L")

    print(f"\n{'='*80}")
    print("TIMING FILTER COMPARISON")
    print(f"{'='*80}")
    print(f"{'Filter':<30} {'Trades':>8} {'Filtered':>10} {'WR':>8} {'PF':>8} {'Total P&L':>12}")
    print("-" * 80)

    baseline_pf = results[0]['profit_factor'] if results else 0

    for r in results:
        pf_diff = r['profit_factor'] - baseline_pf
        indicator = " ★" if pf_diff > 0.05 else ""
        print(f"{r['name']:<30} {r['trades']:>8} {r['filtered']:>10} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>11.1f}%{indicator}")

    print(f"\n{'='*80}")
    if len(results) >= 4:
        baseline = results[0]
        filtered = results[3]  # Both filters
        pf_improve = (filtered['profit_factor'] - baseline['profit_factor']) / baseline['profit_factor'] * 100
        print(f"TIMING FILTER IMPACT:")
        print(f"  Baseline PF: {baseline['profit_factor']:.2f}")
        print(f"  Filtered PF: {filtered['profit_factor']:.2f} ({pf_improve:+.1f}%)")
        print(f"  Trades Filtered: {filtered['filtered']} skipped")
    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
