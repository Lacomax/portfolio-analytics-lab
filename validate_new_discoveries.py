#!/usr/bin/env python3
"""
Validate New Discoveries
=========================
Out-of-sample validation for newly discovered high-WR symbols.

From find_perfect_symbols.py:
- SOUN: 94.4% WR, PF 10.55 (AI/ML)
- BLNK: 86.4% WR, PF 7.92 (EV/Clean)
- AFRM: 85.3% WR, PF 9.68 (Fintech)
- CLOV: 85.0% WR, PF 13.53 (Meme)
- RIOT: 85.2% WR, PF 12.01 (Crypto) - already in ELITE

Note: BEEM, PSFE, TLRY, BE were previously found to be OVERFIT.

Usage:
    python validate_new_discoveries.py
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

# NEW discoveries to validate (not previously tested)
NEW_DISCOVERIES = {
    'SOUN_ONLY': {
        'SOUN': 'SHORT_ONLY',
    },
    'BLNK_ONLY': {
        'BLNK': 'SHORT_ONLY',
    },
    'AFRM_ONLY': {
        'AFRM': 'SHORT_ONLY',
    },
    'CLOV_ONLY': {
        'CLOV': 'SHORT_ONLY',
    },
    'NEW_ELITE': {
        'SOUN': 'SHORT_ONLY',
        'BLNK': 'SHORT_ONLY',
        'AFRM': 'SHORT_ONLY',
        'CLOV': 'SHORT_ONLY',
    },
    'EXTENDED_ELITE': {
        'QBTS': 'SHORT_ONLY',
        'SOUN': 'SHORT_ONLY',
        'RIOT': 'SHORT_ONLY',
        'QUBT': 'SHORT_ONLY',
        'BLNK': 'SHORT_ONLY',
        'AFRM': 'SHORT_ONLY',
    },
}

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

# Configurations to validate
CONFIGS = [
    {'name': 'Score 85 Trail 1.5%', 'min_score': 85, 'stop_loss': 4.0, 'trail_pct': 1.5, 'max_bars': 15},
    {'name': 'Score 75 Trail 1.5%', 'min_score': 75, 'stop_loss': 4.0, 'trail_pct': 1.5, 'max_bars': 15},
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


def should_trade(regime, entry_time, vix_value):
    """Check filters."""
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


def backtest_period(portfolio, config, df_dict, vix_df, start_idx, end_idx):
    """Backtest on a specific period."""
    scorer = UnifiedSignalScorer()
    all_trades = []

    for symbol in portfolio:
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

            # Only SHORT signals
            if signal.score >= 0:
                continue
            if abs(signal.score) < config['min_score']:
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

            if not should_trade(regime, entry_time, vix_value):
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
    print(f"VALIDATE NEW DISCOVERIES - Out-of-Sample Validation")
    print(f"{'='*80}")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"Testing: SOUN, BLNK, AFRM, CLOV - Are they like QUBT?")
    print(f"{'='*80}\n")

    # Fetch all data
    print("Fetching data...")
    all_symbols = set()
    for portfolio in NEW_DISCOVERIES.values():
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

    # Calculate split point
    sample_df = df_dict.get('SOUN')
    if sample_df is None:
        sample_df = df_dict.get('BLNK')
    if sample_df is None:
        print("ERROR: No data for validation!")
        return

    total_bars = len(sample_df)
    train_end = int(total_bars * 0.67)
    test_start = train_end
    test_end = total_bars - 20

    print(f"\nData split:")
    print(f"  Training: bars 100-{train_end} (~40 days)")
    print(f"  Testing:  bars {test_start}-{test_end} (~20 days)")
    print()

    results = []
    validated_symbols = []
    overfit_symbols = []

    for portfolio_name, portfolio in NEW_DISCOVERIES.items():
        print(f"\n--- Validating {portfolio_name} ---")

        for config in CONFIGS:
            # Train period
            train_result = backtest_period(portfolio, config, df_dict, vix_df, 100, train_end)

            # Test period (out-of-sample)
            test_result = backtest_period(portfolio, config, df_dict, vix_df, test_start, test_end)

            if train_result and test_result:
                if test_result['profit_factor'] == float('inf'):
                    status = "PERFECT"
                elif test_result['profit_factor'] >= 5.0:
                    status = "EXCELLENT"
                elif test_result['profit_factor'] >= 3.0:
                    status = "VALIDATED"
                elif test_result['profit_factor'] >= 2.0:
                    status = "GOOD"
                elif test_result['profit_factor'] >= 1.5:
                    status = "WEAK"
                else:
                    status = "OVERFIT"

                results.append({
                    'portfolio': portfolio_name,
                    'config': config['name'],
                    'train_trades': train_result['trades'],
                    'train_wr': train_result['win_rate'],
                    'train_pf': train_result['profit_factor'],
                    'test_trades': test_result['trades'],
                    'test_wr': test_result['win_rate'],
                    'test_pf': test_result['profit_factor'],
                    'status': status,
                })

                train_pf_str = f"{train_result['profit_factor']:.2f}" if train_result['profit_factor'] != float('inf') else "inf"
                test_pf_str = f"{test_result['profit_factor']:.2f}" if test_result['profit_factor'] != float('inf') else "inf"

                print(f"  {config['name']}:")
                print(f"    Train: {train_result['trades']} trades, {train_result['win_rate']:.1f}% WR, PF {train_pf_str}")
                print(f"    Test:  {test_result['trades']} trades, {test_result['win_rate']:.1f}% WR, PF {test_pf_str}")
                print(f"    Status: {status}")

                # Track validated vs overfit
                if '_ONLY' in portfolio_name:
                    symbol = list(portfolio.keys())[0]
                    if status in ['PERFECT', 'EXCELLENT', 'VALIDATED', 'GOOD'] and symbol not in validated_symbols:
                        validated_symbols.append(symbol)
                    elif status in ['WEAK', 'OVERFIT'] and symbol not in overfit_symbols:
                        overfit_symbols.append(symbol)

            elif train_result:
                print(f"  {config['name']}: Train OK, No test trades")
            else:
                print(f"  {config['name']}: No trades")

    print(f"\n{'='*80}")
    print("OUT-OF-SAMPLE VALIDATION SUMMARY")
    print(f"{'='*80}")
    print(f"{'Portfolio':<18} {'Config':<22} {'Train PF':>10} {'Test PF':>10} {'Status':>12}")
    print("-" * 75)

    for r in sorted(results, key=lambda x: -(x['test_pf'] if x['test_pf'] != float('inf') else 1000)):
        train_pf_str = f"{r['train_pf']:.2f}" if r['train_pf'] != float('inf') else "inf"
        test_pf_str = f"{r['test_pf']:.2f}" if r['test_pf'] != float('inf') else "inf"
        print(f"{r['portfolio']:<18} {r['config']:<22} {train_pf_str:>10} {test_pf_str:>10} {r['status']:>12}")

    print(f"\n{'='*80}")
    print("VALIDATED SYMBOLS (Can add to ELITE portfolio)")
    print(f"{'='*80}")
    if validated_symbols:
        print(f"VALIDATED: {validated_symbols}")
        print("These symbols pass OOS validation - consider adding to ELITE!")
    else:
        print("None - All new discoveries failed OOS validation")

    print(f"\n{'='*80}")
    print("OVERFIT SYMBOLS (Do NOT use)")
    print(f"{'='*80}")
    if overfit_symbols:
        print(f"OVERFIT: {overfit_symbols}")
        print("These symbols failed OOS validation - DO NOT USE!")
    else:
        print("None - All symbols passed OOS validation")

    print(f"\n{'='*80}")
    print("RECOMMENDATION")
    print(f"{'='*80}")

    if validated_symbols:
        print(f"Add to ELITE_PLUS_QUBT: {validated_symbols}")
        print("\nUpdate scan_ultimate.py with:")
        print("EXTENDED_ELITE = {")
        print("    'QBTS': 'SHORT_ONLY',")
        print("    'SOUN': 'SHORT_ONLY',")
        print("    'RIOT': 'SHORT_ONLY',")
        print("    'QUBT': 'SHORT_ONLY',")
        for sym in validated_symbols:
            print(f"    '{sym}': 'SHORT_ONLY',")
        print("}")
    else:
        print("Stick with validated ELITE_PLUS_QUBT portfolio")
        print("(QBTS, SOUN, RIOT, QUBT)")

    print(f"{'='*80}\n")


if __name__ == "__main__":
    main()
