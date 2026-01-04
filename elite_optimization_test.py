#!/usr/bin/env python3
"""
ELITE Optimization Test - Push for PF 10+!
============================================
Tests the ELITE portfolio (QBTS, SOUN, RIOT) with aggressive optimizations.

Usage:
    python elite_optimization_test.py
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

# Portfolio variants
PORTFOLIOS = {
    'ELITE_3': {'QBTS': 'SHORT_ONLY', 'SOUN': 'SHORT_ONLY', 'RIOT': 'SHORT_ONLY'},
    'QBTS_ONLY': {'QBTS': 'SHORT_ONLY'},  # PF 10.05 standalone!
    'TOP_2': {'QBTS': 'SHORT_ONLY', 'SOUN': 'SHORT_ONLY'},
    'SOUN_ONLY': {'SOUN': 'SHORT_ONLY'},  # 90.9% win rate!
}

# Ultimate filters
BEST_DAYS = [0, 3]  # Monday, Thursday
BEST_HOURS = [9, 10, 14]

# Test configurations
CONFIGS = [
    # Baseline - current best
    {'name': 'ELITE Score 75 (baseline)', 'portfolio': 'ELITE_3', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # Higher thresholds
    {'name': 'ELITE Score 80', 'portfolio': 'ELITE_3', 'min_score': 80, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'ELITE Score 85', 'portfolio': 'ELITE_3', 'min_score': 85, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # QBTS only (PF 10.05!)
    {'name': 'QBTS Score 65', 'portfolio': 'QBTS_ONLY', 'min_score': 65, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'QBTS Score 75', 'portfolio': 'QBTS_ONLY', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'QBTS Score 80', 'portfolio': 'QBTS_ONLY', 'min_score': 80, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # SOUN only (90.9% WR!)
    {'name': 'SOUN Score 65', 'portfolio': 'SOUN_ONLY', 'min_score': 65, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'SOUN Score 75', 'portfolio': 'SOUN_ONLY', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # TOP 2 (QBTS + SOUN)
    {'name': 'TOP2 Score 75', 'portfolio': 'TOP_2', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'TOP2 Score 80', 'portfolio': 'TOP_2', 'min_score': 80, 'stop_loss': 4.0, 'trail_pct': 1.5},

    # Trail variations on ELITE
    {'name': 'ELITE Trail 1.0%', 'portfolio': 'ELITE_3', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.0},
    {'name': 'ELITE Trail 2.0%', 'portfolio': 'ELITE_3', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 2.0},

    # Stop loss variations on ELITE
    {'name': 'ELITE SL 3%', 'portfolio': 'ELITE_3', 'min_score': 75, 'stop_loss': 3.0, 'trail_pct': 1.5},
    {'name': 'ELITE SL 5%', 'portfolio': 'ELITE_3', 'min_score': 75, 'stop_loss': 5.0, 'trail_pct': 1.5},
]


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
    portfolio = PORTFOLIOS[config['portfolio']]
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
    print(f"🏆🏆🏆 ELITE OPTIMIZATION TEST - PUSH FOR PF 10+! 🏆🏆🏆")
    print(f"{'='*80}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}\n")

    results = []
    for config in CONFIGS:
        print(f"Testing: {config['name']}...", flush=True)
        result = test_configuration(config, days=60)
        if result:
            results.append(result)
            indicator = "🏆🏆🏆" if result['profit_factor'] >= 12.0 else "🏆🏆" if result['profit_factor'] >= 10.0 else "🏆" if result['profit_factor'] >= 8.0 else "🔥" if result['profit_factor'] >= 6.0 else "⭐" if result['profit_factor'] >= 4.0 else ""
            print(f"  → {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}, {result['total_pnl']:.1f}% P&L {indicator}")
        else:
            print("  → No trades")

    print(f"\n{'='*80}")
    print("ELITE OPTIMIZATION RESULTS")
    print(f"{'='*80}")
    print(f"{'Configuration':<28} {'Port':>10} {'Trades':>7} {'WR':>7} {'PF':>8} {'P&L':>10}")
    print("-" * 80)

    for r in sorted(results, key=lambda x: -x['profit_factor']):
        indicator = " 🏆🏆🏆" if r['profit_factor'] >= 12.0 else " 🏆🏆" if r['profit_factor'] >= 10.0 else " 🏆" if r['profit_factor'] >= 8.0 else " 🔥" if r['profit_factor'] >= 6.0 else ""
        print(f"{r['name']:<28} {r['portfolio']:>10} {r['trades']:>7} {r['win_rate']:>6.1f}% {r['profit_factor']:>7.2f} {r['total_pnl']:>9.1f}%{indicator}")

    if results:
        best = max(results, key=lambda x: x['profit_factor'])
        print(f"\n{'='*80}")
        print("🏆🏆🏆 BEST RESULT 🏆🏆🏆")
        print(f"{'='*80}")
        print(f"{best['name']}: PF {best['profit_factor']:.2f}, {best['win_rate']:.1f}% WR, {best['trades']} trades")

        if best['profit_factor'] >= 12.0:
            print(f"\n🏆🏆🏆 PF 12.0+ ACHIEVED! LEGENDARY! 🏆🏆🏆")
        elif best['profit_factor'] >= 10.0:
            print(f"\n🏆🏆 PF 10.0+ ACHIEVED! ELITE PERFORMANCE! 🏆🏆")
        print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
