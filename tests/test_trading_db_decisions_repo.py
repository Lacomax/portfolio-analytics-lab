"""DecisionsRepo: SCAN/SKIP/ENTRY/EXIT/PARTIAL_EXIT/REJECTED; subtype validated in Python."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.decisions import (
    VALID_SUBTYPES,
    VALID_TYPES,
    DecisionsRepo,
)


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[DecisionsRepo]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield DecisionsRepo(lambda: c)
    finally:
        c.close()


def test_log_scan_without_portfolio(repo: DecisionsRepo) -> None:
    id1 = repo.log(type="SCAN", reason="cycle start", symbol=None, portfolio=None)
    assert id1 > 0


def test_log_skip_with_subtype(repo: DecisionsRepo) -> None:
    id1 = repo.log(
        type="SKIP",
        subtype="COOLDOWN",
        portfolio="HYBRID",
        symbol="AAPL",
        reason="3 losses within 30min",
    )
    assert id1 > 0


def test_log_partial_exit(repo: DecisionsRepo) -> None:
    """PARTIAL_EXIT is a first-class type — exit_pipeline logs it on tiered exits."""
    assert "PARTIAL_EXIT" in VALID_TYPES
    id1 = repo.log(
        type="PARTIAL_EXIT",
        portfolio="MAX",
        symbol="BTC-USD",
        reason="tiered trailing +2%",
        details={"shares_closed": 0.5, "shares_remaining": 0.5, "price": 64000.0, "pnl": 120.0},
    )
    assert id1 > 0
    rows = repo.recent(portfolio="MAX", limit=1)
    assert rows[0].type == "PARTIAL_EXIT"


def test_log_rejects_unknown_type(repo: DecisionsRepo) -> None:
    with pytest.raises(ValueError, match="type"):
        repo.log(type="HACK", portfolio="HYBRID", symbol="AAPL", reason="")


def test_log_rejects_unknown_subtype(repo: DecisionsRepo) -> None:
    with pytest.raises(ValueError, match="subtype"):
        repo.log(
            type="SKIP",
            subtype="NOT_A_REAL_REASON",
            portfolio="HYBRID",
            symbol="AAPL",
            reason="",
        )


def test_log_allows_other_subtype(repo: DecisionsRepo) -> None:
    """'OTHER' is the escape hatch for new rejection reasons."""
    assert "OTHER" in VALID_SUBTYPES
    id1 = repo.log(
        type="SKIP",
        subtype="OTHER",
        portfolio="HYBRID",
        symbol="AAPL",
        reason="unforeseen filter",
        details={"filter_name": "experimental"},
    )
    assert id1 > 0


def test_log_with_threshold_and_actual(repo: DecisionsRepo) -> None:
    repo.log(
        type="SKIP",
        subtype="MIN_SCORE_FAIL",
        portfolio="HYBRID",
        symbol="AAPL",
        reason="score below threshold",
        threshold_value=45.0,
        actual_value=32.5,
    )
    rows = repo.recent(portfolio="HYBRID", limit=1)
    assert rows[0].threshold_value == 45.0
    assert rows[0].actual_value == 32.5


def test_recent_respects_portfolio_filter(repo: DecisionsRepo) -> None:
    repo.log(type="SKIP", subtype="COOLDOWN", portfolio="HYBRID", symbol="A", reason="")
    repo.log(type="SKIP", subtype="COOLDOWN", portfolio="CONSERVATIVE", symbol="A", reason="")
    h_rows = repo.recent(portfolio="HYBRID")
    assert len(h_rows) == 1
    assert h_rows[0].portfolio == "HYBRID"


def test_count_by_subtype(repo: DecisionsRepo) -> None:
    for _ in range(3):
        repo.log(type="SKIP", subtype="COOLDOWN", portfolio="H", symbol="A", reason="")
    repo.log(type="SKIP", subtype="MAX_POSITIONS", portfolio="H", symbol="A", reason="")
    counts = repo.count_by_subtype(hours=24)
    assert counts["COOLDOWN"] == 3
    assert counts["MAX_POSITIONS"] == 1
