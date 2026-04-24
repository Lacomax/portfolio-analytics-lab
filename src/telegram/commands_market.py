"""
Market command handlers for the Telegram trading bot.

Extracted from telegram_daemon.py (Phase 4 of 7-phase refactor).

Commands:
- cmd_signals: Real-time scanned signals grouped by market
- cmd_regime: Market regime (global + sectors) or symbol-specific
- cmd_calendar: Market calendar with hours and events

All functions are async and receive (update, context, bot) where bot is the
TradingTelegramBot instance that holds state, config, and helper methods.
"""

import asyncio
import html
import logging
import math
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from telegram.ext import ContextTypes

from src.config import get_config
from src.paper_trading.constants import STATE_FILE
from src.telegram.formatters import (
    extract_portfolios as _extract_portfolios,
)
from src.telegram.formatters import (
    format_countdown,
    get_market,
)
from telegram import Update

if TYPE_CHECKING:
    from src.calendar.trading_calendar import MarketHours
    from src.core.trading_config import TradingConfig
    from src.persistence.trading_db.dtos import SignalRow
    from telegram_daemon import TradingTelegramBot

logger = logging.getLogger(__name__)

# Config values set by telegram_daemon at import time
_MIN_RISK_REWARD = 1.2
_MIN_VOLUME_MULT = 1.3
_MIN_EFFICIENCY_RATIO = 0.15
_TG_MAX_SIGNALS_NAV = 10
_TG_MAX_SECTORS_DISPLAY = 10


def _set_config(  # pyright: ignore[reportUnusedFunction]  # called from telegram_daemon.py
    min_rr: float,
    min_vol: float,
    min_er: float,
    max_signals_nav: int,
    max_sectors: int,
) -> None:
    """Set module-level config values (called once from telegram_daemon.py)."""
    global _MIN_RISK_REWARD, _MIN_VOLUME_MULT, _MIN_EFFICIENCY_RATIO
    global _TG_MAX_SIGNALS_NAV, _TG_MAX_SECTORS_DISPLAY
    _MIN_RISK_REWARD = min_rr
    _MIN_VOLUME_MULT = min_vol
    _MIN_EFFICIENCY_RATIO = min_er
    _TG_MAX_SIGNALS_NAV = max_signals_nav
    _TG_MAX_SECTORS_DISPLAY = max_sectors


def _signal_row_to_dict(row: "SignalRow") -> dict[str, Any]:
    """Translate a SignalRow to the legacy dict shape the /signals formatter expects.

    Fields present in SignalRow are mapped directly.  Fields that the formatter
    reads but that are NOT persisted in the DB schema (portfolio_flags, regime_ok,
    sector_regime_ok, volume_mult, efficiency_ratio, momentum_bars_count) are
    sourced from ``row.components`` when the saver stored them there, or set to
    safe defaults that produce neutral formatter output (hyphens / zeros) rather
    than crashing.

    Known limitation (Task 17): Task 11's _SignalAdapter only persists the 11
    SignalLike fields; the six formatter-only fields are absent from the DB.
    ``portfolio_flags`` will default to "-----" so ``num_signals`` in the header
    will read 0 for DB-sourced signals until Task 11 is extended to persist those
    fields.
    """
    # Spread components first so that any extra fields stored there (future
    # extension by Task 11) are picked up automatically.
    extra: dict[str, Any] = dict(row.components) if row.components else {}
    return {
        "symbol": row.symbol,
        "score": row.score,
        "direction": row.direction,
        "entry_quality": row.entry_quality,
        "price": row.price,
        "stop_loss": row.stop_loss,
        "target": row.target,
        "risk_reward": row.risk_reward,
        "confidence": row.confidence,
        "recommendation": row.recommendation or "",
        "timestamp": row.timestamp,
        # Formatter-required fields: use components override or safe defaults.
        "portfolio_flags": extra.get("portfolio_flags", "-----"),
        "regime_ok": extra.get("regime_ok", False),
        "sector_regime_ok": extra.get("sector_regime_ok", True),
        "volume_mult": extra.get("volume_mult"),
        "efficiency_ratio": extra.get("efficiency_ratio", 0.0),
        "momentum_bars_count": extra.get("momentum_bars_count", 0),
    }


# Timezone constants
MUNICH_TZ = ZoneInfo("Europe/Berlin")
ET_TZ = ZoneInfo("US/Eastern")

try:
    from src.regime.market_regime import (  # noqa: F401
        MarketRegimeDetector,
        SectorRegimeDetector,
    )

    REGIME_AVAILABLE = True
except ImportError:
    REGIME_AVAILABLE = False

from src.calendar.trading_calendar import FOMC_DATES, MARKET_HOURS

# =========================================================================
# Shared helpers
# =========================================================================


def _get_market_hours(market: str, symbol: str = "") -> "MarketHours | None":
    """Get MarketHours object for a market code.

    For emerging markets, we need the symbol to determine the specific
    exchange (AR for .BA, ZA for .JO, AU for .AX, CL for .SN).
    For Europe, we map to UK or EU based on suffix.
    """
    market_upper = market.upper()

    # Handle emerging markets - map suffix to specific market code
    if market_upper == "EMERGING" and symbol:
        if symbol.endswith(".BA"):
            market_upper = "AR"
        elif symbol.endswith(".JO"):
            market_upper = "ZA"
        elif symbol.endswith(".AX"):
            market_upper = "AU"
        elif symbol.endswith(".SN"):
            market_upper = "CL"
        elif symbol.endswith(".JK"):
            market_upper = "ID"
        elif symbol.endswith(".BK"):
            market_upper = "TH"
        elif symbol.endswith((".SS", ".SZ")):
            market_upper = "CN"
        elif symbol.endswith(".TW"):
            market_upper = "TW"

    # Handle "europe" by mapping to UK or EU based on suffix
    if market_upper == "EUROPE" and symbol:
        market_upper = "UK" if symbol.endswith(".L") else "EU"

    # Handle Asia - map suffix to specific market code
    if market_upper == "ASIA" and symbol:
        if symbol.endswith(".T"):
            market_upper = "JP"
        elif symbol.endswith(".HK"):
            market_upper = "HK"
        elif symbol.endswith(".SI"):
            market_upper = "SG"
        elif symbol.endswith((".NS", ".BO")):
            market_upper = "IN"
        elif symbol.endswith(".KS"):
            market_upper = "KR"
        elif symbol.endswith(".TW"):
            market_upper = "TW"
        elif symbol.endswith((".SS", ".SZ")):
            market_upper = "CN"
        elif symbol.endswith(".BK"):
            market_upper = "TH"
        elif symbol.endswith(".JK"):
            market_upper = "ID"

    # Futures: map generic "FUTURES" to "CME" (most common exchange)
    if market_upper == "FUTURES":
        market_upper = "CME"

    # CFD indices: trade similar hours to CME Globex (~23h/day)
    if market_upper == "CFDS":
        market_upper = "CME"

    return MARKET_HOURS.get(market_upper)


