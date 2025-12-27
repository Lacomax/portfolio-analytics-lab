#!/usr/bin/env python3
"""
Position Monitor
================
Real-time monitoring of open positions with live P&L updates.
Shows unrealized gains/losses and distance to stops/targets.

Usage:
    python position_monitor.py              # Show positions once
    python position_monitor.py --watch      # Continuous updates
    python position_monitor.py --refresh 10 # Update every 10 seconds
    python position_monitor.py --alerts     # Enable Telegram alerts
"""

import argparse
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


@dataclass
class PositionStatus:
    """Status of an open position."""
    symbol: str
    direction: str
    shares: int
    entry_price: float
    current_price: float
    stop_loss: float
    target: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    distance_to_stop_pct: float
    distance_to_target_pct: float
    status: str  # PROFIT, LOSS, BREAKEVEN, NEAR_STOP, NEAR_TARGET
    risk_reward_current: float


class PositionMonitor:
    """Monitors open positions with real-time prices."""

    def __init__(self, enable_alerts: bool = False):
        self.paper_db = Path(__file__).parent / "data" / "paper_trading.db"
        self.enable_alerts = enable_alerts

        # Telegram
        self.telegram_token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.telegram_chat = os.environ.get('TELEGRAM_CHAT_ID')

        # Alert thresholds
        self.near_stop_threshold = 2.0  # Alert when within 2% of stop
        self.near_target_threshold = 2.0  # Alert when within 2% of target

        # Track sent alerts to avoid duplicates
        self.sent_alerts = set()

    def get_open_positions(self) -> List[Dict]:
        """Get all open positions from paper trading."""
        if not self.paper_db.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions WHERE status = 'open'
                """).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_portfolio_state(self) -> Optional[Dict]:
        """Get portfolio state."""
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

    def get_current_price(self, symbol: str) -> Optional[float]:
        """Get current price for symbol."""
        if not YFINANCE_AVAILABLE:
            return None

        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period='1d')
            if not data.empty:
                return data['Close'].iloc[-1]
        except Exception:
            pass
        return None

    def analyze_position(self, position: Dict) -> Optional[PositionStatus]:
        """Analyze a position with current price."""
        symbol = position.get('symbol', '')
        current = self.get_current_price(symbol)

        if current is None:
            return None

        direction = position.get('direction', 'long')
        shares = position.get('shares', 0)
        entry = position.get('entry_price', 0)
        stop = position.get('stop_loss', 0)
        target = position.get('target', 0)

        if entry <= 0:
            return None

        # Calculate P&L
        if direction == 'long':
            unrealized_pnl = (current - entry) * shares
            unrealized_pnl_pct = ((current - entry) / entry) * 100

            # Distance to stop/target
            distance_to_stop = ((current - stop) / current) * 100 if stop > 0 else 100
            distance_to_target = ((target - current) / current) * 100 if target > 0 else 100

            # Current R:R (remaining reward / risk taken)
            risk_taken = entry - stop if stop > 0 else entry * 0.05
            reward_remaining = target - current if target > 0 else current * 0.05
            rr = reward_remaining / risk_taken if risk_taken > 0 else 0

        else:  # short
            unrealized_pnl = (entry - current) * shares
            unrealized_pnl_pct = ((entry - current) / entry) * 100

            distance_to_stop = ((stop - current) / current) * 100 if stop > 0 else 100
            distance_to_target = ((current - target) / current) * 100 if target > 0 else 100

            risk_taken = stop - entry if stop > 0 else entry * 0.05
            reward_remaining = current - target if target > 0 else current * 0.05
            rr = reward_remaining / risk_taken if risk_taken > 0 else 0

        # Determine status
        if distance_to_stop <= self.near_stop_threshold:
            status = "NEAR_STOP"
        elif distance_to_target <= self.near_target_threshold:
            status = "NEAR_TARGET"
        elif unrealized_pnl_pct > 1:
            status = "PROFIT"
        elif unrealized_pnl_pct < -1:
            status = "LOSS"
        else:
            status = "BREAKEVEN"

        return PositionStatus(
            symbol=symbol,
            direction=direction,
            shares=shares,
            entry_price=entry,
            current_price=current,
            stop_loss=stop,
            target=target,
            unrealized_pnl=unrealized_pnl,
            unrealized_pnl_pct=unrealized_pnl_pct,
            distance_to_stop_pct=distance_to_stop,
            distance_to_target_pct=distance_to_target,
            status=status,
            risk_reward_current=rr
        )

    def send_alert(self, message: str):
        """Send Telegram alert."""
        if not self.enable_alerts or not REQUESTS_AVAILABLE:
            return

        if not self.telegram_token or not self.telegram_chat:
            return

        # Avoid duplicate alerts
        alert_key = message[:50]
        if alert_key in self.sent_alerts:
            return
        self.sent_alerts.add(alert_key)

        try:
            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            requests.post(url, json={
                'chat_id': self.telegram_chat,
                'text': message
            }, timeout=10)
        except Exception:
            pass

    def get_all_positions_status(self) -> List[PositionStatus]:
        """Get status for all open positions."""
        positions = self.get_open_positions()
        statuses = []

        for pos in positions:
            status = self.analyze_position(pos)
            if status:
                statuses.append(status)

                # Send alerts for critical conditions
                if self.enable_alerts:
                    if status.status == "NEAR_STOP":
                        self.send_alert(
                            f"[NEAR STOP] {status.symbol}\n"
                            f"Current: ${status.current_price:.2f}\n"
                            f"Stop: ${status.stop_loss:.2f}\n"
                            f"Distance: {status.distance_to_stop_pct:.1f}%"
                        )
                    elif status.status == "NEAR_TARGET":
                        self.send_alert(
                            f"[NEAR TARGET] {status.symbol}\n"
                            f"Current: ${status.current_price:.2f}\n"
                            f"Target: ${status.target:.2f}\n"
                            f"P&L: ${status.unrealized_pnl:.2f}"
                        )

        return statuses

    def print_positions(self, statuses: List[PositionStatus]):
        """Print positions in readable format."""
        print("\n" + "=" * 90)
        print(f"  POSITION MONITOR - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 90)

        if not statuses:
            print("\n  No open positions")
            return

        # Calculate totals
        total_pnl = sum(s.unrealized_pnl for s in statuses)
        total_value = sum(s.shares * s.current_price for s in statuses)

        # Portfolio summary
        portfolio = self.get_portfolio_state()
        if portfolio:
            equity = portfolio.get('equity', 0)
            initial = portfolio.get('initial_capital', 10000)
            total_return = ((equity - initial) / initial) * 100

            print(f"\n  Portfolio: ${equity:,.2f} ({total_return:+.1f}%)")
            print(f"  Open P&L:  ${total_pnl:+,.2f}")
            print(f"  Exposure:  ${total_value:,.2f}")

        # Position details
        print("\n  OPEN POSITIONS")
        print("-" * 90)
        print(f"  {'Symbol':<8} {'Dir':>5} {'Shares':>7} {'Entry':>10} {'Current':>10} "
              f"{'P&L':>12} {'P&L%':>8} {'Status':<12}")
        print("-" * 90)

        for s in statuses:
            dir_str = "LONG" if s.direction == "long" else "SHORT"

            # Status indicator
            if s.status == "NEAR_STOP":
                status_str = "!! STOP"
            elif s.status == "NEAR_TARGET":
                status_str = ">> TARGET"
            elif s.status == "PROFIT":
                status_str = "+ PROFIT"
            elif s.status == "LOSS":
                status_str = "- LOSS"
            else:
                status_str = "= FLAT"

            print(f"  {s.symbol:<8} {dir_str:>5} {s.shares:>7} ${s.entry_price:>9.2f} "
                  f"${s.current_price:>9.2f} ${s.unrealized_pnl:>+11.2f} "
                  f"{s.unrealized_pnl_pct:>+7.1f}% {status_str:<12}")

        # Stop/Target distances
        print("\n  LEVELS")
        print("-" * 90)
        print(f"  {'Symbol':<8} {'Stop':>10} {'Dist':>8} {'Target':>10} {'Dist':>8} {'R:R':>6}")
        print("-" * 90)

        for s in statuses:
            stop_dist = f"{s.distance_to_stop_pct:.1f}%"
            target_dist = f"{s.distance_to_target_pct:.1f}%"

            print(f"  {s.symbol:<8} ${s.stop_loss:>9.2f} {stop_dist:>8} "
                  f"${s.target:>9.2f} {target_dist:>8} {s.risk_reward_current:>5.1f}")

        print("\n" + "=" * 90)

        # Warnings
        near_stop = [s for s in statuses if s.status == "NEAR_STOP"]
        if near_stop:
            print("\n  WARNING: Positions near stop loss:")
            for s in near_stop:
                print(f"    {s.symbol}: {s.distance_to_stop_pct:.1f}% from stop")

        near_target = [s for s in statuses if s.status == "NEAR_TARGET"]
        if near_target:
            print("\n  OPPORTUNITY: Positions near target:")
            for s in near_target:
                print(f"    {s.symbol}: {s.distance_to_target_pct:.1f}% from target, P&L ${s.unrealized_pnl:.2f}")

        print("=" * 90)

    def watch(self, refresh_interval: int = 30):
        """Continuous monitoring."""
        print(f"\nWatching positions (refresh every {refresh_interval}s)")
        print("Press Ctrl+C to stop\n")

        try:
            while True:
                # Clear screen (works on most terminals)
                print("\033[2J\033[H", end="")

                statuses = self.get_all_positions_status()
                self.print_positions(statuses)

                print(f"\n  Next update in {refresh_interval}s...")
                time.sleep(refresh_interval)

        except KeyboardInterrupt:
            print("\n\nStopped")


def main():
    parser = argparse.ArgumentParser(description='Position monitor')
    parser.add_argument('--watch', '-w', action='store_true',
                        help='Continuous monitoring')
    parser.add_argument('--refresh', '-r', type=int, default=30,
                        help='Refresh interval in seconds (default: 30)')
    parser.add_argument('--alerts', '-a', action='store_true',
                        help='Enable Telegram alerts')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    if not YFINANCE_AVAILABLE:
        print("Error: yfinance required. Install with: pip install yfinance")
        return

    monitor = PositionMonitor(enable_alerts=args.alerts)

    if args.watch:
        monitor.watch(refresh_interval=args.refresh)
    else:
        statuses = monitor.get_all_positions_status()

        if args.json:
            import json
            data = [{
                'symbol': s.symbol,
                'direction': s.direction,
                'shares': s.shares,
                'entry_price': s.entry_price,
                'current_price': s.current_price,
                'unrealized_pnl': s.unrealized_pnl,
                'unrealized_pnl_pct': s.unrealized_pnl_pct,
                'status': s.status
            } for s in statuses]
            print(json.dumps(data, indent=2))
        else:
            monitor.print_positions(statuses)


if __name__ == '__main__':
    main()
