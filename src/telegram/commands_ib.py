"""
IB-related command handlers for the Telegram trading bot.

Extracted from telegram_daemon.py (Phase 5 of 7-phase refactor).

Commands:
- cmd_ib: IB Live V4 status dashboard

All functions are async and receive (update, context, bot) where bot is the
TradingTelegramBot instance that holds state, config, and helper methods.
"""

import logging
from typing import TYPE_CHECKING

from src.telegram.formatters import short_exit_reason
from telegram import Update
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)


async def cmd_ib(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show IB Live V4 status dashboard.

    IB data is also integrated into /status, /positions, and /trades.
    This command provides a detailed IB-specific view.
    """
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return
    try:
        # Check daemon status
        ib_running, ib_hb = bot._check_ib_v4_heartbeat()

        # Read state
        state = await bot._read_ib_live_v4_state()

        if state is None and not ib_running:
            await update.message.reply_text(
                "IB Live V4 no ha iniciado aun.\n" "<code>python ib_live_v4.py</code>",
                parse_mode="HTML",
            )
            return

        portfolio = (state or {}).get(
            "portfolio", ib_hb.get("portfolio", "?") if ib_hb else "?"
        )
        equity = (state or {}).get("equity", 0)
        cash = (state or {}).get("cash", 0)
        total_commissions = (state or {}).get("total_commissions", 0)
        dry_run = ib_hb.get("dry_run", False) if ib_hb else False
        status_str = "Running" if ib_running else "Offline"
        dry_str = " DRY" if dry_run else ""

        # Header
        msg = f"<b>IB LIVE V4 | {portfolio}{dry_str}</b>\n"
        msg += f"Equity: ${equity:,.0f} | Cash: ${cash:,.0f}\n"
        msg += f"Status: {status_str} | Fees: ${total_commissions:,.1f}\n"

        # Positions
        if state:
            ib_positions = bot._extract_ib_positions(state)
            if ib_positions:
                # Fetch live prices
                all_symbols = [p["symbol"] for p in ib_positions]
                live_prices = await bot._fetch_prices_with_timeout(
                    list(set(all_symbols))
                )

                msg += f"\n<b>Positions ({len(ib_positions)})</b>\n<pre>"
                msg += f"{'SYM':<8} {'DIR':>3} {'ENTRY':>7} {'NOW':>7} {'P&L':>6} {'IB':>3}\n"
                msg += "\u2500" * 40 + "\n"
                total_unrl = 0.0
                for pos in ib_positions:
                    symbol = pos.get("symbol", "?")
                    direction = pos.get("direction", "long").upper()
                    entry_price = float(pos.get("entry_price", 0))
                    current = float(
                        live_prices.get(symbol, pos.get("current_price", entry_price))
                    )
                    shares = float(pos.get("shares", 0))
                    ib_state = pos.get("ib_state", "?")

                    if entry_price <= 0:
                        continue

                    if direction == "LONG":
                        pnl = (current - entry_price) * shares
                    else:
                        pnl = (entry_price - current) * shares
                    total_unrl += pnl

                    dir_s = "L" if direction == "LONG" else "S"
                    ib_s = "OK" if ib_state in ("FILLED", "ACTIVE") else ib_state[:3]
                    sym_s = symbol[:8]
                    msg += f"{sym_s:<8} {dir_s:>3} {entry_price:>7.1f} {current:>7.1f} {pnl:>+6.0f} {ib_s:>3}\n"

                dash = "\u2500"
                msg += f"{dash * 40}\n"
                msg += f"{'Unrealized':>30} {total_unrl:>+6.0f}\n"
                msg += "</pre>"
            else:
                msg += "\nNo open positions\n"

            # Trade stats
            trades = state.get("trades", [])
            if trades:
                wins = sum(1 for t in trades if t.get("pnl", 0) > 0)
                losses = sum(1 for t in trades if t.get("pnl", 0) <= 0)
                total_trades = len(trades)
                wr = (wins / total_trades * 100) if total_trades > 0 else 0
                realized = sum(t.get("pnl", 0) for t in trades)
                msg += f"\n<b>Stats:</b> {total_trades} trades | {wins}W/{losses}L ({wr:.0f}%) | Real ${realized:+,.0f}\n"

            # Recent exits (last 5)
            if trades:
                recent = trades[-5:]
                msg += "\n<b>Recent exits:</b>\n<pre>"
                for t in reversed(recent):
                    sym = t.get("symbol", "?")[:8]
                    reason_s = short_exit_reason(t.get("exit_reason", "?"))
                    pnl = t.get("pnl", 0)
                    msg += f"{sym:<8} {reason_s}  {pnl:>+.2f}\n"
                msg += "</pre>"

        msg += "\n<i>IB data also in /positions /trades /status</i>"

        await update.message.reply_text(bot._truncate_message(msg), parse_mode="HTML")
    except Exception as e:
        logger.exception(f"Error in cmd_ib: {e}")
        await update.message.reply_text(bot._format_error("obtener IB status"))
