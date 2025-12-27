#!/usr/bin/env python3
"""
Signal Review CLI
=================
Review signals stored by the daemon and decide on trades.
Use with Claude Code (your MAX plan) for AI-assisted decisions.

Usage:
    python review_signals.py                # Show pending signals
    python review_signals.py --stats        # Show performance stats
    python review_signals.py --symbol BTC-USD  # Filter by symbol
    python review_signals.py --mark 123 traded  # Mark signal as traded
    python review_signals.py --result 123 150.50  # Record trade P&L

Workflow:
    1. Daemon runs 24/7 storing signals (no AI cost)
    2. You review signals with this CLI
    3. Ask Claude Code for analysis (uses your MAX plan)
    4. Execute trades manually or mark as skipped
    5. Record results for performance tracking
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict

sys.path.insert(0, str(Path(__file__).parent))

from src.persistence.signal_store import SignalStore


def format_signal(sig: Dict, detailed: bool = False) -> str:
    """Format a signal for display."""
    direction = "LONG" if 'LONG' in sig.get('direction', '') else "SHORT"
    direction_symbol = "+" if direction == "LONG" else "-"

    # Basic format
    lines = [
        f"[{sig['id']:4}] {sig['symbol']:10} | {direction:5} | "
        f"Score: {direction_symbol}{abs(sig['score']):5.1f} | "
        f"Quality: {sig['entry_quality']:9} | "
        f"Status: {sig['status']}"
    ]

    if detailed:
        timestamp = sig.get('timestamp', '')[:19]
        lines.append(
            f"       Time: {timestamp} | "
            f"Entry: ${sig['price']:.2f} | "
            f"Stop: ${sig['stop_loss']:.2f} | "
            f"Target: ${sig['target']:.2f} | "
            f"R:R: {sig['risk_reward']:.1f}x"
        )
        if sig.get('recommendation'):
            lines.append(f"       {sig['recommendation']}")
        if sig.get('notes'):
            lines.append(f"       Notes: {sig['notes']}")
        if sig.get('trade_result') is not None:
            result = sig['trade_result']
            result_str = f"+${result:.2f}" if result > 0 else f"-${abs(result):.2f}"
            lines.append(f"       Trade Result: {result_str}")

    return "\n".join(lines)


def show_signals(
    store: SignalStore,
    symbol: str = None,
    status: str = None,
    hours: int = 24,
    min_score: float = None,
    direction: str = None,
    detailed: bool = False,
    limit: int = 50
):
    """Display signals with filters."""
    signals = store.get_signals(
        symbol=symbol,
        status=status,
        hours=hours,
        min_score=min_score,
        direction=direction,
        limit=limit
    )

    if not signals:
        print("No signals found matching criteria.")
        return

    print(f"\n{'='*80}")
    print(f"SIGNALS ({len(signals)} found)")
    print(f"{'='*80}\n")

    # Group by status
    by_status = {}
    for sig in signals:
        s = sig['status']
        if s not in by_status:
            by_status[s] = []
        by_status[s].append(sig)

    # Show new signals first
    for status in ['new', 'reviewed', 'traded', 'skipped', 'expired']:
        if status in by_status:
            print(f"\n--- {status.upper()} ---")
            for sig in by_status[status]:
                print(format_signal(sig, detailed))


def show_actionable(store: SignalStore, min_score: float = 40):
    """Show actionable signals (new, high quality)."""
    signals = store.get_actionable_signals(min_score)

    if not signals:
        print("\nNo actionable signals at the moment.")
        print("Consider lowering --min-score or waiting for new signals.")
        return

    print(f"\n{'='*80}")
    print(f"ACTIONABLE SIGNALS ({len(signals)} opportunities)")
    print(f"{'='*80}")
    print("These are NEW signals with score >= {:.0f} and EXCELLENT/GOOD quality\n".format(min_score))

    longs = [s for s in signals if 'LONG' in s['direction']]
    shorts = [s for s in signals if 'SHORT' in s['direction']]

    if longs:
        print("BUY CANDIDATES:")
        for sig in longs:
            print(format_signal(sig, detailed=True))
            print()

    if shorts:
        print("\nSELL/SHORT CANDIDATES:")
        for sig in shorts:
            print(format_signal(sig, detailed=True))
            print()

    print("-" * 80)
    print("Next steps:")
    print("  1. Ask Claude Code for analysis: 'Analyze signal ID 123'")
    print("  2. Mark as reviewed: python review_signals.py --mark 123 reviewed")
    print("  3. If trading:       python review_signals.py --mark 123 traded")
    print("  4. Record result:    python review_signals.py --result 123 <pnl>")


def show_stats(store: SignalStore, symbol: str = None):
    """Show signal and trading statistics."""
    stats = store.get_stats(symbol)

    if not stats:
        print("No statistics available yet.")
        return

    print(f"\n{'='*80}")
    print("SIGNAL STATISTICS")
    print(f"{'='*80}\n")

    print(f"{'Symbol':<12} {'Signals':>8} {'Traded':>8} {'Wins':>8} {'Win%':>8} {'P&L':>12}")
    print("-" * 60)

    total_signals = 0
    total_traded = 0
    total_wins = 0
    total_pnl = 0

    for s in stats:
        win_rate = (s['win_count'] / s['traded_count'] * 100) if s['traded_count'] > 0 else 0
        pnl_str = f"${s['total_pnl']:+.2f}" if s['total_pnl'] else "$0.00"

        print(
            f"{s['symbol']:<12} "
            f"{s['total_signals']:>8} "
            f"{s['traded_count']:>8} "
            f"{s['win_count']:>8} "
            f"{win_rate:>7.1f}% "
            f"{pnl_str:>12}"
        )

        total_signals += s['total_signals']
        total_traded += s['traded_count']
        total_wins += s['win_count']
        total_pnl += s['total_pnl'] or 0

    print("-" * 60)
    overall_win_rate = (total_wins / total_traded * 100) if total_traded > 0 else 0
    print(
        f"{'TOTAL':<12} "
        f"{total_signals:>8} "
        f"{total_traded:>8} "
        f"{total_wins:>8} "
        f"{overall_win_rate:>7.1f}% "
        f"${total_pnl:>+11.2f}"
    )


def show_daemon_status(store: SignalStore):
    """Show daemon status."""
    status = store.get_daemon_status()

    if not status:
        print("\nDaemon has never run or database is empty.")
        return

    print(f"\n{'='*80}")
    print("DAEMON STATUS")
    print(f"{'='*80}\n")

    running = "RUNNING" if status.get('is_running') else "STOPPED"
    print(f"Status:      {running}")
    print(f"Last scan:   {status.get('last_scan', 'Never')}")
    print(f"Total scans: {status.get('scan_count', 0)}")
    print(f"Signals:     {status.get('signal_count', 0)}")
    print(f"Errors:      {status.get('error_count', 0)}")
    print(f"Started:     {status.get('started_at', 'N/A')}")

    symbols = status.get('symbols', [])
    if symbols:
        print(f"Symbols:     {len(symbols)} ({', '.join(symbols[:5])}{'...' if len(symbols) > 5 else ''})")


def show_for_claude(store: SignalStore, signal_id: int = None, symbol: str = None):
    """Format signal data for Claude Code analysis."""
    if signal_id:
        # Get specific signal
        signals = store.get_signals(limit=1000)
        sig = next((s for s in signals if s['id'] == signal_id), None)
        if not sig:
            print(f"Signal {signal_id} not found.")
            return
        signals = [sig]
    elif symbol:
        signals = store.get_signals(symbol=symbol, hours=48, limit=10)
    else:
        signals = store.get_actionable_signals(min_score=30)

    if not signals:
        print("No signals to analyze.")
        return

    print("\n--- COPY THIS FOR CLAUDE CODE ANALYSIS ---\n")
    print("Please analyze these trading signals:\n")

    for sig in signals[:5]:  # Limit to 5 to not overwhelm
        print(f"Signal ID: {sig['id']}")
        print(f"Symbol: {sig['symbol']}")
        print(f"Direction: {sig['direction']}")
        print(f"Score: {sig['score']:.1f}/100")
        print(f"Confidence: {sig['confidence']*100:.0f}%")
        print(f"Entry Quality: {sig['entry_quality']}")
        print(f"Price: ${sig['price']:.2f}")
        print(f"Stop Loss: ${sig['stop_loss']:.2f}")
        print(f"Target: ${sig['target']:.2f}")
        print(f"Risk/Reward: {sig['risk_reward']:.1f}x")
        print(f"Time: {sig['timestamp']}")
        print(f"Recommendation: {sig['recommendation']}")
        print()

    print("Questions for Claude:")
    print("1. Should I take this trade?")
    print("2. What's the current market context for this symbol?")
    print("3. Are there any risks I should consider?")
    print("\n--- END ---")


def main():
    parser = argparse.ArgumentParser(
        description="Review and manage trading signals",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python review_signals.py                    # Show pending signals
  python review_signals.py --actionable       # Show actionable opportunities
  python review_signals.py --stats            # Performance statistics
  python review_signals.py --daemon           # Daemon status
  python review_signals.py --symbol BTC-USD   # Filter by symbol
  python review_signals.py --status new       # Filter by status
  python review_signals.py --hours 4          # Last 4 hours only
  python review_signals.py --detailed         # Show full details
  python review_signals.py --mark 123 traded  # Update signal status
  python review_signals.py --result 123 50    # Record $50 profit
  python review_signals.py --for-claude       # Format for Claude analysis
  python review_signals.py --for-claude --id 123  # Specific signal for Claude
        """
    )

    # View modes
    parser.add_argument('--actionable', '-a', action='store_true',
                        help='Show actionable signals only')
    parser.add_argument('--stats', action='store_true',
                        help='Show performance statistics')
    parser.add_argument('--daemon', action='store_true',
                        help='Show daemon status')
    parser.add_argument('--for-claude', '-c', action='store_true',
                        help='Format output for Claude Code analysis')

    # Filters
    parser.add_argument('--symbol', '-s', type=str, help='Filter by symbol')
    parser.add_argument('--status', type=str,
                        choices=['new', 'reviewed', 'traded', 'skipped', 'expired'],
                        help='Filter by status')
    parser.add_argument('--hours', type=int, default=24,
                        help='Look back hours (default: 24)')
    parser.add_argument('--min-score', '-m', type=float, default=40,
                        help='Minimum score (default: 40)')
    parser.add_argument('--direction', '-d', type=str,
                        choices=['long', 'short'],
                        help='Filter by direction')
    parser.add_argument('--detailed', action='store_true',
                        help='Show detailed signal info')
    parser.add_argument('--limit', type=int, default=50,
                        help='Max signals to show (default: 50)')

    # Actions
    parser.add_argument('--mark', nargs=2, metavar=('ID', 'STATUS'),
                        help='Mark signal status (e.g., --mark 123 traded)')
    parser.add_argument('--result', nargs=2, metavar=('ID', 'PNL'),
                        help='Record trade result (e.g., --result 123 50.00)')
    parser.add_argument('--note', nargs=2, metavar=('ID', 'NOTE'),
                        help='Add note to signal')
    parser.add_argument('--id', type=int,
                        help='Signal ID for --for-claude')

    # Maintenance
    parser.add_argument('--cleanup', type=int, metavar='DAYS',
                        help='Remove signals older than N days')
    parser.add_argument('--expire', action='store_true',
                        help='Expire old unreviewed signals')

    args = parser.parse_args()

    store = SignalStore()

    # Handle actions first
    if args.mark:
        signal_id, status = int(args.mark[0]), args.mark[1]
        store.update_status(signal_id, status)
        print(f"Signal {signal_id} marked as '{status}'")
        return

    if args.result:
        signal_id, pnl = int(args.result[0]), float(args.result[1])
        store.record_trade_result(signal_id, pnl)
        print(f"Recorded ${pnl:+.2f} result for signal {signal_id}")
        return

    if args.note:
        signal_id, note = int(args.note[0]), args.note[1]
        store.update_status(signal_id, store.get_signals(limit=1000), note)
        print(f"Added note to signal {signal_id}")
        return

    if args.cleanup:
        store.cleanup(days=args.cleanup)
        print(f"Cleaned up signals older than {args.cleanup} days")
        return

    if args.expire:
        store.expire_old_signals()
        print("Expired old unreviewed signals")
        return

    # Handle view modes
    if args.for_claude:
        show_for_claude(store, signal_id=args.id, symbol=args.symbol)
    elif args.stats:
        show_stats(store, symbol=args.symbol)
    elif args.daemon:
        show_daemon_status(store)
    elif args.actionable:
        show_actionable(store, min_score=args.min_score)
    else:
        show_signals(
            store,
            symbol=args.symbol,
            status=args.status,
            hours=args.hours,
            min_score=args.min_score,
            direction=args.direction.upper() if args.direction else None,
            detailed=args.detailed,
            limit=args.limit
        )


if __name__ == "__main__":
    main()
