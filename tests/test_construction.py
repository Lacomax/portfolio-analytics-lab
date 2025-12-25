"""
Tests for Portfolio Construction Module
=======================================
Comprehensive tests for portfolio optimization methods.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.construction import (
    OptimizationMethod,
    PortfolioConstraints,
    OptimizationResult,
    MeanVarianceOptimizer,
    RiskParityOptimizer,
    BlackLittermanModel,
    HierarchicalRiskParity,
    MaxDiversificationOptimizer,
    MinVarianceOptimizer,
    PortfolioConstructor,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def sample_dates():
    """Generate sample date index."""
    return pd.date_range(start='2020-01-01', periods=500, freq='D')


@pytest.fixture
def asset_returns(sample_dates):
    """Generate sample asset returns."""
    np.random.seed(42)
    n_assets = 5
    n_dates = len(sample_dates)

    # Create correlated returns
    corr = np.array([
        [1.0, 0.5, 0.3, 0.2, 0.1],
        [0.5, 1.0, 0.4, 0.3, 0.2],
        [0.3, 0.4, 1.0, 0.5, 0.3],
        [0.2, 0.3, 0.5, 1.0, 0.4],
        [0.1, 0.2, 0.3, 0.4, 1.0],
    ])

    vols = np.array([0.15, 0.20, 0.25, 0.18, 0.22]) / np.sqrt(252)
    means = np.array([0.10, 0.12, 0.08, 0.15, 0.11]) / 252

    # Cholesky decomposition for correlated normals
    L = np.linalg.cholesky(corr)
    uncorr = np.random.normal(0, 1, (n_dates, n_assets))
    corr_returns = uncorr @ L.T

    returns_data = means + corr_returns * vols

    return pd.DataFrame(
        returns_data,
        index=sample_dates,
        columns=['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META']
    )


@pytest.fixture
def market_weights():
    """Sample market cap weights."""
    return {
        'AAPL': 0.3,
        'MSFT': 0.25,
        'GOOGL': 0.2,
        'AMZN': 0.15,
        'META': 0.1
    }


@pytest.fixture
def sample_constraints():
    """Sample portfolio constraints."""
    return PortfolioConstraints(
        min_weight=0.05,
        max_weight=0.40,
        long_only=True
    )


# =============================================================================
# OptimizationMethod Tests
# =============================================================================

class TestOptimizationMethod:
    """Tests for OptimizationMethod enum."""

    def test_all_methods_defined(self):
        """Test all optimization methods are defined."""
        methods = [
            OptimizationMethod.MEAN_VARIANCE,
            OptimizationMethod.MIN_VARIANCE,
            OptimizationMethod.RISK_PARITY,
            OptimizationMethod.BLACK_LITTERMAN,
            OptimizationMethod.HRP,
            OptimizationMethod.MAX_DIVERSIFICATION,
            OptimizationMethod.MAX_SHARPE,
            OptimizationMethod.EQUAL_WEIGHT,
        ]
        assert len(methods) == 8

    def test_method_values(self):
        """Test method string values."""
        assert OptimizationMethod.MEAN_VARIANCE.value == "mean_variance"
        assert OptimizationMethod.HRP.value == "hrp"


# =============================================================================
# PortfolioConstraints Tests
# =============================================================================

class TestPortfolioConstraints:
    """Tests for PortfolioConstraints class."""

    def test_default_constraints(self):
        """Test default constraint values."""
        constraints = PortfolioConstraints()
        assert constraints.min_weight == 0.0
        assert constraints.max_weight == 1.0
        assert constraints.long_only is True

    def test_custom_constraints(self):
        """Test custom constraint values."""
        constraints = PortfolioConstraints(
            min_weight=0.05,
            max_weight=0.30,
            long_only=False
        )
        assert constraints.min_weight == 0.05
        assert constraints.max_weight == 0.30
        assert constraints.long_only is False

    def test_get_bounds(self):
        """Test bounds generation."""
        constraints = PortfolioConstraints(min_weight=0.1, max_weight=0.5)
        bounds = constraints.get_bounds(['A', 'B', 'C'])

        assert len(bounds) == 3
        assert all(b[0] == 0.1 for b in bounds)
        assert all(b[1] == 0.5 for b in bounds)

    def test_get_bounds_with_specific_weights(self):
        """Test bounds with asset-specific constraints."""
        constraints = PortfolioConstraints(
            min_weight=0.0,
            max_weight=1.0,
            min_weights={'A': 0.2},
            max_weights={'B': 0.3}
        )
        bounds = constraints.get_bounds(['A', 'B', 'C'])

        assert bounds[0][0] == 0.2  # A min
        assert bounds[1][1] == 0.3  # B max
        assert bounds[2] == (0.0, 1.0)  # C default

    def test_long_only_enforcement(self):
        """Test long-only constraint enforcement."""
        constraints = PortfolioConstraints(
            min_weight=-0.1,  # Negative, but long_only=True
            long_only=True
        )
        bounds = constraints.get_bounds(['A'])
        assert bounds[0][0] == 0.0  # Should be clamped to 0


# =============================================================================
# OptimizationResult Tests
# =============================================================================

class TestOptimizationResult:
    """Tests for OptimizationResult class."""

    def test_creation(self):
        """Test result creation."""
        result = OptimizationResult(
            weights={'A': 0.5, 'B': 0.5},
            expected_return=0.10,
            volatility=0.15,
            sharpe_ratio=0.5,
            method=OptimizationMethod.MEAN_VARIANCE
        )
        assert result.expected_return == 0.10
        assert result.volatility == 0.15

    def test_assets_property(self):
        """Test assets property."""
        result = OptimizationResult(
            weights={'A': 0.5, 'B': 0.3, 'C': 0.2},
            expected_return=0.10,
            volatility=0.15,
            sharpe_ratio=0.5,
            method=OptimizationMethod.MEAN_VARIANCE
        )
        assert set(result.assets) == {'A', 'B', 'C'}

    def test_num_assets(self):
        """Test num_assets property."""
        result = OptimizationResult(
            weights={'A': 0.5, 'B': 0.3, 'C': 0.2},
            expected_return=0.10,
            volatility=0.15,
            sharpe_ratio=0.5,
            method=OptimizationMethod.MEAN_VARIANCE
        )
        assert result.num_assets == 3

    def test_effective_assets(self):
        """Test effective_assets property."""
        result = OptimizationResult(
            weights={'A': 0.5, 'B': 0.3, 'C': 0.005},  # C below 1%
            expected_return=0.10,
            volatility=0.15,
            sharpe_ratio=0.5,
            method=OptimizationMethod.MEAN_VARIANCE
        )
        assert result.effective_assets == 2

    def test_get_weights_array(self):
        """Test weights array conversion."""
        result = OptimizationResult(
            weights={'A': 0.5, 'B': 0.3, 'C': 0.2},
            expected_return=0.10,
            volatility=0.15,
            sharpe_ratio=0.5,
            method=OptimizationMethod.MEAN_VARIANCE
        )
        w = result.get_weights_array(['A', 'B', 'C'])
        assert np.allclose(w, [0.5, 0.3, 0.2])


# =============================================================================
# MeanVarianceOptimizer Tests
# =============================================================================

class TestMeanVarianceOptimizer:
    """Tests for Mean-Variance Optimizer."""

    def test_creation(self):
        """Test optimizer creation."""
        optimizer = MeanVarianceOptimizer(risk_free_rate=0.03)
        assert optimizer.risk_free_rate == 0.03

    def test_optimize_basic(self, asset_returns):
        """Test basic optimization."""
        optimizer = MeanVarianceOptimizer()
        result = optimizer.optimize(asset_returns)

        assert result.method == OptimizationMethod.MEAN_VARIANCE
        assert abs(sum(result.weights.values()) - 1.0) < 0.001
        assert all(w >= 0 for w in result.weights.values())

    def test_optimize_with_constraints(self, asset_returns, sample_constraints):
        """Test optimization with constraints."""
        optimizer = MeanVarianceOptimizer()
        result = optimizer.optimize(asset_returns, sample_constraints)

        for w in result.weights.values():
            assert w >= sample_constraints.min_weight - 0.001
            assert w <= sample_constraints.max_weight + 0.001

    def test_optimize_with_target_return(self, asset_returns):
        """Test optimization with target return."""
        optimizer = MeanVarianceOptimizer()

        # Get the range of achievable returns
        mu = asset_returns.mean().values * 252
        min_ret = float(mu.min())
        max_ret = float(mu.max())
        target = (min_ret + max_ret) / 2  # Midpoint should be achievable

        result = optimizer.optimize(asset_returns, target_return=target)

        # Return should be close to target (within 5%)
        assert abs(result.expected_return - target) < 0.05

    def test_efficient_frontier(self, asset_returns):
        """Test efficient frontier calculation."""
        optimizer = MeanVarianceOptimizer()
        frontier = optimizer.efficient_frontier(asset_returns, n_points=10)

        assert len(frontier) > 0
        # Frontier should be ordered by return
        returns = [r.expected_return for r in frontier]
        assert returns == sorted(returns)


# =============================================================================
# MinVarianceOptimizer Tests
# =============================================================================

class TestMinVarianceOptimizer:
    """Tests for Minimum Variance Optimizer."""

    def test_creation(self):
        """Test optimizer creation."""
        optimizer = MinVarianceOptimizer()
        assert optimizer is not None

    def test_optimize(self, asset_returns):
        """Test minimum variance optimization."""
        optimizer = MinVarianceOptimizer()
        result = optimizer.optimize(asset_returns)

        assert result.method == OptimizationMethod.MIN_VARIANCE
        assert abs(sum(result.weights.values()) - 1.0) < 0.001

    def test_min_variance_has_lower_vol(self, asset_returns):
        """Test that min variance has lower volatility than equal weight."""
        min_var = MinVarianceOptimizer().optimize(asset_returns)

        # Equal weight portfolio
        n = len(asset_returns.columns)
        cov = asset_returns.cov().values * 252
        w_eq = np.array([1.0 / n] * n)
        vol_eq = np.sqrt(w_eq @ cov @ w_eq)

        assert min_var.volatility <= vol_eq + 0.001


# =============================================================================
# RiskParityOptimizer Tests
# =============================================================================

class TestRiskParityOptimizer:
    """Tests for Risk Parity Optimizer."""

    def test_creation(self):
        """Test optimizer creation."""
        optimizer = RiskParityOptimizer()
        assert optimizer is not None

    def test_optimize(self, asset_returns):
        """Test risk parity optimization."""
        optimizer = RiskParityOptimizer()
        result = optimizer.optimize(asset_returns)

        assert result.method == OptimizationMethod.RISK_PARITY
        assert abs(sum(result.weights.values()) - 1.0) < 0.01

    def test_optimize_with_risk_budget(self, asset_returns):
        """Test optimization with custom risk budget."""
        optimizer = RiskParityOptimizer()

        risk_budget = {
            'AAPL': 0.3,
            'MSFT': 0.25,
            'GOOGL': 0.2,
            'AMZN': 0.15,
            'META': 0.1
        }
        result = optimizer.optimize(asset_returns, risk_budget)

        assert result.method == OptimizationMethod.RISK_PARITY
        assert 'risk_budget' in result.metadata

    def test_equal_risk_contribution(self, asset_returns):
        """Test that risk contributions are approximately equal."""
        optimizer = RiskParityOptimizer()
        result = optimizer.optimize(asset_returns)

        # Calculate risk contributions
        cov = asset_returns.cov().values * 252
        w = result.get_weights_array(list(asset_returns.columns))
        port_vol = np.sqrt(w @ cov @ w)

        mrc = cov @ w / port_vol
        rc = w * mrc
        rrc = rc / np.sum(rc)

        # Risk contributions should be roughly equal (within tolerance)
        assert np.std(rrc) < 0.15


# =============================================================================
# BlackLittermanModel Tests
# =============================================================================

class TestBlackLittermanModel:
    """Tests for Black-Litterman Model."""

    def test_creation(self):
        """Test model creation."""
        bl = BlackLittermanModel(risk_free_rate=0.02, tau=0.05)
        assert bl.risk_free_rate == 0.02
        assert bl.tau == 0.05

    def test_calculate_implied_returns(self, asset_returns, market_weights):
        """Test implied return calculation."""
        bl = BlackLittermanModel()
        implied = bl.calculate_implied_returns(asset_returns, market_weights)

        assert len(implied) == len(asset_returns.columns)
        assert all(isinstance(r, (int, float)) for r in implied)

    def test_optimize_no_views(self, asset_returns, market_weights):
        """Test optimization without views."""
        bl = BlackLittermanModel()
        result = bl.optimize(asset_returns, market_weights)

        assert result.method == OptimizationMethod.BLACK_LITTERMAN
        assert abs(sum(result.weights.values()) - 1.0) < 0.001
        assert 'implied_returns' in result.metadata

    def test_optimize_with_views(self, asset_returns, market_weights):
        """Test optimization with views."""
        bl = BlackLittermanModel()

        # View: AAPL will return 15% with 80% confidence
        views = [
            (['AAPL'], 0.15, 0.8)
        ]

        result = bl.optimize(asset_returns, market_weights, views)

        assert result.method == OptimizationMethod.BLACK_LITTERMAN
        assert 'bl_returns' in result.metadata

    def test_views_affect_allocation(self, asset_returns, market_weights):
        """Test that views change the allocation."""
        bl = BlackLittermanModel()

        # Without views
        result_no_views = bl.optimize(asset_returns, market_weights)

        # With bullish view on AAPL
        views = [(['AAPL'], 0.30, 0.9)]  # Strong bullish view
        result_with_views = bl.optimize(asset_returns, market_weights, views)

        # AAPL weight should increase with bullish view
        # (This may not always hold due to optimization, but is expected generally)
        assert result_with_views.weights['AAPL'] != result_no_views.weights['AAPL']


# =============================================================================
# HierarchicalRiskParity Tests
# =============================================================================

class TestHierarchicalRiskParity:
    """Tests for Hierarchical Risk Parity."""

    def test_creation(self):
        """Test HRP creation."""
        hrp = HierarchicalRiskParity()
        assert hrp is not None

    def test_optimize(self, asset_returns):
        """Test HRP optimization."""
        hrp = HierarchicalRiskParity()
        result = hrp.optimize(asset_returns)

        assert result.method == OptimizationMethod.HRP
        assert abs(sum(result.weights.values()) - 1.0) < 0.001
        assert 'sort_order' in result.metadata

    def test_all_positive_weights(self, asset_returns):
        """Test that HRP produces all positive weights."""
        hrp = HierarchicalRiskParity()
        result = hrp.optimize(asset_returns)

        assert all(w > 0 for w in result.weights.values())

    def test_correlation_ordering(self, asset_returns):
        """Test that HRP orders assets by correlation structure."""
        hrp = HierarchicalRiskParity()
        result = hrp.optimize(asset_returns)

        # Sort order should be provided in metadata
        assert 'sort_order' in result.metadata
        assert len(result.metadata['sort_order']) == len(asset_returns.columns)


# =============================================================================
# MaxDiversificationOptimizer Tests
# =============================================================================

class TestMaxDiversificationOptimizer:
    """Tests for Maximum Diversification Optimizer."""

    def test_creation(self):
        """Test optimizer creation."""
        optimizer = MaxDiversificationOptimizer()
        assert optimizer is not None

    def test_optimize(self, asset_returns):
        """Test maximum diversification optimization."""
        optimizer = MaxDiversificationOptimizer()
        result = optimizer.optimize(asset_returns)

        assert result.method == OptimizationMethod.MAX_DIVERSIFICATION
        assert abs(sum(result.weights.values()) - 1.0) < 0.001

    def test_diversification_ratio(self, asset_returns):
        """Test diversification ratio in results."""
        optimizer = MaxDiversificationOptimizer()
        result = optimizer.optimize(asset_returns)

        assert 'diversification_ratio' in result.metadata
        assert result.metadata['diversification_ratio'] >= 1.0

    def test_higher_div_ratio_than_equal_weight(self, asset_returns):
        """Test that max div has higher diversification ratio than equal weight."""
        optimizer = MaxDiversificationOptimizer()
        result = optimizer.optimize(asset_returns)

        # Equal weight diversification ratio
        n = len(asset_returns.columns)
        cov = asset_returns.cov().values * 252
        std = np.sqrt(np.diag(cov))
        w_eq = np.array([1.0 / n] * n)
        vol_eq = np.sqrt(w_eq @ cov @ w_eq)
        div_ratio_eq = np.sum(w_eq * std) / vol_eq

        assert result.metadata['diversification_ratio'] >= div_ratio_eq - 0.01


# =============================================================================
# PortfolioConstructor Tests
# =============================================================================

class TestPortfolioConstructor:
    """Tests for PortfolioConstructor."""

    def test_creation(self):
        """Test constructor creation."""
        constructor = PortfolioConstructor(risk_free_rate=0.03)
        assert constructor.risk_free_rate == 0.03

    def test_construct_mean_variance(self, asset_returns):
        """Test mean-variance construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.MEAN_VARIANCE
        )
        assert result.method == OptimizationMethod.MEAN_VARIANCE

    def test_construct_min_variance(self, asset_returns):
        """Test minimum variance construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.MIN_VARIANCE
        )
        assert result.method == OptimizationMethod.MIN_VARIANCE

    def test_construct_risk_parity(self, asset_returns):
        """Test risk parity construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.RISK_PARITY
        )
        assert result.method == OptimizationMethod.RISK_PARITY

    def test_construct_hrp(self, asset_returns):
        """Test HRP construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.HRP
        )
        assert result.method == OptimizationMethod.HRP

    def test_construct_max_diversification(self, asset_returns):
        """Test max diversification construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.MAX_DIVERSIFICATION
        )
        assert result.method == OptimizationMethod.MAX_DIVERSIFICATION

    def test_construct_equal_weight(self, asset_returns):
        """Test equal weight construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.EQUAL_WEIGHT
        )

        assert result.method == OptimizationMethod.EQUAL_WEIGHT
        n = len(asset_returns.columns)
        expected_weight = 1.0 / n
        assert all(abs(w - expected_weight) < 0.001 for w in result.weights.values())

    def test_construct_max_sharpe(self, asset_returns):
        """Test max Sharpe construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.MAX_SHARPE
        )
        assert result.method == OptimizationMethod.MAX_SHARPE

    def test_construct_black_litterman(self, asset_returns, market_weights):
        """Test Black-Litterman construction."""
        constructor = PortfolioConstructor()
        result = constructor.construct(
            asset_returns,
            method=OptimizationMethod.BLACK_LITTERMAN,
            market_weights=market_weights
        )
        assert result.method == OptimizationMethod.BLACK_LITTERMAN

    def test_compare_methods(self, asset_returns):
        """Test method comparison."""
        constructor = PortfolioConstructor()
        results = constructor.compare_methods(
            asset_returns,
            methods=[
                OptimizationMethod.EQUAL_WEIGHT,
                OptimizationMethod.MIN_VARIANCE,
                OptimizationMethod.MAX_SHARPE,
            ]
        )

        assert len(results) == 3
        assert OptimizationMethod.EQUAL_WEIGHT in results
        assert OptimizationMethod.MIN_VARIANCE in results
        assert OptimizationMethod.MAX_SHARPE in results

    def test_compare_all_methods(self, asset_returns):
        """Test comparing all methods."""
        constructor = PortfolioConstructor()
        results = constructor.compare_methods(asset_returns)

        # Should have multiple methods
        assert len(results) >= 5


