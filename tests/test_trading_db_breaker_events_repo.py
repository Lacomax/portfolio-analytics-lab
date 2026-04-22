"""BreakerEventsRepo: audit of circuit breaker TRIPPED/RESET transitions."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.breaker_events import BreakerEventsRepo


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[BreakerEventsRepo]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield BreakerEventsRepo(lambda: c)
    finally:
        c.close()


def test_record_tripped(repo: BreakerEventsRepo):
    id1 = repo.record(
        portfolio="HYBRID",
        breaker_type="DAILY_LOSS",
        state="TRIPPED",
        reason="daily PnL -3.5% < -3.0%",
    )
    assert id1 > 0


def test_record_reset(repo: BreakerEventsRepo):
    id1 = repo.record(
        portfolio="HYBRID",
        breaker_type="DAILY_LOSS",
        state="RESET",
        reason="new trading day",
    )
    assert id1 > 0


def test_record_rejects_unknown_state(repo: BreakerEventsRepo):
    with pytest.raises(ValueError, match="state"):
        repo.record(
            portfolio="HYBRID",
            breaker_type="DAILY_LOSS",
            state="ACTIVE",
            reason="wrong",
        )


def test_record_rejects_unknown_type(repo: BreakerEventsRepo):
    with pytest.raises(ValueError, match="breaker_type"):
        repo.record(
            portfolio="HYBRID",
            breaker_type="UNKNOWN",
            state="TRIPPED",
            reason="x",
        )


def test_recent_for_portfolio(repo: BreakerEventsRepo):
    repo.record(portfolio="H", breaker_type="DAILY_LOSS", state="TRIPPED", reason="a")
    repo.record(portfolio="H", breaker_type="VIX", state="TRIPPED", reason="b")
    repo.record(portfolio="C", breaker_type="DAILY_LOSS", state="TRIPPED", reason="c")
    events = repo.recent_for_portfolio("H", limit=10)
    assert len(events) == 2
    assert all(e.portfolio == "H" for e in events)


def test_no_update_or_delete(repo: BreakerEventsRepo):
    assert not hasattr(repo, "update")
    assert not hasattr(repo, "delete")
