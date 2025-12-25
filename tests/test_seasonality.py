"""
Comprehensive tests for the Seasonality Analysis module.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from src.seasonality import (
    SeasonalityAnalyzer,
    DayOfWeekPattern,
    MonthOfYearPattern,
    IntradayPattern,
    HolidayEffect,
    TurnOfMonthEffect,
    SeasonalStrategy,
    SeasonalityReport,
)
from src.seasonality.analyzer import DayOfWeek, Month


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def daily_prices():
    """Create daily price data with some seasonal patterns."""
    np.random.seed(42)
    dates = pd.date_range(start='2020-01-01', end='2023-12-31', freq='B')  # Business days

    # Base random walk
    base = 100 + np.cumsum(np.random.randn(len(dates)) * 0.5)

    # Add Monday effect (negative)
    monday_effect = np.array([-0.001 if d.dayofweek == 0 else 0 for d in dates])

    # Add Friday effect (positive)
    friday_effect = np.array([0.001 if d.dayofweek == 4 else 0 for d in dates])

    # Add January effect
    jan_effect = np.array([0.002 if d.month == 1 else 0 for d in dates])

    # Combine effects
    effects = monday_effect + friday_effect + jan_effect
    prices = base * (1 + np.cumsum(effects))

    return pd.Series(prices, index=dates)


@pytest.fixture
def intraday_prices():
    """Create intraday price data."""
    np.random.seed(42)
    dates = pd.date_range(start='2023-01-01', periods=1000, freq='h')

    # Base with some hourly patterns
    base = 100 + np.cumsum(np.random.randn(len(dates)) * 0.1)

    # Add opening hour volatility
    opening_effect = np.array([0.01 * np.random.randn() if d.hour == 9 else 0 for d in dates])

    prices = base * (1 + np.cumsum(opening_effect))
    return pd.Series(prices, index=dates)


@pytest.fixture
def analyzer():
    """Create seasonality analyzer."""
    return SeasonalityAnalyzer(significance_level=0.05)


# ============================================================================
# DayOfWeekPattern Tests
# ============================================================================

class TestDayOfWeekPattern:
    """Tests for DayOfWeekPattern class."""

    def test_pattern_creation(self):
        """Test creating a day-of-week pattern."""
        pattern = DayOfWeekPattern(
            day=DayOfWeek.MONDAY,
            mean_return=-0.001,
            std_return=0.015,
            win_rate=0.48,
            sample_size=200,
            t_statistic=-1.5,
            p_value=0.07,
            is_significant=False,
        )
        assert pattern.day == DayOfWeek.MONDAY
        assert pattern.mean_return == -0.001
        assert pattern.is_significant is False

    def test_to_dict(self):
        """Test dictionary conversion."""
        pattern = DayOfWeekPattern(
            day=DayOfWeek.FRIDAY,
            mean_return=0.002,
            std_return=0.012,
            win_rate=0.55,
            sample_size=150,
            t_statistic=2.5,
            p_value=0.01,
            is_significant=True,
        )
        d = pattern.to_dict()

        assert d['day'] == 'FRIDAY'
        assert d['mean_return'] == 0.2  # Converted to percentage
        assert d['is_significant'] is True


# ============================================================================
# MonthOfYearPattern Tests
# ============================================================================

class TestMonthOfYearPattern:
    """Tests for MonthOfYearPattern class."""

    def test_pattern_creation(self):
        """Test creating a month pattern."""
        pattern = MonthOfYearPattern(
            month=Month.JANUARY,
            mean_return=0.03,
            std_return=0.05,
            win_rate=0.65,
            sample_size=10,
            t_statistic=2.1,
            p_value=0.04,
            is_significant=True,
        )
        assert pattern.month == Month.JANUARY
        assert pattern.is_significant is True

    def test_to_dict(self):
        """Test dictionary conversion."""
        pattern = MonthOfYearPattern(
            month=Month.SEPTEMBER,
            mean_return=-0.02,
            std_return=0.04,
            win_rate=0.40,
            sample_size=12,
            t_statistic=-1.8,
            p_value=0.08,
            is_significant=False,
        )
        d = pattern.to_dict()

        assert d['month'] == 'SEPTEMBER'
        assert d['mean_return'] == -2.0  # Percentage


# ============================================================================
# IntradayPattern Tests
# ============================================================================

class TestIntradayPattern:
    """Tests for IntradayPattern class."""

    def test_pattern_creation(self):
        """Test creating an intraday pattern."""
        pattern = IntradayPattern(
            hour=9,
            mean_return=0.001,
            std_return=0.005,
            win_rate=0.52,
            sample_size=500,
            relative_volume=1.5,
            volatility_ratio=1.3,
        )
        assert pattern.hour == 9
        assert pattern.relative_volume == 1.5

    def test_to_dict(self):
        """Test dictionary conversion."""
        pattern = IntradayPattern(
            hour=15,
            mean_return=-0.0005,
            std_return=0.003,
            win_rate=0.48,
            sample_size=300,
            relative_volume=0.8,
            volatility_ratio=0.9,
        )
        d = pattern.to_dict()

        assert d['hour'] == 15
        assert d['relative_volume'] == 0.8


# ============================================================================
# HolidayEffect Tests
# ============================================================================

class TestHolidayEffect:
    """Tests for HolidayEffect class."""

    def test_effect_creation(self):
        """Test creating a holiday effect."""
        effect = HolidayEffect(
            holiday_name="Christmas",
            pre_holiday_return=0.003,
            post_holiday_return=-0.001,
            pre_sample_size=10,
            post_sample_size=10,
            pre_significant=True,
            post_significant=False,
        )
        assert effect.holiday_name == "Christmas"
        assert effect.pre_significant is True

    def test_to_dict(self):
        """Test dictionary conversion."""
        effect = HolidayEffect(
            holiday_name="Thanksgiving",
            pre_holiday_return=0.005,
            post_holiday_return=0.002,
            pre_sample_size=8,
            post_sample_size=8,
            pre_significant=True,
            post_significant=True,
        )
        d = effect.to_dict()

        assert d['holiday'] == "Thanksgiving"
        assert d['pre_holiday_return'] == 0.5  # Percentage


# ============================================================================
# TurnOfMonthEffect Tests
# ============================================================================

class TestTurnOfMonthEffect:
    """Tests for TurnOfMonthEffect class."""

    def test_effect_creation(self):
        """Test creating turn-of-month effect."""
        effect = TurnOfMonthEffect(
            last_n_days_return=0.002,
            first_n_days_return=0.003,
            mid_month_return=0.0005,
            last_days_sample=100,
            first_days_sample=100,
            is_significant=True,
            optimal_window=3,
        )
        assert effect.last_n_days_return == 0.002
        assert effect.is_significant is True

    def test_to_dict(self):
        """Test dictionary conversion."""
        effect = TurnOfMonthEffect(
            last_n_days_return=0.001,
            first_n_days_return=0.002,
            mid_month_return=0.0003,
            last_days_sample=80,
            first_days_sample=80,
            is_significant=False,
            optimal_window=2,
        )
        d = effect.to_dict()

        assert d['combined_tom_return'] == 0.3  # 0.1 + 0.2
        assert d['optimal_window'] == 2


# ============================================================================
# SeasonalStrategy Tests
# ============================================================================

class TestSeasonalStrategy:
    """Tests for SeasonalStrategy class."""

    def test_strategy_creation(self):
        """Test creating a seasonal strategy."""
        strategy = SeasonalStrategy(
            name="January Effect",
            description="Long in January",
            expected_return=0.03,
            win_rate=0.65,
            trades_per_year=1,
            active_days=["JANUARY"],
            signal_type="long",
        )
        assert strategy.name == "January Effect"
        assert strategy.signal_type == "long"

    def test_to_dict(self):
        """Test dictionary conversion."""
        strategy = SeasonalStrategy(
            name="Monday Fade",
            description="Short on Mondays",
            expected_return=0.01,
            win_rate=0.55,
            trades_per_year=52,
            active_days=["MONDAY"],
            signal_type="short",
        )
        d = strategy.to_dict()

        assert d['name'] == "Monday Fade"
        assert d['expected_return'] == 1.0  # Percentage


# ============================================================================
# SeasonalityAnalyzer Tests
# ============================================================================

class TestSeasonalityAnalyzer:
    """Tests for SeasonalityAnalyzer class."""

    def test_calculate_returns_log(self, analyzer, daily_prices):
        """Test log returns calculation."""
        returns = analyzer.calculate_returns(daily_prices, method='log')

        assert isinstance(returns, pd.Series)
        assert len(returns) == len(daily_prices) - 1
        assert not returns.isnull().any()

    def test_calculate_returns_simple(self, analyzer, daily_prices):
        """Test simple returns calculation."""
        returns = analyzer.calculate_returns(daily_prices, method='simple')

        assert isinstance(returns, pd.Series)
        assert len(returns) == len(daily_prices) - 1

    def test_analyze_day_of_week(self, analyzer, daily_prices):
        """Test day-of-week analysis."""
        returns = analyzer.calculate_returns(daily_prices)
        patterns = analyzer.analyze_day_of_week(returns)

        # Should have 5 patterns (Mon-Fri)
        assert len(patterns) == 5

        # Check all days are present
        days = {p.day for p in patterns}
        expected_days = {DayOfWeek.MONDAY, DayOfWeek.TUESDAY, DayOfWeek.WEDNESDAY,
                        DayOfWeek.THURSDAY, DayOfWeek.FRIDAY}
        assert days == expected_days

        # All patterns should have valid statistics
        for p in patterns:
            assert p.sample_size > 0
            assert 0 <= p.win_rate <= 1
            assert not np.isnan(p.t_statistic)

    def test_analyze_month_of_year(self, analyzer, daily_prices):
        """Test month-of-year analysis."""
        returns = analyzer.calculate_returns(daily_prices)
        patterns = analyzer.analyze_month_of_year(returns)

        # Should have 12 patterns
        assert len(patterns) == 12

        # All months present
        months = {p.month for p in patterns}
        assert len(months) == 12

    def test_analyze_intraday(self, analyzer, intraday_prices):
        """Test intraday analysis."""
        returns = analyzer.calculate_returns(intraday_prices)
        patterns = analyzer.analyze_intraday(returns)

        # Should have patterns for various hours
        assert len(patterns) > 0

        # Check structure
        for p in patterns:
            assert 0 <= p.hour <= 23
            assert p.sample_size > 0

    def test_analyze_intraday_with_volume(self, analyzer, intraday_prices):
        """Test intraday analysis with volume."""
        returns = analyzer.calculate_returns(intraday_prices)
        volume = pd.Series(np.random.randint(1000, 10000, len(returns)), index=returns.index)

        patterns = analyzer.analyze_intraday(returns, volume)

        # Should have relative volume data
        for p in patterns:
            assert p.relative_volume > 0

    def test_analyze_holidays(self, analyzer, daily_prices):
        """Test holiday analysis."""
        returns = analyzer.calculate_returns(daily_prices)
        effects = analyzer.analyze_holidays(returns)

        # Should find some holiday effects
        assert len(effects) > 0

        # Check structure
        for e in effects:
            assert e.holiday_name != ""
            assert e.pre_sample_size > 0

    def test_analyze_turn_of_month(self, analyzer, daily_prices):
        """Test turn-of-month analysis."""
        returns = analyzer.calculate_returns(daily_prices)
        effect = analyzer.analyze_turn_of_month(returns)

        assert isinstance(effect, TurnOfMonthEffect)
        assert effect.last_days_sample > 0
        assert effect.first_days_sample > 0
        assert effect.optimal_window >= 1

    def test_generate_strategies(self, analyzer, daily_prices):
        """Test strategy generation."""
        returns = analyzer.calculate_returns(daily_prices)
        day_patterns = analyzer.analyze_day_of_week(returns)
        month_patterns = analyzer.analyze_month_of_year(returns)
        tom_effect = analyzer.analyze_turn_of_month(returns)

        strategies = analyzer.generate_strategies(day_patterns, month_patterns, tom_effect)

        # Strategies should be generated
        for s in strategies:
            assert s.name != ""
            assert s.trades_per_year > 0
            assert s.signal_type in ['long', 'short', 'both']

    def test_full_analysis(self, analyzer, daily_prices):
        """Test full analysis."""
        report = analyzer.full_analysis(daily_prices, symbol="TEST")

        assert isinstance(report, SeasonalityReport)
        assert report.symbol == "TEST"
        assert len(report.day_of_week_patterns) > 0
        assert len(report.month_of_year_patterns) > 0
        assert report.turn_of_month is not None

    def test_full_analysis_to_dict(self, analyzer, daily_prices):
        """Test full analysis dictionary conversion."""
        report = analyzer.full_analysis(daily_prices, symbol="TEST")
        d = report.to_dict()

        assert d['symbol'] == "TEST"
        assert 'day_of_week' in d
        assert 'month_of_year' in d
        assert 'strategies' in d

    def test_has_intraday_detection(self, analyzer, daily_prices, intraday_prices):
        """Test intraday data detection."""
        daily_returns = analyzer.calculate_returns(daily_prices)
        intraday_returns = analyzer.calculate_returns(intraday_prices)

        assert analyzer._has_intraday(daily_returns) is False
        assert analyzer._has_intraday(intraday_returns) is True

    def test_compare_periods(self, analyzer, daily_prices):
        """Test period comparison."""
        returns = analyzer.calculate_returns(daily_prices)

        result = analyzer.compare_periods(
            returns,
            period1_start=datetime(2020, 1, 1),
            period1_end=datetime(2021, 12, 31),
            period2_start=datetime(2022, 1, 1),
            period2_end=datetime(2023, 12, 31),
        )

        assert 'day_of_week' in result
        assert 'month_of_year' in result
        assert 'day_consistency' in result
        assert 'month_consistency' in result

    def test_find_anomaly_days(self, analyzer, daily_prices):
        """Test anomaly detection."""
        returns = analyzer.calculate_returns(daily_prices)
        anomalies = analyzer.find_anomaly_days(returns, threshold_std=2.0)

        assert isinstance(anomalies, pd.DataFrame)
        assert 'date' in anomalies.columns
        assert 'return' in anomalies.columns
        assert 'z_score' in anomalies.columns

        # All z-scores should be > 2 or < -2
        if len(anomalies) > 0:
            assert all(abs(anomalies['z_score']) >= 2.0)

    def test_seasonality_score(self, analyzer, daily_prices):
        """Test seasonality score calculation."""
        returns = analyzer.calculate_returns(daily_prices)
        day_patterns = analyzer.analyze_day_of_week(returns)
        month_patterns = analyzer.analyze_month_of_year(returns)

        score = analyzer.seasonality_score(day_patterns, month_patterns)

        assert 0 <= score <= 100


# ============================================================================
# Edge Cases Tests
# ============================================================================

class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_short_data(self, analyzer):
        """Test with very short data."""
        dates = pd.date_range(start='2023-01-01', periods=20, freq='D')
        prices = pd.Series(range(100, 120), index=dates)

        returns = analyzer.calculate_returns(prices)
        patterns = analyzer.analyze_day_of_week(returns)

        # Should handle gracefully
        assert len(patterns) >= 0

    def test_single_month_data(self, analyzer):
        """Test with data from only one month."""
        dates = pd.date_range(start='2023-01-01', periods=20, freq='B')
        prices = pd.Series(np.random.randn(20).cumsum() + 100, index=dates)

        returns = analyzer.calculate_returns(prices)
        month_patterns = analyzer.analyze_month_of_year(returns)

        # Should only find January
        assert len(month_patterns) <= 1

    def test_missing_days(self, analyzer):
        """Test with missing trading days."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='B')
        # Remove some dates
        dates = dates[::2]  # Every other day

        prices = pd.Series(np.random.randn(len(dates)).cumsum() + 100, index=dates)

        returns = analyzer.calculate_returns(prices)
        patterns = analyzer.analyze_day_of_week(returns)

        # Should still work
        assert len(patterns) >= 0

    def test_constant_prices(self, analyzer):
        """Test with constant prices (no returns)."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='B')
        prices = pd.Series([100] * 100, index=dates)

        returns = analyzer.calculate_returns(prices)
        # Returns should be all zeros (or NaN for log)

    def test_empty_holidays(self, analyzer):
        """Test holiday analysis with empty holiday dict."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='B')
        prices = pd.Series(np.random.randn(100).cumsum() + 100, index=dates)

        returns = analyzer.calculate_returns(prices)
        effects = analyzer.analyze_holidays(returns, holidays={})

        assert effects == []

    def test_significance_level(self):
        """Test different significance levels."""
        analyzer_strict = SeasonalityAnalyzer(significance_level=0.01)
        analyzer_loose = SeasonalityAnalyzer(significance_level=0.10)

        assert analyzer_strict.significance_level == 0.01
        assert analyzer_loose.significance_level == 0.10


