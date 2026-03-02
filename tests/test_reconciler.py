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

    def test_paper_has_but_ib_doesnt_returns_close_paper(self) -> None:
        paper = {"AAPL": _make_position("AAPL")}
        ib: dict[str, dict[str, object]] = {}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "CLOSE_PAPER"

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
        assert action_map["TSLA"] == "CLOSE_PAPER"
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
