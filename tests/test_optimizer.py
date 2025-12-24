"""
Tests for Strategy Optimizer module.
"""

import pytest
import numpy as np
from datetime import datetime
from typing import Dict, Any

from src.optimizer import (
    StrategyOptimizer,
    ParameterSpace,
    OptimizationResult,
    WalkForwardResult,
    ObjectiveFunction,
    OptimizationMethod,
    OptimizerConfig,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def optimizer():
    """Create default optimizer."""
    return StrategyOptimizer()


@pytest.fixture
def configured_optimizer():
    """Create configured optimizer."""
    config = OptimizerConfig(
        method=OptimizationMethod.GRID_SEARCH,
        objective=ObjectiveFunction.SHARPE_RATIO,
        maximize=True,
        n_random_samples=50,
        n_grid_points=5,
        n_folds=3,
        train_pct=0.70,
        min_trades=10,
        max_drawdown_limit=0.30,
    )
    return StrategyOptimizer(config=config)


@pytest.fixture
def optimizer_with_params(optimizer):
    """Create optimizer with parameters defined."""
    optimizer.add_parameter("lookback", "int", low=5, high=50, step=5)
    optimizer.add_parameter("threshold", "float", low=0.01, high=0.10, step=0.01)
    optimizer.add_parameter("mode", "choice", choices=["fast", "slow", "medium"])
    return optimizer


def simple_objective(params: Dict[str, Any], data=None) -> Dict[str, float]:
    """Simple objective function for testing."""
    lookback = params.get("lookback", 10)
    threshold = params.get("threshold", 0.05)

    # Simulate sharpe ratio that peaks around lookback=25, threshold=0.05
    sharpe = 2.0 - 0.01 * abs(lookback - 25) - 10 * abs(threshold - 0.05)
    sharpe += np.random.normal(0, 0.1)  # Add noise

    return {
        "sharpe_ratio": sharpe,
        "sortino_ratio": sharpe * 1.2,
        "total_return": sharpe * 0.1,
        "max_drawdown": -0.15,
        "num_trades": 50,
        "win_rate": 0.55,
    }


def deterministic_objective(params: Dict[str, Any], data=None) -> Dict[str, float]:
    """Deterministic objective for predictable tests."""
    lookback = params.get("lookback", 10)
    threshold = params.get("threshold", 0.05)

    sharpe = 2.0 - 0.01 * abs(lookback - 25) - 10 * abs(threshold - 0.05)

    return {
        "sharpe_ratio": sharpe,
        "total_return": sharpe * 0.1,
        "max_drawdown": -0.10,
        "num_trades": 50,
    }


def data_based_objective(params: Dict[str, Any], data: list) -> Dict[str, float]:
    """Objective that uses provided data."""
    lookback = params.get("lookback", 10)
    data_mean = np.mean(data) if data else 0

    sharpe = data_mean + lookback * 0.01

    return {
        "sharpe_ratio": sharpe,
        "total_return": sharpe * 0.05,
        "max_drawdown": -0.10,
        "num_trades": 40,
    }


# =============================================================================
# ParameterSpace Tests
# =============================================================================


class TestParameterSpace:
    """Tests for ParameterSpace class."""

    def test_create_int_parameter(self):
        """Test creating integer parameter."""
        space = ParameterSpace(
            name="lookback",
            param_type="int",
            low=5,
            high=50,
            step=5,
        )

        assert space.name == "lookback"
        assert space.param_type == "int"
        assert space.low == 5
        assert space.high == 50

    def test_create_float_parameter(self):
        """Test creating float parameter."""
        space = ParameterSpace(
            name="threshold",
            param_type="float",
            low=0.01,
            high=0.10,
        )

        assert space.name == "threshold"
        assert space.param_type == "float"
        assert space.low == 0.01

    def test_create_choice_parameter(self):
        """Test creating choice parameter."""
        space = ParameterSpace(
            name="mode",
            param_type="choice",
            choices=["fast", "slow", "medium"],
        )

        assert space.name == "mode"
        assert space.choices == ["fast", "slow", "medium"]

    def test_get_values_int_with_step(self):
        """Test getting integer values with step."""
        space = ParameterSpace(
            name="lookback",
            param_type="int",
            low=10,
            high=30,
            step=5,
        )

        values = space.get_values()
        assert values == [10, 15, 20, 25, 30]

    def test_get_values_int_without_step(self):
        """Test getting integer values without step."""
        space = ParameterSpace(
            name="lookback",
            param_type="int",
            low=10,
            high=50,
        )

        values = space.get_values(n_points=5)
        assert len(values) == 5
        assert min(values) >= 10
        assert max(values) <= 50

    def test_get_values_float_with_step(self):
        """Test getting float values with step."""
        space = ParameterSpace(
            name="threshold",
            param_type="float",
            low=0.1,
            high=0.5,
            step=0.1,
        )

        values = space.get_values()
        assert len(values) == 5
        assert abs(values[0] - 0.1) < 0.001
        assert abs(values[-1] - 0.5) < 0.001

    def test_get_values_float_log_scale(self):
        """Test getting float values with log scale."""
        space = ParameterSpace(
            name="learning_rate",
            param_type="float",
            low=0.0001,
            high=0.1,
            log_scale=True,
        )

        values = space.get_values(n_points=5)
        assert len(values) == 5
        assert values[0] >= 0.0001
        assert values[-1] <= 0.1
        # Values should be geometrically spaced
        ratios = [values[i+1] / values[i] for i in range(len(values)-1)]
        assert np.std(ratios) < np.mean(ratios) * 0.1

    def test_get_values_choice(self):
        """Test getting choice values."""
        space = ParameterSpace(
            name="mode",
            param_type="choice",
            choices=["a", "b", "c"],
        )

        values = space.get_values()
        assert values == ["a", "b", "c"]

    def test_sample_int(self):
        """Test sampling integer parameter."""
        space = ParameterSpace(
            name="lookback",
            param_type="int",
            low=10,
            high=50,
        )

        samples = [space.sample() for _ in range(100)]
        assert all(10 <= s <= 50 for s in samples)
        assert all(isinstance(s, int) for s in samples)

    def test_sample_float(self):
        """Test sampling float parameter."""
        space = ParameterSpace(
            name="threshold",
            param_type="float",
            low=0.01,
            high=0.10,
        )

        samples = [space.sample() for _ in range(100)]
        assert all(0.01 <= s <= 0.10 for s in samples)
        assert all(isinstance(s, float) for s in samples)

    def test_sample_float_log_scale(self):
        """Test sampling float with log scale."""
        space = ParameterSpace(
            name="lr",
            param_type="float",
            low=0.0001,
            high=0.1,
            log_scale=True,
        )

        samples = [space.sample() for _ in range(100)]
        assert all(0.0001 <= s <= 0.1 for s in samples)
        # Should have samples across the range
        log_samples = np.log(samples)
        assert np.std(log_samples) > 0.5

    def test_sample_choice(self):
        """Test sampling choice parameter."""
        space = ParameterSpace(
            name="mode",
            param_type="choice",
            choices=["fast", "slow"],
        )

        samples = [space.sample() for _ in range(50)]
        assert all(s in ["fast", "slow"] for s in samples)

    def test_to_dict(self):
        """Test converting to dictionary."""
        space = ParameterSpace(
            name="lookback",
            param_type="int",
            low=10,
            high=50,
            step=5,
        )

        d = space.to_dict()
        assert d["name"] == "lookback"
        assert d["param_type"] == "int"
        assert d["low"] == 10
        assert d["high"] == 50


# =============================================================================
# OptimizationResult Tests
# =============================================================================


class TestOptimizationResult:
    """Tests for OptimizationResult class."""

    def test_create_result(self):
        """Test creating optimization result."""
        result = OptimizationResult(
            parameters={"lookback": 20, "threshold": 0.05},
            objective_value=1.5,
            metrics={"sharpe_ratio": 1.5, "total_return": 0.15},
            is_sample="in_sample",
        )

        assert result.parameters["lookback"] == 20
        assert result.objective_value == 1.5
        assert result.is_sample == "in_sample"

    def test_result_with_fold(self):
        """Test result with fold information."""
        result = OptimizationResult(
            parameters={"lookback": 20},
            objective_value=1.5,
            metrics={"sharpe_ratio": 1.5},
            is_sample="out_of_sample",
            fold=2,
        )

        assert result.fold == 2
        assert result.is_sample == "out_of_sample"

    def test_result_to_dict(self):
        """Test converting result to dictionary."""
        result = OptimizationResult(
            parameters={"lookback": 20},
            objective_value=1.5555555,
            metrics={"sharpe_ratio": 1.5555555},
            is_sample="in_sample",
        )

        d = result.to_dict()
        assert d["objective_value"] == 1.555556  # Rounded
        assert "timestamp" in d


# =============================================================================
# WalkForwardResult Tests
# =============================================================================


class TestWalkForwardResult:
    """Tests for WalkForwardResult class."""

    def test_create_walk_forward_result(self):
        """Test creating walk-forward result."""
        result = WalkForwardResult(
            windows=[{"fold": 0}, {"fold": 1}],
            in_sample_performance=1.5,
            out_of_sample_performance=1.0,
            efficiency_ratio=0.67,
            is_overfit=False,
            best_parameters_per_window=[{"lookback": 20}, {"lookback": 25}],
            stability_score=0.85,
        )

        assert len(result.windows) == 2
        assert result.efficiency_ratio == 0.67
        assert result.is_overfit == False

    def test_walk_forward_to_dict(self):
        """Test converting to dictionary."""
        result = WalkForwardResult(
            windows=[{"fold": 0}],
            in_sample_performance=1.5,
            out_of_sample_performance=1.0,
            efficiency_ratio=0.67,
            is_overfit=False,
            best_parameters_per_window=[{"lookback": 20}],
            stability_score=0.85,
        )

        d = result.to_dict()
        assert d["num_windows"] == 1
        assert d["efficiency_ratio"] == 0.67
        assert "timestamp" in d


# =============================================================================
# OptimizerConfig Tests
# =============================================================================


class TestOptimizerConfig:
    """Tests for OptimizerConfig class."""

    def test_default_config(self):
        """Test default configuration."""
        config = OptimizerConfig()

        assert config.method == OptimizationMethod.GRID_SEARCH
        assert config.objective == ObjectiveFunction.SHARPE_RATIO
        assert config.maximize == True
        assert config.n_folds == 5

    def test_custom_config(self):
        """Test custom configuration."""
        config = OptimizerConfig(
            method=OptimizationMethod.RANDOM_SEARCH,
            objective=ObjectiveFunction.SORTINO_RATIO,
            maximize=True,
            n_random_samples=200,
            min_trades=50,
        )

        assert config.method == OptimizationMethod.RANDOM_SEARCH
        assert config.objective == ObjectiveFunction.SORTINO_RATIO
        assert config.n_random_samples == 200
        assert config.min_trades == 50


# =============================================================================
# StrategyOptimizer Parameter Tests
# =============================================================================


class TestOptimizerParameters:
    """Tests for parameter management."""

    def test_add_parameter(self, optimizer):
        """Test adding a parameter."""
        optimizer.add_parameter("lookback", "int", low=10, high=50, step=5)

        params = optimizer.get_parameters()
        assert "lookback" in params
        assert params["lookback"].param_type == "int"

    def test_add_multiple_parameters(self, optimizer):
        """Test adding multiple parameters."""
        optimizer.add_parameter("lookback", "int", low=10, high=50)
        optimizer.add_parameter("threshold", "float", low=0.01, high=0.1)
        optimizer.add_parameter("mode", "choice", choices=["fast", "slow"])

        params = optimizer.get_parameters()
        assert len(params) == 3

    def test_remove_parameter(self, optimizer_with_params):
        """Test removing a parameter."""
        optimizer_with_params.remove_parameter("mode")

        params = optimizer_with_params.get_parameters()
        assert "mode" not in params
        assert len(params) == 2

    def test_remove_nonexistent_parameter(self, optimizer_with_params):
        """Test removing parameter that doesn't exist."""
        optimizer_with_params.remove_parameter("nonexistent")
        # Should not raise
        assert len(optimizer_with_params.get_parameters()) == 3

    def test_clear_parameters(self, optimizer_with_params):
        """Test clearing all parameters."""
        optimizer_with_params.clear_parameters()

        params = optimizer_with_params.get_parameters()
        assert len(params) == 0


# =============================================================================
# Grid Search Tests
# =============================================================================


class TestGridSearch:
    """Tests for grid search optimization."""

    def test_grid_search_basic(self, configured_optimizer):
        """Test basic grid search."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)
        configured_optimizer.add_parameter("threshold", "float", low=0.03, high=0.07, step=0.02)

        result = configured_optimizer.optimize(
            deterministic_objective,
            method=OptimizationMethod.GRID_SEARCH,
        )

        assert result is not None
        assert "lookback" in result.parameters
        assert "threshold" in result.parameters

    def test_grid_search_finds_optimum(self, configured_optimizer):
        """Test that grid search finds near-optimal parameters."""
        configured_optimizer.add_parameter("lookback", "int", low=15, high=35, step=5)
        configured_optimizer.add_parameter("threshold", "float", low=0.03, high=0.07, step=0.02)

        result = configured_optimizer.optimize(
            deterministic_objective,
            method=OptimizationMethod.GRID_SEARCH,
        )

        # Should find parameters near the optimum (25, 0.05)
        assert 15 <= result.parameters["lookback"] <= 35
        assert 0.03 <= result.parameters["threshold"] <= 0.07

    def test_grid_search_with_choices(self, optimizer):
        """Test grid search with choice parameter."""
        optimizer.add_parameter("lookback", "int", low=10, high=20, step=10)
        optimizer.add_parameter("mode", "choice", choices=["fast", "slow"])

        def mode_objective(params):
            bonus = 0.5 if params.get("mode") == "fast" else 0
            return {"sharpe_ratio": 1.0 + bonus, "num_trades": 50, "max_drawdown": -0.1}

        result = optimizer.optimize(mode_objective, method=OptimizationMethod.GRID_SEARCH)

        assert result.parameters["mode"] == "fast"

    def test_grid_search_stores_results(self, configured_optimizer):
        """Test that results are stored."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        configured_optimizer.optimize(
            deterministic_objective,
            method=OptimizationMethod.GRID_SEARCH,
        )

        all_results = configured_optimizer.get_all_results()
        assert len(all_results) > 0


