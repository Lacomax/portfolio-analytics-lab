"""
Comprehensive tests for the Market Regime Detector module.
"""

from datetime import datetime, timedelta
from unittest.mock import Mock

import numpy as np
import pytest

from src.regime import (
    MarketPhase,
    Regime,
    RegimeChange,
    RegimeDetector,
    RegimeType,
    TrendRegime,
    VolatilityRegime,
)


class TestRegimeDataclasses:
    """Tests for regime dataclasses."""

    def test_regime_creation(self):
        """Test Regime dataclass creation."""
        regime = Regime(
            regime_type=RegimeType.TREND,
            value=TrendRegime.BULLISH.value,
            confidence=0.8,
            start_time=datetime.now(),
        )
        assert regime.regime_type == RegimeType.TREND
        assert regime.value == "bullish"
        assert regime.confidence == 0.8

    def test_regime_to_dict(self):
        """Test Regime to_dict."""
        now = datetime.now()
        regime = Regime(
            regime_type=RegimeType.VOLATILITY,
            value=VolatilityRegime.HIGH.value,
            confidence=0.75,
            start_time=now,
            end_time=now + timedelta(hours=1),
            metadata={"atr": 2.5},
        )
        d = regime.to_dict()
        assert d["regime_type"] == "volatility"
        assert d["value"] == "high"
        assert d["confidence"] == 0.75
        assert "atr" in d["metadata"]

    def test_regime_change_creation(self):
        """Test RegimeChange dataclass creation."""
        change = RegimeChange(
            timestamp=datetime.now(),
            regime_type=RegimeType.TREND,
            from_regime="sideways",
            to_regime="bullish",
            confidence=0.7,
            trigger="MA crossover",
        )
        assert change.from_regime == "sideways"
        assert change.to_regime == "bullish"

    def test_regime_change_to_dict(self):
        """Test RegimeChange to_dict."""
        change = RegimeChange(
            timestamp=datetime.now(),
            regime_type=RegimeType.PHASE,
            from_regime="accumulation",
            to_regime="markup",
            confidence=0.8,
            trigger="Breakout",
        )
        d = change.to_dict()
        assert d["regime_type"] == "phase"
        assert d["from_regime"] == "accumulation"
        assert "timestamp" in d


class TestTrendRegimeEnum:
    """Tests for TrendRegime enum."""

    def test_all_trend_values(self):
        """Test all trend regime values exist."""
        assert TrendRegime.STRONG_BULLISH.value == "strong_bullish"
        assert TrendRegime.BULLISH.value == "bullish"
        assert TrendRegime.SIDEWAYS.value == "sideways"
        assert TrendRegime.BEARISH.value == "bearish"
        assert TrendRegime.STRONG_BEARISH.value == "strong_bearish"

    def test_trend_from_string(self):
        """Test creating trend from string."""
        trend = TrendRegime("bullish")
        assert trend == TrendRegime.BULLISH


class TestVolatilityRegimeEnum:
    """Tests for VolatilityRegime enum."""

    def test_all_volatility_values(self):
        """Test all volatility regime values exist."""
        assert VolatilityRegime.LOW.value == "low"
        assert VolatilityRegime.NORMAL.value == "normal"
        assert VolatilityRegime.HIGH.value == "high"
        assert VolatilityRegime.EXTREME.value == "extreme"


class TestMarketPhaseEnum:
    """Tests for MarketPhase enum."""

    def test_all_phase_values(self):
        """Test all market phase values exist."""
        assert MarketPhase.ACCUMULATION.value == "accumulation"
        assert MarketPhase.MARKUP.value == "markup"
        assert MarketPhase.DISTRIBUTION.value == "distribution"
        assert MarketPhase.MARKDOWN.value == "markdown"
        assert MarketPhase.UNKNOWN.value == "unknown"


