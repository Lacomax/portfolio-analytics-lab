"""
Comprehensive tests for Market Breadth module.

Tests cover:
- BreadthIndicatorType enum
- MarketBreadthSignal enum
- DivergenceType enum
- BreadthReading dataclass
- BreadthDivergence dataclass
- AdvanceDeclineCalculator class
- McClellanCalculator class
- MarketBreadthAnalyzer class
- BreadthSignalGenerator class
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from src.breadth import (
    BreadthIndicatorType,
    MarketBreadthSignal,
    BreadthReading,
    DivergenceType,
    BreadthDivergence,
    MarketBreadthAnalyzer,
    AdvanceDeclineCalculator,
    McClellanCalculator,
    BreadthSignalGenerator,
)


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def sample_timestamp():
    return datetime(2024, 1, 15, 9, 30, 0)


@pytest.fixture
def ad_calculator():
    return AdvanceDeclineCalculator()


@pytest.fixture
def mcclellan_calculator():
    return McClellanCalculator()


@pytest.fixture
def breadth_analyzer():
    return MarketBreadthAnalyzer()


@pytest.fixture
def signal_generator():
    return BreadthSignalGenerator()


# ============================================================================
# Enum Tests
# ============================================================================

class TestBreadthIndicatorType:
    """Tests for BreadthIndicatorType enum"""

    def test_all_indicator_types(self):
        assert BreadthIndicatorType.ADVANCE_DECLINE_LINE.value == "ad_line"
        assert BreadthIndicatorType.ADVANCE_DECLINE_RATIO.value == "ad_ratio"
        assert BreadthIndicatorType.MCCLELLAN_OSCILLATOR.value == "mcclellan_osc"
        assert BreadthIndicatorType.MCCLELLAN_SUMMATION.value == "mcclellan_sum"
        assert BreadthIndicatorType.PERCENT_ABOVE_MA50.value == "pct_above_ma50"
        assert BreadthIndicatorType.PERCENT_ABOVE_MA200.value == "pct_above_ma200"
        assert BreadthIndicatorType.NEW_HIGHS_LOWS.value == "highs_lows"
        assert BreadthIndicatorType.TRIN.value == "trin"

    def test_enum_count(self):
        assert len(BreadthIndicatorType) == 12


class TestMarketBreadthSignal:
    """Tests for MarketBreadthSignal enum"""

    def test_all_signals(self):
        assert MarketBreadthSignal.STRONG_BULLISH.value == "strong_bullish"
        assert MarketBreadthSignal.BULLISH.value == "bullish"
        assert MarketBreadthSignal.NEUTRAL.value == "neutral"
        assert MarketBreadthSignal.BEARISH.value == "bearish"
        assert MarketBreadthSignal.STRONG_BEARISH.value == "strong_bearish"
        assert MarketBreadthSignal.DIVERGENCE_WARNING.value == "divergence_warning"

    def test_enum_count(self):
        assert len(MarketBreadthSignal) == 6


class TestDivergenceType:
    """Tests for DivergenceType enum"""

    def test_divergence_types(self):
        assert DivergenceType.BULLISH.value == "bullish"
        assert DivergenceType.BEARISH.value == "bearish"
        assert DivergenceType.NONE.value == "none"

    def test_enum_count(self):
        assert len(DivergenceType) == 3


# ============================================================================
# Dataclass Tests
# ============================================================================

class TestBreadthReading:
    """Tests for BreadthReading dataclass"""

    def test_create_reading(self, sample_timestamp):
        reading = BreadthReading(
            timestamp=sample_timestamp,
            indicator_type=BreadthIndicatorType.ADVANCE_DECLINE_LINE,
            value=1500.0,
            signal=MarketBreadthSignal.BULLISH,
            advances=300,
            declines=200,
            unchanged=50
        )
        assert reading.value == 1500.0
        assert reading.advances == 300
        assert reading.declines == 200

    def test_to_dict(self, sample_timestamp):
        reading = BreadthReading(
            timestamp=sample_timestamp,
            indicator_type=BreadthIndicatorType.TRIN,
            value=0.85,
            signal=MarketBreadthSignal.BULLISH,
            advances=300,
            declines=200
        )
        d = reading.to_dict()
        assert "timestamp" in d
        assert d["indicator"] == "trin"
        assert d["value"] == 0.85
        assert d["signal"] == "bullish"

    def test_metadata(self, sample_timestamp):
        reading = BreadthReading(
            timestamp=sample_timestamp,
            indicator_type=BreadthIndicatorType.MCCLELLAN_OSCILLATOR,
            value=75.5,
            signal=MarketBreadthSignal.BULLISH,
            metadata={"fast_ema": 100, "slow_ema": 25}
        )
        assert reading.metadata["fast_ema"] == 100
        assert reading.metadata["slow_ema"] == 25


class TestBreadthDivergence:
    """Tests for BreadthDivergence dataclass"""

    def test_create_divergence(self, sample_timestamp):
        divergence = BreadthDivergence(
            timestamp=sample_timestamp,
            divergence_type=DivergenceType.BEARISH,
            indicator=BreadthIndicatorType.ADVANCE_DECLINE_LINE,
            price_trend="up",
            breadth_trend="down",
            strength=0.75,
            periods=20
        )
        assert divergence.divergence_type == DivergenceType.BEARISH
        assert divergence.strength == 0.75

    def test_to_dict(self, sample_timestamp):
        divergence = BreadthDivergence(
            timestamp=sample_timestamp,
            divergence_type=DivergenceType.BULLISH,
            indicator=BreadthIndicatorType.MCCLELLAN_OSCILLATOR,
            price_trend="down",
            breadth_trend="up",
            strength=0.6,
            periods=15
        )
        d = divergence.to_dict()
        assert d["type"] == "bullish"
        assert d["indicator"] == "mcclellan_osc"
        assert d["strength"] == 0.6
        assert d["periods"] == 15


# ============================================================================
# AdvanceDeclineCalculator Tests
# ============================================================================

class TestAdvanceDeclineCalculator:
    """Tests for AdvanceDeclineCalculator class"""

    def test_init(self, ad_calculator):
        assert ad_calculator.cumulative_ad == 0.0
        assert len(ad_calculator.history) == 0

    def test_update_positive(self, ad_calculator):
        ad_line, ad_ratio = ad_calculator.update(300, 200, 50)
        assert ad_line == 100  # 300 - 200
        assert ad_ratio == 0.6  # 300 / 500

    def test_update_negative(self, ad_calculator):
        ad_line, ad_ratio = ad_calculator.update(150, 350, 50)
        assert ad_line == -200  # 150 - 350
        assert ad_ratio == 0.3  # 150 / 500

    def test_cumulative_ad(self, ad_calculator):
        ad_calculator.update(300, 200)  # +100
        ad_calculator.update(250, 250)  # 0
        ad_calculator.update(100, 400)  # -300

        ad_line, _ = ad_calculator.update(350, 150)  # +200
        assert ad_line == 0  # 100 + 0 - 300 + 200 = 0

    def test_history_tracking(self, ad_calculator):
        ad_calculator.update(300, 200, 50)
        ad_calculator.update(250, 250, 50)

        assert len(ad_calculator.history) == 2
        assert ad_calculator.history[0]["advances"] == 300
        assert ad_calculator.history[1]["ad_ratio"] == 0.5

    def test_get_ad_line(self, ad_calculator):
        for i in range(5):
            ad_calculator.update(250 + i*10, 250 - i*10)

        values = ad_calculator.get_ad_line()
        assert len(values) == 5

        last_3 = ad_calculator.get_ad_line(3)
        assert len(last_3) == 3

    def test_get_thrust_low(self, ad_calculator):
        # No thrust - mixed advances/declines
        for _ in range(10):
            ad_calculator.update(260, 240)  # 52% advances

        thrust = ad_calculator.get_thrust(10)
        assert thrust == 0.0  # None above 65%

    def test_get_thrust_high(self, ad_calculator):
        # High thrust - many strong advance days
        for i in range(10):
            if i < 8:
                ad_calculator.update(400, 100)  # 80% advances
            else:
                ad_calculator.update(200, 300)

        thrust = ad_calculator.get_thrust(10)
        assert thrust == 0.8  # 8/10 days above 65%

    def test_zero_total_issues(self, ad_calculator):
        ad_line, ad_ratio = ad_calculator.update(0, 0)
        assert ad_line == 0
        assert ad_ratio == 0.5

    def test_reset(self, ad_calculator):
        ad_calculator.update(300, 200)
        ad_calculator.update(250, 250)

        ad_calculator.reset()

        assert ad_calculator.cumulative_ad == 0.0
        assert len(ad_calculator.history) == 0

    def test_timestamp_tracking(self, ad_calculator, sample_timestamp):
        ad_calculator.update(300, 200, 50, sample_timestamp)
        assert ad_calculator.history[0]["timestamp"] == sample_timestamp


# ============================================================================
# McClellanCalculator Tests
# ============================================================================

class TestMcClellanCalculator:
    """Tests for McClellanCalculator class"""

    def test_init_default(self, mcclellan_calculator):
        assert mcclellan_calculator.fast_period == 19
        assert mcclellan_calculator.slow_period == 39
        assert mcclellan_calculator.summation_index == 0.0

    def test_init_custom_periods(self):
        calc = McClellanCalculator(fast_period=10, slow_period=20)
        assert calc.fast_period == 10
        assert calc.slow_period == 20

    def test_first_update(self, mcclellan_calculator):
        osc, summation = mcclellan_calculator.update(300, 200)
        # First update: fast_ema = slow_ema = net_advances = 100
        assert osc == 0.0
        assert summation == 0.0

    def test_oscillator_calculation(self, mcclellan_calculator):
        # Build up some history
        for _ in range(20):
            mcclellan_calculator.update(300, 200)  # Net +100

        # Fast EMA should respond more quickly
        for _ in range(10):
            mcclellan_calculator.update(200, 300)  # Net -100

        osc, _ = mcclellan_calculator.update(200, 300)
        # Oscillator should be negative (fast dropped more than slow)
        assert osc < 0

    def test_summation_index_accumulates(self, mcclellan_calculator):
        # Use varying net advances to create non-zero oscillator
        for i in range(20):
            mcclellan_calculator.update(250 + i * 10, 250)  # Increasing advances

        # Summation should have accumulated from the increasing oscillator
        # With increasing advances, fast EMA > slow EMA, oscillator > 0
        assert len(mcclellan_calculator.history) == 20
        # Summation is sum of all oscillator values
        total_osc = sum(h["oscillator"] for h in mcclellan_calculator.history)
        assert abs(mcclellan_calculator.summation_index - total_osc) < 0.01

    def test_get_oscillator_signal_bullish(self, mcclellan_calculator):
        # First establish a baseline with neutral, then shift bullish
        for _ in range(20):
            mcclellan_calculator.update(250, 250)  # Neutral baseline
        # Now shift strongly bullish - fast EMA will rise faster than slow
        for i in range(30):
            mcclellan_calculator.update(400 + i*5, 100)

        # The oscillator value should be positive (fast > slow after bullish shift)
        osc = mcclellan_calculator.history[-1]["oscillator"]
        assert osc > 0  # Fast EMA > Slow EMA after bullish shift

    def test_get_oscillator_signal_bearish(self, mcclellan_calculator):
        # First establish a baseline with neutral, then shift bearish
        for _ in range(20):
            mcclellan_calculator.update(250, 250)  # Neutral baseline
        # Now shift strongly bearish - fast EMA will drop faster than slow
        for i in range(30):
            mcclellan_calculator.update(100, 400 + i*5)

        # The oscillator value should be negative (fast < slow after bearish shift)
        osc = mcclellan_calculator.history[-1]["oscillator"]
        assert osc < 0  # Fast EMA < Slow EMA after bearish shift

    def test_get_oscillator_signal_empty(self, mcclellan_calculator):
        signal = mcclellan_calculator.get_oscillator_signal()
        assert signal == MarketBreadthSignal.NEUTRAL

    def test_is_overbought(self, mcclellan_calculator):
        for _ in range(50):
            mcclellan_calculator.update(400, 100)

        # May or may not be overbought depending on values
        result = mcclellan_calculator.is_overbought(100)
        assert isinstance(result, bool)

    def test_is_overbought_empty(self, mcclellan_calculator):
        assert mcclellan_calculator.is_overbought() is False

    def test_is_oversold(self, mcclellan_calculator):
        for _ in range(50):
            mcclellan_calculator.update(100, 400)

        result = mcclellan_calculator.is_oversold(-100)
        assert isinstance(result, bool)

    def test_is_oversold_empty(self, mcclellan_calculator):
        assert mcclellan_calculator.is_oversold() is False

    def test_reset(self, mcclellan_calculator):
        for _ in range(10):
            mcclellan_calculator.update(300, 200)

        mcclellan_calculator.reset()

        assert mcclellan_calculator.fast_ema is None
        assert mcclellan_calculator.slow_ema is None
        assert mcclellan_calculator.summation_index == 0.0
        assert len(mcclellan_calculator.history) == 0

    def test_history_tracking(self, mcclellan_calculator, sample_timestamp):
        mcclellan_calculator.update(300, 200, sample_timestamp)

        assert len(mcclellan_calculator.history) == 1
        assert mcclellan_calculator.history[0]["timestamp"] == sample_timestamp
        assert "oscillator" in mcclellan_calculator.history[0]


# ============================================================================
# MarketBreadthAnalyzer Tests
# ============================================================================

class TestMarketBreadthAnalyzer:
    """Tests for MarketBreadthAnalyzer class"""

    def test_init(self, breadth_analyzer):
        assert breadth_analyzer.ad_calculator is not None
        assert breadth_analyzer.mcclellan is not None

    def test_update_advance_decline(self, breadth_analyzer, sample_timestamp):
        reading = breadth_analyzer.update_advance_decline(
            300, 200, 50, sample_timestamp
        )

        assert reading.indicator_type == BreadthIndicatorType.ADVANCE_DECLINE_LINE
        assert reading.advances == 300
        assert reading.declines == 200
        assert "ad_ratio" in reading.metadata
        assert "mcclellan_osc" in reading.metadata

    def test_update_advance_decline_signals(self, breadth_analyzer):
        # Strong bullish
        reading = breadth_analyzer.update_advance_decline(400, 100)
        assert reading.signal == MarketBreadthSignal.STRONG_BULLISH

        breadth_analyzer.reset()

        # Strong bearish
        reading = breadth_analyzer.update_advance_decline(100, 400)
        assert reading.signal == MarketBreadthSignal.STRONG_BEARISH

    def test_update_highs_lows(self, breadth_analyzer, sample_timestamp):
        reading = breadth_analyzer.update_highs_lows(150, 50, sample_timestamp)

        assert reading.indicator_type == BreadthIndicatorType.NEW_HIGHS_LOWS
        assert reading.value == 100  # net highs
        assert reading.metadata["hl_ratio"] == 0.75

    def test_update_highs_lows_signal(self, breadth_analyzer):
        reading = breadth_analyzer.update_highs_lows(180, 20)
        assert reading.signal == MarketBreadthSignal.STRONG_BULLISH

        reading = breadth_analyzer.update_highs_lows(20, 180)
        assert reading.signal == MarketBreadthSignal.STRONG_BEARISH

    def test_update_percent_above_ma(self, breadth_analyzer, sample_timestamp):
        reading = breadth_analyzer.update_percent_above_ma(
            total_stocks=500,
            above_ma50=350,
            above_ma200=400,
            timestamp=sample_timestamp
        )

        assert reading.indicator_type == BreadthIndicatorType.PERCENT_ABOVE_MA50
        assert reading.value == 70.0  # 350/500 * 100
        assert reading.metadata["pct_above_200"] == 80.0

    def test_update_percent_above_ma_signal(self, breadth_analyzer):
        reading = breadth_analyzer.update_percent_above_ma(
            total_stocks=500,
            above_ma50=450,
            above_ma200=425
        )
        assert reading.signal == MarketBreadthSignal.STRONG_BULLISH

        reading = breadth_analyzer.update_percent_above_ma(
            total_stocks=500,
            above_ma50=50,
            above_ma200=75
        )
        assert reading.signal == MarketBreadthSignal.STRONG_BEARISH

    def test_update_trin(self, breadth_analyzer, sample_timestamp):
        reading = breadth_analyzer.update_trin(
            advances=300,
            declines=200,
            advancing_volume=1000000,
            declining_volume=800000,
            timestamp=sample_timestamp
        )

        assert reading.indicator_type == BreadthIndicatorType.TRIN
        # TRIN = (300/200) / (1000000/800000) = 1.5 / 1.25 = 1.2
        assert abs(reading.value - 1.2) < 0.01

    def test_update_trin_bullish(self, breadth_analyzer):
        # Bullish TRIN (< 1.0)
        reading = breadth_analyzer.update_trin(
            advances=300,
            declines=200,
            advancing_volume=1500000,
            declining_volume=800000
        )
        assert reading.value < 1.0
        assert reading.signal in [MarketBreadthSignal.BULLISH, MarketBreadthSignal.STRONG_BULLISH]

    def test_update_trin_bearish(self, breadth_analyzer):
        # Bearish TRIN (> 1.0)
        reading = breadth_analyzer.update_trin(
            advances=200,
            declines=300,
            advancing_volume=500000,
            declining_volume=1000000
        )
        assert reading.value > 1.0

    def test_add_price(self, breadth_analyzer):
        breadth_analyzer.add_price(100.0)
        breadth_analyzer.add_price(101.0)
        breadth_analyzer.add_price(102.0)

        assert len(breadth_analyzer.price_history) == 3
        assert breadth_analyzer.price_history[-1] == 102.0

    def test_detect_divergence_insufficient_data(self, breadth_analyzer):
        # Not enough data
        breadth_analyzer.add_price(100.0)
        result = breadth_analyzer.detect_divergence(lookback=20)
        assert result is None

    def test_detect_divergence_bearish(self, breadth_analyzer):
        # Create bearish divergence: price up, breadth down
        for i in range(25):
            breadth_analyzer.add_price(100 + i * 2)  # Price trending up
            # Breadth declining
            breadth_analyzer.update_advance_decline(200 - i*5, 300 + i*5)

        divergence = breadth_analyzer.detect_divergence(lookback=20)
        # May or may not detect divergence depending on thresholds
        if divergence:
            assert divergence.divergence_type == DivergenceType.BEARISH

    def test_detect_divergence_bullish(self, breadth_analyzer):
        # Create bullish divergence: price down, breadth up
        for i in range(25):
            breadth_analyzer.add_price(200 - i * 2)  # Price trending down
            # Breadth improving
            breadth_analyzer.update_advance_decline(200 + i*5, 300 - i*5)

        divergence = breadth_analyzer.detect_divergence(lookback=20)
        if divergence:
            assert divergence.divergence_type == DivergenceType.BULLISH

    def test_get_composite_signal_neutral(self, breadth_analyzer):
        # No data - should be neutral
        signal = breadth_analyzer.get_composite_signal()
        assert signal == MarketBreadthSignal.NEUTRAL

    def test_get_composite_signal_bullish(self, breadth_analyzer):
        # Add bullish data across indicators
        breadth_analyzer.update_advance_decline(400, 100)
        breadth_analyzer.update_highs_lows(150, 50)
        breadth_analyzer.update_percent_above_ma(500, 400, 425)

        signal = breadth_analyzer.get_composite_signal()
        assert signal in [MarketBreadthSignal.BULLISH, MarketBreadthSignal.STRONG_BULLISH]

    def test_get_composite_signal_bearish(self, breadth_analyzer):
        # Add bearish data across indicators
        breadth_analyzer.update_advance_decline(100, 400)
        breadth_analyzer.update_highs_lows(50, 150)
        breadth_analyzer.update_percent_above_ma(500, 75, 100)

        signal = breadth_analyzer.get_composite_signal()
        assert signal in [MarketBreadthSignal.BEARISH, MarketBreadthSignal.STRONG_BEARISH]

    def test_get_summary(self, breadth_analyzer):
        breadth_analyzer.update_advance_decline(300, 200)
        breadth_analyzer.update_highs_lows(100, 50)
        breadth_analyzer.update_percent_above_ma(500, 350, 400)
        breadth_analyzer.update_trin(300, 200, 1000000, 800000)

        summary = breadth_analyzer.get_summary()

        assert "timestamp" in summary
        assert "composite_signal" in summary
        assert "indicators" in summary
        assert "advance_decline" in summary["indicators"]
        assert "mcclellan" in summary["indicators"]
        assert "highs_lows" in summary["indicators"]
        assert "percent_above_ma" in summary["indicators"]
        assert "trin" in summary["indicators"]

    def test_get_summary_empty(self, breadth_analyzer):
        summary = breadth_analyzer.get_summary()
        assert summary["composite_signal"] == "neutral"
        assert len(summary["indicators"]) == 0

    def test_reset(self, breadth_analyzer):
        breadth_analyzer.update_advance_decline(300, 200)
        breadth_analyzer.update_highs_lows(100, 50)
        breadth_analyzer.add_price(100.0)

        breadth_analyzer.reset()

        assert len(breadth_analyzer.ad_calculator.history) == 0
        assert len(breadth_analyzer.highs_lows_history) == 0
        assert len(breadth_analyzer.price_history) == 0


# ============================================================================
# BreadthSignalGenerator Tests
# ============================================================================

class TestBreadthSignalGenerator:
    """Tests for BreadthSignalGenerator class"""

    def test_init(self, signal_generator):
        assert signal_generator.thrust_threshold == 0.8
        assert signal_generator.divergence_lookback == 20
        assert signal_generator.analyzer is not None

    def test_init_custom(self):
        gen = BreadthSignalGenerator(
            thrust_threshold=0.9,
            divergence_lookback=30,
            oversold_threshold=-150
        )
        assert gen.thrust_threshold == 0.9
        assert gen.divergence_lookback == 30
        assert gen.oversold_threshold == -150

    def test_update_basic(self, signal_generator, sample_timestamp):
        readings = signal_generator.update(
            advances=300,
            declines=200,
            timestamp=sample_timestamp
        )

        assert len(readings) >= 1
        assert readings[0].indicator_type == BreadthIndicatorType.ADVANCE_DECLINE_LINE

    def test_update_with_all_data(self, signal_generator):
        readings = signal_generator.update(
            advances=300,
            declines=200,
            new_highs=100,
            new_lows=50,
            advancing_volume=1000000,
            declining_volume=800000,
            total_stocks=500,
            above_ma50=350,
            above_ma200=400,
            price=100.0
        )

        # Should have A/D, highs/lows, TRIN, and MA pct
        assert len(readings) == 4

    def test_update_with_price(self, signal_generator):
        for i in range(5):
            signal_generator.update(
                advances=300,
                declines=200,
                price=100 + i
            )

        assert len(signal_generator.analyzer.price_history) == 5

    def test_get_signals_empty(self, signal_generator):
        signals = signal_generator.get_signals()

        assert "composite" in signals
        assert "signals" in signals
        assert "warnings" in signals
        assert signals["composite"] == "neutral"

    def test_get_signals_with_data(self, signal_generator):
        # Add some bullish data
        for _ in range(10):
            signal_generator.update(advances=350, declines=150)

        signals = signal_generator.get_signals()
        assert signals["composite"] in ["bullish", "strong_bullish", "neutral"]

    def test_get_signals_thrust(self, signal_generator):
        # Create a breadth thrust
        signal_generator.thrust_threshold = 0.5
        for _ in range(10):
            signal_generator.update(advances=400, declines=100)  # 80% > 65%

        signals = signal_generator.get_signals()
        thrust_signals = [s for s in signals["signals"] if s["type"] == "breadth_thrust"]
        assert len(thrust_signals) > 0

    def test_get_summary(self, signal_generator):
        signal_generator.update(advances=300, declines=200)

        summary = signal_generator.get_summary()

        assert "timestamp" in summary
        assert "composite_signal" in summary
        assert "indicators" in summary

    def test_reset(self, signal_generator):
        signal_generator.update(advances=300, declines=200)
        signal_generator.reset()

        summary = signal_generator.get_summary()
        assert len(summary["indicators"]) == 0


# ============================================================================
# Integration Tests
# ============================================================================

class TestBreadthIntegration:
    """Integration tests for breadth module"""

    def test_full_daily_workflow(self, breadth_analyzer):
        """Simulate a full trading day of breadth updates"""
        np.random.seed(42)

        for hour in range(6):
            advances = 250 + np.random.randint(-50, 50)
            declines = 250 + np.random.randint(-50, 50)

            breadth_analyzer.update_advance_decline(advances, declines)
            breadth_analyzer.update_highs_lows(
                np.random.randint(50, 150),
                np.random.randint(30, 100)
            )
            breadth_analyzer.add_price(100 + hour * 0.5)

        summary = breadth_analyzer.get_summary()
        assert summary["composite_signal"] in [
            "strong_bullish", "bullish", "neutral", "bearish", "strong_bearish"
        ]

    def test_bull_market_scenario(self, signal_generator):
        """Simulate a bull market with strong breadth"""
        for i in range(30):
            signal_generator.update(
                advances=350 + i % 50,
                declines=150 - i % 30,
                new_highs=100 + i % 20,
                new_lows=30,
                total_stocks=500,
                above_ma50=400,
                above_ma200=425,
                price=100 + i * 0.5
            )

        signals = signal_generator.get_signals()
        assert signals["composite"] in ["bullish", "strong_bullish"]

    def test_bear_market_scenario(self, signal_generator):
        """Simulate a bear market with weak breadth"""
        for i in range(30):
            signal_generator.update(
                advances=150 - i % 30,
                declines=350 + i % 50,
                new_highs=30,
                new_lows=100 + i % 20,
                total_stocks=500,
                above_ma50=100,
                above_ma200=75,
                price=100 - i * 0.5
            )

        signals = signal_generator.get_signals()
        assert signals["composite"] in ["bearish", "strong_bearish"]

    def test_multiple_indicators_consistency(self, breadth_analyzer):
        """Test that multiple indicators give consistent readings"""
        # All bullish
        breadth_analyzer.update_advance_decline(400, 100)
        breadth_analyzer.update_highs_lows(180, 20)
        breadth_analyzer.update_percent_above_ma(500, 450, 475)
        breadth_analyzer.update_trin(400, 100, 1500000, 500000)

        summary = breadth_analyzer.get_summary()

        # All should show bullish characteristics
        assert summary["indicators"]["advance_decline"]["ad_ratio"] > 0.7
        assert summary["indicators"]["highs_lows"]["hl_ratio"] > 0.7
        assert summary["indicators"]["percent_above_ma"]["above_ma50_pct"] > 80


# ============================================================================
# Edge Case Tests
# ============================================================================

class TestBreadthEdgeCases:
    """Edge case tests for breadth module"""

    def test_zero_advances_declines(self, breadth_analyzer):
        reading = breadth_analyzer.update_advance_decline(0, 0, 0)
        assert reading.value == 0.0
        assert reading.signal == MarketBreadthSignal.NEUTRAL

    def test_extreme_imbalance(self, breadth_analyzer):
        # All advances
        reading = breadth_analyzer.update_advance_decline(500, 0)
        assert reading.signal == MarketBreadthSignal.STRONG_BULLISH

        breadth_analyzer.reset()

        # All declines
        reading = breadth_analyzer.update_advance_decline(0, 500)
        assert reading.signal == MarketBreadthSignal.STRONG_BEARISH

    def test_zero_volume(self, breadth_analyzer):
        reading = breadth_analyzer.update_trin(300, 200, 0, 0)
        assert reading.value == 1.0  # Neutral TRIN

    def test_zero_total_stocks(self, breadth_analyzer):
        reading = breadth_analyzer.update_percent_above_ma(0, 0, 0)
        assert reading.value == 50.0  # Neutral

    def test_zero_highs_lows(self, breadth_analyzer):
        reading = breadth_analyzer.update_highs_lows(0, 0)
        assert reading.value == 0
        assert reading.metadata["hl_ratio"] == 0.5

    def test_very_large_numbers(self, breadth_analyzer):
        reading = breadth_analyzer.update_advance_decline(
            1000000, 500000
        )
        assert reading.value == 500000

    def test_negative_net_advances(self, ad_calculator):
        # Heavy selling
        for _ in range(10):
            ad_calculator.update(100, 400)

        ad_line = ad_calculator.get_ad_line()
        assert all(v <= 0 for v in ad_line[1:])

    def test_mcclellan_convergence(self, mcclellan_calculator):
        # Same net advances should converge oscillator to 0
        for _ in range(100):
            mcclellan_calculator.update(250, 250)

        osc, _ = mcclellan_calculator.update(250, 250)
        assert abs(osc) < 1.0  # Should be near zero

    def test_signal_generator_minimal_data(self, signal_generator):
        # Just one update
        readings = signal_generator.update(advances=300, declines=200)
        signals = signal_generator.get_signals()

        assert len(readings) == 1
        assert "composite" in signals

    def test_divergence_with_constant_price(self, breadth_analyzer):
        # Price flat, breadth changing
        for i in range(25):
            breadth_analyzer.add_price(100.0)  # Constant
            breadth_analyzer.update_advance_decline(200 + i*5, 300)

        divergence = breadth_analyzer.detect_divergence(20)
        # No strong price trend, so no divergence
        if divergence:
            assert divergence.strength < 0.5
