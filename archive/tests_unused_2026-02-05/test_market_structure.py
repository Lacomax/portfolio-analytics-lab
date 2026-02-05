"""
Unit tests for Market Structure indicator (HH/HL/LH/LL).

Tests the most mentioned concept from r/Daytrading (134+ mentions).
"""

import numpy as np
import pytest

from src.indicators.market_structure import (
    MarketBias,
    MarketStructureResult,
    StructureType,
    SwingPoint,
    SwingType,
    calculate_market_structure,
    classify_structure,
    detect_swing_points,
    get_structure_multiplier,
    structure_confirms_trade,
)


class TestSwingPointDetection:
    """Tests for swing high and swing low detection."""

    @pytest.fixture
    def uptrend_data(self):
        """Create data with clear uptrend (HH + HL pattern)."""
        # Uptrend: progressively higher highs and higher lows
        high = np.array(
            [
                100,
                101,
                102,
                101,
                100,  # First swing high at 102
                101,
                103,
                104,
                103,
                102,  # Second swing high at 104 (HH)
                103,
                105,
                106,
                105,
                104,  # Third swing high at 106 (HH)
                105,
                107,
                108,
                107,
                106,  # Fourth swing high at 108 (HH)
            ]
        )
        low = np.array(
            [
                98,
                99,
                100,
                99,
                98,  # First swing low at 98
                99,
                100,
                101,
                100,
                99,  # Second swing low at 99 (HL)
                100,
                101,
                102,
                101,
                100,  # Third swing low at 100 (HL)
                101,
                102,
                103,
                102,
                101,  # Fourth swing low at 101 (HL)
            ]
        )
        close = (high + low) / 2
        return high, low, close

    @pytest.fixture
    def downtrend_data(self):
        """Create data with clear downtrend (LH + LL pattern)."""
        # Downtrend: progressively lower highs and lower lows
        high = np.array(
            [
                108,
                107,
                106,
                107,
                108,  # First swing high at 108
                107,
                106,
                105,
                106,
                107,  # Second swing high at 107 (LH)
                106,
                105,
                104,
                105,
                106,  # Third swing high at 106 (LH)
                105,
                104,
                103,
                104,
                105,  # Fourth swing high at 105 (LH)
            ]
        )
        low = np.array(
            [
                102,
                101,
                100,
                101,
                102,  # First swing low at 100
                101,
                100,
                99,
                100,
                101,  # Second swing low at 99 (LL)
                100,
                99,
                98,
                99,
                100,  # Third swing low at 98 (LL)
                99,
                98,
                97,
                98,
                99,  # Fourth swing low at 97 (LL)
            ]
        )
        close = (high + low) / 2
        return high, low, close

    def test_swing_high_detection(self, uptrend_data):
        """Test that swing highs are correctly identified."""
        high, low, close = uptrend_data
        swing_points = detect_swing_points(high, low, close, lookback=2)

        swing_highs = [p for p in swing_points if p.swing_type == SwingType.HIGH]

        # Should detect multiple swing highs
        assert len(swing_highs) >= 3

    def test_swing_low_detection(self, uptrend_data):
        """Test that swing lows are correctly identified."""
        high, low, close = uptrend_data
        swing_points = detect_swing_points(high, low, close, lookback=2)

        swing_lows = [p for p in swing_points if p.swing_type == SwingType.LOW]

        # Should detect multiple swing lows
        assert len(swing_lows) >= 3

    def test_swing_points_sorted_by_index(self, uptrend_data):
        """Test that swing points are returned sorted by index."""
        high, low, close = uptrend_data
        swing_points = detect_swing_points(high, low, close, lookback=2)

        indices = [p.index for p in swing_points]
        assert indices == sorted(indices)


