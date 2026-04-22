"""SnapshotsRepo: time-series insert + latest-per-portfolio query."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.dtos import SnapshotRow
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.snapshots import SnapshotsRepo


def _sample(portfolio: str = "HYBRID", **overrides: Any) -> SnapshotRow:  # noqa: ANN003
    base = {
        "id": None,
        "portfolio": portfolio,
        "ts": "2026-04-22T10:00:00+00:00",
        "equity": 10050.0,
        "cash": 5000.0,
        "realized_pnl": 50.0,
        "unrealized_pnl": 0.0,
        "fees_total": 2.0,
        "open_positions": 3,
        "heat_pct": 1.5,
        "peak_equity": 10100.0,
        "drawdown_pct": 0.5,
        "vix": 18.5,
        "consecutive_losses": 0,
        "cooling_until": None,
        "total_trades": 20,
        "wins": 12,
        "losses": 8,
        "total_commissions": 45.0,
    }
    base.update(overrides)
    return SnapshotRow(**base)


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[SnapshotsRepo]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield SnapshotsRepo(lambda: c)
    finally:
        c.close()


def test_insert_assigns_id(repo: SnapshotsRepo) -> None:
    id1 = repo.insert(_sample())
    assert id1 > 0


def test_latest_returns_most_recent(repo: SnapshotsRepo) -> None:
    repo.insert(_sample(ts="2026-04-22T10:00:00+00:00", equity=10000))
    repo.insert(_sample(ts="2026-04-22T11:00:00+00:00", equity=10050))
    repo.insert(_sample(ts="2026-04-22T12:00:00+00:00", equity=10100))
    latest = repo.latest("HYBRID")
    assert latest is not None
    assert latest.equity == 10100.0


def test_latest_per_portfolio_partitions(repo: SnapshotsRepo) -> None:
    repo.insert(_sample(portfolio="HYBRID", equity=10050))
    repo.insert(_sample(portfolio="CONSERVATIVE", equity=10020))
    latest = repo.latest_per_portfolio()
    assert latest["HYBRID"].equity == 10050.0
    assert latest["CONSERVATIVE"].equity == 10020.0


def test_latest_returns_none_when_empty(repo: SnapshotsRepo) -> None:
    assert repo.latest("HYBRID") is None
