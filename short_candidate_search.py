#!/usr/bin/env python3
"""
Short Candidate Search
=======================
Searches for additional short-only candidates using the optimized strategy.

Usage:
    python short_candidate_search.py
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

# Candidates to test as SHORT_ONLY
# Focus on high-volatility stocks that may work well for shorts
CANDIDATES = [
    # EV/Clean Energy (often volatile, good short candidates)
    'RIVN', 'NKLA', 'GOEV', 'FSR', 'RIDE', 'VLCN', 'FFIE',
    # Tech/Growth with high volatility
    'PLTR', 'SOFI', 'UPST', 'AFRM', 'HOOD', 'COIN',
    # Meme/Speculative
    'AMC', 'GME', 'SPCE', 'WISH', 'CLOV',
    # Biotech with volatility
    'MRNA', 'BNTX', 'NVAX',
    # Crypto-adjacent
    'MARA', 'RIOT', 'HUT', 'BITF', 'CLSK',
    # Quantum/AI hype
    'IONQ', 'ARQQ', 'QBTS', 'SOUN',
    # Other volatile
    'PLUG', 'FCEL', 'LAZR', 'OPEN', 'RDFN',
]

# Ultimate filters
BEST_DAYS = [0, 3]  # Monday, Thursday
BEST_HOURS = [9, 10, 14]

# Optimized params
PARAMS = {
    'min_score': 65,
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


def should_trade_short(regime, entry_time, vix_value):
    """Check if short trade should be taken."""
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

    for i in range(100, len(df) - 25):
        subset = df.iloc[:i+1]
        try:
            signal = scorer.generate_signal(subset, symbol)
        except:
            continue

        # Only take SHORT signals (negative score)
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

            # Short P&L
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
    print(f"SHORT CANDIDATE SEARCH - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print(f"Testing {len(CANDIDATES)} symbols as SHORT_ONLY candidates...")
    print(f"Using optimized params: Score {PARAMS['min_score']}, SL {PARAMS['stop_loss']}%, Trail {PARAMS['trail_pct']}%")
    print(f"{'='*80}\n")

    vix_df = get_vix_data(60)

    results = []
    for symbol in CANDIDATES:
        print(f"Testing {symbol}...", end=" ", flush=True)
        result = test_symbol_short(symbol, vix_df, days=60)
        if result:
            results.append(result)
            indicator = "✓" if result['profit_factor'] >= 2.0 else ""
            print(f"{result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f} {indicator}")
        else:
            print("No trades or insufficient data")

    print(f"\n{'='*80}")
    print("SHORT CANDIDATE RESULTS (sorted by PF)")
    print(f"{'='*80}")
    print(f"{'Symbol':<10} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Total P&L':>12}")
    print("-" * 55)

    # Sort by profit factor
    results_sorted = sorted(results, key=lambda x: -x['profit_factor'])

    good_candidates = []
    for r in results_sorted:
        indicator = " ★★★" if r['profit_factor'] >= 3.0 else " ★★" if r['profit_factor'] >= 2.0 else " ★" if r['profit_factor'] >= 1.5 else ""
        print(f"{r['symbol']:<10} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>11.1f}%{indicator}")
        if r['profit_factor'] >= 2.0 and r['trades'] >= 5:
            good_candidates.append(r['symbol'])

    print(f"\n{'='*80}")
    print("RECOMMENDED SHORT_ONLY ADDITIONS (PF >= 2.0)")
    print(f"{'='*80}")
    if good_candidates:
        print(f"Add to SHORT_FOCUSED portfolio: {good_candidates}")

        # Calculate combined potential
        combined_trades = sum(r['trades'] for r in results_sorted if r['symbol'] in good_candidates)
        combined_pnl = sum(r['total_pnl'] for r in results_sorted if r['symbol'] in good_candidates)
        print(f"\nPotential combined: {combined_trades} additional trades, {combined_pnl:.1f}% additional P&L")
    else:
        print("No candidates meet criteria (PF >= 2.0, 5+ trades)")

    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
