#!/usr/bin/env python3
"""
Discover Media & Entertainment
===============================
Test media and entertainment stocks for PERFECT symbols:
- Streaming: NFLX, DIS, PARA, WBD, ROKU
- Studios/Content: NFLX, DIS, PARA, LGF
- Gaming Publishers: EA, TTWO, ATVI, RBLX
- Music/Audio: SPOT, WMG, UMG
- Social Media: META, SNAP, PINS, TWTR
- Ad Tech: TTD, MGNI, IAS, DV

Usage:
    python discover_media_entertainment.py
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

SECTORS = {
    'STREAMING': ['NFLX', 'DIS', 'PARA', 'WBD', 'ROKU', 'FUBO'],
    'STUDIOS_CONTENT': ['PARA', 'AMC', 'IMAX', 'CNK', 'NCMI', 'LGF.A'],
    'GAMING_PUBLISHERS': ['EA', 'TTWO', 'ATVI', 'RBLX', 'U', 'ZNGA'],
    'MUSIC_AUDIO': ['SPOT', 'WMG', 'TME', 'LIVN', 'LYV', 'MSGS'],
    'SOCIAL_PLATFORMS': ['META', 'SNAP', 'PINS', 'RDDT', 'TRIL', 'BMBL'],
    'AD_TECH': ['TTD', 'MGNI', 'IAS', 'DV', 'PUBM', 'CRTO'],
    'CABLE_BROADCAST': ['CMCSA', 'FOX', 'FOXA', 'NWSA', 'GTN', 'SSP'],
    'SPORTS_EVENTS': ['MSGS', 'WWE', 'LYV', 'DKNG', 'PENN', 'RSI'],
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

def get_data(symbol, interval='15m', days=60):
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f"{min(days, 60)}d", interval=interval)
        if df.empty or len(df) < 100:
            return None
        df = df.rename(columns={'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'})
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
    high, low, close = df['high'], df['low'], df['close']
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
    if pd.isna(adx_value): adx_regime = 'CHOPPY'
    elif adx_value >= 40: adx_regime = 'STRONG_TREND'
    elif adx_value >= 25: adx_regime = 'TRENDING'
    elif adx_value >= 15: adx_regime = 'CHOPPY'
    else: adx_regime = 'RANGING'
    if len(prices) >= lookback:
        change = (prices.iloc[-1] - prices.iloc[-lookback]) / prices.iloc[-lookback] * 100
        trend = 'BULLISH' if change > 5 else 'BEARISH' if change < -5 else 'NEUTRAL'
    else:
        trend = 'NEUTRAL'
    return f"{adx_regime}_{trend}"

def should_trade(regime, entry_time, vix_value):
    if 'BULLISH' in regime or 'RANGING' in regime: return False
    try:
        if entry_time.dayofweek not in BEST_DAYS: return False
        if entry_time.hour not in BEST_HOURS: return False
    except: pass
    if vix_value < 15: return False
    return True

def backtest_period(symbol, df, vix_df, start_idx, end_idx, min_score=75):
    scorer = UnifiedSignalScorer()
    all_trades = []
    if len(df) < end_idx: return None
    adx = calculate_adx(df)
    for i in range(max(100, start_idx), min(end_idx, len(df) - 35)):
        subset = df.iloc[:i+1]
        try: signal = scorer.generate_signal(subset, symbol)
        except: continue
        if signal.score >= 0 or abs(signal.score) < min_score: continue
        current_adx = adx.iloc[i] if i < len(adx) else 20
        regime = get_regime(current_adx, df['close'].iloc[:i+1])
        entry_time = df.index[i]
        vix_value = 20
        if vix_df is not None:
            try:
                vix_idx = vix_df.index.get_indexer([entry_time], method='nearest')[0]
                if 0 <= vix_idx < len(vix_df): vix_value = vix_df['vix'].iloc[vix_idx]
            except: pass
        if not should_trade(regime, entry_time, vix_value): continue
        entry_price = df['close'].iloc[i]
        future_prices = df['close'].iloc[i+1:i+35]
        if len(future_prices) < 30: continue
        low_since, exit_price = entry_price, entry_price
        for j, price in enumerate(future_prices):
            if j >= 30: exit_price = price; break
            if price < low_since: low_since = price
            pnl = (entry_price - price) / entry_price * 100
            if pnl <= -4.0: exit_price = price; break
            if pnl >= 1.0 and price >= low_since * 1.01: exit_price = price; break
        pnl = (entry_price - exit_price) / entry_price * 100 - 0.12
        all_trades.append({'pnl': pnl, 'is_win': pnl > 0})
    if not all_trades: return None
    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    return {'trades': total, 'win_rate': wins/total*100, 'profit_factor': gross_profit/gross_loss if gross_loss > 0 else float('inf')}

def main():
    print(f"\n{'='*70}\nDISCOVER MEDIA & ENTERTAINMENT\n{'='*70}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}\nTesting: 8 sub-sectors, ~50 symbols")
    print(f"Using OPTIMIZED params: SL=4%, Trail=1%, MaxBars=30\n{'='*70}\n")
    vix_df = get_vix_data(60)
    perfect, excellent, validated = [], [], []
    for sector_name, symbols in SECTORS.items():
        print(f"\n--- {sector_name} ---")
        for symbol in symbols:
            df = get_data(symbol, "15m", 60)
            if df is None: print(f"  {symbol}: No data"); continue
            total_bars = len(df)
            test = backtest_period(symbol, df, vix_df, int(total_bars*0.67), total_bars-20, min_score=75)
            if test:
                if test['profit_factor'] == float('inf'): status = "PERFECT"; perfect.append(symbol)
                elif test['profit_factor'] >= 5.0: status = "EXCELLENT"; excellent.append(symbol)
                elif test['profit_factor'] >= 3.0: status = "VALIDATED"; validated.append(symbol)
                elif test['profit_factor'] >= 2.0: status = "GOOD"
                else: status = "weak"
                pf_str = f"{test['profit_factor']:.2f}" if test['profit_factor'] != float('inf') else "inf"
                print(f"  {symbol}: {test['trades']}t OOS, {test['win_rate']:.0f}% WR, PF {pf_str} [{status}]")
            else: print(f"  {symbol}: No trades")
    print(f"\n{'='*70}\nDISCOVERY RESULTS\n{'='*70}")
    print(f"PERFECT (100% WR OOS): {perfect}\nEXCELLENT (PF >= 5.0): {excellent}\nVALIDATED (PF >= 3.0): {validated}")
    if perfect: print(f"\n*** NEW 100% WR SYMBOLS: {perfect} ***\nAdd these to DIVINE_ELITE!")
    if excellent: print(f"\n*** NEW EXCELLENT SYMBOLS: {excellent} ***\nAdd these to SOVEREIGN_ELITE!")
    print(f"{'='*70}\n")

if __name__ == "__main__":
    main()