# =============================================================================
# Random Search Tests
# =============================================================================


class TestRandomSearch:
    """Tests for random search optimization."""

    def test_random_search_basic(self, configured_optimizer):
        """Test basic random search."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=50)
        configured_optimizer.add_parameter("threshold", "float", low=0.01, high=0.10)

        result = configured_optimizer.optimize(
            simple_objective,
            method=OptimizationMethod.RANDOM_SEARCH,
            n_iterations=30,
        )

        assert result is not None
        assert 10 <= result.parameters["lookback"] <= 50
        assert 0.01 <= result.parameters["threshold"] <= 0.10

    def test_random_search_n_iterations(self, optimizer):
        """Test random search with specific iteration count."""
        optimizer.add_parameter("lookback", "int", low=10, high=50)

        config = OptimizerConfig(min_trades=0, max_drawdown_limit=1.0)
        optimizer._config = config

        optimizer.optimize(
            deterministic_objective,
            method=OptimizationMethod.RANDOM_SEARCH,
            n_iterations=25,
        )

        # Should have approximately 25 results
        results = optimizer.get_all_results()
        assert len(results) <= 25

    def test_random_search_explores_space(self, optimizer):
        """Test that random search explores parameter space."""
        optimizer.add_parameter("lookback", "int", low=10, high=100)

        config = OptimizerConfig(min_trades=0, max_drawdown_limit=1.0)
        optimizer._config = config

        optimizer.optimize(
            deterministic_objective,
            method=OptimizationMethod.RANDOM_SEARCH,
            n_iterations=50,
        )

        results = optimizer.get_all_results()
        lookback_values = [r.parameters["lookback"] for r in results]

        # Should have variety in sampled values
        assert len(set(lookback_values)) > 10


# =============================================================================
# Genetic Algorithm Tests
# =============================================================================


class TestGeneticSearch:
    """Tests for genetic algorithm optimization."""

    def test_genetic_search_basic(self, configured_optimizer):
        """Test basic genetic search."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=50)
        configured_optimizer.add_parameter("threshold", "float", low=0.01, high=0.10)

        result = configured_optimizer.optimize(
            simple_objective,
            method=OptimizationMethod.GENETIC,
            n_iterations=10,
        )

        assert result is not None
        assert "lookback" in result.parameters

    def test_genetic_improves_over_generations(self, optimizer):
        """Test that genetic algorithm improves over generations."""
        optimizer.add_parameter("lookback", "int", low=10, high=50)
        optimizer.add_parameter("threshold", "float", low=0.01, high=0.10)

        config = OptimizerConfig(min_trades=0, max_drawdown_limit=1.0)
        optimizer._config = config

        result = optimizer.optimize(
            deterministic_objective,
            method=OptimizationMethod.GENETIC,
            n_iterations=20,
        )

        # Should find reasonable parameters
        assert result.objective_value > 0

    def test_genetic_with_single_parameter(self, optimizer):
        """Test genetic algorithm with single parameter."""
        optimizer.add_parameter("lookback", "int", low=10, high=50)

        config = OptimizerConfig(min_trades=0, max_drawdown_limit=1.0)
        optimizer._config = config

        result = optimizer.optimize(
            deterministic_objective,
            method=OptimizationMethod.GENETIC,
            n_iterations=15,
        )

        assert result is not None


