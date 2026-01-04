#!/usr/bin/env python3
"""
New Symbol Search
==================
Tests additional symbols to find new high-performers for the portfolio.

Usage:
    python new_symbol_search.py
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

# Candidates to test - high volatility symbols
# Quantum, EV, Biotech, Crypto miners, Meme stocks, SPACs, etc.
CANDIDATES = [
    # Quantum/Tech (some already tested)
    'IonQ', 'RGTI', 'QBTS', 'RIVN', 'LCID', 'FFIE', 'MULN', 'GOEV', 'FSR',
    # Crypto miners
    'MARA', 'CLSK', 'BTBT', 'HUT', 'BTDR', 'CIFR',
    # Biotech (volatile)
    'NVAX', 'SAVA', 'BMRN', 'SRPT', 'CRSP', 'BEAM', 'NTLA',
    # Tech/Volatility
    'PLTR', 'SNOW', 'UPST', 'PATH', 'COIN', 'HOOD', 'SOFI', 'AFRM',
    # Meme/High volatility
    'BBBY', 'CLOV', 'WISH', 'NKLA', 'SPCE', 'TLRY', 'SNDL', 'CGC',
    # Small caps with potential
    'GEVO', 'PLUG', 'BLNK', 'EVGO', 'CHPT', 'BEEM',
    # Others
    'RUM', 'DWAC', 'DJT', 'SMCI', 'SOUN', 'VFS', 'GRAB',
]

PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}


def get_data(symbol, interval, days):
    """Fetch data."""
    try:
        ticker = yf.Ticker(symbol)
        if interval in ['5m', '15m', '30m']:
            period = f"{min(days, 60)}d"
        else:
            period = f"{days}d"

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


def should_skip_regime(regime):
    """Check if should skip based on regime."""
    if 'BULLISH' in regime:
        return True
    if 'RANGING' in regime:
        return True
    return False


def test_symbol(symbol, days=60):
    """Test a single symbol."""
    df = get_data(symbol, "15m", days)
    if df is None or len(df) < 150:
        return None

    scorer = UnifiedSignalScorer()
    adx = calculate_adx(df)

    results = {'long': [], 'short': []}

    for i in range(100, len(df) - 20):
        subset = df.iloc[:i+1]
        try:
            signal = scorer.generate_signal(subset, symbol)
        except:
            continue

        if abs(signal.score) < PARAMS['min_score']:
            continue

        is_long = signal.score > 0
        direction = 'long' if is_long else 'short'

        current_adx = adx.iloc[i] if i < len(adx) else 20
        prices = df['close'].iloc[:i+1]
        regime = get_regime(current_adx, prices)

        if should_skip_regime(regime):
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
        results[direction].append(pnl)

    # Calculate metrics
    metrics = {}
    for direction in ['long', 'short']:
        trades = results[direction]
        if len(trades) >= 10:
            wins = sum(1 for p in trades if p > 0)
            win_rate = wins / len(trades) * 100
            total_pnl = sum(trades)
            avg_pnl = np.mean(trades)
            gross_profit = sum(p for p in trades if p > 0)
            gross_loss = abs(sum(p for p in trades if p < 0))
            pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

            metrics[direction] = {
                'trades': len(trades),
                'win_rate': win_rate,
                'profit_factor': pf,
                'avg_pnl': avg_pnl,
                'total_pnl': total_pnl,
            }
        else:
            metrics[direction] = None

    return metrics


def main():
    print(f"\n{'='*80}")
    print(f"NEW SYMBOL SEARCH - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print(f"Testing {len(CANDIDATES)} candidate symbols...")
    print(f"{'='*80}\n")

    all_results = []

    for i, symbol in enumerate(CANDIDATES):
        print(f"[{i+1}/{len(CANDIDATES)}] Testing {symbol}...", end=" ", flush=True)
        metrics = test_symbol(symbol, days=60)

        if metrics is None:
            print("Skip (no data)")
            continue

        short_pf = metrics['short']['profit_factor'] if metrics.get('short') else 0
        long_pf = metrics['long']['profit_factor'] if metrics.get('long') else 0
        short_trades = metrics['short']['trades'] if metrics.get('short') else 0
        long_trades = metrics['long']['trades'] if metrics.get('long') else 0
        short_pnl = metrics['short']['total_pnl'] if metrics.get('short') else 0

        # Best direction
        if short_pf > long_pf:
            best_pf = short_pf
            best_dir = 'SHORT'
            best_trades = short_trades
        else:
            best_pf = long_pf
            best_dir = 'LONG'
            best_trades = long_trades

        if best_pf >= 1.0:
            all_results.append({
                'symbol': symbol,
                'best_direction': best_dir,
                'profit_factor': best_pf,
                'trades': best_trades,
                'short_pf': short_pf,
                'long_pf': long_pf,
                'short_pnl': short_pnl,
            })
            print(f"PF {best_pf:.2f} ({best_dir})")
        else:
            print(f"PF {best_pf:.2f} - below 1.0")

    # Sort by profit factor
    all_results.sort(key=lambda x: x['profit_factor'], reverse=True)

    print(f"\n{'='*80}")
    print("TOP NEW SYMBOLS (PF >= 1.3)")
    print(f"{'='*80}")
    print(f"{'Symbol':<8} {'Best Dir':>10} {'PF':>8} {'Trades':>8} {'Short PF':>10} {'Long PF':>10}")
    print("-" * 80)

    count = 0
    for r in all_results:
        if r['profit_factor'] >= 1.3:
            indicator = " ★★" if r['profit_factor'] >= 1.7 else " ★" if r['profit_factor'] >= 1.5 else ""
            print(f"{r['symbol']:<8} {r['best_direction']:>10} {r['profit_factor']:>7.2f} {r['trades']:>8} {r['short_pf']:>9.2f} {r['long_pf']:>9.2f}{indicator}")
            count += 1

    print(f"\n{'='*80}")
    print(f"Found {count} symbols with PF >= 1.3")

    # Recommend new portfolio additions
    new_short_only = [r['symbol'] for r in all_results if r['profit_factor'] >= 1.5 and r['best_direction'] == 'SHORT']

    print(f"\nPOTENTIAL SHORT_ONLY ADDITIONS: {new_short_only[:5]}")
    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