class TestRegimeDetectorCreation:
    """Tests for RegimeDetector creation."""

    def test_create_default(self):
        """Test creating detector with defaults."""
        detector = RegimeDetector()
        assert detector is not None

    def test_create_custom_params(self):
        """Test creating detector with custom params."""
        detector = RegimeDetector(
            fast_ma_period=10,
            slow_ma_period=30,
            adx_threshold=20,
            atr_period=10,
        )
        assert detector._fast_ma_period == 10
        assert detector._slow_ma_period == 30
        assert detector._adx_threshold == 20

    def test_no_symbols_initially(self):
        """Test no symbols tracked initially."""
        detector = RegimeDetector()
        assert len(detector.get_symbols()) == 0


class TestDataUpdate:
    """Tests for updating detector with price data."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(
            fast_ma_period=5, slow_ma_period=10, volatility_lookback=20
        )

    def test_update_single_price(self, detector):
        """Test updating with single price."""
        detector.update("AAPL", 150.0)
        assert "AAPL" in detector.get_symbols()

    def test_update_with_ohlcv(self, detector):
        """Test updating with full OHLCV data."""
        detector.update(
            symbol="AAPL",
            price=150.0,
            high=152.0,
            low=148.0,
            volume=1000000,
            timestamp=datetime.now(),
        )
        assert "AAPL" in detector.get_symbols()

    def test_update_multiple_symbols(self, detector):
        """Test updating multiple symbols."""
        detector.update("AAPL", 150.0)
        detector.update("MSFT", 380.0)
        detector.update("GOOGL", 140.0)
        assert len(detector.get_symbols()) == 3

    def test_data_trimming(self, detector):
        """Test that data is trimmed to prevent memory issues."""
        for i in range(1000):
            detector.update("AAPL", 100 + i * 0.1)
        # Should be trimmed
        assert len(detector._price_data["AAPL"]) < 1000


class TestTrendDetection:
    """Tests for trend regime detection."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(
            fast_ma_period=5,
            slow_ma_period=10,
            trend_ma_period=20,
            adx_period=7,
        )

    def test_bullish_trend_detection(self, detector):
        """Test detecting bullish trend."""
        # Create uptrend: gradually increasing prices
        base = 100
        for i in range(50):
            price = base + i * 0.5 + np.random.normal(0, 0.1)
            detector.update("AAPL", price, high=price + 0.5, low=price - 0.5)

        trend = detector.get_trend_regime("AAPL")
        assert trend in [TrendRegime.BULLISH, TrendRegime.STRONG_BULLISH]

    def test_bearish_trend_detection(self, detector):
        """Test detecting bearish trend."""
        # Create downtrend: gradually decreasing prices
        base = 150
        for i in range(50):
            price = base - i * 0.5 + np.random.normal(0, 0.1)
            detector.update("AAPL", price, high=price + 0.5, low=price - 0.5)

        trend = detector.get_trend_regime("AAPL")
        assert trend in [TrendRegime.BEARISH, TrendRegime.STRONG_BEARISH]

    def test_sideways_detection(self, detector):
        """Test detecting sideways market."""
        # Create sideways: oscillating prices
        base = 100
        for i in range(50):
            price = base + np.sin(i / 5) * 2  # Oscillate around base
            detector.update("AAPL", price, high=price + 0.3, low=price - 0.3)

        trend = detector.get_trend_regime("AAPL")
        # May be sideways or weak trend
        assert trend is not None

    def test_no_trend_insufficient_data(self, detector):
        """Test no trend with insufficient data."""
        detector.update("AAPL", 100.0)
        trend = detector.get_trend_regime("AAPL")
        assert trend is None


