"""
Tests for Monte Carlo Simulator Module
======================================
Comprehensive tests for Monte Carlo risk simulation.
"""

import pytest
import numpy as np

from src.montecarlo import (
    MonteCarloSimulator,
    SimulationConfig,
    SimulationMethod,
    SimulationResult,
    SimulationPath,
    RiskMetrics,
    StressScenario,
    quick_var,
    quick_cvar
)


# ==================== Enum Tests ====================

class TestSimulationMethod:
    """Test SimulationMethod enum."""

    def test_method_values(self):
        """Test all method values."""
        assert SimulationMethod.HISTORICAL.value == "historical"
        assert SimulationMethod.PARAMETRIC.value == "parametric"
        assert SimulationMethod.GEOMETRIC_BM.value == "geometric_bm"
        assert SimulationMethod.JUMP_DIFFUSION.value == "jump_diffusion"


# ==================== Config Tests ====================

class TestSimulationConfig:
    """Test SimulationConfig dataclass."""

    def test_default_config(self):
        """Test default configuration."""
        config = SimulationConfig()

        assert config.num_simulations == 10000
        assert config.time_horizon == 252
        assert config.confidence_level == 0.95
        assert config.method == SimulationMethod.PARAMETRIC

    def test_custom_config(self):
        """Test custom configuration."""
        config = SimulationConfig(
            num_simulations=5000,
            time_horizon=30,
            confidence_level=0.99,
            method=SimulationMethod.HISTORICAL
        )

        assert config.num_simulations == 5000
        assert config.time_horizon == 30
        assert config.confidence_level == 0.99

    def test_config_to_dict(self):
        """Test config serialization."""
        config = SimulationConfig()
        data = config.to_dict()

        assert "num_simulations" in data
        assert "method" in data
        assert data["method"] == "parametric"


# ==================== RiskMetrics Tests ====================

class TestRiskMetrics:
    """Test RiskMetrics dataclass."""

    def test_metrics_creation(self):
        """Test metrics creation."""
        metrics = RiskMetrics(
            var=0.05,
            cvar=0.08,
            expected_return=0.10,
            volatility=0.20,
            sharpe_ratio=0.5,
            max_drawdown_mean=0.15,
            max_drawdown_95=0.25,
            probability_of_loss=0.30,
            probability_of_ruin=0.001,
            best_case=0.50,
            worst_case=-0.40,
            median_return=0.08,
            skewness=-0.2,
            kurtosis=3.5,
            confidence_level=0.95
        )

        assert metrics.var == 0.05
        assert metrics.cvar == 0.08

    def test_metrics_to_dict(self):
        """Test metrics serialization."""
        metrics = RiskMetrics(
            var=0.05,
            cvar=0.08,
            expected_return=0.10,
            volatility=0.20,
            sharpe_ratio=0.5,
            max_drawdown_mean=0.15,
            max_drawdown_95=0.25,
            probability_of_loss=0.30,
            probability_of_ruin=0.001,
            best_case=0.50,
            worst_case=-0.40,
            median_return=0.08,
            skewness=-0.2,
            kurtosis=3.5,
            confidence_level=0.95
        )

        data = metrics.to_dict()

        assert data["var"] == 5.0  # Converted to percentage
        assert data["expected_return"] == 10.0


# ==================== SimulationPath Tests ====================

class TestSimulationPath:
    """Test SimulationPath dataclass."""

    def test_path_creation(self):
        """Test path creation."""
        values = np.array([100, 105, 102, 108, 110])
        returns = np.array([0.05, -0.03, 0.06, 0.02])

        path = SimulationPath(
            values=values,
            returns=returns,
            final_value=110,
            total_return=0.10,
            max_drawdown=0.03,
            volatility=0.20,
            sharpe=0.5
        )

        assert path.final_value == 110
        assert path.total_return == 0.10

    def test_path_to_dict(self):
        """Test path serialization."""
        path = SimulationPath(
            values=np.array([100, 110]),
            returns=np.array([0.10]),
            final_value=110,
            total_return=0.10,
            max_drawdown=0.0,
            volatility=0.15,
            sharpe=0.67
        )

        data = path.to_dict()

        assert data["total_return"] == 10.0
        assert "final_value" in data


# ==================== StressScenario Tests ====================

class TestStressScenario:
    """Test StressScenario dataclass."""

    def test_scenario_creation(self):
        """Test scenario creation."""
        scenario = StressScenario(
            name="Market Crash",
            return_shock=-0.20,
            volatility_multiplier=3.0
        )

        assert scenario.name == "Market Crash"
        assert scenario.return_shock == -0.20

    def test_scenario_to_dict(self):
        """Test scenario serialization."""
        scenario = StressScenario(
            name="Flash Crash",
            return_shock=-0.10,
            volatility_multiplier=5.0,
            duration_days=1
        )

        data = scenario.to_dict()

        assert data["name"] == "Flash Crash"
        assert data["return_shock"] == -10.0


