"""
Tests for src.paper_trading.portfolio — Portfolio state container.

Covers:
  - get_drawdown: realized drawdown from initial_capital (closed trades only)
  - get_realized_equity: initial_capital + net realized P&L
  - update_peak_equity: ratchet-up behavior (informational, not used by drawdown)
"""

import pytest

from src.core.types import Trade
from src.paper_trading.portfolio import Portfolio


def _make_trade(pnl: float, entry_comm: float = 0.0, exit_comm: float = 0.0) -> Trade:
    """Create a minimal Trade for testing realized P&L."""
    return Trade(
        symbol="TEST",
        direction="long",
        entry_price=100.0,
        exit_price=100.0 + pnl,
        shares=1.0,
        pnl=pnl,
        pnl_pct=pnl / 100.0,
        exit_reason="test",
        entry_commission=entry_comm,
        exit_commission=exit_comm,
    )


class TestGetRealizedEquity:
    """get_realized_equity() = initial_capital + sum(pnl - fees) of closed trades."""

    def test_no_trades(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        assert p.get_realized_equity() == pytest.approx(10000.0)

    def test_winning_trades(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [_make_trade(pnl=100.0, entry_comm=1.0, exit_comm=1.0)]
        # 10000 + 100 - 1 - 1 = 10098
        assert p.get_realized_equity() == pytest.approx(10098.0)

    def test_losing_trades(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [
            _make_trade(pnl=-50.0, entry_comm=1.0, exit_comm=1.0),
            _make_trade(pnl=-30.0, entry_comm=1.0, exit_comm=1.0),
        ]
        # 10000 + (-50 - 2) + (-30 - 2) = 9916
        assert p.get_realized_equity() == pytest.approx(9916.0)

    def test_mixed_trades(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [
            _make_trade(pnl=200.0, entry_comm=2.0, exit_comm=2.0),  # +196
            _make_trade(pnl=-50.0, entry_comm=1.0, exit_comm=1.0),  # -52
        ]
        # 10000 + 196 - 52 = 10144
        assert p.get_realized_equity() == pytest.approx(10144.0)


class TestGetDrawdownRealized:
    """get_drawdown() uses realized equity from initial_capital."""

    def test_no_trades_no_drawdown(self):
        """No trades = no drawdown, regardless of cash or open positions."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.cash = 5000.0  # Cash low because of open positions
        assert p.get_drawdown() == pytest.approx(0.0)

    def test_profitable_no_drawdown(self):
        """Realized gains = 0% drawdown even if open positions are losing."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [_make_trade(pnl=500.0, entry_comm=1.0, exit_comm=1.0)]
        # Realized equity = 10498, above initial → drawdown = 0
        assert p.get_drawdown() == pytest.approx(0.0)

    def test_drawdown_from_losses(self):
        """Realized losses trigger drawdown from initial_capital."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [
            _make_trade(pnl=-500.0, entry_comm=1.0, exit_comm=1.0),
            _make_trade(pnl=-500.0, entry_comm=1.0, exit_comm=1.0),
        ]
        # Realized equity = 10000 - 502 - 502 = 8996
        # Drawdown = (10000 - 8996) / 10000 * 100 = 10.04%
        assert p.get_drawdown() == pytest.approx(10.04)

    def test_drawdown_exactly_10_pct(self):
        """10% realized drawdown triggers emergency halt threshold."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [_make_trade(pnl=-1000.0)]
        # Realized equity = 9000, drawdown = 10%
        assert p.get_drawdown() == pytest.approx(10.0)

    def test_drawdown_ignores_unrealized_gains(self):
        """High unrealized gains don't reduce realized drawdown."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [_make_trade(pnl=-1000.0)]
        p.cash = 15000.0  # Doesn't matter — drawdown is from trades only
        assert p.get_drawdown() == pytest.approx(10.0)

    def test_drawdown_clamped_to_zero(self):
        """Drawdown never goes negative (positive realized P&L → 0%)."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [_make_trade(pnl=2000.0)]
        assert p.get_drawdown() == pytest.approx(0.0)

    def test_repeated_calls_idempotent(self):
        """Multiple calls return same result."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [_make_trade(pnl=-300.0)]
        dd1 = p.get_drawdown()
        dd2 = p.get_drawdown()
        dd3 = p.get_drawdown()
        assert dd1 == dd2 == dd3

    def test_does_not_mutate_peak_equity(self):
        """get_drawdown() must not touch peak_equity."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.peak_equity = 12000.0
        p.trades = [_make_trade(pnl=-500.0)]
        p.get_drawdown()
        assert p.peak_equity == 12000.0  # Unchanged


class TestUpdatePeakEquity:
    """update_peak_equity() still ratchets for informational tracking."""

    def test_ratchet_up(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        p.cash = 11000.0
        p.update_peak_equity()
        assert p.peak_equity == 11000.0

    def test_no_ratchet_down(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        p.peak_equity = 12000.0
        p.cash = 9000.0
        p.update_peak_equity()
        assert p.peak_equity == 12000.0


class TestToDictDrawdown:
    """to_dict() reports realized drawdown."""

    def test_to_dict_drawdown_zero_no_trades(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        p.cash = 11000.0
        d = p.to_dict()
        assert d["max_drawdown"] == pytest.approx(0.0)
        assert p.peak_equity == 11000.0  # update_peak_equity still called

    def test_to_dict_drawdown_with_losses(self):
        p = Portfolio("TEST", initial_capital=10000.0)
        p.trades = [_make_trade(pnl=-500.0)]
        d = p.to_dict()
        assert d["max_drawdown"] == pytest.approx(5.0)
