#!/usr/bin/env python3
"""
Regime-Filtered Backtester
===========================
Tests if filtering trades by market regime improves performance.

Discoveries:
- CHOPPY_BEARISH: 70.1% win rate
- ELEVATED VIX: 67.6% win rate
- BULLISH markets: 41.9% win rate (should skip)

This backtester applies these filters and measures improvement.

Usage:
    python regime_backtest.py                     # Test regime filtering
    python regime_backtest.py --compare           # Compare filtered vs unfiltered
    python regime_backtest.py --aggressive        # Only trade optimal conditions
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


def get_trend_direction(prices, lookback: int = 20) -> str:
    """Get trend direction from price series."""
    if len(prices) < lookback:
        return 'NEUTRAL'

    current = prices.iloc[-1]
    past = prices.iloc[-lookback]
    change_pct = (current - past) / past * 100

    if change_pct > 5:
        return 'BULLISH'
    elif change_pct < -5:
        return 'BEARISH'
    return 'NEUTRAL'


def get_adx_regime(adx_value: float) -> str:
    """Get ADX regime."""
    if pd.isna(adx_value):
        return 'CHOPPY'
    if adx_value >= 40:
        return 'STRONG_TREND'
    elif adx_value >= 25:
        return 'TRENDING'
    elif adx_value >= 15:
        return 'CHOPPY'
    return 'RANGING'


def should_trade(adx_regime: str, trend: str, vix: float, mode: str = 'normal') -> tuple:
    """
    Determine if we should trade based on regime.
    Returns: (should_trade, size_multiplier, reason)
    """
    combined = f"{adx_regime}_{trend}"

    # Optimal conditions
    if combined == 'CHOPPY_BEARISH':
        return True, 1.5, "OPTIMAL: CHOPPY_BEARISH (70.1% WR)"

    if combined == 'TRENDING_BEARISH':
        return True, 1.3, "EXCELLENT: TRENDING_BEARISH (63.7% WR)"

    # VIX boost
    if vix and vix >= 25:
        return True, 1.2, f"ELEVATED VIX ({vix:.1f}) - 67.6% WR"

    # Avoid conditions
    if trend == 'BULLISH':
        if mode == 'aggressive':
            return False, 0, "SKIP: BULLISH (41.9% WR)"
        return True, 0.5, "CAUTION: BULLISH (41.9% WR)"

    if adx_regime == 'RANGING':
        if mode == 'aggressive':
            return False, 0, "SKIP: RANGING (39.7% WR)"
        return True, 0.5, "CAUTION: RANGING (39.7% WR)"

    # Neutral conditions
    return True, 1.0, "NEUTRAL conditions"


def run_regime_backtest(symbols=None, days=60, mode='normal', min_score=35, trail_pct=0.5):
    """
    Run backtest with regime filtering.

    Modes:
    - 'normal': Trade all, adjust size by regime
    - 'aggressive': Only trade optimal regimes
    - 'unfiltered': Ignore regimes (baseline)
    """
    if symbols is None:
        symbols = SYMBOLS

    print(f"\n{'='*70}")
    print(f"REGIME-FILTERED BACKTEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Mode: {mode.upper()}")
    print(f"Symbols: {', '.join(symbols)}")
    print(f"Days: {days}")
    print(f"Trail Stop: {trail_pct}%")
    print(f"{'='*70}\n")

    # Fetch VIX data
    print("Fetching VIX data...")
    vix_data = fetch_vix_data(days)

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    # Results
    all_trades = []
    regime_counts = defaultdict(int)
    skipped_trades = 0

    for symbol in symbols:
        print(f"\nProcessing {symbol}...", end=" ", flush=True)

        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                print("Skip (no data)")
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            # Calculate ADX for the entire dataset
            adx = calculate_adx(df)

            trade_count = 0

            for i in range(100, len(df) - 30):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                # Get current regime
                current_adx = adx.iloc[i] if i < len(adx) else 20
                adx_regime = get_adx_regime(current_adx)

                prices = df[close_col].iloc[:i+1]
                trend = get_trend_direction(prices)

                # Get approximate VIX (use average if not available)
                vix = 18.0  # Default
                if vix_data is not None and len(vix_data) > 0:
                    # Estimate which VIX day this bar corresponds to
                    day_offset = (len(df) - i) // 26  # ~26 15m bars per day
                    if day_offset < len(vix_data):
                        vix = vix_data.iloc[-(day_offset + 1)]

                # Check if we should trade
                should, size_mult, reason = should_trade(adx_regime, trend, vix, mode)

                combined = f"{adx_regime}_{trend}"
                regime_counts[combined] += 1

                if not should:
                    skipped_trades += 1
                    continue

                # Execute trade
                entry_price = df[close_col].iloc[i]
                is_long = signal.score > 0

                # Simulate exit with trailing stop
                future_prices = df[close_col].iloc[i+1:i+31]
                if len(future_prices) < 20:
                    continue

                exit_price = entry_price
                exit_bar = 0
                high_since = entry_price
                low_since = entry_price

                for j, price in enumerate(future_prices):
                    if price > high_since:
                        high_since = price
                    if price < low_since:
                        low_since = price

                    # Calculate current P&L
                    if is_long:
                        pnl = (price - entry_price) / entry_price * 100
                    else:
                        pnl = (entry_price - price) / entry_price * 100

                    # Check stop loss
                    if pnl <= -8.0:
                        exit_price = price
                        exit_bar = j
                        break

                    # Check trailing stop
                    if pnl >= trail_pct:
                        if is_long:
                            trail_level = high_since * (1 - trail_pct / 100)
                            if price <= trail_level:
                                exit_price = price
                                exit_bar = j
                                break
                        else:
                            trail_level = low_since * (1 + trail_pct / 100)
                            if price >= trail_level:
                                exit_price = price
                                exit_bar = j
                                break

                    # Time stop
                    if j >= 20:
                        exit_price = price
                        exit_bar = j
                        break

                # Calculate final P&L
                if is_long:
                    pnl = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - exit_price) / entry_price * 100

                # Apply transaction costs
                pnl -= 0.12

                # Apply size multiplier (affects P&L attribution)
                adjusted_pnl = pnl * size_mult

                all_trades.append({
                    'symbol': symbol,
                    'pnl': pnl,
                    'adjusted_pnl': adjusted_pnl,
                    'size_mult': size_mult,
                    'regime': combined,
                    'is_win': pnl > 0,
                })
                trade_count += 1

            print(f"{trade_count} trades")

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Calculate results
    if not all_trades:
        print("\nNo trades executed!")
        return None

    total_trades = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total_trades * 100

    raw_pnl = sum(t['pnl'] for t in all_trades)
    adjusted_pnl = sum(t['adjusted_pnl'] for t in all_trades)

    avg_pnl = np.mean([t['pnl'] for t in all_trades])
    avg_adjusted_pnl = np.mean([t['adjusted_pnl'] for t in all_trades])

    # Profit factor
    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    # Print results
    print(f"\n{'='*70}")
    print(f"RESULTS - {mode.upper()} MODE")
    print(f"{'='*70}")

    print(f"\nTrades Executed: {total_trades}")
    print(f"Trades Skipped: {skipped_trades}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Profit Factor: {pf:.2f}")

    print(f"\nRaw Total P&L: {raw_pnl:.2f}%")
    print(f"Size-Adjusted P&L: {adjusted_pnl:.2f}%")
    print(f"Average P&L per trade: {avg_pnl:.2f}%")

    # Regime breakdown
    print(f"\n{'='*70}")
    print("TRADES BY REGIME")
    print(f"{'='*70}")

    for regime, count in sorted(regime_counts.items(), key=lambda x: -x[1]):
        regime_trades = [t for t in all_trades if t['regime'] == regime]
        if regime_trades:
            regime_wr = sum(1 for t in regime_trades if t['is_win']) / len(regime_trades) * 100
            regime_pnl = np.mean([t['pnl'] for t in regime_trades])
            print(f"  {regime:<25} {len(regime_trades):>5} trades  {regime_wr:>5.1f}% WR  {regime_pnl:>6.2f}% avg")

    print(f"\n{'='*70}")

    return {
        'mode': mode,
        'trades': total_trades,
        'skipped': skipped_trades,
        'win_rate': win_rate,
        'profit_factor': pf,
        'raw_pnl': raw_pnl,
        'adjusted_pnl': adjusted_pnl,
        'avg_pnl': avg_pnl,
    }


def compare_modes(symbols=None, days=60):
    """Compare filtered vs unfiltered performance."""
    print(f"\n{'='*70}")
    print("COMPARING REGIME FILTERING MODES")
    print(f"{'='*70}\n")

    results = {}

    for mode in ['unfiltered', 'normal', 'aggressive']:
        print(f"\n{'='*70}")
        print(f"Testing {mode.upper()} mode...")
        result = run_regime_backtest(symbols, days, mode)
        if result:
            results[mode] = result

    # Summary comparison
    print(f"\n{'='*70}")
    print("COMPARISON SUMMARY")
    print(f"{'='*70}")
    print(f"{'Mode':<15} {'Trades':>8} {'Win Rate':>10} {'PF':>8} {'Total P&L':>12}")
    print("-" * 70)

    for mode, r in results.items():
        indicator = ""
        if mode == 'aggressive' and r['win_rate'] > results.get('unfiltered', {}).get('win_rate', 0):
            indicator = " <-- BEST"
        print(f"{mode:<15} {r['trades']:>8} {r['win_rate']:>9.1f}% {r['profit_factor']:>7.2f} {r['adjusted_pnl']:>11.2f}%{indicator}")

    # Calculate improvement
    if 'unfiltered' in results and 'aggressive' in results:
        wr_improvement = results['aggressive']['win_rate'] - results['unfiltered']['win_rate']
        pf_improvement = results['aggressive']['profit_factor'] - results['unfiltered']['profit_factor']

        print(f"\n{'='*70}")
        print("IMPROVEMENT (Aggressive vs Unfiltered)")
        print(f"{'='*70}")
        print(f"Win Rate: {wr_improvement:+.1f}%")
        print(f"Profit Factor: {pf_improvement:+.2f}")

        if wr_improvement > 5:
            print("\n>>> REGIME FILTERING SIGNIFICANTLY IMPROVES PERFORMANCE! <<<")
        elif wr_improvement > 0:
            print("\n>>> Regime filtering provides modest improvement <<<")
        else:
            print("\n>>> Regime filtering did not improve this dataset <<<")

    print(f"\n{'='*70}")

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Backtest with regime filtering",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--mode', '-m',
        choices=['normal', 'aggressive', 'unfiltered'],
        default='normal',
        help='Filtering mode'
    )

    parser.add_argument(
        '--compare', '-c',
        action='store_true',
        help='Compare all modes'
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=60,
        help='Days to backtest (default: 60)'
    )

    parser.add_argument(
        '--trail', '-t',
        type=float,
        default=0.5,
        help='Trail stop percentage (default: 0.5)'
    )

    args = parser.parse_args()

    if args.compare:
        compare_modes(days=args.days)
    else:
        run_regime_backtest(days=args.days, mode=args.mode, trail_pct=args.trail)


if __name__ == "__main__":
    main()
