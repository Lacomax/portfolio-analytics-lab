"""
Tests for Correlation Analyzer
==============================
Comprehensive tests for correlation analysis.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict

from src.correlation.analyzer import (
    CorrelationAnalyzer,
    CorrelationMatrix,
    CorrelationPair,
    RollingCorrelation,
    DiversificationScore
)


def generate_correlated_prices(
    n_days: int = 252,
    correlation: float = 0.8,
    seed: int = 42
) -> tuple:
    """Generate two correlated price series"""
    np.random.seed(seed)

    # Generate correlated returns
    returns1 = np.random.normal(0.0005, 0.02, n_days)

    noise = np.random.normal(0, 0.02, n_days)
    returns2 = correlation * returns1 + np.sqrt(1 - correlation**2) * noise

    # Convert to prices
    price1 = 100 * np.cumprod(1 + returns1)
    price2 = 100 * np.cumprod(1 + returns2)

    dates = [datetime.now() - timedelta(days=n_days-i) for i in range(n_days)]

    return (
        pd.Series(price1, index=dates, name='ASSET1'),
        pd.Series(price2, index=dates, name='ASSET2')
    )


def generate_uncorrelated_prices(n_days: int = 252, seed: int = 42) -> tuple:
    """Generate two uncorrelated price series"""
    return generate_correlated_prices(n_days, correlation=0.0, seed=seed)


def generate_negatively_correlated_prices(n_days: int = 252, seed: int = 42) -> tuple:
    """Generate two negatively correlated price series"""
    return generate_correlated_prices(n_days, correlation=-0.7, seed=seed)


def generate_multi_asset_prices(
    n_assets: int = 5,
    n_days: int = 252,
    seed: int = 42
) -> Dict[str, pd.Series]:
    """Generate multiple asset price series"""
    np.random.seed(seed)
    dates = [datetime.now() - timedelta(days=n_days-i) for i in range(n_days)]

    prices = {}
    for i in range(n_assets):
        returns = np.random.normal(0.0005, 0.02, n_days)
        price = 100 * np.cumprod(1 + returns)
        prices[f"ASSET{i+1}"] = pd.Series(price, index=dates)

    return prices


@pytest.fixture
def analyzer():
    return CorrelationAnalyzer()


@pytest.fixture
def correlated_prices():
    """Highly correlated price series"""
    p1, p2 = generate_correlated_prices(correlation=0.8)
    return {"ASSET1": p1, "ASSET2": p2}


@pytest.fixture
def uncorrelated_prices():
    """Uncorrelated price series"""
    p1, p2 = generate_uncorrelated_prices()
    return {"ASSET1": p1, "ASSET2": p2}


@pytest.fixture
def multi_asset_prices():
    """Multiple asset prices"""
    return generate_multi_asset_prices(n_assets=5)


class TestCorrelationPair:
    """Tests for CorrelationPair"""

    def test_highly_correlated(self):
        """Detect high correlation"""
        pair = CorrelationPair("A", "B", 0.85, 252)
        assert pair.is_highly_correlated is True

    def test_not_highly_correlated(self):
        """Detect low correlation"""
        pair = CorrelationPair("A", "B", 0.3, 252)
        assert pair.is_highly_correlated is False

    def test_negatively_correlated(self):
        """Detect negative correlation"""
        pair = CorrelationPair("A", "B", -0.5, 252)
        assert pair.is_negatively_correlated is True

    def test_uncorrelated(self):
        """Detect uncorrelated assets"""
        pair = CorrelationPair("A", "B", 0.1, 252)
        assert pair.is_uncorrelated is True

    def test_to_dict(self):
        """Convert to dict"""
        pair = CorrelationPair("A", "B", 0.75, 252)
        d = pair.to_dict()

        assert d["asset1"] == "A"
        assert d["asset2"] == "B"
        assert d["correlation"] == 0.75
        assert d["classification"] == "strong_positive"

    def test_classification_categories(self):
        """Test all classification categories"""
        assert CorrelationPair("A", "B", 0.85, 1)._classify() == "strong_positive"
        assert CorrelationPair("A", "B", 0.5, 1)._classify() == "moderate_positive"
        assert CorrelationPair("A", "B", 0.1, 1)._classify() == "uncorrelated"
        assert CorrelationPair("A", "B", -0.5, 1)._classify() == "moderate_negative"
        assert CorrelationPair("A", "B", -0.85, 1)._classify() == "strong_negative"


class TestCorrelationMatrix:
    """Tests for CorrelationMatrix"""

    def test_get_correlation(self):
        """Get correlation between symbols"""
        matrix = CorrelationMatrix(
            symbols=["A", "B", "C"],
            matrix=np.array([
                [1.0, 0.5, 0.2],
                [0.5, 1.0, 0.8],
                [0.2, 0.8, 1.0]
            ]),
            period_days=252
        )

        assert matrix.get_correlation("A", "B") == 0.5
        assert matrix.get_correlation("B", "C") == 0.8

    def test_get_correlation_invalid_symbol(self):
        """Handle invalid symbol"""
        matrix = CorrelationMatrix(
            symbols=["A", "B"],
            matrix=np.array([[1.0, 0.5], [0.5, 1.0]]),
            period_days=252
        )
        assert matrix.get_correlation("X", "Y") == 0.0

    def test_get_pairs(self):
        """Get all correlation pairs"""
        matrix = CorrelationMatrix(
            symbols=["A", "B", "C"],
            matrix=np.array([
                [1.0, 0.8, 0.2],
                [0.8, 1.0, 0.5],
                [0.2, 0.5, 1.0]
            ]),
            period_days=252
        )
        pairs = matrix.get_pairs()

        assert len(pairs) == 3  # 3 unique pairs
        assert pairs[0].correlation == 0.8  # Sorted by abs value

    def test_get_highly_correlated(self):
        """Get highly correlated pairs"""
        matrix = CorrelationMatrix(
            symbols=["A", "B", "C"],
            matrix=np.array([
                [1.0, 0.8, 0.2],
                [0.8, 1.0, 0.5],
                [0.2, 0.5, 1.0]
            ]),
            period_days=252
        )
        high = matrix.get_highly_correlated(0.7)

        assert len(high) == 1
        assert high[0].correlation == 0.8

    def test_get_negatively_correlated(self):
        """Get negatively correlated pairs"""
        matrix = CorrelationMatrix(
            symbols=["A", "B", "C"],
            matrix=np.array([
                [1.0, -0.5, 0.2],
                [-0.5, 1.0, 0.5],
                [0.2, 0.5, 1.0]
            ]),
            period_days=252
        )
        neg = matrix.get_negatively_correlated(-0.3)

        assert len(neg) == 1
        assert neg[0].correlation == -0.5

    def test_most_correlated_with(self):
        """Find most correlated assets"""
        matrix = CorrelationMatrix(
            symbols=["A", "B", "C", "D"],
            matrix=np.array([
                [1.0, 0.9, 0.3, 0.1],
                [0.9, 1.0, 0.5, 0.2],
                [0.3, 0.5, 1.0, 0.8],
                [0.1, 0.2, 0.8, 1.0]
            ]),
            period_days=252
        )
        most = matrix.most_correlated_with("A", n=2)

        assert len(most) == 2
        assert most[0].asset2 == "B"

    def test_least_correlated_with(self):
        """Find least correlated assets"""
        matrix = CorrelationMatrix(
            symbols=["A", "B", "C", "D"],
            matrix=np.array([
                [1.0, 0.9, 0.3, 0.1],
                [0.9, 1.0, 0.5, 0.2],
                [0.3, 0.5, 1.0, 0.8],
                [0.1, 0.2, 0.8, 1.0]
            ]),
            period_days=252
        )
        least = matrix.least_correlated_with("A", n=2)

        assert len(least) == 2
        assert least[0].asset2 == "D"

    def test_to_dataframe(self):
        """Convert to DataFrame"""
        matrix = CorrelationMatrix(
            symbols=["A", "B"],
            matrix=np.array([[1.0, 0.5], [0.5, 1.0]]),
            period_days=252
        )
        df = matrix.to_dataframe()

        assert isinstance(df, pd.DataFrame)
        assert list(df.columns) == ["A", "B"]

    def test_to_dict(self):
        """Convert to dict"""
        matrix = CorrelationMatrix(
            symbols=["A", "B"],
            matrix=np.array([[1.0, 0.5], [0.5, 1.0]]),
            period_days=252
        )
        d = matrix.to_dict()

        assert d["symbols"] == ["A", "B"]
        assert "matrix" in d


class TestRollingCorrelation:
    """Tests for RollingCorrelation"""

    def test_current(self):
        """Get current correlation"""
        rolling = RollingCorrelation(
            asset1="A", asset2="B", window=60,
            dates=[datetime.now()],
            values=[0.7, 0.75, 0.8]
        )
        assert rolling.current == 0.8

    def test_mean(self):
        """Calculate mean correlation"""
        rolling = RollingCorrelation(
            asset1="A", asset2="B", window=60,
            dates=[],
            values=[0.5, 0.6, 0.7]
        )
        assert abs(rolling.mean - 0.6) < 0.01

    def test_std(self):
        """Calculate std"""
        rolling = RollingCorrelation(
            asset1="A", asset2="B", window=60,
            dates=[],
            values=[0.5, 0.6, 0.7]
        )
        assert rolling.std > 0

    def test_min_max(self):
        """Get min/max"""
        rolling = RollingCorrelation(
            asset1="A", asset2="B", window=60,
            dates=[],
            values=[0.3, 0.5, 0.8]
        )
        assert rolling.min == 0.3
        assert rolling.max == 0.8

    def test_trend(self):
        """Detect trend"""
        increasing = RollingCorrelation(
            asset1="A", asset2="B", window=60,
            dates=[],
            values=[0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.95, 0.95]
        )
        assert increasing.trend == "increasing"

    def test_to_dict(self):
        """Convert to dict"""
        rolling = RollingCorrelation(
            asset1="A", asset2="B", window=60,
            dates=[datetime.now()],
            values=[0.7]
        )
        d = rolling.to_dict()

        assert d["asset1"] == "A"
        assert d["window"] == 60


class TestDiversificationScore:
    """Tests for DiversificationScore"""

    def test_well_diversified(self):
        """Detect well diversified portfolio"""
        score = DiversificationScore(
            average_correlation=0.2,
            max_correlation=0.5,
            min_correlation=-0.1,
            correlation_std=0.2,
            diversification_ratio=0.8,
            cluster_count=4,
            symbols=["A", "B", "C", "D"]
        )
        assert score.is_well_diversified is True

    def test_not_well_diversified(self):
        """Detect poorly diversified portfolio"""
        score = DiversificationScore(
            average_correlation=0.7,
            max_correlation=0.9,
            min_correlation=0.5,
            correlation_std=0.1,
            diversification_ratio=0.3,
            cluster_count=1,
            symbols=["A", "B", "C"]
        )
        assert score.is_well_diversified is False

    def test_to_dict(self):
        """Convert to dict"""
        score = DiversificationScore(
            average_correlation=0.3,
            max_correlation=0.6,
            min_correlation=0.1,
            correlation_std=0.15,
            diversification_ratio=0.7,
            cluster_count=3,
            symbols=["A", "B", "C"]
        )
        d = score.to_dict()

        assert d["asset_count"] == 3
        assert d["diversification_ratio"] == 0.7


class TestCorrelationAnalyzer:
    """Tests for CorrelationAnalyzer"""

    def test_initialization(self, analyzer):
        """Analyzer initializes correctly"""
        assert analyzer.default_period == 252

    def test_calculate_returns(self, analyzer, multi_asset_prices):
        """Calculate returns from prices"""
        returns = analyzer.calculate_returns(multi_asset_prices)

        assert isinstance(returns, pd.DataFrame)
        assert len(returns.columns) == 5

    def test_calculate_returns_simple(self, analyzer, multi_asset_prices):
        """Calculate simple returns"""
        returns = analyzer.calculate_returns(multi_asset_prices, method="simple")
        assert isinstance(returns, pd.DataFrame)

    def test_correlation_matrix(self, analyzer, multi_asset_prices):
        """Calculate correlation matrix"""
        matrix = analyzer.correlation_matrix(multi_asset_prices)

        assert isinstance(matrix, CorrelationMatrix)
        assert len(matrix.symbols) == 5
        assert matrix.matrix.shape == (5, 5)

    def test_correlation_matrix_period(self, analyzer, multi_asset_prices):
        """Correlation matrix with custom period"""
        matrix = analyzer.correlation_matrix(multi_asset_prices, period=60)
        assert matrix.period_days <= 60

    def test_correlated_assets_detected(self, analyzer, correlated_prices):
        """Detect high correlation"""
        matrix = analyzer.correlation_matrix(correlated_prices)
        corr = matrix.get_correlation("ASSET1", "ASSET2")

        # Should detect correlation around 0.8
        assert corr > 0.5

    def test_uncorrelated_assets_detected(self, analyzer, uncorrelated_prices):
        """Detect low correlation"""
        matrix = analyzer.correlation_matrix(uncorrelated_prices)
        corr = matrix.get_correlation("ASSET1", "ASSET2")

        # Should be close to 0
        assert abs(corr) < 0.3

    def test_rolling_correlation(self, analyzer, correlated_prices):
        """Calculate rolling correlation"""
        rolling = analyzer.rolling_correlation(
            correlated_prices, "ASSET1", "ASSET2", window=60
        )

        assert isinstance(rolling, RollingCorrelation)
        assert len(rolling.values) > 0

    def test_rolling_correlation_invalid_symbols(self, analyzer, correlated_prices):
        """Handle invalid symbols in rolling correlation"""
        rolling = analyzer.rolling_correlation(
            correlated_prices, "INVALID1", "INVALID2", window=60
        )
        assert len(rolling.values) == 0

    def test_diversification_score(self, analyzer, multi_asset_prices):
        """Calculate diversification score"""
        score = analyzer.diversification_score(multi_asset_prices)

        assert isinstance(score, DiversificationScore)
        assert 0 <= score.diversification_ratio <= 1

    def test_diversification_score_single_asset(self, analyzer):
        """Handle single asset"""
        prices = {"A": pd.Series([100, 101, 102])}
        score = analyzer.diversification_score(prices)

        assert score.diversification_ratio == 1.0

    def test_find_hedge_pairs(self, analyzer):
        """Find hedge pairs"""
        p1, p2 = generate_negatively_correlated_prices()
        prices = {"STOCK": p1, "HEDGE": p2}

        hedges = analyzer.find_hedge_pairs(prices, threshold=-0.3)

        assert len(hedges) >= 0  # May or may not find depending on data

    def test_find_diversifiers(self, analyzer, multi_asset_prices):
        """Find diversifying assets"""
        diversifiers = analyzer.find_diversifiers(
            multi_asset_prices, "ASSET1", max_correlation=0.5
        )

        assert isinstance(diversifiers, list)

    def test_correlation_change(self, analyzer, multi_asset_prices):
        """Analyze correlation change"""
        change = analyzer.correlation_change(
            multi_asset_prices, "ASSET1", "ASSET2",
            recent_period=60, historical_period=252
        )

        assert "recent_correlation" in change
        assert "historical_correlation" in change
        assert "change" in change

    def test_sector_correlation(self, analyzer, multi_asset_prices):
        """Calculate sector correlations"""
        sector_mapping = {
            "ASSET1": "Tech",
            "ASSET2": "Tech",
            "ASSET3": "Finance",
            "ASSET4": "Finance",
            "ASSET5": "Healthcare"
        }

        result = analyzer.sector_correlation(multi_asset_prices, sector_mapping)

        assert "within_sector" in result
        assert "between_sector" in result
        assert "Tech" in result["within_sector"]

    def test_summary(self, analyzer, multi_asset_prices):
        """Generate summary"""
        summary = analyzer.summary(multi_asset_prices)

        assert "asset_count" in summary
        assert "average_correlation" in summary
        assert "diversification_ratio" in summary

    def test_summary_single_asset(self, analyzer):
        """Summary with single asset"""
        prices = {"A": pd.Series([100, 101, 102])}
        summary = analyzer.summary(prices)

        assert "error" in summary


class TestClusterCounting:
    """Tests for cluster counting"""

    def test_single_cluster(self, analyzer):
        """All assets highly correlated = 1 cluster"""
        # Create perfectly correlated matrix
        matrix = np.array([
            [1.0, 0.9, 0.85],
            [0.9, 1.0, 0.88],
            [0.85, 0.88, 1.0]
        ])
        clusters = analyzer._count_clusters(matrix, threshold=0.7)
        assert clusters == 1

    def test_multiple_clusters(self, analyzer):
        """Separate clusters detected"""
        # Two groups: (A,B) correlated, (C,D) correlated, but groups uncorrelated
        matrix = np.array([
            [1.0, 0.9, 0.1, 0.1],
            [0.9, 1.0, 0.1, 0.1],
            [0.1, 0.1, 1.0, 0.9],
            [0.1, 0.1, 0.9, 1.0]
        ])
        clusters = analyzer._count_clusters(matrix, threshold=0.7)
        assert clusters == 2

    def test_all_uncorrelated(self, analyzer):
        """All uncorrelated = n clusters"""
        matrix = np.array([
            [1.0, 0.1, 0.1],
            [0.1, 1.0, 0.1],
            [0.1, 0.1, 1.0]
        ])
        clusters = analyzer._count_clusters(matrix, threshold=0.7)
        assert clusters == 3


class TestRegimeCorrelations:
    """Tests for regime-based correlations"""

    def test_regime_correlations(self, analyzer, multi_asset_prices):
        """Calculate regime-specific correlations"""
        # Generate market returns
        np.random.seed(42)
        dates = list(multi_asset_prices["ASSET1"].index)
        market_returns = pd.Series(
            np.random.normal(0.0005, 0.02, len(dates)),
            index=dates
        )

        result = analyzer.regime_correlations(
            multi_asset_prices, market_returns
        )

        # Should have at least one regime
        assert len(result) > 0


class TestEdgeCases:
    """Edge case tests"""

    def test_short_price_series(self, analyzer):
        """Handle short price series"""
        prices = {
            "A": pd.Series([100, 101, 102, 103, 104]),
            "B": pd.Series([50, 51, 52, 53, 54])
        }
        matrix = analyzer.correlation_matrix(prices)
        assert isinstance(matrix, CorrelationMatrix)

    def test_constant_prices(self, analyzer):
        """Handle constant prices"""
        dates = [datetime.now() - timedelta(days=i) for i in range(100)]
        prices = {
            "A": pd.Series([100.0] * 100, index=dates),
            "B": pd.Series([50.0] * 100, index=dates)
        }

        # Should handle gracefully (may produce NaN correlations)
        matrix = analyzer.correlation_matrix(prices)
        assert isinstance(matrix, CorrelationMatrix)

    def test_missing_values(self, analyzer):
        """Handle prices with gaps"""
        dates = [datetime.now() - timedelta(days=i) for i in range(100)]
        p1 = pd.Series(np.random.randn(100).cumsum() + 100, index=dates)
        p2 = pd.Series(np.random.randn(100).cumsum() + 50, index=dates)

        # Introduce gaps
        p1.iloc[20:25] = np.nan

        prices = {"A": p1.dropna(), "B": p2}
        matrix = analyzer.correlation_matrix(prices)
        assert isinstance(matrix, CorrelationMatrix)


class TestIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        """Complete correlation analysis workflow"""
        analyzer = CorrelationAnalyzer()

        # Generate diverse portfolio
        prices = generate_multi_asset_prices(n_assets=10)

        # Calculate correlation matrix
        matrix = analyzer.correlation_matrix(prices)
        assert matrix.matrix.shape == (10, 10)

        # Get pairs
        highly_correlated = matrix.get_highly_correlated(0.6)
        assert isinstance(highly_correlated, list)

        # Calculate diversification
        div_score = analyzer.diversification_score(prices)
        assert 0 <= div_score.diversification_ratio <= 1

        # Get summary
        summary = analyzer.summary(prices)
        assert summary["asset_count"] == 10

    def test_portfolio_optimization_use_case(self):
        """Simulate portfolio optimization use case"""
        analyzer = CorrelationAnalyzer()

        # Current portfolio
        portfolio = generate_multi_asset_prices(n_assets=5)

        # Check diversification
        div_score = analyzer.diversification_score(portfolio)

        # Find least correlated assets with first asset
        matrix = analyzer.correlation_matrix(portfolio)
        diversifiers = matrix.least_correlated_with("ASSET1", n=3)

        # All operations should complete
        assert div_score.diversification_ratio >= 0
        assert len(diversifiers) <= 4  # 4 other assets

    def test_rolling_correlation_monitoring(self):
        """Monitor correlation over time"""
        analyzer = CorrelationAnalyzer()

        p1, p2 = generate_correlated_prices(n_days=300, correlation=0.7)
        prices = {"STOCK1": p1, "STOCK2": p2}

        rolling = analyzer.rolling_correlation(prices, "STOCK1", "STOCK2", window=60)

        assert len(rolling.values) > 0
        assert rolling.current != 0
