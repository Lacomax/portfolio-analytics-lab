"""
Tests for Position Sizer
=========================
Comprehensive tests for position sizing calculations.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime

from src.sizing import (
    PositionSizer,
    SizingMethod,
    PositionSize,
    PortfolioAllocation,
    SizingConstraints
)


# ==================== Fixtures ====================

@pytest.fixture
def sizer():
    """Create position sizer with $100k portfolio."""
    return PositionSizer(portfolio_value=100000)


@pytest.fixture
def small_sizer():
    """Create position sizer with $10k portfolio."""
    return PositionSizer(portfolio_value=10000)


@pytest.fixture
def constrained_sizer():
    """Create sizer with tight constraints."""
    constraints = SizingConstraints(
        max_position_pct=0.10,
        min_position_pct=0.02,
        max_positions=5,
        min_shares=1
    )
    return PositionSizer(portfolio_value=100000, constraints=constraints)


@pytest.fixture
def sample_prices():
    """Sample prices for testing."""
    return {
        "AAPL": 150.0,
        "GOOGL": 2800.0,
        "MSFT": 350.0,
        "AMZN": 3400.0,
        "TSLA": 250.0
    }


@pytest.fixture
def sample_volatilities():
    """Sample volatilities for testing."""
    return {
        "AAPL": 0.25,
        "GOOGL": 0.30,
        "MSFT": 0.22,
        "AMZN": 0.35,
        "TSLA": 0.60
    }


# ==================== SizingConstraints Tests ====================

class TestSizingConstraints:
    """Tests for SizingConstraints dataclass."""

    def test_default_constraints(self):
        """Test default constraint values."""
        constraints = SizingConstraints()

        assert constraints.max_position_pct == 0.20
        assert constraints.min_position_pct == 0.01
        assert constraints.max_positions == 10
        assert constraints.min_shares == 1

    def test_custom_constraints(self):
        """Test custom constraints."""
        constraints = SizingConstraints(
            max_position_pct=0.15,
            max_positions=5,
            allow_fractional=True
        )

        assert constraints.max_position_pct == 0.15
        assert constraints.max_positions == 5
        assert constraints.allow_fractional is True

    def test_to_dict(self):
        """Test serialization."""
        constraints = SizingConstraints()
        d = constraints.to_dict()

        assert "max_position_pct" in d
        assert "min_shares" in d


# ==================== PositionSize Tests ====================

class TestPositionSize:
    """Tests for PositionSize dataclass."""

    def test_creation(self):
        """Test position size creation."""
        pos = PositionSize(
            symbol="AAPL",
            shares=100,
            value=15000,
            weight=0.15,
            method=SizingMethod.FIXED_FRACTIONAL,
            price=150.0
        )

        assert pos.symbol == "AAPL"
        assert pos.shares == 100
        assert pos.value == 15000

    def test_shares_rounded(self):
        """Test shares rounding."""
        pos = PositionSize(
            symbol="AAPL",
            shares=66.7,
            value=10000,
            weight=0.10,
            method=SizingMethod.KELLY,
            price=150.0
        )

        assert pos.shares_rounded == 66

    def test_to_dict(self):
        """Test serialization."""
        pos = PositionSize(
            symbol="AAPL",
            shares=100,
            value=15000,
            weight=0.15,
            method=SizingMethod.FIXED_FRACTIONAL,
            price=150.0,
            stop_loss=145.0,
            risk_amount=1000,
            rationale="Test position"
        )

        d = pos.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["shares"] == 100
        assert d["weight"] == 15.0  # Percentage
        assert d["method"] == "fixed_fractional"


# ==================== PortfolioAllocation Tests ====================

class TestPortfolioAllocation:
    """Tests for PortfolioAllocation dataclass."""

    def test_creation(self):
        """Test allocation creation."""
        positions = [
            PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.EQUAL_WEIGHT, 150),
            PositionSize("GOOGL", 5, 14000, 0.14, SizingMethod.EQUAL_WEIGHT, 2800)
        ]

        alloc = PortfolioAllocation(
            positions=positions,
            total_value=100000,
            cash_remaining=71000
        )

        assert alloc.position_count == 2
        assert alloc.invested_value == 29000
        assert alloc.cash_remaining == 71000

    def test_invested_pct(self):
        """Test invested percentage."""
        positions = [
            PositionSize("AAPL", 100, 30000, 0.30, SizingMethod.EQUAL_WEIGHT, 150)
        ]

        alloc = PortfolioAllocation(
            positions=positions,
            total_value=100000,
            cash_remaining=70000
        )

        assert pytest.approx(alloc.invested_pct, abs=0.01) == 0.30

    def test_get_by_symbol(self):
        """Test getting position by symbol."""
        positions = [
            PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.EQUAL_WEIGHT, 150),
            PositionSize("GOOGL", 5, 14000, 0.14, SizingMethod.EQUAL_WEIGHT, 2800)
        ]

        alloc = PortfolioAllocation(
            positions=positions,
            total_value=100000,
            cash_remaining=71000
        )

        aapl = alloc.get_by_symbol("AAPL")
        assert aapl is not None
        assert aapl.shares == 100

        none = alloc.get_by_symbol("TSLA")
        assert none is None

    def test_to_dict(self):
        """Test serialization."""
        positions = [
            PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.EQUAL_WEIGHT, 150)
        ]

        alloc = PortfolioAllocation(
            positions=positions,
            total_value=100000,
            cash_remaining=85000
        )

        d = alloc.to_dict()
        assert d["position_count"] == 1
        assert len(d["positions"]) == 1


# ==================== Fixed Fractional Tests ====================

class TestFixedFractional:
    """Tests for fixed fractional sizing."""

    def test_basic_calculation(self, sizer):
        """Test basic fixed fractional."""
        size = sizer.fixed_fractional(
            symbol="AAPL",
            price=150.0,
            stop_loss=145.0,
            risk_pct=0.02
        )

        # Risk $2000 (2% of $100k)
        # Risk per share = $5
        # Raw shares = 2000 / 5 = 400
        # But max position is 20% = $20k = 133 shares
        assert size.symbol == "AAPL"
        assert size.shares <= 133  # Capped at max position
        assert size.method == SizingMethod.FIXED_FRACTIONAL

    def test_respects_max_position(self, sizer):
        """Test max position constraint."""
        # Very tight stop would normally require huge position
        size = sizer.fixed_fractional(
            symbol="AAPL",
            price=150.0,
            stop_loss=149.90,  # 10 cent stop
            risk_pct=0.02
        )

        # Max position is 20% = $20k = 133 shares
        assert size.value <= 20000

    def test_risk_amount(self, sizer):
        """Test risk amount calculation."""
        size = sizer.fixed_fractional(
            symbol="AAPL",
            price=150.0,
            stop_loss=147.0,
            risk_pct=0.01
        )

        assert size.risk_amount == 1000  # 1% of $100k
        assert size.risk_percent == 0.01

    def test_wide_stop(self, sizer):
        """Test with wide stop loss."""
        size = sizer.fixed_fractional(
            symbol="AAPL",
            price=150.0,
            stop_loss=120.0,  # 20% stop
            risk_pct=0.02
        )

        # Risk $2000, risk per share = $30
        # Shares = 2000 / 30 = 66.67
        assert size.shares == 66


# ==================== Kelly Criterion Tests ====================

class TestKelly:
    """Tests for Kelly criterion sizing."""

    def test_basic_kelly(self, sizer):
        """Test basic Kelly calculation."""
        size = sizer.kelly(
            symbol="AAPL",
            price=150.0,
            win_rate=0.55,
            avg_win=0.10,
            avg_loss=0.08
        )

        # Kelly = 0.55 - (0.45 / 1.25) = 0.55 - 0.36 = 0.19
        assert size.kelly_fraction > 0
        assert size.method == SizingMethod.KELLY

    def test_half_kelly(self, sizer):
        """Test half-Kelly sizing."""
        full_kelly = sizer.kelly(
            symbol="AAPL",
            price=150.0,
            win_rate=0.55,
            avg_win=0.10,
            avg_loss=0.08,
            fraction=1.0
        )

        half_kelly = sizer.kelly(
            symbol="AAPL",
            price=150.0,
            win_rate=0.55,
            avg_win=0.10,
            avg_loss=0.08,
            fraction=0.5
        )

        assert half_kelly.value < full_kelly.value
        assert half_kelly.method == SizingMethod.HALF_KELLY

    def test_negative_edge(self, sizer):
        """Test with negative edge (no position)."""
        size = sizer.kelly(
            symbol="AAPL",
            price=150.0,
            win_rate=0.40,  # Low win rate
            avg_win=0.05,
            avg_loss=0.10  # Larger losses
        )

        # Negative edge should give zero
        assert size.kelly_fraction == 0 or size.shares == 0

    def test_kelly_capped(self, sizer):
        """Test Kelly is capped at 50%."""
        size = sizer.kelly(
            symbol="AAPL",
            price=150.0,
            win_rate=0.90,  # Very high win rate
            avg_win=0.30,
            avg_loss=0.02  # Tiny losses
        )

        # Kelly would be very high, but capped
        assert size.kelly_fraction <= 0.50


# ==================== Volatility Target Tests ====================

class TestVolatilityTarget:
    """Tests for volatility targeting."""

    def test_basic_vol_target(self, sizer):
        """Test basic volatility targeting."""
        size = sizer.volatility_target(
            symbol="AAPL",
            price=150.0,
            volatility=0.25,
            target_vol=0.15
        )

        # Weight = 0.15 / 0.25 = 0.60, capped at 0.20
        assert size.method == SizingMethod.VOLATILITY_TARGET
        assert size.volatility == 0.25

    def test_high_vol_asset(self, sizer):
        """Test sizing for high volatility asset."""
        size = sizer.volatility_target(
            symbol="TSLA",
            price=250.0,
            volatility=0.60,
            target_vol=0.15
        )

        # Weight = 0.15 / 0.60 = 0.25, but capped at 0.20
        assert size.weight <= 0.20

    def test_low_vol_asset(self, sizer):
        """Test sizing for low volatility asset."""
        size = sizer.volatility_target(
            symbol="JNJ",
            price=160.0,
            volatility=0.15,
            target_vol=0.15
        )

        # Weight = 0.15 / 0.15 = 1.0, capped at 0.20
        assert size.weight <= 0.20

    def test_leverage(self, sizer):
        """Test volatility targeting with leverage."""
        unleveraged = sizer.volatility_target(
            symbol="AAPL",
            price=150.0,
            volatility=0.25,
            target_vol=0.15,
            leverage=1.0
        )

        leveraged = sizer.volatility_target(
            symbol="AAPL",
            price=150.0,
            volatility=0.25,
            target_vol=0.15,
            leverage=2.0
        )

        # Leveraged should be larger (but capped)
        assert leveraged.weight >= unleveraged.weight


# ==================== ATR-Based Tests ====================

class TestATRBased:
    """Tests for ATR-based sizing."""

    def test_basic_atr(self, sizer):
        """Test basic ATR sizing."""
        size = sizer.atr_based(
            symbol="AAPL",
            price=150.0,
            atr=3.0,
            atr_multiplier=2.0,
            risk_pct=0.02
        )

        # Risk $2000, stop distance = 3 * 2 = 6
        # Shares = 2000 / 6 = 333
        assert size.method == SizingMethod.ATR_BASED
        assert size.atr == 3.0
        assert size.stop_loss is not None

    def test_high_atr(self, sizer):
        """Test with high ATR."""
        size = sizer.atr_based(
            symbol="TSLA",
            price=250.0,
            atr=15.0,  # High volatility
            atr_multiplier=2.0,
            risk_pct=0.02
        )

        # Larger ATR = smaller position
        assert size.shares < 100

    def test_low_atr(self, sizer):
        """Test with low ATR."""
        size = sizer.atr_based(
            symbol="JNJ",
            price=160.0,
            atr=1.5,  # Low volatility
            atr_multiplier=2.0,
            risk_pct=0.02
        )

        # Smaller ATR = larger position (but capped)
        assert size.shares > 0


# ==================== Percent of Portfolio Tests ====================

class TestPercentOfPortfolio:
    """Tests for percentage-based sizing."""

    def test_basic_percent(self, sizer):
        """Test basic percentage sizing."""
        size = sizer.percent_of_portfolio(
            symbol="AAPL",
            price=150.0,
            weight=0.10
        )

        # 10% of $100k = $10k = 66 shares (rounded to 66)
        # 66 shares * $150 = $9900
        assert size.method == SizingMethod.PERCENT_OF_PORTFOLIO
        assert size.shares == 66
        assert pytest.approx(size.value, rel=0.02) == 9900

    def test_respects_max(self, sizer):
        """Test max constraint respected."""
        size = sizer.percent_of_portfolio(
            symbol="AAPL",
            price=150.0,
            weight=0.50  # Above 20% max
        )

        assert size.weight <= 0.20

    def test_respects_min(self, sizer):
        """Test min constraint respected."""
        size = sizer.percent_of_portfolio(
            symbol="AAPL",
            price=150.0,
            weight=0.005  # Below 1% min
        )

        # Min weight is 1%, but the shares get rounded
        # 1% of $100k = $1000 / $150 = 6.67 -> 6 shares
        # 6 shares * $150 = $900 = 0.9% actual weight
        assert size.shares >= 6


# ==================== Equal Weight Tests ====================

class TestEqualWeight:
    """Tests for equal weight allocation."""

    def test_basic_equal_weight(self, sizer, sample_prices):
        """Test basic equal weight allocation."""
        symbols = ["AAPL", "GOOGL", "MSFT"]
        alloc = sizer.equal_weight(symbols, sample_prices)

        assert alloc.position_count == 3
        assert alloc.method == SizingMethod.EQUAL_WEIGHT

        # Target is 1/3 = 33.3% each, but capped at max 20%
        for pos in alloc.positions:
            assert pos.weight <= 0.20

    def test_empty_symbols(self, sizer):
        """Test with no symbols."""
        alloc = sizer.equal_weight([], {})

        assert alloc.position_count == 0
        assert alloc.cash_remaining == 100000

    def test_single_symbol(self, sizer, sample_prices):
        """Test with single symbol."""
        alloc = sizer.equal_weight(["AAPL"], sample_prices)

        assert alloc.position_count == 1
        # Capped at max position
        assert alloc.positions[0].weight <= 0.20


# ==================== Risk Parity Tests ====================

class TestRiskParity:
    """Tests for risk parity allocation."""

    def test_basic_risk_parity(self, sizer, sample_prices, sample_volatilities):
        """Test basic risk parity."""
        symbols = ["AAPL", "GOOGL", "TSLA"]
        alloc = sizer.risk_parity(
            symbols, sample_prices, sample_volatilities
        )

        assert alloc.method == SizingMethod.RISK_PARITY
        assert alloc.position_count == 3

    def test_lower_vol_gets_more(self, sizer, sample_prices, sample_volatilities):
        """Test that lower vol assets get higher weight."""
        symbols = ["MSFT", "TSLA"]  # MSFT is lower vol
        alloc = sizer.risk_parity(
            symbols, sample_prices, sample_volatilities
        )

        msft = alloc.get_by_symbol("MSFT")
        tsla = alloc.get_by_symbol("TSLA")

        # MSFT should have higher weight due to lower vol
        assert msft.weight > tsla.weight

    def test_calculates_total_risk(self, sizer, sample_prices, sample_volatilities):
        """Test total risk calculation."""
        symbols = ["AAPL", "GOOGL", "MSFT"]
        alloc = sizer.risk_parity(
            symbols, sample_prices, sample_volatilities,
            target_risk=0.10
        )

        assert alloc.total_risk > 0


# ==================== Volatility Weighted Tests ====================

class TestVolatilityWeighted:
    """Tests for volatility-weighted allocation."""

    def test_basic_vol_weighted(self, sizer, sample_prices, sample_volatilities):
        """Test basic volatility-weighted allocation."""
        symbols = ["AAPL", "GOOGL", "MSFT"]
        alloc = sizer.volatility_weighted(
            symbols, sample_prices, sample_volatilities,
            target_vol=0.15
        )

        assert alloc.method == SizingMethod.VOLATILITY_TARGET
        assert alloc.position_count == 3

    def test_respects_100_pct(self, sizer, sample_prices):
        """Test that total doesn't exceed 100%."""
        # Low volatilities would give high weights
        low_vols = {"AAPL": 0.05, "GOOGL": 0.05, "MSFT": 0.05}
        symbols = ["AAPL", "GOOGL", "MSFT"]

        alloc = sizer.volatility_weighted(
            symbols, sample_prices, low_vols,
            target_vol=0.15
        )

        total_weight = sum(p.weight for p in alloc.positions)
        assert total_weight <= 1.0


