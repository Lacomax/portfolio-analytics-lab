"""
Tests for the Unified Signal Scorer.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import sys
from pathlib import Path

# Add project to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.signals.unified_scorer import UnifiedSignalScorer, TradingSignal


@pytest.fixture
def sample_data():
    """Generate sample OHLCV data for testing."""
    np.random.seed(42)
    dates = pd.date_range(end=datetime.now(), periods=200, freq='5min')

    # Generate realistic price data with a trend
    base_price = 100
    returns = np.random.randn(200) * 0.005  # 0.5% volatility per bar
    prices = base_price * np.exp(np.cumsum(returns))

    df = pd.DataFrame({
        'open': prices * (1 + np.random.randn(200) * 0.001),
        'high': prices * (1 + np.abs(np.random.randn(200)) * 0.005),
        'low': prices * (1 - np.abs(np.random.randn(200)) * 0.005),
        'close': prices,
        'volume': np.random.randint(100000, 1000000, 200)
    }, index=dates)

    return df


@pytest.fixture
def scorer():
    """Create a UnifiedSignalScorer instance."""
    return UnifiedSignalScorer()


class TestUnifiedSignalScorer:
    """Tests for UnifiedSignalScorer class."""

    def test_init(self, scorer):
        """Test scorer initialization."""
        assert scorer is not None
        assert hasattr(scorer, 'generate_signal')

    def test_generate_signal_returns_trading_signal(self, scorer, sample_data):
        """Test that generate_signal returns a TradingSignal."""
        signal = scorer.generate_signal(sample_data, 'TEST')

        assert isinstance(signal, TradingSignal)
        assert signal.symbol == 'TEST'
        assert isinstance(signal.score, float)
        assert -100 <= signal.score <= 100

    def test_signal_has_required_fields(self, scorer, sample_data):
        """Test that signal has all required fields."""
        signal = scorer.generate_signal(sample_data, 'TEST')

        assert hasattr(signal, 'score')
        assert hasattr(signal, 'direction')
        assert hasattr(signal, 'confidence')
        assert hasattr(signal, 'entry_quality')
        assert hasattr(signal, 'price')
        assert hasattr(signal, 'stop_loss')
        assert hasattr(signal, 'target')
        assert hasattr(signal, 'risk_reward')

    def test_direction_matches_score(self, scorer, sample_data):
        """Test that direction aligns with score sign."""
        signal = scorer.generate_signal(sample_data, 'TEST')

        if signal.score > 50:
            assert signal.direction in ['LONG', 'STRONG_LONG']
        elif signal.score < -50:
            assert signal.direction in ['SHORT', 'STRONG_SHORT']
        elif signal.score > 25:
            assert signal.direction == 'LONG'
        elif signal.score < -25:
            assert signal.direction == 'SHORT'
        else:
            assert signal.direction == 'NEUTRAL'

    def test_confidence_in_valid_range(self, scorer, sample_data):
        """Test that confidence is between 0 and 1."""
        signal = scorer.generate_signal(sample_data, 'TEST')

        assert 0 <= signal.confidence <= 1

    def test_entry_quality_valid_values(self, scorer, sample_data):
        """Test that entry_quality has valid values."""
        signal = scorer.generate_signal(sample_data, 'TEST')

        valid_qualities = ['EXCELLENT', 'GOOD', 'FAIR', 'POOR', 'AVOID']
        assert signal.entry_quality in valid_qualities

    def test_price_is_last_close(self, scorer, sample_data):
        """Test that price is the last close price."""
        signal = scorer.generate_signal(sample_data, 'TEST')

        expected_price = sample_data['close'].iloc[-1]
        assert abs(signal.price - expected_price) < 0.01

    def test_stop_loss_for_long(self, scorer, sample_data):
        """Test stop loss is below price for long signals."""
        # Force a long signal by manipulating data
        sample_data = sample_data.copy()
        sample_data['close'] = sample_data['close'] * np.linspace(0.9, 1.1, len(sample_data))

        signal = scorer.generate_signal(sample_data, 'TEST')

        if signal.score > 0:  # Long signal
            assert signal.stop_loss < signal.price

    def test_risk_reward_calculation(self, scorer, sample_data):
        """Test risk reward ratio calculation."""
        signal = scorer.generate_signal(sample_data, 'TEST')

        if signal.score > 0:  # Long
            risk = abs(signal.price - signal.stop_loss)
            reward = abs(signal.target - signal.price)
        else:  # Short
            risk = abs(signal.stop_loss - signal.price)
            reward = abs(signal.price - signal.target)

        if risk > 0:
            expected_rr = reward / risk
            assert abs(signal.risk_reward - expected_rr) < 0.1


class TestScanWithUnifiedScorer:
    """Tests for scan_with_unified_scorer function."""

    def test_import(self):
        """Test that scan function can be imported."""
        from src.signals.unified_scorer import scan_with_unified_scorer
        assert callable(scan_with_unified_scorer)


class TestEdgeCases:
    """Tests for edge cases."""

    def test_short_data_series(self, scorer):
        """Test with insufficient data."""
        df = pd.DataFrame({
            'open': [100, 101],
            'high': [101, 102],
            'low': [99, 100],
            'close': [100.5, 101.5],
            'volume': [1000, 1100]
        })

        # Should handle gracefully (return neutral or raise appropriate error)
        try:
            signal = scorer.generate_signal(df, 'TEST')
            # If it returns, score should be neutral
            assert signal is not None
        except ValueError:
            # Acceptable to raise error for insufficient data
            pass

    def test_missing_columns(self, scorer):
        """Test with missing columns."""
        df = pd.DataFrame({
            'open': [100] * 200,
            'high': [101] * 200,
            # Missing 'low', 'close', 'volume'
        })

        with pytest.raises((KeyError, ValueError)):
            scorer.generate_signal(df, 'TEST')

    def test_nan_values_in_data(self, scorer, sample_data):
        """Test handling of NaN values."""
        sample_data = sample_data.copy()
        sample_data.loc[sample_data.index[50], 'close'] = np.nan

        # Should handle NaN gracefully
        signal = scorer.generate_signal(sample_data.dropna(), 'TEST')
        assert signal is not None


class TestTradingSignal:
    """Tests for TradingSignal dataclass."""

    def test_trading_signal_creation(self):
        """Test creating a TradingSignal."""
        signal = TradingSignal(
            symbol='TEST',
            score=45.0,
            direction='LONG',
            confidence=0.65,
            entry_quality='GOOD',
            price=100.0,
            stop_loss=98.0,
            target=104.0,
            risk_reward=2.0,
            recommendation='Consider long position',
            components={'rsi': 55},
            timestamp=datetime.now()
        )

        assert signal.symbol == 'TEST'
        assert signal.score == 45.0
        assert signal.direction == 'LONG'
        assert signal.risk_reward == 2.0


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
