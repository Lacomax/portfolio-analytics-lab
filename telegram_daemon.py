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
        print("Telegram bot polling...")
        app.run_polling(drop_pending_updates=True)

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        msg = (
            "<b>Trading Bot</b>\n\n"
            "<b>V1 Commands:</b>\n"
            "/status - Estado V1\n"
            "/pnl - P&L\n"
            "/positions - Posiciones\n"
            "/trades - Trades\n"
            "/signals - Senales\n\n"
            "<b>V2 Commands:</b>\n"
            "/statusv2 - Estado Tradebot 2.0\n"
            "/pnlv2 - P&L detallado V2\n"
            "/positionsv2 - Posiciones V2\n"
            "/tradesv2 - Historial trades V2\n"
            "/regime - Regimen de mercado"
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

            # Calculate unrealized P&L from positions
            unrealized_pnl = sum(p.get('pnl', 0) for p in position_details)
            # Realized = total - unrealized (approximation, V2 doesn't track separately yet)
            realized_pnl = v2_pnl - unrealized_pnl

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
            win_rate = state.get('win_rate', 0)

            # Same format as V1
            msg = "<b>💰 [V2] P&L</b>\n\n"
            pnl_emoji = "🟢" if total_pnl >= 0 else "🔴"
            msg += f"{pnl_emoji} Total: ${total_pnl:+,.2f} ({pnl_pct:+.2f}%)\n"
            msg += f"🔄 Trades: {total_trades}\n"
            msg += f"✅ Wins: {wins}\n"

            if total_trades > 0:
                msg += f"📊 Win Rate: {win_rate:.1f}%\n"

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

            for pos in position_details:
                symbol = pos['symbol']
                direction = pos['direction'].upper()
                entry_price = pos['entry_price']
                current = pos['current_price']
                shares = pos['shares']
                stop_loss = pos['stop_loss']
                pnl = pos.get('pnl', 0)

                # Calculate P&L percentage
                if direction == 'LONG':
                    pnl_pct = ((current - entry_price) / entry_price) * 100
                else:
                    pnl_pct = ((entry_price - current) / entry_price) * 100

                total_pnl += pnl
                emoji = "🟢" if pnl >= 0 else "🔴"
                dir_emoji = "📈" if direction == 'LONG' else "📉"

                msg += f"{emoji} <b>{symbol}</b> {dir_emoji} ({direction})\n"
                msg += f"   Entry: ${entry_price:.4f}\n"
                msg += f"   Current: ${current:.4f}\n"
                msg += f"   P&L: ${pnl:+,.2f} ({pnl_pct:+.2f}%)\n"
                msg += f"   Stop: ${stop_loss:.4f}\n"
                msg += f"   Shares: {shares:.2f}\n\n"

            msg += f"<b>🎯 Total Unrealized: ${total_pnl:+,.2f}</b>"

            await update.message.reply_text(msg, parse_mode='HTML')
        except Exception as e:
            await update.message.reply_text(f"Error: {e}")

    async def cmd_tradesv2(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get V2 trade history - same format as V1"""
        try:
            import json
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

            if total_trades == 0:
                await update.message.reply_text("No hay trades V2 en historial")
                return

            # Same format as V1
            msg = "<b>📜 [V2] TRADES</b>\n\n"
            msg += f"🔄 Total: {total_trades}\n"
            msg += f"🟢 Wins: {wins}\n"
            msg += f"🔴 Losses: {losses}\n"
            msg += f"📊 Win Rate: {win_rate:.1f}%\n"
            pnl_emoji = "🟢" if total_pnl >= 0 else "🔴"
            msg += f"{pnl_emoji} P&L Total: ${total_pnl:+,.2f}\n"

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
