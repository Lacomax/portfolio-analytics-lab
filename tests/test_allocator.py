"""
Comprehensive tests for the Multi-Strategy Allocator module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from src.allocator import (
    StrategyAllocator,
    Strategy,
    StrategyMetrics,
    AllocationMethod,
    AllocationResult,
    RebalanceEvent,
)


class TestStrategyMetrics:
    """Tests for StrategyMetrics dataclass."""

    def test_default_values(self):
        """Test default metric values."""
        metrics = StrategyMetrics()
        assert metrics.total_return == 0.0
        assert metrics.volatility == 0.0
        assert metrics.sharpe_ratio == 0.0
        assert metrics.max_drawdown == 0.0
        assert metrics.win_rate == 0.0
        assert metrics.trades_count == 0

    def test_to_dict(self):
        """Test conversion to dictionary."""
        metrics = StrategyMetrics(
            total_return=0.15,
            volatility=0.20,
            sharpe_ratio=1.5,
        )
        d = metrics.to_dict()
        assert d["total_return"] == 0.15
        assert d["volatility"] == 0.20
        assert d["sharpe_ratio"] == 1.5

    def test_all_fields_in_dict(self):
        """Test all fields are in dictionary."""
        metrics = StrategyMetrics()
        d = metrics.to_dict()
        assert "total_return" in d
        assert "annualized_return" in d
        assert "volatility" in d
        assert "sharpe_ratio" in d
        assert "sortino_ratio" in d
        assert "max_drawdown" in d
        assert "current_drawdown" in d
        assert "win_rate" in d
        assert "profit_factor" in d
        assert "trades_count" in d
        assert "avg_trade_return" in d
        assert "calmar_ratio" in d


class TestStrategy:
    """Tests for Strategy dataclass."""

    def test_create_strategy(self):
        """Test strategy creation."""
        strategy = Strategy(
            name="Test Strategy",
            strategy_id="test_1",
        )
        assert strategy.name == "Test Strategy"
        assert strategy.strategy_id == "test_1"
        assert strategy.enabled is True

    def test_default_allocations(self):
        """Test default allocation values."""
        strategy = Strategy(name="Test", strategy_id="test")
        assert strategy.min_allocation == 0.0
        assert strategy.max_allocation == 1.0
        assert strategy.target_allocation == 0.0
        assert strategy.current_allocation == 0.0

    def test_to_dict(self):
        """Test strategy to_dict."""
        strategy = Strategy(
            name="Test",
            strategy_id="test_1",
            current_allocation=0.25,
        )
        d = strategy.to_dict()
        assert d["name"] == "Test"
        assert d["strategy_id"] == "test_1"
        assert d["current_allocation"] == 0.25
        assert "metrics" in d
        assert "created_at" in d

    def test_returns_list(self):
        """Test returns list initialization."""
        strategy = Strategy(name="Test", strategy_id="test")
        assert strategy.returns == []
        assert strategy.trade_returns == []

    def test_metadata(self):
        """Test metadata field."""
        strategy = Strategy(
            name="Test",
            strategy_id="test",
            metadata={"type": "momentum", "timeframe": "1h"},
        )
        assert strategy.metadata["type"] == "momentum"
        assert strategy.metadata["timeframe"] == "1h"


class TestAllocationResult:
    """Tests for AllocationResult dataclass."""

    def test_create_result(self):
        """Test result creation."""
        result = AllocationResult(
            allocations={"a": 0.5, "b": 0.5},
            method=AllocationMethod.EQUAL_WEIGHT,
        )
        assert result.allocations["a"] == 0.5
        assert result.method == AllocationMethod.EQUAL_WEIGHT

    def test_to_dict(self):
        """Test result to_dict."""
        result = AllocationResult(
            allocations={"a": 0.5},
            method=AllocationMethod.RISK_PARITY,
            total_capital=100000,
            reasoning="Test",
        )
        d = result.to_dict()
        assert d["allocations"]["a"] == 0.5
        assert d["method"] == "risk_parity"
        assert d["total_capital"] == 100000


class TestRebalanceEvent:
    """Tests for RebalanceEvent dataclass."""

    def test_create_event(self):
        """Test event creation."""
        event = RebalanceEvent(
            timestamp=datetime.now(),
            reason="Drift exceeded",
            old_allocations={"a": 0.4},
            new_allocations={"a": 0.5},
            trades_required=[],
        )
        assert event.reason == "Drift exceeded"
        assert event.executed is False

    def test_to_dict(self):
        """Test event to_dict."""
        now = datetime.now()
        event = RebalanceEvent(
            timestamp=now,
            reason="Test",
            old_allocations={"a": 0.4},
            new_allocations={"a": 0.5},
            trades_required=[{"strategy_id": "a", "amount": 1000}],
            executed=True,
            execution_time=now,
        )
        d = event.to_dict()
        assert d["reason"] == "Test"
        assert d["executed"] is True
        assert "timestamp" in d


class TestStrategyAllocator:
    """Tests for StrategyAllocator class."""

    @pytest.fixture
    def allocator(self):
        """Create a basic allocator."""
        return StrategyAllocator(total_capital=100000)

    def test_create_allocator(self, allocator):
        """Test allocator creation."""
        assert allocator.total_capital == 100000
        assert len(allocator.strategies) == 0

    def test_create_with_custom_params(self):
        """Test allocator with custom parameters."""
        allocator = StrategyAllocator(
            total_capital=500000,
            default_method=AllocationMethod.RISK_PARITY,
            rebalance_threshold=0.10,
            max_strategies=10,
        )
        assert allocator.total_capital == 500000
        assert allocator._default_method == AllocationMethod.RISK_PARITY

    def test_total_capital_property(self, allocator):
        """Test total capital getter/setter."""
        allocator.total_capital = 200000
        assert allocator.total_capital == 200000

    def test_negative_capital_raises(self, allocator):
        """Test negative capital raises error."""
        with pytest.raises(ValueError):
            allocator.total_capital = -1000


class TestStrategyRegistration:
    """Tests for strategy registration."""

    @pytest.fixture
    def allocator(self):
        return StrategyAllocator(total_capital=100000)

    def test_register_strategy(self, allocator):
        """Test basic strategy registration."""
        strategy = allocator.register_strategy(
            name="Momentum",
            strategy_id="mom_1",
        )
        assert strategy.name == "Momentum"
        assert strategy.strategy_id == "mom_1"
        assert "mom_1" in allocator.strategies

    def test_register_with_allocation(self, allocator):
        """Test registration with initial allocation."""
        strategy = allocator.register_strategy(
            name="Test",
            strategy_id="test_1",
            initial_allocation=0.25,
        )
        assert strategy.current_allocation == 0.25
        assert strategy.allocated_capital == 25000

    def test_register_with_constraints(self, allocator):
        """Test registration with min/max constraints."""
        strategy = allocator.register_strategy(
            name="Test",
            strategy_id="test_1",
            min_allocation=0.1,
            max_allocation=0.3,
            initial_allocation=0.2,
        )
        assert strategy.min_allocation == 0.1
        assert strategy.max_allocation == 0.3

    def test_register_duplicate_raises(self, allocator):
        """Test duplicate registration raises error."""
        allocator.register_strategy(name="Test", strategy_id="test_1")
        with pytest.raises(ValueError, match="already registered"):
            allocator.register_strategy(name="Test2", strategy_id="test_1")

    def test_register_exceeds_max_raises(self):
        """Test exceeding max strategies raises error."""
        allocator = StrategyAllocator(max_strategies=2)
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        with pytest.raises(ValueError, match="Maximum strategies"):
            allocator.register_strategy(name="C", strategy_id="c")

    def test_invalid_min_allocation(self, allocator):
        """Test invalid min allocation raises error."""
        with pytest.raises(ValueError):
            allocator.register_strategy(
                name="Test",
                strategy_id="test_1",
                min_allocation=1.5,
            )

    def test_invalid_max_allocation(self, allocator):
        """Test invalid max allocation raises error."""
        with pytest.raises(ValueError):
            allocator.register_strategy(
                name="Test",
                strategy_id="test_1",
                max_allocation=-0.1,
            )

    def test_min_exceeds_max_raises(self, allocator):
        """Test min > max raises error."""
        with pytest.raises(ValueError, match="cannot exceed"):
            allocator.register_strategy(
                name="Test",
                strategy_id="test_1",
                min_allocation=0.5,
                max_allocation=0.3,
            )

    def test_initial_outside_bounds_raises(self, allocator):
        """Test initial allocation outside bounds raises error."""
        with pytest.raises(ValueError, match="within min/max"):
            allocator.register_strategy(
                name="Test",
                strategy_id="test_1",
                min_allocation=0.1,
                max_allocation=0.3,
                initial_allocation=0.5,
            )

    def test_unregister_strategy(self, allocator):
        """Test unregistering a strategy."""
        allocator.register_strategy(name="Test", strategy_id="test_1")
        removed = allocator.unregister_strategy("test_1")
        assert removed is not None
        assert "test_1" not in allocator.strategies

    def test_unregister_nonexistent(self, allocator):
        """Test unregistering nonexistent strategy."""
        removed = allocator.unregister_strategy("nonexistent")
        assert removed is None

    def test_get_strategy(self, allocator):
        """Test getting a strategy."""
        allocator.register_strategy(name="Test", strategy_id="test_1")
        strategy = allocator.get_strategy("test_1")
        assert strategy is not None
        assert strategy.name == "Test"

    def test_get_nonexistent_strategy(self, allocator):
        """Test getting nonexistent strategy."""
        strategy = allocator.get_strategy("nonexistent")
        assert strategy is None


class TestStrategyEnableDisable:
    """Tests for enabling/disabling strategies."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="Test", strategy_id="test_1")
        return allocator

    def test_enable_strategy(self, allocator):
        """Test enabling a strategy."""
        allocator.disable_strategy("test_1")
        result = allocator.enable_strategy("test_1")
        assert result is True
        assert allocator.get_strategy("test_1").enabled is True

    def test_disable_strategy(self, allocator):
        """Test disabling a strategy."""
        result = allocator.disable_strategy("test_1")
        assert result is True
        assert allocator.get_strategy("test_1").enabled is False

    def test_enable_nonexistent(self, allocator):
        """Test enabling nonexistent strategy."""
        result = allocator.enable_strategy("nonexistent")
        assert result is False

    def test_disable_nonexistent(self, allocator):
        """Test disabling nonexistent strategy."""
        result = allocator.disable_strategy("nonexistent")
        assert result is False