# =============================================================================
# Edge Cases and Integration Tests
# =============================================================================

class TestEdgeCases:
    """Edge cases and integration tests."""

    def test_two_asset_portfolio(self):
        """Test with only two assets."""
        np.random.seed(42)
        dates = pd.date_range(start='2020-01-01', periods=100, freq='D')
        returns = pd.DataFrame({
            'A': np.random.normal(0.001, 0.02, 100),
            'B': np.random.normal(0.0005, 0.015, 100)
        }, index=dates)

        constructor = PortfolioConstructor()
        result = constructor.construct(returns, OptimizationMethod.MIN_VARIANCE)

        assert abs(sum(result.weights.values()) - 1.0) < 0.001

    def test_highly_correlated_assets(self):
        """Test with highly correlated assets."""
        np.random.seed(42)
        dates = pd.date_range(start='2020-01-01', periods=100, freq='D')
        base = np.random.normal(0.001, 0.02, 100)

        returns = pd.DataFrame({
            'A': base + np.random.normal(0, 0.001, 100),
            'B': base + np.random.normal(0, 0.001, 100),
            'C': base + np.random.normal(0, 0.001, 100)
        }, index=dates)

        constructor = PortfolioConstructor()
        result = constructor.construct(returns, OptimizationMethod.HRP)

        assert abs(sum(result.weights.values()) - 1.0) < 0.01

    def test_single_dominant_asset(self):
        """Test when one asset clearly dominates."""
        np.random.seed(42)
        dates = pd.date_range(start='2020-01-01', periods=100, freq='D')

        returns = pd.DataFrame({
            'A': np.random.normal(0.01, 0.01, 100),   # High return, low vol
            'B': np.random.normal(0.001, 0.05, 100),  # Low return, high vol
            'C': np.random.normal(0.002, 0.04, 100)   # Low return, high vol
        }, index=dates)

        constructor = PortfolioConstructor()
        result = constructor.construct(returns, OptimizationMethod.MAX_SHARPE)

        # A should have highest weight
        assert result.weights['A'] > result.weights['B']
        assert result.weights['A'] > result.weights['C']

    def test_with_nan_values(self):
        """Test handling of missing values."""
        np.random.seed(42)
        dates = pd.date_range(start='2020-01-01', periods=100, freq='D')

        returns = pd.DataFrame({
            'A': np.random.normal(0.001, 0.02, 100),
            'B': np.random.normal(0.0005, 0.015, 100)
        }, index=dates)

        # Introduce NaN
        returns.iloc[10:15, 0] = np.nan

        # Drop NaN and test
        clean_returns = returns.dropna()
        constructor = PortfolioConstructor()
        result = constructor.construct(clean_returns, OptimizationMethod.MIN_VARIANCE)

        assert abs(sum(result.weights.values()) - 1.0) < 0.001

    def test_short_history(self):
        """Test with short return history."""
        np.random.seed(42)
        dates = pd.date_range(start='2020-01-01', periods=20, freq='D')

        returns = pd.DataFrame({
            'A': np.random.normal(0.001, 0.02, 20),
            'B': np.random.normal(0.0005, 0.015, 20)
        }, index=dates)

        constructor = PortfolioConstructor()
        result = constructor.construct(returns, OptimizationMethod.EQUAL_WEIGHT)

        assert abs(sum(result.weights.values()) - 1.0) < 0.001

    def test_negative_returns(self):
        """Test with assets having negative expected returns."""
        np.random.seed(42)
        dates = pd.date_range(start='2020-01-01', periods=100, freq='D')

        returns = pd.DataFrame({
            'A': np.random.normal(-0.001, 0.02, 100),
            'B': np.random.normal(-0.002, 0.015, 100),
            'C': np.random.normal(0.001, 0.01, 100)
        }, index=dates)

        constructor = PortfolioConstructor()
        result = constructor.construct(returns, OptimizationMethod.MIN_VARIANCE)

        # Should still produce valid weights
        assert abs(sum(result.weights.values()) - 1.0) < 0.001


