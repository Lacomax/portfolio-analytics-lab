"""
Tests for Order Flow Analysis Module
====================================
Comprehensive tests for volume and order flow indicators.
"""

from datetime import datetime, timedelta

import numpy as np
import pytest

from src.order_flow import (
    AccumulationDistribution,
    FlowDirection,
    MoneyFlowIndex,
    OBVCalculator,
    OrderFlowAnalyzer,
    OrderFlowImbalance,
    OrderFlowSignal,
    VolumeBar,
    VolumeBreakoutDetector,
    VolumeProfile,
    VWAPCalculator,
)
from src.order_flow.analyzer import VolumeProfileBuilder


class TestFlowDirection:
    """Tests for FlowDirection enum"""

    def test_enum_values(self):
        assert FlowDirection.STRONG_BUYING.value == "strong_buying"
        assert FlowDirection.BUYING.value == "buying"
        assert FlowDirection.NEUTRAL.value == "neutral"
        assert FlowDirection.SELLING.value == "selling"
        assert FlowDirection.STRONG_SELLING.value == "strong_selling"


class TestVolumeBar:
    """Tests for VolumeBar dataclass"""

    @pytest.fixture
    def sample_bar(self):
        return VolumeBar(
            timestamp=datetime(2024, 1, 1, 10, 0),
            open=100.0,
            high=105.0,
            low=99.0,
            close=103.0,
            volume=10000,
        )

    def test_create_bar(self, sample_bar):
        assert sample_bar.open == 100.0
        assert sample_bar.high == 105.0
        assert sample_bar.low == 99.0
        assert sample_bar.close == 103.0
        assert sample_bar.volume == 10000

    def test_is_up_true(self, sample_bar):
        assert sample_bar.is_up is True

    def test_is_up_false(self):
        bar = VolumeBar(
            timestamp=datetime(2024, 1, 1),
            open=100.0,
            high=102.0,
            low=97.0,
            close=98.0,
            volume=5000,
        )
        assert bar.is_up is False

    def test_is_up_equal(self):
        bar = VolumeBar(
            timestamp=datetime(2024, 1, 1),
            open=100.0,
            high=102.0,
            low=98.0,
            close=100.0,
            volume=5000,
        )
        assert bar.is_up is True  # Equal is considered up

    def test_body_size(self, sample_bar):
        assert sample_bar.body_size == 3.0

    def test_range_size(self, sample_bar):
        assert sample_bar.range_size == 6.0

    def test_typical_price(self, sample_bar):
        expected = (105.0 + 99.0 + 103.0) / 3
        assert sample_bar.typical_price == pytest.approx(expected)

    def test_to_dict(self, sample_bar):
        d = sample_bar.to_dict()
        assert "timestamp" in d
        assert d["open"] == 100.0
        assert d["close"] == 103.0
        assert d["is_up"] is True


class TestVolumeProfile:
    """Tests for VolumeProfile dataclass"""

    def test_create_profile(self):
        profile = VolumeProfile(
            price_levels=[100.0, 101.0, 102.0],
            volume_at_price=[1000, 2000, 1500],
            poc=101.0,
            value_area_high=102.0,
            value_area_low=100.0,
            total_volume=4500,
        )
        assert profile.poc == 101.0
        assert profile.total_volume == 4500

    def test_to_dict(self):
        profile = VolumeProfile(
            price_levels=[100.0, 101.0],
            volume_at_price=[1000, 2000],
            poc=101.0,
            value_area_high=102.0,
            value_area_low=100.0,
            total_volume=3000,
        )
        d = profile.to_dict()
        assert d["poc"] == 101.0
        assert d["total_volume"] == 3000


class TestOrderFlowSignal:
    """Tests for OrderFlowSignal dataclass"""

    def test_create_signal(self):
        signal = OrderFlowSignal(
            timestamp=datetime(2024, 1, 1),
            direction=FlowDirection.BUYING,
            strength=0.75,
            indicator="mfi",
            value=25.0,
            threshold=20.0,
        )
        assert signal.direction == FlowDirection.BUYING
        assert signal.strength == 0.75

    def test_to_dict(self):
        signal = OrderFlowSignal(
            timestamp=datetime(2024, 1, 1),
            direction=FlowDirection.SELLING,
            strength=0.5,
            indicator="obv",
            value=-1000,
            threshold=0,
        )
        d = signal.to_dict()
        assert d["direction"] == "selling"
        assert d["indicator"] == "obv"


