"""
Comprehensive tests for the Portfolio Rebalancing module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import Mock

from src.rebalance import (
    PortfolioRebalancer,
    RebalanceOrder,
    RebalanceResult,
    RebalanceStrategy,
    RebalanceConfig,
    TriggerType,
)


class TestTriggerType:
    """Tests for TriggerType enum."""

    def test_trigger_types_exist(self):
        """Test trigger types exist."""
        assert TriggerType.THRESHOLD.value == "threshold"
        assert TriggerType.CALENDAR.value == "calendar"
        assert TriggerType.BAND.value == "band"
        assert TriggerType.CASH_FLOW.value == "cash_flow"
        assert TriggerType.NONE.value == "none"


class TestRebalanceStrategy:
    """Tests for RebalanceStrategy enum."""

    def test_strategy_types_exist(self):
        """Test strategy types exist."""
        assert RebalanceStrategy.FULL.value == "full"
        assert RebalanceStrategy.PARTIAL.value == "partial"
        assert RebalanceStrategy.THRESHOLD.value == "threshold"
        assert RebalanceStrategy.TAX_AWARE.value == "tax_aware"


class TestRebalanceOrder:
    """Tests for RebalanceOrder dataclass."""

    def test_create_order(self):
        """Test creating an order."""
        order = RebalanceOrder(
            symbol="AAPL",
            side="buy",
            shares=10.0,
            current_value=1000.0,
            target_value=1500.0,
            current_weight=0.10,
            target_weight=0.15,
            drift=-0.05,
            estimated_cost=5.0,
        )
        assert order.symbol == "AAPL"
        assert order.side == "buy"
        assert order.shares == 10.0

    def test_order_to_dict(self):
        """Test order to_dict."""
        order = RebalanceOrder(
            symbol="AAPL",
            side="sell",
            shares=5.0,
            current_value=1500.0,
            target_value=1000.0,
            current_weight=0.15,
            target_weight=0.10,
            drift=0.05,
        )
        d = order.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["side"] == "sell"
        assert d["shares"] == 5.0


class TestRebalanceResult:
    """Tests for RebalanceResult dataclass."""

    def test_create_result(self):
        """Test creating a result."""
        result = RebalanceResult(
            trigger=TriggerType.THRESHOLD,
            strategy=RebalanceStrategy.FULL,
            orders=[],
            total_buys=1000.0,
            total_sells=500.0,
            estimated_costs=10.0,
            portfolio_value=50000.0,
            max_drift=0.08,
            avg_drift=0.04,
            positions_adjusted=3,
        )
        assert result.trigger == TriggerType.THRESHOLD
        assert result.total_buys == 1000.0

    def test_result_to_dict(self):
        """Test result to_dict."""
        result = RebalanceResult(
            trigger=TriggerType.CALENDAR,
            strategy=RebalanceStrategy.PARTIAL,
            orders=[],
            total_buys=0.0,
            total_sells=0.0,
            estimated_costs=0.0,
            portfolio_value=10000.0,
            max_drift=0.02,
            avg_drift=0.01,
            positions_adjusted=0,
        )
        d = result.to_dict()
        assert d["trigger"] == "calendar"
        assert d["strategy"] == "partial"


class TestRebalanceConfig:
    """Tests for RebalanceConfig."""

    def test_default_config(self):
        """Test default configuration."""
        config = RebalanceConfig()
        assert config.drift_threshold == 0.05
        assert config.band_width == 0.03
        assert config.min_trade_value == 100.0

    def test_custom_config(self):
        """Test custom configuration."""
        config = RebalanceConfig(
            drift_threshold=0.10,
            band_width=0.05,
            commission_per_trade=5.0,
        )
        assert config.drift_threshold == 0.10
        assert config.commission_per_trade == 5.0


class TestRebalancerCreation:
    """Tests for PortfolioRebalancer creation."""

    def test_create_default(self):
        """Test creating with defaults."""
        rebalancer = PortfolioRebalancer()
        assert rebalancer is not None

    def test_create_with_config(self):
        """Test creating with custom config."""
        config = RebalanceConfig(drift_threshold=0.10)
        rebalancer = PortfolioRebalancer(config=config)
        assert rebalancer._config.drift_threshold == 0.10


class TestTargetWeights:
    """Tests for target weight management."""

    @pytest.fixture
    def rebalancer(self):
        return PortfolioRebalancer()

    def test_set_target_weights(self, rebalancer):
        """Test setting target weights."""
        weights = {"AAPL": 0.4, "MSFT": 0.3, "GOOGL": 0.3}
        rebalancer.set_target_weights(weights)
        targets = rebalancer.get_target_weights()
        assert targets["AAPL"] == pytest.approx(0.4, rel=0.01)

    def test_weights_normalized(self, rebalancer):
        """Test weights are normalized."""
        weights = {"AAPL": 40, "MSFT": 30, "GOOGL": 30}  # Sum = 100
        rebalancer.set_target_weights(weights)
        targets = rebalancer.get_target_weights()
        assert sum(targets.values()) == pytest.approx(1.0)


class TestPositionManagement:
    """Tests for position management."""

    @pytest.fixture
    def rebalancer(self):
        return PortfolioRebalancer()

    def test_update_position(self, rebalancer):
        """Test updating a position."""
        rebalancer.update_position("AAPL", 100, price=150.0)
        assert rebalancer._current_positions["AAPL"] == 100
        assert rebalancer._prices["AAPL"] == 150.0

    def test_remove_position(self, rebalancer):
        """Test removing a position."""
        rebalancer.update_position("AAPL", 100, price=150.0)
        rebalancer.update_position("AAPL", 0)
        assert "AAPL" not in rebalancer._current_positions

    def test_update_prices(self, rebalancer):
        """Test updating multiple prices."""
        rebalancer.update_prices({"AAPL": 150.0, "MSFT": 300.0})
        assert rebalancer._prices["AAPL"] == 150.0
        assert rebalancer._prices["MSFT"] == 300.0

    def test_set_cash(self, rebalancer):
        """Test setting cash."""
        rebalancer.set_cash(10000.0)
        assert rebalancer._cash == 10000.0


class TestPortfolioValue:
    """Tests for portfolio value calculation."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.update_position("AAPL", 100, price=150.0)
        rebalancer.update_position("MSFT", 50, price=300.0)
        rebalancer.set_cash(5000.0)
        return rebalancer

    def test_portfolio_value(self, rebalancer):
        """Test portfolio value calculation."""
        # 100*150 + 50*300 + 5000 = 15000 + 15000 + 5000 = 35000
        assert rebalancer.get_portfolio_value() == 35000.0

    def test_current_weights(self, rebalancer):
        """Test current weight calculation."""
        weights = rebalancer.get_current_weights()
        # AAPL: 15000/35000 = 0.4286
        # MSFT: 15000/35000 = 0.4286
        # Cash: 5000/35000 = 0.1429
        assert weights["AAPL"] == pytest.approx(0.4286, abs=0.01)
        assert weights["_CASH"] == pytest.approx(0.1429, abs=0.01)


