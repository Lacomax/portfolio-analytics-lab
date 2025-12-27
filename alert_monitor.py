#!/usr/bin/env python3
"""
Unified Alert Monitor
=====================
Real-time monitoring that sends actionable Telegram alerts.
Run this 24/7 to never miss a trading opportunity.

Monitors:
- Strong signals (score >= threshold)
- Open positions (stop loss, target, breakeven)
- Market conditions (VIX spikes, broad market moves)
- Gaps at market open
- Volume surges

Usage:
    python alert_monitor.py                    # Start monitoring
    python alert_monitor.py --threshold 50     # Only alert on score >= 50
    python alert_monitor.py --check            # Single check, no loop
    python alert_monitor.py --test-telegram    # Test Telegram connection
"""

import argparse
import os
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from enum import Enum
import json
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(message)s')
logger = logging.getLogger(__name__)

# Check dependencies
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


class AlertType(Enum):
    SIGNAL = "signal"
    POSITION_STOP = "position_stop"
    POSITION_TARGET = "position_target"
    POSITION_BREAKEVEN = "position_breakeven"
    MARKET_CONDITION = "market_condition"
    GAP = "gap"
    VOLUME_SURGE = "volume_surge"
    SYSTEM = "system"


@dataclass
class Alert:
    """An alert to be sent."""
    type: AlertType
    symbol: str
    message: str
    priority: int  # 1=low, 2=medium, 3=high, 4=critical
    data: Dict = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_telegram(self) -> str:
        """Format for Telegram."""
        priority_emoji = {
            1: "",
            2: "",
            3: "!",
            4: "!!!"
        }
        type_emoji = {
            AlertType.SIGNAL: "SIGNAL",
            AlertType.POSITION_STOP: "STOP HIT",
            AlertType.POSITION_TARGET: "TARGET HIT",
            AlertType.POSITION_BREAKEVEN: "BREAKEVEN",
            AlertType.MARKET_CONDITION: "MARKET",
            AlertType.GAP: "GAP",
            AlertType.VOLUME_SURGE: "VOLUME",
            AlertType.SYSTEM: "SYSTEM"
        }

        prefix = priority_emoji.get(self.priority, "")
        type_str = type_emoji.get(self.type, "ALERT")

        return f"{prefix}[{type_str}] {self.symbol}\n{self.message}"


class TelegramNotifier:
    """Sends alerts to Telegram."""

    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        self.enabled = bool(self.token and self.chat_id)

        if not self.enabled:
            logger.warning("Telegram not configured. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")

    def send(self, message: str) -> bool:
        """Send a message to Telegram."""
        if not self.enabled or not REQUESTS_AVAILABLE:
            print(f"[ALERT] {message}")
            return False

        try:
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            response = requests.post(url, json={
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML'
            }, timeout=10)
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Telegram error: {e}")
            return False

    def test(self) -> bool:
        """Test Telegram connection."""
        return self.send("Alert Monitor: Connection test successful!")


