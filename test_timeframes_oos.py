#!/usr/bin/env python3
"""
Test Different Timeframes with OOS Validation
==============================================
Tests 5m, 15m, and 30m intervals to find optimal timeframe.

Usage:
    python test_timeframes_oos.py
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

# Use subset of ULTRA_ELITE for faster testing
TEST_PORTFOLIO = {
    'QUBT': 'SHORT_ONLY',
    'SOUN': 'SHORT_ONLY',
    'BLNK': 'SHORT_ONLY',
    'TLRY': 'SHORT_ONLY',
    'SPCE': 'SHORT_ONLY',
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]
INTERVALS = ['5m', '15m', '30m']


def get_data(symbol, interval, days):
    try:
        ticker = yf.Ticker(symbol)
        # 5m only available for 60 days, 30m for 60 days as well
        df = ticker.history(period=f"{min(days, 59)}d", interval=interval)
        if df.empty or len(df) < 100:
            return None
        df = df.rename(columns={
            'Open': 'open', 'High': 'high', 'Low': 'low',
            'Close': 'close', 'Volume': 'volume'
        })
        return df[['open', 'high', 'low', 'close', 'volume']].copy()
    except:
        return None


def get_vix_data(interval, days):
    try:
        ticker = yf.Ticker('^VIX')
        df = ticker.history(period=f"{min(days, 59)}d", interval=interval)
        if df.empty:
            return None
        df = df.rename(columns={'Close': 'vix'})
        return df[['vix']].copy()
    except:
        return None


def calculate_adx(df, period=14):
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
    return dx.rolling(window=period).mean()


def get_regime(adx_value, prices, lookback=20):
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


def should_trade(regime, entry_time, vix_value):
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


def backtest_period(portfolio, df_dict, vix_df, start_idx, end_idx, stop_loss=4.0, trail_pct=1.5, max_bars=15, min_score=75):
    scorer = UnifiedSignalScorer()
    all_trades = []

    for symbol in portfolio:
        if symbol not in df_dict or df_dict[symbol] is None:
            continue

        df = df_dict[symbol]
        if len(df) < end_idx:
            continue

        adx = calculate_adx(df)

        for i in range(max(100, start_idx), min(end_idx, len(df) - 40)):
            subset = df.iloc[:i+1]
            try:
                signal = scorer.generate_signal(subset, symbol)
            except:
                continue

            if signal.score >= 0:
                continue
            if abs(signal.score) < min_score:
                continue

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

            if not should_trade(regime, entry_time, vix_value):
                continue

            entry_price = df['close'].iloc[i]
            future_prices = df['close'].iloc[i+1:i+max_bars+10]

            if len(future_prices) < max_bars:
                continue

            low_since = entry_price
            exit_price = entry_price

            for j, price in enumerate(future_prices):
                if j >= max_bars:
                    exit_price = price
                    break

                if price < low_since:
                    low_since = price

                pnl = (entry_price - price) / entry_price * 100

                if pnl <= -stop_loss:
                    exit_price = price
                    break

                if pnl >= trail_pct:
                    trail_level = low_since * (1 + trail_pct / 100)
                    if price >= trail_level:
                        exit_price = price
                        break

            pnl = (entry_price - exit_price) / entry_price * 100
            pnl -= 0.12

            all_trades.append({'pnl': pnl, 'is_win': pnl > 0, 'symbol': symbol})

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
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*70}")
    print(f"TIMEFRAME OPTIMIZATION with OOS Validation")
    print(f"{'='*70}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Portfolio: 5 validated symbols")
    print(f"Testing: 5m, 15m, 30m intervals")
    print(f"{'='*70}\n")

    results = []

    for interval in INTERVALS:
        print(f"\n--- Testing {interval} interval ---\n")

        print("Fetching data...")
        df_dict = {}
        for symbol in TEST_PORTFOLIO:
            df = get_data(symbol, interval, 59)
            if df is not None:
                df_dict[symbol] = df
                print(f"  {symbol}: {len(df)} bars")
            else:
                print(f"  {symbol}: No data")

        vix_df = get_vix_data(interval, 59)

        if not df_dict:
            print(f"  No data for {interval}!")
            continue

        # Get sample df for split calculation
        sample_df = list(df_dict.values())[0]
        total_bars = len(sample_df)
        train_end = int(total_bars * 0.67)
        test_start = train_end
        test_end = total_bars - 40

        print(f"\nData split: Train 100-{train_end}, Test {test_start}-{test_end}")

        # Test period
        test = backtest_period(TEST_PORTFOLIO, df_dict, vix_df, test_start, test_end)

        if test:
            if test['profit_factor'] == float('inf'):
                status = "PERFECT"
            elif test['profit_factor'] >= 5.0:
                status = "EXCELLENT"
            elif test['profit_factor'] >= 3.0:
                status = "VALIDATED"
            elif test['profit_factor'] >= 2.0:
                status = "GOOD"
            else:
                status = "WEAK"

            results.append({
                'interval': interval,
                'trades': test['trades'],
                'win_rate': test['win_rate'],
                'profit_factor': test['profit_factor'],
                'total_pnl': test['total_pnl'],
                'status': status,
            })

            pf_str = f"{test['profit_factor']:.2f}" if test['profit_factor'] != float('inf') else "inf"
            print(f"\nResult: {test['trades']} trades, {test['win_rate']:.1f}% WR, PF {pf_str} [{status}]")
        else:
            print("\nNo trades!")

    print(f"\n{'='*70}")
    print("TIMEFRAME COMPARISON")
    print(f"{'='*70}")
    print(f"{'Interval':>10} {'Trades':>8} {'WR%':>8} {'PF':>10} {'P&L%':>10} {'Status':>12}")
    print("-" * 60)

    for r in sorted(results, key=lambda x: -(x['profit_factor'] if x['profit_factor'] != float('inf') else 1000)):
        pf_str = f"{r['profit_factor']:.2f}" if r['profit_factor'] != float('inf') else "inf"
        print(f"{r['interval']:>10} {r['trades']:>8} {r['win_rate']:>7.1f}% {pf_str:>10} {r['total_pnl']:>9.2f}% {r['status']:>12}")

    if results:
        best = max(results, key=lambda x: x['profit_factor'] if x['profit_factor'] != float('inf') else 1000)
        print(f"\n{'='*70}")
        print("BEST TIMEFRAME")
        print(f"{'='*70}")
        print(f"Interval: {best['interval']}")
        print(f"Win Rate: {best['win_rate']:.1f}%")
        pf_str = f"{best['profit_factor']:.2f}" if best['profit_factor'] != float('inf') else "∞"
        print(f"Profit Factor: {pf_str}")
        print(f"Status: {best['status']}")
        print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
