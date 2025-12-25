"""
Tests for Reporting Engine module.
"""

import pytest
import numpy as np
import json
from datetime import datetime, timedelta
from typing import List, Dict

from src.reports import (
    ReportingEngine,
    Report,
    ReportSection,
    ReportFormat,
    PerformanceReport,
    TradeReport,
    RiskReport,
    ReportConfig,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def engine():
    """Create default reporting engine."""
    return ReportingEngine()


@pytest.fixture
def configured_engine():
    """Create configured reporting engine."""
    config = ReportConfig(
        default_format=ReportFormat.MARKDOWN,
        include_charts=True,
        decimal_places=4,
        currency="USD",
    )
    return ReportingEngine(config=config)


@pytest.fixture
def sample_equity_curve():
    """Create sample equity curve."""
    np.random.seed(42)
    equity = [100000]
    for _ in range(252):
        change = np.random.normal(0.0004, 0.015)
        equity.append(equity[-1] * (1 + change))
    return equity


@pytest.fixture
def sample_trades():
    """Create sample trades."""
    trades = []
    for i in range(50):
        pnl = np.random.normal(100, 500)
        trades.append({
            "trade_id": i + 1,
            "symbol": np.random.choice(["AAPL", "GOOGL", "MSFT"]),
            "side": np.random.choice(["buy", "sell"]),
            "quantity": 100,
            "entry_price": 150.0,
            "exit_price": 150.0 + pnl / 100,
            "entry_time": datetime(2024, 1, 1) + timedelta(days=i),
            "exit_time": datetime(2024, 1, 1) + timedelta(days=i + 3),
            "pnl": pnl,
            "pnl_pct": pnl / 15000,
            "holding_bars": np.random.randint(1, 20),
        })
    return trades


@pytest.fixture
def sample_positions():
    """Create sample positions."""
    return [
        {"symbol": "AAPL", "value": 25000, "sector": "Technology"},
        {"symbol": "GOOGL", "value": 20000, "sector": "Technology"},
        {"symbol": "JPM", "value": 15000, "sector": "Financial"},
        {"symbol": "XOM", "value": 10000, "sector": "Energy"},
    ]


# =============================================================================
# ReportSection Tests
# =============================================================================


class TestReportSection:
    """Tests for ReportSection class."""

    def test_create_section(self):
        """Test creating a section."""
        section = ReportSection(
            title="Performance",
            content={"total_return": 0.15},
        )

        assert section.title == "Performance"
        assert section.content["total_return"] == 0.15

    def test_section_with_subsections(self):
        """Test section with subsections."""
        subsection = ReportSection(
            title="Monthly Returns",
            content={"jan": 0.05, "feb": 0.03},
        )
        section = ReportSection(
            title="Returns",
            content={"total": 0.15},
            subsections=[subsection],
        )

        assert len(section.subsections) == 1

    def test_section_to_dict(self):
        """Test converting to dictionary."""
        section = ReportSection(
            title="Test",
            content={"key": "value"},
        )

        d = section.to_dict()
        assert d["title"] == "Test"
        assert d["content"]["key"] == "value"


# =============================================================================
# Report Tests
# =============================================================================


class TestReport:
    """Tests for Report class."""

    def test_create_report(self):
        """Test creating a report."""
        report = Report(
            title="Monthly Report",
            report_type="performance",
        )

        assert report.title == "Monthly Report"
        assert report.report_type == "performance"

    def test_report_with_period(self):
        """Test report with period."""
        report = Report(
            title="Q1 Report",
            report_type="quarterly",
            period_start=datetime(2024, 1, 1),
            period_end=datetime(2024, 3, 31),
        )

        assert report.period_start == datetime(2024, 1, 1)
        assert report.period_end == datetime(2024, 3, 31)

    def test_add_section(self):
        """Test adding sections."""
        report = Report(title="Test", report_type="test")

        report.add_section(ReportSection(title="Section 1", content={}, order=2))
        report.add_section(ReportSection(title="Section 2", content={}, order=1))

        # Should be sorted by order
        assert report.sections[0].title == "Section 2"
        assert report.sections[1].title == "Section 1"

    def test_report_to_dict(self):
        """Test converting to dictionary."""
        report = Report(
            title="Test Report",
            report_type="test",
            period_start=datetime(2024, 1, 1),
            period_end=datetime(2024, 12, 31),
        )
        report.add_section(ReportSection(title="Summary", content={"key": "value"}))

        d = report.to_dict()
        assert d["title"] == "Test Report"
        assert len(d["sections"]) == 1


# =============================================================================
# PerformanceReport Tests
# =============================================================================


class TestPerformanceReport:
    """Tests for PerformanceReport class."""

    def test_create_performance_report(self):
        """Test creating performance report."""
        report = PerformanceReport(
            total_return=15000,
            total_return_pct=0.15,
            annualized_return=0.18,
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            calmar_ratio=3.0,
            max_drawdown=-5000,
            max_drawdown_pct=-0.05,
            volatility=0.15,
            win_rate=0.55,
            profit_factor=1.8,
            avg_trade_return=300,
            best_month=0.08,
            worst_month=-0.03,
            positive_months=8,
            negative_months=4,
        )

        assert report.sharpe_ratio == 1.5
        assert report.win_rate == 0.55

    def test_performance_report_to_dict(self):
        """Test converting to dictionary."""
        report = PerformanceReport(
            total_return=10000,
            total_return_pct=0.10,
            annualized_return=0.12,
            sharpe_ratio=1.2,
            sortino_ratio=1.5,
            calmar_ratio=2.0,
            max_drawdown=-3000,
            max_drawdown_pct=-0.03,
            volatility=0.12,
            win_rate=0.52,
            profit_factor=1.5,
            avg_trade_return=200,
            best_month=0.05,
            worst_month=-0.02,
            positive_months=7,
            negative_months=5,
        )

        d = report.to_dict()
        assert "returns" in d
        assert "risk_adjusted" in d
        assert "risk" in d


# =============================================================================
# TradeReport Tests
# =============================================================================


class TestTradeReport:
    """Tests for TradeReport class."""

    def test_create_trade_report(self):
        """Test creating trade report."""
        report = TradeReport(
            num_trades=100,
            winning_trades=55,
            losing_trades=45,
            avg_win=500,
            avg_loss=-300,
            largest_win=2000,
            largest_loss=-1500,
            avg_holding_time=5.5,
            avg_bars_held=5.5,
            trades_by_symbol={"AAPL": 40, "GOOGL": 30, "MSFT": 30},
            trades_by_side={"buy": 60, "sell": 40},
            trades_by_month={"2024-01": 25, "2024-02": 25, "2024-03": 25, "2024-04": 25},
            win_streak=5,
            loss_streak=3,
        )

        assert report.num_trades == 100
        assert report.win_streak == 5

    def test_trade_report_to_dict(self):
        """Test converting to dictionary."""
        report = TradeReport(
            num_trades=50,
            winning_trades=30,
            losing_trades=20,
            avg_win=400,
            avg_loss=-250,
            largest_win=1500,
            largest_loss=-1000,
            avg_holding_time=4.0,
            avg_bars_held=4.0,
            trades_by_symbol={"AAPL": 25, "GOOGL": 25},
            trades_by_side={"buy": 30, "sell": 20},
            trades_by_month={},
            win_streak=4,
            loss_streak=2,
        )

        d = report.to_dict()
        assert d["overview"]["num_trades"] == 50
        assert d["overview"]["win_rate"] == 0.6


# =============================================================================
# RiskReport Tests
# =============================================================================


class TestRiskReport:
    """Tests for RiskReport class."""

    def test_create_risk_report(self):
        """Test creating risk report."""
        report = RiskReport(
            current_var=-0.02,
            current_cvar=-0.03,
            beta=1.1,
            correlation_to_benchmark=0.85,
            max_position_size=0.25,
            avg_position_size=0.10,
            concentration=0.15,
            sector_exposure={"Technology": 0.40, "Financial": 0.30, "Energy": 0.30},
            drawdown_periods=[{"start": 10, "end": 20, "max_drawdown": -0.05}],
            risk_per_trade=0.01,
        )

        assert report.beta == 1.1
        assert report.concentration == 0.15

    def test_risk_report_to_dict(self):
        """Test converting to dictionary."""
        report = RiskReport(
            current_var=-0.015,
            current_cvar=-0.025,
            beta=0.9,
            correlation_to_benchmark=0.75,
            max_position_size=0.20,
            avg_position_size=0.08,
            concentration=0.12,
            sector_exposure={"Technology": 0.50},
            drawdown_periods=[],
            risk_per_trade=0.008,
        )

        d = report.to_dict()
        assert "var_analysis" in d
        assert "market_risk" in d


# =============================================================================
# ReportConfig Tests
# =============================================================================


class TestReportConfig:
    """Tests for ReportConfig class."""

    def test_default_config(self):
        """Test default configuration."""
        config = ReportConfig()

        assert config.default_format == ReportFormat.JSON
        assert config.include_charts == True

    def test_custom_config(self):
        """Test custom configuration."""
        config = ReportConfig(
            default_format=ReportFormat.MARKDOWN,
            include_charts=False,
            decimal_places=2,
            currency="EUR",
        )

        assert config.default_format == ReportFormat.MARKDOWN
        assert config.currency == "EUR"


# =============================================================================
# Performance Report Generation Tests
# =============================================================================


class TestPerformanceReportGeneration:
    """Tests for generating performance reports."""

    def test_generate_performance_report(self, engine, sample_equity_curve, sample_trades):
        """Test generating performance report."""
        report = engine.generate_performance_report(
            sample_equity_curve,
            sample_trades,
        )

        assert isinstance(report, PerformanceReport)
        assert report.total_return != 0
        assert 0 <= report.win_rate <= 1

    def test_performance_report_with_empty_equity(self, engine):
        """Test with empty equity curve."""
        report = engine.generate_performance_report([], [])

        assert report.total_return == 0
        assert report.sharpe_ratio == 0

    def test_performance_report_with_short_equity(self, engine, sample_trades):
        """Test with short equity curve."""
        equity = [100000, 101000]

        report = engine.generate_performance_report(equity, sample_trades)

        assert report is not None
        assert report.total_return == 1000

    def test_performance_report_metrics(self, engine, sample_equity_curve, sample_trades):
        """Test that all metrics are calculated."""
        report = engine.generate_performance_report(
            sample_equity_curve,
            sample_trades,
        )

        # Check key metrics exist and are reasonable
        assert not np.isnan(report.sharpe_ratio)
        assert not np.isnan(report.sortino_ratio)
        assert report.max_drawdown <= 0
        assert report.volatility >= 0


# =============================================================================
# Trade Report Generation Tests
# =============================================================================


class TestTradeReportGeneration:
    """Tests for generating trade reports."""

    def test_generate_trade_report(self, engine, sample_trades):
        """Test generating trade report."""
        report = engine.generate_trade_report(sample_trades)

        assert isinstance(report, TradeReport)
        assert report.num_trades == len(sample_trades)

    def test_trade_report_empty(self, engine):
        """Test with no trades."""
        report = engine.generate_trade_report([])

        assert report.num_trades == 0
        assert report.avg_win == 0

    def test_trade_report_breakdown(self, engine, sample_trades):
        """Test trade breakdown by symbol."""
        report = engine.generate_trade_report(sample_trades)

        assert len(report.trades_by_symbol) > 0
        assert sum(report.trades_by_symbol.values()) == report.num_trades

    def test_trade_report_streaks(self, engine):
        """Test streak calculation."""
        trades = [
            {"pnl": 100},
            {"pnl": 200},
            {"pnl": 150},
            {"pnl": -50},
            {"pnl": -100},
            {"pnl": 75},
        ]

        report = engine.generate_trade_report(trades)

        assert report.win_streak == 3
        assert report.loss_streak == 2


# =============================================================================
# Risk Report Generation Tests
# =============================================================================


class TestRiskReportGeneration:
    """Tests for generating risk reports."""

    def test_generate_risk_report(self, engine, sample_positions):
        """Test generating risk report."""
        returns = list(np.random.normal(0.001, 0.02, 252))

        report = engine.generate_risk_report(
            returns,
            sample_positions,
        )

        assert isinstance(report, RiskReport)
        assert report.current_var < 0

    def test_risk_report_empty(self, engine):
        """Test with no returns."""
        report = engine.generate_risk_report([], [])

        assert report.current_var == 0

    def test_risk_report_with_benchmark(self, engine, sample_positions):
        """Test with benchmark returns."""
        returns = list(np.random.normal(0.001, 0.02, 100))
        benchmark = list(np.random.normal(0.0008, 0.015, 100))

        report = engine.generate_risk_report(
            returns,
            sample_positions,
            benchmark_returns=benchmark,
        )

        assert report.beta != 0
        assert -1 <= report.correlation_to_benchmark <= 1

    def test_risk_report_concentration(self, engine):
        """Test concentration calculation."""
        positions = [
            {"symbol": "AAPL", "value": 50000, "sector": "Tech"},
            {"symbol": "GOOGL", "value": 50000, "sector": "Tech"},
        ]

        returns = list(np.random.normal(0.001, 0.02, 100))

        report = engine.generate_risk_report(returns, positions)

        # Equal weights should have concentration of 0.5
        assert report.concentration == 0.5


# =============================================================================
# Full Report Generation Tests
# =============================================================================


class TestFullReportGeneration:
    """Tests for generating full reports."""

    def test_create_full_report(self, engine, sample_equity_curve, sample_trades, sample_positions):
        """Test creating full report."""
        report = engine.create_full_report(
            title="Q1 2024 Report",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
            positions=sample_positions,
            period_start=datetime(2024, 1, 1),
            period_end=datetime(2024, 3, 31),
        )

        assert isinstance(report, Report)
        assert len(report.sections) >= 3

    def test_full_report_sections(self, engine, sample_equity_curve, sample_trades):
        """Test full report has expected sections."""
        report = engine.create_full_report(
            title="Test Report",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        section_titles = [s.title for s in report.sections]
        assert "Performance Summary" in section_titles
        assert "Trade Analysis" in section_titles
        assert "Risk Analysis" in section_titles


# =============================================================================
# Report Formatting Tests
# =============================================================================


class TestReportFormatting:
    """Tests for report formatting."""

    def test_format_json(self, engine, sample_equity_curve, sample_trades):
        """Test JSON formatting."""
        report = engine.create_full_report(
            title="Test",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        output = engine.format_report(report, ReportFormat.JSON)

        # Should be valid JSON
        parsed = json.loads(output)
        assert parsed["title"] == "Test"

    def test_format_markdown(self, engine, sample_equity_curve, sample_trades):
        """Test Markdown formatting."""
        report = engine.create_full_report(
            title="Test Report",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        output = engine.format_report(report, ReportFormat.MARKDOWN)

        assert "# Test Report" in output
        assert "## Performance Summary" in output

    def test_format_text(self, engine, sample_equity_curve, sample_trades):
        """Test text formatting."""
        report = engine.create_full_report(
            title="Test Report",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        output = engine.format_report(report, ReportFormat.TEXT)

        assert "Test Report" in output
        assert "=" in output  # Header separator

    def test_format_html(self, engine, sample_equity_curve, sample_trades):
        """Test HTML formatting."""
        report = engine.create_full_report(
            title="Test Report",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        output = engine.format_report(report, ReportFormat.HTML)

        assert "<!DOCTYPE html>" in output
        assert "<title>Test Report</title>" in output
        assert "</html>" in output

    def test_format_csv(self, engine, sample_equity_curve, sample_trades):
        """Test CSV formatting."""
        report = engine.create_full_report(
            title="Test",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        output = engine.format_report(report, ReportFormat.CSV)

        lines = output.split("\n")
        assert len(lines) > 1
        assert "Section" in lines[0]

    def test_default_format(self, configured_engine, sample_equity_curve, sample_trades):
        """Test using default format from config."""
        report = configured_engine.create_full_report(
            title="Test",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        output = configured_engine.format_report(report)

        # Default is Markdown for configured engine
        assert "# Test" in output


# =============================================================================
# Custom Section Tests
# =============================================================================


class TestCustomSections:
    """Tests for custom sections."""

    def test_register_custom_section(self, engine):
        """Test registering custom section."""
        def my_section(equity, trades, returns, positions):
            return {"custom_metric": 42}

        engine.register_custom_section("My Custom Section", my_section)

        assert "My Custom Section" in engine._custom_sections

    def test_unregister_custom_section(self, engine):
        """Test unregistering custom section."""
        def my_section(equity, trades, returns, positions):
            return {}

        engine.register_custom_section("Test", my_section)
        engine.unregister_custom_section("Test")

        assert "Test" not in engine._custom_sections

    def test_custom_section_in_report(self, engine, sample_equity_curve, sample_trades):
        """Test custom section appears in report."""
        def my_section(equity, trades, returns, positions):
            return {"special_value": 123}

        engine.register_custom_section("Special Section", my_section)

        report = engine.create_full_report(
            title="Test",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        section_titles = [s.title for s in report.sections]
        assert "Special Section" in section_titles

    def test_custom_section_error_handled(self, engine, sample_equity_curve, sample_trades):
        """Test that custom section errors are handled."""
        def bad_section(equity, trades, returns, positions):
            raise RuntimeError("Custom error")

        engine.register_custom_section("Bad Section", bad_section)

        # Should not raise
        report = engine.create_full_report(
            title="Test",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        assert report is not None


# =============================================================================
# Report History Tests
# =============================================================================


class TestReportHistory:
    """Tests for report history."""

    def test_report_stored_in_history(self, engine, sample_equity_curve, sample_trades):
        """Test that reports are stored in history."""
        engine.create_full_report(
            title="Report 1",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        history = engine.get_report_history()
        assert len(history) == 1

    def test_multiple_reports_in_history(self, engine, sample_equity_curve, sample_trades):
        """Test multiple reports in history."""
        for i in range(5):
            engine.create_full_report(
                title=f"Report {i}",
                equity_curve=sample_equity_curve,
                trades=sample_trades,
            )

        history = engine.get_report_history()
        assert len(history) == 5

    def test_history_limit(self, engine, sample_equity_curve, sample_trades):
        """Test history limit."""
        for i in range(10):
            engine.create_full_report(
                title=f"Report {i}",
                equity_curve=sample_equity_curve,
                trades=sample_trades,
            )

        history = engine.get_report_history(limit=3)
        assert len(history) == 3

    def test_clear_history(self, engine, sample_equity_curve, sample_trades):
        """Test clearing history."""
        engine.create_full_report(
            title="Test",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        engine.clear_history()

        assert len(engine.get_report_history()) == 0


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases."""

    def test_single_equity_point(self, engine):
        """Test with single equity point."""
        report = engine.generate_performance_report([100000], [])

        assert report.total_return == 0

    def test_constant_equity(self, engine):
        """Test with constant equity."""
        equity = [100000] * 100

        report = engine.generate_performance_report(equity, [])

        assert report.total_return == 0
        assert report.volatility == 0

    def test_all_winning_trades(self, engine):
        """Test with all winning trades."""
        trades = [{"pnl": 100 + i} for i in range(20)]

        report = engine.generate_trade_report(trades)

        assert report.winning_trades == 20
        assert report.losing_trades == 0
        assert report.win_streak == 20

    def test_all_losing_trades(self, engine):
        """Test with all losing trades."""
        trades = [{"pnl": -100 - i} for i in range(20)]

        report = engine.generate_trade_report(trades)

        assert report.winning_trades == 0
        assert report.losing_trades == 20
        assert report.loss_streak == 20

    def test_extreme_returns(self, engine):
        """Test with extreme returns."""
        equity = [100000]
        for _ in range(50):
            equity.append(equity[-1] * 1.10)  # 10% daily returns

        report = engine.generate_performance_report(equity, [])

        assert report.annualized_return > 0
        assert not np.isnan(report.sharpe_ratio)


# =============================================================================
# Summary Tests
# =============================================================================


class TestSummary:
    """Tests for engine summary."""

    def test_summary(self, engine):
        """Test getting summary."""
        summary = engine.summary()

        assert "config" in summary
        assert "custom_sections" in summary
        assert "reports_generated" in summary

    def test_summary_after_reports(self, engine, sample_equity_curve, sample_trades):
        """Test summary after generating reports."""
        engine.create_full_report(
            title="Test",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
        )

        summary = engine.summary()

        assert summary["reports_generated"] == 1


# =============================================================================
# Integration Tests
# =============================================================================


class TestIntegration:
    """Integration tests."""

    def test_full_workflow(self, sample_equity_curve, sample_trades, sample_positions):
        """Test complete reporting workflow."""
        # Configure
        config = ReportConfig(
            default_format=ReportFormat.HTML,
            currency="USD",
        )
        engine = ReportingEngine(config=config)

        # Add custom section
        def summary_section(equity, trades, returns, positions):
            return {
                "equity_start": equity[0] if equity else 0,
                "equity_end": equity[-1] if equity else 0,
                "num_trades": len(trades) if trades else 0,
            }

        engine.register_custom_section("Quick Summary", summary_section)

        # Generate report
        report = engine.create_full_report(
            title="Annual Report 2024",
            equity_curve=sample_equity_curve,
            trades=sample_trades,
            positions=sample_positions,
            period_start=datetime(2024, 1, 1),
            period_end=datetime(2024, 12, 31),
        )

        # Format in multiple formats
        html = engine.format_report(report, ReportFormat.HTML)
        json_output = engine.format_report(report, ReportFormat.JSON)
        markdown = engine.format_report(report, ReportFormat.MARKDOWN)

        # Verify
        assert "Annual Report 2024" in html
        assert len(json.loads(json_output)["sections"]) >= 4
        assert "# Annual Report 2024" in markdown

    def test_generate_all_report_types(self, engine, sample_equity_curve, sample_trades, sample_positions):
        """Test generating all report types."""
        returns = [
            (sample_equity_curve[i] - sample_equity_curve[i-1]) / sample_equity_curve[i-1]
            for i in range(1, len(sample_equity_curve))
        ]

        perf = engine.generate_performance_report(sample_equity_curve, sample_trades)
        trade = engine.generate_trade_report(sample_trades)
        risk = engine.generate_risk_report(returns, sample_positions)

        assert isinstance(perf, PerformanceReport)
        assert isinstance(trade, TradeReport)
        assert isinstance(risk, RiskReport)

        # All should convert to dict
        assert perf.to_dict() is not None
        assert trade.to_dict() is not None
        assert risk.to_dict() is not None
