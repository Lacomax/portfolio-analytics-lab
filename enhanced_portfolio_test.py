#!/usr/bin/env python3
"""
Enhanced Portfolio Test
========================
Tests new high-performers combined with existing best symbols.

Usage:
    python enhanced_portfolio_test.py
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

# Original best portfolio
ORIGINAL_PORTFOLIO = {
    'QUBT': 'SHORT_ONLY',    # PF 1.90
    'WKHS': 'BIDIRECTIONAL', # PF 1.85
    'ARQQ': 'SHORT_ONLY',    # PF 1.34
    'LAZR': 'SHORT_ONLY',    # PF 1.25
}

# New discoveries to test
NEW_SYMBOLS = {
    'RUM': 'LONG_ONLY',      # PF 2.60 - Best new discovery!
    'BTDR': 'LONG_ONLY',     # PF 2.55 - Bitcoin miner
    'SNDL': 'LONG_ONLY',     # PF 2.45 - Cannabis
    'CLSK': 'LONG_ONLY',     # PF 2.24 - Bitcoin miner
    'BBBY': 'SHORT_ONLY',    # PF 2.07 - Meme stock
    'CLOV': 'LONG_ONLY',     # PF 2.03 - Healthcare
    'GEVO': 'LONG_ONLY',     # PF 2.02 - Clean energy
    'CHPT': 'SHORT_ONLY',    # PF 1.85 - EV charging
}

# Enhanced portfolio - combine best of both
ENHANCED_PORTFOLIO = {
    # Top new symbols
    'RUM': 'LONG_ONLY',      # PF 2.60
    'BTDR': 'LONG_ONLY',     # PF 2.55
    'SNDL': 'LONG_ONLY',     # PF 2.45
    'BBBY': 'SHORT_ONLY',    # PF 2.07
    # Original best
    'QUBT': 'SHORT_ONLY',    # PF 1.90
    'WKHS': 'BIDIRECTIONAL', # PF 1.85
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


def should_trade(regime, is_long, symbol, portfolio):
    """Check if we should trade."""
    direction_rule = portfolio.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False
    if direction_rule == 'LONG_ONLY' and not is_long:
        return False

    if 'BULLISH' in regime:
        return False
    if 'RANGING' in regime:
        return False

    return True


def test_portfolio(portfolio, name, days=60):
    """Test a portfolio."""
    scorer = UnifiedSignalScorer()
    all_trades = []

    for symbol, direction_rule in portfolio.items():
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

            if not should_trade(regime, is_long, symbol, portfolio):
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

            all_trades.append({
                'symbol': symbol,
                'pnl': pnl,
                'is_win': pnl > 0,
            })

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
        'name': name,
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"ENHANCED PORTFOLIO TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}\n")

    portfolios = [
        (ORIGINAL_PORTFOLIO, "ORIGINAL (QUBT+WKHS+ARQQ+LAZR)"),
        (NEW_SYMBOLS, "NEW SYMBOLS ONLY"),
        (ENHANCED_PORTFOLIO, "ENHANCED (Best Combined)"),
    ]

    results = []

    for portfolio, name in portfolios:
        print(f"Testing {name}...", flush=True)
        print(f"  Symbols: {list(portfolio.keys())}")
        result = test_portfolio(portfolio, name, days=60)
        if result:
            results.append(result)
            print(f"  → {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['total_pnl']:.1f}% P&L")
        print()

    print(f"{'='*80}")
    print("PORTFOLIO COMPARISON")
    print(f"{'='*80}")
    print(f"{'Portfolio':<35} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Total P&L':>12}")
    print("-" * 80)

    for r in results:
        indicator = " ★★" if r['profit_factor'] >= 2.0 else " ★" if r['profit_factor'] >= 1.7 else ""
        print(f"{r['name']:<35} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>11.1f}%{indicator}")

    # Calculate improvement
    if len(results) >= 2:
        orig = results[0]
        enhanced = results[-1]
        pf_improve = (enhanced['profit_factor'] - orig['profit_factor']) / orig['profit_factor'] * 100
        pnl_improve = enhanced['total_pnl'] - orig['total_pnl']

        print(f"\n{'='*80}")
        print("ENHANCEMENT RESULTS")
        print(f"{'='*80}")
        print(f"Original PF: {orig['profit_factor']:.2f} → Enhanced PF: {enhanced['profit_factor']:.2f} ({pf_improve:+.1f}%)")
        print(f"Original P&L: {orig['total_pnl']:.1f}% → Enhanced P&L: {enhanced['total_pnl']:.1f}% ({pnl_improve:+.1f}%)")

    print(f"\n{'='*80}")
    print("ENHANCED PORTFOLIO RECOMMENDATION")
    print(f"{'='*80}")
    print("""
RECOMMENDED ENHANCED PORTFOLIO:
- RUM:  LONG_ONLY   (PF 2.60 - Best discovery!)
- BTDR: LONG_ONLY   (PF 2.55 - Bitcoin miner)
- SNDL: LONG_ONLY   (PF 2.45 - Cannabis)
- BBBY: SHORT_ONLY  (PF 2.07 - Meme stock)
- QUBT: SHORT_ONLY  (PF 1.90 - Quantum)
- WKHS: BIDIRECTIONAL (PF 1.85 - EV)

Key insight: Adding LONG_ONLY symbols diversifies direction bias!
""")
    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
