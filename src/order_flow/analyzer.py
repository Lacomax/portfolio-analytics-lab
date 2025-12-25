"""
Order Flow Analysis Implementation
==================================
Volume-based technical analysis and order flow indicators.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Tuple, Any
import numpy as np
from collections import deque


class FlowDirection(Enum):
    """Order flow direction classification"""
    STRONG_BUYING = "strong_buying"
    BUYING = "buying"
    NEUTRAL = "neutral"
    SELLING = "selling"
    STRONG_SELLING = "strong_selling"


@dataclass
class VolumeBar:
    """Single bar of volume data"""
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int

    @property
    def is_up(self) -> bool:
        """Check if bar closed higher"""
        return self.close >= self.open

    @property
    def body_size(self) -> float:
        """Get absolute body size"""
        return abs(self.close - self.open)

    @property
    def range_size(self) -> float:
        """Get high-low range"""
        return self.high - self.low

    @property
    def typical_price(self) -> float:
        """Calculate typical price (HLC/3)"""
        return (self.high + self.low + self.close) / 3

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "is_up": self.is_up,
        }


@dataclass
class VolumeProfile:
    """Volume distribution at price levels"""
    price_levels: List[float]
    volume_at_price: List[int]
    poc: float  # Point of Control (highest volume price)
    value_area_high: float
    value_area_low: float
    total_volume: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "poc": self.poc,
            "value_area_high": self.value_area_high,
            "value_area_low": self.value_area_low,
            "total_volume": self.total_volume,
        }


@dataclass
class OrderFlowSignal:
    """Order flow trading signal"""
    timestamp: datetime
    direction: FlowDirection
    strength: float  # 0-1
    indicator: str
    value: float
    threshold: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "direction": self.direction.value,
            "strength": self.strength,
            "indicator": self.indicator,
            "value": self.value,
            "threshold": self.threshold,
        }


class OBVCalculator:
    """
    On-Balance Volume Calculator

    OBV uses volume flow to predict changes in stock price.
    Rising OBV reflects positive volume pressure that can lead to higher prices.
    """

    def __init__(self):
        self.obv: float = 0.0
        self.prev_close: Optional[float] = None
        self.history: List[Dict[str, Any]] = []

    def update(
        self,
        close: float,
        volume: int,
        timestamp: Optional[datetime] = None
    ) -> float:
        """
        Update OBV with new bar data.

        Args:
            close: Closing price
            volume: Bar volume
            timestamp: Optional timestamp

        Returns:
            Current OBV value
        """
        if self.prev_close is not None:
            if close > self.prev_close:
                self.obv += volume
            elif close < self.prev_close:
                self.obv -= volume
            # Equal close: OBV unchanged

        self.prev_close = close

        self.history.append({
            "timestamp": timestamp or datetime.now(),
            "close": close,
            "volume": volume,
            "obv": self.obv,
        })

        return self.obv

    def get_trend(self, lookback: int = 20) -> Optional[str]:
        """
        Determine OBV trend direction.

        Args:
            lookback: Number of bars to analyze

        Returns:
            Trend direction: "bullish", "bearish", or "neutral"
        """
        if len(self.history) < lookback:
            return None

        recent = [h["obv"] for h in self.history[-lookback:]]

        # Simple linear regression slope
        x = np.arange(len(recent))
        slope = np.polyfit(x, recent, 1)[0]

        if slope > 0:
            return "bullish"
        elif slope < 0:
            return "bearish"
        return "neutral"

    def get_divergence(
        self,
        prices: List[float],
        lookback: int = 20
    ) -> Optional[str]:
        """
        Detect OBV-price divergence.

        Args:
            prices: Recent closing prices
            lookback: Number of bars to analyze

        Returns:
            "bullish_divergence", "bearish_divergence", or None
        """
        if len(self.history) < lookback or len(prices) < lookback:
            return None

        recent_obv = [h["obv"] for h in self.history[-lookback:]]
        recent_prices = prices[-lookback:]

        # Calculate slopes
        x = np.arange(lookback)
        price_slope = np.polyfit(x, recent_prices, 1)[0]
        obv_slope = np.polyfit(x, recent_obv, 1)[0]

        # Divergence detection
        if price_slope < 0 and obv_slope > 0:
            return "bullish_divergence"
        elif price_slope > 0 and obv_slope < 0:
            return "bearish_divergence"

        return None

    def reset(self):
        """Reset calculator state"""
        self.obv = 0.0
        self.prev_close = None
        self.history.clear()


class VWAPCalculator:
    """
    Volume Weighted Average Price Calculator

    VWAP is used as a trading benchmark and for algorithmic execution.
    Price above VWAP indicates buying pressure, below indicates selling.
    """

    def __init__(self, session_reset: bool = True):
        """
        Args:
            session_reset: Whether to reset VWAP at session start
        """
        self.session_reset = session_reset
        self.cumulative_tp_volume: float = 0.0
        self.cumulative_volume: int = 0
        self.vwap: float = 0.0
        self.session_date: Optional[datetime] = None
        self.history: List[Dict[str, Any]] = []

    def update(
        self,
        high: float,
        low: float,
        close: float,
        volume: int,
        timestamp: Optional[datetime] = None
    ) -> float:
        """
        Update VWAP with new bar data.

        Args:
            high: High price
            low: Low price
            close: Close price
            volume: Bar volume
            timestamp: Bar timestamp

        Returns:
            Current VWAP value
        """
        ts = timestamp or datetime.now()

        # Check for session reset
        if self.session_reset and self.session_date is not None:
            if ts.date() != self.session_date.date():
                self._reset_session()

        self.session_date = ts

        # Calculate typical price
        typical_price = (high + low + close) / 3

        # Update cumulative values
        self.cumulative_tp_volume += typical_price * volume
        self.cumulative_volume += volume

        # Calculate VWAP
        if self.cumulative_volume > 0:
            self.vwap = self.cumulative_tp_volume / self.cumulative_volume

        self.history.append({
            "timestamp": ts,
            "typical_price": typical_price,
            "volume": volume,
            "vwap": self.vwap,
        })

        return self.vwap

    def _reset_session(self):
        """Reset for new trading session"""
        self.cumulative_tp_volume = 0.0
        self.cumulative_volume = 0
        self.vwap = 0.0

    def get_deviation(self, price: float) -> float:
        """
        Calculate price deviation from VWAP.

        Args:
            price: Current price

        Returns:
            Deviation as percentage
        """
        if self.vwap == 0:
            return 0.0
        return (price - self.vwap) / self.vwap * 100

    def get_bands(
        self,
        std_multipliers: List[float] = [1.0, 2.0]
    ) -> Dict[str, List[float]]:
        """
        Calculate VWAP standard deviation bands.

        Args:
            std_multipliers: Standard deviation multipliers

        Returns:
            Dictionary with upper and lower bands
        """
        if len(self.history) < 2:
            return {"upper": [], "lower": []}

        # Calculate standard deviation of typical prices from VWAP
        deviations = [
            (h["typical_price"] - self.vwap) ** 2
            for h in self.history
        ]
        std = np.sqrt(np.mean(deviations))

        upper = [self.vwap + m * std for m in std_multipliers]
        lower = [self.vwap - m * std for m in std_multipliers]

        return {"upper": upper, "lower": lower}

    def reset(self):
        """Reset calculator state"""
        self.cumulative_tp_volume = 0.0
        self.cumulative_volume = 0
        self.vwap = 0.0
        self.session_date = None
        self.history.clear()


class AccumulationDistribution:
    """
    Accumulation/Distribution Line Calculator

    A/D measures the cumulative flow of money into and out of a security.
    """

    def __init__(self):
        self.ad_line: float = 0.0
        self.history: List[Dict[str, Any]] = []

    def update(
        self,
        high: float,
        low: float,
        close: float,
        volume: int,
        timestamp: Optional[datetime] = None
    ) -> float:
        """
        Update A/D line with new bar data.

        Args:
            high: High price
            low: Low price
            close: Close price
            volume: Bar volume
            timestamp: Bar timestamp

        Returns:
            Current A/D line value
        """
        # Calculate Money Flow Multiplier
        hl_range = high - low
        if hl_range > 0:
            mf_multiplier = ((close - low) - (high - close)) / hl_range
        else:
            mf_multiplier = 0.0

        # Calculate Money Flow Volume
        mf_volume = mf_multiplier * volume

        # Update A/D line
        self.ad_line += mf_volume

        self.history.append({
            "timestamp": timestamp or datetime.now(),
            "mf_multiplier": mf_multiplier,
            "mf_volume": mf_volume,
            "ad_line": self.ad_line,
        })

        return self.ad_line

    def get_trend(self, lookback: int = 20) -> Optional[str]:
        """Determine A/D trend direction"""
        if len(self.history) < lookback:
            return None

        recent = [h["ad_line"] for h in self.history[-lookback:]]
        x = np.arange(len(recent))
        slope = np.polyfit(x, recent, 1)[0]

        if slope > 0:
            return "accumulation"
        elif slope < 0:
            return "distribution"
        return "neutral"

    def get_signal(self) -> Optional[FlowDirection]:
        """Get current flow direction signal"""
        if len(self.history) < 5:
            return None

        recent = [h["mf_volume"] for h in self.history[-5:]]
        avg_flow = np.mean(recent)

        if avg_flow > 0:
            if avg_flow > np.std(recent) * 2:
                return FlowDirection.STRONG_BUYING
            return FlowDirection.BUYING
        elif avg_flow < 0:
            if avg_flow < -np.std(recent) * 2:
                return FlowDirection.STRONG_SELLING
            return FlowDirection.SELLING

        return FlowDirection.NEUTRAL

    def reset(self):
        """Reset calculator state"""
        self.ad_line = 0.0
        self.history.clear()


class MoneyFlowIndex:
    """
    Money Flow Index (MFI) Calculator

    MFI is a volume-weighted RSI, measuring buying and selling pressure.
    Values above 80 indicate overbought, below 20 indicate oversold.
    """

    def __init__(self, period: int = 14):
        """
        Args:
            period: MFI calculation period
        """
        self.period = period
        self.prev_typical: Optional[float] = None
        self.positive_flow: deque = deque(maxlen=period)
        self.negative_flow: deque = deque(maxlen=period)
        self.mfi: Optional[float] = None
        self.history: List[Dict[str, Any]] = []

    def update(
        self,
        high: float,
        low: float,
        close: float,
        volume: int,
        timestamp: Optional[datetime] = None
    ) -> Optional[float]:
        """
        Update MFI with new bar data.

        Args:
            high: High price
            low: Low price
            close: Close price
            volume: Bar volume
            timestamp: Bar timestamp

        Returns:
            Current MFI value or None if not enough data
        """
        typical_price = (high + low + close) / 3
        raw_money_flow = typical_price * volume

        if self.prev_typical is not None:
            if typical_price > self.prev_typical:
                self.positive_flow.append(raw_money_flow)
                self.negative_flow.append(0)
            elif typical_price < self.prev_typical:
                self.positive_flow.append(0)
                self.negative_flow.append(raw_money_flow)
            else:
                self.positive_flow.append(0)
                self.negative_flow.append(0)

        self.prev_typical = typical_price

        # Calculate MFI when we have enough data
        if len(self.positive_flow) >= self.period:
            pos_sum = sum(self.positive_flow)
            neg_sum = sum(self.negative_flow)

            if neg_sum > 0:
                money_ratio = pos_sum / neg_sum
                self.mfi = 100 - (100 / (1 + money_ratio))
            else:
                self.mfi = 100.0

            self.history.append({
                "timestamp": timestamp or datetime.now(),
                "typical_price": typical_price,
                "mfi": self.mfi,
            })

        return self.mfi

    def get_signal(self) -> Optional[str]:
        """
        Get MFI signal.

        Returns:
            "overbought", "oversold", or None
        """
        if self.mfi is None:
            return None

        if self.mfi >= 80:
            return "overbought"
        elif self.mfi <= 20:
            return "oversold"

        return None

    def get_divergence(
        self,
        prices: List[float],
        lookback: int = 14
    ) -> Optional[str]:
        """Detect MFI-price divergence"""
        if len(self.history) < lookback or len(prices) < lookback:
            return None

        recent_mfi = [h["mfi"] for h in self.history[-lookback:]]
        recent_prices = prices[-lookback:]

        x = np.arange(lookback)
        price_slope = np.polyfit(x, recent_prices, 1)[0]
        mfi_slope = np.polyfit(x, recent_mfi, 1)[0]

        if price_slope < 0 and mfi_slope > 0:
            return "bullish_divergence"
        elif price_slope > 0 and mfi_slope < 0:
            return "bearish_divergence"

        return None

    def reset(self):
        """Reset calculator state"""
        self.prev_typical = None
        self.positive_flow.clear()
        self.negative_flow.clear()
        self.mfi = None
        self.history.clear()


class OrderFlowImbalance:
    """
    Order Flow Imbalance Detector

    Measures the imbalance between buying and selling pressure
    using volume delta and trade imbalance ratios.
    """

    def __init__(
        self,
        lookback: int = 20,
        imbalance_threshold: float = 0.6
    ):
        """
        Args:
            lookback: Number of bars for imbalance calculation
            imbalance_threshold: Threshold for significant imbalance
        """
        self.lookback = lookback
        self.imbalance_threshold = imbalance_threshold
        self.bars: deque = deque(maxlen=lookback)
        self.history: List[Dict[str, Any]] = []

    def update(
        self,
        bar: VolumeBar
    ) -> Tuple[float, FlowDirection]:
        """
        Update with new bar and calculate imbalance.

        Args:
            bar: Volume bar data

        Returns:
            (imbalance_ratio, flow_direction)
        """
        self.bars.append(bar)

        # Calculate volume delta (buying vs selling volume estimate)
        up_volume = sum(b.volume for b in self.bars if b.is_up)
        down_volume = sum(b.volume for b in self.bars if not b.is_up)
        total_volume = up_volume + down_volume

        if total_volume == 0:
            imbalance = 0.0
        else:
            imbalance = (up_volume - down_volume) / total_volume

        # Classify direction
        if imbalance > self.imbalance_threshold:
            direction = FlowDirection.STRONG_BUYING
        elif imbalance > self.imbalance_threshold / 2:
            direction = FlowDirection.BUYING
        elif imbalance < -self.imbalance_threshold:
            direction = FlowDirection.STRONG_SELLING
        elif imbalance < -self.imbalance_threshold / 2:
            direction = FlowDirection.SELLING
        else:
            direction = FlowDirection.NEUTRAL

        self.history.append({
            "timestamp": bar.timestamp,
            "imbalance": imbalance,
            "direction": direction.value,
            "up_volume": up_volume,
            "down_volume": down_volume,
        })

        return imbalance, direction

    def get_cumulative_delta(self) -> int:
        """Calculate cumulative volume delta"""
        delta = 0
        for bar in self.bars:
            if bar.is_up:
                delta += bar.volume
            else:
                delta -= bar.volume
        return delta

    def is_diverging(self, prices: List[float]) -> Optional[str]:
        """
        Check for imbalance-price divergence.

        Args:
            prices: Recent prices

        Returns:
            Divergence type or None
        """
        if len(self.history) < 10 or len(prices) < 10:
            return None

        recent_imb = [h["imbalance"] for h in self.history[-10:]]
        recent_prices = prices[-10:]

        x = np.arange(10)
        price_slope = np.polyfit(x, recent_prices, 1)[0]
        imb_slope = np.polyfit(x, recent_imb, 1)[0]

        if price_slope < 0 and imb_slope > 0:
            return "bullish_divergence"
        elif price_slope > 0 and imb_slope < 0:
            return "bearish_divergence"

        return None

    def reset(self):
        """Reset state"""
        self.bars.clear()
        self.history.clear()


class VolumeBreakoutDetector:
    """
    Volume Breakout Detection

    Identifies unusual volume spikes that may indicate breakouts
    or institutional activity.
    """

    def __init__(
        self,
        lookback: int = 20,
        spike_multiplier: float = 2.0,
        surge_multiplier: float = 3.0
    ):
        """
        Args:
            lookback: Baseline calculation period
            spike_multiplier: Multiplier for volume spike
            surge_multiplier: Multiplier for volume surge
        """
        self.lookback = lookback
        self.spike_multiplier = spike_multiplier
        self.surge_multiplier = surge_multiplier
        self.volumes: deque = deque(maxlen=lookback)
        self.history: List[Dict[str, Any]] = []

    def update(
        self,
        volume: int,
        price: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Check for volume breakout.

        Args:
            volume: Current bar volume
            price: Current price
            timestamp: Bar timestamp

        Returns:
            Breakout info dict or None
        """
        result = None

        if len(self.volumes) >= self.lookback:
            avg_volume = np.mean(list(self.volumes))
            std_volume = np.std(list(self.volumes))

            volume_ratio = volume / avg_volume if avg_volume > 0 else 1.0
            z_score = (volume - avg_volume) / std_volume if std_volume > 0 else 0.0

            if volume_ratio >= self.surge_multiplier:
                result = {
                    "type": "surge",
                    "volume_ratio": volume_ratio,
                    "z_score": z_score,
                    "price": price,
                    "timestamp": timestamp or datetime.now(),
                }
            elif volume_ratio >= self.spike_multiplier:
                result = {
                    "type": "spike",
                    "volume_ratio": volume_ratio,
                    "z_score": z_score,
                    "price": price,
                    "timestamp": timestamp or datetime.now(),
                }

        self.volumes.append(volume)

        if result:
            self.history.append(result)

        return result

    def get_relative_volume(self) -> float:
        """Get current relative volume vs average"""
        if len(self.volumes) < 2:
            return 1.0

        current = self.volumes[-1]
        avg = np.mean(list(self.volumes)[:-1])

        return current / avg if avg > 0 else 1.0

    def get_recent_breakouts(self, count: int = 5) -> List[Dict[str, Any]]:
        """Get recent breakout events"""
        return self.history[-count:]

    def reset(self):
        """Reset state"""
        self.volumes.clear()
        self.history.clear()


