"""
Close-request IPC queue backed by StateStore.

Replaces the ad-hoc ``data/close_requests.json`` / ``data/ib_close_requests.json``
filelock + read + append + write patterns that used to be duplicated across
``paper_trader_v4``, ``src/paper_trading/exit_pipeline.py``, and
``src/telegram/commands_actions.py``.

Two keys under the ``ipc_queue`` namespace:

- ``close_paper`` — paper-trader close requests written by the Telegram
  ``/close`` command and consumed by ``ExitPipeline.process_close_requests``.
- ``close_ib`` — IB-executor close requests written by ``/close SYM IB`` /
  ``/close ALL IB`` and consumed by ``PaperTraderV4._process_ib_close_requests``
  (plus the re-queue path when TWS is disconnected).

Each key stores a dict of shape ``{"items": [<request>, ...]}`` — StateStore
requires a dict payload; the request list lives under ``items``.

All operations are atomic: ``append_*`` and ``drain_*`` use
``StateStore.transact`` so concurrent writes from multiple daemons cannot
lose entries. One-shot migration copies any legacy file into the store on
first access.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.persistence.store import StateStore

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

_STORE = StateStore()
_NAMESPACE = "ipc_queue"
_KEY_PAPER = "close_paper"
_KEY_IB = "close_ib"
_SCHEMA_VERSION = 1

_LEGACY_PAPER_FILE = Path("data/close_requests.json")
_LEGACY_IB_FILE = Path("data/ib_close_requests.json")


def _migrate(legacy_path: Path, key: str) -> None:
    """One-shot migration: legacy list JSON -> StateStore ``{"items": [...]}``."""
    if not legacy_path.exists():
        return
    if _STORE.read(_NAMESPACE, key, schema_version=_SCHEMA_VERSION) is not None:
        try:
            legacy_path.unlink()
        except OSError as e:
            logger.debug("Could not remove stale legacy %s: %s", legacy_path, e)
        return
    try:
        raw = legacy_path.read_text(encoding="utf-8").strip()
        parsed = json.loads(raw) if raw else []
    except (json.JSONDecodeError, OSError) as e:
        logger.debug("Skipping migration of corrupt %s: %s", legacy_path, e)
        return
    if not isinstance(parsed, list):
        return
    _STORE.write(_NAMESPACE, key, {"items": parsed}, schema_version=_SCHEMA_VERSION)
    logger.info("StateStore migration: %s -> ipc_queue/%s.json", legacy_path, key)
    try:
        legacy_path.unlink()
    except OSError as e:
        logger.debug("Could not remove %s after migration: %s", legacy_path, e)


def _normalize_to_ib_symbol(symbol: str) -> tuple[str, str | None]:
    """Convert a possibly-Yahoo-format symbol to its IB contract symbol.

    Returns ``(ib_symbol, yahoo_symbol_or_None)``. If the input is already
    in IB format (or unknown to the registry), the second element is
    ``None`` and the input is returned unchanged.

    This is what closes the SPM.MI / SPM dedup gap from incident
    2026-04-29: ``exit_pipeline`` queues in Yahoo format (``"SPM.MI"``)
    while the reconciler queues in IB format (``"SPM"``). Without
    normalisation the queue accumulates duplicates that fail one path
    (Yahoo) and succeed the other (IB), creating retry noise.
    """
    if not symbol:
        return symbol, None
    try:
        from src.core.symbol_registry import get as _get_reg
    except ImportError:
        return symbol, None
    entry = _get_reg(symbol)
    if entry and entry.ib_symbol and entry.ib_symbol != symbol:
        return entry.ib_symbol, symbol
    return symbol, None


def _append(key: str, legacy_path: Path, requests: list[dict[str, Any]]) -> None:
    """Atomically append requests to the given key (dedup by ``symbol``).

    Dedup matches the legacy behavior documented in bug #190: if a symbol
    is already queued, skip the new entry instead of adding a duplicate.

    For the IB queue (``key == _KEY_IB``), inbound symbols are normalised
    to IB-contract format before dedup so Yahoo-format and IB-format
    requests for the same underlying do not coexist.
    """
    if not requests:
        return
    _migrate(legacy_path, key)
    with _STORE.transact(_NAMESPACE, key, schema_version=_SCHEMA_VERSION) as data:
        items = data.setdefault("items", [])
        existing_symbols = {r.get("symbol") for r in items if isinstance(r, dict)}
        for req in requests:
            sym = req.get("symbol")
            entry = req
            if key == _KEY_IB and sym:
                ib_sym, yahoo_sym = _normalize_to_ib_symbol(sym)
                if ib_sym != sym:
                    entry = {**req, "symbol": ib_sym, "yahoo_symbol": yahoo_sym}
                    sym = ib_sym
            if sym and sym in existing_symbols:
                continue
            items.append(entry)
            if sym:
                existing_symbols.add(sym)


def _drain(key: str, legacy_path: Path) -> list[dict[str, Any]]:
    """Atomically read + clear the queue."""
    _migrate(legacy_path, key)
    with _STORE.transact(_NAMESPACE, key, schema_version=_SCHEMA_VERSION) as data:
        items: list[dict[str, Any]] = list(data.get("items", []))
        data["items"] = []
    return items


def append_paper_close_requests(requests: list[dict[str, Any]]) -> None:
    """Append paper close requests. Writer side of the Telegram ``/close`` path."""
    _append(_KEY_PAPER, _LEGACY_PAPER_FILE, requests)


def append_ib_close_requests(requests: list[dict[str, Any]]) -> None:
    """Append IB close requests. Writer side of ``/close SYM IB`` / ``/close ALL IB``."""
    _append(_KEY_IB, _LEGACY_IB_FILE, requests)


def drain_paper_close_requests() -> list[dict[str, Any]]:
    """Pop all pending paper close requests atomically."""
    return _drain(_KEY_PAPER, _LEGACY_PAPER_FILE)


def drain_ib_close_requests() -> list[dict[str, Any]]:
    """Pop all pending IB close requests atomically."""
    return _drain(_KEY_IB, _LEGACY_IB_FILE)


def _transact(
    key: str, legacy_path: Path, updater_fn: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]
) -> None:
    _migrate(legacy_path, key)
    with _STORE.transact(_NAMESPACE, key, schema_version=_SCHEMA_VERSION) as data:
        current = list(data.get("items", []))
        data["items"] = updater_fn(current)


def transact_paper_close_requests(
    updater_fn: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
) -> None:
    """Atomic read-modify-write over the paper close queue."""
    _transact(_KEY_PAPER, _LEGACY_PAPER_FILE, updater_fn)


def transact_ib_close_requests(
    updater_fn: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
) -> None:
    """Atomic read-modify-write over the IB close queue."""
    _transact(_KEY_IB, _LEGACY_IB_FILE, updater_fn)
