"""
StateStore — namespace-partitioned JSON state with schema versioning.

Task #6 foundation (see docs/plans/2026-04-19-statestore-design.md).

Consolidates the 19 scattered `data/*.json` files (heartbeats, portfolio
state, breakers, pauses, IPC queues) into a single API with:

- **Namespace partitioning**: `heartbeat`, `portfolio`, `breakers`, etc.
  Each namespace is a subdirectory under ``data/state/``.
- **Schema versioning**: every payload carries a ``_schema_version`` key;
  readers return None (and log) on version mismatch rather than silently
  consuming corrupt data.
- **Atomic RMW**: ``transact(ns, key, schema)`` acquires a per-file lock
  once, loads, yields the value for mutation, and writes back on exit.
  Kills the TOCTOU bug class by construction (bug #11 in BUG_PREVENTION).

Current scope: MVP with read/write/transact. Migration of the 19 existing
files is **deferred to follow-up commits** per the execution plan; this
commit lands the API + one example schema (heartbeat) + tests.

Usage (target pattern for migrated callsites):

    from src.persistence.store import StateStore

    store = StateStore()  # default root = data/state/

    # Read (returns None if missing or schema-version mismatch)
    hb = store.read("heartbeat", "paper_v4", HeartbeatPayload)

    # Write (atomic; creates namespace dir if missing)
    store.write("heartbeat", "paper_v4", hb, schema_version=1)

    # Atomic RMW (prevents TOCTOU)
    with store.transact("portfolio", "smart", PortfolioPayload) as pf:
        if pf is None:
            continue
        pf.num_positions += 1
        # value is written on context exit
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, TypeVar

try:
    import filelock

    _FILELOCK_AVAILABLE = True
except ImportError:
    import types as _types

    filelock = _types.ModuleType("filelock")  # stub for type checker
    _FILELOCK_AVAILABLE = False

logger = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_ROOT = Path(__file__).parent.parent.parent / "data" / "state"
_SCHEMA_VERSION_KEY = "_schema_version"


class StateStore:
    """Namespace-partitioned JSON store with schema versioning.

    Thread-safe: per-file :class:`filelock.FileLock` is used for every
    write and transact. Reads are lock-free (optimistic; the JSON file
    is atomic at the OS level thanks to :func:`os.replace`).

    Not a cache. Every read hits disk. If you need in-process caching,
    layer it above this class.
    """

    def __init__(self, root: Path | None = None):
        """Create or open a StateStore rooted at ``root`` (default
        ``data/state/``). The directory is created lazily on first write.
        """
        self.root = root or _DEFAULT_ROOT
        self._in_process_locks: dict[str, threading.Lock] = {}
        self._in_process_locks_guard = threading.Lock()

    # =========================================================================
    # PATH HELPERS
    # =========================================================================

    def _path(self, namespace: str, key: str) -> Path:
        """Resolve the file path for a (namespace, key) pair."""
        if not namespace or "/" in namespace or ".." in namespace:
            raise ValueError(f"Invalid namespace: {namespace!r}")
        if not key or "/" in key or ".." in key:
            raise ValueError(f"Invalid key: {key!r}")
        return self.root / namespace / f"{key}.json"

    def _lock_path(self, path: Path) -> Path:
        """Path to the filelock sidecar file."""
        return path.with_suffix(path.suffix + ".lock")

    @contextmanager
    def _locked(self, path: Path) -> Any:
        """Acquire both in-process and cross-process locks for ``path``.

        Falls back to a pure in-process Lock if ``filelock`` is unavailable
        (logs a critical warning since that loses multi-daemon safety).
        """
        key = str(path)
        with self._in_process_locks_guard:
            lock = self._in_process_locks.setdefault(key, threading.Lock())

        if _FILELOCK_AVAILABLE:
            file_lock = filelock.FileLock(str(self._lock_path(path)), timeout=10.0)
            with lock, file_lock:
                yield
        else:
            logger.critical(
                "filelock unavailable — StateStore falling back to in-process lock "
                "only. Multi-daemon safety lost. Install: pip install filelock"
            )
            with lock:
                yield

    # =========================================================================
    # PUBLIC API
    # =========================================================================

    def read(self, namespace: str, key: str, schema_version: int = 1) -> dict[str, Any] | None:
        """Read and return the payload dict, or None on missing/version mismatch.

        Returns None (with a log) if:
        - The file does not exist.
        - The file is invalid JSON.
        - The ``_schema_version`` key is absent or does not match ``schema_version``.

        The caller is responsible for coercing the returned ``dict`` into
        its dataclass (e.g. via ``MyPayload(**data)``). Keeping read()
        untyped lets multiple callsites share the same store for different
        payload shapes without coupling StateStore to every schema.
        """
        path = self._path(namespace, key)
        if not path.exists():
            return None
        try:
            with path.open(encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("StateStore.read(%s/%s): parse error: %s", namespace, key, e)
            return None

        if not isinstance(data, dict):
            logger.warning(
                "StateStore.read(%s/%s): payload is not a dict (got %s)",
                namespace,
                key,
                type(data).__name__,
            )
            return None

        stored_version = data.get(_SCHEMA_VERSION_KEY)
        if stored_version != schema_version:
            logger.info(
                "StateStore.read(%s/%s): schema version mismatch "
                "(stored=%s, expected=%s) — returning None. Run migration.",
                namespace,
                key,
                stored_version,
                schema_version,
            )
            return None

        # Strip the version key before returning to the caller
        return {k: v for k, v in data.items() if k != _SCHEMA_VERSION_KEY}

    def write(
        self,
        namespace: str,
        key: str,
        value: Any,
        *,
        schema_version: int,
    ) -> None:
        """Atomically write ``value`` under ``(namespace, key)``.

        ``value`` may be a dict or a dataclass instance — dataclass is
        auto-converted via :func:`dataclasses.asdict`. Creates the
        namespace directory on first write.

        Write is atomic at the OS level: the payload is written to a
        temp file in the same directory, then :func:`os.replace` renames
        it atomically into place. Partial writes cannot be observed.
        """
        path = self._path(namespace, key)
        path.parent.mkdir(parents=True, exist_ok=True)

        if is_dataclass(value) and not isinstance(value, type):
            payload = asdict(value)
        elif isinstance(value, dict):
            payload = dict(value)
        else:
            raise TypeError(
                f"StateStore.write expected dict or dataclass; got {type(value).__name__}"
            )

        payload[_SCHEMA_VERSION_KEY] = schema_version

        with self._locked(path):
            self._atomic_write(path, key, payload)

    @contextmanager
    def transact(
        self,
        namespace: str,
        key: str,
        schema_version: int = 1,
    ) -> Any:
        """Atomic read-modify-write under a single lock acquisition.

        Yields a mutable dict representing the current payload. If the
        key does not yet exist (or was stored under a different schema
        version), yields an empty dict so the caller can populate it
        directly via ``data[key] = ...`` without a None check.

        The value is written back on context exit. If the dict is empty
        AND the key did not exist before, nothing is written — this
        preserves the invariant that transacting over a missing key
        with no mutation is a no-op.

        Important: the caller must mutate the yielded dict in place.
        Reassigning (``data = {...}``) has no effect on the persisted
        value because the local variable doesn't propagate out of the
        ``with`` block.

        Usage::

            with store.transact("heartbeat", "paper_v4") as hb:
                hb["timestamp"] = datetime.now().isoformat()
                hb["status"] = "running"
                # written on context exit
        """
        path = self._path(namespace, key)
        path.parent.mkdir(parents=True, exist_ok=True)

        with self._locked(path):
            # Read under lock
            loaded: dict[str, Any] | None = None
            if path.exists():
                try:
                    with path.open(encoding="utf-8") as f:
                        raw = json.load(f)
                    if isinstance(raw, dict):
                        stored_version = raw.get(_SCHEMA_VERSION_KEY)
                        if stored_version == schema_version:
                            loaded = {k: v for k, v in raw.items() if k != _SCHEMA_VERSION_KEY}
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("StateStore.transact(%s/%s): read error: %s", namespace, key, e)

            # Yield a dict the caller can mutate (empty if missing).
            mutable: dict[str, Any] = loaded if loaded is not None else {}
            yield mutable

            # Skip write if the key did not exist AND the caller did not
            # populate anything — keeps transact() over a missing key a
            # true no-op.
            if loaded is None and not mutable:
                return
            payload = dict(mutable)
            payload[_SCHEMA_VERSION_KEY] = schema_version
            self._atomic_write(path, key, payload)

    def _atomic_write(
        self,
        path: Path,
        key: str,
        payload: dict[str, Any],
        *,
        max_retries: int = 3,
    ) -> None:
        """Write ``payload`` JSON to ``path`` via tmp + ``os.replace`` with
        retry-with-backoff on transient ``OSError``.

        Windows + cloud-sync filter drivers (cldflt, Dropbox, Google Drive)
        can hold brief handles on dot-prefixed ``.tmp`` files or the target
        during real-time scanning / placeholder reconciliation, causing
        ``os.replace`` to fail with ``WinError 5`` even when no user-space
        writer is racing. Retrying with 50ms/100ms/200ms backoff covers the
        99% case without masking real bugs (3 consecutive failures still
        raise the underlying ``OSError``).

        Caller is responsible for acquiring the per-path lock via
        :meth:`_locked` before invoking this.
        """
        for attempt in range(max_retries):
            tmp_fd, tmp_path = tempfile.mkstemp(
                prefix=f".{key}.", suffix=".tmp", dir=str(path.parent)
            )
            try:
                with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2, default=str)
                    f.flush()
                    os.fsync(f.fileno())
                Path(tmp_path).replace(path)
                return
            except OSError as e:
                try:
                    Path(tmp_path).unlink()
                except FileNotFoundError:
                    pass
                if attempt == max_retries - 1:
                    raise
                logger.debug(
                    "StateStore._atomic_write(%s) attempt %d failed: %s — retrying",
                    path.name,
                    attempt + 1,
                    e,
                )
                time.sleep(0.05 * (2**attempt))  # 50ms, 100ms, 200ms
            except Exception:
                try:
                    Path(tmp_path).unlink()
                except FileNotFoundError:
                    pass
                raise

    def delete(self, namespace: str, key: str) -> bool:
        """Remove the stored payload. Returns True if a file was removed."""
        path = self._path(namespace, key)
        with self._locked(path):
            if path.exists():
                path.unlink()
                return True
            return False

    def list_keys(self, namespace: str) -> list[str]:
        """List all keys in a namespace (sorted). Empty list if namespace missing."""
        ns_path = self.root / namespace
        if not ns_path.exists():
            return []
        return sorted(p.stem for p in ns_path.iterdir() if p.suffix == ".json")