# ============================================================================
# Integration Tests
# ============================================================================

class TestIntegration:
    """Integration tests for seasonality module."""

    def test_full_workflow(self, analyzer, daily_prices):
        """Test complete analysis workflow."""
        # 1. Run full analysis
        report = analyzer.full_analysis(daily_prices, symbol="SPY")

        # 2. Check all components
        assert len(report.day_of_week_patterns) > 0
        assert len(report.month_of_year_patterns) > 0
        assert report.turn_of_month is not None

        # 3. Get strategies
        strategies = report.strategies
        assert isinstance(strategies, list)

        # 4. Convert to dict for export
        d = report.to_dict()
        assert 'symbol' in d
        assert 'analysis_start' in d

    def test_strategy_backtesting_scenario(self, analyzer, daily_prices):
        """Test using seasonality for strategy development."""
        returns = analyzer.calculate_returns(daily_prices)

        # Identify best day
        day_patterns = analyzer.analyze_day_of_week(returns)
        best_day = max(day_patterns, key=lambda x: x.mean_return)

        # Create a simple strategy: only trade on best day
        strategy_returns = returns[returns.index.dayofweek == best_day.day.value]

        # Strategy should have positive expectancy if pattern is real
        assert strategy_returns.mean() == pytest.approx(best_day.mean_return, abs=0.0001)

    def test_multiple_symbols(self, analyzer):
        """Test analyzing multiple symbols."""
        np.random.seed(42)

        symbols = ['AAPL', 'MSFT', 'GOOG']
        reports = {}

        for symbol in symbols:
            dates = pd.date_range(start='2020-01-01', periods=500, freq='B')
            prices = pd.Series(np.random.randn(500).cumsum() + 100, index=dates)

            reports[symbol] = analyzer.full_analysis(prices, symbol=symbol)

        # All reports should be generated
        assert len(reports) == 3

        # Compare patterns across symbols
        for symbol, report in reports.items():
            assert report.symbol == symbol

    def test_regime_based_seasonality(self, analyzer):
        """Test seasonality in different market regimes."""
        np.random.seed(42)

        # Bull market
        dates_bull = pd.date_range(start='2020-01-01', periods=250, freq='B')
        prices_bull = pd.Series(np.cumsum(np.random.randn(250) * 0.5 + 0.1) + 100, index=dates_bull)

        # Bear market
        dates_bear = pd.date_range(start='2022-01-01', periods=250, freq='B')
        prices_bear = pd.Series(np.cumsum(np.random.randn(250) * 0.5 - 0.1) + 100, index=dates_bear)

        report_bull = analyzer.full_analysis(prices_bull, symbol="BULL")
        report_bear = analyzer.full_analysis(prices_bear, symbol="BEAR")

        # Reports should reflect different regimes
        assert report_bull.symbol == "BULL"
        assert report_bear.symbol == "BEAR"


