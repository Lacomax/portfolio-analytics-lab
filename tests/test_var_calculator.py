"""
Tests for src/risk/var_calculator.py
=====================================
Tests for Historical VaR, CVaR, Portfolio VaR, and Dynamic Thresholds.
"""

import pytest

from src.risk.var_calculator import (
    calculate_cvar,
    calculate_dynamic_threshold,
    calculate_historical_var,
    calculate_portfolio_var,
)

# =============================================================================
# calculate_historical_var
# =============================================================================


class TestCalculateHistoricalVar:
    """Tests for calculate_historical_var."""

    def test_empty_returns(self):
        assert calculate_historical_var([]) == 0.0

    def test_insufficient_data(self):
        assert calculate_historical_var([0.01, -0.02, 0.005]) == 0.0

    def test_exactly_10_returns(self):
        returns = [-0.05, -0.04, -0.03, -0.02, -0.01, 0.01, 0.02, 0.03, 0.04, 0.05]
        result = calculate_historical_var(returns, confidence=0.95)
        assert result > 0

    def test_all_positive_returns(self):
        returns = [0.01, 0.02, 0.03, 0.04, 0.05] * 4  # 20 returns, all positive
        result = calculate_historical_var(returns, confidence=0.95)
        # Even with positive returns, VaR takes abs of the percentile value
        assert result >= 0

    def test_all_negative_returns(self):
        returns = [-0.01, -0.02, -0.03, -0.04, -0.05] * 4
        result = calculate_historical_var(returns, confidence=0.95)
        assert result > 0

    def test_confidence_95(self):
        # 100 returns: -0.10, -0.09, ..., -0.01, 0.00, 0.01, ..., 0.89
        returns = [(-10 + i) / 100 for i in range(100)]
        result = calculate_historical_var(returns, confidence=0.95)
        # At 95%, we look at the 5th percentile = index 5 of sorted
        # sorted returns: -0.10, -0.09, -0.08, -0.07, -0.06, -0.05, ...
        # index = floor(0.05 * 100) = 5, value = -0.05
        assert result == 0.05

    def test_confidence_99(self):
        returns = [(-10 + i) / 100 for i in range(100)]
        result = calculate_historical_var(returns, confidence=0.99)
        # At 99%, index = floor(0.01 * 100) = 1, value = -0.09
        assert result == 0.09

    def test_confidence_90(self):
        returns = [(-10 + i) / 100 for i in range(100)]
        result = calculate_historical_var(returns, confidence=0.90)
        # At 90%, index = floor(0.10 * 100) = 10, value near 0.0
        # Floating point may yield small positive value
        assert result <= 0.01

    def test_returns_positive_number(self):
        returns = [-0.05, -0.04, -0.03, -0.02, -0.01, 0.01, 0.02, 0.03, 0.04, 0.05]
        result = calculate_historical_var(returns, confidence=0.95)
        assert result >= 0

    def test_invalid_confidence_zero(self):
        with pytest.raises(ValueError, match="Confidence must be between 0 and 1"):
            calculate_historical_var([0.01] * 20, confidence=0.0)

    def test_invalid_confidence_one(self):
        with pytest.raises(ValueError, match="Confidence must be between 0 and 1"):
            calculate_historical_var([0.01] * 20, confidence=1.0)

    def test_invalid_confidence_negative(self):
        with pytest.raises(ValueError, match="Confidence must be between 0 and 1"):
            calculate_historical_var([0.01] * 20, confidence=-0.5)

    def test_invalid_confidence_above_one(self):
        with pytest.raises(ValueError, match="Confidence must be between 0 and 1"):
            calculate_historical_var([0.01] * 20, confidence=1.5)

    def test_result_rounded_to_4_decimals(self):
        returns = [-0.03123456, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06]
        result = calculate_historical_var(returns, confidence=0.95)
        # Check rounding
        assert result == round(result, 4)

    def test_none_returns(self):
        assert calculate_historical_var(None) == 0.0

    def test_large_dataset(self):
        import random

        random.seed(42)
        returns = [random.gauss(0.0, 0.02) for _ in range(1000)]
        result = calculate_historical_var(returns, confidence=0.95)
        assert 0 < result < 0.10  # Reasonable range for 2% daily stdev


# =============================================================================
# calculate_cvar
# =============================================================================