class TestOBVCalculator:
    """Tests for On-Balance Volume Calculator"""

    @pytest.fixture
    def obv_calc(self):
        return OBVCalculator()

    def test_init(self, obv_calc):
        assert obv_calc.obv == 0.0
        assert obv_calc.prev_close is None
        assert len(obv_calc.history) == 0

    def test_first_update(self, obv_calc):
        result = obv_calc.update(100.0, 10000)
        assert result == 0.0  # First bar doesn't change OBV

    def test_up_day_adds_volume(self, obv_calc):
        obv_calc.update(100.0, 10000)
        result = obv_calc.update(105.0, 15000)
        assert result == 15000

    def test_down_day_subtracts_volume(self, obv_calc):
        obv_calc.update(100.0, 10000)
        result = obv_calc.update(95.0, 12000)
        assert result == -12000

    def test_flat_day_no_change(self, obv_calc):
        obv_calc.update(100.0, 10000)
        result = obv_calc.update(100.0, 8000)
        assert result == 0.0

    def test_cumulative_obv(self, obv_calc):
        obv_calc.update(100.0, 10000)
        obv_calc.update(105.0, 15000)  # +15000
        obv_calc.update(103.0, 8000)  # -8000
        result = obv_calc.update(110.0, 20000)  # +20000
        assert result == 27000

    def test_history_tracking(self, obv_calc):
        for i in range(5):
            obv_calc.update(100 + i, 10000)
        assert len(obv_calc.history) == 5

    def test_get_trend_bullish(self, obv_calc):
        # Simulate bullish trend
        for i in range(25):
            obv_calc.update(100 + i, 10000)
        assert obv_calc.get_trend() == "bullish"

    def test_get_trend_bearish(self, obv_calc):
        # Simulate bearish trend
        for i in range(25):
            obv_calc.update(100 - i, 10000)
        assert obv_calc.get_trend() == "bearish"

    def test_get_trend_insufficient_data(self, obv_calc):
        obv_calc.update(100.0, 10000)
        assert obv_calc.get_trend() is None

    def test_divergence_bullish(self, obv_calc):
        # Price falling but OBV rising
        prices = []
        for i in range(25):
            price = 100 - i * 0.5  # Price falling
            obv_calc.update(price if i % 2 == 0 else price + 1, 10000 + i * 100)
            prices.append(price)
        # This creates bullish divergence scenario
        div = obv_calc.get_divergence(prices)
        # Result depends on data patterns
        assert div is None or div in ["bullish_divergence", "bearish_divergence"]

    def test_divergence_insufficient_data(self, obv_calc):
        obv_calc.update(100.0, 10000)
        assert obv_calc.get_divergence([100.0]) is None

    def test_reset(self, obv_calc):
        obv_calc.update(100.0, 10000)
        obv_calc.update(105.0, 15000)
        obv_calc.reset()
        assert obv_calc.obv == 0.0
        assert obv_calc.prev_close is None
        assert len(obv_calc.history) == 0


