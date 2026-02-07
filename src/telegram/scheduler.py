"""
Scheduled job handlers for the Telegram trading bot.

Extracted from telegram_daemon.py (Phase 7 of 7-phase refactor).

Jobs:
- send_startup_status: Sends full status on bot startup
- check_drawdown_alerts: Checks for drawdown thresholds (every 15 min)
- check_notifications: Checks for pending notifications (every 30 sec)
- send_daily_summary: Sends daily summary at configured hour

All functions are async and receive (context, bot) where bot is the
TradingTelegramBot instance that holds state, config, and helper methods.
"""

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)


async def send_startup_status(
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Send full status message on bot startup (same as /status)."""
    try:
        from src.telegram.commands_basic import format_full_status
        from telegram_daemon import async_read_json

        v3_state_file = (
            Path(__file__).parent.parent.parent / "data" / "paper_trading_v4.json"
        )
        state = await async_read_json(v3_state_file)

        if not state:
            msg = "Bot started. No trading data available."
        else:
            msg = "Bot restarted.\n\n"
            msg += await format_full_status(state, bot)
            msg = bot._truncate_message(msg)

        await context.bot.send_message(chat_id=bot.chat_id, text=msg, parse_mode="HTML")
        logger.info("Startup status sent")
    except Exception as e:
        logger.error(f"Error sending startup status: {e}")


async def check_drawdown_alerts(
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Check for drawdown and alert if exceeded thresholds.

    Runs as a scheduled job every 15 minutes.
    Alerts at 2%, 5%, and 10% drawdown thresholds.
    """
    import asyncio
    from datetime import datetime

    try:
        try:
            from src.analytics.trade_analytics import TradeAnalytics

            ANALYTICS_AVAILABLE = True
        except ImportError:
            ANALYTICS_AVAILABLE = False

        if not ANALYTICS_AVAILABLE:
            return

        def _get_drawdown():
            analytics = TradeAnalytics(
                state_file=Path(__file__).parent.parent.parent
                / "data"
                / "paper_trading_v4.json"
            )
            return analytics.get_drawdown_status()

        drawdown_status = await asyncio.to_thread(_get_drawdown)

        # Get thresholds from config
        from src.config import get_config

        _cfg = get_config()
        thresholds = _cfg.telegram.drawdown_alert_thresholds if _cfg else [2, 5, 10]

        # Load persisted alert state (survives restarts)
        from telegram_daemon import _load_alert_state, _save_alert_state

        alert_state = _load_alert_state()
        state_changed = False

        for portfolio_name, status in drawdown_status.items():
            drawdown_pct = status["drawdown_pct"]

            for threshold in thresholds:
                if drawdown_pct >= threshold:
                    alert_key = f"drawdown_{portfolio_name}_{threshold}"
                    today = datetime.now().strftime("%Y-%m-%d")
                    last_alert = alert_state.get(alert_key)

                    if last_alert != today:
                        equity = status["equity"]
                        emoji = "WARNING" if threshold < 10 else "CRITICAL"

                        if threshold < 5:
                            status_text = "Informativo - trading continua"
                            action_text = "Bloqueo diario: -3% | Emergency: 10%"
                        elif threshold < 10:
                            status_text = "Atencion - monitoreando"
                            action_text = "Bloqueo diario: -3% | Emergency: 10%"
                        else:
                            status_text = "BLOQUEADO - kill switch activado"
                            action_text = "Nuevas entradas detenidas"

                        total_dd = status.get("total_drawdown_pct", 0)

                        msg = (
                            f"<b>{emoji} DRAWDOWN ALERT</b>\n\n"
                            f"<b>{portfolio_name.upper()}</b>\n"
                            f"Drawdown HOY: -{drawdown_pct:.1f}%\n"
                            f"Drawdown Total: -{total_dd:.1f}%\n"
                            f"Equity: ${equity:,.0f}\n\n"
                            f"<i>Estado: {status_text}</i>\n"
                            f"<i>{action_text}</i>"
                        )

                        await context.bot.send_message(
                            chat_id=bot.chat_id, text=msg, parse_mode="HTML"
                        )
                        alert_state[alert_key] = today
                        state_changed = True
                        logger.warning(
                            f"Drawdown alert sent: {portfolio_name} at {drawdown_pct:.1f}%"
                        )
                    break  # Only alert for highest exceeded threshold

        if state_changed:
            _save_alert_state(alert_state)

    except Exception as e:
        logger.exception(f"Error in check_drawdown_alerts: {e}")


async def check_notifications(
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Check for pending notifications and send them.

    Runs as a scheduled job every 30 seconds.
    Also updates heartbeat so watchdog knows daemon is alive.
    """
    import asyncio

    try:
        from src.utils.notification_queue import (
            format_notification_message,
            get_pending_notifications,
        )

        # Update heartbeat first
        bot._update_heartbeat()

        pending = await asyncio.to_thread(get_pending_notifications)
        if not pending:
            return

        for notif in pending:
            msg = format_notification_message(notif)
            success = await bot._send_with_retry(context, msg)
            if success:
                logger.info(
                    f"Sent notification: {notif.get('type')} {notif.get('symbol')}"
                )
            else:
                logger.warning(
                    f"Failed to send notification: {notif.get('type')} {notif.get('symbol')}"
                )

    except Exception as e:
        logger.exception(f"Error in check_notifications: {e}")


async def send_daily_summary(
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Send daily summary at configured hour (Munich time)."""
    import asyncio

    try:
        from src.utils.notification_queue import (
            format_daily_summary,
            get_daily_summary_data,
        )

        state_file = (
            Path(__file__).parent.parent.parent / "data" / "paper_trading_v4.json"
        )
        summary = await asyncio.to_thread(get_daily_summary_data, state_file)

        if not summary:
            logger.warning("Could not get daily summary data")
            return

        msg = format_daily_summary(summary)
        msg = bot._truncate_message(msg)
        await context.bot.send_message(chat_id=bot.chat_id, text=msg, parse_mode="HTML")
        logger.info("Sent daily summary")

    except Exception as e:
        logger.exception(f"Error in send_daily_summary: {e}")
