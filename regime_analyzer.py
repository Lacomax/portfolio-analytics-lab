#!/usr/bin/env python3
"""
Market Regime Analyzer
=======================
Analyzes strategy performance under different market regimes.

Uses ADX to classify markets:
- STRONG_TREND: ADX > 40
- TRENDING: ADX 25-40
- CHOPPY: ADX 15-25
- RANGING: ADX < 15

Usage:
    python regime_analyzer.py                  # Analyze all validated symbols
    python regime_analyzer.py --symbol IONQ    # Analyze specific symbol
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict

try:
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# Validated symbols
VALIDATED_SYMBOLS = ['IONQ', 'RGTI', 'QUBT', 'ARQQ', 'BITF', 'RIOT', 'LAZR', 'FCEL', 'WKHS']


def calculate_adx(df, period: int = 14):
    """Calculate ADX indicator."""
    high_col = 'high' if 'high' in df.columns else 'High'
    low_col = 'low' if 'low' in df.columns else 'Low'
    close_col = 'close' if 'close' in df.columns else 'Close'

    high = df[high_col]
    low = df[low_col]
    close = df[close_col]

    # True Range
    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    # Directional Movement
    up_move = high - high.shift(1)
    down_move = low.shift(1) - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)

    # Smoothed values
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * pd.Series(plus_dm).rolling(window=period).mean() / atr
    minus_di = 100 * pd.Series(minus_dm).rolling(window=period).mean() / atr

    # ADX
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()

    return adx


def get_market_regime(adx_value: float) -> str:
    """Classify ADX value into market regime."""
    if adx_value >= 40:
        return 'STRONG_TREND'
    elif adx_value >= 25:
        return 'TRENDING'
    elif adx_value >= 15:
        return 'CHOPPY'
    else:
        return 'RANGING'


def get_trend_direction(df, lookback: int = 20) -> str:
    """Determine if market is bullish or bearish."""
    close_col = 'close' if 'close' in df.columns else 'Close'
    close = df[close_col]

    if len(close) < lookback:
        return 'NEUTRAL'

    current = close.iloc[-1]
    past = close.iloc[-lookback]

    change_pct = (current - past) / past * 100

    if change_pct > 5:
        return 'BULLISH'
    elif change_pct < -5:
        return 'BEARISH'
    else:
        return 'NEUTRAL'


def analyze_regimes(symbols: list = None, days: int = 90, min_score: int = 35):
    """Analyze strategy performance under different market regimes."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    print(f"\n{'='*70}")
    print(f"MARKET REGIME ANALYZER - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Analyzing {len(symbols)} symbols over {days} days")
    print(f"{'='*70}\n")

    # Initialize stats
    regime_stats = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': []})
    trend_stats = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': []})
    combined_stats = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': []})

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    # Analyze each symbol
    for symbol in symbols:
        print(f"Analyzing {symbol}...", end=" ", flush=True)
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 100:
                print("Skip (no data)")
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            # Calculate ADX for entire dataset
            adx = calculate_adx(df)

            signals_count = 0

            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                # Get current ADX and regime
                current_adx = adx.iloc[i] if i < len(adx) and not pd.isna(adx.iloc[i]) else 20
                regime = get_market_regime(current_adx)

                # Get trend direction
                trend = get_trend_direction(df.iloc[:i+1])

                # Combined regime
                combined = f"{regime}_{trend}"

                # Get entry price
                entry_price = df[close_col].iloc[i]

                # Check outcome after 20 bars
                future_prices = df[close_col].iloc[i+1:i+21]
                if len(future_prices) < 20:
                    continue

                exit_price = future_prices.iloc[-1]
                is_long = signal.score > 0

                # Calculate P&L
                if is_long:
                    pnl = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - exit_price) / entry_price * 100

                # Apply transaction costs
                pnl -= 0.12

                is_win = pnl > 0

                # Record stats
                if is_win:
                    regime_stats[regime]['wins'] += 1
                    trend_stats[trend]['wins'] += 1
                    combined_stats[combined]['wins'] += 1
                else:
                    regime_stats[regime]['losses'] += 1
                    trend_stats[trend]['losses'] += 1
                    combined_stats[combined]['losses'] += 1

                regime_stats[regime]['pnl'].append(pnl)
                trend_stats[trend]['pnl'].append(pnl)
                combined_stats[combined]['pnl'].append(pnl)

                signals_count += 1

            print(f"{signals_count} signals")

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Print ADX regime analysis
    print(f"\n{'='*70}")
    print("PERFORMANCE BY ADX REGIME")
    print(f"{'='*70}")
    print(f"{'Regime':<15} {'ADX Range':>12} {'Trades':>8} {'Win Rate':>10} {'Avg P&L':>10}")
    print("-" * 70)

    for regime in ['RANGING', 'CHOPPY', 'TRENDING', 'STRONG_TREND']:
        stats = regime_stats[regime]
        total = stats['wins'] + stats['losses']
        if total < 10:
            continue

        wr = stats['wins'] / total * 100
        avg_pnl = np.mean(stats['pnl']) if stats['pnl'] else 0

        adx_ranges = {'RANGING': '<15', 'CHOPPY': '15-25', 'TRENDING': '25-40', 'STRONG_TREND': '>40'}

        indicator = ""
        if wr >= 60:
            indicator = " ← BEST"
        elif wr < 50:
            indicator = " ← AVOID"

        print(f"{regime:<15} {adx_ranges[regime]:>12} {total:>8} {wr:>9.1f}% {avg_pnl:>9.2f}%{indicator}")

    # Print trend direction analysis
    print(f"\n{'='*70}")
    print("PERFORMANCE BY TREND DIRECTION")
    print(f"{'='*70}")
    print(f"{'Direction':<12} {'Trades':>8} {'Win Rate':>10} {'Avg P&L':>10}")
    print("-" * 70)

    for trend in ['BULLISH', 'NEUTRAL', 'BEARISH']:
        stats = trend_stats[trend]
        total = stats['wins'] + stats['losses']
        if total < 10:
            continue

        wr = stats['wins'] / total * 100
        avg_pnl = np.mean(stats['pnl']) if stats['pnl'] else 0

        indicator = ""
        if wr >= 60:
            indicator = " ← BEST"
        elif wr < 50:
            indicator = " ← AVOID"

        print(f"{trend:<12} {total:>8} {wr:>9.1f}% {avg_pnl:>9.2f}%{indicator}")

    # Print best combined regimes
    print(f"\n{'='*70}")
    print("BEST COMBINED REGIMES")
    print(f"{'='*70}")

    # Sort by win rate
    combined_list = []
    for combo, stats in combined_stats.items():
        total = stats['wins'] + stats['losses']
        if total >= 20:
            wr = stats['wins'] / total * 100
            avg_pnl = np.mean(stats['pnl'])
            combined_list.append((combo, total, wr, avg_pnl))

    combined_list.sort(key=lambda x: x[2], reverse=True)

    print(f"{'Regime':<25} {'Trades':>8} {'Win Rate':>10} {'Avg P&L':>10}")
    print("-" * 70)
    for combo, total, wr, avg_pnl in combined_list[:5]:
        indicator = " ← TOP" if wr >= 60 else ""
        print(f"{combo:<25} {total:>8} {wr:>9.1f}% {avg_pnl:>9.2f}%{indicator}")

    print(f"\n{'='*70}")
    print("RECOMMENDATIONS")
    print(f"{'='*70}")

    if combined_list:
        best = combined_list[0]
        worst = combined_list[-1]
        print(f"\nBEST regime: {best[0]} ({best[2]:.1f}% win rate)")
        print(f"WORST regime: {worst[0]} ({worst[2]:.1f}% win rate)")

        # Recommendation
        if best[2] >= 60 and worst[2] < 50:
            print(f"\n→ Consider filtering trades by market regime")
            print(f"→ Focus on {best[0]} conditions")
            print(f"→ Avoid trading in {worst[0]} conditions")

    print(f"\n{'='*70}")

    return regime_stats, trend_stats, combined_stats


def main():
    parser = argparse.ArgumentParser(
        description="Analyze strategy performance by market regime",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--symbol', '-s',
        help='Analyze specific symbol'
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=90,
        help='Days of data to analyze (default: 90)'
    )

    parser.add_argument(
        '--min-score', '-m',
        type=int,
        default=35,
        help='Minimum signal score (default: 35)'
    )

    args = parser.parse_args()

    if args.symbol:
        symbols = [args.symbol]
    else:
        symbols = VALIDATED_SYMBOLS

    analyze_regimes(
        symbols=symbols,
        days=args.days,
        min_score=args.min_score
    )


if __name__ == "__main__":
    main()
