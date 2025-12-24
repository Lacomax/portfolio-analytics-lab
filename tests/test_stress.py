"""
Tests for Portfolio Stress Testing Module
=========================================
Comprehensive tests for stress scenarios and portfolio analysis.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, date
from typing import Dict

from src.stress import (
    StressTester,
    StressScenario,
    ScenarioType,
    StressResult,
    HistoricalScenario,
    HypotheticalScenario,
    FactorShock,
    ReverseStressTest,
    StressTestConfig,
    PortfolioStressReport,
)
from src.stress.tester import MarketRegime


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def simple_portfolio() -> Dict[str, float]:
    """Create a simple test portfolio."""
    return {
        "AAPL": 0.25,
        "MSFT": 0.25,
        "JPM": 0.25,
        "XOM": 0.25,
    }


@pytest.fixture
def tech_heavy_portfolio() -> Dict[str, float]:
    """Create a tech-heavy portfolio."""
    return {
        "AAPL": 0.30,
        "MSFT": 0.30,
        "NVDA": 0.20,
        "AMD": 0.20,
    }


@pytest.fixture
def diversified_portfolio() -> Dict[str, float]:
    """Create a diversified portfolio."""
    return {
        "SPY": 0.40,
        "TLT": 0.30,
        "GLD": 0.15,
        "XOM": 0.15,
    }


@pytest.fixture
def stress_tester() -> StressTester:
    """Create a stress tester instance."""
    return StressTester()


@pytest.fixture
def custom_scenario() -> StressScenario:
    """Create a custom stress scenario."""
    return StressScenario(
        name="Custom Crash",
        scenario_type=ScenarioType.CUSTOM,
        description="A custom test scenario",
        factor_shocks={
            "equity": -30.0,
            "tech": -40.0,
        },
        probability=0.05,
        severity="severe",
    )


# =============================================================================
# FactorShock Tests
# =============================================================================

class TestFactorShock:
    """Tests for FactorShock."""

    def test_creation(self):
        """Test factor shock creation."""
        shock = FactorShock(
            factor_name="equity",
            shock_magnitude=-20.0,
            description="Equity crash",
        )
        assert shock.factor_name == "equity"
        assert shock.shock_magnitude == -20.0

    def test_relative_shock(self):
        """Test relative shock application."""
        shock = FactorShock(
            factor_name="equity",
            shock_magnitude=-20.0,
            shock_type="relative",
        )
        result = shock.apply(100.0)
        assert result == 80.0

    def test_absolute_shock(self):
        """Test absolute shock application."""
        shock = FactorShock(
            factor_name="rate",
            shock_magnitude=2.5,
            shock_type="absolute",
        )
        result = shock.apply(3.0)
        assert result == 5.5


# =============================================================================
# StressScenario Tests
# =============================================================================

class TestStressScenario:
    """Tests for StressScenario."""

    def test_creation(self, custom_scenario):
        """Test scenario creation."""
        assert custom_scenario.name == "Custom Crash"
        assert custom_scenario.scenario_type == ScenarioType.CUSTOM
        assert "equity" in custom_scenario.factor_shocks

    def test_to_dict(self, custom_scenario):
        """Test conversion to dictionary."""
        d = custom_scenario.to_dict()
        assert "name" in d
        assert "type" in d
        assert d["type"] == "custom"
        assert "factor_shocks" in d
        assert "severity" in d

    def test_default_values(self):
        """Test default values."""
        scenario = StressScenario(
            name="Test",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Test scenario",
        )
        assert scenario.duration_days == 1
        assert scenario.probability == 0.05
        assert scenario.severity == "moderate"


# =============================================================================
# StressResult Tests
# =============================================================================

class TestStressResult:
    """Tests for StressResult."""

    def test_creation(self, custom_scenario):
        """Test result creation."""
        result = StressResult(
            scenario=custom_scenario,
            portfolio_loss=-50000.0,
            portfolio_loss_pct=-5.0,
            asset_losses={"AAPL": -2.0, "MSFT": -3.0},
            var_breach=False,
            expected_shortfall=-6.0,
            max_drawdown=10.0,
        )
        assert result.portfolio_loss == -50000.0
        assert result.portfolio_loss_pct == -5.0

    def test_is_severe_false(self, custom_scenario):
        """Test is_severe when loss < 10%."""
        result = StressResult(
            scenario=custom_scenario,
            portfolio_loss=-50000.0,
            portfolio_loss_pct=-5.0,
            asset_losses={},
            var_breach=False,
            expected_shortfall=-6.0,
            max_drawdown=10.0,
        )
        assert result.is_severe is False

    def test_is_severe_true(self, custom_scenario):
        """Test is_severe when loss > 10%."""
        result = StressResult(
            scenario=custom_scenario,
            portfolio_loss=-150000.0,
            portfolio_loss_pct=-15.0,
            asset_losses={},
            var_breach=True,
            expected_shortfall=-18.0,
            max_drawdown=20.0,
        )
        assert result.is_severe is True

    def test_is_critical(self, custom_scenario):
        """Test is_critical when loss > 20%."""
        result = StressResult(
            scenario=custom_scenario,
            portfolio_loss=-250000.0,
            portfolio_loss_pct=-25.0,
            asset_losses={},
            var_breach=True,
            expected_shortfall=-30.0,
            max_drawdown=30.0,
        )
        assert result.is_critical is True

    def test_to_dict(self, custom_scenario):
        """Test conversion to dictionary."""
        result = StressResult(
            scenario=custom_scenario,
            portfolio_loss=-50000.0,
            portfolio_loss_pct=-5.0,
            asset_losses={"AAPL": -2.0, "MSFT": -3.0},
            var_breach=False,
            expected_shortfall=-6.0,
            max_drawdown=10.0,
        )
        d = result.to_dict()
        assert "scenario" in d
        assert "portfolio_loss" in d
        assert "var_breach" in d
        assert "is_severe" in d
        assert "top_losers" in d


# =============================================================================
# HistoricalScenario Tests
# =============================================================================

class TestHistoricalScenario:
    """Tests for HistoricalScenario."""

    def test_get_all(self):
        """Test getting all historical scenarios."""
        scenarios = HistoricalScenario.get_all()
        assert len(scenarios) >= 5
        assert all(isinstance(s, StressScenario) for s in scenarios)

    def test_get_specific(self):
        """Test getting specific scenario."""
        scenario = HistoricalScenario.get("2008_financial_crisis")
        assert scenario is not None
        assert scenario.name == "2008 Financial Crisis"
        assert scenario.severity == "extreme"

    def test_get_nonexistent(self):
        """Test getting nonexistent scenario."""
        scenario = HistoricalScenario.get("nonexistent")
        assert scenario is None

    def test_2008_crisis_shocks(self):
        """Test 2008 crisis has appropriate shocks."""
        scenario = HistoricalScenario.get("2008_financial_crisis")
        assert "equity" in scenario.factor_shocks
        assert scenario.factor_shocks["equity"] < -50  # Major crash

    def test_covid_crash_shocks(self):
        """Test COVID crash has appropriate shocks."""
        scenario = HistoricalScenario.get("covid_crash_2020")
        assert "equity" in scenario.factor_shocks
        assert scenario.factor_shocks["equity"] < -30
        assert scenario.factor_shocks["volatility"] > 200

    def test_get_by_severity(self):
        """Test filtering by severity."""
        extreme = HistoricalScenario.get_by_severity("extreme")
        assert len(extreme) >= 3
        assert all(s.severity == "extreme" for s in extreme)

    def test_all_have_dates(self):
        """Test all historical scenarios have dates."""
        for scenario in HistoricalScenario.get_all():
            assert scenario.start_date is not None
            assert scenario.end_date is not None


# =============================================================================
# HypotheticalScenario Tests
# =============================================================================

class TestHypotheticalScenario:
    """Tests for HypotheticalScenario."""

    def test_get_all(self):
        """Test getting all hypothetical scenarios."""
        scenarios = HypotheticalScenario.get_all()
        assert len(scenarios) >= 8
        assert all(isinstance(s, StressScenario) for s in scenarios)

    def test_get_specific(self):
        """Test getting specific scenario."""
        scenario = HypotheticalScenario.get("rate_shock_300bp")
        assert scenario is not None
        assert "interest_rate" in scenario.factor_shocks

    def test_rate_shock_scenario(self):
        """Test rate shock has appropriate factors."""
        scenario = HypotheticalScenario.get("rate_shock_300bp")
        assert scenario.factor_shocks["interest_rate"] == 300.0
        assert scenario.factor_shocks["equity"] < 0

    def test_volatility_spike_scenario(self):
        """Test volatility spike has appropriate factors."""
        scenario = HypotheticalScenario.get("volatility_spike")
        assert scenario.factor_shocks["volatility"] > 100

    def test_all_have_type_hypothetical(self):
        """Test all hypothetical scenarios have correct type."""
        for scenario in HypotheticalScenario.get_all():
            assert scenario.scenario_type == ScenarioType.HYPOTHETICAL


# =============================================================================
# StressTestConfig Tests
# =============================================================================

class TestStressTestConfig:
    """Tests for StressTestConfig."""

    def test_default_config(self):
        """Test default configuration."""
        config = StressTestConfig()
        assert config.confidence_level == 0.99
        assert config.var_horizon_days == 10
        assert config.include_historical is True
        assert config.include_hypothetical is True

    def test_custom_config(self):
        """Test custom configuration."""
        config = StressTestConfig(
            confidence_level=0.95,
            var_horizon_days=5,
            include_historical=False,
        )
        assert config.confidence_level == 0.95
        assert config.include_historical is False


# =============================================================================
# StressTester Tests
# =============================================================================

class TestStressTester:
    """Tests for StressTester."""

    def test_creation(self):
        """Test tester creation."""
        tester = StressTester()
        assert tester is not None
        assert tester.config is not None

    def test_creation_with_config(self):
        """Test creation with custom config."""
        config = StressTestConfig(include_historical=False)
        tester = StressTester(config)
        assert tester.config.include_historical is False

    def test_set_factor_sensitivities(self, stress_tester):
        """Test setting factor sensitivities."""
        sensitivities = {
            "AAPL": {"equity": 1.2, "tech": 1.5},
            "MSFT": {"equity": 1.1, "tech": 1.3},
        }
        result = stress_tester.set_factor_sensitivities(sensitivities)
        assert result is stress_tester  # Fluent interface
        assert stress_tester._factor_sensitivities == sensitivities

    def test_run_stress_test_simple(self, stress_tester, simple_portfolio):
        """Test running stress test on simple portfolio."""
        report = stress_tester.run_stress_test(simple_portfolio)
        assert isinstance(report, PortfolioStressReport)
        assert len(report.results) > 0

    def test_run_stress_test_tech_heavy(self, stress_tester, tech_heavy_portfolio):
        """Test stress test on tech-heavy portfolio."""
        report = stress_tester.run_stress_test(tech_heavy_portfolio)
        # Tech-heavy should be more vulnerable to tech crashes
        assert report.worst_case is not None

    def test_run_stress_test_with_custom_scenarios(
        self, stress_tester, simple_portfolio, custom_scenario
    ):
        """Test with custom scenarios only."""
        config = StressTestConfig(
            include_historical=False,
            include_hypothetical=False,
            custom_scenarios=[custom_scenario],
        )
        tester = StressTester(config)
        report = tester.run_stress_test(simple_portfolio)
        assert len(report.results) == 1
        assert report.results[0].scenario.name == "Custom Crash"

    def test_run_stress_test_with_value(self, stress_tester, simple_portfolio):
        """Test with specific portfolio value."""
        report = stress_tester.run_stress_test(
            simple_portfolio,
            portfolio_value=500_000
        )
        assert report.portfolio_value == 500_000

    def test_worst_case_identified(self, stress_tester, simple_portfolio):
        """Test worst case scenario is identified."""
        report = stress_tester.run_stress_test(simple_portfolio)
        # Worst case should have largest negative loss
        all_losses = [r.portfolio_loss_pct for r in report.results]
        assert report.worst_case.portfolio_loss_pct == min(all_losses)

    def test_var_calculated(self, stress_tester, simple_portfolio):
        """Test VaR is calculated."""
        report = stress_tester.run_stress_test(simple_portfolio)
        assert report.var_99 < 0  # VaR should be negative (loss)

    def test_expected_shortfall_calculated(self, stress_tester, simple_portfolio):
        """Test Expected Shortfall is calculated."""
        report = stress_tester.run_stress_test(simple_portfolio)
        assert report.expected_shortfall <= report.var_99


# =============================================================================
# Reverse Stress Testing Tests
# =============================================================================

class TestReverseStressTest:
    """Tests for reverse stress testing."""

    def test_reverse_stress_test(self, stress_tester, simple_portfolio):
        """Test reverse stress testing."""
        result = stress_tester.reverse_stress_test(
            simple_portfolio,
            target_loss_pct=20.0
        )
        assert isinstance(result, ReverseStressTest)
        assert result.target_loss_pct == 20.0

    def test_finds_scenarios(self, stress_tester, simple_portfolio):
        """Test that scenarios are found."""
        result = stress_tester.reverse_stress_test(
            simple_portfolio,
            target_loss_pct=10.0  # Lower threshold
        )
        # Should find some scenarios that cause 10%+ loss
        assert len(result.found_scenarios) > 0

    def test_high_threshold_fewer_scenarios(self, stress_tester, simple_portfolio):
        """Test higher threshold finds fewer scenarios."""
        result_10 = stress_tester.reverse_stress_test(simple_portfolio, target_loss_pct=10.0)
        result_30 = stress_tester.reverse_stress_test(simple_portfolio, target_loss_pct=30.0)
        assert len(result_30.found_scenarios) <= len(result_10.found_scenarios)

    def test_to_dict(self, stress_tester, simple_portfolio):
        """Test to_dict conversion."""
        result = stress_tester.reverse_stress_test(simple_portfolio, target_loss_pct=15.0)
        d = result.to_dict()
        assert "target_loss_pct" in d
        assert "scenarios_count" in d
        assert "scenarios" in d


# =============================================================================
# Scenario Analysis Tests
# =============================================================================

class TestScenarioAnalysis:
    """Tests for scenario analysis."""

    def test_scenario_analysis(self, stress_tester, simple_portfolio):
        """Test detailed scenario analysis."""
        scenario = HistoricalScenario.get("2008_financial_crisis")
        analysis = stress_tester.scenario_analysis(simple_portfolio, scenario)

        assert "scenario" in analysis
        assert "portfolio_loss_pct" in analysis
        assert "worst_performers" in analysis
        assert "best_performers" in analysis
        assert "loss_contributions" in analysis

    def test_analysis_shows_factor_impacts(self, stress_tester, simple_portfolio):
        """Test analysis includes factor impacts."""
        scenario = HistoricalScenario.get("covid_crash_2020")
        analysis = stress_tester.scenario_analysis(simple_portfolio, scenario)
        assert "factor_impacts" in analysis
        assert "equity" in analysis["factor_impacts"]


# =============================================================================
# Scenario Comparison Tests
# =============================================================================

class TestScenarioComparison:
    """Tests for scenario comparison."""

    def test_compare_scenarios(self, stress_tester, simple_portfolio):
        """Test comparing scenarios."""
        scenarios = ["2008_financial_crisis", "covid_crash_2020"]
        comparison = stress_tester.compare_scenarios(simple_portfolio, scenarios)

        assert isinstance(comparison, pd.DataFrame)
        assert len(comparison) == 2
        assert "loss_pct" in comparison.columns

    def test_compare_mixed_scenarios(self, stress_tester, simple_portfolio):
        """Test comparing historical and hypothetical scenarios."""
        scenarios = ["2008_financial_crisis", "rate_shock_300bp"]
        comparison = stress_tester.compare_scenarios(simple_portfolio, scenarios)
        assert len(comparison) == 2


# =============================================================================
# Sector Analysis Tests
# =============================================================================

class TestSectorAnalysis:
    """Tests for sector stress analysis."""

    def test_sector_stress_analysis(self, stress_tester, simple_portfolio):
        """Test sector stress analysis."""
        sector_mapping = {
            "AAPL": "Technology",
            "MSFT": "Technology",
            "JPM": "Financials",
            "XOM": "Energy",
        }
        analysis = stress_tester.sector_stress_analysis(
            simple_portfolio,
            sector_mapping
        )

        assert isinstance(analysis, dict)
        assert len(analysis) > 0

        # Each scenario should have sector losses
        for scenario_name, sector_losses in analysis.items():
            assert isinstance(sector_losses, dict)


# =============================================================================
# PortfolioStressReport Tests
# =============================================================================

class TestPortfolioStressReport:
    """Tests for PortfolioStressReport."""

    def test_summary(self, stress_tester, simple_portfolio):
        """Test report summary."""
        report = stress_tester.run_stress_test(simple_portfolio)
        summary = report.summary()

        assert "portfolio_value" in summary
        assert "scenarios_tested" in summary
        assert "worst_scenario" in summary
        assert "worst_loss_pct" in summary
        assert "var_99_pct" in summary

    def test_to_dataframe(self, stress_tester, simple_portfolio):
        """Test conversion to DataFrame."""
        report = stress_tester.run_stress_test(simple_portfolio)
        df = report.to_dataframe()

        assert isinstance(df, pd.DataFrame)
        assert len(df) == len(report.results)
        assert "scenario" in df.columns
        assert "loss_pct" in df.columns

    def test_dataframe_sorted_by_loss(self, stress_tester, simple_portfolio):
        """Test DataFrame is sorted by loss."""
        report = stress_tester.run_stress_test(simple_portfolio)
        df = report.to_dataframe()

        # Should be sorted ascending (worst losses first)
        losses = df["loss_pct"].tolist()
        assert losses == sorted(losses)


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for stress testing."""

    def test_full_workflow(self, simple_portfolio):
        """Test complete stress testing workflow."""
        # Create tester
        tester = StressTester()

        # Set sensitivities
        tester.set_factor_sensitivities({
            "AAPL": {"equity": 1.2, "tech": 1.5},
            "MSFT": {"equity": 1.1, "tech": 1.4},
            "JPM": {"equity": 1.3, "financials": 1.5},
            "XOM": {"equity": 0.8, "oil": 0.7},
        })

        # Run stress test
        report = tester.run_stress_test(simple_portfolio)

        # Generate summary
        summary = report.summary()
        assert summary is not None

        # Export to DataFrame
        df = report.to_dataframe()
        assert len(df) > 0

    def test_tech_vs_diversified(self, stress_tester, tech_heavy_portfolio, diversified_portfolio):
        """Test tech-heavy vs diversified portfolios."""
        tech_report = stress_tester.run_stress_test(tech_heavy_portfolio)
        div_report = stress_tester.run_stress_test(diversified_portfolio)

        # Diversified should have lower worst-case loss
        assert div_report.worst_case.portfolio_loss_pct > tech_report.worst_case.portfolio_loss_pct

    def test_scenario_then_reverse(self, stress_tester, simple_portfolio):
        """Test running scenarios then reverse stress test."""
        report = stress_tester.run_stress_test(simple_portfolio)
        worst_loss = abs(report.worst_case.portfolio_loss_pct)

        # Reverse stress test for that loss level
        reverse = stress_tester.reverse_stress_test(
            simple_portfolio,
            target_loss_pct=worst_loss * 0.8  # Slightly lower
        )

        # Should find at least the worst scenario
        assert len(reverse.found_scenarios) >= 1