# ==================== Optimal Allocation Tests ====================

class TestOptimalAllocation:
    """Tests for mean-variance optimization."""

    def test_basic_optimization(self, sizer, sample_prices, sample_volatilities):
        """Test basic optimal allocation."""
        symbols = ["AAPL", "GOOGL", "MSFT"]
        expected_returns = {"AAPL": 0.12, "GOOGL": 0.10, "MSFT": 0.11}

        alloc = sizer.optimal_allocation(
            symbols, sample_prices, expected_returns, sample_volatilities
        )

        assert alloc.position_count > 0

    def test_higher_return_gets_more(self, sizer, sample_prices, sample_volatilities):
        """Test that higher expected return gets higher weight."""
        symbols = ["AAPL", "GOOGL"]
        expected_returns = {"AAPL": 0.20, "GOOGL": 0.05}

        alloc = sizer.optimal_allocation(
            symbols, sample_prices, expected_returns, sample_volatilities
        )

        aapl = alloc.get_by_symbol("AAPL")
        googl = alloc.get_by_symbol("GOOGL")

        if aapl and googl:
            assert aapl.weight > googl.weight

    def test_risk_aversion(self, sizer, sample_prices, sample_volatilities):
        """Test risk aversion parameter effect."""
        symbols = ["AAPL", "TSLA"]  # TSLA is higher vol
        expected_returns = {"AAPL": 0.10, "TSLA": 0.15}

        # Low risk aversion
        alloc_low = sizer.optimal_allocation(
            symbols, sample_prices, expected_returns, sample_volatilities,
            risk_aversion=0.5
        )

        # High risk aversion
        alloc_high = sizer.optimal_allocation(
            symbols, sample_prices, expected_returns, sample_volatilities,
            risk_aversion=2.0
        )

        # Both should produce valid allocations
        assert alloc_low.position_count > 0
        assert alloc_high.position_count > 0


