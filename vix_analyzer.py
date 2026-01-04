#!/usr/bin/env python3
"""
VIX Regime Analyzer
====================
Analyzes strategy performance under different VIX regimes.

Usage:
    python vix_analyzer.py                  # Analyze all validated symbols
    python vix_analyzer.py --symbol IONQ    # Analyze specific symbol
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

# Validated symbols
VALIDATED_SYMBOLS = ['IONQ', 'RGTI', 'QUBT', 'ARQQ', 'BITF', 'RIOT', 'LAZR', 'FCEL', 'WKHS']

# VIX regimes
VIX_REGIMES = {
    'PANIC': (35, 100),      # VIX > 35
    'ELEVATED': (25, 35),    # VIX 25-35
    'NORMAL': (15, 25),      # VIX 15-25
    'LOW': (12, 15),         # VIX 12-15
    'COMPLACENT': (0, 12),   # VIX < 12
}


def fetch_vix_data(days: int = 90) -> pd.DataFrame:
    """Fetch VIX daily data."""
    end = datetime.now()
    start = end - timedelta(days=days)

    vix = yf.Ticker("^VIX")
    df = vix.history(start=start, end=end)
    return df


def get_vix_regime(vix_value: float) -> str:
    """Classify VIX value into regime."""
    for regime, (low, high) in VIX_REGIMES.items():
        if low <= vix_value < high:
            return regime
    return 'PANIC' if vix_value >= 35 else 'COMPLACENT'


def analyze_vix_correlation(symbols: list = None, days: int = 90, min_score: int = 25):
    """Analyze strategy performance under different VIX regimes."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    print(f"\n{'='*70}")
    print(f"VIX REGIME ANALYZER - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Analyzing {len(symbols)} symbols over {days} days")
    print(f"{'='*70}\n")

    # Fetch VIX data
    print("Fetching VIX data...")
    vix_df = fetch_vix_data(days)
    if vix_df.empty:
        print("Error: Could not fetch VIX data")
        return

    # Get daily VIX levels
    vix_daily = vix_df['Close'].to_dict()

    # Current VIX
    current_vix = vix_df['Close'].iloc[-1]
    current_regime = get_vix_regime(current_vix)

    print(f"Current VIX: {current_vix:.2f} ({current_regime})")
    print(f"VIX Range (90d): {vix_df['Close'].min():.2f} - {vix_df['Close'].max():.2f}")
    print()

    # Initialize stats by regime
    regime_stats = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': []})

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
            signals_count = 0

            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                # Get entry price
                entry_price = df[close_col].iloc[i]

                # Get VIX for this day (approximate - use closest available)
                # Since we have 15m bars, get the date
                try:
                    bar_idx = i
                    # Find approximate day (every ~26 bars is a day for 15m)
                    day_offset = bar_idx // 26
                    if day_offset < len(vix_df):
                        vix_value = vix_df['Close'].iloc[-(day_offset+1)]
                    else:
                        vix_value = vix_df['Close'].iloc[0]
                except:
                    vix_value = current_vix

                regime = get_vix_regime(vix_value)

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

                # Record by regime
                if is_win:
                    regime_stats[regime]['wins'] += 1
                else:
                    regime_stats[regime]['losses'] += 1
                regime_stats[regime]['pnl'].append(pnl)

                signals_count += 1

            print(f"{signals_count} signals")

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Print regime analysis
    print(f"\n{'='*70}")
    print("PERFORMANCE BY VIX REGIME")
    print(f"{'='*70}")
    print(f"{'Regime':<12} {'VIX Range':>12} {'Trades':>8} {'Win Rate':>10} {'Avg P&L':>10}")
    print("-" * 70)

    best_regime = None
    best_wr = 0

    for regime in ['COMPLACENT', 'LOW', 'NORMAL', 'ELEVATED', 'PANIC']:
        stats = regime_stats[regime]
        total = stats['wins'] + stats['losses']
        if total < 5:
            continue

        wr = stats['wins'] / total * 100
        avg_pnl = np.mean(stats['pnl']) if stats['pnl'] else 0

        vix_range = f"{VIX_REGIMES[regime][0]}-{VIX_REGIMES[regime][1]}"

        indicator = ""
        if wr >= 65:
            indicator = " ← BEST"
            if wr > best_wr:
                best_wr = wr
                best_regime = regime
        elif wr < 55:
            indicator = " ← AVOID"

        print(f"{regime:<12} {vix_range:>12} {total:>8} {wr:>9.1f}% {avg_pnl:>9.2f}%{indicator}")

    # Recommendations
    print(f"\n{'='*70}")
    print("RECOMMENDATIONS")
    print(f"{'='*70}")

    print(f"\nCurrent VIX: {current_vix:.2f} ({current_regime})")

    if current_regime in regime_stats:
        stats = regime_stats[current_regime]
        total = stats['wins'] + stats['losses']
        if total >= 5:
            wr = stats['wins'] / total * 100
            print(f"Historical performance in {current_regime}: {wr:.1f}% win rate")

            if wr >= 65:
                print("→ FAVORABLE conditions - trade normally")
            elif wr >= 55:
                print("→ NEUTRAL conditions - trade with caution")
            else:
                print("→ UNFAVORABLE conditions - reduce position sizes or sit out")

    if best_regime:
        print(f"\nBest performing regime: {best_regime} ({best_wr:.1f}% win rate)")

    print(f"\n{'='*70}")

    return regime_stats


def main():
    parser = argparse.ArgumentParser(
        description="Analyze strategy performance by VIX regime",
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

    analyze_vix_correlation(
        symbols=symbols,
        days=args.days,
        min_score=args.min_score
    )


if __name__ == "__main__":
    main()
