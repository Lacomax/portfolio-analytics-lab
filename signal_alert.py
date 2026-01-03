#!/usr/bin/env python3
"""
Signal Alert
============
Get notified when strong signals appear.

Usage:
    python signal_alert.py                      # Check once
    python signal_alert.py --watch              # Continuous monitoring
    python signal_alert.py --threshold 40      # Custom score threshold
    python signal_alert.py --telegram           # Send to Telegram
"""

import argparse
import sys
import time
import os
from datetime import datetime
from typing import Dict, Any, List, Optional

sys.path.insert(0, '.')


def send_telegram(message: str) -> bool:
    """Send message to Telegram."""
    try:
        import requests

        bot_token = os.environ.get('TELEGRAM_BOT_TOKEN')
        chat_id = os.environ.get('TELEGRAM_CHAT_ID')

        if not bot_token or not chat_id:
            return False

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        data = {
            'chat_id': chat_id,
            'text': message,
            'parse_mode': 'HTML'
        }

        response = requests.post(url, data=data, timeout=10)
        return response.status_code == 200
    except (requests.RequestException, OSError):
        return False


def check_signals(threshold: int = 30) -> List[Dict[str, Any]]:
    """Check for strong signals."""
    try:
        from src.persistence.signal_store import SignalStore
        store = SignalStore()

        signals = store.get_signals(limit=20)

        strong_signals = [
            s for s in signals
            if abs(s.get('score', 0)) >= threshold
            and s.get('status', '') == 'new'
        ]

        return sorted(strong_signals, key=lambda x: abs(x.get('score', 0)), reverse=True)
    except Exception as e:
        print(f"Error getting signals: {e}")
        return []


def format_signal_message(signal: Dict[str, Any]) -> str:
    """Format signal for display/notification."""
    symbol = signal.get('symbol', 'Unknown')
    score = signal.get('score', 0)
    direction = "LONG" if score > 0 else "SHORT"
    quality = signal.get('quality', 'Unknown')

    entry = signal.get('entry_price', 0)
    stop = signal.get('stop_loss', 0)
    target = signal.get('target', 0)

    return (
        f"SIGNAL: {symbol} {direction}\n"
        f"Score: {score:+d}\n"
        f"Quality: {quality}\n"
        f"Entry: ${entry:.2f}\n"
        f"Stop: ${stop:.2f}\n"
        f"Target: ${target:.2f}"
    )


def format_telegram_message(signals: List[Dict[str, Any]]) -> str:
    """Format signals for Telegram."""
    if not signals:
        return "No strong signals found."

    lines = [f"<b>SIGNAL ALERT - {datetime.now().strftime('%H:%M')}</b>\n"]

    for s in signals[:5]:
        symbol = s.get('symbol', 'Unknown')
        score = s.get('score', 0)
        direction = "LONG" if score > 0 else "SHORT"
        quality = s.get('quality', '')

        lines.append(f"<b>{symbol}</b> {direction} ({score:+d}) - {quality}")

    return "\n".join(lines)


def print_signals(signals: List[Dict[str, Any]]) -> None:
    """Print signals to console."""
    if not signals:
        print("\nNo strong signals found.")
        return

    print("\n" + "=" * 50)
    print(f"STRONG SIGNALS - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 50)

    for s in signals:
        symbol = s.get('symbol', 'Unknown')
        score = s.get('score', 0)
        direction = "LONG" if score > 0 else "SHORT"
        quality = s.get('quality', '')

        print(f"\n{symbol} - {direction} (Score: {score:+d})")
        print(f"  Quality: {quality}")
        print(f"  Entry: ${s.get('entry_price', 0):.2f}")
        print(f"  Stop: ${s.get('stop_loss', 0):.2f}")
        print(f"  Target: ${s.get('target', 0):.2f}")

    print("\n" + "=" * 50)


def watch_mode(threshold: int, interval: int, use_telegram: bool):
    """Continuous monitoring mode."""
    print(f"\nWatching for signals >= {threshold}...")
    print(f"Checking every {interval} seconds.")
    print("Press Ctrl+C to stop.\n")

    seen_signals = set()

    try:
        while True:
            signals = check_signals(threshold)

            # Filter to new signals only
            new_signals = []
            for s in signals:
                sig_id = f"{s.get('symbol')}-{s.get('timestamp')}"
                if sig_id not in seen_signals:
                    new_signals.append(s)
                    seen_signals.add(sig_id)

            if new_signals:
                print(f"\n[{datetime.now().strftime('%H:%M:%S')}] "
                      f"Found {len(new_signals)} new signal(s)!")
                print_signals(new_signals)

                if use_telegram:
                    msg = format_telegram_message(new_signals)
                    if send_telegram(msg):
                        print("Sent to Telegram.")
                    else:
                        print("Failed to send Telegram notification.")

            time.sleep(interval)

    except KeyboardInterrupt:
        print("\n\nStopped watching.")


def main():
    parser = argparse.ArgumentParser(description="Signal alert tool")
    parser.add_argument("--threshold", type=int, default=30,
                        help="Minimum score threshold (default: 30)")
    parser.add_argument("--watch", action="store_true",
                        help="Continuous monitoring mode")
    parser.add_argument("--interval", type=int, default=60,
                        help="Check interval in seconds (default: 60)")
    parser.add_argument("--telegram", action="store_true",
                        help="Send notifications to Telegram")
    parser.add_argument("--json", action="store_true",
                        help="Output as JSON")

    args = parser.parse_args()

    if args.watch:
        watch_mode(args.threshold, args.interval, args.telegram)
    else:
        signals = check_signals(args.threshold)

        if args.json:
            import json
            print(json.dumps(signals, indent=2, default=str))
        else:
            print_signals(signals)

            if args.telegram and signals:
                msg = format_telegram_message(signals)
                if send_telegram(msg):
                    print("\nSent to Telegram.")


if __name__ == "__main__":
    main()