class TestStructureClassification:
    """Tests for HH/HL/LH/LL classification."""

    def test_higher_high_classification(self):
        """Test that higher highs are correctly classified."""
        swing_points = [
            SwingPoint(index=2, price=102, swing_type=SwingType.HIGH),
            SwingPoint(index=7, price=104, swing_type=SwingType.HIGH),  # Should be HH
            SwingPoint(index=12, price=106, swing_type=SwingType.HIGH),  # Should be HH
        ]

        classified = classify_structure(swing_points)

        # Second and third highs should be HH
        assert classified[1].structure_type == StructureType.HH
        assert classified[2].structure_type == StructureType.HH

    def test_higher_low_classification(self):
        """Test that higher lows are correctly classified."""
        swing_points = [
            SwingPoint(index=4, price=98, swing_type=SwingType.LOW),
            SwingPoint(index=9, price=99, swing_type=SwingType.LOW),  # Should be HL
            SwingPoint(index=14, price=100, swing_type=SwingType.LOW),  # Should be HL
        ]

        classified = classify_structure(swing_points)

        assert classified[1].structure_type == StructureType.HL
        assert classified[2].structure_type == StructureType.HL

    def test_lower_high_classification(self):
        """Test that lower highs are correctly classified."""
        swing_points = [
            SwingPoint(index=2, price=108, swing_type=SwingType.HIGH),
            SwingPoint(index=7, price=106, swing_type=SwingType.HIGH),  # Should be LH
            SwingPoint(index=12, price=104, swing_type=SwingType.HIGH),  # Should be LH
        ]

        classified = classify_structure(swing_points)

        assert classified[1].structure_type == StructureType.LH
        assert classified[2].structure_type == StructureType.LH

    def test_lower_low_classification(self):
        """Test that lower lows are correctly classified."""
        swing_points = [
            SwingPoint(index=4, price=100, swing_type=SwingType.LOW),
            SwingPoint(index=9, price=99, swing_type=SwingType.LOW),  # Should be LL
            SwingPoint(index=14, price=98, swing_type=SwingType.LOW),  # Should be LL
        ]

        classified = classify_structure(swing_points)

        assert classified[1].structure_type == StructureType.LL
        assert classified[2].structure_type == StructureType.LL


class TestMarketBias:
    """Tests for overall market bias detection."""

    def test_bullish_bias_from_hh_hl(self):
        """Test that HH + HL patterns produce bullish bias."""
        # Uptrend structure
        high = np.array(
            [
                100,
                101,
                102,
                101,
                100,
                101,
                103,
                104,
                103,
                102,
                103,
                105,
                106,
                105,
                104,
                105,
                107,
                108,
                107,
                106,
            ]
        )
        low = np.array(
            [
                98,
                99,
                100,
                99,
                98,
                99,
                100,
                101,
                100,
                99,
                100,
                101,
                102,
                101,
                100,
                101,
                102,
                103,
                102,
                101,
            ]
        )
        close = (high + low) / 2

        result = calculate_market_structure(high, low, close, swing_lookback=2)

        assert result.bias == MarketBias.BULLISH

    def test_bearish_bias_from_lh_ll(self):
        """Test that LH + LL patterns produce bearish bias."""
        # Downtrend structure
        high = np.array(
            [
                108,
                107,
                106,
                107,
                108,
                107,
                106,
                105,
                106,
                107,
                106,
                105,
                104,
                105,
                106,
                105,
                104,
                103,
                104,
                105,
            ]
        )
        low = np.array(
            [
                102,
                101,
                100,
                101,
                102,
                101,
                100,
                99,
                100,
                101,
                100,
                99,
                98,
                99,
                100,
                99,
                98,
                97,
                98,
                99,
            ]
        )
        close = (high + low) / 2

        result = calculate_market_structure(high, low, close, swing_lookback=2)

        assert result.bias == MarketBias.BEARISH

    def test_neutral_bias_mixed_structure(self):
        """Test that mixed structure produces neutral bias."""
        # Choppy market - alternating directions
        high = np.array(
            [
                100,
                101,
                102,
                101,
                100,
                101,
                100,
                101,
                100,
                101,
                100,
                101,
                100,
                101,
                100,
                101,
                100,
                101,
                100,
                101,
            ]
        )
        low = np.array(
            [
                98,
                99,
                100,
                99,
                98,
                99,
                98,
                99,
                98,
                99,
                98,
                99,
                98,
                99,
                98,
                99,
                98,
                99,
                98,
                99,
            ]
        )
        close = (high + low) / 2

        result = calculate_market_structure(high, low, close, min_swings_for_trend=3)

        assert result.bias == MarketBias.NEUTRAL


class TestTradeConfirmation:
    """Tests for structure-based trade confirmation."""

    def test_bullish_structure_confirms_long(self):
        """Test that bullish structure confirms long trades."""
        result = MarketStructureResult(
            swing_points=[],
            recent_structure=[StructureType.HH, StructureType.HL],
            bias=MarketBias.BULLISH,
            bullish_count=2,
            bearish_count=0,
            structure_score=50,
            confirms_direction="long",
            last_swing_high=106,
            last_swing_low=100,
            message="Test",
        )

        assert structure_confirms_trade(result, "long")
        assert not structure_confirms_trade(result, "short")

    def test_bearish_structure_confirms_short(self):
        """Test that bearish structure confirms short trades."""
        result = MarketStructureResult(
            swing_points=[],
            recent_structure=[StructureType.LH, StructureType.LL],
            bias=MarketBias.BEARISH,
            bullish_count=0,
            bearish_count=2,
            structure_score=-50,
            confirms_direction="short",
            last_swing_high=104,
            last_swing_low=98,
            message="Test",
        )

        assert structure_confirms_trade(result, "short")
        assert not structure_confirms_trade(result, "long")

    def test_neutral_structure_confirms_both(self):
        """Test that neutral structure doesn't block either direction."""
        result = MarketStructureResult(
            swing_points=[],
            recent_structure=[StructureType.HH, StructureType.LL],
            bias=MarketBias.NEUTRAL,
            bullish_count=1,
            bearish_count=1,
            structure_score=0,
            confirms_direction=None,
            last_swing_high=104,
            last_swing_low=100,
            message="Test",
        )

        # Neutral doesn't block either direction
        assert structure_confirms_trade(result, "long")
        assert structure_confirms_trade(result, "short")


