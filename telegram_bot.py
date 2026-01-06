#!/usr/bin/env python3
"""
Telegram Bot Commands for Tradebot
Responds to commands like /status, /positions, /pnl
"""

import os
import time
import json
import requests
from pathlib import Path
from dotenv import load_dotenv

# Load environment
load_dotenv()
Path(__file__).parent

from src.paper_trading.portfolio import PaperPortfolio
import yfinance as yf

# Watchlist path for symbol count
WATCHLIST_PATH = Path(__file__).parent / "data" / "validated_watchlist.json"

def get_current_watchlist_info() -> tuple:
    """Get current watchlist symbol count and market breakdown."""
    if not WATCHLIST_PATH.exists():
        return 0, {}

    try:
        with open(WATCHLIST_PATH, 'r') as f:
            watchlist = json.load(f)

        markets = {}
        for key in ['crypto', 'us_stocks', 'us_etfs', 'europe_stocks', 'asia_stocks', 'forex']:
            symbols = watchlist.get(key, [])
            if symbols:
                markets[key] = len(symbols)

        total = sum(markets.values())
        return total, markets
    except Exception:
        return 0, {}

TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip('"')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '').strip('"')

def send_telegram(message: str):
    """Send message to Telegram."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = {
            'chat_id': TELEGRAM_CHAT_ID,
            'text': message,
            'parse_mode': 'HTML'
        }
        requests.post(url, data=data, timeout=10)
        return True
    except Exception:
        return False

def get_updates(offset=None):
    """Get updates from Telegram."""
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates"
        params = {'timeout': 30}
        if offset:
            params['offset'] = offset
        response = requests.get(url, params=params, timeout=35)
        return response.json().get('result', [])
    except Exception:
        return []

def check_ib_gateway():
    """Check if IB Gateway is connected by reading trader status file."""
    import json
    status_file = Path(__file__).parent / 'data' / 'ib_status.json'

    try:
        # First try to read status from the trader's status file
        if status_file.exists():
            with open(status_file, 'r') as f:
                status = json.load(f)
            # Check if status is recent (within last 2 minutes)
            last_update = status.get('last_update', 0)
            if time.time() - last_update < 120:
                if status.get('connected', False):
                    return True, f"{status.get('account', 'Unknown')}, ClientID: {status.get('client_id', '?')}"
                else:
                    return False, status.get('error', 'Disconnected')

        # Fallback: try direct connection with unique client_id (200+ range)
        from ibkr.connector import IBKRConnector
        import random
        client_id = 200 + random.randint(0, 50)  # Use 200-250 range for status checks
        ib = IBKRConnector(host='127.0.0.1', port=4002, client_id=client_id, timeout=3)
        if ib.connect():
            account = ib.account_id
            ib.disconnect()
            return True, f"{account}, ClientID: {client_id}"
        return False, None
    except Exception as e:
        return False, str(e)

def get_status_message():
    """Generate status message."""
    portfolio = PaperPortfolio()
    stats = portfolio.get_stats()
    equity = portfolio.get_equity()
    pnl = equity - portfolio.initial_capital
    pnl_pct = (pnl / portfolio.initial_capital) * 100

    positions = portfolio.get_open_positions()

    # Check IB Gateway
    ib_connected, ib_info = check_ib_gateway()

    # Get current watchlist info
    symbol_count, markets = get_current_watchlist_info()

    msg = f"<b>📊 TRADEBOT STATUS</b>\n\n"

    # IB Gateway status
    if ib_connected:
        msg += f"🟢 IB Gateway: CONNECTED ({ib_info})\n"
    else:
        msg += f"🔴 IB Gateway: DISCONNECTED\n"

    # Watchlist info
    if symbol_count > 0:
        market_str = ", ".join([f"{v} {k.replace('_', ' ')}" for k, v in markets.items()])
        msg += f"📋 Watchlist: {symbol_count} symbols\n"
        msg += f"   ({market_str})\n"

    msg += f"\n💰 Equity: ${equity:,.2f}\n"
    msg += f"📈 P&L: ${pnl:+,.2f} ({pnl_pct:+.2f}%)\n"
    msg += f"💵 Cash: ${portfolio.get_cash():,.2f}\n\n"

    msg += f"<b>📉 Performance:</b>\n"
    msg += f"Trades: {stats.total_trades}\n"
    msg += f"Win Rate: {stats.win_rate:.1f}%\n"
    msg += f"Profit Factor: {stats.profit_factor:.2f}\n\n"

    if positions:
        msg += f"<b>📍 Posiciones ({len(positions)}):</b>\n"
        for p in positions:
            direction = "🟢 LONG" if p.direction == 'long' else "🔴 SHORT"
            msg += f"{direction} {p.symbol}\n"
    else:
        msg += "No hay posiciones abiertas"

    return msg

def get_positions_message():
    """Generate detailed positions message."""
    portfolio = PaperPortfolio()
    positions = portfolio.get_open_positions()

    if not positions:
        return "No hay posiciones abiertas"

    msg = f"<b>📍 POSICIONES ABIERTAS</b>\n\n"
    total_unrealized = 0

    for p in positions:
        try:
            ticker = yf.Ticker(p.symbol)
            price = ticker.info.get('regularMarketPrice') or ticker.info.get('previousClose')
            if price:
                if p.direction == 'long':
                    pnl = (price - p.entry_price) * p.shares
                else:
                    pnl = (p.entry_price - price) * p.shares
                total_unrealized += pnl

                direction = "🟢 LONG" if p.direction == 'long' else "🔴 SHORT"
                icon = "✅" if pnl > 0 else "❌"
                msg += f"{direction} <b>{p.symbol}</b>\n"
                msg += f"  Entry: ${p.entry_price:.4f}\n"
                msg += f"  Now: ${price:.4f}\n"
                msg += f"  P&L: ${pnl:+,.2f} {icon}\n\n"
        except Exception:
            msg += f"{p.direction.upper()} {p.symbol} @ ${p.entry_price:.4f}\n\n"

    msg += f"<b>Total Unrealized: ${total_unrealized:+,.2f}</b>"
    return msg

def get_trades_message():
    """Generate recent trades message."""
    portfolio = PaperPortfolio()
    trades = portfolio.get_trade_history(limit=10)

    if not trades:
        return "No hay trades recientes"

    msg = f"<b>📜 ULTIMOS 10 TRADES</b>\n\n"

    for t in trades:
        pnl = t.get('pnl', 0)
        icon = "✅" if pnl > 0 else "❌"
        direction = "🟢" if t['direction'] == 'long' else "🔴"
        status = "TARGET" if t['status'] == 'target_hit' else "STOP"
        msg += f"{direction} {t['symbol']}: ${pnl:+,.2f} {icon} ({status})\n"

    return msg

def get_help_message():
    """Generate help message."""
    return """<b>🤖 COMANDOS DISPONIBLES</b>

