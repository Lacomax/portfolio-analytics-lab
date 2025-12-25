"""
Tests for Trade Execution Analysis Module
==========================================
Comprehensive tests for execution quality analysis.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.execution_analysis import (
    ExecutionSide,
    ExecutionBenchmark,
    Trade,
    ExecutionFill,
    SlippageAnalysis,
    MarketImpactModel,
    VWAPCalculator,
    TWAPCalculator,
    ImplementationShortfall,
    ExecutionQualityMetrics,
    TransactionCostAnalyzer,
    ExecutionReport,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def sample_timestamp():
    """Sample timestamp for testing."""
    return datetime(2024, 1, 15, 10, 30, 0)


@pytest.fixture
def buy_trade(sample_timestamp):
    """Sample buy trade."""
    return Trade(
        symbol="AAPL",
        side=ExecutionSide.BUY,
        quantity=1000,
        decision_time=sample_timestamp,
        decision_price=150.00
    )


@pytest.fixture
def sell_trade(sample_timestamp):
    """Sample sell trade."""
    return Trade(
        symbol="AAPL",
        side=ExecutionSide.SELL,
        quantity=1000,
        decision_time=sample_timestamp,
        decision_price=150.00
    )


@pytest.fixture
def buy_fills(sample_timestamp):
    """Sample buy execution fills."""
    return [
        ExecutionFill(
            timestamp=sample_timestamp + timedelta(seconds=10),
            price=150.05,
            quantity=300,
            side=ExecutionSide.BUY,
            venue="NYSE",
            fees=0.50
        ),
        ExecutionFill(
            timestamp=sample_timestamp + timedelta(seconds=30),
            price=150.10,
            quantity=400,
            side=ExecutionSide.BUY,
            venue="NASDAQ",
            fees=0.60
        ),
        ExecutionFill(
            timestamp=sample_timestamp + timedelta(seconds=60),
            price=150.08,
            quantity=300,
            side=ExecutionSide.BUY,
            venue="ARCA",
            fees=0.45
        ),
    ]


@pytest.fixture
def sell_fills(sample_timestamp):
    """Sample sell execution fills."""
    return [
        ExecutionFill(
            timestamp=sample_timestamp + timedelta(seconds=10),
            price=149.95,
            quantity=500,
            side=ExecutionSide.SELL,
            venue="NYSE",
            fees=0.75
        ),
        ExecutionFill(
            timestamp=sample_timestamp + timedelta(seconds=45),
            price=149.90,
            quantity=500,
            side=ExecutionSide.SELL,
            venue="NASDAQ",
            fees=0.75
        ),
    ]


@pytest.fixture
def market_prices(sample_timestamp):
    """Sample market price series."""
    timestamps = pd.date_range(
        start=sample_timestamp,
        periods=60,
        freq='1s'
    )
    np.random.seed(42)
    base_price = 150.00
    prices = base_price + np.cumsum(np.random.normal(0, 0.01, 60))
    return pd.Series(prices, index=timestamps)


@pytest.fixture
def market_volumes(sample_timestamp):
    """Sample market volume series."""
    timestamps = pd.date_range(
        start=sample_timestamp,
        periods=60,
        freq='1s'
    )
    np.random.seed(43)
    volumes = np.random.exponential(100, 60)
    return pd.Series(volumes, index=timestamps)


# =============================================================================
# ExecutionSide Tests
# =============================================================================

class TestExecutionSide:
    """Tests for ExecutionSide enum."""

    def test_buy_value(self):
        """Test buy side value."""
        assert ExecutionSide.BUY.value == "buy"

    def test_sell_value(self):
        """Test sell side value."""
        assert ExecutionSide.SELL.value == "sell"


class TestExecutionBenchmark:
    """Tests for ExecutionBenchmark enum."""

    def test_all_benchmarks_defined(self):
        """Test all benchmarks are defined."""
        benchmarks = [
            ExecutionBenchmark.ARRIVAL_PRICE,
            ExecutionBenchmark.VWAP,
            ExecutionBenchmark.TWAP,
            ExecutionBenchmark.CLOSE,
            ExecutionBenchmark.OPEN,
            ExecutionBenchmark.MIDPOINT,
            ExecutionBenchmark.BEST_BID,
            ExecutionBenchmark.BEST_ASK,
        ]
        assert len(benchmarks) == 8


# =============================================================================
# Trade Tests
# =============================================================================

class TestTrade:
    """Tests for Trade class."""

    def test_creation(self, buy_trade):
        """Test trade creation."""
        assert buy_trade.symbol == "AAPL"
        assert buy_trade.side == ExecutionSide.BUY
        assert buy_trade.quantity == 1000

    def test_is_buy(self, buy_trade, sell_trade):
        """Test is_buy property."""
        assert buy_trade.is_buy is True
        assert sell_trade.is_buy is False

    def test_notional_value(self, buy_trade):
        """Test notional value calculation."""
        assert buy_trade.notional_value == 150000.0  # 1000 * 150


# =============================================================================
# ExecutionFill Tests
# =============================================================================

class TestExecutionFill:
    """Tests for ExecutionFill class."""

    def test_creation(self, buy_fills):
        """Test fill creation."""
        fill = buy_fills[0]
        assert fill.price == 150.05
        assert fill.quantity == 300
        assert fill.venue == "NYSE"

    def test_notional(self, buy_fills):
        """Test notional calculation."""
        fill = buy_fills[0]
        assert fill.notional == 150.05 * 300

    def test_total_cost(self, buy_fills):
        """Test total cost including fees."""
        fill = buy_fills[0]
        assert fill.total_cost == fill.notional + fill.fees


# =============================================================================
# SlippageAnalysis Tests
# =============================================================================

class TestSlippageAnalysis:
    """Tests for SlippageAnalysis class."""

    def test_creation(self):
        """Test slippage analysis creation."""
        slippage = SlippageAnalysis(
            expected_price=150.00,
            actual_avg_price=150.10,
            slippage_bps=6.67,
            slippage_dollars=100.0,
            total_quantity=1000
        )
        assert slippage.expected_price == 150.00
        assert slippage.slippage_bps == 6.67

    def test_slippage_percent(self):
        """Test slippage percentage conversion."""
        slippage = SlippageAnalysis(
            expected_price=100.00,
            actual_avg_price=100.10,
            slippage_bps=10.0,
            slippage_dollars=10.0,
            total_quantity=100
        )
        assert slippage.slippage_percent == 0.1  # 10 bps = 0.1%

    def test_is_favorable_buy(self):
        """Test favorable slippage for buy."""
        # Favorable: got lower price
        favorable = SlippageAnalysis(
            expected_price=100.00,
            actual_avg_price=99.90,
            slippage_bps=-10.0,
            slippage_dollars=-10.0,
            total_quantity=100
        )
        assert favorable.is_favorable(ExecutionSide.BUY) is True

        # Unfavorable: got higher price
        unfavorable = SlippageAnalysis(
            expected_price=100.00,
            actual_avg_price=100.10,
            slippage_bps=10.0,
            slippage_dollars=10.0,
            total_quantity=100
        )
        assert unfavorable.is_favorable(ExecutionSide.BUY) is False

    def test_is_favorable_sell(self):
        """Test favorable slippage for sell."""
        # Favorable: got higher price
        favorable = SlippageAnalysis(
            expected_price=100.00,
            actual_avg_price=100.10,
            slippage_bps=10.0,
            slippage_dollars=10.0,
            total_quantity=100
        )
        assert favorable.is_favorable(ExecutionSide.SELL) is True


# =============================================================================
# MarketImpactModel Tests
# =============================================================================

class TestMarketImpactModel:
    """Tests for MarketImpactModel class."""

    def test_creation(self):
        """Test model creation."""
        model = MarketImpactModel(daily_volume=1_000_000, volatility=0.02)
        assert model.daily_volume == 1_000_000
        assert model.volatility == 0.02

    def test_estimate_temporary_impact(self):
        """Test temporary impact estimation."""
        model = MarketImpactModel(daily_volume=1_000_000, volatility=0.02)
        impact = model.estimate_temporary_impact(
            quantity=10000,
            price=100.0,
            urgency=0.5
        )
        assert impact > 0  # Should have positive impact

    def test_higher_urgency_higher_impact(self):
        """Test that higher urgency leads to higher impact."""
        model = MarketImpactModel(daily_volume=1_000_000, volatility=0.02)

        low_urgency = model.estimate_temporary_impact(10000, 100.0, urgency=0.2)
        high_urgency = model.estimate_temporary_impact(10000, 100.0, urgency=0.8)

        assert high_urgency > low_urgency

    def test_estimate_permanent_impact(self):
        """Test permanent impact estimation."""
        model = MarketImpactModel(daily_volume=1_000_000, volatility=0.02)
        impact = model.estimate_permanent_impact(quantity=10000, price=100.0)
        assert impact > 0

    def test_estimate_total_impact(self):
        """Test total impact estimation."""
        model = MarketImpactModel(daily_volume=1_000_000, volatility=0.02)
        temp, perm, total = model.estimate_total_impact(10000, 100.0)

        assert temp > 0
        assert perm > 0
        assert abs(total - (temp + perm)) < 0.0001

    def test_measure_realized_impact(self, buy_fills):
        """Test measuring realized impact."""
        model = MarketImpactModel()
        result = model.measure_realized_impact(
            fills=buy_fills,
            pre_trade_price=150.00,
            post_trade_price=150.15
        )

        assert 'realized_impact_bps' in result
        assert 'temporary_impact_bps' in result
        assert 'permanent_impact_bps' in result
        assert result['avg_fill_price'] > 0

    def test_measure_realized_impact_empty(self):
        """Test with empty fills."""
        model = MarketImpactModel()
        result = model.measure_realized_impact([], 100.0, 100.0)
        assert result['realized_impact_bps'] == 0.0


# =============================================================================
# VWAPCalculator Tests
# =============================================================================

class TestVWAPCalculator:
    """Tests for VWAPCalculator class."""

    def test_creation(self):
        """Test calculator creation."""
        calc = VWAPCalculator()
        assert calc is not None

    def test_calculate(self, market_prices, market_volumes):
        """Test VWAP calculation."""
        calc = VWAPCalculator()
        vwap = calc.calculate(market_prices, market_volumes)

        assert vwap > 0
        # VWAP should be within price range
        assert market_prices.min() <= vwap <= market_prices.max()

    def test_calculate_with_time_range(self, market_prices, market_volumes, sample_timestamp):
        """Test VWAP with time range."""
        calc = VWAPCalculator()
        vwap = calc.calculate(
            market_prices,
            market_volumes,
            start_time=sample_timestamp + timedelta(seconds=10),
            end_time=sample_timestamp + timedelta(seconds=50)
        )
        assert vwap > 0

    def test_calculate_empty(self):
        """Test with empty data."""
        calc = VWAPCalculator()
        vwap = calc.calculate(pd.Series([], dtype=float), pd.Series([], dtype=float))
        assert vwap == 0.0

    def test_calculate_execution_vwap(self, buy_fills):
        """Test execution VWAP calculation."""
        calc = VWAPCalculator()
        exec_vwap = calc.calculate_execution_vwap(buy_fills)

        total_value = sum(f.price * f.quantity for f in buy_fills)
        total_qty = sum(f.quantity for f in buy_fills)
        expected = total_value / total_qty

        assert abs(exec_vwap - expected) < 0.001

    def test_compare_to_benchmark(self, buy_fills):
        """Test benchmark comparison."""
        calc = VWAPCalculator()
        result = calc.compare_to_benchmark(buy_fills, benchmark_vwap=150.00)

        assert 'execution_vwap' in result
        assert 'difference_bps' in result
        assert 'outperformed' in result


# =============================================================================
# TWAPCalculator Tests
# =============================================================================

class TestTWAPCalculator:
    """Tests for TWAPCalculator class."""

    def test_creation(self):
        """Test calculator creation."""
        calc = TWAPCalculator()
        assert calc is not None

    def test_calculate(self, market_prices):
        """Test TWAP calculation."""
        calc = TWAPCalculator()
        twap = calc.calculate(market_prices)

        # TWAP is just the average price
        expected = float(market_prices.mean())
        assert abs(twap - expected) < 0.001

    def test_calculate_with_time_range(self, market_prices, sample_timestamp):
        """Test TWAP with time range."""
        calc = TWAPCalculator()
        twap = calc.calculate(
            market_prices,
            start_time=sample_timestamp + timedelta(seconds=10),
            end_time=sample_timestamp + timedelta(seconds=50)
        )
        assert twap > 0

    def test_calculate_empty(self):
        """Test with empty data."""
        calc = TWAPCalculator()
        twap = calc.calculate(pd.Series([], dtype=float))
        assert twap == 0.0

    def test_compare_to_benchmark(self, buy_fills):
        """Test benchmark comparison."""
        calc = TWAPCalculator()
        result = calc.compare_to_benchmark(buy_fills, benchmark_twap=150.00)

        assert 'execution_avg' in result
        assert 'difference_bps' in result


# =============================================================================
# ImplementationShortfall Tests
# =============================================================================

class TestImplementationShortfall:
    """Tests for ImplementationShortfall class."""

    def test_creation(self):
        """Test creation."""
        shortfall = ImplementationShortfall(
            decision_price=100.00,
            execution_price=100.10,
            end_price=100.20,
            quantity=1000,
            side=ExecutionSide.BUY
        )
        assert shortfall.decision_price == 100.00
        assert shortfall.execution_price == 100.10

    def test_total_shortfall_bps_buy(self):
        """Test shortfall calculation for buy."""
        shortfall = ImplementationShortfall(
            decision_price=100.00,
            execution_price=100.10,
            end_price=100.20,
            quantity=1000,
            side=ExecutionSide.BUY
        )
        # Buy at higher price = positive shortfall
        assert shortfall.total_shortfall_bps > 0

    def test_total_shortfall_bps_sell(self):
        """Test shortfall calculation for sell."""
        shortfall = ImplementationShortfall(
            decision_price=100.00,
            execution_price=99.90,
            end_price=99.80,
            quantity=1000,
            side=ExecutionSide.SELL
        )
        # Sell at lower price = positive shortfall
        assert shortfall.total_shortfall_bps > 0

    def test_total_shortfall_dollars(self):
        """Test dollar shortfall."""
        shortfall = ImplementationShortfall(
            decision_price=100.00,
            execution_price=100.10,
            end_price=100.20,
            quantity=1000,
            side=ExecutionSide.BUY
        )
        # 0.10 * 1000 = 100
        assert abs(shortfall.total_shortfall_dollars - 100.0) < 0.01

    def test_decompose(self):
        """Test shortfall decomposition."""
        shortfall = ImplementationShortfall(
            decision_price=100.00,
            execution_price=100.10,
            end_price=100.20,
            quantity=1000,
            side=ExecutionSide.BUY
        )
        decomp = shortfall.decompose()

        assert 'total_shortfall_bps' in decomp
        assert 'delay_cost_bps' in decomp
        assert 'trading_cost_bps' in decomp
        assert 'opportunity_cost_bps' in decomp

    def test_zero_decision_price(self):
        """Test with zero decision price."""
        shortfall = ImplementationShortfall(
            decision_price=0.0,
            execution_price=100.0,
            end_price=100.0,
            quantity=1000,
            side=ExecutionSide.BUY
        )
        assert shortfall.total_shortfall_bps == 0.0


# =============================================================================
# ExecutionQualityMetrics Tests
# =============================================================================

class TestExecutionQualityMetrics:
    """Tests for ExecutionQualityMetrics class."""

    @pytest.fixture
    def sample_metrics(self, sample_timestamp):
        """Create sample metrics."""
        return ExecutionQualityMetrics(
            symbol="AAPL",
            side=ExecutionSide.BUY,
            total_quantity=1000,
            total_fills=5,
            avg_fill_price=150.08,
            decision_price=150.00,
            arrival_price=150.02,
            benchmark_vwap=150.05,
            benchmark_twap=150.04,
            execution_start=sample_timestamp,
            execution_end=sample_timestamp + timedelta(seconds=60),
            fees=2.50
        )

    def test_creation(self, sample_metrics):
        """Test metrics creation."""
        assert sample_metrics.symbol == "AAPL"
        assert sample_metrics.total_fills == 5

    def test_execution_duration(self, sample_metrics):
        """Test duration calculation."""
        assert sample_metrics.execution_duration == timedelta(seconds=60)
        assert sample_metrics.execution_duration_seconds == 60.0

    def test_slippage_vs_decision(self, sample_metrics):
        """Test slippage vs decision price."""
        # 150.08 vs 150.00 for BUY = positive (bad)
        expected = (150.08 - 150.00) / 150.00 * 10000
        assert abs(sample_metrics.slippage_vs_decision_bps - expected) < 0.01

    def test_slippage_vs_arrival(self, sample_metrics):
        """Test slippage vs arrival price."""
        # 150.08 vs 150.02 for BUY
        expected = (150.08 - 150.02) / 150.02 * 10000
        assert abs(sample_metrics.slippage_vs_arrival_bps - expected) < 0.01

    def test_vs_vwap(self, sample_metrics):
        """Test performance vs VWAP."""
        # 150.08 vs 150.05 for BUY
        expected = (150.08 - 150.05) / 150.05 * 10000
        assert abs(sample_metrics.vs_vwap_bps - expected) < 0.01

    def test_total_cost(self, sample_metrics):
        """Test total cost calculation."""
        expected = 150.08 * 1000 + 2.50
        assert sample_metrics.total_cost == expected

    def test_effective_spread(self, sample_metrics):
        """Test effective spread calculation."""
        # 2x slippage vs arrival
        assert sample_metrics.effective_spread_bps == 2 * abs(sample_metrics.slippage_vs_arrival_bps)

    def test_fill_rate(self, sample_metrics):
        """Test fill rate calculation."""
        assert sample_metrics.fill_rate == 5 / 60.0

    def test_to_dict(self, sample_metrics):
        """Test dictionary conversion."""
        d = sample_metrics.to_dict()
        assert d['symbol'] == "AAPL"
        assert d['side'] == "buy"
        assert 'vs_vwap_bps' in d


# =============================================================================
# TransactionCostAnalyzer Tests
# =============================================================================

class TestTransactionCostAnalyzer:
    """Tests for TransactionCostAnalyzer class."""

    def test_creation(self):
        """Test analyzer creation."""
        analyzer = TransactionCostAnalyzer()
        assert analyzer is not None

    def test_analyze_execution(self, buy_trade, buy_fills, market_prices, market_volumes):
        """Test full execution analysis."""
        analyzer = TransactionCostAnalyzer()
        metrics = analyzer.analyze_execution(
            buy_trade, buy_fills, market_prices, market_volumes
        )

        assert metrics.symbol == "AAPL"
        assert metrics.total_fills == 3
        assert metrics.total_quantity == 1000

    def test_analyze_execution_empty_fills(self, buy_trade, market_prices, market_volumes):
        """Test with no fills."""
        analyzer = TransactionCostAnalyzer()
        metrics = analyzer.analyze_execution(
            buy_trade, [], market_prices, market_volumes
        )

        assert metrics.total_fills == 0
        assert metrics.total_quantity == 0

    def test_analyze_slippage(self, buy_fills):
        """Test slippage analysis."""
        analyzer = TransactionCostAnalyzer()
        slippage = analyzer.analyze_slippage(buy_fills, expected_price=150.00)

        assert slippage.expected_price == 150.00
        assert slippage.total_quantity == 1000
        assert slippage.actual_avg_price > 0

    def test_analyze_slippage_empty(self):
        """Test slippage with empty fills."""
        analyzer = TransactionCostAnalyzer()
        slippage = analyzer.analyze_slippage([], expected_price=100.0)

        assert slippage.total_quantity == 0

    def test_calculate_implementation_shortfall(self, buy_trade, buy_fills):
        """Test implementation shortfall calculation."""
        analyzer = TransactionCostAnalyzer()
        shortfall = analyzer.calculate_implementation_shortfall(
            buy_trade, buy_fills, end_price=150.20
        )

        assert shortfall.decision_price == 150.00
        assert shortfall.end_price == 150.20
        assert shortfall.quantity == 1000

    def test_analyze_multiple_trades(
        self, buy_trade, buy_fills, market_prices, market_volumes
    ):
        """Test analyzing multiple trades."""
        analyzer = TransactionCostAnalyzer()

        executions = [
            (buy_trade, buy_fills, market_prices, market_volumes),
            (buy_trade, buy_fills, market_prices, market_volumes),
        ]

        result = analyzer.analyze_multiple_trades(executions)

        assert result['total_trades'] == 2
        assert result['total_volume'] == 2000

    def test_analyze_multiple_trades_empty(self):
        """Test with empty execution list."""
        analyzer = TransactionCostAnalyzer()
        result = analyzer.analyze_multiple_trades([])

        assert result['total_trades'] == 0


# =============================================================================
# ExecutionReport Tests
# =============================================================================

class TestExecutionReport:
    """Tests for ExecutionReport class."""

    @pytest.fixture
    def sample_report(self, sample_timestamp):
        """Create sample execution report."""
        metrics = ExecutionQualityMetrics(
            symbol="AAPL",
            side=ExecutionSide.BUY,
            total_quantity=1000,
            total_fills=5,
            avg_fill_price=150.08,
            decision_price=150.00,
            arrival_price=150.02,
            benchmark_vwap=150.05,
            benchmark_twap=150.04,
            execution_start=sample_timestamp,
            execution_end=sample_timestamp + timedelta(seconds=60),
            fees=2.50
        )

        slippage = SlippageAnalysis(
            expected_price=150.00,
            actual_avg_price=150.08,
            slippage_bps=5.33,
            slippage_dollars=80.0,
            total_quantity=1000
        )

        shortfall = ImplementationShortfall(
            decision_price=150.00,
            execution_price=150.08,
            end_price=150.15,
            quantity=1000,
            side=ExecutionSide.BUY
        )

        return ExecutionReport(
            metrics=metrics,
            slippage=slippage,
            shortfall=shortfall
        )

    def test_creation(self, sample_report):
        """Test report creation."""
        assert sample_report.metrics.symbol == "AAPL"

    def test_generate_summary(self, sample_report):
        """Test summary generation."""
        summary = sample_report.generate_summary()

        assert 'trade_summary' in summary
        assert 'execution_quality' in summary
        assert 'slippage' in summary
        assert 'implementation_shortfall' in summary

        assert summary['trade_summary']['symbol'] == "AAPL"

    def test_get_text_summary(self, sample_report):
        """Test text summary generation."""
        text = sample_report.get_text_summary()

        assert "AAPL" in text
        assert "BUY" in text
        assert "VWAP" in text
        assert "bps" in text

    def test_with_market_impact(self, sample_report):
        """Test report with market impact."""
        sample_report.market_impact = {
            'realized_impact_bps': 5.0,
            'temporary_impact_bps': 3.0,
            'permanent_impact_bps': 2.0
        }

        summary = sample_report.generate_summary()
        assert 'market_impact' in summary


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for execution analysis."""

    def test_full_analysis_workflow(
        self, buy_trade, buy_fills, market_prices, market_volumes
    ):
        """Test complete analysis workflow."""
        analyzer = TransactionCostAnalyzer()

        # 1. Analyze execution
        metrics = analyzer.analyze_execution(
            buy_trade, buy_fills, market_prices, market_volumes
        )
        assert metrics.total_fills > 0

        # 2. Analyze slippage
        slippage = analyzer.analyze_slippage(buy_fills, buy_trade.decision_price)
        assert slippage.total_quantity > 0

        # 3. Calculate implementation shortfall
        end_price = float(market_prices.iloc[-1])
        shortfall = analyzer.calculate_implementation_shortfall(
            buy_trade, buy_fills, end_price
        )
        assert shortfall.quantity > 0

        # 4. Measure market impact
        impact_model = MarketImpactModel(daily_volume=1_000_000)
        impact = impact_model.measure_realized_impact(
            buy_fills,
            pre_trade_price=float(market_prices.iloc[0]),
            post_trade_price=end_price
        )
        assert 'realized_impact_bps' in impact

        # 5. Generate report
        report = ExecutionReport(
            metrics=metrics,
            slippage=slippage,
            shortfall=shortfall,
            market_impact=impact
        )
        summary = report.generate_summary()
        assert 'market_impact' in summary

    def test_sell_side_analysis(
        self, sell_trade, sell_fills, market_prices, market_volumes
    ):
        """Test analysis for sell orders."""
        analyzer = TransactionCostAnalyzer()

        metrics = analyzer.analyze_execution(
            sell_trade, sell_fills, market_prices, market_volumes
        )

        assert metrics.side == ExecutionSide.SELL
        # For sells, slippage sign is reversed
        slippage = analyzer.analyze_slippage(sell_fills, sell_trade.decision_price)
        # Sold below decision price = unfavorable
        assert not slippage.is_favorable(ExecutionSide.SELL)

    def test_benchmark_comparison(
        self, buy_fills, market_prices, market_volumes, sample_timestamp
    ):
        """Test benchmark comparisons."""
        vwap_calc = VWAPCalculator()
        twap_calc = TWAPCalculator()

        exec_start = sample_timestamp + timedelta(seconds=10)
        exec_end = sample_timestamp + timedelta(seconds=60)

        # Calculate benchmarks
        vwap = vwap_calc.calculate(market_prices, market_volumes, exec_start, exec_end)
        twap = twap_calc.calculate(market_prices, exec_start, exec_end)

        # Compare execution
        vwap_comparison = vwap_calc.compare_to_benchmark(buy_fills, vwap)
        twap_comparison = twap_calc.compare_to_benchmark(buy_fills, twap)

        assert 'outperformed' in vwap_comparison
        assert 'outperformed' in twap_comparison


class TestModuleImports:
    """Test module imports."""

    def test_all_imports(self):
        """Test all exports from module."""
        from src.execution_analysis import (
            ExecutionSide,
            ExecutionBenchmark,
            Trade,
            ExecutionFill,
            SlippageAnalysis,
            MarketImpactModel,
            VWAPCalculator,
            TWAPCalculator,
            ImplementationShortfall,
            ExecutionQualityMetrics,
            TransactionCostAnalyzer,
            ExecutionReport,
        )

        assert ExecutionSide is not None
        assert Trade is not None
        assert TransactionCostAnalyzer is not None
        assert ExecutionReport is not None
