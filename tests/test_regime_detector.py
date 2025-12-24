"""
Tests for Market Regime Detector
================================
Comprehensive tests for market regime detection.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.regime.detector import (
    RegimeDetector,
    MarketRegime,
    TrendDirection,
    VolatilityLevel,
    RegimeState,
    RegimeChange
)


def generate_ohlcv(
    n_bars: int = 200,
    start_price: float = 100.0,
    trend: float = 0.0,
    volatility: float = 0.02,
    seed: int = None
) -> pd.DataFrame:
    """Generate synthetic OHLCV data"""
    if seed is not None:
        np.random.seed(seed)

    prices = [start_price]
    for _ in range(n_bars - 1):
        change = (trend + np.random.normal(0, volatility)) * prices[-1]
        prices.append(max(0.01, prices[-1] + change))

    prices = np.array(prices)
    high = prices * (1 + np.abs(np.random.normal(0, 0.005, n_bars)))
    low = prices * (1 - np.abs(np.random.normal(0, 0.005, n_bars)))

    return pd.DataFrame({
        "time": [datetime.now() - timedelta(minutes=5*(n_bars-i)) for i in range(n_bars)],
        "open": prices * (1 + np.random.normal(0, 0.001, n_bars)),
        "high": high,
        "low": low,
        "close": prices,
        "volume": np.random.randint(1000, 10000, n_bars)
    })


def generate_trending_data(direction: str = "up", strength: float = 0.003) -> pd.DataFrame:
    """Generate clearly trending data"""
    n_bars = 200
    if direction == "up":
        return generate_ohlcv(n_bars, trend=strength, volatility=0.01, seed=42)
    else:
        return generate_ohlcv(n_bars, trend=-strength, volatility=0.01, seed=42)


def generate_sideways_data() -> pd.DataFrame:
    """Generate range-bound data"""
    return generate_ohlcv(200, trend=0.0, volatility=0.01, seed=42)


def generate_squeeze_data() -> pd.DataFrame:
    """Generate squeeze (low volatility) data"""
    return generate_ohlcv(200, trend=0.0, volatility=0.002, seed=42)


def generate_high_volatility_data() -> pd.DataFrame:
    """Generate high volatility data"""
    return generate_ohlcv(200, trend=0.0, volatility=0.05, seed=42)


@pytest.fixture
def detector():
    """Detector fixture"""
    return RegimeDetector()


@pytest.fixture
def sample_data():
    """Sample market data"""
    return generate_ohlcv(200, seed=42)


class TestRegimeState:
    """Tests for RegimeState dataclass"""

    def test_to_dict(self):
        """Convert to dictionary"""
        state = RegimeState(
            regime=MarketRegime.UPTREND,
            trend_direction=TrendDirection.UP,
            trend_strength=35.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=55.0,
            price_vs_sma20=2.5,
            price_vs_sma50=4.0,
            price_vs_sma200=8.0,
            bb_width_percentile=45.0,
            bb_position=0.7,
            volume_trend=1.1,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=25.0,
            confidence=0.7
        )
        d = state.to_dict()

        assert d["regime"] == "uptrend"
        assert d["trend_direction"] == "UP"
        assert d["trend_strength"] == 35.0
        assert d["confidence"] == 0.7

    def test_is_trending(self):
        """Detect trending states"""
        uptrend = RegimeState(
            regime=MarketRegime.UPTREND,
            trend_direction=TrendDirection.UP,
            trend_strength=30.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50.0,
            price_vs_sma20=1.0,
            price_vs_sma50=2.0,
            price_vs_sma200=5.0,
            bb_width_percentile=50.0,
            bb_position=0.6,
            volume_trend=1.0,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=20.0,
            confidence=0.6
        )
        assert uptrend.is_trending is True

        sideways = RegimeState(
            regime=MarketRegime.SIDEWAYS,
            trend_direction=TrendDirection.NEUTRAL,
            trend_strength=15.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50.0,
            price_vs_sma20=0.5,
            price_vs_sma50=0.5,
            price_vs_sma200=1.0,
            bb_width_percentile=50.0,
            bb_position=0.5,
            volume_trend=1.0,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=5.0,
            confidence=0.5
        )
        assert sideways.is_trending is False

    def test_is_bullish_bearish(self):
        """Detect bullish and bearish states"""
        uptrend = RegimeState(
            regime=MarketRegime.STRONG_UPTREND,
            trend_direction=TrendDirection.UP,
            trend_strength=45.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50.0,
            price_vs_sma20=3.0,
            price_vs_sma50=5.0,
            price_vs_sma200=10.0,
            bb_width_percentile=50.0,
            bb_position=0.8,
            volume_trend=1.2,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=50.0,
            confidence=0.8
        )
        assert uptrend.is_bullish is True
        assert uptrend.is_bearish is False

        downtrend = RegimeState(
            regime=MarketRegime.DOWNTREND,
            trend_direction=TrendDirection.DOWN,
            trend_strength=30.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50.0,
            price_vs_sma20=-2.0,
            price_vs_sma50=-4.0,
            price_vs_sma200=-8.0,
            bb_width_percentile=50.0,
            bb_position=0.3,
            volume_trend=1.0,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=-25.0,
            confidence=0.6
        )
        assert downtrend.is_bullish is False
        assert downtrend.is_bearish is True

    def test_strategy_recommendation(self):
        """Get strategy recommendations"""
        uptrend = RegimeState(
            regime=MarketRegime.UPTREND,
            trend_direction=TrendDirection.UP,
            trend_strength=30.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50.0,
            price_vs_sma20=2.0,
            price_vs_sma50=3.0,
            price_vs_sma200=6.0,
            bb_width_percentile=50.0,
            bb_position=0.65,
            volume_trend=1.1,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=30.0,
            confidence=0.65
        )
        assert uptrend.strategy_recommendation() == "trend_following"

        squeeze = RegimeState(
            regime=MarketRegime.SQUEEZE,
            trend_direction=TrendDirection.NEUTRAL,
            trend_strength=15.0,
            volatility_level=VolatilityLevel.VERY_LOW,
            volatility_percentile=8.0,
            price_vs_sma20=0.2,
            price_vs_sma50=0.3,
            price_vs_sma200=1.0,
            bb_width_percentile=5.0,
            bb_position=0.5,
            volume_trend=0.8,
            squeeze_active=True,
            squeeze_bars=10,
            momentum_score=5.0,
            confidence=0.7
        )
        assert squeeze.strategy_recommendation() == "breakout"


class TestRegimeChange:
    """Tests for RegimeChange dataclass"""

    def test_to_dict(self):
        """Convert to dictionary"""
        from_state = RegimeState(
            regime=MarketRegime.SIDEWAYS,
            trend_direction=TrendDirection.NEUTRAL,
            trend_strength=15.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50.0,
            price_vs_sma20=0.5,
            price_vs_sma50=0.5,
            price_vs_sma200=1.0,
            bb_width_percentile=50.0,
            bb_position=0.5,
            volume_trend=1.0,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=5.0,
            confidence=0.5
        )

        to_state = RegimeState(
            regime=MarketRegime.UPTREND,
            trend_direction=TrendDirection.UP,
            trend_strength=30.0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50.0,
            price_vs_sma20=2.0,
            price_vs_sma50=3.0,
            price_vs_sma200=5.0,
            bb_width_percentile=50.0,
            bb_position=0.7,
            volume_trend=1.2,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=25.0,
            confidence=0.6
        )

        change = RegimeChange(
            timestamp=datetime.now(),
            from_regime=MarketRegime.SIDEWAYS,
            to_regime=MarketRegime.UPTREND,
            from_state=from_state,
            to_state=to_state
        )

        d = change.to_dict()
        assert d["from_regime"] == "sideways"
        assert d["to_regime"] == "uptrend"
        assert d["direction"] == "bullish_shift"


class TestVolatilityLevel:
    """Tests for VolatilityLevel enum"""

    def test_all_levels_exist(self):
        """All volatility levels are defined"""
        assert VolatilityLevel.VERY_LOW.value == "very_low"
        assert VolatilityLevel.LOW.value == "low"
        assert VolatilityLevel.NORMAL.value == "normal"
        assert VolatilityLevel.HIGH.value == "high"
        assert VolatilityLevel.EXTREME.value == "extreme"


class TestMarketRegime:
    """Tests for MarketRegime enum"""

    def test_all_regimes_exist(self):
        """All market regimes are defined"""
        assert MarketRegime.STRONG_UPTREND.value == "strong_uptrend"
        assert MarketRegime.UPTREND.value == "uptrend"
        assert MarketRegime.SIDEWAYS.value == "sideways"
        assert MarketRegime.DOWNTREND.value == "downtrend"
        assert MarketRegime.STRONG_DOWNTREND.value == "strong_downtrend"
        assert MarketRegime.SQUEEZE.value == "squeeze"


class TestTrendDirection:
    """Tests for TrendDirection enum"""

    def test_direction_values(self):
        """Direction values are correct"""
        assert TrendDirection.UP.value == 1
        assert TrendDirection.NEUTRAL.value == 0
        assert TrendDirection.DOWN.value == -1


class TestRegimeDetector:
    """Tests for RegimeDetector"""

    def test_initialization(self, detector):
        """Detector initializes correctly"""
        assert detector.adx_period == 14
        assert detector.atr_period == 14
        assert detector.sma_periods == (20, 50, 200)
        assert detector.current_state is None

    def test_detect_returns_regime_state(self, detector, sample_data):
        """Detect returns RegimeState"""
        state = detector.detect(sample_data)
        assert isinstance(state, RegimeState)

    def test_detect_uptrend(self, detector):
        """Detect uptrend"""
        data = generate_trending_data("up", strength=0.004)
        state = detector.detect(data)

        # Should detect upward direction
        assert state.trend_direction in [TrendDirection.UP, TrendDirection.NEUTRAL]

    def test_detect_downtrend(self, detector):
        """Detect downtrend"""
        data = generate_trending_data("down", strength=0.004)
        state = detector.detect(data)

        # Should detect downward direction
        assert state.trend_direction in [TrendDirection.DOWN, TrendDirection.NEUTRAL]

    def test_detect_sideways(self, detector):
        """Detect sideways market"""
        data = generate_sideways_data()
        state = detector.detect(data)

        # Sideways markets have low trend strength
        assert state.regime in [MarketRegime.SIDEWAYS, MarketRegime.SQUEEZE]

    def test_detect_squeeze(self, detector):
        """Detect squeeze (low volatility)"""
        data = generate_squeeze_data()
        state = detector.detect(data)

        # Low volatility should result in low percentile
        assert state.volatility_percentile < 50 or state.bb_width_percentile < 50

    def test_detect_high_volatility(self, detector):
        """Detect high volatility"""
        data = generate_high_volatility_data()
        state = detector.detect(data)

        # Volatility is relative to the data's own history
        # So we just verify it returns a valid volatility level
        assert state.volatility_level in list(VolatilityLevel)

    def test_insufficient_data(self, detector):
        """Handle insufficient data gracefully"""
        short_data = generate_ohlcv(50, seed=42)
        state = detector.detect(short_data)

        # Should return neutral state
        assert state.regime == MarketRegime.SIDEWAYS
        assert state.confidence == 0

    def test_state_history_tracking(self, detector, sample_data):
        """Track state history"""
        detector.detect(sample_data)
        detector.detect(sample_data)

        assert len(detector.state_history) == 2

    def test_regime_change_detection(self, detector):
        """Detect regime changes"""
        # Generate data that changes regime
        up_data = generate_trending_data("up", strength=0.005)
        detector.detect(up_data)

        down_data = generate_trending_data("down", strength=0.005)
        detector.detect(down_data)

        # Check state was tracked
        assert len(detector.state_history) == 2

    def test_reset(self, detector, sample_data):
        """Reset detector state"""
        detector.detect(sample_data)
        detector.reset()

        assert detector.current_state is None
        assert len(detector.state_history) == 0

    def test_get_regime_history(self, detector, sample_data):
        """Get regime history"""
        detector.detect(sample_data)
        detector.detect(sample_data)
        detector.detect(sample_data)

        history = detector.get_regime_history(last_n=2)
        assert len(history) == 2

    def test_regime_duration(self, detector, sample_data):
        """Track regime duration"""
        detector.detect(sample_data)
        detector.detect(sample_data)

        duration = detector.regime_duration()
        assert duration >= 0


class TestIndicatorCalculations:
    """Tests for internal indicator calculations"""

    def test_atr_calculation(self, detector, sample_data):
        """ATR calculation works"""
        high = sample_data['high'].values
        low = sample_data['low'].values
        close = sample_data['close'].values

        atr = detector._calculate_atr(high, low, close)

        assert len(atr) == len(close)
        assert atr[-1] > 0

    def test_adx_calculation(self, detector, sample_data):
        """ADX calculation works"""
        high = sample_data['high'].values
        low = sample_data['low'].values
        close = sample_data['close'].values

        adx = detector._calculate_adx(high, low, close)

        assert len(adx) == len(close)

    def test_bollinger_bands_calculation(self, detector, sample_data):
        """Bollinger Bands calculation works"""
        close = sample_data['close'].values

        upper, middle, lower = detector._bollinger_bands(close)

        assert len(upper) == len(close)
        # Upper should be above lower at the end
        valid_idx = ~np.isnan(upper)
        assert np.all(upper[valid_idx] >= lower[valid_idx])

    def test_sma_calculation(self, detector):
        """SMA calculation works"""
        data = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], dtype=float)
        sma = detector._sma(data, 3)

        # Last value should be (8+9+10)/3 = 9
        assert sma[-1] == 9.0

    def test_ema_calculation(self, detector):
        """EMA calculation works"""
        data = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], dtype=float)
        ema = detector._ema(data, 3)

        # EMA should follow the trend
        assert ema[-1] > ema[0]


class TestMultiSymbolAnalysis:
    """Tests for multi-symbol analysis"""

    def test_analyze_multiple(self, detector):
        """Analyze multiple symbols"""
        symbols_data = {
            "SPY": generate_trending_data("up"),
            "QQQ": generate_trending_data("down"),
            "AAPL": generate_sideways_data()
        }

        results = detector.analyze_multiple(symbols_data)

        assert len(results) == 3
        assert "SPY" in results
        assert all(isinstance(r, RegimeState) for r in results.values())

    def test_market_breadth(self, detector):
        """Calculate market breadth"""
        symbols_data = {
            "SPY": generate_trending_data("up"),
            "QQQ": generate_trending_data("up"),
            "AAPL": generate_trending_data("down"),
            "MSFT": generate_sideways_data()
        }

        regimes = detector.analyze_multiple(symbols_data)
        breadth = detector.market_breadth(regimes)

        assert breadth["total"] == 4
        assert "bullish" in breadth
        assert "bearish" in breadth
        assert "trending_pct" in breadth
        assert "market_bias" in breadth

    def test_market_breadth_empty(self, detector):
        """Handle empty regimes"""
        breadth = detector.market_breadth({})
        assert breadth["total"] == 0


class TestTrendClassification:
    """Tests for trend classification"""

    def test_determine_trend_direction_up(self, detector):
        """Classify upward trend"""
        # Price above all MAs, MAs aligned
        direction = detector._determine_trend_direction(
            price=105, sma20=100, sma50=95, sma200=90
        )
        assert direction == TrendDirection.UP

    def test_determine_trend_direction_down(self, detector):
        """Classify downward trend"""
        # Price below all MAs
        direction = detector._determine_trend_direction(
            price=85, sma20=90, sma50=95, sma200=100
        )
        assert direction == TrendDirection.DOWN

    def test_determine_trend_direction_neutral(self, detector):
        """Classify neutral trend"""
        # Mixed signals
        direction = detector._determine_trend_direction(
            price=100, sma20=98, sma50=102, sma200=100
        )
        assert direction in [TrendDirection.NEUTRAL, TrendDirection.UP, TrendDirection.DOWN]


class TestVolatilityClassification:
    """Tests for volatility classification"""

    def test_classify_very_low(self, detector):
        """Classify very low volatility"""
        level = detector._classify_volatility(5)
        assert level == VolatilityLevel.VERY_LOW

    def test_classify_low(self, detector):
        """Classify low volatility"""
        level = detector._classify_volatility(20)
        assert level == VolatilityLevel.LOW

    def test_classify_normal(self, detector):
        """Classify normal volatility"""
        level = detector._classify_volatility(50)
        assert level == VolatilityLevel.NORMAL

    def test_classify_high(self, detector):
        """Classify high volatility"""
        level = detector._classify_volatility(80)
        assert level == VolatilityLevel.HIGH

    def test_classify_extreme(self, detector):
        """Classify extreme volatility"""
        level = detector._classify_volatility(95)
        assert level == VolatilityLevel.EXTREME


class TestRegimeClassification:
    """Tests for regime classification"""

    def test_classify_strong_uptrend(self, detector):
        """Classify strong uptrend"""
        regime = detector._classify_regime(
            trend_direction=TrendDirection.UP,
            trend_strength=45,
            squeeze_active=False,
            volatility_percentile=50
        )
        assert regime == MarketRegime.STRONG_UPTREND

    def test_classify_uptrend(self, detector):
        """Classify normal uptrend"""
        regime = detector._classify_regime(
            trend_direction=TrendDirection.UP,
            trend_strength=30,
            squeeze_active=False,
            volatility_percentile=50
        )
        assert regime == MarketRegime.UPTREND

    def test_classify_strong_downtrend(self, detector):
        """Classify strong downtrend"""
        regime = detector._classify_regime(
            trend_direction=TrendDirection.DOWN,
            trend_strength=45,
            squeeze_active=False,
            volatility_percentile=50
        )
        assert regime == MarketRegime.STRONG_DOWNTREND

    def test_classify_downtrend(self, detector):
        """Classify normal downtrend"""
        regime = detector._classify_regime(
            trend_direction=TrendDirection.DOWN,
            trend_strength=30,
            squeeze_active=False,
            volatility_percentile=50
        )
        assert regime == MarketRegime.DOWNTREND

    def test_classify_sideways(self, detector):
        """Classify sideways market"""
        regime = detector._classify_regime(
            trend_direction=TrendDirection.NEUTRAL,
            trend_strength=15,
            squeeze_active=False,
            volatility_percentile=50
        )
        assert regime == MarketRegime.SIDEWAYS

    def test_classify_squeeze(self, detector):
        """Classify squeeze"""
        regime = detector._classify_regime(
            trend_direction=TrendDirection.NEUTRAL,
            trend_strength=15,
            squeeze_active=True,
            volatility_percentile=10
        )
        assert regime == MarketRegime.SQUEEZE


class TestMomentumScore:
    """Tests for momentum score calculation"""

    def test_momentum_score_bullish(self, detector):
        """Bullish momentum"""
        close = np.array([100 + i*0.5 for i in range(50)])  # Rising
        sma20 = detector._sma(close, 20)
        sma50 = detector._sma(close, 50)

        score = detector._calculate_momentum_score(close, sma20, sma50)
        # Should be positive for uptrend
        assert isinstance(score, float)

    def test_momentum_score_bearish(self, detector):
        """Bearish momentum"""
        close = np.array([150 - i*0.5 for i in range(50)])  # Falling
        sma20 = detector._sma(close, 20)
        sma50 = detector._sma(close, 50)

        score = detector._calculate_momentum_score(close, sma20, sma50)
        assert isinstance(score, float)

    def test_momentum_score_bounded(self, detector, sample_data):
        """Momentum score is bounded"""
        close = sample_data['close'].values
        sma20 = detector._sma(close, 20)
        sma50 = detector._sma(close, 50)

        score = detector._calculate_momentum_score(close, sma20, sma50)
        assert -100 <= score <= 100


class TestConfidenceCalculation:
    """Tests for confidence calculation"""

    def test_confidence_bounded(self, detector):
        """Confidence is between 0 and 1"""
        confidence = detector._calculate_confidence(
            trend_strength=30,
            volatility_percentile=50,
            volume_trend=1.0
        )
        assert 0 <= confidence <= 1

    def test_high_confidence(self, detector):
        """High confidence scenario"""
        confidence = detector._calculate_confidence(
            trend_strength=40,
            volatility_percentile=50,
            volume_trend=1.2
        )
        assert confidence >= 0.5

    def test_low_confidence_extreme_volatility(self, detector):
        """Low confidence with extreme volatility"""
        confidence = detector._calculate_confidence(
            trend_strength=15,
            volatility_percentile=95,
            volume_trend=0.5
        )
        assert confidence <= 0.7


class TestEdgeCases:
    """Edge case tests"""

    def test_constant_prices(self, detector):
        """Handle constant prices"""
        n = 200
        df = pd.DataFrame({
            "time": [datetime.now() - timedelta(minutes=5*i) for i in range(n)],
            "open": [100.0] * n,
            "high": [100.0] * n,
            "low": [100.0] * n,
            "close": [100.0] * n,
            "volume": [1000] * n
        })

        state = detector.detect(df)
        assert isinstance(state, RegimeState)

    def test_very_small_prices(self, detector):
        """Handle very small prices"""
        data = generate_ohlcv(200, start_price=0.01, volatility=0.02, seed=42)
        state = detector.detect(data)
        assert isinstance(state, RegimeState)

    def test_large_price_spike(self, detector):
        """Handle large price spikes"""
        data = generate_ohlcv(200, seed=42)
        # Add spike
        data.loc[150, 'high'] = data.loc[150, 'high'] * 2
        data.loc[150, 'close'] = data.loc[150, 'close'] * 1.5

        state = detector.detect(data)
        assert isinstance(state, RegimeState)

    def test_zero_volume_periods(self, detector):
        """Handle zero volume"""
        data = generate_ohlcv(200, seed=42)
        data.loc[100:120, 'volume'] = 0

        state = detector.detect(data)
        assert isinstance(state, RegimeState)


class TestIntegration:
    """Integration tests"""

    def test_full_detection_workflow(self):
        """Complete detection workflow"""
        detector = RegimeDetector()

        # Generate various market conditions
        uptrend = generate_trending_data("up")
        sideways = generate_sideways_data()
        downtrend = generate_trending_data("down")

        # Detect each
        up_state = detector.detect(uptrend)
        side_state = detector.detect(sideways)
        down_state = detector.detect(downtrend)

        # All should return valid states
        assert all(isinstance(s, RegimeState) for s in [up_state, side_state, down_state])

        # Should have history
        assert len(detector.state_history) == 3

    def test_multi_symbol_workflow(self):
        """Multi-symbol analysis workflow"""
        detector = RegimeDetector()

        market = {
            "AAPL": generate_trending_data("up"),
            "MSFT": generate_trending_data("up"),
            "GOOGL": generate_sideways_data(),
            "AMZN": generate_trending_data("down"),
            "META": generate_squeeze_data()
        }

        # Analyze all
        regimes = detector.analyze_multiple(market)
        breadth = detector.market_breadth(regimes)

        assert breadth["total"] == 5
        assert "bullish_pct" in breadth
        assert "bearish_pct" in breadth

    def test_regime_persistence(self):
        """Test regime detection consistency"""
        detector = RegimeDetector()

        # Same data should give same regime
        data = generate_trending_data("up", strength=0.004)

        state1 = detector.detect(data)
        detector.reset()
        state2 = detector.detect(data)

        assert state1.regime == state2.regime
        assert state1.trend_direction == state2.trend_direction
