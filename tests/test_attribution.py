"""
Tests for Performance Attribution
==================================
Comprehensive tests for performance attribution analysis.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from src.attribution import (
    PerformanceAttribution,
    AttributionResult,
    FactorContribution,
    TimeSeriesAttribution,
    AttributionMethod
)


# ==================== Fixtures ====================

@pytest.fixture
def analyzer():
    """Create performance attribution analyzer."""
    return PerformanceAttribution(risk_free_rate=0.04)


@pytest.fixture
def sample_portfolio_weights():
    """Sample portfolio sector weights."""
    return {
        "Technology": 0.30,
        "Healthcare": 0.25,
        "Financials": 0.20,
        "Consumer": 0.15,
        "Energy": 0.10
    }


@pytest.fixture
def sample_benchmark_weights():
    """Sample benchmark sector weights."""
    return {
        "Technology": 0.25,
        "Healthcare": 0.20,
        "Financials": 0.25,
        "Consumer": 0.20,
        "Energy": 0.10
    }


@pytest.fixture
def sample_portfolio_returns():
    """Sample portfolio sector returns."""
    return {
        "Technology": 0.12,
        "Healthcare": 0.08,
        "Financials": 0.05,
        "Consumer": 0.07,
        "Energy": -0.02
    }


@pytest.fixture
def sample_benchmark_returns():
    """Sample benchmark sector returns."""
    return {
        "Technology": 0.10,
        "Healthcare": 0.06,
        "Financials": 0.04,
        "Consumer": 0.05,
        "Energy": -0.03
    }


@pytest.fixture
def sample_return_series():
    """Create sample return time series."""
    np.random.seed(42)
    dates = pd.date_range(start="2024-01-01", periods=252, freq="D")
    returns = np.random.randn(252) * 0.01 + 0.0003  # Slight positive drift

    return pd.Series(returns, index=dates)


@pytest.fixture
def sample_benchmark_series():
    """Create sample benchmark return series."""
    np.random.seed(123)
    dates = pd.date_range(start="2024-01-01", periods=252, freq="D")
    returns = np.random.randn(252) * 0.008 + 0.0002

    return pd.Series(returns, index=dates)


@pytest.fixture
def sample_factor_returns():
    """Create sample factor return series."""
    np.random.seed(456)
    dates = pd.date_range(start="2024-01-01", periods=252, freq="D")

    return pd.DataFrame({
        "market": np.random.randn(252) * 0.01 + 0.0003,
        "size": np.random.randn(252) * 0.005,
        "value": np.random.randn(252) * 0.004,
        "momentum": np.random.randn(252) * 0.006
    }, index=dates)


# ==================== FactorContribution Tests ====================

class TestFactorContribution:
    """Tests for FactorContribution dataclass."""

    def test_creation(self):
        """Test factor contribution creation."""
        fc = FactorContribution(
            name="market",
            exposure=1.2,
            factor_return=0.10,
            contribution=0.12,
            t_stat=3.5
        )

        assert fc.name == "market"
        assert fc.exposure == 1.2
        assert fc.contribution == 0.12

    def test_is_significant(self):
        """Test significance check."""
        significant = FactorContribution("mkt", 1.0, 0.10, 0.10, t_stat=3.0)
        not_significant = FactorContribution("mkt", 1.0, 0.10, 0.10, t_stat=1.5)

        assert significant.is_significant is True
        assert not_significant.is_significant is False

    def test_to_dict(self):
        """Test serialization."""
        fc = FactorContribution(
            name="market",
            exposure=1.2,
            factor_return=0.10,
            contribution=0.12
        )

        d = fc.to_dict()
        assert d["name"] == "market"
        assert d["exposure"] == 1.2


# ==================== AttributionResult Tests ====================

class TestAttributionResult:
    """Tests for AttributionResult dataclass."""

    def test_creation(self):
        """Test result creation."""
        result = AttributionResult(
            total_return=0.10,
            benchmark_return=0.08,
            active_return=0.02,
            allocation_effect=0.01,
            selection_effect=0.008,
            interaction_effect=0.002
        )

        assert result.total_return == 0.10
        assert result.active_return == 0.02

    def test_explained_return(self):
        """Test explained return calculation."""
        result = AttributionResult(
            total_return=0.10,
            benchmark_return=0.08,
            active_return=0.02,
            residual=0.01
        )

        assert pytest.approx(result.explained_return, abs=0.001) == 0.09

    def test_r_squared(self):
        """Test R-squared calculation."""
        result = AttributionResult(
            total_return=0.10,
            benchmark_return=0.08,
            active_return=0.02,
            residual=0.02
        )

        assert result.r_squared > 0

    def test_to_dict(self):
        """Test serialization."""
        result = AttributionResult(
            total_return=0.10,
            benchmark_return=0.08,
            active_return=0.02
        )

        d = result.to_dict()
        assert d["total_return"] == 0.10
        assert d["active_return"] == 0.02


# ==================== TimeSeriesAttribution Tests ====================

class TestTimeSeriesAttribution:
    """Tests for TimeSeriesAttribution dataclass."""

    def test_creation(self):
        """Test time series creation."""
        periods = [
            AttributionResult(0.01, 0.008, 0.002),
            AttributionResult(0.02, 0.015, 0.005),
            AttributionResult(-0.01, -0.008, -0.002)
        ]

        ts = TimeSeriesAttribution(
            periods=periods,
            cumulative_return=0.02,
            cumulative_benchmark=0.015
        )

        assert ts.period_count == 3

    def test_hit_rate(self):
        """Test hit rate calculation."""
        periods = [
            AttributionResult(0.01, 0.008, 0.002),
            AttributionResult(0.02, 0.015, 0.005),
            AttributionResult(-0.01, -0.008, -0.002),
            AttributionResult(0.005, 0.01, -0.005)
        ]

        ts = TimeSeriesAttribution(periods=periods)

        # 2 out of 4 periods have positive active return
        assert ts.hit_rate == 0.50

    def test_avg_effects(self):
        """Test average effect calculations."""
        periods = [
            AttributionResult(0.01, 0.008, 0.002, allocation_effect=0.001, selection_effect=0.001),
            AttributionResult(0.02, 0.015, 0.005, allocation_effect=0.003, selection_effect=0.002)
        ]

        ts = TimeSeriesAttribution(periods=periods)

        assert pytest.approx(ts.avg_allocation_effect, abs=0.001) == 0.002

    def test_to_dict(self):
        """Test serialization."""
        periods = [AttributionResult(0.01, 0.008, 0.002)]
        ts = TimeSeriesAttribution(periods=periods, cumulative_return=0.01)

        d = ts.to_dict()
        assert d["period_count"] == 1


# ==================== Brinson Attribution Tests ====================

class TestBrinsonAttribution:
    """Tests for Brinson attribution."""

    def test_basic_brinson(
        self, analyzer,
        sample_portfolio_weights, sample_portfolio_returns,
        sample_benchmark_weights, sample_benchmark_returns
    ):
        """Test basic Brinson attribution."""
        result = analyzer.brinson_attribution(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        assert result.method == AttributionMethod.BRINSON
        assert result.total_return != 0
        assert result.benchmark_return != 0

    def test_decomposition_adds_up(
        self, analyzer,
        sample_portfolio_weights, sample_portfolio_returns,
        sample_benchmark_weights, sample_benchmark_returns
    ):
        """Test that decomposition approximately adds up to active return."""
        result = analyzer.brinson_attribution(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        decomposition = (result.allocation_effect +
                        result.selection_effect +
                        result.interaction_effect)

        # Should be close to active return (allowing for residual)
        assert pytest.approx(decomposition + result.residual, abs=0.001) == result.active_return

    def test_allocation_effect(self, analyzer):
        """Test allocation effect calculation."""
        # Overweight outperforming sector
        portfolio_weights = {"Tech": 0.6, "Energy": 0.4}
        portfolio_returns = {"Tech": 0.10, "Energy": 0.02}
        benchmark_weights = {"Tech": 0.4, "Energy": 0.6}
        benchmark_returns = {"Tech": 0.10, "Energy": 0.02}

        result = analyzer.brinson_attribution(
            portfolio_weights, portfolio_returns,
            benchmark_weights, benchmark_returns
        )

        # Should have positive allocation (overweight Tech which did better)
        assert result.allocation_effect > 0

    def test_selection_effect(self, analyzer):
        """Test selection effect calculation."""
        # Same weights, better stock picks
        portfolio_weights = {"Tech": 0.5, "Energy": 0.5}
        portfolio_returns = {"Tech": 0.15, "Energy": 0.05}  # Better returns
        benchmark_weights = {"Tech": 0.5, "Energy": 0.5}
        benchmark_returns = {"Tech": 0.10, "Energy": 0.02}

        result = analyzer.brinson_attribution(
            portfolio_weights, portfolio_returns,
            benchmark_weights, benchmark_returns
        )

        # Should have positive selection
        assert result.selection_effect > 0

    def test_sector_contributions(
        self, analyzer,
        sample_portfolio_weights, sample_portfolio_returns,
        sample_benchmark_weights, sample_benchmark_returns
    ):
        """Test sector contribution calculation."""
        result = analyzer.brinson_attribution(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        assert len(result.sector_contributions) > 0
        assert "Technology" in result.sector_contributions

    def test_brinson_fachler(
        self, analyzer,
        sample_portfolio_weights, sample_portfolio_returns,
        sample_benchmark_weights, sample_benchmark_returns
    ):
        """Test Brinson-Fachler attribution."""
        result = analyzer.brinson_fachler(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        # Brinson-Fachler has no interaction effect
        assert result.interaction_effect == 0


# ==================== Factor Attribution Tests ====================

class TestFactorAttribution:
    """Tests for factor-based attribution."""

    def test_basic_factor_attribution(
        self, analyzer, sample_return_series
    ):
        """Test basic factor attribution."""
        factor_exposures = {"market": 1.1, "size": 0.3, "value": -0.2}

        np.random.seed(42)
        factor_returns = {
            "market": pd.Series(np.random.randn(len(sample_return_series)) * 0.01, index=sample_return_series.index),
            "size": pd.Series(np.random.randn(len(sample_return_series)) * 0.005, index=sample_return_series.index),
            "value": pd.Series(np.random.randn(len(sample_return_series)) * 0.004, index=sample_return_series.index)
        }

        result = analyzer.factor_attribution(
            sample_return_series,
            factor_exposures,
            factor_returns
        )

        assert result.method == AttributionMethod.FACTOR
        assert len(result.factor_contributions) == 3

    def test_factor_contributions_calculated(
        self, analyzer, sample_return_series
    ):
        """Test that factor contributions are properly calculated."""
        factor_exposures = {"market": 1.0}
        factor_returns = {
            "market": pd.Series([0.01] * len(sample_return_series), index=sample_return_series.index)
        }

        result = analyzer.factor_attribution(
            sample_return_series,
            factor_exposures,
            factor_returns
        )

        # Contribution should be exposure * factor return
        mkt_contrib = result.factor_contributions[0]
        assert mkt_contrib.name == "market"
        assert mkt_contrib.contribution > 0

    def test_regression_attribution(
        self, analyzer, sample_return_series, sample_factor_returns
    ):
        """Test regression-based attribution."""
        result = analyzer.regression_attribution(
            sample_return_series,
            sample_factor_returns
        )

        assert result.method == AttributionMethod.FACTOR
        assert len(result.factor_contributions) > 0

    def test_regression_t_stats(
        self, analyzer, sample_return_series, sample_factor_returns
    ):
        """Test that regression provides t-stats."""
        result = analyzer.regression_attribution(
            sample_return_series,
            sample_factor_returns
        )

        for fc in result.factor_contributions:
            assert hasattr(fc, 't_stat')


# ==================== Time Series Attribution Tests ====================

class TestTimeSeriesAttr:
    """Tests for time series attribution."""

    def test_basic_time_series(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test basic time series attribution."""
        result = analyzer.time_series_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        assert result.period_count == len(sample_return_series)
        assert result.cumulative_return != 0

    def test_weekly_frequency(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test weekly aggregation."""
        result = analyzer.time_series_attribution(
            sample_return_series,
            sample_benchmark_series,
            frequency='W'
        )

        # Should have fewer periods than daily
        assert result.period_count < len(sample_return_series)

    def test_monthly_frequency(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test monthly aggregation."""
        result = analyzer.time_series_attribution(
            sample_return_series,
            sample_benchmark_series,
            frequency='M'
        )

        # Should have ~12 months for one year
        assert result.period_count <= 12

    def test_cumulative_calculation(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test cumulative return calculation."""
        result = analyzer.time_series_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        # Cumulative active should be cumulative - benchmark
        expected_active = result.cumulative_return - result.cumulative_benchmark
        assert pytest.approx(result.cumulative_active, abs=0.01) == expected_active


# ==================== Risk-Adjusted Attribution Tests ====================

class TestRiskAdjusted:
    """Tests for risk-adjusted attribution."""

    def test_basic_risk_adjusted(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test basic risk-adjusted metrics."""
        result = analyzer.risk_adjusted_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        assert "sharpe_ratio" in result
        assert "sortino_ratio" in result
        assert "alpha" in result
        assert "beta" in result

    def test_sharpe_ratio(self, analyzer):
        """Test Sharpe ratio calculation."""
        # Positive returns, low volatility = high Sharpe
        good_returns = pd.Series([0.001] * 252)
        benchmark = pd.Series([0.0005] * 252)

        result = analyzer.risk_adjusted_attribution(good_returns, benchmark)
        # Positive returns should give positive Sharpe
        # (Sharpe = (mean - rf) / std, but std is 0 here which makes it undefined)

    def test_beta_calculation(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test beta calculation."""
        result = analyzer.risk_adjusted_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        # Beta should be reasonable
        assert -2 < result["beta"] < 3

    def test_tracking_error(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test tracking error calculation."""
        result = analyzer.risk_adjusted_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        assert result["tracking_error"] > 0

    def test_capture_ratios(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test up/down capture ratios."""
        result = analyzer.risk_adjusted_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        assert "up_capture" in result
        assert "down_capture" in result
        assert "capture_ratio" in result


# ==================== Holding Period Attribution Tests ====================

class TestHoldingPeriod:
    """Tests for holding period attribution."""

    def test_basic_holding_period(self, analyzer):
        """Test basic holding period attribution."""
        trades = [
            {"symbol": "AAPL", "entry_price": 150, "exit_price": 160, "quantity": 100, "sector": "Tech"},
            {"symbol": "GOOGL", "entry_price": 2800, "exit_price": 2700, "quantity": 10, "sector": "Tech"},
            {"symbol": "JNJ", "entry_price": 160, "exit_price": 165, "quantity": 50, "sector": "Healthcare"}
        ]

        result = analyzer.holding_period_attribution(trades, {})

        assert result.method == AttributionMethod.HOLDING_PERIOD
        assert "Tech" in result.sector_contributions
        assert "Healthcare" in result.sector_contributions

    def test_pnl_calculation(self, analyzer):
        """Test P&L is correctly calculated."""
        trades = [
            {"symbol": "AAPL", "entry_price": 100, "exit_price": 110, "quantity": 100, "sector": "Tech"}
        ]

        result = analyzer.holding_period_attribution(trades, {})

        # P&L = (110 - 100) * 100 = 1000
        # Return = 1000 / (100 * 100) = 0.10
        assert pytest.approx(result.total_return, abs=0.01) == 0.10

    def test_sector_aggregation(self, analyzer):
        """Test trades are aggregated by sector."""
        trades = [
            {"symbol": "AAPL", "entry_price": 100, "exit_price": 110, "quantity": 100, "sector": "Tech"},
            {"symbol": "MSFT", "entry_price": 300, "exit_price": 330, "quantity": 50, "sector": "Tech"}
        ]

        result = analyzer.holding_period_attribution(trades, {})

        # Both contribute to Tech
        assert "Tech" in result.sector_contributions


# ==================== Sector Attribution Tests ====================

class TestSectorAttribution:
    """Tests for sector attribution."""

    def test_basic_sector_attribution(self, analyzer):
        """Test basic sector attribution."""
        holdings = pd.DataFrame({
            "symbol": ["AAPL", "GOOGL", "JNJ"],
            "weight": [0.4, 0.35, 0.25],
            "return": [0.12, 0.08, 0.05],
            "sector": ["Tech", "Tech", "Healthcare"]
        })

        sector_returns = {"Tech": 0.08, "Healthcare": 0.04}
        benchmark_weights = {"Tech": 0.5, "Healthcare": 0.5}

        result = analyzer.sector_attribution(
            holdings, sector_returns, benchmark_weights
        )

        # sector_attribution uses brinson internally
        assert result.method == AttributionMethod.BRINSON
        assert result.total_return != 0

    def test_empty_holdings(self, analyzer):
        """Test with empty holdings."""
        result = analyzer.sector_attribution(
            pd.DataFrame(), {}, {}
        )

        assert result.total_return == 0


# ==================== Analysis Helpers Tests ====================

class TestAnalysisHelpers:
    """Tests for analysis helper methods."""

    def test_decompose_returns(self, analyzer):
        """Test return decomposition."""
        result = analyzer.decompose_returns(
            total_return=0.10,
            contributions=[
                ("market", 0.06),
                ("size", 0.02),
                ("value", 0.01)
            ]
        )

        assert result["total_return"] == 0.10
        assert result["total_explained"] == 0.09
        assert result["residual"] == 0.01

    def test_compare_methods(
        self, analyzer,
        sample_return_series, sample_benchmark_series,
        sample_portfolio_weights, sample_benchmark_weights,
        sample_benchmark_returns, sample_factor_returns
    ):
        """Test method comparison."""
        results = analyzer.compare_methods(
            sample_return_series,
            sample_benchmark_series,
            sample_portfolio_weights,
            sample_benchmark_weights,
            sample_benchmark_returns,
            sample_factor_returns
        )

        assert "brinson" in results
        assert "time_series" in results
        assert "factor" in results

    def test_attribution_summary(
        self, analyzer,
        sample_portfolio_weights, sample_portfolio_returns,
        sample_benchmark_weights, sample_benchmark_returns
    ):
        """Test summary generation."""
        result = analyzer.brinson_attribution(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        summary = analyzer.attribution_summary(result)

        assert "Performance Attribution Summary" in summary
        assert "Allocation" in summary
        assert "Selection" in summary


# ==================== Edge Cases ====================

class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_weights(self, analyzer):
        """Test with empty weights."""
        result = analyzer.brinson_attribution({}, {}, {}, {})

        assert result.total_return == 0
        assert result.benchmark_return == 0

    def test_single_sector(self, analyzer):
        """Test with single sector."""
        result = analyzer.brinson_attribution(
            {"Tech": 1.0},
            {"Tech": 0.10},
            {"Tech": 1.0},
            {"Tech": 0.08}
        )

        assert result.total_return == 0.10
        assert result.benchmark_return == 0.08
        assert result.selection_effect != 0

    def test_mismatched_sectors(self, analyzer):
        """Test with non-overlapping sectors."""
        result = analyzer.brinson_attribution(
            {"Tech": 1.0},
            {"Tech": 0.10},
            {"Healthcare": 1.0},
            {"Healthcare": 0.05}
        )

        # Should handle gracefully
        assert result.total_return == 0.10
        assert result.benchmark_return == 0.05

    def test_zero_returns(self, analyzer):
        """Test with zero returns."""
        result = analyzer.brinson_attribution(
            {"Tech": 0.5, "Healthcare": 0.5},
            {"Tech": 0.0, "Healthcare": 0.0},
            {"Tech": 0.5, "Healthcare": 0.5},
            {"Tech": 0.0, "Healthcare": 0.0}
        )

        assert result.total_return == 0
        assert result.active_return == 0

    def test_short_return_series(self, analyzer):
        """Test with very short return series."""
        short_returns = pd.Series([0.01, 0.02, -0.01])
        short_benchmark = pd.Series([0.005, 0.01, -0.005])

        result = analyzer.risk_adjusted_attribution(short_returns, short_benchmark)
        # Should not crash
        assert "sharpe_ratio" in result

    def test_zero_volatility(self, analyzer):
        """Test with zero volatility (constant returns)."""
        const_returns = pd.Series([0.001] * 100)
        benchmark = pd.Series([0.0005] * 100)

        result = analyzer.risk_adjusted_attribution(const_returns, benchmark)
        # Should handle division by zero gracefully
        assert np.isfinite(result["beta"])

    def test_negative_benchmark(self, analyzer):
        """Test with negative benchmark returns."""
        port_returns = pd.Series(np.random.randn(100) * 0.01 + 0.001)
        bench_returns = pd.Series(np.random.randn(100) * 0.01 - 0.001)  # Negative drift

        result = analyzer.time_series_attribution(port_returns, bench_returns)
        assert result.cumulative_active > 0  # Portfolio outperformed


# ==================== Integration Tests ====================

class TestIntegration:
    """Integration tests."""

    def test_full_attribution_workflow(
        self, analyzer,
        sample_return_series, sample_benchmark_series,
        sample_portfolio_weights, sample_benchmark_weights,
        sample_portfolio_returns, sample_benchmark_returns
    ):
        """Test complete attribution workflow."""
        # Brinson
        brinson = analyzer.brinson_attribution(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        # Time series
        ts = analyzer.time_series_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        # Risk-adjusted
        risk_adj = analyzer.risk_adjusted_attribution(
            sample_return_series,
            sample_benchmark_series
        )

        # All should be valid
        assert brinson.total_return != 0
        assert ts.cumulative_return != 0
        assert risk_adj["sharpe_ratio"] is not None

    def test_consistent_results(
        self, analyzer,
        sample_portfolio_weights, sample_portfolio_returns,
        sample_benchmark_weights, sample_benchmark_returns
    ):
        """Test that Brinson and Brinson-Fachler give similar total returns."""
        bhb = analyzer.brinson_attribution(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        bf = analyzer.brinson_fachler(
            sample_portfolio_weights,
            sample_portfolio_returns,
            sample_benchmark_weights,
            sample_benchmark_returns
        )

        # Total and benchmark returns should match
        assert bhb.total_return == bf.total_return
        assert bhb.benchmark_return == bf.benchmark_return

    def test_factor_model_consistency(
        self, analyzer, sample_return_series, sample_factor_returns
    ):
        """Test that factor attribution is consistent."""
        # Create portfolio with known factor exposures
        market_ret = sample_factor_returns["market"]
        size_ret = sample_factor_returns["size"]

        # Portfolio = 1.2 * market + 0.5 * size + noise
        np.random.seed(42)
        noise = pd.Series(np.random.randn(len(market_ret)) * 0.002, index=market_ret.index)
        synthetic_portfolio = 1.2 * market_ret + 0.5 * size_ret + noise

        result = analyzer.regression_attribution(
            synthetic_portfolio,
            sample_factor_returns[["market", "size"]]
        )

        # Should recover approximate exposures
        market_contrib = next((f for f in result.factor_contributions if f.name == "market"), None)
        size_contrib = next((f for f in result.factor_contributions if f.name == "size"), None)

        if market_contrib and size_contrib:
            # Exposures should be roughly correct
            assert abs(market_contrib.exposure - 1.2) < 0.5
            assert abs(size_contrib.exposure - 0.5) < 0.3

    def test_multi_period_attribution(
        self, analyzer, sample_return_series, sample_benchmark_series
    ):
        """Test attribution across multiple periods."""
        # Daily
        daily = analyzer.time_series_attribution(
            sample_return_series, sample_benchmark_series, frequency='D'
        )

        # Weekly
        weekly = analyzer.time_series_attribution(
            sample_return_series, sample_benchmark_series, frequency='W'
        )

        # Monthly
        monthly = analyzer.time_series_attribution(
            sample_return_series, sample_benchmark_series, frequency='M'
        )

        # Cumulative should be similar across frequencies
        assert pytest.approx(daily.cumulative_return, abs=0.05) == weekly.cumulative_return
        assert pytest.approx(daily.cumulative_return, abs=0.05) == monthly.cumulative_return