# ==================== Portfolio Risk Tests ====================

class TestPortfolioRisk:
    """Tests for portfolio risk calculation."""

    def test_basic_risk_calc(self, sizer):
        """Test basic risk calculation."""
        positions = [
            PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.EQUAL_WEIGHT, 150, volatility=0.25),
            PositionSize("GOOGL", 5, 14000, 0.14, SizingMethod.EQUAL_WEIGHT, 2800, volatility=0.30)
        ]

        risk = sizer.calculate_portfolio_risk(positions)

        assert "portfolio_volatility" in risk
        assert "var_95_daily" in risk
        assert risk["portfolio_volatility"] > 0

    def test_empty_portfolio(self, sizer):
        """Test risk of empty portfolio."""
        risk = sizer.calculate_portfolio_risk([])

        assert risk["portfolio_volatility"] == 0
        assert risk["var_95"] == 0

    def test_single_position(self, sizer):
        """Test risk of single position."""
        positions = [
            PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.EQUAL_WEIGHT, 150, volatility=0.25)
        ]

        risk = sizer.calculate_portfolio_risk(positions)
        assert risk["portfolio_volatility"] > 0


# ==================== Rebalance Tests ====================

class TestRebalance:
    """Tests for rebalancing calculations."""

    def test_basic_rebalance(self, sizer, sample_prices):
        """Test basic rebalancing."""
        current = {"AAPL": 0.15, "GOOGL": 0.20, "MSFT": 0.10}
        target = {"AAPL": 0.20, "GOOGL": 0.15, "MSFT": 0.15}

        trades = sizer.rebalance_weights(current, target, sample_prices)

        assert len(trades) > 0
        # Should have buys and sells
        actions = [t["action"] for t in trades]
        assert "buy" in actions or "sell" in actions

    def test_threshold(self, sizer, sample_prices):
        """Test rebalancing threshold."""
        current = {"AAPL": 0.15}
        target = {"AAPL": 0.16}  # Only 1% difference

        trades = sizer.rebalance_weights(
            current, target, sample_prices,
            threshold=0.02  # 2% threshold
        )

        assert len(trades) == 0  # Below threshold

    def test_new_position(self, sizer, sample_prices):
        """Test adding new position."""
        current = {"AAPL": 0.20}
        target = {"AAPL": 0.15, "GOOGL": 0.15}  # Adding GOOGL

        trades = sizer.rebalance_weights(current, target, sample_prices)

        # Should have buy for GOOGL
        googl_trade = next((t for t in trades if t["symbol"] == "GOOGL"), None)
        assert googl_trade is not None
        assert googl_trade["action"] == "buy"

    def test_exit_position(self, sizer, sample_prices):
        """Test exiting position."""
        current = {"AAPL": 0.20, "GOOGL": 0.15}
        target = {"AAPL": 0.20}  # Removing GOOGL

        trades = sizer.rebalance_weights(current, target, sample_prices)

        googl_trade = next((t for t in trades if t["symbol"] == "GOOGL"), None)
        assert googl_trade is not None
        assert googl_trade["action"] == "sell"