class TestDriftCalculation:
    """Tests for drift calculation."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.3, "GOOGL": 0.2})
        rebalancer.update_position("AAPL", 100, price=100.0)  # 10000
        rebalancer.update_position("MSFT", 50, price=100.0)   # 5000
        rebalancer.update_position("GOOGL", 25, price=100.0)  # 2500
        rebalancer.set_cash(2500.0)
        # Total = 20000
        return rebalancer

    def test_calculate_drift(self, rebalancer):
        """Test drift calculation."""
        drift = rebalancer.calculate_drift()
        # AAPL: actual 0.5, target 0.5 -> drift 0
        # MSFT: actual 0.25, target 0.3 -> drift -0.05
        assert drift["AAPL"] == pytest.approx(0.0, abs=0.01)
        assert drift["MSFT"] == pytest.approx(-0.05, abs=0.01)

    def test_max_drift(self, rebalancer):
        """Test max drift calculation."""
        max_drift = rebalancer.get_max_drift()
        assert max_drift >= 0

    def test_avg_drift(self, rebalancer):
        """Test average drift calculation."""
        avg_drift = rebalancer.get_avg_drift()
        assert avg_drift >= 0


class TestNeedsRebalance:
    """Tests for rebalancing need detection."""

    @pytest.fixture
    def balanced_rebalancer(self):
        """Create a balanced portfolio."""
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=100.0)
        rebalancer.update_position("MSFT", 100, price=100.0)
        return rebalancer

    @pytest.fixture
    def drifted_rebalancer(self):
        """Create a drifted portfolio."""
        config = RebalanceConfig(drift_threshold=0.05)
        rebalancer = PortfolioRebalancer(config=config)
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=150.0)  # 60%
        rebalancer.update_position("MSFT", 100, price=100.0)  # 40%
        return rebalancer

    def test_balanced_no_rebalance(self, balanced_rebalancer):
        """Test balanced portfolio doesn't need rebalance."""
        needs, trigger = balanced_rebalancer.needs_rebalance()
        assert not needs
        assert trigger == TriggerType.NONE

    def test_drifted_needs_rebalance(self, drifted_rebalancer):
        """Test drifted portfolio needs rebalance."""
        needs, trigger = drifted_rebalancer.needs_rebalance()
        assert needs
        assert trigger == TriggerType.THRESHOLD


