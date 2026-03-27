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


def _build_ib_to_yahoo_map(  # pyright: ignore[reportUnusedFunction]  # used by tests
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
                # Write IB symbols directly (flatten_position uses IB contract symbols)
                ib_close_file = PROJECT_ROOT / "data" / "ib_close_requests.json"
                ib_requests = []
                for p in ib_hb_positions:
                    ib_sym = p.get("symbol", "")
                    ib_requests.append(
                        {
                            "symbol": ib_sym,
                            "shares": p.get("shares", 0),
                            "requested_at": datetime.now(tz=UTC).isoformat(),
                            "reason": "MANUAL_TELEGRAM_ALL",
                        }
                    )

                await asyncio.to_thread(
                    _locked_json_update,
                    ib_close_file,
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
            # Try direct match in heartbeat (user typed IB symbol like GLEN)
            found_hb = [p for p in ib_hb_positions if p.get("symbol") == symbol]
            # Yahoo→IB fallback: FMG.AX→FMG, MET-FUT→MET (bug #46/#176)
            ib_symbol_resolved = symbol
            if not found_hb and ib_hb_positions:
                try:
                    from src.core.symbol_registry import parse_symbol

                    params = parse_symbol(symbol)
                    ib_sym = params.get("symbol", "")
                    if ib_sym and ib_sym != symbol:
                        found_hb = [p for p in ib_hb_positions if p.get("symbol") == ib_sym]
                        if found_hb:
                            ib_symbol_resolved = ib_sym
                except Exception:
                    pass
            if found_hb:
                ib_close_file = PROJECT_ROOT / "data" / "ib_close_requests.json"
                p = found_hb[0]
                shares = p.get("shares", 0)
                ib_req = {
                    "symbol": ib_symbol_resolved,
                    "shares": shares,
                    "requested_at": datetime.now(tz=UTC).isoformat(),
                    "reason": "MANUAL_TELEGRAM",
                }
                await asyncio.to_thread(
                    _locked_json_update,
                    ib_close_file,
                    lambda existing: [*existing, ib_req],
                )
                sym_label = (
                    f"{ib_symbol_resolved} ({symbol})" if ib_symbol_resolved != symbol else symbol
                )
                # Market hours warning
                mkt_note = ""
                try:
                    from src.utils.market_hours import is_market_open

                    if not is_market_open(symbol):
                        mkt_note = (
                            "\n\n\u26a0\ufe0f Market closed — GTC order will execute at next open."
                        )
                except Exception:
                    pass
                msg = (
                    f"<b>Close request queued (IB)</b>\n\n"
                    f"\U0001f4e4 IB: {sym_label}"
                    f" {'LONG' if shares > 0 else 'SHORT'}\n"
                    f"   {abs(shares):.2f} shares"
                    f" @ ${p.get('avg_cost', 0):.2f}\n\n"
                    f"<i>Will be processed in next scan cycle.</i>"
                    f"{mkt_note}"
                )
                await bot._safe_reply(update, msg)
                return
            # Fallback: try Yahoo symbol in paper state (user typed GLEN.L)
            # Extract IB symbol from Yahoo symbol (e.g. GLEN.L → GLEN)
            if ib_state:
                ib_positions = bot._extract_ib_positions(ib_state)
                found_paper = [p for p in ib_positions if p.get("symbol") == symbol]
                if found_paper:
                    # Convert Yahoo symbol back to IB symbol for flatten_position
                    ib_symbol = symbol.split(".")[0].split("-")[0]
                    ib_close_file = PROJECT_ROOT / "data" / "ib_close_requests.json"
                    ib_req = {
                        "symbol": ib_symbol,
                        "shares": float(found_paper[0].get("shares", 0)),
                        "requested_at": datetime.now(tz=UTC).isoformat(),
                        "reason": "MANUAL_TELEGRAM",
                    }
                    await asyncio.to_thread(
                        _locked_json_update,
                        ib_close_file,
                        lambda existing: [*existing, ib_req],
                    )
                    pos = found_paper[0]
                    msg = (
                        f"<b>Close request queued (IB)</b>\n\n"
                        f"\U0001f4e4 IB: {ib_symbol} ({symbol})"
                        f" {pos.get('direction', 'long').upper()}\n"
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

        # Try exact match first, then suffix expansion for truncated /status names
        # (e.g. user types "USDCAD" but position is "USDCAD-FX", or "MET" for "MET-FUT")
        _suffix_candidates = [symbol]
        if not any(symbol.endswith(s) for s in ("-FX", "-FUT", "-CFD", "-USD")):
            _suffix_candidates.extend(
                [f"{symbol}-FX", f"{symbol}-FUT", f"{symbol}-CFD", f"{symbol}-USD"]
            )

        for pname in portfolios_to_check:
            pdata = portfolios_dict.get(pname, {})
            positions = pdata.get("position_details", [])
            logger.info(
                f"Checking {pname}: {len(positions)} positions, symbols: {[p.get('symbol') for p in positions]}"
            )
            for pos in positions:
                pos_symbol = pos.get("symbol")
                logger.info(f"Comparing {pos_symbol!r} == {symbol!r} -> {pos_symbol == symbol}")
                if pos_symbol in _suffix_candidates:
                    closed.append(
                        {
                            "portfolio": pname.upper(),
                            "symbol": pos_symbol,  # Use actual symbol, not user input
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
    """Pause trading: global or per-portfolio.

    Usage:
        /pause        - Pause ALL (global kill switch)
        /pause ALL    - Pause ALL (global kill switch)
        /pause SMT    - Pause SMART only
        /pause CVR    - Pause CARVER only
        /pause CON HYB - Pause multiple portfolios
        /pause IB     - Pause IB execution
    """
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    assert update.message is not None  # narrowed by _has_message
    try:
        from src.utils.pause_manager import (
            PORTFOLIO_KEYS,
            _resolve_name,
            pause_all,
            pause_portfolio,
        )

        text = (update.message.text or "").strip()
        parts = text.split()[1:]  # Remove "/pause"

        if not parts or (len(parts) == 1 and parts[0].upper() == "ALL"):
            # Global pause: STOP_TRADING + all portfolios
            stop_file = PROJECT_ROOT / "STOP_TRADING"
            stop_file.write_text(
                f"PAUSED via Telegram\nTime: {datetime.now(tz=UTC).isoformat()}\nUser: Manual\n"
            )
            pause_all("Manual Telegram pause (ALL)")
            await bot._safe_reply(
                update,
                "\u23f8\ufe0f <b>ALL Trading PAUSED</b>\n\n"
                "\u2022 No new entries for any portfolio\n"
                "\u2022 Existing positions still managed\n"
                "\u2022 Use /resume to restart\n",
            )
            logger.info("ALL trading paused via Telegram")
        else:
            # Per-portfolio pause
            paused_names = []
            unknown = []
            for arg in parts:
                key = _resolve_name(arg)
                if key in PORTFOLIO_KEYS or key == "_ib":
                    pause_portfolio(key, "Manual Telegram pause")
                    paused_names.append(key.upper() if key != "_ib" else "IB")
                else:
                    unknown.append(html.escape(arg))

            msg = ""
            if paused_names:
                names_str = ", ".join(paused_names)
                msg += f"\u23f8\ufe0f <b>PAUSED: {names_str}</b>\n\n"
                msg += "\u2022 No new entries for paused portfolios\n"
                msg += "\u2022 Exits still managed\n"
                msg += f"\u2022 Use /resume {' '.join(p for p in parts if _resolve_name(p) in PORTFOLIO_KEYS or _resolve_name(p) == '_ib')} to restart\n"
            if unknown:
                msg += f"\nUnknown: {', '.join(unknown)}. Use: CON HYB SMT CVR MAX IB ALL"
            if msg:
                await bot._safe_reply(update, msg)
            logger.info("Portfolios paused via Telegram: %s", paused_names)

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
    """Resume trading: global or per-portfolio.

    Usage:
        /resume       - Resume ALL (remove global + all per-portfolio pauses)
        /resume ALL   - Resume ALL
        /resume SMT   - Resume SMART only
        /resume CVR   - Resume CARVER only
        /resume IB    - Resume IB execution
    """
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    assert update.message is not None  # narrowed by _has_message
    try:
        from src.utils.pause_manager import (
            PORTFOLIO_KEYS,
            _resolve_name,
            get_paused_portfolios,
            resume_all,
            resume_portfolio,
        )

        text = (update.message.text or "").strip()
        parts = text.split()[1:]  # Remove "/resume"

        if not parts or (len(parts) == 1 and parts[0].upper() == "ALL"):
            # Global resume: remove STOP_TRADING + all per-portfolio pauses
            stop_file = PROJECT_ROOT / "STOP_TRADING"
            was_global = stop_file.exists()
            if was_global:
                stop_file.unlink()
            count = resume_all()

            if was_global or count > 0:
                await bot._safe_reply(
                    update,
                    "\u25b6\ufe0f <b>ALL Trading RESUMED</b>\n\n"
                    "\u2022 New entries now allowed\n"
                    "\u2022 Normal operations restored\n"
                    + (f"\u2022 {count} portfolio(s) unpaused\n" if count else ""),
                )
                logger.info(
                    "ALL trading resumed via Telegram (global=%s, portfolios=%d)", was_global, count
                )
            else:
                await bot._safe_reply(
                    update,
                    "\u2139\ufe0f Nothing was paused.",
                )
        else:
            # Per-portfolio resume
            resumed = []
            not_paused = []
            unknown = []
            for arg in parts:
                key = _resolve_name(arg)
                if key in PORTFOLIO_KEYS or key == "_ib":
                    if resume_portfolio(key):
                        resumed.append(key.upper() if key != "_ib" else "IB")
                    else:
                        not_paused.append(key.upper() if key != "_ib" else "IB")
                else:
                    unknown.append(html.escape(arg))

            msg = ""
            if resumed:
                msg += f"\u25b6\ufe0f <b>RESUMED: {', '.join(resumed)}</b>\n"
            if not_paused:
                msg += f"\n\u2139\ufe0f Already running: {', '.join(not_paused)}\n"
            if unknown:
                msg += f"\nUnknown: {', '.join(unknown)}. Use: CON HYB SMT CVR MAX IB ALL"

            # Check if there are still paused portfolios
            remaining = get_paused_portfolios()
            if remaining:
                still = [k.upper() for k in remaining]
                msg += f"\n\nStill paused: {', '.join(still)}"

            if msg:
                await bot._safe_reply(update, msg)
            logger.info("Portfolios resumed via Telegram: %s", resumed)

    except Exception as e:
        logger.exception(f"Error in cmd_resume: {e}")
        await bot._safe_reply(update, bot._format_error("reanudar trading"))
