"""
Market Breadth Analyzer
=======================
Calculate and analyze market breadth indicators for understanding market internals.

Market breadth measures the strength of market moves by analyzing how many
stocks participate in the move, providing insights into market health.
"""

import numpy as np
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Union
import logging

logger = logging.getLogger(__name__)


class BreadthIndicatorType(Enum):
    """Types of breadth indicators"""
    ADVANCE_DECLINE_LINE = "ad_line"
    ADVANCE_DECLINE_RATIO = "ad_ratio"
    MCCLELLAN_OSCILLATOR = "mcclellan_osc"
    MCCLELLAN_SUMMATION = "mcclellan_sum"
    PERCENT_ABOVE_MA50 = "pct_above_ma50"
    PERCENT_ABOVE_MA200 = "pct_above_ma200"
    NEW_HIGHS_LOWS = "highs_lows"
    NEW_HIGHS_LOWS_RATIO = "hl_ratio"
    TRIN = "trin"
    CUMULATIVE_VOLUME = "cum_volume"
    UP_DOWN_VOLUME = "up_down_volume"
    HIGH_LOW_INDEX = "high_low_index"


class MarketBreadthSignal(Enum):
    """Breadth-based market signals"""
    STRONG_BULLISH = "strong_bullish"
    BULLISH = "bullish"
    NEUTRAL = "neutral"
    BEARISH = "bearish"
    STRONG_BEARISH = "strong_bearish"
    DIVERGENCE_WARNING = "divergence_warning"


class DivergenceType(Enum):
    """Types of breadth divergences"""
    BULLISH = "bullish"  # Price making lows, breadth improving
    BEARISH = "bearish"  # Price making highs, breadth deteriorating
    NONE = "none"


@dataclass
class BreadthReading:
    """Single breadth indicator reading"""
    timestamp: datetime
    indicator_type: BreadthIndicatorType
    value: float
    signal: MarketBreadthSignal
    advances: int = 0
    declines: int = 0
    unchanged: int = 0
    metadata: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "indicator": self.indicator_type.value,
            "value": round(self.value, 4),
            "signal": self.signal.value,
            "advances": self.advances,
            "declines": self.declines,
            "unchanged": self.unchanged,
            "metadata": self.metadata
        }


@dataclass
class BreadthDivergence:
    """Detected divergence between price and breadth"""
    timestamp: datetime
    divergence_type: DivergenceType
    indicator: BreadthIndicatorType
    price_trend: str  # "up" or "down"
    breadth_trend: str  # "up" or "down"
    strength: float  # 0-1 strength score
    periods: int  # How many periods the divergence spans

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "type": self.divergence_type.value,
            "indicator": self.indicator.value,
            "price_trend": self.price_trend,
            "breadth_trend": self.breadth_trend,
            "strength": round(self.strength, 4),
            "periods": self.periods
        }


class AdvanceDeclineCalculator:
    """
    Calculate Advance/Decline indicators.

    The A/D line is one of the oldest and most widely used
    breadth indicators for gauging market health.
    """

    def __init__(self):
        self.cumulative_ad: float = 0.0
        self.history: List[Dict] = []

    def update(
        self,
        advances: int,
        declines: int,
        unchanged: int = 0,
        timestamp: Optional[datetime] = None
    ) -> Tuple[float, float]:
        """
        Update A/D calculations with new data.

        Args:
            advances: Number of advancing issues
            declines: Number of declining issues
            unchanged: Number of unchanged issues
            timestamp: Optional timestamp

        Returns:
            (ad_line_value, ad_ratio)
        """
        ts = timestamp or datetime.now()

        # Net advances
        net_advances = advances - declines

        # Update cumulative A/D line
        self.cumulative_ad += net_advances

        # Calculate A/D ratio
        total = advances + declines
        if total > 0:
            ad_ratio = advances / total
        else:
            ad_ratio = 0.5

        # Store history
        self.history.append({
            "timestamp": ts,
            "advances": advances,
            "declines": declines,
            "unchanged": unchanged,
            "net_advances": net_advances,
            "cumulative_ad": self.cumulative_ad,
            "ad_ratio": ad_ratio
        })

        return self.cumulative_ad, ad_ratio

    def get_ad_line(self, periods: int = 0) -> List[float]:
        """Get A/D line values, optionally limited to last N periods"""
        if periods <= 0 or periods >= len(self.history):
            return [h["cumulative_ad"] for h in self.history]
        return [h["cumulative_ad"] for h in self.history[-periods:]]

    def get_thrust(self, window: int = 10) -> float:
        """
        Calculate breadth thrust.

        A breadth thrust occurs when advances overwhelm declines,
        often signaling a strong market move.

        Returns:
            Thrust value (ratio of strong advance days in window)
        """
        if len(self.history) < window:
            return 0.0

        recent = self.history[-window:]
        thrust_days = sum(
            1 for h in recent
            if h["ad_ratio"] > 0.65  # More than 65% advances
        )

        return thrust_days / window

    def reset(self):
        """Reset cumulative values"""
        self.cumulative_ad = 0.0
        self.history = []


