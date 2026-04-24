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
