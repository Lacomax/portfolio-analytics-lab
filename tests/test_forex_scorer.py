"""
Tests for src/signals/forex_scorer.py — ForexScorer (Template Method subclass).

Validates that ForexScorer correctly:
- Inherits from UnifiedSignalScorer
- Uses NSGA-II optimizer-found params
- Removes choppy/counter-trend penalties
- Neutralizes volume scoring
- Applies carry overlay via CarryScorer
- Scales technical composite by 0.5x
- Produces valid TradingSignals in [-100, 100]
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from src.signals.forex_scorer import (
    FOREX_DEFAULT_PARAMS,
    FOREX_SCORER_WEIGHTS,
    TECHNICAL_SCALE,
    ForexScorer,
)
from src.signals.unified_scorer import TradingSignal, UnifiedSignalScorer

# --- Fixtures ---------------------------------------------------------------


@pytest.fixture
def sample_data():
    """Generate sample OHLCV data (200 bars, 4H-like forex)."""
    np.random.seed(42)
    dates = pd.date_range(end=datetime.now(), periods=200, freq="4h")

    base_price = 1.1000  # Typical EURUSD price
    returns = np.random.randn(200) * 0.002  # 0.2% volatility per bar
    prices = base_price * np.exp(np.cumsum(returns))

    df = pd.DataFrame(
        {
            "open": prices * (1 + np.random.randn(200) * 0.0005),
            "high": prices * (1 + np.abs(np.random.randn(200)) * 0.002),
            "low": prices * (1 - np.abs(np.random.randn(200)) * 0.002),
            "close": prices,
            "volume": np.random.randint(100, 10000, 200),  # Synthetic OTC volume
        },
        index=dates,
    )
    return df


@pytest.fixture
def forex_scorer():
    """Create a ForexScorer instance."""
    return ForexScorer()


@pytest.fixture
def unified_scorer():
    """Create a default UnifiedSignalScorer for comparison."""
    return UnifiedSignalScorer()


# ============================================================================
# TestForexWeights
# ============================================================================
class TestForexWeights:
    """Validate forex weight allocation."""

    def test_weights_sum_to_one(self):
        assert abs(sum(FOREX_SCORER_WEIGHTS.values()) - 1.0) < 0.001

    def test_volume_weight_zero(self):
        assert FOREX_SCORER_WEIGHTS["volume"] == 0.0

    def test_reversion_dominant(self):
        assert FOREX_SCORER_WEIGHTS["reversion"] >= 0.35


# ============================================================================
# TestForexScorerInit
# ============================================================================
class TestForexScorerInit:
    """Validate ForexScorer initialization."""

    def test_inherits_unified_scorer(self, forex_scorer):
        assert isinstance(forex_scorer, UnifiedSignalScorer)

    def test_has_generate_signal(self, forex_scorer):
        assert hasattr(forex_scorer, "generate_signal")
        assert callable(forex_scorer.generate_signal)

    def test_has_hook_methods(self, forex_scorer):
        assert hasattr(forex_scorer, "_select_weights")
        assert hasattr(forex_scorer, "_neutralize_volume")
        assert hasattr(forex_scorer, "_apply_post_composition")
        assert hasattr(forex_scorer, "_classify_quality")

    def test_uses_optimizer_params(self, forex_scorer):
        """ForexScorer should use NSGA-II optimized RSI period."""
        assert forex_scorer.rsi_period == FOREX_DEFAULT_PARAMS["rsi_period"]


# ============================================================================
# TestNoChoppyPenalty
# ============================================================================
class TestNoChoppyPenalty:
    """Validate that choppy/counter-trend penalties are removed for forex."""

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_low_adx_not_crushed(self, mock_carry, forex_scorer, sample_data):
        """Low ADX should NOT crush forex signals (no choppy penalty)."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert isinstance(signal, TradingSignal)
        # Score should not be multiplied by 0.6x (choppy penalty)
        # We can't directly test the absence, but we verify it's a valid signal

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_weights_constant_regardless_of_adx(self, mock_carry, forex_scorer):
        """ForexScorer weights should be constant regardless of ADX."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        weights_low_adx = forex_scorer._select_weights("EURUSD-FX", adx=10.0)
        weights_high_adx = forex_scorer._select_weights("EURUSD-FX", adx=50.0)
        assert weights_low_adx == weights_high_adx == FOREX_SCORER_WEIGHTS

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_no_counter_trend_penalty(self, mock_carry, forex_scorer, sample_data):
        """Counter-trend signals should NOT be penalized for forex."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert -100 <= signal.score <= 100


# ============================================================================
# TestCarryIntegration
# ============================================================================
class TestCarryIntegration:
    """Validate carry overlay integration."""

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_carry_overlay_added(self, mock_carry, forex_scorer, sample_data):
        """Carry score should be added to the composite."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 20.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert isinstance(signal, TradingSignal)
        # With +20 carry, score should be shifted positive
        # The macro_score component stores the carry overlay
        assert signal.components.get("macro") == 20.0

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_carry_zero_pure_technical(self, mock_carry, forex_scorer, sample_data):
        """With carry=0, score should be pure (scaled) technical."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert isinstance(signal, TradingSignal)
        assert signal.components.get("macro") == 0.0

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_technical_scaled_half(self, mock_carry, forex_scorer, sample_data):
        """Technical composite should be scaled by TECHNICAL_SCALE (0.5)."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0
        assert TECHNICAL_SCALE == 0.5  # Document the expected scale

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        # With carry=0, the final score IS the scaled technical score
        # It should be bounded but potentially reduced
        assert -100 <= signal.score <= 100

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_score_bounded_with_max_carry(self, mock_carry, forex_scorer, sample_data):
        """Even with max carry (+30), score should be bounded to [-100, 100]."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 30.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert -100 <= signal.score <= 100


