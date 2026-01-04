#!/usr/bin/env python3
"""
Optimized Trading Strategy
===========================
Combines ALL discoveries for maximum performance:

1. REGIME FILTERING (70.1% WR in aggressive mode)
   - Trade: CHOPPY_BEARISH (84.1% WR), TRENDING_BEARISH (76.9% WR)
   - Skip: BULLISH markets (41.9% WR), RANGING (39.7% WR)

2. VIX REGIME (67.6% WR in ELEVATED)
   - Boost size in ELEVATED VIX (25-35)
   - Reduce size in LOW VIX (<15)

3. EXIT OPTIMIZATION (PF 1.35 with 1.0% trail)
   - Trail stop at 1.0% (vs 0.25% current)
   - NO fixed targets - let winners run

4. TIMING PATTERNS
   - Best: Friday, 10-11am, 2-3pm
   - Avoid: Tuesday/Wednesday, 1-2pm

Usage:
    python optimized_strategy.py                # Full backtest
    python optimized_strategy.py --compare      # Compare optimized vs baseline
    python optimized_strategy.py --live         # Get current signal quality
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict

try:
    import yfinance as yf
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: yfinance, pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# Optimal diversified portfolio
SYMBOLS = ['ARQQ', 'LAZR', 'FCEL', 'WKHS']

# Optimized parameters based on discoveries
OPTIMIZED_PARAMS = {
    'min_score': 35,
    'trail_pct': 1.0,       # Wider trail = better PF
    'stop_loss': 8.0,
    'max_bars': 25,

    # Regime filters
    'optimal_regimes': ['CHOPPY_BEARISH', 'TRENDING_BEARISH'],
    'good_regimes': ['STRONG_TREND_BEARISH', 'STRONG_TREND_NEUTRAL', 'CHOPPY_NEUTRAL', 'TRENDING_NEUTRAL'],
    'avoid_regimes': ['BULLISH', 'RANGING'],

    # VIX multipliers
    'vix_elevated_mult': 1.3,  # Boost in ELEVATED VIX
    'vix_normal_mult': 1.0,
    'vix_low_mult': 0.6,

    # Time filters
    'best_days': [4],           # Friday
    'good_days': [0, 3],        # Monday, Thursday
    'avoid_days': [1, 2],       # Tuesday, Wednesday

    'best_hours': [(10, 11), (14, 15)],
    'avoid_hours': [(13, 14)],
}


def fetch_vix_data(days: int = 90) -> pd.Series:
    """Fetch VIX daily data."""
    end = datetime.now()
    start = end - timedelta(days=days + 10)
    vix = yf.Ticker("^VIX")
    df = vix.history(start=start, end=end)
    return df['Close'] if not df.empty else None


def calculate_adx(df, period: int = 14):
    """Calculate ADX indicator."""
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


def get_regime(adx_value: float, prices, lookback: int = 20) -> str:
    """Get combined ADX + trend regime."""
    # ADX classification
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

    # Trend direction
    if len(prices) < lookback:
        trend = 'NEUTRAL'
    else:
        current = prices.iloc[-1]
        past = prices.iloc[-lookback]
        change_pct = (current - past) / past * 100

        if change_pct > 5:
            trend = 'BULLISH'
        elif change_pct < -5:
            trend = 'BEARISH'
        else:
            trend = 'NEUTRAL'

    return f"{adx_regime}_{trend}"


def get_vix_regime(vix_value: float) -> tuple:
    """Get VIX regime and multiplier."""
    if vix_value >= 35:
        return 'PANIC', OPTIMIZED_PARAMS['vix_elevated_mult']
    elif vix_value >= 25:
        return 'ELEVATED', OPTIMIZED_PARAMS['vix_elevated_mult']
    elif vix_value >= 15:
        return 'NORMAL', OPTIMIZED_PARAMS['vix_normal_mult']
    else:
        return 'LOW', OPTIMIZED_PARAMS['vix_low_mult']


def should_trade_optimized(regime: str, vix: float, bar_time=None) -> tuple:
    """
    Determine if we should trade based on ALL optimizations.
    Returns: (should_trade, size_multiplier, reasons)
    """
    reasons = []
    base_mult = 1.0
    should = True

    # 1. Regime filter
    if any(opt in regime for opt in OPTIMIZED_PARAMS['optimal_regimes']):
        reasons.append(f"OPTIMAL regime: {regime}")
        base_mult *= 1.5
    elif any(good in regime for good in OPTIMIZED_PARAMS['good_regimes']):
        reasons.append(f"GOOD regime: {regime}")
        base_mult *= 1.0
    elif any(avoid in regime for avoid in OPTIMIZED_PARAMS['avoid_regimes']):
        reasons.append(f"AVOID regime: {regime}")
        should = False
        base_mult = 0
    else:
        reasons.append(f"NEUTRAL regime: {regime}")
        base_mult *= 0.8

    if not should:
        return False, 0, reasons

    # 2. VIX filter
    if vix:
        vix_regime, vix_mult = get_vix_regime(vix)
        base_mult *= vix_mult
        if vix_regime == 'ELEVATED':
            reasons.append(f"VIX ELEVATED ({vix:.1f}): +30% size")
        elif vix_regime == 'LOW':
            reasons.append(f"VIX LOW ({vix:.1f}): -40% size")

    # 3. Time filter (if available)
    if bar_time:
        day = bar_time.weekday()
        hour = bar_time.hour

        if day in OPTIMIZED_PARAMS['avoid_days']:
            base_mult *= 0.5
            reasons.append(f"AVOID day ({['Mon','Tue','Wed','Thu','Fri'][day]})")
        elif day in OPTIMIZED_PARAMS['best_days']:
            base_mult *= 1.3
            reasons.append(f"BEST day (Friday)")

        for h_start, h_end in OPTIMIZED_PARAMS['avoid_hours']:
            if h_start <= hour < h_end:
                base_mult *= 0.5
                reasons.append(f"AVOID hour ({hour}:00)")
                break

        for h_start, h_end in OPTIMIZED_PARAMS['best_hours']:
            if h_start <= hour < h_end:
                base_mult *= 1.2
                reasons.append(f"BEST hour ({hour}:00)")
                break

    return True, base_mult, reasons


def simulate_optimized_exit(entry_price, future_prices, is_long) -> tuple:
    """Simulate exit with optimized parameters (wider trail, no fixed target)."""
    trail_pct = OPTIMIZED_PARAMS['trail_pct']
    stop_loss = OPTIMIZED_PARAMS['stop_loss']
    max_bars = OPTIMIZED_PARAMS['max_bars']

    high_since = entry_price
    low_since = entry_price

    for i, price in enumerate(future_prices):
        if i >= max_bars:
            pnl = ((price - entry_price) / entry_price * 100) if is_long else \
                  ((entry_price - price) / entry_price * 100)
            return price, i, 'TIME', pnl

        if price > high_since:
            high_since = price
        if price < low_since:
            low_since = price

        # Current P&L
        if is_long:
            pnl = (price - entry_price) / entry_price * 100
        else:
            pnl = (entry_price - price) / entry_price * 100

        # Stop loss
        if pnl <= -stop_loss:
            return price, i, 'STOP', pnl

        # Trailing stop (only activate after minimum profit)
        if pnl >= trail_pct:
            if is_long:
                trail_level = high_since * (1 - trail_pct / 100)
                if price <= trail_level:
                    return price, i, 'TRAIL', pnl
            else:
                trail_level = low_since * (1 + trail_pct / 100)
                if price >= trail_level:
                    return price, i, 'TRAIL', pnl

    # Exit at end
    last_price = future_prices.iloc[-1] if len(future_prices) > 0 else entry_price
    pnl = ((last_price - entry_price) / entry_price * 100) if is_long else \
          ((entry_price - last_price) / entry_price * 100)
    return last_price, len(future_prices), 'END', pnl


def run_optimized_backtest(symbols=None, days=60, use_filters=True):
    """Run backtest with ALL optimizations applied."""
    if symbols is None:
        symbols = SYMBOLS

    mode = "OPTIMIZED" if use_filters else "BASELINE"

    print(f"\n{'='*70}")
    print(f"{mode} STRATEGY BACKTEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Symbols: {', '.join(symbols)}")
    print(f"Days: {days}")
    if use_filters:
        print(f"Trail Stop: {OPTIMIZED_PARAMS['trail_pct']}%")
        print(f"Regime Filtering: ENABLED")
        print(f"VIX Scaling: ENABLED")
        print(f"Time Filters: ENABLED")
    else:
        print(f"Trail Stop: 0.25% (old setting)")
        print(f"All filters: DISABLED (baseline)")
    print(f"{'='*70}\n")

    # Fetch VIX data
    print("Fetching VIX data...")
    vix_data = fetch_vix_data(days)

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    all_trades = []
    skipped = 0
    regime_counts = defaultdict(int)

    for symbol in symbols:
        print(f"\nProcessing {symbol}...", end=" ", flush=True)

        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                print("Skip (no data)")
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'
            adx = calculate_adx(df)

            trade_count = 0

            for i in range(100, len(df) - 30):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < OPTIMIZED_PARAMS['min_score']:
                    continue

                # Get regime
                current_adx = adx.iloc[i] if i < len(adx) else 20
                prices = df[close_col].iloc[:i+1]
                regime = get_regime(current_adx, prices)
                regime_counts[regime] += 1

                # Get VIX
                vix = 18.0
                if vix_data is not None and len(vix_data) > 0:
                    day_offset = (len(df) - i) // 26
                    if day_offset < len(vix_data):
                        vix = vix_data.iloc[-(day_offset + 1)]

                # Get bar time for time filters
                bar_time = df.index[i] if hasattr(df.index[i], 'weekday') else None

                # Apply filters
                if use_filters:
                    should, size_mult, reasons = should_trade_optimized(regime, vix, bar_time)
                    if not should:
                        skipped += 1
                        continue
                else:
                    size_mult = 1.0

                # Execute trade
                entry_price = df[close_col].iloc[i]
                is_long = signal.score > 0
                future_prices = df[close_col].iloc[i+1:i+31]

                if len(future_prices) < 20:
                    continue

                # Use optimized or baseline exit
                if use_filters:
                    exit_price, exit_bar, exit_reason, pnl = simulate_optimized_exit(
                        entry_price, future_prices, is_long
                    )
                else:
                    # Baseline with old 0.25% trail
                    exit_price, exit_bar, exit_reason, pnl = simulate_baseline_exit(
                        entry_price, future_prices, is_long
                    )

                # Transaction costs
                pnl -= 0.12

                # Adjusted P&L
                adjusted_pnl = pnl * size_mult

                all_trades.append({
                    'symbol': symbol,
                    'pnl': pnl,
                    'adjusted_pnl': adjusted_pnl,
                    'size_mult': size_mult,
                    'regime': regime,
                    'is_win': pnl > 0,
                    'exit_reason': exit_reason,
                })
                trade_count += 1

            print(f"{trade_count} trades")

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Results
    if not all_trades:
        print("\nNo trades executed!")
        return None

    total_trades = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total_trades * 100

    raw_pnl = sum(t['pnl'] for t in all_trades)
    adjusted_pnl = sum(t['adjusted_pnl'] for t in all_trades)
    avg_pnl = np.mean([t['pnl'] for t in all_trades])

    # Profit factor
    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    # Print results
    print(f"\n{'='*70}")
    print(f"RESULTS - {mode}")
    print(f"{'='*70}")

    print(f"\nTrades Executed: {total_trades}")
    print(f"Trades Skipped: {skipped}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Profit Factor: {pf:.2f}")
    print(f"\nRaw Total P&L: {raw_pnl:.2f}%")
    print(f"Adjusted Total P&L: {adjusted_pnl:.2f}%")
    print(f"Average P&L per trade: {avg_pnl:.2f}%")

    # Exit reason breakdown
    exit_counts = defaultdict(int)
    for t in all_trades:
        exit_counts[t['exit_reason']] += 1

    print(f"\nExit Reasons:")
    for reason, count in sorted(exit_counts.items(), key=lambda x: -x[1]):
        pct = count / total_trades * 100
        print(f"  {reason}: {count} ({pct:.1f}%)")

    print(f"\n{'='*70}")

    return {
        'mode': mode,
        'trades': total_trades,
        'skipped': skipped,
        'win_rate': win_rate,
        'profit_factor': pf,
        'raw_pnl': raw_pnl,
        'adjusted_pnl': adjusted_pnl,
        'avg_pnl': avg_pnl,
    }


def simulate_baseline_exit(entry_price, future_prices, is_long) -> tuple:
    """Simulate exit with old baseline parameters."""
    trail_pct = 0.25  # Old setting
    stop_loss = 8.0
    max_bars = 20

    high_since = entry_price
    low_since = entry_price

    for i, price in enumerate(future_prices):
        if i >= max_bars:
            pnl = ((price - entry_price) / entry_price * 100) if is_long else \
                  ((entry_price - price) / entry_price * 100)
            return price, i, 'TIME', pnl

        if price > high_since:
            high_since = price
        if price < low_since:
            low_since = price

        if is_long:
            pnl = (price - entry_price) / entry_price * 100
        else:
            pnl = (entry_price - price) / entry_price * 100

        if pnl <= -stop_loss:
            return price, i, 'STOP', pnl

        if pnl >= trail_pct:
            if is_long:
                trail_level = high_since * (1 - trail_pct / 100)
                if price <= trail_level:
                    return price, i, 'TRAIL', pnl
            else:
                trail_level = low_since * (1 + trail_pct / 100)
                if price >= trail_level:
                    return price, i, 'TRAIL', pnl

    last_price = future_prices.iloc[-1] if len(future_prices) > 0 else entry_price
    pnl = ((last_price - entry_price) / entry_price * 100) if is_long else \
          ((entry_price - last_price) / entry_price * 100)
    return last_price, len(future_prices), 'END', pnl


def compare_strategies(symbols=None, days=60):
    """Compare optimized vs baseline strategies."""
    print(f"\n{'='*70}")
    print("OPTIMIZED vs BASELINE COMPARISON")
    print(f"{'='*70}\n")

    # Run baseline
    baseline = run_optimized_backtest(symbols, days, use_filters=False)

    # Run optimized
    optimized = run_optimized_backtest(symbols, days, use_filters=True)

    if baseline and optimized:
        print(f"\n{'='*70}")
        print("COMPARISON SUMMARY")
        print(f"{'='*70}")
        print(f"{'Metric':<20} {'Baseline':>15} {'Optimized':>15} {'Improvement':>15}")
        print("-" * 70)

        wr_imp = optimized['win_rate'] - baseline['win_rate']
        pf_imp = optimized['profit_factor'] - baseline['profit_factor']
        pnl_imp = optimized['adjusted_pnl'] - baseline['adjusted_pnl']
        avg_imp = optimized['avg_pnl'] - baseline['avg_pnl']

        print(f"{'Win Rate':<20} {baseline['win_rate']:>14.1f}% {optimized['win_rate']:>14.1f}% {wr_imp:>+14.1f}%")
        print(f"{'Profit Factor':<20} {baseline['profit_factor']:>15.2f} {optimized['profit_factor']:>15.2f} {pf_imp:>+15.2f}")
        print(f"{'Total P&L':<20} {baseline['adjusted_pnl']:>14.1f}% {optimized['adjusted_pnl']:>14.1f}% {pnl_imp:>+14.1f}%")
        print(f"{'Avg P&L/Trade':<20} {baseline['avg_pnl']:>14.2f}% {optimized['avg_pnl']:>14.2f}% {avg_imp:>+14.2f}%")
        print(f"{'Trades':<20} {baseline['trades']:>15} {optimized['trades']:>15} {optimized['trades'] - baseline['trades']:>+15}")

        print(f"\n{'='*70}")

        if pf_imp > 0.1:
            print(">>> OPTIMIZED STRATEGY IS SIGNIFICANTLY BETTER! <<<")
        elif pf_imp > 0:
            print(">>> Optimized strategy shows improvement <<<")
        else:
            print(">>> No improvement from optimization <<<")

        print(f"\n{'='*70}")

    return baseline, optimized


def check_live_conditions():
    """Check current market conditions for trading."""
    print(f"\n{'='*70}")
    print(f"LIVE CONDITIONS CHECK - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*70}\n")

    fetcher = LiveMarketFetcher()

    # Get VIX
    vix = None
    try:
        vix_ticker = yf.Ticker("^VIX")
        vix_data = vix_ticker.history(period="1d")
        if not vix_data.empty:
            vix = vix_data['Close'].iloc[-1]
            vix_regime, vix_mult = get_vix_regime(vix)
            print(f"VIX: {vix:.2f} ({vix_regime}) - Size multiplier: {vix_mult:.1f}x")
    except:
        print("VIX: Unable to fetch")

    # Get SPY for regime
    print("\nFetching SPY for regime analysis...")
    spy_df = fetcher.get_intraday_data('SPY', interval='15m', days=5)

    if spy_df is not None and len(spy_df) > 30:
        adx = calculate_adx(spy_df)
        current_adx = adx.iloc[-1] if not pd.isna(adx.iloc[-1]) else 20
        close_col = 'close' if 'close' in spy_df.columns else 'Close'
        prices = spy_df[close_col]
        regime = get_regime(current_adx, prices)

        print(f"ADX: {current_adx:.1f}")
        print(f"Regime: {regime}")

        # Check if should trade
        should, size_mult, reasons = should_trade_optimized(regime, vix)

        print(f"\n{'='*70}")
        print("TRADING RECOMMENDATION")
        print(f"{'='*70}")

        for reason in reasons:
            print(f"  • {reason}")

        print(f"\nFinal Size Multiplier: {size_mult:.2f}x")

        if should and size_mult >= 1.0:
            print("\n🟢 CONDITIONS: EXCELLENT - Trade with full or boosted size")
        elif should and size_mult >= 0.5:
            print("\n🟡 CONDITIONS: ACCEPTABLE - Trade with reduced size")
        elif should:
            print("\n🟠 CONDITIONS: MARGINAL - Consider sitting out")
        else:
            print("\n🔴 CONDITIONS: POOR - Skip trading today")
    else:
        print("SPY: Unable to fetch data")

    print(f"\n{'='*70}")


def main():
    parser = argparse.ArgumentParser(
        description="Optimized trading strategy combining all discoveries",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--compare', '-c',
        action='store_true',
        help='Compare optimized vs baseline'
    )

    parser.add_argument(
        '--live', '-l',
        action='store_true',
        help='Check live conditions'
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=60,
        help='Days to backtest (default: 60)'
    )

    args = parser.parse_args()

    if args.live:
        check_live_conditions()
    elif args.compare:
        compare_strategies(days=args.days)
    else:
        run_optimized_backtest(days=args.days, use_filters=True)


if __name__ == "__main__":
    main()