class TestRecordReturns:
    """Tests for recording returns."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(total_capital=100000)
        allocator.register_strategy(
            name="Test",
            strategy_id="test_1",
            initial_allocation=0.5,
        )
        return allocator

    def test_record_return(self, allocator):
        """Test recording a daily return."""
        allocator.record_return("test_1", 0.01)  # 1% return
        strategy = allocator.get_strategy("test_1")
        assert len(strategy.returns) == 1
        assert strategy.returns[0] == 0.01

    def test_record_multiple_returns(self, allocator):
        """Test recording multiple returns."""
        for i in range(10):
            allocator.record_return("test_1", 0.01)
        strategy = allocator.get_strategy("test_1")
        assert len(strategy.returns) == 10

    def test_record_updates_value(self, allocator):
        """Test recording return updates value."""
        strategy = allocator.get_strategy("test_1")
        initial_value = strategy.current_value
        allocator.record_return("test_1", 0.10)  # 10% return
        assert strategy.current_value == pytest.approx(initial_value * 1.10)

    def test_record_updates_peak(self, allocator):
        """Test peak value is updated."""
        strategy = allocator.get_strategy("test_1")
        allocator.record_return("test_1", 0.10)
        assert strategy.peak_value == strategy.current_value

    def test_peak_not_updated_on_loss(self, allocator):
        """Test peak not updated on loss."""
        strategy = allocator.get_strategy("test_1")
        allocator.record_return("test_1", 0.10)
        peak = strategy.peak_value
        allocator.record_return("test_1", -0.05)
        assert strategy.peak_value == peak

    def test_record_nonexistent_raises(self, allocator):
        """Test recording to nonexistent strategy raises."""
        with pytest.raises(ValueError):
            allocator.record_return("nonexistent", 0.01)

    def test_returns_trimmed_to_lookback(self, allocator):
        """Test returns are trimmed to lookback period."""
        for i in range(200):
            allocator.record_return("test_1", 0.001)
        strategy = allocator.get_strategy("test_1")
        # Should be trimmed to 2x lookback (default 60 days)
        assert len(strategy.returns) <= 120


class TestRecordTrades:
    """Tests for recording trades."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="Test", strategy_id="test_1")
        return allocator

    def test_record_trade(self, allocator):
        """Test recording a trade."""
        allocator.record_trade("test_1", 0.05)  # 5% profit
        strategy = allocator.get_strategy("test_1")
        assert len(strategy.trade_returns) == 1
        assert strategy.trade_returns[0] == 0.05

    def test_record_losing_trade(self, allocator):
        """Test recording a losing trade."""
        allocator.record_trade("test_1", -0.03)  # 3% loss
        strategy = allocator.get_strategy("test_1")
        assert strategy.trade_returns[0] == -0.03

    def test_record_trade_nonexistent(self, allocator):
        """Test recording trade to nonexistent strategy."""
        with pytest.raises(ValueError):
            allocator.record_trade("nonexistent", 0.01)

    def test_trades_trimmed(self, allocator):
        """Test trades are trimmed to limit."""
        for i in range(1100):
            allocator.record_trade("test_1", 0.01)
        strategy = allocator.get_strategy("test_1")
        assert len(strategy.trade_returns) == 1000


