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
import html
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from telegram.ext import ContextTypes

from src.paper_trading.constants import STATE_FILE
from src.telegram.formatters import (
    extract_portfolios as _extract_portfolios,
)
from telegram import Update

if TYPE_CHECKING:
    from collections.abc import Callable

    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent.parent

# File lock import (same as telegram_daemon)
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False


def _locked_json_update(filepath: Path, updater_fn: "Callable[[list[Any]], list[Any]]") -> None:
    """Read a JSON list file, apply updater_fn, and write back -- with file locking.

    Args:
        filepath: Path to the JSON file (must contain a JSON array).
        updater_fn: Function that receives the current list and returns the updated list.
    """

    def _read_existing() -> list[Any]:
        if filepath.exists():
            try:
                result: list[Any] = json.loads(filepath.read_text(encoding="utf-8"))
                return result
            except json.JSONDecodeError:
                return []
        return []

    def _write(data: list[Any]) -> None:
        filepath.write_text(json.dumps(data, indent=2), encoding="utf-8")

    if FILE_LOCK_AVAILABLE:
        lock = filelock.FileLock(str(filepath) + ".lock", timeout=5)  # pyright: ignore[reportPossiblyUnboundVariable]
        with lock:
            _write(updater_fn(_read_existing()))
    else:
        _write(updater_fn(_read_existing()))


def _build_ib_to_yahoo_map(
    ib_state: dict[str, Any] | None,
) -> dict[str, tuple[str, str]]:
    """Build IB contract symbol → (Yahoo symbol, portfolio) mapping from paper state.

    E.g. "GLEN" → ("GLEN.L", "carver"), "M2K" → ("M2K-FUT", "max").
    Strips common suffixes (.L, .T, .DE, -FUT, -FX, etc.) to get the base IB symbol.
    """
    if not ib_state:
        return {}
    result: dict[str, tuple[str, str]] = {}
    for yahoo_sym, bridge in ib_state.get("positions", {}).items():
        portfolio = bridge.get("_portfolio", "")
        # Extract base symbol as IB would see it
        base = yahoo_sym.split(".")[0].split("-")[0]
        result[base] = (yahoo_sym, portfolio)
    return result


# =========================================================================
# /close
# =========================================================================


