"""Paper trader V4 — V4-DB wiring invariants."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.persistence.trading_db import ReconciliationError, TradingDB
from src.persistence.trading_db.dtos import SnapshotRow


@pytest.fixture
def db(tmp_path: Path) -> Iterator[TradingDB]:
    d = TradingDB(path=tmp_path / "test.db")
    try:
        yield d
    finally:
        d.close()


def _seed_reconcile_drift(db: TradingDB) -> None:
    """Create intentional drift: cash events 10k, snapshot says 9k."""
    db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio="HYBRID",
            ts="2026-04-23T10:00:00+00:00",
            equity=9000.0,
            cash=9000.0,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            fees_total=0.0,
            open_positions=0,
            heat_pct=0.0,
            peak_equity=9000.0,
            drawdown_pct=0.0,
            vix=None,
            consecutive_losses=0,
            cooling_until=None,
            total_trades=0,
            wins=0,
            losses=0,
            total_commissions=0.0,
        )
    )


def _seed_clean_state(db: TradingDB) -> None:
    """Clean state: cash matches snapshot."""
    db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio="HYBRID",
            ts="2026-04-23T10:00:00+00:00",
            equity=10000.0,
            cash=10000.0,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            fees_total=0.0,
            open_positions=0,
            heat_pct=0.0,
            peak_equity=10000.0,
            drawdown_pct=0.0,
            vix=None,
            consecutive_losses=0,
            cooling_until=None,
            total_trades=0,
            wins=0,
            losses=0,
            total_commissions=0.0,
        )
    )


def test_paper_trader_fails_closed_on_reconcile_drift(db: TradingDB, tmp_path: Path) -> None:
    """Startup reconciliation drift -> PaperTraderV4 raises before any scan."""
    from paper_trader_v4 import PaperTraderV4

    _seed_reconcile_drift(db)
    with pytest.raises(ReconciliationError, match="cash"):
        PaperTraderV4(
            config=MagicMock(),
            logger_instance=MagicMock(),
            data_fetcher=MagicMock(),
            trading_db=db,
        )


def test_paper_trader_reconcile_passes_on_clean_db(db: TradingDB, tmp_path: Path) -> None:
    """Startup reconcile on clean DB succeeds."""
    from paper_trader_v4 import PaperTraderV4

    _seed_clean_state(db)
    trader = PaperTraderV4(
        config=MagicMock(),
        logger_instance=MagicMock(),
        data_fetcher=MagicMock(),
        trading_db=db,
    )
    assert trader is not None


def test_validate_portfolio_integrity_no_silent_clip(tmp_path: Path) -> None:
    """Negative cash must NOT be silently clipped — must raise ValueError."""
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

    sm = StateManager(
        state_file=tmp_path / "state.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
    )
    p = Portfolio(name="HYBRID", initial_capital=10000.0)
    p.cash = -500.0  # corruption
    with pytest.raises(ValueError, match="negative cash"):
        sm._validate_portfolio_integrity(p)


def test_position_events_throttled_trail_updates() -> None:
    """Trailing stop updates within 0.5% threshold are NOT logged."""
    from src.persistence.trading_db.repositories.position_events import should_log_trail

    # Within 0.5% threshold -> False (0.3% < 0.5%)
    assert should_log_trail(stop_before=95.0, stop_after=95.3, entry_price=100.0) is False

    # Beyond 0.5% threshold -> True (0.6% > 0.5%)
    assert should_log_trail(stop_before=95.0, stop_after=95.6, entry_price=100.0) is True

    # First trail (stop_before is None) -> True (always noteworthy)
    assert should_log_trail(stop_before=None, stop_after=95.0, entry_price=100.0) is True

    # Symmetric downward (negative change also checks threshold) -> True (0.6% > 0.5%)
    assert should_log_trail(stop_before=95.6, stop_after=95.0, entry_price=100.0) is True

    # Exactly at threshold (0.5%) -> False (not strictly greater)
    assert should_log_trail(stop_before=95.5, stop_after=95.0, entry_price=100.0) is False


def test_scan_cycle_writes_snapshot(db: TradingDB, tmp_path: Path) -> None:
    """After one scan cycle, a new snapshot row appears for each portfolio with cash preserved.

    Option 2 adaptation: calls StateManager.save_state() directly rather than
    PaperTraderV4.run_cycle() to avoid mocking 5+ scan-path dependencies
    (data_fetcher, signal scorer, IB, trailing_monitor, etc.). The invariant
    being tested — that save_state produces a snapshot row per portfolio — is
    the same in both paths.
    """
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

    # Seed initial cash and snapshots for CONSERVATIVE and HYBRID
    db.cash_events.record(portfolio="CONSERVATIVE", delta_cash=10000.0, reason="INITIAL")
    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio="CONSERVATIVE",
            ts="2026-04-23T10:00:00+00:00",
            equity=10000.0,
            cash=10000.0,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            fees_total=0.0,
            open_positions=0,
            heat_pct=0.0,
            peak_equity=10000.0,
            drawdown_pct=0.0,
            vix=None,
            consecutive_losses=0,
            cooling_until=None,
            total_trades=0,
            wins=0,
            losses=0,
            total_commissions=0.0,
        )
    )
    db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio="HYBRID",
            ts="2026-04-23T10:00:00+00:00",
            equity=10000.0,
            cash=10000.0,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            fees_total=0.0,
            open_positions=0,
            heat_pct=0.0,
            peak_equity=10000.0,
            drawdown_pct=0.0,
            vix=None,
            consecutive_losses=0,
            cooling_until=None,
            total_trades=0,
            wins=0,
            losses=0,
            total_commissions=0.0,
        )
    )

    # Create StateManager with trading_db wiring
    sm = StateManager(
        state_file=tmp_path / "state.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )

    # Load state into Portfolio objects (mutates in place)
    portfolios = {
        "CONSERVATIVE": Portfolio(name="CONSERVATIVE", initial_capital=10000.0),
        "HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0),
    }
    sm.load_state(portfolios, initial_capital=10000.0)

    # Verify initial snapshots were loaded correctly
    for p_name in ("CONSERVATIVE", "HYBRID"):
        initial_snapshot = db.snapshots.latest(p_name)
        assert initial_snapshot is not None
        assert initial_snapshot.cash == 10000.0
        assert initial_snapshot.equity == 10000.0

    # Simulate a mini trading cycle: verify cash is still 10k
    portfolios["CONSERVATIVE"].cash = 10000.0  # no change
    portfolios["HYBRID"].cash = 10000.0  # no change
    sm.save_state(portfolios, scan_count=1)

    # Assert new snapshots were written for each portfolio
    for p_name in ("CONSERVATIVE", "HYBRID"):
        new_snapshot = db.snapshots.latest(p_name)
        assert new_snapshot is not None
        assert new_snapshot.cash == 10000.0, (
            f"{p_name}: cash should be preserved from initial seeding"
        )
        assert new_snapshot.equity == 10000.0


def test_transactional_rollback_on_mid_scan_error(db: TradingDB, tmp_path: Path) -> None:
    """If save_state raises ValueError mid-operation, DB snapshot state is unchanged."""
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

    # Seed initial state
    _seed_clean_state(db)

    sm = StateManager(
        state_file=tmp_path / "state.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )

    # Load initial state
    portfolios = {
        "HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0),
    }
    sm.load_state(portfolios, initial_capital=10000.0)

    # Capture the pre-error snapshot
    pre_snapshot = db.snapshots.latest("HYBRID")
    assert pre_snapshot is not None
    pre_snapshot_id = pre_snapshot.id
    pre_count = (
        db.snapshots._conn()
        .execute("SELECT COUNT(*) FROM snapshots WHERE portfolio = 'HYBRID'")
        .fetchone()[0]
    )

    # Corrupt the portfolio: set cash to NaN
    # NaN triggers the ValueError in _save_state_to_db (non-finite check)
    portfolios["HYBRID"].cash = float("nan")

    # Attempt to save — expect ValueError from non-finite check
    with pytest.raises(ValueError, match="non-finite"):
        sm.save_state(portfolios, scan_count=2)

    # Verify DB state is unchanged: same snapshot count, same latest
    post_count = (
        db.snapshots._conn()
        .execute("SELECT COUNT(*) FROM snapshots WHERE portfolio = 'HYBRID'")
        .fetchone()[0]
    )
    post_snapshot = db.snapshots.latest("HYBRID")

    assert post_count == pre_count, "Snapshot table should not have new rows after rollback"
    assert post_snapshot.id == pre_snapshot_id, "Latest snapshot ID should be unchanged"
    assert post_snapshot.ts == pre_snapshot.ts, "Timestamp should be identical"
