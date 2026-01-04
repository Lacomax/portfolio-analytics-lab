#!/usr/bin/env python3
"""
Validate New Sectors
====================
OOS validation for unexplored high-volatility sectors.

Sectors to test:
- Cannabis: TLRY, CGC, ACB, CRON, SNDL
- Gaming/Gambling: RBLX, DKNG, PENN, WYNN
- Social Media: SNAP, PINS, TWTR (if available)
- Space: SPCE, RKT, ASTS
- Clean Energy: ENPH, SEDG, RUN, PLUG (already in original)
- 3D Printing: DDD, SSYS

Looking for QUBT-like symbols:
- 100% Win Rate on OOS
- Or PF >= 5.0 on OOS

Usage:
    python validate_new_sectors.py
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

# New sectors to validate
CANDIDATES = {
    # Cannabis
    'TLRY_ONLY': {'TLRY': 'SHORT_ONLY'},
    'CGC_ONLY': {'CGC': 'SHORT_ONLY'},
    'ACB_ONLY': {'ACB': 'SHORT_ONLY'},
    'CRON_ONLY': {'CRON': 'SHORT_ONLY'},
    'SNDL_ONLY': {'SNDL': 'SHORT_ONLY'},
    # Gaming/Gambling
    'RBLX_ONLY': {'RBLX': 'SHORT_ONLY'},
    'DKNG_ONLY': {'DKNG': 'SHORT_ONLY'},
    'PENN_ONLY': {'PENN': 'SHORT_ONLY'},
    # Social Media
    'SNAP_ONLY': {'SNAP': 'SHORT_ONLY'},
    'PINS_ONLY': {'PINS': 'SHORT_ONLY'},
    # Space
    'SPCE_ONLY': {'SPCE': 'SHORT_ONLY'},
    'RKT_ONLY': {'RKT': 'SHORT_ONLY'},
    'ASTS_ONLY': {'ASTS': 'SHORT_ONLY'},
    # Clean Energy (untested)
    'ENPH_ONLY': {'ENPH': 'SHORT_ONLY'},
    'SEDG_ONLY': {'SEDG': 'SHORT_ONLY'},
    'RUN_ONLY': {'RUN': 'SHORT_ONLY'},
    # 3D Printing
    'DDD_ONLY': {'DDD': 'SHORT_ONLY'},
    'SSYS_ONLY': {'SSYS': 'SHORT_ONLY'},
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

CONFIGS = [
    {'name': 'Score 85', 'min_score': 85, 'stop_loss': 4.0, 'trail_pct': 1.5, 'max_bars': 15},
    {'name': 'Score 75', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5, 'max_bars': 15},
]


def get_data(symbol, interval, days):
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f"{min(days, 60)}d", interval=interval)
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
    try:
        ticker = yf.Ticker('^VIX')
        df = ticker.history(period=f"{min(days, 60)}d", interval='15m')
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


def backtest_period(portfolio, config, df_dict, vix_df, start_idx, end_idx):
    scorer = UnifiedSignalScorer()
    all_trades = []

    for symbol in portfolio:
        if symbol not in df_dict or df_dict[symbol] is None:
            continue

        df = df_dict[symbol]
        if len(df) < end_idx:
            continue

        adx = calculate_adx(df)

        for i in range(max(100, start_idx), min(end_idx, len(df) - 20)):
            subset = df.iloc[:i+1]
            try:
                signal = scorer.generate_signal(subset, symbol)
            except:
                continue

            if signal.score >= 0:
                continue
            if abs(signal.score) < config['min_score']:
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
            future_prices = df['close'].iloc[i+1:i+config['max_bars']+5]

            if len(future_prices) < config['max_bars']:
                continue

            low_since = entry_price
            exit_price = entry_price

            for j, price in enumerate(future_prices):
                if j >= config['max_bars']:
                    exit_price = price
                    break

                if price < low_since:
                    low_since = price

                pnl = (entry_price - price) / entry_price * 100

                if pnl <= -config['stop_loss']:
                    exit_price = price
                    break

                if pnl >= config['trail_pct']:
                    trail_level = low_since * (1 + config['trail_pct'] / 100)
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
    print(f"VALIDATE NEW SECTORS - OOS Validation")
    print(f"{'='*70}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Testing: Cannabis, Gaming, Social, Space, Clean Energy, 3D Printing")
    print(f"{'='*70}\n")

    print("Fetching data...")
    all_symbols = set()
    for portfolio in CANDIDATES.values():
        all_symbols.update(portfolio.keys())

    df_dict = {}
    for symbol in sorted(all_symbols):
        df = get_data(symbol, "15m", 60)
        if df is not None:
            df_dict[symbol] = df
            print(f"  {symbol}: {len(df)} bars")
        else:
            print(f"  {symbol}: No data")

    vix_df = get_vix_data(60)

    # Get sample df for split calculation
    sample_df = None
    for sym in sorted(df_dict.keys()):
        sample_df = df_dict.get(sym)
        if sample_df is not None:
            break

    if sample_df is None:
        print("ERROR: No data!")
        return

    total_bars = len(sample_df)
    train_end = int(total_bars * 0.67)
    test_start = train_end
    test_end = total_bars - 20

    print(f"\nData split: Train 100-{train_end}, Test {test_start}-{test_end}\n")

    perfect = []
    excellent = []
    validated = []
    overfit = []

    for portfolio_name, portfolio in CANDIDATES.items():
        symbol = list(portfolio.keys())[0]
        if symbol not in df_dict:
            continue

        print(f"\n--- {portfolio_name} ---")

        for config in CONFIGS:
            train = backtest_period(portfolio, config, df_dict, vix_df, 100, train_end)
            test = backtest_period(portfolio, config, df_dict, vix_df, test_start, test_end)

            if train and test:
                if test['profit_factor'] == float('inf'):
                    status = "PERFECT"
                elif test['profit_factor'] >= 5.0:
                    status = "EXCELLENT"
                elif test['profit_factor'] >= 3.0:
                    status = "VALIDATED"
                elif test['profit_factor'] >= 2.0:
                    status = "GOOD"
                elif test['profit_factor'] >= 1.5:
                    status = "WEAK"
                else:
                    status = "OVERFIT"

                train_pf = f"{train['profit_factor']:.2f}" if train['profit_factor'] != float('inf') else "inf"
                test_pf = f"{test['profit_factor']:.2f}" if test['profit_factor'] != float('inf') else "inf"

                print(f"  {config['name']}: Train {train['win_rate']:.1f}% PF {train_pf} | Test {test['win_rate']:.1f}% PF {test_pf} [{status}]")

                if '_ONLY' in portfolio_name:
                    if status == 'PERFECT' and symbol not in perfect:
                        perfect.append(symbol)
                    elif status == 'EXCELLENT' and symbol not in excellent and symbol not in perfect:
                        excellent.append(symbol)
                    elif status in ['VALIDATED', 'GOOD'] and symbol not in validated and symbol not in excellent and symbol not in perfect:
                        validated.append(symbol)
                    elif status in ['WEAK', 'OVERFIT'] and symbol not in overfit and symbol not in validated and symbol not in excellent and symbol not in perfect:
                        overfit.append(symbol)
            else:
                print(f"  {config['name']}: Insufficient trades")

    print(f"\n{'='*70}")
    print("RESULTS BY CATEGORY")
    print(f"{'='*70}")
    print(f"PERFECT (100% WR OOS): {perfect}")
    print(f"EXCELLENT (PF >= 5.0 OOS): {excellent}")
    print(f"VALIDATED (PF >= 2.0 OOS): {validated}")
    print(f"OVERFIT (skip): {overfit}")

    if perfect:
        print(f"\n*** NEW 100% WR SYMBOLS: {perfect} ***")
        print("Add these to MEGA_ELITE immediately!")

    if excellent:
        print(f"\n*** NEW EXCELLENT SYMBOLS: {excellent} ***")
        print("Consider adding to EXTENDED portfolios!")

    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