class AlertMonitor:
    """Unified monitoring system."""

    def __init__(
        self,
        signal_threshold: float = 40,
        check_interval: int = 60,
        watchlist: Optional[List[str]] = None
    ):
        self.signal_threshold = signal_threshold
        self.check_interval = check_interval
        self.watchlist = watchlist or [
            'SPY', 'QQQ', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA', 'NVDA',
            'META', 'AMD', 'BTC-USD', 'ETH-USD'
        ]

        self.project_dir = Path(__file__).parent
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.signals_db = self.project_dir / "data" / "signals.db"
        self.alert_db = self.project_dir / "data" / "alerts.db"

        self.telegram = TelegramNotifier()
        self.sent_alerts: Set[str] = set()  # Prevent duplicate alerts

        self._init_alert_db()

    def _init_alert_db(self):
        """Initialize alert tracking database."""
        self.alert_db.parent.mkdir(parents=True, exist_ok=True)

        with sqlite3.connect(self.alert_db) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sent_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alert_key TEXT UNIQUE,
                    alert_type TEXT,
                    symbol TEXT,
                    message TEXT,
                    sent_at TEXT
                )
            """)
            conn.commit()

            # Load recent alerts to prevent duplicates
            rows = conn.execute("""
                SELECT alert_key FROM sent_alerts
                WHERE sent_at > datetime('now', '-1 hour')
            """).fetchall()
            self.sent_alerts = {row[0] for row in rows}

    def _record_alert(self, alert: Alert, key: str):
        """Record that an alert was sent."""
        try:
            with sqlite3.connect(self.alert_db) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO sent_alerts
                    (alert_key, alert_type, symbol, message, sent_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (key, alert.type.value, alert.symbol, alert.message,
                      datetime.now().isoformat()))
                conn.commit()
            self.sent_alerts.add(key)
        except Exception:
            pass

    def send_alert(self, alert: Alert) -> bool:
        """Send an alert if not already sent."""
        # Create unique key for this alert
        key = f"{alert.type.value}:{alert.symbol}:{alert.message[:50]}"

        if key in self.sent_alerts:
            return False

        # Send via Telegram
        success = self.telegram.send(alert.to_telegram())

        if success:
            self._record_alert(alert, key)
            logger.info(f"Sent: {alert.symbol} - {alert.type.value}")

        return success

    def check_signals(self) -> List[Alert]:
        """Check for strong trading signals."""
        alerts = []

        if not self.signals_db.exists():
            return alerts

        try:
            # Check for recent strong signals
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM signals
                    WHERE timestamp > datetime('now', '-5 minutes')
                      AND abs(score) >= ?
                    ORDER BY abs(score) DESC
                    LIMIT 10
                """, (self.signal_threshold,)).fetchall()

                for row in rows:
                    signal = dict(row)
                    score = signal.get('score', 0)
                    symbol = signal.get('symbol', 'UNK')
                    direction = "LONG" if score > 0 else "SHORT"

                    # Determine priority based on score
                    if abs(score) >= 70:
                        priority = 4
                    elif abs(score) >= 50:
                        priority = 3
                    else:
                        priority = 2

                    message = (
                        f"Score: {score:+.0f}\n"
                        f"Direction: {direction}\n"
                        f"Quality: {signal.get('entry_quality', 'N/A')}"
                    )

                    alerts.append(Alert(
                        type=AlertType.SIGNAL,
                        symbol=symbol,
                        message=message,
                        priority=priority,
                        data=signal
                    ))

        except Exception as e:
            logger.error(f"Signal check error: {e}")

        return alerts

    def check_positions(self) -> List[Alert]:
        """Check open positions for stop/target hits."""
        alerts = []

        if not self.paper_db.exists() or not YFINANCE_AVAILABLE:
            return alerts

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                positions = conn.execute("""
                    SELECT * FROM positions WHERE status = 'open'
                """).fetchall()

                for pos in positions:
                    position = dict(pos)
                    symbol = position.get('symbol', '')
                    direction = position.get('direction', 'long')
                    entry = position.get('entry_price', 0)
                    stop = position.get('stop_loss', 0)
                    target = position.get('target', 0)

                    # Get current price
                    try:
                        ticker = yf.Ticker(symbol)
                        data = ticker.history(period='1d')
                        if data.empty:
                            continue
                        current = data['Close'].iloc[-1]
                    except Exception:
                        continue

                    # Check stop loss
                    if direction == 'long':
                        if stop > 0 and current <= stop:
                            pnl = (current - entry) * position.get('shares', 0)
                            alerts.append(Alert(
                                type=AlertType.POSITION_STOP,
                                symbol=symbol,
                                message=f"STOP LOSS triggered!\nEntry: ${entry:.2f}\nCurrent: ${current:.2f}\nP&L: ${pnl:.2f}",
                                priority=4,
                                data={'pnl': pnl, 'current': current}
                            ))
                        elif target > 0 and current >= target:
                            pnl = (current - entry) * position.get('shares', 0)
                            alerts.append(Alert(
                                type=AlertType.POSITION_TARGET,
                                symbol=symbol,
                                message=f"TARGET reached!\nEntry: ${entry:.2f}\nCurrent: ${current:.2f}\nP&L: ${pnl:.2f}",
                                priority=3,
                                data={'pnl': pnl, 'current': current}
                            ))
                        # Check breakeven zone
                        elif entry > 0:
                            gain_pct = ((current - entry) / entry) * 100
                            if 1.4 <= gain_pct <= 1.6:  # Near 1.5% breakeven point
                                alerts.append(Alert(
                                    type=AlertType.POSITION_BREAKEVEN,
                                    symbol=symbol,
                                    message=f"Approaching breakeven level\nGain: {gain_pct:.1f}%\nConsider moving stop to entry",
                                    priority=2
                                ))
                    else:  # short
                        if stop > 0 and current >= stop:
                            pnl = (entry - current) * position.get('shares', 0)
                            alerts.append(Alert(
                                type=AlertType.POSITION_STOP,
                                symbol=symbol,
                                message=f"STOP LOSS triggered!\nEntry: ${entry:.2f}\nCurrent: ${current:.2f}\nP&L: ${pnl:.2f}",
                                priority=4,
                                data={'pnl': pnl, 'current': current}
                            ))
                        elif target > 0 and current <= target:
                            pnl = (entry - current) * position.get('shares', 0)
                            alerts.append(Alert(
                                type=AlertType.POSITION_TARGET,
                                symbol=symbol,
                                message=f"TARGET reached!\nEntry: ${entry:.2f}\nCurrent: ${current:.2f}\nP&L: ${pnl:.2f}",
                                priority=3,
                                data={'pnl': pnl, 'current': current}
                            ))

        except Exception as e:
            logger.error(f"Position check error: {e}")

        return alerts

    def check_market_conditions(self) -> List[Alert]:
        """Check overall market conditions."""
        alerts = []

        if not YFINANCE_AVAILABLE:
            return alerts

        try:
            # Check VIX
            vix = yf.Ticker('^VIX')
            vix_data = vix.history(period='5d')

            if not vix_data.empty:
                current_vix = vix_data['Close'].iloc[-1]
                prev_vix = vix_data['Close'].iloc[-2] if len(vix_data) > 1 else current_vix
                vix_change = ((current_vix - prev_vix) / prev_vix) * 100

                if current_vix > 30:
                    alerts.append(Alert(
                        type=AlertType.MARKET_CONDITION,
                        symbol="VIX",
                        message=f"VIX at {current_vix:.1f} (HIGH FEAR)\nConsider reducing position sizes",
                        priority=3
                    ))
                elif vix_change > 20:
                    alerts.append(Alert(
                        type=AlertType.MARKET_CONDITION,
                        symbol="VIX",
                        message=f"VIX spiked {vix_change:.1f}%\nNow at {current_vix:.1f}",
                        priority=3
                    ))

            # Check SPY movement
            spy = yf.Ticker('SPY')
            spy_data = spy.history(period='2d')

            if len(spy_data) >= 2:
                current = spy_data['Close'].iloc[-1]
                prev = spy_data['Close'].iloc[-2]
                change = ((current - prev) / prev) * 100

                if abs(change) > 2:
                    direction = "UP" if change > 0 else "DOWN"
                    alerts.append(Alert(
                        type=AlertType.MARKET_CONDITION,
                        symbol="SPY",
                        message=f"Major market move: {change:+.2f}%\nSPY {direction} to ${current:.2f}",
                        priority=3 if abs(change) > 3 else 2
                    ))

        except Exception as e:
            logger.error(f"Market condition check error: {e}")

        return alerts

    def check_volume_surges(self) -> List[Alert]:
        """Check for unusual volume in watchlist."""
        alerts = []

        if not YFINANCE_AVAILABLE:
            return alerts

        for symbol in self.watchlist[:10]:  # Limit to avoid rate limits
            try:
                ticker = yf.Ticker(symbol)
                data = ticker.history(period='5d')

                if data.empty or len(data) < 2:
                    continue

                avg_volume = data['Volume'].iloc[:-1].mean()
                current_volume = data['Volume'].iloc[-1]

                if avg_volume > 0:
                    ratio = current_volume / avg_volume

                    if ratio > 3:  # 3x normal volume
                        price_change = ((data['Close'].iloc[-1] - data['Close'].iloc[-2]) /
                                       data['Close'].iloc[-2]) * 100

                        alerts.append(Alert(
                            type=AlertType.VOLUME_SURGE,
                            symbol=symbol,
                            message=f"Volume surge: {ratio:.1f}x normal\nPrice change: {price_change:+.2f}%",
                            priority=2
                        ))

            except Exception:
                continue

        return alerts

    def run_checks(self) -> List[Alert]:
        """Run all monitoring checks."""
        all_alerts = []

        # Check signals
        all_alerts.extend(self.check_signals())

        # Check positions
        all_alerts.extend(self.check_positions())

        # Check market conditions (less frequently)
        all_alerts.extend(self.check_market_conditions())

        # Check volume surges
        all_alerts.extend(self.check_volume_surges())

        return all_alerts

    def monitor_loop(self):
        """Main monitoring loop."""
        logger.info(f"Starting alert monitor (threshold={self.signal_threshold}, interval={self.check_interval}s)")
        logger.info(f"Watching {len(self.watchlist)} symbols")
        logger.info(f"Telegram: {'enabled' if self.telegram.enabled else 'disabled'}")

        # Send startup notification
        self.telegram.send(
            f"Alert Monitor started\n"
            f"Threshold: {self.signal_threshold}\n"
            f"Interval: {self.check_interval}s\n"
            f"Watching: {len(self.watchlist)} symbols"
        )

        try:
            while True:
                try:
                    alerts = self.run_checks()

                    for alert in alerts:
                        self.send_alert(alert)

                    if alerts:
                        logger.info(f"Processed {len(alerts)} alerts")

                except Exception as e:
                    logger.error(f"Check error: {e}")

                time.sleep(self.check_interval)

        except KeyboardInterrupt:
            logger.info("Stopped by user")
            self.telegram.send("Alert Monitor stopped")


