#!/usr/bin/env python3
"""
Intraday Pattern Analyzer
==========================
Analyzes when signals perform best during the trading day.

Usage:
    python intraday_analyzer.py                   # Analyze all validated symbols
    python intraday_analyzer.py --symbol IONQ     # Analyze specific symbol
    python intraday_analyzer.py --portfolio       # Analyze optimal portfolio
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# Validated symbols
VALIDATED_SYMBOLS = [
    'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',  # Quantum
    'BITF', 'RIOT',  # BTC Miners
    'LAZR',  # Lidar
    'FCEL',  # Clean Energy
    'WKHS', 'LCID', 'OPEN',  # Crash Plays
]

# Optimal diversified portfolio
OPTIMAL_PORTFOLIO = ['ARQQ', 'LAZR', 'FCEL', 'WKHS']


def analyze_intraday(symbols: list = None, days: int = 30, min_score: int = 25):
    """Analyze intraday patterns for symbols."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    # Collect signals by hour
    hour_stats = defaultdict(lambda: {'long_wins': 0, 'long_losses': 0, 'short_wins': 0, 'short_losses': 0, 'total': 0})
    session_stats = defaultdict(lambda: {'wins': 0, 'losses': 0})
    symbol_hour_stats = defaultdict(lambda: defaultdict(lambda: {'wins': 0, 'losses': 0}))

    print(f"\n{'='*70}")
    print(f"INTRADAY PATTERN ANALYZER - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Analyzing {len(symbols)} symbols over {days} days")
    print(f"Min score: {min_score}")
    print(f"{'='*70}\n")

    for symbol in symbols:
        print(f"Analyzing {symbol}...", end=" ", flush=True)
        try:
            df = fetcher.get_intraday_data(symbol, interval="5m", days=days)
            if df is None or len(df) < 100:
                print("Skip (no data)")
                continue

            # Generate signals for each bar
            signals_count = 0
            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                # Get entry time
                entry_time = df.index[i]
                # Handle both uppercase and lowercase column names
                close_col = 'close' if 'close' in df.columns else 'Close'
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

                is_win = pnl > 0.12  # Beat transaction costs

                # Record by hour
                hour = entry_time.hour
                hour_stats[hour]['total'] += 1
                if is_win:
                    if is_long:
                        hour_stats[hour]['long_wins'] += 1
                    else:
                        hour_stats[hour]['short_wins'] += 1
                else:
                    if is_long:
                        hour_stats[hour]['long_losses'] += 1
                    else:
                        hour_stats[hour]['short_losses'] += 1

                # Record by session
                if 9 <= hour < 10:
                    session = 'Open (9:30-10:00)'
                elif 10 <= hour < 12:
                    session = 'Morning (10:00-12:00)'
                elif 12 <= hour < 14:
                    session = 'Midday (12:00-14:00)'
                elif 14 <= hour < 16:
                    session = 'Afternoon (14:00-16:00)'
                else:
                    session = 'After Hours'

                if is_win:
                    session_stats[session]['wins'] += 1
                else:
                    session_stats[session]['losses'] += 1

                # Record by symbol + hour
                if is_win:
                    symbol_hour_stats[symbol][hour]['wins'] += 1
                else:
                    symbol_hour_stats[symbol][hour]['losses'] += 1

                signals_count += 1

            print(f"{signals_count} signals")

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Print hour analysis
    print(f"\n{'='*70}")
    print("WIN RATE BY HOUR")
    print(f"{'='*70}")
    print(f"{'Hour':>6} {'Total':>8} {'Win Rate':>10} {'Long WR':>10} {'Short WR':>10}")
    print("-" * 70)

    best_hours = []
    worst_hours = []

    for hour in sorted(hour_stats.keys()):
        stats = hour_stats[hour]
        total = stats['total']
        if total < 10:
            continue

        long_total = stats['long_wins'] + stats['long_losses']
        short_total = stats['short_wins'] + stats['short_losses']
        total_wins = stats['long_wins'] + stats['short_wins']
        win_rate = total_wins / total * 100 if total > 0 else 0
        long_wr = stats['long_wins'] / long_total * 100 if long_total > 0 else 0
        short_wr = stats['short_wins'] / short_total * 100 if short_total > 0 else 0

        indicator = ""
        if win_rate >= 60:
            indicator = " <-- BEST"
            best_hours.append((hour, win_rate))
        elif win_rate < 50:
            indicator = " <-- AVOID"
            worst_hours.append((hour, win_rate))

        print(f"{hour:02d}:00  {total:>8} {win_rate:>9.1f}% {long_wr:>9.1f}% {short_wr:>9.1f}%{indicator}")

    # Print session analysis
    print(f"\n{'='*70}")
    print("WIN RATE BY SESSION")
    print(f"{'='*70}")
    print(f"{'Session':<25} {'Total':>8} {'Win Rate':>10}")
    print("-" * 70)

    for session, stats in sorted(session_stats.items()):
        total = stats['wins'] + stats['losses']
        if total < 10:
            continue
        wr = stats['wins'] / total * 100
        print(f"{session:<25} {total:>8} {wr:>9.1f}%")

    # Print best hours per symbol
    print(f"\n{'='*70}")
    print("BEST HOURS BY SYMBOL")
    print(f"{'='*70}")

    for symbol in symbols:
        if symbol not in symbol_hour_stats:
            continue
        best_hour = None
        best_wr = 0
        for hour, stats in symbol_hour_stats[symbol].items():
            total = stats['wins'] + stats['losses']
            if total >= 5:
                wr = stats['wins'] / total * 100
                if wr > best_wr:
                    best_wr = wr
                    best_hour = hour
        if best_hour is not None:
            print(f"  {symbol:<8}: {best_hour:02d}:00 ({best_wr:.1f}% win rate)")

    # Recommendations
    print(f"\n{'='*70}")
    print("RECOMMENDATIONS")
    print(f"{'='*70}")

    if best_hours:
        best_hours.sort(key=lambda x: x[1], reverse=True)
        print(f"\nBest trading hours: {', '.join(f'{h:02d}:00' for h, _ in best_hours[:3])}")

    if worst_hours:
        worst_hours.sort(key=lambda x: x[1])
        print(f"Avoid these hours: {', '.join(f'{h:02d}:00' for h, _ in worst_hours[:3])}")

    print(f"\n{'='*70}")

    return hour_stats, session_stats


def main():
    parser = argparse.ArgumentParser(
        description="Analyze intraday patterns for trading signals",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--symbol', '-s',
        help='Analyze specific symbol'
    )

    parser.add_argument(
        '--portfolio', '-p',
        action='store_true',
        help='Analyze optimal portfolio only'
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=30,
        help='Days of data to analyze (default: 30)'
    )

    parser.add_argument(
        '--min-score', '-m',
        type=int,
        default=25,
        help='Minimum signal score (default: 25)'
    )

    args = parser.parse_args()

    if args.symbol:
        symbols = [args.symbol]
    elif args.portfolio:
        symbols = OPTIMAL_PORTFOLIO
    else:
        symbols = VALIDATED_SYMBOLS

    analyze_intraday(
        symbols=symbols,
        days=args.days,
        min_score=args.min_score
    )


if __name__ == "__main__":
    main()
