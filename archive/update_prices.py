#!/usr/bin/env python3
"""Update position prices with live data."""
import yfinance as yf
from src.paper_trading.portfolio import PaperPortfolio

portfolio = PaperPortfolio()
positions = portfolio.get_open_positions()

print('Updating prices...')
for pos in positions:
    try:
        ticker = yf.Ticker(pos.symbol)
        price = ticker.info.get('regularMarketPrice') or ticker.info.get('previousClose')
        if price:
            portfolio.update_position_prices({pos.symbol: price})
            pnl = (price - pos.entry_price) * pos.shares
            if pos.direction == 'short':
                pnl = -pnl
            direction = 'LONG' if pos.direction == 'long' else 'SHORT'
            print(f'{direction} {pos.symbol}: Entry ${pos.entry_price:.6f} -> Now ${price:.6f} | P&L: ${pnl:+,.2f}')
    except Exception as e:
        print(f'{pos.symbol}: Error - {e}')

print()
print(f'Updated Equity: ${portfolio.get_equity():,.2f}')
print(f'Updated P&L: ${portfolio.get_equity() - portfolio.initial_capital:+,.2f}')
