#!/usr/bin/env python3
"""
Telegram Bot Daemon - Interactive commands + notifications
"""

import os
import sys
from pathlib import Path
from typing import Dict

# Load .env
env_path = Path(__file__).parent / '.env'
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                key, val = line.split('=', 1)
                val = val.strip().strip('"').strip("'")
                if key not in os.environ:
                    os.environ[key] = val

try:
    from telegram import Update
    from telegram.ext import Application, CommandHandler, ContextTypes
except ImportError:
    print("ERROR: pip install python-telegram-bot")
    sys.exit(1)

try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    YF_AVAILABLE = False

sys.path.insert(0, str(Path(__file__).parent))
from src.paper_trading.portfolio import PaperPortfolio
from src.persistence.signal_store import SignalStore


def check_ib_gateway() -> Dict:
    """Check IB Gateway connection status using simple socket test."""
    import socket

    host = os.environ.get('IB_HOST', '127.0.0.1')
    port = int(os.environ.get('IB_PORT', '7497'))

    # Simple socket test - avoids asyncio conflicts
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        result = sock.connect_ex((host, port))
        sock.close()

        if result == 0:
            return {
                'status': 'connected',
                'host': host,
                'port': port,
                'type': 'PAPER' if port in [7497, 4002] else 'LIVE'
            }
        else:
            return {'status': 'disconnected', 'host': host, 'port': port}
    except Exception as e:
        return {'status': 'error', 'reason': str(e)[:30]}


def fetch_live_prices(symbols: list) -> Dict[str, float]:
    """Fetch live prices for symbols using yfinance."""
    if not YF_AVAILABLE or not symbols:
        return {}

    prices = {}
    try:
        for symbol in symbols:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period='1d', interval='1m')
            if not data.empty:
                prices[symbol] = float(data['Close'].iloc[-1])
    except Exception:
        pass
    return prices