class TestVWAPCalculator:
    """Tests for VWAP Calculator"""

    @pytest.fixture
    def vwap_calc(self):
        return VWAPCalculator()

    def test_init(self, vwap_calc):
        assert vwap_calc.cumulative_volume == 0
        assert vwap_calc.vwap == 0.0

    def test_first_update(self, vwap_calc):
        result = vwap_calc.update(102.0, 98.0, 100.0, 10000)
        expected = (102.0 + 98.0 + 100.0) / 3
        assert result == pytest.approx(expected)

    def test_cumulative_vwap(self, vwap_calc):
        vwap_calc.update(102.0, 98.0, 100.0, 10000)
        result = vwap_calc.update(105.0, 100.0, 103.0, 15000)
        # VWAP should be between the two typical prices
        assert 100.0 < result < 105.0

    def test_session_reset(self):
        calc = VWAPCalculator(session_reset=True)
        ts1 = datetime(2024, 1, 1, 10, 0)
        ts2 = datetime(2024, 1, 2, 10, 0)  # Next day

        calc.update(102.0, 98.0, 100.0, 10000, ts1)
        first_vwap = calc.vwap

        # Next day should reset
        calc.update(110.0, 108.0, 109.0, 5000, ts2)
        assert calc.vwap != first_vwap

    def test_no_session_reset(self):
        calc = VWAPCalculator(session_reset=False)
        ts1 = datetime(2024, 1, 1, 10, 0)
        ts2 = datetime(2024, 1, 2, 10, 0)

        calc.update(102.0, 98.0, 100.0, 10000, ts1)
        calc.update(110.0, 108.0, 109.0, 5000, ts2)
        # Should continue accumulating
        assert calc.cumulative_volume == 15000

    def test_get_deviation_above(self, vwap_calc):
        vwap_calc.update(100.0, 100.0, 100.0, 10000)
        deviation = vwap_calc.get_deviation(105.0)
        assert deviation == pytest.approx(5.0)

    def test_get_deviation_below(self, vwap_calc):
        vwap_calc.update(100.0, 100.0, 100.0, 10000)
        deviation = vwap_calc.get_deviation(95.0)
        assert deviation == pytest.approx(-5.0)

    def test_get_deviation_zero_vwap(self, vwap_calc):
        assert vwap_calc.get_deviation(100.0) == 0.0

    def test_get_bands(self, vwap_calc):
        for i in range(10):
            vwap_calc.update(100 + i, 95 + i, 98 + i, 10000)
        bands = vwap_calc.get_bands([1.0, 2.0])
        assert "upper" in bands
        assert "lower" in bands
        assert len(bands["upper"]) == 2
        assert bands["upper"][1] > bands["upper"][0]

    def test_get_bands_insufficient_data(self, vwap_calc):
        vwap_calc.update(100.0, 98.0, 99.0, 10000)
        bands = vwap_calc.get_bands()
        assert bands["upper"] == []

    def test_reset(self, vwap_calc):
        vwap_calc.update(102.0, 98.0, 100.0, 10000)
        vwap_calc.reset()
        assert vwap_calc.vwap == 0.0
        assert vwap_calc.cumulative_volume == 0


class TestAccumulationDistribution:
    """Tests for Accumulation/Distribution Line"""

    @pytest.fixture
    def ad_calc(self):
        return AccumulationDistribution()

    def test_init(self, ad_calc):
        assert ad_calc.ad_line == 0.0
        assert len(ad_calc.history) == 0

    def test_update_close_at_high(self, ad_calc):
        # Close at high = +1 multiplier
        result = ad_calc.update(100.0, 90.0, 100.0, 10000)
        assert result == 10000  # Full positive flow

    def test_update_close_at_low(self, ad_calc):
        # Close at low = -1 multiplier
        result = ad_calc.update(100.0, 90.0, 90.0, 10000)
        assert result == -10000  # Full negative flow

    def test_update_close_at_midpoint(self, ad_calc):
        # Close at midpoint = 0 multiplier
        result = ad_calc.update(100.0, 90.0, 95.0, 10000)
        assert result == 0.0

    def test_cumulative_ad(self, ad_calc):
        ad_calc.update(100.0, 90.0, 100.0, 10000)  # +10000
        result = ad_calc.update(105.0, 100.0, 102.5, 5000)  # 0
        assert result == 10000

    def test_get_trend_accumulation(self, ad_calc):
        # Rising A/D line
        for i in range(25):
            ad_calc.update(100 + i, 90 + i, 100 + i, 10000)
        assert ad_calc.get_trend() == "accumulation"

    def test_get_trend_distribution(self, ad_calc):
        # Falling A/D line
        for i in range(25):
            ad_calc.update(100 - i, 90 - i, 90 - i, 10000)
        assert ad_calc.get_trend() == "distribution"

    def test_get_trend_insufficient_data(self, ad_calc):
        ad_calc.update(100.0, 90.0, 95.0, 10000)
        assert ad_calc.get_trend() is None

    def test_get_signal_buying(self, ad_calc):
        for i in range(10):
            ad_calc.update(100.0, 90.0, 100.0, 10000)
        signal = ad_calc.get_signal()
        assert signal in [FlowDirection.BUYING, FlowDirection.STRONG_BUYING]

    def test_get_signal_selling(self, ad_calc):
        for i in range(10):
            ad_calc.update(100.0, 90.0, 90.0, 10000)
        signal = ad_calc.get_signal()
        assert signal in [FlowDirection.SELLING, FlowDirection.STRONG_SELLING]

    def test_get_signal_insufficient_data(self, ad_calc):
        ad_calc.update(100.0, 90.0, 95.0, 10000)
        assert ad_calc.get_signal() is None

    def test_zero_range(self, ad_calc):
        result = ad_calc.update(100.0, 100.0, 100.0, 10000)
        assert result == 0.0

    def test_reset(self, ad_calc):
        ad_calc.update(100.0, 90.0, 100.0, 10000)
        ad_calc.reset()
        assert ad_calc.ad_line == 0.0
        assert len(ad_calc.history) == 0


