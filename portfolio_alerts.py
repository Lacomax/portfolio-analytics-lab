#!/usr/bin/env python3
"""
Portfolio Alert System
======================
Monitors portfolio health and sends intelligent alerts for:
- Drawdown warnings (approaching limits)
- Win/loss streaks
- Equity milestones (new highs, recovery)
- Daily/weekly performance summaries
- Risk condition changes

Usage:
    python portfolio_alerts.py                     # Run continuous monitoring
    python portfolio_alerts.py --check             # Single check
    python portfolio_alerts.py --weekly            # Send weekly report
    python portfolio_alerts.py --threshold 10     # Alert at 10% drawdown
"""

import argparse
import os
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from enum import Enum

# Try to import requests for Telegram
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


class AlertLevel(Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
    CELEBRATION = "CELEBRATION"


@dataclass
class Alert:
    """An alert to be sent."""
    level: AlertLevel
    title: str
    message: str
    timestamp: datetime = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


class TelegramNotifier:
    """Send notifications via Telegram."""

    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        self.enabled = bool(self.token and self.chat_id and REQUESTS_AVAILABLE)

    def send(self, message: str, silent: bool = False):
        """Send a message."""
        if not self.enabled:
            return False

        try:
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            data = {
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML',
                'disable_notification': silent
            }
            response = requests.post(url, data=data, timeout=10)
            return response.status_code == 200
        except Exception:
            return False

    def send_alert(self, alert: Alert) -> bool:
        """Send an alert with appropriate formatting."""
        level_emoji = {
            AlertLevel.INFO: "INFO",
            AlertLevel.WARNING: "WARNING",
            AlertLevel.CRITICAL: "CRITICAL",
            AlertLevel.CELEBRATION: "SUCCESS"
        }

        msg = (
            f"<b>{level_emoji[alert.level]}: {alert.title}</b>\n\n"
            f"{alert.message}\n\n"
            f"<i>{alert.timestamp.strftime('%Y-%m-%d %H:%M')}</i>"
        )

        silent = alert.level == AlertLevel.INFO
        return self.send(msg, silent=silent)


class PortfolioMonitor:
    """Monitors portfolio health and generates alerts."""

    def __init__(
        self,
        paper_db_path: str = None,
        drawdown_warning: float = 5.0,
        drawdown_critical: float = 10.0,
        loss_streak_warning: int = 3,
        win_streak_celebrate: int = 5
    ):
        if paper_db_path is None:
            paper_db_path = Path(__file__).parent / "data" / "paper_trading.db"

        self.db_path = Path(paper_db_path)
        self.drawdown_warning = drawdown_warning
        self.drawdown_critical = drawdown_critical
        self.loss_streak_warning = loss_streak_warning
        self.win_streak_celebrate = win_streak_celebrate

        self.telegram = TelegramNotifier()

        # State tracking (in memory for now)
        self.last_equity = None
        self.last_drawdown = None
        self.last_streak = 0
        self.alerts_sent = set()  # Track sent alerts to avoid duplicates

    def get_portfolio_state(self) -> Optional[Dict]:
        """Get current portfolio state from database."""
        if not self.db_path.exists():
            return None

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT * FROM portfolio_state WHERE id = 1"
                ).fetchone()
                return dict(row) if row else None
        except Exception as e:
            print(f"Error reading portfolio state: {e}")
            return None

    def get_recent_trades(self, limit: int = 10) -> List[Dict]:
        """Get recent closed trades."""
        if not self.db_path.exists():
            return []

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                    ORDER BY exit_time DESC
                    LIMIT ?
                """, (limit,)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_open_positions(self) -> List[Dict]:
        """Get open positions."""
        if not self.db_path.exists():
            return []

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT * FROM positions WHERE status = 'open'"
                ).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def calculate_current_streak(self, trades: List[Dict]) -> int:
        """Calculate current win/loss streak. Positive = wins, negative = losses."""
        if not trades:
            return 0

        streak = 0
        direction = None

        for trade in trades:
            pnl = trade.get('pnl', 0) or 0
            is_win = pnl > 0

            if direction is None:
                direction = is_win
                streak = 1 if is_win else -1
            elif is_win == direction:
                streak = streak + 1 if is_win else streak - 1
            else:
                break

        return streak

    def get_todays_performance(self) -> Dict:
        """Get today's trading performance."""
        if not self.db_path.exists():
            return {'trades': 0, 'pnl': 0, 'wins': 0, 'losses': 0}

        try:
            today = datetime.now().date().isoformat()
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open' AND date(exit_time) = ?
                """, (today,)).fetchall()

                trades = [dict(row) for row in rows]
                wins = [t for t in trades if (t.get('pnl') or 0) > 0]
                losses = [t for t in trades if (t.get('pnl') or 0) <= 0]

                return {
                    'trades': len(trades),
                    'pnl': sum(t.get('pnl', 0) or 0 for t in trades),
                    'wins': len(wins),
                    'losses': len(losses)
                }
        except Exception:
            return {'trades': 0, 'pnl': 0, 'wins': 0, 'losses': 0}

    def get_weekly_performance(self) -> Dict:
        """Get this week's trading performance."""
        if not self.db_path.exists():
            return {'trades': 0, 'pnl': 0, 'wins': 0, 'losses': 0, 'best_day': None, 'worst_day': None}

        try:
            # Get start of week (Monday)
            today = datetime.now().date()
            start_of_week = today - timedelta(days=today.weekday())

            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open' AND date(exit_time) >= ?
                """, (start_of_week.isoformat(),)).fetchall()

                trades = [dict(row) for row in rows]
                wins = [t for t in trades if (t.get('pnl') or 0) > 0]
                losses = [t for t in trades if (t.get('pnl') or 0) <= 0]

                # Group by day
                daily_pnl = {}
                for trade in trades:
                    exit_time = trade.get('exit_time', '')
                    if exit_time:
                        day = exit_time[:10]
                        daily_pnl[day] = daily_pnl.get(day, 0) + (trade.get('pnl') or 0)

                best_day = max(daily_pnl.items(), key=lambda x: x[1]) if daily_pnl else None
                worst_day = min(daily_pnl.items(), key=lambda x: x[1]) if daily_pnl else None

                return {
                    'trades': len(trades),
                    'pnl': sum(t.get('pnl', 0) or 0 for t in trades),
                    'wins': len(wins),
                    'losses': len(losses),
                    'best_day': best_day,
                    'worst_day': worst_day,
                    'trading_days': len(daily_pnl)
                }
        except Exception:
            return {'trades': 0, 'pnl': 0, 'wins': 0, 'losses': 0, 'best_day': None, 'worst_day': None}

    def check_alerts(self) -> List[Alert]:
        """Check all alert conditions and return triggered alerts."""
        alerts = []

        state = self.get_portfolio_state()
        if not state:
            return alerts

        equity = state.get('equity', 0)
        initial = state.get('initial_capital', 10000)
        drawdown = state.get('max_drawdown', 0)
        peak = state.get('peak_equity', initial)

        # Current drawdown from peak
        current_dd = ((peak - equity) / peak * 100) if peak > 0 else 0

        # Alert: Critical drawdown
        if current_dd >= self.drawdown_critical:
            alert_key = f"dd_critical_{int(current_dd)}"
            if alert_key not in self.alerts_sent:
                alerts.append(Alert(
                    level=AlertLevel.CRITICAL,
                    title="CRITICAL DRAWDOWN",
                    message=(
                        f"Portfolio is down {current_dd:.1f}% from peak!\n"
                        f"Current equity: ${equity:,.2f}\n"
                        f"Peak equity: ${peak:,.2f}\n\n"
                        f"Consider stopping trading and reviewing strategy."
                    )
                ))
                self.alerts_sent.add(alert_key)

        # Alert: Warning drawdown
        elif current_dd >= self.drawdown_warning:
            alert_key = f"dd_warning_{int(current_dd)}"
            if alert_key not in self.alerts_sent:
                alerts.append(Alert(
                    level=AlertLevel.WARNING,
                    title="Drawdown Warning",
                    message=(
                        f"Portfolio is down {current_dd:.1f}% from peak.\n"
                        f"Current equity: ${equity:,.2f}\n"
                        f"Peak equity: ${peak:,.2f}\n\n"
                        f"Monitor closely."
                    )
                ))
                self.alerts_sent.add(alert_key)

        # Check streaks
        trades = self.get_recent_trades(10)
        streak = self.calculate_current_streak(trades)

        # Alert: Loss streak
        if streak <= -self.loss_streak_warning:
            alert_key = f"loss_streak_{abs(streak)}"
            if alert_key not in self.alerts_sent:
                alerts.append(Alert(
                    level=AlertLevel.WARNING,
                    title=f"{abs(streak)} Consecutive Losses",
                    message=(
                        f"You've had {abs(streak)} losses in a row.\n\n"
                        f"Consider:\n"
                        f"- Reviewing recent trades\n"
                        f"- Checking market conditions\n"
                        f"- Taking a break"
                    )
                ))
                self.alerts_sent.add(alert_key)

        # Alert: Win streak (celebration)
        if streak >= self.win_streak_celebrate:
            alert_key = f"win_streak_{streak}"
            if alert_key not in self.alerts_sent:
                alerts.append(Alert(
                    level=AlertLevel.CELEBRATION,
                    title=f"{streak} Consecutive Wins!",
                    message=(
                        f"You're on a {streak}-trade winning streak!\n\n"
                        f"Stay disciplined - don't get overconfident."
                    )
                ))
                self.alerts_sent.add(alert_key)

        # Alert: New equity high
        if equity > peak and self.last_equity and equity > self.last_equity:
            pnl_total = equity - initial
            pnl_pct = (pnl_total / initial) * 100

            if pnl_total > 0:
                alert_key = f"new_high_{int(equity)}"
                if alert_key not in self.alerts_sent:
                    alerts.append(Alert(
                        level=AlertLevel.CELEBRATION,
                        title="New Equity High!",
                        message=(
                            f"Portfolio hit a new high: ${equity:,.2f}\n"
                            f"Total P&L: ${pnl_total:+,.2f} ({pnl_pct:+.1f}%)"
                        )
                    ))
                    self.alerts_sent.add(alert_key)

        # Update state
        self.last_equity = equity
        self.last_drawdown = current_dd
        self.last_streak = streak

        return alerts

    def generate_weekly_report(self) -> str:
        """Generate weekly performance report."""
        state = self.get_portfolio_state()
        weekly = self.get_weekly_performance()

        if not state:
            return "No portfolio data available."

        equity = state.get('equity', 0)
        initial = state.get('initial_capital', 10000)
        total_pnl = equity - initial
        total_pnl_pct = (total_pnl / initial) * 100

        win_rate = (weekly['wins'] / weekly['trades'] * 100) if weekly['trades'] > 0 else 0

        report = (
            f"<b>WEEKLY PERFORMANCE REPORT</b>\n"
            f"<i>Week of {(datetime.now() - timedelta(days=datetime.now().weekday())).strftime('%b %d, %Y')}</i>\n\n"
            f"<b>Portfolio Status</b>\n"
            f"Equity: ${equity:,.2f}\n"
            f"Total P&L: ${total_pnl:+,.2f} ({total_pnl_pct:+.1f}%)\n"
            f"Max Drawdown: {state.get('max_drawdown', 0):.1f}%\n\n"
            f"<b>This Week</b>\n"
            f"Trades: {weekly['trades']}\n"
            f"P&L: ${weekly['pnl']:+,.2f}\n"
            f"Win Rate: {win_rate:.1f}%\n"
            f"Wins/Losses: {weekly['wins']}/{weekly['losses']}\n"
        )

        if weekly.get('best_day'):
            report += f"\nBest Day: {weekly['best_day'][0]} (${weekly['best_day'][1]:+,.2f})"
        if weekly.get('worst_day'):
            report += f"\nWorst Day: {weekly['worst_day'][0]} (${weekly['worst_day'][1]:+,.2f})"

        # Trading days
        if weekly.get('trading_days'):
            avg_daily = weekly['pnl'] / weekly['trading_days']
            report += f"\n\nAvg Daily P&L: ${avg_daily:+,.2f}"

        return report

    def run_continuous(self, interval: int = 300):
        """Run continuous monitoring."""
        print("\n" + "=" * 60)
        print("PORTFOLIO ALERT SYSTEM")
        print("=" * 60)
        print(f"Check interval: {interval}s")
        print(f"Drawdown warning: {self.drawdown_warning}%")
        print(f"Drawdown critical: {self.drawdown_critical}%")
        print(f"Telegram: {'Enabled' if self.telegram.enabled else 'Disabled'}")
        print("=" * 60)
        print("\nMonitoring... Press Ctrl+C to stop\n")

        try:
            while True:
                timestamp = datetime.now().strftime("%H:%M:%S")
                alerts = self.check_alerts()

                if alerts:
                    print(f"\n[{timestamp}] {len(alerts)} alert(s) triggered:")
                    for alert in alerts:
                        print(f"  [{alert.level.value}] {alert.title}")
                        self.telegram.send_alert(alert)
                else:
                    # Just show status periodically
                    state = self.get_portfolio_state()
                    if state:
                        equity = state.get('equity', 0)
                        dd = state.get('max_drawdown', 0)
                        print(f"[{timestamp}] Equity: ${equity:,.2f} | Drawdown: {dd:.1f}%")

                time.sleep(interval)

        except KeyboardInterrupt:
            print("\n\nMonitoring stopped.")

    def run_single_check(self):
        """Run a single check and display results."""
        print("\n" + "=" * 60)
        print("PORTFOLIO HEALTH CHECK")
        print("=" * 60)

        state = self.get_portfolio_state()
        if not state:
            print("\nNo portfolio data found.")
            return

        equity = state.get('equity', 0)
        initial = state.get('initial_capital', 10000)
        peak = state.get('peak_equity', initial)
        dd = state.get('max_drawdown', 0)
        current_dd = ((peak - equity) / peak * 100) if peak > 0 else 0

        total_pnl = equity - initial
        total_pnl_pct = (total_pnl / initial) * 100

        print(f"\nEquity:        ${equity:,.2f}")
        print(f"Initial:       ${initial:,.2f}")
        print(f"Total P&L:     ${total_pnl:+,.2f} ({total_pnl_pct:+.1f}%)")
        print(f"Peak:          ${peak:,.2f}")
        print(f"Current DD:    {current_dd:.1f}%")
        print(f"Max DD:        {dd:.1f}%")

        # Streak
        trades = self.get_recent_trades(10)
        streak = self.calculate_current_streak(trades)
        if streak > 0:
            print(f"Current Streak: {streak} wins")
        elif streak < 0:
            print(f"Current Streak: {abs(streak)} losses")
        else:
            print(f"Current Streak: None")

        # Today
        today = self.get_todays_performance()
        if today['trades'] > 0:
            print(f"\nToday:         {today['trades']} trades, ${today['pnl']:+,.2f}")
            print(f"               Wins: {today['wins']} | Losses: {today['losses']}")

        # Alerts
        alerts = self.check_alerts()
        if alerts:
            print(f"\nActive Alerts:")
            for alert in alerts:
                print(f"  [{alert.level.value}] {alert.title}")
        else:
            print(f"\nNo alerts triggered.")

        print("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description='Portfolio monitoring and alert system'
    )
    parser.add_argument('--check', action='store_true',
                        help='Run single health check')
    parser.add_argument('--weekly', action='store_true',
                        help='Send weekly report via Telegram')
    parser.add_argument('--interval', '-i', type=int, default=300,
                        help='Check interval in seconds (default: 300)')
    parser.add_argument('--threshold', '-t', type=float, default=5.0,
                        help='Drawdown warning threshold (default: 5%%)')

    args = parser.parse_args()

    monitor = PortfolioMonitor(
        drawdown_warning=args.threshold,
        drawdown_critical=args.threshold * 2
    )

    if args.check:
        monitor.run_single_check()
    elif args.weekly:
        report = monitor.generate_weekly_report()
        print(report.replace('<b>', '').replace('</b>', '').replace('<i>', '').replace('</i>', ''))
        if monitor.telegram.enabled:
            monitor.telegram.send(report)
            print("\nSent via Telegram.")
    else:
        monitor.run_continuous(interval=args.interval)


if __name__ == '__main__':
    main()