class McClellanCalculator:
    """
    Calculate McClellan Oscillator and Summation Index.

    The McClellan Oscillator is a breadth momentum indicator
    derived from Net Advances (advances minus declines).
    """

    def __init__(self, fast_period: int = 19, slow_period: int = 39):
        """
        Initialize McClellan calculator.

        Args:
            fast_period: Fast EMA period (default 19, ~10% smoothing)
            slow_period: Slow EMA period (default 39, ~5% smoothing)
        """
        self.fast_period = fast_period
        self.slow_period = slow_period

        # EMA multipliers
        self.fast_mult = 2 / (fast_period + 1)
        self.slow_mult = 2 / (slow_period + 1)

        self.fast_ema: Optional[float] = None
        self.slow_ema: Optional[float] = None
        self.summation_index: float = 0.0

        self.history: List[Dict] = []

    def update(
        self,
        advances: int,
        declines: int,
        timestamp: Optional[datetime] = None
    ) -> Tuple[float, float]:
        """
        Update McClellan calculations.

        Args:
            advances: Number of advancing issues
            declines: Number of declining issues
            timestamp: Optional timestamp

        Returns:
            (oscillator_value, summation_index)
        """
        ts = timestamp or datetime.now()

        # Net advances (raw breadth)
        net_advances = advances - declines

        # Update EMAs
        if self.fast_ema is None:
            self.fast_ema = float(net_advances)
            self.slow_ema = float(net_advances)
        else:
            self.fast_ema = (net_advances - self.fast_ema) * self.fast_mult + self.fast_ema
            self.slow_ema = (net_advances - self.slow_ema) * self.slow_mult + self.slow_ema

        # McClellan Oscillator
        oscillator = self.fast_ema - self.slow_ema

        # Summation Index (cumulative oscillator)
        self.summation_index += oscillator

        # Store history
        self.history.append({
            "timestamp": ts,
            "net_advances": net_advances,
            "fast_ema": self.fast_ema,
            "slow_ema": self.slow_ema,
            "oscillator": oscillator,
            "summation": self.summation_index
        })

        return oscillator, self.summation_index

    def get_oscillator_signal(self) -> MarketBreadthSignal:
        """Get signal from current oscillator value"""
        if not self.history:
            return MarketBreadthSignal.NEUTRAL

        osc = self.history[-1]["oscillator"]

        if osc > 100:
            return MarketBreadthSignal.STRONG_BULLISH
        elif osc > 50:
            return MarketBreadthSignal.BULLISH
        elif osc < -100:
            return MarketBreadthSignal.STRONG_BEARISH
        elif osc < -50:
            return MarketBreadthSignal.BEARISH
        else:
            return MarketBreadthSignal.NEUTRAL

    def is_overbought(self, threshold: float = 100) -> bool:
        """Check if oscillator is overbought"""
        if not self.history:
            return False
        return self.history[-1]["oscillator"] > threshold

    def is_oversold(self, threshold: float = -100) -> bool:
        """Check if oscillator is oversold"""
        if not self.history:
            return False
        return self.history[-1]["oscillator"] < threshold

    def reset(self):
        """Reset all calculations"""
        self.fast_ema = None
        self.slow_ema = None
        self.summation_index = 0.0
        self.history = []


