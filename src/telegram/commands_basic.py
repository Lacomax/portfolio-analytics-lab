"""
Basic command handlers for the Telegram trading bot.

Extracted from telegram_daemon.py (Phase 2 of 7-phase refactor).

Commands:
- cmd_help / cmd_start: Show help text
- cmd_status: Portfolio status overview
- cmd_positions: Open positions with P&L
- cmd_trades: Trade history
- handle_unknown: Catch-all for unrecognized messages

All functions are async and receive (update, context, bot) where bot is the
TradingTelegramBot instance that holds state, config, and helper methods.
"""

import html
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from telegram.ext import ContextTypes

from src.core.commission import calculate_overnight_fee, count_overnights
from src.telegram._db_helpers import get_trading_db, trade_row_to_dict
from src.telegram.formatters import (
    extract_portfolios as _extract_portfolios,
)
from src.telegram.formatters import (
    format_duration,
    format_entry_time,
    format_shares,
    market_sort_key,
    short_exit_reason,
)
from src.utils.symbol_utils import get_market_prefix
from src.utils.trade_stats import calc_sharpe_ratio
from telegram import ReplyKeyboardMarkup, Update

if TYPE_CHECKING:
    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)

TRADING_QUOTES: tuple[str, ...] = (
    # Livermore
    "The market doesn't owe you anything.",
    "In trading, the impossible happens about twice a year.",
    "Markets are never wrong; opinions are. — Jesse Livermore",
    "A loss never bothers me after I take it. I forget it overnight. — Jesse Livermore",
    "Big money is not in the buying or selling, but in the waiting. — Jesse Livermore",
    "There is nothing new in Wall Street. — Jesse Livermore",
    "The game taught me the game, and didn't spare the rod. — Jesse Livermore",
    # Buffett
    "Risk comes from not knowing what you're doing. — Warren Buffett",
    "Be fearful when others are greedy, and greedy when others are fearful. — Warren Buffett",
    "The stock market transfers money from the active to the patient. — Warren Buffett",
    "Price is what you pay. Value is what you get. — Warren Buffett",
    "Our favorite holding period is forever. — Warren Buffett",
    # Soros
    "It's not whether you're right or wrong, but how much you make when right and lose when wrong. — George Soros",
    "Markets are constantly in a state of uncertainty and flux. — George Soros",
    "If investing is entertaining, you're probably not making money. — George Soros",
    # Graham
    "The intelligent investor sells to optimists and buys from pessimists. — Benjamin Graham",
    "Short run: voting machine. Long run: weighing machine. — Benjamin Graham",
    "The investor's chief problem is himself. — Benjamin Graham",
    # Lynch
    "The real key to making money in stocks is not to get scared out of them. — Peter Lynch",
    "Know what you own, and know why you own it. — Peter Lynch",
    "Far more money has been lost by investors preparing for corrections than in the corrections themselves. — Peter Lynch",
    # Dalio
    "He who lives by the crystal ball will eat shattered glass. — Ray Dalio",
    "Pain + Reflection = Progress. — Ray Dalio",
    "Diversifying well is the most important thing to invest well. — Ray Dalio",
    # Tudor Jones / Seykota / Wyckoff
    "The most important rule of trading is to play great defense, not great offense. — Paul Tudor Jones",
    "Losers average losers. — Paul Tudor Jones",
    "The elements of good trading are: cutting losses, cutting losses, and cutting losses. — Ed Seykota",
    "The tape tells the truth, but only to those who have learned to read it. — Richard Wyckoff",
    # Templeton
    "Bulls markets are born on pessimism, grow on skepticism, mature on optimism, and die on euphoria. — John Templeton",
    "The four most dangerous words in investing: 'this time it's different.' — John Templeton",
    # Munger / Taleb / Keynes
    "Invert, always invert. — Charlie Munger",
    "The big money is not in the buying and the selling, but in the waiting. — Charlie Munger",
    "Missing a train is only painful if you run after it. — Nassim Taleb",
    "The market can stay irrational longer than you can stay solvent. — John Maynard Keynes",
    # Proverbs / general wisdom
    "The trend is your friend until the end.",
    "Cut your losses short, let your winners run.",
    "Plan your trade and trade your plan.",
    "The stock doesn't know you own it.",
    "Time in the market beats timing the market.",
    "Bulls make money, bears make money, pigs get slaughtered.",
    "Hope is not a strategy.",
    "The bravest thing to do in markets is often nothing at all.",
    "If you can't take a small loss, sooner or later you'll take the mother of all losses.",
    "Your worst trades will teach you more than your best ones.",
    "Good trades don't always work; bad trades sometimes do.",
)

# Telegram config constants - imported at module level to avoid circular imports
# These are set once when telegram_daemon.py loads its config
_TG_MAX_TRADES_DISPLAY = 8
_TG_MAX_POSITIONS_PER_PORTFOLIO = 5


def _set_config(max_trades: int, max_positions: int) -> None:  # pyright: ignore[reportUnusedFunction]
    """Set module-level config values (called once from telegram_daemon.py)."""
    global _TG_MAX_TRADES_DISPLAY, _TG_MAX_POSITIONS_PER_PORTFOLIO
    _TG_MAX_TRADES_DISPLAY = max_trades
    _TG_MAX_POSITIONS_PER_PORTFOLIO = max_positions


# Persistent reply keyboard — shown below text input after /start
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["Status", "Signals", "Positions"],
        ["Trades", "Daily", "Help"],
    ],
    resize_keyboard=True,
    is_persistent=True,
)

# Map button text → command name (used by handle_unknown to route)
BUTTON_COMMANDS: dict[str, str] = {
    "Status": "status",
    "Signals": "signals",
    "Positions": "positions",
    "Trades": "trades",
    "Daily": "daily",
    "Help": "help",
}


# =========================================================================
# /start and /help
# =========================================================================


async def cmd_start(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show compact command list and activate persistent keyboard."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    msg = (
        "<b>Trading Bot V4</b>\n\n"
        "<b>Status:</b>\n"
        "/status - 6 portfolios (incl IB Live)\n"
        "/positions - Posiciones abiertas\n"
        "/trades - Historial de trades\n"
        "/signals - Senales real-time\n"
        "/regime - Regimen + sectores\n"
        "/calendar - Horarios y eventos\n\n"
        "<b>Analisis:</b>\n"
        "/analyze SYM - Analizar simbolo\n"
        "/metrics - Metricas unificadas\n"
        "/daily [N] - P&L diario (trades cerrados)\n"
        "/slippage - Calidad de ejecucion (TCA)\n\n"
        "<b>Control:</b>\n"
        "/close SYM [PORT] - Cerrar pos\n"
        "/close SYM IB - Cerrar pos IB\n"
        "/close ALL PORT - Cerrar portfolio\n"
        "/pause [ALL|CON|SMT|...] - Pausar\n"
        "/resume [ALL|CON|SMT|...] - Reanudar\n\n"
        "/help full - Ver detalles\n"
    )
    await update.message.reply_text(  # type: ignore[union-attr]
        msg, parse_mode="HTML", reply_markup=MAIN_KEYBOARD
    )


