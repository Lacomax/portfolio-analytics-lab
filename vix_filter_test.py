#!/usr/bin/env python3
"""
VIX-Based Filter Test
======================
Tests trading with VIX regime filtering.

Known from earlier analysis:
- VIX 25-35 (ELEVATED): 67.6% WR - AGGRESSIVE trading
- VIX 15-25 (NORMAL): 52.6% WR - Standard trading
- VIX 12-15 (LOW): 52.8% WR - Reduce size

Usage:
    python vix_filter_test.py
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


def get_vix_regime(vix_value):
    """Get VIX regime."""
    if vix_value >= 35:
        return 'PANIC'
    elif vix_value >= 25:
        return 'ELEVATED'
    elif vix_value >= 15:
        return 'NORMAL'
    elif vix_value >= 12:
        return 'LOW'
    else:
        return 'COMPLACENT'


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

    # Skip Wednesday
    try:
        if entry_time.dayofweek == 2:
            return False
    except:
        pass

    return True


def test_with_vix_filter(vix_filter=None, days=60):
    """Test portfolio with VIX filter."""
    scorer = UnifiedSignalScorer()
    vix_df = get_vix_data(days)

    all_trades = []
    filtered_out = 0
    vix_regime_trades = {'PANIC': [], 'ELEVATED': [], 'NORMAL': [], 'LOW': [], 'COMPLACENT': []}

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

            entry_time = df.index[i]
            if not should_trade(regime, is_long, symbol, entry_time):
                continue

            # Get VIX value
            vix_value = 20  # Default
            if vix_df is not None:
                try:
                    vix_idx = vix_df.index.get_indexer([entry_time], method='nearest')[0]
                    if vix_idx >= 0 and vix_idx < len(vix_df):
                        vix_value = vix_df['vix'].iloc[vix_idx]
                except:
                    pass

            vix_regime = get_vix_regime(vix_value)

            # Apply VIX filter
            if vix_filter is not None:
                if vix_filter == 'ELEVATED_ONLY' and vix_regime not in ['ELEVATED', 'PANIC']:
                    filtered_out += 1
                    continue
                elif vix_filter == 'SKIP_LOW' and vix_regime in ['LOW', 'COMPLACENT']:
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
            vix_regime_trades[vix_regime].append({'pnl': pnl, 'is_win': pnl > 0})

    if not all_trades:
        return None, vix_regime_trades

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
    }, vix_regime_trades


def main():
    print(f"\n{'='*80}")
    print(f"VIX-BASED FILTER TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print(f"Portfolio: {list(PORTFOLIO.keys())}")
    print(f"{'='*80}\n")

    # First, analyze by VIX regime
    result, vix_trades = test_with_vix_filter(None, days=60)

    print("PERFORMANCE BY VIX REGIME")
    print(f"{'='*80}")
    print(f"{'VIX Regime':<15} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10}")
    print("-" * 60)

    for regime in ['PANIC', 'ELEVATED', 'NORMAL', 'LOW', 'COMPLACENT']:
        trades = vix_trades[regime]
        if len(trades) >= 5:
            wins = sum(1 for t in trades if t['is_win'])
            win_rate = wins / len(trades) * 100
            gross_profit = sum(t['pnl'] for t in trades if t['pnl'] > 0)
            gross_loss = abs(sum(t['pnl'] for t in trades if t['pnl'] < 0))
            pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')
            avg_pnl = np.mean([t['pnl'] for t in trades])

            indicator = " ★" if pf >= 2.0 else ""
            print(f"{regime:<15} {len(trades):>8} {win_rate:>9.1f}% {pf:>7.2f} {avg_pnl:>9.2f}%{indicator}")

    # Test VIX filters
    print(f"\n{'='*80}")
    print("VIX FILTER COMPARISON")
    print(f"{'='*80}")
    print(f"{'Filter':<25} {'Trades':>8} {'Filtered':>10} {'WR':>8} {'PF':>8} {'Total P&L':>12}")
    print("-" * 80)

    filters = [
        (None, "No VIX Filter"),
        ('SKIP_LOW', "Skip Low VIX"),
        ('ELEVATED_ONLY', "Elevated VIX Only"),
    ]

    results = []
    for vix_filter, name in filters:
        result, _ = test_with_vix_filter(vix_filter, days=60)
        if result:
            result['name'] = name
            results.append(result)
            indicator = " ★" if result['profit_factor'] >= 2.5 else ""
            print(f"{name:<25} {result['trades']:>8} {result['filtered']:>10} {result['win_rate']:>7.1f}% {result['profit_factor']:>7.2f} {result['total_pnl']:>11.1f}%{indicator}")

    print(f"\n{'='*80}")


if __name__ == "__main__":
    main()