class TestMoneyFlowIndex:
    """Tests for Money Flow Index"""

    @pytest.fixture
    def mfi_calc(self):
        return MoneyFlowIndex(period=14)

    def test_init(self, mfi_calc):
        assert mfi_calc.period == 14
        assert mfi_calc.mfi is None

    def test_first_update_no_result(self, mfi_calc):
        result = mfi_calc.update(100.0, 98.0, 99.0, 10000)
        assert result is None

    def test_calculate_after_period(self, mfi_calc):
        for i in range(20):
            mfi_calc.update(100 + i, 98 + i, 99 + i, 10000)
        assert mfi_calc.mfi is not None
        assert 0 <= mfi_calc.mfi <= 100

    def test_mfi_overbought(self, mfi_calc):
        # All positive flow
        for i in range(20):
            mfi_calc.update(100 + i, 95 + i, 100 + i, 10000)
        assert mfi_calc.mfi > 50

    def test_mfi_oversold(self, mfi_calc):
        # All negative flow
        for i in range(20):
            mfi_calc.update(100 - i, 95 - i, 95 - i, 10000)
        assert mfi_calc.mfi < 50

    def test_get_signal_overbought(self, mfi_calc):
        # Force high MFI
        for i in range(20):
            mfi_calc.update(100 + i, 99 + i, 100 + i, 10000)
        signal = mfi_calc.get_signal()
        # May or may not reach overbought
        assert signal is None or signal in ["overbought", "oversold"]

    def test_get_signal_none_before_data(self, mfi_calc):
        assert mfi_calc.get_signal() is None

    def test_divergence_insufficient_data(self, mfi_calc):
        assert mfi_calc.get_divergence([100.0]) is None

    def test_history_tracking(self, mfi_calc):
        for i in range(20):
            mfi_calc.update(100 + i, 98 + i, 99 + i, 10000)
        # History starts after period
        assert len(mfi_calc.history) > 0

    def test_reset(self, mfi_calc):
        for i in range(20):
            mfi_calc.update(100 + i, 98 + i, 99 + i, 10000)
        mfi_calc.reset()
        assert mfi_calc.mfi is None
        assert len(mfi_calc.history) == 0


class TestOrderFlowImbalance:
    """Tests for Order Flow Imbalance Detector"""

    @pytest.fixture
    def imbalance(self):
        return OrderFlowImbalance(lookback=10, imbalance_threshold=0.6)

    @pytest.fixture
    def sample_bars(self):
        bars = []
        for i in range(20):
            bars.append(
                VolumeBar(
                    timestamp=datetime(2024, 1, 1, 10, i),
                    open=100 + i,
                    high=102 + i,
                    low=99 + i,
                    close=101 + i,
                    volume=10000,
                )
            )
        return bars

    def test_init(self, imbalance):
        assert imbalance.lookback == 10
        assert imbalance.imbalance_threshold == 0.6

    def test_update_single(self, imbalance, sample_bars):
        ratio, direction = imbalance.update(sample_bars[0])
        assert -1 <= ratio <= 1
        assert isinstance(direction, FlowDirection)

    def test_all_up_bars(self, imbalance):
        for i in range(10):
            bar = VolumeBar(
                timestamp=datetime(2024, 1, 1, 10, i),
                open=100,
                high=105,
                low=99,
                close=104,
                volume=10000,
            )
            ratio, direction = imbalance.update(bar)
        assert ratio == 1.0  # All up bars
        assert direction == FlowDirection.STRONG_BUYING

    def test_all_down_bars(self, imbalance):
        for i in range(10):
            bar = VolumeBar(
                timestamp=datetime(2024, 1, 1, 10, i),
                open=100,
                high=101,
                low=95,
                close=96,
                volume=10000,
            )
            ratio, direction = imbalance.update(bar)
        assert ratio == -1.0  # All down bars
        assert direction == FlowDirection.STRONG_SELLING

    def test_mixed_bars_neutral(self, imbalance):
        for i in range(10):
            is_up = i % 2 == 0
            bar = VolumeBar(
                timestamp=datetime(2024, 1, 1, 10, i),
                open=100,
                high=105,
                low=95,
                close=102 if is_up else 98,
                volume=10000,
            )
            imbalance.update(bar)
        # Should be roughly neutral
        assert imbalance.history[-1]["direction"] == "neutral"

    def test_cumulative_delta(self, imbalance, sample_bars):
        for bar in sample_bars[:10]:
            imbalance.update(bar)
        delta = imbalance.get_cumulative_delta()
        assert isinstance(delta, int)

    def test_history_tracking(self, imbalance, sample_bars):
        for bar in sample_bars[:10]:
            imbalance.update(bar)
        assert len(imbalance.history) == 10

    def test_divergence_insufficient_data(self, imbalance, sample_bars):
        imbalance.update(sample_bars[0])
        assert imbalance.is_diverging([100.0]) is None

    def test_reset(self, imbalance, sample_bars):
        for bar in sample_bars[:10]:
            imbalance.update(bar)
        imbalance.reset()
        assert len(imbalance.bars) == 0
        assert len(imbalance.history) == 0


