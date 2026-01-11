#!/usr/bin/env python3
"""
Telegram Bot Daemon - V3 Triple Portfolio Commands
"""

import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

try:
    import pytz
    MUNICH_TZ = pytz.timezone('Europe/Berlin')
    ET_TZ = pytz.timezone('US/Eastern')
    PYTZ_AVAILABLE = True
except ImportError:
    MUNICH_TZ = ET_TZ = None
    PYTZ_AVAILABLE = False

# File locking for safe concurrent access
try:
    import filelock
    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False

# Load .env using python-dotenv if available, fallback to manual parsing
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / '.env')
except ImportError:
    # Fallback: manual .env parsing with better error handling
    env_path = Path(__file__).parent / '.env'
    if env_path.exists():
        try:
            with open(env_path, encoding='utf-8') as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    if '=' not in line:
                        continue
                    key, _, val = line.partition('=')
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    # Validate key format (alphanumeric and underscore only)
                    if key and key.replace('_', '').isalnum():
                        if key not in os.environ:
                            os.environ[key] = val
        except (IOError, UnicodeDecodeError) as e:
            print(f"Warning: Could not read .env file: {e}")

try:
    from telegram import Update
    from telegram.ext import Application, CommandHandler, ContextTypes
except ImportError:
    print("ERROR: pip install python-telegram-bot")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Shared utilities
from src.utils.price_fetcher import fetch_live_prices
from src.calendar.trading_calendar import TradingCalendar, MARKET_HOURS, FOMC_DATES

# Optional regime detector
try:
    from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
    REGIME_AVAILABLE = True
except ImportError:
    REGIME_AVAILABLE = False
    logger.warning("Regime detector not available")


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