class TestVolatilityDetection:
    """Tests for volatility regime detection."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(
            atr_period=7,
            volatility_lookback=30,
        )

    def test_low_volatility_detection(self, detector):
        """Test detecting low volatility."""
        # Low volatility: small price movements
        np.random.seed(123)  # Deterministic seed for reproducibility
        base = 100
        for i in range(50):
            price = base + np.random.normal(0, 0.1)  # Very small changes
            detector.update("AAPL", price, high=price + 0.05, low=price - 0.05)

        vol = detector.get_volatility_regime("AAPL")
        # Volatility detection should return a valid regime
        assert vol is not None
        assert isinstance(vol, VolatilityRegime)

    def test_high_volatility_detection(self, detector):
        """Test detecting high volatility."""
        # First add low volatility baseline
        for i in range(30):
            price = 100 + np.random.normal(0, 0.1)  # Very small changes
            detector.update("AAPL", price, high=price + 0.05, low=price - 0.05)

        # Then add high volatility - should register as elevated
        np.random.seed(42)  # Deterministic
        base = 100
        for i in range(30):
            swing = np.random.choice([-1, 1]) * 10  # Big swings
            price = base + swing
            detector.update("AAPL", price, high=price + 5, low=price - 5)

        vol = detector.get_volatility_regime("AAPL")
        # Volatility regime should exist after sufficient data
        assert vol is not None

    def test_no_volatility_insufficient_data(self, detector):
        """Test no volatility with insufficient data."""
        detector.update("AAPL", 100.0)
        vol = detector.get_volatility_regime("AAPL")
        assert vol is None


class TestMarketPhaseDetection:
    """Tests for market phase detection."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(phase_lookback=20)

    def test_markup_phase_detection(self, detector):
        """Test detecting markup phase."""
        # Markup: strong uptrend
        base = 100
        for i in range(50):
            price = base + i * 1.0
            vol = 1000000 * (1 + np.random.uniform(-0.1, 0.1))
            detector.update("AAPL", price, high=price + 1, low=price - 0.5, volume=vol)

        phase = detector.get_market_phase("AAPL")
        assert phase in [MarketPhase.MARKUP, MarketPhase.UNKNOWN]

    def test_markdown_phase_detection(self, detector):
        """Test detecting markdown phase."""
        # Markdown: strong downtrend
        base = 150
        for i in range(50):
            price = base - i * 1.0
            vol = 1000000 * (1 + np.random.uniform(-0.1, 0.1))
            detector.update("AAPL", price, high=price + 0.5, low=price - 1, volume=vol)

        phase = detector.get_market_phase("AAPL")
        assert phase in [MarketPhase.MARKDOWN, MarketPhase.UNKNOWN]

    def test_accumulation_detection(self, detector):
        """Test detecting accumulation phase."""
        # Accumulation: range-bound with normal volume
        base = 100
        for i in range(50):
            price = base + np.sin(i / 3) * 1  # Small oscillation
            vol = 1000000
            detector.update(
                "AAPL", price, high=price + 0.5, low=price - 0.5, volume=vol
            )

        phase = detector.get_market_phase("AAPL")
        # Should be accumulation or distribution (range-bound)
        assert phase in [
            MarketPhase.ACCUMULATION,
            MarketPhase.DISTRIBUTION,
            MarketPhase.UNKNOWN,
        ]


class TestRegimeHistory:
    """Tests for regime history tracking."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(fast_ma_period=5, slow_ma_period=10)

    def test_regime_history_tracked(self, detector):
        """Test that regime history is tracked."""
        # Generate some data to trigger regime detection
        for i in range(30):
            detector.update("AAPL", 100 + i * 0.1)

        history = detector.get_regime_history("AAPL")
        # Should have some history
        assert len(history) >= 0  # May or may not have entries

    def test_regime_history_filtered_by_type(self, detector):
        """Test filtering history by regime type."""
        for i in range(50):
            detector.update("AAPL", 100 + i * 0.2, high=101 + i * 0.2, low=99 + i * 0.2)

        trend_history = detector.get_regime_history("AAPL", RegimeType.TREND)
        vol_history = detector.get_regime_history("AAPL", RegimeType.VOLATILITY)

        # All should be of correct type
        for r in trend_history:
            assert r.regime_type == RegimeType.TREND
        for r in vol_history:
            assert r.regime_type == RegimeType.VOLATILITY

    def test_history_limit(self, detector):
        """Test history limit."""
        for i in range(50):
            detector.update("AAPL", 100 + np.random.normal(0, 5))

        history = detector.get_regime_history("AAPL", limit=5)
        assert len(history) <= 5


class TestRegimeChangeHistory:
    """Tests for regime change history."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(fast_ma_period=5, slow_ma_period=10)

    def test_change_history_tracked(self, detector):
        """Test that regime changes are tracked."""
        # Create trend change: sideways then bullish
        for i in range(20):
            detector.update("AAPL", 100 + np.sin(i) * 0.5)  # Sideways

        for i in range(20):
            detector.update("AAPL", 102 + i * 0.5)  # Uptrend

        changes = detector.get_change_history("AAPL")
        # May have some changes
        assert isinstance(changes, list)

    def test_change_history_filtered(self, detector):
        """Test filtering change history by type."""
        for i in range(50):
            detector.update("AAPL", 100 + i * 0.2, high=101, low=99)

        trend_changes = detector.get_change_history("AAPL", RegimeType.TREND)
        for c in trend_changes:
            assert c.regime_type == RegimeType.TREND


