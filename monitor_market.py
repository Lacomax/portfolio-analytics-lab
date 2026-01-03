#!/usr/bin/env python3
"""
Continuous Market Monitor
=========================
Monitors the market for trading opportunities in real-time.
Scans for signals every 5 minutes and logs strong opportunities.

Usage:
    python monitor_market.py                     # Monitor core watchlist
    python monitor_market.py SPY AAPL TSLA      # Monitor specific symbols
    python monitor_market.py --interval 300     # Scan every 5 minutes
    python monitor_market.py --min-score 40     # Only strong signals
    python monitor_market.py --log-file signals.log  # Log to file
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).parent))

from src.signals.unified_scorer import UnifiedSignalScorer, scan_with_unified_scorer


# Default watchlist - UPDATED 2026-01-03
# Only validated symbols profitable after 0.12% transaction costs
CORE_WATCHLIST = [
    # Quantum Computing (5 symbols - highest alpha)
    "IONQ", "RGTI", "QUBT", "QBTS", "ARQQ",
    # BTC Miners (2 symbols)
    "BITF", "RIOT",
    # Lidar (exceptional alpha)
    "LAZR",
    # Market reference only
    "SPY", "QQQ",
]


def format_signal_alert(signal) -> str:
    """Format a signal for display/logging."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if signal.score >= 40:
        strength = "STRONG"
    elif signal.score <= -40:
        strength = "STRONG"
    else:
        strength = "MODERATE"

    lines = [
        f"\n{'='*60}",
        f"[{timestamp}] {strength} SIGNAL: {signal.symbol}",
        f"{'='*60}",
        f"  Direction:  {signal.direction}",
        f"  Score:      {signal.score:.1f}/100",
        f"  Confidence: {signal.confidence*100:.0f}%",
        f"  Quality:    {signal.entry_quality}",
        f"",
        f"  Entry:      ${signal.price:.2f}",
        f"  Stop Loss:  ${signal.stop_loss:.2f}",
        f"  Target:     ${signal.target:.2f}",
        f"  Risk/Reward: {signal.risk_reward:.1f}x",
        f"",
        f"  {signal.recommendation}",
        f"{'='*60}",
    ]

    return "\n".join(lines)


def run_scan(symbols: List[str], min_score: float) -> List:
    """Run a single scan and return strong signals."""
    results = scan_with_unified_scorer(symbols)

    # Filter by minimum score
    strong_signals = [
        r for r in results
        if abs(r.score) >= min_score and r.entry_quality in ["EXCELLENT", "GOOD"]
    ]

    # Sort by absolute score
    strong_signals.sort(key=lambda x: abs(x.score), reverse=True)

    return strong_signals


def monitor_loop(
    symbols: List[str],
    interval_seconds: int,
    min_score: float,
    log_file: Optional[str] = None
):
    """Main monitoring loop."""
    print(f"\n{'='*60}")
    print("CONTINUOUS MARKET MONITOR")
    print(f"{'='*60}")
    print(f"Monitoring: {', '.join(symbols)}")
    print(f"Interval: {interval_seconds} seconds")
    print(f"Min Score: {min_score}")
    print(f"Log File: {log_file or 'stdout only'}")
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}")
    print("\nPress Ctrl+C to stop\n")

    # Track last signal to avoid duplicate alerts
    last_signals = {}
    scan_count = 0
    signal_count = 0

    try:
        while True:
            scan_count += 1
            timestamp = datetime.now().strftime("%H:%M:%S")

            print(f"[{timestamp}] Scanning {len(symbols)} symbols...", end=" ")

            try:
                strong_signals = run_scan(symbols, min_score)

                print(f"Found {len(strong_signals)} signals")

                for signal in strong_signals:
                    # Check if this is a new signal (different from last scan)
                    last_score = last_signals.get(signal.symbol, 0)

                    # Alert if score changed direction or magnitude changed significantly
                    score_changed = (
                        abs(signal.score - last_score) > 10 or
                        (signal.score > 0) != (last_score > 0)
                    )

                    if score_changed:
                        signal_count += 1
                        alert = format_signal_alert(signal)
                        print(alert)

                        if log_file:
                            with open(log_file, "a") as f:
                                f.write(alert + "\n")

                    last_signals[signal.symbol] = signal.score

            except Exception as e:
                print(f"Error: {e}")

            # Wait for next scan
            print(f"[{timestamp}] Next scan in {interval_seconds}s... (Total scans: {scan_count}, Signals: {signal_count})")
            time.sleep(interval_seconds)

    except KeyboardInterrupt:
        print(f"\n\nMonitor stopped. Total scans: {scan_count}, Total signals: {signal_count}")


def main():
    parser = argparse.ArgumentParser(
        description="Continuous market monitor for trading opportunities",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python monitor_market.py                        # Monitor core watchlist
  python monitor_market.py SPY AAPL TSLA NVDA    # Specific symbols
  python monitor_market.py --interval 300        # Scan every 5 minutes
  python monitor_market.py --min-score 50        # Only very strong signals
  python monitor_market.py --log-file signals.log  # Log signals to file
        """
    )

    parser.add_argument(
        'symbols',
        nargs='*',
        default=CORE_WATCHLIST,
        help='Symbols to monitor (default: core watchlist)'
    )

    parser.add_argument(
        '--interval', '-i',
        type=int,
        default=300,  # 5 minutes
        help='Scan interval in seconds (default: 300)'
    )

    parser.add_argument(
        '--min-score', '-m',
        type=float,
        default=40.0,
        help='Minimum signal score for alerts (default: 40)'
    )

    parser.add_argument(
        '--log-file', '-l',
        type=str,
        default=None,
        help='Log signals to file (optional)'
    )

    parser.add_argument(
        '--once',
        action='store_true',
        help='Run once and exit (no continuous monitoring)'
    )

    args = parser.parse_args()

    symbols = [s.upper() for s in args.symbols]

    if args.once:
        # Single scan
        print(f"\nScanning {len(symbols)} symbols for signals >= {args.min_score}...\n")
        strong_signals = run_scan(symbols, args.min_score)

        if strong_signals:
            for signal in strong_signals:
                print(format_signal_alert(signal))
            print(f"\nFound {len(strong_signals)} strong signals")
        else:
            print("No strong signals found")
    else:
        # Continuous monitoring
        monitor_loop(
            symbols=symbols,
            interval_seconds=args.interval,
            min_score=args.min_score,
            log_file=args.log_file
        )


if __name__ == "__main__":
    main()
