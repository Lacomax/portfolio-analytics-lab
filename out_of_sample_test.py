#!/usr/bin/env python3
"""
Out-of-Sample Validation
=========================
Tests the strategy on different time periods to validate robustness.

Usage:
    python out_of_sample_test.py
"""

import sys
from datetime import datetime, timedelta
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

# Ultimate enhanced portfolio with timing filter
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


def get_data_range(symbol, interval, start_date, end_date):
    """Fetch data for specific date range."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(start=start_date, end=end_date, interval=interval)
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


def should_trade(regime, is_long, symbol, entry_time):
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

    # Skip Wednesday (timing filter)
    try:
        if entry_time.dayofweek == 2:  # Wednesday
            return False
    except:
        pass

    return True


def test_period(start_date, end_date, period_name):
    """Test a specific time period."""
    scorer = UnifiedSignalScorer()
    all_trades = []

    for symbol, direction_rule in PORTFOLIO.items():
        df = get_data_range(symbol, "15m", start_date, end_date)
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

            entry_time = df.index[i]
            if not should_trade(regime, is_long, symbol, entry_time):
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
        'period': period_name,
        'start': start_date,
        'end': end_date,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"OUT-OF-SAMPLE VALIDATION - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print(f"Portfolio: {list(PORTFOLIO.keys())}")
    print(f"Testing different time periods...")
    print(f"{'='*80}\n")

    # Define test periods (within Yahoo's 60-day limit for 15m data)
    today = datetime.now()

    periods = [
        # Split 60 days into 3 periods of 20 days each
        (today - timedelta(days=20), today, "Period 1 (Last 20d)"),
        (today - timedelta(days=40), today - timedelta(days=20), "Period 2 (20-40d ago)"),
        (today - timedelta(days=60), today - timedelta(days=40), "Period 3 (40-60d ago)"),
    ]

    results = []
    for start, end, name in periods:
        print(f"Testing {name}...", flush=True)
        result = test_period(start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"), name)
        if result:
            results.append(result)
            print(f"  → {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['total_pnl']:.1f}% P&L")
        else:
            print(f"  → No data")

    print(f"\n{'='*80}")
    print("OUT-OF-SAMPLE RESULTS")
    print(f"{'='*80}")
    print(f"{'Period':<30} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Total P&L':>12}")
    print("-" * 80)

    for r in results:
        indicator = " ★" if r['profit_factor'] >= 1.5 else " ✗" if r['profit_factor'] < 1.0 else ""
        print(f"{r['period']:<30} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>11.1f}%{indicator}")

    # Summary
    if len(results) >= 2:
        in_sample = results[0]
        oos_results = results[1:]

        avg_oos_pf = np.mean([r['profit_factor'] for r in oos_results])
        avg_oos_wr = np.mean([r['win_rate'] for r in oos_results])
        all_oos_profitable = all(r['profit_factor'] >= 1.0 for r in oos_results)

        print(f"\n{'='*80}")
        print("VALIDATION SUMMARY")
        print(f"{'='*80}")
        print(f"In-Sample PF: {in_sample['profit_factor']:.2f}")
        print(f"Avg OOS PF: {avg_oos_pf:.2f}")
        print(f"Avg OOS Win Rate: {avg_oos_wr:.1f}%")
        print(f"All OOS Periods Profitable: {'YES ✓' if all_oos_profitable else 'NO ✗'}")

        if all_oos_profitable and avg_oos_pf >= 1.3:
            print("\n🎯 STRATEGY VALIDATED! Consistent profitability across all periods.")
        elif all_oos_profitable:
            print("\n⚠️ Strategy profitable but may need refinement.")
        else:
            print("\n❌ Strategy may be overfit to in-sample period.")

    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