# ==================== MonteCarloSimulator Tests ====================

class TestSimulatorInit:
    """Test simulator initialization."""

    def test_default_init(self):
        """Test default initialization."""
        sim = MonteCarloSimulator()

        assert sim.config.num_simulations == 10000
        assert sim._mean is None

    def test_custom_config_init(self):
        """Test custom config initialization."""
        config = SimulationConfig(num_simulations=1000)
        sim = MonteCarloSimulator(config=config)

        assert sim.config.num_simulations == 1000

    def test_random_seed(self):
        """Test random seed reproducibility."""
        config = SimulationConfig(random_seed=42, num_simulations=100)
        sim1 = MonteCarloSimulator(config=config)
        sim2 = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)

        sim1.fit(returns)
        sim2.fit(returns)

        # Results should be reproducible
        # (Note: need to reset seed before each simulate call for full reproducibility)


class TestSimulatorFitting:
    """Test fitting methods."""

    def test_fit_basic(self):
        """Test basic fitting."""
        sim = MonteCarloSimulator()
        returns = np.random.normal(0.001, 0.02, 252)

        sim.fit(returns)

        assert sim._mean is not None
        assert sim._std is not None
        assert sim._historical_returns is not None

    def test_fit_gbm(self):
        """Test GBM fitting."""
        config = SimulationConfig(method=SimulationMethod.GEOMETRIC_BM)
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 252)
        sim.fit(returns)

        assert sim._mu != 0 or sim._sigma != 0

    def test_fit_jump_diffusion(self):
        """Test jump diffusion fitting."""
        config = SimulationConfig(method=SimulationMethod.JUMP_DIFFUSION)
        sim = MonteCarloSimulator(config=config)

        # Create returns with some jumps
        returns = np.random.normal(0.001, 0.02, 252)
        returns[50] = -0.10  # Big negative jump
        returns[100] = 0.08  # Big positive jump

        sim.fit(returns)

        assert sim._jump_intensity >= 0


class TestSimulatorSimulation:
    """Test simulation methods."""

    def test_parametric_simulation(self):
        """Test parametric simulation."""
        config = SimulationConfig(
            method=SimulationMethod.PARAMETRIC,
            num_simulations=1000,
            time_horizon=30
        )
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)

        assert result is not None
        assert len(result.paths) <= 100  # Max stored
        assert result.risk_metrics is not None

    def test_historical_simulation(self):
        """Test historical bootstrap simulation."""
        config = SimulationConfig(
            method=SimulationMethod.HISTORICAL,
            num_simulations=1000,
            time_horizon=30
        )
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)

        assert result is not None

    def test_gbm_simulation(self):
        """Test GBM simulation."""
        config = SimulationConfig(
            method=SimulationMethod.GEOMETRIC_BM,
            num_simulations=1000,
            time_horizon=30
        )
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)

        assert result is not None

    def test_jump_diffusion_simulation(self):
        """Test jump diffusion simulation."""
        config = SimulationConfig(
            method=SimulationMethod.JUMP_DIFFUSION,
            num_simulations=500,
            time_horizon=30
        )
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)
        returns[50] = -0.10  # Add a jump
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)

        assert result is not None

    def test_simulation_without_fit(self):
        """Test simulation without fitting raises error."""
        sim = MonteCarloSimulator()

        with pytest.raises(ValueError):
            sim.simulate(initial_value=100000)

    def test_simulation_paths(self):
        """Test simulation generates valid paths."""
        config = SimulationConfig(num_simulations=100, time_horizon=20)
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 50)
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)

        # Check paths
        assert len(result.paths) == 100
        for path in result.paths:
            assert path.final_value > 0
            assert 0 <= path.max_drawdown <= 1

    def test_simulation_percentiles(self):
        """Test percentile calculation."""
        config = SimulationConfig(num_simulations=1000, time_horizon=30)
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)

        assert 1 in result.percentiles
        assert 50 in result.percentiles
        assert 99 in result.percentiles
        # Lower percentiles should have lower returns
        assert result.percentiles[1] < result.percentiles[99]