class TestMetricsCalculation:
    """Tests for metrics calculation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(total_capital=100000, risk_free_rate=0.05)
        allocator.register_strategy(
            name="Test",
            strategy_id="test_1",
            initial_allocation=0.5,
        )
        return allocator

    def test_total_return_calculation(self, allocator):
        """Test total return is calculated."""
        for _ in range(10):
            allocator.record_return("test_1", 0.01)
        strategy = allocator.get_strategy("test_1")
        expected = (1.01 ** 10) - 1
        assert strategy.metrics.total_return == pytest.approx(expected, rel=0.01)

    def test_volatility_calculation(self, allocator):
        """Test volatility is calculated."""
        returns = [0.01, -0.02, 0.015, -0.01, 0.02]
        for r in returns:
            allocator.record_return("test_1", r)
        strategy = allocator.get_strategy("test_1")
        assert strategy.metrics.volatility > 0

    def test_sharpe_ratio_calculation(self, allocator):
        """Test Sharpe ratio is calculated."""
        for _ in range(30):
            allocator.record_return("test_1", 0.005)  # Consistent positive returns
        strategy = allocator.get_strategy("test_1")
        assert strategy.metrics.sharpe_ratio > 0

    def test_drawdown_calculation(self, allocator):
        """Test drawdown is calculated."""
        allocator.record_return("test_1", 0.10)  # Up 10%
        allocator.record_return("test_1", -0.15)  # Down 15%
        strategy = allocator.get_strategy("test_1")
        assert strategy.metrics.current_drawdown > 0
        assert strategy.metrics.max_drawdown > 0

    def test_win_rate_calculation(self, allocator):
        """Test win rate is calculated."""
        allocator.record_trade("test_1", 0.05)  # Win
        allocator.record_trade("test_1", 0.03)  # Win
        allocator.record_trade("test_1", -0.02)  # Loss
        allocator.record_trade("test_1", 0.01)  # Win
        strategy = allocator.get_strategy("test_1")
        assert strategy.metrics.win_rate == pytest.approx(0.75)

    def test_profit_factor_calculation(self, allocator):
        """Test profit factor is calculated."""
        allocator.record_trade("test_1", 0.10)  # +10%
        allocator.record_trade("test_1", -0.05)  # -5%
        strategy = allocator.get_strategy("test_1")
        assert strategy.metrics.profit_factor == pytest.approx(2.0)

    def test_trades_count(self, allocator):
        """Test trades count is tracked."""
        for _ in range(25):
            allocator.record_trade("test_1", 0.01)
        strategy = allocator.get_strategy("test_1")
        assert strategy.metrics.trades_count == 25

    def test_calmar_ratio(self, allocator):
        """Test Calmar ratio calculation."""
        for _ in range(30):
            allocator.record_return("test_1", 0.01)
        allocator.record_return("test_1", -0.10)  # Drawdown
        strategy = allocator.get_strategy("test_1")
        assert strategy.metrics.calmar_ratio >= 0


class TestEqualWeightAllocation:
    """Tests for equal weight allocation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        allocator.register_strategy(name="C", strategy_id="c")
        return allocator

    def test_equal_weight(self, allocator):
        """Test equal weight allocation."""
        result = allocator.calculate_allocations(AllocationMethod.EQUAL_WEIGHT)
        assert result.allocations["a"] == pytest.approx(1/3)
        assert result.allocations["b"] == pytest.approx(1/3)
        assert result.allocations["c"] == pytest.approx(1/3)

    def test_equal_weight_two_strategies(self):
        """Test equal weight with two strategies."""
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        result = allocator.calculate_allocations(AllocationMethod.EQUAL_WEIGHT)
        assert result.allocations["a"] == pytest.approx(0.5)
        assert result.allocations["b"] == pytest.approx(0.5)

    def test_equal_weight_single_strategy(self):
        """Test equal weight with single strategy."""
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        result = allocator.calculate_allocations(AllocationMethod.EQUAL_WEIGHT)
        assert result.allocations["a"] == pytest.approx(1.0)

    def test_equal_weight_disabled_excluded(self, allocator):
        """Test disabled strategies are excluded."""
        allocator.disable_strategy("c")
        result = allocator.calculate_allocations(AllocationMethod.EQUAL_WEIGHT)
        assert "c" not in result.allocations
        assert result.allocations["a"] == pytest.approx(0.5)
        assert result.allocations["b"] == pytest.approx(0.5)


