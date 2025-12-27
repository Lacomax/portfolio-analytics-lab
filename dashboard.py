#!/usr/bin/env python3
"""
Trading Dashboard
=================
Quick overview of the entire trading system at a glance.

Shows:
- Portfolio status and P&L
- Open positions
- Recent signals
- Today's activity
- System health

Usage:
    python dashboard.py              # Full dashboard
    python dashboard.py --compact    # Compact view
    python dashboard.py --watch      # Auto-refresh every 30s
"""

import argparse
import os
import sys
import time
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional

# Clear screen for refresh
def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')


class TradingDashboard:
    """Unified dashboard for the trading system."""

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.signals_db = self.project_dir / "data" / "signals.db"
        self.pid_dir = self.project_dir / ".pids"

    def get_portfolio_state(self) -> Optional[Dict]:
        """Get current portfolio state."""
        if not self.paper_db.exists():
            return None

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT * FROM portfolio_state WHERE id = 1"
                ).fetchone()
                return dict(row) if row else None
        except Exception:
            return None

    def get_open_positions(self) -> List[Dict]:
        """Get open positions."""
        if not self.paper_db.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT * FROM positions WHERE status = 'open'"
                ).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_todays_trades(self) -> List[Dict]:
        """Get today's closed trades."""
        if not self.paper_db.exists():
            return []

        try:
            today = datetime.now().date().isoformat()
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open' AND date(exit_time) = ?
                    ORDER BY exit_time DESC
                """, (today,)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_recent_signals(self, limit: int = 5) -> List[Dict]:
        """Get recent signals."""
        if not self.signals_db.exists():
            return []

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM signals
                    ORDER BY timestamp DESC
                    LIMIT ?
                """, (limit,)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_daemon_status(self) -> Dict:
        """Check if daemon is running."""
        status = {
            'daemon': False,
            'paper_trader': False,
            'alerts': False
        }

        for component in status.keys():
            pid_file = self.pid_dir / f"{component}.pid"
            if pid_file.exists():
                try:
                    pid = int(pid_file.read_text().strip())
                    # Check if process exists
                    os.kill(pid, 0)
                    status[component] = True
                except (ValueError, ProcessLookupError, PermissionError):
                    pass

        return status

    def get_signal_stats(self, hours: int = 24) -> Dict:
        """Get signal statistics for the last N hours."""
        if not self.signals_db.exists():
            return {'total': 0, 'strong': 0, 'avg_score': 0}

        try:
            cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()
            with sqlite3.connect(self.signals_db) as conn:
                rows = conn.execute("""
                    SELECT score FROM signals
                    WHERE timestamp > ?
                """, (cutoff,)).fetchall()

                scores = [abs(r[0]) for r in rows if r[0]]
                if not scores:
                    return {'total': 0, 'strong': 0, 'avg_score': 0}

                return {
                    'total': len(scores),
                    'strong': len([s for s in scores if s >= 50]),
                    'avg_score': sum(scores) / len(scores)
                }
        except Exception:
            return {'total': 0, 'strong': 0, 'avg_score': 0}

    def display_dashboard(self, compact: bool = False):
        """Display the dashboard."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        print("=" * 70)
        print(f"  TRADING DASHBOARD                              {now}")
        print("=" * 70)

        # System Status
        status = self.get_daemon_status()
        status_line = []
        for component, running in status.items():
            indicator = "ON" if running else "OFF"
            status_line.append(f"{component}: {indicator}")
        print(f"\n  System: {' | '.join(status_line)}")

        # Portfolio Summary
        state = self.get_portfolio_state()
        if state:
            equity = state.get('equity', 0)
            initial = state.get('initial_capital', 10000)
            pnl = equity - initial
            pnl_pct = (pnl / initial) * 100 if initial else 0
            peak = state.get('peak_equity', initial)
            dd = ((peak - equity) / peak * 100) if peak > 0 else 0

            print("\n" + "-" * 70)
            print("  PORTFOLIO")
            print("-" * 70)
            print(f"  Equity:     ${equity:,.2f} ({pnl_pct:+.1f}% total)")
            print(f"  Cash:       ${state.get('cash', 0):,.2f}")
            print(f"  P&L:        ${pnl:+,.2f}")
            print(f"  Drawdown:   {dd:.1f}% (Max: {state.get('max_drawdown', 0):.1f}%)")
            print(f"  Win Rate:   {state.get('win_count', 0)}/{state.get('trade_count', 0)} trades")
        else:
            print("\n  No portfolio data. Run paper_trader.py first.")

        # Open Positions
        positions = self.get_open_positions()
        if positions:
            print("\n" + "-" * 70)
            print("  OPEN POSITIONS")
            print("-" * 70)

            for pos in positions[:5]:  # Show max 5
                direction = "L" if pos['direction'] == 'long' else "S"
                symbol = pos['symbol']
                entry = pos['entry_price']
                stop = pos['stop_loss']
                target = pos['target']

                print(f"  {direction} {symbol:<10} Entry: ${entry:.2f} | "
                      f"Stop: ${stop:.2f} | Target: ${target:.2f}")

            if len(positions) > 5:
                print(f"  ... and {len(positions) - 5} more")
        elif state:
            print("\n  No open positions")

        # Today's Activity
        todays_trades = self.get_todays_trades()
        signal_stats = self.get_signal_stats(24)

        print("\n" + "-" * 70)
        print("  TODAY'S ACTIVITY")
        print("-" * 70)

        if todays_trades:
            wins = len([t for t in todays_trades if (t.get('pnl') or 0) > 0])
            losses = len(todays_trades) - wins
            daily_pnl = sum(t.get('pnl', 0) or 0 for t in todays_trades)
            print(f"  Trades: {len(todays_trades)} (W:{wins} L:{losses}) | P&L: ${daily_pnl:+,.2f}")
        else:
            print("  No trades today")

        print(f"  Signals (24h): {signal_stats['total']} total | "
              f"{signal_stats['strong']} strong | "
              f"Avg score: {signal_stats['avg_score']:.0f}")

        # Recent Signals (if not compact)
        if not compact:
            signals = self.get_recent_signals(5)
            if signals:
                print("\n" + "-" * 70)
                print("  RECENT SIGNALS")
                print("-" * 70)

                for sig in signals:
                    symbol = sig['symbol']
                    score = sig.get('score', 0)
                    direction = "L" if score > 0 else "S"
                    quality = sig.get('entry_quality', 'N/A')
                    time_str = sig.get('timestamp', '')[:16]

                    print(f"  {direction} {symbol:<10} Score: {abs(score):>5.1f} | "
                          f"Quality: {quality:<10} | {time_str}")

        print("\n" + "=" * 70)

        # Quick tips
        if not compact:
            print("\nQuick Commands:")
            print("  python paper_trader.py --status      # Detailed portfolio")
            print("  python paper_trader.py --analyze     # Performance analysis")
            print("  python optimize_watchlist.py         # Symbol recommendations")
            print("  python portfolio_alerts.py --check   # Health check")
            print("=" * 70)

    def watch(self, interval: int = 30):
        """Auto-refresh dashboard."""
        try:
            while True:
                clear_screen()
                self.display_dashboard(compact=True)
                print(f"\n  Refreshing in {interval}s... (Ctrl+C to stop)")
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\n\nDashboard stopped.")


def main():
    parser = argparse.ArgumentParser(
        description='Trading system dashboard'
    )
    parser.add_argument('--compact', '-c', action='store_true',
                        help='Compact view without signals')
    parser.add_argument('--watch', '-w', action='store_true',
                        help='Auto-refresh mode')
    parser.add_argument('--interval', '-i', type=int, default=30,
                        help='Refresh interval in seconds (default: 30)')

    args = parser.parse_args()

    dashboard = TradingDashboard()

    if args.watch:
        dashboard.watch(interval=args.interval)
    else:
        dashboard.display_dashboard(compact=args.compact)


if __name__ == '__main__':
    main()
