#!/usr/bin/env python3
"""
TELEGRAM BOT - Trading Bot Notifications & Commands
====================================================
Sistema completo de notificaciones por Telegram con comandos interactivos

Features:
- Notificaciones de señales de trading
- Alertas de trades ejecutados
- Reportes diarios/semanales
- Comandos interactivos (/status, /pnl, /positions, etc.)
- Confirmación de trades (si auto_execute=False)

Requirements:
    pip install python-telegram-bot[async]

Usage:
    from notifications.telegram_bot import TelegramBot

    bot = TelegramBot(token="YOUR_BOT_TOKEN", chat_id="YOUR_CHAT_ID")
    bot.start()

    # Enviar notificación
    bot.send_signal_notification("LONG", "DAX", 18500, confidence=0.85)

    # Enviar reporte
    bot.send_daily_report(pnl=+1500, trades=12, win_rate=0.58)
"""

import asyncio
import logging
from typing import Optional, Dict, List, Callable
from datetime import datetime, time
from dataclasses import dataclass
from enum import Enum

try:
    from telegram import Update, Bot
    from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False
    # Create dummy classes for type hints
    class Update: pass
    class Bot: pass
    class Application: pass
    class CommandHandler: pass
    class MessageHandler: pass
    class filters: pass
    class ContextTypes:
        DEFAULT_TYPE = None
    print("⚠️  WARNING: python-telegram-bot not installed. Install with: pip install python-telegram-bot[async]")


logger = logging.getLogger(__name__)


class NotificationType(Enum):
    """Tipos de notificación"""
    SIGNAL = "signal"  # Señal de trading detectada
    TRADE = "trade"  # Trade ejecutado
    ERROR = "error"  # Error del sistema
    WARNING = "warning"  # Advertencia
    INFO = "info"  # Información general
    REPORT = "report"  # Reporte diario/semanal


@dataclass
class TelegramConfig:
    """Configuración de Telegram"""
    bot_token: str
    chat_id: str
    enabled_notifications: Dict[str, bool]
    daily_report_time: str = "18:00"
    weekly_report_day: str = "Sunday"
    weekly_report_time: str = "20:00"