def main():
    parser = argparse.ArgumentParser(description='Unified alert monitor')
    parser.add_argument('--threshold', '-t', type=float, default=40,
                        help='Minimum signal score for alerts (default: 40)')
    parser.add_argument('--interval', '-i', type=int, default=60,
                        help='Check interval in seconds (default: 60)')
    parser.add_argument('--check', '-c', action='store_true',
                        help='Run single check, no loop')
    parser.add_argument('--test-telegram', action='store_true',
                        help='Test Telegram connection')
    parser.add_argument('--watchlist', '-w', nargs='*',
                        help='Custom watchlist')

    args = parser.parse_args()

    if args.test_telegram:
        notifier = TelegramNotifier()
        if notifier.test():
            print("Telegram test successful!")
        else:
            print("Telegram test failed. Check your tokens.")
        return

    monitor = AlertMonitor(
        signal_threshold=args.threshold,
        check_interval=args.interval,
        watchlist=args.watchlist
    )

    if args.check:
        alerts = monitor.run_checks()
        print(f"\nFound {len(alerts)} alerts:\n")
        for alert in alerts:
            print(f"  [{alert.type.value}] {alert.symbol}")
            print(f"  {alert.message}")
            print()
    else:
        monitor.monitor_loop()


if __name__ == '__main__':
    main()