class VolumeProfileBuilder:
    """
    Volume Profile Builder

    Creates volume profile (volume at price) for support/resistance
    and point of control identification.
    """

    def __init__(self, num_levels: int = 50):
        """
        Args:
            num_levels: Number of price levels for discretization
        """
        self.num_levels = num_levels
        self.bars: List[VolumeBar] = []

    def add_bar(self, bar: VolumeBar):
        """Add a bar to the profile"""
        self.bars.append(bar)

    def build(self) -> Optional[VolumeProfile]:
        """
        Build volume profile from accumulated bars.

        Returns:
            VolumeProfile or None if no data
        """
        if not self.bars:
            return None

        # Find price range
        all_highs = [b.high for b in self.bars]
        all_lows = [b.low for b in self.bars]
        price_min = min(all_lows)
        price_max = max(all_highs)

        if price_max == price_min:
            return None

        # Create price levels
        level_size = (price_max - price_min) / self.num_levels
        price_levels = [price_min + i * level_size for i in range(self.num_levels + 1)]
        volume_at_price = [0] * self.num_levels

        # Distribute volume across price levels
        for bar in self.bars:
            # Simplified: assign volume to levels bar touches
            for i in range(self.num_levels):
                level_low = price_levels[i]
                level_high = price_levels[i + 1]

                if bar.low <= level_high and bar.high >= level_low:
                    # Bar overlaps this level
                    overlap = min(bar.high, level_high) - max(bar.low, level_low)
                    bar_range = bar.high - bar.low
                    if bar_range > 0:
                        proportion = overlap / bar_range
                        volume_at_price[i] += int(bar.volume * proportion)
                    else:
                        volume_at_price[i] += bar.volume

        # Find POC (Point of Control)
        poc_index = np.argmax(volume_at_price)
        poc = (price_levels[poc_index] + price_levels[poc_index + 1]) / 2

        # Calculate Value Area (70% of volume)
        total_volume = sum(volume_at_price)
        value_area_volume = int(total_volume * 0.70)

        # Start from POC and expand outward
        cumulative = volume_at_price[poc_index]
        low_idx = poc_index
        high_idx = poc_index

        while cumulative < value_area_volume:
            # Expand to side with more volume
            up_vol = volume_at_price[high_idx + 1] if high_idx < self.num_levels - 1 else 0
            down_vol = volume_at_price[low_idx - 1] if low_idx > 0 else 0

            if up_vol >= down_vol and high_idx < self.num_levels - 1:
                high_idx += 1
                cumulative += up_vol
            elif low_idx > 0:
                low_idx -= 1
                cumulative += down_vol
            else:
                break

        value_area_low = price_levels[low_idx]
        value_area_high = price_levels[high_idx + 1]

        return VolumeProfile(
            price_levels=price_levels,
            volume_at_price=volume_at_price,
            poc=poc,
            value_area_high=value_area_high,
            value_area_low=value_area_low,
            total_volume=total_volume,
        )

    def reset(self):
        """Reset profile builder"""
        self.bars.clear()


