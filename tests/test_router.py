"""
Comprehensive tests for the Smart Order Router module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import Mock

from src.router import (
    SmartOrderRouter,
    OrderSlice,
    ExecutionPlan,
    SlicingAlgorithm,
    RoutingStrategy,
    ExecutionReport,
    RouterConfig,
)


class TestSlicingAlgorithm:
    """Tests for SlicingAlgorithm enum."""

    def test_algorithms_exist(self):
        """Test slicing algorithms exist."""
        assert SlicingAlgorithm.TWAP.value == "twap"
        assert SlicingAlgorithm.VWAP.value == "vwap"
        assert SlicingAlgorithm.POV.value == "pov"
        assert SlicingAlgorithm.ICEBERG.value == "iceberg"
        assert SlicingAlgorithm.ADAPTIVE.value == "adaptive"


class TestRoutingStrategy:
    """Tests for RoutingStrategy enum."""

    def test_strategies_exist(self):
        """Test routing strategies exist."""
        assert RoutingStrategy.BEST_PRICE.value == "best_price"
        assert RoutingStrategy.SMART.value == "smart"
        assert RoutingStrategy.DARK_POOL_FIRST.value == "dark_pool_first"


class TestOrderSlice:
    """Tests for OrderSlice dataclass."""

    def test_create_slice(self):
        """Test creating a slice."""
        slice = OrderSlice(
            slice_id=0,
            parent_order_id="ORD-001",
            symbol="AAPL",
            side="buy",
            quantity=100,
            limit_price=150.0,
            scheduled_time=datetime.now(),
        )
        assert slice.symbol == "AAPL"
        assert slice.quantity == 100
        assert slice.status == "pending"

    def test_slice_to_dict(self):
        """Test slice to_dict."""
        slice = OrderSlice(
            slice_id=1,
            parent_order_id="ORD-001",
            symbol="MSFT",
            side="sell",
            quantity=50,
            limit_price=300.0,
            scheduled_time=datetime.now(),
            venue="dark_pool_1",
            is_hidden=True,
        )
        d = slice.to_dict()
        assert d["symbol"] == "MSFT"
        assert d["is_hidden"] is True


class TestExecutionPlan:
    """Tests for ExecutionPlan dataclass."""

    def test_create_plan(self):
        """Test creating a plan."""
        now = datetime.now()
        slices = [
            OrderSlice(
                slice_id=i,
                parent_order_id="ORD-001",
                symbol="AAPL",
                side="buy",
                quantity=100,
                limit_price=150.0,
                scheduled_time=now + timedelta(minutes=i),
            )
            for i in range(5)
        ]

        plan = ExecutionPlan(
            order_id="ORD-001",
            symbol="AAPL",
            side="buy",
            total_quantity=500,
            algorithm=SlicingAlgorithm.TWAP,
            strategy=RoutingStrategy.SMART,
            slices=slices,
            start_time=now,
            end_time=now + timedelta(minutes=5),
            target_price=150.0,
            urgency=0.5,
            participation_rate=0.1,
            estimated_impact=0.001,
        )

        assert plan.num_slices == 5
        assert plan.total_quantity == 500
        assert plan.filled_quantity == 0
        assert plan.completion_pct == 0

    def test_plan_properties(self):
        """Test plan computed properties."""
        now = datetime.now()
        slices = [
            OrderSlice(
                slice_id=0,
                parent_order_id="ORD-001",
                symbol="AAPL",
                side="buy",
                quantity=100,
                limit_price=150.0,
                scheduled_time=now,
                filled_quantity=100,
                filled_price=149.5,
            )
        ]

        plan = ExecutionPlan(
            order_id="ORD-001",
            symbol="AAPL",
            side="buy",
            total_quantity=100,
            algorithm=SlicingAlgorithm.TWAP,
            strategy=RoutingStrategy.SMART,
            slices=slices,
            start_time=now,
            end_time=now + timedelta(minutes=10),
            target_price=150.0,
            urgency=0.5,
            participation_rate=0.1,
            estimated_impact=0.001,
        )

        assert plan.filled_quantity == 100
        assert plan.avg_fill_price == 149.5
        assert plan.completion_pct == 1.0


class TestExecutionReport:
    """Tests for ExecutionReport dataclass."""

    def test_create_report(self):
        """Test creating a report."""
        report = ExecutionReport(
            order_id="ORD-001",
            symbol="AAPL",
            side="buy",
            total_quantity=1000,
            filled_quantity=1000,
            avg_fill_price=150.25,
            target_price=150.0,
            slippage=0.00167,
            market_impact=0.001,
            implementation_shortfall=0.00267,
            vwap=150.15,
            vwap_slippage=0.00067,
            duration_seconds=3600,
            num_fills=10,
            algorithm=SlicingAlgorithm.TWAP,
            start_time=datetime.now() - timedelta(hours=1),
            end_time=datetime.now(),
        )
        assert report.filled_quantity == 1000
        assert report.slippage == pytest.approx(0.00167)

    def test_report_to_dict(self):
        """Test report to_dict."""
        report = ExecutionReport(
            order_id="ORD-002",
            symbol="MSFT",
            side="sell",
            total_quantity=500,
            filled_quantity=500,
            avg_fill_price=299.50,
            target_price=300.0,
            slippage=0.00167,
            market_impact=0.0015,
            implementation_shortfall=0.00317,
            vwap=299.75,
            vwap_slippage=0.00083,
            duration_seconds=1800,
            num_fills=5,
            algorithm=SlicingAlgorithm.VWAP,
            start_time=datetime.now() - timedelta(minutes=30),
            end_time=datetime.now(),
        )
        d = report.to_dict()
        assert d["symbol"] == "MSFT"
        assert d["algorithm"] == "vwap"


class TestRouterConfig:
    """Tests for RouterConfig."""

    def test_default_config(self):
        """Test default configuration."""
        config = RouterConfig()
        assert config.default_algorithm == SlicingAlgorithm.TWAP
        assert config.default_duration_minutes == 60
        assert config.max_slices == 100

    def test_custom_config(self):
        """Test custom configuration."""
        config = RouterConfig(
            default_algorithm=SlicingAlgorithm.VWAP,
            default_duration_minutes=30,
            max_participation_rate=0.50,
        )
        assert config.default_algorithm == SlicingAlgorithm.VWAP
        assert config.max_participation_rate == 0.50


class TestRouterCreation:
    """Tests for SmartOrderRouter creation."""

    def test_create_default(self):
        """Test creating with defaults."""
        router = SmartOrderRouter()
        assert router is not None

    def test_create_with_config(self):
        """Test creating with custom config."""
        config = RouterConfig(default_duration_minutes=30)
        router = SmartOrderRouter(config=config)
        assert router._config.default_duration_minutes == 30


class TestMarketDataUpdate:
    """Tests for market data updates."""

    @pytest.fixture
    def router(self):
        return SmartOrderRouter()

    def test_update_price(self, router):
        """Test updating price."""
        router.update_market_data("AAPL", 150.0)
        assert router._prices["AAPL"] == 150.0

    def test_update_volume(self, router):
        """Test updating volume."""
        router.update_market_data("AAPL", 150.0, volume=1000000)
        assert router._volumes["AAPL"] == [1000000]

    def test_update_spread(self, router):
        """Test updating spread."""
        router.update_market_data("AAPL", 150.0, spread=0.05)
        assert router._spreads["AAPL"] == 0.05

    def test_update_adv(self, router):
        """Test updating ADV."""
        router.update_market_data("AAPL", 150.0, adv=50000000)
        assert router._adv["AAPL"] == 50000000


class TestMarketImpactEstimation:
    """Tests for market impact estimation."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0, adv=10000000, spread=0.05)
        return router

    def test_estimate_impact(self, router):
        """Test impact estimation."""
        impact = router.estimate_market_impact("AAPL", 10000, "buy", 60)
        assert impact > 0
        assert impact < 0.05  # Capped at 5%

    def test_larger_order_higher_impact(self, router):
        """Test larger orders have higher impact."""
        small_impact = router.estimate_market_impact("AAPL", 1000, "buy", 60)
        large_impact = router.estimate_market_impact("AAPL", 100000, "buy", 60)
        assert large_impact > small_impact

    def test_faster_execution_higher_impact(self, router):
        """Test faster execution has higher impact."""
        slow_impact = router.estimate_market_impact("AAPL", 10000, "buy", 120)
        fast_impact = router.estimate_market_impact("AAPL", 10000, "buy", 30)
        assert fast_impact > slow_impact


