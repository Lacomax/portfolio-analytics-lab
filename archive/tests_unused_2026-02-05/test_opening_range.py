"""
Unit tests for Opening Range Breakout (ORB) indicator.

Tests the key functionality from r/Daytrading strategies.
"""

from datetime import datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

from src.indicators.opening_range import (
    OpeningRangeResult,
    calculate_opening_range,
    get_orb_risk_reward,
    is_within_orb_window,
)


class TestOpeningRangeBreakout:
    """Tests for Opening Range calculation and breakout detection."""

    @pytest.fixture
    def market_open_time(self):
        """Standard US market open time."""
        return time(9, 30)

    @pytest.fixture
    def sample_orb_data(self):
        """
        Create sample OHLCV data with an opening range and breakout.

        Simulates:
        - First 3 bars (15 min) form range: 100-102
        - Bar 4 breaks out above to 103
        """
        # Create timestamps starting at 9:30 AM
        base_date = datetime(2024, 1, 15, 9, 30)
        timestamps = pd.DatetimeIndex(
            [base_date + timedelta(minutes=5 * i) for i in range(10)]
        )

        # Opening range (first 3 bars): High 102, Low 100
        # Then breakout above
        high = np.array([101, 102, 101.5, 103.5, 104, 103.8, 104.5, 105, 104.2, 103])
        low = np.array([100, 100.5, 100, 102, 102.5, 102, 103, 103.5, 103, 102.5])
        close = np.array([100.5, 101.5, 101, 103, 103.5, 103, 104, 104.5, 103.5, 102.8])
        volume = np.array([1000, 1200, 800, 1500, 2000, 1800, 1600, 1400, 1200, 1100])

        return high, low, close, timestamps, volume

    def test_opening_range_calculation(self, sample_orb_data):
        """Test that opening range is correctly calculated."""
        high, low, close, timestamps, volume = sample_orb_data

        result = calculate_opening_range(
            high,
            low,
            close,
            timestamps,
            volume=volume,
            opening_minutes=15,
            market_open_time=time(9, 30),
        )

        assert result.is_valid
        assert result.range_high == 102.0  # Max high in first 3 bars
        assert result.range_low == 100.0  # Min low in first 3 bars
        assert result.range_size == 2.0  # 102 - 100

    def test_bullish_breakout_detection(self, sample_orb_data):
        """Test detection of bullish breakout above the range."""
        high, low, close, timestamps, volume = sample_orb_data

        result = calculate_opening_range(
            high, low, close, timestamps, volume=volume, opening_minutes=15
        )

        assert result.range_complete  # Range period is over
        assert result.breakout_direction == "long"  # Close > range_high
        assert result.signal_strength > 0  # Bullish score

    def test_bearish_breakout_detection(self):
        """Test detection of bearish breakout below the range."""
        # Create data with breakout below
        base_date = datetime(2024, 1, 15, 9, 30)
        timestamps = pd.DatetimeIndex(
            [base_date + timedelta(minutes=5 * i) for i in range(10)]
        )

        # Opening range: 100-102, then breakout below to 98
        high = np.array([101, 102, 101.5, 99.5, 99, 98.5, 99, 98, 97.5, 97])
        low = np.array([100, 100.5, 100, 98, 97.5, 97, 97, 96, 96.5, 96])
        close = np.array([100.5, 101.5, 101, 98.5, 98, 97.5, 97, 96.5, 97, 96.5])
        volume = np.array([1000, 1200, 800, 1500, 2000, 1800, 1600, 1400, 1200, 1100])

        result = calculate_opening_range(
            high, low, close, timestamps, volume=volume, opening_minutes=15
        )

        assert result.breakout_direction == "short"
        assert result.signal_strength < 0  # Bearish score

    def test_no_breakout_within_range(self):
        """Test that no breakout is detected when price stays within range."""
        base_date = datetime(2024, 1, 15, 9, 30)
        timestamps = pd.DatetimeIndex(
            [base_date + timedelta(minutes=5 * i) for i in range(10)]
        )

        # Price stays within 100-102 range
        high = np.array(
            [101, 102, 101.5, 101.8, 101.5, 101.7, 101.9, 101.6, 101.8, 101.5]
        )
        low = np.array(
            [100, 100.5, 100, 100.2, 100.5, 100.3, 100.4, 100.2, 100.5, 100.3]
        )
        close = np.array(
            [100.5, 101.5, 101, 101.5, 101, 101.2, 101.5, 101.3, 101.4, 101]
        )
        volume = np.array([1000, 1200, 800, 900, 1000, 900, 1100, 1000, 950, 900])

        result = calculate_opening_range(
            high, low, close, timestamps, volume=volume, opening_minutes=15
        )

        assert result.breakout_direction is None
        assert result.signal_strength == 0

    def test_stop_loss_levels(self, sample_orb_data):
        """Test that stop loss is set to opposite side of range."""
        high, low, close, timestamps, volume = sample_orb_data

        result = calculate_opening_range(
            high, low, close, timestamps, volume=volume, opening_minutes=15
        )

        # For bullish breakout, stop should be at range low
        assert result.breakout_direction == "long"
        assert result.stop_loss == result.range_low  # 100.0

    def test_target_levels(self, sample_orb_data):
        """Test that targets are correctly calculated as multiples of range."""
        high, low, close, timestamps, volume = sample_orb_data

        result = calculate_opening_range(
            high,
            low,
            close,
            timestamps,
            volume=volume,
            opening_minutes=15,
            target_multiplier_1=1.5,
            target_multiplier_2=2.0,
        )

        # For bullish breakout with range=2.0
        # Target1 = range_high + (1.5 * range_size) = 102 + 3 = 105
        # Target2 = range_high + (2.0 * range_size) = 102 + 4 = 106
        assert result.target_1 == pytest.approx(105.0, rel=0.01)
        assert result.target_2 == pytest.approx(106.0, rel=0.01)


