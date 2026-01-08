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

# V2 imports
try:
    from src.regime.market_regime import MarketRegimeDetector
    from src.data.alternative_data import AlternativeData
    from src.monitoring.strategy_monitor import StrategyMonitor
    V2_AVAILABLE = True
except ImportError:
    V2_AVAILABLE = False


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
        app.add_handler(CommandHandler("statusv2", self.cmd_statusv2))
        app.add_handler(CommandHandler("regime", self.cmd_regime))
        app.add_handler(CommandHandler("pnlv2", self.cmd_pnlv2))
        app.add_handler(CommandHandler("positionsv2", self.cmd_positionsv2))
        app.add_handler(CommandHandler("tradesv2", self.cmd_tradesv2))
        # New commands
        app.add_handler(CommandHandler("compare", self.cmd_compare))
        app.add_handler(CommandHandler("alerts", self.cmd_alerts))
        print("Telegram bot polling...")
        app.run_polling(drop_pending_updates=True)

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        msg = (
            "<b>🤖 Trading Bot</b>\n\n"
            "<b>⚡ Quick:</b>\n"
            "/compare - Comparar V1 vs V2\n\n"
            "<b>📊 V1 Commands:</b>\n"
            "/status - Estado completo V1\n"
            "/pnl - P&L detallado\n"
            "/positions - Posiciones abiertas\n"
            "/trades - Historial trades\n"
            "/signals - Señales activas\n\n"
            "<b>🚀 V2 Commands:</b>\n"
            "/statusv2 - Estado Tradebot 2.0\n"
            "/pnlv2 - P&L detallado V2\n"
            "/positionsv2 - Posiciones V2\n"
            "/tradesv2 - Historial trades V2\n"
            "/regime - Régimen de mercado\n\n"
            "<b>🔔 Alerts:</b>\n"
            "/alerts - Config alertas"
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

            # Calculate equity properly (different for long vs short)
            equity = state['cash']
            for pos in positions:
                current = live_prices.get(pos.symbol, pos.current_price)
                if pos.direction == 'long':
                    equity += pos.shares * current
                else:
                    # Short: entry_value + unrealized_pnl
                    entry_value = pos.shares * pos.entry_price
                    unrealized = (pos.entry_price - current) * pos.shares
                    equity += entry_value + unrealized

            msg = "<b>📊 STATUS</b>\n\n"
            msg += f"💰 Capital: ${equity:,.2f}\n"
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
            positions = self.portfolio.get_open_positions()
            trades = self.portfolio.get_trade_history(limit=100)

            # Calculate unrealized P&L
            symbols = [p.symbol for p in positions]
            live_prices = fetch_live_prices(symbols)
            unrealized_pnl = 0.0
            for pos in positions:
                current = live_prices.get(pos.symbol, pos.current_price)
                if pos.direction == 'long':
                    unrealized_pnl += (current - pos.entry_price) * pos.shares
                else:
                    unrealized_pnl += (pos.entry_price - current) * pos.shares

            realized_pnl = state['total_pnl']
            total_pnl = realized_pnl + unrealized_pnl
            total_pct = (total_pnl / state['initial_capital']) * 100

            msg = "<b>💰 [V1] P&L</b>\n\n"
            msg += f"📈 Realized: ${realized_pnl:+,.2f}\n"
            msg += f"📊 Unrealized: ${unrealized_pnl:+,.2f}\n"
            pnl_emoji = "🟢" if total_pnl >= 0 else "🔴"
            msg += f"{pnl_emoji} <b>Total: ${total_pnl:+,.2f} ({total_pct:+.2f}%)</b>\n\n"

            msg += f"🔄 Trades: {state['trade_count']}\n"
            msg += f"✅ Wins: {state['win_count']}\n"
            losses = state['trade_count'] - state['win_count']
            msg += f"❌ Losses: {losses}\n"

            if state['trade_count'] > 0:
                wr = (state['win_count'] / state['trade_count']) * 100
                msg += f"📊 Win Rate: {wr:.1f}%\n"

            if stats and stats.profit_factor > 0:
                msg += f"📈 Profit Factor: {stats.profit_factor:.2f}\n"

            # Calculate additional stats from trade history
            if trades:
                pnls = [t.get('pnl', 0) for t in trades]
                wins = [p for p in pnls if p > 0]
                losses_pnl = [p for p in pnls if p < 0]

                if wins:
                    msg += f"\n<b>📊 Stats</b>\n"
                    msg += f"  Avg Win: ${sum(wins)/len(wins):,.2f}\n"
                if losses_pnl:
                    msg += f"  Avg Loss: ${sum(losses_pnl)/len(losses_pnl):,.2f}\n"
                if pnls:
                    msg += f"  Best: ${max(pnls):+,.2f}\n"
                    msg += f"  Worst: ${min(pnls):+,.2f}\n"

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

            msg = "<b>📦 [V1] POSICIONES</b>\n\n"
            total_pnl = 0.0
            BREAKEVEN_PCT = 1.85  # Breakeven threshold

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

                # Check if profit passed breakeven threshold (eligible for BE)
                profit_above_be = pnl_pct >= BREAKEVEN_PCT

                # Get trailing stop and target from V1 position data
                trailing_stop = getattr(pos, 'trailing_stop', 0) or pos.stop_loss
                is_trailing = getattr(pos, 'trailing_active', False)
                target = getattr(pos, 'target', 0)

                # Check if stop is at breakeven (within 0.5% of entry)
                stop_at_entry = abs(trailing_stop - pos.entry_price) / pos.entry_price < 0.005

                # Calculate time held
                held_str = ""
                if hasattr(pos, 'entry_time') and pos.entry_time:
                    from datetime import datetime
                    now = datetime.now()
                    duration = now - pos.entry_time
                    hours = int(duration.total_seconds() // 3600)
                    minutes = int((duration.total_seconds() % 3600) // 60)
                    held_str = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"

                total_pnl += pnl
                emoji = "🟢" if pnl >= 0 else "🔴"
                dir_emoji = "📈" if direction == 'LONG' else "📉"

                # Status badges - what state is the position in?
                # 🔒 = trailing (stop above entry, profit locked)
                # ✅ = stop at breakeven (stop = entry)
                # ⚡ = profit > 1.85% but stop not moved yet (should be at BE!)
                # (none) = normal, still at risk
                status_badges = ""
                if is_trailing:
                    status_badges = "🔒"  # Trailing - profit locked
                elif stop_at_entry:
                    status_badges = "✅"  # Stop at breakeven
                elif profit_above_be:
                    status_badges = "⚡"  # Profit OK but stop not moved!

                msg += f"{emoji} <b>{pos.symbol}</b> {dir_emoji} {status_badges}\n"
                msg += f"   Entry: ${pos.entry_price:.4f}\n"
                msg += f"   Current: ${current:.4f}\n"
                msg += f"   P&L: ${pnl:+,.2f} ({pnl_pct:+.2f}%)\n"

                # Stop loss with indicator
                if is_trailing:
                    msg += f"   🔒 Trail: ${trailing_stop:.4f}\n"
                elif stop_at_entry:
                    msg += f"   ✅ BE: ${trailing_stop:.4f}\n"
                elif profit_above_be:
                    msg += f"   ⚠️ Stop: ${pos.stop_loss:.4f} (debería ser BE!)\n"
                else:
                    msg += f"   🛑 Stop: ${pos.stop_loss:.4f}\n"

                # Target (Take Profit)
                if target > 0:
                    msg += f"   🎯 Target: ${target:.4f}\n"

                msg += f"   Shares: {pos.shares:.2f}\n"
                if hasattr(pos, 'entry_time') and pos.entry_time:
                    entry_dt_str = pos.entry_time.strftime("%d/%m %H:%M")
                    msg += f"   ⏱️ {entry_dt_str} ({held_str})\n"
                msg += "\n"

            msg += f"<b>🎯 Total Unrealized: ${total_pnl:+,.2f}</b>"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            from datetime import datetime
            trades = self.portfolio.get_trade_history(limit=10)

            if not trades:
                await update.message.reply_text("No hay trades en historial")
                return

            msg = "<b>📜 TRADES</b>\n\n"
            for t in trades[:10]:
                # Trades are dicts
                pnl = t.get('pnl', 0)
                pnl_pct = t.get('pnl_percent', 0)
                direction = t.get('direction', 'long').upper()
                entry_time = t.get('entry_time')
                exit_time = t.get('exit_time')

                emoji = "🟢" if pnl > 0 else "🔴"

                # Calculate duration
                duration_str = ""
                exit_dt_str = ""
                if entry_time and exit_time:
                    try:
                        entry_dt = datetime.fromisoformat(entry_time)
                        exit_dt = datetime.fromisoformat(exit_time)
                        duration = exit_dt - entry_dt
                        hours = int(duration.total_seconds() // 3600)
                        minutes = int((duration.total_seconds() % 3600) // 60)
                        duration_str = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"
                        exit_dt_str = exit_dt.strftime("%d/%m %H:%M")
                    except (ValueError, TypeError):
                        pass

                msg += f"{emoji} <b>{t['symbol']}</b> ({direction})\n"
                msg += f"   P&L: ${pnl:+,.2f} ({pnl_pct:+.1f}%)\n"
                if exit_dt_str:
                    msg += f"   ⏱️ Closed: {exit_dt_str}"
                    if duration_str:
                        msg += f" (held {duration_str})"
                    msg += "\n"
                msg += "\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            # Get ALL recent signals (not just 'new' status)
            from datetime import datetime, timedelta
            import sqlite3

            db_path = Path(__file__).parent / "data" / "signals.db"
            with sqlite3.connect(db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM signals
                    WHERE ABS(score) >= 40
                    AND entry_quality IN ('EXCELLENT', 'GOOD')
                    AND timestamp >= ?
                    ORDER BY timestamp DESC
                """, ((datetime.now() - timedelta(hours=2)).isoformat(),)).fetchall()
                signals = [dict(row) for row in rows]

            if not signals:
                await update.message.reply_text("No hay senales recientes (ultimas 2h)")
                return

            # Deduplicate by symbol - keep most recent signal per symbol
            best_signals = {}
            for s in signals:
                symbol = s.get('symbol')
                if symbol not in best_signals:
                    best_signals[symbol] = s

            msg = "<b>📡 SENALES (2h)</b>\n\n"
            for s in list(best_signals.values())[:8]:
                score = s.get('score', 0)
                direction = "LONG" if score > 0 else "SHORT"
                quality = s.get('entry_quality', 'N/A')
                status = s.get('status', 'new')
                quality_emoji = "⭐" if quality == 'EXCELLENT' else "✅" if quality == 'GOOD' else "⚪"

                # Age calculation
                age = ""
                try:
                    ts = datetime.fromisoformat(s.get('timestamp', ''))
                    age_mins = (datetime.now() - ts).total_seconds() / 60
                    age = f"({age_mins:.0f}m)"
                except Exception:
                    pass

                status_emoji = "" if status == 'new' else f" [{status}]"
                msg += f"{quality_emoji} <b>{s['symbol']}</b>: {direction} ({score:+.0f}){status_emoji}\n"
                msg += f"   ${s.get('price', 0):.2f} | {quality} {age}\n\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_statusv2(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get Tradebot 2.0 status - same format as V1 with regime info"""
        try:
            if not V2_AVAILABLE:
                await update.message.reply_text("V2 modules not available")
                return

            # Get regime
            regime_detector = MarketRegimeDetector()
            regime = regime_detector.get_full_regime()

            # Get sentiment
            alt_data = AlternativeData()
            crypto_fg, crypto_level = alt_data.get_crypto_fear_greed()
            sentiment = alt_data.get_full_sentiment()

            # Try to read v2 state file if exists
            v2_state_file = Path(__file__).parent / "data" / "paper_trading_v2.json"
            v2_data = {}
            v2_equity = 10000.0
            v2_cash = 10000.0
            v2_pnl = 0.0
            v2_positions = 0
            v2_trades = 0
            v2_commissions = 0.0
            v2_max_dd = 0.0
            position_details = []
            trades_history = []

            if v2_state_file.exists():
                import json
                with open(v2_state_file) as f:
                    v2_data = json.load(f)
                    v2_equity = v2_data.get('equity', 10000)
                    v2_cash = v2_data.get('cash', 10000)
                    v2_pnl = v2_data.get('total_pnl', 0)
                    v2_positions = v2_data.get('positions', 0)
                    v2_trades = v2_data.get('total_trades', 0)
                    v2_commissions = v2_data.get('total_commissions', 0)
                    v2_max_dd = v2_data.get('max_drawdown', 0)
                    position_details = v2_data.get('position_details', [])
                    trades_history = v2_data.get('trades_history', [])

            # Calculate unrealized P&L from positions
            unrealized_pnl = sum(p.get('pnl', 0) for p in position_details)
            # Realized P&L = sum of closed trade P&Ls from trades_history
            realized_pnl = sum(t.get('pnl', 0) for t in trades_history)

            # Same format as V1
            msg = "<b>📊 [V2] STATUS</b>\n\n"
            msg += f"💰 Capital: ${v2_equity:,.2f}\n"
            msg += f"💵 Cash: ${v2_cash:,.2f}\n"
            msg += f"📈 Realized: ${realized_pnl:+,.2f}\n"
            msg += f"📊 Unrealized: ${unrealized_pnl:+,.2f}\n"
            msg += f"🎯 Total P&L: ${v2_pnl:+,.2f}\n"
            msg += f"📉 Drawdown: {v2_max_dd:.2f}%\n"
            msg += f"🔄 Trades: {v2_trades}\n"
            msg += f"💸 Commissions: -${v2_commissions:,.2f}\n"

            # Positions with unrealized P&L (same format as V1)
            if position_details:
                msg += f"\n<b>📦 POSITIONS ({len(position_details)})</b>\n"
                for pos in position_details:
                    pnl = pos.get('pnl', 0)
                    emoji = "🟢" if pnl >= 0 else "🔴"
                    dir_emoji = "📈" if pos['direction'] == 'long' else "📉"
                    msg += f"{emoji} {pos['symbol']} {dir_emoji} ${pnl:+,.2f}\n"

            # Market Regime (V2 extra info)
            msg += f"\n<b>🌍 Market Regime</b>\n"
            regime_emoji = "🟢" if regime.trend_regime.value == "BULL" else "🔴" if regime.trend_regime.value == "BEAR" else "🟡"
            msg += f"{regime_emoji} Trend: {regime.trend_regime.value}\n"
            vol_emoji = "🟢" if regime.volatility_regime.value in ["LOW", "NORMAL"] else "🟡" if regime.volatility_regime.value == "HIGH" else "🔴"
            msg += f"{vol_emoji} Volatility: {regime.volatility_regime.value}\n"
            trade_emoji = "✅" if regime.should_trade else "❌"
            msg += f"{trade_emoji} Trade: {regime.should_trade}\n"

            # Sentiment (V2 extra info)
            msg += f"\n<b>💭 Sentiment</b>\n"
            msg += f"📊 Stock F&G: {sentiment.fear_greed_value} ({sentiment.fear_greed_label.value})\n"
            msg += f"₿ Crypto F&G: {crypto_fg} ({crypto_level.value})\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_regime(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get market regime details"""
        try:
            if not V2_AVAILABLE:
                await update.message.reply_text("V2 modules not available")
                return

            regime_detector = MarketRegimeDetector()
            regime = regime_detector.get_full_regime()

            msg = "<b>MARKET REGIME</b>\n\n"

            # Trend
            if regime.trend_regime.value == "BULL":
                msg += "🟢 <b>BULL MARKET</b>\n"
            elif regime.trend_regime.value == "BEAR":
                msg += "🔴 <b>BEAR MARKET</b>\n"
            else:
                msg += "🟡 <b>SIDEWAYS</b>\n"

            msg += f"\n<b>SPY Analysis</b>\n"
            msg += f"  Above SMA50: {'✅' if regime.spy_above_sma50 else '❌'}\n"
            msg += f"  Above SMA200: {'✅' if regime.spy_above_sma200 else '❌'}\n"
            msg += f"  SMA50 > SMA200: {'✅' if regime.sma50_above_sma200 else '❌'}\n"

            msg += f"\n<b>Volatility</b>\n"
            msg += f"  Regime: {regime.volatility_regime.value}\n"
            msg += f"  VIX: {regime.vix_level:.1f}\n"

            msg += f"\n<b>Trading</b>\n"
            msg += f"  Should Trade: {'✅ YES' if regime.should_trade else '❌ NO'}\n"
            msg += f"  Directions: {', '.join(regime.allowed_directions)}\n"
            msg += f"  Size Mult: {regime.position_size_multiplier:.0%}\n"

            if regime.reason:
                msg += f"\n<b>Reason:</b> {regime.reason}"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_pnlv2(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get V2 P&L details - same format as V1"""
        try:
            import json
            v2_state_file = Path(__file__).parent / "data" / "paper_trading_v2.json"

            if not v2_state_file.exists():
                await update.message.reply_text("V2 no ha iniciado aún")
                return

            with open(v2_state_file) as f:
                state = json.load(f)

            initial = 10000  # Initial capital
            total_pnl = state.get('total_pnl', 0)
            pnl_pct = state.get('pnl_pct', 0)
            total_trades = state.get('total_trades', 0)
            wins = state.get('wins', 0)
            losses = state.get('losses', 0)
            win_rate = state.get('win_rate', 0)
            commissions = state.get('total_commissions', 0)
            position_details = state.get('position_details', [])
            trades_history = state.get('trades_history', [])

            # Calculate unrealized P&L from positions
            unrealized_pnl = sum(p.get('pnl', 0) for p in position_details)
            # Realized P&L = sum of closed trade P&Ls from trades_history
            realized_pnl = sum(t.get('pnl', 0) for t in trades_history)

            # Same format as V1
            msg = "<b>💰 [V2] P&L</b>\n\n"
            msg += f"📈 Realized: ${realized_pnl:+,.2f}\n"
            msg += f"📊 Unrealized: ${unrealized_pnl:+,.2f}\n"
            pnl_emoji = "🟢" if total_pnl >= 0 else "🔴"
            msg += f"{pnl_emoji} <b>Total: ${total_pnl:+,.2f} ({pnl_pct:+.2f}%)</b>\n\n"

            msg += f"🔄 Trades: {total_trades}\n"
            msg += f"✅ Wins: {wins}\n"
            msg += f"❌ Losses: {losses}\n"

            if total_trades > 0:
                msg += f"📊 Win Rate: {win_rate:.1f}%\n"

            msg += f"💸 Commissions: -${commissions:,.2f}\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_positionsv2(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get V2 positions - same format as V1"""
        try:
            import json
            v2_state_file = Path(__file__).parent / "data" / "paper_trading_v2.json"

            if not v2_state_file.exists():
                await update.message.reply_text("V2 no ha iniciado aún")
                return

            with open(v2_state_file) as f:
                state = json.load(f)

            position_details = state.get('position_details', [])

            if not position_details:
                await update.message.reply_text("No hay posiciones V2 abiertas")
                return

            # Same format as V1
            msg = f"<b>📦 [V2] POSICIONES</b>\n\n"
            total_pnl = 0.0

            BREAKEVEN_PCT = 1.85  # Breakeven threshold

            for pos in position_details:
                symbol = pos['symbol']
                direction = pos['direction'].upper()
                entry_price = pos['entry_price']
                current = pos['current_price']
                shares = pos['shares']
                stop_loss = pos['stop_loss']
                target = pos.get('target', 0)
                pnl = pos.get('pnl', 0)
                entry_time = pos.get('entry_time')

                # Calculate P&L percentage
                if direction == 'LONG':
                    pnl_pct = ((current - entry_price) / entry_price) * 100
                else:
                    pnl_pct = ((entry_price - current) / entry_price) * 100

                # Check if profit passed breakeven threshold
                profit_above_be = pnl_pct >= BREAKEVEN_PCT

                # Check if stop is at breakeven (within 0.5% of entry)
                stop_at_entry = abs(stop_loss - entry_price) / entry_price < 0.005

                # Check trailing stop status (stop moved past entry = locked profit)
                if direction == 'LONG':
                    is_trailing = stop_loss > entry_price * 1.005
                else:
                    is_trailing = stop_loss < entry_price * 0.995

                # Calculate time held
                held_str = ""
                if entry_time:
                    from datetime import datetime
                    entry_dt = datetime.fromisoformat(entry_time)
                    now = datetime.now()
                    duration = now - entry_dt
                    hours = int(duration.total_seconds() // 3600)
                    minutes = int((duration.total_seconds() % 3600) // 60)
                    held_str = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"

                total_pnl += pnl
                emoji = "🟢" if pnl >= 0 else "🔴"
                dir_emoji = "📈" if direction == 'LONG' else "📉"

                # Status badges
                # 🔒 = trailing (stop above entry, profit locked)
                # ✅ = stop at breakeven
                # ⚡ = profit > 1.85% but stop not moved yet
                status_badges = ""
                if is_trailing:
                    status_badges = "🔒"
                elif stop_at_entry:
                    status_badges = "✅"
                elif profit_above_be:
                    status_badges = "⚡"

                msg += f"{emoji} <b>{symbol}</b> {dir_emoji} {status_badges}\n"
                msg += f"   Entry: ${entry_price:.4f}\n"
                msg += f"   Current: ${current:.4f}\n"
                msg += f"   P&L: ${pnl:+,.2f} ({pnl_pct:+.2f}%)\n"

                # Stop loss with indicator
                if is_trailing:
                    msg += f"   🔒 Trail: ${stop_loss:.4f}\n"
                elif stop_at_entry:
                    msg += f"   ✅ BE: ${stop_loss:.4f}\n"
                elif profit_above_be:
                    msg += f"   ⚠️ Stop: ${stop_loss:.4f} (debería ser BE!)\n"
                else:
                    msg += f"   🛑 Stop: ${stop_loss:.4f}\n"

                # Target
                if target > 0:
                    msg += f"   🎯 Target: ${target:.4f}\n"

                msg += f"   Shares: {shares:.2f}\n"

                # Entry commission
                entry_commission = pos.get('entry_commission', 0)
                if entry_commission > 0:
                    msg += f"   💰 Entry Fee: ${entry_commission:.2f}\n"

                if entry_time:
                    entry_dt_str = datetime.fromisoformat(entry_time).strftime("%d/%m %H:%M")
                    msg += f"   ⏱️ {entry_dt_str} ({held_str})\n"
                msg += "\n"

            msg += f"<b>🎯 Total Unrealized: ${total_pnl:+,.2f}</b>"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_tradesv2(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get V2 trade history - same format as V1"""
        try:
            import json
            from datetime import datetime
            v2_state_file = Path(__file__).parent / "data" / "paper_trading_v2.json"

            if not v2_state_file.exists():
                await update.message.reply_text("V2 no ha iniciado aún")
                return

            with open(v2_state_file) as f:
                state = json.load(f)

            total_trades = state.get('total_trades', 0)
            wins = state.get('wins', 0)
            losses = state.get('losses', 0)
            win_rate = state.get('win_rate', 0)
            total_pnl = state.get('total_pnl', 0)
            trades_history = state.get('trades_history', [])

            if total_trades == 0:
                await update.message.reply_text("No hay trades V2 en historial")
                return

            # Summary header
            msg = "<b>📜 [V2] TRADES</b>\n\n"
            msg += f"🔄 Total: {total_trades}\n"
            msg += f"🟢 Wins: {wins}\n"
            msg += f"🔴 Losses: {losses}\n"
            msg += f"📊 Win Rate: {win_rate:.1f}%\n"
            pnl_emoji = "🟢" if total_pnl >= 0 else "🔴"
            msg += f"{pnl_emoji} P&L Total: ${total_pnl:+,.2f}\n"

            # Recent trades with timestamps
            if trades_history:
                msg += "\n<b>📋 Recent Trades:</b>\n"
                for trade in trades_history[-5:]:  # Last 5 trades
                    symbol = trade['symbol']
                    direction = trade['direction'].upper()
                    pnl = trade.get('pnl', 0)
                    pnl_pct = trade.get('pnl_pct', 0)
                    exit_time = trade.get('exit_time')
                    duration = trade.get('duration', '')
                    exit_reason = trade.get('exit_reason', '')

                    emoji = "🟢" if pnl >= 0 else "🔴"
                    exit_dt_str = ""
                    if exit_time:
                        exit_dt_str = datetime.fromisoformat(exit_time).strftime("%d/%m %H:%M")

                    msg += f"\n{emoji} <b>{symbol}</b> ({direction})\n"
                    msg += f"   P&L: ${pnl:+,.2f} ({pnl_pct:+.1f}%)\n"

                    # Show commissions
                    entry_comm = trade.get('entry_commission', 0)
                    exit_comm = trade.get('exit_commission', 0)
                    total_comm = trade.get('commission', entry_comm + exit_comm)
                    if total_comm > 0:
                        msg += f"   💰 Fees: ${entry_comm:.2f} + ${exit_comm:.2f} = ${total_comm:.2f}\n"

                    if exit_dt_str:
                        msg += f"   ⏱️ Closed: {exit_dt_str}"
                        if duration:
                            msg += f" (held {duration})"
                        msg += "\n"
                    if exit_reason:
                        msg += f"   📍 {exit_reason}\n"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_compare(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Compare V1 vs V2 side by side"""
        try:
            import json

            # V1 data
            state = self.portfolio.get_state()
            positions = self.portfolio.get_open_positions()
            symbols = [p.symbol for p in positions]
            live_prices = fetch_live_prices(symbols)

            v1_equity = state['cash']
            v1_unrealized = 0.0
            for pos in positions:
                current = live_prices.get(pos.symbol, pos.current_price)
                if pos.direction == 'long':
                    v1_equity += pos.shares * current
                    v1_unrealized += (current - pos.entry_price) * pos.shares
                else:
                    entry_value = pos.shares * pos.entry_price
                    unrealized = (pos.entry_price - current) * pos.shares
                    v1_equity += entry_value + unrealized
                    v1_unrealized += unrealized

            v1_total_pnl = state['total_pnl'] + v1_unrealized
            v1_trades = state['trade_count']
            v1_wins = state['win_count']
            v1_wr = (v1_wins / v1_trades * 100) if v1_trades > 0 else 0
            v1_positions = len(positions)

            # V2 data
            v2_state_file = Path(__file__).parent / "data" / "paper_trading_v2.json"
            v2_equity = 10000.0
            v2_pnl = 0.0
            v2_trades = 0
            v2_wins = 0
            v2_wr = 0.0
            v2_positions = 0
            v2_regime = "N/A"

            if v2_state_file.exists():
                with open(v2_state_file) as f:
                    v2_data = json.load(f)
                    v2_equity = v2_data.get('equity', 10000)
                    v2_pnl = v2_data.get('total_pnl', 0)
                    v2_trades = v2_data.get('total_trades', 0)
                    v2_wins = v2_data.get('wins', 0)
                    v2_wr = v2_data.get('win_rate', 0)
                    v2_positions = v2_data.get('positions', 0)
                    v2_regime = v2_data.get('regime', 'N/A')

            # Format comparison
            msg = "<b>📊 V1 vs V2 COMPARISON</b>\n\n"
            msg += "<pre>"
            msg += f"{'Metric':<12} {'V1':>10} {'V2':>10}\n"
            msg += f"{'─'*34}\n"
            msg += f"{'Equity':<12} ${v1_equity:>8,.0f} ${v2_equity:>8,.0f}\n"
            msg += f"{'P&L':<12} ${v1_total_pnl:>+8,.0f} ${v2_pnl:>+8,.0f}\n"
            msg += f"{'Trades':<12} {v1_trades:>10} {v2_trades:>10}\n"
            msg += f"{'Wins':<12} {v1_wins:>10} {v2_wins:>10}\n"
            msg += f"{'Win Rate':<12} {v1_wr:>9.1f}% {v2_wr:>9.1f}%\n"
            msg += f"{'Positions':<12} {v1_positions:>10} {v2_positions:>10}\n"
            msg += "</pre>\n"

            # Winner
            if v1_total_pnl > v2_pnl:
                msg += "🏆 <b>V1 leads!</b>"
            elif v2_pnl > v1_total_pnl:
                msg += "🏆 <b>V2 leads!</b>"
            else:
                msg += "🤝 <b>Tied!</b>"

            msg += f"\n\n🌍 Regime: {v2_regime}"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_alerts(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Manage alert settings"""
        msg = "<b>🔔 ALERTS</b>\n\n"
        msg += "Alertas activas:\n"
        msg += "✅ Entry/Exit de posiciones\n"
        msg += "✅ Breakeven activado\n"
        msg += "✅ Trailing stop activado\n\n"
        msg += "<i>Configuración de alertas en desarrollo</i>"
        await update.message.reply_text(msg, parse_mode='HTML')


def main():
    print("=" * 50)
    print("TELEGRAM BOT")
    print("=" * 50)
    bot = TradingTelegramBot()
    bot.start()


if __name__ == "__main__":
    main()