async def async_read_json(file_path: Path) -> Optional[Dict]:
    """Read JSON file asynchronously with file locking to prevent race conditions."""
    def _read():
        if not file_path.exists():
            return None

        # Use same lock file as paper_trader_v3.py
        lock_file = file_path.with_suffix('.json.lock')

        try:
            if FILE_LOCK_AVAILABLE:
                lock = filelock.FileLock(lock_file, timeout=5)
                with lock:
                    with open(file_path, encoding='utf-8') as f:
                        return json.load(f)
            else:
                # Fallback without locking
                with open(file_path, encoding='utf-8') as f:
                    return json.load(f)
        except Exception as lock_err:
            # Handle lock timeout or other errors
            if FILE_LOCK_AVAILABLE and isinstance(lock_err, filelock.Timeout):
                logger.warning(f"Could not acquire lock for {file_path}")
            # Try reading anyway (better than failing completely)
            with open(file_path, encoding='utf-8') as f:
                return json.load(f)

    try:
        return await asyncio.to_thread(_read)
    except (json.JSONDecodeError, IOError) as e:
        logger.error(f"Error reading {file_path}: {e}")
        return None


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
        app.add_handler(CommandHandler("calendar", self.cmd_calendar))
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
            "/calendar - Market calendar status (CON)\n"
        )
        await update.message.reply_text(msg, parse_mode='HTML')

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.cmd_start(update, context)

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 triple portfolio status side-by-side."""
        try:
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v3.json"
            state = await async_read_json(v3_state_file)

            if state is None:
                await update.message.reply_text("V3 no ha iniciado aún. Ejecuta: python paper_trader_v3.py")
                return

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

            # Calculate unrealized P&L and commissions from open positions
            def calc_open_positions(positions):
                gross_pnl = 0.0
                entry_fees = 0.0
                for pos in positions:
                    current = live_prices.get(pos['symbol'], pos['current_price'])
                    entry = pos['entry_price']
                    shares = pos['shares']
                    entry_fees += pos.get('entry_commission', 0)
                    if pos['direction'] == 'long':
                        gross_pnl += (current - entry) * shares
                    else:  # short
                        gross_pnl += (entry - current) * shares
                # Expected exit fees ≈ entry fees (same calculation)
                expected_exit_fees = entry_fees
                return gross_pnl, entry_fees, expected_exit_fees

            # Calculate realized P&L and trade stats from closed trades
            def calc_closed_trades(trades):
                realized_pnl = 0.0  # NET (already has fees subtracted)
                wins = []
                losses = []
                for t in trades:
                    pnl = t.get('pnl', 0)
                    realized_pnl += pnl
                    if pnl > 0:
                        wins.append(pnl)
                    elif pnl < 0:
                        losses.append(pnl)
                avg_win = sum(wins) / len(wins) if wins else 0
                avg_loss = sum(losses) / len(losses) if losses else 0
                return realized_pnl, avg_win, avg_loss

            # Calculate for each portfolio
            agg_unrealized, agg_open_entry, agg_open_exit = calc_open_positions(agg.get('position_details', []))
            con_unrealized, con_open_entry, con_open_exit = calc_open_positions(con.get('position_details', []))
            crazy_unrealized, crazy_open_entry, crazy_open_exit = calc_open_positions(crazy.get('position_details', []))

            agg_realized, agg_avg_win, agg_avg_loss = calc_closed_trades(agg.get('trades_history', []))
            con_realized, con_avg_win, con_avg_loss = calc_closed_trades(con.get('trades_history', []))
            crazy_realized, crazy_avg_win, crazy_avg_loss = calc_closed_trades(crazy.get('trades_history', []))

            # Use total_commissions from portfolio (source of truth)
            # total_commissions = closed fees (entry+exit) + open entry fees
            # So: closed_fees = total_commissions - open_entry_fees
            agg_total_comm = agg.get('total_commissions', 0)
            con_total_comm = con.get('total_commissions', 0)
            crazy_total_comm = crazy.get('total_commissions', 0)

            agg_closed_fees = max(0, agg_total_comm - agg_open_entry)
            con_closed_fees = max(0, con_total_comm - con_open_entry)
            crazy_closed_fees = max(0, crazy_total_comm - crazy_open_entry)

            # Total fees = paid (total_commissions) + expected exit fees for open positions
            agg_total_fees = agg_total_comm + agg_open_exit
            con_total_fees = con_total_comm + con_open_exit
            crazy_total_fees = crazy_total_comm + crazy_open_exit

            # Total P&L = realized (net) + unrealized (gross) - open fees (entry + expected exit)
            agg_total = agg_realized + agg_unrealized - agg_open_entry - agg_open_exit
            con_total = con_realized + con_unrealized - con_open_entry - con_open_exit
            crazy_total = crazy_realized + crazy_unrealized - crazy_open_entry - crazy_open_exit

            # Cash from state
            agg_cash = agg.get('cash', 10000)
            con_cash = con.get('cash', 10000)
            crazy_cash = crazy.get('cash', 10000)

            # Equity
            agg_equity = 10000 + agg_total
            con_equity = 10000 + con_total
            crazy_equity = 10000 + crazy_total

            # Win/Loss strings
            agg_wl = f"{agg.get('wins', 0)}/{agg.get('losses', 0)}"
            con_wl = f"{con.get('wins', 0)}/{con.get('losses', 0)}"
            crazy_wl = f"{crazy.get('wins', 0)}/{crazy.get('losses', 0)}"

            # Helper for consistent money formatting (always 7 chars: $+1,234 or $  -123)
            def fmt_money(val):
                return f"${val:>+6,.0f}"

            # Format comparison
            msg = "<b>📊 V3 TRIPLE PORTFOLIO</b>\n\n"
            msg += "<pre>"
            msg += f"{'':10}{'AGG':>9}{'CON':>9}{'CRAZY':>9}\n"
            msg += f"{'━'*37}\n"
            msg += f"{'Equity':<10}{fmt_money(agg_equity):>9}{fmt_money(con_equity):>9}{fmt_money(crazy_equity):>9}\n"
            msg += f"{'Cash':<10}{fmt_money(agg_cash):>9}{fmt_money(con_cash):>9}{fmt_money(crazy_cash):>9}\n"
            msg += f"\n"
            msg += f"{'Realized':<10}{fmt_money(agg_realized):>9}{fmt_money(con_realized):>9}{fmt_money(crazy_realized):>9}\n"
            msg += f"{'Unrealized':<10}{fmt_money(agg_unrealized):>9}{fmt_money(con_unrealized):>9}{fmt_money(crazy_unrealized):>9}\n"
            msg += f"{'Total':<10}{fmt_money(agg_total):>9}{fmt_money(con_total):>9}{fmt_money(crazy_total):>9}\n"
            msg += f"\n"
            msg += f"{'ClosedFee':<10}{fmt_money(-agg_closed_fees):>9}{fmt_money(-con_closed_fees):>9}{fmt_money(-crazy_closed_fees):>9}\n"
            msg += f"{'OpenFee':<10}{fmt_money(-agg_open_entry):>9}{fmt_money(-con_open_entry):>9}{fmt_money(-crazy_open_entry):>9}\n"
            msg += f"{'~ExitFee':<10}{fmt_money(-agg_open_exit):>9}{fmt_money(-con_open_exit):>9}{fmt_money(-crazy_open_exit):>9}\n"
            msg += f"{'TotalFees':<10}{fmt_money(-agg_total_fees):>9}{fmt_money(-con_total_fees):>9}{fmt_money(-crazy_total_fees):>9}\n"
            msg += f"\n"
            msg += f"{'Positions':<10}{agg.get('open_positions', 0):>9}{con.get('open_positions', 0):>9}{crazy.get('open_positions', 0):>9}\n"
            msg += f"{'Trades':<10}{agg.get('total_trades', 0):>9}{con.get('total_trades', 0):>9}{crazy.get('total_trades', 0):>9}\n"
            msg += f"{'Win/Loss':<10}{agg_wl:>9}{con_wl:>9}{crazy_wl:>9}\n"
            msg += f"{'Win Rate':<10}{agg.get('win_rate', 0):>8.0f}%{con.get('win_rate', 0):>8.0f}%{crazy.get('win_rate', 0):>8.0f}%\n"
            msg += f"{'Avg Win':<10}{fmt_money(agg_avg_win):>9}{fmt_money(con_avg_win):>9}{fmt_money(crazy_avg_win):>9}\n"
            msg += f"{'Avg Loss':<10}{fmt_money(agg_avg_loss):>9}{fmt_money(con_avg_loss):>9}{fmt_money(crazy_avg_loss):>9}\n"
            msg += "</pre>"

            # Winner
            pnls = [('AGG', agg_total), ('CON', con_total), ('CRAZY', crazy_total)]
            pnls.sort(key=lambda x: x[1], reverse=True)
            winner = pnls[0]
            if winner[1] > pnls[1][1]:
                msg += f"🏆 {winner[0]}: ${winner[1]:+,.0f}"
            else:
                msg += "🤝 Tied!"

            # Regime - SPY and Crypto
            spy_regime = shared.get('regime', 'N/A')
            crypto_regime = shared.get('crypto_regime', spy_regime)
            msg += f" | SPY: {spy_regime} | Crypto: {crypto_regime}"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            logger.exception(f"Error in cmd_status: {e}")
            await update.message.reply_text("Error al obtener status. Inténtalo de nuevo.")

    async def cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 positions for all portfolios."""
        try:
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v3.json"
            state = await async_read_json(v3_state_file)

            if state is None:
                await update.message.reply_text("V3 no ha iniciado aún")
                return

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
                    return f"<b>{portfolio_name}</b>: -\n\n"

                # First pass: calculate all P&Ls and categorize
                secured = []     # trailing stop guarantees profit
                protected = []   # at_breakeven=True (stop at entry price)
                winning = []     # pnl > 0 but not yet protected
                losing = []      # pnl < 0
                total_pnl = 0.0

                for pos in positions:
                    symbol = pos['symbol']
                    direction = pos['direction'].upper()
                    entry_price = float(pos.get('entry_price', 0))
                    current = float(live_prices.get(symbol, pos.get('current_price', entry_price)))
                    shares = float(pos.get('shares', 0))
                    entry_commission = float(pos.get('entry_commission', 0))
                    at_breakeven = pos.get('at_breakeven', False)
                    trailing_stop = pos.get('trailing_stop')
                    stop_loss = pos.get('stop_loss')

                    # Skip invalid positions
                    if entry_price <= 0:
                        continue

                    # Effective stop price (trailing if exists, else stop_loss)
                    effective_stop = trailing_stop if trailing_stop else stop_loss

                    # Calculate P&L (both net, after commission for consistency)
                    if direction == 'LONG':
                        gross_pnl = (current - entry_price) * shares
                    else:
                        gross_pnl = (entry_price - current) * shares

                    pnl = gross_pnl - entry_commission
                    total_pnl += pnl

                    # Calculate P&L if stopped out
                    pnl_at_stop = None
                    if effective_stop and effective_stop > 0:
                        if direction == 'LONG':
                            pnl_at_stop = (effective_stop - entry_price) * shares - entry_commission
                        else:
                            pnl_at_stop = (entry_price - effective_stop) * shares - entry_commission

                    # Calculate NET percentage (including commission impact)
                    position_value = entry_price * shares
                    pnl_pct = (pnl / position_value) * 100 if position_value > 0 else 0

                    # Time held
                    held_str = "0h"
                    entry_time = pos.get('entry_time')
                    if entry_time:
                        try:
                            entry_dt = datetime.fromisoformat(entry_time.replace('Z', '+00:00'))
                            hours = int((datetime.now() - entry_dt.replace(tzinfo=None)).total_seconds() // 3600)
                            held_str = f"{hours}h"
                        except (ValueError, AttributeError):
                            held_str = "?"

                    dir_str = "LONG" if direction == 'LONG' else "SHORT"
                    pos_data = {
                        'symbol': symbol,
                        'direction': dir_str,
                        'pnl': pnl,
                        'pnl_pct': pnl_pct,
                        'held': held_str,
                        'pnl_at_stop': pnl_at_stop  # P&L if stop triggers
                    }

                    # Categorize: Secured > Protected > Winning > Losing
                    # Check if trailing stop guarantees profit
                    is_secured = False
                    if trailing_stop and at_breakeven:
                        if direction == 'LONG' and trailing_stop > entry_price:
                            is_secured = True
                        elif direction == 'SHORT' and trailing_stop < entry_price:
                            is_secured = True

                    if is_secured:
                        secured.append(pos_data)   # Guaranteed profit if stopped
                    elif at_breakeven:
                        protected.append(pos_data)  # Stop at entry = "free ride"
                    elif pnl > 0:
                        winning.append(pos_data)
                    else:
                        losing.append(pos_data)

                # Format header with total
                pnl_emoji = "🟢" if total_pnl >= 0 else "🔴"
                msg = f"<b>{portfolio_name} ({len(positions)})</b> {pnl_emoji}${total_pnl:+,.0f}\n"

                def format_pos_line(p: dict, category: str = '') -> str:
                    sym = p['symbol'].ljust(10)
                    dir_s = p['direction'].ljust(5)
                    pnl_s = f"${p['pnl']:+.0f}".rjust(5)
                    pct_s = f"({p['pnl_pct']:+.1f}%)".rjust(8)
                    line = f"  {sym} {dir_s} {pnl_s} {pct_s}  {p['held']}"
                    # Show P&L at stop with appropriate label
                    pnl_at_stop = p.get('pnl_at_stop')
                    if pnl_at_stop is not None:
                        if category == 'secured':
                            line += f"  [min ${pnl_at_stop:+.0f}]"
                        elif category == 'protected':
                            line += f"  [stop ${pnl_at_stop:+.0f}]"
                        else:
                            line += f"  [stop ${pnl_at_stop:+.0f}]"
                    return line + "\n"

                # Output by category (best to worst)
                if secured:
                    msg += "💰 <i>Asegurado (profit garantizado):</i>\n<pre>"
                    for p in secured:
                        msg += format_pos_line(p, 'secured')
                    msg += "</pre>"

                if protected:
                    msg += "🛡️ <i>Protegido (stop@entry):</i>\n<pre>"
                    for p in protected:
                        msg += format_pos_line(p, 'protected')
                    msg += "</pre>"

                if winning:
                    msg += "🟢 <i>Ganando:</i>\n<pre>"
                    for p in winning:
                        msg += format_pos_line(p, 'winning')
                    msg += "</pre>"

                if losing:
                    msg += "🔴 <i>Perdiendo:</i>\n<pre>"
                    for p in losing:
                        msg += format_pos_line(p, 'losing')
                    msg += "</pre>"

                msg += "\n"
                return msg

            msg = "<b>📦 POSICIONES</b>\n\n"
            msg += format_positions(agg_positions, "AGGRESSIVE")
            msg += format_positions(con_positions, "CONSERVATIVE")
            msg += format_positions(crazy_positions, "CRAZY")

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            logger.exception(f"Error in cmd_positions: {e}")
            await update.message.reply_text("Error al obtener posiciones. Inténtalo de nuevo.")

    async def cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 trade history for all portfolios."""
        try:
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v3.json"
            state = await async_read_json(v3_state_file)

            if state is None:
                await update.message.reply_text("V3 no ha iniciado aún")
                return

            agg = state.get('aggressive', {})
            con = state.get('conservative', {})
            crazy = state.get('crazy', {})

            agg_trades = agg.get('trades_history', [])
            con_trades = con.get('trades_history', [])
            crazy_trades = crazy.get('trades_history', [])

            if not agg_trades and not con_trades and not crazy_trades:
                await update.message.reply_text("No hay trades en historial")
                return

            def format_summary(portfolio_data: dict, name: str, trades: list) -> str:
                total = portfolio_data.get('total_trades', 0)
                wins = portfolio_data.get('wins', 0)
                losses = portfolio_data.get('losses', 0)
                wr = portfolio_data.get('win_rate', 0)
                # Calculate realized P&L from closed trades only
                realized_pnl = sum(t.get('pnl', 0) for t in trades)

                emoji = "🟢" if realized_pnl >= 0 else "🔴"
                return f"<b>{name}</b>: {total}T | {wins}W/{losses}L | {wr:.0f}% | {emoji}${realized_pnl:+,.0f}\n"

            def format_trades(trades: list, max_trades: int = 8) -> str:
                if not trades:
                    return "  No trades yet\n"

                # Simplify exit reasons
                def short_exit(reason: str) -> str:
                    reason = reason.upper()
                    if 'TRAILING' in reason:
                        return 'TRAIL'
                    elif 'STOP_LOSS' in reason:
                        return 'STOP'
                    elif 'BREAKEVEN' in reason:
                        return 'BE'
                    elif 'EOD' in reason or 'MARKET_CLOSE' in reason or 'US_MARKET' in reason:
                        return 'EOD'
                    elif 'TARGET' in reason:
                        return 'TARGET'
                    else:
                        return reason[:6]

                msg = "<pre>"
                for trade in trades[-max_trades:]:
                    pnl = trade.get('pnl', 0)
                    pnl_pct = trade.get('pnl_pct', 0)
                    direction = "L" if trade['direction'].lower() == 'long' else "S"
                    exit_reason = short_exit(trade.get('exit_reason', ''))

                    # Format exit time
                    exit_time = trade.get('exit_time', '')
                    time_str = ""
                    if exit_time:
                        try:
                            et = datetime.fromisoformat(exit_time.replace('Z', '+00:00'))
                            time_str = et.strftime("%d/%m %H:%M")
                        except (ValueError, TypeError):
                            time_str = ""

                    emoji = "🟢" if pnl >= 0 else "🔴"
                    symbol = trade['symbol'].ljust(10)
                    pnl_str = f"${pnl:+.0f}".rjust(5)
                    pct_str = f"{pnl_pct:+.1f}%".rjust(6)

                    msg += f"{emoji}{symbol} {direction} {pnl_str} {pct_str} {exit_reason:<6} {time_str}\n"
                msg += "</pre>"
                return msg

            msg = "<b>📜 TRADES</b>\n\n"
            msg += format_summary(agg, "AGG", agg_trades)
            msg += format_trades(agg_trades)
            msg += "\n"
            msg += format_summary(con, "CON", con_trades)
            msg += format_trades(con_trades)
            msg += "\n"
            msg += format_summary(crazy, "CRAZY", crazy_trades)
            msg += format_trades(crazy_trades)

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            logger.exception(f"Error in cmd_trades: {e}")
            await update.message.reply_text("Error al obtener trades. Inténtalo de nuevo.")

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 real-time scanned signals grouped by market."""
        try:
            signals_file = Path(__file__).parent / "data" / "v3_signals.json"
            data = await async_read_json(signals_file)

            if data is None:
                await update.message.reply_text("V3 no ha escaneado aún. Espera al próximo ciclo.")
                return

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

            def get_market(symbol: str) -> str:
                """Classify symbol by market."""
                if symbol.endswith('-USD'):
                    return 'crypto'
                elif any(symbol.endswith(ext) for ext in ['.L', '.MC', '.PA', '.DE', '.MI', '.AS', '.SW']):
                    return 'europe'
                elif any(symbol.endswith(ext) for ext in ['.T', '.HK', '.SI', '.NS']):
                    return 'asia'
                else:
                    return 'us'

            def format_signal(s: dict) -> str:
                """Format a single signal with aligned columns."""
                score = s.get('score', 0)
                agg_ok = s.get('agg_ok', False)
                con_ok = s.get('con_ok', False)
                crazy_ok = s.get('crazy_ok', False)

                # Signal type based on score
                if score >= 40:
                    signal_type = "STRONG_LONG"
                elif score >= 15:
                    signal_type = "LONG"
                elif score <= -40:
                    signal_type = "STRONG_SHORT"
                elif score <= -15:
                    signal_type = "SHORT"
                else:
                    signal_type = "NEUTRAL"

                # Aligned columns: symbol(10) signal(12) score(4) flags
                symbol = s['symbol'].ljust(10)
                sig = signal_type.ljust(12)
                scr = f"{score:+.0f}".rjust(4)
                flags = f"{'✅' if agg_ok else '❌'}A {'✅' if con_ok else '❌'}C {'✅' if crazy_ok else '❌'}Z"

                return f"  {symbol} {sig} {scr}  {flags}\n"

            msg = "<b>📡 SEÑALES REAL-TIME</b>\n\n"
            msg += f"<b>Scan:</b>{age_str} | <b>Regime:</b> {regime}\n\n"

            if not signals:
                msg += "<i>No hay señales que cumplan criterios</i>"
            else:
                # Group signals by market
                markets = {'us': [], 'crypto': [], 'europe': [], 'asia': []}
                for s in signals:
                    market = get_market(s['symbol'])
                    markets[market].append(s)

                market_headers = {
                    'us': '🇺🇸 US',
                    'crypto': '₿ CRYPTO',
                    'europe': '🇪🇺 EUROPA',
                    'asia': '🌏 ASIA'
                }

                for market_key in ['us', 'crypto', 'europe', 'asia']:
                    market_signals = markets[market_key]
                    if market_signals:
                        msg += f"<b>{market_headers[market_key]}</b>\n<pre>"
                        for s in market_signals[:4]:  # Max 4 per market
                            msg += format_signal(s)
                        msg += "</pre>\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            logger.exception(f"Error in cmd_signals: {e}")
            await update.message.reply_text("Error al obtener señales. Inténtalo de nuevo.")

    async def cmd_regime(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get current market regime (global + sectors)."""
        try:
            # Check if regime detector is available
            if not REGIME_AVAILABLE:
                await update.message.reply_text(
                    "⚠️ Regime detector not available.\n"
                    "Install required dependencies or check logs for import errors."
                )
                return

            detector = MarketRegimeDetector()
            sector_detector = SectorRegimeDetector()

            # Global regime
            global_state = detector.get_full_regime()
            global_regime = global_state.trend_regime.value

            def get_emoji(regime_val: str) -> str:
                if regime_val == "BULL":
                    return "🟢"
                elif regime_val == "BEAR":
                    return "🔴"
                else:
                    return "🟡"

            msg = "<b>🌍 REGIME STATUS</b>\n\n"
            msg += f"<b>Global (SPY):</b> {global_regime}    VIX: {global_state.vix_level:.1f}\n\n"

            # Crypto (treated independently)
            msg += "<b>Crypto:</b>\n<pre>"
            try:
                crypto_regime, _ = sector_detector.get_sector_regime("BTC-USD")
                emoji = get_emoji(crypto_regime.value)
                msg += f"  {'BTC-USD':<16} {crypto_regime.value:<6} {emoji}\n"
            except Exception as e:
                logger.debug(f"Error getting crypto regime: {e}")
                msg += f"  {'BTC-USD':<16} {'N/A':<6} ⚪\n"
            msg += "</pre>\n"

            # Sector proxies (separate from crypto)
            sector_proxies = [
                ("SOXX", "Semiconductors"),
                ("XLF", "Financials"),
                ("GDX", "Gold Miners"),
                ("XBI", "Biotech"),
            ]

            msg += "<b>Sectors:</b>\n<pre>"
            for proxy, name in sector_proxies:
                try:
                    regime, _ = sector_detector.get_sector_regime(proxy)
                    emoji = get_emoji(regime.value)
                    msg += f"  {name:<16} {regime.value:<6} {emoji}\n"
                except Exception as e:
                    logger.debug(f"Error getting regime for {name}: {e}")
                    msg += f"  {name:<16} {'N/A':<6} ⚪\n"
            msg += "</pre>\n"

            msg += "<i>CON usa filtro de régimen sectorial</i>"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            logger.exception(f"Error in cmd_regime: {e}")
            await update.message.reply_text("Error al obtener régimen. Inténtalo de nuevo.")

    async def cmd_calendar(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show market calendar status for CONSERVATIVE portfolio."""
        try:
            cal = TradingCalendar()

            # Get current time in Munich and ET
            if PYTZ_AVAILABLE and MUNICH_TZ and ET_TZ:
                now_munich = datetime.now(MUNICH_TZ)
                now_et = datetime.now(ET_TZ)
            else:
                now_munich = datetime.now()
                now_et = datetime.now()

            # Helper to get next open time in Munich and countdown
            def get_next_open(market_code: str) -> tuple:
                """Returns (open_time_munich_str, countdown_str, day_str) for next market open."""
                if market_code == 'CRYPTO':
                    return ("24/7", "", "")
                mh = MARKET_HOURS.get(market_code)
                if not mh or not PYTZ_AVAILABLE:
                    return ("", "", "")

                market_tz = mh.timezone
                local_now = datetime.now(market_tz)
                today = local_now.date()

                # Open time today in market tz
                open_dt = datetime.combine(today, mh.open_time)
                open_dt = market_tz.localize(open_dt)

                # If market already opened today, next open is tomorrow
                if local_now.time() >= mh.open_time:
                    open_dt = open_dt + timedelta(days=1)

                # Skip weekends (Sat=5, Sun=6)
                while open_dt.weekday() >= 5:
                    open_dt = open_dt + timedelta(days=1)

                # Convert to Munich
                open_munich = open_dt.astimezone(MUNICH_TZ)

                # Calculate countdown
                delta = open_dt - local_now
                total_mins = int(delta.total_seconds() // 60)
                hours = total_mins // 60
                mins = total_mins % 60

                # Day indicator
                days_until = (open_dt.date() - local_now.date()).days
                if days_until == 0:
                    day_str = ""
                elif days_until == 1:
                    day_str = "mañana"
                else:
                    day_str = open_dt.strftime("%a")

                if hours >= 24:
                    days = hours // 24
                    hours = hours % 24
                    countdown = f"en {days}d {hours}h"
                elif hours > 0:
                    countdown = f"en {hours}h {mins:02d}m"
                else:
                    countdown = f"en {mins}m"

                return (open_munich.strftime("%H:%M"), countdown, day_str)

            # Header
            msg = "<b>📅 CALENDAR (CON)</b>\n\n"
            msg += f"🕐 {now_munich.strftime('%a %b %d, %H:%M')} Munich\n\n"

            # Markets info
            markets_info = [
                ('Crypto', 'BTC-USD', 'CRYPTO'),
                ('US Stocks', 'AAPL', 'US'),
                ('Europe', 'BNP.PA', 'EU'),
                ('UK', 'BA.L', 'UK'),
                ('Asia/JP', '9984.T', 'JP'),
            ]

            open_markets = []
            closed_markets = []

            for name, symbol, market_code in markets_info:
                is_open = cal.is_market_open(symbol)
                if is_open:
                    open_markets.append(name)
                else:
                    open_time, countdown, day_str = get_next_open(market_code)
                    closed_markets.append((name, open_time, countdown, day_str))

            # Open markets
            msg += "<b>AHORA ABIERTO</b>\n"
            if open_markets:
                for market in open_markets:
                    msg += f"  🟢 {market}\n"
            else:
                msg += "  <i>Ninguno</i>\n"
            msg += "\n"

            # Next opens
            if closed_markets:
                msg += "<b>PRÓXIMAS APERTURAS</b>\n<pre>"
                for name, open_time, countdown, day_str in closed_markets:
                    day_info = f" {day_str}" if day_str else ""
                    msg += f"  {name:<10} → {open_time}{day_info} ({countdown})\n"
                msg += "</pre>\n"

            # Events
            msg += "<b>EVENTOS</b>\n"
            events = []

            if cal.is_fomc_day():
                events.append("🔴 FOMC - NO TRADING")

            if cal.is_cpi_day():
                if now_et.hour < 10:
                    events.append("⚠️ CPI 08:30 ET - esperar 10:00")
                else:
                    events.append("✅ CPI publicado")

            if cal.is_nfp_day():
                if now_et.hour < 10:
                    events.append("⚠️ NFP 08:30 ET - esperar 10:00")
                else:
                    events.append("✅ NFP publicado")

            # Upcoming FOMC
            for fomc in FOMC_DATES:
                days_until = (fomc.date() - now_munich.date()).days
                if 0 < days_until <= 7:
                    events.append(f"📌 FOMC en {days_until} días ({fomc.strftime('%b %d')})")
                    break

            if not events:
                events.append("✅ Sin restricciones hoy")

            for event in events:
                msg += f"  {event}\n"

            # Mode
            if cal.is_fomc_day():
                mode = "🔴 BLOCKED"
            elif (cal.is_cpi_day() or cal.is_nfp_day()) and now_et.hour < 10:
                mode = "🟡 RESTRICTED"
            else:
                mode = "🟢 NORMAL"

            msg += f"\nMode: {mode}"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            logger.exception(f"Error in cmd_calendar: {e}")
            await update.message.reply_text("Error al obtener calendario. Inténtalo de nuevo.")


def main():
    print("=" * 50)
    print("TELEGRAM BOT V3")
    print("=" * 50)
    bot = TradingTelegramBot()
    bot.start()


if __name__ == "__main__":
    main()
