"""Tests for src.analytics.alpha_decay pure functions.

Focused on breakeven-treatment consistency across sharpe/WR/PF (F021).
"""

from __future__ import annotations

from src.analytics.alpha_decay import (
    calculate_profit_factor,
    calculate_sharpe,
    calculate_win_rate,
)


class TestBreakevenConsistency:
    """F021: calculate_sharpe must exclude breakeven trades (|pnl| <= $1)
    to match calculate_win_rate and calculate_profit_factor."""

    def test_sharpe_excludes_breakeven_dilution(self):
        """Adding many breakeven trades must not change Sharpe ratio."""
        real_trades = [
            {"pnl": 100.0, "pnl_pct": 1.0},
            {"pnl": -50.0, "pnl_pct": -0.5},
            {"pnl": 80.0, "pnl_pct": 0.8},
            {"pnl": -30.0, "pnl_pct": -0.3},
        ]
        breakeven_padding = [
            {"pnl": 0.5, "pnl_pct": 0.005},
            {"pnl": -0.3, "pnl_pct": -0.003},
            {"pnl": 0.0, "pnl_pct": 0.0},
        ]
        sharpe_clean = calculate_sharpe(real_trades)
        sharpe_padded = calculate_sharpe(real_trades + breakeven_padding)
        # Should match within tight tolerance (breakevens excluded from both)
        assert abs(sharpe_clean - sharpe_padded) < 1e-6, (
            f"Sharpe changed when breakevens added: {sharpe_clean} vs {sharpe_padded}"
        )

    def test_breakeven_threshold_consistent_across_metrics(self):
        """WR, PF, and Sharpe must all treat |pnl| <= 1 as breakeven."""
        trades = [
            {"pnl": 100.0, "pnl_pct": 1.0},
            {"pnl": -50.0, "pnl_pct": -0.5},
            {"pnl": 0.5, "pnl_pct": 0.005},  # breakeven
            {"pnl": -0.3, "pnl_pct": -0.003},  # breakeven
        ]
        # WR: 1 win / 2 decisive = 50% (breakevens excluded)
        assert calculate_win_rate(trades) == 50.0
        # PF: 100 / 50 = 2.0 (breakevens excluded)
        assert calculate_profit_factor(trades) == 2.0
        # Sharpe: computed on the same 2 decisive trades
        sharpe_with_be = calculate_sharpe(trades)
        sharpe_without_be = calculate_sharpe(trades[:2])
        assert abs(sharpe_with_be - sharpe_without_be) < 1e-6

    def test_sharpe_empty_and_single_trade_still_zero(self):
        """Back-compat: empty and single-trade inputs still return 0.0."""
        assert calculate_sharpe([]) == 0.0
        assert calculate_sharpe([{"pnl": 100.0, "pnl_pct": 1.0}]) == 0.0