class TestTWAPSlicing:
    """Tests for TWAP slicing algorithm."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0, adv=10000000)
        return router

    def test_twap_creates_equal_slices(self, router):
        """Test TWAP creates roughly equal slices."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            algorithm=SlicingAlgorithm.TWAP,
            duration_minutes=10,
        )

        # All slices should be similar size
        sizes = [s.quantity for s in plan.slices]
        assert max(sizes) / min(sizes) < 1.5  # Within 50%

    def test_twap_slices_scheduled_over_time(self, router):
        """Test TWAP slices are spread over time."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            algorithm=SlicingAlgorithm.TWAP,
            duration_minutes=10,
        )

        times = [s.scheduled_time for s in plan.slices]
        for i in range(1, len(times)):
            assert times[i] > times[i-1]


class TestVWAPSlicing:
    """Tests for VWAP slicing algorithm."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0, adv=10000000)
        # Add volume profile
        for _ in range(100):
            router.update_market_data("AAPL", 150.0, volume=100000)
        return router

    def test_vwap_creates_slices(self, router):
        """Test VWAP creates slices."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            algorithm=SlicingAlgorithm.VWAP,
            duration_minutes=10,
        )

        assert len(plan.slices) > 0
        assert sum(s.quantity for s in plan.slices) >= plan.total_quantity * 0.99


class TestPOVSlicing:
    """Tests for POV slicing algorithm."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0, adv=10000000)
        return router

    def test_pov_respects_participation(self, router):
        """Test POV respects participation rate."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100000,
            algorithm=SlicingAlgorithm.POV,
            participation_rate=0.10,
            duration_minutes=60,
        )

        assert plan.participation_rate == 0.10
        assert len(plan.slices) > 0


class TestIcebergSlicing:
    """Tests for Iceberg slicing algorithm."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_iceberg_creates_hidden_slices(self, router):
        """Test iceberg creates hidden slices."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=10000,
            algorithm=SlicingAlgorithm.ICEBERG,
            duration_minutes=30,
        )

        hidden_count = sum(1 for s in plan.slices if s.is_hidden)
        assert hidden_count == len(plan.slices)  # All hidden

    def test_iceberg_small_visible_size(self, router):
        """Test iceberg has small visible sizes."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=10000,
            algorithm=SlicingAlgorithm.ICEBERG,
            duration_minutes=30,
        )

        # Each slice should be much smaller than total
        for s in plan.slices:
            assert s.quantity < plan.total_quantity * 0.3