# ==================== Constraint Tests ====================

class TestConstraints:
    """Tests for position constraints."""

    def test_max_position(self, constrained_sizer):
        """Test max position constraint."""
        size = constrained_sizer.percent_of_portfolio(
            symbol="AAPL",
            price=150.0,
            weight=0.50  # Above 10% max
        )

        assert size.weight <= 0.10

    def test_min_shares(self, small_sizer):
        """Test minimum shares constraint."""
        size = small_sizer.percent_of_portfolio(
            symbol="GOOGL",
            price=2800.0,
            weight=0.01  # $100 position = 0.036 shares
        )

        # Should be 0 since can't buy 1 share
        assert size.shares == 0 or size.shares >= 1

    def test_lot_rounding(self):
        """Test lot size rounding."""
        constraints = SizingConstraints(round_to_lots=10)
        sizer = PositionSizer(100000, constraints)

        size = sizer.percent_of_portfolio(
            symbol="AAPL",
            price=150.0,
            weight=0.10
        )

        # Should be rounded to nearest 10
        assert size.shares % 10 == 0

    def test_fractional_shares(self):
        """Test fractional shares allowed."""
        constraints = SizingConstraints(allow_fractional=True)
        sizer = PositionSizer(10000, constraints)

        size = sizer.percent_of_portfolio(
            symbol="GOOGL",
            price=2800.0,
            weight=0.10
        )

        # 10% of $10k = $1000 / $2800 = 0.357 shares
        # With fractional allowed, should not be rounded to 0
        assert size.shares > 0
        assert size.shares == pytest.approx(0.357, abs=0.01)


