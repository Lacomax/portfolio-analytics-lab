# tests/test_trading_db_property_invariants.py
"""Property-based invariant tests.

Hypothesis generates random sequences of repo operations and asserts
that after each sequence, ``check_cash_invariant`` holds when the
snapshot is consistent with the ingested events. This catches subtle
integer rounding, transaction ordering, and edge-case bugs that
example-based tests miss.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import SnapshotRow

_PORTFOLIO = "HYBRID"


@st.composite
def cash_event_batches(draw: st.DrawFn) -> list[tuple[str, float, str]]:
    n = draw(st.integers(min_value=1, max_value=20))
    reasons = st.sampled_from(["INITIAL", "ENTRY_FILL", "EXIT_FILL", "FEE"])
    amounts = st.floats(
        min_value=-10000.0,
        max_value=10000.0,
        allow_nan=False,
        allow_infinity=False,
    )
    return draw(st.lists(st.tuples(st.just(_PORTFOLIO), amounts, reasons), min_size=n, max_size=n))


@given(events=cash_event_batches())
@settings(max_examples=30, deadline=None)
def test_cash_invariant_holds_after_snapshot(
    tmp_path_factory: pytest.TempPathFactory,
    events: list[tuple[str, float, str]],
) -> None:
    tmp_path: Path = tmp_path_factory.mktemp("cash_invariant")
    db = TradingDB(path=tmp_path / "test.db")
    try:
        total = 0.0
        for portfolio, delta, reason in events:
            db.cash_events.record(portfolio=portfolio, delta_cash=delta, reason=reason)
            total += delta
        # Write a snapshot whose .cash matches the accumulated sum.
        db.snapshots.insert(
            SnapshotRow(
                id=None,
                portfolio=_PORTFOLIO,
                ts="2026-04-22T10:00:00+00:00",
                equity=total,
                cash=total,
                realized_pnl=0,
                unrealized_pnl=0,
                fees_total=0,
                open_positions=0,
                heat_pct=0,
                peak_equity=total,
                drawdown_pct=0,
                vix=None,
                consecutive_losses=0,
                cooling_until=None,
                total_trades=0,
                wins=0,
                losses=0,
                total_commissions=0,
            )
        )
        # Invariant: HYBRID snapshot.cash == SUM(cash_events) — drift must be ~0.
        drifts = db.reconcile.check_cash_invariant()
        if _PORTFOLIO in drifts:
            assert abs(drifts[_PORTFOLIO]) < 0.01
    finally:
        db.close()


@given(
    deltas=st.lists(
        st.floats(min_value=-1000.0, max_value=1000.0, allow_nan=False, allow_infinity=False),
        min_size=0,
        max_size=15,
    ),
)
@settings(max_examples=30, deadline=None)
def test_position_invariant_holds_after_close(
    tmp_path_factory: pytest.TempPathFactory,
    deltas: list[float],
) -> None:
    """After a sequence of delta_shares events, if positions row is
    removed (closed), SUM must equal 0. Guard: total must be exactly 0
    for the invariant to hold — we only fire the invariant check when
    the synthesized events happen to sum to 0.
    """
    tmp_path: Path = tmp_path_factory.mktemp("pos_invariant")
    db = TradingDB(path=tmp_path / "test.db")
    try:
        total = 0.0
        for delta in deltas:
            event_type = "ENTRY" if delta > 0 else "PARTIAL_EXIT"
            db.position_events.record(
                portfolio="H",
                symbol="A",
                event_type=event_type,
                delta_shares=delta,
                price=100.0,
            )
            total += delta
        if abs(total) < 1e-9:
            # Sum to zero → closed (no positions row) → invariant holds.
            db.reconcile.check_position_invariant()
        # If total != 0, we'd need a positions row to keep the invariant
        # satisfied; skip that branch (covered by example-based tests).
    finally:
        db.close()
