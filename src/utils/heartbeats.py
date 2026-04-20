"""
Heartbeat storage backed by StateStore.

Consolidates the four ``data/heartbeat_*.json`` files (one per producer
daemon) under a single ``heartbeat`` namespace. Each producer gets its own
key so writes from different daemons never collide:

- ``paper_v4`` — written by ``src.paper_trading.state_manager.write_heartbeat``
  (replaces ``data/heartbeat_v4.json``). Contains per-portfolio equity +
  the nested ``ib_executor`` section consumed by
  ``src.utils.ib_status.check_ib_heartbeat``.
- ``ib_executor`` — written by legacy ``archive/ib_live_v4`` paths
  (replaces ``data/heartbeat_ib_live_v4.json``). Kept for back-compat reads.
- ``telegram`` — written by ``telegram_daemon`` (replaces
  ``data/heartbeat_telegram.json``).
- ``dashboard`` — written by ``scripts/serve_dashboard`` (replaces
  ``data/heartbeat_dashboard.json``). Deleted on graceful shutdown so
  ``daemon_watchdog`` can detect a dead dashboard.

Every read migrates its corresponding legacy file in-place on first access
(idempotent). Consumers of the raw file path should switch to
``read_heartbeat(producer)``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from src.persistence.store import StateStore

logger = logging.getLogger(__name__)

_STORE = StateStore()
_NAMESPACE = "heartbeat"
_SCHEMA_VERSION = 1

# Producer -> (StateStore key, legacy path).
_PRODUCERS: dict[str, tuple[str, Path]] = {
    "paper_v4": ("paper_v4", Path("data/heartbeat_v4.json")),
    "ib_executor": ("ib_executor", Path("data/heartbeat_ib_live_v4.json")),
    "telegram": ("telegram", Path("data/heartbeat_telegram.json")),
    "dashboard": ("dashboard", Path("data/heartbeat_dashboard.json")),
}


def _resolve(producer: str) -> tuple[str, Path]:
    try:
        return _PRODUCERS[producer]
    except KeyError as e:
        raise ValueError(
            f"Unknown heartbeat producer: {producer!r} (valid: {list(_PRODUCERS)})"
        ) from e


def _migrate_legacy(legacy_path: Path, key: str) -> None:
    """One-shot migration: copy legacy heartbeat file into StateStore, then delete."""
    if not legacy_path.exists():
        return
    if _STORE.read(_NAMESPACE, key, schema_version=_SCHEMA_VERSION) is not None:
        # StateStore already up-to-date; legacy is stale.
        try:
            legacy_path.unlink()
        except OSError as e:
            logger.debug("Could not remove stale legacy heartbeat %s: %s", legacy_path, e)
        return
    try:
        raw = legacy_path.read_text(encoding="utf-8").strip()
        parsed = json.loads(raw) if raw else None
    except (json.JSONDecodeError, OSError) as e:
        logger.debug("Skipping migration of corrupt legacy heartbeat %s: %s", legacy_path, e)
        return
    if not isinstance(parsed, dict):
        return
    _STORE.write(_NAMESPACE, key, parsed, schema_version=_SCHEMA_VERSION)
    logger.info("StateStore migration: %s -> heartbeat/%s.json", legacy_path, key)
    try:
        legacy_path.unlink()
    except OSError as e:
        logger.debug("Could not remove %s after migration: %s", legacy_path, e)


def write_heartbeat(producer: str, data: dict[str, Any]) -> None:
    """Atomically write the heartbeat for ``producer``.

    Always full-overwrite semantics — heartbeats are snapshots, not
    append-only logs.
    """
    key, _ = _resolve(producer)
    _STORE.write(_NAMESPACE, key, data, schema_version=_SCHEMA_VERSION)


def read_heartbeat(producer: str) -> dict[str, Any] | None:
    """Read the heartbeat for ``producer``. Returns None if absent/corrupt.

    Performs the one-shot legacy migration on the first call for each
    producer; subsequent calls hit StateStore only.
    """
    key, legacy_path = _resolve(producer)
    _migrate_legacy(legacy_path, key)
    return _STORE.read(_NAMESPACE, key, schema_version=_SCHEMA_VERSION)


def delete_heartbeat(producer: str) -> bool:
    """Remove a heartbeat entry (used by daemons on graceful shutdown)."""
    key, legacy_path = _resolve(producer)
    removed = _STORE.delete(_NAMESPACE, key)
    # Also delete the legacy file if it happens to still exist.
    if legacy_path.exists():
        try:
            legacy_path.unlink()
            removed = True
        except OSError as e:
            logger.debug("Could not remove legacy heartbeat %s: %s", legacy_path, e)
    return removed


def heartbeat_path(producer: str) -> Path:
    """Return the filesystem path where ``producer``'s heartbeat is stored.

    Exposed for daemon_watchdog, which compares heartbeat freshness via
    file mtime. Points at the StateStore-backed location (not the legacy
    path).
    """
    key, _ = _resolve(producer)
    return _STORE.root / _NAMESPACE / f"{key}.json"
