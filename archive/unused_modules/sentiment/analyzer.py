"""
Sentiment Indicators Implementation
====================================
Market sentiment analysis for trading signals.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Tuple, Any
import numpy as np
from collections import deque


class SentimentLevel(Enum):
    """Sentiment classification levels"""
    EXTREME_FEAR = "extreme_fear"
    FEAR = "fear"
    NEUTRAL = "neutral"
    GREED = "greed"
    EXTREME_GREED = "extreme_greed"


@dataclass
class SentimentReading:
    """Single sentiment reading"""
    timestamp: datetime
    value: float  # 0-100 scale
    level: SentimentLevel
    indicator: str
    signal: str  # "bullish", "bearish", "neutral"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "value": self.value,
            "level": self.level.value,
            "indicator": self.indicator,
            "signal": self.signal,
        }


class PutCallAnalyzer:
    """
    Put/Call Ratio Analyzer

    High put/call = bearish sentiment = contrarian bullish
    Low put/call = bullish sentiment = contrarian bearish
    """

    def __init__(
        self,
        lookback: int = 60,
        fear_threshold: float = 1.2,
        greed_threshold: float = 0.7
    ):
        """
        Args:
            lookback: Historical lookback period
            fear_threshold: Ratio above which indicates fear
            greed_threshold: Ratio below which indicates greed
        """
        self.lookback = lookback
        self.fear_threshold = fear_threshold
        self.greed_threshold = greed_threshold

        self.ratios: deque = deque(maxlen=lookback)
        self.history: List[SentimentReading] = []

    def update(
        self,
        put_volume: int,
        call_volume: int,
        timestamp: Optional[datetime] = None
    ) -> SentimentReading:
        """
        Update with new put/call data.

        Args:
            put_volume: Total put volume
            call_volume: Total call volume
            timestamp: Data timestamp

        Returns:
            SentimentReading
        """
        ts = timestamp or datetime.now()

        # Calculate ratio
        ratio = put_volume / call_volume if call_volume > 0 else 1.0
        self.ratios.append(ratio)

        # Determine sentiment level
        if ratio >= self.fear_threshold * 1.5:
            level = SentimentLevel.EXTREME_FEAR
            signal = "bullish"  # Contrarian
        elif ratio >= self.fear_threshold:
            level = SentimentLevel.FEAR
            signal = "bullish"
        elif ratio <= self.greed_threshold * 0.7:
            level = SentimentLevel.EXTREME_GREED
            signal = "bearish"  # Contrarian
        elif ratio <= self.greed_threshold:
            level = SentimentLevel.GREED
            signal = "bearish"
        else:
            level = SentimentLevel.NEUTRAL
            signal = "neutral"

        # Convert to 0-100 scale (inverted - high fear = low value)
        value = max(0, min(100, 100 - (ratio - 0.5) * 100))

        reading = SentimentReading(
            timestamp=ts,
            value=value,
            level=level,
            indicator="put_call_ratio",
            signal=signal,
        )

        self.history.append(reading)
        return reading

    def get_current_ratio(self) -> Optional[float]:
        """Get current put/call ratio"""
        return self.ratios[-1] if self.ratios else None

    def get_average_ratio(self) -> float:
        """Get average ratio over lookback"""
        if not self.ratios:
            return 1.0
        return np.mean(list(self.ratios))

    def get_ratio_percentile(self) -> Optional[float]:
        """Get current ratio's percentile in history"""
        if len(self.ratios) < 10:
            return None

        current = self.ratios[-1]
        return sum(r <= current for r in self.ratios) / len(self.ratios) * 100

    def is_extreme(self) -> bool:
        """Check if current reading is extreme"""
        if not self.ratios:
            return False
        current = self.ratios[-1]
        return current >= self.fear_threshold * 1.5 or current <= self.greed_threshold * 0.7

    def reset(self):
        """Reset analyzer"""
        self.ratios.clear()
        self.history.clear()