class TestCalculateCVar:
    """Tests for calculate_cvar (Expected Shortfall)."""

    def test_empty_returns(self):
        assert calculate_cvar([]) == 0.0

    def test_insufficient_data(self):
        assert calculate_cvar([0.01, -0.02]) == 0.0

    def test_cvar_gte_var(self):
        """CVaR must always be >= VaR (it's the average of the tail)."""
        returns = [(-10 + i) / 100 for i in range(100)]
        var = calculate_historical_var(returns, confidence=0.95)
        cvar = calculate_cvar(returns, confidence=0.95)
        assert cvar >= var

    def test_cvar_95_known_data(self):
        # 100 returns: -0.10, -0.09, ..., 0.89
        returns = [(-10 + i) / 100 for i in range(100)]
        cvar = calculate_cvar(returns, confidence=0.95)
        # At 95%, cutoff_index = floor(0.05 * 100) = 5
        # Tail: -0.10, -0.09, -0.08, -0.07, -0.06
        # Average = (-0.10 + -0.09 + -0.08 + -0.07 + -0.06) / 5 = -0.08
        # abs(-0.08) = 0.08
        assert cvar == 0.08

    def test_cvar_99(self):
        returns = [(-10 + i) / 100 for i in range(100)]
        cvar = calculate_cvar(returns, confidence=0.99)
        # cutoff_index = floor(0.01 * 100) = 1
        # Tail: [-0.10]
        # Average = -0.10, abs = 0.10
        assert cvar == 0.10

    def test_invalid_confidence(self):
        with pytest.raises(ValueError):
            calculate_cvar([0.01] * 20, confidence=0.0)

    def test_all_positive_returns(self):
        returns = [0.01 * i for i in range(1, 21)]
        cvar = calculate_cvar(returns, confidence=0.95)
        assert cvar >= 0

    def test_result_rounded(self):
        returns = [-0.03123456, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06]
        result = calculate_cvar(returns, confidence=0.95)
        assert result == round(result, 4)

    def test_none_returns(self):
        assert calculate_cvar(None) == 0.0


# =============================================================================
# calculate_portfolio_var
# =============================================================================


class TestCalculatePortfolioVar:
    """Tests for calculate_portfolio_var."""

    def test_empty_positions(self):
        assert calculate_portfolio_var([], {}) == 0.0

    def test_empty_returns_data(self):
        positions = [{"symbol": "AAPL", "entry_price": 100, "shares": 10}]
        assert calculate_portfolio_var(positions, {}) == 0.0

    def test_zero_equity(self):
        positions = [{"symbol": "AAPL", "entry_price": 100, "shares": 10}]
        returns_data = {"AAPL": [-0.01] * 20}
        assert calculate_portfolio_var(positions, returns_data, equity=0) == 0.0

    def test_negative_equity(self):
        positions = [{"symbol": "AAPL", "entry_price": 100, "shares": 10}]
        returns_data = {"AAPL": [-0.01] * 20}
        assert calculate_portfolio_var(positions, returns_data, equity=-100) == 0.0

    def test_single_position_full_allocation(self):
        """Single position at 100% allocation should equal individual VaR."""
        positions = [{"symbol": "AAPL", "entry_price": 100, "shares": 100}]
        returns = [(-5 + i) / 100 for i in range(50)]
        returns_data = {"AAPL": returns}
        equity = 10000.0  # 100 shares * $100 = $10000 = 100% allocation

        portfolio_var = calculate_portfolio_var(positions, returns_data, equity=equity)
        individual_var = calculate_historical_var(returns)
        assert portfolio_var == individual_var

    def test_missing_symbol_in_returns(self):
        positions = [
            {"symbol": "AAPL", "entry_price": 100, "shares": 10},
            {"symbol": "MISSING", "entry_price": 50, "shares": 20},
        ]
        returns_data = {"AAPL": [-0.01] * 20}
        # MISSING has no returns, so min_len check with empty list
        # The function should handle this gracefully
        result = calculate_portfolio_var(positions, returns_data, equity=10000)
        # MISSING not in returns_data so its weight is computed but returns are empty
        assert isinstance(result, float)

    def test_insufficient_return_data(self):
        positions = [{"symbol": "AAPL", "entry_price": 100, "shares": 10}]
        returns_data = {"AAPL": [-0.01, 0.01, 0.02]}  # Only 3 points
        result = calculate_portfolio_var(positions, returns_data, equity=10000)
        assert result == 0.0

    def test_zero_shares(self):
        positions = [{"symbol": "AAPL", "entry_price": 100, "shares": 0}]
        returns_data = {"AAPL": [-0.01] * 20}
        assert calculate_portfolio_var(positions, returns_data, equity=10000) == 0.0

    def test_zero_entry_price(self):
        positions = [{"symbol": "AAPL", "entry_price": 0, "shares": 10}]
        returns_data = {"AAPL": [-0.01] * 20}
        assert calculate_portfolio_var(positions, returns_data, equity=10000) == 0.0

    def test_two_positions_diversification(self):
        """Two uncorrelated positions should have lower portfolio VaR."""
        # Perfectly negative correlated returns
        returns_a = [(-5 + i) / 100 for i in range(50)]
        returns_b = [(5 - i) / 100 for i in range(50)]

        positions = [
            {"symbol": "A", "entry_price": 100, "shares": 50},
            {"symbol": "B", "entry_price": 100, "shares": 50},
        ]
        returns_data = {"A": returns_a, "B": returns_b}
        equity = 10000.0

        portfolio_var = calculate_portfolio_var(positions, returns_data, equity=equity)
        individual_var_a = calculate_historical_var(returns_a)

        # Diversified portfolio VaR should be less than individual
        assert portfolio_var < individual_var_a