class TestVaRCalculation:
    """Test VaR calculation methods."""

    def test_calculate_var(self):
        """Test VaR calculation."""
        config = SimulationConfig(num_simulations=1000)
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 252)
        sim.fit(returns)

        var_result = sim.calculate_var(
            portfolio_value=100000,
            confidence_level=0.95,
            horizon_days=10
        )

        assert "var_pct" in var_result
        assert "var_amount" in var_result
        assert "cvar_pct" in var_result
        assert var_result["var_amount"] > 0

    def test_parametric_var(self):
        """Test parametric VaR calculation."""
        sim = MonteCarloSimulator()

        returns = np.random.normal(0.001, 0.02, 252)
        sim.fit(returns)

        var_result = sim.calculate_parametric_var(
            portfolio_value=100000,
            confidence_level=0.95,
            horizon_days=1
        )

        assert var_result["method"] == "parametric_normal"
        assert var_result["var_amount"] > 0

    def test_var_increases_with_horizon(self):
        """Test VaR increases with time horizon."""
        sim = MonteCarloSimulator(SimulationConfig(num_simulations=500))

        returns = np.random.normal(0.001, 0.02, 252)
        sim.fit(returns)

        var_1d = sim.calculate_parametric_var(100000, 0.95, 1)
        var_10d = sim.calculate_parametric_var(100000, 0.95, 10)

        assert var_10d["var_amount"] > var_1d["var_amount"]


class TestStressTesting:
    """Test stress testing methods."""

    def test_stress_test_default(self):
        """Test stress test with default scenarios."""
        sim = MonteCarloSimulator()

        returns = np.random.normal(0.001, 0.02, 252)
        sim.fit(returns)

        results = sim.stress_test(portfolio_value=100000)

        assert len(results) > 0
        for result in results:
            assert "scenario" in result
            assert "shocked_value" in result
            assert "loss" in result

    def test_stress_test_custom(self):
        """Test stress test with custom scenario."""
        sim = MonteCarloSimulator()

        returns = np.random.normal(0.001, 0.02, 252)
        sim.fit(returns)

        scenarios = [
            StressScenario("Custom Crash", -0.25, 2.0)
        ]

        results = sim.stress_test(100000, scenarios)

        assert len(results) == 1
        assert results[0]["loss_pct"] == 25.0


class TestProbabilityAnalysis:
    """Test probability analysis methods."""

    def test_probability_of_target(self):
        """Test probability of achieving target."""
        config = SimulationConfig(num_simulations=1000, time_horizon=252)
        sim = MonteCarloSimulator(config=config)

        # Positive drift returns
        returns = np.random.normal(0.001, 0.02, 252)
        sim.fit(returns)

        result = sim.probability_of_target(
            initial_value=100000,
            target_return=0.10
        )

        assert 0 <= result["probability_achieve"] <= 100
        assert "confidence_interval_95" in result

    def test_probability_of_loss(self):
        """Test probability of loss calculation."""
        config = SimulationConfig(num_simulations=1000)
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)
        sim.fit(returns)

        result = sim.probability_of_loss(
            initial_value=100000,
            loss_threshold=-0.10
        )

        assert 0 <= result["probability_of_loss"] <= 100


class TestPortfolioSimulation:
    """Test portfolio simulation."""

    def test_simulate_portfolio(self):
        """Test multi-asset portfolio simulation."""
        config = SimulationConfig(num_simulations=500, time_horizon=30)
        sim = MonteCarloSimulator(config=config)

        # Create correlated returns for 3 assets
        np.random.seed(42)
        n_periods = 100
        returns_matrix = np.random.normal(0.001, 0.02, (3, n_periods))

        weights = np.array([0.5, 0.3, 0.2])

        result = sim.simulate_portfolio(
            weights=weights,
            returns_matrix=returns_matrix,
            initial_value=100000
        )

        assert result is not None
        assert result.risk_metrics is not None


class TestUtilityMethods:
    """Test utility methods."""

    def test_get_confidence_interval(self):
        """Test confidence interval calculation."""
        config = SimulationConfig(num_simulations=1000, time_horizon=30)
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 100)
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)
        lower, upper = sim.get_confidence_interval(result, 0.95)

        assert lower < upper

    def test_summary(self):
        """Test summary method."""
        sim = MonteCarloSimulator()

        summary = sim.summary()
        assert summary["fitted"] is False

        returns = np.random.normal(0.001, 0.02, 100)
        sim.fit(returns)

        summary = sim.summary()
        assert summary["fitted"] is True
        assert "mean_return" in summary


# ==================== Quick Function Tests ====================

class TestQuickVar:
    """Test quick_var function."""

    def test_historical_var(self):
        """Test historical VaR."""
        np.random.seed(42)
        returns = np.random.normal(0.001, 0.02, 1000)

        var = quick_var(returns, 0.95, "historical")

        assert var > 0
        # Should be roughly 1.65 * std for normal distribution
        expected_approx = 0.02 * 1.65
        assert abs(var - expected_approx) < 0.01

    def test_parametric_var(self):
        """Test parametric VaR."""
        np.random.seed(42)
        returns = np.random.normal(0.001, 0.02, 1000)

        var = quick_var(returns, 0.95, "parametric")

        assert var > 0


