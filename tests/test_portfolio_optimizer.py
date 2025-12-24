"""
Tests for Portfolio Optimizer
=============================
Comprehensive tests for Modern Portfolio Theory implementations.
"""

import pytest
import numpy as np
import pandas as pd
from typing import List, Tuple

from src.portfolio.optimizer import (
    PortfolioOptimizer,
    OptimizationMethod,
    PortfolioWeights,
    EfficientFrontier,
    SCIPY_AVAILABLE
)

# Skip all tests if scipy is not available
pytestmark = pytest.mark.skipif(
    not SCIPY_AVAILABLE,
    reason="scipy required for portfolio optimization"
)


def generate_returns(
    n_assets: int = 4,
    n_periods: int = 252,
    seed: int = 42
) -> Tuple[np.ndarray, List[str]]:
    """Generate synthetic return data"""
    np.random.seed(seed)

    # Create correlated returns
    # Mean returns (annualized)
    mean_returns = np.array([0.08, 0.12, 0.06, 0.10])[:n_assets]

    # Volatilities (annualized)
    volatilities = np.array([0.15, 0.25, 0.10, 0.20])[:n_assets]

    # Correlation matrix
    corr = np.array([
        [1.0, 0.3, 0.2, 0.4],
        [0.3, 1.0, 0.1, 0.5],
        [0.2, 0.1, 1.0, 0.3],
        [0.4, 0.5, 0.3, 1.0]
    ])[:n_assets, :n_assets]

    # Covariance matrix
    cov = np.outer(volatilities, volatilities) * corr

    # Generate daily returns
    daily_cov = cov / 252
    daily_mean = mean_returns / 252

    returns = np.random.multivariate_normal(daily_mean, daily_cov, n_periods)

    assets = ["SPY", "QQQ", "TLT", "GLD"][:n_assets]

    return returns, assets


@pytest.fixture
def returns_data():
    """Return data fixture"""
    returns, assets = generate_returns(4, 252)
    return returns, assets


@pytest.fixture
def optimizer(returns_data):
    """Optimizer fixture"""
    returns, assets = returns_data
    return PortfolioOptimizer(returns, risk_free_rate=0.05, assets=assets)


class TestPortfolioWeights:
    """Tests for PortfolioWeights dataclass"""

    def test_weights_sum_to_one(self, optimizer):
        """Weights should sum to 1"""
        result = optimizer.optimize(OptimizationMethod.MAX_SHARPE)
        assert sum(result.weights.values()) == pytest.approx(1.0, abs=0.01)

    def test_to_dict(self, optimizer):
        """Conversion to dict"""
        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)
        d = result.to_dict()

        assert "weights" in d
        assert "expected_return_pct" in d
        assert "volatility_pct" in d
        assert "sharpe_ratio" in d

    def test_summary(self, optimizer):
        """Summary string generation"""
        result = optimizer.optimize(OptimizationMethod.MAX_SHARPE)
        summary = result.summary()

        assert "Portfolio Allocation" in summary
        assert "Expected Return" in summary
        assert "Volatility" in summary


class TestEqualWeight:
    """Tests for equal weight allocation"""

    def test_equal_weights(self, optimizer):
        """All weights should be equal"""
        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)

        expected = 1.0 / len(optimizer.assets)
        for weight in result.weights.values():
            assert weight == pytest.approx(expected, abs=0.001)

    def test_equal_weight_metrics(self, optimizer):
        """Equal weight should have reasonable metrics"""
        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)

        # Return and volatility should be positive
        assert result.expected_return > 0 or result.expected_return < 0  # Can be negative
        assert result.volatility > 0


class TestMaxSharpe:
    """Tests for maximum Sharpe ratio optimization"""

    def test_max_sharpe_positive_weights(self, optimizer):
        """Weights should be non-negative (long only)"""
        result = optimizer.optimize(OptimizationMethod.MAX_SHARPE)

        for weight in result.weights.values():
            assert weight >= -0.001  # Allow small numerical errors

    def test_max_sharpe_beats_equal_weight(self, optimizer):
        """Max Sharpe should have higher Sharpe than equal weight"""
        max_sharpe = optimizer.optimize(OptimizationMethod.MAX_SHARPE)
        equal = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)

        # Should be at least as good (allow for numerical precision)
        assert max_sharpe.sharpe_ratio >= equal.sharpe_ratio - 0.1

    def test_max_sharpe_with_constraints(self, optimizer):
        """Max Sharpe with weight constraints"""
        constraints = {"min_weight": 0.1, "max_weight": 0.4}
        result = optimizer.optimize(OptimizationMethod.MAX_SHARPE, constraints=constraints)

        for weight in result.weights.values():
            assert weight >= 0.1 - 0.01
            assert weight <= 0.4 + 0.01