/status - Estado general del portfolio
/positions - Posiciones abiertas con P&L
/pnl - Solo el P&L actual
/trades - Últimos 10 trades
/help - Este mensaje"""

def handle_command(text):
    """Handle a command and return response."""
    text = text.lower().strip()

    if text == '/status':
        return get_status_message()
    elif text == '/positions' or text == '/pos':
        return get_positions_message()
    elif text == '/pnl':
        portfolio = PaperPortfolio()
        equity = portfolio.get_equity()
        pnl = equity - portfolio.initial_capital
        pnl_pct = (pnl / portfolio.initial_capital) * 100
        return f"<b>📈 P&L: ${pnl:+,.2f} ({pnl_pct:+.2f}%)</b>"
    elif text == '/trades':
        return get_trades_message()
    elif text == '/help' or text == '/start':
        return get_help_message()
    else:
        return None

def main():
    print("=" * 50)
    print("TELEGRAM BOT LISTENER")
    print("=" * 50)
    print(f"Listening for commands...")
    print("Commands: /status, /positions, /pnl, /trades, /help")
    print()

    last_update_id = None

    while True:
        try:
            updates = get_updates(last_update_id)

            for update in updates:
                last_update_id = update['update_id'] + 1

                message = update.get('message', {})
                text = message.get('text', '')
                chat_id = message.get('chat', {}).get('id')

                # Only respond to our chat
                if str(chat_id) != str(TELEGRAM_CHAT_ID):
                    continue

                if text.startswith('/'):
                    print(f"[{time.strftime('%H:%M:%S')}] Command: {text}")
                    response = handle_command(text)
                    if response:
                        send_telegram(response)
                        print(f"  -> Response sent")

            time.sleep(1)

        except KeyboardInterrupt:
            print("\nStopping...")
            break
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