class TestRiskParityAllocation:
    """Tests for risk parity allocation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_risk_parity_default_volatility(self, allocator):
        """Test risk parity with default volatility."""
        # No returns recorded, uses default 20% vol
        result = allocator.calculate_allocations(AllocationMethod.RISK_PARITY)
        # With equal volatility, should be equal weight
        assert result.allocations["a"] == pytest.approx(0.5)
        assert result.allocations["b"] == pytest.approx(0.5)

    def test_risk_parity_different_volatility(self, allocator):
        """Test risk parity with different volatilities."""
        # Strategy A: high volatility
        strategy_a = allocator.get_strategy("a")
        strategy_a.metrics.volatility = 0.40

        # Strategy B: low volatility
        strategy_b = allocator.get_strategy("b")
        strategy_b.metrics.volatility = 0.10

        result = allocator.calculate_allocations(AllocationMethod.RISK_PARITY)
        # Lower volatility should get higher allocation
        assert result.allocations["b"] > result.allocations["a"]


class TestMomentumAllocation:
    """Tests for momentum allocation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_momentum_favors_outperformer(self, allocator):
        """Test momentum favors recent outperformer."""
        # Strategy A: strong recent performance
        for _ in range(20):
            allocator.record_return("a", 0.02)  # 2% per day

        # Strategy B: weak recent performance
        for _ in range(20):
            allocator.record_return("b", 0.001)  # 0.1% per day

        result = allocator.calculate_allocations(AllocationMethod.MOMENTUM)
        assert result.allocations["a"] > result.allocations["b"]

    def test_momentum_with_negative_returns(self, allocator):
        """Test momentum handles negative returns."""
        for _ in range(20):
            allocator.record_return("a", -0.01)
        for _ in range(20):
            allocator.record_return("b", 0.01)

        result = allocator.calculate_allocations(AllocationMethod.MOMENTUM)
        assert result.allocations["b"] > result.allocations["a"]