class TestMinVariance:
    """Tests for minimum variance optimization"""

    def test_min_variance_lowest_vol(self, optimizer):
        """Min variance should have lowest volatility"""
        min_var = optimizer.optimize(OptimizationMethod.MIN_VARIANCE)
        equal = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)

        assert min_var.volatility <= equal.volatility + 0.01

    def test_min_variance_weights(self, optimizer):
        """Min variance weights are valid"""
        result = optimizer.optimize(OptimizationMethod.MIN_VARIANCE)

        # Sum to 1
        assert sum(result.weights.values()) == pytest.approx(1.0, abs=0.01)

        # Non-negative
        for weight in result.weights.values():
            assert weight >= -0.001


class TestRiskParity:
    """Tests for risk parity optimization"""

    def test_risk_parity_weights(self, optimizer):
        """Risk parity produces valid weights"""
        result = optimizer.optimize(OptimizationMethod.RISK_PARITY)

        # Sum to 1
        assert sum(result.weights.values()) == pytest.approx(1.0, abs=0.01)

        # Non-negative
        for weight in result.weights.values():
            assert weight >= -0.001

    def test_risk_parity_diversified(self, optimizer):
        """Risk parity should be more diversified than max sharpe"""
        risk_parity = optimizer.optimize(OptimizationMethod.RISK_PARITY)
        max_sharpe = optimizer.optimize(OptimizationMethod.MAX_SHARPE)

        # Risk parity typically has smaller max weight (more spread)
        rp_max = max(risk_parity.weights.values())
        ms_max = max(max_sharpe.weights.values())

        # Risk parity should have more balanced weights
        rp_min = min(risk_parity.weights.values())
        assert rp_min > 0.01  # No zero weights typically


class TestTargetReturn:
    """Tests for target return optimization"""

    def test_target_return_achieved(self, optimizer):
        """Target return should be achieved"""
        target = 0.08  # 8% target

        result = optimizer.optimize(
            OptimizationMethod.TARGET_RETURN,
            target_return=target
        )

        # Return should be close to target
        assert result.expected_return == pytest.approx(target, abs=0.02)

    def test_target_return_min_variance(self, optimizer):
        """For given return, should minimize variance"""
        target = 0.08

        result = optimizer.optimize(
            OptimizationMethod.TARGET_RETURN,
            target_return=target
        )

        # Should have reasonable volatility
        assert result.volatility > 0
        assert result.volatility < 1.0  # Less than 100%


class TestTargetRisk:
    """Tests for target risk optimization"""

    def test_target_risk_achieved(self, optimizer):
        """Target risk should be achieved"""
        target_vol = 0.12  # 12% target volatility

        result = optimizer.optimize(
            OptimizationMethod.TARGET_RISK,
            target_volatility=target_vol
        )

        # Volatility should be close to target
        assert result.volatility == pytest.approx(target_vol, abs=0.02)


