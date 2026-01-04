#!/usr/bin/env python3
"""
Out-of-Sample Validation Test
==============================
Tests if our LEGENDARY strategy generalizes to unseen data.

Methodology:
- Split data into train (first 40 days) and test (last 20 days)
- Validate that strategy works on both periods
- Check for overfitting

Usage:
    python oos_validation_test.py
"""

import sys
from datetime import datetime, timedelta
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

# LEGENDARY configuration
ELITE_PORTFOLIO = {
    'QBTS': 'SHORT_ONLY',
    'SOUN': 'SHORT_ONLY',
    'RIOT': 'SHORT_ONLY',
}

# Also test ULTRA portfolio
ULTRA_PORTFOLIO = {
    'BBBY': 'SHORT_ONLY',
    'CHPT': 'SHORT_ONLY',
    'LCID': 'SHORT_ONLY',
    'RGTI': 'SHORT_ONLY',
    'BEEM': 'SHORT_ONLY',
    'BLNK': 'SHORT_ONLY',
    'QUBT': 'SHORT_ONLY',
    'QBTS': 'SHORT_ONLY',
    'SOUN': 'SHORT_ONLY',
    'RIOT': 'SHORT_ONLY',
    'ARQQ': 'SHORT_ONLY',
    'UPST': 'SHORT_ONLY',
    'AFRM': 'SHORT_ONLY',
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

# Configurations to validate
CONFIGS = [
    {'name': 'LEGENDARY (Score 85)', 'portfolio': ELITE_PORTFOLIO, 'min_score': 85, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'ELITE Trail 1.0%', 'portfolio': ELITE_PORTFOLIO, 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.0},
    {'name': 'ULTRA Score 65', 'portfolio': ULTRA_PORTFOLIO, 'min_score': 65, 'stop_loss': 4.0, 'trail_pct': 1.5},
    {'name': 'ULTRA Score 75', 'portfolio': ULTRA_PORTFOLIO, 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5},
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


def should_trade(regime, is_long, symbol, entry_time, vix_value, portfolio):
    """Check filters."""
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


def backtest_period(config, df_dict, vix_df, start_idx, end_idx):
    """Backtest on a specific period."""
    scorer = UnifiedSignalScorer()
    all_trades = []
    portfolio = config['portfolio']

    for symbol, direction_rule in portfolio.items():
        if symbol not in df_dict or df_dict[symbol] is None:
            continue

        df = df_dict[symbol]
        if len(df) < end_idx:
            continue

        adx = calculate_adx(df)

        for i in range(max(100, start_idx), min(end_idx, len(df) - 20)):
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

            if not should_trade(regime, is_long, symbol, entry_time, vix_value, portfolio):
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
            all_trades.append({'pnl': pnl, 'is_win': pnl > 0})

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
    print(f"OUT-OF-SAMPLE VALIDATION TEST")
    print(f"{'='*80}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Methodology: Train on first 40 days, Test on last 20 days")
    print(f"{'='*80}\n")

    # Fetch all data
    print("Fetching data...")
    all_symbols = set(ELITE_PORTFOLIO.keys()) | set(ULTRA_PORTFOLIO.keys())
    df_dict = {}
    for symbol in all_symbols:
        df = get_data(symbol, "15m", 60)
        if df is not None:
            df_dict[symbol] = df
            print(f"  {symbol}: {len(df)} bars")

    vix_df = get_vix_data(60)

    # Calculate split point (approximately 2/3 for train, 1/3 for test)
    sample_df = list(df_dict.values())[0]
    total_bars = len(sample_df)
    train_end = int(total_bars * 0.67)  # First 67% for training
    test_start = train_end
    test_end = total_bars - 20  # Leave room for trades

    print(f"\nData split:")
    print(f"  Training: bars 100-{train_end} (~40 days)")
    print(f"  Testing:  bars {test_start}-{test_end} (~20 days)")
    print()

    results = []
    for config in CONFIGS:
        print(f"Validating: {config['name']}...")

        # Train period
        train_result = backtest_period(config, df_dict, vix_df, 100, train_end)

        # Test period (out-of-sample)
        test_result = backtest_period(config, df_dict, vix_df, test_start, test_end)

        if train_result and test_result:
            results.append({
                'name': config['name'],
                'train_trades': train_result['trades'],
                'train_wr': train_result['win_rate'],
                'train_pf': train_result['profit_factor'],
                'train_pnl': train_result['total_pnl'],
                'test_trades': test_result['trades'],
                'test_wr': test_result['win_rate'],
                'test_pf': test_result['profit_factor'],
                'test_pnl': test_result['total_pnl'],
            })

            # Check for overfitting
            pf_decay = (train_result['profit_factor'] - test_result['profit_factor']) / train_result['profit_factor'] * 100
            status = "VALIDATED" if test_result['profit_factor'] >= 2.0 else "WEAK" if test_result['profit_factor'] >= 1.5 else "OVERFIT"

            print(f"  Train: {train_result['trades']} trades, {train_result['win_rate']:.1f}% WR, PF {train_result['profit_factor']:.2f}")
            print(f"  Test:  {test_result['trades']} trades, {test_result['win_rate']:.1f}% WR, PF {test_result['profit_factor']:.2f}")
            print(f"  PF Decay: {pf_decay:+.1f}% -> {status}")
            print()

    print(f"\n{'='*80}")
    print("OUT-OF-SAMPLE VALIDATION RESULTS")
    print(f"{'='*80}")
    print(f"{'Strategy':<25} {'Train PF':>10} {'Test PF':>10} {'Decay':>8} {'Status':>12}")
    print("-" * 70)

    for r in sorted(results, key=lambda x: -x['test_pf']):
        pf_decay = (r['train_pf'] - r['test_pf']) / r['train_pf'] * 100
        status = "VALIDATED" if r['test_pf'] >= 2.0 else "WEAK" if r['test_pf'] >= 1.5 else "OVERFIT"
        print(f"{r['name']:<25} {r['train_pf']:>9.2f} {r['test_pf']:>9.2f} {pf_decay:>7.1f}% {status:>12}")

    if results:
        best_oos = max(results, key=lambda x: x['test_pf'])
        print(f"\n{'='*80}")
        print("BEST OUT-OF-SAMPLE PERFORMANCE")
        print(f"{'='*80}")
        print(f"{best_oos['name']}")
        print(f"  Train: PF {best_oos['train_pf']:.2f}, {best_oos['train_trades']} trades")
        print(f"  Test:  PF {best_oos['test_pf']:.2f}, {best_oos['test_trades']} trades")

        if best_oos['test_pf'] >= 3.0:
            print(f"\n  EXCELLENT: Strategy shows strong out-of-sample performance!")
        elif best_oos['test_pf'] >= 2.0:
            print(f"\n  GOOD: Strategy validates well on unseen data")
        elif best_oos['test_pf'] >= 1.5:
            print(f"\n  CAUTION: Some edge retained but weaker than in-sample")
        else:
            print(f"\n  WARNING: Possible overfitting detected")

        print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