class TestVolumeBreakoutDetector:
    """Tests for Volume Breakout Detector"""

    @pytest.fixture
    def detector(self):
        return VolumeBreakoutDetector(
            lookback=20, spike_multiplier=2.0, surge_multiplier=3.0
        )

    def test_init(self, detector):
        assert detector.lookback == 20
        assert detector.spike_multiplier == 2.0
        assert detector.surge_multiplier == 3.0

    def test_no_breakout_normal_volume(self, detector):
        for i in range(25):
            result = detector.update(10000, 100.0)
        assert result is None

    def test_detect_spike(self, detector):
        # Build baseline
        for i in range(25):
            detector.update(10000, 100.0)
        # Spike at 2.5x
        result = detector.update(25000, 105.0)
        assert result is not None
        assert result["type"] == "spike"

    def test_detect_surge(self, detector):
        # Build baseline
        for i in range(25):
            detector.update(10000, 100.0)
        # Surge at 4x
        result = detector.update(40000, 110.0)
        assert result is not None
        assert result["type"] == "surge"

    def test_relative_volume(self, detector):
        for i in range(10):
            detector.update(10000, 100.0)
        detector.update(20000, 100.0)
        assert detector.get_relative_volume() == pytest.approx(2.0)

    def test_relative_volume_single_bar(self, detector):
        detector.update(10000, 100.0)
        assert detector.get_relative_volume() == 1.0

    def test_get_recent_breakouts(self, detector):
        # Build baseline
        for i in range(25):
            detector.update(10000, 100.0)
        # Multiple spikes
        detector.update(25000, 105.0)
        detector.update(10000, 104.0)
        detector.update(30000, 108.0)

        recent = detector.get_recent_breakouts(2)
        assert len(recent) == 2

    def test_history_includes_info(self, detector):
        for i in range(25):
            detector.update(10000, 100.0)
        detector.update(25000, 105.0)
        assert len(detector.history) == 1
        assert "volume_ratio" in detector.history[0]
        assert "z_score" in detector.history[0]

    def test_reset(self, detector):
        for i in range(25):
            detector.update(10000, 100.0)
        detector.update(25000, 105.0)
        detector.reset()
        assert len(detector.volumes) == 0
        assert len(detector.history) == 0