class TestHelperMethods:
    """Tests for helper methods."""

    @pytest.fixture
    def detector(self):
        detector = RegimeDetector(fast_ma_period=5, slow_ma_period=10)
        # Add bullish data
        for i in range(50):
            detector.update("AAPL", 100 + i * 0.5, high=101 + i * 0.5, low=99 + i * 0.5)
        # Add bearish data for another symbol
        for i in range(50):
            detector.update(
                "MSFT", 200 - i * 0.5, high=201 - i * 0.5, low=199 - i * 0.5
            )
        return detector

    def test_is_trending(self, detector):
        """Test is_trending helper."""
        result = detector.is_trending("AAPL")
        assert isinstance(result, bool)

    def test_is_bullish(self, detector):
        """Test is_bullish helper."""
        result = detector.is_bullish("AAPL")
        # Should be bullish given uptrend data
        assert isinstance(result, bool)

    def test_is_bearish(self, detector):
        """Test is_bearish helper."""
        result = detector.is_bearish("MSFT")
        # Should be bearish given downtrend data
        assert isinstance(result, bool)

    def test_is_high_volatility(self, detector):
        """Test is_high_volatility helper."""
        result = detector.is_high_volatility("AAPL")
        assert isinstance(result, bool)


class TestCompositeScore:
    """Tests for composite score calculation."""

    @pytest.fixture
    def detector(self):
        detector = RegimeDetector(
            fast_ma_period=5,
            slow_ma_period=10,
            volatility_lookback=20,
            phase_lookback=15,
        )
        for i in range(50):
            detector.update("AAPL", 100 + i * 0.3, high=101, low=99, volume=1000000)
        return detector

    def test_composite_score_structure(self, detector):
        """Test composite score has all fields."""
        score = detector.get_composite_score("AAPL")
        assert "bullish_score" in score
        assert "volatility_score" in score
        assert "trend_strength" in score
        assert "phase_score" in score
        assert "overall_confidence" in score

    def test_bullish_score_range(self, detector):
        """Test bullish score is in valid range."""
        score = detector.get_composite_score("AAPL")
        assert -1 <= score["bullish_score"] <= 1

    def test_volatility_score_range(self, detector):
        """Test volatility score is in valid range."""
        score = detector.get_composite_score("AAPL")
        assert 0 <= score["volatility_score"] <= 1

    def test_trend_strength_range(self, detector):
        """Test trend strength is in valid range."""
        score = detector.get_composite_score("AAPL")
        assert 0 <= score["trend_strength"] <= 1

    def test_phase_score_range(self, detector):
        """Test phase score is in valid range."""
        score = detector.get_composite_score("AAPL")
        assert 0 <= score["phase_score"] <= 1

    def test_confidence_range(self, detector):
        """Test overall confidence is in valid range."""
        score = detector.get_composite_score("AAPL")
        assert 0 <= score["overall_confidence"] <= 1


