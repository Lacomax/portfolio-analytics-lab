#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Health Monitor - Detects issues and alerts via Telegram AND Claude Code hooks.
Runs alongside paper_trader.py to catch problems.

Alerts are:
1. Sent to Telegram for immediate mobile notification
2. Written to data/claude_alerts.json for Claude Code hook injection
"""
import os
import sys

# Fix Windows encoding issues BEFORE any other imports
os.environ['PYTHONIOENCODING'] = 'utf-8'
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass  # Ignore if reconfigure fails

import time
import json
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
import requests

from src.paper_trading.portfolio import PaperPortfolio
from telegram_daemon import fetch_live_prices

load_dotenv()

TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

# Alert file for Claude Code hooks
PROJECT_DIR = Path(__file__).parent
ALERT_FILE = PROJECT_DIR / "data" / "claude_alerts.json"

def write_alert_for_claude(message: str, level: str = "WARNING", details: str = None):
    """Write alert to JSON file for Claude Code hook to read."""
    try:
        # Read existing alerts
        alerts = []
        if ALERT_FILE.exists():
            with open(ALERT_FILE) as f:
                alerts = json.load(f)

        # Add new alert
        alert = {
            "level": level,
            "message": message,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "details": details
        }
        alerts.append(alert)

        # Write back (keep max 10 alerts)
        alerts = alerts[-10:]
        ALERT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(ALERT_FILE, 'w') as f:
            json.dump(alerts, f, indent=2)

        print(f"[{datetime.now().strftime('%H:%M:%S')}] Alert written for Claude")
    except Exception as e:
        print(f"Failed to write Claude alert: {e}")


def send_alert(message: str, level: str = "WARNING", details: str = None):
    """Send alert to Telegram AND write for Claude Code hook."""
    emoji = {"WARNING": "⚠️", "ERROR": "🚨", "INFO": "ℹ️", "OK": "✅"}
    msg = f"{emoji.get(level, '❓')} <b>{level}</b>\n\n{message}"

    # 1. Send to Telegram
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        requests.post(url, data={
            'chat_id': TELEGRAM_CHAT_ID,
            'text': msg,
            'parse_mode': 'HTML'
        }, timeout=10)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] ALERT SENT: {level}")
    except Exception as e:
        print(f"Failed to send Telegram alert: {e}")

    # 2. Write for Claude Code hook
    write_alert_for_claude(message, level, details)


def check_health():
    """Run health checks and return issues found."""
    issues = []
    portfolio = PaperPortfolio()
    positions = portfolio.get_open_positions()
    state = portfolio.get_state()

    # 1. Check if positions exist but prices can't be fetched
    if positions:
        symbols = [p.symbol for p in positions]
        prices = fetch_live_prices(symbols)

        for pos in positions:
            if pos.symbol not in prices:
                issues.append(f"Cannot fetch price for {pos.symbol}")

    # 2. Check for stuck positions (no price update in DB for > 1 hour)
    # This would require tracking last_updated in positions

    # 3. Check trailing stop logic
    for pos in positions:
        if pos.symbol in prices if positions else {}:
            current = prices[pos.symbol]

            # For LONG: if highest_price > entry * 1.02 but trailing not active = BUG
            if pos.direction == 'long':
                highest_profit_pct = (pos.highest_price - pos.entry_price) / pos.entry_price
                if highest_profit_pct >= 0.02 and not pos.trailing_active:
                    issues.append(f"{pos.symbol}: Reached +{highest_profit_pct*100:.1f}% but trailing NOT active!")

                # Check if current price is below trailing stop but position still open
                if pos.trailing_active and current < pos.trailing_stop:
                    issues.append(f"{pos.symbol}: Price ${current:.4f} < trailing ${pos.trailing_stop:.4f} but NOT closed!")

    # 4. Check circuit breaker status
    if state['max_drawdown'] >= 15:
        issues.append(f"Circuit breaker should be active (DD: {state['max_drawdown']:.1f}%)")

    # 5. Check for extreme losses
    for pos in positions:
        if pos.symbol in prices if positions else {}:
            current = prices[pos.symbol]
            if pos.direction == 'long':
                loss_pct = (pos.entry_price - current) / pos.entry_price * 100
            else:
                loss_pct = (current - pos.entry_price) / pos.entry_price * 100

            if loss_pct > 5:
                issues.append(f"{pos.symbol}: Large loss -{loss_pct:.1f}% (stop should trigger)")

    return issues


def monitor_loop(interval: int = 300):
    """Main monitoring loop."""
    print(f"Health Monitor started (interval: {interval}s)")
    print("=" * 50)

    last_alert_time = {}  # Prevent spam: track when each issue was last alerted

    while True:
        try:
            now = datetime.now()
            issues = check_health()

            if issues:
                print(f"\n[{now.strftime('%H:%M:%S')}] Found {len(issues)} issues:")
                for issue in issues:
                    print(f"  - {issue}")

                    # Only alert if we haven't alerted about this in last 30 min
                    issue_key = issue[:50]  # Truncate for key
                    last_alert = last_alert_time.get(issue_key)

                    if not last_alert or (now - last_alert) > timedelta(minutes=30):
                        send_alert(issue, "WARNING")
                        last_alert_time[issue_key] = now
            else:
                print(f"[{now.strftime('%H:%M:%S')}] All checks passed [OK]")

            time.sleep(interval)

        except KeyboardInterrupt:
            print("\nMonitor stopped.")
            break
        except Exception as e:
            print(f"[ERROR] {e}")
            send_alert(f"Health monitor error:\n{e}", "ERROR")
            time.sleep(60)  # Wait before retry


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Health Monitor")
    parser.add_argument('--interval', type=int, default=300, help='Check interval in seconds')
    args = parser.parse_args()

    monitor_loop(args.interval)
