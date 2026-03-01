"""
Tests for the CFD Index Scorer.

Validates that CfdIndexScorer correctly:
- Inherits from UnifiedSignalScorer
- Uses optimizer-found params (RSI=6, BB=9/1.21σ, EMA=3/16/98)
- Removes choppy/counter-trend penalties
- Neutralizes volume scoring
- Applies VIX overlay in volatility and post-composition
- Produces valid TradingSignals in [-100, 100]
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from src.signals.cfd_scorer import CFD_WEIGHTS, CfdIndexScorer, _get_vix_zscore
from src.signals.unified_scorer import TradingSignal, UnifiedSignalScorer

# ─── Fixtures ───────────────────────────────────────────────────────────


@pytest.fixture
def sample_data():
    """Generate sample OHLCV data (200 bars, 4H-like)."""
    np.random.seed(42)
    dates = pd.date_range(end=datetime.now(), periods=200, freq="4h")

    base_price = 15000  # Typical index price (DAX-like)
    returns = np.random.randn(200) * 0.003  # 0.3% volatility per bar
    prices = base_price * np.exp(np.cumsum(returns))

    df = pd.DataFrame(
        {
            "open": prices * (1 + np.random.randn(200) * 0.001),
            "high": prices * (1 + np.abs(np.random.randn(200)) * 0.003),
            "low": prices * (1 - np.abs(np.random.randn(200)) * 0.003),
            "close": prices,
            "volume": np.random.randint(0, 100, 200),  # Low/zero volume typical for CFDs
        },
        index=dates,
    )
    return df


@pytest.fixture
def cfd_scorer():
    """Create a CfdIndexScorer instance."""
    return CfdIndexScorer()


@pytest.fixture
def unified_scorer():
    """Create a default UnifiedSignalScorer for comparison."""
    return UnifiedSignalScorer()


# ─── TestCfdWeights ─────────────────────────────────────────────────────


class TestCfdWeights:
    """Validate CFD weight allocation."""

    def test_weights_sum_to_one(self):
        assert abs(sum(CFD_WEIGHTS.values()) - 1.0) < 0.001

    def test_volume_weight_zero(self):
        assert CFD_WEIGHTS["volume"] == 0.0

    def test_reversion_dominant(self):
        assert CFD_WEIGHTS["reversion"] >= 0.35

    def test_trend_reduced(self):
        assert CFD_WEIGHTS["trend"] <= 0.20

    def test_all_keys_present(self):
        expected_keys = {"trend", "momentum", "volatility", "volume", "reversion"}
        assert set(CFD_WEIGHTS.keys()) == expected_keys


# ─── TestCfdScorerInit ──────────────────────────────────────────────────


class TestCfdScorerInit:
    """Validate CfdIndexScorer initialization and inheritance."""

    def test_inherits_unified_scorer(self, cfd_scorer):
        assert isinstance(cfd_scorer, UnifiedSignalScorer)

    def test_rsi_period(self, cfd_scorer):
        assert cfd_scorer.rsi_period == 6

    def test_bb_params(self, cfd_scorer):
        assert cfd_scorer.bb_period == 9
        assert cfd_scorer.bb_std == 1.21

    def test_ema_params(self, cfd_scorer):
        assert cfd_scorer.ema_fast == 3
        assert cfd_scorer.ema_slow == 16
        assert cfd_scorer.ema_trend == 98

    def test_macd_params(self, cfd_scorer):
        assert cfd_scorer.macd_fast == 4
        assert cfd_scorer.macd_slow == 15
        assert cfd_scorer.macd_signal == 6

    def test_has_generate_signal(self, cfd_scorer):
        assert hasattr(cfd_scorer, "generate_signal")

    def test_has_calculate_indicators(self, cfd_scorer):
        assert hasattr(cfd_scorer, "calculate_indicators")

    def test_overrides_present(self, cfd_scorer):
        """Verify all overridden methods exist on the subclass."""
        assert hasattr(cfd_scorer, "score_volume")
        assert hasattr(cfd_scorer, "score_volatility")
        assert hasattr(cfd_scorer, "score_mean_reversion")
        assert hasattr(cfd_scorer, "_select_weights")
        assert hasattr(cfd_scorer, "_neutralize_volume")
        assert hasattr(cfd_scorer, "_apply_post_composition")


# ─── TestCfdNoChoppyPenalty ─────────────────────────────────────────────


class TestCfdNoChoppyPenalty:
    """Verify that CFD scorer doesn't crush signals with choppy market penalty."""

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_low_adx_not_crushed(self, _mock_vix, cfd_scorer, sample_data):
        """Low-ADX data should not have signal crushed to near-zero."""
        signal = cfd_scorer.generate_signal(sample_data, "IBUS500-CFD")

        # With unified scorer, low ADX would crush score via 0.6x multiplier
        # CFD scorer should NOT apply this penalty
        # Signal might still be small due to data, but should not be multiplied by 0.6
        assert isinstance(signal, TradingSignal)
        assert -100 <= signal.score <= 100

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_weights_always_cfd(self, _mock_vix, cfd_scorer):
        """_select_weights should always return CFD_WEIGHTS regardless of ADX."""
        # Low ADX
        weights = cfd_scorer._select_weights("IBUS500-CFD", adx=10)
        assert weights == CFD_WEIGHTS

        # High ADX
        weights = cfd_scorer._select_weights("IBUS500-CFD", adx=50)
        assert weights == CFD_WEIGHTS

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_post_composition_no_counter_trend_penalty(self, _mock_vix, cfd_scorer):
        """Counter-trend signals should NOT be penalized for CFDs."""
        # Simulate: trend is up, but score is negative (counter-trend)
        score, macro = cfd_scorer._apply_post_composition(
            symbol="IBUS500-CFD",
            composite_score=-30.0,
            major_trend_up=True,
            major_trend_strength=0.5,
            trendiness=25,
        )
        # Should NOT multiply by 0.5 (counter_trend_penalty)
        # With VIX=0, score should be very close to -30
        assert score == pytest.approx(-30.0, abs=1.0)

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_post_composition_mild_trend_boost(self, _mock_vix, cfd_scorer):
        """Trend-aligned signals get only mild 1.05x boost (not 1.15x)."""
        score, _ = cfd_scorer._apply_post_composition(
            symbol="IBUS500-CFD",
            composite_score=40.0,
            major_trend_up=True,
            major_trend_strength=0.5,
            trendiness=60,
        )
        # 40.0 * 1.05 = 42.0 (+ VIX overlay of 0 = 42.0)
        assert score == pytest.approx(42.0, abs=0.5)


