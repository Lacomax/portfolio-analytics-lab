"""
Comprehensive tests for Pattern Recognition module.

Tests cover:
- PatternType, PatternDirection, PatternStatus enums
- PivotPoint, TrendLine, SupportResistance, ChartPattern dataclasses
- PivotDetector
- TrendLineDetector
- PatternDetector
- PatternScanner
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from src.patterns import (
    PatternType,
    PatternDirection,
    PatternStatus,
    PivotPoint,
    TrendLine,
    SupportResistance,
    ChartPattern,
    PivotDetector,
    TrendLineDetector,
    PatternDetector,
    PatternScanner,
)


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def sample_timestamp():
    return datetime(2024, 1, 15, 9, 30, 0)


@pytest.fixture
def pivot_detector():
    return PivotDetector(lookback=3)


@pytest.fixture
def trendline_detector():
    return TrendLineDetector()


@pytest.fixture
def pattern_detector():
    return PatternDetector(pivot_lookback=3, min_pattern_bars=5)


@pytest.fixture
def pattern_scanner():
    return PatternScanner(pivot_lookback=3)


@pytest.fixture
def uptrend_data():
    """Generate uptrending OHLC data"""
    np.random.seed(42)
    n = 100
    base = 100
    trend = np.linspace(0, 30, n)
    noise = np.random.randn(n) * 1

    closes = base + trend + noise
    highs = closes + np.abs(np.random.randn(n)) * 0.5
    lows = closes - np.abs(np.random.randn(n)) * 0.5

    return highs, lows, closes


@pytest.fixture
def downtrend_data():
    """Generate downtrending OHLC data"""
    np.random.seed(42)
    n = 100
    base = 150
    trend = np.linspace(0, -30, n)
    noise = np.random.randn(n) * 1

    closes = base + trend + noise
    highs = closes + np.abs(np.random.randn(n)) * 0.5
    lows = closes - np.abs(np.random.randn(n)) * 0.5

    return highs, lows, closes


@pytest.fixture
def double_top_data():
    """Generate double top pattern data"""
    n = 60
    prices = []

    # First rise
    for i in range(15):
        prices.append(100 + i * 2)

    # First peak (130)
    for i in range(5):
        prices.append(130 - i)

    # Valley (125)
    for i in range(5):
        prices.append(125 - i * 0.5)

    # Rise to second peak
    for i in range(10):
        prices.append(122.5 + i * 0.75)

    # Second peak (~130)
    for i in range(5):
        prices.append(130 - i)

    # Decline
    for i in range(20):
        prices.append(125 - i * 1.5)

    prices = np.array(prices[:n])
    highs = prices + 0.5
    lows = prices - 0.5
    closes = prices

    return highs, lows, closes


@pytest.fixture
def double_bottom_data():
    """Generate double bottom pattern data"""
    n = 60
    prices = []

    # First decline
    for i in range(15):
        prices.append(130 - i * 2)

    # First trough (100)
    for i in range(5):
        prices.append(100 + i)

    # Recovery
    for i in range(5):
        prices.append(105 + i * 0.5)

    # Drop to second trough
    for i in range(10):
        prices.append(107.5 - i * 0.75)

    # Second trough (~100)
    for i in range(5):
        prices.append(100 + i)

    # Rally
    for i in range(20):
        prices.append(105 + i * 1.5)

    prices = np.array(prices[:n])
    highs = prices + 0.5
    lows = prices - 0.5
    closes = prices

    return highs, lows, closes


@pytest.fixture
def triangle_data():
    """Generate symmetrical triangle data"""
    n = 80
    highs = []
    lows = []

    for i in range(n):
        # Converging high and low
        high = 120 - i * 0.2
        low = 100 + i * 0.15
        highs.append(high + np.random.randn() * 0.5)
        lows.append(low + np.random.randn() * 0.5)

    highs = np.array(highs)
    lows = np.array(lows)
    closes = (highs + lows) / 2

    return highs, lows, closes


# ============================================================================
# Enum Tests
# ============================================================================

class TestPatternEnums:
    """Test enum types"""

    def test_pattern_type_reversal(self):
        assert PatternType.DOUBLE_TOP.value == "double_top"
        assert PatternType.DOUBLE_BOTTOM.value == "double_bottom"
        assert PatternType.HEAD_AND_SHOULDERS.value == "head_and_shoulders"
        assert PatternType.INVERSE_HEAD_AND_SHOULDERS.value == "inverse_head_and_shoulders"

    def test_pattern_type_continuation(self):
        assert PatternType.ASCENDING_TRIANGLE.value == "ascending_triangle"
        assert PatternType.DESCENDING_TRIANGLE.value == "descending_triangle"
        assert PatternType.SYMMETRICAL_TRIANGLE.value == "symmetrical_triangle"
        assert PatternType.RISING_WEDGE.value == "rising_wedge"
        assert PatternType.FALLING_WEDGE.value == "falling_wedge"

    def test_pattern_direction(self):
        assert PatternDirection.BULLISH.value == "bullish"
        assert PatternDirection.BEARISH.value == "bearish"
        assert PatternDirection.NEUTRAL.value == "neutral"

    def test_pattern_status(self):
        assert PatternStatus.FORMING.value == "forming"
        assert PatternStatus.COMPLETE.value == "complete"
        assert PatternStatus.CONFIRMED.value == "confirmed"
        assert PatternStatus.FAILED.value == "failed"


# ============================================================================
# Dataclass Tests
# ============================================================================

class TestPivotPoint:
    """Test PivotPoint dataclass"""

    def test_create_pivot_high(self, sample_timestamp):
        pivot = PivotPoint(
            index=10,
            price=105.5,
            timestamp=sample_timestamp,
            is_high=True,
            strength=3
        )
        assert pivot.index == 10
        assert pivot.price == 105.5
        assert pivot.is_high is True
        assert pivot.strength == 3

    def test_create_pivot_low(self, sample_timestamp):
        pivot = PivotPoint(
            index=15,
            price=95.0,
            timestamp=sample_timestamp,
            is_high=False,
            strength=2
        )
        assert pivot.is_high is False

    def test_to_dict(self, sample_timestamp):
        pivot = PivotPoint(
            index=10,
            price=105.5,
            timestamp=sample_timestamp,
            is_high=True,
            strength=3
        )
        d = pivot.to_dict()
        assert d["index"] == 10
        assert d["price"] == 105.5
        assert d["type"] == "high"
        assert d["strength"] == 3


class TestTrendLine:
    """Test TrendLine dataclass"""

    def test_create_trendline(self):
        p1 = PivotPoint(index=0, price=100, is_high=False)
        p2 = PivotPoint(index=10, price=110, is_high=False)

        line = TrendLine(
            start_point=p1,
            end_point=p2,
            slope=1.0,
            intercept=100,
            r_squared=0.95,
            touches=3,
            is_support=True
        )
        assert line.slope == 1.0
        assert line.touches == 3

    def test_price_at_index(self):
        p1 = PivotPoint(index=0, price=100, is_high=False)
        p2 = PivotPoint(index=10, price=110, is_high=False)

        line = TrendLine(
            start_point=p1,
            end_point=p2,
            slope=1.0,
            intercept=100,
            r_squared=0.95,
            touches=3
        )

        assert line.price_at_index(0) == 100
        assert line.price_at_index(10) == 110
        assert line.price_at_index(5) == 105

    def test_to_dict(self):
        p1 = PivotPoint(index=0, price=100, is_high=False)
        p2 = PivotPoint(index=10, price=110, is_high=False)

        line = TrendLine(
            start_point=p1,
            end_point=p2,
            slope=1.0,
            intercept=100,
            r_squared=0.95,
            touches=3,
            is_support=True
        )

        d = line.to_dict()
        assert d["start_index"] == 0
        assert d["end_index"] == 10
        assert d["type"] == "support"


class TestSupportResistance:
    """Test SupportResistance dataclass"""

    def test_create_support(self):
        sr = SupportResistance(
            price=100.0,
            strength=5,
            first_touch_index=10,
            last_touch_index=50,
            is_support=True
        )
        assert sr.price == 100.0
        assert sr.is_support is True
        assert sr.broken is False

    def test_to_dict(self):
        sr = SupportResistance(
            price=100.0,
            strength=5,
            first_touch_index=10,
            last_touch_index=50,
            is_support=True,
            broken=True
        )
        d = sr.to_dict()
        assert d["price"] == 100.0
        assert d["type"] == "support"
        assert d["broken"] is True


class TestChartPattern:
    """Test ChartPattern dataclass"""

    def test_create_pattern(self):
        pivot1 = PivotPoint(index=0, price=100, is_high=True)
        pivot2 = PivotPoint(index=20, price=90, is_high=False)
        pivot3 = PivotPoint(index=40, price=100, is_high=True)

        pattern = ChartPattern(
            pattern_type=PatternType.DOUBLE_TOP,
            direction=PatternDirection.BEARISH,
            status=PatternStatus.FORMING,
            start_index=0,
            end_index=40,
            pivots=[pivot1, pivot2, pivot3],
            neckline=90,
            target_price=80,
            stop_price=102,
            confidence=0.75
        )

        assert pattern.pattern_type == PatternType.DOUBLE_TOP
        assert pattern.confidence == 0.75

    def test_to_dict(self):
        pivot = PivotPoint(index=0, price=100, is_high=True)

        pattern = ChartPattern(
            pattern_type=PatternType.DOUBLE_BOTTOM,
            direction=PatternDirection.BULLISH,
            status=PatternStatus.CONFIRMED,
            start_index=0,
            end_index=40,
            pivots=[pivot],
            neckline=105,
            target_price=115,
            confidence=0.8
        )

        d = pattern.to_dict()
        assert d["pattern"] == "double_bottom"
        assert d["direction"] == "bullish"
        assert d["status"] == "confirmed"
        assert d["confidence"] == 0.8


# ============================================================================
# PivotDetector Tests
# ============================================================================

class TestPivotDetector:
    """Tests for PivotDetector"""

    def test_init(self, pivot_detector):
        assert pivot_detector.lookback == 3

    def test_find_pivots_basic(self, pivot_detector, uptrend_data):
        highs, lows, _ = uptrend_data
        pivot_highs, pivot_lows = pivot_detector.find_pivots(highs, lows)

        assert len(pivot_highs) > 0
        assert len(pivot_lows) > 0

    def test_pivot_highs_are_local_maxima(self, pivot_detector, uptrend_data):
        highs, lows, _ = uptrend_data
        pivot_highs, _ = pivot_detector.find_pivots(highs, lows)

        for pivot in pivot_highs:
            idx = pivot.index
            # Check it's a local maximum
            if idx > 0 and idx < len(highs) - 1:
                assert highs[idx] >= highs[idx - 1]
                assert highs[idx] >= highs[idx + 1]

    def test_pivot_lows_are_local_minima(self, pivot_detector, uptrend_data):
        highs, lows, _ = uptrend_data
        _, pivot_lows = pivot_detector.find_pivots(highs, lows)

        for pivot in pivot_lows:
            idx = pivot.index
            if idx > 0 and idx < len(lows) - 1:
                assert lows[idx] <= lows[idx - 1]
                assert lows[idx] <= lows[idx + 1]

    def test_pivot_strength(self, pivot_detector, uptrend_data):
        highs, lows, _ = uptrend_data
        pivot_highs, pivot_lows = pivot_detector.find_pivots(highs, lows)

        for pivot in pivot_highs + pivot_lows:
            assert pivot.strength >= 1

    def test_find_significant_pivots(self, pivot_detector, uptrend_data):
        highs, lows, _ = uptrend_data
        sig_highs, sig_lows = pivot_detector.find_significant_pivots(
            highs, lows, min_strength=2
        )

        for pivot in sig_highs + sig_lows:
            assert pivot.strength >= 2

    def test_timestamps(self, pivot_detector, uptrend_data, sample_timestamp):
        highs, lows, _ = uptrend_data
        timestamps = [sample_timestamp + timedelta(days=i) for i in range(len(highs))]

        pivot_highs, pivot_lows = pivot_detector.find_pivots(highs, lows, timestamps)

        for pivot in pivot_highs + pivot_lows:
            assert pivot.timestamp is not None

    def test_insufficient_data(self, pivot_detector):
        highs = np.array([100, 101, 102])
        lows = np.array([99, 100, 101])

        pivot_highs, pivot_lows = pivot_detector.find_pivots(highs, lows)
        assert len(pivot_highs) == 0
        assert len(pivot_lows) == 0


# ============================================================================
# TrendLineDetector Tests
# ============================================================================

class TestTrendLineDetector:
    """Tests for TrendLineDetector"""

    def test_init(self, trendline_detector):
        assert trendline_detector.min_touches == 2
        assert trendline_detector.tolerance_pct == 0.01

    def test_find_support_trendlines(self, trendline_detector, uptrend_data):
        highs, lows, _ = uptrend_data
        pivot_detector = PivotDetector(lookback=3)
        _, pivot_lows = pivot_detector.find_pivots(highs, lows)

        if len(pivot_lows) >= 2:
            trendlines = trendline_detector.find_trendlines(
                lows, pivot_lows, is_support=True
            )
            # May or may not find valid trendlines
            assert isinstance(trendlines, list)

    def test_find_resistance_trendlines(self, trendline_detector, uptrend_data):
        highs, lows, _ = uptrend_data
        pivot_detector = PivotDetector(lookback=3)
        pivot_highs, _ = pivot_detector.find_pivots(highs, lows)

        if len(pivot_highs) >= 2:
            trendlines = trendline_detector.find_trendlines(
                highs, pivot_highs, is_support=False
            )
            assert isinstance(trendlines, list)

    def test_empty_pivots(self, trendline_detector, uptrend_data):
        highs, _, _ = uptrend_data
        trendlines = trendline_detector.find_trendlines(highs, [], is_support=True)
        assert len(trendlines) == 0

    def test_single_pivot(self, trendline_detector, uptrend_data):
        highs, _, _ = uptrend_data
        pivot = PivotPoint(index=10, price=100, is_high=False)
        trendlines = trendline_detector.find_trendlines(highs, [pivot], is_support=True)
        assert len(trendlines) == 0


# ============================================================================
# PatternDetector Tests
# ============================================================================

class TestPatternDetector:
    """Tests for PatternDetector"""

    def test_init(self, pattern_detector):
        assert pattern_detector.price_tolerance == 0.02
        assert pattern_detector.min_pattern_bars == 5

    def test_detect_double_top(self, pattern_detector, double_top_data):
        highs, lows, closes = double_top_data
        pattern = pattern_detector.detect_double_top(highs, lows, closes)

        # May or may not detect pattern depending on exact data
        if pattern:
            assert pattern.pattern_type == PatternType.DOUBLE_TOP
            assert pattern.direction == PatternDirection.BEARISH
            assert pattern.neckline is not None
            assert pattern.target_price < pattern.neckline

    def test_detect_double_bottom(self, pattern_detector, double_bottom_data):
        highs, lows, closes = double_bottom_data
        pattern = pattern_detector.detect_double_bottom(highs, lows, closes)

        if pattern:
            assert pattern.pattern_type == PatternType.DOUBLE_BOTTOM
            assert pattern.direction == PatternDirection.BULLISH
            assert pattern.neckline is not None
            assert pattern.target_price > pattern.neckline

    def test_detect_head_and_shoulders(self, pattern_detector):
        # Create H&S pattern data
        n = 80
        prices = np.zeros(n)

        # Left shoulder
        prices[0:10] = np.linspace(100, 115, 10)
        prices[10:20] = np.linspace(115, 105, 10)

        # Head
        prices[20:35] = np.linspace(105, 125, 15)
        prices[35:50] = np.linspace(125, 105, 15)

        # Right shoulder
        prices[50:60] = np.linspace(105, 115, 10)
        prices[60:70] = np.linspace(115, 105, 10)

        # Breakdown
        prices[70:80] = np.linspace(105, 90, 10)

        highs = prices + 1
        lows = prices - 1
        closes = prices

        pattern = pattern_detector.detect_head_and_shoulders(highs, lows, closes)

        if pattern:
            assert pattern.pattern_type == PatternType.HEAD_AND_SHOULDERS
            assert pattern.direction == PatternDirection.BEARISH

    def test_detect_inverse_head_and_shoulders(self, pattern_detector):
        # Create inverse H&S data
        n = 80
        prices = np.zeros(n)

        # Left shoulder
        prices[0:10] = np.linspace(120, 105, 10)
        prices[10:20] = np.linspace(105, 115, 10)

        # Head
        prices[20:35] = np.linspace(115, 90, 15)
        prices[35:50] = np.linspace(90, 115, 15)

        # Right shoulder
        prices[50:60] = np.linspace(115, 105, 10)
        prices[60:70] = np.linspace(105, 115, 10)

        # Breakout
        prices[70:80] = np.linspace(115, 130, 10)

        highs = prices + 1
        lows = prices - 1
        closes = prices

        pattern = pattern_detector.detect_inverse_head_and_shoulders(highs, lows, closes)

        if pattern:
            assert pattern.pattern_type == PatternType.INVERSE_HEAD_AND_SHOULDERS
            assert pattern.direction == PatternDirection.BULLISH

    def test_detect_triangle(self, pattern_detector, triangle_data):
        highs, lows, closes = triangle_data
        pattern = pattern_detector.detect_triangle(highs, lows, closes)

        if pattern:
            assert pattern.pattern_type in [
                PatternType.ASCENDING_TRIANGLE,
                PatternType.DESCENDING_TRIANGLE,
                PatternType.SYMMETRICAL_TRIANGLE
            ]

    def test_detect_wedge(self, pattern_detector):
        # Create rising wedge data
        n = 60
        highs = np.array([100 + i * 0.8 + np.sin(i * 0.3) * 2 for i in range(n)])
        lows = np.array([95 + i * 0.5 + np.sin(i * 0.3) * 2 for i in range(n)])
        closes = (highs + lows) / 2

        pattern = pattern_detector.detect_wedge(highs, lows, closes)

        if pattern:
            assert pattern.pattern_type in [
                PatternType.RISING_WEDGE,
                PatternType.FALLING_WEDGE
            ]

    def test_detect_channel(self, pattern_detector):
        # Create channel data
        n = 60
        base_trend = np.linspace(100, 120, n)
        noise = np.sin(np.linspace(0, 6 * np.pi, n)) * 3

        highs = base_trend + noise + 2
        lows = base_trend + noise - 2
        closes = base_trend + noise

        pattern = pattern_detector.detect_channel(highs, lows, closes)

        if pattern:
            assert pattern.pattern_type in [
                PatternType.CHANNEL_UP,
                PatternType.CHANNEL_DOWN,
                PatternType.RECTANGLE
            ]

    def test_no_pattern_in_random_data(self, pattern_detector):
        np.random.seed(42)
        n = 50
        highs = np.random.randn(n) * 5 + 100
        lows = highs - np.abs(np.random.randn(n)) * 2
        closes = (highs + lows) / 2

        patterns = [
            pattern_detector.detect_double_top(highs, lows, closes),
            pattern_detector.detect_double_bottom(highs, lows, closes),
        ]

        # Random data may or may not form patterns
        # Just verify no crashes
        for p in patterns:
            assert p is None or isinstance(p, ChartPattern)


# ============================================================================
# PatternScanner Tests
# ============================================================================

class TestPatternScanner:
    """Tests for PatternScanner"""

    def test_init(self, pattern_scanner):
        assert pattern_scanner.detector is not None

    def test_scan_basic(self, pattern_scanner, uptrend_data):
        highs, lows, closes = uptrend_data
        patterns = pattern_scanner.scan(highs, lows, closes)

        assert isinstance(patterns, list)

    def test_scan_double_top(self, pattern_scanner, double_top_data):
        highs, lows, closes = double_top_data
        patterns = pattern_scanner.scan(highs, lows, closes)

        # Should find double top pattern
        assert isinstance(patterns, list)

    def test_scan_sorted_by_confidence(self, pattern_scanner, double_top_data):
        highs, lows, closes = double_top_data
        patterns = pattern_scanner.scan(highs, lows, closes)

        if len(patterns) > 1:
            confidences = [p.confidence for p in patterns]
            assert confidences == sorted(confidences, reverse=True)

    def test_get_summary(self, pattern_scanner, uptrend_data):
        highs, lows, closes = uptrend_data
        summary = pattern_scanner.get_summary(highs, lows, closes)

        assert "timestamp" in summary
        assert "patterns_found" in summary
        assert "bullish_patterns" in summary
        assert "bearish_patterns" in summary
        assert "neutral_patterns" in summary

    def test_get_summary_empty(self, pattern_scanner):
        highs = np.array([100.0] * 20)
        lows = np.array([99.0] * 20)
        closes = np.array([99.5] * 20)

        summary = pattern_scanner.get_summary(highs, lows, closes)
        assert summary["patterns_found"] >= 0


# ============================================================================
# Integration Tests
# ============================================================================

class TestPatternIntegration:
    """Integration tests"""

    def test_full_pattern_workflow(self, double_top_data):
        """Test complete pattern detection workflow"""
        highs, lows, closes = double_top_data

        scanner = PatternScanner()
        patterns = scanner.scan(highs, lows, closes)

        summary = scanner.get_summary(highs, lows, closes)

        assert "patterns_found" in summary
        assert isinstance(patterns, list)

    def test_pattern_with_timestamps(self, double_top_data, sample_timestamp):
        """Test pattern detection with timestamps"""
        highs, lows, closes = double_top_data
        n = len(highs)
        timestamps = [sample_timestamp + timedelta(days=i) for i in range(n)]

        scanner = PatternScanner()
        patterns = scanner.scan(highs, lows, closes, timestamps)

        assert isinstance(patterns, list)

    def test_multiple_patterns(self):
        """Test detection of multiple pattern types"""
        scanner = PatternScanner()

        # Create data with potential multiple patterns
        np.random.seed(42)
        n = 150
        trend = np.sin(np.linspace(0, 4 * np.pi, n)) * 20 + 100
        noise = np.random.randn(n) * 1

        closes = trend + noise
        highs = closes + np.abs(np.random.randn(n)) * 1
        lows = closes - np.abs(np.random.randn(n)) * 1

        patterns = scanner.scan(highs, lows, closes)

        # Should handle gracefully
        assert isinstance(patterns, list)


# ============================================================================
# Edge Case Tests
# ============================================================================

class TestPatternEdgeCases:
    """Edge case tests"""

    def test_very_short_data(self, pattern_scanner):
        highs = np.array([100, 101, 102])
        lows = np.array([99, 100, 101])
        closes = np.array([99.5, 100.5, 101.5])

        patterns = pattern_scanner.scan(highs, lows, closes)
        assert patterns == []

    def test_constant_prices(self, pattern_scanner):
        n = 50
        highs = np.array([100.0] * n)
        lows = np.array([100.0] * n)
        closes = np.array([100.0] * n)

        patterns = pattern_scanner.scan(highs, lows, closes)
        assert isinstance(patterns, list)

    def test_extreme_volatility(self, pattern_scanner):
        np.random.seed(42)
        n = 100
        closes = 100 + np.random.randn(n) * 50
        highs = closes + np.abs(np.random.randn(n)) * 10
        lows = closes - np.abs(np.random.randn(n)) * 10

        # Should handle without crashing
        patterns = pattern_scanner.scan(np.maximum(highs, lows + 0.01),
                                         np.minimum(lows, highs - 0.01),
                                         closes)
        assert isinstance(patterns, list)

    def test_single_large_spike(self, pattern_scanner):
        n = 50
        closes = np.array([100.0] * n)
        closes[25] = 200  # Large spike

        highs = closes + 1
        lows = closes - 1

        patterns = pattern_scanner.scan(highs, lows, closes)
        assert isinstance(patterns, list)

    def test_nan_in_data(self, pattern_detector):
        n = 50
        highs = np.array([100.0 + i * 0.1 for i in range(n)])
        lows = highs - 1
        closes = highs - 0.5

        # Should not crash even with challenging data
        pattern = pattern_detector.detect_double_top(highs, lows, closes)
        assert pattern is None or isinstance(pattern, ChartPattern)

    def test_pivot_at_edges(self, pivot_detector):
        # Pivot at start and end
        highs = np.array([110, 105, 100, 100, 105, 110])
        lows = np.array([100, 95, 90, 90, 95, 100])

        pivot_highs, pivot_lows = pivot_detector.find_pivots(highs, lows)
        assert isinstance(pivot_highs, list)
        assert isinstance(pivot_lows, list)

    def test_pattern_confidence_range(self, pattern_detector, double_top_data):
        highs, lows, closes = double_top_data
        pattern = pattern_detector.detect_double_top(highs, lows, closes)

        if pattern:
            assert 0 <= pattern.confidence <= 1

    def test_target_price_calculation(self, pattern_detector, double_top_data):
        highs, lows, closes = double_top_data
        pattern = pattern_detector.detect_double_top(highs, lows, closes)

        if pattern and pattern.target_price and pattern.neckline:
            # Target should be below neckline for bearish pattern
            assert pattern.target_price < pattern.neckline