class MarketBreadthAnalyzer:
    """
    Comprehensive market breadth analyzer.

    Combines multiple breadth indicators for market health assessment.
    """

    def __init__(
        self,
        mcclellan_fast: int = 19,
        mcclellan_slow: int = 39
    ):
        """
        Initialize breadth analyzer.

        Args:
            mcclellan_fast: Fast period for McClellan
            mcclellan_slow: Slow period for McClellan
        """
        self.ad_calculator = AdvanceDeclineCalculator()
        self.mcclellan = McClellanCalculator(mcclellan_fast, mcclellan_slow)

        # Additional tracking
        self.highs_lows_history: List[Dict] = []
        self.percent_above_ma_history: List[Dict] = []
        self.trin_history: List[Dict] = []
        self.price_history: List[float] = []

    def update_advance_decline(
        self,
        advances: int,
        declines: int,
        unchanged: int = 0,
        timestamp: Optional[datetime] = None
    ) -> BreadthReading:
        """
        Update with advance/decline data.

        Args:
            advances: Number of advancing issues
            declines: Number of declining issues
            unchanged: Number of unchanged issues
            timestamp: Optional timestamp

        Returns:
            BreadthReading with A/D line data
        """
        ts = timestamp or datetime.now()

        # Update calculators
        ad_line, ad_ratio = self.ad_calculator.update(
            advances, declines, unchanged, ts
        )
        self.mcclellan.update(advances, declines, ts)

        # Determine signal
        signal = self._get_ad_signal(ad_ratio)

        return BreadthReading(
            timestamp=ts,
            indicator_type=BreadthIndicatorType.ADVANCE_DECLINE_LINE,
            value=ad_line,
            signal=signal,
            advances=advances,
            declines=declines,
            unchanged=unchanged,
            metadata={
                "ad_ratio": ad_ratio,
                "mcclellan_osc": self.mcclellan.history[-1]["oscillator"],
                "mcclellan_sum": self.mcclellan.history[-1]["summation"]
            }
        )

    def update_highs_lows(
        self,
        new_highs: int,
        new_lows: int,
        timestamp: Optional[datetime] = None
    ) -> BreadthReading:
        """
        Update with new highs/lows data.

        Args:
            new_highs: Number of new 52-week highs
            new_lows: Number of new 52-week lows
            timestamp: Optional timestamp

        Returns:
            BreadthReading with highs/lows data
        """
        ts = timestamp or datetime.now()

        net_highs = new_highs - new_lows
        total = new_highs + new_lows

        if total > 0:
            hl_ratio = new_highs / total
            hl_index = (new_highs - new_lows) / total * 100
        else:
            hl_ratio = 0.5
            hl_index = 0.0

        self.highs_lows_history.append({
            "timestamp": ts,
            "new_highs": new_highs,
            "new_lows": new_lows,
            "net_highs": net_highs,
            "hl_ratio": hl_ratio,
            "hl_index": hl_index
        })

        signal = self._get_hl_signal(hl_ratio)

        return BreadthReading(
            timestamp=ts,
            indicator_type=BreadthIndicatorType.NEW_HIGHS_LOWS,
            value=net_highs,
            signal=signal,
            metadata={
                "new_highs": new_highs,
                "new_lows": new_lows,
                "hl_ratio": hl_ratio,
                "hl_index": hl_index
            }
        )

    def update_percent_above_ma(
        self,
        total_stocks: int,
        above_ma50: int,
        above_ma200: int,
        timestamp: Optional[datetime] = None
    ) -> BreadthReading:
        """
        Update percentage of stocks above moving averages.

        Args:
            total_stocks: Total number of stocks in universe
            above_ma50: Stocks above 50-day MA
            above_ma200: Stocks above 200-day MA
            timestamp: Optional timestamp

        Returns:
            BreadthReading with MA percentage data
        """
        ts = timestamp or datetime.now()

        if total_stocks > 0:
            pct_above_50 = (above_ma50 / total_stocks) * 100
            pct_above_200 = (above_ma200 / total_stocks) * 100
        else:
            pct_above_50 = 50.0
            pct_above_200 = 50.0

        self.percent_above_ma_history.append({
            "timestamp": ts,
            "total_stocks": total_stocks,
            "above_ma50": above_ma50,
            "above_ma200": above_ma200,
            "pct_above_50": pct_above_50,
            "pct_above_200": pct_above_200
        })

        signal = self._get_ma_pct_signal(pct_above_50, pct_above_200)

        return BreadthReading(
            timestamp=ts,
            indicator_type=BreadthIndicatorType.PERCENT_ABOVE_MA50,
            value=pct_above_50,
            signal=signal,
            metadata={
                "pct_above_50": pct_above_50,
                "pct_above_200": pct_above_200,
                "total_stocks": total_stocks
            }
        )

    def update_trin(
        self,
        advances: int,
        declines: int,
        advancing_volume: float,
        declining_volume: float,
        timestamp: Optional[datetime] = None
    ) -> BreadthReading:
        """
        Calculate TRIN (Arms Index).

        TRIN = (Advances/Declines) / (Advancing Volume/Declining Volume)

        < 1.0 = Bullish (more volume in advancing issues)
        > 1.0 = Bearish (more volume in declining issues)

        Args:
            advances: Number of advancing issues
            declines: Number of declining issues
            advancing_volume: Total volume in advancing issues
            declining_volume: Total volume in declining issues
            timestamp: Optional timestamp

        Returns:
            BreadthReading with TRIN data
        """
        ts = timestamp or datetime.now()

        # Calculate TRIN
        if declines > 0 and declining_volume > 0:
            ad_ratio = advances / declines
            vol_ratio = advancing_volume / declining_volume
            trin = ad_ratio / vol_ratio if vol_ratio > 0 else 1.0
        else:
            trin = 1.0

        self.trin_history.append({
            "timestamp": ts,
            "trin": trin,
            "advances": advances,
            "declines": declines,
            "advancing_volume": advancing_volume,
            "declining_volume": declining_volume
        })

        signal = self._get_trin_signal(trin)

        return BreadthReading(
            timestamp=ts,
            indicator_type=BreadthIndicatorType.TRIN,
            value=trin,
            signal=signal,
            advances=advances,
            declines=declines,
            metadata={
                "advancing_volume": advancing_volume,
                "declining_volume": declining_volume
            }
        )

    def add_price(self, price: float):
        """Add price observation for divergence detection"""
        self.price_history.append(price)

    def detect_divergence(
        self,
        lookback: int = 20
    ) -> Optional[BreadthDivergence]:
        """
        Detect divergences between price and breadth.

        Args:
            lookback: Number of periods to analyze

        Returns:
            BreadthDivergence if found, None otherwise
        """
        if len(self.price_history) < lookback:
            return None
        if len(self.ad_calculator.history) < lookback:
            return None

        prices = self.price_history[-lookback:]
        ad_values = self.ad_calculator.get_ad_line(lookback)

        if len(ad_values) < lookback:
            return None

        # Calculate trends using linear regression slope
        price_trend = self._calculate_trend(prices)
        breadth_trend = self._calculate_trend(ad_values)

        # Detect divergence
        divergence_type = DivergenceType.NONE

        # Bearish divergence: price up, breadth down
        if price_trend > 0.5 and breadth_trend < -0.5:
            divergence_type = DivergenceType.BEARISH
        # Bullish divergence: price down, breadth up
        elif price_trend < -0.5 and breadth_trend > 0.5:
            divergence_type = DivergenceType.BULLISH

        if divergence_type != DivergenceType.NONE:
            # Calculate divergence strength
            strength = min(abs(price_trend - breadth_trend) / 2, 1.0)

            return BreadthDivergence(
                timestamp=datetime.now(),
                divergence_type=divergence_type,
                indicator=BreadthIndicatorType.ADVANCE_DECLINE_LINE,
                price_trend="up" if price_trend > 0 else "down",
                breadth_trend="up" if breadth_trend > 0 else "down",
                strength=strength,
                periods=lookback
            )

        return None

    def get_composite_signal(self) -> MarketBreadthSignal:
        """
        Get composite signal from all breadth indicators.

        Returns:
            Overall market breadth signal
        """
        signals = []
        weights = []

        # A/D Line signal
        if self.ad_calculator.history:
            ad_ratio = self.ad_calculator.history[-1]["ad_ratio"]
            signals.append(self._signal_to_score(self._get_ad_signal(ad_ratio)))
            weights.append(1.0)

        # McClellan signal
        if self.mcclellan.history:
            signals.append(self._signal_to_score(self.mcclellan.get_oscillator_signal()))
            weights.append(1.5)  # Higher weight for McClellan

        # Highs/Lows signal
        if self.highs_lows_history:
            hl_ratio = self.highs_lows_history[-1]["hl_ratio"]
            signals.append(self._signal_to_score(self._get_hl_signal(hl_ratio)))
            weights.append(1.0)

        # MA percentage signal
        if self.percent_above_ma_history:
            pct_50 = self.percent_above_ma_history[-1]["pct_above_50"]
            pct_200 = self.percent_above_ma_history[-1]["pct_above_200"]
            signals.append(self._signal_to_score(self._get_ma_pct_signal(pct_50, pct_200)))
            weights.append(1.2)

        # TRIN signal
        if self.trin_history:
            trin = self.trin_history[-1]["trin"]
            signals.append(self._signal_to_score(self._get_trin_signal(trin)))
            weights.append(0.8)

        if not signals:
            return MarketBreadthSignal.NEUTRAL

        # Weighted average
        total_weight = sum(weights)
        weighted_score = sum(s * w for s, w in zip(signals, weights)) / total_weight

        return self._score_to_signal(weighted_score)

    def get_summary(self) -> Dict:
        """Get comprehensive breadth summary"""
        summary = {
            "timestamp": datetime.now().isoformat(),
            "composite_signal": self.get_composite_signal().value,
            "indicators": {}
        }

        if self.ad_calculator.history:
            latest = self.ad_calculator.history[-1]
            summary["indicators"]["advance_decline"] = {
                "ad_line": latest["cumulative_ad"],
                "ad_ratio": round(latest["ad_ratio"], 4),
                "advances": latest["advances"],
                "declines": latest["declines"],
                "thrust": round(self.ad_calculator.get_thrust(), 4)
            }

        if self.mcclellan.history:
            latest = self.mcclellan.history[-1]
            summary["indicators"]["mcclellan"] = {
                "oscillator": round(latest["oscillator"], 2),
                "summation_index": round(latest["summation"], 2),
                "overbought": self.mcclellan.is_overbought(),
                "oversold": self.mcclellan.is_oversold()
            }

        if self.highs_lows_history:
            latest = self.highs_lows_history[-1]
            summary["indicators"]["highs_lows"] = {
                "new_highs": latest["new_highs"],
                "new_lows": latest["new_lows"],
                "hl_ratio": round(latest["hl_ratio"], 4),
                "hl_index": round(latest["hl_index"], 2)
            }

        if self.percent_above_ma_history:
            latest = self.percent_above_ma_history[-1]
            summary["indicators"]["percent_above_ma"] = {
                "above_ma50_pct": round(latest["pct_above_50"], 2),
                "above_ma200_pct": round(latest["pct_above_200"], 2)
            }

        if self.trin_history:
            latest = self.trin_history[-1]
            summary["indicators"]["trin"] = {
                "value": round(latest["trin"], 4),
                "interpretation": "bullish" if latest["trin"] < 1 else "bearish"
            }

        # Check for divergence
        divergence = self.detect_divergence()
        if divergence:
            summary["divergence"] = divergence.to_dict()

        return summary

    def reset(self):
        """Reset all calculations"""
        self.ad_calculator.reset()
        self.mcclellan.reset()
        self.highs_lows_history = []
        self.percent_above_ma_history = []
        self.trin_history = []
        self.price_history = []

    def _get_ad_signal(self, ad_ratio: float) -> MarketBreadthSignal:
        """Get signal from A/D ratio"""
        if ad_ratio > 0.7:
            return MarketBreadthSignal.STRONG_BULLISH
        elif ad_ratio > 0.55:
            return MarketBreadthSignal.BULLISH
        elif ad_ratio < 0.3:
            return MarketBreadthSignal.STRONG_BEARISH
        elif ad_ratio < 0.45:
            return MarketBreadthSignal.BEARISH
        else:
            return MarketBreadthSignal.NEUTRAL

    def _get_hl_signal(self, hl_ratio: float) -> MarketBreadthSignal:
        """Get signal from highs/lows ratio"""
        if hl_ratio > 0.75:
            return MarketBreadthSignal.STRONG_BULLISH
        elif hl_ratio > 0.55:
            return MarketBreadthSignal.BULLISH
        elif hl_ratio < 0.25:
            return MarketBreadthSignal.STRONG_BEARISH
        elif hl_ratio < 0.45:
            return MarketBreadthSignal.BEARISH
        else:
            return MarketBreadthSignal.NEUTRAL

    def _get_ma_pct_signal(
        self,
        pct_above_50: float,
        pct_above_200: float
    ) -> MarketBreadthSignal:
        """Get signal from MA percentage"""
        avg_pct = (pct_above_50 + pct_above_200) / 2

        if avg_pct > 80:
            return MarketBreadthSignal.STRONG_BULLISH
        elif avg_pct > 60:
            return MarketBreadthSignal.BULLISH
        elif avg_pct < 20:
            return MarketBreadthSignal.STRONG_BEARISH
        elif avg_pct < 40:
            return MarketBreadthSignal.BEARISH
        else:
            return MarketBreadthSignal.NEUTRAL

    def _get_trin_signal(self, trin: float) -> MarketBreadthSignal:
        """Get signal from TRIN value"""
        # TRIN is inverted: low = bullish, high = bearish
        if trin < 0.75:
            return MarketBreadthSignal.STRONG_BULLISH
        elif trin < 0.9:
            return MarketBreadthSignal.BULLISH
        elif trin > 1.5:
            return MarketBreadthSignal.STRONG_BEARISH
        elif trin > 1.1:
            return MarketBreadthSignal.BEARISH
        else:
            return MarketBreadthSignal.NEUTRAL

    def _calculate_trend(self, values: List[float]) -> float:
        """Calculate normalized trend slope"""
        if len(values) < 2:
            return 0.0

        x = np.arange(len(values))
        y = np.array(values)

        # Simple linear regression slope
        n = len(values)
        slope = (n * np.sum(x * y) - np.sum(x) * np.sum(y)) / (n * np.sum(x**2) - np.sum(x)**2)

        # Normalize by standard deviation
        std = np.std(y)
        if std > 0:
            normalized_slope = slope * n / std
        else:
            normalized_slope = 0.0

        return normalized_slope

    def _signal_to_score(self, signal: MarketBreadthSignal) -> float:
        """Convert signal to numeric score"""
        scores = {
            MarketBreadthSignal.STRONG_BULLISH: 2.0,
            MarketBreadthSignal.BULLISH: 1.0,
            MarketBreadthSignal.NEUTRAL: 0.0,
            MarketBreadthSignal.BEARISH: -1.0,
            MarketBreadthSignal.STRONG_BEARISH: -2.0,
            MarketBreadthSignal.DIVERGENCE_WARNING: 0.0
        }
        return scores.get(signal, 0.0)

    def _score_to_signal(self, score: float) -> MarketBreadthSignal:
        """Convert numeric score to signal"""
        if score > 1.5:
            return MarketBreadthSignal.STRONG_BULLISH
        elif score > 0.5:
            return MarketBreadthSignal.BULLISH
        elif score < -1.5:
            return MarketBreadthSignal.STRONG_BEARISH
        elif score < -0.5:
            return MarketBreadthSignal.BEARISH
        else:
            return MarketBreadthSignal.NEUTRAL


