#!/usr/bin/env python3
"""
Telegram Bot Daemon - V3 Triple Portfolio Commands
"""

import asyncio
import json
import logging
import os
import sys
from datetime import datetime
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
        except filelock.Timeout if FILE_LOCK_AVAILABLE else Exception:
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

            # Calculate unrealized P&L with live prices (correctly handling shorts)
            # Returns GROSS P&L (before commissions) for clarity in display
            def calc_unrealized_pnl(positions):
                gross_pnl = 0.0
                total_commission = 0.0
                for pos in positions:
                    current = live_prices.get(pos['symbol'], pos['current_price'])
                    entry = pos['entry_price']
                    shares = pos['shares']
                    commission = pos.get('entry_commission', 0)
                    total_commission += commission
                    if pos['direction'] == 'long':
                        gross_pnl += (current - entry) * shares
                    else:  # short
                        gross_pnl += (entry - current) * shares
                return gross_pnl, total_commission

            # Calculate realized P&L from trades history
            def calc_realized_pnl(trades):
                return sum(t.get('pnl', 0) for t in trades)

            agg_unrealized, agg_open_comm = calc_unrealized_pnl(agg.get('position_details', []))
            con_unrealized, con_open_comm = calc_unrealized_pnl(con.get('position_details', []))
            crazy_unrealized, crazy_open_comm = calc_unrealized_pnl(crazy.get('position_details', []))

            agg_realized = calc_realized_pnl(agg.get('trades_history', []))
            con_realized = calc_realized_pnl(con.get('trades_history', []))
            crazy_realized = calc_realized_pnl(crazy.get('trades_history', []))

            # Total P&L = realized + unrealized (gross) - commissions
            agg_total = agg_realized + agg_unrealized - agg_open_comm
            con_total = con_realized + con_unrealized - con_open_comm
            crazy_total = crazy_realized + crazy_unrealized - crazy_open_comm

            # Cash from state
            agg_cash = agg.get('cash', 10000)
            con_cash = con.get('cash', 10000)
            crazy_cash = crazy.get('cash', 10000)

            # Equity
            agg_equity = 10000 + agg_total
            con_equity = 10000 + con_total
            crazy_equity = 10000 + crazy_total

            # Format comparison
            msg = "<b>📊 V3 TRIPLE PORTFOLIO</b>\n\n"
            msg += "<pre>"
            msg += f"{'Metric':<10} {'AGG':>8} {'CON':>8} {'CRAZY':>8}\n"
            msg += f"{'─'*36}\n"
            msg += f"{'Equity':<10} ${agg_equity:>6,.0f} ${con_equity:>6,.0f} ${crazy_equity:>6,.0f}\n"
            msg += f"{'Cash':<10} ${agg_cash:>6,.0f} ${con_cash:>6,.0f} ${crazy_cash:>6,.0f}\n"
            msg += f"{'─'*36}\n"
            msg += f"{'Realized':<10} ${agg_realized:>+6,.0f} ${con_realized:>+6,.0f} ${crazy_realized:>+6,.0f}\n"
            msg += f"{'Unrealzd':<10} ${agg_unrealized:>+6,.0f} ${con_unrealized:>+6,.0f} ${crazy_unrealized:>+6,.0f}\n"
            msg += f"{'Comms':<10} ${-agg_open_comm:>+6,.0f} ${-con_open_comm:>+6,.0f} ${-crazy_open_comm:>+6,.0f}\n"
            msg += f"{'Total':<10} ${agg_total:>+6,.0f} ${con_total:>+6,.0f} ${crazy_total:>+6,.0f}\n"
            msg += f"{'─'*36}\n"
            msg += f"{'Trades':<10} {agg.get('total_trades', 0):>8} {con.get('total_trades', 0):>8} {crazy.get('total_trades', 0):>8}\n"
            msg += f"{'Wins':<10} {agg.get('wins', 0):>8} {con.get('wins', 0):>8} {crazy.get('wins', 0):>8}\n"
            msg += f"{'Win %':<10} {agg.get('win_rate', 0):>7.0f}% {con.get('win_rate', 0):>7.0f}% {crazy.get('win_rate', 0):>7.0f}%\n"
            msg += f"{'Pos':<10} {agg.get('open_positions', 0):>8} {con.get('open_positions', 0):>8} {crazy.get('open_positions', 0):>8}\n"
            msg += "</pre>\n"

            # Winner
            pnls = [('AGG', agg_total), ('CON', con_total), ('CRAZY', crazy_total)]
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
                    return f"<b>{portfolio_name}</b>: -\n"

                msg = f"<b>{portfolio_name} ({len(positions)})</b>\n"
                total_pnl = 0.0

                for pos in positions:
                    symbol = pos['symbol']
                    direction = pos['direction'].upper()
                    entry_price = float(pos.get('entry_price', 0))
                    current = float(live_prices.get(symbol, pos.get('current_price', entry_price)))
                    shares = float(pos.get('shares', 0))
                    stop_loss = float(pos.get('stop_loss', 0))
                    entry_commission = float(pos.get('entry_commission', 0))

                    # Skip invalid positions (avoid division by zero)
                    if entry_price <= 0:
                        logger.warning(f"Skipping position {symbol} with invalid entry_price")
                        continue

                    # Calculate P&L with live price
                    if direction == 'LONG':
                        gross_pnl = (current - entry_price) * shares
                        pnl_pct = ((current - entry_price) / entry_price) * 100
                    else:
                        gross_pnl = (entry_price - current) * shares
                        pnl_pct = ((entry_price - current) / entry_price) * 100

                    pnl = gross_pnl - entry_commission
                    total_pnl += pnl

                    # Status emoji (with division by zero protection)
                    stop_at_entry = abs(stop_loss - entry_price) / entry_price < 0.005 if entry_price > 0 else False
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
                        try:
                            entry_dt = datetime.fromisoformat(entry_time.replace('Z', '+00:00'))
                            hours = int((datetime.now() - entry_dt.replace(tzinfo=None)).total_seconds() // 3600)
                            held_str = f"{hours}h"
                        except (ValueError, AttributeError):
                            held_str = "?"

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

            def format_summary(portfolio_data: dict, name: str) -> str:
                total = portfolio_data.get('total_trades', 0)
                wins = portfolio_data.get('wins', 0)
                losses = portfolio_data.get('losses', 0)
                wr = portfolio_data.get('win_rate', 0)
                pnl = portfolio_data.get('total_pnl', 0)

                emoji = "🟢" if pnl >= 0 else "🔴"
                return f"<b>{name}</b>: {total}T | {wins}W/{losses}L | {wr:.0f}% | {emoji}${pnl:+,.0f}\n"

            def format_trades(trades: list, max_trades: int = 8) -> str:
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
            logger.exception(f"Error in cmd_trades: {e}")
            await update.message.reply_text("Error al obtener trades. Inténtalo de nuevo.")

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V3 real-time scanned signals."""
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

            # Key sector proxies
            sector_proxies = [
                ("SOXX", "Semiconductors"),
                ("BTC-USD", "Crypto"),
                ("XLF", "Financials"),
                ("GDX", "Gold Miners"),
            ]

            msg = "<b>🌍 REGIME STATUS</b>\n\n"
            msg += f"<b>Global (SPY):</b> {global_regime}\n"
            msg += f"VIX: {global_state.vix_level:.1f}\n\n"

            msg += "<b>Sectors:</b>\n"
            for proxy, name in sector_proxies:
                try:
                    regime, _ = sector_detector.get_sector_regime(proxy)
                    emoji = "🟢" if regime.value == "BULL" else "🔴" if regime.value == "BEAR" else "🟡"
                    msg += f"{emoji} {name}: {regime.value}\n"
                except Exception as e:
                    logger.debug(f"Error getting regime for {name}: {e}")
                    msg += f"⚪ {name}: N/A\n"

            msg += "\n<i>CON portfolio uses sector regime filter</i>"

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

            # Header with Munich time
            msg = "<b>📅 CALENDAR STATUS (CON)</b>\n"
            msg += "━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            msg += f"🕐 {now_munich.strftime('%a %b %d, %H:%M')} Munich\n"
            msg += f"   ({now_et.strftime('%H:%M')} ET)\n\n"

            # Helper to convert market hours to Munich time
            def get_hours_in_munich(market_code: str) -> str:
                """Convert market hours to Munich timezone."""
                if market_code == 'CRYPTO':
                    return "24/7"
                mh = MARKET_HOURS.get(market_code)
                if not mh or not PYTZ_AVAILABLE:
                    return ""

                # Create datetime for open/close in market timezone
                today = now_munich.date()
                market_tz = mh.timezone

                # Open time in market tz -> Munich
                open_dt = datetime.combine(today, mh.open_time)
                open_dt = market_tz.localize(open_dt)
                open_munich = open_dt.astimezone(MUNICH_TZ)

                # Close time in market tz -> Munich
                close_dt = datetime.combine(today, mh.close_time)
                close_dt = market_tz.localize(close_dt)
                close_munich = close_dt.astimezone(MUNICH_TZ)

                return f"{open_munich.strftime('%H:%M')}-{close_munich.strftime('%H:%M')}"

            # Market status
            msg += "<b>MARKETS</b> <i>(Munich time)</i>\n"

            markets_info = [
                ('Crypto', 'BTC-USD', 'CRYPTO'),
                ('US Stocks', 'AAPL', 'US'),
                ('Europe', 'BNP.PA', 'EU'),
                ('UK', 'BA.L', 'UK'),
                ('Asia/JP', '9984.T', 'JP'),
            ]

            scanning = []
            skipping = []

            for name, symbol, market_code in markets_info:
                is_open = cal.is_market_open(symbol)

                if is_open:
                    emoji = "🟢"
                    status_text = "OPEN"
                    scanning.append(name)
                else:
                    # Check if in lunch break
                    if market_code in ['JP', 'SG', 'HK'] and PYTZ_AVAILABLE:
                        mh = MARKET_HOURS.get(market_code)
                        if mh and mh.lunch_start and mh.lunch_end:
                            local_now = datetime.now(mh.timezone)
                            if mh.lunch_start <= local_now.time() < mh.lunch_end:
                                emoji = "🟡"
                                status_text = "LUNCH"
                                skipping.append(f"{name} (lunch)")
                                hours_munich = get_hours_in_munich(market_code)
                                msg += f"├─ {emoji} {name:<10} {status_text} ({hours_munich})\n"
                                continue

                    emoji = "🔴"
                    status_text = "CLOSED"
                    skipping.append(name)

                # Add hours info in Munich time
                hours_munich = get_hours_in_munich(market_code)
                if hours_munich and hours_munich != "24/7":
                    msg += f"├─ {emoji} {name:<10} {status_text} ({hours_munich})\n"
                else:
                    msg += f"├─ {emoji} {name:<10} {status_text}\n"

            msg += "\n"

            # Economic events today
            msg += "<b>EVENTS TODAY</b>\n"
            events_today = []

            if cal.is_fomc_day():
                events_today.append("🔴 FOMC - NO TRADING")

            if cal.is_cpi_day():
                if now_et.hour < 10:
                    events_today.append(f"⚠️ CPI 08:30 ET - WAIT until 10:00")
                else:
                    events_today.append("✅ CPI released")

            if cal.is_nfp_day():
                if now_et.hour < 10:
                    events_today.append(f"⚠️ NFP 08:30 ET - WAIT until 10:00")
                else:
                    events_today.append("✅ NFP released")

            # Check upcoming FOMC in next 7 days
            upcoming_fomc = None
            for fomc in FOMC_DATES:
                days_until = (fomc.date() - now_munich.date()).days
                if 0 < days_until <= 7:
                    upcoming_fomc = (fomc, days_until)
                    break

            if upcoming_fomc:
                events_today.append(f"📌 FOMC in {upcoming_fomc[1]} days ({upcoming_fomc[0].strftime('%b %d')})")

            if not events_today:
                events_today.append("✅ No restrictions")

            for event in events_today:
                msg += f"├─ {event}\n"

            msg += "\n"

            # CON Status
            msg += "<b>CON STATUS</b>\n"

            # Determine mode
            if cal.is_fomc_day():
                mode = "🔴 BLOCKED (FOMC)"
            elif (cal.is_cpi_day() or cal.is_nfp_day()) and now_et.hour < 10:
                mode = "🟡 RESTRICTED (macro wait)"
            else:
                mode = "🟢 NORMAL"

            if scanning:
                msg += f"├─ Scanning: {', '.join(scanning)}\n"
            if skipping:
                msg += f"├─ Skipping: {', '.join(skipping)}\n"
            msg += f"└─ Mode: {mode}\n"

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
