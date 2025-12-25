"""
Tests for Order Flow Analysis Module
====================================
Comprehensive tests for market microstructure and order flow analysis.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.orderflow import (
    OrderFlowType,
    VolumeBar,
    OrderBookLevel,
    OrderBookSnapshot,
    VolumeProfile,
    OrderFlowDelta,
    FootprintBar,
    OrderFlowAnalyzer,
    VolumeProfileAnalyzer,
    OrderBookAnalyzer,
    OrderFlowSignal,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def sample_timestamp():
    """Sample timestamp for testing."""
    return datetime(2024, 1, 15, 10, 30, 0)


@pytest.fixture
def volume_bar(sample_timestamp):
    """Create a sample volume bar."""
    return VolumeBar(
        timestamp=sample_timestamp,
        price=100.0,
        total_volume=1000.0,
        buy_volume=600.0,
        sell_volume=400.0,
        tick_count=50
    )


@pytest.fixture
def order_book_levels():
    """Create sample order book levels."""
    return [
        OrderBookLevel(price=100.0, bid_size=500, ask_size=300, bid_orders=10, ask_orders=8),
        OrderBookLevel(price=100.01, bid_size=300, ask_size=600, bid_orders=8, ask_orders=15),
        OrderBookLevel(price=99.99, bid_size=400, ask_size=200, bid_orders=12, ask_orders=5),
    ]


@pytest.fixture
def order_book_snapshot(sample_timestamp, order_book_levels):
    """Create a sample order book snapshot."""
    return OrderBookSnapshot(
        timestamp=sample_timestamp,
        symbol="AAPL",
        levels=order_book_levels,
        mid_price=100.0,
        spread=0.02
    )


@pytest.fixture
def volume_profile():
    """Create a sample volume profile."""
    return VolumeProfile(
        price_levels=[99.0, 99.5, 100.0, 100.5, 101.0],
        volumes=[100.0, 200.0, 500.0, 300.0, 150.0],
        buy_volumes=[50.0, 120.0, 300.0, 150.0, 70.0],
        sell_volumes=[50.0, 80.0, 200.0, 150.0, 80.0],
        period_start=datetime(2024, 1, 15, 9, 30),
        period_end=datetime(2024, 1, 15, 16, 0)
    )


@pytest.fixture
def footprint_bar(sample_timestamp):
    """Create a sample footprint bar."""
    return FootprintBar(
        timestamp=sample_timestamp,
        open_price=99.5,
        high_price=100.5,
        low_price=99.0,
        close_price=100.0,
        levels={
            99.0: (100.0, 300.0),
            99.5: (200.0, 150.0),
            100.0: (400.0, 200.0),
            100.5: (150.0, 50.0),
        }
    )


@pytest.fixture
def sample_dates():
    """Generate sample datetime index."""
    return pd.date_range(start='2024-01-15 09:30', periods=100, freq='1min')


@pytest.fixture
def sample_prices(sample_dates):
    """Generate sample price series."""
    np.random.seed(42)
    base = 100.0
    returns = np.random.normal(0, 0.001, len(sample_dates))
    prices = base * np.exp(np.cumsum(returns))
    return pd.Series(prices, index=sample_dates)


@pytest.fixture
def sample_volumes(sample_dates):
    """Generate sample volume series."""
    np.random.seed(43)
    return pd.Series(np.random.exponential(1000, len(sample_dates)), index=sample_dates)


# =============================================================================
# VolumeBar Tests
# =============================================================================

class TestVolumeBar:
    """Tests for VolumeBar class."""

    def test_creation(self, volume_bar):
        """Test volume bar creation."""
        assert volume_bar.price == 100.0
        assert volume_bar.total_volume == 1000.0
        assert volume_bar.buy_volume == 600.0
        assert volume_bar.sell_volume == 400.0

    def test_delta(self, volume_bar):
        """Test delta calculation."""
        assert volume_bar.delta == 200.0  # 600 - 400

    def test_delta_percent(self, volume_bar):
        """Test delta percentage."""
        assert volume_bar.delta_percent == 20.0  # 200/1000 * 100

    def test_delta_percent_zero_volume(self):
        """Test delta percent with zero volume."""
        bar = VolumeBar(
            timestamp=datetime.now(),
            price=100.0,
            total_volume=0.0,
            buy_volume=0.0,
            sell_volume=0.0
        )
        assert bar.delta_percent == 0.0

    def test_buy_ratio(self, volume_bar):
        """Test buy ratio calculation."""
        assert volume_bar.buy_ratio == 0.6  # 600/1000

    def test_buy_ratio_zero_volume(self):
        """Test buy ratio with zero volume."""
        bar = VolumeBar(
            timestamp=datetime.now(),
            price=100.0,
            total_volume=0.0,
            buy_volume=0.0,
            sell_volume=0.0
        )
        assert bar.buy_ratio == 0.5

    def test_is_bullish(self, volume_bar):
        """Test bullish detection."""
        assert volume_bar.is_bullish is True

    def test_is_bearish(self, sample_timestamp):
        """Test bearish bar."""
        bar = VolumeBar(
            timestamp=sample_timestamp,
            price=100.0,
            total_volume=1000.0,
            buy_volume=300.0,
            sell_volume=700.0
        )
        assert bar.is_bullish is False


# =============================================================================
# OrderBookLevel Tests
# =============================================================================

class TestOrderBookLevel:
    """Tests for OrderBookLevel class."""

    def test_creation(self):
        """Test order book level creation."""
        level = OrderBookLevel(price=100.0, bid_size=500, ask_size=300)
        assert level.price == 100.0
        assert level.bid_size == 500
        assert level.ask_size == 300

    def test_total_size(self):
        """Test total size calculation."""
        level = OrderBookLevel(price=100.0, bid_size=500, ask_size=300)
        assert level.total_size == 800

    def test_imbalance_bid_heavy(self):
        """Test imbalance when bid heavy."""
        level = OrderBookLevel(price=100.0, bid_size=700, ask_size=300)
        assert level.imbalance == 0.4  # (700-300)/1000

    def test_imbalance_ask_heavy(self):
        """Test imbalance when ask heavy."""
        level = OrderBookLevel(price=100.0, bid_size=300, ask_size=700)
        assert level.imbalance == -0.4  # (300-700)/1000

    def test_imbalance_zero_size(self):
        """Test imbalance with zero size."""
        level = OrderBookLevel(price=100.0, bid_size=0, ask_size=0)
        assert level.imbalance == 0.0

    def test_is_bid_heavy(self):
        """Test bid heavy detection."""
        level = OrderBookLevel(price=100.0, bid_size=700, ask_size=300)
        assert level.is_bid_heavy is True

    def test_is_not_bid_heavy(self):
        """Test when not bid heavy."""
        level = OrderBookLevel(price=100.0, bid_size=300, ask_size=700)
        assert level.is_bid_heavy is False


# =============================================================================
# OrderBookSnapshot Tests
# =============================================================================

class TestOrderBookSnapshot:
    """Tests for OrderBookSnapshot class."""

    def test_creation(self, order_book_snapshot):
        """Test order book snapshot creation."""
        assert order_book_snapshot.symbol == "AAPL"
        assert order_book_snapshot.mid_price == 100.0
        assert len(order_book_snapshot.levels) == 3

    def test_total_bid_size(self, order_book_snapshot):
        """Test total bid size calculation."""
        assert order_book_snapshot.total_bid_size == 1200  # 500 + 300 + 400

    def test_total_ask_size(self, order_book_snapshot):
        """Test total ask size calculation."""
        assert order_book_snapshot.total_ask_size == 1100  # 300 + 600 + 200

    def test_book_imbalance(self, order_book_snapshot):
        """Test overall book imbalance."""
        total = 1200 + 1100
        expected = (1200 - 1100) / total
        assert abs(order_book_snapshot.book_imbalance - expected) < 0.001

    def test_weighted_imbalance(self, order_book_snapshot):
        """Test weighted imbalance calculation."""
        imbalance = order_book_snapshot.weighted_imbalance
        assert -1 <= imbalance <= 1

    def test_get_best_bid(self, order_book_snapshot):
        """Test getting best bid."""
        best = order_book_snapshot.get_best_bid()
        assert best is not None
        assert best.price == 100.01  # Highest bid price

    def test_get_best_ask(self, order_book_snapshot):
        """Test getting best ask."""
        best = order_book_snapshot.get_best_ask()
        assert best is not None

    def test_empty_book(self, sample_timestamp):
        """Test with empty order book."""
        snapshot = OrderBookSnapshot(
            timestamp=sample_timestamp,
            symbol="AAPL",
            levels=[],
            mid_price=100.0,
            spread=0.02
        )
        assert snapshot.total_bid_size == 0
        assert snapshot.total_ask_size == 0
        assert snapshot.book_imbalance == 0.0


# =============================================================================
# VolumeProfile Tests
# =============================================================================

class TestVolumeProfile:
    """Tests for VolumeProfile class."""

    def test_creation(self, volume_profile):
        """Test volume profile creation."""
        assert len(volume_profile.price_levels) == 5
        assert len(volume_profile.volumes) == 5

    def test_poc_price(self, volume_profile):
        """Test Point of Control calculation."""
        assert volume_profile.poc_price == 100.0  # Highest volume at 100.0

    def test_poc_volume(self, volume_profile):
        """Test POC volume."""
        assert volume_profile.poc_volume == 500.0

    def test_total_volume(self, volume_profile):
        """Test total volume calculation."""
        assert volume_profile.total_volume == 1250.0  # Sum of all volumes

    def test_value_area(self, volume_profile):
        """Test Value Area calculation."""
        val, vah = volume_profile.get_value_area(0.70)
        assert val <= volume_profile.poc_price
        assert vah >= volume_profile.poc_price

    def test_value_area_low(self, volume_profile):
        """Test Value Area Low."""
        val = volume_profile.value_area_low
        assert val <= volume_profile.poc_price

    def test_value_area_high(self, volume_profile):
        """Test Value Area High."""
        vah = volume_profile.value_area_high
        assert vah >= volume_profile.poc_price

    def test_delta_at_price(self, volume_profile):
        """Test delta at specific price."""
        delta = volume_profile.get_delta_at_price(100.0)
        assert delta == 100.0  # 300 - 200

    def test_delta_at_invalid_price(self, volume_profile):
        """Test delta at non-existent price."""
        delta = volume_profile.get_delta_at_price(105.0)
        assert delta == 0.0

    def test_high_volume_nodes(self, volume_profile):
        """Test high volume node detection."""
        hvn = volume_profile.get_high_volume_nodes(75)
        assert 100.0 in hvn  # POC should be in HVN

    def test_low_volume_nodes(self, volume_profile):
        """Test low volume node detection."""
        lvn = volume_profile.get_low_volume_nodes(25)
        assert len(lvn) > 0

    def test_empty_profile(self):
        """Test empty volume profile."""
        profile = VolumeProfile([], [], [], [], datetime.now(), datetime.now())
        assert profile.poc_price == 0.0
        assert profile.total_volume == 0.0


# =============================================================================
# OrderFlowDelta Tests
# =============================================================================

class TestOrderFlowDelta:
    """Tests for OrderFlowDelta class."""

    def test_creation(self):
        """Test order flow delta creation."""
        delta = OrderFlowDelta(
            timestamps=[datetime.now()],
            deltas=[100.0],
            cumulative_deltas=[100.0],
            prices=[100.0]
        )
        assert delta.current_delta == 100.0

    def test_current_delta(self):
        """Test current delta retrieval."""
        delta = OrderFlowDelta(
            timestamps=[datetime.now()] * 3,
            deltas=[100.0, -50.0, 75.0],
            cumulative_deltas=[100.0, 50.0, 125.0],
            prices=[100.0, 100.1, 100.2]
        )
        assert delta.current_delta == 125.0

    def test_delta_trend_bullish(self):
        """Test bullish delta trend."""
        delta = OrderFlowDelta(
            timestamps=[datetime.now()] * 5,
            deltas=[10.0] * 5,
            cumulative_deltas=[10.0, 20.0, 30.0, 40.0, 50.0],
            prices=[100.0] * 5
        )
        assert delta.delta_trend == "bullish"

    def test_delta_trend_bearish(self):
        """Test bearish delta trend."""
        delta = OrderFlowDelta(
            timestamps=[datetime.now()] * 5,
            deltas=[-10.0] * 5,
            cumulative_deltas=[50.0, 40.0, 30.0, 20.0, 10.0],
            prices=[100.0] * 5
        )
        assert delta.delta_trend == "bearish"

    def test_bullish_divergence(self):
        """Test bullish divergence detection."""
        delta = OrderFlowDelta(
            timestamps=[datetime.now()] * 10,
            deltas=[10.0] * 10,
            cumulative_deltas=list(range(10, 110, 10)),  # Rising
            prices=[100 - i * 0.1 for i in range(10)]  # Falling
        )
        assert delta.has_divergence() == "bullish"

    def test_bearish_divergence(self):
        """Test bearish divergence detection."""
        delta = OrderFlowDelta(
            timestamps=[datetime.now()] * 10,
            deltas=[-10.0] * 10,
            cumulative_deltas=[100 - i * 10 for i in range(10)],  # Falling
            prices=[100 + i * 0.1 for i in range(10)]  # Rising
        )
        assert delta.has_divergence() == "bearish"

    def test_no_divergence(self):
        """Test no divergence scenario."""
        delta = OrderFlowDelta(
            timestamps=[datetime.now()] * 10,
            deltas=[10.0] * 10,
            cumulative_deltas=list(range(10, 110, 10)),  # Rising
            prices=[100 + i * 0.1 for i in range(10)]  # Also rising
        )
        assert delta.has_divergence() is None

    def test_empty_delta(self):
        """Test empty delta object."""
        delta = OrderFlowDelta([], [], [], [])
        assert delta.current_delta == 0.0
        assert delta.delta_trend == "neutral"


# =============================================================================
# FootprintBar Tests
# =============================================================================

class TestFootprintBar:
    """Tests for FootprintBar class."""

    def test_creation(self, footprint_bar):
        """Test footprint bar creation."""
        assert footprint_bar.open_price == 99.5
        assert footprint_bar.close_price == 100.0
        assert len(footprint_bar.levels) == 4

    def test_total_bid_volume(self, footprint_bar):
        """Test total bid volume."""
        assert footprint_bar.total_bid_volume == 850.0  # 100 + 200 + 400 + 150

    def test_total_ask_volume(self, footprint_bar):
        """Test total ask volume."""
        assert footprint_bar.total_ask_volume == 700.0  # 300 + 150 + 200 + 50

    def test_bar_delta(self, footprint_bar):
        """Test bar delta."""
        assert footprint_bar.bar_delta == 150.0  # 850 - 700

    def test_is_bullish_bar(self, footprint_bar):
        """Test bullish bar detection."""
        assert footprint_bar.is_bullish_bar is True  # close > open

    def test_imbalance_levels(self, footprint_bar):
        """Test imbalance level detection."""
        imbalances = footprint_bar.get_imbalance_levels(ratio_threshold=2.0)
        # Price 100.5 has 150/50 = 3:1 bid imbalance
        assert (100.5, 'bid') in imbalances

    def test_absorption_levels(self, footprint_bar):
        """Test absorption level detection."""
        absorptions = footprint_bar.get_absorption_levels(min_volume=150)
        # Price 100.0 has 400 bid and 200 ask, both > 150
        assert 100.0 in absorptions


# =============================================================================
# OrderFlowSignal Tests
# =============================================================================

class TestOrderFlowSignal:
    """Tests for OrderFlowSignal class."""

    def test_creation(self, sample_timestamp):
        """Test signal creation."""
        signal = OrderFlowSignal(
            timestamp=sample_timestamp,
            signal_type=OrderFlowType.IMBALANCE,
            direction='bullish',
            price=100.0,
            strength=0.8,
            description="Test signal"
        )
        assert signal.signal_type == OrderFlowType.IMBALANCE
        assert signal.direction == 'bullish'

    def test_is_bullish(self, sample_timestamp):
        """Test bullish detection."""
        signal = OrderFlowSignal(
            timestamp=sample_timestamp,
            signal_type=OrderFlowType.IMBALANCE,
            direction='bullish',
            price=100.0,
            strength=0.8,
            description="Test"
        )
        assert signal.is_bullish is True

    def test_is_strong(self, sample_timestamp):
        """Test strong signal detection."""
        strong = OrderFlowSignal(
            timestamp=sample_timestamp,
            signal_type=OrderFlowType.BREAKOUT,
            direction='bullish',
            price=100.0,
            strength=0.9,
            description="Strong signal"
        )
        weak = OrderFlowSignal(
            timestamp=sample_timestamp,
            signal_type=OrderFlowType.BREAKOUT,
            direction='bullish',
            price=100.0,
            strength=0.5,
            description="Weak signal"
        )
        assert strong.is_strong is True
        assert weak.is_strong is False


class TestOrderFlowType:
    """Tests for OrderFlowType enum."""

    def test_all_types(self):
        """Test all order flow types exist."""
        types = [
            OrderFlowType.ABSORPTION,
            OrderFlowType.EXHAUSTION,
            OrderFlowType.IMBALANCE,
            OrderFlowType.DELTA_DIVERGENCE,
            OrderFlowType.BREAKOUT,
            OrderFlowType.ICEBERG,
            OrderFlowType.SWEEP,
        ]
        assert len(types) == 7

    def test_type_values(self):
        """Test type string values."""
        assert OrderFlowType.ABSORPTION.value == "absorption"
        assert OrderFlowType.BREAKOUT.value == "breakout"


# =============================================================================
# OrderFlowAnalyzer Tests
# =============================================================================

class TestOrderFlowAnalyzer:
    """Tests for OrderFlowAnalyzer class."""

    def test_creation(self):
        """Test analyzer creation."""
        analyzer = OrderFlowAnalyzer(tick_size=0.01)
        assert analyzer.tick_size == 0.01

    def test_add_volume_bar(self, volume_bar):
        """Test adding volume bar."""
        analyzer = OrderFlowAnalyzer()
        analyzer.add_volume_bar(volume_bar)
        assert len(analyzer._volume_bars) == 1

    def test_get_cumulative_delta(self, sample_timestamp):
        """Test cumulative delta calculation."""
        analyzer = OrderFlowAnalyzer()

        for i in range(5):
            bar = VolumeBar(
                timestamp=sample_timestamp + timedelta(minutes=i),
                price=100.0 + i * 0.1,
                total_volume=1000.0,
                buy_volume=600.0,
                sell_volume=400.0
            )
            analyzer.add_volume_bar(bar)

        delta = analyzer.get_cumulative_delta()
        assert len(delta.cumulative_deltas) == 5
        assert delta.cumulative_deltas[-1] == 1000.0  # 5 * 200

    def test_analyze_recent_flow(self, sample_timestamp):
        """Test recent flow analysis."""
        analyzer = OrderFlowAnalyzer()

        for i in range(20):
            bar = VolumeBar(
                timestamp=sample_timestamp + timedelta(minutes=i),
                price=100.0,
                total_volume=1000.0,
                buy_volume=600.0 if i % 2 == 0 else 400.0,
                sell_volume=400.0 if i % 2 == 0 else 600.0
            )
            analyzer.add_volume_bar(bar)

        analysis = analyzer.analyze_recent_flow()
        assert 'avg_delta' in analysis
        assert 'delta_trend' in analysis
        assert 'buy_pressure' in analysis
        assert 'bullish_bars' in analysis

    def test_analyze_empty(self):
        """Test analysis with no data."""
        analyzer = OrderFlowAnalyzer()
        analysis = analyzer.analyze_recent_flow()
        assert analysis['avg_delta'] == 0.0

    def test_detect_exhaustion_selling(self, sample_timestamp):
        """Test selling exhaustion detection."""
        analyzer = OrderFlowAnalyzer()

        # Prices declining, but delta improving (more buying)
        for i in range(15):
            bar = VolumeBar(
                timestamp=sample_timestamp + timedelta(minutes=i),
                price=100.0 - i * 0.1,  # Declining price
                total_volume=1000.0,
                buy_volume=400.0 + i * 20,  # Increasing buying
                sell_volume=600.0 - i * 20   # Decreasing selling
            )
            analyzer.add_volume_bar(bar)

        signal = analyzer.detect_exhaustion()
        assert signal is not None
        assert signal.signal_type == OrderFlowType.EXHAUSTION
        assert signal.direction == 'bullish'

    def test_detect_exhaustion_buying(self, sample_timestamp):
        """Test buying exhaustion detection."""
        analyzer = OrderFlowAnalyzer()

        # Prices rising, but delta declining (more selling)
        for i in range(15):
            bar = VolumeBar(
                timestamp=sample_timestamp + timedelta(minutes=i),
                price=100.0 + i * 0.1,  # Rising price
                total_volume=1000.0,
                buy_volume=600.0 - i * 20,  # Decreasing buying
                sell_volume=400.0 + i * 20   # Increasing selling
            )
            analyzer.add_volume_bar(bar)

        signal = analyzer.detect_exhaustion()
        assert signal is not None
        assert signal.signal_type == OrderFlowType.EXHAUSTION
        assert signal.direction == 'bearish'

    def test_detect_breakout(self, sample_timestamp):
        """Test breakout detection."""
        analyzer = OrderFlowAnalyzer()

        # Normal volume bars
        for i in range(19):
            bar = VolumeBar(
                timestamp=sample_timestamp + timedelta(minutes=i),
                price=100.0,
                total_volume=1000.0,
                buy_volume=500.0,
                sell_volume=500.0
            )
            analyzer.add_volume_bar(bar)

        # High volume breakout bar
        breakout_bar = VolumeBar(
            timestamp=sample_timestamp + timedelta(minutes=19),
            price=100.5,
            total_volume=3000.0,  # 3x average
            buy_volume=2000.0,
            sell_volume=1000.0
        )
        analyzer.add_volume_bar(breakout_bar)

        signal = analyzer.detect_breakout(volume_threshold=2.0)
        assert signal is not None
        assert signal.signal_type == OrderFlowType.BREAKOUT
        assert signal.direction == 'bullish'

    def test_clear_history(self, volume_bar):
        """Test clearing history."""
        analyzer = OrderFlowAnalyzer()
        analyzer.add_volume_bar(volume_bar)
        analyzer.clear_history()
        assert len(analyzer._volume_bars) == 0


# =============================================================================
# VolumeProfileAnalyzer Tests
# =============================================================================

class TestVolumeProfileAnalyzer:
    """Tests for VolumeProfileAnalyzer class."""

    def test_creation(self):
        """Test analyzer creation."""
        analyzer = VolumeProfileAnalyzer(num_levels=50)
        assert analyzer.num_levels == 50

    def test_build_profile(self, sample_prices, sample_volumes):
        """Test building volume profile."""
        analyzer = VolumeProfileAnalyzer(num_levels=20)
        profile = analyzer.build_profile(sample_prices, sample_volumes)

        assert len(profile.price_levels) == 20
        assert len(profile.volumes) == 20
        assert profile.total_volume > 0

    def test_build_profile_with_buy_sell(self, sample_dates):
        """Test profile with buy/sell volumes."""
        np.random.seed(42)
        prices = pd.Series(np.random.uniform(99, 101, len(sample_dates)), index=sample_dates)
        volumes = pd.Series(np.random.exponential(1000, len(sample_dates)), index=sample_dates)
        buy_vols = volumes * 0.6
        sell_vols = volumes * 0.4

        analyzer = VolumeProfileAnalyzer(num_levels=10)
        profile = analyzer.build_profile(prices, volumes, buy_vols, sell_vols)

        assert sum(profile.buy_volumes) > sum(profile.sell_volumes)

    def test_build_profile_single_price(self, sample_dates):
        """Test profile with single price level."""
        prices = pd.Series([100.0] * len(sample_dates), index=sample_dates)
        volumes = pd.Series([100.0] * len(sample_dates), index=sample_dates)

        analyzer = VolumeProfileAnalyzer()
        profile = analyzer.build_profile(prices, volumes)

        assert len(profile.price_levels) == 1
        assert profile.poc_price == 100.0

    def test_build_profile_empty(self):
        """Test profile with empty data."""
        prices = pd.Series([], dtype=float)
        volumes = pd.Series([], dtype=float)

        analyzer = VolumeProfileAnalyzer()
        profile = analyzer.build_profile(prices, volumes)

        assert len(profile.price_levels) == 0

    def test_find_support_resistance(self, sample_prices, sample_volumes):
        """Test support/resistance detection."""
        analyzer = VolumeProfileAnalyzer(num_levels=20)
        profile = analyzer.build_profile(sample_prices, sample_volumes)

        levels = analyzer.find_support_resistance(profile)
        assert 'support' in levels
        assert 'resistance' in levels
        assert 'poc' in levels


# =============================================================================
# OrderBookAnalyzer Tests
# =============================================================================

class TestOrderBookAnalyzer:
    """Tests for OrderBookAnalyzer class."""

    def test_creation(self):
        """Test analyzer creation."""
        analyzer = OrderBookAnalyzer(imbalance_threshold=0.3)
        assert analyzer.imbalance_threshold == 0.3

    def test_add_snapshot(self, order_book_snapshot):
        """Test adding snapshot."""
        analyzer = OrderBookAnalyzer()
        analyzer.add_snapshot(order_book_snapshot)
        assert len(analyzer._snapshots) == 1

    def test_analyze_imbalance(self, sample_timestamp, order_book_levels):
        """Test imbalance analysis."""
        analyzer = OrderBookAnalyzer()

        for i in range(10):
            snapshot = OrderBookSnapshot(
                timestamp=sample_timestamp + timedelta(seconds=i),
                symbol="AAPL",
                levels=order_book_levels,
                mid_price=100.0,
                spread=0.02
            )
            analyzer.add_snapshot(snapshot)

        analysis = analyzer.analyze_imbalance()
        assert 'current_imbalance' in analysis
        assert 'avg_imbalance' in analysis
        assert 'imbalance_trend' in analysis

    def test_analyze_imbalance_empty(self):
        """Test imbalance analysis with no data."""
        analyzer = OrderBookAnalyzer()
        analysis = analyzer.analyze_imbalance()
        assert analysis['current_imbalance'] == 0.0

    def test_detect_spoofing(self, sample_timestamp):
        """Test spoofing detection."""
        analyzer = OrderBookAnalyzer()

        # Add initial normal snapshots
        for i in range(4):
            snapshot = OrderBookSnapshot(
                timestamp=sample_timestamp + timedelta(seconds=i),
                symbol="AAPL",
                levels=[OrderBookLevel(price=100.0, bid_size=500, ask_size=500)],
                mid_price=100.0,
                spread=0.02
            )
            analyzer.add_snapshot(snapshot)

        # Add snapshot with large bid
        large_bid_snapshot = OrderBookSnapshot(
            timestamp=sample_timestamp + timedelta(seconds=4),
            symbol="AAPL",
            levels=[OrderBookLevel(price=100.0, bid_size=10000, ask_size=100)],
            mid_price=100.0,
            spread=0.02
        )
        analyzer.add_snapshot(large_bid_snapshot)

        # Add snapshot where large bid disappeared
        small_bid_snapshot = OrderBookSnapshot(
            timestamp=sample_timestamp + timedelta(seconds=5),
            symbol="AAPL",
            levels=[OrderBookLevel(price=100.0, bid_size=100, ask_size=100)],
            mid_price=100.0,
            spread=0.02
        )
        analyzer.add_snapshot(small_bid_snapshot)

        signal = analyzer.detect_spoofing()
        assert signal is not None
        assert signal.signal_type == OrderFlowType.ICEBERG

    def test_get_liquidity_analysis(self, order_book_snapshot):
        """Test liquidity analysis."""
        analyzer = OrderBookAnalyzer()

        for _ in range(5):
            analyzer.add_snapshot(order_book_snapshot)

        liquidity = analyzer.get_liquidity_analysis()
        assert 'avg_spread' in liquidity
        assert 'avg_depth' in liquidity
        assert 'liquidity_score' in liquidity

    def test_liquidity_analysis_empty(self):
        """Test liquidity analysis with no data."""
        analyzer = OrderBookAnalyzer()
        liquidity = analyzer.get_liquidity_analysis()
        assert liquidity['liquidity_score'] == 0.0

    def test_clear_history(self, order_book_snapshot):
        """Test clearing history."""
        analyzer = OrderBookAnalyzer()
        analyzer.add_snapshot(order_book_snapshot)
        analyzer.clear_history()
        assert len(analyzer._snapshots) == 0


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for order flow module."""

    def test_full_workflow(self, sample_timestamp, sample_prices, sample_volumes):
        """Test complete order flow analysis workflow."""
        # 1. Create analyzers
        flow_analyzer = OrderFlowAnalyzer()
        profile_analyzer = VolumeProfileAnalyzer(num_levels=20)
        book_analyzer = OrderBookAnalyzer()

        # 2. Add volume bars
        for i in range(50):
            bar = VolumeBar(
                timestamp=sample_timestamp + timedelta(minutes=i),
                price=100.0 + np.sin(i * 0.1),
                total_volume=1000.0 + np.random.uniform(-100, 100),
                buy_volume=500.0 + np.random.uniform(-50, 50),
                sell_volume=500.0 + np.random.uniform(-50, 50)
            )
            flow_analyzer.add_volume_bar(bar)

        # 3. Analyze flow
        flow_analysis = flow_analyzer.analyze_recent_flow()
        assert flow_analysis is not None

        # 4. Get cumulative delta
        cum_delta = flow_analyzer.get_cumulative_delta()
        assert len(cum_delta.cumulative_deltas) == 50

        # 5. Build volume profile
        profile = profile_analyzer.build_profile(sample_prices, sample_volumes)
        assert profile.poc_price > 0

        # 6. Find support/resistance
        sr_levels = profile_analyzer.find_support_resistance(profile)
        assert 'poc' in sr_levels

        # 7. Test exhaustion detection
        exhaustion = flow_analyzer.detect_exhaustion()
        # May or may not detect depending on data

        # 8. Test breakout detection
        breakout = flow_analyzer.detect_breakout()
        # May or may not detect depending on data

    def test_order_book_workflow(self, sample_timestamp):
        """Test order book analysis workflow."""
        analyzer = OrderBookAnalyzer()

        # Simulate order book evolution
        for i in range(20):
            # Varying imbalance
            bid_size = 500 + i * 20
            ask_size = 500 - i * 10

            levels = [
                OrderBookLevel(price=100.0, bid_size=bid_size, ask_size=ask_size),
                OrderBookLevel(price=100.01, bid_size=bid_size * 0.8, ask_size=ask_size * 1.2),
            ]

            snapshot = OrderBookSnapshot(
                timestamp=sample_timestamp + timedelta(seconds=i),
                symbol="TEST",
                levels=levels,
                mid_price=100.005,
                spread=0.01
            )
            analyzer.add_snapshot(snapshot)

        # Analyze
        imbalance = analyzer.analyze_imbalance()
        assert imbalance['imbalance_trend'] == 'increasing'  # Bids increasing relative to asks

        liquidity = analyzer.get_liquidity_analysis()
        assert liquidity['avg_depth'] > 0


class TestModuleImports:
    """Test module imports."""

    def test_all_imports(self):
        """Test all exports from module."""
        from src.orderflow import (
            OrderFlowType,
            VolumeBar,
            OrderBookLevel,
            OrderBookSnapshot,
            VolumeProfile,
            OrderFlowDelta,
            FootprintBar,
            OrderFlowAnalyzer,
            VolumeProfileAnalyzer,
            OrderBookAnalyzer,
            OrderFlowSignal,
        )

        assert OrderFlowType is not None
        assert VolumeBar is not None
        assert OrderFlowAnalyzer is not None
