#!/usr/bin/env python3
"""Monitor positions and alert on changes."""
import time
import os
from datetime import datetime
from dotenv import load_dotenv
import requests

load_dotenv()

from src.paper_trading.portfolio import PaperPortfolio

TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip('"')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '').strip('"')

def send_telegram(message):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        requests.post(url, data={'chat_id': TELEGRAM_CHAT_ID, 'text': message, 'parse_mode': 'HTML'}, timeout=10)
    except:
        pass

def get_position_set(portfolio):
    return {p.symbol for p in portfolio.get_open_positions()}

def format_status(portfolio):
    equity = portfolio.get_equity()
    pnl = equity - portfolio.initial_capital
    pnl_pct = (pnl / portfolio.initial_capital) * 100

    positions = portfolio.get_open_positions()
    stats = portfolio.get_stats()

    msg = f"<b>PORTFOLIO STATUS</b>\n\n"
    msg += f"Equity: ${equity:,.2f}\n"
    msg += f"P&L: ${pnl:+,.2f} ({pnl_pct:+.2f}%)\n"
    msg += f"Win Rate: {stats.win_rate:.1f}%\n\n"
    msg += f"<b>Posiciones ({len(positions)}):</b>\n"

    for p in positions:
        direction = "LONG" if p.direction == 'long' else "SHORT"
        msg += f"{direction} {p.symbol} @ ${p.entry_price:.2f}\n"

    return msg

def main():
    print("Position Monitor Started")
    print("=" * 40)

    portfolio = PaperPortfolio()
    last_positions = get_position_set(portfolio)
    last_trades = portfolio.get_stats().total_trades

    print(f"Initial positions: {last_positions}")
    print(f"Total trades: {last_trades}")
    print("Monitoring for changes...")

    while True:
        try:
            portfolio = PaperPortfolio()  # Refresh
            current_positions = get_position_set(portfolio)
            current_trades = portfolio.get_stats().total_trades

            # Check for position changes
            if current_positions != last_positions or current_trades != last_trades:
                closed = last_positions - current_positions
                opened = current_positions - last_positions

                now = datetime.now().strftime('%H:%M:%S')
                print(f"\n[{now}] POSITION CHANGE DETECTED!")

                if closed:
                    print(f"  Closed: {closed}")
                if opened:
                    print(f"  Opened: {opened}")

                # Get status and print
                status = format_status(portfolio)
                print(status.replace('<b>', '').replace('</b>', ''))

                # Send to Telegram
                if closed:
                    msg = f"<b>POSICION CERRADA</b>\n\n"
                    msg += f"Cerrada: {', '.join(closed)}\n\n"
                    msg += status
                    send_telegram(msg)

                last_positions = current_positions
                last_trades = current_trades

            time.sleep(30)  # Check every 30 seconds

        except KeyboardInterrupt:
            print("\nMonitor stopped.")
            break
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(30)

if __name__ == "__main__":
    main()