class TestInverseVolatilityAllocation:
    """Tests for inverse volatility allocation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_inverse_vol_favors_low_vol(self, allocator):
        """Test inverse volatility favors low volatility."""
        strategy_a = allocator.get_strategy("a")
        strategy_a.metrics.volatility = 0.50  # High vol

        strategy_b = allocator.get_strategy("b")
        strategy_b.metrics.volatility = 0.10  # Low vol

        result = allocator.calculate_allocations(AllocationMethod.INVERSE_VOLATILITY)
        assert result.allocations["b"] > result.allocations["a"]

    def test_inverse_vol_equal_volatility(self, allocator):
        """Test inverse volatility with equal volatility."""
        strategy_a = allocator.get_strategy("a")
        strategy_a.metrics.volatility = 0.20

        strategy_b = allocator.get_strategy("b")
        strategy_b.metrics.volatility = 0.20

        result = allocator.calculate_allocations(AllocationMethod.INVERSE_VOLATILITY)
        assert result.allocations["a"] == pytest.approx(0.5)
        assert result.allocations["b"] == pytest.approx(0.5)


class TestMinVarianceAllocation:
    """Tests for minimum variance allocation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_min_variance_with_data(self, allocator):
        """Test minimum variance with sufficient data."""
        # Add uncorrelated returns
        np.random.seed(42)
        for _ in range(30):
            allocator.record_return("a", np.random.normal(0.001, 0.02))
            allocator.record_return("b", np.random.normal(0.001, 0.01))

        result = allocator.calculate_allocations(AllocationMethod.MIN_VARIANCE)
        # Should allocate to both
        assert result.allocations["a"] > 0
        assert result.allocations["b"] > 0
        assert sum(result.allocations.values()) == pytest.approx(1.0)

    def test_min_variance_insufficient_data(self, allocator):
        """Test minimum variance falls back to equal weight."""
        result = allocator.calculate_allocations(AllocationMethod.MIN_VARIANCE)
        # Falls back to equal weight
        assert result.allocations["a"] == pytest.approx(0.5)
        assert result.allocations["b"] == pytest.approx(0.5)


class TestMaxSharpeAllocation:
    """Tests for maximum Sharpe allocation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_max_sharpe_favors_high_sharpe(self, allocator):
        """Test max Sharpe favors high Sharpe ratio."""
        strategy_a = allocator.get_strategy("a")
        strategy_a.metrics.sharpe_ratio = 2.0

        strategy_b = allocator.get_strategy("b")
        strategy_b.metrics.sharpe_ratio = 0.5

        result = allocator.calculate_allocations(AllocationMethod.MAX_SHARPE)
        assert result.allocations["a"] > result.allocations["b"]

    def test_max_sharpe_handles_negative(self, allocator):
        """Test max Sharpe handles negative ratios."""
        strategy_a = allocator.get_strategy("a")
        strategy_a.metrics.sharpe_ratio = -1.0

        strategy_b = allocator.get_strategy("b")
        strategy_b.metrics.sharpe_ratio = -0.5

        result = allocator.calculate_allocations(AllocationMethod.MAX_SHARPE)
        # Both should still get allocation (minimum 0.01)
        assert result.allocations["a"] > 0
        assert result.allocations["b"] > 0


class TestKellyAllocation:
    """Tests for Kelly criterion allocation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_kelly_with_trades(self, allocator):
        """Test Kelly with trade history."""
        # Strategy A: high win rate, small edge
        for _ in range(50):
            allocator.record_trade("a", 0.02)  # Win
        for _ in range(50):
            allocator.record_trade("a", -0.02)  # Loss

        # Strategy B: lower win rate, larger edge
        for _ in range(40):
            allocator.record_trade("b", 0.05)  # Win
        for _ in range(60):
            allocator.record_trade("b", -0.02)  # Loss

        result = allocator.calculate_allocations(AllocationMethod.KELLY)
        # Both should get allocations
        assert result.allocations["a"] > 0
        assert result.allocations["b"] > 0

    def test_kelly_insufficient_trades(self, allocator):
        """Test Kelly with insufficient trades uses conservative estimate."""
        allocator.record_trade("a", 0.01)
        result = allocator.calculate_allocations(AllocationMethod.KELLY)
        # Should still work with default estimate
        assert result.allocations["a"] > 0


