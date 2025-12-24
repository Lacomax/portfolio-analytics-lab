"""
Tests for Execution Analyzer
============================
Comprehensive tests for trade execution analysis.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta, time

from src.execution.analyzer import (
    ExecutionAnalyzer,
    ExecutionRecord,
    ExecutionStats,
    SlippageReport,
    OrderType,
    OrderSide,
    FillStatus
)


@pytest.fixture
def analyzer():
    return ExecutionAnalyzer()


@pytest.fixture
def sample_execution():
    return ExecutionRecord(
        execution_id="EXE001",
        symbol="AAPL",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=100,
        expected_price=150.00,
        filled_price=150.05,
        filled_quantity=100,
        timestamp=datetime.now(),
        commission=1.00
    )


@pytest.fixture
def populated_analyzer():
    analyzer = ExecutionAnalyzer()

    base_time = datetime.now().replace(hour=10, minute=0)

    # Add various executions
    executions = [
        ("EXE001", "AAPL", "buy", "market", 100, 150.00, 150.05, 100, base_time),
        ("EXE002", "AAPL", "sell", "market", 100, 155.00, 154.95, 100, base_time + timedelta(hours=1)),
        ("EXE003", "AAPL", "buy", "limit", 50, 148.00, 148.00, 50, base_time + timedelta(hours=2)),
        ("EXE004", "MSFT", "buy", "market", 200, 300.00, 300.15, 200, base_time + timedelta(hours=3)),
        ("EXE005", "AAPL", "buy", "market", 1500, 152.00, 152.20, 1500, base_time + timedelta(hours=4)),
    ]

    for exe in executions:
        analyzer.add_execution(
            execution_id=exe[0],
            symbol=exe[1],
            side=exe[2],
            order_type=exe[3],
            quantity=exe[4],
            expected_price=exe[5],
            filled_price=exe[6],
            filled_quantity=exe[7],
            timestamp=exe[8],
            commission=1.00
        )

    return analyzer


class TestOrderType:
    """Tests for OrderType enum"""

    def test_all_types_exist(self):
        assert OrderType.MARKET.value == "market"
        assert OrderType.LIMIT.value == "limit"
        assert OrderType.STOP.value == "stop"
        assert OrderType.STOP_LIMIT.value == "stop_limit"


class TestOrderSide:
    """Tests for OrderSide enum"""

    def test_sides_exist(self):
        assert OrderSide.BUY.value == "buy"
        assert OrderSide.SELL.value == "sell"


class TestFillStatus:
    """Tests for FillStatus enum"""

    def test_statuses_exist(self):
        assert FillStatus.FILLED.value == "filled"
        assert FillStatus.PARTIAL.value == "partial"
        assert FillStatus.REJECTED.value == "rejected"
        assert FillStatus.CANCELLED.value == "cancelled"


class TestExecutionRecord:
    """Tests for ExecutionRecord"""

    def test_creation(self, sample_execution):
        assert sample_execution.execution_id == "EXE001"
        assert sample_execution.symbol == "AAPL"
        assert sample_execution.side == OrderSide.BUY

    def test_slippage_buy_positive(self):
        """Buy with higher fill price = positive slippage"""
        record = ExecutionRecord(
            execution_id="EXE001",
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=100,
            expected_price=150.00,
            filled_price=150.10,
            filled_quantity=100,
            timestamp=datetime.now()
        )
        assert record.slippage == pytest.approx(0.10, abs=0.001)
        assert record.slippage > 0

    def test_slippage_buy_negative(self):
        """Buy with lower fill price = negative slippage (favorable)"""
        record = ExecutionRecord(
            execution_id="EXE001",
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=100,
            expected_price=150.00,
            filled_price=149.90,
            filled_quantity=100,
            timestamp=datetime.now()
        )
        assert record.slippage == pytest.approx(-0.10, abs=0.001)

    def test_slippage_sell_positive(self):
        """Sell with lower fill price = positive slippage"""
        record = ExecutionRecord(
            execution_id="EXE001",
            symbol="AAPL",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=100,
            expected_price=150.00,
            filled_price=149.90,
            filled_quantity=100,
            timestamp=datetime.now()
        )
        assert record.slippage == pytest.approx(0.10, abs=0.001)

    def test_slippage_pct(self, sample_execution):
        """Slippage percentage calculation"""
        # Slippage = 0.05, expected = 150
        expected_pct = (0.05 / 150.00) * 100
        assert abs(sample_execution.slippage_pct - expected_pct) < 0.001

    def test_slippage_bps(self, sample_execution):
        """Slippage in basis points"""
        assert sample_execution.slippage_bps == sample_execution.slippage_pct * 100

    def test_fill_rate_complete(self, sample_execution):
        """Full fill rate"""
        assert sample_execution.fill_rate == 1.0
        assert sample_execution.is_complete_fill is True

    def test_fill_rate_partial(self):
        """Partial fill rate"""
        record = ExecutionRecord(
            execution_id="EXE001",
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=100,
            expected_price=150.00,
            filled_price=150.00,
            filled_quantity=50,
            timestamp=datetime.now(),
            fill_status=FillStatus.PARTIAL
        )
        assert record.fill_rate == 0.5
        assert record.is_complete_fill is False

    def test_execution_value(self, sample_execution):
        """Execution value calculation"""
        # 100 shares * $150.05
        assert sample_execution.execution_value == pytest.approx(15005.00, abs=0.01)

    def test_total_cost(self, sample_execution):
        """Total cost calculation"""
        # |0.05 * 100| + 1.00 commission
        assert sample_execution.total_cost == pytest.approx(6.00, abs=0.01)

    def test_latency(self):
        """Latency calculation"""
        order_time = datetime.now()
        exec_time = order_time + timedelta(milliseconds=50)

        record = ExecutionRecord(
            execution_id="EXE001",
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=100,
            expected_price=150.00,
            filled_price=150.05,
            filled_quantity=100,
            timestamp=exec_time,
            order_time=order_time
        )
        assert record.latency_ms is not None
        assert abs(record.latency_ms - 50) < 1

    def test_to_dict(self, sample_execution):
        """Convert to dictionary"""
        d = sample_execution.to_dict()

        assert d["execution_id"] == "EXE001"
        assert d["symbol"] == "AAPL"
        assert "slippage" in d
        assert "slippage_bps" in d


class TestExecutionStats:
    """Tests for ExecutionStats"""

    def test_to_dict(self):
        stats = ExecutionStats(
            total_executions=10,
            total_volume=1000,
            avg_slippage=0.02,
            avg_fill_rate=0.95
        )
        d = stats.to_dict()

        assert d["total_executions"] == 10
        assert d["total_volume"] == 1000


class TestSlippageReport:
    """Tests for SlippageReport"""

    def test_to_dict(self):
        report = SlippageReport(
            symbol="AAPL",
            period_start=datetime.now() - timedelta(days=7),
            period_end=datetime.now(),
            total_executions=50,
            buy_slippage_avg=0.02,
            sell_slippage_avg=0.01
        )
        d = report.to_dict()

        assert d["symbol"] == "AAPL"
        assert "by_side" in d
        assert "by_order_type" in d


class TestExecutionAnalyzer:
    """Tests for ExecutionAnalyzer"""

    def test_initialization(self, analyzer):
        assert len(analyzer.executions) == 0

    def test_add_execution(self, analyzer):
        record = analyzer.add_execution(
            execution_id="EXE001",
            symbol="AAPL",
            side="buy",
            order_type="market",
            quantity=100,
            expected_price=150.00,
            filled_price=150.05,
            filled_quantity=100,
            timestamp=datetime.now()
        )

        assert record.symbol == "AAPL"
        assert len(analyzer.executions) == 1

    def test_get_executions_all(self, populated_analyzer):
        execs = populated_analyzer.get_executions()
        assert len(execs) == 5

    def test_get_executions_by_symbol(self, populated_analyzer):
        execs = populated_analyzer.get_executions(symbol="AAPL")
        assert len(execs) == 4

    def test_get_executions_by_side(self, populated_analyzer):
        execs = populated_analyzer.get_executions(side="buy")
        assert len(execs) == 4


class TestExecutionAnalyzerStats:
    """Tests for statistics calculation"""

    def test_calculate_stats(self, populated_analyzer):
        stats = populated_analyzer.calculate_stats()

        assert stats.total_executions == 5
        assert stats.total_volume > 0
        assert stats.avg_slippage_bps is not None

    def test_calculate_stats_empty(self, analyzer):
        stats = analyzer.calculate_stats()
        assert stats.total_executions == 0

    def test_slippage_metrics(self, populated_analyzer):
        stats = populated_analyzer.calculate_stats()

        assert stats.avg_slippage is not None
        assert stats.max_slippage >= stats.avg_slippage
        assert stats.min_slippage <= stats.avg_slippage

    def test_fill_metrics(self, populated_analyzer):
        stats = populated_analyzer.calculate_stats()

        assert stats.avg_fill_rate == 1.0  # All complete fills
        assert stats.complete_fills == 5

    def test_cost_metrics(self, populated_analyzer):
        stats = populated_analyzer.calculate_stats()

        assert stats.total_commission == 5.0  # 5 executions * $1
        assert stats.total_cost > 0


class TestSlippageReportGeneration:
    """Tests for slippage report"""

    def test_slippage_report(self, populated_analyzer):
        report = populated_analyzer.slippage_report("AAPL")

        assert report.symbol == "AAPL"
        assert report.total_executions == 4

    def test_slippage_report_empty(self, analyzer):
        report = analyzer.slippage_report("AAPL")
        assert report.total_executions == 0

    def test_slippage_by_side(self, populated_analyzer):
        report = populated_analyzer.slippage_report("AAPL")

        # Should have values for buy and sell
        assert report.buy_slippage_avg is not None
        assert report.sell_slippage_avg is not None

    def test_slippage_by_order_type(self, populated_analyzer):
        report = populated_analyzer.slippage_report("AAPL")

        # Market orders should have slippage
        assert report.market_order_slippage is not None


class TestVWAPAnalysis:
    """Tests for VWAP analysis"""

    def test_vwap_analysis(self, populated_analyzer):
        execs = populated_analyzer.get_executions(symbol="AAPL")
        result = populated_analyzer.vwap_analysis(execs, vwap_price=150.50)

        assert "vwap_price" in result
        assert "avg_execution_price" in result
        assert "vwap_deviation" in result
        assert "beat_rate" in result

    def test_vwap_analysis_empty(self, analyzer):
        result = analyzer.vwap_analysis([], vwap_price=150.00)
        assert "error" in result


class TestMarketImpact:
    """Tests for market impact estimation"""

    def test_market_impact_estimate(self, populated_analyzer):
        execs = populated_analyzer.get_executions(symbol="AAPL")
        result = populated_analyzer.market_impact_estimate(execs, avg_daily_volume=1000000)

        assert "pct_of_adv" in result
        assert "estimated_impact_bps" in result
        assert "participation_rate_category" in result

    def test_market_impact_empty(self, analyzer):
        result = analyzer.market_impact_estimate([], avg_daily_volume=1000000)
        assert "error" in result

    def test_participation_categorization(self, analyzer):
        assert analyzer._categorize_participation(0.5) == "minimal"
        assert analyzer._categorize_participation(3.0) == "low"
        assert analyzer._categorize_participation(7.0) == "moderate"
        assert analyzer._categorize_participation(15.0) == "high"
        assert analyzer._categorize_participation(25.0) == "very_high"


class TestBestExecutionTimes:
    """Tests for best execution time analysis"""

    def test_best_execution_times(self, populated_analyzer):
        result = populated_analyzer.best_execution_times("AAPL")

        assert "best_hour" in result
        assert "worst_hour" in result
        assert "hourly_slippage_bps" in result

    def test_best_execution_times_empty(self, analyzer):
        result = analyzer.best_execution_times()
        assert "error" in result


class TestFillQualityAnalysis:
    """Tests for fill quality analysis"""

    def test_fill_quality_analysis(self, populated_analyzer):
        result = populated_analyzer.fill_quality_analysis()

        assert "total_executions" in result
        assert "overall_fill_rate" in result
        assert "by_order_type" in result

    def test_fill_quality_empty(self, analyzer):
        result = analyzer.fill_quality_analysis()
        assert "error" in result


class TestSummary:
    """Tests for summary generation"""

    def test_summary(self, populated_analyzer):
        summary = populated_analyzer.summary()

        assert summary["total_executions"] == 5
        assert "avg_slippage_bps" in summary
        assert "total_cost" in summary
        assert "symbols_traded" in summary


class TestClear:
    """Tests for clearing executions"""

    def test_clear(self, populated_analyzer):
        assert len(populated_analyzer.executions) == 5
        populated_analyzer.clear()
        assert len(populated_analyzer.executions) == 0


class TestEdgeCases:
    """Edge case tests"""

    def test_zero_quantity(self, analyzer):
        record = analyzer.add_execution(
            execution_id="EXE001",
            symbol="AAPL",
            side="buy",
            order_type="market",
            quantity=0,
            expected_price=150.00,
            filled_price=150.00,
            filled_quantity=0,
            timestamp=datetime.now()
        )
        assert record.fill_rate == 0.0

    def test_zero_expected_price(self, analyzer):
        record = analyzer.add_execution(
            execution_id="EXE001",
            symbol="AAPL",
            side="buy",
            order_type="market",
            quantity=100,
            expected_price=0,
            filled_price=150.00,
            filled_quantity=100,
            timestamp=datetime.now()
        )
        assert record.slippage_pct == 0.0

    def test_rejected_order(self, analyzer):
        record = analyzer.add_execution(
            execution_id="EXE001",
            symbol="AAPL",
            side="buy",
            order_type="market",
            quantity=100,
            expected_price=150.00,
            filled_price=0,
            filled_quantity=0,
            timestamp=datetime.now(),
            fill_status="rejected"
        )
        assert record.fill_status == FillStatus.REJECTED
        assert record.fill_rate == 0.0


class TestIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        analyzer = ExecutionAnalyzer()

        base_time = datetime.now().replace(hour=10, minute=0)

        # Simulate a trading day
        for i in range(20):
            side = "buy" if i % 2 == 0 else "sell"
            order_type = "market" if i % 3 == 0 else "limit"
            qty = 100 + (i * 10)
            expected = 150.00 + (i * 0.1)
            slippage = 0.02 if order_type == "market" else 0.01
            filled = expected + slippage if side == "buy" else expected - slippage

            analyzer.add_execution(
                execution_id=f"EXE{i:03d}",
                symbol="AAPL",
                side=side,
                order_type=order_type,
                quantity=qty,
                expected_price=expected,
                filled_price=filled,
                filled_quantity=qty,
                timestamp=base_time + timedelta(minutes=i*30),
                commission=1.00
            )

        # Calculate stats
        stats = analyzer.calculate_stats()
        assert stats.total_executions == 20

        # Generate reports
        report = analyzer.slippage_report("AAPL")
        assert report.total_executions == 20

        # Summary
        summary = analyzer.summary()
        assert summary["total_executions"] == 20

    def test_multi_symbol_analysis(self):
        analyzer = ExecutionAnalyzer()

        symbols = ["AAPL", "MSFT", "GOOGL"]
        base_time = datetime.now()

        for i, symbol in enumerate(symbols):
            for j in range(5):
                analyzer.add_execution(
                    execution_id=f"EXE{i}{j}",
                    symbol=symbol,
                    side="buy",
                    order_type="market",
                    quantity=100,
                    expected_price=100.00 + i * 50,
                    filled_price=100.05 + i * 50,
                    filled_quantity=100,
                    timestamp=base_time + timedelta(minutes=j*10)
                )

        # Should have 15 executions
        assert len(analyzer.executions) == 15

        # Filter by symbol
        aapl = analyzer.get_executions(symbol="AAPL")
        assert len(aapl) == 5

        # Summary shows 3 symbols
        summary = analyzer.summary()
        assert summary["symbols_traded"] == 3
