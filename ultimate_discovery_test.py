#!/usr/bin/env python3
"""
Ultimate Discovery Test
========================
Tests combining newly discovered high-PF symbols with ELITE.

New Discoveries (from broad_symbol_search.py):
- QUBT: PF 39.61, 96.2% WR (INCREDIBLE!)
- BEEM: PF 342.96, 94.4% WR
- PSFE: PF 7.74
- TLRY: PF 6.27
- BE: PF 5.09

Goal: Find the ULTIMATE portfolio with highest PF.

Usage:
    python ultimate_discovery_test.py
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

# Portfolio configurations to test
PORTFOLIOS = {
    'ELITE_ORIGINAL': {
        'QBTS': 'SHORT_ONLY',
        'SOUN': 'SHORT_ONLY',
        'RIOT': 'SHORT_ONLY',
    },
    'QUBT_ONLY': {
        'QUBT': 'SHORT_ONLY',
    },
    'BEEM_ONLY': {
        'BEEM': 'SHORT_ONLY',
    },
    'ELITE_PLUS_QUBT': {
        'QBTS': 'SHORT_ONLY',
        'SOUN': 'SHORT_ONLY',
        'RIOT': 'SHORT_ONLY',
        'QUBT': 'SHORT_ONLY',
    },
    'TOP_DISCOVERIES': {
        'QUBT': 'SHORT_ONLY',
        'BEEM': 'SHORT_ONLY',
        'PSFE': 'SHORT_ONLY',
        'TLRY': 'SHORT_ONLY',
        'BE': 'SHORT_ONLY',
    },
    'QUANTUM_ELITE': {
        'QBTS': 'SHORT_ONLY',
        'QUBT': 'SHORT_ONLY',
        'RGTI': 'SHORT_ONLY',
        'IONQ': 'SHORT_ONLY',
    },
    'MEGA_PORTFOLIO': {
        'QBTS': 'SHORT_ONLY',
        'SOUN': 'SHORT_ONLY',
        'RIOT': 'SHORT_ONLY',
        'QUBT': 'SHORT_ONLY',
        'BEEM': 'SHORT_ONLY',
        'RGTI': 'SHORT_ONLY',
        'BLNK': 'SHORT_ONLY',
        'CHPT': 'SHORT_ONLY',
    },
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

# Test configurations
CONFIGS = [
    {'name': 'Score 85 Trail 1.5%', 'min_score': 85, 'stop_loss': 4.0, 'trail_pct': 1.5, 'max_bars': 15},
    {'name': 'Score 75 Trail 1.5%', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5, 'max_bars': 15},
    {'name': 'Score 75 Trail 1.0%', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.0, 'max_bars': 15},
    {'name': 'Score 65 Trail 1.5%', 'min_score': 65, 'stop_loss': 4.0, 'trail_pct': 1.5, 'max_bars': 15},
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


def should_trade(regime, is_long, entry_time, vix_value):
    """Check filters."""
    if is_long:
        return False  # SHORT_ONLY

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


def backtest_portfolio(portfolio, config, df_dict, vix_df):
    """Backtest a portfolio."""
    scorer = UnifiedSignalScorer()
    all_trades = []

    for symbol in portfolio:
        if symbol not in df_dict or df_dict[symbol] is None:
            continue

        df = df_dict[symbol]
        adx = calculate_adx(df)

        for i in range(100, len(df) - 20):
            subset = df.iloc[:i+1]
            try:
                signal = scorer.generate_signal(subset, symbol)
            except:
                continue

            # Only SHORT signals
            if signal.score >= 0:
                continue
            if abs(signal.score) < config['min_score']:
                continue

            is_long = False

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

            if not should_trade(regime, is_long, entry_time, vix_value):
                continue

            entry_price = df['close'].iloc[i]
            future_prices = df['close'].iloc[i+1:i+config['max_bars']+5]

            if len(future_prices) < config['max_bars']:
                continue

            low_since = entry_price
            exit_price = entry_price

            for j, price in enumerate(future_prices):
                if j >= config['max_bars']:
                    exit_price = price
                    break

                if price < low_since:
                    low_since = price

                # Short P&L
                pnl = (entry_price - price) / entry_price * 100

                if pnl <= -config['stop_loss']:
                    exit_price = price
                    break

                if pnl >= config['trail_pct']:
                    trail_level = low_since * (1 + config['trail_pct'] / 100)
                    if price >= trail_level:
                        exit_price = price
                        break

            pnl = (entry_price - exit_price) / entry_price * 100
            pnl -= 0.12

            all_trades.append({'pnl': pnl, 'is_win': pnl > 0, 'symbol': symbol})

    if not all_trades:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total * 100
    total_pnl = sum(t['pnl'] for t in all_trades)

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    return {
        'trades': total,
        'win_rate': win_rate,
        'profit_factor': pf,
        'total_pnl': total_pnl,
    }


def main():
    print(f"\n{'='*80}")
    print(f"ULTIMATE DISCOVERY TEST - Finding the BEST Portfolio")
    print(f"{'='*80}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Testing new discoveries: QUBT (PF 39.61), BEEM (PF 342.96)")
    print(f"{'='*80}\n")

    # Fetch all data
    print("Fetching data...")
    all_symbols = set()
    for portfolio in PORTFOLIOS.values():
        all_symbols.update(portfolio.keys())

    df_dict = {}
    for symbol in all_symbols:
        df = get_data(symbol, "15m", 60)
        if df is not None:
            df_dict[symbol] = df
            print(f"  {symbol}: {len(df)} bars")
        else:
            print(f"  {symbol}: No data")

    vix_df = get_vix_data(60)

    results = []

    for portfolio_name, portfolio in PORTFOLIOS.items():
        print(f"\n--- {portfolio_name} ({len(portfolio)} symbols) ---")

        for config in CONFIGS:
            result = backtest_portfolio(portfolio, config, df_dict, vix_df)
            if result:
                results.append({
                    'portfolio': portfolio_name,
                    'config': config['name'],
                    **result
                })
                indicator = " ***" if result['profit_factor'] >= 15.0 else " **" if result['profit_factor'] >= 10.0 else " *" if result['profit_factor'] >= 5.0 else ""
                print(f"  {config['name']}: {result['trades']} trades, {result['win_rate']:.1f}% WR, PF {result['profit_factor']:.2f}{indicator}")
            else:
                print(f"  {config['name']}: No trades")

    # Sort by PF
    results.sort(key=lambda x: -x['profit_factor'])

    print(f"\n{'='*80}")
    print(f"TOP 20 RESULTS (sorted by PF)")
    print(f"{'='*80}")
    print(f"{'Portfolio':<20} {'Config':<20} {'Trades':>8} {'WR':>8} {'PF':>10} {'P&L':>10}")
    print("-" * 80)

    for r in results[:20]:
        indicator = " ***" if r['profit_factor'] >= 15.0 else " **" if r['profit_factor'] >= 10.0 else " *" if r['profit_factor'] >= 5.0 else ""
        print(f"{r['portfolio']:<20} {r['config']:<20} {r['trades']:>8} {r['win_rate']:>7.1f}% {r['profit_factor']:>9.2f} {r['total_pnl']:>9.1f}%{indicator}")

    if results:
        best = results[0]
        print(f"\n{'='*80}")
        print(f"ULTIMATE CHAMPION")
        print(f"{'='*80}")
        print(f"Portfolio: {best['portfolio']}")
        print(f"Config: {best['config']}")
        print(f"Trades: {best['trades']}")
        print(f"Win Rate: {best['win_rate']:.1f}%")
        print(f"Profit Factor: {best['profit_factor']:.2f}")
        print(f"Total P&L: {best['total_pnl']:.1f}%")
        print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