class TelegramBot:
    """
    Bot de Telegram para notificaciones y comandos interactivos

    Comandos disponibles:
    - /start - Iniciar bot
    - /help - Mostrar ayuda
    - /status - Estado del trading bot
    - /pnl - P&L actual
    - /positions - Posiciones abiertas
    - /trades - Últimos trades
    - /config - Ver configuración
    - /stop_trading - Detener trading
    - /start_trading - Iniciar trading
    """

    def __init__(self, token: str, chat_id: str,
                 enabled_notifications: Optional[Dict[str, bool]] = None):
        """
        Inicializa Telegram Bot

        Args:
            token: Bot token de @BotFather
            chat_id: Chat ID del usuario
            enabled_notifications: Dict de notificaciones habilitadas
        """
        if not TELEGRAM_AVAILABLE:
            raise ImportError("python-telegram-bot required. Install: pip install python-telegram-bot[async]")

        self.token = token
        self.chat_id = chat_id

        # Notificaciones habilitadas por defecto
        self.enabled_notifications = enabled_notifications or {
            'signals': True,
            'trades': True,
            'errors': True,
            'warnings': True,
            'daily_report': True,
            'weekly_report': False
        }

        # Bot y application
        self.bot: Optional[Bot] = None
        self.application: Optional[Application] = None

        # Estado del trading bot (a actualizar desde el sistema principal)
        self.trading_active = False
        self.current_pnl = 0.0
        self.total_trades = 0
        self.open_positions = []

        # Callbacks para comandos
        self.on_start_trading: Optional[Callable] = None
        self.on_stop_trading: Optional[Callable] = None
        self.on_get_status: Optional[Callable] = None
        self.on_get_positions: Optional[Callable] = None

        logger.info(f"TelegramBot initialized for chat_id={chat_id}")

    async def initialize(self):
        """Inicializa el bot de Telegram"""
        try:
            # Crear application
            self.application = Application.builder().token(self.token).build()

            # Registrar command handlers
            self.application.add_handler(CommandHandler("start", self._cmd_start))
            self.application.add_handler(CommandHandler("help", self._cmd_help))
            self.application.add_handler(CommandHandler("status", self._cmd_status))
            self.application.add_handler(CommandHandler("pnl", self._cmd_pnl))
            self.application.add_handler(CommandHandler("positions", self._cmd_positions))
            self.application.add_handler(CommandHandler("trades", self._cmd_trades))
            self.application.add_handler(CommandHandler("config", self._cmd_config))
            self.application.add_handler(CommandHandler("start_trading", self._cmd_start_trading))
            self.application.add_handler(CommandHandler("stop_trading", self._cmd_stop_trading))

            # Handler para mensajes de texto (para confirmaciones)
            self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message))

            # Obtener bot
            self.bot = self.application.bot

            # Verificar token
            bot_info = await self.bot.get_me()
            logger.info(f"✅ Telegram bot initialized: @{bot_info.username}")

            return True

        except Exception as e:
            logger.error(f"❌ Error initializing Telegram bot: {e}")
            return False

    async def start(self):
        """Inicia el bot de Telegram"""
        if not self.application:
            await self.initialize()

        if self.application:
            # Enviar mensaje de inicio
            await self.send_message("🤖 Trading Bot started! Use /help for commands.")

            # Iniciar polling
            logger.info("Starting Telegram bot polling...")
            await self.application.run_polling()

    async def stop(self):
        """Detiene el bot de Telegram"""
        if self.application:
            await self.send_message("🛑 Trading Bot stopped.")
            await self.application.stop()
            logger.info("✅ Telegram bot stopped")

    # ==========================================================================
    # NOTIFICACIONES
    # ==========================================================================

    async def send_message(self, text: str, parse_mode: str = "HTML") -> bool:
        """
        Envía un mensaje de texto

        Args:
            text: Texto del mensaje (soporta HTML)
            parse_mode: 'HTML' o 'Markdown'

        Returns:
            True si envío exitoso
        """
        if not self.bot:
            logger.warning("Bot not initialized")
            return False

        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=text,
                parse_mode=parse_mode
            )
            return True

        except Exception as e:
            logger.error(f"Error sending message: {e}")
            return False

    async def send_signal_notification(self, signal_type: str, symbol: str,
                                      price: float, confidence: float,
                                      stop_loss: Optional[float] = None,
                                      take_profit: Optional[float] = None,
                                      reason: str = "") -> bool:
        """
        Envía notificación de señal de trading

        Args:
            signal_type: 'LONG' o 'SHORT'
            symbol: Símbolo del instrumento
            price: Precio de entrada
            confidence: Nivel de confianza (0-1)
            stop_loss: Stop loss (opcional)
            take_profit: Take profit (opcional)
            reason: Razón de la señal

        Returns:
            True si envío exitoso
        """
        if not self.enabled_notifications.get('signals', False):
            return False

        # Emoji según tipo de señal
        emoji = "📈" if signal_type == "LONG" else "📉"

        # Formatear mensaje
        message = f"{emoji} <b>SEÑAL DE TRADING</b> {emoji}\n\n"
        message += f"<b>Tipo:</b> {signal_type}\n"
        message += f"<b>Símbolo:</b> {symbol}\n"
        message += f"<b>Precio:</b> €{price:,.2f}\n"
        message += f"<b>Confianza:</b> {confidence*100:.1f}%\n"

        if stop_loss:
            sl_dist = abs(price - stop_loss)
            sl_pct = (sl_dist / price) * 100
            message += f"<b>Stop Loss:</b> €{stop_loss:,.2f} (-{sl_pct:.2f}%)\n"

        if take_profit:
            tp_dist = abs(take_profit - price)
            tp_pct = (tp_dist / price) * 100
            message += f"<b>Take Profit:</b> €{take_profit:,.2f} (+{tp_pct:.2f}%)\n"

        if stop_loss and take_profit:
            rr_ratio = abs(take_profit - price) / abs(price - stop_loss)
            message += f"<b>Risk/Reward:</b> 1:{rr_ratio:.2f}\n"

        if reason:
            message += f"\n<b>Razón:</b> {reason}\n"

        message += f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

        return await self.send_message(message)

    async def send_trade_notification(self, action: str, symbol: str,
                                     quantity: float, price: float,
                                     order_type: str = "MARKET",
                                     order_id: Optional[int] = None) -> bool:
        """
        Envía notificación de trade ejecutado

        Args:
            action: 'BUY' o 'SELL'
            symbol: Símbolo
            quantity: Cantidad
            price: Precio de ejecución
            order_type: Tipo de orden
            order_id: ID de la orden

        Returns:
            True si envío exitoso
        """
        if not self.enabled_notifications.get('trades', False):
            return False

        emoji = "💚" if action == "BUY" else "❤️"

        message = f"{emoji} <b>TRADE EJECUTADO</b> {emoji}\n\n"
        message += f"<b>Acción:</b> {action}\n"
        message += f"<b>Símbolo:</b> {symbol}\n"
        message += f"<b>Cantidad:</b> {quantity}\n"
        message += f"<b>Precio:</b> €{price:,.2f}\n"
        message += f"<b>Tipo:</b> {order_type}\n"

        if order_id:
            message += f"<b>Order ID:</b> {order_id}\n"

        message += f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

        return await self.send_message(message)

    async def send_pnl_update(self, pnl: float, pnl_pct: float,
                             open_pnl: float = 0.0, closed_pnl: float = 0.0) -> bool:
        """Envía actualización de P&L"""
        emoji = "💰" if pnl >= 0 else "💸"
        sign = "+" if pnl >= 0 else ""

        message = f"{emoji} <b>P&L UPDATE</b> {emoji}\n\n"
        message += f"<b>Total P&L:</b> {sign}€{pnl:,.2f} ({sign}{pnl_pct:.2f}%)\n"
        message += f"<b>Abierto:</b> {sign}€{open_pnl:,.2f}\n"
        message += f"<b>Cerrado:</b> {sign}€{closed_pnl:,.2f}\n"
        message += f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

        return await self.send_message(message)

    async def send_daily_report(self, pnl: float, trades: int, win_rate: float,
                               sharpe: float = 0.0, max_drawdown: float = 0.0) -> bool:
        """
        Envía reporte diario

        Args:
            pnl: P&L del día
            trades: Número de trades
            win_rate: Win rate (0-1)
            sharpe: Sharpe ratio
            max_drawdown: Max drawdown

        Returns:
            True si envío exitoso
        """
        if not self.enabled_notifications.get('daily_report', False):
            return False

        emoji = "📊"
        sign = "+" if pnl >= 0 else ""

        message = f"{emoji} <b>REPORTE DIARIO</b> {emoji}\n\n"
        message += f"<b>Fecha:</b> {datetime.now().strftime('%Y-%m-%d')}\n\n"
        message += f"<b>P&L:</b> {sign}€{pnl:,.2f}\n"
        message += f"<b>Trades:</b> {trades}\n"
        message += f"<b>Win Rate:</b> {win_rate*100:.1f}%\n"

        if sharpe != 0.0:
            message += f"<b>Sharpe Ratio:</b> {sharpe:.2f}\n"

        if max_drawdown != 0.0:
            message += f"<b>Max Drawdown:</b> {max_drawdown*100:.2f}%\n"

        message += f"\n⏰ {datetime.now().strftime('%H:%M:%S')}"

        return await self.send_message(message)

    async def send_error_notification(self, error_message: str, error_type: str = "ERROR") -> bool:
        """Envía notificación de error"""
        if not self.enabled_notifications.get('errors', False):
            return False

        message = f"❌ <b>{error_type}</b> ❌\n\n"
        message += f"{error_message}\n"
        message += f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"

        return await self.send_message(message)

    # ==========================================================================
    # COMMAND HANDLERS
    # ==========================================================================

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /start"""
        welcome_message = (
            "🤖 <b>Trading Bot Activo</b> 🤖\n\n"
            "Bienvenido al sistema de trading automatizado.\n\n"
            "Usa /help para ver todos los comandos disponibles."
        )
        await update.message.reply_text(welcome_message, parse_mode='HTML')

    async def _cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /help"""
        help_message = (
            "📚 <b>COMANDOS DISPONIBLES</b> 📚\n\n"
            "/status - Estado del bot\n"
            "/pnl - P&L actual\n"
            "/positions - Posiciones abiertas\n"
            "/trades - Últimos trades\n"
            "/config - Ver configuración\n"
            "/start_trading - Iniciar trading\n"
            "/stop_trading - Detener trading\n"
            "/help - Mostrar esta ayuda\n"
        )
        await update.message.reply_text(help_message, parse_mode='HTML')

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /status"""
        status_emoji = "✅" if self.trading_active else "❌"

        status_message = (
            f"📊 <b>ESTADO DEL BOT</b> 📊\n\n"
            f"<b>Trading:</b> {status_emoji} {'Activo' if self.trading_active else 'Detenido'}\n"
            f"<b>P&L Actual:</b> €{self.current_pnl:,.2f}\n"
            f"<b>Trades Hoy:</b> {self.total_trades}\n"
            f"<b>Posiciones Abiertas:</b> {len(self.open_positions)}\n"
            f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        # Llamar callback si existe
        if self.on_get_status:
            additional_info = self.on_get_status()
            if additional_info:
                status_message += f"\n\n{additional_info}"

        await update.message.reply_text(status_message, parse_mode='HTML')

    async def _cmd_pnl(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /pnl"""
        sign = "+" if self.current_pnl >= 0 else ""
        emoji = "💰" if self.current_pnl >= 0 else "💸"

        pnl_message = (
            f"{emoji} <b>P&L ACTUAL</b> {emoji}\n\n"
            f"<b>Total:</b> {sign}€{self.current_pnl:,.2f}\n"
            f"<b>Trades:</b> {self.total_trades}\n"
            f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        await update.message.reply_text(pnl_message, parse_mode='HTML')

    async def _cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /positions"""
        if len(self.open_positions) == 0:
            await update.message.reply_text("📊 No hay posiciones abiertas", parse_mode='HTML')
            return

        positions_message = "📊 <b>POSICIONES ABIERTAS</b> 📊\n\n"

        # Llamar callback si existe
        if self.on_get_positions:
            positions = self.on_get_positions()
            if positions:
                for pos in positions:
                    positions_message += f"<b>{pos['symbol']}</b>: {pos['side']} {pos['quantity']}\n"
                    positions_message += f"  Precio: €{pos['price']:,.2f}\n"
                    positions_message += f"  P&L: €{pos['pnl']:,.2f}\n\n"
        else:
            for pos in self.open_positions:
                positions_message += f"{pos}\n"

        positions_message += f"⏰ {datetime.now().strftime('%H:%M:%S')}"

        await update.message.reply_text(positions_message, parse_mode='HTML')

    async def _cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /trades"""
        trades_message = (
            f"📈 <b>ÚLTIMOS TRADES</b> 📈\n\n"
            f"<b>Total hoy:</b> {self.total_trades}\n"
            f"\n(Feature en desarrollo)\n"
            f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        await update.message.reply_text(trades_message, parse_mode='HTML')

    async def _cmd_config(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /config"""
        config_message = "⚙️ <b>CONFIGURACIÓN</b> ⚙️\n\n"

        config_message += "<b>Notificaciones:</b>\n"
        for key, value in self.enabled_notifications.items():
            status = "✅" if value else "❌"
            config_message += f"  {key}: {status}\n"

        config_message += f"\n⏰ {datetime.now().strftime('%H:%M:%S')}"

        await update.message.reply_text(config_message, parse_mode='HTML')

    async def _cmd_start_trading(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /start_trading"""
        if self.trading_active:
            await update.message.reply_text("✅ Trading ya está activo", parse_mode='HTML')
            return

        self.trading_active = True

        # Llamar callback si existe
        if self.on_start_trading:
            self.on_start_trading()

        message = (
            "✅ <b>TRADING INICIADO</b> ✅\n\n"
            "El bot comenzará a generar señales y ejecutar trades según la configuración.\n"
            f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        await update.message.reply_text(message, parse_mode='HTML')

    async def _cmd_stop_trading(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para /stop_trading"""
        if not self.trading_active:
            await update.message.reply_text("❌ Trading ya está detenido", parse_mode='HTML')
            return

        self.trading_active = False

        # Llamar callback si existe
        if self.on_stop_trading:
            self.on_stop_trading()

        message = (
            "🛑 <b>TRADING DETENIDO</b> 🛑\n\n"
            "El bot dejará de generar señales y ejecutar trades.\n"
            "Las posiciones abiertas NO se cerrarán automáticamente.\n"
            f"\n⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        await update.message.reply_text(message, parse_mode='HTML')

    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para mensajes de texto (no comandos)"""
        # Aquí se puede implementar lógica para confirmación de trades, etc.
        text = update.message.text.lower()

        if text in ['si', 'yes', 'confirmar', 'ok']:
            await update.message.reply_text("✅ Confirmado")
        elif text in ['no', 'cancelar', 'cancel']:
            await update.message.reply_text("❌ Cancelado")
        else:
            await update.message.reply_text("Usa /help para ver comandos disponibles")

    def __repr__(self):
        status = "active" if self.trading_active else "inactive"
        return f"TelegramBot(chat_id={self.chat_id}, status={status})"


# ==============================================================================
# NOTIFICATION MANAGER (Wrapper sincrónico)
# ==============================================================================

class NotificationManager:
    """
    Wrapper sincrónico para TelegramBot

    Permite usar el bot de forma sincrónica en el resto del código
    """

    def __init__(self, telegram_bot: TelegramBot):
        self.bot = telegram_bot
        self.loop = None

    def _run_async(self, coro):
        """Ejecuta una coroutine de forma sincrónica"""
        try:
            if self.loop is None:
                self.loop = asyncio.new_event_loop()
                asyncio.set_event_loop(self.loop)

            return self.loop.run_until_complete(coro)
        except Exception as e:
            logger.error(f"Error running async: {e}")
            return False

    def send_signal(self, signal_type: str, symbol: str, price: float, **kwargs):
        """Envía notificación de señal (sincrónico)"""
        return self._run_async(
            self.bot.send_signal_notification(signal_type, symbol, price, **kwargs)
        )

    def send_trade(self, action: str, symbol: str, quantity: float, price: float, **kwargs):
        """Envía notificación de trade (sincrónico)"""
        return self._run_async(
            self.bot.send_trade_notification(action, symbol, quantity, price, **kwargs)
        )

    def send_pnl(self, pnl: float, pnl_pct: float, **kwargs):
        """Envía actualización de P&L (sincrónico)"""
        return self._run_async(
            self.bot.send_pnl_update(pnl, pnl_pct, **kwargs)
        )

    def send_daily_report(self, **kwargs):
        """Envía reporte diario (sincrónico)"""
        return self._run_async(
            self.bot.send_daily_report(**kwargs)
        )

    def send_error(self, error_message: str, error_type: str = "ERROR"):
        """Envía notificación de error (sincrónico)"""
        return self._run_async(
            self.bot.send_error_notification(error_message, error_type)
        )


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s | %(levelname)-8s | %(message)s'
    )

    print("="*70)
    print("TELEGRAM BOT - Example")
    print("="*70)

    if not TELEGRAM_AVAILABLE:
        print("\n❌ python-telegram-bot not installed")
        print("   Install with: pip install python-telegram-bot[async]")
        print("\nSteps to create a bot:")
        print("1. Talk to @BotFather on Telegram")
        print("2. Create a new bot with /newbot")
        print("3. Get your bot token")
        print("4. Get your chat_id by sending a message to your bot")
        print("5. Visit: https://api.telegram.org/bot<TOKEN>/getUpdates")
        exit(1)

    print("\n📱 Example usage:")
    print("""
    from notifications.telegram_bot import TelegramBot
    import asyncio

    # Create bot
    bot = TelegramBot(
        token="123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11",
        chat_id="000000000"
    )

    # Initialize
    async def main():
        await bot.initialize()

        # Send signal notification
        await bot.send_signal_notification(
            signal_type="LONG",
            symbol="DAX",
            price=18500,
            confidence=0.85,
            stop_loss=18450,
            take_profit=18600,
            reason="MACD Triple LONG + RSI oversold"
        )

        # Send trade notification
        await bot.send_trade_notification(
            action="BUY",
            symbol="DAX",
            quantity=1,
            price=18500.5,
            order_id=12345
        )

        # Send daily report
        await bot.send_daily_report(
            pnl=+1500,
            trades=12,
            win_rate=0.58,
            sharpe=1.85
        )

    # Run
    asyncio.run(main())
    """)

    print("\n" + "="*70)
