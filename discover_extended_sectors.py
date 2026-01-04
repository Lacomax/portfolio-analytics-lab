#!/usr/bin/env python3
"""
Discover Extended Sectors - Find More PERFECT Symbols
======================================================
Comprehensive scan of unexplored sectors for QUBT-like 100% WR symbols.

Sectors to test:
- Semiconductor crash: AMD, INTC, MU, NVDA (non-quantum tech)
- Aerospace: RKLB, JOBY, ACHR, SSPK
- Gaming/Metaverse: RBLX, U, MTTR
- Cybersecurity: CRWD, ZS, PANW, NET
- Streaming: ROKU, SPOT, DIS, NFLX
- Travel crash: UAL, DAL, ABNB, BKNG
- Real Estate crash: OPEN (validated), Z, RDFN
- 3D Printing: DDD, SSYS, DM
- Hydrogen/Clean: PLUG, FCEL (validated), BE, BLDP
- AI Hype: BBAI, GFAI, AI

Usage:
    python discover_extended_sectors.py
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

# Extended sectors to explore
SECTORS = {
    'SEMICONDUCTOR': ['AMD', 'INTC', 'MU', 'ON', 'MRVL'],
    'AEROSPACE': ['RKLB', 'JOBY', 'ACHR', 'LILM', 'EVTL'],
    'GAMING_METAVERSE': ['RBLX', 'U', 'MTTR', 'PLBY'],
    'CYBERSECURITY': ['CRWD', 'ZS', 'NET', 'FTNT', 'OKTA'],
    'STREAMING': ['ROKU', 'SPOT', 'PARA', 'WBD'],
    'TRAVEL': ['UAL', 'DAL', 'ABNB', 'EXPE'],
    'REAL_ESTATE': ['Z', 'RDFN', 'CSGP', 'ZG'],
    'THREE_D_PRINTING': ['DDD', 'SSYS', 'DM', 'XONE'],
    'HYDROGEN_CLEAN': ['PLUG', 'BE', 'BLDP', 'FREY'],
    'AI_HYPE': ['BBAI', 'GFAI', 'AI', 'SOUN'],  # SOUN already validated
    'PAYMENT_FINTECH': ['SQ', 'PYPL', 'AFRM', 'SOFI', 'LC'],
    'FOOD_DELIVERY': ['DASH', 'UBER', 'LYFT', 'GRUB'],
    'CANNABIS_2': ['CRON', 'HEXO', 'SNDL', 'GRWG'],
    'LITHIUM_EV': ['LAC', 'LTHM', 'ALB', 'SQM', 'LIVC'],
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]


def get_data(symbol, interval='15m', days=60):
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


def get_vix_data(days=60):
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


def backtest_period(symbol, df, vix_df, start_idx, end_idx, min_score=75):
    scorer = UnifiedSignalScorer()
    all_trades = []

    if len(df) < end_idx:
        return None

    adx = calculate_adx(df)

    for i in range(max(100, start_idx), min(end_idx, len(df) - 20)):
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
        future_prices = df['close'].iloc[i+1:i+20]

        if len(future_prices) < 15:
            continue

        low_since = entry_price
        exit_price = entry_price

        for j, price in enumerate(future_prices):
            if j >= 15:
                exit_price = price
                break

            if price < low_since:
                low_since = price

            pnl = (entry_price - price) / entry_price * 100

            if pnl <= -4.0:
                exit_price = price
                break

            if pnl >= 1.5:
                trail_level = low_since * 1.015
                if price >= trail_level:
                    exit_price = price
                    break

        pnl = (entry_price - exit_price) / entry_price * 100
        pnl -= 0.12

        all_trades.append({'pnl': pnl, 'is_win': pnl > 0})

    if not all_trades:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total * 100

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
    }


def main():
    print(f"\n{'='*70}")
    print(f"DISCOVER EXTENDED SECTORS - More PERFECT Symbols")
    print(f"{'='*70}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Testing: 14 sectors, ~60 symbols")
    print(f"Looking for: 100% WR on OOS or PF >= 5.0")
    print(f"{'='*70}\n")

    vix_df = get_vix_data(60)

    perfect = []
    excellent = []
    validated = []

    for sector_name, symbols in SECTORS.items():
        print(f"\n--- {sector_name} ---")

        for symbol in symbols:
            df = get_data(symbol, "15m", 60)
            if df is None:
                print(f"  {symbol}: No data")
                continue

            total_bars = len(df)
            train_end = int(total_bars * 0.67)
            test_start = train_end
            test_end = total_bars - 20

            # Test on OOS data
            test = backtest_period(symbol, df, vix_df, test_start, test_end, min_score=75)

            if test:
                if test['profit_factor'] == float('inf'):
                    status = "PERFECT"
                    perfect.append(symbol)
                elif test['profit_factor'] >= 5.0:
                    status = "EXCELLENT"
                    excellent.append(symbol)
                elif test['profit_factor'] >= 3.0:
                    status = "VALIDATED"
                    validated.append(symbol)
                elif test['profit_factor'] >= 2.0:
                    status = "GOOD"
                else:
                    status = "weak"

                pf_str = f"{test['profit_factor']:.2f}" if test['profit_factor'] != float('inf') else "inf"
                print(f"  {symbol}: {test['trades']}t OOS, {test['win_rate']:.0f}% WR, PF {pf_str} [{status}]")
            else:
                print(f"  {symbol}: No trades")

    print(f"\n{'='*70}")
    print("DISCOVERY RESULTS")
    print(f"{'='*70}")
    print(f"PERFECT (100% WR OOS): {perfect}")
    print(f"EXCELLENT (PF >= 5.0): {excellent}")
    print(f"VALIDATED (PF >= 3.0): {validated}")

    if perfect:
        print(f"\n*** ADD TO DIVINE_ELITE: {perfect} ***")

    if excellent:
        print(f"\n*** CONSIDER FOR DIVINE: {excellent} ***")

    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
