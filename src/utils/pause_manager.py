"""
Per-Portfolio Pause Manager
============================

Centralized read/write for per-portfolio pause state.
Uses data/paused_portfolios.json as the single source of truth.

Drawdown overrides: When a user /resume-s a drawdown-halted portfolio,
the acknowledged drawdown level is stored in data/drawdown_overrides.json.
The halt won't re-trigger until drawdown worsens by DRAWDOWN_RE_HALT_BUFFER (5pp).

Thread-safe via FileLock (same pattern as state_manager.py).

Usage:
    from src.utils.pause_manager import pause_portfolio, resume_portfolio, is_paused

    pause_portfolio("smart", "Emergency halt (drawdown 10.3%)")
    is_paused("smart")  # True
    resume_portfolio("smart")  # Sets drawdown override automatically
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.persistence.store import StateStore

if TYPE_CHECKING:
    from src.persistence.trading_db import TradingDB

logger = logging.getLogger(__name__)

# StateStore namespace + keys (replaces two separate JSON files)
_STORE = StateStore()
_NAMESPACE = "pause"
_KEY_PAUSED = "portfolios"
_KEY_OVERRIDES = "drawdown_overrides"
_SCHEMA_VERSION = 1

# Legacy paths — kept for one-shot migration. Once data/paused_portfolios.json
# and data/drawdown_overrides.json have been moved to data/state/pause/ these
# can be deleted entirely.
_LEGACY_PAUSED_FILE = Path("data/paused_portfolios.json")
_LEGACY_OVERRIDE_FILE = Path("data/drawdown_overrides.json")

# Public alias (back-compat for callers that referenced PAUSED_FILE as a path).
PAUSED_FILE = _LEGACY_PAUSED_FILE
OVERRIDE_FILE = _LEGACY_OVERRIDE_FILE

DRAWDOWN_RE_HALT_BUFFER = 5.0  # percentage points

# Regex to extract drawdown % from halt reason string
_DRAWDOWN_RE = re.compile(r"drawdown\s+([\d.]+)%")

# Short name -> full portfolio key mapping
_SHORT_TO_FULL: dict[str, str] = {
    "ALL": "ALL",
    "IB": "_ib",
    "CON": "conservative",
    "HYB": "hybrid",
    "SMT": "smart",
    "CVR": "carver",
    "MAX": "max",
    # Also accept full names
    "CONSERVATIVE": "conservative",
    "HYBRID": "hybrid",
    "SMART": "smart",
    "CARVER": "carver",
}

# All 5 portfolio keys
PORTFOLIO_KEYS = ["conservative", "hybrid", "smart", "carver", "max"]


def _resolve_name(name: str) -> str:
    """Resolve short/full portfolio name to canonical key."""
    return _SHORT_TO_FULL.get(name.upper(), name.lower())


def _migrate_legacy(legacy_path: Path, store_key: str) -> None:
    """One-shot migration: copy legacy JSON file into StateStore, then delete.

    No-op if legacy file is absent or StateStore already has a value for
    this key (idempotent on repeated daemon starts).
    """
    if not legacy_path.exists():
        return
    existing = _STORE.read(_NAMESPACE, store_key, schema_version=_SCHEMA_VERSION)
    if existing is not None:
        # StateStore already has the key → legacy file is stale; delete it.
        try:
            legacy_path.unlink()
        except OSError as e:
            logger.warning("Could not remove stale legacy file %s: %s", legacy_path, e)
        return
    try:
        raw = json.loads(legacy_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Skipping migration of corrupt legacy file %s: %s", legacy_path, e)
        return
    if not isinstance(raw, dict):
        return
    _STORE.write(_NAMESPACE, store_key, raw, schema_version=_SCHEMA_VERSION)
    logger.info(
        "StateStore migration: %s -> pause/%s.json (%d entries)",
        legacy_path,
        store_key,
        len(raw),
    )
    try:
        legacy_path.unlink()
    except OSError as e:
        logger.warning("Could not remove legacy file %s after migration: %s", legacy_path, e)


def _read_paused_unlocked() -> dict[str, Any]:
    """Read paused portfolios via StateStore.

    On first call, migrates data/paused_portfolios.json (if present) into
    data/state/pause/portfolios.json. Subsequent reads hit StateStore only.
    """
    _migrate_legacy(_LEGACY_PAUSED_FILE, _KEY_PAUSED)
    data = _STORE.read(_NAMESPACE, _KEY_PAUSED, schema_version=_SCHEMA_VERSION)
    return data or {}


# Backwards-compat alias (remove after external callers migrate).
_read_paused = _read_paused_unlocked


def _write_paused(data: dict[str, Any]) -> None:
    """Write paused portfolios via StateStore (atomic + per-file lock)."""
    _STORE.write(_NAMESPACE, _KEY_PAUSED, data, schema_version=_SCHEMA_VERSION)


def _get_lock() -> Any:
    """No-op context manager.

    StateStore acquires its own per-file lock on every read/write/transact,
    so wrapping with an outer lock here is redundant. Kept as a nullcontext
    to preserve the `with _get_lock():` call-site pattern for now — the
    transact() ctxmgr in StateStore is the right primitive for atomic RMW
    sequences if we ever need one.
    """
    from contextlib import nullcontext

    return nullcontext()


def get_paused_portfolios() -> dict[str, Any]:
    """Get all paused portfolios and their reasons.

    Returns dict like:
        {"smart": {"reason": "Emergency halt ...", "time": "2026-03-09T..."}}
    """
    with _get_lock():
        return _read_paused()


def is_paused(name: str) -> bool:
    """Check if a specific portfolio is paused.

    Args:
        name: Portfolio name (short or full: "SMT", "smart", etc.)
    """
    key = _resolve_name(name)
    with _get_lock():
        data = _read_paused()
        return key in data


def pause_portfolio(name: str, reason: str = "Manual pause") -> str:
    """Pause a single portfolio.

    Args:
        name: Portfolio name (short or full)
        reason: Reason for pausing

    Returns: Canonical portfolio key that was paused.
    """
    key = _resolve_name(name)
    with _get_lock():
        data = _read_paused()
        data[key] = {
            "reason": reason,
            "time": datetime.now(tz=UTC).isoformat(),
        }
        _write_paused(data)
    logger.info("Portfolio paused: %s (%s)", key, reason)
    return key


def pause_all(reason: str = "Manual pause") -> None:
    """Pause all 5 portfolios."""
    with _get_lock():
        data = _read_paused()
        now = datetime.now(tz=UTC).isoformat()
        for key in PORTFOLIO_KEYS:
            data[key] = {"reason": reason, "time": now}
        _write_paused(data)
    logger.info("All portfolios paused: %s", reason)


def resume_portfolio(name: str) -> bool:
    """Resume a single portfolio.

    If the portfolio was paused due to a drawdown halt, automatically sets a
    drawdown override so the halt doesn't re-trigger on the next cycle.

    Args:
        name: Portfolio name (short or full)

    Returns: True if portfolio was paused and is now resumed.
    """
    key = _resolve_name(name)
    with _get_lock():
        data = _read_paused()
        if key in data:
            reason = data[key].get("reason", "")
            del data[key]
            _write_paused(data)
            logger.info("Portfolio resumed: %s", key)
            # Auto-set drawdown override if paused for drawdown
            match = _DRAWDOWN_RE.search(reason)
            if match:
                dd_pct = float(match.group(1))
                set_drawdown_override(key, dd_pct)
                logger.info(
                    "Drawdown override set for %s at %.1f%% (re-halt at %.1f%%)",
                    key,
                    dd_pct,
                    dd_pct + DRAWDOWN_RE_HALT_BUFFER,
                )
            return True
    return False


def resume_all() -> int:
    """Resume all paused portfolios.

    Sets drawdown overrides for any drawdown-halted portfolios.

    Returns: Number of portfolios that were resumed.
    """
    with _get_lock():
        data = _read_paused()
        count = len(data)
        if count > 0:
            # Set overrides for drawdown-halted portfolios before clearing
            for key, info in data.items():
                reason = info.get("reason", "") if isinstance(info, dict) else ""
                match = _DRAWDOWN_RE.search(reason)
                if match:
                    dd_pct = float(match.group(1))
                    set_drawdown_override(key, dd_pct)
                    logger.info("Drawdown override set for %s at %.1f%%", key, dd_pct)
            _write_paused({})
            logger.info("All portfolios resumed (%d were paused)", count)
        return count


def get_paused_display() -> str:
    """Get a compact display string of paused portfolios.

    Returns: e.g., "SMT CVR" or "" if none paused.
    """
    _full_to_short = {v: k for k, v in _SHORT_TO_FULL.items() if len(k) <= 3 and k != "ALL"}
    paused = get_paused_portfolios()
    if not paused:
        return ""
    names = []
    for key in paused:
        short = _full_to_short.get(key, key.upper())
        names.append(short)
    return " ".join(sorted(names))


# =========================================================================
# Drawdown Override System
# =========================================================================


def _get_override_lock() -> Any:
    """No-op context manager — StateStore handles locking internally."""
    from contextlib import nullcontext

    return nullcontext()


def _read_overrides() -> dict[str, Any]:
    """Read drawdown overrides via StateStore (with one-shot legacy migration)."""
    _migrate_legacy(_LEGACY_OVERRIDE_FILE, _KEY_OVERRIDES)
    data = _STORE.read(_NAMESPACE, _KEY_OVERRIDES, schema_version=_SCHEMA_VERSION)
    return data or {}


def _write_overrides(data: dict[str, Any]) -> None:
    """Write drawdown overrides via StateStore."""
    _STORE.write(_NAMESPACE, _KEY_OVERRIDES, data, schema_version=_SCHEMA_VERSION)


def set_drawdown_override(name: str, drawdown_pct: float) -> None:
    """Record that user acknowledged a drawdown level via /resume.

    The emergency halt won't re-trigger until drawdown exceeds
    acknowledged_drawdown + DRAWDOWN_RE_HALT_BUFFER.
    """
    key = _resolve_name(name)
    with _get_override_lock():
        data = _read_overrides()
        data[key] = {
            "acknowledged_drawdown": drawdown_pct,
            "time": datetime.now(tz=UTC).isoformat(),
        }
        _write_overrides(data)


def get_drawdown_override(name: str) -> float | None:
    """Get the acknowledged drawdown level for a portfolio.

    Returns: The drawdown % that was acknowledged, or None if no override.
    """
    key = _resolve_name(name)
    with _get_override_lock():
        data = _read_overrides()
        entry = data.get(key)
        if isinstance(entry, dict) and "acknowledged_drawdown" in entry:
            result: float = float(entry["acknowledged_drawdown"])
            return result
        return None


def clear_drawdown_override(name: str) -> None:
    """Clear drawdown override for a portfolio (equity recovered)."""
    key = _resolve_name(name)
    with _get_override_lock():
        data = _read_overrides()
        if key in data:
            del data[key]
            _write_overrides(data)
            logger.info("Drawdown override cleared for %s (recovered)", key)


def should_override_halt(name: str, current_drawdown: float) -> bool:
    """Check if a drawdown halt should be overridden (user acknowledged it).

    Returns True if the halt should be SKIPPED (override active and drawdown
    hasn't worsened beyond the buffer).
    """
    override = get_drawdown_override(name)
    if override is None:
        return False
    return current_drawdown < override + DRAWDOWN_RE_HALT_BUFFER


# ==========================================================================
# PauseManager — class wrapper for circuit-breaker DB audit writes (V4-DB)
# ==========================================================================


class PauseManager:
    """Thin class wrapping circuit-breaker trip/reset audit writes to DB.

    Designed for the V4-DB Phase 2 integration: callers that hold a
    ``TradingDB`` instance construct a ``PauseManager`` with it so that
    every ``trip``/``reset`` call lands an immutable event row in
    ``db.breaker_events`` in addition to the existing StateStore write.

    ``state_dir`` is accepted for future StateStore path overrides and for
    test isolation; it is not currently used by the write path (the module-
    level StateStore singleton handles that).

    The DB write is best-effort: if ``trading_db`` is ``None`` (legacy
    mode) or if the breaker_type is unknown to the DB schema (ValueError),
    the StateStore write is preserved and the DB write is silently skipped.
    Unknown types arise when circuit_breaker.py passes BreakerType enum
    values (lowercase) rather than the DB's UPPER_SNAKE names — that
    translation layer is deferred to a future task.
    """

    def __init__(
        self,
        state_dir: Path | None = None,
        trading_db: TradingDB | None = None,
    ) -> None:
        self._state_dir = state_dir
        self._db = trading_db

    def trip(
        self,
        *,
        portfolio: str,
        breaker_type: str,
        reason: str,
    ) -> None:
        """Record a circuit-breaker trip.

        Writes to ``db.breaker_events`` when a TradingDB was provided.
        Silently skips DB write for unknown ``breaker_type`` values.
        """
        if self._db is not None:
            try:
                self._db.breaker_events.record(
                    portfolio=portfolio,
                    breaker_type=breaker_type,
                    state="TRIPPED",
                    reason=reason,
                )
            except ValueError:
                # breaker_type not in DB VALID_TYPES — keep StateStore
                # write, skip DB (translation layer deferred to future task)
                pass

    def reset(
        self,
        *,
        portfolio: str,
        breaker_type: str,
    ) -> None:
        """Record a circuit-breaker reset.

        Writes to ``db.breaker_events`` when a TradingDB was provided.
        Silently skips DB write for unknown ``breaker_type`` values.
        """
        if self._db is not None:
            try:
                self._db.breaker_events.record(
                    portfolio=portfolio,
                    breaker_type=breaker_type,
                    state="RESET",
                    reason="operator reset",
                )
            except ValueError:
                pass
