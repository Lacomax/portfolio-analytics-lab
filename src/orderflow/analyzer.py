"""
Order Flow Analysis Implementation
==================================
Market microstructure and order flow analysis for trading signals.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import pandas as pd


class OrderFlowType(Enum):
    """Types of order flow signals."""
    ABSORPTION = "absorption"       # Large orders absorbed at a level
    EXHAUSTION = "exhaustion"       # Buying/selling exhaustion
    IMBALANCE = "imbalance"         # Bid/ask imbalance
    DELTA_DIVERGENCE = "delta_divergence"  # Price/delta divergence
    BREAKOUT = "breakout"           # High volume breakout
    ICEBERG = "iceberg"             # Hidden order detection
    SWEEP = "sweep"                 # Level sweep


@dataclass
class VolumeBar:
    """Volume bar with buying/selling breakdown."""
    timestamp: datetime
    price: float
    total_volume: float
    buy_volume: float
    sell_volume: float
    tick_count: int = 0

    @property
    def delta(self) -> float:
        """Net buying minus selling volume."""
        return self.buy_volume - self.sell_volume

    @property
    def delta_percent(self) -> float:
        """Delta as percentage of total volume."""
        if self.total_volume == 0:
            return 0.0
        return self.delta / self.total_volume * 100

    @property
    def buy_ratio(self) -> float:
        """Buy volume ratio."""
        if self.total_volume == 0:
            return 0.5
        return self.buy_volume / self.total_volume

    @property
    def is_bullish(self) -> bool:
        """Whether bar shows bullish order flow."""
        return self.delta > 0


@dataclass
class OrderBookLevel:
    """Single level in the order book."""
    price: float
    bid_size: float
    ask_size: float
    bid_orders: int = 0
    ask_orders: int = 0

    @property
    def total_size(self) -> float:
        """Total size at this level."""
        return self.bid_size + self.ask_size

    @property
    def imbalance(self) -> float:
        """Bid/ask imbalance ratio (-1 to 1)."""
        total = self.total_size
        if total == 0:
            return 0.0
        return (self.bid_size - self.ask_size) / total

    @property
    def is_bid_heavy(self) -> bool:
        """Whether bids dominate at this level."""
        return self.bid_size > self.ask_size


@dataclass
class OrderBookSnapshot:
    """Snapshot of the order book at a point in time."""
    timestamp: datetime
    symbol: str
    levels: List[OrderBookLevel]
    mid_price: float
    spread: float

    @property
    def total_bid_size(self) -> float:
        """Total bid size across all levels."""
        return sum(level.bid_size for level in self.levels)

    @property
    def total_ask_size(self) -> float:
        """Total ask size across all levels."""
        return sum(level.ask_size for level in self.levels)

    @property
    def book_imbalance(self) -> float:
        """Overall book imbalance (-1 to 1)."""
        total = self.total_bid_size + self.total_ask_size
        if total == 0:
            return 0.0
        return (self.total_bid_size - self.total_ask_size) / total

    @property
    def weighted_imbalance(self) -> float:
        """Imbalance weighted by distance from mid price."""
        if not self.levels:
            return 0.0

        weighted_bid = 0.0
        weighted_ask = 0.0

        for level in self.levels:
            distance = abs(level.price - self.mid_price)
            weight = 1.0 / (1.0 + distance)  # Closer levels have more weight
            weighted_bid += level.bid_size * weight
            weighted_ask += level.ask_size * weight

        total = weighted_bid + weighted_ask
        if total == 0:
            return 0.0
        return (weighted_bid - weighted_ask) / total

    def get_best_bid(self) -> Optional[OrderBookLevel]:
        """Get the best bid level."""
        bids = [l for l in self.levels if l.bid_size > 0]
        if not bids:
            return None
        return max(bids, key=lambda l: l.price)

    def get_best_ask(self) -> Optional[OrderBookLevel]:
        """Get the best ask level."""
        asks = [l for l in self.levels if l.ask_size > 0]
        if not asks:
            return None
        return min(asks, key=lambda l: l.price)


@dataclass
class VolumeProfile:
    """Volume profile (VPVR) for a price range."""
    price_levels: List[float]
    volumes: List[float]
    buy_volumes: List[float]
    sell_volumes: List[float]
    period_start: datetime
    period_end: datetime

    @property
    def poc_price(self) -> float:
        """Point of Control - highest volume price level."""
        if not self.volumes:
            return 0.0
        max_idx = np.argmax(self.volumes)
        return self.price_levels[max_idx]

    @property
    def poc_volume(self) -> float:
        """Volume at Point of Control."""
        if not self.volumes:
            return 0.0
        return max(self.volumes)

    @property
    def total_volume(self) -> float:
        """Total volume across all levels."""
        return sum(self.volumes)

    def get_value_area(self, percentage: float = 0.70) -> Tuple[float, float]:
        """Calculate Value Area (default 70% of volume).

        Args:
            percentage: Percentage of volume to include (0.0 to 1.0)

        Returns:
            Tuple of (VAL, VAH) - Value Area Low and High
        """
        if not self.volumes or not self.price_levels:
            return (0.0, 0.0)

        total_vol = self.total_volume
        target_vol = total_vol * percentage

        # Sort by price
        sorted_data = sorted(zip(self.price_levels, self.volumes), key=lambda x: x[0])
        prices = [p for p, _ in sorted_data]
        volumes = [v for _, v in sorted_data]

        # Find POC index
        poc_idx = volumes.index(max(volumes))

        # Expand from POC
        low_idx = poc_idx
        high_idx = poc_idx
        current_vol = volumes[poc_idx]

        while current_vol < target_vol:
            # Check which direction to expand
            can_go_low = low_idx > 0
            can_go_high = high_idx < len(volumes) - 1

            if not can_go_low and not can_go_high:
                break

            low_vol = volumes[low_idx - 1] if can_go_low else 0
            high_vol = volumes[high_idx + 1] if can_go_high else 0

            if low_vol >= high_vol and can_go_low:
                low_idx -= 1
                current_vol += low_vol
            elif can_go_high:
                high_idx += 1
                current_vol += high_vol
            elif can_go_low:
                low_idx -= 1
                current_vol += low_vol

        return (prices[low_idx], prices[high_idx])

    @property
    def value_area_low(self) -> float:
        """Value Area Low (VAL)."""
        val, _ = self.get_value_area()
        return val

    @property
    def value_area_high(self) -> float:
        """Value Area High (VAH)."""
        _, vah = self.get_value_area()
        return vah

    def get_delta_at_price(self, price: float) -> float:
        """Get delta (buy - sell) at a specific price level."""
        if price not in self.price_levels:
            return 0.0
        idx = self.price_levels.index(price)
        return self.buy_volumes[idx] - self.sell_volumes[idx]

    def get_high_volume_nodes(self, threshold_percentile: float = 75) -> List[float]:
        """Get prices with volume above threshold percentile."""
        if not self.volumes:
            return []
        threshold = np.percentile(self.volumes, threshold_percentile)
        return [p for p, v in zip(self.price_levels, self.volumes) if v >= threshold]

    def get_low_volume_nodes(self, threshold_percentile: float = 25) -> List[float]:
        """Get prices with volume below threshold percentile."""
        if not self.volumes:
            return []
        threshold = np.percentile(self.volumes, threshold_percentile)
        return [p for p, v in zip(self.price_levels, self.volumes) if v <= threshold]


@dataclass
class OrderFlowDelta:
    """Cumulative delta tracking."""
    timestamps: List[datetime]
    deltas: List[float]
    cumulative_deltas: List[float]
    prices: List[float]

    @property
    def current_delta(self) -> float:
        """Most recent cumulative delta."""
        if not self.cumulative_deltas:
            return 0.0
        return self.cumulative_deltas[-1]

    @property
    def delta_trend(self) -> str:
        """Overall delta trend."""
        if len(self.cumulative_deltas) < 2:
            return "neutral"

        recent = self.cumulative_deltas[-5:] if len(self.cumulative_deltas) >= 5 else self.cumulative_deltas
        if all(recent[i] <= recent[i+1] for i in range(len(recent)-1)):
            return "bullish"
        elif all(recent[i] >= recent[i+1] for i in range(len(recent)-1)):
            return "bearish"
        return "neutral"

    def has_divergence(self, lookback: int = 10) -> Optional[str]:
        """Check for price/delta divergence.

        Returns:
            'bullish' for bullish divergence, 'bearish' for bearish divergence,
            None if no divergence detected
        """
        if len(self.prices) < lookback or len(self.cumulative_deltas) < lookback:
            return None

        recent_prices = self.prices[-lookback:]
        recent_deltas = self.cumulative_deltas[-lookback:]

        price_trend = recent_prices[-1] - recent_prices[0]
        delta_trend = recent_deltas[-1] - recent_deltas[0]

        # Bullish divergence: price down, delta up
        if price_trend < 0 and delta_trend > 0:
            return "bullish"
        # Bearish divergence: price up, delta down
        if price_trend > 0 and delta_trend < 0:
            return "bearish"

        return None


@dataclass
class FootprintBar:
    """Footprint chart bar with bid/ask at each price level."""
    timestamp: datetime
    open_price: float
    high_price: float
    low_price: float
    close_price: float
    levels: Dict[float, Tuple[float, float]]  # price -> (bid_vol, ask_vol)

    @property
    def total_bid_volume(self) -> float:
        """Total bid volume in this bar."""
        return sum(bid for bid, _ in self.levels.values())

    @property
    def total_ask_volume(self) -> float:
        """Total ask volume in this bar."""
        return sum(ask for _, ask in self.levels.values())

    @property
    def bar_delta(self) -> float:
        """Net delta for this bar."""
        return self.total_bid_volume - self.total_ask_volume

    @property
    def is_bullish_bar(self) -> bool:
        """Whether this is a bullish bar."""
        return self.close_price > self.open_price

    def get_imbalance_levels(self, ratio_threshold: float = 3.0) -> List[Tuple[float, str]]:
        """Get price levels with significant bid/ask imbalance.

        Args:
            ratio_threshold: Minimum ratio for imbalance

        Returns:
            List of (price, 'bid' or 'ask') tuples
        """
        imbalances = []
        for price, (bid, ask) in self.levels.items():
            if ask > 0 and bid / ask >= ratio_threshold:
                imbalances.append((price, 'bid'))
            elif bid > 0 and ask / bid >= ratio_threshold:
                imbalances.append((price, 'ask'))
        return imbalances

    def get_absorption_levels(self, min_volume: float = 1000) -> List[float]:
        """Get price levels where large orders were absorbed."""
        absorption = []
        for price, (bid, ask) in self.levels.items():
            # High volume on both sides indicates absorption
            if bid >= min_volume and ask >= min_volume:
                absorption.append(price)
        return absorption


@dataclass
class OrderFlowSignal:
    """Trading signal based on order flow analysis."""
    timestamp: datetime
    signal_type: OrderFlowType
    direction: str  # 'bullish' or 'bearish'
    price: float
    strength: float  # 0.0 to 1.0
    description: str

    @property
    def is_bullish(self) -> bool:
        """Whether signal is bullish."""
        return self.direction == 'bullish'

    @property
    def is_strong(self) -> bool:
        """Whether signal is strong (> 0.7)."""
        return self.strength > 0.7


class OrderFlowAnalyzer:
    """Main order flow analyzer."""

    def __init__(self, tick_size: float = 0.01):
        """Initialize order flow analyzer.

        Args:
            tick_size: Minimum price increment
        """
        self.tick_size = tick_size
        self._volume_bars: List[VolumeBar] = []
        self._delta_history: List[float] = []
        self._price_history: List[float] = []
        self._timestamp_history: List[datetime] = []

    def add_volume_bar(self, bar: VolumeBar) -> None:
        """Add a volume bar to history."""
        self._volume_bars.append(bar)
        self._delta_history.append(bar.delta)
        self._price_history.append(bar.price)
        self._timestamp_history.append(bar.timestamp)

    def get_cumulative_delta(self) -> OrderFlowDelta:
        """Calculate cumulative delta from volume bars."""
        if not self._delta_history:
            return OrderFlowDelta([], [], [], [])

        cumulative = []
        running_sum = 0.0
        for delta in self._delta_history:
            running_sum += delta
            cumulative.append(running_sum)

        return OrderFlowDelta(
            timestamps=self._timestamp_history.copy(),
            deltas=self._delta_history.copy(),
            cumulative_deltas=cumulative,
            prices=self._price_history.copy()
        )

    def analyze_recent_flow(self, lookback: int = 20) -> Dict[str, Any]:
        """Analyze recent order flow.

        Args:
            lookback: Number of bars to analyze

        Returns:
            Dictionary with analysis results
        """
        if len(self._volume_bars) < lookback:
            recent = self._volume_bars
        else:
            recent = self._volume_bars[-lookback:]

        if not recent:
            return {
                'avg_delta': 0.0,
                'delta_trend': 'neutral',
                'buy_pressure': 0.5,
                'total_volume': 0.0,
                'bullish_bars': 0,
                'bearish_bars': 0,
            }

        deltas = [bar.delta for bar in recent]
        volumes = [bar.total_volume for bar in recent]
        buy_volumes = [bar.buy_volume for bar in recent]

        total_vol = sum(volumes)
        total_buy = sum(buy_volumes)

        return {
            'avg_delta': np.mean(deltas),
            'delta_trend': 'bullish' if np.mean(deltas) > 0 else 'bearish' if np.mean(deltas) < 0 else 'neutral',
            'buy_pressure': total_buy / total_vol if total_vol > 0 else 0.5,
            'total_volume': total_vol,
            'bullish_bars': sum(1 for bar in recent if bar.is_bullish),
            'bearish_bars': sum(1 for bar in recent if not bar.is_bullish),
        }

    def detect_exhaustion(self, lookback: int = 10) -> Optional[OrderFlowSignal]:
        """Detect buying or selling exhaustion.

        Args:
            lookback: Number of bars to analyze

        Returns:
            OrderFlowSignal if exhaustion detected, None otherwise
        """
        if len(self._volume_bars) < lookback:
            return None

        recent = self._volume_bars[-lookback:]
        deltas = [bar.delta for bar in recent]
        prices = [bar.price for bar in recent]

        # Selling exhaustion: prices declining but delta improving
        price_declining = prices[-1] < prices[0]
        delta_improving = deltas[-1] > deltas[0] and deltas[-1] > 0

        if price_declining and delta_improving:
            return OrderFlowSignal(
                timestamp=recent[-1].timestamp,
                signal_type=OrderFlowType.EXHAUSTION,
                direction='bullish',
                price=recent[-1].price,
                strength=min(1.0, abs(deltas[-1]) / (sum(abs(d) for d in deltas) / len(deltas) + 1)),
                description="Selling exhaustion detected - prices declining but buying pressure increasing"
            )

        # Buying exhaustion: prices rising but delta declining
        price_rising = prices[-1] > prices[0]
        delta_declining = deltas[-1] < deltas[0] and deltas[-1] < 0

        if price_rising and delta_declining:
            return OrderFlowSignal(
                timestamp=recent[-1].timestamp,
                signal_type=OrderFlowType.EXHAUSTION,
                direction='bearish',
                price=recent[-1].price,
                strength=min(1.0, abs(deltas[-1]) / (sum(abs(d) for d in deltas) / len(deltas) + 1)),
                description="Buying exhaustion detected - prices rising but selling pressure increasing"
            )

        return None

    def detect_breakout(self, volume_threshold: float = 2.0) -> Optional[OrderFlowSignal]:
        """Detect high-volume breakout.

        Args:
            volume_threshold: Multiplier above average volume

        Returns:
            OrderFlowSignal if breakout detected, None otherwise
        """
        if len(self._volume_bars) < 20:
            return None

        avg_volume = np.mean([bar.total_volume for bar in self._volume_bars[-20:-1]])
        current = self._volume_bars[-1]

        if current.total_volume >= avg_volume * volume_threshold:
            direction = 'bullish' if current.delta > 0 else 'bearish'
            return OrderFlowSignal(
                timestamp=current.timestamp,
                signal_type=OrderFlowType.BREAKOUT,
                direction=direction,
                price=current.price,
                strength=min(1.0, current.total_volume / (avg_volume * volume_threshold)),
                description=f"High volume breakout - {current.total_volume / avg_volume:.1f}x average volume"
            )

        return None

    def clear_history(self) -> None:
        """Clear all history."""
        self._volume_bars = []
        self._delta_history = []
        self._price_history = []
        self._timestamp_history = []


class VolumeProfileAnalyzer:
    """Analyzer for Volume Profile (VPVR)."""

    def __init__(self, num_levels: int = 50):
        """Initialize volume profile analyzer.

        Args:
            num_levels: Number of price levels in profile
        """
        self.num_levels = num_levels

    def build_profile(
        self,
        prices: pd.Series,
        volumes: pd.Series,
        buy_volumes: Optional[pd.Series] = None,
        sell_volumes: Optional[pd.Series] = None
    ) -> VolumeProfile:
        """Build volume profile from price/volume data.

        Args:
            prices: Price series
            volumes: Volume series
            buy_volumes: Optional buy volume series
            sell_volumes: Optional sell volume series

        Returns:
            VolumeProfile object
        """
        if len(prices) == 0:
            return VolumeProfile([], [], [], [], datetime.now(), datetime.now())

        price_min = float(prices.min())
        price_max = float(prices.max())

        if price_min == price_max:
            return VolumeProfile(
                price_levels=[price_min],
                volumes=[float(volumes.sum())],
                buy_volumes=[float(buy_volumes.sum()) if buy_volumes is not None else float(volumes.sum()) * 0.5],
                sell_volumes=[float(sell_volumes.sum()) if sell_volumes is not None else float(volumes.sum()) * 0.5],
                period_start=prices.index[0],
                period_end=prices.index[-1]
            )

        # Create price bins
        bin_edges = np.linspace(price_min, price_max, self.num_levels + 1)
        bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2

        # Digitize prices
        bin_indices = np.digitize(prices.values, bin_edges) - 1
        bin_indices = np.clip(bin_indices, 0, self.num_levels - 1)

        # Aggregate volumes
        profile_volumes = np.zeros(self.num_levels)
        profile_buy = np.zeros(self.num_levels)
        profile_sell = np.zeros(self.num_levels)

        for i, idx in enumerate(bin_indices):
            profile_volumes[idx] += volumes.iloc[i]
            if buy_volumes is not None:
                profile_buy[idx] += buy_volumes.iloc[i]
            else:
                profile_buy[idx] += volumes.iloc[i] * 0.5
            if sell_volumes is not None:
                profile_sell[idx] += sell_volumes.iloc[i]
            else:
                profile_sell[idx] += volumes.iloc[i] * 0.5

        return VolumeProfile(
            price_levels=list(bin_centers),
            volumes=list(profile_volumes),
            buy_volumes=list(profile_buy),
            sell_volumes=list(profile_sell),
            period_start=prices.index[0],
            period_end=prices.index[-1]
        )

    def find_support_resistance(
        self,
        profile: VolumeProfile,
        threshold_percentile: float = 80
    ) -> Dict[str, List[float]]:
        """Find support/resistance levels from volume profile.

        Args:
            profile: Volume profile to analyze
            threshold_percentile: Percentile for high volume nodes

        Returns:
            Dictionary with 'support' and 'resistance' lists
        """
        hvn = profile.get_high_volume_nodes(threshold_percentile)
        poc = profile.poc_price

        return {
            'support': [p for p in hvn if p < poc],
            'resistance': [p for p in hvn if p > poc],
            'poc': poc
        }


class OrderBookAnalyzer:
    """Analyzer for order book data."""

    def __init__(self, imbalance_threshold: float = 0.3):
        """Initialize order book analyzer.

        Args:
            imbalance_threshold: Threshold for significant imbalance
        """
        self.imbalance_threshold = imbalance_threshold
        self._snapshots: List[OrderBookSnapshot] = []

    def add_snapshot(self, snapshot: OrderBookSnapshot) -> None:
        """Add a snapshot to history."""
        self._snapshots.append(snapshot)

    def analyze_imbalance(self, lookback: int = 10) -> Dict[str, Any]:
        """Analyze recent order book imbalance.

        Args:
            lookback: Number of snapshots to analyze

        Returns:
            Dictionary with imbalance analysis
        """
        if not self._snapshots:
            return {
                'current_imbalance': 0.0,
                'avg_imbalance': 0.0,
                'imbalance_trend': 'neutral',
                'signal': None
            }

        recent = self._snapshots[-lookback:] if len(self._snapshots) >= lookback else self._snapshots
        imbalances = [s.book_imbalance for s in recent]

        current = imbalances[-1]
        avg = np.mean(imbalances)

        # Determine trend
        if len(imbalances) >= 3:
            if all(imbalances[i] <= imbalances[i+1] for i in range(len(imbalances)-1)):
                trend = 'increasing'
            elif all(imbalances[i] >= imbalances[i+1] for i in range(len(imbalances)-1)):
                trend = 'decreasing'
            else:
                trend = 'neutral'
        else:
            trend = 'neutral'

        # Generate signal if significant imbalance
        signal = None
        if abs(current) > self.imbalance_threshold:
            direction = 'bullish' if current > 0 else 'bearish'
            signal = OrderFlowSignal(
                timestamp=recent[-1].timestamp,
                signal_type=OrderFlowType.IMBALANCE,
                direction=direction,
                price=recent[-1].mid_price,
                strength=min(1.0, abs(current) / 0.5),
                description=f"Order book imbalance: {current:.2%} {'bid' if current > 0 else 'ask'} heavy"
            )

        return {
            'current_imbalance': current,
            'avg_imbalance': avg,
            'imbalance_trend': trend,
            'signal': signal
        }

    def detect_spoofing(self, lookback: int = 5) -> Optional[OrderFlowSignal]:
        """Detect potential spoofing activity.

        Large orders appearing and disappearing quickly.

        Args:
            lookback: Number of snapshots to analyze

        Returns:
            OrderFlowSignal if spoofing detected, None otherwise
        """
        if len(self._snapshots) < lookback:
            return None

        recent = self._snapshots[-lookback:]

        # Track large order appearances and disappearances
        for i in range(1, len(recent)):
            prev = recent[i-1]
            curr = recent[i]

            # Check for large bid that disappeared
            if prev.total_bid_size > curr.total_bid_size * 2:
                return OrderFlowSignal(
                    timestamp=curr.timestamp,
                    signal_type=OrderFlowType.ICEBERG,
                    direction='bearish',  # Large bid withdrawal often bearish
                    price=curr.mid_price,
                    strength=0.6,
                    description="Potential spoofing - large bid size suddenly withdrawn"
                )

            # Check for large ask that disappeared
            if prev.total_ask_size > curr.total_ask_size * 2:
                return OrderFlowSignal(
                    timestamp=curr.timestamp,
                    signal_type=OrderFlowType.ICEBERG,
                    direction='bullish',  # Large ask withdrawal often bullish
                    price=curr.mid_price,
                    strength=0.6,
                    description="Potential spoofing - large ask size suddenly withdrawn"
                )

        return None

    def get_liquidity_analysis(self) -> Dict[str, Any]:
        """Get analysis of order book liquidity.

        Returns:
            Dictionary with liquidity metrics
        """
        if not self._snapshots:
            return {
                'avg_spread': 0.0,
                'avg_depth': 0.0,
                'liquidity_score': 0.0
            }

        spreads = [s.spread for s in self._snapshots[-20:]]
        depths = [s.total_bid_size + s.total_ask_size for s in self._snapshots[-20:]]

        avg_spread = np.mean(spreads)
        avg_depth = np.mean(depths)

        # Liquidity score: higher depth and lower spread = better
        if avg_spread > 0:
            liquidity_score = min(1.0, avg_depth / 10000) * (1.0 / (1.0 + avg_spread * 100))
        else:
            liquidity_score = min(1.0, avg_depth / 10000)

        return {
            'avg_spread': avg_spread,
            'avg_depth': avg_depth,
            'liquidity_score': liquidity_score
        }

    def clear_history(self) -> None:
        """Clear snapshot history."""
        self._snapshots = []
