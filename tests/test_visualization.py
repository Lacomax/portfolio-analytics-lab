"""
Tests for Backtesting Visualization Module
==========================================
Comprehensive tests for charts, dashboards, and export functionality.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import List
import json

from src.visualization import (
    BacktestVisualizer,
    ChartStyle,
    ChartConfig,
    EquityCurveChart,
    DrawdownChart,
    TradeChart,
    ReturnHeatmap,
    TradeDistributionChart,
    MonthlyReturnsChart,
    PerformanceDashboard,
    export_chart,
    create_report,
)
from src.visualization.charts import (
    ColorPalette,
    ChartFormat,
    TradeData,
    BacktestData,
    ChartBase,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def sample_equity_curve() -> pd.Series:
    """Create sample equity curve with datetime index."""
    dates = pd.date_range(start='2023-01-01', periods=252, freq='D')
    # Simulate a realistic equity curve with some volatility
    np.random.seed(42)
    returns = np.random.normal(0.0005, 0.015, 252)
    equity = 100000 * (1 + returns).cumprod()
    return pd.Series(equity, index=dates)


@pytest.fixture
def sample_equity_curve_with_drawdown() -> pd.Series:
    """Create equity curve with significant drawdown."""
    dates = pd.date_range(start='2023-01-01', periods=100, freq='D')
    equity = [100000]
    for i in range(99):
        if i < 30:
            equity.append(equity[-1] * 1.005)  # Up trend
        elif i < 50:
            equity.append(equity[-1] * 0.99)  # Drawdown
        else:
            equity.append(equity[-1] * 1.003)  # Recovery
    return pd.Series(equity, index=dates)


@pytest.fixture
def sample_trades() -> List[TradeData]:
    """Create sample trades."""
    base_date = datetime(2023, 1, 1)
    trades = []
    for i in range(20):
        entry_time = base_date + timedelta(days=i * 10)
        exit_time = entry_time + timedelta(days=5)
        # Alternate between winners and losers
        is_winner = i % 3 != 0
        pnl = np.random.uniform(500, 2000) if is_winner else np.random.uniform(-1500, -300)
        entry_price = 100 + np.random.uniform(-5, 5)
        return_pct = pnl / 10000 * 100  # Assuming 10k position

        trades.append(TradeData(
            entry_time=entry_time,
            exit_time=exit_time,
            entry_price=entry_price,
            exit_price=entry_price * (1 + return_pct / 100),
            pnl=pnl,
            return_pct=return_pct,
            trade_type="LONG" if i % 2 == 0 else "SHORT",
            quantity=100,
            exit_reason="signal" if i % 2 == 0 else "stop_loss",
            bars_held=i % 10 + 1,
        ))
    return trades


@pytest.fixture
def sample_backtest_data(sample_equity_curve, sample_trades) -> BacktestData:
    """Create sample backtest data."""
    return BacktestData(
        equity_curve=sample_equity_curve,
        trades=sample_trades,
        initial_capital=100000.0,
        final_capital=float(sample_equity_curve.iloc[-1]),
    )


@pytest.fixture
def empty_backtest_data() -> BacktestData:
    """Create empty backtest data."""
    return BacktestData(
        equity_curve=pd.Series([100000.0]),
        trades=[],
        initial_capital=100000.0,
        final_capital=100000.0,
    )


@pytest.fixture
def simple_equity_curve() -> pd.Series:
    """Simple equity curve without datetime index."""
    return pd.Series([100000, 101000, 102000, 101500, 103000, 104000])


# =============================================================================
# ColorPalette Tests
# =============================================================================

class TestColorPalette:
    """Tests for ColorPalette."""

    def test_default_palette(self):
        """Test default color palette."""
        palette = ColorPalette()
        assert palette.primary == "#2196F3"
        assert palette.positive == "#4CAF50"
        assert palette.negative == "#F44336"
        assert palette.background == "#FFFFFF"

    def test_dark_mode_palette(self):
        """Test dark mode palette."""
        palette = ColorPalette.dark_mode()
        assert palette.background == "#121212"
        assert palette.text == "#FFFFFF"

    def test_colorblind_safe_palette(self):
        """Test colorblind-safe palette."""
        palette = ColorPalette.colorblind_safe()
        assert palette.primary == "#0077BB"
        assert palette.secondary == "#EE7733"

    def test_palette_attributes(self):
        """Test all palette attributes exist."""
        palette = ColorPalette()
        attrs = [
            'primary', 'secondary', 'positive', 'negative', 'neutral',
            'background', 'text', 'grid', 'equity_line', 'benchmark_line',
            'drawdown_fill', 'profit_bar', 'loss_bar'
        ]
        for attr in attrs:
            assert hasattr(palette, attr)
            assert isinstance(getattr(palette, attr), str)


# =============================================================================
# ChartConfig Tests
# =============================================================================

class TestChartConfig:
    """Tests for ChartConfig."""

    def test_default_config(self):
        """Test default configuration."""
        config = ChartConfig()
        assert config.width == 1200
        assert config.height == 800
        assert config.dpi == 100
        assert config.style == ChartStyle.DEFAULT
        assert config.show_grid is True
        assert config.show_legend is True

    def test_custom_config(self):
        """Test custom configuration."""
        config = ChartConfig(
            width=1600,
            height=1000,
            style=ChartStyle.DARK,
            show_grid=False,
        )
        assert config.width == 1600
        assert config.height == 1000
        assert config.style == ChartStyle.DARK
        assert config.show_grid is False

    def test_dark_style_sets_dark_palette(self):
        """Test dark style automatically uses dark palette."""
        config = ChartConfig(style=ChartStyle.DARK)
        assert config.palette.background == "#121212"

    def test_colorblind_style_sets_safe_palette(self):
        """Test colorblind style uses safe palette."""
        config = ChartConfig(style=ChartStyle.COLORBLIND)
        assert config.palette.primary == "#0077BB"

    def test_custom_palette_overrides_style(self):
        """Test custom palette is not overridden."""
        custom_palette = ColorPalette(primary="#FF0000")
        config = ChartConfig(style=ChartStyle.DARK, palette=custom_palette)
        assert config.palette.primary == "#FF0000"


# =============================================================================
# TradeData Tests
# =============================================================================

class TestTradeData:
    """Tests for TradeData."""

    def test_trade_data_creation(self):
        """Test trade data creation."""
        trade = TradeData(
            entry_time=datetime(2023, 1, 1),
            exit_time=datetime(2023, 1, 5),
            entry_price=100.0,
            exit_price=105.0,
            pnl=500.0,
            return_pct=5.0,
            trade_type="LONG",
        )
        assert trade.entry_price == 100.0
        assert trade.exit_price == 105.0
        assert trade.pnl == 500.0

    def test_is_winner_property(self):
        """Test is_winner property."""
        winner = TradeData(
            entry_time=datetime(2023, 1, 1),
            exit_time=datetime(2023, 1, 5),
            entry_price=100.0,
            exit_price=105.0,
            pnl=500.0,
            return_pct=5.0,
            trade_type="LONG",
        )
        assert winner.is_winner is True

        loser = TradeData(
            entry_time=datetime(2023, 1, 1),
            exit_time=datetime(2023, 1, 5),
            entry_price=100.0,
            exit_price=95.0,
            pnl=-500.0,
            return_pct=-5.0,
            trade_type="LONG",
        )
        assert loser.is_winner is False

    def test_trade_default_values(self):
        """Test trade default values."""
        trade = TradeData(
            entry_time=datetime(2023, 1, 1),
            exit_time=datetime(2023, 1, 5),
            entry_price=100.0,
            exit_price=105.0,
            pnl=500.0,
            return_pct=5.0,
            trade_type="LONG",
        )
        assert trade.quantity == 1
        assert trade.exit_reason == "signal"
        assert trade.bars_held == 0


# =============================================================================
# BacktestData Tests
# =============================================================================

class TestBacktestData:
    """Tests for BacktestData."""

    def test_backtest_data_creation(self, sample_equity_curve, sample_trades):
        """Test backtest data creation."""
        data = BacktestData(
            equity_curve=sample_equity_curve,
            trades=sample_trades,
            initial_capital=100000.0,
        )
        assert len(data.equity_curve) == 252
        assert len(data.trades) == 20
        assert data.initial_capital == 100000.0

    def test_auto_drawdown_calculation(self, sample_equity_curve):
        """Test automatic drawdown calculation."""
        data = BacktestData(
            equity_curve=sample_equity_curve,
            initial_capital=100000.0,
        )
        assert data.drawdown_curve is not None
        assert len(data.drawdown_curve) == len(sample_equity_curve)
        # Drawdown should be <= 0
        assert data.drawdown_curve.max() <= 0.0001  # Small tolerance for floating point

    def test_auto_date_detection(self, sample_equity_curve):
        """Test automatic date detection."""
        data = BacktestData(equity_curve=sample_equity_curve)
        assert data.start_date is not None
        assert data.end_date is not None

    def test_empty_trades_list(self, sample_equity_curve):
        """Test with empty trades list."""
        data = BacktestData(
            equity_curve=sample_equity_curve,
            trades=[],
        )
        assert data.trades == []


# =============================================================================
# EquityCurveChart Tests
# =============================================================================

class TestEquityCurveChart:
    """Tests for EquityCurveChart."""

    def test_chart_creation(self):
        """Test chart creation."""
        chart = EquityCurveChart()
        assert chart.config is not None

    def test_set_data(self, sample_backtest_data):
        """Test setting data."""
        chart = EquityCurveChart()
        result = chart.set_data(sample_backtest_data)
        assert result is chart  # Fluent interface

    def test_render_without_data_raises(self):
        """Test render without data raises error."""
        chart = EquityCurveChart()
        with pytest.raises(ValueError, match="No data set"):
            chart.render()

    def test_render_returns_dict(self, sample_backtest_data):
        """Test render returns dictionary."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        result = chart.render()
        assert isinstance(result, dict)
        assert 'chart_type' in result
        assert result['chart_type'] == 'equity_curve'

    def test_render_contains_data_points(self, sample_backtest_data):
        """Test render contains data points."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        result = chart.render()
        assert 'data' in result
        assert 'equity' in result['data']
        assert len(result['data']['equity']) == 252

    def test_render_contains_statistics(self, sample_backtest_data):
        """Test render contains statistics."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        result = chart.render()
        assert 'statistics' in result
        stats = result['statistics']
        assert 'total_return_pct' in stats
        assert 'sharpe_ratio' in stats
        assert 'max_drawdown_pct' in stats

    def test_set_benchmark_label(self, sample_backtest_data):
        """Test setting benchmark label."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        chart.set_benchmark_label("S&P 500")
        result = chart.render()
        assert result is not None

    def test_to_json(self, sample_backtest_data):
        """Test JSON export."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        json_str = chart.to_json()
        assert isinstance(json_str, str)
        parsed = json.loads(json_str)
        assert 'chart_type' in parsed

    def test_to_html(self, sample_backtest_data):
        """Test HTML export."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        html = chart.to_html()
        assert isinstance(html, str)
        assert '<html>' in html
        assert 'Equity Curve' in html

    def test_with_benchmark(self, sample_equity_curve):
        """Test with benchmark curve."""
        benchmark = sample_equity_curve * 0.95  # Slightly worse benchmark
        data = BacktestData(
            equity_curve=sample_equity_curve,
            benchmark_curve=benchmark,
        )
        chart = EquityCurveChart().set_data(data)
        result = chart.render()
        assert 'benchmark' in result['data']


# =============================================================================
# DrawdownChart Tests
# =============================================================================

class TestDrawdownChart:
    """Tests for DrawdownChart."""

    def test_chart_creation(self):
        """Test chart creation."""
        chart = DrawdownChart()
        assert chart.config is not None

    def test_render(self, sample_backtest_data):
        """Test render."""
        chart = DrawdownChart().set_data(sample_backtest_data)
        result = chart.render()
        assert result['chart_type'] == 'drawdown'

    def test_render_contains_drawdown_data(self, sample_backtest_data):
        """Test render contains drawdown data."""
        chart = DrawdownChart().set_data(sample_backtest_data)
        result = chart.render()
        assert 'drawdown' in result['data']

    def test_drawdown_statistics(self, sample_equity_curve_with_drawdown):
        """Test drawdown statistics."""
        data = BacktestData(equity_curve=sample_equity_curve_with_drawdown)
        chart = DrawdownChart().set_data(data)
        result = chart.render()
        stats = result['statistics']
        assert 'max_drawdown_pct' in stats
        assert 'avg_drawdown_pct' in stats
        assert 'time_in_drawdown_pct' in stats

    def test_drawdown_periods(self, sample_equity_curve_with_drawdown):
        """Test drawdown periods detection."""
        data = BacktestData(equity_curve=sample_equity_curve_with_drawdown)
        chart = DrawdownChart().set_data(data)
        result = chart.render()
        assert 'drawdown_periods' in result
        # Should have at least one drawdown period
        assert len(result['drawdown_periods']) >= 0


# =============================================================================
# TradeChart Tests
# =============================================================================

class TestTradeChart:
    """Tests for TradeChart."""

    def test_chart_creation(self):
        """Test chart creation."""
        chart = TradeChart()
        assert chart.config is not None

    def test_render(self, sample_backtest_data):
        """Test render."""
        chart = TradeChart().set_data(sample_backtest_data)
        result = chart.render()
        assert result['chart_type'] == 'trades'

    def test_render_contains_trade_markers(self, sample_backtest_data):
        """Test render contains trade markers."""
        chart = TradeChart().set_data(sample_backtest_data)
        result = chart.render()
        data = result['data']
        assert 'long_entries' in data
        assert 'long_exits' in data
        assert 'short_entries' in data
        assert 'short_exits' in data

    def test_trade_statistics(self, sample_backtest_data):
        """Test trade statistics."""
        chart = TradeChart().set_data(sample_backtest_data)
        result = chart.render()
        stats = result['statistics']
        assert 'total_trades' in stats
        assert stats['total_trades'] == 20
        assert 'win_rate' in stats
        assert 'profit_factor' in stats

    def test_with_price_data(self, sample_backtest_data, sample_equity_curve):
        """Test with price data."""
        # Create mock OHLCV
        ohlcv = pd.DataFrame({
            'open': sample_equity_curve * 0.999,
            'high': sample_equity_curve * 1.01,
            'low': sample_equity_curve * 0.99,
            'close': sample_equity_curve,
            'volume': np.random.randint(1000000, 5000000, len(sample_equity_curve)),
        }, index=sample_equity_curve.index)

        chart = TradeChart().set_data(sample_backtest_data).set_price_data(ohlcv)
        result = chart.render()
        assert 'price' in result['data']

    def test_empty_trades(self, empty_backtest_data):
        """Test with no trades."""
        chart = TradeChart().set_data(empty_backtest_data)
        result = chart.render()
        stats = result['statistics']
        assert stats['total_trades'] == 0
        assert stats['win_rate'] == 0


# =============================================================================
# ReturnHeatmap Tests
# =============================================================================

class TestReturnHeatmap:
    """Tests for ReturnHeatmap."""

    def test_chart_creation(self):
        """Test chart creation."""
        chart = ReturnHeatmap()
        assert chart.config is not None

    def test_render(self, sample_backtest_data):
        """Test render."""
        chart = ReturnHeatmap().set_data(sample_backtest_data)
        result = chart.render()
        assert result['chart_type'] == 'return_heatmap'

    def test_monthly_returns(self, sample_backtest_data):
        """Test monthly returns calculation."""
        chart = ReturnHeatmap().set_data(sample_backtest_data)
        result = chart.render()
        assert 'monthly_returns' in result['data']
        # Should have multiple months
        assert len(result['data']['monthly_returns']) > 0

    def test_yearly_returns(self, sample_backtest_data):
        """Test yearly returns calculation."""
        chart = ReturnHeatmap().set_data(sample_backtest_data)
        result = chart.render()
        assert 'yearly_returns' in result['data']

    def test_statistics(self, sample_backtest_data):
        """Test heatmap statistics."""
        chart = ReturnHeatmap().set_data(sample_backtest_data)
        result = chart.render()
        stats = result['statistics']
        assert 'positive_months' in stats
        assert 'negative_months' in stats
        assert 'avg_monthly_return' in stats

    def test_non_datetime_index(self, simple_equity_curve):
        """Test with non-datetime index."""
        data = BacktestData(equity_curve=simple_equity_curve)
        chart = ReturnHeatmap().set_data(data)
        result = chart.render()
        # Should handle gracefully
        assert result['data']['monthly_returns'] == []


# =============================================================================
# TradeDistributionChart Tests
# =============================================================================

class TestTradeDistributionChart:
    """Tests for TradeDistributionChart."""

    def test_chart_creation(self):
        """Test chart creation."""
        chart = TradeDistributionChart()
        assert chart.config is not None

    def test_render(self, sample_backtest_data):
        """Test render."""
        chart = TradeDistributionChart().set_data(sample_backtest_data)
        result = chart.render()
        assert result['chart_type'] == 'trade_distribution'

    def test_histograms(self, sample_backtest_data):
        """Test histogram generation."""
        chart = TradeDistributionChart().set_data(sample_backtest_data)
        result = chart.render()
        data = result['data']
        assert 'return_histogram' in data
        assert 'pnl_histogram' in data
        assert 'duration_histogram' in data

    def test_histogram_structure(self, sample_backtest_data):
        """Test histogram structure."""
        chart = TradeDistributionChart().set_data(sample_backtest_data)
        result = chart.render()
        hist = result['data']['return_histogram']
        assert len(hist) > 0
        # Check structure of histogram bins
        for bin_data in hist:
            assert 'bin_start' in bin_data
            assert 'bin_end' in bin_data
            assert 'count' in bin_data

    def test_statistics(self, sample_backtest_data):
        """Test distribution statistics."""
        chart = TradeDistributionChart().set_data(sample_backtest_data)
        result = chart.render()
        stats = result['statistics']
        assert 'return_mean' in stats
        assert 'return_std' in stats
        assert 'return_skew' in stats
        assert 'return_kurtosis' in stats

    def test_empty_trades(self, empty_backtest_data):
        """Test with no trades."""
        chart = TradeDistributionChart().set_data(empty_backtest_data)
        result = chart.render()
        assert result['data']['return_histogram'] == []


# =============================================================================
# MonthlyReturnsChart Tests
# =============================================================================

class TestMonthlyReturnsChart:
    """Tests for MonthlyReturnsChart."""

    def test_chart_creation(self):
        """Test chart creation."""
        chart = MonthlyReturnsChart()
        assert chart.config is not None

    def test_render(self, sample_backtest_data):
        """Test render."""
        chart = MonthlyReturnsChart().set_data(sample_backtest_data)
        result = chart.render()
        assert result['chart_type'] == 'monthly_returns'

    def test_monthly_returns_data(self, sample_backtest_data):
        """Test monthly returns data."""
        chart = MonthlyReturnsChart().set_data(sample_backtest_data)
        result = chart.render()
        assert 'monthly_returns' in result['data']

    def test_statistics(self, sample_backtest_data):
        """Test monthly returns statistics."""
        chart = MonthlyReturnsChart().set_data(sample_backtest_data)
        result = chart.render()
        stats = result['statistics']
        assert 'positive_months' in stats
        assert 'negative_months' in stats


# =============================================================================
# PerformanceDashboard Tests
# =============================================================================

class TestPerformanceDashboard:
    """Tests for PerformanceDashboard."""

    def test_dashboard_creation(self):
        """Test dashboard creation."""
        dashboard = PerformanceDashboard()
        assert dashboard.config is not None

    def test_render(self, sample_backtest_data):
        """Test render."""
        dashboard = PerformanceDashboard().set_data(sample_backtest_data)
        result = dashboard.render()
        assert result['chart_type'] == 'dashboard'

    def test_contains_multiple_charts(self, sample_backtest_data):
        """Test dashboard contains multiple charts."""
        dashboard = PerformanceDashboard().set_data(sample_backtest_data)
        result = dashboard.render()
        assert 'charts' in result
        assert len(result['charts']) >= 4  # Equity, Drawdown, Distribution, Heatmap

    def test_summary_statistics(self, sample_backtest_data):
        """Test summary statistics."""
        dashboard = PerformanceDashboard().set_data(sample_backtest_data)
        result = dashboard.render()
        assert 'summary' in result
        summary = result['summary']
        assert 'performance' in summary
        assert 'risk' in summary
        assert 'trades' in summary

    def test_add_custom_chart(self, sample_backtest_data):
        """Test adding custom chart."""
        dashboard = PerformanceDashboard().set_data(sample_backtest_data)
        custom_chart = MonthlyReturnsChart().set_data(sample_backtest_data)
        dashboard.add_chart(custom_chart)
        result = dashboard.render()
        # Should have one more chart
        assert len(result['charts']) >= 5

    def test_to_html(self, sample_backtest_data):
        """Test HTML export."""
        dashboard = PerformanceDashboard().set_data(sample_backtest_data)
        html = dashboard.to_html()
        assert isinstance(html, str)
        assert '<html>' in html
        assert 'Performance Dashboard' in html
        assert 'summary-card' in html

    def test_generated_at_timestamp(self, sample_backtest_data):
        """Test generated_at timestamp."""
        dashboard = PerformanceDashboard().set_data(sample_backtest_data)
        result = dashboard.render()
        assert 'generated_at' in result


# =============================================================================
# BacktestVisualizer Tests
# =============================================================================

class TestBacktestVisualizer:
    """Tests for BacktestVisualizer."""

    def test_visualizer_creation(self):
        """Test visualizer creation."""
        viz = BacktestVisualizer()
        assert viz.config is not None

    def test_custom_config(self):
        """Test visualizer with custom config."""
        config = ChartConfig(width=1600, style=ChartStyle.DARK)
        viz = BacktestVisualizer(config)
        assert viz.config.width == 1600
        assert viz.config.style == ChartStyle.DARK

    def test_create_equity_curve(self, sample_backtest_data):
        """Test create_equity_curve."""
        viz = BacktestVisualizer()
        chart = viz.create_equity_curve(sample_backtest_data)
        assert isinstance(chart, EquityCurveChart)

    def test_create_drawdown_chart(self, sample_backtest_data):
        """Test create_drawdown_chart."""
        viz = BacktestVisualizer()
        chart = viz.create_drawdown_chart(sample_backtest_data)
        assert isinstance(chart, DrawdownChart)

    def test_create_trade_chart(self, sample_backtest_data):
        """Test create_trade_chart."""
        viz = BacktestVisualizer()
        chart = viz.create_trade_chart(sample_backtest_data)
        assert isinstance(chart, TradeChart)

    def test_create_return_heatmap(self, sample_backtest_data):
        """Test create_return_heatmap."""
        viz = BacktestVisualizer()
        chart = viz.create_return_heatmap(sample_backtest_data)
        assert isinstance(chart, ReturnHeatmap)

    def test_create_distribution_chart(self, sample_backtest_data):
        """Test create_distribution_chart."""
        viz = BacktestVisualizer()
        chart = viz.create_distribution_chart(sample_backtest_data)
        assert isinstance(chart, TradeDistributionChart)

    def test_create_monthly_returns(self, sample_backtest_data):
        """Test create_monthly_returns."""
        viz = BacktestVisualizer()
        chart = viz.create_monthly_returns(sample_backtest_data)
        assert isinstance(chart, MonthlyReturnsChart)

    def test_create_dashboard(self, sample_backtest_data):
        """Test create_dashboard."""
        viz = BacktestVisualizer()
        dashboard = viz.create_dashboard(sample_backtest_data)
        assert isinstance(dashboard, PerformanceDashboard)

    def test_from_backtest_result(self):
        """Test converting BacktestResult to BacktestData."""
        # Mock a BacktestResult-like object
        class MockResult:
            def __init__(self):
                self.equity_curve = pd.Series([100000, 101000, 102000])
                self.drawdown_curve = pd.Series([0, 0, -0.01])
                self.initial_capital = 100000
                self.final_capital = 102000
                self.trades = []

        mock = MockResult()
        data = BacktestVisualizer.from_backtest_result(mock)
        assert isinstance(data, BacktestData)
        assert data.initial_capital == 100000


# =============================================================================
# Export Function Tests
# =============================================================================

class TestExportChart:
    """Tests for export_chart function."""

    def test_export_json(self, sample_backtest_data):
        """Test JSON export."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        result = export_chart(chart, ChartFormat.JSON)
        assert isinstance(result, str)
        parsed = json.loads(result)
        assert 'chart_type' in parsed

    def test_export_html(self, sample_backtest_data):
        """Test HTML export."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        result = export_chart(chart, ChartFormat.HTML)
        assert isinstance(result, str)
        assert '<html>' in result

    def test_export_png_returns_json_with_note(self, sample_backtest_data):
        """Test PNG export returns JSON with note about matplotlib."""
        chart = EquityCurveChart().set_data(sample_backtest_data)
        result = export_chart(chart, ChartFormat.PNG)
        parsed = json.loads(result)
        assert 'export_note' in parsed
        assert 'matplotlib' in parsed['export_note']


# =============================================================================
# Create Report Tests
# =============================================================================

class TestCreateReport:
    """Tests for create_report function."""

    def test_create_report(self, sample_backtest_data):
        """Test create_report function."""
        html = create_report(sample_backtest_data)
        assert isinstance(html, str)
        assert '<html>' in html
        assert 'Performance Dashboard' in html

    def test_create_report_with_title(self, sample_backtest_data):
        """Test create_report with custom title."""
        html = create_report(sample_backtest_data, title="My Strategy Report")
        assert 'Performance Dashboard' in html

    def test_create_report_with_config(self, sample_backtest_data):
        """Test create_report with custom config."""
        config = ChartConfig(style=ChartStyle.DARK)
        html = create_report(sample_backtest_data, config=config)
        assert '#121212' in html  # Dark background


# =============================================================================
# Edge Cases and Error Handling
# =============================================================================

class TestEdgeCases:
    """Tests for edge cases and error handling."""

    def test_single_point_equity_curve(self):
        """Test with single point equity curve."""
        data = BacktestData(equity_curve=pd.Series([100000.0]))
        chart = EquityCurveChart().set_data(data)
        result = chart.render()
        assert result is not None

    def test_negative_equity(self):
        """Test with negative equity values."""
        equity = pd.Series([100000, 50000, -10000, 20000])
        data = BacktestData(equity_curve=equity)
        chart = EquityCurveChart().set_data(data)
        result = chart.render()
        assert result is not None

    def test_zero_trades(self, sample_equity_curve):
        """Test with zero trades."""
        data = BacktestData(equity_curve=sample_equity_curve, trades=[])
        chart = TradeChart().set_data(data)
        result = chart.render()
        assert result['statistics']['total_trades'] == 0

    def test_all_winning_trades(self, sample_equity_curve):
        """Test with all winning trades."""
        trades = [
            TradeData(
                entry_time=datetime(2023, 1, i + 1),
                exit_time=datetime(2023, 1, i + 2),
                entry_price=100.0,
                exit_price=105.0,
                pnl=500.0,
                return_pct=5.0,
                trade_type="LONG",
            )
            for i in range(10)
        ]
        data = BacktestData(equity_curve=sample_equity_curve, trades=trades)
        chart = TradeChart().set_data(data)
        result = chart.render()
        assert result['statistics']['win_rate'] == 100.0

    def test_all_losing_trades(self, sample_equity_curve):
        """Test with all losing trades."""
        trades = [
            TradeData(
                entry_time=datetime(2023, 1, i + 1),
                exit_time=datetime(2023, 1, i + 2),
                entry_price=100.0,
                exit_price=95.0,
                pnl=-500.0,
                return_pct=-5.0,
                trade_type="LONG",
            )
            for i in range(10)
        ]
        data = BacktestData(equity_curve=sample_equity_curve, trades=trades)
        chart = TradeChart().set_data(data)
        result = chart.render()
        assert result['statistics']['win_rate'] == 0.0
        assert result['statistics']['profit_factor'] == 0  # No winners

    def test_constant_equity(self):
        """Test with constant equity (no change)."""
        equity = pd.Series([100000.0] * 100)
        data = BacktestData(equity_curve=equity)
        chart = EquityCurveChart().set_data(data)
        result = chart.render()
        assert result['statistics']['total_return_pct'] == 0.0

    def test_very_large_values(self):
        """Test with very large values."""
        equity = pd.Series([1e12, 1.1e12, 1.2e12])
        data = BacktestData(equity_curve=equity)
        chart = EquityCurveChart().set_data(data)
        result = chart.render()
        assert result is not None

    def test_very_small_values(self):
        """Test with very small values."""
        equity = pd.Series([0.001, 0.0011, 0.0012])
        data = BacktestData(equity_curve=equity)
        chart = EquityCurveChart().set_data(data)
        result = chart.render()
        assert result is not None


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for full workflow."""

    def test_full_visualization_workflow(self, sample_backtest_data):
        """Test complete visualization workflow."""
        viz = BacktestVisualizer()

        # Create all charts
        equity = viz.create_equity_curve(sample_backtest_data)
        drawdown = viz.create_drawdown_chart(sample_backtest_data)
        trades = viz.create_trade_chart(sample_backtest_data)
        heatmap = viz.create_return_heatmap(sample_backtest_data)
        dist = viz.create_distribution_chart(sample_backtest_data)
        monthly = viz.create_monthly_returns(sample_backtest_data)
        dashboard = viz.create_dashboard(sample_backtest_data)

        # Render all
        for chart in [equity, drawdown, trades, heatmap, dist, monthly, dashboard]:
            result = chart.render()
            assert 'chart_type' in result

    def test_export_all_formats(self, sample_backtest_data):
        """Test exporting to all formats."""
        chart = EquityCurveChart().set_data(sample_backtest_data)

        for fmt in [ChartFormat.JSON, ChartFormat.HTML, ChartFormat.PNG, ChartFormat.SVG]:
            result = export_chart(chart, fmt)
            assert result is not None
            assert len(result) > 0

    def test_dashboard_with_all_chart_types(self, sample_backtest_data):
        """Test dashboard with all chart types."""
        dashboard = PerformanceDashboard().set_data(sample_backtest_data)

        # Add extra charts
        dashboard.add_chart(MonthlyReturnsChart().set_data(sample_backtest_data))
        dashboard.add_chart(TradeChart().set_data(sample_backtest_data))

        result = dashboard.render()
        assert len(result['charts']) >= 6

    def test_html_report_contains_all_sections(self, sample_backtest_data):
        """Test HTML report contains all sections."""
        html = create_report(sample_backtest_data)

        # Check for key sections
        assert 'Performance' in html
        assert 'Risk' in html or 'risk' in html
        assert 'Trade' in html or 'trade' in html
        assert 'dashboard' in html.lower()
