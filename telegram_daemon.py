#!/usr/bin/env python3
"""
Telegram Bot Daemon - V3 Triple Portfolio Commands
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

# Optional regime detector
try:
    from src.regime.market_regime import MarketRegimeDetector
    REGIME_AVAILABLE = True
except ImportError:
    REGIME_AVAILABLE = False


def check_ib_gateway() -> Dict:
    """Check IB Gateway connection status using simple socket test."""
    import socket

    host = os.environ.get('IB_HOST', '127.0.0.1')
    port = int(os.environ.get('IB_PORT', '7497'))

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

    def start(self):
        app = Application.builder().token(self.token).build()
        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("help", self.cmd_help))
        # V3 commands (main)
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(CommandHandler("positions", self.cmd_positions))
        app.add_handler(CommandHandler("trades", self.cmd_trades))
        app.add_handler(CommandHandler("signals", self.cmd_signals))
        app.add_handler(CommandHandler("regime", self.cmd_regime))
        # Aliases for backward compatibility
        app.add_handler(CommandHandler("statusv3", self.cmd_status))
        app.add_handler(CommandHandler("positionsv3", self.cmd_positions))
        app.add_handler(CommandHandler("tradesv3", self.cmd_trades))
        app.add_handler(CommandHandler("signalsv3", self.cmd_signals))
        print("Telegram bot polling...")
        app.run_polling(drop_pending_updates=True)

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        msg = (
            "<b>🤖 Trading Bot V3</b>\n\n"
            "<b>📊 Commands:</b>\n"
            "/status - Portfolio status (AGG/CON/CRAZY)\n"
            "/positions - Open positions\n"
            "/trades - Trade history\n"
            "/signals - Latest signals\n"
            "/regime - Market regime\n"
        )
        await update.message.reply_text(msg, parse_mode='HTML')

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.cmd_start(update, context)

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 triple portfolio status side-by-side."""
        try:
            import json
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v3.json"

            if not v3_state_file.exists():
                await update.message.reply_text("V3 no ha iniciado aún. Ejecuta: python paper_trader_v3.py")
                return

            with open(v3_state_file) as f:
                state = json.load(f)

            agg = state.get('aggressive', {})
            con = state.get('conservative', {})
            crazy = state.get('crazy', {})
            shared = state.get('shared', {})

            # Fetch live prices for all positions
            all_symbols = []
            for pos in agg.get('position_details', []):
                all_symbols.append(pos['symbol'])
            for pos in con.get('position_details', []):
                if pos['symbol'] not in all_symbols:
                    all_symbols.append(pos['symbol'])
            for pos in crazy.get('position_details', []):
                if pos['symbol'] not in all_symbols:
                    all_symbols.append(pos['symbol'])
            live_prices = fetch_live_prices(all_symbols)

            # Recalculate P&L with live prices (correctly handling shorts)
            def calc_portfolio_pnl(positions):
                total_pnl = 0.0
                for pos in positions:
                    current = live_prices.get(pos['symbol'], pos['current_price'])
                    entry = pos['entry_price']
                    shares = pos['shares']
                    commission = pos.get('entry_commission', 0)
                    if pos['direction'] == 'long':
                        gross_pnl = (current - entry) * shares
                    else:  # short
                        gross_pnl = (entry - current) * shares
                    total_pnl += gross_pnl - commission
                return total_pnl

            agg_pnl = calc_portfolio_pnl(agg.get('position_details', []))
            con_pnl = calc_portfolio_pnl(con.get('position_details', []))
            crazy_pnl = calc_portfolio_pnl(crazy.get('position_details', []))

            agg_equity = 10000 + agg_pnl
            con_equity = 10000 + con_pnl
            crazy_equity = 10000 + crazy_pnl

            # Format comparison
            msg = "<b>📊 V3 TRIPLE PORTFOLIO</b>\n\n"
            msg += "<pre>"
            msg += f"{'Metric':<10} {'AGG':>8} {'CON':>8} {'CRAZY':>8}\n"
            msg += f"{'─'*36}\n"
            msg += f"{'Equity':<10} ${agg_equity:>6,.0f} ${con_equity:>6,.0f} ${crazy_equity:>6,.0f}\n"
            msg += f"{'P&L':<10} ${agg_pnl:>+6,.0f} ${con_pnl:>+6,.0f} ${crazy_pnl:>+6,.0f}\n"
            msg += f"{'Trades':<10} {agg.get('total_trades', 0):>8} {con.get('total_trades', 0):>8} {crazy.get('total_trades', 0):>8}\n"
            msg += f"{'Wins':<10} {agg.get('wins', 0):>8} {con.get('wins', 0):>8} {crazy.get('wins', 0):>8}\n"
            msg += f"{'Win %':<10} {agg.get('win_rate', 0):>7.0f}% {con.get('win_rate', 0):>7.0f}% {crazy.get('win_rate', 0):>7.0f}%\n"
            msg += f"{'Pos':<10} {agg.get('open_positions', 0):>8} {con.get('open_positions', 0):>8} {crazy.get('open_positions', 0):>8}\n"
            msg += "</pre>\n"

            # Winner
            pnls = [('AGG', agg_pnl), ('CON', con_pnl), ('CRAZY', crazy_pnl)]
            pnls.sort(key=lambda x: x[1], reverse=True)
            if pnls[0][1] > pnls[1][1]:
                msg += f"🏆 <b>{pnls[0][0]} leads!</b>\n"
            else:
                msg += "🤝 <b>Tied!</b>\n"

            # Regime
            regime = shared.get('regime', 'N/A')
            msg += f"\n🌍 Regime: {regime}"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 positions for all portfolios."""
        try:
            import json
            from datetime import datetime
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v3.json"

            if not v3_state_file.exists():
                await update.message.reply_text("V3 no ha iniciado aún")
                return

            with open(v3_state_file) as f:
                state = json.load(f)

            agg = state.get('aggressive', {})
            con = state.get('conservative', {})
            crazy = state.get('crazy', {})

            agg_positions = agg.get('position_details', [])
            con_positions = con.get('position_details', [])
            crazy_positions = crazy.get('position_details', [])

            if not agg_positions and not con_positions and not crazy_positions:
                await update.message.reply_text("No hay posiciones abiertas")
                return

            # Fetch live prices
            all_symbols = [p['symbol'] for p in agg_positions + con_positions + crazy_positions]
            live_prices = fetch_live_prices(list(set(all_symbols)))

            def format_positions(positions: list, portfolio_name: str) -> str:
                if not positions:
                    return f"<b>{portfolio_name}</b>: -\n"

                msg = f"<b>{portfolio_name} ({len(positions)})</b>\n"
                total_pnl = 0.0

                for pos in positions:
                    symbol = pos['symbol']
                    direction = pos['direction'].upper()
                    entry_price = pos['entry_price']
                    current = live_prices.get(symbol, pos['current_price'])
                    shares = pos['shares']
                    stop_loss = pos['stop_loss']
                    entry_commission = pos.get('entry_commission', 0)

                    # Calculate P&L with live price
                    if direction == 'LONG':
                        gross_pnl = (current - entry_price) * shares
                        pnl_pct = ((current - entry_price) / entry_price) * 100
                    else:
                        gross_pnl = (entry_price - current) * shares
                        pnl_pct = ((entry_price - current) / entry_price) * 100

                    pnl = gross_pnl - entry_commission
                    total_pnl += pnl

                    # Status emoji
                    stop_at_entry = abs(stop_loss - entry_price) / entry_price < 0.005
                    if direction == 'LONG':
                        is_trailing = stop_loss > entry_price * 1.005
                    else:
                        is_trailing = stop_loss < entry_price * 0.995

                    status = "🔒" if is_trailing else ("✅" if stop_at_entry else "")
                    emoji = "🟢" if pnl >= 0 else "🔴"
                    dir_char = "L" if direction == 'LONG' else "S"

                    # Time held (compact)
                    held_str = ""
                    entry_time = pos.get('entry_time')
                    if entry_time:
                        entry_dt = datetime.fromisoformat(entry_time)
                        hours = int((datetime.now() - entry_dt).total_seconds() // 3600)
                        held_str = f"{hours}h"

                    quality = pos.get('signal_quality', '')[:3]

                    # Compact 1-line format per position
                    msg += f"{emoji}{symbol} {dir_char} ${pnl:+.0f} ({pnl_pct:+.1f}%) {status}{quality} {held_str}\n"

                msg += f"<b>Σ ${total_pnl:+,.0f}</b>\n\n"
                return msg

            msg = "<b>📦 POSICIONES</b>\n\n"
            msg += format_positions(agg_positions, "AGGRESSIVE")
            msg += format_positions(con_positions, "CONSERVATIVE")
            msg += format_positions(crazy_positions, "CRAZY")

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 trade history for all portfolios."""
        try:
            import json
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v3.json"

            if not v3_state_file.exists():
                await update.message.reply_text("V3 no ha iniciado aún")
                return

            with open(v3_state_file) as f:
                state = json.load(f)

            agg = state.get('aggressive', {})
            con = state.get('conservative', {})
            crazy = state.get('crazy', {})

            agg_trades = agg.get('trades_history', [])
            con_trades = con.get('trades_history', [])
            crazy_trades = crazy.get('trades_history', [])

            if not agg_trades and not con_trades and not crazy_trades:
                await update.message.reply_text("No hay trades en historial")
                return

            def format_summary(portfolio_data: dict, name: str) -> str:
                total = portfolio_data.get('total_trades', 0)
                wins = portfolio_data.get('wins', 0)
                losses = portfolio_data.get('losses', 0)
                wr = portfolio_data.get('win_rate', 0)
                pnl = portfolio_data.get('total_pnl', 0)

                emoji = "🟢" if pnl >= 0 else "🔴"
                return f"<b>{name}</b>: {total}T | {wins}W/{losses}L | {wr:.0f}% | {emoji}${pnl:+,.0f}\n"

            def format_trades(trades: list, max_trades: int = 3) -> str:
                if not trades:
                    return "  No trades yet\n"

                msg = ""
                for trade in trades[-max_trades:]:
                    pnl = trade.get('pnl', 0)
                    pnl_pct = trade.get('pnl_pct', 0)
                    direction = trade['direction'].upper()[:1]  # L or S
                    exit_reason = trade.get('exit_reason', '')[:10]

                    emoji = "🟢" if pnl >= 0 else "🔴"
                    msg += f"  {emoji} {trade['symbol']} ({direction}) ${pnl:+.0f} ({pnl_pct:+.1f}%) {exit_reason}\n"
                return msg

            msg = "<b>📜 TRADES</b>\n\n"
            msg += format_summary(agg, "AGG")
            msg += format_trades(agg_trades)
            msg += "\n"
            msg += format_summary(con, "CON")
            msg += format_trades(con_trades)
            msg += "\n"
            msg += format_summary(crazy, "CRAZY")
            msg += format_trades(crazy_trades)

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 real-time scanned signals."""
        try:
            import json
            from datetime import datetime

            signals_file = Path(__file__).parent / "data" / "v3_signals.json"

            if not signals_file.exists():
                await update.message.reply_text("V3 no ha escaneado aún. Espera al próximo ciclo.")
                return

            with open(signals_file) as f:
                data = json.load(f)

            signals = data.get('signals', [])
            scan_time = data.get('timestamp', '')
            regime = data.get('regime', 'N/A')

            # Calculate age of scan
            age_str = ""
            try:
                ts = datetime.fromisoformat(scan_time)
                age_mins = (datetime.now() - ts).total_seconds() / 60
                age_str = f" (hace {age_mins:.0f}m)"
            except Exception:
                pass

            msg = "<b>📡 SEÑALES REAL-TIME</b>\n\n"
            msg += f"<b>Último scan:</b>{age_str}\n"
            msg += f"<b>Regime:</b> {regime}\n\n"
            msg += "<b>Filtros:</b>\n"
            msg += "AGG: EXCELLENT, score>35\n"
            msg += "CON: EXCELLENT/GOOD, score>40\n"
            msg += "CRAZY: !POOR, score>=20\n\n"

            if not signals:
                msg += "<i>No hay señales que cumplan criterios</i>"
            else:
                for s in signals[:8]:
                    score = s.get('score', 0)
                    quality = s.get('entry_quality', 'N/A')
                    direction = s.get('direction', 'long').upper()
                    price = s.get('entry_price', 0)
                    agg_ok = s.get('agg_ok', False)
                    con_ok = s.get('con_ok', False)
                    crazy_ok = s.get('crazy_ok', False)

                    # Accept flags
                    flags = []
                    flags.append("✅A" if agg_ok else "❌A")
                    flags.append("✅C" if con_ok else "❌C")
                    flags.append("✅Z" if crazy_ok else "❌Z")
                    accept_str = " ".join(flags)

                    quality_emoji = "⭐" if quality == 'EXCELLENT' else "✅" if quality == 'GOOD' else "⚪"

                    msg += f"{quality_emoji} <b>{s['symbol']}</b>: {direction} ({score:+.0f})\n"
                    msg += f"   ${price:.2f} | {quality}\n"
                    msg += f"   {accept_str}\n\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_regime(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get current market regime."""
        try:
            import json

            # Try to get from V3 state
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v3.json"
            if v3_state_file.exists():
                with open(v3_state_file) as f:
                    state = json.load(f)
                    regime = state.get('shared', {}).get('regime', 'N/A')
                    msg = f"<b>🌍 Market Regime</b>\n\n{regime}"
                    await update.message.reply_text(msg, parse_mode='HTML')
                    return

            # Fallback to detector
            if REGIME_AVAILABLE:
                detector = MarketRegimeDetector()
                regime = detector.detect()
                regime_name = regime.regime if hasattr(regime, 'regime') else str(regime)
                msg = f"<b>🌍 Market Regime</b>\n\n{regime_name}"
            else:
                msg = "<b>🌍 Market Regime</b>\n\nN/A"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")


def main():
    print("=" * 50)
    print("TELEGRAM BOT V3")
    print("=" * 50)
    bot = TradingTelegramBot()
    bot.start()


if __name__ == "__main__":
    main()
