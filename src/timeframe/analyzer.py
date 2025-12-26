#!/usr/bin/env python3
"""
Multi-Timeframe Analyzer
========================
Analyzes price action across multiple timeframes to confirm signals.

The concept: Higher timeframes set the trend, lower timeframes provide entries.
- Trade LONG only when higher timeframes are also bullish
- Trade SHORT only when higher timeframes are also bearish
- Avoid trades when timeframes conflict

Timeframes analyzed:
- 5min: Entry timing (where you execute)
- 15min: Short-term trend
- 1hr: Intermediate trend
- Daily: Primary trend direction

Usage:
    from src.timeframe.analyzer import MultiTimeframeAnalyzer

    analyzer = MultiTimeframeAnalyzer()
    alignment = analyzer.analyze(symbol, data_5m, data_15m, data_1h, data_daily)

    if alignment.score >= 0.7:
        # Strong alignment - safe to trade in direction
        pass
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from enum import Enum
import numpy as np
import pandas as pd


class Trend(Enum):
    """Trend direction"""
    STRONG_UP = "strong_up"
    UP = "up"
    NEUTRAL = "neutral"
    DOWN = "down"
    STRONG_DOWN = "strong_down"


@dataclass
class TimeframeTrend:
    """Trend analysis for a single timeframe"""
    timeframe: str
    trend: Trend
    strength: float  # 0-1
    ma_position: str  # "above" or "below" moving average
    momentum: str  # "increasing", "decreasing", "flat"
    support_resistance: str  # "near_support", "near_resistance", "middle"

    def to_dict(self) -> Dict:
        return {
            "timeframe": self.timeframe,
            "trend": self.trend.value,
            "strength": round(self.strength, 2),
            "ma_position": self.ma_position,
            "momentum": self.momentum,
            "support_resistance": self.support_resistance
        }


@dataclass
class TimeframeAlignment:
    """Multi-timeframe alignment analysis"""
    symbol: str
    direction: str  # "LONG", "SHORT", "NEUTRAL"
    score: float  # 0-1 alignment score
    confidence: float  # 0-1 overall confidence
    timeframes: Dict[str, TimeframeTrend]
    aligned_count: int  # How many timeframes agree
    total_count: int  # Total timeframes analyzed
    recommendation: str
    warnings: List[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "direction": self.direction,
            "score": round(self.score, 2),
            "confidence": round(self.confidence, 2),
            "aligned": f"{self.aligned_count}/{self.total_count}",
            "recommendation": self.recommendation,
            "timeframes": {k: v.to_dict() for k, v in self.timeframes.items()},
            "warnings": self.warnings,
            "timestamp": self.timestamp.strftime("%H:%M:%S")
        }


class MultiTimeframeAnalyzer:
    """
    Multi-Timeframe Trend Analyzer

    Analyzes trends across multiple timeframes to confirm trading signals.
    Higher timeframe trends take precedence over lower timeframe signals.
    """

    # Timeframe weights (higher timeframes matter more)
    TIMEFRAME_WEIGHTS = {
        "5m": 0.15,
        "15m": 0.20,
        "1h": 0.30,
        "daily": 0.35
    }

    def __init__(
        self,
        fast_ma_period: int = 20,
        slow_ma_period: int = 50,
        trend_ma_period: int = 200,
        rsi_period: int = 14,
        min_alignment_score: float = 0.6
    ):
        """
        Initialize the multi-timeframe analyzer.

        Args:
            fast_ma_period: Fast moving average period
            slow_ma_period: Slow moving average period
            trend_ma_period: Long-term trend MA period
            rsi_period: RSI calculation period
            min_alignment_score: Minimum score to recommend trading
        """
        self.fast_ma = fast_ma_period
        self.slow_ma = slow_ma_period
        self.trend_ma = trend_ma_period
        self.rsi_period = rsi_period
        self.min_alignment = min_alignment_score

    def analyze_single_timeframe(
        self,
        df: pd.DataFrame,
        timeframe: str
    ) -> TimeframeTrend:
        """
        Analyze trend for a single timeframe.

        Args:
            df: OHLC DataFrame with at least 'close' column
            timeframe: Timeframe label (5m, 15m, 1h, daily)

        Returns:
            TimeframeTrend with analysis
        """
        if df is None or len(df) < self.slow_ma:
            return TimeframeTrend(
                timeframe=timeframe,
                trend=Trend.NEUTRAL,
                strength=0.5,
                ma_position="unknown",
                momentum="flat",
                support_resistance="middle"
            )

        close = df['close'].values
        high = df['high'].values if 'high' in df else close
        low = df['low'].values if 'low' in df else close

        # Calculate moving averages
        fast_ma = np.mean(close[-self.fast_ma:])
        slow_ma = np.mean(close[-self.slow_ma:])

        trend_ma = None
        if len(close) >= self.trend_ma:
            trend_ma = np.mean(close[-self.trend_ma:])

        current_price = close[-1]

        # Determine MA position
        if current_price > fast_ma > slow_ma:
            ma_position = "above"
            base_trend = Trend.UP
        elif current_price < fast_ma < slow_ma:
            ma_position = "below"
            base_trend = Trend.DOWN
        else:
            ma_position = "mixed"
            base_trend = Trend.NEUTRAL

        # Calculate momentum (slope of fast MA)
        if len(close) >= self.fast_ma + 5:
            ma_now = fast_ma
            ma_prev = np.mean(close[-(self.fast_ma + 5):-5])
            slope = (ma_now - ma_prev) / ma_prev * 100

            if slope > 0.5:
                momentum = "increasing"
            elif slope < -0.5:
                momentum = "decreasing"
            else:
                momentum = "flat"
        else:
            momentum = "flat"

        # Calculate strength based on MA separation
        ma_spread = abs(fast_ma - slow_ma) / slow_ma * 100
        strength = min(1.0, ma_spread / 2)  # Normalize to 0-1

        # Adjust trend strength
        if base_trend == Trend.UP and momentum == "increasing" and strength > 0.5:
            trend = Trend.STRONG_UP
        elif base_trend == Trend.DOWN and momentum == "decreasing" and strength > 0.5:
            trend = Trend.STRONG_DOWN
        else:
            trend = base_trend

        # Support/Resistance analysis
        recent_high = np.max(high[-20:])
        recent_low = np.min(low[-20:])
        price_range = recent_high - recent_low

        if price_range > 0:
            position_in_range = (current_price - recent_low) / price_range
            if position_in_range < 0.25:
                sr_position = "near_support"
            elif position_in_range > 0.75:
                sr_position = "near_resistance"
            else:
                sr_position = "middle"
        else:
            sr_position = "middle"

        return TimeframeTrend(
            timeframe=timeframe,
            trend=trend,
            strength=strength,
            ma_position=ma_position,
            momentum=momentum,
            support_resistance=sr_position
        )

    def analyze(
        self,
        symbol: str,
        data_5m: Optional[pd.DataFrame] = None,
        data_15m: Optional[pd.DataFrame] = None,
        data_1h: Optional[pd.DataFrame] = None,
        data_daily: Optional[pd.DataFrame] = None
    ) -> TimeframeAlignment:
        """
        Analyze alignment across all available timeframes.

        Args:
            symbol: Trading symbol
            data_5m: 5-minute OHLC data
            data_15m: 15-minute OHLC data
            data_1h: 1-hour OHLC data
            data_daily: Daily OHLC data

        Returns:
            TimeframeAlignment with comprehensive analysis
        """
        timeframes = {}
        warnings = []

        # Analyze each available timeframe
        if data_5m is not None and len(data_5m) > 0:
            timeframes["5m"] = self.analyze_single_timeframe(data_5m, "5m")
        if data_15m is not None and len(data_15m) > 0:
            timeframes["15m"] = self.analyze_single_timeframe(data_15m, "15m")
        if data_1h is not None and len(data_1h) > 0:
            timeframes["1h"] = self.analyze_single_timeframe(data_1h, "1h")
        if data_daily is not None and len(data_daily) > 0:
            timeframes["daily"] = self.analyze_single_timeframe(data_daily, "daily")

        if not timeframes:
            return TimeframeAlignment(
                symbol=symbol,
                direction="NEUTRAL",
                score=0.0,
                confidence=0.0,
                timeframes={},
                aligned_count=0,
                total_count=0,
                recommendation="Insufficient data for multi-timeframe analysis",
                warnings=["No timeframe data available"]
            )

        # Count trends
        bullish_count = 0
        bearish_count = 0
        bullish_weight = 0.0
        bearish_weight = 0.0
        total_weight = 0.0

        for tf_name, tf_trend in timeframes.items():
            weight = self.TIMEFRAME_WEIGHTS.get(tf_name, 0.25)
            total_weight += weight

            if tf_trend.trend in [Trend.UP, Trend.STRONG_UP]:
                bullish_count += 1
                bullish_weight += weight * tf_trend.strength
            elif tf_trend.trend in [Trend.DOWN, Trend.STRONG_DOWN]:
                bearish_count += 1
                bearish_weight += weight * tf_trend.strength

        # Determine overall direction
        total_count = len(timeframes)

        if bullish_weight > bearish_weight * 1.2:  # 20% threshold
            direction = "LONG"
            aligned_count = bullish_count
            score = bullish_weight / total_weight if total_weight > 0 else 0
        elif bearish_weight > bullish_weight * 1.2:
            direction = "SHORT"
            aligned_count = bearish_count
            score = bearish_weight / total_weight if total_weight > 0 else 0
        else:
            direction = "NEUTRAL"
            aligned_count = 0
            score = 0.0

        # Calculate confidence
        alignment_ratio = aligned_count / total_count if total_count > 0 else 0
        confidence = (score + alignment_ratio) / 2

        # Generate recommendation
        if score >= 0.7 and aligned_count >= 3:
            recommendation = f"STRONG {direction}: {aligned_count}/{total_count} timeframes aligned. High confidence setup."
        elif score >= 0.5 and aligned_count >= 2:
            recommendation = f"MODERATE {direction}: {aligned_count}/{total_count} timeframes aligned. Consider trading with reduced size."
        elif direction != "NEUTRAL":
            recommendation = f"WEAK {direction}: Only {aligned_count}/{total_count} aligned. Wait for better setup."
        else:
            recommendation = "NEUTRAL: Timeframes conflicting. No clear direction. Avoid trading."

        # Add warnings
        if "daily" in timeframes and "5m" in timeframes:
            daily_trend = timeframes["daily"].trend
            m5_trend = timeframes["5m"].trend

            # Warn if 5m is fighting the daily trend
            if daily_trend in [Trend.UP, Trend.STRONG_UP] and m5_trend in [Trend.DOWN, Trend.STRONG_DOWN]:
                warnings.append("5m trend opposes daily trend - counter-trend trade risk")
            elif daily_trend in [Trend.DOWN, Trend.STRONG_DOWN] and m5_trend in [Trend.UP, Trend.STRONG_UP]:
                warnings.append("5m trend opposes daily trend - counter-trend trade risk")

        # Warn about extreme positions
        for tf_name, tf_trend in timeframes.items():
            if tf_trend.support_resistance == "near_resistance" and direction == "LONG":
                warnings.append(f"{tf_name}: Near resistance - potential reversal zone")
            elif tf_trend.support_resistance == "near_support" and direction == "SHORT":
                warnings.append(f"{tf_name}: Near support - potential reversal zone")

        return TimeframeAlignment(
            symbol=symbol,
            direction=direction,
            score=score,
            confidence=confidence,
            timeframes=timeframes,
            aligned_count=aligned_count,
            total_count=total_count,
            recommendation=recommendation,
            warnings=warnings[:3]  # Limit warnings
        )

    def quick_check(
        self,
        df_lower: pd.DataFrame,
        df_higher: pd.DataFrame,
        lower_tf: str = "5m",
        higher_tf: str = "1h"
    ) -> Dict:
        """
        Quick check if lower timeframe aligns with higher timeframe.

        Args:
            df_lower: Lower timeframe data
            df_higher: Higher timeframe data
            lower_tf: Lower timeframe label
            higher_tf: Higher timeframe label

        Returns:
            Dict with alignment info
        """
        lower = self.analyze_single_timeframe(df_lower, lower_tf)
        higher = self.analyze_single_timeframe(df_higher, higher_tf)

        lower_bullish = lower.trend in [Trend.UP, Trend.STRONG_UP]
        lower_bearish = lower.trend in [Trend.DOWN, Trend.STRONG_DOWN]
        higher_bullish = higher.trend in [Trend.UP, Trend.STRONG_UP]
        higher_bearish = higher.trend in [Trend.DOWN, Trend.STRONG_DOWN]

        if lower_bullish and higher_bullish:
            aligned = True
            direction = "LONG"
            message = f"Aligned BULLISH: Both {lower_tf} and {higher_tf} trending up"
        elif lower_bearish and higher_bearish:
            aligned = True
            direction = "SHORT"
            message = f"Aligned BEARISH: Both {lower_tf} and {higher_tf} trending down"
        elif lower_bullish and higher_bearish:
            aligned = False
            direction = "CONFLICT"
            message = f"CONFLICT: {lower_tf} bullish but {higher_tf} bearish - avoid long"
        elif lower_bearish and higher_bullish:
            aligned = False
            direction = "CONFLICT"
            message = f"CONFLICT: {lower_tf} bearish but {higher_tf} bullish - avoid short"
        else:
            aligned = False
            direction = "NEUTRAL"
            message = "No clear trend on one or both timeframes"

        return {
            "aligned": aligned,
            "direction": direction,
            "message": message,
            "lower_trend": lower.trend.value,
            "higher_trend": higher.trend.value,
            "lower_strength": round(lower.strength, 2),
            "higher_strength": round(higher.strength, 2)
        }

    def get_trade_filter(
        self,
        intended_direction: str,
        alignment: TimeframeAlignment
    ) -> Dict:
        """
        Determine if a trade should be filtered based on timeframe alignment.

        Args:
            intended_direction: "LONG" or "SHORT"
            alignment: TimeframeAlignment from analyze()

        Returns:
            Dict with filter decision
        """
        if alignment.direction == intended_direction:
            if alignment.score >= 0.7:
                return {
                    "action": "PROCEED",
                    "reason": f"Strong alignment ({alignment.score:.0%}) with intended {intended_direction}",
                    "size_adjustment": 1.0  # Full size
                }
            elif alignment.score >= 0.5:
                return {
                    "action": "PROCEED_REDUCED",
                    "reason": f"Moderate alignment ({alignment.score:.0%}) - reduce position size",
                    "size_adjustment": 0.7  # 70% size
                }
            else:
                return {
                    "action": "CAUTION",
                    "reason": f"Weak alignment ({alignment.score:.0%}) - consider waiting",
                    "size_adjustment": 0.5  # 50% size
                }
        elif alignment.direction == "NEUTRAL":
            return {
                "action": "CAUTION",
                "reason": "No clear multi-timeframe trend",
                "size_adjustment": 0.5
            }
        else:
            return {
                "action": "AVOID",
                "reason": f"Trade direction {intended_direction} conflicts with MTF trend {alignment.direction}",
                "size_adjustment": 0.0
            }


def resample_to_timeframe(df: pd.DataFrame, target_tf: str) -> pd.DataFrame:
    """
    Resample OHLC data to a higher timeframe.

    Args:
        df: DataFrame with OHLC and 'time' column
        target_tf: Target timeframe ('15m', '1h', 'daily')

    Returns:
        Resampled DataFrame
    """
    if 'time' not in df.columns:
        return df

    df = df.copy()
    df.set_index('time', inplace=True)

    resample_map = {
        '15m': '15T',
        '15min': '15T',
        '1h': '1H',
        '1hr': '1H',
        '4h': '4H',
        'daily': 'D',
        '1d': 'D'
    }

    freq = resample_map.get(target_tf.lower(), '1H')

    resampled = df.resample(freq).agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'volume': 'sum'
    }).dropna()

    resampled.reset_index(inplace=True)
    return resampled


# =============================================================================
# Demo / Test
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Multi-Timeframe Analyzer - Demo")
    print("=" * 70)

    # Generate sample data for different timeframes
    np.random.seed(42)

    def generate_trending_data(bars: int, trend: str = "up") -> pd.DataFrame:
        base = 100.0
        trend_factor = 0.0003 if trend == "up" else -0.0003 if trend == "down" else 0
        prices = [base]
        for i in range(1, bars):
            change = trend_factor + np.random.normal(0, 0.002)
            prices.append(prices[-1] * (1 + change))

        prices = np.array(prices)
        return pd.DataFrame({
            'time': pd.date_range(end=datetime.now(), periods=bars, freq='5min'),
            'open': prices * 0.999,
            'high': prices * 1.002,
            'low': prices * 0.998,
            'close': prices,
            'volume': np.random.randint(1000, 10000, bars)
        })

    # Create data with aligned trends
    data_5m = generate_trending_data(200, "up")
    data_15m = generate_trending_data(100, "up")
    data_1h = generate_trending_data(50, "up")
    data_daily = generate_trending_data(30, "up")

    # Analyze
    analyzer = MultiTimeframeAnalyzer()
    alignment = analyzer.analyze(
        symbol="SPY",
        data_5m=data_5m,
        data_15m=data_15m,
        data_1h=data_1h,
        data_daily=data_daily
    )

    print(f"\nSymbol: {alignment.symbol}")
    print(f"Direction: {alignment.direction}")
    print(f"Alignment Score: {alignment.score:.1%}")
    print(f"Confidence: {alignment.confidence:.1%}")
    print(f"Aligned Timeframes: {alignment.aligned_count}/{alignment.total_count}")
    print(f"\nRecommendation: {alignment.recommendation}")

    if alignment.warnings:
        print("\nWarnings:")
        for w in alignment.warnings:
            print(f"  - {w}")

    print("\nTimeframe Details:")
    for tf, trend in alignment.timeframes.items():
        print(f"  {tf}: {trend.trend.value} (strength: {trend.strength:.2f}, {trend.momentum})")

    # Test trade filter
    print("\n" + "-" * 70)
    print("Trade Filter Test:")

    filter_result = analyzer.get_trade_filter("LONG", alignment)
    print(f"  LONG trade: {filter_result['action']}")
    print(f"  Reason: {filter_result['reason']}")
    print(f"  Size adjustment: {filter_result['size_adjustment']:.0%}")

    print("\n" + "=" * 70)