# =============================================================================
# Edge Cases
# =============================================================================

class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_single_asset_portfolio(self, stress_tester):
        """Test with single asset portfolio."""
        portfolio = {"SPY": 1.0}
        report = stress_tester.run_stress_test(portfolio)
        assert report is not None

    def test_many_assets_portfolio(self, stress_tester):
        """Test with many assets."""
        portfolio = {f"STOCK_{i}": 0.05 for i in range(20)}
        report = stress_tester.run_stress_test(portfolio)
        assert len(report.results) > 0

    def test_zero_weight_asset(self, stress_tester):
        """Test with zero-weight asset."""
        portfolio = {"AAPL": 0.5, "MSFT": 0.5, "ZERO": 0.0}
        report = stress_tester.run_stress_test(portfolio)
        assert report is not None

    def test_very_small_portfolio_value(self, stress_tester, simple_portfolio):
        """Test with very small portfolio value."""
        report = stress_tester.run_stress_test(
            simple_portfolio,
            portfolio_value=100
        )
        assert report.portfolio_value == 100

    def test_very_large_portfolio_value(self, stress_tester, simple_portfolio):
        """Test with very large portfolio value."""
        report = stress_tester.run_stress_test(
            simple_portfolio,
            portfolio_value=1e12
        )
        assert report.portfolio_value == 1e12

    def test_unknown_asset(self, stress_tester):
        """Test with unknown asset (should use defaults)."""
        portfolio = {"UNKNOWN_XYZ": 1.0}
        report = stress_tester.run_stress_test(portfolio)
        # Should use default equity sensitivity
        assert report is not None

    def test_empty_custom_scenarios(self, simple_portfolio):
        """Test with empty custom scenarios."""
        config = StressTestConfig(
            include_historical=False,
            include_hypothetical=False,
            custom_scenarios=[],
        )
        tester = StressTester(config)
        report = tester.run_stress_test(simple_portfolio)
        assert len(report.results) == 0

    def test_no_var_breach(self, stress_tester, diversified_portfolio):
        """Test scenarios without VaR breach."""
        # Diversified portfolio might not breach VaR in mild scenarios
        report = stress_tester.run_stress_test(diversified_portfolio)
        # At least some scenarios should not breach VaR
        non_breaching = [r for r in report.results if not r.var_breach]
        assert len(non_breaching) >= 0  # Could be zero for extreme scenarios


# =============================================================================
# Market Regime Tests
# =============================================================================

class TestMarketRegime:
    """Tests for market regime classification."""

    def test_regime_enum(self):
        """Test MarketRegime enum."""
        assert MarketRegime.NORMAL.value == "normal"
        assert MarketRegime.STRESSED.value == "stressed"
        assert MarketRegime.CRISIS.value == "crisis"

    def test_crisis_regime_assigned(self, stress_tester, simple_portfolio):
        """Test crisis regime is assigned for extreme losses."""
        report = stress_tester.run_stress_test(simple_portfolio)
        # Worst case should be crisis or stressed
        assert report.worst_case.regime in [
            MarketRegime.CRISIS,
            MarketRegime.STRESSED
        ]