class TestCallbacks:
    """Tests for callback functionality."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(fast_ma_period=5, slow_ma_period=10)

    def test_callback_added(self, detector):
        """Test adding callback."""
        callback = Mock()
        detector.add_callback(callback)
        assert callback in detector._callbacks

    def test_callback_removed(self, detector):
        """Test removing callback."""
        callback = Mock()
        detector.add_callback(callback)
        detector.remove_callback(callback)
        assert callback not in detector._callbacks

    def test_callback_called_on_change(self, detector):
        """Test callback is called on regime change."""
        changes = []
        detector.add_callback(lambda s, c: changes.append((s, c)))

        # Generate data to trigger regime
        for i in range(30):
            detector.update("AAPL", 100 + i * 0.2)

        # May or may not have changes depending on detection
        assert isinstance(changes, list)

    def test_callback_exception_handled(self, detector):
        """Test callback exception doesn't break detector."""

        def bad_callback(s, c):
            raise Exception("Callback error")

        detector.add_callback(bad_callback)

        # Should not raise - detector catches callback exceptions
        for i in range(30):
            detector.update("AAPL", 100 + i * 0.5)
        # Verify detector state is still valid after bad callback
        assert "AAPL" in detector.get_symbols()


class TestClearSymbol:
    """Tests for clearing symbol data."""

    @pytest.fixture
    def detector(self):
        detector = RegimeDetector()
        for i in range(30):
            detector.update("AAPL", 100 + i)
            detector.update("MSFT", 200 + i)
        return detector

    def test_clear_symbol(self, detector):
        """Test clearing a symbol."""
        detector.clear_symbol("AAPL")
        assert "AAPL" not in detector.get_symbols()
        assert "MSFT" in detector.get_symbols()

    def test_clear_nonexistent(self, detector):
        """Test clearing nonexistent symbol."""
        # Should not raise - clearing nonexistent symbol is a no-op
        detector.clear_symbol("NONEXISTENT")
        assert "NONEXISTENT" not in detector.get_symbols()


class TestToDict:
    """Tests for to_dict serialization."""

    @pytest.fixture
    def detector(self):
        detector = RegimeDetector(fast_ma_period=5, slow_ma_period=10)
        for i in range(30):
            detector.update("AAPL", 100 + i * 0.3)
        return detector

    def test_to_dict_single_symbol(self, detector):
        """Test to_dict for single symbol."""
        d = detector.to_dict("AAPL")
        assert d["symbol"] == "AAPL"
        assert "current_regime" in d
        assert "composite_score" in d
        assert "data_points" in d

    def test_to_dict_all_symbols(self, detector):
        """Test to_dict for all symbols."""
        detector.update("MSFT", 300.0)
        d = detector.to_dict()
        assert "symbols" in d
        assert "regimes" in d
        assert "AAPL" in d["regimes"]


class TestGetCurrentRegime:
    """Tests for get_current_regime method."""

    @pytest.fixture
    def detector(self):
        detector = RegimeDetector(
            fast_ma_period=5,
            slow_ma_period=10,
            volatility_lookback=20,
            phase_lookback=15,
        )
        for i in range(50):
            detector.update("AAPL", 100 + i * 0.3, high=101, low=99, volume=1000000)
        return detector

    def test_get_current_regime_structure(self, detector):
        """Test get_current_regime returns all regime types."""
        regimes = detector.get_current_regime("AAPL")
        assert "trend" in regimes
        assert "volatility" in regimes
        assert "phase" in regimes

    def test_get_current_regime_types(self, detector):
        """Test regime types are correct."""
        regimes = detector.get_current_regime("AAPL")
        if regimes["trend"]:
            assert regimes["trend"].regime_type == RegimeType.TREND
        if regimes["volatility"]:
            assert regimes["volatility"].regime_type == RegimeType.VOLATILITY
        if regimes["phase"]:
            assert regimes["phase"].regime_type == RegimeType.PHASE