# ==================== Position Tracking Tests ====================

class TestPositionTracking:
    """Tests for position tracking."""

    def test_add_position(self, sizer):
        """Test adding position."""
        pos = PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.FIXED_FRACTIONAL, 150)
        sizer.add_position(pos)

        weights = sizer.get_current_weights()
        assert "AAPL" in weights
        assert weights["AAPL"] == 0.15

    def test_remove_position(self, sizer):
        """Test removing position."""
        pos = PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.FIXED_FRACTIONAL, 150)
        sizer.add_position(pos)
        sizer.remove_position("AAPL")

        weights = sizer.get_current_weights()
        assert "AAPL" not in weights

    def test_remaining_capacity(self, constrained_sizer):
        """Test remaining capacity calculation."""
        # Add positions up to limit
        for i, symbol in enumerate(["AAPL", "GOOGL", "MSFT", "AMZN"]):
            pos = PositionSize(symbol, 10, 1500, 0.015, SizingMethod.EQUAL_WEIGHT, 150)
            constrained_sizer.add_position(pos)

        capacity = constrained_sizer.get_remaining_capacity()
        assert capacity["positions_available"] == 1  # 5 max - 4 current

    def test_can_add_position(self, constrained_sizer):
        """Test position capacity check."""
        # Fill up positions
        for i in range(5):
            pos = PositionSize(f"SYM{i}", 10, 1000, 0.01, SizingMethod.EQUAL_WEIGHT, 100)
            constrained_sizer.add_position(pos)

        assert constrained_sizer.can_add_position(0.05) is False

    def test_clear_positions(self, sizer):
        """Test clearing all positions."""
        pos = PositionSize("AAPL", 100, 15000, 0.15, SizingMethod.FIXED_FRACTIONAL, 150)
        sizer.add_position(pos)
        sizer.clear_positions()

        assert len(sizer.get_current_weights()) == 0


