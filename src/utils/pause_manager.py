"""
Per-Portfolio Pause Manager
============================

Centralized read/write for per-portfolio pause state.
Uses data/paused_portfolios.json as the single source of truth.

Thread-safe via FileLock (same pattern as state_manager.py).

Usage:
    from src.utils.pause_manager import pause_portfolio, resume_portfolio, is_paused

    pause_portfolio("smart", "Emergency halt (drawdown 10.3%)")
    is_paused("smart")  # True
    resume_portfolio("smart")
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    import filelock

    _HAS_FILELOCK = True
except ImportError:
    import types as _types

    filelock = _types.ModuleType("filelock")  # stub for type checker
    _HAS_FILELOCK = False

logger = logging.getLogger(__name__)

# File paths
PAUSED_FILE = Path("data/paused_portfolios.json")
_LOCK_FILE = Path("data/paused_portfolios.json.lock")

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


def _read_paused() -> dict[str, Any]:
    """Read paused portfolios from JSON file (under lock)."""
    if not PAUSED_FILE.exists():
        return {}
    try:
        data = json.loads(PAUSED_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return data
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to read paused_portfolios.json: %s", e)
        return {}


def _write_paused(data: dict[str, Any]) -> None:
    """Write paused portfolios to JSON file."""
    PAUSED_FILE.parent.mkdir(parents=True, exist_ok=True)
    PAUSED_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _get_lock() -> Any:
    """Get a FileLock context manager (or nullcontext if filelock unavailable)."""
    if _HAS_FILELOCK:
        return filelock.FileLock(str(_LOCK_FILE), timeout=5)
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

    Args:
        name: Portfolio name (short or full)

    Returns: True if portfolio was paused and is now resumed.
    """
    key = _resolve_name(name)
    with _get_lock():
        data = _read_paused()
        if key in data:
            del data[key]
            _write_paused(data)
            logger.info("Portfolio resumed: %s", key)
            return True
    return False


def resume_all() -> int:
    """Resume all paused portfolios.

    Returns: Number of portfolios that were resumed.
    """
    with _get_lock():
        data = _read_paused()
        count = len(data)
        if count > 0:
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