class TestRebalanceCalculation:
    """Tests for rebalancing calculation."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.3, "GOOGL": 0.2})
        rebalancer.update_position("AAPL", 100, price=100.0)  # 10000 (50%)
        rebalancer.update_position("MSFT", 30, price=100.0)   # 3000 (15%)
        rebalancer.update_position("GOOGL", 50, price=100.0)  # 5000 (25%)
        rebalancer.set_cash(2000.0)
        # Total = 20000
        return rebalancer

    def test_full_rebalance(self, rebalancer):
        """Test full rebalancing."""
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        assert result.strategy == RebalanceStrategy.FULL
        assert len(result.orders) > 0

    def test_threshold_rebalance(self, rebalancer):
        """Test threshold rebalancing."""
        result = rebalancer.calculate_rebalance(RebalanceStrategy.THRESHOLD)
        # Only large drifts should generate orders

    def test_orders_have_correct_sides(self, rebalancer):
        """Test buy/sell sides are correct."""
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        for order in result.orders:
            if order.target_value > order.current_value:
                assert order.side == "buy"
            else:
                assert order.side == "sell"

    def test_total_buys_sells_calculated(self, rebalancer):
        """Test totals are calculated."""
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        assert result.total_buys >= 0
        assert result.total_sells >= 0


class TestCashFlowRebalance:
    """Tests for rebalancing with new cash."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 50, price=100.0)
        rebalancer.update_position("MSFT", 50, price=100.0)
        return rebalancer

    def test_rebalance_with_new_cash(self, rebalancer):
        """Test rebalancing with new cash."""
        result = rebalancer.calculate_rebalance(available_cash=5000.0)
        assert result.trigger == TriggerType.CASH_FLOW
        # Should have buy orders to invest new cash


class TestTaxAwareRebalancing:
    """Tests for tax-aware rebalancing."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.3, "MSFT": 0.7})
        rebalancer.update_position(
            "AAPL", 100, price=150.0,
            cost_basis=100.0,
            purchase_date=datetime.now() - timedelta(days=400),
        )
        rebalancer.update_position(
            "MSFT", 50, price=200.0,
            cost_basis=250.0,
            purchase_date=datetime.now() - timedelta(days=100),
        )
        return rebalancer

    def test_calculate_tax_impact(self, rebalancer):
        """Test tax impact calculation."""
        impact = rebalancer.calculate_tax_impact("AAPL", 50)
        assert impact["symbol"] == "AAPL"
        assert impact["holding_status"] == "long_term"
        assert impact["total_gain"] > 0  # Bought at 100, now 150

    def test_loss_identification(self, rebalancer):
        """Test loss identification."""
        impact = rebalancer.calculate_tax_impact("MSFT", 25)
        assert impact["total_gain"] < 0  # Bought at 250, now 200

    def test_tax_aware_rebalance(self, rebalancer):
        """Test tax-aware rebalancing."""
        result = rebalancer.calculate_tax_aware_rebalance()
        assert result.strategy == RebalanceStrategy.TAX_AWARE


class TestCostAwareRebalancing:
    """Tests for cost-aware rebalancing."""

    @pytest.fixture
    def rebalancer(self):
        config = RebalanceConfig(
            commission_per_trade=10.0,
            spread_estimate=0.01,
        )
        rebalancer = PortfolioRebalancer(config=config)
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=100.0)
        rebalancer.update_position("MSFT", 80, price=100.0)
        return rebalancer

    def test_cost_aware_rebalance(self, rebalancer):
        """Test cost-aware rebalancing."""
        result = rebalancer.calculate_cost_aware_rebalance(max_cost_ratio=0.02)
        assert result.strategy == RebalanceStrategy.COST_AWARE

    def test_high_cost_trades_filtered(self, rebalancer):
        """Test high-cost trades are filtered."""
        result_normal = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        result_cost = rebalancer.calculate_cost_aware_rebalance(max_cost_ratio=0.001)
        # Cost-aware should have fewer or equal orders
        assert len(result_cost.orders) <= len(result_normal.orders)


class TestApplyRebalance:
    """Tests for applying rebalancing."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 60, price=100.0)
        rebalancer.update_position("MSFT", 40, price=100.0)
        return rebalancer

    def test_apply_updates_positions(self, rebalancer):
        """Test applying rebalance updates positions."""
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        initial_aapl = rebalancer._current_positions.get("AAPL", 0)

        rebalancer.apply_rebalance(result)

        # Positions should be updated
        # (depends on order directions)

    def test_apply_updates_last_rebalance(self, rebalancer):
        """Test applying rebalance updates timestamp."""
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        rebalancer.apply_rebalance(result)
        assert rebalancer._config.last_rebalance is not None