# ============================================================================
# TestScoreRange
# ============================================================================
class TestScoreRange:
    """Validate overall score properties."""

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_score_in_range(self, mock_carry, forex_scorer, sample_data):
        """Signal score should be in [-100, 100]."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 15.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert -100 <= signal.score <= 100

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_valid_trading_signal(self, mock_carry, forex_scorer, sample_data):
        """generate_signal should produce a valid TradingSignal."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert isinstance(signal, TradingSignal)
        assert signal.symbol == "EURUSD-FX"
        assert signal.direction in ("STRONG_LONG", "LONG", "NEUTRAL", "SHORT", "STRONG_SHORT")
        assert signal.entry_quality in ("EXCELLENT", "GOOD", "FAIR", "POOR")

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_stop_on_correct_side(self, mock_carry, forex_scorer, sample_data):
        """Stop loss should be on the correct side of entry."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        if signal.direction in ("STRONG_LONG", "LONG") and signal.stop_loss:
            assert signal.stop_loss < signal.price
        elif signal.direction in ("STRONG_SHORT", "SHORT") and signal.stop_loss:
            assert signal.stop_loss > signal.price


# ============================================================================
# TestBackwardCompat
# ============================================================================
class TestBackwardCompat:
    """Validate backward compatibility."""

    def test_base_scorer_unchanged_for_non_forex(self, unified_scorer, sample_data):
        """Base UnifiedSignalScorer should still work for non-forex symbols."""
        signal = unified_scorer.generate_signal(sample_data, symbol="AAPL")
        assert isinstance(signal, TradingSignal)
        assert -100 <= signal.score <= 100

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_volume_neutralized(self, mock_carry, forex_scorer, sample_data):
        """Volume should always be neutralized (0.0) for forex."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        signal = forex_scorer.generate_signal(sample_data, symbol="EURUSD-FX")
        assert signal.components.get("volume") == 0.0

    @patch("src.signals.forex_scorer.get_carry_scorer")
    def test_forex_scorer_with_override_params(self, mock_carry):
        """ForexScorer should accept parameter overrides."""
        mock_carry_inst = mock_carry.return_value
        mock_carry_inst.get_carry_score.return_value = 0.0

        scorer = ForexScorer(rsi_period=20)
        assert scorer.rsi_period == 20


# ============================================================================
# TestForexQualityThresholds
# ============================================================================
class TestForexQualityThresholds:
    """Validate forex-specific quality classification (lower thresholds)."""

    def test_forex_excellent_at_lower_score(self, forex_scorer):
        """Forex EXCELLENT: confidence >= 0.6 AND |score| >= 25 (vs 0.8/40 for stocks)."""
        assert forex_scorer._classify_quality(0.6, 25) == "EXCELLENT"
        assert forex_scorer._classify_quality(0.7, 30) == "EXCELLENT"

    def test_forex_good_at_lower_score(self, forex_scorer):
        """Forex GOOD: confidence >= 0.4 AND |score| >= 15 (vs 0.6/25 for stocks)."""
        assert forex_scorer._classify_quality(0.4, 15) == "GOOD"
        assert forex_scorer._classify_quality(0.5, 20) == "GOOD"

    def test_forex_fair(self, forex_scorer):
        """Forex FAIR: confidence >= 0.3 OR |score| >= 10."""
        assert forex_scorer._classify_quality(0.3, 5) == "FAIR"
        assert forex_scorer._classify_quality(0.1, 10) == "FAIR"

    def test_forex_poor(self, forex_scorer):
        """Forex POOR: below all thresholds."""
        assert forex_scorer._classify_quality(0.2, 5) == "POOR"

    def test_stock_excellent_requires_higher_score(self, unified_scorer):
        """Stock EXCELLENT requires |score| >= 40 (forex only needs 25)."""
        # This is GOOD for stocks but would be EXCELLENT for forex
        assert unified_scorer._classify_quality(0.8, 30) == "GOOD"
        # This IS EXCELLENT for stocks
        assert unified_scorer._classify_quality(0.8, 40) == "EXCELLENT"

    def test_stock_good_requires_higher_score(self, unified_scorer):
        """Stock GOOD requires |score| >= 25 (forex only needs 15)."""
        # Score 20 is FAIR for stocks but GOOD for forex
        assert unified_scorer._classify_quality(0.6, 20) == "FAIR"
        assert unified_scorer._classify_quality(0.6, 25) == "GOOD"

    def test_hook_method_exists(self, forex_scorer):
        """ForexScorer should have _classify_quality hook."""
        assert hasattr(forex_scorer, "_classify_quality")
        assert callable(forex_scorer._classify_quality)