class TestORBWindow:
    """Tests for ORB time window checking."""

    def test_within_orb_window_first_hour(self):
        """Test that first hour is within ORB window."""
        test_time = datetime(2024, 1, 15, 10, 0)  # 30 min after open
        assert is_within_orb_window(test_time, max_hours_active=2.0)

    def test_within_orb_window_second_hour(self):
        """Test that second hour is within ORB window."""
        test_time = datetime(2024, 1, 15, 11, 0)  # 1.5 hours after open
        assert is_within_orb_window(test_time, max_hours_active=2.0)

    def test_outside_orb_window(self):
        """Test that times after 2 hours are outside ORB window."""
        test_time = datetime(2024, 1, 15, 12, 0)  # 2.5 hours after open
        assert not is_within_orb_window(test_time, max_hours_active=2.0)

    def test_before_market_open(self):
        """Test that pre-market times are outside ORB window."""
        test_time = datetime(2024, 1, 15, 9, 0)  # 30 min before open
        assert not is_within_orb_window(test_time)


class TestORBRiskReward:
    """Tests for ORB risk-reward calculation."""

    def test_bullish_risk_reward(self):
        """Test R:R calculation for bullish breakout."""
        result = OpeningRangeResult(
            range_high=102,
            range_low=100,
            range_size=2,
            breakout_direction="long",
            breakout_price=103,
            stop_loss=100,  # Range low
            target_1=105,  # 1.5x range above high
            target_2=106,
            signal_strength=40,
            is_valid=True,
            range_complete=True,
            message="Test",
        )

        rr = get_orb_risk_reward(result)
        # Risk = 103 - 100 = 3
        # Reward = 105 - 103 = 2
        # R:R = 2/3 ≈ 0.67
        assert rr == pytest.approx(0.67, rel=0.05)

    def test_bearish_risk_reward(self):
        """Test R:R calculation for bearish breakout."""
        result = OpeningRangeResult(
            range_high=102,
            range_low=100,
            range_size=2,
            breakout_direction="short",
            breakout_price=99,
            stop_loss=102,  # Range high
            target_1=97,  # 1.5x range below low
            target_2=96,
            signal_strength=-40,
            is_valid=True,
            range_complete=True,
            message="Test",
        )

        rr = get_orb_risk_reward(result)
        # Risk = 102 - 99 = 3
        # Reward = 99 - 97 = 2
        # R:R = 2/3 ≈ 0.67
        assert rr == pytest.approx(0.67, rel=0.05)

    def test_invalid_result_returns_zero(self):
        """Test that invalid results return 0 R:R."""
        result = OpeningRangeResult(
            range_high=0,
            range_low=0,
            range_size=0,
            breakout_direction=None,
            breakout_price=None,
            stop_loss=0,
            target_1=0,
            target_2=0,
            signal_strength=0,
            is_valid=False,
            range_complete=False,
            message="Invalid",
        )

        assert get_orb_risk_reward(result) == 0.0


class TestORBEdgeCases:
    """Tests for edge cases and error handling."""

    def test_insufficient_data(self):
        """Test handling of insufficient data."""
        high = np.array([100, 101])
        low = np.array([99, 100])
        close = np.array([100, 101])
        timestamps = pd.DatetimeIndex(
            [datetime(2024, 1, 15, 9, 30), datetime(2024, 1, 15, 9, 35)]
        )

        result = calculate_opening_range(high, low, close, timestamps)

        assert not result.is_valid
        assert "Insufficient data" in result.message

    def test_zero_range(self):
        """Test handling when opening range is flat (high = low)."""
        base_date = datetime(2024, 1, 15, 9, 30)
        timestamps = pd.DatetimeIndex(
            [base_date + timedelta(minutes=5 * i) for i in range(6)]
        )

        # Flat opening range
        high = np.array([100, 100, 100, 101, 102, 103])
        low = np.array([100, 100, 100, 100, 101, 102])
        close = np.array([100, 100, 100, 101, 102, 103])

        result = calculate_opening_range(
            high, low, close, timestamps, opening_minutes=15
        )

        # Range size 0 should be handled gracefully
        assert "too small" in result.message.lower() or not result.is_valid