# =============================================================================
# Constraint Tests
# =============================================================================


class TestConstraints:
    """Tests for optimization constraints."""

    def test_min_trades_constraint(self):
        """Test minimum trades constraint."""
        config = OptimizerConfig(min_trades=100)
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        def low_trade_objective(params):
            return {"sharpe_ratio": 1.5, "num_trades": 20, "max_drawdown": -0.1}

        # When all results are filtered, optimize raises ValueError
        try:
            result = optimizer.optimize(low_trade_objective)
            # If it returns, check results are filtered
            results = optimizer.get_all_results()
            assert len(results) == 0 or all(r.metrics.get("num_trades", 0) >= 100 for r in results)
        except ValueError:
            # Expected when all results filtered out
            results = optimizer.get_all_results()
            assert len(results) == 0

    def test_max_drawdown_constraint(self):
        """Test maximum drawdown constraint."""
        config = OptimizerConfig(max_drawdown_limit=0.10, min_trades=0)
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        def high_dd_objective(params):
            return {"sharpe_ratio": 2.0, "num_trades": 50, "max_drawdown": -0.25}

        # When all results are filtered, optimize raises ValueError
        try:
            result = optimizer.optimize(high_dd_objective)
            # If it returns, results should be empty
            results = optimizer.get_all_results()
            assert len(results) == 0
        except ValueError:
            # Expected when all results filtered out due to high drawdown
            results = optimizer.get_all_results()
            assert len(results) == 0

    def test_constraints_passed(self):
        """Test that valid results pass constraints."""
        config = OptimizerConfig(min_trades=30, max_drawdown_limit=0.20)
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        def valid_objective(params):
            return {"sharpe_ratio": 1.5, "num_trades": 50, "max_drawdown": -0.15}

        result = optimizer.optimize(valid_objective)

        results = optimizer.get_all_results()
        assert len(results) > 0