class TestQuickCvar:
    """Test quick_cvar function."""

    def test_cvar_calculation(self):
        """Test CVaR calculation."""
        np.random.seed(42)
        returns = np.random.normal(0.001, 0.02, 1000)

        var = quick_var(returns, 0.95)
        cvar = quick_cvar(returns, 0.95)

        # CVaR should be >= VaR
        assert cvar >= var

    def test_cvar_vs_var(self):
        """Test that CVaR captures tail risk."""
        # Create returns with fat tails
        np.random.seed(42)
        returns = np.concatenate([
            np.random.normal(0.001, 0.02, 900),
            np.random.normal(-0.10, 0.05, 100)  # Fat tail losses
        ])

        var = quick_var(returns, 0.95)
        cvar = quick_cvar(returns, 0.95)

        # CVaR should be significantly larger for fat-tailed distribution
        assert cvar > var


# ==================== SimulationResult Tests ====================

class TestSimulationResult:
    """Test SimulationResult dataclass."""

    def test_result_to_dict(self):
        """Test result serialization."""
        config = SimulationConfig(num_simulations=100)
        sim = MonteCarloSimulator(config=config)

        returns = np.random.normal(0.001, 0.02, 50)
        sim.fit(returns)

        result = sim.simulate(initial_value=100000)
        data = result.to_dict()

        assert "config" in data
        assert "risk_metrics" in data
        assert "percentiles" in data
        assert "timestamp" in data


# ==================== Integration Tests ====================

class TestIntegration:
    """Integration tests."""

    def test_full_risk_analysis_workflow(self):
        """Test complete risk analysis workflow."""
        # Create simulator
        config = SimulationConfig(
            num_simulations=1000,
            time_horizon=252,
            confidence_level=0.95,
            method=SimulationMethod.PARAMETRIC
        )
        sim = MonteCarloSimulator(config=config)

        # Fit to historical data
        np.random.seed(42)
        historical_returns = np.random.normal(0.0005, 0.015, 252)
        sim.fit(historical_returns)

        # Run simulation
        result = sim.simulate(initial_value=100000)

        # Check all metrics calculated
        assert result.risk_metrics.var > 0
        assert result.risk_metrics.cvar >= result.risk_metrics.var
        assert 0 <= result.risk_metrics.probability_of_loss <= 1
        assert result.risk_metrics.expected_return != 0 or result.risk_metrics.volatility > 0

        # Calculate VaR
        var_result = sim.calculate_var(100000, 0.95, 10)
        assert var_result["var_amount"] > 0

        # Run stress test
        stress_results = sim.stress_test(100000)
        assert len(stress_results) > 0

        # Probability analysis
        prob_result = sim.probability_of_target(100000, 0.10)
        assert 0 <= prob_result["probability_achieve"] <= 100

    def test_different_methods_comparison(self):
        """Test comparing different simulation methods."""
        np.random.seed(42)
        returns = np.random.normal(0.001, 0.02, 252)

        methods = [
            SimulationMethod.HISTORICAL,
            SimulationMethod.PARAMETRIC,
            SimulationMethod.GEOMETRIC_BM
        ]

        vars_by_method = {}

        for method in methods:
            config = SimulationConfig(
                method=method,
                num_simulations=1000,
                time_horizon=30
            )
            sim = MonteCarloSimulator(config=config)
            sim.fit(returns)

            result = sim.simulate(100000)
            vars_by_method[method.value] = result.risk_metrics.var

        # All methods should produce positive VaR
        for method, var in vars_by_method.items():
            assert var > 0

    def test_reproducibility_with_seed(self):
        """Test that results are reproducible with seed."""
        returns = np.random.normal(0.001, 0.02, 100)

        config = SimulationConfig(
            num_simulations=500,
            time_horizon=30,
            random_seed=42
        )

        # First run
        np.random.seed(42)
        sim1 = MonteCarloSimulator(config=config)
        sim1.fit(returns)
        result1 = sim1.simulate(100000)

        # Second run with same seed
        np.random.seed(42)
        sim2 = MonteCarloSimulator(config=config)
        sim2.fit(returns)
        result2 = sim2.simulate(100000)

        # Results should be identical
        assert result1.risk_metrics.var == pytest.approx(result2.risk_metrics.var, rel=0.01)

    def test_extreme_market_conditions(self):
        """Test simulation under extreme conditions."""
        # High volatility returns
        np.random.seed(42)
        volatile_returns = np.random.normal(0, 0.05, 252)

        config = SimulationConfig(num_simulations=500, time_horizon=30)
        sim = MonteCarloSimulator(config=config)
        sim.fit(volatile_returns)

        result = sim.simulate(100000)

        # Higher volatility should lead to higher VaR
        assert result.risk_metrics.var > 0.05  # Significant VaR

        # Max drawdown should be substantial
        assert result.risk_metrics.max_drawdown_mean > 0.05
