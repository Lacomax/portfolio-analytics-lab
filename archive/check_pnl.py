#!/usr/bin/env python3
"""Check P&L and update prices."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import yfinance as yf
from src.paper_trading.portfolio import PaperPortfolio

def main():
    portfolio = PaperPortfolio()
    positions = portfolio.get_open_positions()

    print("=" * 60)
    print("PORTFOLIO P&L UPDATE")
    print("=" * 60)
    print()

    if not positions:
        print("No open positions")
        return

    total_pnl = 0.0

    for pos in positions:
        symbol = pos.symbol
        ticker = yf.Ticker(symbol)
        try:
            current = ticker.info.get('regularMarketPrice') or ticker.info.get('previousClose')
            if current:
                portfolio.update_position_prices({symbol: current})
                entry = pos.entry_price
                shares = pos.shares
                direction = pos.direction
                stop = pos.stop_loss
                target = pos.target

                if direction == 'long':
                    pnl_pct = ((current - entry) / entry * 100)
                    pnl_usd = shares * (current - entry)
                else:
                    pnl_pct = ((entry - current) / entry * 100)
                    pnl_usd = shares * (entry - current)

                total_pnl += pnl_usd

                emoji = "+" if pnl_pct >= 0 else ""
                status = "WIN" if pnl_pct >= 0 else "LOSS"

                print(f"{symbol} ({direction.upper()}):")
                print(f"  Shares: {shares:.4f}")
                print(f"  Entry: ${entry:.2f}")
                print(f"  Current: ${current:.2f}")
                print(f"  P&L: {emoji}{pnl_pct:.2f}% (${pnl_usd:+.2f}) [{status}]")
                print(f"  Stop: ${stop:.2f} | Target: ${target:.2f}")

                # Check stop/target
                if direction == 'long':
                    if current <= stop:
                        print(f"  >>> STOP LOSS HIT!")
                    elif current >= target:
                        print(f"  >>> TARGET HIT!")
                else:
                    if current >= stop:
                        print(f"  >>> STOP LOSS HIT!")
                    elif current <= target:
                        print(f"  >>> TARGET HIT!")
                print()

        except Exception as e:
            print(f"{symbol}: Error - {e}")

    print("=" * 60)
    print(f"TOTAL P&L: ${total_pnl:+.2f}")
    print(f"Equity: ${portfolio.get_equity():,.2f}")
    print(f"Cash: ${portfolio.get_cash():,.2f}")
    print("=" * 60)

if __name__ == "__main__":
    main()