async def cmd_help(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show help. /help full shows detailed explanations."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return

    # Check for /help full
    msg_text = update.message.text if update.message else ""
    show_full = "full" in (msg_text or "").lower()

    if not show_full:
        await cmd_start(update, context, bot)
        return

    # Detailed help message (2026-02-07: updated for 6 portfolios incl IB)
    msg = """<b>AYUDA DETALLADA</b>

<b>/status</b>
Muestra 6 portfolios comparados (incl IB Live):
\u2022 CON: Conservative (filtros estrictos)
\u2022 HYB: Hybrid (CARVER stocks, SMART crypto)
\u2022 SMT: SMART (A1-A5 features activos)
\u2022 CVR: CARVER (Volatility targeting)
\u2022 MAX: Maximum (all features enabled)
\u2022 IB: IB Live V4 (real broker)

<b>/positions</b>
Posiciones abiertas con:
\u2022 Qty: Shares/coins compacto
\u2022 P&L y % cambio
\u2022 Status: SEC=secured, BE=breakeven

<b>/signals</b>
Senales por mercado (US, Crypto, Europa...)
\u2022 Score, R:R, ER (Efficiency Ratio)
\u2022 Flags: c=CON h=HYB s=SMART k=CARVER m=MAX
\u2022 letter=would enter/holding -=no !=corr

<b>/regime</b> o <b>/regime SYMBOL</b>
Sin simbolo: Regimen global (SPY/BTC) + sectores
Con simbolo: Info especifica del simbolo
\u2022 Region y sector proxy
\u2022 Global + sector regime
\u2022 Decision (allowed/blocked)
\u2022 Mapping tier (override/built-in/auto)

<b>/analyze SYMBOL</b>
Analisis completo de un simbolo:
\u2022 Mercado, nombre completo
\u2022 Score, R:R, componentes
\u2022 Filtros entry (ER, Vol, R:R)
\u2022 Posiciones abiertas en portfolios

<b>/metrics</b>
Tabla unificada de metricas (columnas=portfolios):
\u2022 Trades, W/L, WR%, P&L, Profit Factor
\u2022 Expectancy: $ promedio por trade
\u2022 Kelly%: Optimal position sizing
\u2022 Avg R: Risk-adjusted return
\u2022 MaxLoss: Racha maxima de perdidas
\u2022 Alpha Decay: Sharpe/WR 30d vs 6m
Muestra alerta si hay degradacion
Incluye IB Live si tiene trades

<b>/daily [N]</b>
P&amp;L diario de trades CERRADOS (ultimos N dias).
Nota: /status incluye P&amp;L no realizado (posiciones
abiertas), por eso los totales pueden diferir.

<b>/trades [PORT]</b>
Historial de trades (ultimos 8 por portfolio).
\u2022 /trades - Todos los portfolios
\u2022 /trades MAX - Solo MAX (todas las trades)
\u2022 /trades IB - Solo IB Live
Cada trade muestra: SL, MAE, MFE, TP

<b>/slippage</b>
Transaction cost analysis (TCA):
\u2022 Slippage entry/exit por portfolio
\u2022 Commission impact analysis

<b>/close SYMBOL [PORT]</b>
<b>/close ALL PORT</b>
Cerrar posiciones manualmente:
\u2022 /close AAPL - de todos (paper)
\u2022 /close AAPL CON - solo CON
\u2022 /close AAPL IB - posicion IB Live
\u2022 /close ALL IB - todo IB Live
\u2022 /close ALL CON - todo CON

<b>/pause /resume</b>
Kill switch - para trading
"""

    await bot._safe_reply(update, msg)


async def handle_unknown(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Handle non-command messages: route keyboard buttons or show help."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    msg_text = (update.message.text or "").strip() if update.message else ""

    # Route persistent keyboard button presses to their handlers
    if msg_text in BUTTON_COMMANDS:
        cmd = BUTTON_COMMANDS[msg_text]
        handler = getattr(bot, f"cmd_{cmd}", None)
        if handler:
            logger.debug(f"Keyboard button routed: '{msg_text}' -> cmd_{cmd}")
            await handler(update, context)
            return

    logger.info(f"handle_unknown caught: '{msg_text}'")
    # If this looks like a command that wasn't matched, log it
    if msg_text and msg_text.startswith("/"):
        logger.warning(f"Command not matched by handlers: {msg_text}")
        await bot._safe_reply(update, f"Comando no reconocido: {html.escape(msg_text.split()[0])}")
        return
    await cmd_start(update, context, bot)


# =========================================================================
# /status
# =========================================================================


async def cmd_status(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show V4 portfolio status with full stats (6 portfolios incl IB)."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return
    try:
        # B1 FIX: Use cached state for performance
        state = await bot._get_cached_state()

        if state is None:
            await bot._safe_reply(
                update, "V4 no ha iniciado aun. Ejecuta: python paper_trader_v4.py"
            )
            return

        # Generate full status
        msg = await format_full_status(state, bot)
        # FIX (2026-02-01): Truncate to 4096 chars to prevent BadRequest
        msg = bot._truncate_message(msg)

        await bot._safe_reply(update, msg)
    except Exception as e:
        logger.exception(f"Error in cmd_status: {e}")
        await bot._safe_reply(update, bot._format_error("obtener status"))


async def format_full_status(state: dict[str, Any], bot: "TradingTelegramBot") -> str:
    """Format full status with all stats and open positions table (5 portfolios)."""
    import random

    portfolios = _extract_portfolios(state)
    con = portfolios.get("conservative", {})
    hybrid = portfolios.get("hybrid", {})
    smart = portfolios.get("smart", {})
    carver = portfolios.get("carver", {})
    max_portfolio = portfolios.get("max", {})

    col_names = ["CON", "HYB", "SMT", "CVR", "MAX"]

    # Fetch IB heartbeat early for both column + status bar (single call)
    ib_connected, ib_hb = bot._check_ib_v4_heartbeat()
    ib_stale = ib_hb.get("stale", False) if ib_hb else False
    ib_positions_raw = ib_hb.get("positions", []) if ib_hb else []

    # Collect IB trades BEFORE column gate — show IB column when historical
    # trades exist even if IB is currently off (bug #35 "configured vs connected").
    ib_trades_list: list[dict[str, Any]] = [
        t
        for pdata in portfolios.values()
        for t in pdata.get("trades_history", [])
        if isinstance(t, dict)
        and t.get("ib_execution")
        and t["ib_execution"].get("status") != "FAILED"
    ]
    try:
        import json

        legacy_path = Path(__file__).resolve().parent.parent.parent / "data" / "ib_live_v4.json"
        if legacy_path.exists():
            legacy_data = json.loads(legacy_path.read_text(encoding="utf-8"))
            ib_trades_list.extend(legacy_data.get("trades", []))
    except Exception as e:
        logger.debug("Legacy ib_live_v4.json read failed: %s", e)

    has_ib_data = ib_hb is not None or bool(ib_trades_list)
    if has_ib_data:
        col_names.append("IB")

    # Per-portfolio pause state (used in header + status line)
    from src.utils.pause_manager import get_paused_portfolios

    paused_portfolios = get_paused_portfolios()

    # Collect all symbols from all portfolios
    all_positions: dict[str, dict[str, Any]] = {}
    paper_portfolios = [
        ("CON", con),
        ("HYB", hybrid),
        ("SMT", smart),
        ("CVR", carver),
        ("MAX", max_portfolio),
    ]

    for pname, pdata in paper_portfolios:
        for pos in pdata.get("position_details", []):
            symbol = pos["symbol"]
            if symbol not in all_positions:
                all_positions[symbol] = {}
            all_positions[symbol][pname] = pos

    # Fetch live prices with timeout (D3)
    all_symbols = list(all_positions.keys())
    live_prices = await bot._fetch_prices_with_timeout(all_symbols) if all_symbols else {}

    # E1 FIX: Use extracted class method instead of nested function
    stats: dict[str, dict[str, Any]] = {
        "CON": bot._calc_portfolio_stats(con, live_prices),
        "HYB": bot._calc_portfolio_stats(hybrid, live_prices),
        "SMT": bot._calc_portfolio_stats(smart, live_prices),
        "CVR": bot._calc_portfolio_stats(carver, live_prices),
        "MAX": bot._calc_portfolio_stats(max_portfolio, live_prices),
    }

    # Build IB stats from heartbeat positions + realized P&L from closed trades.
    # IB equity = $10K (same baseline as paper) + realized + unrealized - fees.
    # Show IB column when historical trades exist, even if heartbeat has no ib_executor.
    if has_ib_data:
        # Sum unrealized in USD — TWS reports unrealized_pnl in each
        # contract's LOCAL currency (JPY for 9432.T, GBP for EQQQ.L,
        # AUD for WDS.AX, USD for futures/US stocks). A currency-naive
        # sum mixes JPY 1:1 with USD and produces nonsense.
        # `fx_rate` is the IB-supplied local→USD multiplier
        # (e.g. 0.0067 for JPY) populated by `IBExecutor.get_ib_positions`.
        ib_unrealized = sum(
            float(p.get("unrealized_pnl", 0) or 0) * float(p.get("fx_rate", 1.0) or 1.0)
            for p in ib_positions_raw
        )

        ib_realized = 0.0
        ib_fees = 0.0
        ib_trades_count = len(ib_trades_list)
        ib_wins = 0
        ib_losses = 0
        for t in ib_trades_list:
            # Use paper P&L — IB fill prices are in local currency (GBp, EUR)
            # and cannot be mixed without FX conversion
            pnl = t.get("pnl", 0) or 0
            ib_realized += pnl
            ib_exec = t.get("ib_execution", {}) or {}
            ib_fees += float(
                ib_exec.get("commission") or t.get("entry_commission", 0) or 0
            ) + float(ib_exec.get("exit_commission") or t.get("exit_commission", 0) or 0)
            if pnl > 0:
                ib_wins += 1
            elif pnl < 0:
                ib_losses += 1

        ib_account = ib_hb.get("account", {}) if ib_hb else {}
        _ib_net_liq = float(ib_account.get("net_liquidation") or 0.0)

        # v3.140.8: align /status IB column with the dashboard's
        # Option B formula. CARVER's snapshot accounting captures
        # partial exits + MTM + tiered trailing realizations that
        # ``sum(trade.pnl)`` misses; the trades-only Tot (-$588) was
        # ~$1,300 off from the dashboard ($+695). Operator wants
        # the two displays consistent.
        #
        # Formula::
        #     IB_Tot = CARVER_Tot - cum_fee_delta - cum_missed_pnl
        #     IB_Eq  = $10K + IB_Tot
        # Then derive ``ib_realized`` so the breakdown sums:
        #     ib_realized = IB_Tot + ib_fees - ib_unrealized
        # This mirrors the paper-portfolio convention (line 731 of
        # ``telegram_daemon._calc_portfolio_stats``), making the IB
        # column read identically to CON/HYB/SMT/CVR/MAX. The real
        # broker NLV stays exposed via the ``ib_account`` lookups
        # below (Cash IB still derives from broker maintenance margin).
        carver_stats = stats.get("CVR", {})
        # NB: ``_calc_portfolio_stats`` returns the key ``total``, NOT
        # ``total_pnl``. Reading the wrong key here was the root cause
        # of the v3.140.8 first-run discrepancy where ``IB_Tot`` came
        # out as ``-cum_fee_delta - cum_missed_pnl`` (carver_total_pnl
        # silently degenerated to 0).
        carver_total_pnl = float(carver_stats.get("total") or 0.0)
        carver_trades = carver.get("trades_history", []) if carver else []

        # Cumulative execution-cost offsets vs CARVER's snapshot path.
        cum_fee_delta = 0.0
        for t in ib_trades_list:
            ib_exec = t.get("ib_execution", {}) or {}
            real_fee = float(ib_exec.get("commission") or 0) + float(
                ib_exec.get("exit_commission") or 0
            )
            paper_fee = float(t.get("entry_commission") or 0) + float(t.get("exit_commission") or 0)
            cum_fee_delta += real_fee - paper_fee

        # Trades CARVER paper executed that IB missed (TWS disconnects,
        # rejected orders). cum_missed_pnl uses NET P&L (paper fees
        # already inside CARVER's Tot, so we mirror that source).
        ib_keys = {(t.get("symbol"), (t.get("entry_time") or "")[:16]) for t in ib_trades_list}
        cum_missed_pnl = 0.0
        for t in carver_trades:
            key = (t.get("symbol"), (t.get("entry_time") or "")[:16])
            if key in ib_keys:
                continue
            cum_missed_pnl += (
                float(t.get("pnl") or 0)
                - float(t.get("entry_commission") or 0)
                - float(t.get("exit_commission") or 0)
            )

        if _ib_net_liq > 0 or carver_total_pnl != 0:
            ib_total = carver_total_pnl - cum_fee_delta - cum_missed_pnl
            ib_equity = 10_000 + ib_total
            # Derive ib_realized so the breakdown ``Real + Unrl - Fees``
            # equals Tot, matching the paper-portfolio convention.
            ib_realized = ib_total + ib_fees - ib_unrealized
        else:
            # No CARVER baseline yet (very early startup) — fall back to
            # the simple trades-only formula. Breakdown will sum but is
            # less complete (misses partial exits etc.).
            ib_total = ib_realized + ib_unrealized - ib_fees
            ib_equity = 10_000 + ib_total

        # Calculate IB heat from paper positions with ib_execution (they have stop_loss)
        ib_heat_risk = 0.0
        for pdata in portfolios.values():
            for pos in pdata.get("position_details", []):
                ib_exec = pos.get("ib_execution") if isinstance(pos, dict) else None
                if ib_exec and ib_exec.get("status") == "OPEN":
                    entry = pos.get("entry_price", 0)
                    stop = pos.get("trailing_stop") or pos.get("stop_loss", entry)
                    shares = pos.get("shares", 0)
                    multiplier = pos.get("multiplier", 1.0)
                    ib_heat_risk += abs(entry - stop) * shares * multiplier
        ib_heat_pct = (ib_heat_risk / ib_equity * 100) if ib_equity > 0 else 0

        # IB cash: equity minus unrealized minus margin locked for open positions
        # Paper equivalent: cash = 10K + realized - fees - margin_of_open_positions
        ib_margin_locked = 0.0
        if ib_account.get("maintenance_margin"):
            # Use real margin from IB account (most accurate)
            ib_margin_locked = float(ib_account["maintenance_margin"])
        else:
            # Estimate from symbol registry
            from src.core.symbol_registry import get as _get_reg_margin

            for p in ib_positions_raw:
                sec_type = p.get("sec_type", "STK")
                sym = p.get("symbol", "")
                _suf = {"FUT": "-FUT", "CASH": "-FX", "CFD": "-CFD"}.get(sec_type, "")
                _r = _get_reg_margin(f"{sym}{_suf}") or _get_reg_margin(sym)
                if _r and _r.margin_per_contract:
                    ib_margin_locked += _r.margin_per_contract * abs(p.get("shares", 0))
        ib_cash = ib_equity - ib_unrealized - ib_margin_locked

        # Avg win/loss for IB trades
        ib_win_pnls = [t.get("pnl", 0) for t in ib_trades_list if (t.get("pnl", 0) or 0) > 0]
        ib_loss_pnls = [t.get("pnl", 0) for t in ib_trades_list if (t.get("pnl", 0) or 0) < 0]

        stats["IB"] = {
            "equity": ib_equity,
            "cash": ib_cash,
            "realized": ib_realized,
            "unrealized": ib_unrealized,
            "fees": ib_fees,
            "overnight": 0,
            "total": ib_total,
            "positions": len(ib_positions_raw),
            "trades": ib_trades_count,
            "wins": ib_wins,
            "losses": ib_losses,
            "breakevens": 0,
            "win_rate": (ib_wins / (ib_wins + ib_losses) * 100) if (ib_wins + ib_losses) > 0 else 0,
            "avg_win": sum(ib_win_pnls) / len(ib_win_pnls) if ib_win_pnls else 0,
            "avg_loss": sum(ib_loss_pnls) / len(ib_loss_pnls) if ib_loss_pnls else 0,
            "heat": ib_heat_pct,
            "sharpe": calc_sharpe_ratio(ib_trades_list),
        }
        # Add IB positions to position P&L table
        # IB avg_cost for futures includes multiplier (e.g. M2K price 2523 x 5 = 12646)
        # Normalize to real entry price using symbol_registry multiplier
        from src.core.symbol_registry import get as _get_registry

        for ib_pos in ib_positions_raw:
            raw_sym = ib_pos.get("symbol", "")
            sec_type = ib_pos.get("sec_type", "STK")
            # Convert IB symbol to our nomenclature (e.g. MET → MET-FUT)
            _suf2 = {"FUT": "-FUT", "CASH": "-FX", "CFD": "-CFD"}.get(sec_type, "")
            sym = f"{raw_sym}{_suf2}"
            # STK: match IB raw symbol to paper Yahoo symbol (e.g. SHEL → SHEL.L)
            # LSE multi-part symbols: IB uses dots (BT.A) but Yahoo uses dashes (BT-A.L)
            # LSE trailing-dot symbols: IB reports AV., BA., BP., NG., RR. — strip before match
            if not _suf2:
                _raw_clean = raw_sym.rstrip(".")  # AV. → AV, BT.A → BT.A (only trailing)
                _raw_dash = _raw_clean.replace(".", "-")  # BT.A → BT-A
                for paper_sym in list(all_positions.keys()):
                    if (
                        paper_sym.startswith((f"{_raw_clean}.", f"{_raw_dash}."))
                        or paper_sym == raw_sym
                    ):
                        sym = paper_sym
                        break
            if sym not in all_positions:
                all_positions[sym] = {}
            shares = ib_pos.get("shares", 0)
            # Use USD-normalized prices from heartbeat (bug #173 unified fix)
            reg_entry = _get_registry(sym) or _get_registry(raw_sym)
            mult = reg_entry.multiplier if reg_entry and reg_entry.multiplier else 1.0
            real_entry = ib_pos.get("entry_price_usd") or (
                ib_pos.get("avg_cost", 0) * ib_pos.get("fx_rate", 1.0) / mult
                if mult > 0
                else ib_pos.get("avg_cost", 0) * ib_pos.get("fx_rate", 1.0)
            )
            # FX-normalise to USD for the per-symbol breakdown row. The
            # raw TWS unrealized_pnl is in the contract's local currency
            # (JPY/GBP/AUD/etc) — without conversion the IB column
            # mixes scales and produces values like "-355" for a
            # JPY position whose true USD P&L is -$2.38.
            _ib_fx = float(ib_pos.get("fx_rate", 1.0) or 1.0)
            all_positions[sym]["IB"] = {
                "symbol": sym,
                "direction": "long" if shares > 0 else "short",
                "entry_price": real_entry,
                "shares": abs(shares),
                "multiplier": mult,
                "_ib_pnl": float(ib_pos.get("unrealized_pnl", 0) or 0) * _ib_fx,
            }

    # Helper for money formatting with proper spacing
    def fmt_eq(val: float) -> str:
        return f"{val:>5.0f}"

    def fmt_pnl(val: float) -> str:
        return f"{val:>+5.0f}"

    def fmt_fees(val: float) -> str:
        return f"{-val:>+5.0f}"  # Show as negative

    _dot = "\u00b7"
    dot5 = f"{_dot:>5}"  # Dot placeholder for missing columns

    def _col(key: str, formatter: Callable[[float], str]) -> str:
        """Build one row of values across all 5 columns."""
        parts: list[str] = []
        for name in col_names:
            if name in stats:
                parts.append(formatter(stats[name][key]))
            else:
                parts.append(dot5)
        return " ".join(parts)

    def _col_pct(key: str) -> str:
        """Build one row of percentage values (4.0f%) across 6 columns."""
        parts: list[str] = []
        for name in col_names:
            if name in stats:
                parts.append(f"{stats[name][key]:>4.0f}%")
            else:
                parts.append(dot5)
        return " ".join(parts)

    def _col_pct1(key: str) -> str:
        """Build one row of percentage values (4.1f%) across 6 columns."""
        parts: list[str] = []
        for name in col_names:
            if name in stats:
                parts.append(f"{stats[name][key]:>4.1f}%")
            else:
                parts.append(dot5)
        return " ".join(parts)

    def _col_int(key: str) -> str:
        """Build one row of integer values across 6 columns."""
        parts: list[str] = []
        for name in col_names:
            if name in stats:
                parts.append(f"{stats[name][key]:>5}")
            else:
                parts.append(dot5)
        return " ".join(parts)

    def _col_float1(key: str) -> str:
        """Build one row of float values (5.1f) across 6 columns."""
        parts: list[str] = []
        for name in col_names:
            if name in stats:
                parts.append(f"{stats[name][key]:>5.1f}")
            else:
                parts.append(dot5)
        return " ".join(parts)

    # Build message - 6 columns (5 chars each + spaces)
    # Mark paused portfolios in header
    _short_to_full = {
        "CON": "conservative",
        "HYB": "hybrid",
        "SMT": "smart",
        "CVR": "carver",
        "MAX": "max",
    }
    header_labels = []
    for n in col_names:
        full_name = _short_to_full.get(n, "")
        if n == "IB" and ib_stale:
            header_labels.append(f"{'IB?':>5}")
        elif full_name and full_name in paused_portfolios:
            header_labels.append(f"{'!' + n:>5}")  # !SMT = paused
        else:
            header_labels.append(f"{n:>5}")
    header_cols = " ".join(header_labels)
    sep_width = 6 + len(header_cols)  # label + columns
    msg = "<b>\U0001f4ca PORTFOLIO STATUS</b>\n\n<pre>"
    msg += f"{'':6}{header_cols}\n"
    msg += "\u2550" * sep_width + "\n"

    # Main stats
    msg += f"{'Eq':<6}{_col('equity', fmt_eq)}\n"
    msg += f"{'Cash':<6}{_col('cash', fmt_eq)}\n"
    msg += "\u2500" * sep_width + "\n"
    msg += f"{'Real':<6}{_col('realized', fmt_pnl)}\n"
    msg += f"{'Unrl':<6}{_col('unrealized', fmt_pnl)}\n"
    msg += f"{'Fees':<6}{_col('fees', fmt_fees)}\n"
    msg += f"{'ON':<6}{_col('overnight', fmt_fees)}\n"
    msg += f"{'Tot':<6}{_col('total', fmt_pnl)}\n"
    msg += "\u2500" * sep_width + "\n"
    msg += f"{'Pos':<6}{_col_int('positions')}\n"
    msg += f"{'Trd':<6}{_col_int('trades')}\n"
    msg += f"{'WR%':<6}{_col_pct('win_rate')}\n"
    msg += f"{'Heat':<6}{_col_pct1('heat')}\n"
    msg += f"{'Shrp':<6}{_col_float1('sharpe')}\n"

    # Open positions table (if any)
    closing_symbols: list[str] = []
    if all_positions:
        msg += "\n"
        msg += f"{'':6}{header_cols}\n"
        msg += "\u2550" * sep_width + "\n"

        for symbol in sorted(all_positions.keys(), key=market_sort_key):
            pos_data = all_positions[symbol]
            # Track IB CLOSING positions for footnote (check all portfolios)
            for ppos in pos_data.values():
                ib_exec = ppos.get("ib_execution") if isinstance(ppos, dict) else None
                if ib_exec and ib_exec.get("status") == "CLOSING":
                    closing_symbols.append(symbol)
                    break
            sym_short = symbol[:6].ljust(6)
            row = f"{sym_short}"
            for pname in col_names:
                if pname in pos_data:
                    pos = pos_data[pname]
                    if pname == "IB":
                        # IB P&L comes directly from TWS (already computed)
                        pnl_val = pos.get("_ib_pnl", 0)
                    else:
                        price = live_prices.get(
                            symbol, pos.get("current_price", pos.get("entry_price", 0))
                        )
                        pnl_val = bot._calc_position_pnl(pos, float(price or 0.0))
                    row += f"{pnl_val:>+5.0f} "
                else:
                    row += f"{_dot:>5} "
            msg += row.rstrip() + "\n"

    if closing_symbols:
        syms = ", ".join(closing_symbols)
        msg += f"\n\u23f3 CLOSING: {syms}\n"

    msg += "</pre>\n"

    # System status indicators
    stop_file = Path(__file__).parent.parent.parent / "STOP_TRADING"
    is_global_paused = stop_file.exists()

    # Reuse IB heartbeat fetched above (no second call)
    status_line = ""
    if is_global_paused:
        status_line += "\u23f8\ufe0f ALL PAUSED"
    elif paused_portfolios:
        paused_short = [k[:3].upper() for k in paused_portfolios if k != "_ib"]
        status_line += f"\u23f8\ufe0f Paused: {' '.join(paused_short)}"
    else:
        status_line += "\u25b6\ufe0f Running"

    if ib_connected:
        ib_status = ib_hb.get("status", "running") if ib_hb else "running"
        if ib_status in ("starting", "connecting", "reconnecting", "qualifying"):
            status_line += f" | \U0001f7e1 IB {ib_status}"
        else:
            ib_dry = " DRY" if (ib_hb and ib_hb.get("dry_run")) else ""
            ib_alert = ""
            if ib_hb:
                if ib_hb.get("circuit_breaker"):
                    ib_alert = " CB"
                elif ib_hb.get("cooling_minutes"):
                    ib_alert = f" COOL {ib_hb['cooling_minutes']}m"
            status_line += f" | \U0001f7e2 IB{ib_dry}{ib_alert}"
    elif ib_hb is not None:
        ib_status = ib_hb.get("status", "disconnected")
        if ib_status == "stale":
            status_line += " | \U0001f7e1 IB stale"
        else:
            status_line += " | \U0001f534 IB disconnected"
    else:
        status_line += " | \u26ab IB off"

    msg += f"\n{status_line}"

    # Quote of the day — see TRADING_QUOTES module-level constant
    msg += f"\n\n\U0001f4a1 {random.choice(TRADING_QUOTES)}"  # noqa: S311

    return msg


# =========================================================================
# /positions
# =========================================================================


async def cmd_positions(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show V4 positions for all portfolios."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return
    try:
        state = await bot._get_cached_state()

        if state is None:
            await bot._safe_reply(update, "V4 no ha iniciado aun")
            return

        portfolios = _extract_portfolios(state)
        con = portfolios.get("conservative", {})
        hybrid = portfolios.get("hybrid", {})
        smart = portfolios.get("smart", {})
        carver = portfolios.get("carver", {})
        max_portfolio = portfolios.get("max", {})

        con_positions = con.get("position_details", [])
        hybrid_positions = hybrid.get("position_details", [])
        smart_positions = smart.get("position_details", [])
        carver_positions = carver.get("position_details", [])
        max_positions = max_portfolio.get("position_details", [])

        # IB positions from heartbeat (real TWS data — shown even when stale)
        _ib_connected, ib_hb = bot._check_ib_v4_heartbeat()
        ib_stale = ib_hb.get("stale", False) if ib_hb else False
        ib_positions_list = ib_hb.get("positions", []) if ib_hb else []

        if (
            not con_positions
            and not hybrid_positions
            and not smart_positions
            and not carver_positions
            and not max_positions
            and not ib_positions_list
        ):
            await bot._safe_reply(update, "No hay posiciones abiertas")
            return

        # Fetch live prices (run in thread to avoid blocking)
        all_symbols = [
            p["symbol"]
            for p in con_positions
            + hybrid_positions
            + smart_positions
            + carver_positions
            + max_positions
        ]
        live_prices = await bot._fetch_prices_with_timeout(list(set(all_symbols)))

        def format_positions(positions: list[dict[str, Any]], portfolio_name: str) -> str:
            if not positions:
                return ""

            total_pnl = 0.0
            pos_rows = []

            for pos in positions:
                symbol = pos["symbol"]
                direction = pos["direction"].upper()
                entry_price = float(pos.get("entry_price", 0))
                current = float(
                    live_prices.get(symbol, pos.get("current_price", entry_price)) or 0.0
                )
                shares = float(pos.get("shares", 0))
                at_breakeven = pos.get("at_breakeven", False)
                trailing_stop = pos.get("trailing_stop")
                stop_loss = pos.get("stop_loss")
                target = pos.get("target", 0)
                partial_exit_done = pos.get("partial_exit_done", False)
                entry_time_str = pos.get("entry_time", "")
                mult = float(pos.get("multiplier", 1.0) or 1.0)

                if entry_price <= 0:
                    continue

                # Calculate P&L: use TWS unrealized_pnl for IB (avoids currency
                # mismatch where entry is USD but market_price is local currency)
                ib_pnl_override = pos.get("_ib_unrealized_pnl")
                if ib_pnl_override is not None:
                    pnl = float(ib_pnl_override)
                else:
                    from src.utils.pnl_calculator import calc_position_pnl as _calc_pnl

                    pnl = _calc_pnl(
                        entry_price=entry_price,
                        current_price=current,
                        shares=shares,
                        direction=direction,
                        multiplier=mult,
                    )
                total_pnl += pnl

                # Effective stop (trailing or fixed)
                effective_stop = trailing_stop or stop_loss

                # P&L at Stop Loss (multiplier-aware)
                pnl_sl = 0
                if effective_stop and effective_stop > 0:
                    if direction == "LONG":
                        pnl_sl = (effective_stop - entry_price) * shares * mult
                    else:
                        pnl_sl = (entry_price - effective_stop) * shares * mult

                # P&L at Partial TP (1.5% gain, multiplier-aware)
                partial_tp_pct = 0.015
                if direction == "LONG":
                    pnl_pt = entry_price * partial_tp_pct * shares * mult
                else:
                    pnl_pt = entry_price * partial_tp_pct * shares * mult

                # P&L at Target (multiplier-aware)
                pnl_tp = 0
                if target and target > 0:
                    if direction == "LONG":
                        pnl_tp = (target - entry_price) * shares * mult
                    else:
                        pnl_tp = (entry_price - target) * shares * mult

                # Entry datetime and duration (uses extracted formatter)
                entry_display, dur_str = format_entry_time(entry_time_str)

                # Indicator: shield=protected/secured, half=partial done,
                # chain=IB tracked, hourglass=CLOSING
                # Combine IB chain with other indicators (e.g. ½🔗)
                indicator = ""
                ib_exec = pos.get("ib_execution")
                is_ib_open = ib_exec and ib_exec.get("status") == "OPEN"
                is_ib_closing = ib_exec and ib_exec.get("status") == "CLOSING"
                if is_ib_closing:
                    indicator = "\u23f3"
                elif partial_exit_done:
                    indicator = "\u00bd"
                    if is_ib_open:
                        indicator += "\U0001f517"
                elif is_ib_open:
                    indicator = "\U0001f517"  # 🔗 IB tracked
                elif at_breakeven:
                    indicator = "\U0001f6e1"

                # Format two-row layout
                mkt = get_market_prefix(symbol)
                # Show contract month for futures (e.g. MET-FUT → MET Mar26)
                contract_month = pos.get("contract_month", "")
                if contract_month and symbol.endswith("-FUT"):
                    try:
                        cm_year = contract_month[:4]
                        cm_month = int(contract_month[4:6])
                        month_names = [
                            "",
                            "Jan",
                            "Feb",
                            "Mar",
                            "Apr",
                            "May",
                            "Jun",
                            "Jul",
                            "Aug",
                            "Sep",
                            "Oct",
                            "Nov",
                            "Dec",
                        ]
                        sym_short = (
                            f"{symbol.replace('-FUT', '')} {month_names[cm_month]}{cm_year[2:]}"
                        )
                    except (ValueError, IndexError):
                        sym_short = symbol[:6]
                else:
                    sym_short = symbol[:6]
                dir_s = "L" if direction == "LONG" else "S"
                qty_s = format_shares(shares)
                pnl_s = f"{pnl:+.0f}"

                # Row 1: time + symbol + qty + P&L
                row1 = f"{entry_display} {dur_str:>3} {mkt} {sym_short:<6} {dir_s} {qty_s:<5} {pnl_s:>5}{indicator}"
                # Row 2: entry price + SL/PT/TP bracket
                entry_s = f"@{entry_price:.2f}" if entry_price < 100 else f"@{entry_price:.0f}"
                row2 = f"{'':>14}{entry_s:>8} [{pnl_sl:+.0f},{pnl_pt:+.0f},{pnl_tp:+.0f}]"

                pos_rows.append(
                    {
                        "entry_dt": entry_time_str,
                        "line": f"{row1}\n{row2}",
                    }
                )

            if not pos_rows:
                return ""

            # Sort by entry time (oldest first)
            pos_rows.sort(key=lambda x: x["entry_dt"])

            msg = f"\n<b>{portfolio_name} ({len(pos_rows)})</b> ${total_pnl:+,.0f}\n"
            msg += "<pre>DATE  TIME  DUR MK SYMBOL D QTY     PNL\n"
            msg += "\u2500" * 42 + "\n"
            for row in pos_rows:
                msg += row["line"] + "\n"
            msg += "</pre>"
            return msg

        msg = "<b>POSICIONES</b>"
        msg += format_positions(con_positions, "CON")
        msg += format_positions(hybrid_positions, "HYB")
        msg += format_positions(smart_positions, "SMT")
        msg += format_positions(carver_positions, "CVR")
        msg += format_positions(max_positions, "MAX")

        # IB section — build synthetic position dicts from heartbeat, reuse format_positions()
        if ib_positions_list:
            from src.core.symbol_registry import get as _get_reg

            _sec_type_suffix = {"FUT": "-FUT", "CASH": "-FX", "CRYPTO": "-USD", "CFD": "-CFD"}
            ib_synth_positions: list[dict[str, Any]] = []
            for p in ib_positions_list:
                ib_sym = p.get("symbol", "?")
                sec_type = p.get("sec_type", "STK")
                suffix = _sec_type_suffix.get(sec_type, "")
                yahoo_sym = f"{ib_sym}{suffix}"
                reg = _get_reg(yahoo_sym) or _get_reg(ib_sym)
                mult = reg.multiplier if reg and reg.multiplier else 1.0
                # Use USD-normalized prices from heartbeat (bug #173 unified fix)
                real_entry = p.get("entry_price_usd") or (
                    p.get("avg_cost", 0) * p.get("fx_rate", 1.0) / mult
                    if mult > 0
                    else p.get("avg_cost", 0) * p.get("fx_rate", 1.0)
                )
                current_usd = p.get("current_price_usd") or (
                    p.get("market_price", 0) * p.get("fx_rate", 1.0)
                )
                shares = p.get("shares", 0)
                # Cross-reference with paper positions to get entry_time/stop/target
                paper_match = None
                for pdata in [con, hybrid, smart, carver, max_portfolio]:
                    for pp in pdata.get("position_details", []):
                        ib_exec = pp.get("ib_execution")
                        if (
                            ib_exec
                            and ib_exec.get("status") == "OPEN"
                            and ib_sym in pp.get("symbol", "")
                        ):
                            paper_match = pp
                            break
                    if paper_match:
                        break
                # IB entry price: prefer paper entry (USD, consistent with paper
                # stops/targets). Fallback to avg_cost/mult (local currency).
                # ib_execution.fill_price is unreliable (bug #173)
                ib_fill_price = (
                    paper_match.get("entry_price") if paper_match else None
                ) or real_entry
                # FX-normalise to USD. ``unrealized_pnl`` from TWS is in the
                # contract's local currency; entry/current prices above are
                # already USD-normalised. Without the conversion, the
                # /positions display reports e.g. -355 for a 9432.T
                # position whose actual USD P&L is -$2.38.
                _ib_fx = float(p.get("fx_rate", 1.0) or 1.0)
                ib_synth_positions.append(
                    {
                        "symbol": yahoo_sym,
                        "direction": "long" if shares > 0 else "short",
                        "entry_price": ib_fill_price,
                        "current_price": current_usd or real_entry,
                        "shares": abs(shares),
                        "multiplier": mult,
                        # USD-normalised unrealized_pnl. The fallback path
                        # uses USD-normalised entry/current prices, so all
                        # downstream consumers (format_positions, /status
                        # aggregation) work in a single currency.
                        "_ib_unrealized_pnl": float(p.get("unrealized_pnl", 0) or 0) * _ib_fx,
                        "at_breakeven": paper_match.get("at_breakeven", False)
                        if paper_match
                        else False,
                        "trailing_stop": paper_match.get("trailing_stop") if paper_match else None,
                        "stop_loss": paper_match.get("stop_loss") if paper_match else None,
                        "target": paper_match.get("target", 0) if paper_match else None,
                        "partial_exit_done": paper_match.get("partial_exit_done", False)
                        if paper_match
                        else False,
                        "entry_time": paper_match.get("entry_time", "") if paper_match else "",
                        "contract_month": paper_match.get("contract_month", "")
                        if paper_match
                        else "",
                        "ib_execution": {"status": "OPEN"},
                    }
                )
            ib_label = "IB (stale)" if ib_stale else "IB"
            msg += format_positions(ib_synth_positions, ib_label)

        await bot._safe_reply(update, bot._truncate_message(msg))
    except Exception as e:
        logger.exception(f"Error in cmd_positions: {e}")
        await bot._safe_reply(update, bot._format_error("obtener posiciones"))


# =========================================================================
# /trades
# =========================================================================


async def cmd_trades(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show V4 trade history. Use /trades [PORT] to filter by portfolio."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return
    try:
        # Portfolio alias mapping (user input -> internal key)
        portfolio_aliases: dict[str, str] = {
            "CON": "conservative",
            "CONSERVATIVE": "conservative",
            "HYB": "hybrid",
            "HYBRID": "hybrid",
            "SMT": "smart",
            "SMART": "smart",
            "CVR": "carver",
            "CARVER": "carver",
            "MAX": "max",
            "IB": "_ib_live",
            "LIVE": "_ib_live",
        }

        # Parse portfolio filter from /trades ARG
        filter_key: str | None = None
        filter_label: str = ""
        if context.args:
            arg = context.args[0].upper()
            filter_key = portfolio_aliases.get(arg)
            if not filter_key:
                await bot._safe_reply(
                    update,
                    f"Portfolio desconocido: {html.escape(arg)}\nUsa: CON, HYB, SMT, CVR, MAX, IB",
                )
                return
            filter_label = arg

        # When filtered: show ALL trades; otherwise last N per portfolio
        show_all = filter_key is not None

        # --- DB path: query V4-DB when bot.trading_db is a real TradingDB instance ---
        if db := get_trading_db(bot):
            paper_keys_upper = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]
            portfolios: dict[str, Any] = {}
            for pf_upper in paper_keys_upper:
                pf_lower = pf_upper.lower()
                counters = db.trades.aggregate_counters(portfolio=pf_upper)
                total_t = int(counters.get("total_trades", 0))
                wins_t = int(counters.get("wins", 0))
                losses_t = int(counters.get("losses", 0))
                win_rate_t = (wins_t / total_t * 100) if total_t > 0 else 0.0
                rows = db.trades.get_closed(portfolio=pf_upper, limit=10_000)
                portfolios[pf_lower] = {
                    "total_trades": total_t,
                    "wins": wins_t,
                    "losses": losses_t,
                    "win_rate": win_rate_t,
                    "trades_history": [trade_row_to_dict(r) for r in rows],
                }
        else:
            # --- Cached-state fallback (DB-aware via _get_cached_state) ---
            state = await bot._get_cached_state()
            if state is None:
                await bot._safe_reply(update, "V4 no ha iniciado aun")
                return
            portfolios = _extract_portfolios(state)

        def format_summary(
            portfolio_data: dict[str, Any], name: str, trades: list[dict[str, Any]]
        ) -> str:
            total = portfolio_data.get("total_trades", 0)
            wins = portfolio_data.get("wins", 0)
            losses = portfolio_data.get("losses", 0)
            wr = portfolio_data.get("win_rate", 0)
            realized_gross = sum(
                t.get("pnl", 0) + t.get("entry_commission", 0) + t.get("exit_commission", 0)
                for t in trades
            )
            return f"<b>{name}</b>: {total} trades | {wins}W/{losses}L ({wr:.0f}%) | ${realized_gross:+,.0f} gross\n"

        def _fmt_price(p: float) -> str:
            """Compact price: 1850 / 185.0 / 18.50 / 0.0523"""
            if p >= 1000:
                return f"{p:.0f}"
            if p >= 10:
                return f"{p:.1f}"
            if p >= 1:
                return f"{p:.2f}"
            return f"{p:.4f}"

        def format_trades_list(
            trades: list[dict[str, Any]],
            max_count: int | None = None,
            *,
            use_ib_fills: bool = False,
        ) -> str:
            if not trades:
                return "<pre>  Sin trades\n</pre>"

            display = trades if max_count is None else trades[-max_count:]
            msg = "<pre>"
            for trade in display:
                symbol = trade["symbol"]
                pnl = trade.get("pnl", 0)
                direction = "L" if trade["direction"].lower() == "long" else "S"
                exit_reason = short_exit_reason(trade.get("exit_reason", ""))
                shares = trade.get("shares", 0)
                entry_price = trade.get("entry_price", 0)

                # IB section: use IB fill prices for P&L when available
                if use_ib_fills:
                    ib_exec = trade.get("ib_execution", {})
                    ib_entry = ib_exec.get("fill_price") or ib_exec.get("entry_fill_price")
                    ib_exit = ib_exec.get("exit_fill_price")
                    if ib_entry and ib_entry > 0 and ib_exit and ib_exit > 0:
                        mult = trade.get("multiplier", 1.0) or 1.0
                        if direction == "L":
                            pnl = (ib_exit - ib_entry) * shares * mult
                        else:
                            pnl = (ib_entry - ib_exit) * shares * mult
                        entry_price = ib_entry
                mae_pct = trade.get("mae", 0)
                mfe_pct = trade.get("mfe", 0)
                multiplier = trade.get("multiplier", 1.0)
                # Display-time multiplier correction for historical trades (stored as 1.0)
                if multiplier == 1.0 and symbol:
                    from src.core.symbol_registry import get as _get_reg_sym

                    _reg = _get_reg_sym(symbol)
                    if _reg and _reg.multiplier and _reg.multiplier > 1.0:
                        multiplier = _reg.multiplier
                stop_loss = trade.get("stop_loss", 0)
                target = trade.get("target", 0)

                # Convert MAE/MFE from % to $ values (multiplier-aware for futures)
                mae_dollars = (
                    (mae_pct / 100) * entry_price * shares * multiplier if entry_price > 0 else 0
                )
                mfe_dollars = (
                    (mfe_pct / 100) * entry_price * shares * multiplier if entry_price > 0 else 0
                )

                # Exit time and duration
                exit_time_str = trade.get("exit_time", "")
                entry_time_str = trade.get("entry_time", "")
                time_str = ""
                dur_str = ""
                if exit_time_str:
                    try:
                        et = datetime.fromisoformat(exit_time_str)
                        time_str = et.strftime("%d/%m %H:%M")
                        if entry_time_str:
                            entry_dt = datetime.fromisoformat(entry_time_str)
                            dur_mins = int((et - entry_dt).total_seconds() // 60)
                            dur_str = format_duration(dur_mins)
                    except (ValueError, TypeError):
                        pass

                mkt = get_market_prefix(symbol)
                sym_short = symbol[:6]
                qty_s = format_shares(shares)
                pnl_s = f"{pnl:+.0f}"

                # Row 1: time + symbol + qty + P&L + exit reason
                row1 = (
                    f"{time_str} {dur_str:>3} {mkt} {sym_short:<6} "
                    f"{direction} {qty_s:<5} {pnl_s:>5} {exit_reason}"
                )

                # Row 2: entry price + compact bracket [SL,MAE,MFE,PE,TP]
                entry_s = f"@{entry_price:.2f}" if entry_price < 100 else f"@{entry_price:.0f}"
                parts: list[str] = []
                if stop_loss > 0:
                    parts.append(f"SL:{_fmt_price(stop_loss)}")
                parts.append(f"MAE:{mae_dollars:+.0f}")
                parts.append(f"MFE:{mfe_dollars:+.0f}")
                # Overnight fee estimate
                on_nights = count_overnights(entry_time_str, exit_time_str)
                if on_nights > 0:
                    notional = shares * entry_price * multiplier
                    on_fee = calculate_overnight_fee(symbol, notional, on_nights)
                    if on_fee >= 0.5:
                        parts.append(f"ON:{on_fee:.0f}")
                if trade.get("is_partial"):
                    parts.append("PE")
                if target > 0:
                    parts.append(f"TP:{_fmt_price(target)}")
                bracket = "[" + " ".join(parts) + "]"
                row2 = f"{'':>14}{entry_s:>8} {bracket}"
                msg += f"{row1}\n{row2}\n"
            msg += "</pre>"
            return msg

        # Build per-portfolio sections
        sections: list[str] = []
        paper_items = [
            ("CON", "conservative"),
            ("HYB", "hybrid"),
            ("SMT", "smart"),
            ("CVR", "carver"),
            ("MAX", "max"),
        ]

        # Paper portfolios (skip if filtering for IB only)
        if filter_key != "_ib_live":
            for short_name, key in paper_items:
                if filter_key and filter_key != key:
                    continue
                pdata = portfolios.get(key, {})
                trades = pdata.get("trades_history", [])
                if trades:
                    s = format_summary(pdata, short_name, trades)
                    s += format_trades_list(
                        trades, max_count=None if show_all else _TG_MAX_TRADES_DISPLAY
                    )
                    sections.append(s)

        # IB trades: filter paper trades that have ib_execution data
        if not filter_key or filter_key == "_ib_live":
            ib_trades_list: list[dict[str, Any]] = [
                t
                for _pk in ("conservative", "hybrid", "smart", "carver", "max")
                for t in portfolios.get(_pk, {}).get("trades_history", [])
                if t.get("ib_execution") and t["ib_execution"].get("status") != "FAILED"
            ]
            if ib_trades_list:
                from src.utils.trade_stats import calc_closed_trades_stats

                ib_stats = calc_closed_trades_stats(ib_trades_list)
                wins = ib_stats["win_count"]
                losses = ib_stats["loss_count"]
                total = ib_stats["total_positions"]
                decisive = wins + losses
                wr = (wins / decisive * 100) if decisive > 0 else 0.0
                realized_gross = sum(
                    t.get("pnl", 0) + t.get("entry_commission", 0) + t.get("exit_commission", 0)
                    for t in ib_trades_list
                )
                s = (
                    f"<b>IB</b>: {total} trades | "
                    f"{wins}W/{losses}L ({wr:.0f}%) | ${realized_gross:+,.0f} gross\n"
                )
                s += format_trades_list(
                    ib_trades_list,
                    max_count=None if show_all else _TG_MAX_TRADES_DISPLAY,
                    use_ib_fills=True,
                )
                sections.append(s)

        if not sections:
            no_trades_msg = "No hay trades en historial"
            if filter_label:
                no_trades_msg += f" ({filter_label})"
            await bot._safe_reply(update, no_trades_msg)
            return

        # Pack sections into messages that fit Telegram's 4096 char limit
        legend = "\n<i>[SL=stop MAE/MFE=worst/best$ ON=overnight TP=target PE=partial TRL=trailing FRI=friday REC=reconcile TGT=target STP=stop TIM=time EOD=eod]</i>"
        title = f"TRADES {filter_label}" if filter_label else "TRADES RECIENTES"
        header = f"<b>\U0001f4dc {title}</b>\n\n"
        messages: list[str] = []
        current = header

        for section in sections:
            # Check if adding this section would exceed limit
            if len(current) + len(section) + len(legend) + 2 > 4000:
                # Send current message, start new one
                if current.strip() and current != header:
                    messages.append(current)
                current = ""
            current += section + "\n"

        # Add legend to last message
        if current.strip():
            current += legend
            messages.append(current)

        if not messages:
            messages = [header + "<i>No hay trades</i>"]

        for msg in messages:
            await bot._safe_reply(update, bot._truncate_message(msg))
    except Exception as e:
        logger.exception(f"Error in cmd_trades: {e}")
        await bot._safe_reply(update, bot._format_error("obtener trades"))