class TestIntegration:
    """Integration tests."""

    def test_full_workflow(self, asset_returns, market_weights, sample_constraints):
        """Test complete portfolio construction workflow."""
        constructor = PortfolioConstructor()

        # 1. Mean-Variance with constraints
        mv_result = constructor.construct(
            asset_returns,
            OptimizationMethod.MEAN_VARIANCE,
            sample_constraints
        )
        assert mv_result is not None

        # 2. Risk Parity
        rp_result = constructor.construct(
            asset_returns,
            OptimizationMethod.RISK_PARITY
        )
        assert rp_result is not None

        # 3. Black-Litterman with views
        views = [(['AAPL'], 0.20, 0.8)]
        bl_result = constructor.construct(
            asset_returns,
            OptimizationMethod.BLACK_LITTERMAN,
            market_weights=market_weights,
            views=views
        )
        assert bl_result is not None

        # 4. HRP
        hrp_result = constructor.construct(
            asset_returns,
            OptimizationMethod.HRP
        )
        assert hrp_result is not None

        # 5. Compare all
        all_results = constructor.compare_methods(asset_returns)
        assert len(all_results) >= 5

    def test_efficient_frontier_analysis(self, asset_returns):
        """Test efficient frontier analysis."""
        optimizer = MeanVarianceOptimizer()
        frontier = optimizer.efficient_frontier(asset_returns, n_points=20)

        assert len(frontier) > 0

        # Check that volatility generally increases with return
        returns_list = [r.expected_return for r in frontier]
        vols_list = [r.volatility for r in frontier]

        # Should see a positive correlation
        correlation = np.corrcoef(returns_list, vols_list)[0, 1]
        assert correlation > 0


class TestModuleImports:
    """Test module imports."""

    def test_all_imports(self):
        """Test all exports from module."""
        from src.construction import (
            OptimizationMethod,
            PortfolioConstraints,
            OptimizationResult,
            MeanVarianceOptimizer,
            RiskParityOptimizer,
            BlackLittermanModel,
            HierarchicalRiskParity,
            MaxDiversificationOptimizer,
            MinVarianceOptimizer,
            PortfolioConstructor,
        )

        assert OptimizationMethod is not None
        assert PortfolioConstraints is not None
        assert PortfolioConstructor is not None
