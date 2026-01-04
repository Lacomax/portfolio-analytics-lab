#!/usr/bin/env python3
"""
Find Perfect Symbols
=====================
Searches for symbols with QUBT-like characteristics:
- Very high win rate (>90%)
- Short direction works best
- HIGH volatility + downtrend = profitable shorts

Sectors to search:
- More Quantum Computing
- AI/ML Companies
- Meme Stocks
- Speculative Tech
- Crypto Miners
- SPACs
- Recent IPOs

Usage:
    python find_perfect_symbols.py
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

# Candidate symbols by sector
CANDIDATES = {
    'QUANTUM_COMPUTING': ['QUBT', 'IONQ', 'RGTI', 'QBTS', 'ARQQ'],
    'AI_ML': ['SOUN', 'AI', 'PLTR', 'PATH', 'BBAI', 'BIGC'],
    'CRYPTO_MINERS': ['RIOT', 'MARA', 'BITF', 'CLSK', 'HUT', 'HIVE'],
    'EV_CLEAN': ['CHPT', 'BLNK', 'BEEM', 'PLUG', 'FCEL', 'BE', 'EVGO', 'PTRA'],
    'SPAC_TECH': ['LCID', 'RIVN', 'PSFE', 'VIEW', 'DNA', 'JOBY', 'LILM', 'VLD'],
    'BIOTECH': ['NVAX', 'MRNA', 'SRNE', 'INO', 'VXRT', 'ATOS'],
    'FINTECH': ['UPST', 'AFRM', 'SOFI', 'HOOD', 'COIN', 'NU'],
    'MEME_SPEC': ['AMC', 'GME', 'TLRY', 'SNDL', 'CLOV', 'WKHS', 'GOEV'],
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

PARAMS = {
    'min_score': 75,
    'stop_loss': 4.0,
    'trail_pct': 1.5,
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


def calculate_adx(df, period=14):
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


def should_trade_short(regime, entry_time, vix_value):
    """Check filters for short trade."""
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


def test_symbol_short(symbol, vix_df, days=60):
    """Test a symbol as SHORT_ONLY."""
    scorer = UnifiedSignalScorer()
    all_trades = []

    df = get_data(symbol, "15m", days)
    if df is None or len(df) < 150:
        return None

    adx = calculate_adx(df)

    for i in range(100, len(df) - 20):
        subset = df.iloc[:i+1]
        try:
            signal = scorer.generate_signal(subset, symbol)
        except:
            continue

        # Only take SHORT signals
        if signal.score >= 0:
            continue
        if abs(signal.score) < PARAMS['min_score']:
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

        if not should_trade_short(regime, entry_time, vix_value):
            continue

        entry_price = df['close'].iloc[i]
        future_prices = df['close'].iloc[i+1:i+PARAMS['max_bars']+5]

        if len(future_prices) < PARAMS['max_bars']:
            continue

        low_since = entry_price
        exit_price = entry_price

        for j, price in enumerate(future_prices):
            if j >= PARAMS['max_bars']:
                exit_price = price
                break

            if price < low_since:
                low_since = price

            pnl = (entry_price - price) / entry_price * 100

            if pnl <= -PARAMS['stop_loss']:
                exit_price = price
                break

            if pnl >= PARAMS['trail_pct']:
                trail_level = low_since * (1 + PARAMS['trail_pct'] / 100)
                if price >= trail_level:
                    exit_price = price
                    break

        pnl = (entry_price - exit_price) / entry_price * 100
        pnl -= 0.12

        all_trades.append({'pnl': pnl, 'is_win': pnl > 0})

    if not all_trades or len(all_trades) < 3:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total * 100
    total_pnl = sum(t['pnl'] for t in all_trades)

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'symbol': symbol,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"FIND PERFECT SYMBOLS - Looking for QUBT-like performers")
    print(f"{'='*80}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Target: Win Rate > 90%, PF > 10")
    print(f"Params: Score {PARAMS['min_score']}, SL {PARAMS['stop_loss']}%, Trail {PARAMS['trail_pct']}%")
    print(f"{'='*80}\n")

    vix_df = get_vix_data(60)

    all_results = []
    perfect_candidates = []
    excellent_candidates = []

    for sector, symbols in CANDIDATES.items():
        print(f"\n--- {sector} ---")
        for symbol in symbols:
            print(f"  {symbol}...", end=" ", flush=True)
            result = test_symbol_short(symbol, vix_df, days=60)
            if result:
                all_results.append({**result, 'sector': sector})

                if result['win_rate'] >= 95:
                    indicator = "*** PERFECT ***"
                    perfect_candidates.append(result['symbol'])
                elif result['win_rate'] >= 90:
                    indicator = "** EXCELLENT **"
                    excellent_candidates.append(result['symbol'])
                elif result['win_rate'] >= 85:
                    indicator = "* GREAT *"
                elif result['profit_factor'] >= 10:
                    indicator = "** HIGH PF **"
                else:
                    indicator = ""

                pf_str = f"{result['profit_factor']:.2f}" if result['profit_factor'] != float('inf') else "∞"
                print(f"{result['trades']} trades, {result['win_rate']:.1f}% WR, PF {pf_str} {indicator}")
            else:
                print("No trades")

    # Sort by win rate
    all_results.sort(key=lambda x: -x['win_rate'])

    print(f"\n{'='*80}")
    print(f"TOP SYMBOLS BY WIN RATE")
    print(f"{'='*80}")
    print(f"{'Symbol':<8} {'Sector':<18} {'Trades':>8} {'WR':>8} {'PF':>10} {'P&L':>10}")
    print("-" * 70)

    for r in all_results[:20]:
        pf_str = f"{r['profit_factor']:.2f}" if r['profit_factor'] != float('inf') else "∞"
        if r['win_rate'] >= 95:
            indicator = " *** PERFECT"
        elif r['win_rate'] >= 90:
            indicator = " ** EXCELLENT"
        elif r['win_rate'] >= 85:
            indicator = " * GREAT"
        else:
            indicator = ""
        print(f"{r['symbol']:<8} {r['sector']:<18} {r['trades']:>8} {r['win_rate']:>7.1f}% {pf_str:>10} {r['total_pnl']:>9.1f}%{indicator}")

    print(f"\n{'='*80}")
    print(f"PERFECT CANDIDATES (WR >= 95%)")
    print(f"{'='*80}")
    if perfect_candidates:
        print(f"Symbols: {perfect_candidates}")
        print("These symbols are similar to QUBT!")
    else:
        print("None found with >= 95% win rate")

    print(f"\n{'='*80}")
    print(f"EXCELLENT CANDIDATES (WR >= 90%)")
    print(f"{'='*80}")
    if excellent_candidates:
        print(f"Symbols: {excellent_candidates}")
    else:
        print("None found with >= 90% win rate")

    # Best overall
    if all_results:
        best = all_results[0]
        pf_str = f"{best['profit_factor']:.2f}" if best['profit_factor'] != float('inf') else "∞"
        print(f"\n{'='*80}")
        print(f"BEST SYMBOL FOUND")
        print(f"{'='*80}")
        print(f"Symbol: {best['symbol']} ({best['sector']})")
        print(f"Win Rate: {best['win_rate']:.1f}%")
        print(f"Profit Factor: {pf_str}")
        print(f"Trades: {best['trades']}")
        print(f"Total P&L: {best['total_pnl']:.1f}%")
        print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