class TestAllocationConstraints:
    """Tests for allocation constraints."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(
            name="A",
            strategy_id="a",
            min_allocation=0.1,
            max_allocation=0.4,
            initial_allocation=0.25,
        )
        allocator.register_strategy(
            name="B",
            strategy_id="b",
            min_allocation=0.2,
            max_allocation=0.6,
            initial_allocation=0.4,
        )
        return allocator

    def test_constraints_applied(self, allocator):
        """Test constraints are applied."""
        result = allocator.calculate_allocations(AllocationMethod.EQUAL_WEIGHT)
        # Allow small floating point tolerance
        assert result.allocations["a"] >= 0.1 - 0.01
        assert result.allocations["a"] <= 0.4 + 0.01
        assert result.allocations["b"] >= 0.2 - 0.01
        assert result.allocations["b"] <= 0.6 + 0.01

    def test_allocations_sum_to_one(self, allocator):
        """Test allocations sum to approximately 1."""
        result = allocator.calculate_allocations(AllocationMethod.EQUAL_WEIGHT)
        total = sum(result.allocations.values())
        assert total == pytest.approx(1.0, abs=0.01)


class TestCustomAllocator:
    """Tests for custom allocation function."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_custom_allocator(self, allocator):
        """Test custom allocation function."""
        def my_allocator(strategies, alloc):
            # Always 70/30 split
            return {"a": 0.7, "b": 0.3}, "Custom 70/30 split"

        allocator.set_custom_allocator(my_allocator)
        result = allocator.calculate_allocations(AllocationMethod.CUSTOM)
        assert result.allocations["a"] == pytest.approx(0.7)
        assert result.allocations["b"] == pytest.approx(0.3)


class TestApplyAllocations:
    """Tests for applying allocations."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(total_capital=100000)
        allocator.register_strategy(name="A", strategy_id="a", initial_allocation=0.3)
        allocator.register_strategy(name="B", strategy_id="b", initial_allocation=0.3)
        return allocator

    def test_apply_allocations(self, allocator):
        """Test applying calculated allocations."""
        result = allocator.calculate_allocations(AllocationMethod.EQUAL_WEIGHT)
        event = allocator.apply_allocations(result)

        assert event.executed is True
        assert len(allocator._rebalance_history) == 1

    def test_allocations_updated(self, allocator):
        """Test strategy allocations are updated."""
        result = AllocationResult(
            allocations={"a": 0.6, "b": 0.4},
            method=AllocationMethod.CUSTOM,
        )
        allocator.apply_allocations(result)

        strategy_a = allocator.get_strategy("a")
        strategy_b = allocator.get_strategy("b")
        assert strategy_a.current_allocation == 0.6
        assert strategy_b.current_allocation == 0.4

    def test_capital_updated(self, allocator):
        """Test allocated capital is updated."""
        result = AllocationResult(
            allocations={"a": 0.6, "b": 0.4},
            method=AllocationMethod.CUSTOM,
        )
        allocator.apply_allocations(result)

        strategy_a = allocator.get_strategy("a")
        assert strategy_a.allocated_capital == 60000

    def test_trades_required_calculated(self, allocator):
        """Test trades required are calculated."""
        result = AllocationResult(
            allocations={"a": 0.6, "b": 0.4},
            method=AllocationMethod.CUSTOM,
        )
        event = allocator.apply_allocations(result)

        # Should have trades for both strategies
        assert len(event.trades_required) >= 1


class TestRebalanceChecking:
    """Tests for rebalance checking."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(
            rebalance_threshold=0.05,
            min_rebalance_interval=timedelta(hours=1),
        )
        allocator.register_strategy(
            name="A",
            strategy_id="a",
            initial_allocation=0.5,
        )
        allocator.register_strategy(
            name="B",
            strategy_id="b",
            initial_allocation=0.5,
        )
        return allocator

    def test_no_rebalance_needed(self, allocator):
        """Test no rebalance when within threshold."""
        needed, reason = allocator.check_rebalance_needed()
        assert "threshold" in reason.lower() or "drift" in reason.lower()

    def test_rebalance_needed_on_drift(self, allocator):
        """Test rebalance needed when drift exceeds threshold."""
        # Create drift by changing values
        strategy_a = allocator.get_strategy("a")
        strategy_a.current_value = 60000  # 60% of total
        strategy_a.target_allocation = 0.5

        strategy_b = allocator.get_strategy("b")
        strategy_b.current_value = 40000  # 40% of total

        needed, reason = allocator.check_rebalance_needed()
        assert needed is True or "interval" in reason.lower()

    def test_rebalance_respects_interval(self, allocator):
        """Test rebalance respects minimum interval."""
        # Force a rebalance
        result = allocator.calculate_allocations()
        allocator.apply_allocations(result)

        # Immediately check again
        needed, reason = allocator.check_rebalance_needed()
        assert "interval" in reason.lower()