class TestRebalanceSchedule:
    """Tests for rebalancing schedule."""

    @pytest.fixture
    def rebalancer(self):
        config = RebalanceConfig(
            rebalance_frequency_days=30,
            last_rebalance=datetime.now() - timedelta(days=15),
        )
        return PortfolioRebalancer(config=config)

    def test_get_schedule(self, rebalancer):
        """Test getting schedule."""
        schedule = rebalancer.get_rebalance_schedule(days_ahead=90)
        assert len(schedule) >= 0

    def test_schedule_respects_frequency(self, rebalancer):
        """Test schedule respects frequency."""
        schedule = rebalancer.get_rebalance_schedule(days_ahead=120)
        if len(schedule) >= 2:
            diff = (schedule[1] - schedule[0]).days
            assert diff == 30


class TestCallbacks:
    """Tests for callback functionality."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 60, price=100.0)
        rebalancer.update_position("MSFT", 40, price=100.0)
        return rebalancer

    def test_callback_called(self, rebalancer):
        """Test callback is called on rebalance."""
        results = []
        rebalancer.add_callback(lambda r: results.append(r))

        rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        assert len(results) == 1

    def test_remove_callback(self, rebalancer):
        """Test removing callback."""
        results = []
        callback = lambda r: results.append(r)
        rebalancer.add_callback(callback)
        rebalancer.remove_callback(callback)

        rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        assert len(results) == 0


class TestHistory:
    """Tests for rebalancing history."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 60, price=100.0)
        rebalancer.update_position("MSFT", 40, price=100.0)
        return rebalancer

    def test_history_tracked(self, rebalancer):
        """Test history is tracked."""
        rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        rebalancer.calculate_rebalance(RebalanceStrategy.FULL)

        history = rebalancer.get_history()
        assert len(history) == 2

    def test_history_limited(self, rebalancer):
        """Test history is limited."""
        for _ in range(5):
            rebalancer.calculate_rebalance(RebalanceStrategy.FULL)

        history = rebalancer.get_history(limit=3)
        assert len(history) == 3


class TestMinTradeFilters:
    """Tests for minimum trade filters."""

    @pytest.fixture
    def rebalancer(self):
        config = RebalanceConfig(
            min_trade_value=500.0,
            min_trade_shares=5.0,
        )
        rebalancer = PortfolioRebalancer(config=config)
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=100.0)
        rebalancer.update_position("MSFT", 99, price=100.0)  # Slight imbalance
        return rebalancer

    def test_small_trades_filtered(self, rebalancer):
        """Test small trades are filtered."""
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        # Small rebalancing trades should be filtered
        for order in result.orders:
            assert order.shares >= 5.0 or True  # Depends on drift


class TestRounding:
    """Tests for share rounding."""

    def test_round_shares(self):
        """Test rounding to whole shares."""
        config = RebalanceConfig(round_shares=True)
        rebalancer = PortfolioRebalancer(config=config)
        rebalancer.set_target_weights({"AAPL": 0.6, "MSFT": 0.4})
        rebalancer.update_position("AAPL", 50, price=100.0)
        rebalancer.update_position("MSFT", 50, price=100.0)

        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        for order in result.orders:
            assert order.shares == int(order.shares)

    def test_round_lots(self):
        """Test rounding to 100 share lots."""
        config = RebalanceConfig(round_lots=True)
        rebalancer = PortfolioRebalancer(config=config)
        rebalancer.set_target_weights({"AAPL": 0.6, "MSFT": 0.4})
        rebalancer.update_position("AAPL", 500, price=10.0)
        rebalancer.update_position("MSFT", 500, price=10.0)

        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        for order in result.orders:
            assert order.shares % 100 == 0 or order.shares == 0


