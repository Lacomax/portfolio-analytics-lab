"""
Chart Pattern Detector
======================
Comprehensive chart pattern recognition for technical analysis.

Detects classic patterns including reversal and continuation patterns,
calculates price targets, and assesses pattern quality.
"""

import numpy as np
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Union
from scipy import stats
from scipy.signal import argrelextrema
import logging

logger = logging.getLogger(__name__)


class PatternType(Enum):
    """Types of chart patterns"""
    # Reversal patterns
    DOUBLE_TOP = "double_top"
    DOUBLE_BOTTOM = "double_bottom"
    HEAD_AND_SHOULDERS = "head_and_shoulders"
    INVERSE_HEAD_AND_SHOULDERS = "inverse_head_and_shoulders"
    TRIPLE_TOP = "triple_top"
    TRIPLE_BOTTOM = "triple_bottom"
    ROUNDING_TOP = "rounding_top"
    ROUNDING_BOTTOM = "rounding_bottom"

    # Continuation patterns
    ASCENDING_TRIANGLE = "ascending_triangle"
    DESCENDING_TRIANGLE = "descending_triangle"
    SYMMETRICAL_TRIANGLE = "symmetrical_triangle"
    RISING_WEDGE = "rising_wedge"
    FALLING_WEDGE = "falling_wedge"
    BULL_FLAG = "bull_flag"
    BEAR_FLAG = "bear_flag"
    RECTANGLE = "rectangle"
    CHANNEL_UP = "channel_up"
    CHANNEL_DOWN = "channel_down"


class PatternDirection(Enum):
    """Pattern direction implication"""
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class PatternStatus(Enum):
    """Pattern completion status"""
    FORMING = "forming"
    COMPLETE = "complete"
    CONFIRMED = "confirmed"  # Breakout occurred
    FAILED = "failed"


@dataclass
class PivotPoint:
    """Local high or low point"""
    index: int
    price: float
    timestamp: Optional[datetime] = None
    is_high: bool = True
    strength: int = 1  # How many bars on each side confirm this pivot

    def to_dict(self) -> Dict:
        return {
            "index": self.index,
            "price": self.price,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "type": "high" if self.is_high else "low",
            "strength": self.strength
        }


@dataclass
class TrendLine:
    """A trend line connecting pivot points"""
    start_point: PivotPoint
    end_point: PivotPoint
    slope: float
    intercept: float
    r_squared: float  # Goodness of fit
    touches: int  # Number of price touches
    is_support: bool = True

    def price_at_index(self, index: int) -> float:
        """Calculate trendline price at given index"""
        return self.slope * index + self.intercept

    def to_dict(self) -> Dict:
        return {
            "start_index": self.start_point.index,
            "end_index": self.end_point.index,
            "slope": round(self.slope, 6),
            "r_squared": round(self.r_squared, 4),
            "touches": self.touches,
            "type": "support" if self.is_support else "resistance"
        }


@dataclass
class SupportResistance:
    """Support or resistance level"""
    price: float
    strength: int  # Number of touches
    first_touch_index: int
    last_touch_index: int
    is_support: bool
    broken: bool = False

    def to_dict(self) -> Dict:
        return {
            "price": round(self.price, 2),
            "strength": self.strength,
            "type": "support" if self.is_support else "resistance",
            "broken": self.broken
        }


@dataclass
class ChartPattern:
    """Detected chart pattern"""
    pattern_type: PatternType
    direction: PatternDirection
    status: PatternStatus
    start_index: int
    end_index: int
    pivots: List[PivotPoint]
    neckline: Optional[float] = None
    target_price: Optional[float] = None
    stop_price: Optional[float] = None
    confidence: float = 0.0  # 0-1 confidence score
    metadata: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "pattern": self.pattern_type.value,
            "direction": self.direction.value,
            "status": self.status.value,
            "start_index": self.start_index,
            "end_index": self.end_index,
            "pivot_count": len(self.pivots),
            "neckline": round(self.neckline, 2) if self.neckline else None,
            "target": round(self.target_price, 2) if self.target_price else None,
            "stop": round(self.stop_price, 2) if self.stop_price else None,
            "confidence": round(self.confidence, 2),
            "metadata": self.metadata
        }


