"""PositionEventsRepo: append-only audit of position mutations."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.position_events import (
    PositionEventsRepo,
    should_log_trail,
)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def repo(conn: sqlite3.Connection) -> PositionEventsRepo:
    return PositionEventsRepo(lambda: conn)


def test_record_entry(repo: PositionEventsRepo):
    id1 = repo.record(
        portfolio="HYBRID",
        symbol="AAPL",
        event_type="ENTRY",
        delta_shares=10.0,
        price=150.0,
    )
    assert id1 > 0


def test_record_rejects_unknown_event_type(repo: PositionEventsRepo):
    with pytest.raises(ValueError, match="event_type"):
        repo.record(
            portfolio="HYBRID",
            symbol="AAPL",
            event_type="HACK",
            delta_shares=10.0,
            price=150.0,
        )


def test_record_rejects_nan_price(repo: PositionEventsRepo):
    with pytest.raises(ValueError, match="finite"):
        repo.record(
            portfolio="HYBRID",
            symbol="AAPL",
            event_type="ENTRY",
            delta_shares=10.0,
            price=float("nan"),
        )


def test_record_rejects_nan_delta_shares(repo: PositionEventsRepo):
    with pytest.raises(ValueError, match="finite"):
        repo.record(
            portfolio="HYBRID",
            symbol="AAPL",
            event_type="ENTRY",
            delta_shares=float("nan"),
            price=150.0,
        )


def test_for_position_returns_history(repo: PositionEventsRepo):
    repo.record(portfolio="H", symbol="AAPL", event_type="ENTRY", delta_shares=10, price=150)
    repo.record(portfolio="H", symbol="AAPL", event_type="PARTIAL_EXIT", delta_shares=-4, price=155)
    repo.record(portfolio="H", symbol="AAPL", event_type="FULL_EXIT", delta_shares=-6, price=160)
    events = repo.for_position("H", "AAPL")
    assert len(events) == 3
    # newest first
    assert events[0].event_type == "FULL_EXIT"
    assert events[-1].event_type == "ENTRY"


def test_sum_shares_by_position(repo: PositionEventsRepo):
    repo.record(portfolio="H", symbol="AAPL", event_type="ENTRY", delta_shares=10, price=150)
    repo.record(portfolio="H", symbol="AAPL", event_type="PARTIAL_EXIT", delta_shares=-4, price=155)
    repo.record(portfolio="H", symbol="MSFT", event_type="ENTRY", delta_shares=5, price=400)
    sums = repo.sum_shares_by_position()
    assert sums[("H", "AAPL")] == pytest.approx(6.0)
    assert sums[("H", "MSFT")] == pytest.approx(5.0)


def test_should_log_trail_above_threshold():
    # 0.5% of 100 = 0.5
    assert should_log_trail(stop_before=95.0, stop_after=95.6, entry_price=100.0) is True


def test_should_log_trail_below_threshold():
    assert should_log_trail(stop_before=95.0, stop_after=95.3, entry_price=100.0) is False


def test_should_log_trail_handles_none():
    assert should_log_trail(stop_before=None, stop_after=95.6, entry_price=100.0) is True


def test_no_update_or_delete(repo: PositionEventsRepo):
    assert not hasattr(repo, "update")
    assert not hasattr(repo, "delete")
