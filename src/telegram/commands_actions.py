"""
Action command handlers for the Telegram trading bot.

Extracted from telegram_daemon.py (Phase 6 of 7-phase refactor).

Commands:
- cmd_close: Close positions (paper or IB)
- cmd_pause: Pause trading (kill switch)
- cmd_resume: Resume trading

All functions are async and receive (update, context, bot) where bot is the
TradingTelegramBot instance that holds state, config, and helper methods.
"""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from src.paper_trading.constants import STATE_FILE
from src.telegram.formatters import (
    extract_portfolios as _extract_portfolios,
)
from telegram import Update
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)

# File lock import (same as telegram_daemon)
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False


# =========================================================================
# /close
# =========================================================================


async def cmd_close(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Manual close position: /close SYMBOL [PORTFOLIO] or /close ALL PORTFOLIO"""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    msg_text = update.message.text if update.message else "N/A"
    logger.info(f"cmd_close handler called with message: '{msg_text}'")
    try:
        from telegram_daemon import async_read_json

        # Parse args manually (MessageHandler doesn't provide context.args)
        parts = msg_text.split() if msg_text else []
        args = parts[1:] if len(parts) > 1 else []
        logger.info(f"cmd_close parsed args: {args}")
        if not args:
            await update.message.reply_text(  # type: ignore[union-attr]
                "<b>Usage:</b>\n"
                "<code>/close SYMBOL [PORTFOLIO]</code>\n"
                "<code>/close ALL PORTFOLIO</code>\n\n"
                "<b>Examples:</b>\n"
                "<code>/close AAPL</code> - Close from all\n"
                "<code>/close AAPL CON</code> - Close from CONSERVATIVE\n"
                "<code>/close AAPL IB</code> - Close from IB Live\n"
                "<code>/close ALL CON</code> - Close ALL from CONSERVATIVE\n"
                "<code>/close ALL IB</code> - Close ALL from IB Live",
                parse_mode="HTML",
            )
            return

        symbol = args[0].upper()
        portfolio_filter = args[1].upper() if len(args) > 1 else None

        # Map abbreviations
        portfolio_map = {
            "CON": "conservative",
            "CONSERVATIVE": "conservative",
            "HYBRID": "hybrid",
            "HYB": "hybrid",
            "SMART": "smart",
            "SMT": "smart",
            "CARVER": "carver",
            "CVR": "carver",
            "V": "carver",
            "MAX": "max",
            "M": "max",
            "IB": "_ib_live_v4",
        }

        # Handle /close ALL PORTFOLIO
        if symbol == "ALL":
            if not portfolio_filter:
                await update.message.reply_text(  # type: ignore[union-attr]
                    "<b>Error:</b> Portfolio required for /close ALL\n"
                    "<code>/close ALL CON</code> - Close all from CONSERVATIVE",
                    parse_mode="HTML",
                )
                return

            target_portfolio = portfolio_map.get(portfolio_filter)
            if not target_portfolio:
                await update.message.reply_text(  # type: ignore[union-attr]
                    f"Unknown portfolio: {portfolio_filter}"
                )
                return

            # IB Live V4: close all positions
            if target_portfolio == "_ib_live_v4":
                ib_state = await bot._read_ib_live_v4_state()
                if not ib_state:
                    await update.message.reply_text(  # type: ignore[union-attr]
                        "IB Live V4 state not found."
                    )
                    return
                ib_positions = bot._extract_ib_positions(ib_state)
                if not ib_positions:
                    await update.message.reply_text(  # type: ignore[union-attr]
                        "No IB positions to close."
                    )
                    return
                ib_close_file = (
                    Path(__file__).parent.parent.parent
                    / "data"
                    / "ib_close_requests.json"
                )
                ib_requests = [
                    {
                        "symbol": p["symbol"],
                        "requested_at": datetime.now().isoformat(),
                        "reason": "MANUAL_TELEGRAM_ALL",
                    }
                    for p in ib_positions
                ]

                def write_ib_bulk():
                    existing = []
                    if FILE_LOCK_AVAILABLE:
                        lock = filelock.FileLock(  # pyright: ignore[reportPossiblyUnboundVariable]
                            str(ib_close_file) + ".lock", timeout=5
                        )
                        with lock:
                            if ib_close_file.exists():
                                try:
                                    existing = json.loads(
                                        ib_close_file.read_text(encoding="utf-8")
                                    )
                                except json.JSONDecodeError:
                                    existing = []
                            existing.extend(ib_requests)
                            ib_close_file.write_text(
                                json.dumps(existing, indent=2), encoding="utf-8"
                            )
                    else:
                        if ib_close_file.exists():
                            try:
                                existing = json.loads(
                                    ib_close_file.read_text(encoding="utf-8")
                                )
                            except json.JSONDecodeError:
                                existing = []
                        existing.extend(ib_requests)
                        ib_close_file.write_text(
                            json.dumps(existing, indent=2), encoding="utf-8"
                        )

                await asyncio.to_thread(write_ib_bulk)
                msg = f"<b>CLOSE ALL IB</b>\n\nQueued {len(ib_requests)} IB positions:\n<pre>"
                for r in ib_requests:
                    msg += f"  {r['symbol'][:10]}\n"
                msg += "</pre>\n<i>Will be processed in next IB scan cycle.</i>"
                await update.message.reply_text(msg, parse_mode="HTML")  # type: ignore[union-attr]
                return

            # Paper trading: close all positions from a portfolio
            state = await async_read_json(STATE_FILE)
            if state is None:
                await update.message.reply_text(  # type: ignore[union-attr]
                    "No state file found."
                )
                return

            portfolios = _extract_portfolios(state)
            pdata = portfolios.get(target_portfolio, {})
            positions = pdata.get("position_details", [])

            if not positions:
                await update.message.reply_text(f"No positions in {portfolio_filter}")  # type: ignore[union-attr]
                return

            closed = []
            for pos in positions:
                closed.append(
                    {
                        "portfolio": target_portfolio.upper(),
                        "symbol": pos.get("symbol"),
                        "direction": pos.get("direction", "long"),
                        "shares": pos.get("shares", 0),
                        "entry_price": pos.get("entry_price", 0),
                    }
                )

            close_request_file = (
                Path(__file__).parent.parent.parent / "data" / "close_requests.json"
            )

            def write_bulk_close_requests():
                requests = []
                if FILE_LOCK_AVAILABLE:
                    lock = filelock.FileLock(  # pyright: ignore[reportPossiblyUnboundVariable]
                        str(close_request_file) + ".lock", timeout=5
                    )
                    with lock:
                        if close_request_file.exists():
                            try:
                                requests = json.loads(
                                    close_request_file.read_text(encoding="utf-8")
                                )
                            except json.JSONDecodeError:
                                requests = []

                        for c in closed:
                            requests.append(
                                {
                                    "symbol": c["symbol"],
                                    "portfolio": c["portfolio"].lower(),
                                    "requested_at": datetime.now().isoformat(),
                                    "reason": "MANUAL_TELEGRAM_ALL",
                                }
                            )

                        close_request_file.write_text(
                            json.dumps(requests, indent=2), encoding="utf-8"
                        )
                else:
                    if close_request_file.exists():
                        try:
                            requests = json.loads(
                                close_request_file.read_text(encoding="utf-8")
                            )
                        except json.JSONDecodeError:
                            requests = []

                    for c in closed:
                        requests.append(
                            {
                                "symbol": c["symbol"],
                                "portfolio": c["portfolio"].lower(),
                                "requested_at": datetime.now().isoformat(),
                                "reason": "MANUAL_TELEGRAM_ALL",
                            }
                        )

                    close_request_file.write_text(
                        json.dumps(requests, indent=2), encoding="utf-8"
                    )

            await asyncio.to_thread(write_bulk_close_requests)

            msg = f"<b>CLOSE ALL {portfolio_filter}</b>\n\n"
            msg += f"Queued {len(closed)} positions for close:\n<pre>"
            for c in closed:
                msg += f"  {c['symbol'][:10]:<10} {c['direction'][:5]}\n"
            msg += "</pre>\n<i>Will be processed in next scan cycle.</i>"

            await update.message.reply_text(msg, parse_mode="HTML")  # type: ignore[union-attr]
            return

        # Original single-symbol close logic
        # Validate symbol
        if (
            not symbol
            or len(symbol) > 15
            or not all(c.isalnum() or c in ".-" for c in symbol)
        ):
            await update.message.reply_text(  # type: ignore[union-attr]
                "Invalid symbol format."
            )
            return

        # IB Live V4: single-symbol close
        if portfolio_filter and portfolio_map.get(portfolio_filter) == "_ib_live_v4":
            ib_state = await bot._read_ib_live_v4_state()
            if not ib_state:
                await update.message.reply_text(  # type: ignore[union-attr]
                    "IB Live V4 state not found."
                )
                return
            ib_positions = bot._extract_ib_positions(ib_state)
            found = [p for p in ib_positions if p.get("symbol") == symbol]
            if not found:
                all_ib_syms = [p.get("symbol") for p in ib_positions]
                await update.message.reply_text(  # type: ignore[union-attr]
                    f"No IB position for {symbol}.\nIB symbols: {all_ib_syms}"
                )
                return
            ib_close_file = (
                Path(__file__).parent.parent.parent / "data" / "ib_close_requests.json"
            )
            ib_req = {
                "symbol": symbol,
                "requested_at": datetime.now().isoformat(),
                "reason": "MANUAL_TELEGRAM",
            }

            def write_ib_single():
                existing = []
                if FILE_LOCK_AVAILABLE:
                    lock = filelock.FileLock(str(ib_close_file) + ".lock", timeout=5)  # pyright: ignore[reportPossiblyUnboundVariable]
                    with lock:
                        if ib_close_file.exists():
                            try:
                                existing = json.loads(
                                    ib_close_file.read_text(encoding="utf-8")
                                )
                            except json.JSONDecodeError:
                                existing = []
                        existing.append(ib_req)
                        ib_close_file.write_text(
                            json.dumps(existing, indent=2), encoding="utf-8"
                        )
                else:
                    if ib_close_file.exists():
                        try:
                            existing = json.loads(
                                ib_close_file.read_text(encoding="utf-8")
                            )
                        except json.JSONDecodeError:
                            existing = []
                    existing.append(ib_req)
                    ib_close_file.write_text(
                        json.dumps(existing, indent=2), encoding="utf-8"
                    )

            await asyncio.to_thread(write_ib_single)
            pos = found[0]
            msg = (
                f"<b>Close request queued (IB)</b>\n\n"
                f"\U0001f4e4 IB: {symbol} {pos.get('direction', 'long').upper()}\n"
                f"   {float(pos.get('shares', 0)):.2f} shares @ ${float(pos.get('entry_price', 0)):.2f}\n\n"
                f"<i>Will be processed in next IB scan cycle.</i>"
            )
            await update.message.reply_text(msg, parse_mode="HTML")  # type: ignore[union-attr]
            return

        # Paper trading: single-symbol close
        state = await async_read_json(STATE_FILE)
        if state is None:
            await update.message.reply_text(  # type: ignore[union-attr]
                "No state file found or read error."
            )
            return

        portfolios_dict = _extract_portfolios(state)

        closed = []
        portfolios_to_check = ["conservative", "hybrid", "smart", "carver", "max"]

        if portfolio_filter:
            target_portfolio = portfolio_map.get(portfolio_filter)
            if not target_portfolio:
                await update.message.reply_text(  # type: ignore[union-attr]
                    f"Unknown portfolio: {portfolio_filter}"
                )
                return
            portfolios_to_check = [target_portfolio]

        for pname in portfolios_to_check:
            pdata = portfolios_dict.get(pname, {})
            positions = pdata.get("position_details", [])
            logger.info(
                f"Checking {pname}: {len(positions)} positions, symbols: {[p.get('symbol') for p in positions]}"
            )
            for pos in positions:
                pos_symbol = pos.get("symbol")
                logger.info(
                    f"Comparing '{pos_symbol}' == '{symbol}' -> {pos_symbol == symbol}"
                )
                if pos_symbol == symbol:
                    closed.append(
                        {
                            "portfolio": pname.upper(),
                            "symbol": symbol,
                            "direction": pos.get("direction", "long"),
                            "shares": pos.get("shares", 0),
                            "entry_price": pos.get("entry_price", 0),
                        }
                    )

        if not closed:
            all_symbols = []
            for pname in portfolios_to_check:
                pdata = portfolios_dict.get(pname, {})
                positions = pdata.get("position_details", [])
                all_symbols.extend([f"{pname}: {p.get('symbol')}" for p in positions])
            debug_info = (
                f"\nSearched: {portfolios_to_check}\nFound symbols: {all_symbols}"
            )
            await update.message.reply_text(  # type: ignore[union-attr]
                f"No position found for {symbol}.{debug_info}"
            )
            return

        # Write close request file
        close_request_file = (
            Path(__file__).parent.parent.parent / "data" / "close_requests.json"
        )

        def write_close_requests():
            requests = []
            if FILE_LOCK_AVAILABLE:
                lock = filelock.FileLock(str(close_request_file) + ".lock", timeout=5)  # pyright: ignore[reportPossiblyUnboundVariable]
                with lock:
                    if close_request_file.exists():
                        try:
                            requests = json.loads(
                                close_request_file.read_text(encoding="utf-8")
                            )
                        except json.JSONDecodeError:
                            requests = []

                    for c in closed:
                        requests.append(
                            {
                                "symbol": c["symbol"],
                                "portfolio": c["portfolio"].lower(),
                                "requested_at": datetime.now().isoformat(),
                                "reason": "MANUAL_TELEGRAM",
                            }
                        )

                    close_request_file.write_text(
                        json.dumps(requests, indent=2), encoding="utf-8"
                    )
            else:
                if close_request_file.exists():
                    try:
                        requests = json.loads(
                            close_request_file.read_text(encoding="utf-8")
                        )
                    except json.JSONDecodeError:
                        requests = []

                for c in closed:
                    requests.append(
                        {
                            "symbol": c["symbol"],
                            "portfolio": c["portfolio"].lower(),
                            "requested_at": datetime.now().isoformat(),
                            "reason": "MANUAL_TELEGRAM",
                        }
                    )

                close_request_file.write_text(
                    json.dumps(requests, indent=2), encoding="utf-8"
                )

        await asyncio.to_thread(write_close_requests)

        # Invalidate state cache after close request
        await bot._invalidate_state_cache()

        msg = "<b>Close request queued</b>\n\n"
        for c in closed:
            msg += (
                f"\U0001f4e4 {c['portfolio']}: {c['symbol']} {c['direction'].upper()}\n"
            )
            msg += f"   {c['shares']:.2f} shares @ ${c['entry_price']:.2f}\n"

        # Also close from IB if no specific portfolio was requested
        # (previously /close SYMBOL only closed paper, requiring separate
        # /close SYMBOL IB — now it closes both automatically)
        if not portfolio_filter:
            ib_state = await bot._read_ib_live_v4_state()
            if ib_state:
                ib_positions = bot._extract_ib_positions(ib_state)
                ib_found = [p for p in ib_positions if p.get("symbol") == symbol]
                if ib_found:
                    ib_close_file = (
                        Path(__file__).parent.parent.parent
                        / "data"
                        / "ib_close_requests.json"
                    )
                    ib_req = {
                        "symbol": symbol,
                        "requested_at": datetime.now().isoformat(),
                        "reason": "MANUAL_TELEGRAM",
                    }

                    def write_ib_close():
                        existing = []
                        if FILE_LOCK_AVAILABLE:
                            lock = filelock.FileLock(  # pyright: ignore[reportPossiblyUnboundVariable]
                                str(ib_close_file) + ".lock", timeout=5
                            )
                            with lock:
                                if ib_close_file.exists():
                                    try:
                                        existing = json.loads(
                                            ib_close_file.read_text(encoding="utf-8")
                                        )
                                    except json.JSONDecodeError:
                                        existing = []
                                existing.append(ib_req)
                                ib_close_file.write_text(
                                    json.dumps(existing, indent=2), encoding="utf-8"
                                )
                        else:
                            if ib_close_file.exists():
                                try:
                                    existing = json.loads(
                                        ib_close_file.read_text(encoding="utf-8")
                                    )
                                except json.JSONDecodeError:
                                    existing = []
                            existing.append(ib_req)
                            ib_close_file.write_text(
                                json.dumps(existing, indent=2), encoding="utf-8"
                            )

                    await asyncio.to_thread(write_ib_close)
                    ib_pos = ib_found[0]
                    msg += (
                        f"\U0001f4e4 IB: {symbol} "
                        f"{ib_pos.get('direction', 'long').upper()}\n"
                        f"   {float(ib_pos.get('shares', 0)):.2f} shares "
                        f"@ ${float(ib_pos.get('entry_price', 0)):.2f}\n"
                    )

        msg += "\n<i>Will be processed in next scan cycle.</i>"

        await update.message.reply_text(msg, parse_mode="HTML")  # type: ignore[union-attr]

    except Exception as e:
        logger.exception(f"Error in cmd_close: {e}")
        await update.message.reply_text(bot._format_error("cerrar posicion"))  # type: ignore[union-attr]


# =========================================================================
# /pause
# =========================================================================


async def cmd_pause(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Pause trading: creates STOP_TRADING file to halt all new entries."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    try:
        stop_file = Path(__file__).parent.parent.parent / "STOP_TRADING"
        stop_file.write_text(
            f"PAUSED via Telegram\n"
            f"Time: {datetime.now().isoformat()}\n"
            f"User: Manual pause\n"
        )
        await update.message.reply_text(  # type: ignore[union-attr]
            "\u23f8\ufe0f <b>Trading PAUSED</b>\n\n"
            "\u2022 No new entries will be taken\n"
            "\u2022 Existing positions still managed\n"
            "\u2022 Use /resume to restart\n\n"
            "<i>STOP_TRADING file created</i>",
            parse_mode="HTML",
        )
        logger.info("Trading paused via Telegram command")
    except Exception as e:
        logger.exception(f"Error in cmd_pause: {e}")
        await update.message.reply_text(bot._format_error("pausar trading"))  # type: ignore[union-attr]


# =========================================================================
# /resume
# =========================================================================


async def cmd_resume(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Resume trading: removes STOP_TRADING file to allow new entries."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    try:
        stop_file = Path(__file__).parent.parent.parent / "STOP_TRADING"
        if stop_file.exists():
            stop_file.unlink()
            await update.message.reply_text(  # type: ignore[union-attr]
                "\u25b6\ufe0f <b>Trading RESUMED</b>\n\n"
                "\u2022 New entries are now allowed\n"
                "\u2022 Normal trading operations restored\n\n"
                "<i>STOP_TRADING file removed</i>",
                parse_mode="HTML",
            )
            logger.info("Trading resumed via Telegram command")
        else:
            await update.message.reply_text(  # type: ignore[union-attr]
                "\u2139\ufe0f Trading was not paused.\n" "No STOP_TRADING file found.",
                parse_mode="HTML",
            )
    except Exception as e:
        logger.exception(f"Error in cmd_resume: {e}")
        await update.message.reply_text(bot._format_error("reanudar trading"))  # type: ignore[union-attr]