class PivotDetector:
    """
    Detect pivot points (local highs and lows) in price data.

    Uses multiple methods for robust pivot detection.
    """

    def __init__(self, lookback: int = 5):
        """
        Initialize pivot detector.

        Args:
            lookback: Number of bars on each side to confirm pivot
        """
        self.lookback = lookback

    def find_pivots(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        timestamps: Optional[List[datetime]] = None
    ) -> Tuple[List[PivotPoint], List[PivotPoint]]:
        """
        Find pivot highs and lows.

        Args:
            highs: Array of high prices
            lows: Array of low prices
            timestamps: Optional list of timestamps

        Returns:
            (pivot_highs, pivot_lows)
        """
        if len(highs) < self.lookback * 2 + 1:
            return [], []

        # Find local maxima and minima
        high_indices = argrelextrema(highs, np.greater_equal, order=self.lookback)[0]
        low_indices = argrelextrema(lows, np.less_equal, order=self.lookback)[0]

        pivot_highs = []
        pivot_lows = []

        for idx in high_indices:
            ts = timestamps[idx] if timestamps else None
            strength = self._calculate_strength(highs, idx, is_high=True)
            pivot_highs.append(PivotPoint(
                index=int(idx),
                price=float(highs[idx]),
                timestamp=ts,
                is_high=True,
                strength=strength
            ))

        for idx in low_indices:
            ts = timestamps[idx] if timestamps else None
            strength = self._calculate_strength(lows, idx, is_high=False)
            pivot_lows.append(PivotPoint(
                index=int(idx),
                price=float(lows[idx]),
                timestamp=ts,
                is_high=False,
                strength=strength
            ))

        return pivot_highs, pivot_lows

    def _calculate_strength(
        self,
        prices: np.ndarray,
        index: int,
        is_high: bool
    ) -> int:
        """Calculate pivot strength based on surrounding prices"""
        strength = 0
        n = len(prices)

        for offset in range(1, min(20, n)):
            left_idx = index - offset
            right_idx = index + offset

            if left_idx < 0 or right_idx >= n:
                break

            if is_high:
                if prices[left_idx] < prices[index] and prices[right_idx] < prices[index]:
                    strength += 1
                else:
                    break
            else:
                if prices[left_idx] > prices[index] and prices[right_idx] > prices[index]:
                    strength += 1
                else:
                    break

        return max(1, strength)

    def find_significant_pivots(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        min_strength: int = 3,
        timestamps: Optional[List[datetime]] = None
    ) -> Tuple[List[PivotPoint], List[PivotPoint]]:
        """Find only significant pivots above minimum strength"""
        pivot_highs, pivot_lows = self.find_pivots(highs, lows, timestamps)

        significant_highs = [p for p in pivot_highs if p.strength >= min_strength]
        significant_lows = [p for p in pivot_lows if p.strength >= min_strength]

        return significant_highs, significant_lows