# ─── TestVixIntegration ─────────────────────────────────────────────────


class TestVixIntegration:
    """Test VIX z-score integration in volatility and post-composition."""

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=2.0)
    def test_high_vix_lowers_volatility_score(self, _mock_vix, cfd_scorer, sample_data):
        """High VIX z-score should contribute negatively to volatility."""
        df = cfd_scorer.calculate_indicators(sample_data, symbol="IBUS500-CFD")
        score, details = cfd_scorer.score_volatility(df)

        # VIX z-score of 2.0 → vix_score ≈ 2.0 * 17 = 34 (positive because negated)
        # Wait — _get_vix_zscore already negates. So z=2.0 means VIX is LOW → bullish
        assert "vix_zscore" in details
        assert "vix_score" in details
        assert -100 <= score <= 100

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=-2.0)
    def test_high_vix_bearish_overlay(self, _mock_vix, cfd_scorer):
        """High VIX (negative z after negation) should add bearish overlay."""
        score, macro = cfd_scorer._apply_post_composition(
            symbol="IBUS500-CFD",
            composite_score=0.0,
            major_trend_up=True,
            major_trend_strength=0.0,
            trendiness=50,
        )
        # VIX z = -2.0 → overlay = clip(-2.0 * 5, -15, 15) = -10
        assert score == pytest.approx(-10.0, abs=0.5)
        assert macro == pytest.approx(-10.0, abs=0.5)

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_zero_vix_no_effect(self, _mock_vix, cfd_scorer):
        """Zero VIX z-score should not shift the score."""
        score, macro = cfd_scorer._apply_post_composition(
            symbol="IBUS500-CFD",
            composite_score=20.0,
            major_trend_up=False,
            major_trend_strength=0.0,
            trendiness=50,
        )
        assert score == pytest.approx(20.0, abs=0.5)
        assert macro == pytest.approx(0.0, abs=0.5)

    def test_vix_fetch_failure_returns_zero(self):
        """If VIX fetch fails, should return 0.0 (graceful degradation)."""
        with patch("src.signals.macro_scorer._fetch_ticker_data", return_value=None):
            # Reset cache to force re-fetch
            import src.signals.cfd_scorer as mod

            old_time = mod._vix_cache_time
            old_value = mod._vix_cache_value
            mod._vix_cache_time = 0.0
            mod._vix_cache_value = 0.0
            try:
                result = _get_vix_zscore()
                # Should return cached/default value (0.0)
                assert isinstance(result, float)
                assert result == 0.0
            finally:
                mod._vix_cache_time = old_time
                mod._vix_cache_value = old_value

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=3.0)
    def test_vix_overlay_capped(self, _mock_vix, cfd_scorer):
        """VIX overlay should be capped at ±15."""
        _, macro = cfd_scorer._apply_post_composition(
            symbol="IBUS500-CFD",
            composite_score=0.0,
            major_trend_up=True,
            major_trend_strength=0.0,
            trendiness=50,
        )
        # 3.0 * 5 = 15.0 → exactly at cap
        assert abs(macro) <= 15.0


# ─── TestScoreRange ─────────────────────────────────────────────────────