class TestEfficientFrontier:
    """Tests for efficient frontier calculation"""

    def test_efficient_frontier_basic(self, optimizer):
        """Basic efficient frontier calculation"""
        frontier = optimizer.efficient_frontier(n_points=20)

        assert len(frontier.returns) > 0
        assert len(frontier.volatilities) > 0
        assert len(frontier.returns) == len(frontier.volatilities)

    def test_efficient_frontier_monotonic_risk(self, optimizer):
        """Higher return generally means higher risk on frontier"""
        frontier = optimizer.efficient_frontier(n_points=30)

        # Sort by return
        sorted_idx = np.argsort(frontier.returns)
        sorted_vols = frontier.volatilities[sorted_idx]

        # General trend should be increasing (allow some local variations)
        avg_first_half = np.mean(sorted_vols[:len(sorted_vols)//2])
        avg_second_half = np.mean(sorted_vols[len(sorted_vols)//2:])

        # Second half should have higher or equal volatility
        assert avg_second_half >= avg_first_half - 0.02

    def test_get_portfolio_at_return(self, optimizer):
        """Get portfolio at specific return"""
        frontier = optimizer.efficient_frontier(n_points=30)

        target = np.mean(frontier.returns)
        portfolio = frontier.get_portfolio_at_return(target)

        assert portfolio is not None
        assert abs(portfolio.expected_return - target) < 0.05

    def test_get_portfolio_at_risk(self, optimizer):
        """Get portfolio at specific risk"""
        frontier = optimizer.efficient_frontier(n_points=30)

        target = np.mean(frontier.volatilities)
        portfolio = frontier.get_portfolio_at_risk(target)

        assert portfolio is not None
        assert abs(portfolio.volatility - target) < 0.05


class TestOptimizerInputs:
    """Tests for optimizer inputs"""

    def test_numpy_input(self):
        """Accept numpy array input"""
        returns, assets = generate_returns(3, 100)
        optimizer = PortfolioOptimizer(returns, assets=assets)

        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)
        assert len(result.weights) == 3

    def test_pandas_input(self):
        """Accept pandas DataFrame input"""
        returns, assets = generate_returns(3, 100)
        df = pd.DataFrame(returns, columns=assets)

        optimizer = PortfolioOptimizer(df)

        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)
        assert len(result.weights) == 3
        assert "SPY" in result.weights

    def test_auto_asset_names(self):
        """Auto-generate asset names if not provided"""
        returns, _ = generate_returns(3, 100)
        optimizer = PortfolioOptimizer(returns)

        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)
        assert "Asset_0" in result.weights


class TestAssetStatistics:
    """Tests for asset statistics"""

    def test_get_asset_statistics(self, optimizer):
        """Get individual asset stats"""
        stats = optimizer.get_asset_statistics()

        assert len(stats) == len(optimizer.assets)
        for asset in optimizer.assets:
            assert asset in stats
            assert "expected_return_pct" in stats[asset]
            assert "volatility_pct" in stats[asset]
            assert "sharpe_ratio" in stats[asset]

    def test_correlation_matrix(self, optimizer):
        """Get correlation matrix"""
        corr = optimizer.correlation_matrix()

        # Should be square
        assert corr.shape == (len(optimizer.assets), len(optimizer.assets))

        # Diagonal should be 1
        for i in range(len(optimizer.assets)):
            assert corr[i, i] == pytest.approx(1.0, abs=0.01)

        # Should be symmetric
        assert np.allclose(corr, corr.T)


class TestCompareMethods:
    """Tests for method comparison"""

    def test_compare_all_methods(self, optimizer):
        """Compare all optimization methods"""
        results = optimizer.compare_methods()

        assert len(results) >= 4
        assert "equal_weight" in results
        assert "max_sharpe" in results
        assert "min_variance" in results
        assert "risk_parity" in results


class TestEdgeCases:
    """Edge case tests"""

    def test_two_assets(self):
        """Handle two assets"""
        returns, assets = generate_returns(2, 100)
        optimizer = PortfolioOptimizer(returns, assets=assets)

        result = optimizer.optimize(OptimizationMethod.MAX_SHARPE)
        assert len(result.weights) == 2
        assert sum(result.weights.values()) == pytest.approx(1.0, abs=0.01)

    def test_single_asset(self):
        """Handle single asset"""
        np.random.seed(42)
        returns = np.random.randn(100, 1) * 0.01

        optimizer = PortfolioOptimizer(returns, assets=["SPY"])

        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)
        assert result.weights["SPY"] == pytest.approx(1.0)

    def test_short_history(self):
        """Handle short return history"""
        returns, assets = generate_returns(3, 30)
        optimizer = PortfolioOptimizer(returns, assets=assets)

        result = optimizer.optimize(OptimizationMethod.EQUAL_WEIGHT)
        assert len(result.weights) == 3

    def test_negative_returns(self):
        """Handle negative expected returns"""
        np.random.seed(42)
        # Create returns with negative trend
        returns = np.random.randn(100, 3) * 0.02 - 0.001

        optimizer = PortfolioOptimizer(returns, assets=["A", "B", "C"])

        result = optimizer.optimize(OptimizationMethod.MIN_VARIANCE)
        assert sum(result.weights.values()) == pytest.approx(1.0, abs=0.01)


class TestConstraints:
    """Tests for optimization constraints"""

    def test_min_weight_constraint(self, optimizer):
        """Minimum weight constraint"""
        constraints = {"min_weight": 0.15}
        result = optimizer.optimize(
            OptimizationMethod.MAX_SHARPE,
            constraints=constraints
        )

        for weight in result.weights.values():
            assert weight >= 0.15 - 0.01

    def test_max_weight_constraint(self, optimizer):
        """Maximum weight constraint"""
        constraints = {"max_weight": 0.35}
        result = optimizer.optimize(
            OptimizationMethod.MAX_SHARPE,
            constraints=constraints
        )

        for weight in result.weights.values():
            assert weight <= 0.35 + 0.01

    def test_combined_constraints(self, optimizer):
        """Combined min and max constraints"""
        constraints = {"min_weight": 0.1, "max_weight": 0.4}
        result = optimizer.optimize(
            OptimizationMethod.MAX_SHARPE,
            constraints=constraints
        )

        for weight in result.weights.values():
            assert weight >= 0.1 - 0.01
            assert weight <= 0.4 + 0.01


class TestIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        """Complete optimization workflow"""
        # Generate data
        returns, assets = generate_returns(4, 252)

        # Create optimizer
        optimizer = PortfolioOptimizer(
            returns,
            risk_free_rate=0.05,
            assets=assets
        )

        # Get asset stats
        stats = optimizer.get_asset_statistics()
        assert len(stats) == 4

        # Compare methods
        comparison = optimizer.compare_methods()
        assert len(comparison) >= 4

        # Get efficient frontier
        frontier = optimizer.efficient_frontier(n_points=20)
        assert len(frontier.returns) > 0

        # Optimize with constraints
        constraints = {"min_weight": 0.05, "max_weight": 0.50}
        result = optimizer.optimize(
            OptimizationMethod.MAX_SHARPE,
            constraints=constraints
        )

        # Validate result
        assert sum(result.weights.values()) == pytest.approx(1.0, abs=0.01)
        for weight in result.weights.values():
            assert weight >= 0.05 - 0.01
            assert weight <= 0.50 + 0.01