class TrendLineDetector:
    """
    Detect trend lines from pivot points.

    Fits lines through pivot points and validates with price touches.
    """

    def __init__(
        self,
        min_touches: int = 2,
        tolerance_pct: float = 0.01
    ):
        """
        Initialize trend line detector.

        Args:
            min_touches: Minimum touches to validate trendline
            tolerance_pct: Price tolerance for touches (1% default)
        """
        self.min_touches = min_touches
        self.tolerance_pct = tolerance_pct

    def find_trendlines(
        self,
        prices: np.ndarray,
        pivots: List[PivotPoint],
        is_support: bool = True
    ) -> List[TrendLine]:
        """
        Find valid trendlines through pivot points.

        Args:
            prices: Price array (lows for support, highs for resistance)
            pivots: List of pivot points
            is_support: True for support lines, False for resistance

        Returns:
            List of valid TrendLine objects
        """
        if len(pivots) < 2:
            return []

        trendlines = []

        # Try all combinations of pivot pairs
        for i in range(len(pivots)):
            for j in range(i + 1, len(pivots)):
                p1, p2 = pivots[i], pivots[j]

                # Calculate line parameters
                if p2.index == p1.index:
                    continue

                slope = (p2.price - p1.price) / (p2.index - p1.index)
                intercept = p1.price - slope * p1.index

                # Check validity and count touches
                touches, r_squared = self._validate_trendline(
                    prices, slope, intercept, is_support
                )

                if touches >= self.min_touches:
                    trendlines.append(TrendLine(
                        start_point=p1,
                        end_point=p2,
                        slope=slope,
                        intercept=intercept,
                        r_squared=r_squared,
                        touches=touches,
                        is_support=is_support
                    ))

        # Sort by touches and quality
        trendlines.sort(key=lambda x: (x.touches, x.r_squared), reverse=True)

        return trendlines

    def _validate_trendline(
        self,
        prices: np.ndarray,
        slope: float,
        intercept: float,
        is_support: bool
    ) -> Tuple[int, float]:
        """Validate trendline and count touches"""
        touches = 0
        errors = []

        for i, price in enumerate(prices):
            line_price = slope * i + intercept
            tolerance = line_price * self.tolerance_pct

            if is_support:
                # Support: price should be at or above line
                if abs(price - line_price) <= tolerance:
                    touches += 1
                if price < line_price - tolerance:
                    # Price broke below support
                    return 0, 0
            else:
                # Resistance: price should be at or below line
                if abs(price - line_price) <= tolerance:
                    touches += 1
                if price > line_price + tolerance:
                    # Price broke above resistance
                    return 0, 0

            errors.append((price - line_price) ** 2)

        # Calculate R-squared
        if len(errors) > 0:
            ss_res = sum(errors)
            ss_tot = sum((p - np.mean(prices)) ** 2 for p in prices)
            r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
        else:
            r_squared = 0

        return touches, max(0, r_squared)