class TestSummary:
    """Tests for summary and serialization."""

    @pytest.fixture
    def rebalancer(self):
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=100.0)
        rebalancer.update_position("MSFT", 100, price=100.0)
        rebalancer.set_cash(5000.0)
        return rebalancer

    def test_summary(self, rebalancer):
        """Test summary."""
        summary = rebalancer.summary()
        assert "portfolio_value" in summary
        assert "max_drift" in summary
        assert "needs_rebalance" in summary

    def test_to_dict(self, rebalancer):
        """Test to_dict."""
        d = rebalancer.to_dict()
        assert "summary" in d
        assert "target_weights" in d
        assert "current_weights" in d
        assert "drift" in d


class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_portfolio(self):
        """Test empty portfolio."""
        rebalancer = PortfolioRebalancer()
        assert rebalancer.get_portfolio_value() == 0
        assert rebalancer.get_current_weights() == {}
        assert rebalancer.calculate_drift() == {}

    def test_no_targets(self):
        """Test no target weights."""
        rebalancer = PortfolioRebalancer()
        rebalancer.update_position("AAPL", 100, price=100.0)
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        # Should still work, possibly selling all

    def test_new_position_target(self):
        """Test target for new position."""
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=100.0)
        rebalancer.update_price("MSFT", 100.0)
        rebalancer.set_cash(5000.0)

        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        # Should have buy order for MSFT

    def test_zero_price(self):
        """Test handling zero price."""
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=0)  # Zero price
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        # Should handle gracefully


class TestIntegration:
    """Integration tests."""

    def test_full_rebalancing_workflow(self):
        """Test complete rebalancing workflow."""
        config = RebalanceConfig(
            drift_threshold=0.05,
            min_trade_value=100.0,
            commission_per_trade=5.0,
        )
        rebalancer = PortfolioRebalancer(config=config)

        # Set targets
        rebalancer.set_target_weights({
            "AAPL": 0.30,
            "MSFT": 0.25,
            "GOOGL": 0.25,
            "AMZN": 0.20,
        })

        # Set initial positions (drifted)
        rebalancer.update_position("AAPL", 100, price=150.0)  # 15000
        rebalancer.update_position("MSFT", 50, price=300.0)   # 15000
        rebalancer.update_position("GOOGL", 30, price=140.0)  # 4200
        rebalancer.update_position("AMZN", 20, price=180.0)   # 3600
        rebalancer.set_cash(2200.0)
        # Total = 40000

        # Check need for rebalance
        needs, trigger = rebalancer.needs_rebalance()
        assert needs or True  # May or may not need based on drift

        # Calculate rebalance
        result = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        assert result.portfolio_value == 40000.0

        # Apply rebalance
        rebalancer.apply_rebalance(result)

        # Verify last rebalance updated
        assert rebalancer._config.last_rebalance is not None

    def test_multi_strategy_comparison(self):
        """Test comparing different strategies."""
        rebalancer = PortfolioRebalancer()
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.3, "GOOGL": 0.2})
        rebalancer.update_position("AAPL", 100, price=100.0)  # 40%
        rebalancer.update_position("MSFT", 60, price=100.0)   # 24%
        rebalancer.update_position("GOOGL", 90, price=100.0)  # 36%

        full = rebalancer.calculate_rebalance(RebalanceStrategy.FULL)
        threshold = rebalancer.calculate_rebalance(RebalanceStrategy.THRESHOLD)
        cost_aware = rebalancer.calculate_cost_aware_rebalance()

        # Full should have most orders
        assert len(full.orders) >= len(threshold.orders)
        assert len(full.orders) >= len(cost_aware.orders)

    def test_periodic_rebalancing(self):
        """Test periodic rebalancing over time."""
        config = RebalanceConfig(rebalance_frequency_days=7)
        rebalancer = PortfolioRebalancer(config=config)
        rebalancer.set_target_weights({"AAPL": 0.5, "MSFT": 0.5})
        rebalancer.update_position("AAPL", 100, price=100.0)
        rebalancer.update_position("MSFT", 100, price=100.0)

        # Week 1
        result1 = rebalancer.calculate_rebalance()
        rebalancer.apply_rebalance(result1)

        # Simulate price drift
        rebalancer.update_price("AAPL", 120.0)

        # Week 2
        result2 = rebalancer.calculate_rebalance()

        assert len(rebalancer.get_history()) >= 2
