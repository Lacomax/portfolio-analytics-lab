"""
Scheduled job handlers for the Telegram trading bot.

Extracted from telegram_daemon.py (Phase 7 of 7-phase refactor).

Jobs:
- send_startup_status: Sends full status on bot startup
- check_notifications: Checks for pending notifications (every 30 sec)
- send_daily_summary: Sends daily summary at configured hour

All functions are async and receive (context, bot) where bot is the
TradingTelegramBot instance that holds state, config, and helper methods.
"""

import logging
from typing import TYPE_CHECKING

from src.paper_trading.constants import STATE_FILE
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

        state = await async_read_json(STATE_FILE)

        if not state:
            msg = "Bot started. No trading data available."
        else:
            msg = "Bot restarted.\n\n"
            msg += await format_full_status(state, bot)
            msg = bot._truncate_message(msg)

        await context.bot.send_message(chat_id=bot.chat_id, text=msg, parse_mode="HTML")  # type: ignore[arg-type]
        logger.info("Startup status sent")
    except Exception as e:
        logger.error(f"Error sending startup status: {e}")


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
            get_unsent_notifications,
            persist_unsent_notification,
        )

        # Update heartbeat first
        bot._update_heartbeat()

        # Retry previously failed (unsent) notifications first
        unsent = await asyncio.to_thread(get_unsent_notifications)
        for entry in unsent:
            msg = entry.get("message", "")
            if not msg:
                continue
            success = await bot._send_with_retry(context, msg)
            if success:
                logger.info("Sent previously unsent notification (retried)")
            else:
                # Still can't send -- re-persist for next cycle
                await asyncio.to_thread(persist_unsent_notification, msg)

        # Process new pending notifications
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
                # Persist for retry on next cycle
                await asyncio.to_thread(persist_unsent_notification, msg)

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

        summary = await asyncio.to_thread(get_daily_summary_data, STATE_FILE)

        if not summary:
            logger.warning("Could not get daily summary data")
            return

        msg = format_daily_summary(summary)
        msg = bot._truncate_message(msg)
        await context.bot.send_message(chat_id=bot.chat_id, text=msg, parse_mode="HTML")  # type: ignore[arg-type]
        logger.info("Sent daily summary")

    except Exception as e:
        logger.exception(f"Error in send_daily_summary: {e}")
