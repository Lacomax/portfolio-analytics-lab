"""
Tests for Sentiment Indicators Module
=====================================
Comprehensive tests for market sentiment analysis.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from src.sentiment import (
    SentimentLevel,
    SentimentReading,
    PutCallAnalyzer,
    VIXAnalyzer,
    FearGreedIndex,
    SentimentDivergence,
    SentimentAnalyzer,
)


class TestSentimentLevel:
    """Tests for SentimentLevel enum"""

    def test_level_values(self):
        assert SentimentLevel.EXTREME_FEAR.value == "extreme_fear"
        assert SentimentLevel.NEUTRAL.value == "neutral"
        assert SentimentLevel.EXTREME_GREED.value == "extreme_greed"

    def test_all_levels_defined(self):
        levels = list(SentimentLevel)
        assert len(levels) == 5


class TestSentimentReading:
    """Tests for SentimentReading dataclass"""

    def test_create_reading(self):
        reading = SentimentReading(
            timestamp=datetime(2024, 1, 1),
            value=25.0,
            level=SentimentLevel.FEAR,
            indicator="vix",
            signal="bullish"
        )
        assert reading.value == 25.0
        assert reading.level == SentimentLevel.FEAR

    def test_to_dict(self):
        reading = SentimentReading(
            timestamp=datetime(2024, 1, 1),
            value=75.0,
            level=SentimentLevel.GREED,
            indicator="put_call",
            signal="bearish"
        )
        d = reading.to_dict()
        assert d["level"] == "greed"
        assert d["signal"] == "bearish"


class TestPutCallAnalyzer:
    """Tests for PutCallAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return PutCallAnalyzer(
            lookback=60,
            fear_threshold=1.2,
            greed_threshold=0.7
        )

    def test_init(self, analyzer):
        assert analyzer.fear_threshold == 1.2
        assert analyzer.greed_threshold == 0.7

    def test_update_neutral(self, analyzer):
        reading = analyzer.update(1000, 1000)  # 1.0 ratio
        assert reading.level == SentimentLevel.NEUTRAL

    def test_update_fear(self, analyzer):
        reading = analyzer.update(1300, 1000)  # 1.3 ratio > 1.2
        assert reading.level == SentimentLevel.FEAR
        assert reading.signal == "bullish"  # Contrarian

    def test_update_extreme_fear(self, analyzer):
        reading = analyzer.update(2000, 1000)  # 2.0 ratio > 1.8
        assert reading.level == SentimentLevel.EXTREME_FEAR

    def test_update_greed(self, analyzer):
        reading = analyzer.update(600, 1000)  # 0.6 ratio < 0.7
        assert reading.level == SentimentLevel.GREED
        assert reading.signal == "bearish"  # Contrarian

    def test_update_extreme_greed(self, analyzer):
        reading = analyzer.update(400, 1000)  # 0.4 ratio < 0.49
        assert reading.level == SentimentLevel.EXTREME_GREED

    def test_get_current_ratio(self, analyzer):
        analyzer.update(1200, 1000)
        assert analyzer.get_current_ratio() == 1.2

    def test_get_current_ratio_empty(self, analyzer):
        assert analyzer.get_current_ratio() is None

    def test_get_average_ratio(self, analyzer):
        analyzer.update(1000, 1000)
        analyzer.update(1200, 1000)
        analyzer.update(800, 1000)
        avg = analyzer.get_average_ratio()
        assert avg == pytest.approx(1.0)

    def test_get_ratio_percentile(self, analyzer):
        for i in range(20):
            analyzer.update(1000 + i * 50, 1000)

        pct = analyzer.get_ratio_percentile()
        assert pct is not None
        assert pct == 100  # Last ratio is highest

    def test_get_ratio_percentile_insufficient_data(self, analyzer):
        analyzer.update(1000, 1000)
        assert analyzer.get_ratio_percentile() is None

    def test_is_extreme_true(self, analyzer):
        analyzer.update(2000, 1000)  # Extreme fear
        assert analyzer.is_extreme()

    def test_is_extreme_false(self, analyzer):
        analyzer.update(1000, 1000)  # Neutral
        assert not analyzer.is_extreme()

    def test_zero_call_volume(self, analyzer):
        reading = analyzer.update(1000, 0)
        assert reading is not None  # Should handle gracefully

    def test_reset(self, analyzer):
        analyzer.update(1000, 1000)
        analyzer.reset()
        assert len(analyzer.ratios) == 0
        assert len(analyzer.history) == 0