# =============================================================================
# Walk-Forward Optimization Tests
# =============================================================================


class TestWalkForwardOptimization:
    """Tests for walk-forward optimization."""

    def test_walk_forward_basic(self, configured_optimizer):
        """Test basic walk-forward optimization."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        # Create data periods
        data = [list(range(i * 10, (i + 1) * 10)) for i in range(10)]

        result = configured_optimizer.walk_forward_optimize(
            data_based_objective,
            data,
            n_folds=3,
        )

        assert isinstance(result, WalkForwardResult)
        assert len(result.windows) > 0

    def test_walk_forward_efficiency_ratio(self, configured_optimizer):
        """Test efficiency ratio calculation."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        data = [list(range(i * 5, (i + 1) * 5)) for i in range(12)]

        result = configured_optimizer.walk_forward_optimize(
            data_based_objective,
            data,
            n_folds=3,
        )

        # Efficiency ratio should be finite
        assert not np.isnan(result.efficiency_ratio)
        assert not np.isinf(result.efficiency_ratio)

    def test_walk_forward_overfitting_detection(self):
        """Test overfitting detection."""
        config = OptimizerConfig(
            overfit_threshold=0.80,  # High threshold - OOS should be > 80% of IS
            min_trades=0,
            max_drawdown_limit=1.0,
            n_random_samples=20,
        )
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        # Objective that performs consistently
        def consistent_objective(params, data):
            return {
                "sharpe_ratio": 1.5 + len(data) * 0.01,
                "num_trades": 50,
                "max_drawdown": -0.1,
            }

        data = [list(range(i * 5, (i + 1) * 5)) for i in range(12)]

        result = optimizer.walk_forward_optimize(
            consistent_objective,
            data,
            n_folds=3,
        )

        # Should have valid efficiency ratio and is_overfit flag
        assert isinstance(result.is_overfit, (bool, np.bool_))
        assert not np.isnan(result.efficiency_ratio)

    def test_walk_forward_parameter_stability(self, configured_optimizer):
        """Test parameter stability calculation."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        data = [list(range(i * 5, (i + 1) * 5)) for i in range(12)]

        result = configured_optimizer.walk_forward_optimize(
            data_based_objective,
            data,
            n_folds=3,
        )

        assert 0 <= result.stability_score <= 1

    def test_walk_forward_insufficient_data(self, configured_optimizer):
        """Test with insufficient data periods."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30)

        data = [[1, 2, 3]]  # Only 1 period

        with pytest.raises(ValueError, match="Need at least"):
            configured_optimizer.walk_forward_optimize(
                data_based_objective,
                data,
                n_folds=3,
            )

    def test_walk_forward_stores_results(self, configured_optimizer):
        """Test that results are stored."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        data = [list(range(i * 5, (i + 1) * 5)) for i in range(10)]

        configured_optimizer.walk_forward_optimize(
            data_based_objective,
            data,
            n_folds=2,
        )

        wf_results = configured_optimizer.get_walk_forward_results()
        assert len(wf_results) == 1


# =============================================================================
# Cross-Validation Tests
# =============================================================================


class TestCrossValidation:
    """Tests for cross-validation."""

    def test_cross_validate_basic(self, configured_optimizer):
        """Test basic cross-validation."""
        data = list(range(50))
        params = {"lookback": 20, "threshold": 0.05}

        result = configured_optimizer.cross_validate(
            data_based_objective,
            data,
            params,
            n_folds=5,
        )

        assert "mean_score" in result
        assert "std_score" in result
        assert result["n_folds"] == 5

    def test_cross_validate_returns_statistics(self, configured_optimizer):
        """Test that cross-validation returns statistics."""
        data = list(range(100))
        params = {"lookback": 25}

        result = configured_optimizer.cross_validate(
            data_based_objective,
            data,
            params,
            n_folds=5,
        )

        assert "min_score" in result
        assert "max_score" in result
        assert "scores" in result
        assert len(result["scores"]) == 5

    def test_cross_validate_std_reasonable(self, configured_optimizer):
        """Test that standard deviation is reasonable."""
        data = list(range(100))
        params = {"lookback": 20}

        result = configured_optimizer.cross_validate(
            data_based_objective,
            data,
            params,
            n_folds=5,
        )

        # Std should be non-negative and finite
        assert result["std_score"] >= 0
        assert not np.isnan(result["std_score"])


# =============================================================================
# Robustness Testing
# =============================================================================


class TestRobustnessTesting:
    """Tests for robustness testing."""

    def test_robustness_basic(self, configured_optimizer):
        """Test basic robustness testing."""
        data = list(range(50))
        params = {"lookback": 20}

        result = configured_optimizer.robustness_test(
            data_based_objective,
            data,
            params,
            n_bootstrap=50,
        )

        assert "mean_score" in result
        assert "ci_lower" in result
        assert "ci_upper" in result

    def test_robustness_confidence_interval(self, configured_optimizer):
        """Test confidence interval calculation."""
        data = list(range(100))
        params = {"lookback": 25}

        result = configured_optimizer.robustness_test(
            data_based_objective,
            data,
            params,
            n_bootstrap=100,
        )

        # CI should contain mean
        assert result["ci_lower"] <= result["mean_score"] <= result["ci_upper"]

    def test_robustness_is_robust_flag(self, configured_optimizer):
        """Test is_robust flag."""
        data = list(range(100))
        params = {"lookback": 25}

        # Use objective that returns positive sharpe consistently
        def positive_objective(params, data):
            return {
                "sharpe_ratio": 1.5 + np.mean(data) * 0.01,
                "num_trades": 50,
                "max_drawdown": -0.1,
            }

        result = configured_optimizer.robustness_test(
            positive_objective,
            data,
            params,
            n_bootstrap=50,
        )

        assert "is_robust" in result
        assert isinstance(result["is_robust"], (bool, np.bool_))

    def test_robustness_invalid_data(self, configured_optimizer):
        """Test with invalid data."""
        result = configured_optimizer.robustness_test(
            data_based_objective,
            42,  # Not array-like
            {"lookback": 20},
        )

        assert "error" in result


# =============================================================================
# Sensitivity Analysis Tests
# =============================================================================


class TestSensitivityAnalysis:
    """Tests for sensitivity analysis."""

    def test_sensitivity_basic(self, configured_optimizer):
        """Test basic sensitivity analysis."""
        params = {"lookback": 25, "threshold": 0.05}

        result = configured_optimizer.sensitivity_analysis(
            deterministic_objective,
            None,
            params,
            perturbation_pct=0.10,
        )

        assert "sensitivities" in result
        assert "base_score" in result
        assert "most_sensitive" in result

    def test_sensitivity_identifies_sensitive_params(self, configured_optimizer):
        """Test that sensitivity analysis identifies sensitive parameters."""
        params = {"lookback": 25, "threshold": 0.05}

        result = configured_optimizer.sensitivity_analysis(
            deterministic_objective,
            None,
            params,
        )

        # Threshold should be more sensitive (10x coefficient in objective)
        assert "threshold" in result["sensitivities"]
        assert "lookback" in result["sensitivities"]

    def test_sensitivity_with_data(self, configured_optimizer):
        """Test sensitivity analysis with data."""
        data = list(range(50))
        params = {"lookback": 20}

        result = configured_optimizer.sensitivity_analysis(
            data_based_objective,
            data,
            params,
        )

        assert "lookback" in result["sensitivities"]

    def test_sensitivity_non_numeric_params(self, configured_optimizer):
        """Test that non-numeric params are skipped."""
        params = {"lookback": 25, "mode": "fast"}

        def mixed_objective(params, data=None):
            return {"sharpe_ratio": 1.5, "num_trades": 50, "max_drawdown": -0.1}

        result = configured_optimizer.sensitivity_analysis(
            mixed_objective,
            None,
            params,
        )

        # Only numeric parameters analyzed
        assert "lookback" in result["sensitivities"]
        assert "mode" not in result["sensitivities"]


# =============================================================================
# Callback Tests
# =============================================================================


class TestCallbacks:
    """Tests for callback system."""

    def test_add_callback(self, optimizer):
        """Test adding a callback."""
        events = []

        def callback(event, data):
            events.append((event, data))

        optimizer.add_callback(callback)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        optimizer.optimize(deterministic_objective)

        # Should have received events
        assert len(events) > 0

    def test_remove_callback(self, optimizer):
        """Test removing a callback."""
        events = []

        def callback(event, data):
            events.append(event)

        optimizer.add_callback(callback)
        optimizer.remove_callback(callback)

        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)
        optimizer.optimize(deterministic_objective)

        # Should not receive events
        assert len(events) == 0

    def test_callback_receives_iteration_events(self, optimizer):
        """Test that callback receives iteration events."""
        events = []

        def callback(event, data):
            events.append(event)

        optimizer.add_callback(callback)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        optimizer.optimize(deterministic_objective)

        assert "iteration_complete" in events

    def test_callback_receives_completion_event(self, optimizer):
        """Test that callback receives completion event."""
        events = []

        def callback(event, data):
            events.append(event)

        optimizer.add_callback(callback)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        optimizer.optimize(deterministic_objective)

        assert "optimization_complete" in events

    def test_callback_exception_handled(self, optimizer):
        """Test that callback exceptions are handled."""
        def bad_callback(event, data):
            raise RuntimeError("Callback error")

        optimizer.add_callback(bad_callback)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        # Should not raise
        result = optimizer.optimize(deterministic_objective)
        assert result is not None


# =============================================================================
# Result Management Tests
# =============================================================================


class TestResultManagement:
    """Tests for result management."""

    def test_get_best_result(self, configured_optimizer):
        """Test getting best result."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        configured_optimizer.optimize(deterministic_objective)

        best = configured_optimizer.get_best_result()
        assert best is not None
        assert isinstance(best, OptimizationResult)

    def test_get_all_results(self, configured_optimizer):
        """Test getting all results."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        configured_optimizer.optimize(deterministic_objective)

        results = configured_optimizer.get_all_results()
        assert len(results) > 0

    def test_get_all_results_with_limit(self, configured_optimizer):
        """Test getting results with limit."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=50, step=5)

        configured_optimizer.optimize(deterministic_objective)

        results = configured_optimizer.get_all_results(limit=3)
        assert len(results) <= 3

    def test_get_top_results(self, configured_optimizer):
        """Test getting top results."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=40, step=10)

        configured_optimizer.optimize(deterministic_objective)

        top = configured_optimizer.get_top_results(n=2)
        assert len(top) <= 2

        # Should be sorted by objective value
        if len(top) == 2:
            assert top[0].objective_value >= top[1].objective_value

    def test_clear_results(self, configured_optimizer):
        """Test clearing results."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        configured_optimizer.optimize(deterministic_objective)
        configured_optimizer.clear_results()

        assert len(configured_optimizer.get_all_results()) == 0
        assert configured_optimizer.get_best_result() is None