def _get_market_state_for_signal(symbol: str) -> tuple[str, str, int]:
    """Get market state and next event for symbol used in /signals display.

    Returns: (state, next_event_desc, mins_until_next)
    States: OPEN, WAIT, CLOSED

    Handles overnight sessions (open_time > close_time, e.g. CME 18:00-17:00 ET)
    where the session spans midnight.
    """
    market = get_market(symbol)
    if market == "crypto":
        return ("OPEN", "24/7", 999999)

    try:
        mh = _get_market_hours(market, symbol)
        if not mh:
            return ("??", "--", 999999)

        market_tz = mh.timezone
        if not market_tz:
            return ("??", "--", 999999)

        local_now = datetime.now(market_tz)
        t = local_now.time()
        weekday = local_now.weekday()

        open_t = mh.open_time
        close_t = mh.close_time

        # --- Overnight sessions (CME, FOREX) ---
        if mh.overnight:
            # Overnight: open_t > close_t (e.g. 18:00 -> 17:00)
            # In session if t >= open OR t < close
            in_session = (t >= open_t) or (t < close_t)

            # Weekend rules for overnight:
            # Saturday (5): always closed
            # Sunday (6): only open after open_t (session starts Sunday evening)
            # Friday (4): only open before close_t (session ends Friday afternoon)
            if weekday == 5:
                in_session = False
            elif weekday == 6:
                in_session = t >= open_t
            elif weekday == 4 and t >= close_t and t < open_t:
                in_session = False

            if not in_session:
                # Calculate next open time
                if weekday == 5:
                    # Saturday -> Sunday evening
                    next_open = datetime.combine(local_now.date() + timedelta(days=1), open_t)
                elif weekday == 6 and t < open_t:
                    # Sunday before session start -> tonight
                    next_open = datetime.combine(local_now.date(), open_t)
                elif weekday == 4:
                    # Friday after close -> Sunday evening
                    next_open = datetime.combine(local_now.date() + timedelta(days=2), open_t)
                else:
                    # Weekday during the daily break (close_t <= t < open_t)
                    next_open = datetime.combine(local_now.date(), open_t)
                next_open = next_open.replace(tzinfo=market_tz)
                mins = int((next_open - local_now).total_seconds() // 60)
                return ("CLOSED", f"opens in {format_countdown(mins)}", mins)

            # In session — calculate time until close
            if t >= open_t:
                # Evening side: close is tomorrow
                close_dt = datetime.combine(local_now.date() + timedelta(days=1), close_t)
            else:
                # Morning side (after midnight): close is today
                close_dt = datetime.combine(local_now.date(), close_t)
            close_dt = close_dt.replace(tzinfo=market_tz)
            mins = int((close_dt - local_now).total_seconds() // 60)
            return ("OPEN", f"closes in {format_countdown(mins)}", mins)

        # --- Regular sessions (US, EU, Asia) ---

        # Weekend check
        if weekday >= 5:
            days_until_monday = (7 - weekday) % 7
            if days_until_monday == 0:
                days_until_monday = 7
            next_open = datetime.combine(
                local_now.date() + timedelta(days=days_until_monday),
                open_t,
            )
            next_open = next_open.replace(tzinfo=market_tz)
            mins = int((next_open - local_now).total_seconds() // 60)
            return ("CLOSED", f"opens in {format_countdown(mins)}", mins)

        # Calculate trading window boundaries
        start_min = open_t.minute + 30
        start_hour = open_t.hour + (start_min // 60)
        start_min = start_min % 60
        start_t = time(start_hour % 24, start_min)

        if close_t.minute >= 30:
            stop_t = time(close_t.hour, close_t.minute - 30)
        else:
            stop_t = time((close_t.hour - 1) % 24, close_t.minute + 30)

        # Before market open
        if t < open_t:
            open_dt = datetime.combine(local_now.date(), open_t)
            open_dt = open_dt.replace(tzinfo=market_tz)
            mins = int((open_dt - local_now).total_seconds() // 60)
            return ("CLOSED", f"opens in {format_countdown(mins)}", mins)

        # Opening volatility (open <= t < start)
        if open_t <= t < start_t:
            start_dt = datetime.combine(local_now.date(), start_t)
            start_dt = start_dt.replace(tzinfo=market_tz)
            mins = int((start_dt - local_now).total_seconds() // 60)
            return ("WAIT", f"starts trading in {format_countdown(mins)}", mins)

        # Check lunch break if exists
        lunch_start = mh.lunch_start
        lunch_end = mh.lunch_end
        if lunch_start and lunch_end and lunch_start <= t < lunch_end:
            lunch_end_dt = datetime.combine(local_now.date(), lunch_end)
            lunch_end_dt = lunch_end_dt.replace(tzinfo=market_tz)
            mins = int((lunch_end_dt - local_now).total_seconds() // 60)
            return ("WAIT", f"resumes in {format_countdown(mins)}", mins)

        # Trading window (start <= t < stop)
        if start_t <= t < stop_t:
            close_dt = datetime.combine(local_now.date(), close_t)
            close_dt = close_dt.replace(tzinfo=market_tz)
            mins = int((close_dt - local_now).total_seconds() // 60)
            return ("OPEN", f"closes in {format_countdown(mins)}", mins)

        # Closing volatility (stop <= t < close)
        if stop_t <= t < close_t:
            close_dt = datetime.combine(local_now.date(), close_t)
            close_dt = close_dt.replace(tzinfo=market_tz)
            mins = int((close_dt - local_now).total_seconds() // 60)
            return ("WAIT", f"closes in {format_countdown(mins)}", mins)

        # After market close - next day
        next_day = local_now.date() + timedelta(days=1)
        while next_day.weekday() >= 5:
            next_day += timedelta(days=1)
        next_open = datetime.combine(next_day, open_t)
        next_open = next_open.replace(tzinfo=market_tz)
        mins = int((next_open - local_now).total_seconds() // 60)
        return ("CLOSED", f"opens in {format_countdown(mins)}", mins)

    except Exception as e:
        logger.warning(f"Error calculating market state for {symbol}: {e}")
        return ("??", "--", 999999)


# =========================================================================
# Portfolio summary table (merged status + criteria, for /signals)
# =========================================================================


def _get_pause_reason(pdata: dict[str, Any], heat_pct: float) -> str:
    """Determine the pause reason for a portfolio from its state data.

    Returns a short code: '-' (none), 'COOL' (cooling), 'CB' (circuit breaker),
    'VIX' (VIX>35), 'STOP' (kill switch).
    """
    # Cooling period active
    cooling_until = pdata.get("cooling_until")
    if cooling_until:
        try:
            cool_dt = datetime.fromisoformat(cooling_until)
            if cool_dt.tzinfo is None:
                cool_dt = cool_dt.replace(tzinfo=UTC)
            if datetime.now(tz=UTC) < cool_dt:
                return "COOL"
        except (ValueError, TypeError):
            pass

    # Circuit breaker: heat >= 6%
    if heat_pct >= 6.0:
        return "CB"

    return "-"


def _get_current_rr(portfolio_key: str, cfg: "TradingConfig", vix_level: float) -> tuple[str, bool]:
    """Get the current R:R threshold for a portfolio given current VIX.

    Returns (rr_value_str, is_dynamic) where rr_value_str is formatted like '1.7'.
    For dynamic R:R portfolios, determines the active threshold from VIX.
    """
    from src.core.entry_filters import get_dynamic_rr

    vix_high = cfg.vix.rr_high
    vix_low = cfg.vix.rr_low

    if portfolio_key == "max":
        mx_s = cfg.max_portfolio.entry_stock
        mx_c = cfg.max_portfolio.entry_crypto
        is_dynamic = False
        rr_vals = []
        if mx_s:
            is_dynamic = is_dynamic or mx_s.dynamic_rr
            rr_vals.append(get_dynamic_rr(mx_s, vix_level, vix_high, vix_low))
        if mx_c:
            is_dynamic = is_dynamic or mx_c.dynamic_rr
            rr_vals.append(get_dynamic_rr(mx_c, vix_level, vix_high, vix_low))
        rr_val = max(rr_vals) if rr_vals else cfg.risk.min_risk_reward
        return f"{rr_val:.1f}", is_dynamic

    # Static R:R portfolios (CON, HYBRID, SMART, CARVER)
    return f"{cfg.risk.min_risk_reward:.1f}", False


def _build_portfolio_summary_table(state_data: dict[str, Any] | None, vix_level: float) -> str:
    """Build a compact merged portfolio table for /signals.

    Combines live status (positions, cash, heat, pause reason) with entry
    criteria (quality, score, R:R, ER) into a single table.
    """
    try:
        from src.core.trading_config import TradingConfig

        cfg = TradingConfig.from_config_yaml()

        portfolios_data = _extract_portfolios(state_data) if state_data else {}

        rows: list[str] = []
        portfolio_map = [
            ("CON", "conservative"),
            ("HYB", "hybrid"),
            ("SMT", "smart"),
            ("CVR", "carver"),
            ("MAX", "max"),
        ]

        for abbr, key in portfolio_map:
            # Entry criteria from config
            thresholds = cfg.get_entry_thresholds(key)
            quality_abbr = {
                "EXCELLENT": "EXC",
                "GOOD": "GOD",
                "FAIR": "FAI",
                "POOR": "POR",
            }.get(thresholds.min_quality, thresholds.min_quality[:3])
            score = thresholds.min_score

            # Dynamic R:R based on current VIX
            rr_str, is_dynamic = _get_current_rr(key, cfg, vix_level)
            rr_display = f"{rr_str}*" if is_dynamic else f"{rr_str} "

            # ER: use per-portfolio ER (stock value as representative)
            er_val = cfg.get_er(key, False)
            er_str = f".{er_val * 100:02.0f}" if er_val < 1.0 else f"{er_val:.2f}"

            # Live state data
            pdata = portfolios_data.get(key, {})
            positions = pdata.get("position_details", [])
            num_pos = len(positions)
            max_pos = cfg.positions.max_stocks  # 9 for paper portfolios
            cash = pdata.get("cash", 0)
            equity = pdata.get("equity", 10000)

            # Calculate heat
            total_risk = 0.0
            for pos in positions:
                entry = pos.get("entry_price", 0)
                stop = pos.get("trailing_stop") or pos.get("stop_loss", 0)
                shares = pos.get("shares", 0)
                mult = pos.get("multiplier", 1.0) or 1.0
                if entry and stop and shares:
                    total_risk += abs(entry - stop) * shares * mult
            heat_pct = (total_risk / equity * 100) if equity > 0 else 0

            # Pause reason
            pause = _get_pause_reason(pdata, heat_pct)

            # Format columns
            pos_str = f"{num_pos}/{max_pos}"
            cash_int = int(cash)
            heat_str = f"{heat_pct:.1f}"

            rows.append(
                f"{abbr} {quality_abbr} {score:>3} {rr_display}"
                f" {er_str} {pos_str:>3} {cash_int:>4} {heat_str:>4} {pause:>4}"
            )

        header = "PRT  Q  SCR  RR  ER POS CASH HEAT PAUS\n"
        sep = "\u2500" * 40 + "\n"
        table = "<b>PORTFOLIOS</b>\n<pre>"
        table += header + sep
        for r in rows:
            table += r + "\n"
        table += "</pre>\n"
        return table
    except Exception as e:
        logger.debug(f"Could not build portfolio summary table: {e}")
        return ""


# =========================================================================
# /signals
# =========================================================================


async def cmd_signals(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show V4 real-time scanned signals grouped by market (filters closed markets)."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return
    try:
        from src.persistence.store import StateStore

        # DB branch: if trading_db is wired, query signals from V4-DB.
        # Regime and scan_time metadata still come from StateStore (not in DB schema).
        from src.persistence.trading_db import TradingDB as _TradingDB
        from telegram_daemon import async_read_json

        data: dict[str, Any] | None = None
        _raw_db = getattr(bot, "trading_db", None)
        if isinstance(_raw_db, _TradingDB):
            db = _raw_db
            db_signals = db.signals.get_recent(hours=24, limit=100)
            if db_signals:
                data = {
                    "signals": [_signal_row_to_dict(s) for s in db_signals],
                    "timestamp": db_signals[0].timestamp,  # most recent signal's ts
                    "regime": "N/A",
                    "crypto_regime": "N/A",
                }
                # Enrich regime/scan_time from StateStore if available.
                store_data = StateStore().read("signals", "v4", schema_version=1)
                if store_data is not None:
                    data["regime"] = store_data.get("regime", "N/A")
                    data["crypto_regime"] = store_data.get("crypto_regime", "N/A")
                    data["vix"] = store_data.get("vix", 20.0)
                    data["total_scanned"] = store_data.get("total_scanned", len(db_signals))
                    # Prefer StateStore timestamp if present — it's the actual scan_time
                    if store_data.get("timestamp"):
                        data["timestamp"] = store_data["timestamp"]

        if data is None:
            # Existing StateStore path (unchanged)
            data = StateStore().read("signals", "v4", schema_version=1)
            # One-shot legacy migration: promote a lingering v4_signals.json only
            # when the store is still empty. Skipping migration when the store
            # already has fresh data avoids overwriting it with stale legacy
            # content.
            if data is None:
                legacy = Path(__file__).parent.parent.parent / "data" / "v4_signals.json"
                if legacy.exists():
                    legacy_data = await async_read_json(legacy)
                    if isinstance(legacy_data, dict):
                        StateStore().write("signals", "v4", legacy_data, schema_version=1)
                        data = legacy_data
                    try:
                        legacy.unlink()
                    except OSError:
                        pass

        if data is None:
            await bot._safe_reply(update, "V4 no ha escaneado aun. Espera al proximo ciclo.")
            return

        signals = data.get("signals", [])
        scan_time = data.get("timestamp", "")
        regime = data.get("regime", "N/A")
        crypto_regime = data.get("crypto_regime", "N/A")

        # Calculate age of scan
        age_str = ""
        try:
            ts = datetime.fromisoformat(scan_time)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            age_mins = (datetime.now(tz=UTC) - ts).total_seconds() / 60
            age_str = f" (hace {age_mins:.0f}m)"
        except (ValueError, AttributeError) as e:
            logger.debug(f"Could not parse scan time '{scan_time}': {e}")

        cal = bot._get_trading_calendar()
        # Keep original signals for display, but identify closed markets
        closed_markets = set()
        for s in signals:
            symbol = s["symbol"]
            market = get_market(symbol)
            if market != "crypto" and not cal.is_market_open(symbol):
                closed_markets.add(market.upper())

        # Load actual positions to override flags + direction
        try:
            state_data = await async_read_json(STATE_FILE)
            actual_positions: dict[str, set[str]] = {}
            actual_directions: dict[str, str] = {}
            if state_data:
                portfolios_data = _extract_portfolios(state_data)
                for portfolio_name, portfolio_key in [
                    ("CON", "conservative"),
                    ("HYB", "hybrid"),
                    ("SMT", "smart"),
                    ("CVR", "carver"),
                    ("MAX", "max"),
                ]:
                    if portfolio_key in portfolios_data:
                        positions = portfolios_data[portfolio_key].get("position_details", [])
                        for pos in positions:
                            sym = pos.get("symbol")
                            if sym:
                                if sym not in actual_positions:
                                    actual_positions[sym] = set()
                                    actual_directions[sym] = pos.get("direction", "long")
                                actual_positions[sym].add(portfolio_name)
            logger.debug(f"Loaded {len(actual_positions)} symbols with actual positions")
        except Exception as e:
            logger.warning(f"Could not load actual positions for /signals: {e}")
            state_data = None
            actual_positions = {}
            actual_directions = {}

        def format_signal_row(s: dict[str, Any]) -> str:
            """Format a single signal row with full entry criteria."""
            symbol = s["symbol"]
            score = s.get("score", 0)
            direction = s.get("direction", "LONG")
            rr = s.get("risk_reward", 0)

            # Override direction with actual position direction if exists
            if symbol in actual_directions:
                actual_dir = actual_directions[symbol]
                if actual_dir == "long":
                    direction = "STRONG_LONG" if abs(score) >= 40 else "LONG"
                else:
                    direction = "STRONG_SHORT" if abs(score) >= 40 else "SHORT"

            # Entry criteria fields
            regime_ok = s.get("regime_ok", False)
            sector_regime_ok = s.get("sector_regime_ok", True)

            # Override regime flags for symbols with actual positions
            if symbol in actual_positions:
                regime_ok = True
                sector_regime_ok = True
            volume_mult = s.get("volume_mult")
            efficiency_ratio = s.get("efficiency_ratio", 0)

            # DIR: Direction (L+, L, N, S, S+)
            dir_map = {
                "STRONG_LONG": "L+",
                "LONG": "L ",
                "NEUTRAL": "N ",
                "SHORT": "S ",
                "STRONG_SHORT": "S+",
            }
            dir_str = dir_map.get(direction, "L ")

            # VX: VIX/Global regime
            vx_str = "OK" if regime_ok else "!!"

            # SC: Sector regime
            sc_str = "OK" if sector_regime_ok else "!!"

            # MOM: Momentum bars count
            momentum_bars = s.get("momentum_bars_count", 0)
            if momentum_bars > 0:
                mom_str = (
                    f"{momentum_bars}\u2191"
                    if direction in ["LONG", "STRONG_LONG"]
                    else f"{momentum_bars}\u2193"
                )
            else:
                mom_str = "--"

            # VOL: Volume multiplier
            vol_str = " -- " if volume_mult is None else f"{volume_mult:.2f}"[:4]

            # Q: Entry quality
            quality = s.get("entry_quality", "")
            quality_code = {
                "EXCELLENT": "E",
                "GOOD": "G",
                "FAIR": "F",
                "POOR": "P",
            }.get(quality, "-")

            # R:R
            rr_str = f"{rr:.1f}"[:3].rjust(3)

            # ER: Efficiency Ratio
            if math.isnan(efficiency_ratio):  # NaN check
                er_str = "nan "
            elif efficiency_ratio >= _MIN_EFFICIENCY_RATIO or efficiency_ratio > 0:
                er_str = f"{efficiency_ratio:.2f}"[:4].rjust(4)
            else:
                er_str = "!0.0"

            sym = symbol[:7].ljust(7)
            scr = f"{score:+.0f}"[:4].rjust(4)
            flags = s.get("portfolio_flags", "-----")

            return f"{sym} {dir_str} {scr} {quality_code} {rr_str} {er_str} {vx_str} {sc_str} {mom_str} {vol_str} {flags}\n"

        # Show total symbols scanned
        total_scanned = data.get("total_scanned", len(data.get("signals", [])))
        # Señales = only signals with at least one non-dash flag (valid entry candidates)
        num_signals = sum(
            1 for s in signals if any(c != "-" for c in s.get("portfolio_flags", "-----"))
        )
        msg = "<b>SENALES REAL-TIME</b>\n\n"
        msg += f"<b>Scan:</b>{age_str} | <b>Escaneados:</b> {total_scanned} | <b>Se\u00f1ales:</b> {num_signals} | <b>SPY:</b> {regime} | <b>BTC:</b> {crypto_regime}\n"
        msg += f"<code>R:R>={_MIN_RISK_REWARD} ER>={_MIN_EFFICIENCY_RATIO} VOL>={_MIN_VOLUME_MULT}x</code>\n"

        # Check for calendar events affecting trading
        event_warnings = []
        if cal.is_fomc_day():
            event_warnings.append("FOMC (CON bloqueado)")
        if cal.is_cpi_day():
            now_et = datetime.now(ET_TZ)
            if now_et.hour < 10:
                event_warnings.append("CPI (CON espera 10:00 ET)")
            else:
                event_warnings.append("CPI (post-release)")
        if cal.is_nfp_day():
            now_et = datetime.now(ET_TZ)
            if now_et.hour < 10:
                event_warnings.append("NFP (CON espera 10:00 ET)")
            else:
                event_warnings.append("NFP (post-release)")
        if event_warnings:
            msg += f"<b>EVENTOS:</b> {' | '.join(event_warnings)}\n"

        # Portfolio summary table (merged status + criteria)
        vix_level = data.get("vix", 20.0)
        msg += _build_portfolio_summary_table(state_data, vix_level)
        msg += "\n"

        # Show ALL scanned signals with full entry details
        if not data.get("signals", []):
            msg += "<i>V4 no ha escaneado aun</i>"
        else:
            all_signals = data.get("signals", [])
            markets: dict[str, list[dict[str, Any]]] = {
                "us": [],
                "crypto": [],
                "futures": [],
                "forex": [],
                "cfds": [],
                "europe": [],
                "asia": [],
                "emerging": [],
            }
            for s in all_signals:
                market = get_market(s["symbol"])
                if market in markets:
                    markets[market].append(s)
                else:
                    markets["us"].append(s)

            market_headers = {
                "us": "US/CANADA",
                "crypto": "CRYPTO",
                "futures": "FUTUROS CME",
                "forex": "FOREX",
                "cfds": "CFD INDICES",
                "europe": "EUROPA",
                "asia": "ASIA",
                "emerging": "EMERGENTES",
            }

            header = "SYM     DR  SCR Q R:R ER   VX SC MO VL   chskm\n"
            header += "\u2500" * 48 + "\n"

            # Skip markets disabled in scan_markets config
            scan_cfg = get_config().scan_markets
            market_enabled = {
                "us": scan_cfg.us_stocks,
                "crypto": scan_cfg.crypto,
                "futures": scan_cfg.futures,
                "forex": scan_cfg.forex,
                "cfds": scan_cfg.cfd_indices,
                "europe": scan_cfg.international,
                "asia": scan_cfg.international,
                "emerging": scan_cfg.international,
            }

            for market_key in [
                "europe",
                "us",
                "crypto",
                "futures",
                "forex",
                "cfds",
                "asia",
                "emerging",
            ]:
                if not market_enabled.get(market_key, True):
                    continue
                market_signals = markets[market_key]
                if market_signals:
                    sample_symbol = market_signals[0]["symbol"]
                    state, next_event, _mins = _get_market_state_for_signal(sample_symbol)

                    total_count = len(market_signals)
                    # Sort: owned positions first, then by score/RR/ER
                    market_signals = sorted(
                        market_signals,
                        key=lambda x: (
                            0 if x["symbol"] in actual_positions else 1,
                            -abs(x.get("score", 0)),
                            -x.get("risk_reward", 0),
                            -x.get("efficiency_ratio", 0),
                        ),
                    )

                    # Skip closed markets entirely (except 24/7 markets)
                    always_show = ("crypto", "futures", "forex", "cfds")
                    if state == "CLOSED" and market_key not in always_show:
                        continue

                    display_signals = market_signals[:10]

                    market_label = market_headers[market_key]
                    market_state_str = ""
                    if state == "OPEN":
                        market_state_str = f" \U0001f7e2 {next_event}"
                    elif state == "WAIT":
                        market_state_str = f" \U0001f7e1 {next_event}"
                    elif market_key == "crypto":
                        market_state_str = " \U0001f7e2 24/7"

                    msg += f"<b>{market_label}{market_state_str} ({total_count})</b>\n<pre>"
                    msg += header
                    for s in display_signals:
                        msg += format_signal_row(s)
                    msg += "</pre>\n"

        # Legend
        msg += "\n<code>Q=Quality(E/G/F/P) ER=EfficiencyRatio</code>\n"
        msg += "<code>VX=VIX/Global SC=Sector regime</code>\n"
        msg += "<code>MO=momentum VL=volume</code>\n"
        msg += "<code>chskm=holding .=ready -=no !=corr</code>\n"
        msg += "<code>*=max \u20ac=cash #=halt ~=cool/EOD</code>"

        await bot._safe_reply(update, bot._truncate_message(msg))
    except Exception as e:
        logger.exception(f"Error in cmd_signals: {e}")
        await bot._safe_reply(update, bot._format_error("obtener senales"))


# =========================================================================
# /regime
# =========================================================================


async def cmd_regime(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Get current market regime (global + sectors) or symbol-specific regime."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    if not await bot._check_rate_limit(update):
        return
    try:
        if not REGIME_AVAILABLE:
            await bot._safe_reply(
                update,
                "Regime detector not available.\n"
                "Install required dependencies or check logs for import errors.",
            )
            return

        detector = bot._get_regime_detector()
        sector_detector = bot._get_sector_detector()

        if detector is None or sector_detector is None:
            await bot._safe_reply(update, "Regime detector not initialized.")
            return

        # Check if symbol argument provided
        symbol = context.args[0].upper() if context.args else None

        if symbol and (len(symbol) > 15 or not all(c.isalnum() or c in ".-" for c in symbol)):
            await bot._safe_reply(update, "Invalid symbol format.")
            return

        if symbol:
            await _show_symbol_regime(update, symbol, detector, sector_detector, bot)
            return

        # Extended sector proxies
        sector_proxies = [
            ("SOXX", "Semiconductors"),
            ("XLF", "Financials"),
            ("GDX", "Gold Miners"),
            ("XBI", "Biotech"),
            ("XLE", "Energy"),
            ("XLK", "Technology"),
        ]

        def _get_all_regimes() -> tuple[str, float, str, list[tuple[str, str]]]:
            """Fetch all regime data in one blocking call."""
            global_state = detector.get_full_regime()
            global_regime = global_state.trend_regime.value
            vix_level = global_state.vix_level

            # Crypto regime
            try:
                crypto_regime, _ = sector_detector.get_sector_regime("BTC-USD")
                crypto_value = crypto_regime.value
            except (ValueError, KeyError, AttributeError) as e:
                logger.warning(f"Failed to get crypto regime: {e}")
                crypto_value = "N/A"

            # Sector regimes
            sector_results = []
            for proxy, name in sector_proxies:
                try:
                    regime_obj, _ = sector_detector.get_sector_regime(proxy)
                    sector_results.append((name, regime_obj.value))
                except (ValueError, KeyError, AttributeError) as e:
                    logger.debug(f"Failed to get regime for {proxy}: {e}")
                    sector_results.append((name, "N/A"))

            return global_regime, vix_level, crypto_value, sector_results

        (
            global_regime,
            vix_level,
            crypto_value,
            sector_results,
        ) = await asyncio.to_thread(_get_all_regimes)

        # VIX interpretation
        if vix_level < 15:
            vix_status = "COMPLACENT"
            vix_advice = "Full size"
        elif vix_level < 20:
            vix_status = "MILD"
            vix_advice = "Normal"
        elif vix_level < 25:
            vix_status = "ELEVATED"
            vix_advice = "50% size"
        elif vix_level < 30:
            vix_status = "HIGH"
            vix_advice = "25% size"
        else:
            vix_status = "PANIC"
            vix_advice = "No entry"

        # Regime trading implications
        regime_implication = {
            "BULL": ("LONG allowed", "No shorts"),
            "BEAR": ("SHORT allowed", "No longs"),
            "SIDEWAYS": ("Both allowed", "50% size"),
        }
        regime_base = global_regime.split("_")[0] if "_" in global_regime else global_regime
        impl = regime_implication.get(regime_base, ("Check", "Check"))

        msg = "<b>MARKET REGIME</b>\n\n"

        msg += "<b>GLOBAL (SPY)</b>\n"
        msg += f"<pre>Regime:   {global_regime}\n"
        msg += f"VIX:      {vix_level:.1f} ({vix_status})\n"
        msg += f"Position: {vix_advice}\n"
        msg += f"Trading:  {impl[0]}</pre>\n\n"

        # Crypto section
        msg += "<b>CRYPTO (BTC)</b>\n"
        crypto_base = crypto_value.split("_")[0] if "_" in crypto_value else crypto_value
        crypto_impl = regime_implication.get(crypto_base, ("Check", "Check"))
        msg += f"<pre>Regime:   {crypto_value}\n"
        msg += f"Trading:  {crypto_impl[0]}</pre>\n\n"

        # Sectors as compact table
        msg += "<b>SECTORS REGIME</b>\n<pre>"
        for name, regime_value in sector_results:
            regime_short = regime_value[:4].upper() if regime_value != "N/A" else "N/A "
            indicator = "+" if "BULL" in regime_value else "-" if "BEAR" in regime_value else "~"
            msg += f"{name:<13} {regime_short} {indicator}\n"
        msg += "</pre>\n"

        # Sector momentum ranking
        try:

            def _get_sector_ranking() -> list[tuple[str, float]]:
                from src.regime.sector_ranking import get_sector_ranker

                ranker = get_sector_ranker()
                return ranker.get_sector_ranking()

            ranking = await asyncio.to_thread(_get_sector_ranking)
            msg += "<b>SECTOR MOMENTUM</b>\n<pre>"
            for i, (sector, score) in enumerate(ranking[:8], 1):
                trend = "\u2191" if score > 1 else ("\u2193" if score < -1 else "\u2192")
                msg += f"{i}. {sector:<14}{score:>+5.1f}%{trend}\n"
            msg += "</pre>\n"
        except (ImportError, ValueError, KeyError, AttributeError) as e:
            logger.debug(f"Sector momentum unavailable: {e}")

        msg += "<code>All portfolios: sector filter active</code>"

        await bot._safe_reply(update, bot._truncate_message(msg))
    except Exception as e:
        logger.exception(f"Error in cmd_regime: {e}")
        await bot._safe_reply(update, bot._format_error("obtener regimen"))


async def _show_symbol_regime(
    update: Update,
    symbol: str,
    detector: Any,
    sector_detector: Any,
    bot: "TradingTelegramBot",
) -> None:
    """Show regime information for a specific symbol."""
    try:
        from src.regime.sector_mapping import (
            get_global_proxy_for_region,
            get_region,
            get_sector_info,
            get_sector_proxy,
        )

        def _get_symbol_regime_data() -> dict[str, Any]:
            region = get_region(symbol)
            global_proxy = get_global_proxy_for_region(region)
            sector_proxy = get_sector_proxy(symbol)
            sector_info = get_sector_info(symbol)

            global_state = detector.get_full_regime()
            global_regime = global_state.trend_regime.value
            vix_level = global_state.vix_level

            try:
                sector_regime_obj, _ = sector_detector.get_sector_regime(sector_proxy)
                sector_regime = sector_regime_obj.value
            except (ValueError, KeyError, AttributeError) as e:
                logger.debug(f"Failed to get sector regime for {sector_proxy}: {e}")
                sector_regime = "N/A"

            if global_proxy != sector_proxy:
                try:
                    global_proxy_regime_obj, _ = sector_detector.get_sector_regime(global_proxy)
                    global_proxy_regime = global_proxy_regime_obj.value
                except (ValueError, KeyError, AttributeError) as e:
                    logger.debug(f"Failed to get global proxy regime for {global_proxy}: {e}")
                    global_proxy_regime = "N/A"
            else:
                global_proxy_regime = sector_regime

            return {
                "region": region,
                "global_proxy": global_proxy,
                "sector_proxy": sector_proxy,
                "sector_name": sector_info["sector"],
                "global_regime": global_regime,
                "global_proxy_regime": global_proxy_regime,
                "sector_regime": sector_regime,
                "vix_level": vix_level,
            }

        data = await asyncio.to_thread(_get_symbol_regime_data)

        # Determine trading decision
        global_allowed = "BULL" in data["global_regime"] or "SIDEWAYS" in data["global_regime"]
        sector_allowed = "BULL" in data["sector_regime"] or "SIDEWAYS" in data["sector_regime"]

        if global_allowed and sector_allowed:
            decision = "\u2705 ALLOWED"
            decision_detail = "Both global and sector regimes support entry"
        elif not sector_allowed:
            decision = "\u274c BLOCKED"
            decision_detail = f"Sector veto ({data['sector_proxy']} {data['sector_regime']})"
        elif not global_allowed:
            decision = "\u274c BLOCKED"
            decision_detail = f"Global veto ({data['global_proxy']} {data['global_regime']})"
        else:
            decision = "\u26a0\ufe0f CHECK"
            decision_detail = "Verify regime conditions"

        msg = f"<b>REGIME INFO: {symbol}</b>\n\n"

        msg += "<b>CLASSIFICATION</b>\n"
        msg += f"<pre>Region:       {data['region']}\n"
        msg += f"Sector:       {data['sector_name']}</pre>\n\n"

        msg += "<b>GLOBAL REGIME</b>\n"
        msg += f"<pre>Proxy:        {data['global_proxy']}\n"
        msg += f"Regime:       {data['global_proxy_regime']}\n"
        msg += f"VIX:          {data['vix_level']:.1f}</pre>\n\n"

        msg += "<b>SECTOR REGIME</b>\n"
        msg += f"<pre>Proxy:        {data['sector_proxy']}\n"
        msg += f"Regime:       {data['sector_regime']}</pre>\n\n"

        msg += "<b>TRADING DECISION</b>\n"
        msg += f"<pre>{decision}\n"
        msg += f"{decision_detail}</pre>\n\n"

        # Show mapping tier
        from src.config import get_config

        cfg = get_config()
        overrides = cfg._raw.get("sector_regime", {}).get("overrides", {})

        if symbol in overrides:
            tier = "Tier 1: Config Override"
        elif data["sector_name"] != "general":
            tier = "Tier 2: Built-in Mapping"
        elif data["sector_proxy"] != data["global_proxy"]:
            tier = "Tier 3: Auto-mapped (yfinance)"
        else:
            tier = "Tier 4: Regional Fallback"

        msg += f"<code>Mapping: {tier}</code>"

        await bot._safe_reply(update, bot._truncate_message(msg))

    except Exception as e:
        logger.exception(f"Error in _show_symbol_regime: {e}")
        await bot._safe_reply(
            update,
            f"\u274c Error getting regime for {html.escape(symbol)}\nMake sure the symbol is valid.",
        )


# =========================================================================
# /calendar
# =========================================================================


async def cmd_calendar(
    update: Update,
    _context: ContextTypes.DEFAULT_TYPE,
    bot: "TradingTelegramBot",
) -> None:
    """Show market calendar with clear table of all markets."""
    if not bot._has_message(update):
        return
    if not bot._is_authorized(update):
        return
    try:
        cal = bot._get_trading_calendar()

        now_munich = datetime.now(MUNICH_TZ)
        now_et = datetime.now(ET_TZ)

        markets_info = [
            ("Crypto", "BTC-USD", "CRYPTO"),
            ("CME", "MES-FUT", "CME"),
            ("Forex", "EURUSD-FX", "FOREX"),
            ("CFDs", "IBUS500-CFD", "CME"),
            ("US", "AAPL", "US"),
            ("Europe", "BNP.PA", "EU"),
            ("UK", "BA.L", "UK"),
            ("Japan", "9984.T", "JP"),
            ("Singapore", "D05.SI", "SG"),
            ("HongKong", "3690.HK", "HK"),
            ("India", "TCS.NS", "IN"),
        ]

        def time_to_munich(market_code: str, t: "time") -> str:
            if market_code == "CRYPTO":
                return "24/7"
            mh = MARKET_HOURS.get(market_code)
            if not mh or not mh.timezone:
                return "--:--"
            market_tz = mh.timezone
            local_now = datetime.now(market_tz)
            dt = datetime.combine(local_now.date(), t)
            dt = dt.replace(tzinfo=market_tz)
            munich_dt = dt.astimezone(MUNICH_TZ)
            return str(munich_dt.strftime("%H:%M"))

        def get_market_times(market_code: str) -> dict[str, str]:
            if market_code == "CRYPTO":
                return {
                    "open": "24/7",
                    "start": "24/7",
                    "stop": "24/7",
                    "close": "24/7",
                }
            mh = MARKET_HOURS.get(market_code)
            if not mh:
                return {"open": "--", "start": "--", "stop": "--", "close": "--"}

            open_t = mh.open_time
            close_t = mh.close_time

            start_min = open_t.minute + 30
            start_hour = open_t.hour + (start_min // 60)
            start_min = start_min % 60
            start_t = time(start_hour % 24, start_min)

            if close_t.minute >= 30:
                stop_t = time(close_t.hour, close_t.minute - 30)
            else:
                stop_t = time((close_t.hour - 1) % 24, close_t.minute + 30)

            return {
                "open": time_to_munich(market_code, open_t),
                "start": time_to_munich(market_code, start_t),
                "stop": time_to_munich(market_code, stop_t),
                "close": time_to_munich(market_code, close_t),
            }

        def get_market_state_cal(_symbol: str, market_code: str) -> tuple[str, str, int]:
            if market_code == "CRYPTO":
                return ("OPEN", "--", 999999)

            mh = MARKET_HOURS.get(market_code)
            if not mh or not mh.timezone:
                return ("??", "--", 999999)

            market_tz = mh.timezone
            local_now = datetime.now(market_tz)
            t = local_now.time()
            weekday = local_now.weekday()

            open_t = mh.open_time
            close_t = mh.close_time

            # --- Overnight sessions (CME 18:00-17:00, Forex 17:00-17:00) ---
            if mh.overnight:
                # Daily break: close_t <= t < open_t (e.g. 17:00-18:00 CME)
                in_daily_break = close_t <= t < open_t if close_t != open_t else False

                # Weekend rules
                is_weekend = False
                if (weekday == 5) or (weekday == 6 and t < open_t):  # Saturday: always closed
                    is_weekend = True
                elif weekday == 4 and in_daily_break:
                    # Friday in daily break = weekend (no reopen until Sunday)
                    is_weekend = True

                if is_weekend:
                    # Next open: Sunday evening
                    if weekday == 5:
                        days_ahead = 1  # Sat → Sun
                    elif weekday == 6:
                        days_ahead = 0  # Sun → tonight
                    else:
                        days_ahead = 2  # Fri → Sun
                    next_open = datetime.combine(
                        local_now.date() + timedelta(days=days_ahead), open_t
                    )
                    next_open = next_open.replace(tzinfo=market_tz)
                    mins = int((next_open - local_now).total_seconds() // 60)
                    return ("CLOSED", f"open {format_countdown(mins)}", mins)

                if in_daily_break:
                    # In daily break (e.g. 17:00-18:00 ET for CME)
                    next_open = datetime.combine(local_now.date(), open_t)
                    next_open = next_open.replace(tzinfo=market_tz)
                    mins = int((next_open - local_now).total_seconds() // 60)
                    return ("WAIT", f"reopen {format_countdown(mins)}", mins)

                # In session — calculate time until daily break (close_t)
                if t >= open_t:
                    # After open: break is tomorrow's close_t
                    break_dt = datetime.combine(local_now.date() + timedelta(days=1), close_t)
                else:
                    # Before close: break is today's close_t
                    break_dt = datetime.combine(local_now.date(), close_t)
                break_dt = break_dt.replace(tzinfo=market_tz)
                mins = int((break_dt - local_now).total_seconds() // 60)
                return ("OPEN", f"break {format_countdown(mins)}", mins)

            # --- Standard daytime sessions ---
            if weekday >= 5:
                days_until_monday = (7 - weekday) % 7
                if days_until_monday == 0:
                    days_until_monday = 7
                next_open = datetime.combine(
                    local_now.date() + timedelta(days=days_until_monday),
                    open_t,
                )
                next_open = next_open.replace(tzinfo=market_tz)
                mins = int((next_open - local_now).total_seconds() // 60)
                return ("CLOSED", f"open {format_countdown(mins)}", mins)

            start_min = open_t.minute + 30
            start_hour = open_t.hour + (start_min // 60)
            start_min = start_min % 60
            start_t = time(start_hour % 24, start_min)

            if close_t.minute >= 30:
                stop_t = time(close_t.hour, close_t.minute - 30)
            else:
                stop_t = time((close_t.hour - 1) % 24, close_t.minute + 30)

            if t < open_t:
                open_dt = datetime.combine(local_now.date(), open_t)
                open_dt = open_dt.replace(tzinfo=market_tz)
                mins = int((open_dt - local_now).total_seconds() // 60)
                return ("CLOSED", f"open {format_countdown(mins)}", mins)

            if open_t <= t < start_t:
                start_dt = datetime.combine(local_now.date(), start_t)
                start_dt = start_dt.replace(tzinfo=market_tz)
                mins = int((start_dt - local_now).total_seconds() // 60)
                return ("WAIT", f"start {format_countdown(mins)}", mins)

            if mh.lunch_start and mh.lunch_end and mh.lunch_start <= t < mh.lunch_end:
                lunch_end_dt = datetime.combine(local_now.date(), mh.lunch_end)
                lunch_end_dt = lunch_end_dt.replace(tzinfo=market_tz)
                mins = int((lunch_end_dt - local_now).total_seconds() // 60)
                return ("WAIT", f"end_l {format_countdown(mins)}", mins)

            if start_t <= t < stop_t:
                # Show "lunch" as next step if lunch break comes before stop
                if mh.lunch_start and mh.lunch_end and t < mh.lunch_start:
                    lunch_dt = datetime.combine(local_now.date(), mh.lunch_start)
                    lunch_dt = lunch_dt.replace(tzinfo=market_tz)
                    mins = int((lunch_dt - local_now).total_seconds() // 60)
                    return ("OPEN", f"lunch {format_countdown(mins)}", mins)
                stop_dt = datetime.combine(local_now.date(), stop_t)
                stop_dt = stop_dt.replace(tzinfo=market_tz)
                mins = int((stop_dt - local_now).total_seconds() // 60)
                return ("OPEN", f"stop {format_countdown(mins)}", mins)

            if stop_t <= t < close_t:
                close_dt = datetime.combine(local_now.date(), close_t)
                close_dt = close_dt.replace(tzinfo=market_tz)
                mins = int((close_dt - local_now).total_seconds() // 60)
                return ("WAIT", f"close {format_countdown(mins)}", mins)

            next_day = local_now.date() + timedelta(days=1)
            while next_day.weekday() >= 5:
                next_day += timedelta(days=1)
            next_open = datetime.combine(next_day, open_t)
            next_open = next_open.replace(tzinfo=market_tz)
            mins = int((next_open - local_now).total_seconds() // 60)
            return ("CLOSED", f"open {format_countdown(mins)}", mins)

        # Build market data
        market_rows: list[dict[str, Any]] = []
        for name, symbol, market_code in markets_info:
            state, next_event, mins = get_market_state_cal(symbol, market_code)
            times = get_market_times(market_code)
            market_rows.append(
                {
                    "name": name,
                    "state": state,
                    "next": next_event,
                    "mins": mins,
                    "open": times["open"],
                    "start": times["start"],
                    "stop": times["stop"],
                    "close": times["close"],
                }
            )

        # Sort by state priority
        state_priority = {"OPEN": 0, "WAIT": 1, "CLOSED": 2, "??": 3}
        market_rows.sort(key=lambda x: (state_priority.get(x["state"], 3), x["mins"]))

        # Header
        msg = "<b>MARKET CALENDAR</b>\n"
        msg += f"<code>{now_munich.strftime('%a %b %d, %H:%M')} Munich</code>\n\n"

        msg += "<pre>"
        msg += "St   Market Next      Start Stop\n"
        msg += "---- ------ --------- ----- -----\n"

        short_names = {
            "Crypto": "Crypto",
            "CME": "CME",
            "Forex": "Forex",
            "CFDs": "CFDs",
            "US": "US",
            "Europe": "Europe",
            "UK": "UK",
            "Japan": "Japan",
            "Singapore": "Singap",
            "HongKong": "HK",
            "India": "India",
        }

        for row in market_rows:
            st = row["state"][:4]
            if st == "CLOS":
                st = "CLSD"
            state_str = st.ljust(4)
            name_str = (short_names.get(row["name"], row["name"][:6]) or row["name"][:6]).ljust(6)
            next_str = row["next"][:9].ljust(9)
            msg += f"{state_str} {name_str} {next_str} {row['start']:>5} {row['stop']:>5}\n"

        msg += "</pre>\n"

        # Events section
        msg += "<b>EVENTOS</b>\n"
        events = []

        if cal.is_fomc_day():
            events.append("[FOMC] NO TRADING")

        if cal.is_cpi_day():
            if now_et.hour < 10:
                release_et = now_et.replace(hour=8, minute=30, second=0, microsecond=0)
                safe_et = now_et.replace(hour=10, minute=0, second=0, microsecond=0)
                release_munich = release_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                safe_munich = safe_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                events.append(f"[CPI] {release_munich} - esperar {safe_munich}")
            else:
                events.append("[OK] CPI publicado")

        if cal.is_nfp_day():
            if now_et.hour < 10:
                release_et = now_et.replace(hour=8, minute=30, second=0, microsecond=0)
                safe_et = now_et.replace(hour=10, minute=0, second=0, microsecond=0)
                release_munich = release_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                safe_munich = safe_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                events.append(f"[NFP] {release_munich} - esperar {safe_munich}")
            else:
                events.append("[OK] NFP publicado")

        # Upcoming FOMC
        for fomc in FOMC_DATES:
            days_until = (fomc.date() - now_munich.date()).days
            if 0 < days_until <= 7:
                events.append(f"[FOMC] en {days_until} dias ({fomc.strftime('%b %d')})")
                break

        if not events:
            events.append("[OK] Sin restricciones")

        for event in events:
            msg += f"  {event}\n"

        await bot._safe_reply(update, bot._truncate_message(msg))
    except Exception as e:
        logger.exception(f"Error in cmd_calendar: {e}")
        await bot._safe_reply(update, bot._format_error("obtener calendario"))