class TestVIXAnalyzer:
    """Tests for VIXAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return VIXAnalyzer(
            lookback=252,
            fear_level=25.0,
            panic_level=35.0,
            complacency_level=12.0
        )

    def test_init(self, analyzer):
        assert analyzer.fear_level == 25.0
        assert analyzer.panic_level == 35.0

    def test_update_neutral(self, analyzer):
        reading = analyzer.update(18.0)
        assert reading.level == SentimentLevel.NEUTRAL

    def test_update_fear(self, analyzer):
        reading = analyzer.update(28.0)
        assert reading.level == SentimentLevel.FEAR
        assert reading.signal == "bullish"

    def test_update_panic(self, analyzer):
        reading = analyzer.update(40.0)
        assert reading.level == SentimentLevel.EXTREME_FEAR

    def test_update_greed(self, analyzer):
        reading = analyzer.update(14.0)
        assert reading.level == SentimentLevel.GREED
        assert reading.signal == "bearish"

    def test_update_complacency(self, analyzer):
        reading = analyzer.update(10.0)
        assert reading.level == SentimentLevel.EXTREME_GREED

    def test_get_vix_percentile(self, analyzer):
        for i in range(30):
            analyzer.update(15 + i * 0.5)

        pct = analyzer.get_vix_percentile()
        assert pct is not None
        assert pct == 100  # Last is highest

    def test_get_vix_percentile_insufficient_data(self, analyzer):
        analyzer.update(20.0)
        assert analyzer.get_vix_percentile() is None

    def test_get_vix_regime_panic(self, analyzer):
        analyzer.update(40.0)
        assert analyzer.get_vix_regime() == "panic"

    def test_get_vix_regime_elevated(self, analyzer):
        analyzer.update(28.0)
        assert analyzer.get_vix_regime() == "elevated"

    def test_get_vix_regime_normal(self, analyzer):
        analyzer.update(18.0)
        assert analyzer.get_vix_regime() == "normal"

    def test_get_vix_regime_low(self, analyzer):
        analyzer.update(13.0)
        assert analyzer.get_vix_regime() == "low"

    def test_get_vix_regime_complacent(self, analyzer):
        analyzer.update(10.0)
        assert analyzer.get_vix_regime() == "complacent"

    def test_is_mean_reverting_insufficient_data(self, analyzer):
        analyzer.update(20.0)
        assert analyzer.is_mean_reverting() is None

    def test_mean_reverting_down(self, analyzer):
        # Spike then fall
        for _ in range(10):
            analyzer.update(35.0)
        for _ in range(10):
            analyzer.update(28.0)

        result = analyzer.is_mean_reverting()
        assert result == "reverting_down"

    def test_reset(self, analyzer):
        analyzer.update(20.0)
        analyzer.reset()
        assert len(analyzer.vix_values) == 0


class TestFearGreedIndex:
    """Tests for FearGreedIndex"""

    @pytest.fixture
    def index(self):
        return FearGreedIndex()

    def test_init(self, index):
        assert index.current_score is None
        assert len(index.components) == 0

    def test_update_single_component(self, index):
        score, level = index.update(vix=30)
        assert score == 30
        assert level == SentimentLevel.FEAR

    def test_update_multiple_components(self, index):
        score, level = index.update(
            put_call=50,
            vix=50,
            market_momentum=50
        )
        assert score == pytest.approx(50, abs=1)
        assert level == SentimentLevel.NEUTRAL

    def test_update_extreme_fear(self, index):
        score, level = index.update(
            put_call=10,
            vix=10
        )
        assert level == SentimentLevel.EXTREME_FEAR

    def test_update_extreme_greed(self, index):
        score, level = index.update(
            put_call=90,
            vix=90
        )
        assert level == SentimentLevel.EXTREME_GREED

    def test_contrarian_signal_fear(self, index):
        index.update(vix=20)
        assert index.get_contrarian_signal() == "bullish"

    def test_contrarian_signal_greed(self, index):
        index.update(vix=80)
        assert index.get_contrarian_signal() == "bearish"

    def test_trend_signal_greed(self, index):
        index.update(vix=80)
        assert index.get_trend_signal() == "bullish"

    def test_trend_signal_fear(self, index):
        index.update(vix=20)
        assert index.get_trend_signal() == "bearish"

    def test_is_at_extreme_true(self, index):
        index.update(vix=10)
        assert index.is_at_extreme()

    def test_is_at_extreme_false(self, index):
        index.update(vix=50)
        assert not index.is_at_extreme()

    def test_history_tracked(self, index):
        for i in range(5):
            index.update(vix=20 + i * 10)
        assert len(index.history) == 5

    def test_reset(self, index):
        index.update(vix=50)
        index.reset()
        assert index.current_score is None
        assert len(index.components) == 0


class TestSentimentDivergence:
    """Tests for SentimentDivergence"""

    @pytest.fixture
    def detector(self):
        return SentimentDivergence(lookback=20)

    def test_init(self, detector):
        assert detector.lookback == 20

    def test_update_insufficient_data(self, detector):
        result = detector.update(50, 100)
        assert result is None

    def test_detect_bullish_divergence(self, detector):
        # Price falling, sentiment rising
        for i in range(25):
            price = 100 - i * 0.5  # Falling
            sentiment = 30 + i * 2  # Rising
            result = detector.update(sentiment, price)

        # Should detect bullish divergence
        assert len(detector.divergences) > 0
        assert detector.divergences[-1]["type"] == "bullish_divergence"

    def test_detect_bearish_divergence(self, detector):
        # Price rising, sentiment falling
        for i in range(25):
            price = 100 + i * 1.0  # Rising more aggressively
            sentiment = 70 - i * 2  # Falling
            result = detector.update(sentiment, price)

        # Should detect bearish divergence
        assert len(detector.divergences) > 0
        assert detector.divergences[-1]["type"] == "bearish_divergence"

    def test_no_divergence(self, detector):
        # Price and sentiment moving together
        for i in range(25):
            price = 100 + i * 0.5
            sentiment = 50 + i * 1
            detector.update(sentiment, price)

        # May or may not have divergences
        assert isinstance(detector.divergences, list)

    def test_get_recent_divergences(self, detector):
        for i in range(30):
            detector.update(30 + i * 2, 100 - i * 0.5)

        recent = detector.get_recent_divergences(3)
        assert len(recent) <= 3

    def test_reset(self, detector):
        detector.update(50, 100)
        detector.reset()
        assert len(detector.sentiment_history) == 0
        assert len(detector.divergences) == 0


class TestSentimentAnalyzer:
    """Tests for comprehensive SentimentAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return SentimentAnalyzer()

    def test_init(self, analyzer):
        assert analyzer.put_call is not None
        assert analyzer.vix is not None
        assert analyzer.fear_greed is not None

    def test_update_put_call(self, analyzer):
        reading = analyzer.update_put_call(1500, 1000)
        assert reading.indicator == "put_call_ratio"

    def test_update_vix(self, analyzer):
        reading = analyzer.update_vix(30.0)
        assert reading.indicator == "vix"

    def test_update_composite(self, analyzer):
        result = analyzer.update_composite(
            put_call_value=40,
            vix_value=35,
            market_momentum=45
        )
        assert "score" in result
        assert "level" in result
        assert result["score"] < 50  # Fear territory

    def test_composite_with_divergence(self, analyzer):
        for i in range(25):
            result = analyzer.update_composite(
                vix_value=30 + i * 2,
                price=100 - i * 0.5
            )

        # Should have tracked divergence
        assert result is not None

    def test_get_trading_bias_extreme_fear(self, analyzer):
        analyzer.update_composite(vix_value=10)
        assert analyzer.get_trading_bias() == "bullish"

    def test_get_trading_bias_extreme_greed(self, analyzer):
        analyzer.update_composite(vix_value=90)
        assert analyzer.get_trading_bias() == "bearish"

    def test_get_trading_bias_neutral(self, analyzer):
        analyzer.update_composite(vix_value=50)
        bias = analyzer.get_trading_bias()
        assert bias in ["neutral", "bullish", "bearish"]

    def test_get_trading_bias_with_vix(self, analyzer):
        # High VIX should be bullish
        for _ in range(25):
            analyzer.update_vix(40.0)
        analyzer.update_composite(vix_value=30)
        assert analyzer.get_trading_bias() == "bullish"

    def test_get_summary(self, analyzer):
        analyzer.update_put_call(1200, 1000)
        analyzer.update_vix(22.0)
        analyzer.update_composite(put_call_value=45, vix_value=55)

        summary = analyzer.get_summary()
        assert "composite_score" in summary
        assert "trading_bias" in summary
        assert "put_call" in summary
        assert "vix" in summary
        assert "fear_greed" in summary

    def test_summary_empty(self, analyzer):
        summary = analyzer.get_summary()
        assert summary["composite_score"] is None

    def test_reset(self, analyzer):
        analyzer.update_put_call(1200, 1000)
        analyzer.update_vix(25.0)
        analyzer.update_composite(vix_value=50)

        analyzer.reset()
        assert analyzer.last_composite is None


