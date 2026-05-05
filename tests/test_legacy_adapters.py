"""Phase 3a-1 — Portfolio -> legacy JSON dict adapter tests.

Locks the contract between ``Portfolio.to_dict`` (the canonical legacy
shape) and the adapter helpers so future refactors can't silently
shift downstream formatters.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from src.core.types import Position, Trade
from src.paper_trading._legacy_adapters import (
    load_legacy_state_via_sm,
    portfolio_to_legacy_dict,
    portfolios_to_legacy_state,
)
from src.paper_trading.portfolio import Portfolio
from src.paper_trading.state_manager import StateManager

if TYPE_CHECKING:
    from src.persistence.trading_db import TradingDB


def _now() -> datetime:
    return datetime.now(tz=UTC)


def test_portfolio_to_legacy_dict_empty_portfolio() -> None:
    """Empty portfolio yields zeroed dict with the standard legacy keys."""
    p = Portfolio(name="HYBRID", initial_capital=10000.0)
    d = portfolio_to_legacy_dict(p)

    assert d["equity"] == 10000.0
    assert d["cash"] == 10000.0
    assert d["total_pnl"] == 0.0
    assert d["total_trades"] == 0
    assert d["wins"] == 0
    assert d["losses"] == 0
    assert d["win_rate"] == 0
    assert d["total_commissions"] == 0.0
    assert d["position_details"] == []
    assert d["trades_history"] == []


def test_portfolio_to_legacy_dict_with_position() -> None:
    """Position appears in position_details with all formatter-required keys."""
    p = Portfolio(name="HYBRID", initial_capital=10000.0)
    pos = Position(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        shares=10.0,
        stop_loss=145.0,
        target=160.0,
        current_price=155.0,
        original_shares=10.0,
        entry_time=_now(),
    )
    p.positions["AAPL"] = pos

    d = portfolio_to_legacy_dict(p)

    assert len(d["position_details"]) == 1
    pd = d["position_details"][0]
    assert pd["symbol"] == "AAPL"
    assert pd["entry_price"] == 150.0
    assert pd["shares"] == 10.0
    assert pd["stop_loss"] == 145.0
    assert pd["target"] == 160.0
    assert "trailing_stop" in pd
    assert "at_breakeven" in pd
    assert "multiplier" in pd
    assert "partial_exit_done" in pd


def test_portfolio_to_legacy_dict_preserves_pnl_gross() -> None:
    """Trade.pnl in legacy dict MUST be GROSS (project-wide contract).

    Memory: feedback_trade_pnl_contract.md — bug recurred 3+ times where
    adapters silently set pnl=pnl_net, double-subtracting fees downstream.
    """
    p = Portfolio(name="HYBRID", initial_capital=10000.0)
    trade = Trade(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        exit_price=155.0,
        shares=10.0,
        pnl=50.0,
        pnl_pct=3.33,
        exit_reason="TAKE_PROFIT",
        entry_time=_now(),
        exit_time=_now(),
        entry_commission=1.0,
        exit_commission=1.0,
    )
    p.trades.append(trade)

    d = portfolio_to_legacy_dict(p)

    assert len(d["trades_history"]) == 1
    th = d["trades_history"][0]
    assert th["pnl"] == 50.0  # GROSS, not 50 - 2 = 48
    assert th["entry_commission"] == 1.0
    assert th["exit_commission"] == 1.0


def test_portfolios_to_legacy_state_lowercases_keys() -> None:
    """portfolios_to_legacy_state lowercases keys (cmd_status reads "conservative")."""
    portfolios = {
        "CONSERVATIVE": Portfolio(name="CONSERVATIVE", initial_capital=10000.0),
        "HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0),
    }
    state = portfolios_to_legacy_state(portfolios)

    assert "portfolios" in state
    assert set(state["portfolios"].keys()) == {"conservative", "hybrid"}
    assert state["metadata"] == {}


def test_portfolios_to_legacy_state_passes_metadata() -> None:
    """metadata kwarg lands in state['metadata']."""
    portfolios = {"HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0)}
    metadata = {"scan_count": 42, "current_regime": "BULL"}

    state = portfolios_to_legacy_state(portfolios, metadata=metadata)

    assert state["metadata"]["scan_count"] == 42
    assert state["metadata"]["current_regime"] == "BULL"


def test_load_legacy_state_via_sm_constructs_5_portfolios(
    trading_db: TradingDB, tmp_path: Path
) -> None:
    """load_legacy_state_via_sm returns the 5 standard portfolios at initial capital."""
    for name in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"):
        trading_db.cash_events.record(portfolio=name, delta_cash=10000.0, reason="INITIAL")

    sm = StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=trading_db,
    )

    state = load_legacy_state_via_sm(sm, initial_capital=10000.0)

    assert set(state["portfolios"].keys()) == {
        "conservative",
        "hybrid",
        "smart",
        "carver",
        "max",
    }
    for pdata in state["portfolios"].values():
        assert pdata["cash"] == 10000.0
        assert pdata["total_trades"] == 0
        assert pdata["position_details"] == []
        assert pdata["trades_history"] == []
