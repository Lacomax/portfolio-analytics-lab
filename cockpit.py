#!/usr/bin/env python3
"""
Trading Cockpit
===============
Unified command center for all trading operations.
Shows everything you need at a glance, like a pilot's cockpit.

Sections:
- System Status (health check)
- Market Conditions (VIX, trends)
- Open Positions (P&L, stops, targets)
- Active Signals (opportunities)
- Today's Performance (trades, P&L)
- Adaptive Filter Status (learned parameters)

Usage:
    python cockpit.py                     # Full cockpit view
    python cockpit.py --compact           # Compact one-screen view
    python cockpit.py --refresh 30        # Auto-refresh every 30s
    python cockpit.py --section positions # Show specific section
    python cockpit.py --export            # Export to JSON
"""

import argparse
import json
import os
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


class TradingCockpit:
    """Unified trading command center."""

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.data_dir = self.project_dir / "data"
        self.signals_db = self.data_dir / "signals.db"
        self.paper_db = self.data_dir / "paper_trading.db"
        self.adaptive_file = self.data_dir / "adaptive_filter.json"

    def get_system_status(self) -> Dict:
        """Quick system health check."""
        status = {
            'databases': 'OK',
            'data_feed': 'UNKNOWN',
            'daemon': 'UNKNOWN',
            'telegram': 'UNKNOWN',
            'overall': 'OK'
        }

        # Check databases
        if not self.signals_db.exists():
            status['databases'] = 'MISSING'
            status['overall'] = 'WARNING'
        if not self.paper_db.exists():
            status['databases'] = 'MISSING'
            status['overall'] = 'WARNING'

        # Check data feed
        if YFINANCE_AVAILABLE:
            try:
                ticker = yf.Ticker("SPY")
                data = ticker.history(period='1d')
                status['data_feed'] = 'OK' if not data.empty else 'NO_DATA'
            except Exception:
                status['data_feed'] = 'ERROR'
                status['overall'] = 'WARNING'
        else:
            status['data_feed'] = 'NOT_INSTALLED'
            status['overall'] = 'WARNING'

        # Check daemon
        if self.signals_db.exists():
            try:
                with sqlite3.connect(self.signals_db) as conn:
                    cursor = conn.execute("""
                        SELECT last_check FROM daemon_status
                        ORDER BY last_check DESC LIMIT 1
                    """)
                    row = cursor.fetchone()
                    if row:
                        last_check = datetime.fromisoformat(row[0])
                        age = (datetime.now() - last_check).total_seconds() / 60
                        if age < 10:
                            status['daemon'] = 'ACTIVE'
                        elif age < 30:
                            status['daemon'] = 'IDLE'
                        else:
                            status['daemon'] = 'STOPPED'
                            status['overall'] = 'WARNING'
                    else:
                        status['daemon'] = 'NEVER_RUN'
            except Exception:
                status['daemon'] = 'ERROR'

        # Check Telegram
        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        status['telegram'] = 'CONFIGURED' if token and chat_id else 'NOT_SET'

        return status

    def get_market_conditions(self) -> Dict:
        """Get current market conditions."""
        conditions = {
            'vix': None,
            'vix_level': 'UNKNOWN',
            'spy_trend': 'UNKNOWN',
            'qqq_trend': 'UNKNOWN',
            'market_status': 'UNKNOWN',
            'trading_recommendation': 'CHECK'
        }

        if not YFINANCE_AVAILABLE:
            return conditions

        try:
            # VIX
            vix = yf.Ticker("^VIX")
            vix_data = vix.history(period='1d')
            if not vix_data.empty:
                vix_value = vix_data['Close'].iloc[-1]
                conditions['vix'] = round(vix_value, 2)

                if vix_value > 35:
                    conditions['vix_level'] = 'PANIC'
                elif vix_value > 25:
                    conditions['vix_level'] = 'ELEVATED'
                elif vix_value > 15:
                    conditions['vix_level'] = 'NORMAL'
                elif vix_value > 12:
                    conditions['vix_level'] = 'LOW'
                else:
                    conditions['vix_level'] = 'COMPLACENT'

            # SPY trend
            spy = yf.Ticker("SPY")
            spy_data = spy.history(period='5d')
            if len(spy_data) >= 2:
                change = (spy_data['Close'].iloc[-1] - spy_data['Close'].iloc[0]) / spy_data['Close'].iloc[0] * 100
                if change > 2:
                    conditions['spy_trend'] = 'BULLISH'
                elif change < -2:
                    conditions['spy_trend'] = 'BEARISH'
                else:
                    conditions['spy_trend'] = 'NEUTRAL'

            # QQQ trend
            qqq = yf.Ticker("QQQ")
            qqq_data = qqq.history(period='5d')
            if len(qqq_data) >= 2:
                change = (qqq_data['Close'].iloc[-1] - qqq_data['Close'].iloc[0]) / qqq_data['Close'].iloc[0] * 100
                if change > 2:
                    conditions['qqq_trend'] = 'BULLISH'
                elif change < -2:
                    conditions['qqq_trend'] = 'BEARISH'
                else:
                    conditions['qqq_trend'] = 'NEUTRAL'

            # Market status (simplified)
            now = datetime.now()
            hour = now.hour
            minute = now.minute
            weekday = now.weekday()

            if weekday >= 5:
                conditions['market_status'] = 'WEEKEND'
            elif 9 <= hour < 16 or (hour == 9 and minute >= 30):
                if hour == 9 and minute < 45:
                    conditions['market_status'] = 'OPEN_VOLATILE'
                elif hour >= 15 and minute >= 45:
                    conditions['market_status'] = 'CLOSING'
                else:
                    conditions['market_status'] = 'OPEN'
            else:
                conditions['market_status'] = 'CLOSED'

            # Trading recommendation
            vix_level = conditions['vix_level']
            if vix_level in ['PANIC', 'ELEVATED']:
                conditions['trading_recommendation'] = 'REDUCED_SIZE'
            elif vix_level == 'COMPLACENT':
                conditions['trading_recommendation'] = 'CAUTIOUS'
            elif conditions['market_status'] in ['OPEN_VOLATILE', 'CLOSING']:
                conditions['trading_recommendation'] = 'CAUTIOUS'
            elif conditions['market_status'] == 'OPEN':
                conditions['trading_recommendation'] = 'NORMAL'
            else:
                conditions['trading_recommendation'] = 'WAIT'

        except Exception as e:
            conditions['error'] = str(e)

        return conditions

    def get_open_positions(self) -> List[Dict]:
        """Get open positions with current P&L."""
        positions = []

        if not self.paper_db.exists():
            return positions

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions WHERE status = 'open'
                """).fetchall()

                for row in rows:
                    pos = dict(row)

                    # Get current price
                    if YFINANCE_AVAILABLE:
                        try:
                            ticker = yf.Ticker(pos['symbol'])
                            data = ticker.history(period='1d')
                            if not data.empty:
                                current = data['Close'].iloc[-1]
                                entry = pos.get('entry_price', 0) or 0
                                shares = pos.get('shares', 0) or 0
                                direction = pos.get('direction', 'long')

                                if direction == 'long':
                                    pnl = (current - entry) * shares
                                    pnl_pct = ((current - entry) / entry * 100) if entry > 0 else 0
                                else:
                                    pnl = (entry - current) * shares
                                    pnl_pct = ((entry - current) / entry * 100) if entry > 0 else 0

                                pos['current_price'] = round(current, 2)
                                pos['unrealized_pnl'] = round(pnl, 2)
                                pos['pnl_pct'] = round(pnl_pct, 2)

                                # Distance to stop/target
                                stop = pos.get('stop_loss', 0) or 0
                                target = pos.get('target', 0) or 0

                                if direction == 'long' and stop > 0:
                                    pos['distance_to_stop'] = round((current - stop) / current * 100, 2)
                                elif direction == 'short' and stop > 0:
                                    pos['distance_to_stop'] = round((stop - current) / current * 100, 2)

                                if direction == 'long' and target > 0:
                                    pos['distance_to_target'] = round((target - current) / current * 100, 2)
                                elif direction == 'short' and target > 0:
                                    pos['distance_to_target'] = round((current - target) / current * 100, 2)

                        except Exception:
                            pass

                    positions.append(pos)

        except Exception:
            pass

        return positions

    def get_active_signals(self, limit: int = 5) -> List[Dict]:
        """Get recent actionable signals."""
        signals = []

        if not self.signals_db.exists():
            return signals

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM signals
                    WHERE status = 'new'
                      AND ABS(score) >= 25
                    ORDER BY ABS(score) DESC
                    LIMIT ?
                """, (limit,)).fetchall()

                signals = [dict(row) for row in rows]

        except Exception:
            pass

        return signals

    def get_todays_performance(self) -> Dict:
        """Get today's trading performance."""
        perf = {
            'trades': 0,
            'wins': 0,
            'losses': 0,
            'realized_pnl': 0.0,
            'unrealized_pnl': 0.0,
            'total_pnl': 0.0,
            'win_rate': 0.0,
            'best_trade': 0.0,
            'worst_trade': 0.0
        }

        if not self.paper_db.exists():
            return perf

        try:
            today = datetime.now().date().isoformat()

            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row

                # Closed trades today
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                      AND DATE(exit_time) = ?
                """, (today,)).fetchall()

                if rows:
                    trades = [dict(row) for row in rows]
                    perf['trades'] = len(trades)

                    pnls = [t.get('pnl', 0) or 0 for t in trades]
                    perf['wins'] = sum(1 for p in pnls if p > 0)
                    perf['losses'] = sum(1 for p in pnls if p <= 0)
                    perf['realized_pnl'] = round(sum(pnls), 2)
                    perf['win_rate'] = round(perf['wins'] / perf['trades'] * 100, 1) if perf['trades'] > 0 else 0
                    perf['best_trade'] = round(max(pnls), 2) if pnls else 0
                    perf['worst_trade'] = round(min(pnls), 2) if pnls else 0

                # Unrealized P&L from open positions
                positions = self.get_open_positions()
                perf['unrealized_pnl'] = round(sum(p.get('unrealized_pnl', 0) or 0 for p in positions), 2)
                perf['total_pnl'] = round(perf['realized_pnl'] + perf['unrealized_pnl'], 2)

        except Exception:
            pass

        return perf

    def get_portfolio_status(self) -> Dict:
        """Get portfolio status."""
        status = {
            'equity': 10000.0,
            'cash': 10000.0,
            'positions': 0,
            'exposure': 0.0,
            'total_pnl': 0.0,
            'return_pct': 0.0
        }

        if not self.paper_db.exists():
            return status

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute("""
                    SELECT * FROM portfolio_state WHERE id = 1
                """).fetchone()

                if row:
                    data = dict(row)
                    status['equity'] = data.get('equity', 10000)
                    status['cash'] = data.get('cash', 10000)
                    status['positions'] = data.get('positions', 0)
                    initial = data.get('initial_capital', 10000)
                    status['total_pnl'] = round(status['equity'] - initial, 2)
                    status['return_pct'] = round((status['equity'] - initial) / initial * 100, 2) if initial > 0 else 0
                    status['exposure'] = round((status['equity'] - status['cash']) / status['equity'] * 100, 1) if status['equity'] > 0 else 0

        except Exception:
            pass

        return status

    def get_adaptive_filter_status(self) -> Dict:
        """Get adaptive filter learned parameters."""
        status = {
            'trained': False,
            'min_score': 40.0,
            'best_symbols': [],
            'avoid_symbols': [],
            'best_hours': [],
            'avoid_hours': []
        }

        if self.adaptive_file.exists():
            try:
                with open(self.adaptive_file) as f:
                    data = json.load(f)
                    status['trained'] = True
                    status.update(data)
            except Exception:
                pass

        return status

    def print_cockpit(self, compact: bool = False):
        """Print the full cockpit view."""
        # Clear screen
        print("\033[2J\033[H", end="")

        print("=" * 80)
        print("  TRADING COCKPIT")
        print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 80)

        # System Status
        sys_status = self.get_system_status()
        overall = sys_status['overall']
        overall_icon = "[OK]" if overall == 'OK' else "[!!]"

        print(f"\n  SYSTEM: {overall_icon} {overall}")
        if not compact:
            print(f"    Data: {sys_status['data_feed']:<12} Daemon: {sys_status['daemon']:<10} "
                  f"Telegram: {sys_status['telegram']}")

        # Market Conditions
        market = self.get_market_conditions()
        vix_str = f"{market['vix']}" if market['vix'] else "N/A"

        print(f"\n  MARKET: VIX {vix_str} ({market['vix_level']}) | "
              f"SPY: {market['spy_trend']} | QQQ: {market['qqq_trend']} | "
              f"{market['market_status']}")
        print(f"    Recommendation: {market['trading_recommendation']}")

        # Portfolio
        portfolio = self.get_portfolio_status()
        pnl_sign = "+" if portfolio['total_pnl'] >= 0 else ""

        print(f"\n  PORTFOLIO: ${portfolio['equity']:,.2f} ({pnl_sign}{portfolio['return_pct']}%)")
        if not compact:
            print(f"    Cash: ${portfolio['cash']:,.2f} | Positions: {portfolio['positions']} | "
                  f"Exposure: {portfolio['exposure']}%")

        # Today's Performance
        today = self.get_todays_performance()
        if today['trades'] > 0:
            today_sign = "+" if today['total_pnl'] >= 0 else ""
            print(f"\n  TODAY: {today['trades']} trades ({today['wins']}W/{today['losses']}L) | "
                  f"P&L: {today_sign}${today['total_pnl']:.2f}")
            if not compact:
                print(f"    Win Rate: {today['win_rate']}% | Best: ${today['best_trade']:.2f} | "
                      f"Worst: ${today['worst_trade']:.2f}")
        else:
            print(f"\n  TODAY: No trades yet")

        # Open Positions
        positions = self.get_open_positions()
        if positions:
            print(f"\n  OPEN POSITIONS ({len(positions)}):")
            print("-" * 80)
            if compact:
                for pos in positions[:3]:  # Show max 3 in compact mode
                    pnl = pos.get('unrealized_pnl', 0)
                    pnl_sign = "+" if pnl >= 0 else ""
                    print(f"    {pos['symbol']:<6} {pos.get('direction', 'long'):>5} | "
                          f"P&L: {pnl_sign}${pnl:.2f} ({pos.get('pnl_pct', 0):+.1f}%)")
            else:
                print(f"    {'Symbol':<8} {'Dir':>5} {'Entry':>10} {'Current':>10} "
                      f"{'P&L':>12} {'Stop':>8} {'Target':>8}")
                print("-" * 80)
                for pos in positions:
                    print(f"    {pos['symbol']:<8} {pos.get('direction', 'long'):>5} "
                          f"${pos.get('entry_price', 0):>9.2f} ${pos.get('current_price', 0):>9.2f} "
                          f"${pos.get('unrealized_pnl', 0):>+11.2f} "
                          f"{pos.get('distance_to_stop', 0):>7.1f}% "
                          f"{pos.get('distance_to_target', 0):>7.1f}%")
        else:
            print(f"\n  OPEN POSITIONS: None")

        # Active Signals
        signals = self.get_active_signals(3 if compact else 5)
        if signals:
            print(f"\n  ACTIVE SIGNALS ({len(signals)}):")
            print("-" * 80)
            for sig in signals:
                direction = "LONG" if sig.get('score', 0) > 0 else "SHORT"
                print(f"    {sig.get('symbol', 'N/A'):<8} {direction:>5} | "
                      f"Score: {sig.get('score', 0):>+4} | "
                      f"Entry: ${sig.get('entry_price', 0):>.2f}")
        else:
            print(f"\n  ACTIVE SIGNALS: None with score >= 25")

        # Adaptive Filter Status
        if not compact:
            adaptive = self.get_adaptive_filter_status()
            if adaptive['trained']:
                best = ", ".join(adaptive.get('best_symbols', [])[:3]) or "None"
                avoid = ", ".join(adaptive.get('avoid_symbols', [])[:3]) or "None"
                print(f"\n  ADAPTIVE FILTER: Trained | Min Score: {adaptive.get('min_score', 40)}")
                print(f"    Best: {best} | Avoid: {avoid}")
            else:
                print(f"\n  ADAPTIVE FILTER: Not trained (run: python adaptive_filter.py)")

        print("\n" + "=" * 80)
        print("  Commands: python cockpit.py | --compact | --refresh 30")
        print("=" * 80)

    def to_json(self) -> str:
        """Export cockpit data to JSON."""
        return json.dumps({
            'timestamp': datetime.now().isoformat(),
            'system': self.get_system_status(),
            'market': self.get_market_conditions(),
            'portfolio': self.get_portfolio_status(),
            'today': self.get_todays_performance(),
            'positions': self.get_open_positions(),
            'signals': self.get_active_signals(10),
            'adaptive_filter': self.get_adaptive_filter_status()
        }, indent=2, default=str)

    def watch(self, refresh_interval: int = 30, compact: bool = False):
        """Continuous monitoring mode."""
        print(f"\nCockpit watch mode (refresh every {refresh_interval}s)")
        print("Press Ctrl+C to stop\n")

        try:
            while True:
                self.print_cockpit(compact=compact)
                print(f"\n  Next refresh in {refresh_interval}s...")
                time.sleep(refresh_interval)
        except KeyboardInterrupt:
            print("\n\nStopped")


def main():
    parser = argparse.ArgumentParser(description='Trading cockpit')
    parser.add_argument('--compact', '-c', action='store_true',
                        help='Compact one-screen view')
    parser.add_argument('--refresh', '-r', type=int, default=0,
                        help='Auto-refresh interval in seconds')
    parser.add_argument('--section', '-s', choices=['system', 'market', 'positions', 'signals', 'today'],
                        help='Show specific section only')
    parser.add_argument('--export', '-e', action='store_true',
                        help='Export to JSON')

    args = parser.parse_args()

    cockpit = TradingCockpit()

    if args.export:
        print(cockpit.to_json())
        return

    if args.section:
        if args.section == 'system':
            print(json.dumps(cockpit.get_system_status(), indent=2))
        elif args.section == 'market':
            print(json.dumps(cockpit.get_market_conditions(), indent=2))
        elif args.section == 'positions':
            print(json.dumps(cockpit.get_open_positions(), indent=2, default=str))
        elif args.section == 'signals':
            print(json.dumps(cockpit.get_active_signals(10), indent=2, default=str))
        elif args.section == 'today':
            print(json.dumps(cockpit.get_todays_performance(), indent=2))
        return

    if args.refresh > 0:
        cockpit.watch(refresh_interval=args.refresh, compact=args.compact)
    else:
        cockpit.print_cockpit(compact=args.compact)


if __name__ == '__main__':
    main()
