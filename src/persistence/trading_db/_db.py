# src/persistence/trading_db/_db.py
"""TradingDB public facade: repos + transaction() context manager.

The facade exposes one repository per table plus a ``transaction()``
that hands out repos backed by a single shared connection for atomic
multi-table writes. Outside a transaction, each repo gets its own
factory opening+closing connections per call — matching read-mostly
access patterns from Telegram and dashboard daemons.

Implementation note — per-repo ``conn.commit()`` suppression
------------------------------------------------------------
Every repo write method calls ``conn.commit()`` immediately after its
INSERT. This is intentional for standalone use (each write is durable
on its own), but it breaks ``transaction()`` atomicity: a mid-block
commit would persist earlier rows before the rollback target.

The fix: inside the transaction the repos receive a ``_TxConnection``
proxy whose ``commit()`` is a no-op. The real commit fires exactly once
on clean exit of the ``with`` block via the underlying
``sqlite3.Connection``. On any ``BaseException`` (including
``KeyboardInterrupt``) the rollback runs before the connection is closed.

Note: direct monkey-patching of ``sqlite3.Connection.commit`` is not
possible on Python 3.12+ because built-in extension type attributes are
read-only. The proxy avoids that restriction entirely.

This approach keeps the repo implementations unchanged (Phase 1 scope)
and the suppression is fully contained to ``_db.py``.
"""

from __future__ import annotations

import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Generator

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.reconcile import ReconcileService
from src.persistence.trading_db.repositories.breaker_events import BreakerEventsRepo
from src.persistence.trading_db.repositories.cash_events import CashEventsRepo
from src.persistence.trading_db.repositories.decisions import DecisionsRepo
from src.persistence.trading_db.repositories.position_events import PositionEventsRepo
from src.persistence.trading_db.repositories.positions import PositionsRepo
from src.persistence.trading_db.repositories.signals import SignalsRepo
from src.persistence.trading_db.repositories.snapshots import SnapshotsRepo
from src.persistence.trading_db.repositories.trades import TradesRepo


class _TxConnection:
    """Proxy that wraps ``sqlite3.Connection`` for the transaction scope.

    Suppresses ``commit()`` so that per-repo auto-commits cannot durably
    persist partial writes before the transaction boundary fires. All
    other attribute accesses forward to the real connection via
    ``__getattr__``.
    """

    def __init__(self, real: sqlite3.Connection) -> None:
        self._real = real

    def commit(self) -> None:
        """No-op: the real commit is owned by ``TradingDB.transaction()``."""

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def _make_conn_factory(path: Path | str) -> Callable[[], sqlite3.Connection]:
    def _factory() -> sqlite3.Connection:
        return create_connection(path)

    return _factory


class TradingDB:
    """Root entry point for V4-DB.

    Instantiate once per process. The constructor opens a short-lived
    connection to run pending migrations, then closes it. Each repo
    method call opens+closes its own connection on demand via the
    factory. Inside ``transaction()``, all repos share one connection.
    """

    def __init__(self, path: Path | str):
        self._path: Path | str = Path(path) if path != ":memory:" else path
        self._initialize_schema()
        factory = _make_conn_factory(self._path)
        self.positions = PositionsRepo(factory)
        self.trades = TradesRepo(factory)
        self.snapshots = SnapshotsRepo(factory)
        self.decisions = DecisionsRepo(factory)
        self.cash_events = CashEventsRepo(factory)
        self.position_events = PositionEventsRepo(factory)
        self.signals = SignalsRepo(factory)
        self.breaker_events = BreakerEventsRepo(factory)
        self.reconcile = ReconcileService(factory)

    def _initialize_schema(self) -> None:
        conn = create_connection(self._path)
        try:
            apply_pending(conn)
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Generator[TransactionContext, None, None]:
        """Open a single connection shared across all repo writes inside
        the ``with`` block. Commits on clean exit; rolls back on any
        exception (including ``ValueError`` from repo validation).

        Per-repo ``conn.commit()`` calls are suppressed for the duration
        via a ``_TxConnection`` proxy so that intermediate INSERTs cannot
        be durably written before the block completes. The real commit
        fires exactly once at the end. See module docstring for rationale.
        """
        conn = create_connection(self._path)
        proxy = _TxConnection(conn)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield TransactionContext(cast("sqlite3.Connection", proxy))
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def close(self) -> None:
        """No-op at present (no pinned connections). Present so callers
        can use ``try/finally`` or fixture teardown without knowing the
        internal connection strategy.
        """


def _make_shared_factory(conn: sqlite3.Connection) -> Callable[[], sqlite3.Connection]:
    def _factory() -> sqlite3.Connection:
        return conn

    return _factory


class TransactionContext:
    """Repo bundle backed by a single connection for the transaction scope."""

    def __init__(self, conn: sqlite3.Connection):
        factory = _make_shared_factory(conn)
        self.positions = PositionsRepo(factory)
        self.trades = TradesRepo(factory)
        self.snapshots = SnapshotsRepo(factory)
        self.decisions = DecisionsRepo(factory)
        self.cash_events = CashEventsRepo(factory)
        self.position_events = PositionEventsRepo(factory)
        self.signals = SignalsRepo(factory)
        self.breaker_events = BreakerEventsRepo(factory)
