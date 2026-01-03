#!/usr/bin/env python3
"""
Live Market Scanner
===================
Scans the market for trading opportunities using real-time data.

Usage:
    python scan_market.py                    # Scan default watchlist
    python scan_market.py SPY AAPL TSLA     # Scan specific symbols
    python scan_market.py --all              # Scan extended watchlist
    python scan_market.py --min-score 30     # Higher threshold
    python scan_market.py --export signals.csv  # Export to CSV
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

# Add project to path
sys.path.insert(0, str(Path(__file__).parent))

from src.signals.unified_scorer import (
    UnifiedSignalScorer,
    scan_with_unified_scorer,
    print_scan_results
)
from src.market_data.live_fetcher import LiveMarketFetcher


# Watchlists - UPDATED 2026-01-03
# VALIDATED symbols are profitable after 0.12% transaction costs
# Other symbols are for market reference only

VALIDATED_WATCHLIST = [
    # Quantum Computing (5 symbols - highest alpha sector)
    'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',
    # BTC Miners (2 symbols)
    'BITF', 'RIOT',
    # Lidar (exceptional alpha)
    'LAZR',
    # Clean Energy (NEW!)
    'FCEL',
]

CORE_WATCHLIST = VALIDATED_WATCHLIST + [
    # Market reference (not recommended for trading - PF < 1 after costs)
    'SPY', 'QQQ',
]

EXTENDED_WATCHLIST = CORE_WATCHLIST + [
    # Additional symbols for research (most unprofitable after costs!)
    'TSLA', 'NVDA', 'AMD', 'AAPL', 'MSFT',  # Tech (PF < 1)
    'MARA', 'CLSK', 'COIN', 'MSTR',  # Crypto-adjacent (marginal)
    'ARQQ',  # Borderline quantum (PF 1.08)
]


def scan_market(
    symbols: list = None,
    min_score: float = 15,
    export_path: str = None,
    show_quotes: bool = False
):
    """
    Main market scanning function.

    Args:
        symbols: List of symbols to scan (None = core watchlist)
        min_score: Minimum absolute score to include
        export_path: Optional path to export results as CSV
        show_quotes: Whether to show current quotes
    """
    if symbols is None:
        symbols = CORE_WATCHLIST

    print(f"\n{'='*80}")
    print(f"LIVE MARKET SCANNER - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*80}")
    print(f"Scanning {len(symbols)} symbols with min_score >= {min_score}")

    # Get current quotes if requested
    if show_quotes:
        print("\nFetching current quotes...")
        fetcher = LiveMarketFetcher()
        quotes = fetcher.get_batch_quotes(symbols)
        print(f"\n{'Symbol':<8} {'Price':>10} {'Change':>8} {'Volume':>12}")
        print("-" * 40)
        for symbol, quote in sorted(quotes.items()):
            change_str = f"{'+' if quote.change >= 0 else ''}{quote.change_pct:.2f}%"
            vol_str = f"{quote.volume:,}"
            print(f"{symbol:<8} ${quote.price:>9.2f} {change_str:>8} {vol_str:>12}")
        print()

    # Run the scan
    print("\nAnalyzing signals...")
    signals = scan_with_unified_scorer(symbols, min_score=min_score)

    # Print results
    print_scan_results(signals)

    # Export if requested
    if export_path and signals:
        import csv
        with open(export_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'symbol', 'score', 'direction', 'confidence',
                'entry_quality', 'price', 'stop_loss', 'target',
                'risk_reward', 'recommendation', 'timestamp'
            ])
            writer.writeheader()
            for s in signals:
                writer.writerow({
                    'symbol': s.symbol,
                    'score': round(s.score, 2),
                    'direction': s.direction,
                    'confidence': round(s.confidence * 100, 1),
                    'entry_quality': s.entry_quality,
                    'price': round(s.price, 2),
                    'stop_loss': round(s.stop_loss, 2),
                    'target': round(s.target, 2),
                    'risk_reward': round(s.risk_reward, 2),
                    'recommendation': s.recommendation,
                    'timestamp': s.timestamp.isoformat()
                })
        print(f"Results exported to: {export_path}")

    # Trading suggestions
    if signals:
        strong_longs = [s for s in signals if s.direction == 'STRONG_LONG' and s.entry_quality in ['EXCELLENT', 'GOOD']]
        strong_shorts = [s for s in signals if s.direction == 'STRONG_SHORT' and s.entry_quality in ['EXCELLENT', 'GOOD']]

        if strong_longs or strong_shorts:
            print("\n" + "=" * 80)
            print("ACTIONABLE OPPORTUNITIES")
            print("=" * 80)

            if strong_longs:
                print("\n  LONG CANDIDATES (buy):")
                for s in strong_longs[:3]:
                    risk = abs(s.price - s.stop_loss)
                    print(f"    {s.symbol}")
                    print(f"      Entry: ${s.price:.2f} | Stop: ${s.stop_loss:.2f} | Target: ${s.target:.2f}")
                    print(f"      Risk per share: ${risk:.2f} | R:R: {s.risk_reward:.1f}x")

            if strong_shorts:
                print("\n  SHORT CANDIDATES (sell):")
                for s in strong_shorts[:3]:
                    risk = abs(s.price - s.stop_loss)
                    print(f"    {s.symbol}")
                    print(f"      Entry: ${s.price:.2f} | Stop: ${s.stop_loss:.2f} | Target: ${s.target:.2f}")
                    print(f"      Risk per share: ${risk:.2f} | R:R: {s.risk_reward:.1f}x")

            print()

    return signals


def main():
    parser = argparse.ArgumentParser(
        description="Scan the market for trading opportunities",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scan_market.py                     # Scan core watchlist
  python scan_market.py SPY QQQ TSLA        # Scan specific symbols
  python scan_market.py --all               # Scan extended watchlist
  python scan_market.py --min-score 30      # Only strong signals
  python scan_market.py --export today.csv  # Export to CSV
        """
    )

    parser.add_argument(
        'symbols',
        nargs='*',
        help='Symbols to scan (default: core watchlist)'
    )
    parser.add_argument(
        '--all', '-a',
        action='store_true',
        help='Scan extended watchlist (~25 symbols)'
    )
    parser.add_argument(
        '--min-score', '-m',
        type=float,
        default=15,
        help='Minimum absolute score to display (default: 15)'
    )
    parser.add_argument(
        '--export', '-e',
        type=str,
        help='Export results to CSV file'
    )
    parser.add_argument(
        '--quotes', '-q',
        action='store_true',
        help='Show current quotes before scanning'
    )

    args = parser.parse_args()

    # Determine symbols to scan
    if args.symbols:
        symbols = [s.upper() for s in args.symbols]
    elif args.all:
        symbols = EXTENDED_WATCHLIST
    else:
        symbols = CORE_WATCHLIST

    # Run scan
    try:
        scan_market(
            symbols=symbols,
            min_score=args.min_score,
            export_path=args.export,
            show_quotes=args.quotes
        )
    except KeyboardInterrupt:
        print("\nScan interrupted.")
        sys.exit(0)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
