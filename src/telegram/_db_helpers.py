"""Bot ↔ V4-DB interaction helpers: row adapters + trading_db guard.

Private module scoped to ``src/telegram``.  Co-locates bot-side DB bridges so
that call sites across ``commands_basic``, ``commands_analytics`` and
``commands_market`` have a single import surface rather than three duplicated
guard patterns.

Phase 3b extraction.  See
``docs/superpowers/specs/2026-04-24-v4-db-phase3b-telegram-helpers-design.md``.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.persistence.trading_db import TradingDB
    from src.persistence.trading_db.dtos import SignalRow
    from telegram_daemon import TradingTelegramBot


async def load_state_dict_db_or_json(bot: TradingTelegramBot) -> dict[str, Any] | None:
    """Build the legacy state dict, preferring V4-DB over paper_trading_v4.json.

    DB path (preferred, used when ``bot.trading_db`` is a real TradingDB):
    constructs a StateManager bound to the DB and calls
    ``load_legacy_state_via_sm``, which assembles the standard 5 portfolios
    from the snapshots/positions/cash_events tables and renders the legacy
    ``{"portfolios": {...}, "metadata": {...}}`` dict shape.

    Fallback (used in tests with mock bots OR pre-cutover environments):
    reads ``paper_trading_v4.json`` directly via the existing
    ``async_read_json`` helper from telegram_daemon. PR-A2 (post-A1
    stabilization) will remove this fallback once the JSON dual-write
    path is gone.

    Returns ``None`` when neither source can produce a state dict, so
    callers can present "V4 no ha iniciado aun" to the user.
    """
    if (db := get_trading_db(bot)) is not None:
        from src.paper_trading._legacy_adapters import load_legacy_state_via_sm
        from src.paper_trading.state_manager import StateManager

        base = Path(__file__).resolve().parents[2] / "data"
        sm = StateManager(
            state_file=base / "paper_trading_v4.json",
            decisions_file=base / "v4_decisions.jsonl",
            signals_file=base / "v4_signals.json",
            trading_db=db,
        )
        return await asyncio.to_thread(load_legacy_state_via_sm, sm)

    from src.paper_trading.constants import STATE_FILE
    from telegram_daemon import async_read_json

    return await async_read_json(STATE_FILE)


def get_trading_db(bot: TradingTelegramBot) -> TradingDB | None:
    """Return ``bot.trading_db`` if it is a real ``TradingDB``, else ``None``.

    Runtime ``isinstance`` check handles two cases:

    - Production: ``bot.trading_db`` is a real ``TradingDB`` -> returned.
    - Tests: ``bot`` is a ``MagicMock`` without a real ``trading_db`` attr,
      OR ``bot.trading_db`` is itself a mock -> returns ``None`` so the
      legacy JSON fallback activates (see ``state_manager.save_state``
      dual-write).

    Callers use walrus assignment::

        if db := get_trading_db(bot):
            trades = db.trades.get_closed(portfolio="HYBRID", limit=10_000)
    """
    from src.persistence.trading_db import TradingDB as _TradingDB

    db = getattr(bot, "trading_db", None)
    return db if isinstance(db, _TradingDB) else None


def trade_row_to_dict(row: Any) -> dict[str, Any]:
    """Convert a ``TradeRow`` dataclass to the dict shape expected by trade formatters.

    ``TradeRow`` field -> formatter dict key mappings:

    - ``entry_ts``   -> ``entry_time``
    - ``exit_ts``    -> ``exit_time``
    - ``pnl_gross``  -> ``pnl``  (project-wide contract: ``Trade.pnl == GROSS``;
      fees subtracted downstream)
    - ``fees``       -> ``fees``  (single field; ``entry_commission=0``,
      ``exit_commission=0`` -- no split on DB side)
    - ``mae``/``mfe`` -> coerced to ``0.0`` when ``None`` (formatter does
      arithmetic on them)
    - ``pnl_pct``    -> derived from ``pnl_gross / (entry_price*shares*multiplier)``

    The ``format_summary`` formula
    ``pnl + entry_commission + exit_commission == pnl_gross + 0 + 0 == pnl_gross``.

    The ``cmd_metrics`` formula
    ``sum(pnl_gross) - sum(fees) == sum(pnl_net)`` (no double-deduction).
    """
    d = asdict(row)
    # Remap timestamp keys
    d["entry_time"] = d.pop("entry_ts", "")
    d["exit_time"] = d.pop("exit_ts", "")
    # pnl = GROSS (project-wide contract: Trade.pnl always gross, fees subtracted downstream)
    d["pnl"] = d.pop("pnl_gross", 0.0)
    # No commission split — DB stores a single fees field
    d["entry_commission"] = 0.0
    d["exit_commission"] = 0.0
    # Coerce None mae/mfe to 0.0 to avoid TypeError in arithmetic
    d["mae"] = d.get("mae") or 0.0
    d["mfe"] = d.get("mfe") or 0.0
    # Derive pnl_pct for R-multiple calculations in cmd_metrics
    entry_price = d.get("entry_price", 0.0) or 0.0
    shares = d.get("shares", 0.0) or 0.0
    multiplier = d.get("multiplier", 1.0) or 1.0
    notional = entry_price * shares * multiplier
    d["pnl_pct"] = (d["pnl"] / notional * 100) if notional > 0 else 0.0
    return d


def signal_row_to_dict(row: SignalRow) -> dict[str, Any]:
    """Translate a ``SignalRow`` to the legacy dict shape the /signals formatter expects.

    Fields present in ``SignalRow`` are mapped directly.  Fields that the
    formatter reads but that are NOT persisted in the DB schema
    (``portfolio_flags``, ``regime_ok``, ``sector_regime_ok``, ``volume_mult``,
    ``efficiency_ratio``, ``momentum_bars_count``) are sourced from
    ``row.components`` when the saver stored them there, or set to safe
    defaults that produce neutral formatter output (hyphens / zeros) rather
    than crashing.

    Known limitation (Task 17): Task 11's ``_SignalAdapter`` only persists the
    11 ``SignalLike`` fields; the six formatter-only fields are absent from
    the DB.  ``portfolio_flags`` will default to ``"-----"`` so
    ``num_signals`` in the header will read 0 for DB-sourced signals until
    the save path is retrofitted (Task #44).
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
