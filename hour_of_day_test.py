#!/usr/bin/env python3
"""
Hour of Day Analysis
=====================
Tests which hours of the trading day perform best with optimized settings.

Usage:
    python hour_of_day_test.py
"""

import sys
from datetime import datetime
from pathlib import Path
from collections import defaultdict

try:
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

import yfinance as yf
from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer


def get_data_with_datetime(symbol, interval, days):
    """Fetch data preserving datetime index."""
    ticker = yf.Ticker(symbol)

    if interval in ['5m', '15m', '30m']:
        period = f"{min(days, 60)}d"
    else:
        period = f"{days}d"

    df = ticker.history(period=period, interval=interval)

    if df.empty:
        return None

    df = df.rename(columns={
        'Open': 'open',
        'High': 'high',
        'Low': 'low',
        'Close': 'close',
        'Volume': 'volume'
    })

    # Keep datetime index
    df = df[['open', 'high', 'low', 'close', 'volume']].copy()

    return df

# Best portfolio
PORTFOLIO = {
    'QUBT': 'SHORT_ONLY',
    'WKHS': 'BIDIRECTIONAL',
    'ARQQ': 'SHORT_ONLY',
    'LAZR': 'SHORT_ONLY',
}

PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}


def calculate_adx(df, period: int = 14):
    """Calculate ADX."""
    high_col = 'high' if 'high' in df.columns else 'High'
    low_col = 'low' if 'low' in df.columns else 'Low'
    close_col = 'close' if 'close' in df.columns else 'Close'

    high = df[high_col]
    low = df[low_col]
    close = df[close_col]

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
    """Get combined regime."""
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


def should_trade(regime, is_long, symbol):
    """Check if we should trade."""
    direction_rule = PORTFOLIO.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False

    if 'BULLISH' in regime:
        return False
    if 'RANGING' in regime:
        return False

    return True


def run_hour_analysis(days=60):
    """Analyze performance by hour of day."""
    scorer = UnifiedSignalScorer()

    hour_trades = defaultdict(list)

    for symbol, direction_rule in PORTFOLIO.items():
        print(f"Processing {symbol}...", flush=True)
        try:
            df = get_data_with_datetime(symbol, "15m", days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'
            adx = calculate_adx(df)

            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < PARAMS['min_score']:
                    continue

                is_long = signal.score > 0

                current_adx = adx.iloc[i] if i < len(adx) else 20
                prices = df[close_col].iloc[:i+1]
                regime = get_regime(current_adx, prices)

                if not should_trade(regime, is_long, symbol):
                    continue

                entry_price = df[close_col].iloc[i]
                future_prices = df[close_col].iloc[i+1:i+PARAMS['max_bars']+5]

                if len(future_prices) < PARAMS['max_bars']:
                    continue

                # Get hour of entry
                entry_time = df.index[i]
                try:
                    if hasattr(entry_time, 'hour'):
                        hour = entry_time.hour
                    else:
                        # Try to parse as timestamp
                        entry_time = pd.Timestamp(entry_time)
                        hour = entry_time.hour
                except:
                    continue

                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                pnl = 0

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

                hour_trades[hour].append({
                    'pnl': pnl,
                    'is_win': pnl > 0,
                })

        except Exception as e:
            print(f"  Error: {e}")
            continue

    return hour_trades


def main():
    print(f"\n{'='*80}")
    print(f"HOUR OF DAY ANALYSIS - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*80}")
    print(f"Portfolio: {', '.join(PORTFOLIO.keys())}")
    print(f"{'='*80}\n")

    hour_trades = run_hour_analysis(days=60)

    print(f"\n{'='*80}")
    print("PERFORMANCE BY HOUR (Market Hours)")
    print(f"{'='*80}")
    print(f"{'Hour':<8} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Avg P&L':>10} {'Total P&L':>12}")
    print("-" * 80)

    results = []
    for hour in sorted(hour_trades.keys()):
        if 9 <= hour <= 16:  # Market hours only
            trades = hour_trades[hour]
            if len(trades) < 10:
                continue

            wins = sum(1 for t in trades if t['is_win'])
            win_rate = wins / len(trades) * 100
            total_pnl = sum(t['pnl'] for t in trades)
            avg_pnl = np.mean([t['pnl'] for t in trades])

            gross_profit = sum(t['pnl'] for t in trades if t['pnl'] > 0)
            gross_loss = abs(sum(t['pnl'] for t in trades if t['pnl'] < 0))
            pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

            results.append({
                'hour': hour,
                'trades': len(trades),
                'win_rate': win_rate,
                'profit_factor': pf,
                'avg_pnl': avg_pnl,
                'total_pnl': total_pnl,
            })

    # Sort by profit factor
    results.sort(key=lambda x: x['profit_factor'], reverse=True)

    for r in results:
        indicator = ""
        if r['profit_factor'] >= 2.0:
            indicator = " ★★"
        elif r['profit_factor'] >= 1.5:
            indicator = " ★"
        elif r['profit_factor'] < 1.0:
            indicator = " ✗"

        hour_str = f"{r['hour']:02d}:00"
        print(f"{hour_str:<8} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['avg_pnl']:>9.2f}% {r['total_pnl']:>11.1f}%{indicator}")

    # Best and worst hours
    best_hours = [r['hour'] for r in results if r['profit_factor'] >= 1.5]
    worst_hours = [r['hour'] for r in results if r['profit_factor'] < 1.0]

    print(f"\n{'='*80}")
    print("RECOMMENDATIONS")
    print(f"{'='*80}")
    print(f"BEST HOURS (PF >= 1.5):  {[f'{h:02d}:00' for h in best_hours]}")
    print(f"AVOID HOURS (PF < 1.0): {[f'{h:02d}:00' for h in worst_hours]}")
    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