class PatternDetector:
    """
    Detect specific chart patterns.

    Identifies reversal and continuation patterns from price data.
    """

    def __init__(
        self,
        pivot_lookback: int = 5,
        price_tolerance: float = 0.02,
        min_pattern_bars: int = 10
    ):
        """
        Initialize pattern detector.

        Args:
            pivot_lookback: Lookback for pivot detection
            price_tolerance: Tolerance for price comparisons (2%)
            min_pattern_bars: Minimum bars for valid pattern
        """
        self.pivot_detector = PivotDetector(lookback=pivot_lookback)
        self.trendline_detector = TrendLineDetector()
        self.price_tolerance = price_tolerance
        self.min_pattern_bars = min_pattern_bars

    def detect_double_top(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Optional[ChartPattern]:
        """
        Detect double top pattern.

        Pattern: Two roughly equal highs with a valley between.
        """
        pivot_highs, pivot_lows = self.pivot_detector.find_pivots(highs, lows)

        if len(pivot_highs) < 2 or len(pivot_lows) < 1:
            return None

        # Find two peaks at similar levels
        for i in range(len(pivot_highs) - 1):
            for j in range(i + 1, len(pivot_highs)):
                peak1, peak2 = pivot_highs[i], pivot_highs[j]

                # Check peaks are at similar levels
                price_diff = abs(peak1.price - peak2.price) / peak1.price
                if price_diff > self.price_tolerance:
                    continue

                # Must have enough separation
                if peak2.index - peak1.index < self.min_pattern_bars:
                    continue

                # Find valley between peaks
                valley = self._find_valley_between(pivot_lows, peak1.index, peak2.index)
                if not valley:
                    continue

                # Validate pattern structure
                if valley.price >= min(peak1.price, peak2.price) * 0.95:
                    continue  # Valley too shallow

                # Calculate neckline and target
                neckline = valley.price
                pattern_height = max(peak1.price, peak2.price) - neckline
                target = neckline - pattern_height

                # Check if pattern is confirmed (price broke neckline)
                status = PatternStatus.FORMING
                if len(closes) > peak2.index:
                    recent_close = closes[-1]
                    if recent_close < neckline:
                        status = PatternStatus.CONFIRMED

                confidence = self._calculate_pattern_confidence(
                    [peak1, valley, peak2], highs, lows
                )

                return ChartPattern(
                    pattern_type=PatternType.DOUBLE_TOP,
                    direction=PatternDirection.BEARISH,
                    status=status,
                    start_index=peak1.index,
                    end_index=peak2.index,
                    pivots=[peak1, valley, peak2],
                    neckline=neckline,
                    target_price=target,
                    stop_price=max(peak1.price, peak2.price) * 1.01,
                    confidence=confidence,
                    metadata={"pattern_height": pattern_height}
                )

        return None

    def detect_double_bottom(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Optional[ChartPattern]:
        """
        Detect double bottom pattern.

        Pattern: Two roughly equal lows with a peak between.
        """
        pivot_highs, pivot_lows = self.pivot_detector.find_pivots(highs, lows)

        if len(pivot_lows) < 2 or len(pivot_highs) < 1:
            return None

        for i in range(len(pivot_lows) - 1):
            for j in range(i + 1, len(pivot_lows)):
                trough1, trough2 = pivot_lows[i], pivot_lows[j]

                # Check troughs are at similar levels
                price_diff = abs(trough1.price - trough2.price) / trough1.price
                if price_diff > self.price_tolerance:
                    continue

                if trough2.index - trough1.index < self.min_pattern_bars:
                    continue

                # Find peak between troughs
                peak = self._find_peak_between(pivot_highs, trough1.index, trough2.index)
                if not peak:
                    continue

                if peak.price <= max(trough1.price, trough2.price) * 1.05:
                    continue

                neckline = peak.price
                pattern_height = neckline - min(trough1.price, trough2.price)
                target = neckline + pattern_height

                status = PatternStatus.FORMING
                if len(closes) > trough2.index:
                    if closes[-1] > neckline:
                        status = PatternStatus.CONFIRMED

                confidence = self._calculate_pattern_confidence(
                    [trough1, peak, trough2], highs, lows
                )

                return ChartPattern(
                    pattern_type=PatternType.DOUBLE_BOTTOM,
                    direction=PatternDirection.BULLISH,
                    status=status,
                    start_index=trough1.index,
                    end_index=trough2.index,
                    pivots=[trough1, peak, trough2],
                    neckline=neckline,
                    target_price=target,
                    stop_price=min(trough1.price, trough2.price) * 0.99,
                    confidence=confidence
                )

        return None

    def detect_head_and_shoulders(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Optional[ChartPattern]:
        """
        Detect head and shoulders pattern.

        Pattern: Three peaks where middle is highest (head) and outer two
        are lower and roughly equal (shoulders).
        """
        pivot_highs, pivot_lows = self.pivot_detector.find_pivots(highs, lows)

        if len(pivot_highs) < 3 or len(pivot_lows) < 2:
            return None

        for i in range(len(pivot_highs) - 2):
            left_shoulder = pivot_highs[i]
            head = pivot_highs[i + 1]
            right_shoulder = pivot_highs[i + 2]

            # Head must be higher than shoulders
            if head.price <= left_shoulder.price or head.price <= right_shoulder.price:
                continue

            # Shoulders should be at similar levels
            shoulder_diff = abs(left_shoulder.price - right_shoulder.price) / left_shoulder.price
            if shoulder_diff > self.price_tolerance * 2:
                continue

            # Find neckline troughs
            left_trough = self._find_valley_between(pivot_lows, left_shoulder.index, head.index)
            right_trough = self._find_valley_between(pivot_lows, head.index, right_shoulder.index)

            if not left_trough or not right_trough:
                continue

            # Calculate neckline (line through troughs)
            neckline_slope = (right_trough.price - left_trough.price) / (right_trough.index - left_trough.index)
            neckline_at_right = left_trough.price + neckline_slope * (right_shoulder.index - left_trough.index)

            pattern_height = head.price - (left_trough.price + right_trough.price) / 2
            target = neckline_at_right - pattern_height

            status = PatternStatus.FORMING
            if len(closes) > right_shoulder.index:
                current_neckline = left_trough.price + neckline_slope * (len(closes) - 1 - left_trough.index)
                if closes[-1] < current_neckline:
                    status = PatternStatus.CONFIRMED

            pivots = [left_shoulder, left_trough, head, right_trough, right_shoulder]
            confidence = self._calculate_pattern_confidence(pivots, highs, lows)

            return ChartPattern(
                pattern_type=PatternType.HEAD_AND_SHOULDERS,
                direction=PatternDirection.BEARISH,
                status=status,
                start_index=left_shoulder.index,
                end_index=right_shoulder.index,
                pivots=pivots,
                neckline=(left_trough.price + right_trough.price) / 2,
                target_price=target,
                stop_price=head.price * 1.01,
                confidence=confidence,
                metadata={"neckline_slope": neckline_slope}
            )

        return None

    def detect_inverse_head_and_shoulders(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Optional[ChartPattern]:
        """Detect inverse head and shoulders (bullish reversal)"""
        pivot_highs, pivot_lows = self.pivot_detector.find_pivots(highs, lows)

        if len(pivot_lows) < 3 or len(pivot_highs) < 2:
            return None

        for i in range(len(pivot_lows) - 2):
            left_shoulder = pivot_lows[i]
            head = pivot_lows[i + 1]
            right_shoulder = pivot_lows[i + 2]

            # Head must be lower than shoulders
            if head.price >= left_shoulder.price or head.price >= right_shoulder.price:
                continue

            shoulder_diff = abs(left_shoulder.price - right_shoulder.price) / left_shoulder.price
            if shoulder_diff > self.price_tolerance * 2:
                continue

            left_peak = self._find_peak_between(pivot_highs, left_shoulder.index, head.index)
            right_peak = self._find_peak_between(pivot_highs, head.index, right_shoulder.index)

            if not left_peak or not right_peak:
                continue

            neckline_slope = (right_peak.price - left_peak.price) / (right_peak.index - left_peak.index)
            neckline_at_right = left_peak.price + neckline_slope * (right_shoulder.index - left_peak.index)

            pattern_height = (left_peak.price + right_peak.price) / 2 - head.price
            target = neckline_at_right + pattern_height

            status = PatternStatus.FORMING
            if len(closes) > right_shoulder.index:
                current_neckline = left_peak.price + neckline_slope * (len(closes) - 1 - left_peak.index)
                if closes[-1] > current_neckline:
                    status = PatternStatus.CONFIRMED

            pivots = [left_shoulder, left_peak, head, right_peak, right_shoulder]
            confidence = self._calculate_pattern_confidence(pivots, highs, lows)

            return ChartPattern(
                pattern_type=PatternType.INVERSE_HEAD_AND_SHOULDERS,
                direction=PatternDirection.BULLISH,
                status=status,
                start_index=left_shoulder.index,
                end_index=right_shoulder.index,
                pivots=pivots,
                neckline=(left_peak.price + right_peak.price) / 2,
                target_price=target,
                stop_price=head.price * 0.99,
                confidence=confidence
            )

        return None

    def detect_triangle(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Optional[ChartPattern]:
        """
        Detect triangle patterns (ascending, descending, symmetrical).
        """
        pivot_highs, pivot_lows = self.pivot_detector.find_pivots(highs, lows)

        if len(pivot_highs) < 2 or len(pivot_lows) < 2:
            return None

        # Fit trendlines to highs and lows
        if len(pivot_highs) >= 2:
            # Calculate slopes
            high_prices = [p.price for p in pivot_highs[-4:]]
            high_indices = [p.index for p in pivot_highs[-4:]]

            if len(high_prices) >= 2:
                high_slope, _, _, _, _ = stats.linregress(high_indices, high_prices)
            else:
                return None
        else:
            return None

        if len(pivot_lows) >= 2:
            low_prices = [p.price for p in pivot_lows[-4:]]
            low_indices = [p.index for p in pivot_lows[-4:]]

            if len(low_prices) >= 2:
                low_slope, _, _, _, _ = stats.linregress(low_indices, low_prices)
            else:
                return None
        else:
            return None

        # Classify triangle type
        pattern_type = None
        direction = PatternDirection.NEUTRAL

        # Ascending: flat resistance, rising support
        if abs(high_slope) < 0.001 and low_slope > 0.001:
            pattern_type = PatternType.ASCENDING_TRIANGLE
            direction = PatternDirection.BULLISH

        # Descending: falling resistance, flat support
        elif high_slope < -0.001 and abs(low_slope) < 0.001:
            pattern_type = PatternType.DESCENDING_TRIANGLE
            direction = PatternDirection.BEARISH

        # Symmetrical: converging trendlines
        elif high_slope < 0 and low_slope > 0:
            pattern_type = PatternType.SYMMETRICAL_TRIANGLE
            direction = PatternDirection.NEUTRAL

        if not pattern_type:
            return None

        start_idx = min(pivot_highs[0].index, pivot_lows[0].index)
        end_idx = max(pivot_highs[-1].index, pivot_lows[-1].index)

        # Calculate apex and target
        if high_slope != low_slope:
            avg_high = np.mean(high_prices)
            avg_low = np.mean(low_prices)
            pattern_height = avg_high - avg_low

            if direction == PatternDirection.BULLISH:
                target = avg_high + pattern_height * 0.7
            elif direction == PatternDirection.BEARISH:
                target = avg_low - pattern_height * 0.7
            else:
                target = None
        else:
            target = None

        pivots = pivot_highs[-2:] + pivot_lows[-2:]
        confidence = self._calculate_triangle_confidence(high_slope, low_slope, pivots)

        return ChartPattern(
            pattern_type=pattern_type,
            direction=direction,
            status=PatternStatus.FORMING,
            start_index=start_idx,
            end_index=end_idx,
            pivots=pivots,
            target_price=target,
            confidence=confidence,
            metadata={
                "high_slope": high_slope,
                "low_slope": low_slope
            }
        )

    def detect_wedge(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Optional[ChartPattern]:
        """
        Detect wedge patterns (rising or falling).

        Rising wedge: Both trendlines slope up, converging (bearish)
        Falling wedge: Both trendlines slope down, converging (bullish)
        """
        pivot_highs, pivot_lows = self.pivot_detector.find_pivots(highs, lows)

        if len(pivot_highs) < 2 or len(pivot_lows) < 2:
            return None

        high_prices = [p.price for p in pivot_highs[-4:]]
        high_indices = [p.index for p in pivot_highs[-4:]]
        low_prices = [p.price for p in pivot_lows[-4:]]
        low_indices = [p.index for p in pivot_lows[-4:]]

        if len(high_prices) < 2 or len(low_prices) < 2:
            return None

        high_slope, _, _, _, _ = stats.linregress(high_indices, high_prices)
        low_slope, _, _, _, _ = stats.linregress(low_indices, low_prices)

        pattern_type = None
        direction = PatternDirection.NEUTRAL

        # Rising wedge: both slopes positive, high slope < low slope (converging)
        if high_slope > 0.001 and low_slope > 0.001 and high_slope < low_slope:
            pattern_type = PatternType.RISING_WEDGE
            direction = PatternDirection.BEARISH

        # Falling wedge: both slopes negative, high slope > low slope (converging)
        elif high_slope < -0.001 and low_slope < -0.001 and high_slope > low_slope:
            pattern_type = PatternType.FALLING_WEDGE
            direction = PatternDirection.BULLISH

        if not pattern_type:
            return None

        start_idx = min(pivot_highs[0].index, pivot_lows[0].index)
        end_idx = max(pivot_highs[-1].index, pivot_lows[-1].index)

        pattern_height = np.mean(high_prices) - np.mean(low_prices)
        if direction == PatternDirection.BULLISH:
            target = np.mean(high_prices) + pattern_height
        else:
            target = np.mean(low_prices) - pattern_height

        pivots = pivot_highs[-2:] + pivot_lows[-2:]
        confidence = 0.6 if abs(high_slope - low_slope) > 0.001 else 0.4

        return ChartPattern(
            pattern_type=pattern_type,
            direction=direction,
            status=PatternStatus.FORMING,
            start_index=start_idx,
            end_index=end_idx,
            pivots=pivots,
            target_price=target,
            confidence=confidence,
            metadata={
                "high_slope": high_slope,
                "low_slope": low_slope
            }
        )

    def detect_channel(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Optional[ChartPattern]:
        """
        Detect price channels (parallel trendlines).
        """
        pivot_highs, pivot_lows = self.pivot_detector.find_pivots(highs, lows)

        if len(pivot_highs) < 2 or len(pivot_lows) < 2:
            return None

        high_prices = [p.price for p in pivot_highs[-5:]]
        high_indices = [p.index for p in pivot_highs[-5:]]
        low_prices = [p.price for p in pivot_lows[-5:]]
        low_indices = [p.index for p in pivot_lows[-5:]]

        if len(high_prices) < 2 or len(low_prices) < 2:
            return None

        high_slope, high_intercept, high_r, _, _ = stats.linregress(high_indices, high_prices)
        low_slope, low_intercept, low_r, _, _ = stats.linregress(low_indices, low_prices)

        # Check if slopes are parallel (within tolerance)
        slope_diff = abs(high_slope - low_slope)
        avg_slope = (high_slope + low_slope) / 2

        if slope_diff > abs(avg_slope) * 0.3:  # Slopes not parallel enough
            return None

        # Determine channel direction
        if avg_slope > 0.001:
            pattern_type = PatternType.CHANNEL_UP
            direction = PatternDirection.BULLISH
        elif avg_slope < -0.001:
            pattern_type = PatternType.CHANNEL_DOWN
            direction = PatternDirection.BEARISH
        else:
            pattern_type = PatternType.RECTANGLE
            direction = PatternDirection.NEUTRAL

        start_idx = min(pivot_highs[0].index, pivot_lows[0].index)
        end_idx = max(pivot_highs[-1].index, pivot_lows[-1].index)

        channel_width = np.mean(high_prices) - np.mean(low_prices)
        confidence = (abs(high_r) + abs(low_r)) / 2

        return ChartPattern(
            pattern_type=pattern_type,
            direction=direction,
            status=PatternStatus.FORMING,
            start_index=start_idx,
            end_index=end_idx,
            pivots=pivot_highs[-2:] + pivot_lows[-2:],
            confidence=confidence,
            metadata={
                "channel_width": channel_width,
                "slope": avg_slope
            }
        )

    def _find_valley_between(
        self,
        pivot_lows: List[PivotPoint],
        start_idx: int,
        end_idx: int
    ) -> Optional[PivotPoint]:
        """Find lowest pivot low between two indices"""
        candidates = [p for p in pivot_lows if start_idx < p.index < end_idx]
        if not candidates:
            return None
        return min(candidates, key=lambda p: p.price)

    def _find_peak_between(
        self,
        pivot_highs: List[PivotPoint],
        start_idx: int,
        end_idx: int
    ) -> Optional[PivotPoint]:
        """Find highest pivot high between two indices"""
        candidates = [p for p in pivot_highs if start_idx < p.index < end_idx]
        if not candidates:
            return None
        return max(candidates, key=lambda p: p.price)

    def _calculate_pattern_confidence(
        self,
        pivots: List[PivotPoint],
        highs: np.ndarray,
        lows: np.ndarray
    ) -> float:
        """Calculate pattern confidence based on pivot quality"""
        if not pivots:
            return 0.0

        # Average pivot strength
        avg_strength = np.mean([p.strength for p in pivots])
        strength_score = min(avg_strength / 5, 1.0)

        # Pattern symmetry
        prices = [p.price for p in pivots]
        if len(prices) >= 3:
            symmetry = 1 - np.std(prices) / np.mean(prices)
        else:
            symmetry = 0.5

        return (strength_score * 0.6 + symmetry * 0.4)

    def _calculate_triangle_confidence(
        self,
        high_slope: float,
        low_slope: float,
        pivots: List[PivotPoint]
    ) -> float:
        """Calculate triangle pattern confidence"""
        # Convergence rate
        convergence = abs(high_slope - low_slope)
        conv_score = min(convergence * 100, 1.0)

        # Pivot quality
        avg_strength = np.mean([p.strength for p in pivots]) if pivots else 1
        strength_score = min(avg_strength / 5, 1.0)

        return (conv_score * 0.5 + strength_score * 0.5)


class PatternScanner:
    """
    Scan for all chart patterns in price data.

    Combines multiple pattern detectors for comprehensive analysis.
    """

    def __init__(
        self,
        pivot_lookback: int = 5,
        price_tolerance: float = 0.02
    ):
        """
        Initialize pattern scanner.

        Args:
            pivot_lookback: Lookback for pivot detection
            price_tolerance: Tolerance for price comparisons
        """
        self.detector = PatternDetector(
            pivot_lookback=pivot_lookback,
            price_tolerance=price_tolerance
        )

    def scan(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray,
        timestamps: Optional[List[datetime]] = None
    ) -> List[ChartPattern]:
        """
        Scan for all patterns.

        Args:
            highs: High prices
            lows: Low prices
            closes: Close prices
            timestamps: Optional timestamps

        Returns:
            List of detected patterns
        """
        patterns = []

        # Detect each pattern type
        pattern_checks = [
            self.detector.detect_double_top,
            self.detector.detect_double_bottom,
            self.detector.detect_head_and_shoulders,
            self.detector.detect_inverse_head_and_shoulders,
            self.detector.detect_triangle,
            self.detector.detect_wedge,
            self.detector.detect_channel,
        ]

        for check_func in pattern_checks:
            try:
                pattern = check_func(highs, lows, closes)
                if pattern:
                    patterns.append(pattern)
            except Exception as e:
                logger.debug(f"Pattern detection error: {e}")

        # Sort by confidence
        patterns.sort(key=lambda p: p.confidence, reverse=True)

        return patterns

    def get_summary(
        self,
        highs: np.ndarray,
        lows: np.ndarray,
        closes: np.ndarray
    ) -> Dict:
        """Get pattern scan summary"""
        patterns = self.scan(highs, lows, closes)

        summary = {
            "timestamp": datetime.now().isoformat(),
            "patterns_found": len(patterns),
            "bullish_patterns": [],
            "bearish_patterns": [],
            "neutral_patterns": []
        }

        for pattern in patterns:
            pattern_dict = pattern.to_dict()
            if pattern.direction == PatternDirection.BULLISH:
                summary["bullish_patterns"].append(pattern_dict)
            elif pattern.direction == PatternDirection.BEARISH:
                summary["bearish_patterns"].append(pattern_dict)
            else:
                summary["neutral_patterns"].append(pattern_dict)

        return summary
