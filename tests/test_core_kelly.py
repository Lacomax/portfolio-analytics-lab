"""
Tests for src.core.kelly - Half-Kelly fraction calculation.

Golden values computed by hand:
    f* = (p*b - q) / b   where p=win_rate, q=1-p, b=avg_win/avg_loss
    Half-Kelly = f* / 2
    Clamped to [default_fraction, max_fraction]
"""

import pytest

from src.core.kelly import calculate_kelly_fraction, calculate_kelly_from_trades
from src.core.types import Trade

# =============================================================================
# Golden-value tests
# =============================================================================


class TestKellyGoldenValues:
    """Exact values computed by hand."""

    def test_60wr_2x_payoff(self):
        """
        60% WR, avg_win=$100, avg_loss=$50:
            p=0.6, q=0.4, b=100/50=2.0
            f* = (0.6*2 - 0.4)/2 = (1.2-0.4)/2 = 0.8/2 = 0.4
            half = 0.4/2 = 0.2
            Clamped to max_fraction=0.10 → 0.10
        """
        pnl = [100] * 12 + [-50] * 8  # 60% WR, 20 trades
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == pytest.approx(0.10)  # Capped at max

    def test_50wr_1x_payoff(self):
        """
        50% WR, avg_win=$100, avg_loss=$100:
            p=0.5, q=0.5, b=100/100=1.0
            f* = (0.5*1 - 0.5)/1 = 0/1 = 0
            half = 0/2 = 0
            Clamped to default_fraction=0.02 → 0.02
        """
        pnl = [100] * 10 + [-100] * 10
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == pytest.approx(0.02)  # Default (zero edge)

    def test_70wr_half_payoff(self):
        """
        70% WR, avg_win=$50, avg_loss=$100:
            p=0.7, q=0.3, b=50/100=0.5
            f* = (0.7*0.5 - 0.3)/0.5 = (0.35-0.3)/0.5 = 0.05/0.5 = 0.10
            half = 0.10/2 = 0.05
            Clamped: max(0.02, min(0.10, 0.05)) = 0.05
        """
        pnl = [50] * 14 + [-100] * 6  # 70% WR, 20 trades
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == pytest.approx(0.05)

    def test_80wr_3x_payoff(self):
        """
        80% WR, avg_win=$150, avg_loss=$50:
            p=0.8, q=0.2, b=150/50=3.0
            f* = (0.8*3 - 0.2)/3 = (2.4-0.2)/3 = 2.2/3 ≈ 0.7333
            half ≈ 0.7333/2 ≈ 0.3667
            Clamped to max_fraction=0.10 → 0.10
        """
        pnl = [150] * 16 + [-50] * 4  # 80% WR
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == pytest.approx(0.10)  # Capped at max

    def test_40wr_1_5x_payoff(self):
        """
        40% WR, avg_win=$60, avg_loss=$40:
            p=0.4, q=0.6, b=60/40=1.5
            f* = (0.4*1.5 - 0.6)/1.5 = (0.6-0.6)/1.5 = 0/1.5 = 0
            half = 0/2 = 0
            Clamped to default=0.02 → 0.02
        """
        pnl = [60] * 8 + [-40] * 12
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == pytest.approx(0.02)  # Zero edge

    def test_55wr_2x_payoff(self):
        """
        55% WR, avg_win=$100, avg_loss=$50:
            p=0.55, q=0.45, b=100/50=2.0
            f* = (0.55*2 - 0.45)/2 = (1.10-0.45)/2 = 0.65/2 = 0.325
            half = 0.325/2 = 0.1625
            Clamped to max=0.10 → 0.10
        """
        pnl = [100] * 11 + [-50] * 9
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == pytest.approx(0.10)


# =============================================================================
# Below min_trades → default
# =============================================================================


class TestKellyMinTrades:
    def test_too_few_trades(self):
        """Below min_trades → return default_fraction."""
        pnl = [100, -50, 100, -50, 100]  # Only 5 trades
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == 0.02

    def test_exactly_min_trades(self):
        """Exactly min_trades → calculate normally."""
        pnl = [100] * 12 + [-50] * 8  # 20 trades exactly
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result > 0.02  # Should calculate, not default

    def test_custom_min_trades(self):
        """Custom min_trades threshold."""
        pnl = [100] * 6 + [-50] * 4  # 10 trades
        # With min_trades=10, should calculate
        result = calculate_kelly_fraction(pnl, min_trades=10)
        assert result > 0.02
        # With min_trades=15, should return default
        result = calculate_kelly_fraction(pnl, min_trades=15)
        assert result == 0.02

    def test_empty_list(self):
        assert calculate_kelly_fraction([]) == 0.02

    def test_single_trade(self):
        assert calculate_kelly_fraction([100]) == 0.02


# =============================================================================
# Edge cases: all wins / all losses
# =============================================================================


