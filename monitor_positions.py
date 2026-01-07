#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Monitor open positions every N minutes."""
import os
import sys

# Fix Windows encoding issues
os.environ['PYTHONIOENCODING'] = 'utf-8'
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import time
import argparse
sys.path.insert(0, '.')

from src.paper_trading.portfolio import PaperPortfolio
from telegram_daemon import fetch_live_prices
from datetime import datetime


def monitor(interval: int = 300):
    """Monitor positions at specified interval (seconds)."""
    portfolio = PaperPortfolio()

    print(f"Position Monitor started (interval: {interval}s)")
    print("=" * 50)

    while True:
        now = datetime.now().strftime('%H:%M:%S')
        positions = portfolio.get_open_positions()
        state = portfolio.get_state()

        if not positions:
            print(f'[{now}] No open positions')
            time.sleep(interval)
            continue

        symbols = [p.symbol for p in positions]
        prices = fetch_live_prices(symbols)

        total_unrealized = 0
        print(f'\n[{now}] MONITOR - {len(positions)} positions')
        print('-' * 50)

        for pos in positions:
            current = prices.get(pos.symbol, pos.entry_price)
            if pos.direction == 'long':
                pnl = (current - pos.entry_price) * pos.shares
                pnl_pct = ((current - pos.entry_price) / pos.entry_price) * 100
            else:
                pnl = (pos.entry_price - current) * pos.shares
                pnl_pct = ((pos.entry_price - current) / pos.entry_price) * 100

            total_unrealized += pnl
            emoji = '+' if pnl >= 0 else ''
            trail_status = 'TRAIL' if pos.trailing_active else 'STOP'
            print(f'  {pos.symbol}: ${current:.4f} | {emoji}${pnl:.2f} ({pnl_pct:+.2f}%) | {trail_status}:${pos.trailing_stop:.4f}')

        equity = state['cash'] + sum(prices.get(p.symbol, 0) * p.shares for p in positions)
        total_pnl = state['total_pnl'] + total_unrealized
        print('-' * 50)
        print(f'  Equity: ${equity:,.2f} | Unrealized: ${total_unrealized:+.2f} | Total P&L: ${total_pnl:+.2f}')
        print(f'  Drawdown: {state["max_drawdown"]:.2f}%')

        time.sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Monitor positions")
    parser.add_argument('--interval', type=int, default=300, help='Check interval in seconds (default: 300)')
    args = parser.parse_args()

    try:
        monitor(args.interval)
    except KeyboardInterrupt:
        print("\nMonitor stopped.")