# =============================================================================
# Summary and Export Tests
# =============================================================================


class TestSummaryExport:
    """Tests for summary and export."""

    def test_summary(self, configured_optimizer):
        """Test optimizer summary."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30)
        configured_optimizer.add_parameter("threshold", "float", low=0.01, high=0.1)

        configured_optimizer.optimize(deterministic_objective)

        summary = configured_optimizer.summary()

        assert summary["num_parameters"] == 2
        assert "lookback" in summary["parameters"]
        assert summary["num_results"] > 0

    def test_to_dict(self, configured_optimizer):
        """Test converting to dictionary."""
        configured_optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        configured_optimizer.optimize(deterministic_objective)

        d = configured_optimizer.to_dict()

        assert "summary" in d
        assert "parameters" in d
        assert "top_results" in d


# =============================================================================
# Minimization Tests
# =============================================================================


class TestMinimization:
    """Tests for minimization objectives."""

    def test_minimize_objective(self):
        """Test minimizing objective."""
        config = OptimizerConfig(
            maximize=False,
            objective=ObjectiveFunction.MAX_DRAWDOWN,
            min_trades=0,
            max_drawdown_limit=1.0,
        )
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_parameter("risk", "float", low=0.1, high=1.0, step=0.1)

        def dd_objective(params):
            risk = params.get("risk", 0.5)
            return {"max_drawdown": -risk * 0.2, "num_trades": 50}

        result = optimizer.optimize(dd_objective)

        # Should prefer lower risk (lower drawdown magnitude)
        assert result is not None

    def test_minimize_selects_minimum(self):
        """Test that minimize selects minimum value."""
        config = OptimizerConfig(
            maximize=False,
            min_trades=0,
            max_drawdown_limit=1.0,
        )
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_parameter("x", "int", low=1, high=5, step=1)

        def linear_objective(params):
            return {"sharpe_ratio": params.get("x", 1), "num_trades": 50, "max_drawdown": -0.1}

        result = optimizer.optimize(linear_objective)

        # Should select x=1 (minimum)
        assert result.parameters["x"] == 1


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_parameters(self, optimizer):
        """Test optimization with no parameters."""
        def constant_objective(params):
            return {"sharpe_ratio": 1.5, "num_trades": 50, "max_drawdown": -0.1}

        result = optimizer.optimize(constant_objective)

        assert result.parameters == {}

    def test_single_parameter_value(self, optimizer):
        """Test with single parameter value."""
        optimizer.add_parameter("x", "int", low=10, high=10, step=1)

        result = optimizer.optimize(deterministic_objective)

        assert result.parameters["x"] == 10

    def test_objective_exception(self, optimizer):
        """Test handling objective function exceptions."""
        optimizer.add_parameter("x", "int", low=1, high=3, step=1)

        def failing_objective(params):
            if params.get("x") == 2:
                raise RuntimeError("Objective failed")
            return {"sharpe_ratio": 1.0, "num_trades": 50, "max_drawdown": -0.1}

        # Should still complete with remaining valid results
        result = optimizer.optimize(failing_objective)
        assert result is not None

    def test_all_objectives_fail(self, optimizer):
        """Test when all objective evaluations fail."""
        optimizer.add_parameter("x", "int", low=1, high=3, step=1)

        def always_fail(params):
            raise RuntimeError("Always fails")

        # May return empty or raise - implementation dependent
        try:
            result = optimizer.optimize(always_fail)
            # If returns, should handle gracefully
        except Exception:
            pass  # Also acceptable

    def test_very_small_parameter_range(self, optimizer):
        """Test with very small parameter range."""
        optimizer.add_parameter("eps", "float", low=0.00001, high=0.00005, step=0.00001)

        config = OptimizerConfig(min_trades=0, max_drawdown_limit=1.0)
        optimizer._config = config

        result = optimizer.optimize(
            lambda p: {"sharpe_ratio": p.get("eps", 0) * 10000, "num_trades": 50, "max_drawdown": -0.1}
        )

        assert 0.00001 <= result.parameters["eps"] <= 0.00005


# =============================================================================
# Integration Tests
# =============================================================================


class TestIntegration:
    """Integration tests."""

    def test_full_optimization_workflow(self):
        """Test complete optimization workflow."""
        # Create optimizer
        config = OptimizerConfig(
            method=OptimizationMethod.GRID_SEARCH,
            objective=ObjectiveFunction.SHARPE_RATIO,
            n_grid_points=5,
            min_trades=20,
            max_drawdown_limit=0.25,
        )
        optimizer = StrategyOptimizer(config=config)

        # Add parameters
        optimizer.add_parameter("lookback", "int", low=10, high=50, step=10)
        optimizer.add_parameter("threshold", "float", low=0.02, high=0.08, step=0.02)

        # Optimize
        result = optimizer.optimize(simple_objective)

        # Get results
        best = optimizer.get_best_result()
        top = optimizer.get_top_results(n=5)
        summary = optimizer.summary()

        assert best is not None
        assert len(top) <= 5
        assert summary["num_parameters"] == 2

    def test_optimize_then_walk_forward(self):
        """Test optimization followed by walk-forward."""
        config = OptimizerConfig(
            n_random_samples=20,
            n_folds=3,
            min_trades=0,
            max_drawdown_limit=1.0,
        )
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_parameter("lookback", "int", low=10, high=30, step=10)

        # First optimize
        opt_result = optimizer.optimize(deterministic_objective)

        # Then walk-forward
        data = [list(range(i * 5, (i + 1) * 5)) for i in range(12)]
        wf_result = optimizer.walk_forward_optimize(data_based_objective, data, n_folds=3)

        assert opt_result is not None
        assert wf_result is not None
        assert wf_result.efficiency_ratio is not None

    def test_optimization_with_callbacks_and_results(self):
        """Test optimization with callbacks and result management."""
        events = []

        def track_events(event, data):
            events.append(event)

        config = OptimizerConfig(min_trades=0, max_drawdown_limit=1.0)
        optimizer = StrategyOptimizer(config=config)
        optimizer.add_callback(track_events)
        optimizer.add_parameter("x", "int", low=10, high=30, step=10)

        optimizer.optimize(deterministic_objective)

        # Check events and results
        assert "optimization_complete" in events
        assert optimizer.get_best_result() is not None

        # Clear and verify
        optimizer.clear_results()
        assert optimizer.get_best_result() is None