class TestKellyEdgeCases:
    def test_all_wins(self):
        """All wins → no losses → default (can't compute b)."""
        pnl = [100] * 20
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == 0.02

    def test_all_losses(self):
        """All losses → no wins → default."""
        pnl = [-50] * 20
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == 0.02

    def test_zero_pnl_counted_as_loss(self):
        """Zero P&L trades are counted as losses (p <= 0)."""
        pnl = [100] * 12 + [0] * 8  # 20 trades, 12 wins, 8 "losses" (0)
        result = calculate_kelly_fraction(pnl, min_trades=20)
        # avg_loss = abs(0/8) = 0 → default
        assert result == 0.02

    def test_custom_default_fraction(self):
        result = calculate_kelly_fraction([], default_fraction=0.05)
        assert result == 0.05

    def test_custom_max_fraction(self):
        """High edge should be capped at custom max."""
        pnl = [100] * 16 + [-50] * 4  # 80% WR, huge edge
        result = calculate_kelly_fraction(pnl, min_trades=20, max_fraction=0.20)
        assert result <= 0.20

    def test_max_payoff_ratio_cap(self):
        """Extreme payoff ratio (tiny avg_loss) should be capped."""
        pnl = [1000] * 12 + [-0.01] * 8  # avg_win=1000, avg_loss=0.01 → b=100000
        result = calculate_kelly_fraction(
            pnl,
            min_trades=20,
            max_payoff_ratio=20.0,
        )
        # b is capped at 20, so Kelly = (0.6*20 - 0.4)/20 = (12-0.4)/20 = 11.6/20 = 0.58
        # half = 0.29, capped at 0.10
        assert result == pytest.approx(0.10)

    def test_negative_kelly_returns_default(self):
        """Negative Kelly (losing system) should return default."""
        # 30% WR, avg_win=$30, avg_loss=$100 → negative edge
        pnl = [30] * 6 + [-100] * 14
        result = calculate_kelly_fraction(pnl, min_trades=20)
        assert result == 0.02


# =============================================================================
# calculate_kelly_from_trades convenience wrapper
# =============================================================================


class TestKellyFromTrades:
    def test_from_trade_objects(self):
        trades = [
            Trade(
                symbol="A",
                direction="long",
                entry_price=100,
                exit_price=110,
                shares=10,
                pnl=100,
                pnl_pct=10,
                exit_reason="TARGET",
            )
        ] * 12 + [
            Trade(
                symbol="A",
                direction="long",
                entry_price=100,
                exit_price=95,
                shares=10,
                pnl=-50,
                pnl_pct=-5,
                exit_reason="STOP_LOSS",
            )
        ] * 8
        result = calculate_kelly_from_trades(trades, min_trades=20)
        # Same as 60% WR, avg_win=100, avg_loss=50
        assert result == pytest.approx(0.10)

    def test_from_dicts(self):
        trades = [{"pnl": 100}] * 12 + [{"pnl": -50}] * 8
        result = calculate_kelly_from_trades(trades, min_trades=20)
        assert result == pytest.approx(0.10)

    def test_mixed_objects_and_dicts(self):
        trades = [
            Trade(
                symbol="A",
                direction="long",
                entry_price=100,
                exit_price=110,
                shares=10,
                pnl=100,
                pnl_pct=10,
                exit_reason="TARGET",
            ),
            {"pnl": -50},
        ]
        result = calculate_kelly_from_trades(trades, min_trades=2)
        # 50% WR, b=100/50=2, kelly=(0.5*2-0.5)/2=0.25, half=0.125, cap at 0.10
        assert result == pytest.approx(0.10)


# =============================================================================
# Property-based tests
# =============================================================================


class TestKellyProperties:
    """Mathematical invariants."""

    def test_kelly_always_between_min_max(self):
        """Result always in [default_fraction, max_fraction]."""
        import random

        random.seed(42)
        for _ in range(100):
            n = random.randint(20, 100)
            pnl = [random.uniform(-200, 500) for _ in range(n)]
            result = calculate_kelly_fraction(pnl, min_trades=20)
            assert 0.02 <= result <= 0.10

    def test_higher_win_rate_higher_kelly(self):
        """Higher win rate (same payoff) → higher or equal Kelly."""
        # 50% WR
        pnl_50 = [100] * 10 + [-100] * 10
        k50 = calculate_kelly_fraction(pnl_50, min_trades=20)

        # 70% WR (add more wins, keeping same payoff ratio)
        pnl_70 = [100] * 14 + [-100] * 6
        k70 = calculate_kelly_fraction(pnl_70, min_trades=20)

        assert k70 >= k50

    def test_higher_payoff_higher_kelly(self):
        """Higher payoff ratio (same WR) → higher or equal Kelly."""
        # b=1.0
        pnl_b1 = [100] * 12 + [-100] * 8
        k1 = calculate_kelly_fraction(pnl_b1, min_trades=20)

        # b=2.0
        pnl_b2 = [200] * 12 + [-100] * 8
        k2 = calculate_kelly_fraction(pnl_b2, min_trades=20)

        assert k2 >= k1