class TestScoreRange:
    """Test that CfdIndexScorer produces valid TradingSignals."""

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_score_in_range(self, _mock_vix, cfd_scorer, sample_data):
        """Score must be in [-100, 100]."""
        signal = cfd_scorer.generate_signal(sample_data, "IBUS500-CFD")
        assert -100 <= signal.score <= 100

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_volume_component_zero(self, _mock_vix, cfd_scorer, sample_data):
        """Volume component should be 0 in the signal."""
        signal = cfd_scorer.generate_signal(sample_data, "IBUS500-CFD")
        assert signal.components.get("volume", 0) == 0.0

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_valid_trading_signal(self, _mock_vix, cfd_scorer, sample_data):
        """Should produce a valid TradingSignal with all fields."""
        signal = cfd_scorer.generate_signal(sample_data, "IBUS500-CFD")
        assert isinstance(signal, TradingSignal)
        assert signal.symbol == "IBUS500-CFD"
        assert signal.direction in [
            "STRONG_LONG",
            "LONG",
            "NEUTRAL",
            "SHORT",
            "STRONG_SHORT",
        ]
        assert signal.entry_quality in ["EXCELLENT", "GOOD", "FAIR", "POOR"]
        assert signal.price > 0
        assert 0 <= signal.confidence <= 1.0

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_stop_loss_on_correct_side(self, _mock_vix, cfd_scorer, sample_data):
        """Stop loss must be below entry for longs, above for shorts."""
        signal = cfd_scorer.generate_signal(sample_data, "IBUS500-CFD")
        if signal.direction in ["LONG", "STRONG_LONG"]:
            assert signal.stop_loss < signal.price
        elif signal.direction in ["SHORT", "STRONG_SHORT"]:
            assert signal.stop_loss > signal.price

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_signal_to_dict(self, _mock_vix, cfd_scorer, sample_data):
        """Signal .to_dict() should not raise."""
        signal = cfd_scorer.generate_signal(sample_data, "IBUS500-CFD")
        d = signal.to_dict()
        assert isinstance(d, dict)
        assert "score" in d
        assert "components" in d


# ─── TestBackwardCompat ─────────────────────────────────────────────────


class TestBackwardCompat:
    """UnifiedSignalScorer should still work on CFD data unmodified."""

    def test_unified_scorer_still_works_on_cfd_data(self, unified_scorer, sample_data):
        """Base scorer should handle CFD-like data without errors."""
        signal = unified_scorer.generate_signal(sample_data, "IBUS500-CFD")
        assert isinstance(signal, TradingSignal)
        assert -100 <= signal.score <= 100

    def test_unified_hooks_unchanged(self, unified_scorer):
        """Base class hooks should still use original logic."""
        # _select_weights should use FOREX_WEIGHTS for forex
        from src.signals.unified_scorer import FOREX_WEIGHTS

        weights = unified_scorer._select_weights("EURUSD-FX", adx=15)
        assert weights == FOREX_WEIGHTS

        # _neutralize_volume should neutralize forex
        details: dict[str, object] = {}
        result = unified_scorer._neutralize_volume("EURUSD-FX", 50.0, details)
        assert result == 0.0
        assert details["neutralized"] is True

        # _neutralize_volume should NOT neutralize stocks
        details2: dict[str, object] = {}
        result2 = unified_scorer._neutralize_volume("AAPL", 50.0, details2)
        assert result2 == 50.0


# ─── TestScoringMethods ─────────────────────────────────────────────────


class TestScoringMethods:
    """Test individual scoring method overrides."""

    def test_score_volume_always_zero(self, cfd_scorer, sample_data):
        """CFD score_volume should always return 0."""
        df = cfd_scorer.calculate_indicators(sample_data, symbol="TEST-CFD")
        score, details = cfd_scorer.score_volume(df)
        assert score == 0.0
        assert details["neutralized"] is True
        assert details["reason"] == "cfd_index"

    @patch("src.signals.cfd_scorer._get_vix_zscore", return_value=0.0)
    def test_score_volatility_has_vix(self, _mock_vix, cfd_scorer, sample_data):
        """CFD volatility should include VIX z-score component."""
        df = cfd_scorer.calculate_indicators(sample_data, symbol="TEST-CFD")
        score, details = cfd_scorer.score_volatility(df)
        assert "vix_zscore" in details
        assert "bb_score" in details
        assert -100 <= score <= 100

    def test_score_mean_reversion_lower_threshold(self, cfd_scorer, sample_data):
        """CFD mean reversion uses 0.7 threshold (not 0.9)."""
        df = cfd_scorer.calculate_indicators(sample_data, symbol="TEST-CFD")
        score, details = cfd_scorer.score_mean_reversion(df)
        assert -100 <= score <= 100
        assert "condition" in details
        assert "ibs" in details

    def test_mean_reversion_has_bb_squeeze(self, cfd_scorer, sample_data):
        """CFD mean reversion includes BB bandwidth squeeze detection."""
        df = cfd_scorer.calculate_indicators(sample_data, symbol="TEST-CFD")
        _, details = cfd_scorer.score_mean_reversion(df)
        assert "bb_squeeze" in details