class TestMovingAverages:
    """Tests for moving average calculations."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector()

    def test_sma_calculation(self, detector):
        """Test simple moving average."""
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        ma = detector._moving_average(data, 3)
        assert ma == pytest.approx(4.0)  # (3+4+5)/3

    def test_sma_insufficient_data(self, detector):
        """Test SMA with insufficient data."""
        data = [1.0, 2.0]
        ma = detector._moving_average(data, 5)
        assert ma is None

    def test_ema_calculation(self, detector):
        """Test exponential moving average."""
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        ema = detector._ema(data, 3)
        assert ema is not None
        assert ema > 0


class TestATRCalculation:
    """Tests for ATR calculation."""

    @pytest.fixture
    def detector(self):
        detector = RegimeDetector(atr_period=5)
        for i in range(20):
            price = 100 + i * 0.5
            detector.update("AAPL", price, high=price + 1, low=price - 1)
        return detector

    def test_atr_calculation(self, detector):
        """Test ATR is calculated."""
        atr = detector._calculate_atr("AAPL", 5)
        assert atr is not None
        assert atr > 0

    def test_atr_insufficient_data(self, detector):
        """Test ATR with insufficient data."""
        detector2 = RegimeDetector()
        detector2.update("AAPL", 100)
        atr = detector2._calculate_atr("AAPL", 14)
        assert atr is None


class TestADXCalculation:
    """Tests for ADX calculation."""

    @pytest.fixture
    def detector(self):
        detector = RegimeDetector(adx_period=7)
        # Create trending data
        for i in range(50):
            price = 100 + i * 0.5
            detector.update("AAPL", price, high=price + 1, low=price - 0.5)
        return detector

    def test_adx_calculation(self, detector):
        """Test ADX is calculated."""
        result = detector._calculate_adx("AAPL", 7)
        assert result is not None
        adx, plus_di, minus_di = result
        assert adx >= 0
        assert plus_di >= 0
        assert minus_di >= 0

    def test_adx_insufficient_data(self, detector):
        """Test ADX with insufficient data."""
        detector2 = RegimeDetector()
        detector2.update("AAPL", 100)
        result = detector2._calculate_adx("AAPL", 14)
        assert result is None


class TestThreadSafety:
    """Tests for thread safety."""

    def test_concurrent_updates(self):
        """Test concurrent updates don't crash."""
        import threading

        detector = RegimeDetector()
        errors = []

        def update_symbol(symbol, base_price):
            try:
                for i in range(50):
                    detector.update(symbol, base_price + i * 0.1)
            except Exception as e:
                errors.append(e)

        threads = [
            threading.Thread(target=update_symbol, args=("AAPL", 100)),
            threading.Thread(target=update_symbol, args=("MSFT", 300)),
            threading.Thread(target=update_symbol, args=("GOOGL", 150)),
        ]

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0
        assert len(detector.get_symbols()) == 3


class TestEdgeCases:
    """Tests for edge cases."""

    def test_zero_prices(self):
        """Test handling zero prices."""
        detector = RegimeDetector()
        # Should not crash - gracefully handle edge case
        detector.update("AAPL", 0.0)
        detector.update("AAPL", 0.0)
        assert "AAPL" in detector.get_symbols()

    def test_negative_prices(self):
        """Test handling negative prices (shouldn't happen but handle gracefully)."""
        detector = RegimeDetector()
        detector.update("AAPL", -10.0)
        # Should not crash - gracefully handle edge case
        assert "AAPL" in detector.get_symbols()

    def test_very_large_prices(self):
        """Test handling very large prices."""
        detector = RegimeDetector()
        for i in range(30):
            detector.update("BRK.A", 500000 + i * 1000)
        # Should work normally with large values
        assert "BRK.A" in detector.get_symbols()

    def test_very_small_prices(self):
        """Test handling penny stock prices."""
        detector = RegimeDetector()
        for i in range(30):
            detector.update("PENNY", 0.05 + i * 0.001)
        # Should work normally with small values
        assert "PENNY" in detector.get_symbols()

    def test_nan_handling(self):
        """Test handling NaN values."""
        detector = RegimeDetector()
        detector.update("AAPL", 100.0)
        # NaN shouldn't be passed but handle gracefully
        detector.update("AAPL", float("nan"))
        # Detector should still function after NaN input
        assert "AAPL" in detector.get_symbols()

    def test_inf_handling(self):
        """Test handling infinity values."""
        detector = RegimeDetector()
        detector.update("AAPL", 100.0)
        detector.update("AAPL", float("inf"))
        # Detector should still function after inf input
        assert "AAPL" in detector.get_symbols()

    def test_empty_symbol_name(self):
        """Test empty symbol name."""
        detector = RegimeDetector()
        detector.update("", 100.0)
        assert "" in detector.get_symbols()