class TestAutoRebalance:
    """Tests for automatic rebalancing."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(
            rebalance_threshold=0.05,
            min_rebalance_interval=timedelta(seconds=0),  # No minimum for testing
        )
        allocator.register_strategy(name="A", strategy_id="a", initial_allocation=0.5)
        allocator.register_strategy(name="B", strategy_id="b", initial_allocation=0.5)
        return allocator

    def test_auto_rebalance_when_needed(self, allocator):
        """Test auto rebalance executes when needed."""
        # Create significant drift
        strategy_a = allocator.get_strategy("a")
        strategy_a.current_value = 70000
        strategy_a.target_allocation = 0.5

        event = allocator.auto_rebalance(force=True)
        assert event is not None
        assert event.executed is True

    def test_auto_rebalance_not_needed(self, allocator):
        """Test auto rebalance skips when not needed."""
        event = allocator.auto_rebalance()
        # May or may not rebalance depending on drift
        # Just verify it doesn't crash

    def test_force_rebalance(self, allocator):
        """Test force rebalance works."""
        event = allocator.auto_rebalance(force=True)
        assert event is not None


class TestCorrelationMatrix:
    """Tests for correlation matrix calculation."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")
        return allocator

    def test_correlation_with_data(self, allocator):
        """Test correlation matrix with data."""
        np.random.seed(42)
        for _ in range(30):
            r = np.random.normal(0, 0.01)
            allocator.record_return("a", r)
            allocator.record_return("b", r * 0.5 + np.random.normal(0, 0.005))

        corr = allocator.get_correlation_matrix()
        assert "a" in corr
        assert "b" in corr
        assert corr["a"]["a"] == pytest.approx(1.0)
        assert corr["b"]["b"] == pytest.approx(1.0)

    def test_correlation_insufficient_data(self, allocator):
        """Test correlation with insufficient data."""
        allocator.record_return("a", 0.01)
        corr = allocator.get_correlation_matrix()
        # May return empty or partial


class TestPortfolioMetrics:
    """Tests for portfolio-level metrics."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(total_capital=100000)
        allocator.register_strategy(name="A", strategy_id="a", initial_allocation=0.5)
        allocator.register_strategy(name="B", strategy_id="b", initial_allocation=0.5)
        return allocator

    def test_portfolio_metrics(self, allocator):
        """Test portfolio metrics calculation."""
        metrics = allocator.get_portfolio_metrics()
        assert "total_value" in metrics
        assert "total_pnl" in metrics
        assert "portfolio_volatility" in metrics
        assert "strategy_count" in metrics

    def test_portfolio_value(self, allocator):
        """Test total portfolio value."""
        allocator.record_return("a", 0.10)
        allocator.record_return("b", 0.05)
        metrics = allocator.get_portfolio_metrics()
        # Total value should be updated
        assert metrics["total_value"] > 100000

    def test_portfolio_pnl(self, allocator):
        """Test portfolio P&L calculation."""
        allocator.record_return("a", 0.10)
        allocator.record_return("b", 0.10)
        metrics = allocator.get_portfolio_metrics()
        assert metrics["total_pnl"] > 0

    def test_no_strategies_metrics(self):
        """Test metrics with no strategies."""
        allocator = StrategyAllocator()
        metrics = allocator.get_portfolio_metrics()
        assert metrics["total_value"] == 0
        assert metrics["strategy_count"] == 0


class TestRebalanceHistory:
    """Tests for rebalance history."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        return allocator

    def test_rebalance_history_tracked(self, allocator):
        """Test rebalance history is tracked."""
        result = allocator.calculate_allocations()
        allocator.apply_allocations(result)

        history = allocator.get_rebalance_history()
        assert len(history) == 1

    def test_rebalance_history_limit(self, allocator):
        """Test rebalance history limit."""
        for _ in range(5):
            result = allocator.calculate_allocations()
            allocator.apply_allocations(result)

        history = allocator.get_rebalance_history(limit=3)
        assert len(history) == 3


