"""
Support/Resistance Level Detection Module
==========================================
Identifies key price levels where price tends to react.
Uses swing point analysis, volume clustering, and consolidation zones.

Usage:
    from src.levels import LevelDetector

    detector = LevelDetector()
    levels = detector.find_levels(df)

    # Get trading guidance
    entry_quality = detector.evaluate_entry(price=500.50, direction="LONG", levels=levels)
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from enum import Enum
import numpy as np
import pandas as pd


class LevelType(Enum):
    """Type of price level."""
    SUPPORT = "support"
    RESISTANCE = "resistance"
    PIVOT = "pivot"  # Both support and resistance (tested from both sides)


class LevelStrength(Enum):
    """Strength of a price level."""
    WEAK = "weak"           # 1-2 touches
    MODERATE = "moderate"   # 3-4 touches
    STRONG = "strong"       # 5+ touches or high volume
    MAJOR = "major"         # Very significant level (multiple confirmations)


@dataclass
class PriceLevel:
    """Represents a significant price level."""
    price: float
    level_type: LevelType
    strength: LevelStrength
    touches: int
    first_touch_date: str
    last_touch_date: str
    avg_volume_at_level: float
    distance_pct: float = 0.0  # Distance from current price

    def to_dict(self) -> Dict:
        return {
            "price": round(self.price, 2),
            "type": self.level_type.value,
            "strength": self.strength.value,
            "touches": self.touches,
            "first_touch": self.first_touch_date,
            "last_touch": self.last_touch_date,
            "avg_volume": int(self.avg_volume_at_level),
            "distance_pct": round(self.distance_pct, 2)
        }


@dataclass
class LevelAnalysis:
    """Complete level analysis for a symbol."""
    symbol: str
    current_price: float
    supports: List[PriceLevel]
    resistances: List[PriceLevel]
    nearest_support: Optional[PriceLevel]
    nearest_resistance: Optional[PriceLevel]
    support_distance_pct: float
    resistance_distance_pct: float
    position_in_range: float  # 0-100, where in S/R range

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "current_price": round(self.current_price, 2),
            "nearest_support": self.nearest_support.to_dict() if self.nearest_support else None,
            "nearest_resistance": self.nearest_resistance.to_dict() if self.nearest_resistance else None,
            "support_distance_pct": round(self.support_distance_pct, 2),
            "resistance_distance_pct": round(self.resistance_distance_pct, 2),
            "position_in_range": round(self.position_in_range, 1),
            "all_supports": [s.to_dict() for s in self.supports[:5]],  # Top 5
            "all_resistances": [r.to_dict() for r in self.resistances[:5]]  # Top 5
        }


@dataclass
class EntryQuality:
    """Evaluates the quality of an entry based on price levels."""
    direction: str  # LONG or SHORT
    quality: str    # EXCELLENT, GOOD, FAIR, POOR, AVOID
    score: int      # 0-100
    risk_reward: float
    suggested_stop: float
    suggested_target: float
    reasoning: str

    def to_dict(self) -> Dict:
        return {
            "direction": self.direction,
            "quality": self.quality,
            "score": self.score,
            "risk_reward": round(self.risk_reward, 2),
            "suggested_stop": round(self.suggested_stop, 2),
            "suggested_target": round(self.suggested_target, 2),
            "reasoning": self.reasoning
        }


class LevelDetector:
    """
    Detects support and resistance levels using multiple methods:
    1. Swing highs/lows
    2. Volume clusters
    3. Consolidation zones
    4. Round numbers
    """

    def __init__(
        self,
        swing_lookback: int = 5,
        level_tolerance_pct: float = 0.5,
        min_touches: int = 2,
        volume_cluster_threshold: float = 1.5,
        lookback_periods: int = 100
    ):
        """
        Initialize level detector.

        Args:
            swing_lookback: Bars to look back for swing detection
            level_tolerance_pct: Tolerance for grouping nearby levels
            min_touches: Minimum touches to qualify as a level
            volume_cluster_threshold: Volume multiple to detect clusters
            lookback_periods: How many bars to analyze
        """
        self.swing_lookback = swing_lookback
        self.level_tolerance_pct = level_tolerance_pct
        self.min_touches = min_touches
        self.volume_cluster_threshold = volume_cluster_threshold
        self.lookback_periods = lookback_periods

    def find_levels(
        self,
        df: pd.DataFrame,
        symbol: str = "UNKNOWN"
    ) -> LevelAnalysis:
        """
        Find all significant price levels.

        Args:
            df: DataFrame with OHLCV data (columns: open, high, low, close, volume)
            symbol: Symbol name for reporting

        Returns:
            LevelAnalysis with all detected levels
        """
        # Standardize column names
        df = df.copy()
        df.columns = df.columns.str.lower()

        # Use recent data
        df = df.tail(self.lookback_periods).copy()

        if len(df) < 20:
            return self._empty_analysis(symbol, df['close'].iloc[-1] if len(df) > 0 else 0)

        current_price = df['close'].iloc[-1]

        # Find levels using multiple methods
        swing_levels = self._find_swing_levels(df)
        volume_levels = self._find_volume_clusters(df)
        round_levels = self._find_round_numbers(df, current_price)

        # Combine and cluster nearby levels
        all_levels = swing_levels + volume_levels + round_levels
        clustered_levels = self._cluster_levels(all_levels, df)

        # Separate into support and resistance
        supports = []
        resistances = []

        for level in clustered_levels:
            level.distance_pct = ((current_price - level.price) / level.price) * 100

            if level.price < current_price:
                level.level_type = LevelType.SUPPORT
                supports.append(level)
            else:
                level.level_type = LevelType.RESISTANCE
                resistances.append(level)

        # Sort by distance from current price
        supports.sort(key=lambda x: x.distance_pct)  # Nearest first
        resistances.sort(key=lambda x: x.distance_pct, reverse=True)  # Nearest first

        # Find nearest levels
        nearest_support = supports[0] if supports else None
        nearest_resistance = resistances[0] if resistances else None

        # Calculate distances
        support_dist = abs(nearest_support.distance_pct) if nearest_support else 100
        resistance_dist = abs(nearest_resistance.distance_pct) if nearest_resistance else 100

        # Calculate position in range (0 = at support, 100 = at resistance)
        if nearest_support and nearest_resistance:
            range_size = nearest_resistance.price - nearest_support.price
            if range_size > 0:
                position = ((current_price - nearest_support.price) / range_size) * 100
            else:
                position = 50
        else:
            position = 50

        return LevelAnalysis(
            symbol=symbol,
            current_price=current_price,
            supports=supports,
            resistances=resistances,
            nearest_support=nearest_support,
            nearest_resistance=nearest_resistance,
            support_distance_pct=support_dist,
            resistance_distance_pct=resistance_dist,
            position_in_range=max(0, min(100, position))
        )

    def _find_swing_levels(self, df: pd.DataFrame) -> List[PriceLevel]:
        """Find swing high and low points."""
        levels = []
        n = self.swing_lookback

        highs = df['high'].values
        lows = df['low'].values
        dates = df.index.astype(str).tolist()
        volumes = df['volume'].values if 'volume' in df.columns else np.ones(len(df))

        for i in range(n, len(df) - n):
            # Check for swing high
            if highs[i] == max(highs[i-n:i+n+1]):
                levels.append({
                    'price': highs[i],
                    'date': dates[i],
                    'volume': volumes[i],
                    'type': 'high'
                })

            # Check for swing low
            if lows[i] == min(lows[i-n:i+n+1]):
                levels.append({
                    'price': lows[i],
                    'date': dates[i],
                    'volume': volumes[i],
                    'type': 'low'
                })

        return self._convert_to_price_levels(levels)

    def _find_volume_clusters(self, df: pd.DataFrame) -> List[PriceLevel]:
        """Find price levels with high volume concentration."""
        levels = []

        if 'volume' not in df.columns or df['volume'].sum() == 0:
            return levels

        # Create price bins
        price_range = df['high'].max() - df['low'].min()
        if price_range == 0:
            return levels

        bin_size = price_range / 20  # 20 bins

        # Calculate volume at each price level
        volume_profile = {}

        for _, row in df.iterrows():
            # Distribute volume across the bar's range
            bar_low = row['low']
            bar_high = row['high']
            bar_volume = row['volume']

            if bar_high == bar_low:
                price_bin = round(bar_low / bin_size) * bin_size
                volume_profile[price_bin] = volume_profile.get(price_bin, 0) + bar_volume
            else:
                num_bins = max(1, int((bar_high - bar_low) / bin_size))
                vol_per_bin = bar_volume / num_bins

                for j in range(num_bins):
                    price = bar_low + j * bin_size
                    price_bin = round(price / bin_size) * bin_size
                    volume_profile[price_bin] = volume_profile.get(price_bin, 0) + vol_per_bin

        # Find high-volume price levels
        if not volume_profile:
            return levels

        avg_volume = sum(volume_profile.values()) / len(volume_profile)
        threshold = avg_volume * self.volume_cluster_threshold

        dates = df.index.astype(str).tolist()

        for price, volume in volume_profile.items():
            if volume > threshold:
                levels.append({
                    'price': price,
                    'date': dates[-1],  # Recent
                    'volume': volume,
                    'type': 'volume_cluster'
                })

        return self._convert_to_price_levels(levels)

    def _find_round_numbers(self, df: pd.DataFrame, current_price: float) -> List[PriceLevel]:
        """Find psychologically significant round numbers."""
        levels = []

        # Determine appropriate round number interval
        if current_price > 1000:
            interval = 50
        elif current_price > 100:
            interval = 10
        elif current_price > 10:
            interval = 5
        else:
            interval = 1

        # Find round numbers near current price
        range_pct = 0.10  # 10% range
        low_price = current_price * (1 - range_pct)
        high_price = current_price * (1 + range_pct)

        price = (low_price // interval) * interval
        dates = df.index.astype(str).tolist()

        while price <= high_price:
            if price > 0:
                levels.append({
                    'price': price,
                    'date': dates[-1],
                    'volume': df['volume'].mean() if 'volume' in df.columns else 0,
                    'type': 'round_number'
                })
            price += interval

        return self._convert_to_price_levels(levels, base_strength=LevelStrength.MODERATE)

    def _convert_to_price_levels(
        self,
        levels: List[Dict],
        base_strength: LevelStrength = LevelStrength.WEAK
    ) -> List[PriceLevel]:
        """Convert raw level dicts to PriceLevel objects."""
        result = []

        for level in levels:
            result.append(PriceLevel(
                price=level['price'],
                level_type=LevelType.SUPPORT,  # Will be set later
                strength=base_strength,
                touches=1,
                first_touch_date=level['date'],
                last_touch_date=level['date'],
                avg_volume_at_level=level['volume']
            ))

        return result

    def _cluster_levels(
        self,
        levels: List[PriceLevel],
        df: pd.DataFrame
    ) -> List[PriceLevel]:
        """Cluster nearby levels and calculate touches."""
        if not levels:
            return []

        # Sort by price
        levels.sort(key=lambda x: x.price)

        # Group nearby levels
        clustered = []
        current_cluster = [levels[0]]

        for level in levels[1:]:
            if current_cluster:
                cluster_avg = sum(l.price for l in current_cluster) / len(current_cluster)
                tolerance = cluster_avg * (self.level_tolerance_pct / 100)

                if abs(level.price - cluster_avg) <= tolerance:
                    current_cluster.append(level)
                else:
                    # Finish current cluster
                    clustered.append(self._merge_cluster(current_cluster, df))
                    current_cluster = [level]
            else:
                current_cluster = [level]

        # Don't forget last cluster
        if current_cluster:
            clustered.append(self._merge_cluster(current_cluster, df))

        # Filter by minimum touches
        result = [l for l in clustered if l.touches >= self.min_touches]

        return result

    def _merge_cluster(self, cluster: List[PriceLevel], df: pd.DataFrame) -> PriceLevel:
        """Merge a cluster of levels into one."""
        # Calculate weighted average price
        total_volume = sum(l.avg_volume_at_level for l in cluster)
        if total_volume > 0:
            avg_price = sum(l.price * l.avg_volume_at_level for l in cluster) / total_volume
        else:
            avg_price = sum(l.price for l in cluster) / len(cluster)

        # Count actual touches on the merged price level
        touches = self._count_touches(df, avg_price)

        # Determine strength
        if touches >= 5 or (touches >= 3 and len(cluster) >= 3):
            strength = LevelStrength.MAJOR
        elif touches >= 4 or len(cluster) >= 3:
            strength = LevelStrength.STRONG
        elif touches >= 3:
            strength = LevelStrength.MODERATE
        else:
            strength = LevelStrength.WEAK

        # Get date range
        dates = [l.first_touch_date for l in cluster] + [l.last_touch_date for l in cluster]
        dates.sort()

        return PriceLevel(
            price=avg_price,
            level_type=cluster[0].level_type,
            strength=strength,
            touches=touches,
            first_touch_date=dates[0],
            last_touch_date=dates[-1],
            avg_volume_at_level=total_volume / len(cluster) if cluster else 0
        )

    def _count_touches(self, df: pd.DataFrame, price: float) -> int:
        """Count how many times price touched a level."""
        tolerance = price * (self.level_tolerance_pct / 100)

        touches = 0
        in_zone = False

        for _, row in df.iterrows():
            # Check if bar touched the level
            touched = (row['low'] - tolerance <= price <= row['high'] + tolerance)

            if touched and not in_zone:
                touches += 1
                in_zone = True
            elif not touched:
                in_zone = False

        return touches

    def evaluate_entry(
        self,
        price: float,
        direction: str,
        levels: LevelAnalysis,
        atr: Optional[float] = None
    ) -> EntryQuality:
        """
        Evaluate the quality of an entry based on price levels.

        Args:
            price: Entry price
            direction: LONG or SHORT
            levels: LevelAnalysis from find_levels()
            atr: Optional ATR for stop calculation

        Returns:
            EntryQuality assessment
        """
        direction = direction.upper()

        # Calculate ATR if not provided
        if atr is None:
            atr = price * 0.02  # Default 2%

        if direction == "LONG":
            return self._evaluate_long_entry(price, levels, atr)
        else:
            return self._evaluate_short_entry(price, levels, atr)

    def _evaluate_long_entry(
        self,
        price: float,
        levels: LevelAnalysis,
        atr: float
    ) -> EntryQuality:
        """Evaluate long entry quality."""
        score = 50  # Start neutral
        reasons = []

        support = levels.nearest_support
        resistance = levels.nearest_resistance

        # Score based on position in range
        position = levels.position_in_range

        # Buying near support is better
        if position < 20:
            score += 30
            reasons.append("Near strong support")
        elif position < 40:
            score += 15
            reasons.append("Lower half of range")
        elif position > 80:
            score -= 25
            reasons.append("Near resistance - limited upside")
        elif position > 60:
            score -= 10
            reasons.append("Upper half of range")

        # Score based on support strength
        if support:
            if support.strength == LevelStrength.MAJOR:
                score += 20
                reasons.append(f"Major support at ${support.price:.2f}")
            elif support.strength == LevelStrength.STRONG:
                score += 10
                reasons.append(f"Strong support below")

        # Score based on resistance distance (room to run)
        if resistance:
            upside_pct = ((resistance.price - price) / price) * 100
            if upside_pct > 5:
                score += 10
                reasons.append(f"{upside_pct:.1f}% to resistance")
            elif upside_pct < 2:
                score -= 15
                reasons.append(f"Only {upside_pct:.1f}% to resistance")

        # Calculate stop and target
        if support:
            stop = support.price - (atr * 0.5)  # Below support
        else:
            stop = price - (atr * 2)  # 2 ATR below

        if resistance:
            target = resistance.price - (resistance.price * 0.002)  # Just below resistance
        else:
            target = price + (atr * 3)  # 3 ATR above

        # Risk/reward
        risk = price - stop
        reward = target - price
        rr = reward / risk if risk > 0 else 0

        # Adjust score for R:R
        if rr >= 3:
            score += 15
            reasons.append(f"Excellent R:R ({rr:.1f})")
        elif rr >= 2:
            score += 5
            reasons.append(f"Good R:R ({rr:.1f})")
        elif rr < 1:
            score -= 20
            reasons.append(f"Poor R:R ({rr:.1f})")

        # Determine quality label
        score = max(0, min(100, score))
        if score >= 80:
            quality = "EXCELLENT"
        elif score >= 65:
            quality = "GOOD"
        elif score >= 50:
            quality = "FAIR"
        elif score >= 35:
            quality = "POOR"
        else:
            quality = "AVOID"

        return EntryQuality(
            direction="LONG",
            quality=quality,
            score=score,
            risk_reward=rr,
            suggested_stop=stop,
            suggested_target=target,
            reasoning="; ".join(reasons) if reasons else "No significant levels nearby"
        )

    def _evaluate_short_entry(
        self,
        price: float,
        levels: LevelAnalysis,
        atr: float
    ) -> EntryQuality:
        """Evaluate short entry quality."""
        score = 50  # Start neutral
        reasons = []

        support = levels.nearest_support
        resistance = levels.nearest_resistance

        # Score based on position in range
        position = levels.position_in_range

        # Selling near resistance is better
        if position > 80:
            score += 30
            reasons.append("Near strong resistance")
        elif position > 60:
            score += 15
            reasons.append("Upper half of range")
        elif position < 20:
            score -= 25
            reasons.append("Near support - limited downside")
        elif position < 40:
            score -= 10
            reasons.append("Lower half of range")

        # Score based on resistance strength
        if resistance:
            if resistance.strength == LevelStrength.MAJOR:
                score += 20
                reasons.append(f"Major resistance at ${resistance.price:.2f}")
            elif resistance.strength == LevelStrength.STRONG:
                score += 10
                reasons.append(f"Strong resistance above")

        # Score based on support distance (room to run)
        if support:
            downside_pct = ((price - support.price) / price) * 100
            if downside_pct > 5:
                score += 10
                reasons.append(f"{downside_pct:.1f}% to support")
            elif downside_pct < 2:
                score -= 15
                reasons.append(f"Only {downside_pct:.1f}% to support")

        # Calculate stop and target
        if resistance:
            stop = resistance.price + (atr * 0.5)  # Above resistance
        else:
            stop = price + (atr * 2)  # 2 ATR above

        if support:
            target = support.price + (support.price * 0.002)  # Just above support
        else:
            target = price - (atr * 3)  # 3 ATR below

        # Risk/reward
        risk = stop - price
        reward = price - target
        rr = reward / risk if risk > 0 else 0

        # Adjust score for R:R
        if rr >= 3:
            score += 15
            reasons.append(f"Excellent R:R ({rr:.1f})")
        elif rr >= 2:
            score += 5
            reasons.append(f"Good R:R ({rr:.1f})")
        elif rr < 1:
            score -= 20
            reasons.append(f"Poor R:R ({rr:.1f})")

        # Determine quality label
        score = max(0, min(100, score))
        if score >= 80:
            quality = "EXCELLENT"
        elif score >= 65:
            quality = "GOOD"
        elif score >= 50:
            quality = "FAIR"
        elif score >= 35:
            quality = "POOR"
        else:
            quality = "AVOID"

        return EntryQuality(
            direction="SHORT",
            quality=quality,
            score=score,
            risk_reward=rr,
            suggested_stop=stop,
            suggested_target=target,
            reasoning="; ".join(reasons) if reasons else "No significant levels nearby"
        )

    def _empty_analysis(self, symbol: str, price: float) -> LevelAnalysis:
        """Return empty analysis when insufficient data."""
        return LevelAnalysis(
            symbol=symbol,
            current_price=price,
            supports=[],
            resistances=[],
            nearest_support=None,
            nearest_resistance=None,
            support_distance_pct=100,
            resistance_distance_pct=100,
            position_in_range=50
        )


def get_level_summary(levels: LevelAnalysis) -> str:
    """Get a compact summary of levels for trading decisions."""
    lines = [f"{levels.symbol} @ ${levels.current_price:.2f}"]

    if levels.nearest_support:
        s = levels.nearest_support
        lines.append(f"  Support: ${s.price:.2f} ({s.strength.value}, {s.touches} touches) -{abs(s.distance_pct):.1f}%")
    else:
        lines.append("  Support: None nearby")

    if levels.nearest_resistance:
        r = levels.nearest_resistance
        lines.append(f"  Resistance: ${r.price:.2f} ({r.strength.value}, {r.touches} touches) +{abs(r.distance_pct):.1f}%")
    else:
        lines.append("  Resistance: None nearby")

    lines.append(f"  Position in range: {levels.position_in_range:.0f}% (0=support, 100=resistance)")

    return "\n".join(lines)