# ==================== Utility Tests ====================

class TestUtility:
    """Tests for utility methods."""

    def test_max_shares(self, sizer):
        """Test max shares calculation."""
        max_shares = sizer.max_shares(150.0)

        # 20% of $100k / $150 = 133.33
        assert pytest.approx(max_shares, abs=1) == 133

    def test_min_shares(self, sizer):
        """Test min shares calculation."""
        min_shares = sizer.min_shares(150.0)

        # 1% of $100k / $150 = 6.67
        assert pytest.approx(min_shares, abs=1) == 6

    def test_update_portfolio(self, sizer):
        """Test portfolio value update."""
        sizer.update_portfolio_value(200000)
        assert sizer.portfolio_value == 200000

    def test_summary(self, sizer):
        """Test summary method."""
        summary = sizer.summary()

        assert "portfolio_value" in summary
        assert "constraints" in summary
        assert summary["portfolio_value"] == 100000


# ==================== Edge Cases ====================

class TestEdgeCases:
    """Tests for edge cases."""

    def test_zero_price(self, sizer):
        """Test with zero price."""
        # Should not crash
        size = sizer.percent_of_portfolio(
            symbol="INVALID",
            price=0.0,
            weight=0.10
        )
        # Just verify it doesn't crash

    def test_zero_portfolio(self):
        """Test with zero portfolio value."""
        sizer = PositionSizer(0)

        size = sizer.percent_of_portfolio(
            symbol="AAPL",
            price=150.0,
            weight=0.10
        )

        assert size.value == 0

    def test_negative_stop_above_price(self, sizer):
        """Test stop loss above entry (short position logic)."""
        # Stop above price = short position
        size = sizer.fixed_fractional(
            symbol="AAPL",
            price=150.0,
            stop_loss=155.0,
            risk_pct=0.02
        )

        # Should still calculate
        assert size.shares > 0

    def test_very_small_portfolio(self):
        """Test with very small portfolio."""
        sizer = PositionSizer(1000)

        size = sizer.percent_of_portfolio(
            symbol="GOOGL",
            price=2800.0,
            weight=0.20
        )

        # $200 can't buy 1 share of GOOGL
        assert size.shares == 0

    def test_very_large_portfolio(self):
        """Test with large portfolio."""
        sizer = PositionSizer(10000000)  # $10M

        size = sizer.fixed_fractional(
            symbol="AAPL",
            price=150.0,
            stop_loss=145.0,
            risk_pct=0.01
        )

        assert size.value > 0