class TestAggressiveSlicing:
    """Tests for Aggressive slicing algorithm."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_aggressive_front_loads(self, router):
        """Test aggressive front-loads execution."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            algorithm=SlicingAlgorithm.AGGRESSIVE,
            duration_minutes=10,
        )

        # First slices should be larger
        first_half = sum(s.quantity for s in plan.slices[:len(plan.slices)//2])
        second_half = sum(s.quantity for s in plan.slices[len(plan.slices)//2:])
        assert first_half > second_half


class TestPassiveSlicing:
    """Tests for Passive slicing algorithm."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_passive_back_loads(self, router):
        """Test passive back-loads execution."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            algorithm=SlicingAlgorithm.PASSIVE,
            duration_minutes=10,
        )

        # Last slices should be larger
        first_half = sum(s.quantity for s in plan.slices[:len(plan.slices)//2])
        second_half = sum(s.quantity for s in plan.slices[len(plan.slices)//2:])
        assert second_half > first_half


class TestAdaptiveSlicing:
    """Tests for Adaptive slicing algorithm."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_adaptive_creates_slices(self, router):
        """Test adaptive creates adjustable slices."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            algorithm=SlicingAlgorithm.ADAPTIVE,
            duration_minutes=10,
        )

        assert len(plan.slices) > 0
        # Adaptive slices have min_quantity set
        for s in plan.slices:
            assert s.min_quantity > 0


class TestVenueSelection:
    """Tests for venue selection."""

    @pytest.fixture
    def router(self):
        return SmartOrderRouter()

    def test_dark_pool_strategy(self, router):
        """Test dark pool first strategy."""
        router.update_market_data("AAPL", 150.0)

        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            strategy=RoutingStrategy.DARK_POOL_FIRST,
            duration_minutes=10,
        )

        dark_pool_count = sum(1 for s in plan.slices if "dark" in s.venue)
        assert dark_pool_count > 0

    def test_smart_routing(self, router):
        """Test smart routing."""
        router.update_market_data("AAPL", 150.0)

        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=10000,
            strategy=RoutingStrategy.SMART,
            duration_minutes=60,
        )

        # Smart routing may use multiple venues
        venues = set(s.venue for s in plan.slices)
        assert len(venues) >= 1


class TestFillSimulation:
    """Tests for fill simulation."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_simulate_fill(self, router):
        """Test simulating a fill."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        router.simulate_fill(plan.order_id, 0, 149.5, 100)

        assert plan.slices[0].status == "filled"
        assert plan.slices[0].filled_price == 149.5

    def test_fill_updates_quantities(self, router):
        """Test fill updates quantities."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        for s in plan.slices:
            router.simulate_fill(plan.order_id, s.slice_id, 150.0)

        assert plan.filled_quantity >= plan.total_quantity * 0.99


class TestOrderCompletion:
    """Tests for order completion."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_order_completes_on_full_fill(self, router):
        """Test order completes when fully filled."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        order_id = plan.order_id

        for s in plan.slices:
            router.simulate_fill(order_id, s.slice_id, 150.0)

        assert order_id not in router._active_plans
        assert order_id in router._completed_plans

    def test_report_generated_on_completion(self, router):
        """Test report is generated on completion."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        for s in plan.slices:
            router.simulate_fill(plan.order_id, s.slice_id, 150.0)

        reports = router.get_reports()
        assert len(reports) >= 1
        assert reports[-1].order_id == plan.order_id


class TestOrderCancellation:
    """Tests for order cancellation."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_cancel_order(self, router):
        """Test cancelling an order."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            duration_minutes=60,
        )

        result = router.cancel_order(plan.order_id)
        assert result is True
        assert plan.order_id not in router._active_plans

    def test_cancel_nonexistent_order(self, router):
        """Test cancelling non-existent order."""
        result = router.cancel_order("FAKE-ORDER")
        assert result is False


class TestPendingSlices:
    """Tests for pending slice management."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_get_pending_slices(self, router):
        """Test getting pending slices."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            duration_minutes=10,
        )

        pending = router.get_pending_slices(plan.order_id)
        assert len(pending) == len(plan.slices)

    def test_get_next_slice(self, router):
        """Test getting next slice."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1000,
            duration_minutes=10,
        )

        next_slice = router.get_next_slice(plan.order_id)
        assert next_slice is not None
        assert next_slice.slice_id == 0

    def test_pending_decreases_on_fill(self, router):
        """Test pending count decreases on fill."""
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        initial_pending = len(router.get_pending_slices(plan.order_id))
        router.simulate_fill(plan.order_id, 0, 150.0)
        new_pending = len(router.get_pending_slices(plan.order_id))

        assert new_pending == initial_pending - 1


class TestCallbacks:
    """Tests for callback functionality."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_callback_on_plan_created(self, router):
        """Test callback on plan creation."""
        events = []
        router.add_callback(lambda e, d: events.append((e, d)))

        router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        assert any(e[0] == "plan_created" for e in events)

    def test_callback_on_fill(self, router):
        """Test callback on fill."""
        events = []
        router.add_callback(lambda e, d: events.append((e, d)))

        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        router.simulate_fill(plan.order_id, 0, 150.0)

        assert any(e[0] == "slice_filled" for e in events)

    def test_remove_callback(self, router):
        """Test removing callback."""
        events = []
        callback = lambda e, d: events.append((e, d))
        router.add_callback(callback)
        router.remove_callback(callback)

        router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        assert len(events) == 0


class TestExecutionStats:
    """Tests for execution statistics."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_stats_after_executions(self, router):
        """Test statistics after executions."""
        for i in range(3):
            plan = router.create_execution_plan(
                symbol="AAPL",
                side="buy",
                quantity=100,
                duration_minutes=5,
            )

            for s in plan.slices:
                router.simulate_fill(plan.order_id, s.slice_id, 150.0 + i * 0.1)

        stats = router.get_execution_stats()
        assert stats["total_orders"] == 3
        assert "avg_slippage" in stats


class TestSummary:
    """Tests for summary and serialization."""

    @pytest.fixture
    def router(self):
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        return router

    def test_summary(self, router):
        """Test getting summary."""
        router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        summary = router.summary()
        assert "active_orders" in summary
        assert summary["active_orders"] == 1

    def test_to_dict(self, router):
        """Test to_dict."""
        router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        d = router.to_dict()
        assert "summary" in d
        assert "active_plans" in d
        assert "config" in d


class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_router(self):
        """Test empty router."""
        router = SmartOrderRouter()
        assert router.get_active_plans() == []
        assert router.get_reports() == []

    def test_very_small_order(self):
        """Test very small order."""
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)

        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=1,
            duration_minutes=5,
        )

        assert len(plan.slices) >= 1

    def test_very_large_order(self):
        """Test very large order."""
        config = RouterConfig(max_slices=50)
        router = SmartOrderRouter(config=config)
        router.update_market_data("AAPL", 150.0, adv=1000000)

        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=100000,
            duration_minutes=60,
        )

        assert len(plan.slices) <= 50

    def test_unknown_symbol(self):
        """Test order for unknown symbol."""
        router = SmartOrderRouter()

        plan = router.create_execution_plan(
            symbol="UNKNOWN",
            side="buy",
            quantity=100,
            duration_minutes=5,
        )

        # Should still create a plan
        assert plan is not None


class TestIntegration:
    """Integration tests."""

    def test_full_execution_workflow(self):
        """Test complete execution workflow."""
        config = RouterConfig(
            default_algorithm=SlicingAlgorithm.TWAP,
            default_duration_minutes=10,
        )
        router = SmartOrderRouter(config=config)

        # Setup market data
        router.update_market_data("AAPL", 150.0, adv=50000000, spread=0.02)

        # Create plan
        plan = router.create_execution_plan(
            symbol="AAPL",
            side="buy",
            quantity=10000,
            urgency=0.7,
        )

        assert plan.order_id is not None
        assert plan.estimated_impact > 0

        # Simulate fills
        for i, s in enumerate(plan.slices):
            fill_price = 150.0 + np.random.normal(0, 0.02)
            router.simulate_fill(plan.order_id, s.slice_id, fill_price)

        # Check report
        reports = router.get_reports()
        assert len(reports) == 1

        report = reports[0]
        assert report.filled_quantity >= plan.total_quantity * 0.99
        assert "slippage" in report.to_dict()

    def test_multiple_concurrent_orders(self):
        """Test multiple concurrent orders."""
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0)
        router.update_market_data("MSFT", 300.0)
        router.update_market_data("GOOGL", 140.0)

        plans = []
        for symbol, price in [("AAPL", 150), ("MSFT", 300), ("GOOGL", 140)]:
            plan = router.create_execution_plan(
                symbol=symbol,
                side="buy",
                quantity=1000,
                duration_minutes=30,
            )
            plans.append(plan)

        assert len(router.get_active_plans()) == 3

        # Complete one
        for s in plans[0].slices:
            router.simulate_fill(plans[0].order_id, s.slice_id, 150.0)

        assert len(router.get_active_plans()) == 2
        assert len(router.get_reports()) == 1

    def test_algorithm_comparison(self):
        """Test comparing different algorithms."""
        router = SmartOrderRouter()
        router.update_market_data("AAPL", 150.0, adv=10000000)

        algorithms = [
            SlicingAlgorithm.TWAP,
            SlicingAlgorithm.VWAP,
            SlicingAlgorithm.AGGRESSIVE,
            SlicingAlgorithm.PASSIVE,
        ]

        for algo in algorithms:
            plan = router.create_execution_plan(
                symbol="AAPL",
                side="buy",
                quantity=1000,
                algorithm=algo,
                duration_minutes=10,
            )

            assert plan.algorithm == algo
            assert len(plan.slices) > 0

            # Cancel to clean up
            router.cancel_order(plan.order_id)