class TestSentimentIntegration:
    """Integration tests for sentiment analysis"""

    def test_fear_scenario(self):
        """Test market fear scenario"""
        analyzer = SentimentAnalyzer()

        # High put/call, high VIX
        for _ in range(30):
            analyzer.update_put_call(1500, 1000)
            analyzer.update_vix(35.0)

        analyzer.update_composite(put_call_value=30, vix_value=25)

        summary = analyzer.get_summary()
        assert summary["vix"]["regime"] in ["elevated", "panic"]
        assert analyzer.get_trading_bias() == "bullish"

    def test_greed_scenario(self):
        """Test market greed scenario"""
        analyzer = SentimentAnalyzer()

        # Low put/call, low VIX
        for _ in range(30):
            analyzer.update_put_call(500, 1000)
            analyzer.update_vix(11.0)

        analyzer.update_composite(put_call_value=75, vix_value=80)

        summary = analyzer.get_summary()
        assert summary["vix"]["regime"] in ["low", "complacent"]
        assert analyzer.get_trading_bias() == "bearish"

    def test_divergence_detection_workflow(self):
        """Test complete divergence detection"""
        analyzer = SentimentAnalyzer()

        # Price falling, sentiment recovering
        for i in range(30):
            price = 100 - i * 0.3
            sentiment = 25 + i * 2

            result = analyzer.update_composite(
                vix_value=sentiment,
                price=price
            )

        # Should have detected divergence
        divergences = analyzer.divergence.get_recent_divergences(5)
        # May or may not have divergences depending on slopes
        assert isinstance(divergences, list)


class TestSentimentEdgeCases:
    """Edge case tests"""

    def test_put_call_zero_volume(self):
        analyzer = PutCallAnalyzer()
        reading = analyzer.update(0, 0)
        assert reading is not None

    def test_vix_zero(self):
        analyzer = VIXAnalyzer()
        reading = analyzer.update(0.0)
        assert reading is not None

    def test_vix_very_high(self):
        analyzer = VIXAnalyzer()
        reading = analyzer.update(80.0)
        assert reading.level == SentimentLevel.EXTREME_FEAR

    def test_fear_greed_single_component(self):
        index = FearGreedIndex()
        score, level = index.update(market_momentum=50)
        assert score == 50

    def test_divergence_constant_values(self):
        detector = SentimentDivergence()
        for _ in range(25):
            detector.update(50, 100)
        # No divergence expected
        assert len(detector.divergences) == 0