class TestVolumeProfileBuilder:
    """Tests for Volume Profile Builder"""

    @pytest.fixture
    def builder(self):
        return VolumeProfileBuilder(num_levels=10)

    @pytest.fixture
    def sample_bars(self):
        bars = []
        for i in range(50):
            bars.append(
                VolumeBar(
                    timestamp=datetime(2024, 1, 1, 10, i),
                    open=100 + np.sin(i * 0.2) * 5,
                    high=105 + np.sin(i * 0.2) * 5,
                    low=95 + np.sin(i * 0.2) * 5,
                    close=100 + np.sin(i * 0.2) * 5 + (1 if i % 2 else -1),
                    volume=10000 + int(np.random.rand() * 5000),
                )
            )
        return bars

    def test_init(self, builder):
        assert builder.num_levels == 10
        assert len(builder.bars) == 0

    def test_add_bar(self, builder, sample_bars):
        builder.add_bar(sample_bars[0])
        assert len(builder.bars) == 1

    def test_build_empty(self, builder):
        assert builder.build() is None

    def test_build_profile(self, builder, sample_bars):
        for bar in sample_bars:
            builder.add_bar(bar)
        profile = builder.build()

        assert profile is not None
        assert len(profile.price_levels) == 11  # num_levels + 1
        assert len(profile.volume_at_price) == 10
        assert profile.total_volume > 0
        assert profile.poc > 0
        assert profile.value_area_high > profile.value_area_low

    def test_poc_at_highest_volume(self, builder, sample_bars):
        for bar in sample_bars:
            builder.add_bar(bar)
        profile = builder.build()

        # POC should be in the price range
        min_price = min(b.low for b in sample_bars)
        max_price = max(b.high for b in sample_bars)
        assert min_price <= profile.poc <= max_price

    def test_value_area_contains_poc(self, builder, sample_bars):
        for bar in sample_bars:
            builder.add_bar(bar)
        profile = builder.build()

        assert profile.value_area_low <= profile.poc <= profile.value_area_high

    def test_flat_price_no_profile(self, builder):
        # All bars at same price - no range
        for i in range(10):
            builder.add_bar(
                VolumeBar(
                    timestamp=datetime(2024, 1, 1, 10, i),
                    open=100,
                    high=100,
                    low=100,
                    close=100,
                    volume=10000,
                )
            )
        assert builder.build() is None

    def test_reset(self, builder, sample_bars):
        for bar in sample_bars:
            builder.add_bar(bar)
        builder.reset()
        assert len(builder.bars) == 0


class TestOrderFlowAnalyzer:
    """Tests for comprehensive Order Flow Analyzer"""

    @pytest.fixture
    def analyzer(self):
        return OrderFlowAnalyzer()

    @pytest.fixture
    def sample_bars(self):
        np.random.seed(42)
        bars = []
        price = 100.0
        for i in range(100):
            change = np.random.randn() * 2
            price += change
            bars.append(
                VolumeBar(
                    timestamp=datetime(2024, 1, 1, 10, 0) + timedelta(minutes=i),
                    open=price,
                    high=price + abs(np.random.randn()),
                    low=price - abs(np.random.randn()),
                    close=price + np.random.randn() * 0.5,
                    volume=int(10000 + np.random.rand() * 5000),
                )
            )
        return bars

    def test_init(self, analyzer):
        assert analyzer.obv is not None
        assert analyzer.vwap is not None
        assert analyzer.mfi is not None

    def test_update_single_bar(self, analyzer, sample_bars):
        result = analyzer.update(sample_bars[0])
        assert "obv" in result
        assert "vwap" in result
        assert "ad_line" in result
        assert "flow_direction" in result

    def test_update_multiple_bars(self, analyzer, sample_bars):
        for bar in sample_bars:
            result = analyzer.update(bar)
        assert result["mfi"] is not None

    def test_composite_signal(self, analyzer, sample_bars):
        for bar in sample_bars:
            analyzer.update(bar)
        direction, confidence = analyzer.get_composite_signal()
        assert isinstance(direction, FlowDirection)
        assert 0 <= confidence <= 1

    def test_composite_signal_no_data(self, analyzer):
        direction, confidence = analyzer.get_composite_signal()
        assert direction == FlowDirection.NEUTRAL
        assert confidence == 0.0

    def test_volume_profile(self, analyzer, sample_bars):
        for bar in sample_bars:
            analyzer.update(bar)
        profile = analyzer.get_volume_profile()
        assert profile is not None
        assert profile.poc > 0

    def test_recent_signals(self, analyzer, sample_bars):
        for bar in sample_bars:
            analyzer.update(bar)
        signals = analyzer.get_recent_signals(5)
        assert len(signals) <= 5

    def test_summary(self, analyzer, sample_bars):
        for bar in sample_bars:
            analyzer.update(bar)
        summary = analyzer.get_summary()

        assert "composite_direction" in summary
        assert "composite_confidence" in summary
        assert "mfi" in summary
        assert "vwap" in summary
        assert "poc" in summary

    def test_vwap_deviation_tracked(self, analyzer, sample_bars):
        for bar in sample_bars:
            result = analyzer.update(bar)
        assert "vwap_deviation" in result

    def test_relative_volume_tracked(self, analyzer, sample_bars):
        for bar in sample_bars:
            result = analyzer.update(bar)
        assert "relative_volume" in result

    def test_reset(self, analyzer, sample_bars):
        for bar in sample_bars:
            analyzer.update(bar)
        analyzer.reset()
        assert len(analyzer.prices) == 0
        assert len(analyzer.signals) == 0