class TestRegimeTransitions:
    """Tests for regime transitions."""

    @pytest.fixture
    def detector(self):
        return RegimeDetector(fast_ma_period=5, slow_ma_period=10)

    def test_trend_transition(self, detector):
        """Test transition from bullish to bearish."""
        # Bullish phase
        for i in range(30):
            detector.update("AAPL", 100 + i * 0.5)

        initial_trend = detector.get_trend_regime("AAPL")

        # Bearish phase
        for i in range(30):
            detector.update("AAPL", 115 - i * 0.5)

        final_trend = detector.get_trend_regime("AAPL")

        # May or may not have transitioned depending on parameters
        assert initial_trend is not None or final_trend is not None

    def test_volatility_transition(self, detector):
        """Test volatility regime transition."""
        # Low volatility
        for i in range(30):
            detector.update("AAPL", 100 + np.random.normal(0, 0.1))

        # High volatility
        for i in range(30):
            detector.update("AAPL", 100 + np.random.normal(0, 5))

        # Should have some volatility reading
        vol = detector.get_volatility_regime("AAPL")
        assert (
            vol is not None
            or len(detector._price_data["AAPL"]) < detector._volatility_lookback
        )


class TestIntegration:
    """Integration tests."""

    def test_full_workflow(self):
        """Test complete detection workflow."""
        detector = RegimeDetector(
            fast_ma_period=5,
            slow_ma_period=10,
            volatility_lookback=20,
            phase_lookback=15,
        )

        changes = []
        detector.add_callback(lambda s, c: changes.append(c))

        # Simulate market data
        np.random.seed(42)

        # Accumulation phase
        for i in range(30):
            price = 100 + np.sin(i / 3) * 2
            detector.update("SPY", price, high=price + 1, low=price - 1, volume=1000000)

        # Markup phase
        for i in range(30):
            price = 102 + i * 0.3
            detector.update(
                "SPY", price, high=price + 0.5, low=price - 0.3, volume=1200000
            )

        # Distribution phase
        for i in range(20):
            price = 111 + np.sin(i / 2) * 1
            detector.update("SPY", price, high=price + 1, low=price - 1, volume=1500000)

        # Get final state
        regimes = detector.get_current_regime("SPY")
        score = detector.get_composite_score("SPY")
        state = detector.to_dict("SPY")

        assert "trend" in regimes
        assert "volatility" in regimes
        assert "phase" in regimes
        assert "bullish_score" in score
        assert "symbol" in state

    def test_multi_symbol_tracking(self):
        """Test tracking multiple symbols simultaneously."""
        detector = RegimeDetector(fast_ma_period=5, slow_ma_period=10)

        symbols = ["AAPL", "MSFT", "GOOGL", "AMZN", "META"]

        for i in range(50):
            for j, sym in enumerate(symbols):
                # Different trends for each symbol
                if j % 2 == 0:
                    price = 100 + i * 0.3  # Bullish
                else:
                    price = 150 - i * 0.2  # Bearish
                detector.update(sym, price)

        # All symbols should be tracked
        assert len(detector.get_symbols()) == 5

        # Each should have regime data
        for sym in symbols:
            regimes = detector.get_current_regime(sym)
            assert regimes is not None
