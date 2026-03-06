"""
Tests for src.paper_trading.portfolio — Portfolio state container.

Covers:
  - get_drawdown: pure getter, no mutation of peak_equity
  - update_peak_equity: ratchet-up behavior
"""

import pytest

from src.paper_trading.portfolio import Portfolio


class TestGetDrawdownNoMutation:
    """get_drawdown() must NOT mutate peak_equity (idempotent getter)."""

    def test_drawdown_does_not_update_peak(self):
        """Calling get_drawdown() when equity > peak must NOT ratchet peak_equity."""
        p = Portfolio("TEST", initial_capital=10000.0)
        assert p.peak_equity == 10000.0

        # Simulate gaining cash (equity rises to 11000)
        p.cash = 11000.0

        # get_drawdown should NOT update peak_equity
        dd = p.get_drawdown()
        assert p.peak_equity == 10000.0  # unchanged!
        # Drawdown should be 0 because equity (11000) > peak (10000)
        # But since peak was NOT updated, drawdown = (10000 - 11000) / 10000 = -10%
        # Clamped to 0? No — get_drawdown returns negative when equity > peak
        # Actually: (peak - equity) / peak = (10000 - 11000) / 10000 = -0.1 * 100 = -10
        assert dd == pytest.approx(-10.0)

    def test_update_peak_then_drawdown(self):
        """update_peak_equity() ratchets, then get_drawdown() reads correctly."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.cash = 11000.0

        p.update_peak_equity()
        assert p.peak_equity == 11000.0

        dd = p.get_drawdown()
        assert dd == pytest.approx(0.0)  # equity == peak

    def test_drawdown_after_loss(self):
        """Drawdown reports correctly after equity drops below peak."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.update_peak_equity()  # peak = 10000

        p.cash = 9000.0  # equity drops to 9000
        dd = p.get_drawdown()
        assert dd == pytest.approx(10.0)  # (10000 - 9000) / 10000 * 100
        # peak should still be 10000 (no mutation)
        assert p.peak_equity == 10000.0

    def test_repeated_calls_are_idempotent(self):
        """Multiple get_drawdown() calls return same result, no state change."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.cash = 9500.0
        dd1 = p.get_drawdown()
        dd2 = p.get_drawdown()
        dd3 = p.get_drawdown()
        assert dd1 == dd2 == dd3
        assert p.peak_equity == 10000.0

    def test_to_dict_calls_update_peak(self):
        """to_dict() should update peak_equity (preserves old behavior)."""
        p = Portfolio("TEST", initial_capital=10000.0)
        p.cash = 11000.0

        d = p.to_dict()
        assert p.peak_equity == 11000.0  # to_dict calls update_peak_equity
        assert d["max_drawdown"] == pytest.approx(0.0)