class TradingTelegramBot:
    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        if not self.token or not self.chat_id:
            raise ValueError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID required")
        self.portfolio = PaperPortfolio()
        self.signal_store = SignalStore()

    def start(self):
        app = Application.builder().token(self.token).build()
        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("help", self.cmd_help))
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(CommandHandler("pnl", self.cmd_pnl))
        app.add_handler(CommandHandler("positions", self.cmd_positions))
        app.add_handler(CommandHandler("trades", self.cmd_trades))
        app.add_handler(CommandHandler("signals", self.cmd_signals))
        print("Telegram bot polling...")
        app.run_polling(drop_pending_updates=True)

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        msg = (
            "<b>Trading Bot</b>\n\n"
            "/status - Estado\n"
            "/pnl - P&L\n"
            "/positions - Posiciones\n"
            "/trades - Trades\n"
            "/signals - Senales"
        )
        await update.message.reply_text(msg, parse_mode='HTML')

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.cmd_start(update, context)

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            state = self.portfolio.get_state()
            positions = self.portfolio.get_open_positions()

            # Fetch live prices and calculate unrealized P&L per position
            symbols = [p.symbol for p in positions]
            live_prices = fetch_live_prices(symbols)

            position_pnls = []
            unrealized_pnl = 0.0
            for pos in positions:
                current = live_prices.get(pos.symbol, pos.current_price)
                if pos.direction == 'long':
                    pnl = (current - pos.entry_price) * pos.shares
                else:
                    pnl = (pos.entry_price - current) * pos.shares
                unrealized_pnl += pnl
                position_pnls.append((pos.symbol, pos.direction, pnl))

            total_pnl = state['total_pnl'] + unrealized_pnl

            msg = "<b>📊 STATUS</b>\n\n"
            msg += f"💰 Capital: ${state['cash'] + sum(live_prices.get(p.symbol, p.current_price) * p.shares for p in positions):,.2f}\n"
            msg += f"💵 Cash: ${state['cash']:,.2f}\n"
            msg += f"📈 Realized: ${state['total_pnl']:+,.2f}\n"
            msg += f"📊 Unrealized: ${unrealized_pnl:+,.2f}\n"
            msg += f"🎯 Total P&L: ${total_pnl:+,.2f}\n"
            msg += f"📉 Drawdown: {state['max_drawdown']:.2f}%\n"
            msg += f"🔄 Trades: {state['trade_count']}\n"

            # Commissions paid (shown as negative since they cost money)
            total_commissions = self.portfolio.get_total_commissions()
            msg += f"💸 Commissions: -${total_commissions:,.2f}\n"

            # Positions with unrealized P&L
            if position_pnls:
                msg += f"\n<b>📦 POSITIONS ({len(positions)})</b>\n"
                for symbol, direction, pnl in position_pnls:
                    emoji = "🟢" if pnl >= 0 else "🔴"
                    dir_emoji = "📈" if direction == 'long' else "📉"
                    msg += f"{emoji} {symbol} {dir_emoji} ${pnl:+,.2f}\n"

            # IB Gateway status
            msg += "\n<b>🔌 IB Gateway</b>\n"
            ib_status = check_ib_gateway()
            if ib_status['status'] == 'connected':
                msg += f"✅ Connected ({ib_status['type']})\n"
            elif ib_status['status'] == 'disconnected':
                msg += f"⚪ Not running\n"
            else:
                msg += f"⚠️ {ib_status.get('reason', 'Error')}\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_pnl(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            state = self.portfolio.get_state()
            stats = self.portfolio.get_stats()

            pnl_sign = "+" if state['total_pnl'] >= 0 else ""
            pnl_pct = (state['total_pnl'] / state['initial_capital']) * 100

            msg = "<b>P&L</b>\n\n"
            msg += f"Total: {pnl_sign}${state['total_pnl']:,.2f} ({pnl_sign}{pnl_pct:.2f}%)\n"
            msg += f"Trades: {state['trade_count']}\n"
            msg += f"Wins: {state['win_count']}\n"

            if state['trade_count'] > 0:
                wr = (state['win_count'] / state['trade_count']) * 100
                msg += f"Win Rate: {wr:.1f}%\n"

            # Stats is a dataclass, access attributes directly
            if stats:
                msg += f"Profit Factor: {stats.profit_factor:.2f}\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            positions = self.portfolio.get_open_positions()

            if not positions:
                await update.message.reply_text("No hay posiciones abiertas")
                return

            # Fetch live prices
            symbols = [p.symbol for p in positions]
            live_prices = fetch_live_prices(symbols)

            msg = "<b>📦 POSICIONES</b>\n\n"
            total_pnl = 0.0

            for pos in positions:
                direction = pos.direction.upper() if hasattr(pos, 'direction') else 'LONG'

                # Use live price if available
                current = live_prices.get(pos.symbol, pos.current_price)

                # Calculate P&L
                if direction == 'LONG':
                    pnl = (current - pos.entry_price) * pos.shares
                    pnl_pct = ((current - pos.entry_price) / pos.entry_price) * 100
                else:
                    pnl = (pos.entry_price - current) * pos.shares
                    pnl_pct = ((pos.entry_price - current) / pos.entry_price) * 100

                total_pnl += pnl
                pnl_sign = "+" if pnl >= 0 else ""
                emoji = "🟢" if pnl >= 0 else "🔴"

                msg += f"{emoji} <b>{pos.symbol}</b> ({direction})\n"
                msg += f"   Entry: ${pos.entry_price:.4f}\n"
                msg += f"   Current: ${current:.4f}\n"
                msg += f"   P&L: {pnl_sign}${pnl:.2f} ({pnl_sign}{pnl_pct:.2f}%)\n"
                msg += f"   Stop: ${pos.stop_loss:.4f}\n"
                msg += f"   Shares: {pos.shares:.2f}\n\n"

            msg += f"<b>Total Unrealized: ${total_pnl:+,.2f}</b>"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            trades = self.portfolio.get_trade_history(limit=10)

            if not trades:
                await update.message.reply_text("No hay trades en historial")
                return

            msg = "<b>TRADES</b>\n\n"
            for t in trades[:10]:
                # Trades are dicts
                pnl = t.get('pnl', 0)
                pnl_sign = "+" if pnl >= 0 else ""
                result = "WIN" if pnl > 0 else "LOSS"
                direction = t.get('direction', 'long').upper()

                msg += f"{t['symbol']} {direction}: {pnl_sign}${pnl:.2f} ({result})\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            signals = self.signal_store.get_actionable_signals(min_score=30)

            if not signals:
                await update.message.reply_text("No hay senales recientes")
                return

            msg = "<b>SENALES</b>\n\n"
            for s in signals[:5]:
                score = s.get('score', 0)
                direction = "LONG" if score > 0 else "SHORT"

                msg += f"<b>{s['symbol']}</b>: {direction} ({score:+.0f})\n"
                msg += f"  ${s.get('price', 0):.2f} | {s.get('entry_quality', 'N/A')}\n\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")


def main():
    print("=" * 50)
    print("TELEGRAM BOT")
    print("=" * 50)
    bot = TradingTelegramBot()
    bot.start()


if __name__ == "__main__":
    main()
