#!/usr/bin/env python3
"""Quick portfolio status check."""
import sys
sys.path.insert(0, '.')

from src.paper_trading.portfolio import PaperPortfolio
from telegram_daemon import fetch_live_prices

portfolio = PaperPortfolio()
positions = portfolio.get_open_positions()
state = portfolio.get_state()

print('=== PORTFOLIO STATUS ===')
print(f'Cash: ${state["cash"]:,.2f}')
print(f'Total P&L: ${state["total_pnl"]:+,.2f}')
print(f'Max Drawdown: {state["max_drawdown"]:.2f}%')
cb = state.get("circuit_breaker", False)
print(f'Circuit Breaker: {"ACTIVE" if cb else "OK"}')

if positions:
    symbols = [p.symbol for p in positions]
    prices = fetch_live_prices(symbols)
    print(f'\n=== POSITIONS ({len(positions)}) ===')
    total_unrealized = 0
    for pos in positions:
        current = prices.get(pos.symbol, pos.entry_price)
        if pos.direction == 'long':
            pnl = (current - pos.entry_price) * pos.shares
            pnl_pct = ((current - pos.entry_price) / pos.entry_price) * 100
        else:
            pnl = (pos.entry_price - current) * pos.shares
            pnl_pct = ((pos.entry_price - current) / pos.entry_price) * 100

        total_unrealized += pnl
        trail = 'TRAIL' if pos.trailing_active else 'STOP'
        dir_icon = 'L' if pos.direction == 'long' else 'S'
        print(f'{pos.symbol} ({dir_icon}): ${current:.4f} | ${pnl:+.2f} ({pnl_pct:+.2f}%) | {trail}:${pos.trailing_stop:.4f} | High:${pos.highest_price:.4f}')

    print(f'\nTotal Unrealized: ${total_unrealized:+,.2f}')
else:
    print('\nNo open positions')
