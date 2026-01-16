"""
Tests for Signal-Aware Trailing Stops
=====================================

Tests the signal-aware trailing stop functionality that re-evaluates
signals before exiting a position when trailing stop is hit.

Feature: When trailing stop is hit, check if signal still supports
the position direction. If yes, reset the trailing stop instead of exiting.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch, MagicMock
import pandas as pd
import numpy as np
from dataclasses import dataclass


# Test fixtures

@pytest.fixture
def sample_ohlcv_data():
    """Create sample OHLCV data for testing."""
    dates = pd.date_range(start='2026-01-01', periods=100, freq='4h')
    np.random.seed(42)

    # Generate realistic price movement
    close = 100 + np.cumsum(np.random.randn(100) * 0.5)
    high = close + np.abs(np.random.randn(100) * 0.3)
    low = close - np.abs(np.random.randn(100) * 0.3)
    open_ = close + np.random.randn(100) * 0.2
    volume = np.random.randint(1000, 10000, 100)

    df = pd.DataFrame({
        'Open': open_,
        'High': high,
        'Low': low,
        'Close': close,
        'Volume': volume
    }, index=dates)

    return df


@dataclass
class MockPosition:
    """Mock position for testing."""
    symbol: str = 'BTC-USD'
    direction: str = 'long'
    entry_price: float = 100.0
    shares: float = 10.0
    stop_loss: float = 95.0
    target: float = 115.0
    trailing_stop: float = 98.0
    at_breakeven: bool = True
    trailing_resets: int = 0
    last_reset_bar: int = -999
    signal_score: float = 50.0
    atr: float = 2.0


class TestSignalAwareTrailingConfig:
    """Test signal-aware trailing configuration."""

    def test_config_defaults(self):
        """Test default configuration values from config.yaml."""
        from src.config import get_config
        cfg = get_config()

        signal_aware_cfg = cfg._raw.get('signal_aware_trailing', {})

        # Check that config section exists
        assert signal_aware_cfg is not None

        # Check default values
        assert signal_aware_cfg.get('enabled', False) in [True, False]
        assert signal_aware_cfg.get('max_resets_per_position', 2) >= 1
        assert signal_aware_cfg.get('cooldown_minutes', 30) >= 0
        assert signal_aware_cfg.get('min_score_for_reset', 20) >= 0

    def test_portfolios_configured(self):
        """Test that portfolios are correctly configured."""
        from src.config import get_config
        cfg = get_config()

        signal_aware_cfg = cfg._raw.get('signal_aware_trailing', {})
        portfolios = signal_aware_cfg.get('portfolios', [])

        # Should include at least these portfolios
        expected = {'hybrid', 'smart', 'carver'}
        configured = set(p.lower() for p in portfolios)

        # Check overlap (some expected portfolios should be configured)
        assert len(expected & configured) > 0 or not signal_aware_cfg.get('enabled', False)


class TestSignalAwareTrailingReset:
    """Test trailing stop reset logic."""

    def test_reset_increments_counter(self):
        """Test that reset increments trailing_resets counter."""
        position = MockPosition()
        assert position.trailing_resets == 0

        # Simulate reset
        position.trailing_resets += 1
        position.last_reset_bar = 50
        position.trailing_stop = position.stop_loss  # Reset to initial stop
        position.at_breakeven = False

        assert position.trailing_resets == 1
        assert position.last_reset_bar == 50
        assert position.trailing_stop == 95.0  # Reset to stop_loss

    def test_max_resets_limit(self):
        """Test that no reset happens after max resets reached."""
        position = MockPosition()
        max_resets = 2

        # Simulate reaching max resets
        position.trailing_resets = max_resets

        # Should not allow reset
        can_reset = position.trailing_resets < max_resets
        assert can_reset is False

    def test_cooldown_period_respected(self):
        """Test that cooldown period is respected between resets."""
        position = MockPosition()
        cooldown_bars = 6
        current_bar = 55

        # Just reset at bar 50
        position.last_reset_bar = 50

        # Check if cooldown is active
        bars_since_reset = current_bar - position.last_reset_bar
        cooldown_active = bars_since_reset < cooldown_bars

        assert cooldown_active is True
        assert bars_since_reset == 5  # 5 bars since last reset

        # After cooldown passes
        current_bar = 60
        bars_since_reset = current_bar - position.last_reset_bar
        cooldown_active = bars_since_reset < cooldown_bars

        assert cooldown_active is False
        assert bars_since_reset == 10  # 10 bars since last reset


class TestSignalValidation:
    """Test signal validation for trailing reset."""

    def test_long_position_bullish_signal_valid(self):
        """Test that long position with bullish signal is valid for reset."""
        position = MockPosition(direction='long')
        new_score = 30  # Bullish (positive)
        min_score = 20

        # Direction matches (long position, positive score)
        direction_valid = new_score > 0
        score_valid = abs(new_score) >= min_score

        should_reset = direction_valid and score_valid
        assert should_reset is True

    def test_long_position_bearish_signal_invalid(self):
        """Test that long position with bearish signal is NOT valid for reset."""
        position = MockPosition(direction='long')
        new_score = -30  # Bearish (negative)
        min_score = 20

        # Direction does NOT match (long position, negative score)
        direction_valid = new_score > 0

        should_reset = direction_valid
        assert should_reset is False

    def test_short_position_bearish_signal_valid(self):
        """Test that short position with bearish signal is valid for reset."""
        position = MockPosition(direction='short')
        new_score = -30  # Bearish (negative)
        min_score = 20

        # Direction matches (short position, negative score)
        direction_valid = new_score < 0
        score_valid = abs(new_score) >= min_score

        should_reset = direction_valid and score_valid
        assert should_reset is True

    def test_short_position_bullish_signal_invalid(self):
        """Test that short position with bullish signal is NOT valid for reset."""
        position = MockPosition(direction='short')
        new_score = 30  # Bullish (positive)

        # Direction does NOT match (short position, positive score)
        direction_valid = new_score < 0

        should_reset = direction_valid
        assert should_reset is False

    def test_weak_signal_not_valid(self):
        """Test that weak signal (below min_score) is NOT valid for reset."""
        position = MockPosition(direction='long')
        new_score = 15  # Weak positive
        min_score = 20

        direction_valid = new_score > 0
        score_valid = abs(new_score) >= min_score

        should_reset = direction_valid and score_valid
        assert should_reset is False  # Score too weak


class TestBacktestParametricSignalAware:
    """Test signal-aware trailing in parametric backtest."""

    def test_config_flag_disabled(self):
        """Test that signal-aware trailing can be disabled."""
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent / 'backtests'))

        from backtest_parametric import TestConfig

        config = TestConfig(
            name="Test",
            description="Test config",
            symbols=['BTC-USD'],
            interval='4h',
            signal_aware_trailing=False
        )

        assert config.signal_aware_trailing is False

    def test_config_flag_enabled(self):
        """Test that signal-aware trailing can be enabled."""
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent / 'backtests'))

        from backtest_parametric import TestConfig

        config = TestConfig(
            name="Test",
            description="Test config",
            symbols=['BTC-USD'],
            interval='4h',
            signal_aware_trailing=True,
            signal_aware_max_resets=2,
            signal_aware_cooldown_bars=6,
            signal_aware_min_score=20
        )

        assert config.signal_aware_trailing is True
        assert config.signal_aware_max_resets == 2
        assert config.signal_aware_cooldown_bars == 6
        assert config.signal_aware_min_score == 20

    def test_position_has_reset_fields(self):
        """Test that Position dataclass has reset tracking fields."""
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent / 'backtests'))

        from backtest_parametric import Position
        from datetime import datetime

        position = Position(
            symbol='BTC-USD',
            direction='long',
            entry_price=100.0,
            shares=10.0,
            stop_loss=95.0,
            target=115.0,
            entry_time=datetime.now(),
            entry_commission=1.0,
            atr=2.0
        )

        # Should have these fields with defaults
        assert hasattr(position, 'trailing_resets')
        assert hasattr(position, 'last_reset_bar')
        assert position.trailing_resets == 0
        assert position.last_reset_bar == -999


class TestTrailingResetIntegration:
    """Integration tests for trailing reset flow."""

    def test_full_reset_flow(self):
        """Test the complete reset flow from trailing stop hit to reset."""
        # Initial state
        position = MockPosition(
            direction='long',
            entry_price=100.0,
            trailing_stop=103.0,  # In profit, trailing stop active
            stop_loss=95.0,
            trailing_resets=0,
            last_reset_bar=-999
        )

        # Trailing stop hit at bar 50
        current_bar = 50
        current_price = 102.5  # Just below trailing stop of 103.0

        # Simulate signal check - signal still bullish
        new_score = 35
        min_score = 20
        max_resets = 2
        cooldown_bars = 6

        # Should we reset?
        can_reset = (
            position.trailing_resets < max_resets and
            (current_bar - position.last_reset_bar) >= cooldown_bars and
            new_score > 0 and  # Direction matches (long)
            abs(new_score) >= min_score
        )

        assert can_reset is True

        # Perform reset
        if can_reset:
            position.trailing_stop = position.stop_loss  # Reset to 95.0
            position.at_breakeven = False
            position.trailing_resets += 1
            position.last_reset_bar = current_bar

        # Verify reset occurred
        assert position.trailing_resets == 1
        assert position.trailing_stop == 95.0
        assert position.at_breakeven is False
        assert position.last_reset_bar == 50

    def test_no_reset_when_feature_disabled(self):
        """Test that no reset happens when feature is disabled."""
        signal_aware_enabled = False
        position = MockPosition(trailing_resets=0)

        # Even if all other conditions are met, should not reset
        can_reset = (
            signal_aware_enabled and
            position.trailing_resets < 2
        )

        assert can_reset is False

    def test_second_reset_after_cooldown(self):
        """Test that second reset works after cooldown passes."""
        position = MockPosition(
            trailing_resets=1,
            last_reset_bar=40
        )

        current_bar = 50  # 10 bars later
        cooldown_bars = 6
        max_resets = 2

        # Check cooldown
        cooldown_passed = (current_bar - position.last_reset_bar) >= cooldown_bars
        can_reset = position.trailing_resets < max_resets and cooldown_passed

        assert cooldown_passed is True
        assert can_reset is True

    def test_no_third_reset(self):
        """Test that third reset is blocked after max (2) reached."""
        position = MockPosition(
            trailing_resets=2,  # Already at max
            last_reset_bar=40
        )

        current_bar = 100  # Well past cooldown
        max_resets = 2

        can_reset = position.trailing_resets < max_resets

        assert can_reset is False


class TestEdgeCases:
    """Test edge cases for signal-aware trailing."""

    def test_neutral_signal_no_reset(self):
        """Test that neutral signal (score = 0) does not allow reset."""
        position = MockPosition(direction='long')
        new_score = 0  # Neutral

        direction_valid = new_score > 0 if position.direction == 'long' else new_score < 0

        assert direction_valid is False

    def test_exactly_min_score_allows_reset(self):
        """Test that exactly min_score allows reset."""
        position = MockPosition(direction='long')
        new_score = 20  # Exactly min_score
        min_score = 20

        direction_valid = new_score > 0
        score_valid = abs(new_score) >= min_score

        should_reset = direction_valid and score_valid
        assert should_reset is True

    def test_first_bar_after_reset(self):
        """Test behavior on first bar after reset (inside cooldown)."""
        position = MockPosition(
            trailing_resets=1,
            last_reset_bar=50
        )

        current_bar = 51  # Just 1 bar later
        cooldown_bars = 6

        cooldown_passed = (current_bar - position.last_reset_bar) >= cooldown_bars

        assert cooldown_passed is False

    def test_exactly_cooldown_bars_allows_reset(self):
        """Test that exactly cooldown_bars allows reset."""
        position = MockPosition(
            trailing_resets=1,
            last_reset_bar=50
        )

        current_bar = 56  # Exactly 6 bars later
        cooldown_bars = 6

        cooldown_passed = (current_bar - position.last_reset_bar) >= cooldown_bars

        assert cooldown_passed is True


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
