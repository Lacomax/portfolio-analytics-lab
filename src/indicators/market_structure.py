"""
Market Structure Indicator (HH/HL/LH/LL)
========================================
Based on r/Daytrading consensus - this is THE MOST mentioned concept (134+ mentions)
by profitable traders. Pure price action analysis.

Methodology (from "Best Strategy After 3 Years" - 774 pts):
1. Identify swing highs and swing lows
2. Classify as: HH (Higher High), HL (Higher Low), LH (Lower High), LL (Lower Low)
3. Trend confirmed: HH + HL = Uptrend, LH + LL = Downtrend
4. Use as CONFIRMATION for other signals, not standalone entry

Key insight: "Price action tells you what IS happening, indicators tell you what WAS happening"
"""

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Tuple, Union

import numpy as np
import pandas as pd

ArrayLike = Union[np.ndarray, pd.Series]


class SwingType(Enum):
    """Type of swing point."""
    HIGH = "high"
    LOW = "low"


class StructureType(Enum):
    """Market structure classification."""
    HH = "HH"  # Higher High
    HL = "HL"  # Higher Low
    LH = "LH"  # Lower High
    LL = "LL"  # Lower Low


class MarketBias(Enum):
    """Overall market structure bias."""
    BULLISH = "BULLISH"      # 2+ HH or HL (uptrend confirmed)
    BEARISH = "BEARISH"      # 2+ LH or LL (downtrend confirmed)
    NEUTRAL = "NEUTRAL"      # Mixed or insufficient data


@dataclass
class SwingPoint:
    """A detected swing high or low."""
    index: int
    price: float
    swing_type: SwingType
    structure_type: Optional[StructureType] = None


@dataclass
class MarketStructureResult:
    """Result from market structure analysis."""
    swing_points: List[SwingPoint]  # All detected swings
    recent_structure: List[StructureType]  # Last N structure classifications
    bias: MarketBias               # Overall bias
    bullish_count: int             # Count of bullish structures (HH + HL)
    bearish_count: int             # Count of bearish structures (LH + LL)
    structure_score: int           # -100 to +100 based on structure
    confirms_direction: Optional[str]  # 'long', 'short', or None
    last_swing_high: Optional[float]
    last_swing_low: Optional[float]
    message: str


def _to_numpy(data: ArrayLike) -> np.ndarray:
    """Convert to numpy array."""
    if isinstance(data, pd.Series):
        return data.values
    return np.asarray(data)


def detect_swing_points(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    lookback: int = 5
) -> List[SwingPoint]:
    """
    Detect swing highs and swing lows.

    A swing high is a bar with the highest high compared to N bars on each side.
    A swing low is a bar with the lowest low compared to N bars on each side.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        lookback: Number of bars on each side to confirm swing

    Returns:
        List of SwingPoint objects
    """
    h = _to_numpy(high)
    l = _to_numpy(low)
    n = len(h)

    swing_points = []

    # We need at least lookback*2 + 1 bars to detect swings
    if n < lookback * 2 + 1:
        return swing_points

    for i in range(lookback, n - lookback):
        # Check for swing high
        is_swing_high = True
        for j in range(i - lookback, i + lookback + 1):
            if j != i and h[j] >= h[i]:
                is_swing_high = False
                break

        if is_swing_high:
            swing_points.append(SwingPoint(
                index=i,
                price=float(h[i]),
                swing_type=SwingType.HIGH
            ))

        # Check for swing low
        is_swing_low = True
        for j in range(i - lookback, i + lookback + 1):
            if j != i and l[j] <= l[i]:
                is_swing_low = False
                break

        if is_swing_low:
            swing_points.append(SwingPoint(
                index=i,
                price=float(l[i]),
                swing_type=SwingType.LOW
            ))

    # Sort by index
    swing_points.sort(key=lambda x: x.index)

    return swing_points


def classify_structure(swing_points: List[SwingPoint]) -> List[SwingPoint]:
    """
    Classify each swing point as HH/HL/LH/LL by comparing to previous swing of same type.

    Args:
        swing_points: List of detected swing points (sorted by index)

    Returns:
        Same list with structure_type filled in
    """
    if len(swing_points) < 2:
        return swing_points

    # Track last swing high and low for comparison
    last_high: Optional[SwingPoint] = None
    last_low: Optional[SwingPoint] = None

    for point in swing_points:
        if point.swing_type == SwingType.HIGH:
            if last_high is not None:
                if point.price > last_high.price:
                    point.structure_type = StructureType.HH
                else:
                    point.structure_type = StructureType.LH
            last_high = point
        else:  # SwingType.LOW
            if last_low is not None:
                if point.price > last_low.price:
                    point.structure_type = StructureType.HL
                else:
                    point.structure_type = StructureType.LL
            last_low = point

    return swing_points


def get_market_bias(
    swing_points: List[SwingPoint],
    min_swings_for_trend: int = 2
) -> Tuple[MarketBias, int, int]:
    """
    Determine overall market bias from structure.

    Args:
        swing_points: Classified swing points
        min_swings_for_trend: Minimum bullish/bearish structures to confirm trend

    Returns:
        Tuple of (bias, bullish_count, bearish_count)
    """
    # Get recent structures (last 6 swing points)
    recent = [p for p in swing_points[-6:] if p.structure_type is not None]

    bullish = sum(1 for p in recent if p.structure_type in [StructureType.HH, StructureType.HL])
    bearish = sum(1 for p in recent if p.structure_type in [StructureType.LH, StructureType.LL])

    if bullish >= min_swings_for_trend and bullish > bearish:
        return MarketBias.BULLISH, bullish, bearish
    elif bearish >= min_swings_for_trend and bearish > bullish:
        return MarketBias.BEARISH, bullish, bearish
    else:
        return MarketBias.NEUTRAL, bullish, bearish


