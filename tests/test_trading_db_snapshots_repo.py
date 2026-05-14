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


def test_daily_equity_history_returns_last_per_day(repo: SnapshotsRepo) -> None:
    """``daily_equity_history`` collapses intra-day snapshots to last-of-day.

    Mirrors what the dashboard ``app.js`` equity-curve renderer needs:
    one (date, equity) pair per day, with the most recent snapshot's
    equity for that day.
    """
    from datetime import UTC, datetime, timedelta

    today = datetime.now(UTC).date()
    yest = today - timedelta(days=1)
    # Same day, two snapshots — last one's equity should win
    repo.insert(_sample(ts=f"{today}T08:00:00+00:00", equity=10100))
    repo.insert(_sample(ts=f"{today}T16:00:00+00:00", equity=10250))
    repo.insert(_sample(ts=f"{yest}T18:00:00+00:00", equity=9950))
    history = repo.daily_equity_history("HYBRID", days=7)
    by_date = dict(history)
    assert by_date[str(today)] == 10250.0  # last-of-today wins
    assert by_date[str(yest)] == 9950.0


def test_daily_equity_history_partitions_by_portfolio(repo: SnapshotsRepo) -> None:
    """Cross-portfolio rows do not leak into a single portfolio's history."""
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    repo.insert(_sample(portfolio="HYBRID", ts=f"{today}T10:00:00+00:00", equity=10100))
    repo.insert(_sample(portfolio="CARVER", ts=f"{today}T10:00:00+00:00", equity=10500))
    hyb = repo.daily_equity_history("HYBRID", days=7)
    car = repo.daily_equity_history("CARVER", days=7)
    assert dict(hyb)[str(today)] == 10100.0
    assert dict(car)[str(today)] == 10500.0


def test_daily_equity_history_respects_days_window(repo: SnapshotsRepo) -> None:
    """Snapshots older than the ``days`` window are excluded."""
    from datetime import UTC, datetime, timedelta

    today = datetime.now(UTC).date()
    far_past = today - timedelta(days=60)
    repo.insert(_sample(ts=f"{today}T10:00:00+00:00", equity=10100))
    repo.insert(_sample(ts=f"{far_past}T10:00:00+00:00", equity=8000))
    history = repo.daily_equity_history("HYBRID", days=30)
    by_date = dict(history)
    assert str(today) in by_date
    assert str(far_past) not in by_date


def test_daily_equity_history_split_returns_realized(repo: SnapshotsRepo) -> None:
    """``daily_equity_history_split`` returns (date, equity, realized_pnl).

    Used by the dashboard's drill-down view to render a "closed equity"
    overlay (initial_capital + realized_pnl) alongside the marked-to-market
    total equity line.
    """
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    repo.insert(
        _sample(ts=f"{today}T10:00:00+00:00", equity=10300, realized_pnl=120, unrealized_pnl=180)
    )
    history = repo.daily_equity_history_split("HYBRID", days=7)
    assert len(history) == 1
    d, eq, realized = history[0]
    assert d == str(today)
    assert eq == 10300.0
    assert realized == 120.0


def test_daily_equity_history_split_last_of_day_wins(repo: SnapshotsRepo) -> None:
    """Intra-day snapshots collapse to last-of-day for both equity and realized."""
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    repo.insert(_sample(ts=f"{today}T08:00:00+00:00", equity=10100, realized_pnl=50))
    repo.insert(_sample(ts=f"{today}T16:00:00+00:00", equity=10250, realized_pnl=200))
    history = repo.daily_equity_history_split("HYBRID", days=7)
    assert len(history) == 1
    _d, eq, realized = history[0]
    assert eq == 10250.0
    assert realized == 200.0


def test_daily_equity_history_full_returns_unrealized(repo: SnapshotsRepo) -> None:
    """``daily_equity_history_full`` returns (date, equity, realized, unrealized).

    Used by the IB drill-down to compute closed equity as
    ``equity - unrealized`` (IB realized isn't known broker-side because
    the account's initial funding is unknown to the codebase).
    """
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    repo.insert(
        _sample(
            portfolio="IB_LIVE",
            ts=f"{today}T10:00:00+00:00",
            equity=13_000,
            realized_pnl=0,
            unrealized_pnl=300,
        )
    )
    history = repo.daily_equity_history_full("IB_LIVE", days=7)
    assert len(history) == 1
    _d, eq, realized, unreal = history[0]
    assert eq == 13_000.0
    assert realized == 0.0
    assert unreal == 300.0
    assert eq - unreal == 12_700.0  # closed equity for IB


def test_daily_equity_history_full_partitions_by_portfolio(repo: SnapshotsRepo) -> None:
    """Cross-portfolio rows don't leak: IB_LIVE and HYBRID stay separate."""
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    repo.insert(
        _sample(portfolio="HYBRID", ts=f"{today}T10:00:00+00:00", equity=10_100, unrealized_pnl=50)
    )
    repo.insert(
        _sample(
            portfolio="IB_LIVE", ts=f"{today}T10:00:00+00:00", equity=13_000, unrealized_pnl=300
        )
    )
    hyb = repo.daily_equity_history_full("HYBRID", days=7)
    ib = repo.daily_equity_history_full("IB_LIVE", days=7)
    assert hyb[0][3] == 50.0
    assert ib[0][3] == 300.0
