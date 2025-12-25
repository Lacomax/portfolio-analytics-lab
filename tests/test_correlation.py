"""
Comprehensive tests for the Correlation Analysis module.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from src.correlation import (
    CorrelationAnalyzer,
    CorrelationMatrix,
    CorrelationPair,
    RollingCorrelation,
    DiversificationScore,
)


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def sample_prices():
    """Create sample price data for testing."""
    dates = pd.date_range(start='2023-01-01', periods=300, freq='D')
    np.random.seed(42)

    # Create correlated price series
    base = 100 + np.cumsum(np.random.randn(300) * 0.5)

    return {
        'AAPL': pd.Series(base + np.random.randn(300) * 2, index=dates),
        'MSFT': pd.Series(base * 0.8 + np.random.randn(300) * 1.5 + 50, index=dates),  # Highly correlated
        'GOOG': pd.Series(base * 0.5 + np.random.randn(300) * 3 + 80, index=dates),  # Moderately correlated
        'AMZN': pd.Series(100 + np.cumsum(np.random.randn(300) * 0.8), index=dates),  # Less correlated
    }


@pytest.fixture
def uncorrelated_prices():
    """Create uncorrelated price data."""
    dates = pd.date_range(start='2023-01-01', periods=300, freq='D')
    np.random.seed(123)

    return {
        'A': pd.Series(100 + np.cumsum(np.random.randn(300) * 0.5), index=dates),
        'B': pd.Series(100 + np.cumsum(np.random.randn(300) * 0.5), index=dates),
        'C': pd.Series(100 + np.cumsum(np.random.randn(300) * 0.5), index=dates),
    }


@pytest.fixture
def negatively_correlated_prices():
    """Create negatively correlated price data."""
    dates = pd.date_range(start='2023-01-01', periods=300, freq='D')
    np.random.seed(456)

    base = np.cumsum(np.random.randn(300) * 0.5)

    return {
        'LONG': pd.Series(100 + base, index=dates),
        'SHORT': pd.Series(100 - base * 0.8 + np.random.randn(300) * 0.2, index=dates),  # Negatively correlated
    }


@pytest.fixture
def analyzer():
    """Create correlation analyzer."""
    return CorrelationAnalyzer(default_period=252)


# ============================================================================
# CorrelationPair Tests
# ============================================================================

class TestCorrelationPair:
    """Tests for CorrelationPair class."""

    def test_pair_creation(self):
        """Test creating a correlation pair."""
        pair = CorrelationPair(
            asset1="AAPL",
            asset2="MSFT",
            correlation=0.85,
            period_days=252
        )
        assert pair.asset1 == "AAPL"
        assert pair.asset2 == "MSFT"
        assert pair.correlation == 0.85
        assert pair.period_days == 252

    def test_is_highly_correlated(self):
        """Test high correlation detection."""
        high = CorrelationPair("A", "B", 0.8, 100)
        low = CorrelationPair("A", "C", 0.5, 100)
        negative = CorrelationPair("A", "D", -0.9, 100)

        assert high.is_highly_correlated is True
        assert low.is_highly_correlated is False
        assert negative.is_highly_correlated is True  # Absolute value > 0.7

    def test_is_negatively_correlated(self):
        """Test negative correlation detection."""
        positive = CorrelationPair("A", "B", 0.5, 100)
        slightly_negative = CorrelationPair("A", "C", -0.2, 100)
        strongly_negative = CorrelationPair("A", "D", -0.6, 100)

        assert positive.is_negatively_correlated is False
        assert slightly_negative.is_negatively_correlated is False
        assert strongly_negative.is_negatively_correlated is True

    def test_is_uncorrelated(self):
        """Test uncorrelated detection."""
        uncorrelated = CorrelationPair("A", "B", 0.1, 100)
        correlated = CorrelationPair("A", "C", 0.5, 100)

        assert uncorrelated.is_uncorrelated is True
        assert correlated.is_uncorrelated is False

    def test_classification(self):
        """Test correlation classification."""
        cases = [
            (0.85, "strong_positive"),
            (0.5, "moderate_positive"),
            (0.1, "uncorrelated"),
            (-0.5, "moderate_negative"),
            (-0.85, "strong_negative"),
        ]

        for corr, expected in cases:
            pair = CorrelationPair("A", "B", corr, 100)
            assert pair._classify() == expected

    def test_to_dict(self):
        """Test dictionary conversion."""
        pair = CorrelationPair("AAPL", "MSFT", 0.756789, 252)
        d = pair.to_dict()

        assert d['asset1'] == "AAPL"
        assert d['asset2'] == "MSFT"
        assert d['correlation'] == 0.7568  # Rounded to 4 decimals
        assert d['period_days'] == 252
        assert 'classification' in d


# ============================================================================
# CorrelationMatrix Tests
# ============================================================================

class TestCorrelationMatrix:
    """Tests for CorrelationMatrix class."""

    @pytest.fixture
    def matrix(self):
        """Create sample correlation matrix."""
        symbols = ['A', 'B', 'C', 'D']
        # Create symmetric correlation matrix
        corr = np.array([
            [1.0, 0.8, 0.3, -0.2],
            [0.8, 1.0, 0.5, 0.1],
            [0.3, 0.5, 1.0, 0.7],
            [-0.2, 0.1, 0.7, 1.0]
        ])
        return CorrelationMatrix(
            symbols=symbols,
            matrix=corr,
            period_days=100
        )

    def test_get_correlation(self, matrix):
        """Test getting correlation between symbols."""
        assert matrix.get_correlation('A', 'B') == 0.8
        assert matrix.get_correlation('A', 'D') == -0.2
        assert matrix.get_correlation('A', 'A') == 1.0

    def test_get_correlation_unknown_symbol(self, matrix):
        """Test getting correlation with unknown symbol."""
        assert matrix.get_correlation('A', 'UNKNOWN') == 0.0

    def test_get_pairs(self, matrix):
        """Test getting all pairs."""
        pairs = matrix.get_pairs(min_correlation=0)
        # Should have 6 pairs (4 choose 2)
        assert len(pairs) == 6

        # Check sorted by absolute correlation
        assert abs(pairs[0].correlation) >= abs(pairs[-1].correlation)

    def test_get_pairs_with_threshold(self, matrix):
        """Test getting pairs above threshold."""
        pairs = matrix.get_pairs(min_correlation=0.5)
        for pair in pairs:
            assert abs(pair.correlation) >= 0.5

    def test_get_highly_correlated(self, matrix):
        """Test getting highly correlated pairs."""
        pairs = matrix.get_highly_correlated(threshold=0.7)
        for pair in pairs:
            assert pair.correlation >= 0.7

    def test_get_negatively_correlated(self, matrix):
        """Test getting negatively correlated pairs."""
        pairs = matrix.get_negatively_correlated(threshold=-0.1)
        for pair in pairs:
            assert pair.correlation < -0.1

    def test_get_uncorrelated(self, matrix):
        """Test getting uncorrelated pairs."""
        pairs = matrix.get_uncorrelated(threshold=0.3)
        for pair in pairs:
            assert abs(pair.correlation) < 0.3

    def test_most_correlated_with(self, matrix):
        """Test finding most correlated assets."""
        pairs = matrix.most_correlated_with('A', n=2)
        assert len(pairs) == 2
        assert pairs[0].asset1 == 'A'
        assert abs(pairs[0].correlation) >= abs(pairs[1].correlation)

    def test_least_correlated_with(self, matrix):
        """Test finding least correlated assets."""
        pairs = matrix.least_correlated_with('A', n=2)
        assert len(pairs) == 2
        assert abs(pairs[0].correlation) <= abs(pairs[1].correlation)

    def test_most_correlated_unknown_symbol(self, matrix):
        """Test most correlated with unknown symbol."""
        pairs = matrix.most_correlated_with('UNKNOWN', n=5)
        assert pairs == []

    def test_to_dataframe(self, matrix):
        """Test DataFrame conversion."""
        df = matrix.to_dataframe()
        assert isinstance(df, pd.DataFrame)
        assert list(df.columns) == matrix.symbols
        assert list(df.index) == matrix.symbols

    def test_to_dict(self, matrix):
        """Test dictionary conversion."""
        d = matrix.to_dict()
        assert d['symbols'] == matrix.symbols
        assert d['period_days'] == matrix.period_days
        assert 'timestamp' in d


# ============================================================================
# RollingCorrelation Tests
# ============================================================================

class TestRollingCorrelation:
    """Tests for RollingCorrelation class."""

    @pytest.fixture
    def rolling(self):
        """Create sample rolling correlation."""
        dates = [datetime(2023, 1, 1) + timedelta(days=i) for i in range(100)]
        values = [0.5 + 0.3 * np.sin(i / 10) for i in range(100)]
        return RollingCorrelation(
            asset1="AAPL",
            asset2="MSFT",
            window=20,
            dates=dates,
            values=values
        )

    def test_current(self, rolling):
        """Test current correlation."""
        assert rolling.current == rolling.values[-1]

    def test_mean(self, rolling):
        """Test mean correlation."""
        expected = np.mean(rolling.values)
        assert abs(rolling.mean - expected) < 0.001

    def test_std(self, rolling):
        """Test standard deviation."""
        expected = np.std(rolling.values)
        assert abs(rolling.std - expected) < 0.001

    def test_min_max(self, rolling):
        """Test min and max values."""
        assert rolling.min == min(rolling.values)
        assert rolling.max == max(rolling.values)

    def test_trend_detection(self):
        """Test trend detection."""
        # Increasing trend
        increasing = RollingCorrelation(
            asset1="A", asset2="B", window=20,
            dates=[datetime(2023, 1, 1) + timedelta(days=i) for i in range(30)],
            values=[0.3 + 0.02 * i for i in range(30)]
        )
        assert increasing.trend == "increasing"

        # Decreasing trend
        decreasing = RollingCorrelation(
            asset1="A", asset2="B", window=20,
            dates=[datetime(2023, 1, 1) + timedelta(days=i) for i in range(30)],
            values=[0.8 - 0.02 * i for i in range(30)]
        )
        assert decreasing.trend == "decreasing"

        # Stable trend
        stable = RollingCorrelation(
            asset1="A", asset2="B", window=20,
            dates=[datetime(2023, 1, 1) + timedelta(days=i) for i in range(30)],
            values=[0.5 + 0.001 * np.random.randn() for i in range(30)]
        )
        assert stable.trend == "stable"

    def test_trend_insufficient_data(self):
        """Test trend with insufficient data."""
        short = RollingCorrelation(
            asset1="A", asset2="B", window=20,
            dates=[datetime(2023, 1, 1)],
            values=[0.5]
        )
        assert short.trend == "unknown"

    def test_empty_rolling(self):
        """Test empty rolling correlation."""
        empty = RollingCorrelation(
            asset1="A", asset2="B", window=20,
            dates=[], values=[]
        )
        assert empty.current == 0.0
        assert empty.mean == 0.0
        assert empty.std == 0.0

    def test_to_dict(self, rolling):
        """Test dictionary conversion."""
        d = rolling.to_dict()
        assert d['asset1'] == "AAPL"
        assert d['asset2'] == "MSFT"
        assert d['window'] == 20
        assert 'trend' in d

    def test_to_dataframe(self, rolling):
        """Test DataFrame conversion."""
        df = rolling.to_dataframe()
        assert len(df) == len(rolling.values)
        assert 'date' in df.columns
        assert 'correlation' in df.columns


# ============================================================================
# DiversificationScore Tests
# ============================================================================

class TestDiversificationScore:
    """Tests for DiversificationScore class."""

    def test_well_diversified(self):
        """Test well diversified portfolio."""
        score = DiversificationScore(
            average_correlation=0.2,
            max_correlation=0.5,
            min_correlation=-0.3,
            correlation_std=0.15,
            diversification_ratio=0.75,
            cluster_count=5,
            symbols=['A', 'B', 'C', 'D', 'E']
        )
        assert score.is_well_diversified is True

    def test_poorly_diversified(self):
        """Test poorly diversified portfolio."""
        score = DiversificationScore(
            average_correlation=0.7,
            max_correlation=0.95,
            min_correlation=0.4,
            correlation_std=0.1,
            diversification_ratio=0.3,
            cluster_count=2,
            symbols=['A', 'B', 'C', 'D', 'E']
        )
        assert score.is_well_diversified is False

    def test_to_dict(self):
        """Test dictionary conversion."""
        score = DiversificationScore(
            average_correlation=0.25,
            max_correlation=0.6,
            min_correlation=-0.2,
            correlation_std=0.2,
            diversification_ratio=0.65,
            cluster_count=3,
            symbols=['A', 'B', 'C']
        )
        d = score.to_dict()

        assert 'average_correlation' in d
        assert 'diversification_ratio' in d
        assert d['asset_count'] == 3
        assert d['is_well_diversified'] is True


# ============================================================================
# CorrelationAnalyzer Tests
# ============================================================================

class TestCorrelationAnalyzer:
    """Tests for CorrelationAnalyzer class."""

    def test_calculate_returns_log(self, analyzer, sample_prices):
        """Test log returns calculation."""
        returns = analyzer.calculate_returns(sample_prices, method='log')

        assert isinstance(returns, pd.DataFrame)
        assert set(returns.columns) == set(sample_prices.keys())
        assert not returns.isnull().any().any()

    def test_calculate_returns_simple(self, analyzer, sample_prices):
        """Test simple returns calculation."""
        returns = analyzer.calculate_returns(sample_prices, method='simple')

        assert isinstance(returns, pd.DataFrame)
        assert len(returns) < len(list(sample_prices.values())[0])  # NaN dropped

    def test_correlation_matrix_creation(self, analyzer, sample_prices):
        """Test correlation matrix creation."""
        matrix = analyzer.correlation_matrix(sample_prices)

        assert isinstance(matrix, CorrelationMatrix)
        assert len(matrix.symbols) == len(sample_prices)
        # Diagonal should be 1
        for i in range(len(matrix.symbols)):
            assert abs(matrix.matrix[i, i] - 1.0) < 0.001

    def test_correlation_matrix_symmetric(self, analyzer, sample_prices):
        """Test correlation matrix is symmetric."""
        matrix = analyzer.correlation_matrix(sample_prices)

        for i in range(len(matrix.symbols)):
            for j in range(len(matrix.symbols)):
                assert abs(matrix.matrix[i, j] - matrix.matrix[j, i]) < 0.001

    def test_correlation_matrix_pearson(self, analyzer, sample_prices):
        """Test Pearson correlation method."""
        matrix = analyzer.correlation_matrix(sample_prices, method='pearson')
        assert matrix is not None

    def test_correlation_matrix_spearman(self, analyzer, sample_prices):
        """Test Spearman correlation method."""
        matrix = analyzer.correlation_matrix(sample_prices, method='spearman')
        assert matrix is not None

    def test_correlation_matrix_kendall(self, analyzer, sample_prices):
        """Test Kendall correlation method."""
        matrix = analyzer.correlation_matrix(sample_prices, method='kendall')
        assert matrix is not None

    def test_correlation_matrix_with_period(self, analyzer, sample_prices):
        """Test correlation matrix with specific period."""
        matrix = analyzer.correlation_matrix(sample_prices, period=60)
        assert matrix.period_days <= 60

    def test_correlation_from_returns(self, analyzer, sample_prices):
        """Test correlation from returns DataFrame."""
        returns = analyzer.calculate_returns(sample_prices)
        matrix = analyzer.correlation_from_returns(returns)

        assert isinstance(matrix, CorrelationMatrix)
        assert matrix.period_days == len(returns)

    def test_rolling_correlation(self, analyzer, sample_prices):
        """Test rolling correlation calculation."""
        rolling = analyzer.rolling_correlation(
            sample_prices, 'AAPL', 'MSFT', window=30
        )

        assert isinstance(rolling, RollingCorrelation)
        assert rolling.asset1 == 'AAPL'
        assert rolling.asset2 == 'MSFT'
        assert rolling.window == 30
        assert len(rolling.values) > 0

    def test_rolling_correlation_missing_symbol(self, analyzer, sample_prices):
        """Test rolling correlation with missing symbol."""
        rolling = analyzer.rolling_correlation(
            sample_prices, 'AAPL', 'UNKNOWN', window=30
        )

        assert rolling.values == []
        assert rolling.dates == []

    def test_rolling_correlation_short_data(self, analyzer):
        """Test rolling correlation with insufficient data."""
        dates = pd.date_range(start='2023-01-01', periods=20, freq='D')
        short_prices = {
            'A': pd.Series(range(20), index=dates),
            'B': pd.Series(range(20), index=dates),
        }

        rolling = analyzer.rolling_correlation(short_prices, 'A', 'B', window=30)
        assert rolling.values == []

    def test_diversification_score(self, analyzer, sample_prices):
        """Test diversification score calculation."""
        score = analyzer.diversification_score(sample_prices)

        assert isinstance(score, DiversificationScore)
        assert 0 <= score.diversification_ratio <= 1
        assert score.cluster_count >= 1
        assert len(score.symbols) == len(sample_prices)

    def test_diversification_score_single_asset(self, analyzer):
        """Test diversification score with single asset."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='D')
        single = {'A': pd.Series(range(100), index=dates)}

        score = analyzer.diversification_score(single)
        assert score.diversification_ratio == 1.0

    def test_diversification_uncorrelated(self, analyzer, uncorrelated_prices):
        """Test diversification with uncorrelated assets."""
        score = analyzer.diversification_score(uncorrelated_prices)
        # Uncorrelated assets should have high diversification
        assert score.diversification_ratio > 0.5

    def test_find_hedge_pairs(self, analyzer, negatively_correlated_prices):
        """Test finding hedge pairs."""
        pairs = analyzer.find_hedge_pairs(negatively_correlated_prices, threshold=-0.3)

        # Should find the negatively correlated pair
        assert len(pairs) >= 1
        for pair in pairs:
            assert pair.correlation < -0.3

    def test_find_diversifiers(self, analyzer, sample_prices):
        """Test finding diversifiers."""
        diversifiers = analyzer.find_diversifiers(
            sample_prices, 'AAPL', max_correlation=0.5
        )

        for pair in diversifiers:
            assert abs(pair.correlation) <= 0.5
            assert pair.asset1 == 'AAPL'

    def test_correlation_change(self, analyzer, sample_prices):
        """Test correlation change analysis."""
        change = analyzer.correlation_change(
            sample_prices, 'AAPL', 'MSFT',
            recent_period=30, historical_period=100
        )

        assert 'recent_correlation' in change
        assert 'historical_correlation' in change
        assert 'change' in change
        assert change['change_direction'] in ['increasing', 'decreasing', 'stable']

    def test_regime_correlations(self, analyzer, sample_prices):
        """Test regime-based correlations."""
        # Create market returns
        dates = list(sample_prices['AAPL'].index)
        market = pd.Series(np.random.randn(len(dates)) * 0.01, index=dates)

        regimes = analyzer.regime_correlations(sample_prices, market)

        # Should have at least one regime
        assert len(regimes) > 0
        for regime_name, matrix in regimes.items():
            assert isinstance(matrix, CorrelationMatrix)

    def test_sector_correlation(self, analyzer, sample_prices):
        """Test sector correlation analysis."""
        sector_mapping = {
            'AAPL': 'Tech',
            'MSFT': 'Tech',
            'GOOG': 'Tech',
            'AMZN': 'Consumer'
        }

        result = analyzer.sector_correlation(sample_prices, sector_mapping)

        assert 'within_sector' in result
        assert 'between_sector' in result
        assert 'sectors' in result

    def test_summary(self, analyzer, sample_prices):
        """Test summary generation."""
        summary = analyzer.summary(sample_prices)

        assert 'asset_count' in summary
        assert 'average_correlation' in summary
        assert 'diversification_ratio' in summary
        assert 'is_well_diversified' in summary

    def test_summary_single_asset(self, analyzer):
        """Test summary with single asset."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='D')
        single = {'A': pd.Series(range(100), index=dates)}

        summary = analyzer.summary(single)
        assert 'error' in summary


# ============================================================================
# Integration Tests
# ============================================================================

class TestCorrelationIntegration:
    """Integration tests for correlation module."""

    def test_full_workflow(self, analyzer, sample_prices):
        """Test complete correlation analysis workflow."""
        # 1. Calculate correlation matrix
        matrix = analyzer.correlation_matrix(sample_prices)
        assert len(matrix.symbols) == 4

        # 2. Get diversification score
        score = analyzer.diversification_score(sample_prices)
        assert score.diversification_ratio is not None

        # 3. Find highly correlated pairs
        high_corr = matrix.get_highly_correlated(0.5)

        # 4. Find potential hedges
        hedges = matrix.get_negatively_correlated(-0.2)

        # 5. Get summary
        summary = analyzer.summary(sample_prices)
        assert summary['asset_count'] == 4

    def test_rolling_analysis_workflow(self, analyzer, sample_prices):
        """Test rolling correlation workflow."""
        symbols = list(sample_prices.keys())

        # Calculate rolling correlations for all pairs
        rolling_results = []
        for i, s1 in enumerate(symbols):
            for s2 in symbols[i+1:]:
                rolling = analyzer.rolling_correlation(
                    sample_prices, s1, s2, window=30
                )
                rolling_results.append(rolling)

        # Verify all results have data
        for result in rolling_results:
            if result.values:  # Has data
                assert len(result.values) > 0
                assert result.mean is not None

    def test_portfolio_optimization_scenario(self, analyzer):
        """Test correlation analysis for portfolio optimization."""
        # Create diverse set of assets
        dates = pd.date_range(start='2023-01-01', periods=252, freq='D')
        np.random.seed(42)

        base = np.cumsum(np.random.randn(252) * 0.01)
        prices = {
            'SPY': pd.Series(400 * np.exp(base), index=dates),
            'TLT': pd.Series(100 * np.exp(-base * 0.5 + np.random.randn(252) * 0.005), index=dates),
            'GLD': pd.Series(180 * np.exp(np.random.randn(252).cumsum() * 0.01), index=dates),
            'VIX': pd.Series(20 * np.exp(-base + np.random.randn(252) * 0.02), index=dates),
        }

        # Analyze portfolio
        matrix = analyzer.correlation_matrix(prices)
        score = analyzer.diversification_score(prices)

        # TLT should be negatively correlated with SPY
        spy_tlt_corr = matrix.get_correlation('SPY', 'TLT')
        assert spy_tlt_corr < 0.3  # Should be low or negative

        # Portfolio should be well diversified
        assert score.diversification_ratio > 0.4

    def test_regime_analysis_workflow(self, analyzer):
        """Test regime-based correlation analysis."""
        dates = pd.date_range(start='2023-01-01', periods=500, freq='D')
        np.random.seed(42)

        # Create market returns with regimes
        market_returns = pd.Series(np.random.randn(500) * 0.01, index=dates)

        # Create assets that behave differently in different regimes
        base = np.cumsum(np.random.randn(500) * 0.01)
        prices = {
            'DEFENSIVE': pd.Series(100 * np.exp(base * 0.5), index=dates),
            'AGGRESSIVE': pd.Series(100 * np.exp(base * 1.5), index=dates),
        }

        # Analyze by regime
        regimes = analyzer.regime_correlations(prices, market_returns)

        # Should have correlations for different regimes
        assert len(regimes) > 0


class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_empty_prices(self, analyzer):
        """Test with empty price dict."""
        matrix = analyzer.correlation_matrix({})
        assert len(matrix.symbols) == 0

    def test_single_data_point(self, analyzer):
        """Test with single data point."""
        dates = pd.date_range(start='2023-01-01', periods=2, freq='D')
        prices = {
            'A': pd.Series([100, 101], index=dates),
            'B': pd.Series([50, 51], index=dates),
        }
        # Should handle gracefully (might have NaN or insufficient data)
        returns = analyzer.calculate_returns(prices)
        assert len(returns) <= 1

    def test_constant_prices(self, analyzer):
        """Test with constant prices (no variance)."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='D')
        prices = {
            'FLAT': pd.Series([100] * 100, index=dates),
            'NORMAL': pd.Series(100 + np.random.randn(100), index=dates),
        }

        # Correlation with constant series should be NaN or 0
        returns = analyzer.calculate_returns(prices)
        # The constant series will have 0 variance

    def test_missing_values(self, analyzer):
        """Test handling of missing values."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='D')

        prices_a = pd.Series(range(100), index=dates)
        prices_b = pd.Series(range(100), index=dates)
        prices_b.iloc[50:60] = np.nan  # Add missing values

        prices = {'A': prices_a, 'B': prices_b}

        # Should handle missing values
        returns = analyzer.calculate_returns(prices)
        assert not returns.isnull().any().any()  # NaN should be dropped

    def test_very_short_period(self, analyzer):
        """Test with very short period."""
        dates = pd.date_range(start='2023-01-01', periods=300, freq='D')
        np.random.seed(42)

        prices = {
            'A': pd.Series(100 + np.cumsum(np.random.randn(300)), index=dates),
            'B': pd.Series(100 + np.cumsum(np.random.randn(300)), index=dates),
        }

        matrix = analyzer.correlation_matrix(prices, period=5)
        assert matrix.period_days <= 5

    def test_cluster_count_single_asset(self, analyzer):
        """Test cluster counting with single asset."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='D')
        prices = {'A': pd.Series(range(100), index=dates)}

        score = analyzer.diversification_score(prices)
        assert score.cluster_count == 1


