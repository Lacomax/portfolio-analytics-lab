"""Tests for IB ↔ paper position reconciliation."""

from __future__ import annotations

from src.core.types import Position
from src.ib_live.reconciler import ReconcileAction, reconcile_positions


def _make_position(symbol: str = "AAPL", **overrides: object) -> Position:
    defaults: dict[str, object] = {
        "symbol": symbol,
        "direction": "long",
        "entry_price": 150.0,
        "shares": 10,
        "stop_loss": 145.0,
        "target": 160.0,
    }
    defaults.update(overrides)
    return Position(**defaults)  # type: ignore[arg-type]


class TestReconciliation:
    def test_both_have_position_returns_sync(self) -> None:
        paper = {"AAPL": _make_position("AAPL")}
        ib = {"AAPL": {"shares": 10, "avg_cost": 150.1}}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "SYNC"
        assert actions[0].symbol == "AAPL"

    def test_paper_has_but_ib_doesnt_returns_paper_only_when_no_ib_exec(self) -> None:
        """Position without ib_execution was never on IB -> PAPER_ONLY."""
        paper = {"AAPL": _make_position("AAPL")}
        ib: dict[str, dict[str, object]] = {}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "PAPER_ONLY"

    def test_ib_has_but_paper_doesnt_returns_orphan(self) -> None:
        paper: dict[str, Position] = {}
        ib = {"MSFT": {"shares": 5, "avg_cost": 300.0}}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "ORPHAN_IB"

    def test_empty_both_returns_empty(self) -> None:
        actions = reconcile_positions({}, {})
        assert actions == []

    def test_multiple_symbols_mixed(self) -> None:
        paper = {
            "AAPL": _make_position("AAPL"),
            "TSLA": _make_position("TSLA"),
        }
        ib = {
            "AAPL": {"shares": 10, "avg_cost": 150.0},
            "MSFT": {"shares": 5, "avg_cost": 300.0},
        }

        actions = reconcile_positions(paper, ib)
        action_map = {a.symbol: a.action for a in actions}
        assert action_map["AAPL"] == "SYNC"
        assert action_map["TSLA"] == "PAPER_ONLY"  # No ib_execution -> PAPER_ONLY
        assert action_map["MSFT"] == "ORPHAN_IB"

    def test_actions_sorted_by_symbol(self) -> None:
        paper = {"TSLA": _make_position("TSLA")}
        ib = {"AAPL": {"shares": 10, "avg_cost": 150.0}}

        actions = reconcile_positions(paper, ib)
        assert actions[0].symbol == "AAPL"
        assert actions[1].symbol == "TSLA"

    def test_reconcile_action_dataclass(self) -> None:
        action = ReconcileAction(symbol="AAPL", action="SYNC")
        assert action.symbol == "AAPL"
        assert action.action == "SYNC"
        assert action.details == ""

    def test_orphan_includes_shares_in_details(self) -> None:
        paper: dict[str, Position] = {}
        ib = {"MSFT": {"shares": 5, "avg_cost": 300.0}}

        actions = reconcile_positions(paper, ib)
        assert "5" in actions[0].details

    def test_paper_only_when_ib_execution_none(self) -> None:
        """Bug #39: Position never sent to IB should be PAPER_ONLY, not CLOSE_PAPER."""
        pos = _make_position("AAPL")
        pos.ib_execution = None
        paper = {"AAPL": pos}
        ib: dict[str, dict[str, object]] = {}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "PAPER_ONLY"

    def test_paper_only_when_ib_execution_failed(self) -> None:
        """Bug #39: Position with FAILED IB entry should be PAPER_ONLY."""
        pos = _make_position("AAPL")
        pos.ib_execution = {"status": "FAILED", "error": "IB disconnected at entry time"}
        paper = {"AAPL": pos}
        ib: dict[str, dict[str, object]] = {}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "PAPER_ONLY"

    def test_close_paper_when_ib_execution_was_open(self) -> None:
        """Position with successful IB entry but missing from IB should be CLOSE_PAPER."""
        pos = _make_position("AAPL")
        pos.ib_execution = {"status": "OPEN", "fill_price": 150.1}
        paper = {"AAPL": pos}
        ib: dict[str, dict[str, object]] = {}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "CLOSE_PAPER"

    def test_mixed_paper_only_and_close_paper(self) -> None:
        """Mix of PAPER_ONLY and CLOSE_PAPER in same reconciliation."""
        pos_failed = _make_position("AAPL")
        pos_failed.ib_execution = {"status": "FAILED", "error": "timeout"}
        pos_open = _make_position("MSFT")
        pos_open.ib_execution = {"status": "OPEN", "fill_price": 300.0}
        paper = {"AAPL": pos_failed, "MSFT": pos_open}
        ib: dict[str, dict[str, object]] = {}

        actions = reconcile_positions(paper, ib)
        action_map = {a.symbol: a.action for a in actions}
        assert action_map["AAPL"] == "PAPER_ONLY"
        assert action_map["MSFT"] == "CLOSE_PAPER"