def calculate_market_structure(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    swing_lookback: int = 5,
    min_swings_for_trend: int = 2,
    adx_value: Optional[float] = None,
    min_adx_for_structure: float = 20.0
) -> MarketStructureResult:
    """
    Full market structure analysis.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        swing_lookback: Bars on each side for swing detection
        min_swings_for_trend: Minimum structures for trend confirmation
        adx_value: Optional ADX value (disables analysis if too low)
        min_adx_for_structure: Minimum ADX for reliable structure analysis

    Returns:
        MarketStructureResult with full analysis
    """
    h = _to_numpy(high)
    l = _to_numpy(low)
    c = _to_numpy(close)

    # Check ADX if provided (choppy markets = unreliable structure)
    if adx_value is not None and adx_value < min_adx_for_structure:
        return MarketStructureResult(
            swing_points=[],
            recent_structure=[],
            bias=MarketBias.NEUTRAL,
            bullish_count=0,
            bearish_count=0,
            structure_score=0,
            confirms_direction=None,
            last_swing_high=None,
            last_swing_low=None,
            message=f"ADX too low ({adx_value:.1f} < {min_adx_for_structure}) - structure unreliable"
        )

    # Detect swing points
    swing_points = detect_swing_points(h, l, c, swing_lookback)

    if len(swing_points) < 2:
        return MarketStructureResult(
            swing_points=swing_points,
            recent_structure=[],
            bias=MarketBias.NEUTRAL,
            bullish_count=0,
            bearish_count=0,
            structure_score=0,
            confirms_direction=None,
            last_swing_high=None,
            last_swing_low=None,
            message="Insufficient swing points for structure analysis"
        )

    # Classify structure (HH/HL/LH/LL)
    swing_points = classify_structure(swing_points)

    # Get market bias
    bias, bullish_count, bearish_count = get_market_bias(swing_points, min_swings_for_trend)

    # Get recent structure types
    recent_structure = [p.structure_type for p in swing_points[-6:] if p.structure_type is not None]

    # Find last swing high and low
    last_swing_high = None
    last_swing_low = None
    for point in reversed(swing_points):
        if point.swing_type == SwingType.HIGH and last_swing_high is None:
            last_swing_high = point.price
        elif point.swing_type == SwingType.LOW and last_swing_low is None:
            last_swing_low = point.price
        if last_swing_high is not None and last_swing_low is not None:
            break

    # Calculate structure score (-100 to +100)
    # Based on recent bullish vs bearish structures
    if bullish_count + bearish_count > 0:
        structure_score = int(((bullish_count - bearish_count) / max(bullish_count + bearish_count, 1)) * 50)
    else:
        structure_score = 0

    # Bonus for consecutive same-direction structures
    if len(recent_structure) >= 2:
        last_two = recent_structure[-2:]
        if all(s in [StructureType.HH, StructureType.HL] for s in last_two):
            structure_score += 25  # Strong bullish
        elif all(s in [StructureType.LH, StructureType.LL] for s in last_two):
            structure_score -= 25  # Strong bearish

    # Clamp to range
    structure_score = max(-100, min(100, structure_score))

    # Determine direction confirmation
    confirms_direction = None
    if bias == MarketBias.BULLISH:
        confirms_direction = 'long'
    elif bias == MarketBias.BEARISH:
        confirms_direction = 'short'

    # Build message
    structure_str = ' '.join([s.value if s else '?' for s in recent_structure[-4:]])
    message = f"Structure: {structure_str} | Bias: {bias.value}"

    return MarketStructureResult(
        swing_points=swing_points,
        recent_structure=recent_structure,
        bias=bias,
        bullish_count=bullish_count,
        bearish_count=bearish_count,
        structure_score=structure_score,
        confirms_direction=confirms_direction,
        last_swing_high=last_swing_high,
        last_swing_low=last_swing_low,
        message=message
    )


def structure_confirms_trade(
    structure_result: MarketStructureResult,
    trade_direction: str
) -> bool:
    """
    Check if market structure confirms a potential trade direction.

    Args:
        structure_result: Market structure analysis result
        trade_direction: 'long' or 'short'

    Returns:
        True if structure confirms the trade direction
    """
    if structure_result.confirms_direction is None:
        return True  # Neutral structure doesn't block

    return structure_result.confirms_direction == trade_direction


def get_structure_multiplier(
    structure_result: MarketStructureResult,
    trade_direction: str,
    confirm_boost: float = 1.2,
    contradict_penalty: float = 0.7
) -> float:
    """
    Get position size multiplier based on structure alignment.

    Args:
        structure_result: Market structure analysis result
        trade_direction: 'long' or 'short'
        confirm_boost: Multiplier when structure confirms (default 1.2x)
        contradict_penalty: Multiplier when structure contradicts (default 0.7x)

    Returns:
        Position size multiplier
    """
    if structure_result.confirms_direction is None:
        return 1.0  # Neutral = no adjustment

    if structure_result.confirms_direction == trade_direction:
        return confirm_boost
    else:
        return contradict_penalty
