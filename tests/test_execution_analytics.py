"""
Comprehensive tests for Advanced Execution Analytics module.

Tests cover:
- TradeExecution dataclass
- Implementation shortfall calculation
- Benchmark comparisons
- Execution quality scoring
- Trade cost analysis
- Slippage analysis
- Market impact estimation
- Fill analysis
- Execution reports
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from typing import List

from src.execution.analytics import (
    AdvancedExecutionAnalyzer,
    TradeExecution,
    ImplementationShortfall,
    BenchmarkComparison,
    ExecutionQualityScore,
    ExecutionQuality,
    TradeCostAnalysis,
    SlippageAnalysis,
    MarketImpactAnalysis,
    FillAnalysis,
    ExecutionMetrics,
    ExecutionReport,
    BenchmarkType,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def analyzer():
    """Create a fresh analyzer."""
    return AdvancedExecutionAnalyzer()


@pytest.fixture
def sample_execution():
    """Create a sample execution."""
    return TradeExecution(
        execution_id="E001",
        symbol="AAPL",
        side="buy",
        quantity=100,
        filled_quantity=100,
        order_price=150.00,
        filled_price=150.05,
        timestamp=datetime(2024, 1, 15, 10, 30),
        arrival_price=149.95,
        bid_price=149.90,
        ask_price=150.10,
        vwap=150.02,
        twap=150.00,
        close_price=150.50,
        order_time=datetime(2024, 1, 15, 10, 29, 55),
        algo_type="VWAP",
    )


@pytest.fixture
def sample_executions(analyzer):
    """Create sample executions in analyzer."""
    executions = [
        analyzer.add_execution(
            execution_id="E001",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.00,
            filled_price=150.05,
            timestamp=datetime(2024, 1, 15, 10, 30),
            arrival_price=149.95,
            bid_price=149.90,
            ask_price=150.10,
            vwap=150.02,
            order_time=datetime(2024, 1, 15, 10, 29, 55),
        ),
        analyzer.add_execution(
            execution_id="E002",
            symbol="AAPL",
            side="buy",
            quantity=200,
            filled_quantity=180,
            order_price=150.10,
            filled_price=150.15,
            timestamp=datetime(2024, 1, 15, 11, 0),
            arrival_price=150.05,
            vwap=150.08,
            order_time=datetime(2024, 1, 15, 10, 59, 50),
        ),
        analyzer.add_execution(
            execution_id="E003",
            symbol="MSFT",
            side="sell",
            quantity=150,
            filled_quantity=150,
            order_price=400.00,
            filled_price=399.90,
            timestamp=datetime(2024, 1, 15, 14, 30),
            arrival_price=400.05,
            vwap=400.00,
        ),
    ]
    return analyzer, executions


# =============================================================================
# TradeExecution Tests
# =============================================================================

class TestTradeExecution:
    """Tests for TradeExecution dataclass."""

    def test_trade_creation(self, sample_execution):
        """Test trade execution creation."""
        e = sample_execution
        assert e.execution_id == "E001"
        assert e.symbol == "AAPL"
        assert e.side == "buy"
        assert e.quantity == 100
        assert e.filled_quantity == 100

    def test_is_buy(self, sample_execution):
        """Test is_buy property."""
        assert sample_execution.is_buy is True

        sell = TradeExecution(
            execution_id="E002",
            symbol="AAPL",
            side="sell",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=149.95,
            timestamp=datetime.now(),
        )
        assert sell.is_buy is False

    def test_fill_rate(self, sample_execution):
        """Test fill rate calculation."""
        assert sample_execution.fill_rate == 1.0

        partial = TradeExecution(
            execution_id="E003",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=75,
            order_price=150.0,
            filled_price=150.05,
            timestamp=datetime.now(),
        )
        assert partial.fill_rate == 0.75

    def test_fill_rate_zero_quantity(self):
        """Test fill rate with zero quantity."""
        e = TradeExecution(
            execution_id="E004",
            symbol="AAPL",
            side="buy",
            quantity=0,
            filled_quantity=0,
            order_price=150.0,
            filled_price=150.0,
            timestamp=datetime.now(),
        )
        assert e.fill_rate == 0.0

    def test_execution_value(self, sample_execution):
        """Test execution value calculation."""
        assert sample_execution.execution_value == 150.05 * 100

    def test_slippage_vs_arrival_buy(self, sample_execution):
        """Test slippage vs arrival for buy."""
        # Buy at 150.05, arrival was 149.95 -> unfavorable
        slippage = sample_execution.slippage_vs_arrival
        expected = (150.05 - 149.95) / 149.95 * 10000  # ~6.67 bps
        assert slippage == pytest.approx(expected, rel=0.01)

    def test_slippage_vs_arrival_sell(self):
        """Test slippage vs arrival for sell."""
        e = TradeExecution(
            execution_id="E005",
            symbol="AAPL",
            side="sell",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=149.90,
            timestamp=datetime.now(),
            arrival_price=150.00,
        )
        # Sell at 149.90, arrival was 150.00 -> unfavorable
        slippage = e.slippage_vs_arrival
        expected = (150.00 - 149.90) / 150.00 * 10000  # ~6.67 bps
        assert slippage == pytest.approx(expected, rel=0.01)

    def test_slippage_vs_vwap(self, sample_execution):
        """Test slippage vs VWAP."""
        # Buy at 150.05, VWAP 150.02 -> slightly unfavorable
        slippage = sample_execution.slippage_vs_vwap
        expected = (150.05 - 150.02) / 150.02 * 10000
        assert slippage == pytest.approx(expected, rel=0.01)

    def test_spread_capture_buy(self, sample_execution):
        """Test spread capture for buy."""
        # Bid 149.90, Ask 150.10, filled at 150.05
        # Spread = 0.20, filled 0.15 above bid
        capture = sample_execution.spread_capture
        expected = 1 - (150.05 - 149.90) / 0.20  # 0.25
        assert capture == pytest.approx(expected, rel=0.01)

    def test_spread_capture_sell(self):
        """Test spread capture for sell."""
        e = TradeExecution(
            execution_id="E006",
            symbol="AAPL",
            side="sell",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=150.05,
            timestamp=datetime.now(),
            bid_price=149.90,
            ask_price=150.10,
        )
        # Filled at 150.05, 0.05 below ask
        capture = e.spread_capture
        expected = 1 - (150.10 - 150.05) / 0.20  # 0.75
        assert capture == pytest.approx(expected, rel=0.01)

    def test_to_dict(self, sample_execution):
        """Test serialization."""
        d = sample_execution.to_dict()
        assert d["execution_id"] == "E001"
        assert d["symbol"] == "AAPL"
        assert d["fill_rate"] == 1.0
        assert "slippage_vs_arrival_bps" in d


# =============================================================================
# AdvancedExecutionAnalyzer Tests
# =============================================================================

class TestAdvancedExecutionAnalyzer:
    """Tests for AdvancedExecutionAnalyzer."""

    def test_add_execution(self, analyzer):
        """Test adding execution."""
        e = analyzer.add_execution(
            execution_id="E001",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=150.05,
            timestamp=datetime.now(),
        )

        assert len(analyzer.executions) == 1
        assert e.symbol == "AAPL"

    def test_add_execution_with_spread(self, analyzer):
        """Test that midpoint and spread are calculated."""
        e = analyzer.add_execution(
            execution_id="E001",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=150.05,
            timestamp=datetime.now(),
            bid_price=149.90,
            ask_price=150.10,
        )

        assert e.midpoint_price == 150.0
        assert e.spread == pytest.approx(0.20)

    def test_get_executions_by_symbol(self, sample_executions):
        """Test filtering by symbol."""
        analyzer, _ = sample_executions
        aapl = analyzer.get_executions(symbol="AAPL")
        msft = analyzer.get_executions(symbol="MSFT")

        assert len(aapl) == 2
        assert len(msft) == 1

    def test_get_executions_by_side(self, sample_executions):
        """Test filtering by side."""
        analyzer, _ = sample_executions
        buys = analyzer.get_executions(side="buy")
        sells = analyzer.get_executions(side="sell")

        assert len(buys) == 2
        assert len(sells) == 1

    def test_get_executions_by_date(self, sample_executions):
        """Test filtering by date range."""
        analyzer, _ = sample_executions
        morning = analyzer.get_executions(
            start_date=datetime(2024, 1, 15, 10, 0),
            end_date=datetime(2024, 1, 15, 12, 0)
        )

        assert len(morning) == 2

    def test_clear(self, sample_executions):
        """Test clearing executions."""
        analyzer, _ = sample_executions
        assert len(analyzer.executions) == 3
        analyzer.clear()
        assert len(analyzer.executions) == 0


# =============================================================================
# Implementation Shortfall Tests
# =============================================================================

class TestImplementationShortfall:
    """Tests for implementation shortfall calculation."""

    def test_shortfall_calculation(self, sample_executions):
        """Test implementation shortfall calculation."""
        analyzer, _ = sample_executions
        shortfall = analyzer.calculate_implementation_shortfall()

        assert isinstance(shortfall, ImplementationShortfall)
        assert shortfall.total_shortfall >= 0
        assert shortfall.total_shortfall_bps >= 0

    def test_shortfall_components(self, sample_executions):
        """Test shortfall component breakdown."""
        analyzer, _ = sample_executions
        shortfall = analyzer.calculate_implementation_shortfall()

        # Components should sum to total
        component_sum = (
            shortfall.delay_cost +
            shortfall.timing_cost +
            shortfall.market_impact +
            shortfall.opportunity_cost
        )
        assert component_sum == pytest.approx(shortfall.total_shortfall, rel=0.1)

    def test_shortfall_empty(self, analyzer):
        """Test shortfall with no executions."""
        shortfall = analyzer.calculate_implementation_shortfall()
        assert shortfall.total_shortfall == 0.0

    def test_shortfall_to_dict(self, sample_executions):
        """Test shortfall serialization."""
        analyzer, _ = sample_executions
        shortfall = analyzer.calculate_implementation_shortfall()
        d = shortfall.to_dict()

        assert "total_shortfall" in d
        assert "components" in d
        assert "component_breakdown_pct" in d


# =============================================================================
# Benchmark Comparison Tests
# =============================================================================

class TestBenchmarkComparison:
    """Tests for benchmark comparison."""

    def test_benchmark_comparison(self, sample_executions):
        """Test benchmark comparison."""
        analyzer, _ = sample_executions
        comparison = analyzer.benchmark_comparison(symbol="AAPL")

        assert isinstance(comparison, BenchmarkComparison)
        assert comparison.symbol == "AAPL"
        assert comparison.total_quantity > 0

    def test_benchmark_multiple(self, sample_executions):
        """Test multiple benchmarks."""
        analyzer, _ = sample_executions
        comparison = analyzer.benchmark_comparison(symbol="AAPL")

        assert "vwap" in comparison.benchmarks
        assert comparison.best_benchmark in comparison.benchmarks
        assert comparison.worst_benchmark in comparison.benchmarks

    def test_add_benchmark(self):
        """Test adding benchmark to comparison."""
        comparison = BenchmarkComparison(
            symbol="AAPL",
            execution_price=150.05,
            total_quantity=100,
            total_value=15005.0,
        )

        comparison.add_benchmark("vwap", 150.00, "buy")

        assert "vwap" in comparison.benchmarks
        assert comparison.benchmarks["vwap"]["deviation"] == 0.05

    def test_benchmark_to_dict(self, sample_executions):
        """Test benchmark serialization."""
        analyzer, _ = sample_executions
        comparison = analyzer.benchmark_comparison(symbol="AAPL")
        d = comparison.to_dict()

        assert "execution_price" in d
        assert "benchmarks" in d
        assert "best_benchmark" in d


# =============================================================================
# Execution Quality Score Tests
# =============================================================================

class TestExecutionQualityScore:
    """Tests for execution quality scoring."""

    def test_quality_score_calculation(self, sample_executions):
        """Test quality score calculation."""
        analyzer, _ = sample_executions
        score = analyzer.calculate_quality_score()

        assert isinstance(score, ExecutionQualityScore)
        assert 0 <= score.overall_score <= 100
        assert score.grade in ExecutionQuality

    def test_quality_score_components(self, sample_executions):
        """Test quality score component calculation."""
        analyzer, _ = sample_executions
        score = analyzer.calculate_quality_score()

        assert 0 <= score.slippage_score <= 100
        assert 0 <= score.fill_rate_score <= 100
        assert 0 <= score.timing_score <= 100
        assert 0 <= score.cost_score <= 100
        assert 0 <= score.benchmark_score <= 100

    def test_quality_grades(self):
        """Test quality grade thresholds."""
        assert ExecutionQuality.EXCELLENT.value == "excellent"
        assert ExecutionQuality.GOOD.value == "good"
        assert ExecutionQuality.FAIR.value == "fair"
        assert ExecutionQuality.POOR.value == "poor"
        assert ExecutionQuality.VERY_POOR.value == "very_poor"

    def test_quality_empty(self, analyzer):
        """Test quality score with no executions."""
        score = analyzer.calculate_quality_score()
        assert score.overall_score == 0.0
        assert score.grade == ExecutionQuality.VERY_POOR

    def test_quality_to_dict(self, sample_executions):
        """Test quality score serialization."""
        analyzer, _ = sample_executions
        score = analyzer.calculate_quality_score()
        d = score.to_dict()

        assert "overall_score" in d
        assert "grade" in d
        assert "component_scores" in d
        assert "details" in d


# =============================================================================
# Trade Cost Analysis Tests
# =============================================================================

class TestTradeCostAnalysis:
    """Tests for trade cost analysis."""

    def test_tca_calculation(self, sample_executions):
        """Test TCA calculation."""
        analyzer, _ = sample_executions
        tca = analyzer.trade_cost_analysis(symbol="AAPL")

        assert isinstance(tca, TradeCostAnalysis)
        assert tca.symbol == "AAPL"
        assert tca.total_quantity > 0

    def test_tca_explicit_costs(self, sample_executions):
        """Test explicit cost calculation."""
        analyzer, _ = sample_executions
        tca = analyzer.trade_cost_analysis(
            symbol="AAPL",
            commission_per_share=0.01,
            exchange_fee_per_share=0.005,
        )

        assert tca.commission > 0
        assert tca.exchange_fees > 0
        assert tca.total_explicit_costs == (
            tca.commission + tca.exchange_fees + tca.clearing_fees
        )

    def test_tca_implicit_costs(self, sample_executions):
        """Test implicit cost calculation."""
        analyzer, _ = sample_executions
        tca = analyzer.trade_cost_analysis(symbol="AAPL")

        assert tca.total_implicit_costs >= 0
        assert tca.total_costs == tca.total_explicit_costs + tca.total_implicit_costs

    def test_tca_empty(self, analyzer):
        """Test TCA with no executions."""
        tca = analyzer.trade_cost_analysis(symbol="AAPL")
        assert tca.total_quantity == 0

    def test_tca_to_dict(self, sample_executions):
        """Test TCA serialization."""
        analyzer, _ = sample_executions
        tca = analyzer.trade_cost_analysis(symbol="AAPL")
        d = tca.to_dict()

        assert "explicit_costs" in d
        assert "implicit_costs" in d
        assert "total_costs" in d


# =============================================================================
# Slippage Analysis Tests
# =============================================================================

class TestSlippageAnalysis:
    """Tests for slippage analysis."""

    def test_slippage_analysis(self, sample_executions):
        """Test slippage analysis."""
        analyzer, _ = sample_executions
        analysis = analyzer.analyze_slippage(symbol="AAPL")

        assert isinstance(analysis, SlippageAnalysis)
        assert analysis.symbol == "AAPL"
        assert analysis.total_executions > 0

    def test_slippage_percentiles(self, sample_executions):
        """Test slippage percentile calculation."""
        analyzer, _ = sample_executions
        analysis = analyzer.analyze_slippage(symbol="AAPL")

        # 95th percentile should be >= 50th (median)
        assert analysis.percentile_95_bps >= analysis.median_slippage_bps

    def test_slippage_by_direction(self, sample_executions):
        """Test slippage by buy/sell."""
        analyzer, _ = sample_executions
        analysis = analyzer.analyze_slippage(symbol="AAPL")

        # AAPL has only buy orders
        assert analysis.buy_avg_slippage_bps != 0.0

    def test_slippage_by_size(self):
        """Test slippage by order size."""
        analyzer = AdvancedExecutionAnalyzer()

        # Small order
        analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=50,
            filled_quantity=50,
            order_price=150.0,
            filled_price=150.02,
            timestamp=datetime(2024, 1, 15, 10, 30),
            arrival_price=150.0,
        )

        # Medium order
        analyzer.add_execution(
            execution_id="E2",
            symbol="AAPL",
            side="buy",
            quantity=500,
            filled_quantity=500,
            order_price=150.0,
            filled_price=150.05,
            timestamp=datetime(2024, 1, 15, 11, 0),
            arrival_price=150.0,
        )

        analysis = analyzer.analyze_slippage(symbol="AAPL")

        assert analysis.small_order_slippage_bps != 0.0
        assert analysis.medium_order_slippage_bps != 0.0

    def test_slippage_empty(self, analyzer):
        """Test slippage with no executions."""
        analysis = analyzer.analyze_slippage(symbol="AAPL")
        assert analysis.total_executions == 0

    def test_slippage_to_dict(self, sample_executions):
        """Test slippage serialization."""
        analyzer, _ = sample_executions
        analysis = analyzer.analyze_slippage(symbol="AAPL")
        d = analysis.to_dict()

        assert "overall" in d
        assert "by_direction" in d
        assert "by_size" in d
        assert "by_time" in d


# =============================================================================
# Market Impact Analysis Tests
# =============================================================================

class TestMarketImpactAnalysis:
    """Tests for market impact analysis."""

    def test_market_impact_estimation(self, sample_executions):
        """Test market impact estimation."""
        analyzer, _ = sample_executions
        impact = analyzer.estimate_market_impact(
            avg_daily_volume=1000000,
            volatility=0.02,
        )

        assert isinstance(impact, MarketImpactAnalysis)
        assert impact.total_volume > 0
        assert impact.participation_rate > 0

    def test_impact_components(self, sample_executions):
        """Test impact component calculation."""
        analyzer, _ = sample_executions
        impact = analyzer.estimate_market_impact(
            avg_daily_volume=1000000,
            volatility=0.02,
        )

        assert impact.temporary_impact_bps >= 0
        assert impact.permanent_impact_bps >= 0
        assert impact.total_impact_bps == (
            impact.temporary_impact_bps + impact.permanent_impact_bps
        )

    def test_impact_participation_rate(self, sample_executions):
        """Test participation rate calculation."""
        analyzer, _ = sample_executions

        # High ADV -> low participation
        impact1 = analyzer.estimate_market_impact(avg_daily_volume=10000000)
        # Low ADV -> high participation
        impact2 = analyzer.estimate_market_impact(avg_daily_volume=100)

        assert impact1.participation_rate < impact2.participation_rate

    def test_impact_empty(self, analyzer):
        """Test impact with no executions."""
        impact = analyzer.estimate_market_impact(avg_daily_volume=1000000)
        assert impact.total_volume == 0

    def test_impact_to_dict(self, sample_executions):
        """Test impact serialization."""
        analyzer, _ = sample_executions
        impact = analyzer.estimate_market_impact(avg_daily_volume=1000000)
        d = impact.to_dict()

        assert "volume" in d
        assert "impact" in d
        assert "market_conditions" in d


# =============================================================================
# Fill Analysis Tests
# =============================================================================

class TestFillAnalysis:
    """Tests for fill analysis."""

    def test_fill_analysis(self, sample_executions):
        """Test fill analysis."""
        analyzer, _ = sample_executions
        analysis = analyzer.analyze_fill_quality()

        assert isinstance(analysis, FillAnalysis)
        assert analysis.total_orders > 0
        assert 0 <= analysis.order_fill_rate <= 1
        assert 0 <= analysis.quantity_fill_rate <= 1

    def test_partial_fills(self):
        """Test partial fill handling."""
        analyzer = AdvancedExecutionAnalyzer()

        analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,  # Complete fill
            order_price=150.0,
            filled_price=150.0,
            timestamp=datetime.now(),
        )

        analyzer.add_execution(
            execution_id="E2",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=50,  # Partial fill
            order_price=150.0,
            filled_price=150.0,
            timestamp=datetime.now(),
        )

        analysis = analyzer.analyze_fill_quality()

        assert analysis.order_fill_rate == 0.5  # 1 of 2 complete
        assert analysis.quantity_fill_rate == 0.75  # 150 of 200

    def test_fill_time(self):
        """Test fill time calculation."""
        analyzer = AdvancedExecutionAnalyzer()

        order_time = datetime(2024, 1, 15, 10, 0, 0)
        fill_time = datetime(2024, 1, 15, 10, 0, 0, 100000)  # 100ms later

        analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=150.0,
            timestamp=fill_time,
            order_time=order_time,
        )

        analysis = analyzer.analyze_fill_quality()
        assert analysis.avg_fill_time_ms == pytest.approx(100, rel=1)

    def test_fill_to_dict(self, sample_executions):
        """Test fill analysis serialization."""
        analyzer, _ = sample_executions
        analysis = analyzer.analyze_fill_quality()
        d = analysis.to_dict()

        assert "overall" in d
        assert "by_order_type" in d
        assert "timing" in d


# =============================================================================
# Execution Metrics Tests
# =============================================================================

class TestExecutionMetrics:
    """Tests for execution metrics."""

    def test_metrics_calculation(self, sample_executions):
        """Test metrics calculation."""
        analyzer, _ = sample_executions
        metrics = analyzer.calculate_metrics()

        assert isinstance(metrics, ExecutionMetrics)
        assert metrics.total_executions == 3
        assert metrics.total_volume > 0
        assert metrics.total_value > 0

    def test_metrics_slippage(self, sample_executions):
        """Test slippage metrics."""
        analyzer, _ = sample_executions
        metrics = analyzer.calculate_metrics()

        assert metrics.avg_slippage_bps is not None
        assert metrics.median_slippage_bps is not None

    def test_metrics_quality(self, sample_executions):
        """Test quality metrics."""
        analyzer, _ = sample_executions
        metrics = analyzer.calculate_metrics()

        assert 0 <= metrics.quality_score <= 100
        assert metrics.quality_grade != ""

    def test_metrics_to_dict(self, sample_executions):
        """Test metrics serialization."""
        analyzer, _ = sample_executions
        metrics = analyzer.calculate_metrics()
        d = metrics.to_dict()

        assert "volume" in d
        assert "slippage" in d
        assert "fill_quality" in d
        assert "quality" in d


# =============================================================================
# Execution Report Tests
# =============================================================================

class TestExecutionReport:
    """Tests for execution report."""

    def test_report_generation(self, sample_executions):
        """Test report generation."""
        analyzer, _ = sample_executions
        report = analyzer.generate_report()

        assert isinstance(report, ExecutionReport)
        assert report.metrics.total_executions == 3

    def test_report_components(self, sample_executions):
        """Test report contains all components."""
        analyzer, _ = sample_executions
        report = analyzer.generate_report()

        assert report.slippage is not None
        assert report.fill_analysis is not None
        assert report.market_impact is not None
        assert report.tca is not None
        assert report.quality_score is not None

    def test_report_by_symbol(self, sample_executions):
        """Test report by symbol breakdown."""
        analyzer, _ = sample_executions
        report = analyzer.generate_report()

        assert "AAPL" in report.symbol_metrics
        assert "MSFT" in report.symbol_metrics

    def test_report_date_filter(self, sample_executions):
        """Test report date filtering."""
        analyzer, _ = sample_executions
        report = analyzer.generate_report(
            start_date=datetime(2024, 1, 15, 10, 0),
            end_date=datetime(2024, 1, 15, 12, 0),
        )

        # Only morning executions
        assert report.metrics.total_executions == 2

    def test_report_to_dict(self, sample_executions):
        """Test report serialization."""
        analyzer, _ = sample_executions
        report = analyzer.generate_report()
        d = report.to_dict()

        assert "report_date" in d
        assert "summary" in d
        assert "slippage_analysis" in d
        assert "by_symbol" in d


# =============================================================================
# Edge Cases
# =============================================================================

class TestEdgeCases:
    """Test edge cases."""

    def test_no_arrival_price(self, analyzer):
        """Test without arrival price."""
        analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=150.05,
            timestamp=datetime.now(),
        )

        score = analyzer.calculate_quality_score()
        assert isinstance(score, ExecutionQualityScore)

    def test_no_vwap(self, analyzer):
        """Test without VWAP."""
        analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=150.0,
            timestamp=datetime.now(),
            arrival_price=150.0,
        )

        comparison = analyzer.benchmark_comparison()
        assert isinstance(comparison, BenchmarkComparison)

    def test_zero_quantity(self, analyzer):
        """Test with zero quantity."""
        analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=0,  # Not filled
            order_price=150.0,
            filled_price=0.0,
            timestamp=datetime.now(),
        )

        analysis = analyzer.analyze_fill_quality()
        assert analysis.quantity_fill_rate == 0.0

    def test_large_slippage(self, analyzer):
        """Test with large slippage."""
        analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=160.0,  # 6.7% slippage
            timestamp=datetime.now(),
            arrival_price=150.0,
        )

        score = analyzer.calculate_quality_score()
        # Should have low score due to large slippage
        assert score.slippage_score < 50

    def test_negative_spread(self, analyzer):
        """Test with crossed spread."""
        e = analyzer.add_execution(
            execution_id="E1",
            symbol="AAPL",
            side="buy",
            quantity=100,
            filled_quantity=100,
            order_price=150.0,
            filled_price=150.0,
            timestamp=datetime.now(),
            bid_price=150.10,  # Crossed
            ask_price=149.90,
        )

        # Spread capture should be None for invalid spread
        assert e.spread_capture is None


# =============================================================================
# BenchmarkType Tests
# =============================================================================

class TestBenchmarkType:
    """Tests for BenchmarkType enum."""

    def test_benchmark_types(self):
        """Test all benchmark types exist."""
        assert BenchmarkType.VWAP.value == "vwap"
        assert BenchmarkType.TWAP.value == "twap"
        assert BenchmarkType.ARRIVAL_PRICE.value == "arrival_price"
        assert BenchmarkType.CLOSE.value == "close"
        assert BenchmarkType.OPEN.value == "open"
        assert BenchmarkType.MIDPOINT.value == "midpoint"
        assert BenchmarkType.PREVIOUS_CLOSE.value == "previous_close"


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests."""

    def test_full_analysis_workflow(self):
        """Test complete analysis workflow."""
        analyzer = AdvancedExecutionAnalyzer()

        # Add multiple executions
        for i in range(10):
            analyzer.add_execution(
                execution_id=f"E{i:03d}",
                symbol="AAPL",
                side="buy" if i % 2 == 0 else "sell",
                quantity=100 + i * 10,
                filled_quantity=100 + i * 10 - i,
                order_price=150.0 + i * 0.1,
                filled_price=150.0 + i * 0.1 + (0.05 if i % 2 == 0 else -0.05),
                timestamp=datetime(2024, 1, 15, 10, 0) + timedelta(minutes=i*30),
                arrival_price=150.0 + i * 0.1,
                vwap=150.0 + i * 0.08,
                order_time=datetime(2024, 1, 15, 10, 0) + timedelta(minutes=i*30) - timedelta(seconds=5),
            )

        # Run all analyses
        metrics = analyzer.calculate_metrics()
        shortfall = analyzer.calculate_implementation_shortfall()
        comparison = analyzer.benchmark_comparison(symbol="AAPL")
        quality = analyzer.calculate_quality_score()
        slippage = analyzer.analyze_slippage(symbol="AAPL")
        fills = analyzer.analyze_fill_quality()
        impact = analyzer.estimate_market_impact(avg_daily_volume=1000000)
        tca = analyzer.trade_cost_analysis(symbol="AAPL")
        report = analyzer.generate_report()

        # Verify all analyses ran successfully
        assert metrics.total_executions == 10
        assert shortfall.total_shortfall >= 0
        assert comparison.symbol == "AAPL"
        assert 0 <= quality.overall_score <= 100
        assert slippage.total_executions == 10
        assert fills.total_orders == 10
        assert impact.total_volume > 0
        assert tca.total_quantity > 0
        assert report.metrics.total_executions == 10

    def test_multi_symbol_analysis(self):
        """Test analysis across multiple symbols."""
        analyzer = AdvancedExecutionAnalyzer()

        symbols = ["AAPL", "MSFT", "GOOGL"]
        for symbol in symbols:
            for i in range(3):
                analyzer.add_execution(
                    execution_id=f"{symbol}_{i}",
                    symbol=symbol,
                    side="buy",
                    quantity=100,
                    filled_quantity=100,
                    order_price=100.0,
                    filled_price=100.05,
                    timestamp=datetime(2024, 1, 15, 10, i),
                    arrival_price=100.0,
                )

        report = analyzer.generate_report()

        assert len(report.symbol_metrics) == 3
        for symbol in symbols:
            assert symbol in report.symbol_metrics
            assert report.symbol_metrics[symbol].total_executions == 3