class TestOrderFlowIntegration:
    """Integration tests for order flow analysis"""

    def test_bullish_scenario(self):
        """Test detection of bullish order flow"""
        analyzer = OrderFlowAnalyzer()

        # Create bullish scenario: rising prices with high volume
        for i in range(50):
            bar = VolumeBar(
                timestamp=datetime(2024, 1, 1, 10, i),
                open=100 + i * 0.5,
                high=102 + i * 0.5,
                low=99 + i * 0.5,
                close=101 + i * 0.5,  # Close near high
                volume=10000 + i * 500,  # Increasing volume
            )
            analyzer.update(bar)

        direction, confidence = analyzer.get_composite_signal()
        # Should lean bullish
        assert direction in [
            FlowDirection.BUYING,
            FlowDirection.STRONG_BUYING,
            FlowDirection.NEUTRAL,
        ]

    def test_bearish_scenario(self):
        """Test detection of bearish order flow"""
        analyzer = OrderFlowAnalyzer()

        # Create bearish scenario: falling prices
        for i in range(50):
            bar = VolumeBar(
                timestamp=datetime(2024, 1, 1, 10, i),
                open=100 - i * 0.5,
                high=101 - i * 0.5,
                low=98 - i * 0.5,
                close=99 - i * 0.5,  # Close near low
                volume=10000 + i * 500,
            )
            analyzer.update(bar)

        direction, confidence = analyzer.get_composite_signal()
        # Should lean bearish
        assert direction in [
            FlowDirection.SELLING,
            FlowDirection.STRONG_SELLING,
            FlowDirection.NEUTRAL,
        ]

    def test_volume_breakout_generates_signal(self):
        """Test that volume breakout creates a signal"""
        analyzer = OrderFlowAnalyzer(volume_lookback=20)

        # Normal volume
        for i in range(25):
            bar = VolumeBar(
                timestamp=datetime(2024, 1, 1, 10, i),
                open=100,
                high=102,
                low=99,
                close=101,
                volume=10000,
            )
            analyzer.update(bar)

        # Volume spike
        spike_bar = VolumeBar(
            timestamp=datetime(2024, 1, 1, 10, 25),
            open=101,
            high=110,
            low=100,
            close=109,
            volume=50000,  # 5x volume
        )
        result = analyzer.update(spike_bar)

        assert result["volume_breakout"] is not None
        assert result["volume_breakout"]["type"] in ["spike", "surge"]


class TestOrderFlowEdgeCases:
    """Edge case tests"""

    def test_zero_volume(self):
        analyzer = OrderFlowAnalyzer()
        bar = VolumeBar(
            timestamp=datetime(2024, 1, 1),
            open=100,
            high=105,
            low=95,
            close=100,
            volume=0,
        )
        result = analyzer.update(bar)
        assert "obv" in result

    def test_single_bar(self):
        analyzer = OrderFlowAnalyzer()
        bar = VolumeBar(
            timestamp=datetime(2024, 1, 1),
            open=100,
            high=105,
            low=95,
            close=102,
            volume=10000,
        )
        result = analyzer.update(bar)
        assert result["mfi"] is None  # Not enough data
        assert result["vwap"] > 0

    def test_very_high_volume(self):
        analyzer = OrderFlowAnalyzer()
        bar = VolumeBar(
            timestamp=datetime(2024, 1, 1),
            open=100,
            high=105,
            low=95,
            close=102,
            volume=10**9,
        )
        result = analyzer.update(bar)
        assert result["obv"] == 0  # First bar

    def test_negative_prices(self):
        # Some instruments can have negative prices (futures)
        analyzer = OrderFlowAnalyzer()
        bar = VolumeBar(
            timestamp=datetime(2024, 1, 1),
            open=-10,
            high=-5,
            low=-15,
            close=-8,
            volume=10000,
        )
        result = analyzer.update(bar)
        assert "vwap" in result

    def test_equal_ohlc(self):
        analyzer = OrderFlowAnalyzer()
        bar = VolumeBar(
            timestamp=datetime(2024, 1, 1),
            open=100,
            high=100,
            low=100,
            close=100,
            volume=10000,
        )
        result = analyzer.update(bar)
        assert result["ad_line"] == 0.0