class VIXAnalyzer:
    """
    VIX (Volatility Index) Analyzer

    High VIX = market fear, potential bottom
    Low VIX = complacency, potential top
    """

    def __init__(
        self,
        lookback: int = 252,
        fear_level: float = 25.0,
        panic_level: float = 35.0,
        complacency_level: float = 12.0
    ):
        """
        Args:
            lookback: Historical lookback
            fear_level: VIX level indicating fear
            panic_level: VIX level indicating panic
            complacency_level: VIX level indicating complacency
        """
        self.lookback = lookback
        self.fear_level = fear_level
        self.panic_level = panic_level
        self.complacency_level = complacency_level

        self.vix_values: deque = deque(maxlen=lookback)
        self.history: List[SentimentReading] = []

    def update(
        self,
        vix: float,
        timestamp: Optional[datetime] = None
    ) -> SentimentReading:
        """
        Update with new VIX value.

        Args:
            vix: Current VIX level
            timestamp: Data timestamp

        Returns:
            SentimentReading
        """
        ts = timestamp or datetime.now()
        self.vix_values.append(vix)

        # Determine sentiment level
        if vix >= self.panic_level:
            level = SentimentLevel.EXTREME_FEAR
            signal = "bullish"  # Contrarian - buy panic
        elif vix >= self.fear_level:
            level = SentimentLevel.FEAR
            signal = "bullish"
        elif vix <= self.complacency_level:
            level = SentimentLevel.EXTREME_GREED
            signal = "bearish"  # Contrarian - sell complacency
        elif vix <= 15:
            level = SentimentLevel.GREED
            signal = "bearish"
        else:
            level = SentimentLevel.NEUTRAL
            signal = "neutral"

        # Convert to 0-100 scale (fear = low, greed = high)
        value = max(0, min(100, 100 - (vix - 10) * 2))

        reading = SentimentReading(
            timestamp=ts,
            value=value,
            level=level,
            indicator="vix",
            signal=signal,
        )

        self.history.append(reading)
        return reading

    def get_vix_percentile(self) -> Optional[float]:
        """Get current VIX percentile in history"""
        if len(self.vix_values) < 20:
            return None

        current = self.vix_values[-1]
        return sum(v <= current for v in self.vix_values) / len(self.vix_values) * 100

    def get_vix_regime(self) -> str:
        """Get current VIX regime"""
        if not self.vix_values:
            return "unknown"

        current = self.vix_values[-1]

        if current >= self.panic_level:
            return "panic"
        elif current >= self.fear_level:
            return "elevated"
        elif current >= 15:
            return "normal"
        elif current >= self.complacency_level:
            return "low"
        else:
            return "complacent"

    def is_mean_reverting(self, window: int = 20) -> Optional[str]:
        """
        Check if VIX is mean reverting.

        Returns:
            "reverting_down" if spiked and falling,
            "reverting_up" if low and rising,
            None otherwise
        """
        if len(self.vix_values) < window:
            return None

        recent = list(self.vix_values)[-window:]
        avg = np.mean(recent)
        current = self.vix_values[-1]

        if current > self.fear_level and current < avg:
            return "reverting_down"
        elif current < 15 and current > avg:
            return "reverting_up"

        return None

    def reset(self):
        """Reset analyzer"""
        self.vix_values.clear()
        self.history.clear()


class FearGreedIndex:
    """
    Fear & Greed Composite Index

    Combines multiple sentiment indicators into single score.
    """

    def __init__(self):
        self.components: Dict[str, float] = {}
        self.history: List[Dict[str, Any]] = []
        self.current_score: Optional[float] = None
        self.current_level: Optional[SentimentLevel] = None

    def update(
        self,
        put_call: Optional[float] = None,
        vix: Optional[float] = None,
        market_momentum: Optional[float] = None,
        stock_breadth: Optional[float] = None,
        safe_haven_demand: Optional[float] = None,
        junk_bond_demand: Optional[float] = None,
        timestamp: Optional[datetime] = None
    ) -> Tuple[float, SentimentLevel]:
        """
        Update Fear & Greed index with component values.

        All inputs should be on 0-100 scale (0 = fear, 100 = greed).

        Args:
            put_call: Put/call sentiment (inverted ratio)
            vix: VIX sentiment (inverted)
            market_momentum: Market momentum score
            stock_breadth: Advance/decline breadth
            safe_haven_demand: Bond demand (inverted)
            junk_bond_demand: High yield spread (inverted)
            timestamp: Data timestamp

        Returns:
            (score, level)
        """
        ts = timestamp or datetime.now()

        # Update components
        if put_call is not None:
            self.components["put_call"] = put_call
        if vix is not None:
            self.components["vix"] = vix
        if market_momentum is not None:
            self.components["momentum"] = market_momentum
        if stock_breadth is not None:
            self.components["breadth"] = stock_breadth
        if safe_haven_demand is not None:
            self.components["safe_haven"] = safe_haven_demand
        if junk_bond_demand is not None:
            self.components["junk_bonds"] = junk_bond_demand

        # Calculate composite score
        if self.components:
            weights = {
                "put_call": 0.2,
                "vix": 0.25,
                "momentum": 0.2,
                "breadth": 0.15,
                "safe_haven": 0.1,
                "junk_bonds": 0.1,
            }

            weighted_sum = 0.0
            total_weight = 0.0

            for key, value in self.components.items():
                weight = weights.get(key, 0.1)
                weighted_sum += value * weight
                total_weight += weight

            score = weighted_sum / total_weight if total_weight > 0 else 50.0
        else:
            score = 50.0

        # Determine level
        if score <= 20:
            level = SentimentLevel.EXTREME_FEAR
        elif score <= 40:
            level = SentimentLevel.FEAR
        elif score >= 80:
            level = SentimentLevel.EXTREME_GREED
        elif score >= 60:
            level = SentimentLevel.GREED
        else:
            level = SentimentLevel.NEUTRAL

        self.current_score = score
        self.current_level = level

        self.history.append({
            "timestamp": ts,
            "score": score,
            "level": level.value,
            "components": dict(self.components),
        })

        return score, level

    def get_contrarian_signal(self) -> str:
        """Get contrarian trading signal based on sentiment"""
        if self.current_level in [SentimentLevel.EXTREME_FEAR, SentimentLevel.FEAR]:
            return "bullish"
        elif self.current_level in [SentimentLevel.EXTREME_GREED, SentimentLevel.GREED]:
            return "bearish"
        return "neutral"

    def get_trend_signal(self) -> str:
        """Get trend-following signal (non-contrarian)"""
        if self.current_level in [SentimentLevel.GREED, SentimentLevel.EXTREME_GREED]:
            return "bullish"
        elif self.current_level in [SentimentLevel.FEAR, SentimentLevel.EXTREME_FEAR]:
            return "bearish"
        return "neutral"

    def is_at_extreme(self) -> bool:
        """Check if at sentiment extreme"""
        return self.current_level in [
            SentimentLevel.EXTREME_FEAR,
            SentimentLevel.EXTREME_GREED
        ]

    def reset(self):
        """Reset index"""
        self.components.clear()
        self.history.clear()
        self.current_score = None
        self.current_level = None


