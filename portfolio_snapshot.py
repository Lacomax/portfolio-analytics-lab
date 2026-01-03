#!/usr/bin/env python3
"""
Portfolio Snapshot
==================
Take a snapshot of current portfolio state for record-keeping.

Usage:
    python portfolio_snapshot.py                # Show current snapshot
    python portfolio_snapshot.py --save         # Save to file
    python portfolio_snapshot.py --history      # Show saved snapshots
    python portfolio_snapshot.py --compare      # Compare with previous
"""

import argparse
import sys
import os
import json
from datetime import datetime
from typing import Dict, Any, List, Optional

sys.path.insert(0, '.')


SNAPSHOT_DIR = 'data/snapshots'


def ensure_snapshot_dir():
    """Ensure snapshot directory exists."""
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)


def get_paper_portfolio() -> Dict[str, Any]:
    """Get paper trading portfolio status."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio
        portfolio = PaperPortfolio()

        positions = portfolio.get_open_positions()
        trades = portfolio.get_trade_history(limit=10)

        return {
            'capital': portfolio.initial_capital,
            'cash': portfolio.cash,
            'positions': positions,
            'recent_trades': trades,
            'stats': portfolio.get_stats()
        }
    except Exception as e:
        return {'error': str(e)}


def get_signals_summary() -> Dict[str, Any]:
    """Get recent signals summary."""
    try:
        from src.persistence.signal_store import SignalStore
        store = SignalStore()

        # Get all signals from today
        signals = store.get_signals(limit=50)

        long_signals = sum(1 for s in signals if s.get('score', 0) > 0)
        short_signals = sum(1 for s in signals if s.get('score', 0) < 0)

        return {
            'total': len(signals),
            'long': long_signals,
            'short': short_signals,
            'avg_score': sum(s.get('score', 0) for s in signals) / len(signals) if signals else 0
        }
    except Exception as e:
        return {'error': str(e)}


def create_snapshot() -> Dict[str, Any]:
    """Create a complete portfolio snapshot."""
    snapshot = {
        'timestamp': datetime.now().isoformat(),
        'version': '1.0',
        'portfolio': get_paper_portfolio(),
        'signals': get_signals_summary(),
        'market': {}
    }

    # Get market status
    try:
        from src.utils.market_hours import get_market_status
        status = get_market_status('SPY')
        snapshot['market'] = {
            'is_open': status.is_open,
            'session': status.current_session.value,
            'trading_allowed': status.trading_allowed
        }
    except (ImportError, AttributeError):
        pass

    # Calculate summary metrics
    portfolio = snapshot.get('portfolio', {})
    if 'error' not in portfolio:
        cash = portfolio.get('cash', 0)
        positions = portfolio.get('positions', [])
        positions_value = sum(
            p.get('current_price', 0) * p.get('shares', 0)
            for p in positions
        )
        snapshot['summary'] = {
            'total_value': cash + positions_value,
            'cash': cash,
            'invested': positions_value,
            'num_positions': len(positions),
            'unrealized_pnl': sum(p.get('unrealized_pnl', 0) for p in positions)
        }

    return snapshot


def save_snapshot(snapshot: Dict[str, Any]) -> str:
    """Save snapshot to file."""
    ensure_snapshot_dir()

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"{SNAPSHOT_DIR}/snapshot_{timestamp}.json"

    with open(filename, 'w') as f:
        json.dump(snapshot, f, indent=2, default=str)

    return filename


def load_snapshots(limit: int = 10) -> List[Dict[str, Any]]:
    """Load recent snapshots."""
    ensure_snapshot_dir()

    files = sorted(
        [f for f in os.listdir(SNAPSHOT_DIR) if f.endswith('.json')],
        reverse=True
    )[:limit]

    snapshots = []
    for filename in files:
        try:
            with open(f"{SNAPSHOT_DIR}/{filename}") as f:
                snapshots.append(json.load(f))
        except (IOError, json.JSONDecodeError):
            pass

    return snapshots


def compare_snapshots(current: Dict, previous: Dict) -> Dict[str, Any]:
    """Compare two snapshots."""
    comparison = {
        'current_time': current.get('timestamp'),
        'previous_time': previous.get('timestamp'),
        'changes': {}
    }

    # Compare summary values
    curr_summary = current.get('summary', {})
    prev_summary = previous.get('summary', {})

    for key in ['total_value', 'cash', 'invested', 'num_positions', 'unrealized_pnl']:
        curr_val = curr_summary.get(key, 0)
        prev_val = prev_summary.get(key, 0)
        diff = curr_val - prev_val
        pct = (diff / prev_val * 100) if prev_val != 0 else 0

        comparison['changes'][key] = {
            'current': curr_val,
            'previous': prev_val,
            'change': diff,
            'change_pct': pct
        }

    return comparison


def print_snapshot(snapshot: Dict[str, Any]) -> None:
    """Print formatted snapshot."""
    print("\n" + "=" * 60)
    print(f"PORTFOLIO SNAPSHOT - {snapshot.get('timestamp', 'Unknown')}")
    print("=" * 60)

    # Summary
    summary = snapshot.get('summary', {})
    if summary:
        print(f"\nVALUE: ${summary.get('total_value', 0):,.2f}")
        print(f"  Cash: ${summary.get('cash', 0):,.2f}")
        print(f"  Invested: ${summary.get('invested', 0):,.2f}")
        print(f"  Positions: {summary.get('num_positions', 0)}")
        print(f"  Unrealized P&L: ${summary.get('unrealized_pnl', 0):,.2f}")

    # Market
    market = snapshot.get('market', {})
    if market:
        print(f"\nMARKET: {'Open' if market.get('is_open') else 'Closed'} "
              f"({market.get('session', 'unknown')})")

    # Positions
    portfolio = snapshot.get('portfolio', {})
    positions = portfolio.get('positions', [])
    if positions:
        print("\nOPEN POSITIONS:")
        for p in positions:
            pnl = p.get('unrealized_pnl', 0)
            pnl_str = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
            print(f"  {p.get('symbol')}: {p.get('shares')} @ ${p.get('entry_price', 0):.2f} "
                  f"-> ${p.get('current_price', 0):.2f} ({pnl_str})")

    # Signals
    signals = snapshot.get('signals', {})
    if signals and 'error' not in signals:
        print(f"\nSIGNALS: {signals.get('total', 0)} total "
              f"(L:{signals.get('long', 0)} S:{signals.get('short', 0)})")

    print("\n" + "=" * 60)


def print_comparison(comparison: Dict[str, Any]) -> None:
    """Print snapshot comparison."""
    print("\n" + "=" * 60)
    print("SNAPSHOT COMPARISON")
    print("=" * 60)
    print(f"Current: {comparison.get('current_time', 'Unknown')}")
    print(f"Previous: {comparison.get('previous_time', 'Unknown')}")

    print("\nCHANGES:")
    for key, data in comparison.get('changes', {}).items():
        change = data['change']
        pct = data['change_pct']
        sign = '+' if change >= 0 else ''
        print(f"  {key}: {data['current']:.2f} ({sign}{change:.2f}, {sign}{pct:.1f}%)")

    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Portfolio snapshot tool")
    parser.add_argument("--save", action="store_true", help="Save snapshot to file")
    parser.add_argument("--history", action="store_true", help="Show saved snapshots")
    parser.add_argument("--compare", action="store_true", help="Compare with previous")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--limit", type=int, default=5, help="Number of snapshots to show")

    args = parser.parse_args()

    if args.history:
        snapshots = load_snapshots(args.limit)
        if not snapshots:
            print("No saved snapshots found.")
            return

        print(f"\nLast {len(snapshots)} snapshots:")
        for s in snapshots:
            summary = s.get('summary', {})
            print(f"  {s.get('timestamp')}: ${summary.get('total_value', 0):,.2f}")
        return

    # Create current snapshot
    snapshot = create_snapshot()

    if args.save:
        filename = save_snapshot(snapshot)
        print(f"Snapshot saved to: {filename}")

    if args.compare:
        previous_snapshots = load_snapshots(1)
        if previous_snapshots:
            comparison = compare_snapshots(snapshot, previous_snapshots[0])
            if args.json:
                print(json.dumps(comparison, indent=2, default=str))
            else:
                print_comparison(comparison)
        else:
            print("No previous snapshot to compare with.")
        return

    if args.json:
        print(json.dumps(snapshot, indent=2, default=str))
    else:
        print_snapshot(snapshot)


if __name__ == "__main__":
    main()