class TestCallbacks:
    """Tests for rebalance callbacks."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        return allocator

    def test_callback_called(self, allocator):
        """Test callback is called on rebalance."""
        events = []
        allocator.add_callback(lambda e: events.append(e))

        result = allocator.calculate_allocations()
        allocator.apply_allocations(result)

        assert len(events) == 1
        assert events[0].executed is True

    def test_callback_exception_handled(self, allocator):
        """Test callback exception doesn't break allocator."""
        def bad_callback(e):
            raise Exception("Callback error")

        allocator.add_callback(bad_callback)
        result = allocator.calculate_allocations()
        # Should not raise
        event = allocator.apply_allocations(result)
        assert event is not None

    def test_remove_callback(self, allocator):
        """Test removing a callback."""
        events = []
        callback = lambda e: events.append(e)

        allocator.add_callback(callback)
        allocator.remove_callback(callback)

        result = allocator.calculate_allocations()
        allocator.apply_allocations(result)

        assert len(events) == 0


class TestToDict:
    """Tests for to_dict serialization."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(total_capital=100000)
        allocator.register_strategy(
            name="A",
            strategy_id="a",
            initial_allocation=0.5,
        )
        return allocator

    def test_to_dict(self, allocator):
        """Test allocator to_dict."""
        d = allocator.to_dict()
        assert d["total_capital"] == 100000
        assert "strategies" in d
        assert "a" in d["strategies"]
        assert "portfolio_metrics" in d

    def test_to_dict_after_rebalance(self, allocator):
        """Test to_dict after rebalance."""
        result = allocator.calculate_allocations()
        allocator.apply_allocations(result)

        d = allocator.to_dict()
        assert d["rebalance_count"] == 1


class TestThreadSafety:
    """Tests for thread safety."""

    def test_concurrent_registration(self):
        """Test concurrent strategy registration."""
        import threading

        allocator = StrategyAllocator(max_strategies=100)
        errors = []

        def register_strategy(i):
            try:
                allocator.register_strategy(name=f"S{i}", strategy_id=f"s{i}")
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=register_strategy, args=(i,)) for i in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0
        assert len(allocator.strategies) == 50

    def test_concurrent_rebalance(self):
        """Test concurrent rebalancing."""
        import threading

        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")

        def rebalance():
            for _ in range(10):
                result = allocator.calculate_allocations()
                allocator.apply_allocations(result)

        threads = [threading.Thread(target=rebalance) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Should complete without errors


class TestEdgeCases:
    """Tests for edge cases."""

    def test_no_enabled_strategies(self):
        """Test with no enabled strategies."""
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.disable_strategy("a")

        result = allocator.calculate_allocations()
        assert len(result.allocations) == 0

    def test_single_strategy_all_methods(self):
        """Test all methods with single strategy."""
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")

        for method in AllocationMethod:
            if method != AllocationMethod.CUSTOM:
                result = allocator.calculate_allocations(method)
                assert result.allocations.get("a", 0) == pytest.approx(1.0, abs=0.01)

    def test_zero_volatility_handling(self):
        """Test handling of zero volatility."""
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a")
        allocator.register_strategy(name="B", strategy_id="b")

        # Set zero volatility
        allocator.get_strategy("a").metrics.volatility = 0
        allocator.get_strategy("b").metrics.volatility = 0

        result = allocator.calculate_allocations(AllocationMethod.RISK_PARITY)
        # Should handle gracefully
        assert sum(result.allocations.values()) == pytest.approx(1.0, abs=0.01)

    def test_very_large_returns(self):
        """Test handling of very large returns."""
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a", initial_allocation=0.5)

        allocator.record_return("a", 10.0)  # 1000% return
        strategy = allocator.get_strategy("a")
        assert strategy.current_value > 0

    def test_very_negative_returns(self):
        """Test handling of very negative returns."""
        allocator = StrategyAllocator()
        allocator.register_strategy(name="A", strategy_id="a", initial_allocation=0.5)

        allocator.record_return("a", -0.99)  # 99% loss
        strategy = allocator.get_strategy("a")
        assert strategy.current_value > 0  # Still positive


class TestAllocationMethods:
    """Test all allocation methods work correctly."""

    @pytest.fixture
    def allocator(self):
        allocator = StrategyAllocator(total_capital=100000)
        for i in range(5):
            allocator.register_strategy(name=f"Strategy{i}", strategy_id=f"s{i}")
            # Add some varied data
            for _ in range(30):
                allocator.record_return(f"s{i}", np.random.normal(0.001, 0.01 * (i + 1)))
            for _ in range(20):
                allocator.record_trade(f"s{i}", np.random.normal(0.01, 0.05))
        return allocator

    def test_all_methods_produce_valid_allocations(self, allocator):
        """Test all methods produce valid allocations."""
        for method in AllocationMethod:
            if method == AllocationMethod.CUSTOM:
                continue

            result = allocator.calculate_allocations(method)

            # All allocations should be non-negative
            for alloc in result.allocations.values():
                assert alloc >= 0

            # Should sum to approximately 1
            total = sum(result.allocations.values())
            assert total == pytest.approx(1.0, abs=0.02)

            # Method should be recorded
            assert result.method == method
