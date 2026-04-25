"""CashEventsRepo: append-only; INSERT via record(), no update/delete methods."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.cash_events import CashEventsRepo


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def repo(conn: sqlite3.Connection) -> CashEventsRepo:
    return CashEventsRepo(lambda: conn)


def test_record_returns_row_id(repo: CashEventsRepo):
    id1 = repo.record(portfolio="HYBRID", delta_cash=-100.0, reason="ENTRY_FILL")
    id2 = repo.record(portfolio="HYBRID", delta_cash=-50.0, reason="FEE")
    assert id2 == id1 + 1


def test_record_rejects_nan(repo: CashEventsRepo):
    with pytest.raises(ValueError, match="finite"):
        repo.record(portfolio="HYBRID", delta_cash=float("nan"), reason="ENTRY_FILL")


def test_record_rejects_inf(repo: CashEventsRepo):
    with pytest.raises(ValueError, match="finite"):
        repo.record(portfolio="HYBRID", delta_cash=float("inf"), reason="ENTRY_FILL")


def test_record_rejects_unknown_reason(repo: CashEventsRepo):
    with pytest.raises(ValueError, match="reason"):
        repo.record(portfolio="HYBRID", delta_cash=100.0, reason="HACK")


def test_record_with_metadata_serializes_json(repo: CashEventsRepo, conn: sqlite3.Connection):
    repo.record(
        portfolio="HYBRID",
        delta_cash=-50.0,
        reason="ENTRY_FILL",
        source_table="trades",
        source_id=42,
        metadata={"note": "AAPL entry", "slippage_bps": 1.2},
    )
    row = conn.execute("SELECT * FROM cash_events").fetchone()
    assert row["source_table"] == "trades"
    assert row["source_id"] == 42
    assert '"slippage_bps"' in row["metadata"]


def test_for_portfolio_returns_newest_first(repo: CashEventsRepo):
    repo.record(portfolio="HYBRID", delta_cash=10.0, reason="ENTRY_FILL")
    repo.record(portfolio="CONSERVATIVE", delta_cash=20.0, reason="ENTRY_FILL")
    repo.record(portfolio="HYBRID", delta_cash=30.0, reason="EXIT_FILL")
    rows = repo.for_portfolio("HYBRID", limit=10)
    assert len(rows) == 2
    assert rows[0].delta_cash == 30.0  # newest
    assert rows[1].delta_cash == 10.0
    assert all(e.portfolio == "HYBRID" for e in rows)


def test_sum_by_portfolio(repo: CashEventsRepo):
    repo.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
    repo.record(portfolio="HYBRID", delta_cash=-500.0, reason="ENTRY_FILL")
    repo.record(portfolio="HYBRID", delta_cash=-2.0, reason="FEE")
    repo.record(portfolio="CONSERVATIVE", delta_cash=10000.0, reason="INITIAL")
    sums = repo.sum_by_portfolio()
    assert sums["HYBRID"] == pytest.approx(9498.0)
    assert sums["CONSERVATIVE"] == pytest.approx(10000.0)


def test_no_update_method(repo: CashEventsRepo):
    """Sanity: append-only means the class has no update/delete at all."""
    assert not hasattr(repo, "update")
    assert not hasattr(repo, "delete")
    assert not hasattr(repo, "update_reason")