class TestDataTypes:
    """Test different data types and formats."""

    def test_numpy_array_index(self, analyzer):
        """Test with numpy array as price data."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='D')
        np.random.seed(42)

        prices = {
            'A': pd.Series(np.random.randn(100).cumsum(), index=dates),
            'B': pd.Series(np.random.randn(100).cumsum(), index=dates),
        }

        matrix = analyzer.correlation_matrix(prices)
        assert len(matrix.symbols) == 2

    def test_datetime_index_types(self, analyzer):
        """Test with different datetime index types."""
        # Test with Timestamp index
        dates = pd.to_datetime(['2023-01-01', '2023-01-02', '2023-01-03'] * 30)
        np.random.seed(42)

        prices = {
            'A': pd.Series(np.random.randn(90).cumsum(), index=dates),
            'B': pd.Series(np.random.randn(90).cumsum(), index=dates),
        }

        # Should not raise an error
        returns = analyzer.calculate_returns(prices)
        assert returns is not None

    def test_integer_index(self, analyzer):
        """Test with integer index."""
        np.random.seed(42)

        prices = {
            'A': pd.Series(np.random.randn(100).cumsum()),
            'B': pd.Series(np.random.randn(100).cumsum()),
        }

        matrix = analyzer.correlation_matrix(prices)
        assert len(matrix.symbols) == 2