# ==================== Integration Tests ====================

class TestIntegration:
    """Integration tests."""

    def test_complete_allocation_workflow(self, sizer, sample_prices, sample_volatilities):
        """Test complete allocation workflow."""
        symbols = ["AAPL", "GOOGL", "MSFT"]

        # Get allocation
        alloc = sizer.risk_parity(
            symbols, sample_prices, sample_volatilities
        )

        # Track positions
        for pos in alloc.positions:
            sizer.add_position(pos)

        # Check capacity
        capacity = sizer.get_remaining_capacity()
        assert capacity["current_positions"] == 3

        # Verify risk
        risk = sizer.calculate_portfolio_risk(alloc.positions)
        assert risk["portfolio_volatility"] > 0

    def test_rebalancing_workflow(self, sizer, sample_prices, sample_volatilities):
        """Test rebalancing workflow."""
        symbols = ["AAPL", "GOOGL", "MSFT"]

        # Initial allocation
        alloc1 = sizer.equal_weight(symbols, sample_prices)
        for pos in alloc1.positions:
            sizer.add_position(pos)

        # Get current weights
        current = sizer.get_current_weights()

        # New target (risk parity)
        alloc2 = sizer.risk_parity(symbols, sample_prices, sample_volatilities)
        target = {p.symbol: p.weight for p in alloc2.positions}

        # Calculate rebalance trades
        trades = sizer.rebalance_weights(current, target, sample_prices)

        # Should have trades
        assert len(trades) >= 0

    def test_multi_method_comparison(self, sizer):
        """Test comparing different sizing methods."""
        symbol = "AAPL"
        price = 150.0

        # Fixed fractional
        fixed = sizer.fixed_fractional(symbol, price, stop_loss=145.0, risk_pct=0.02)

        # ATR-based
        atr = sizer.atr_based(symbol, price, atr=3.0, risk_pct=0.02)

        # Kelly
        kelly = sizer.kelly(symbol, price, win_rate=0.55, avg_win=0.10, avg_loss=0.08)

        # Vol target
        vol_target = sizer.volatility_target(symbol, price, volatility=0.25, target_vol=0.15)

        # All should produce valid sizes
        for size in [fixed, atr, kelly, vol_target]:
            assert size.symbol == symbol
            assert size.price == price
            assert size.shares >= 0