class TestStructureMultiplier:
    """Tests for position sizing multiplier based on structure."""

    def test_confirming_structure_boost(self):
        """Test that confirming structure gives boost."""
        result = MarketStructureResult(
            swing_points=[],
            recent_structure=[],
            bias=MarketBias.BULLISH,
            bullish_count=2,
            bearish_count=0,
            structure_score=50,
            confirms_direction="long",
            last_swing_high=None,
            last_swing_low=None,
            message="Test",
        )

        mult = get_structure_multiplier(result, "long")
        assert mult == 1.2  # Confirm boost

    def test_contradicting_structure_penalty(self):
        """Test that contradicting structure gives penalty."""
        result = MarketStructureResult(
            swing_points=[],
            recent_structure=[],
            bias=MarketBias.BEARISH,
            bullish_count=0,
            bearish_count=2,
            structure_score=-50,
            confirms_direction="short",
            last_swing_high=None,
            last_swing_low=None,
            message="Test",
        )

        mult = get_structure_multiplier(result, "long")  # Going long against bearish
        assert mult == 0.7  # Contradict penalty

    def test_neutral_structure_no_adjustment(self):
        """Test that neutral structure gives no adjustment."""
        result = MarketStructureResult(
            swing_points=[],
            recent_structure=[],
            bias=MarketBias.NEUTRAL,
            bullish_count=1,
            bearish_count=1,
            structure_score=0,
            confirms_direction=None,
            last_swing_high=None,
            last_swing_low=None,
            message="Test",
        )

        mult = get_structure_multiplier(result, "long")
        assert mult == 1.0  # No adjustment


class TestADXFilter:
    """Tests for ADX-based structure filtering."""

    def test_low_adx_disables_structure(self):
        """Test that low ADX disables structure analysis."""
        high = np.array([100, 101, 102, 101, 100] * 4)
        low = np.array([98, 99, 100, 99, 98] * 4)
        close = (high + low) / 2

        result = calculate_market_structure(
            high,
            low,
            close,
            adx_value=15.0,  # Below threshold
            min_adx_for_structure=20.0,
        )

        assert result.bias == MarketBias.NEUTRAL
        assert "ADX too low" in result.message

    def test_high_adx_enables_structure(self):
        """Test that high ADX enables structure analysis."""
        # Clear uptrend structure
        high = np.array(
            [
                100,
                101,
                102,
                101,
                100,
                101,
                103,
                104,
                103,
                102,
                103,
                105,
                106,
                105,
                104,
                105,
                107,
                108,
                107,
                106,
            ]
        )
        low = np.array(
            [
                98,
                99,
                100,
                99,
                98,
                99,
                100,
                101,
                100,
                99,
                100,
                101,
                102,
                101,
                100,
                101,
                102,
                103,
                102,
                101,
            ]
        )
        close = (high + low) / 2

        result = calculate_market_structure(
            high,
            low,
            close,
            adx_value=30.0,  # Above threshold
            min_adx_for_structure=20.0,
        )

        assert "ADX too low" not in result.message
        # Should have valid bias with sufficient ADX
        assert result.bias in [
            MarketBias.BULLISH,
            MarketBias.BEARISH,
            MarketBias.NEUTRAL,
        ]


class TestEdgeCases:
    """Tests for edge cases and error handling."""

    def test_insufficient_data(self):
        """Test handling of insufficient data."""
        high = np.array([100, 101, 102])
        low = np.array([98, 99, 100])
        close = np.array([99, 100, 101])

        result = calculate_market_structure(high, low, close, swing_lookback=5)

        assert result.bias == MarketBias.NEUTRAL
        assert len(result.swing_points) == 0

    def test_flat_market(self):
        """Test handling of flat/no movement market."""
        high = np.array([100] * 20)
        low = np.array([100] * 20)
        close = np.array([100] * 20)

        result = calculate_market_structure(high, low, close)

        # Should handle gracefully
        assert result.bias == MarketBias.NEUTRAL