# =============================================================================
# calculate_dynamic_threshold
# =============================================================================


class TestCalculateDynamicThreshold:
    """Tests for calculate_dynamic_threshold."""

    def test_insufficient_data_returns_static(self):
        threshold, mode = calculate_dynamic_threshold([], static_threshold=2.0)
        assert threshold == 2.0
        assert mode == "static"

    def test_zero_var_returns_static(self):
        # All positive returns -> VaR will be small or zero
        returns = [0.01] * 20
        threshold, mode = calculate_dynamic_threshold(returns, static_threshold=2.0)
        assert mode == "static"
        assert threshold == 2.0

    def test_dynamic_when_var_high(self):
        # Create returns with high VaR (lots of big losses)
        # Use large losses so that var_multiplier * VaR exceeds static_threshold
        returns = [-0.10, -0.09, -0.08, -0.07, -0.06, 0.01, 0.02, 0.03, 0.04, 0.05]
        # VaR at 95% for 10 items, index=0, value=abs(-0.10) = 0.10
        # Dynamic = 20.0 * 0.10 = 2.0 > static 0.05
        threshold, mode = calculate_dynamic_threshold(
            returns, static_threshold=0.05, var_multiplier=20.0
        )
        assert mode == "dynamic"
        assert threshold > 0.05

    def test_static_when_var_low(self):
        # Returns with very small losses
        returns = [
            -0.001,
            0.001,
            0.002,
            -0.0005,
            0.003,
            0.001,
            -0.002,
            0.005,
            0.002,
            0.001,
        ]
        # VaR will be very small
        threshold, mode = calculate_dynamic_threshold(
            returns, static_threshold=2.0, var_multiplier=2.0
        )
        assert mode == "static"
        assert threshold == 2.0

    def test_var_multiplier_effect(self):
        returns = [-0.05, -0.04, -0.03, -0.02, -0.01, 0.01, 0.02, 0.03, 0.04, 0.05]

        # With low multiplier
        t1, _ = calculate_dynamic_threshold(returns, static_threshold=2.0, var_multiplier=1.0)
        # With high multiplier
        t2, _ = calculate_dynamic_threshold(returns, static_threshold=2.0, var_multiplier=5.0)
        assert t2 >= t1

    def test_confidence_parameter(self):
        returns = [(-10 + i) / 100 for i in range(100)]
        t_95, _ = calculate_dynamic_threshold(
            returns, static_threshold=2.0, confidence=0.95, var_multiplier=2.0
        )
        t_99, _ = calculate_dynamic_threshold(
            returns, static_threshold=2.0, confidence=0.99, var_multiplier=2.0
        )
        # Higher confidence -> higher VaR -> higher threshold
        assert t_99 >= t_95

    def test_returns_tuple(self):
        returns = [-0.05, -0.04, -0.03, -0.02, -0.01, 0.01, 0.02, 0.03, 0.04, 0.05]
        result = calculate_dynamic_threshold(returns, static_threshold=2.0)
        assert isinstance(result, tuple)
        assert len(result) == 2
        assert isinstance(result[0], float)
        assert result[1] in ("static", "dynamic")

    def test_none_returns(self):
        threshold, mode = calculate_dynamic_threshold(None, static_threshold=2.0)
        assert threshold == 2.0
        assert mode == "static"


# =============================================================================
# Integration / Edge Cases
# =============================================================================


class TestVarEdgeCases:
    """Edge cases and integration tests."""

    def test_single_large_loss(self):
        """Losses that exceed (1-confidence) of the sample should show up in VaR.

        With 20 points at 95% confidence, the VaR index = floor(0.05*20) = 1.
        A single loss at index 0 means sorted[1] is still a gain, so VaR(95%)=0
        — which is correct.  To ensure the loss appears in VaR, we need the
        loss-frequency to exceed (1-confidence): here 2/20 = 10% > 5%.
        """
        returns = [0.01] * 18 + [-0.50] * 2  # 2 losses / 20 = 10% > 5%
        var = calculate_historical_var(returns, confidence=0.95)
        cvar = calculate_cvar(returns, confidence=0.95)
        assert var > 0
        assert cvar >= var

    def test_var_and_cvar_consistency(self):
        """CVaR should always be >= VaR for same data and confidence."""
        import random

        random.seed(123)
        for _ in range(10):
            returns = [random.gauss(0, 0.03) for _ in range(100)]
            var = calculate_historical_var(returns)
            cvar = calculate_cvar(returns)
            assert cvar >= var, f"CVaR ({cvar}) < VaR ({var})"

    def test_identical_returns(self):
        returns = [-0.02] * 20
        var = calculate_historical_var(returns)
        cvar = calculate_cvar(returns)
        assert var == 0.02
        assert cvar == 0.02

    def test_portfolio_var_none_positions(self):
        assert calculate_portfolio_var(None, {}) == 0.0

    def test_portfolio_var_none_returns(self):
        positions = [{"symbol": "AAPL", "entry_price": 100, "shares": 10}]
        assert calculate_portfolio_var(positions, None) == 0.0