class OrderFlowAnalyzer:
    """
    Comprehensive Order Flow Analyzer

    Combines multiple order flow indicators for trading signals.
    """

    def __init__(
        self,
        obv_lookback: int = 20,
        mfi_period: int = 14,
        imbalance_lookback: int = 20,
        volume_lookback: int = 20
    ):
        """
        Args:
            obv_lookback: OBV trend lookback
            mfi_period: MFI calculation period
            imbalance_lookback: Order flow imbalance lookback
            volume_lookback: Volume breakout lookback
        """
        self.obv = OBVCalculator()
        self.vwap = VWAPCalculator()
        self.ad = AccumulationDistribution()
        self.mfi = MoneyFlowIndex(period=mfi_period)
        self.imbalance = OrderFlowImbalance(lookback=imbalance_lookback)
        self.volume_breakout = VolumeBreakoutDetector(lookback=volume_lookback)
        self.profile_builder = VolumeProfileBuilder()

        self.obv_lookback = obv_lookback
        self.signals: List[OrderFlowSignal] = []
        self.prices: List[float] = []

    def update(
        self,
        bar: VolumeBar
    ) -> Dict[str, Any]:
        """
        Update all indicators with new bar data.

        Args:
            bar: Volume bar

        Returns:
            Dictionary with all indicator values
        """
        # Update all indicators
        obv = self.obv.update(bar.close, bar.volume, bar.timestamp)
        vwap = self.vwap.update(bar.high, bar.low, bar.close, bar.volume, bar.timestamp)
        ad = self.ad.update(bar.high, bar.low, bar.close, bar.volume, bar.timestamp)
        mfi = self.mfi.update(bar.high, bar.low, bar.close, bar.volume, bar.timestamp)
        imbalance, direction = self.imbalance.update(bar)
        breakout = self.volume_breakout.update(bar.volume, bar.close, bar.timestamp)

        self.profile_builder.add_bar(bar)
        self.prices.append(bar.close)

        # Generate signals
        self._check_signals(bar)

        return {
            "obv": obv,
            "vwap": vwap,
            "vwap_deviation": self.vwap.get_deviation(bar.close),
            "ad_line": ad,
            "mfi": mfi,
            "imbalance": imbalance,
            "flow_direction": direction.value,
            "volume_breakout": breakout,
            "relative_volume": self.volume_breakout.get_relative_volume(),
        }

    def _check_signals(self, bar: VolumeBar):
        """Check for trading signals"""
        # MFI overbought/oversold
        mfi_signal = self.mfi.get_signal()
        if mfi_signal:
            direction = FlowDirection.SELLING if mfi_signal == "overbought" else FlowDirection.BUYING
            self.signals.append(OrderFlowSignal(
                timestamp=bar.timestamp,
                direction=direction,
                strength=abs(self.mfi.mfi - 50) / 50 if self.mfi.mfi else 0.5,
                indicator="mfi",
                value=self.mfi.mfi or 0,
                threshold=80 if mfi_signal == "overbought" else 20,
            ))

        # Volume breakout
        breakouts = self.volume_breakout.get_recent_breakouts(1)
        if breakouts and breakouts[-1].get("timestamp") == bar.timestamp:
            self.signals.append(OrderFlowSignal(
                timestamp=bar.timestamp,
                direction=FlowDirection.BUYING if bar.is_up else FlowDirection.SELLING,
                strength=min(breakouts[-1]["volume_ratio"] / 5, 1.0),
                indicator="volume_breakout",
                value=breakouts[-1]["volume_ratio"],
                threshold=2.0,
            ))

        # OBV divergence
        if len(self.prices) >= self.obv_lookback:
            div = self.obv.get_divergence(self.prices, self.obv_lookback)
            if div:
                direction = FlowDirection.BUYING if "bullish" in div else FlowDirection.SELLING
                self.signals.append(OrderFlowSignal(
                    timestamp=bar.timestamp,
                    direction=direction,
                    strength=0.7,
                    indicator="obv_divergence",
                    value=0,
                    threshold=0,
                ))

    def get_composite_signal(self) -> Tuple[FlowDirection, float]:
        """
        Get composite order flow signal.

        Returns:
            (direction, confidence)
        """
        # Collect indicator signals
        signals_list = []

        # OBV trend
        obv_trend = self.obv.get_trend()
        if obv_trend == "bullish":
            signals_list.append(1)
        elif obv_trend == "bearish":
            signals_list.append(-1)

        # A/D trend
        ad_trend = self.ad.get_trend()
        if ad_trend == "accumulation":
            signals_list.append(1)
        elif ad_trend == "distribution":
            signals_list.append(-1)

        # MFI
        if self.mfi.mfi is not None:
            if self.mfi.mfi > 60:
                signals_list.append(1)
            elif self.mfi.mfi < 40:
                signals_list.append(-1)

        # VWAP position
        if self.prices and self.vwap.vwap > 0:
            deviation = self.vwap.get_deviation(self.prices[-1])
            if deviation > 0.5:
                signals_list.append(1)
            elif deviation < -0.5:
                signals_list.append(-1)

        # Order flow imbalance
        if self.imbalance.history:
            last_imb = self.imbalance.history[-1]["imbalance"]
            if last_imb > 0.3:
                signals_list.append(1)
            elif last_imb < -0.3:
                signals_list.append(-1)

        if not signals_list:
            return FlowDirection.NEUTRAL, 0.0

        # Calculate composite
        avg_signal = np.mean(signals_list)
        confidence = abs(avg_signal)

        if avg_signal > 0.3:
            if avg_signal > 0.6:
                return FlowDirection.STRONG_BUYING, confidence
            return FlowDirection.BUYING, confidence
        elif avg_signal < -0.3:
            if avg_signal < -0.6:
                return FlowDirection.STRONG_SELLING, confidence
            return FlowDirection.SELLING, confidence

        return FlowDirection.NEUTRAL, confidence

    def get_volume_profile(self) -> Optional[VolumeProfile]:
        """Build and return current volume profile"""
        return self.profile_builder.build()

    def get_recent_signals(self, count: int = 10) -> List[OrderFlowSignal]:
        """Get recent trading signals"""
        return self.signals[-count:]

    def get_summary(self) -> Dict[str, Any]:
        """Get comprehensive analysis summary"""
        direction, confidence = self.get_composite_signal()
        profile = self.get_volume_profile()

        return {
            "composite_direction": direction.value,
            "composite_confidence": confidence,
            "obv_trend": self.obv.get_trend(),
            "ad_trend": self.ad.get_trend(),
            "mfi": self.mfi.mfi,
            "mfi_signal": self.mfi.get_signal(),
            "vwap": self.vwap.vwap,
            "relative_volume": self.volume_breakout.get_relative_volume(),
            "poc": profile.poc if profile else None,
            "value_area": {
                "high": profile.value_area_high if profile else None,
                "low": profile.value_area_low if profile else None,
            },
            "recent_signals": len(self.signals),
        }

    def reset(self):
        """Reset all indicators"""
        self.obv.reset()
        self.vwap.reset()
        self.ad.reset()
        self.mfi.reset()
        self.imbalance.reset()
        self.volume_breakout.reset()
        self.profile_builder.reset()
        self.signals.clear()
        self.prices.clear()
