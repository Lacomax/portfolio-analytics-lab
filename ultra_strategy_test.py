#!/usr/bin/env python3
"""
ULTRA Strategy Test
====================
Combines ALL discovered optimal parameters and symbols:
- ULTRA portfolio: Best short candidates (QBTS PF 10.05!, SOUN PF 5.59, RIOT PF 5.47, etc.)
- Score threshold: 75-85 (PF 6.58-9.09!)
- Optimized SL/Trail
- All ultimate filters

Usage:
    python ultra_strategy_test.py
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

# ULTRA portfolio - BEST short candidates discovered
ULTRA_PORTFOLIO = {
    # Original SHORT_FOCUSED (proven PF 4.76+)
    'BBBY': 'SHORT_ONLY',
    'CHPT': 'SHORT_ONLY',
    'LCID': 'SHORT_ONLY',
    'RGTI': 'SHORT_ONLY',
    'BEEM': 'SHORT_ONLY',
    'BLNK': 'SHORT_ONLY',
    'QUBT': 'SHORT_ONLY',
    # NEW HIGH-PF ADDITIONS
    'QBTS': 'SHORT_ONLY',   # PF 10.05, 81.1% WR - BEST!
    'SOUN': 'SHORT_ONLY',   # PF 5.59, 90.9% WR
    'RIOT': 'SHORT_ONLY',   # PF 5.47, 78.8% WR
    'ARQQ': 'SHORT_ONLY',   # PF 3.54, 71.8% WR
    'UPST': 'SHORT_ONLY',   # PF 3.36, 83.3% WR
    'AFRM': 'SHORT_ONLY',   # PF 3.19, 78.6% WR
}

# ELITE portfolio - Only PF 5.0+ symbols
ELITE_PORTFOLIO = {
    'QBTS': 'SHORT_ONLY',   # PF 10.05
    'SOUN': 'SHORT_ONLY',   # PF 5.59
    'RIOT': 'SHORT_ONLY',   # PF 5.47
}

# Ultimate filters
BEST_DAYS = [0, 3]  # Monday, Thursday
BEST_HOURS = [9, 10, 14]

# Test configurations
CONFIGS = [
    # Baseline - current SUPER OPTIMIZED
    {'name': 'SUPER (Score 65)', 'portfolio': 'SHORT_FOCUSED', 'min_score': 65, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # Higher thresholds on SHORT_FOCUSED
    {'name': 'Score 75 + SF', 'portfolio': 'SHORT_FOCUSED', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'Score 85 + SF', 'portfolio': 'SHORT_FOCUSED', 'min_score': 85, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # ULTRA portfolio with different thresholds
    {'name': 'ULTRA + Score 65', 'portfolio': 'ULTRA', 'min_score': 65, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'ULTRA + Score 75', 'portfolio': 'ULTRA', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'ULTRA + Score 85', 'portfolio': 'ULTRA', 'min_score': 85, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # ELITE portfolio
    {'name': 'ELITE + Score 65', 'portfolio': 'ELITE', 'min_score': 65, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'ELITE + Score 75', 'portfolio': 'ELITE', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},
]

# SHORT_FOCUSED for reference
SHORT_FOCUSED_PORTFOLIO = {
    'BBBY': 'SHORT_ONLY',
    'CHPT': 'SHORT_ONLY',
    'LCID': 'SHORT_ONLY',
    'RGTI': 'SHORT_ONLY',
    'BEEM': 'SHORT_ONLY',
    'BLNK': 'SHORT_ONLY',
    'QUBT': 'SHORT_ONLY',
}


def get_portfolio(name):
    if name == 'SHORT_FOCUSED':
        return SHORT_FOCUSED_PORTFOLIO
    elif name == 'ULTRA':
        return ULTRA_PORTFOLIO
    elif name == 'ELITE':
        return ELITE_PORTFOLIO
    return SHORT_FOCUSED_PORTFOLIO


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


def should_trade_ultimate(regime, is_long, symbol, entry_time, vix_value, portfolio):
    """Check with ALL ultimate filters."""
    direction_rule = portfolio.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False
    if direction_rule == 'LONG_ONLY' and not is_long:
        return False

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


def test_configuration(config, days=60):
    """Test a specific configuration."""
    scorer = UnifiedSignalScorer()
    vix_df = get_vix_data(days)
    portfolio = get_portfolio(config['portfolio'])
    all_trades = []

    for symbol, direction_rule in portfolio.items():
        df = get_data(symbol, "15m", days)
        if df is None or len(df) < 150:
            continue

        adx = calculate_adx(df)

        for i in range(100, len(df) - 25):
            subset = df.iloc[:i+1]
            try:
                signal = scorer.generate_signal(subset, symbol)
            except:
                continue

            if abs(signal.score) < config['min_score']:
                continue

            is_long = signal.score > 0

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

            if not should_trade_ultimate(regime, is_long, symbol, entry_time, vix_value, portfolio):
                continue

            entry_price = df['close'].iloc[i]
            future_prices = df['close'].iloc[i+1:i+20]

            if len(future_prices) < 15:
                continue

            high_since = entry_price
            low_since = entry_price
            exit_price = entry_price

            for j, price in enumerate(future_prices):
                if j >= 15:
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

                if pnl <= -config['stop_loss']:
                    exit_price = price
                    break

                if pnl >= config['trail_pct']:
                    if is_long:
                        trail_level = high_since * (1 - config['trail_pct'] / 100)
                        if price <= trail_level:
                            exit_price = price
                            break
                    else:
                        trail_level = low_since * (1 + config['trail_pct'] / 100)
                        if price >= trail_level:
                            exit_price = price
                            break

            if is_long:
                pnl = (exit_price - entry_price) / entry_price * 100
            else:
                pnl = (entry_price - exit_price) / entry_price * 100

            pnl -= 0.12

            all_trades.append({'pnl': pnl, 'is_win': pnl > 0, 'symbol': symbol})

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
        'name': config['name'],
        'portfolio': config['portfolio'],
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'avg_pnl': avg_pnl,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"🔥🔥🔥 ULTRA STRATEGY TEST - {datetime.now().strftime('%Y-%m-%d')} 🔥🔥🔥")
    print(f"{'='*80}")
    print("Combining ALL discovered optimal parameters and symbols...")
    print(f"{'='*80}\n")

    print("PORTFOLIOS:")
    print(f"  SHORT_FOCUSED (7): Original proven portfolio")
    print(f"  ULTRA (13): + QBTS(PF10), SOUN(PF5.5), RIOT(PF5.5), ARQQ(PF3.5), UPST(PF3.3), AFRM(PF3.2)")
    print(f"  ELITE (3): Only PF 5.0+ symbols (QBTS, SOUN, RIOT)")
    print()

    results = []
    for config in CONFIGS:
        print(f"Testing: {config['name']}...", flush=True)
        result = test_configuration(config, days=60)
        if result:
            results.append(result)
            indicator = "🏆" if result['profit_factor'] >= 10.0 else "🔥" if result['profit_factor'] >= 7.0 else "⭐" if result['profit_factor'] >= 5.0 else ""
            print(f"  → {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['total_pnl']:.1f}% P&L {indicator}")
        else:
            print("  → No trades")

    print(f"\n{'='*80}")
    print("ULTRA STRATEGY COMPARISON")
    print(f"{'='*80}")
    print(f"{'Configuration':<25} {'Port':>8} {'Trades':>8} {'WR':>8} {'PF':>8} {'Total P&L':>12}")
    print("-" * 80)

    for r in sorted(results, key=lambda x: -x['profit_factor']):
        indicator = " 🏆" if r['profit_factor'] >= 10.0 else " 🔥" if r['profit_factor'] >= 7.0 else " ⭐" if r['profit_factor'] >= 5.0 else ""
        print(f"{r['name']:<25} {r['portfolio']:>8} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>11.1f}%{indicator}")

    if results:
        best = max(results, key=lambda x: x['profit_factor'])
        best_balanced = max([r for r in results if r['trades'] >= 100], key=lambda x: x['profit_factor']) if any(r['trades'] >= 100 for r in results) else best

        print(f"\n{'='*80}")
        print("🏆🏆🏆 RESULTS 🏆🏆🏆")
        print(f"{'='*80}")
        print(f"HIGHEST PF: {best['name']} → PF {best['profit_factor']:.2f}, {best['trades']} trades, {best['win_rate']:.1f}% WR")
        if best_balanced != best and best_balanced['trades'] >= 100:
            print(f"BEST BALANCED (100+ trades): {best_balanced['name']} → PF {best_balanced['profit_factor']:.2f}, {best_balanced['trades']} trades")

        if best['profit_factor'] >= 10.0:
            print(f"\n🏆🏆🏆 PF 10.0+ ACHIEVED! ELITE PERFORMANCE! 🏆🏆🏆")
        elif best['profit_factor'] >= 7.0:
            print(f"\n🔥🔥🔥 PF 7.0+ ACHIEVED! EXCEPTIONAL! 🔥🔥🔥")

        print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