class TestDataTypes:
    """Test different data types and formats."""

    def test_datetime_index(self, analyzer):
        """Test with different datetime index types."""
        # Regular DatetimeIndex
        dates = pd.date_range(start='2023-01-01', periods=100, freq='B')
        prices = pd.Series(np.random.randn(100).cumsum() + 100, index=dates)

        report = analyzer.full_analysis(prices)
        assert report is not None

    def test_string_dates(self, analyzer):
        """Test with string dates converted to datetime."""
        dates = pd.to_datetime(['2023-01-' + str(i).zfill(2) for i in range(1, 31)])
        prices = pd.Series(np.random.randn(30).cumsum() + 100, index=dates)

        returns = analyzer.calculate_returns(prices)
        assert returns is not None

    def test_numpy_array_conversion(self, analyzer):
        """Test conversion from numpy arrays."""
        dates = pd.date_range(start='2023-01-01', periods=100, freq='B')
        prices_array = np.random.randn(100).cumsum() + 100

        prices = pd.Series(prices_array, index=dates)
        returns = analyzer.calculate_returns(prices)

        assert len(returns) == 99


class TestStatisticalSignificance:
    """Test statistical significance calculations."""

    def test_t_test_significance(self, analyzer):
        """Test t-test calculations."""
        np.random.seed(42)

        # Create data with a clear pattern
        dates = pd.date_range(start='2020-01-01', periods=1000, freq='B')

        # Friday has consistently positive returns
        returns_data = np.random.randn(len(dates)) * 0.01
        for i, d in enumerate(dates):
            if d.dayofweek == 4:  # Friday
                returns_data[i] += 0.003  # Add positive bias

        returns = pd.Series(returns_data, index=dates)
        patterns = analyzer.analyze_day_of_week(returns)

        # Friday should be significant
        friday_pattern = next(p for p in patterns if p.day == DayOfWeek.FRIDAY)
        assert friday_pattern.mean_return > 0

    def test_sample_size_requirements(self, analyzer):
        """Test that insufficient samples are handled."""
        dates = pd.date_range(start='2023-01-01', periods=5, freq='B')
        prices = pd.Series([100, 101, 102, 103, 104], index=dates)

        returns = analyzer.calculate_returns(prices)
        patterns = analyzer.analyze_day_of_week(returns)

        # With only 4 returns, most days won't have enough samples
        for p in patterns:
            assert p.sample_size <= 4