async def cmd_close(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Manual close position: /close SYMBOL [PORTFOLIO] or /close ALL PORTFOLIO"""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    msg_text = update.message.text if update.message else "N/A"
    logger.info(f"cmd_close handler called with message: {msg_text!r}")
    try:
        from telegram_daemon import async_read_json

        # Parse args manually (MessageHandler doesn't provide context.args)
        parts = msg_text.split() if msg_text else []
        args = parts[1:] if len(parts) > 1 else []
        logger.info(f"cmd_close parsed args: {args!r}")
        if not args:
            await bot._safe_reply(
                update,
                "<b>Usage:</b>\n"
                "<code>/close SYMBOL [PORTFOLIO]</code>\n"
                "<code>/close ALL PORTFOLIO</code>\n\n"
                "<b>Examples:</b>\n"
                "<code>/close AAPL</code> - Close from all\n"
                "<code>/close AAPL CON</code> - Close from CONSERVATIVE\n"
                "<code>/close AAPL IB</code> - Close from IB Live\n"
                "<code>/close ALL CON</code> - Close ALL from CONSERVATIVE\n"
                "<code>/close ALL IB</code> - Close ALL from IB Live",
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
                await bot._safe_reply(
                    update,
                    "<b>Error:</b> Portfolio required for /close ALL\n"
                    "<code>/close ALL CON</code> - Close all from CONSERVATIVE",
                )
                return

            target_portfolio = portfolio_map.get(portfolio_filter)
            if not target_portfolio:
                await bot._safe_reply(update, f"Unknown portfolio: {html.escape(portfolio_filter)}")
                return

            # IB: close all positions — read heartbeat for real TWS positions
            if target_portfolio == "_ib_live_v4":
                ib_connected, ib_hb = bot._check_ib_v4_heartbeat()
                ib_hb_positions = ib_hb.get("positions", []) if ib_connected and ib_hb else []
                if not ib_hb_positions:
                    await bot._safe_reply(update, "No hay posiciones IB activas.")
                    return
                # Map IB symbols → Yahoo symbols via paper state
                ib_state = await bot._read_ib_live_v4_state()
                ib_to_yahoo = _build_ib_to_yahoo_map(ib_state)
                # Build close requests
                close_request_file = PROJECT_ROOT / "data" / "close_requests.json"
                ib_requests = []
                for p in ib_hb_positions:
                    ib_sym = p.get("symbol", "")
                    yahoo_sym, portfolio = ib_to_yahoo.get(ib_sym, (ib_sym, ""))
                    ib_requests.append(
                        {
                            "symbol": yahoo_sym,
                            "portfolio": portfolio,
                            "requested_at": datetime.now(tz=UTC).isoformat(),
                            "reason": "MANUAL_TELEGRAM_ALL",
                        }
                    )

                await asyncio.to_thread(
                    _locked_json_update,
                    close_request_file,
                    lambda existing: existing + ib_requests,
                )
                msg = f"<b>CLOSE ALL IB</b>\n\nQueued {len(ib_requests)} IB positions:\n<pre>"
                for r in ib_requests:
                    msg += f"  {r['symbol'][:10]}\n"
                msg += "</pre>\n<i>Will be processed in next scan cycle.</i>"
                await bot._safe_reply(update, msg)
                await bot._invalidate_state_cache()
                return

            # Paper trading: close all positions from a portfolio
            state = await async_read_json(STATE_FILE)
            if state is None:
                await bot._safe_reply(update, "No state file found.")
                return

            portfolios = _extract_portfolios(state)
            pdata = portfolios.get(target_portfolio, {})
            positions = pdata.get("position_details", [])

            if not positions:
                await bot._safe_reply(update, f"No positions in {portfolio_filter}")
                return

            closed = [
                {
                    "portfolio": target_portfolio.upper(),
                    "symbol": pos.get("symbol"),
                    "direction": pos.get("direction", "long"),
                    "shares": pos.get("shares", 0),
                    "entry_price": pos.get("entry_price", 0),
                }
                for pos in positions
            ]

            close_request_file = PROJECT_ROOT / "data" / "close_requests.json"
            new_requests = [
                {
                    "symbol": c["symbol"],
                    "portfolio": c["portfolio"].lower(),
                    "requested_at": datetime.now(tz=UTC).isoformat(),
                    "reason": "MANUAL_TELEGRAM_ALL",
                }
                for c in closed
            ]

            await asyncio.to_thread(
                _locked_json_update,
                close_request_file,
                lambda existing: existing + new_requests,
            )

            msg = f"<b>CLOSE ALL {html.escape(portfolio_filter)}</b>\n\n"
            msg += f"Queued {len(closed)} positions for close:\n<pre>"
            for c in closed:
                msg += f"  {c['symbol'][:10]:<10} {c['direction'][:5]}\n"
            msg += "</pre>\n<i>Will be processed in next scan cycle.</i>"

            await bot._safe_reply(update, msg)
            return

        # Original single-symbol close logic
        # Validate symbol
        if not symbol or len(symbol) > 15 or not all(c.isalnum() or c in ".-" for c in symbol):
            await bot._safe_reply(update, "Invalid symbol format.")
            return

        # IB: single-symbol close — search heartbeat first, then paper state
        if portfolio_filter and portfolio_map.get(portfolio_filter) == "_ib_live_v4":
            # Check heartbeat for real TWS position matching symbol
            ib_connected, ib_hb = bot._check_ib_v4_heartbeat()
            ib_hb_positions = ib_hb.get("positions", []) if ib_connected and ib_hb else []
            # Search by IB symbol (exact match) or Yahoo symbol via paper state
            ib_state = await bot._read_ib_live_v4_state()
            ib_to_yahoo = _build_ib_to_yahoo_map(ib_state)
            # Try direct match in heartbeat (user typed IB symbol like GLEN)
            found_hb = [p for p in ib_hb_positions if p.get("symbol") == symbol]
            if found_hb:
                yahoo_sym, portfolio = ib_to_yahoo.get(symbol, (symbol, ""))
                close_request_file = PROJECT_ROOT / "data" / "close_requests.json"
                ib_req = {
                    "symbol": yahoo_sym,
                    "portfolio": portfolio,
                    "requested_at": datetime.now(tz=UTC).isoformat(),
                    "reason": "MANUAL_TELEGRAM",
                }
                await asyncio.to_thread(
                    _locked_json_update,
                    close_request_file,
                    lambda existing: [*existing, ib_req],
                )
                p = found_hb[0]
                shares = p.get("shares", 0)
                msg = (
                    f"<b>Close request queued (IB)</b>\n\n"
                    f"\U0001f4e4 IB: {symbol} {'LONG' if shares > 0 else 'SHORT'}\n"
                    f"   {abs(shares):.2f} shares @ ${p.get('avg_cost', 0):.2f}\n\n"
                    f"<i>Will be processed in next scan cycle.</i>"
                )
                await bot._safe_reply(update, msg)
                return
            # Fallback: try Yahoo symbol in paper state (user typed GLEN.L)
            if ib_state:
                ib_positions = bot._extract_ib_positions(ib_state)
                found_paper = [p for p in ib_positions if p.get("symbol") == symbol]
                if found_paper:
                    bridge = ib_state["positions"].get(symbol, {})
                    close_request_file = PROJECT_ROOT / "data" / "close_requests.json"
                    ib_req = {
                        "symbol": symbol,
                        "portfolio": bridge.get("_portfolio", ""),
                        "requested_at": datetime.now(tz=UTC).isoformat(),
                        "reason": "MANUAL_TELEGRAM",
                    }
                    await asyncio.to_thread(
                        _locked_json_update,
                        close_request_file,
                        lambda existing: [*existing, ib_req],
                    )
                    pos = found_paper[0]
                    msg = (
                        f"<b>Close request queued (IB)</b>\n\n"
                        f"\U0001f4e4 IB: {symbol} {pos.get('direction', 'long').upper()}\n"
                        f"   {float(pos.get('shares', 0)):.2f} shares"
                        f" @ ${float(pos.get('entry_price', 0)):.2f}\n\n"
                        f"<i>Will be processed in next scan cycle.</i>"
                    )
                    await bot._safe_reply(update, msg)
                    return
            # Not found anywhere
            all_ib_syms = [p.get("symbol") for p in ib_hb_positions]
            await bot._safe_reply(
                update,
                f"No IB position for {html.escape(symbol)}.\nIB symbols: {all_ib_syms}",
            )
            return

        # Paper trading: single-symbol close
        state = await async_read_json(STATE_FILE)
        if state is None:
            await bot._safe_reply(update, "No state file found or read error.")
            return

        portfolios_dict = _extract_portfolios(state)

        closed = []
        portfolios_to_check = ["conservative", "hybrid", "smart", "carver", "max"]

        if portfolio_filter:
            target_portfolio = portfolio_map.get(portfolio_filter)
            if not target_portfolio:
                await bot._safe_reply(update, f"Unknown portfolio: {html.escape(portfolio_filter)}")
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
                logger.info(f"Comparing {pos_symbol!r} == {symbol!r} -> {pos_symbol == symbol}")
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
            logger.info(
                f"No position found for {symbol!r}. Searched: {portfolios_to_check}, "
                f"Found symbols: {all_symbols}"
            )
            await bot._safe_reply(update, f"No position found for {html.escape(symbol)}.")
            return

        # Write close request file
        close_request_file = PROJECT_ROOT / "data" / "close_requests.json"
        new_requests = [
            {
                "symbol": c["symbol"],
                "portfolio": c["portfolio"].lower(),
                "requested_at": datetime.now(tz=UTC).isoformat(),
                "reason": "MANUAL_TELEGRAM",
            }
            for c in closed
        ]

        await asyncio.to_thread(
            _locked_json_update,
            close_request_file,
            lambda existing: existing + new_requests,
        )

        # Invalidate state cache after close request
        await bot._invalidate_state_cache()

        msg = "<b>Close request queued</b>\n\n"
        for c in closed:
            msg += f"\U0001f4e4 {c['portfolio']}: {c['symbol']} {c['direction'].upper()}\n"
            msg += f"   {c['shares']:.2f} shares @ ${c['entry_price']:.2f}\n"

        # NOTE (v3.103.0): IB auto-close removed — IB positions are paper positions
        # with ib_execution. Closing from paper automatically handles IB side.

        msg += "\n<i>Will be processed in next scan cycle.</i>"

        await bot._safe_reply(update, msg)

    except Exception as e:
        logger.exception(f"Error in cmd_close: {e}")
        await bot._safe_reply(update, bot._format_error("cerrar posicion"))


# =========================================================================
# /pause
# =========================================================================


async def cmd_pause(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Pause trading: creates STOP_TRADING file to halt all new entries."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    try:
        stop_file = PROJECT_ROOT / "STOP_TRADING"
        stop_file.write_text(
            f"PAUSED via Telegram\nTime: {datetime.now(tz=UTC).isoformat()}\nUser: Manual pause\n"
        )
        await bot._safe_reply(
            update,
            "\u23f8\ufe0f <b>Trading PAUSED</b>\n\n"
            "\u2022 No new entries will be taken\n"
            "\u2022 Existing positions still managed\n"
            "\u2022 Use /resume to restart\n\n"
            "<i>STOP_TRADING file created</i>",
        )
        logger.info("Trading paused via Telegram command")
    except Exception as e:
        logger.exception(f"Error in cmd_pause: {e}")
        await bot._safe_reply(update, bot._format_error("pausar trading"))


# =========================================================================
# /resume
# =========================================================================


async def cmd_resume(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Resume trading: removes STOP_TRADING file to allow new entries."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    try:
        stop_file = PROJECT_ROOT / "STOP_TRADING"
        if stop_file.exists():
            stop_file.unlink()
            await bot._safe_reply(
                update,
                "\u25b6\ufe0f <b>Trading RESUMED</b>\n\n"
                "\u2022 New entries are now allowed\n"
                "\u2022 Normal trading operations restored\n\n"
                "<i>STOP_TRADING file removed</i>",
            )
            logger.info("Trading resumed via Telegram command")
        else:
            await bot._safe_reply(
                update,
                "\u2139\ufe0f Trading was not paused.\nNo STOP_TRADING file found.",
            )
    except Exception as e:
        logger.exception(f"Error in cmd_resume: {e}")
        await bot._safe_reply(update, bot._format_error("reanudar trading"))