class BreadthSignalGenerator:
    """
    Generate trading signals from breadth analysis.

    Combines multiple breadth indicators to produce actionable signals.
    """

    def __init__(
        self,
        thrust_threshold: float = 0.8,
        divergence_lookback: int = 20,
        oversold_threshold: float = -100,
        overbought_threshold: float = 100
    ):
        """
        Initialize signal generator.

        Args:
            thrust_threshold: Threshold for thrust signals
            divergence_lookback: Lookback for divergence detection
            oversold_threshold: McClellan oversold threshold
            overbought_threshold: McClellan overbought threshold
        """
        self.thrust_threshold = thrust_threshold
        self.divergence_lookback = divergence_lookback
        self.oversold_threshold = oversold_threshold
        self.overbought_threshold = overbought_threshold

        self.analyzer = MarketBreadthAnalyzer()

    def update(
        self,
        advances: int,
        declines: int,
        new_highs: int = 0,
        new_lows: int = 0,
        advancing_volume: float = 0,
        declining_volume: float = 0,
        total_stocks: int = 0,
        above_ma50: int = 0,
        above_ma200: int = 0,
        price: Optional[float] = None,
        timestamp: Optional[datetime] = None
    ) -> List[BreadthReading]:
        """
        Update with comprehensive breadth data.

        Args:
            advances: Advancing issues
            declines: Declining issues
            new_highs: New 52-week highs
            new_lows: New 52-week lows
            advancing_volume: Volume in advancing issues
            declining_volume: Volume in declining issues
            total_stocks: Total stocks in universe
            above_ma50: Stocks above 50-day MA
            above_ma200: Stocks above 200-day MA
            price: Index price for divergence detection
            timestamp: Optional timestamp

        Returns:
            List of BreadthReadings
        """
        readings = []

        # A/D Line
        reading = self.analyzer.update_advance_decline(
            advances, declines, 0, timestamp
        )
        readings.append(reading)

        # Highs/Lows
        if new_highs > 0 or new_lows > 0:
            reading = self.analyzer.update_highs_lows(
                new_highs, new_lows, timestamp
            )
            readings.append(reading)

        # TRIN
        if advancing_volume > 0 or declining_volume > 0:
            reading = self.analyzer.update_trin(
                advances, declines,
                advancing_volume, declining_volume,
                timestamp
            )
            readings.append(reading)

        # MA Percentages
        if total_stocks > 0:
            reading = self.analyzer.update_percent_above_ma(
                total_stocks, above_ma50, above_ma200, timestamp
            )
            readings.append(reading)

        # Price for divergence
        if price is not None:
            self.analyzer.add_price(price)

        return readings

    def get_signals(self) -> Dict:
        """
        Get all current signals.

        Returns:
            Dictionary of signal information
        """
        signals = {
            "composite": self.analyzer.get_composite_signal().value,
            "signals": [],
            "warnings": []
        }

        # Check for thrust
        thrust = self.analyzer.ad_calculator.get_thrust()
        if thrust >= self.thrust_threshold:
            signals["signals"].append({
                "type": "breadth_thrust",
                "direction": "bullish",
                "strength": thrust
            })

        # Check McClellan extremes
        if self.analyzer.mcclellan.is_overbought(self.overbought_threshold):
            signals["warnings"].append({
                "type": "overbought",
                "indicator": "mcclellan_oscillator",
                "value": self.analyzer.mcclellan.history[-1]["oscillator"]
            })
        elif self.analyzer.mcclellan.is_oversold(self.oversold_threshold):
            signals["signals"].append({
                "type": "oversold_bounce",
                "direction": "bullish",
                "value": self.analyzer.mcclellan.history[-1]["oscillator"]
            })

        # Check for divergence
        divergence = self.analyzer.detect_divergence(self.divergence_lookback)
        if divergence:
            signals["warnings"].append({
                "type": "divergence",
                "direction": divergence.divergence_type.value,
                "strength": divergence.strength
            })

        return signals

    def get_summary(self) -> Dict:
        """Get full breadth summary"""
        return self.analyzer.get_summary()

    def reset(self):
        """Reset all state"""
        self.analyzer.reset()