class SentimentDivergence:
    """
    Sentiment-Price Divergence Detector

    Detects when sentiment and price action diverge.
    """

    def __init__(self, lookback: int = 20):
        """
        Args:
            lookback: Lookback period for divergence detection
        """
        self.lookback = lookback
        self.sentiment_history: deque = deque(maxlen=lookback)
        self.price_history: deque = deque(maxlen=lookback)
        self.divergences: List[Dict[str, Any]] = []

    def update(
        self,
        sentiment: float,
        price: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Update with new sentiment and price data.

        Args:
            sentiment: Sentiment value (0-100)
            price: Price value
            timestamp: Data timestamp

        Returns:
            Divergence dict if detected, else None
        """
        ts = timestamp or datetime.now()

        self.sentiment_history.append(sentiment)
        self.price_history.append(price)

        if len(self.sentiment_history) < self.lookback:
            return None

        # Calculate trends
        x = np.arange(self.lookback)
        sentiment_arr = np.array(list(self.sentiment_history))
        price_arr = np.array(list(self.price_history))

        sentiment_slope = np.polyfit(x, sentiment_arr, 1)[0]
        price_slope = np.polyfit(x, price_arr, 1)[0]

        # Normalize price slope
        price_slope_pct = price_slope / np.mean(price_arr) * 100

        divergence = None

        # Bullish divergence: price falling, sentiment rising
        if price_slope_pct < -0.5 and sentiment_slope > 1:
            divergence = {
                "timestamp": ts,
                "type": "bullish_divergence",
                "signal": "bullish",
                "price_trend": "falling",
                "sentiment_trend": "rising",
                "strength": min(abs(price_slope_pct) + sentiment_slope, 10) / 10,
            }

        # Bearish divergence: price rising, sentiment falling
        elif price_slope_pct > 0.5 and sentiment_slope < -1:
            divergence = {
                "timestamp": ts,
                "type": "bearish_divergence",
                "signal": "bearish",
                "price_trend": "rising",
                "sentiment_trend": "falling",
                "strength": min(price_slope_pct + abs(sentiment_slope), 10) / 10,
            }

        if divergence:
            self.divergences.append(divergence)

        return divergence

    def get_recent_divergences(self, count: int = 5) -> List[Dict[str, Any]]:
        """Get recent divergences"""
        return self.divergences[-count:]

    def reset(self):
        """Reset detector"""
        self.sentiment_history.clear()
        self.price_history.clear()
        self.divergences.clear()


class SentimentAnalyzer:
    """
    Comprehensive Sentiment Analyzer

    Combines multiple sentiment indicators for trading signals.
    """

    def __init__(
        self,
        put_call_fear: float = 1.2,
        put_call_greed: float = 0.7,
        vix_fear: float = 25.0,
        vix_panic: float = 35.0,
        vix_complacency: float = 12.0
    ):
        """
        Args:
            put_call_fear: Put/call fear threshold
            put_call_greed: Put/call greed threshold
            vix_fear: VIX fear level
            vix_panic: VIX panic level
            vix_complacency: VIX complacency level
        """
        self.put_call = PutCallAnalyzer(
            fear_threshold=put_call_fear,
            greed_threshold=put_call_greed
        )
        self.vix = VIXAnalyzer(
            fear_level=vix_fear,
            panic_level=vix_panic,
            complacency_level=vix_complacency
        )
        self.fear_greed = FearGreedIndex()
        self.divergence = SentimentDivergence()

        self.last_composite: Optional[Tuple[float, SentimentLevel]] = None

    def update_put_call(
        self,
        put_volume: int,
        call_volume: int,
        timestamp: Optional[datetime] = None
    ) -> SentimentReading:
        """Update put/call ratio"""
        reading = self.put_call.update(put_volume, call_volume, timestamp)
        return reading

    def update_vix(
        self,
        vix: float,
        timestamp: Optional[datetime] = None
    ) -> SentimentReading:
        """Update VIX"""
        reading = self.vix.update(vix, timestamp)
        return reading

    def update_composite(
        self,
        put_call_value: Optional[float] = None,
        vix_value: Optional[float] = None,
        market_momentum: Optional[float] = None,
        breadth: Optional[float] = None,
        price: Optional[float] = None,
        timestamp: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Update composite sentiment indicators.

        Args:
            put_call_value: Put/call sentiment (0-100)
            vix_value: VIX sentiment (0-100)
            market_momentum: Momentum (0-100)
            breadth: Breadth (0-100)
            price: Current price for divergence
            timestamp: Data timestamp

        Returns:
            Analysis results
        """
        ts = timestamp or datetime.now()

        # Update Fear & Greed
        score, level = self.fear_greed.update(
            put_call=put_call_value,
            vix=vix_value,
            market_momentum=market_momentum,
            stock_breadth=breadth,
            timestamp=ts
        )

        self.last_composite = (score, level)

        # Check for divergence if price provided
        divergence = None
        if price is not None and score is not None:
            divergence = self.divergence.update(score, price, ts)

        return {
            "timestamp": ts,
            "score": score,
            "level": level.value,
            "contrarian_signal": self.fear_greed.get_contrarian_signal(),
            "trend_signal": self.fear_greed.get_trend_signal(),
            "is_extreme": self.fear_greed.is_at_extreme(),
            "divergence": divergence,
        }

    def get_trading_bias(self) -> str:
        """
        Get overall trading bias from sentiment.

        Uses contrarian approach at extremes,
        trend-following in middle ranges.

        Returns:
            "bullish", "bearish", or "neutral"
        """
        if not self.last_composite:
            return "neutral"

        score, level = self.last_composite

        # Contrarian at extremes
        if level == SentimentLevel.EXTREME_FEAR:
            return "bullish"
        elif level == SentimentLevel.EXTREME_GREED:
            return "bearish"

        # Consider VIX regime
        vix_regime = self.vix.get_vix_regime()
        if vix_regime == "panic":
            return "bullish"
        elif vix_regime == "complacent":
            return "bearish"

        # Check for mean reversion
        mean_rev = self.vix.is_mean_reverting()
        if mean_rev == "reverting_down":
            return "bullish"
        elif mean_rev == "reverting_up":
            return "bearish"

        # Default to trend in normal conditions
        if level == SentimentLevel.GREED:
            return "bullish"
        elif level == SentimentLevel.FEAR:
            return "neutral"  # Wait for extreme or confirmation

        return "neutral"

    def get_summary(self) -> Dict[str, Any]:
        """Get comprehensive sentiment summary"""
        put_call_pct = self.put_call.get_ratio_percentile()
        vix_pct = self.vix.get_vix_percentile()

        return {
            "composite_score": self.last_composite[0] if self.last_composite else None,
            "composite_level": self.last_composite[1].value if self.last_composite else None,
            "trading_bias": self.get_trading_bias(),
            "put_call": {
                "current_ratio": self.put_call.get_current_ratio(),
                "average_ratio": self.put_call.get_average_ratio(),
                "percentile": put_call_pct,
                "is_extreme": self.put_call.is_extreme(),
            },
            "vix": {
                "current": self.vix.vix_values[-1] if self.vix.vix_values else None,
                "regime": self.vix.get_vix_regime(),
                "percentile": vix_pct,
                "mean_reverting": self.vix.is_mean_reverting(),
            },
            "fear_greed": {
                "score": self.fear_greed.current_score,
                "level": self.fear_greed.current_level.value if self.fear_greed.current_level else None,
                "is_extreme": self.fear_greed.is_at_extreme(),
                "contrarian_signal": self.fear_greed.get_contrarian_signal(),
            },
            "recent_divergences": self.divergence.get_recent_divergences(3),
        }

    def reset(self):
        """Reset all analyzers"""
        self.put_call.reset()
        self.vix.reset()
        self.fear_greed.reset()
        self.divergence.reset()
        self.last_composite = None
