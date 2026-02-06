"""
Market Regime Detector for identifying market states and transitions.

Features:
- Trend detection (bullish, bearish, sideways)
- Volatility regime classification (low, medium, high, extreme)
- Market phase identification (accumulation, markup, distribution, markdown)
- Regime change detection with confidence scoring
- Multiple detection methods (moving averages, ADX, ATR, HMM-inspired)
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from threading import Lock

import numpy as np


class TrendRegime(Enum):
    """Trend direction regimes."""

    STRONG_BULLISH = "strong_bullish"
    BULLISH = "bullish"
    SIDEWAYS = "sideways"
    BEARISH = "bearish"
    STRONG_BEARISH = "strong_bearish"


class VolatilityRegime(Enum):
    """Volatility level regimes."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    EXTREME = "extreme"


class MarketPhase(Enum):
    """Wyckoff-inspired market phases."""

    ACCUMULATION = "accumulation"  # Smart money buying, range-bound
    MARKUP = "markup"  # Uptrend phase
    DISTRIBUTION = "distribution"  # Smart money selling, range-bound
    MARKDOWN = "markdown"  # Downtrend phase
    UNKNOWN = "unknown"


class RegimeType(Enum):
    """Types of regime classification."""

    TREND = "trend"
    VOLATILITY = "volatility"
    PHASE = "phase"
    COMPOSITE = "composite"


@dataclass
class Regime:
    """Represents a detected market regime."""

    regime_type: RegimeType
    value: str  # The actual regime value
    confidence: float  # 0-1 confidence score
    start_time: datetime
    end_time: datetime | None = None
    duration: timedelta | None = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "regime_type": self.regime_type.value,
            "value": self.value,
            "confidence": self.confidence,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration": str(self.duration) if self.duration else None,
            "metadata": self.metadata,
        }


@dataclass
class RegimeChange:
    """Records a regime transition."""

    timestamp: datetime
    regime_type: RegimeType
    from_regime: str
    to_regime: str
    confidence: float
    trigger: str  # What caused the change

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "regime_type": self.regime_type.value,
            "from_regime": self.from_regime,
            "to_regime": self.to_regime,
            "confidence": self.confidence,
            "trigger": self.trigger,
        }


class RegimeDetector:
    """
    Market Regime Detector for identifying market states.

    Detects:
    - Trend regimes: Strong bullish, bullish, sideways, bearish, strong bearish
    - Volatility regimes: Low, normal, high, extreme
    - Market phases: Accumulation, markup, distribution, markdown

    Uses multiple technical indicators and statistical methods.
    """

    def __init__(
        self,
        # Trend parameters
        fast_ma_period: int = 20,
        slow_ma_period: int = 50,
        trend_ma_period: int = 200,
        adx_period: int = 14,
        adx_threshold: float = 25.0,
        # Volatility parameters
        atr_period: int = 14,
        volatility_lookback: int = 100,
        vol_low_percentile: float = 25.0,
        vol_high_percentile: float = 75.0,
        vol_extreme_percentile: float = 95.0,
        # Phase detection
        phase_lookback: int = 50,
        volume_ma_period: int = 20,
        # General
        min_confidence: float = 0.5,
        smoothing_period: int = 3,
    ):
        """
        Initialize the regime detector.

        Args:
            fast_ma_period: Fast moving average period
            slow_ma_period: Slow moving average period
            trend_ma_period: Long-term trend moving average
            adx_period: ADX calculation period
            adx_threshold: ADX threshold for trending
            atr_period: ATR calculation period
            volatility_lookback: Lookback for volatility percentiles
            vol_low_percentile: Percentile for low volatility
            vol_high_percentile: Percentile for high volatility
            vol_extreme_percentile: Percentile for extreme volatility
            phase_lookback: Lookback for phase detection
            volume_ma_period: Volume moving average period
            min_confidence: Minimum confidence threshold
            smoothing_period: Period for regime smoothing
        """
        self._fast_ma_period = fast_ma_period
        self._slow_ma_period = slow_ma_period
        self._trend_ma_period = trend_ma_period
        self._adx_period = adx_period
        self._adx_threshold = adx_threshold
        self._atr_period = atr_period
        self._volatility_lookback = volatility_lookback
        self._vol_low_pct = vol_low_percentile
        self._vol_high_pct = vol_high_percentile
        self._vol_extreme_pct = vol_extreme_percentile
        self._phase_lookback = phase_lookback
        self._volume_ma_period = volume_ma_period
        self._min_confidence = min_confidence
        self._smoothing_period = smoothing_period

        # State tracking per symbol
        self._price_data: dict[str, list[float]] = {}
        self._high_data: dict[str, list[float]] = {}
        self._low_data: dict[str, list[float]] = {}
        self._volume_data: dict[str, list[float]] = {}
        self._timestamps: dict[str, list[datetime]] = {}

        # Current regimes
        self._current_trend: dict[str, Regime] = {}
        self._current_volatility: dict[str, Regime] = {}
        self._current_phase: dict[str, Regime] = {}

        # History
        self._regime_history: dict[str, list[Regime]] = {}
        self._change_history: dict[str, list[RegimeChange]] = {}

        # Callbacks
        self._callbacks: list[Callable] = []
        self._lock = Lock()

    def add_callback(self, callback: Callable):
        """Add callback for regime changes."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, symbol: str, change: RegimeChange):
        """Notify callbacks of regime change."""
        for callback in self._callbacks:
            try:
                callback(symbol, change)
            except Exception as e:
                import logging

                logging.getLogger(__name__).warning(
                    f"Regime callback error for {symbol}: {type(e).__name__}: {e}"
                )

    def update(
        self,
        symbol: str,
        price: float,
        high: float | None = None,
        low: float | None = None,
        volume: float | None = None,
        timestamp: datetime | None = None,
    ):
        """
        Update with new price data.

        Args:
            symbol: Trading symbol
            price: Close price
            high: High price (uses price if not provided)
            low: Low price (uses price if not provided)
            volume: Trading volume
            timestamp: Data timestamp
        """
        with self._lock:
            timestamp = timestamp or datetime.now()
            high = high if high is not None else price
            low = low if low is not None else price
            volume = volume if volume is not None else 0.0

            # Initialize if needed
            if symbol not in self._price_data:
                self._price_data[symbol] = []
                self._high_data[symbol] = []
                self._low_data[symbol] = []
                self._volume_data[symbol] = []
                self._timestamps[symbol] = []
                self._regime_history[symbol] = []
                self._change_history[symbol] = []

            # Add data
            self._price_data[symbol].append(price)
            self._high_data[symbol].append(high)
            self._low_data[symbol].append(low)
            self._volume_data[symbol].append(volume)
            self._timestamps[symbol].append(timestamp)

            # Trim to reasonable size
            max_len = (
                max(
                    self._trend_ma_period,
                    self._volatility_lookback,
                    self._phase_lookback,
                )
                * 3
            )
            if len(self._price_data[symbol]) > max_len:
                self._price_data[symbol] = self._price_data[symbol][-max_len:]
                self._high_data[symbol] = self._high_data[symbol][-max_len:]
                self._low_data[symbol] = self._low_data[symbol][-max_len:]
                self._volume_data[symbol] = self._volume_data[symbol][-max_len:]
                self._timestamps[symbol] = self._timestamps[symbol][-max_len:]

            # Detect regimes
            self._detect_trend_regime(symbol, timestamp)
            self._detect_volatility_regime(symbol, timestamp)
            self._detect_market_phase(symbol, timestamp)

    def _moving_average(self, data: list[float], period: int) -> float | None:
        """Calculate simple moving average."""
        if len(data) < period:
            return None
        return float(np.mean(data[-period:]))

    def _ema(self, data: list[float], period: int) -> float | None:
        """Calculate exponential moving average."""
        if len(data) < period:
            return None
        arr = np.array(data[-period * 2 :])  # Use more data for stability
        alpha = 2 / (period + 1)
        weights = np.array([(1 - alpha) ** i for i in range(len(arr) - 1, -1, -1)])
        weights = weights / weights.sum()
        return float(np.dot(arr, weights))

    def _calculate_atr(self, symbol: str, period: int) -> float | None:
        """Calculate Average True Range."""
        prices = self._price_data.get(symbol, [])
        highs = self._high_data.get(symbol, [])
        lows = self._low_data.get(symbol, [])

        if len(prices) < period + 1:
            return None

        true_ranges = []
        for i in range(-period, 0):
            high = highs[i]
            low = lows[i]
            prev_close = prices[i - 1]
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            true_ranges.append(tr)

        return float(np.mean(true_ranges))

    def _calculate_adx(
        self, symbol: str, period: int
    ) -> tuple[float, float, float] | None:
        """
        Calculate ADX, +DI, -DI.

        Returns:
            Tuple of (ADX, +DI, -DI) or None if insufficient data
        """
        prices = self._price_data.get(symbol, [])
        highs = self._high_data.get(symbol, [])
        lows = self._low_data.get(symbol, [])

        if len(prices) < period * 2:
            return None

        # Calculate directional movements
        plus_dm = []
        minus_dm = []
        true_ranges = []

        for i in range(-period * 2 + 1, 0):
            high = highs[i]
            low = lows[i]
            prev_high = highs[i - 1]
            prev_low = lows[i - 1]
            prev_close = prices[i - 1]

            # True range
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            true_ranges.append(tr)

            # Directional movement
            up_move = high - prev_high
            down_move = prev_low - low

            if up_move > down_move and up_move > 0:
                plus_dm.append(up_move)
            else:
                plus_dm.append(0)

            if down_move > up_move and down_move > 0:
                minus_dm.append(down_move)
            else:
                minus_dm.append(0)

        # Smooth with EMA
        atr = self._smooth_values(true_ranges, period)
        smoothed_plus_dm = self._smooth_values(plus_dm, period)
        smoothed_minus_dm = self._smooth_values(minus_dm, period)

        if atr == 0:
            return None

        plus_di = 100 * smoothed_plus_dm / atr
        minus_di = 100 * smoothed_minus_dm / atr

        # Calculate DX and ADX
        di_sum = plus_di + minus_di
        dx = 0 if di_sum == 0 else 100 * abs(plus_di - minus_di) / di_sum

        adx = dx  # Simplified - would need more smoothing for true ADX

        return float(adx), float(plus_di), float(minus_di)

    def _smooth_values(self, values: list[float], period: int) -> float:
        """Smooth values using Wilder's smoothing."""
        if not values:
            return 0.0
        # Guard: period must be > 0 for valid smoothing
        if period <= 0:
            return 0.0
        arr = np.array(values)
        alpha = 1 / period
        result = arr[0]
        for i in range(1, len(arr)):
            result = alpha * arr[i] + (1 - alpha) * result
        return float(result)

    def _detect_trend_regime(self, symbol: str, timestamp: datetime):
        """Detect trend regime for symbol."""
        prices = self._price_data.get(symbol, [])

        if len(prices) < self._slow_ma_period:
            return

        # Calculate moving averages
        fast_ma = self._moving_average(prices, self._fast_ma_period)
        slow_ma = self._moving_average(prices, self._slow_ma_period)

        # Calculate ADX
        adx_result = self._calculate_adx(symbol, self._adx_period)
        adx = adx_result[0] if adx_result else 0
        plus_di = adx_result[1] if adx_result else 0
        minus_di = adx_result[2] if adx_result else 0

        current_price = prices[-1]

        # Determine trend regime
        regime = TrendRegime.SIDEWAYS
        confidence = 0.5

        if fast_ma and slow_ma:
            ma_spread = (fast_ma - slow_ma) / slow_ma if slow_ma != 0 else 0

            if adx > self._adx_threshold:
                # Trending market
                if plus_di > minus_di and fast_ma > slow_ma:
                    if ma_spread > 0.02 and current_price > fast_ma:
                        regime = TrendRegime.STRONG_BULLISH
                        confidence = min(0.9, 0.6 + adx / 100)
                    else:
                        regime = TrendRegime.BULLISH
                        confidence = min(0.85, 0.5 + adx / 100)
                elif minus_di > plus_di and fast_ma < slow_ma:
                    if ma_spread < -0.02 and current_price < fast_ma:
                        regime = TrendRegime.STRONG_BEARISH
                        confidence = min(0.9, 0.6 + adx / 100)
                    else:
                        regime = TrendRegime.BEARISH
                        confidence = min(0.85, 0.5 + adx / 100)
                else:
                    regime = TrendRegime.SIDEWAYS
                    confidence = 0.6
            else:
                # Non-trending / sideways
                regime = TrendRegime.SIDEWAYS
                confidence = min(0.8, 0.5 + (self._adx_threshold - adx) / 50)

        # Check for regime change
        old_regime = self._current_trend.get(symbol)
        if old_regime is None or old_regime.value != regime.value:
            # Regime changed
            if old_regime:
                old_regime.end_time = timestamp
                old_regime.duration = timestamp - old_regime.start_time

                change = RegimeChange(
                    timestamp=timestamp,
                    regime_type=RegimeType.TREND,
                    from_regime=old_regime.value,
                    to_regime=regime.value,
                    confidence=confidence,
                    trigger=f"MA crossover, ADX={adx:.1f}",
                )
                self._change_history[symbol].append(change)
                self._notify_callbacks(symbol, change)

            new_regime = Regime(
                regime_type=RegimeType.TREND,
                value=regime.value,
                confidence=confidence,
                start_time=timestamp,
                metadata={
                    "adx": adx,
                    "plus_di": plus_di,
                    "minus_di": minus_di,
                    "fast_ma": fast_ma,
                    "slow_ma": slow_ma,
                },
            )
            self._current_trend[symbol] = new_regime
            self._regime_history[symbol].append(new_regime)

    def _detect_volatility_regime(self, symbol: str, timestamp: datetime):
        """Detect volatility regime for symbol."""
        prices = self._price_data.get(symbol, [])

        if len(prices) < self._volatility_lookback:
            return

        # Calculate ATR
        atr = self._calculate_atr(symbol, self._atr_period)
        if atr is None:
            return

        # Normalize ATR by price
        current_price = prices[-1]
        atr_pct = (atr / current_price * 100) if current_price > 0 else 0

        # Calculate historical ATR percentiles
        historical_atrs = []
        for i in range(self._volatility_lookback):
            if i + self._atr_period < len(prices):
                idx = -(self._volatility_lookback - i)
                temp_prices = prices[:idx] if idx < -1 else prices
                if len(temp_prices) >= self._atr_period + 1:
                    # Simplified: use price volatility
                    window = prices[
                        max(0, idx - self._atr_period) : idx if idx < 0 else None
                    ]
                    if len(window) > 1:
                        historical_atrs.append(np.std(window) / np.mean(window) * 100)

        if not historical_atrs:
            historical_atrs = [atr_pct]

        # Determine volatility regime
        current_vol = (
            np.std(prices[-self._atr_period :])
            / np.mean(prices[-self._atr_period :])
            * 100
        )

        low_threshold = np.percentile(historical_atrs, self._vol_low_pct)
        high_threshold = np.percentile(historical_atrs, self._vol_high_pct)
        extreme_threshold = np.percentile(historical_atrs, self._vol_extreme_pct)

        if current_vol <= low_threshold:
            regime = VolatilityRegime.LOW
            confidence = 0.7
        elif current_vol <= high_threshold:
            regime = VolatilityRegime.NORMAL
            confidence = 0.8
        elif current_vol <= extreme_threshold:
            regime = VolatilityRegime.HIGH
            confidence = 0.75
        else:
            regime = VolatilityRegime.EXTREME
            confidence = 0.85

        # Check for regime change
        old_regime = self._current_volatility.get(symbol)
        if old_regime is None or old_regime.value != regime.value:
            if old_regime:
                old_regime.end_time = timestamp
                old_regime.duration = timestamp - old_regime.start_time

                change = RegimeChange(
                    timestamp=timestamp,
                    regime_type=RegimeType.VOLATILITY,
                    from_regime=old_regime.value,
                    to_regime=regime.value,
                    confidence=confidence,
                    trigger=f"ATR={atr:.2f}, vol_pct={current_vol:.2f}",
                )
                self._change_history[symbol].append(change)
                self._notify_callbacks(symbol, change)

            new_regime = Regime(
                regime_type=RegimeType.VOLATILITY,
                value=regime.value,
                confidence=confidence,
                start_time=timestamp,
                metadata={
                    "atr": atr,
                    "atr_pct": atr_pct,
                    "current_vol": current_vol,
                    "thresholds": {
                        "low": low_threshold,
                        "high": high_threshold,
                        "extreme": extreme_threshold,
                    },
                },
            )
            self._current_volatility[symbol] = new_regime
            self._regime_history[symbol].append(new_regime)

    def _detect_market_phase(self, symbol: str, timestamp: datetime):
        """Detect Wyckoff-style market phase."""
        prices = self._price_data.get(symbol, [])
        volumes = self._volume_data.get(symbol, [])

        if len(prices) < self._phase_lookback:
            return

        recent_prices = prices[-self._phase_lookback :]
        recent_volumes = volumes[-self._phase_lookback :]

        # Calculate range and trend
        price_range = max(recent_prices) - min(recent_prices)
        avg_price = np.mean(recent_prices)
        range_pct = price_range / avg_price if avg_price > 0 else 0

        # Calculate trend strength
        first_half = np.mean(recent_prices[: len(recent_prices) // 2])
        second_half = np.mean(recent_prices[len(recent_prices) // 2 :])
        trend_direction = (
            (second_half - first_half) / first_half if first_half != 0 else 0
        )

        # Volume analysis
        vol_ma = np.mean(recent_volumes) if recent_volumes else 0
        recent_vol = (
            np.mean(recent_volumes[-5:]) if len(recent_volumes) >= 5 else vol_ma
        )
        vol_surge = recent_vol / vol_ma if vol_ma > 0 else 1

        # Determine phase
        # Accumulation: range-bound with declining volume, then increasing
        # Markup: uptrend
        # Distribution: range-bound with high volume
        # Markdown: downtrend

        phase = MarketPhase.UNKNOWN
        confidence = 0.5

        if range_pct < 0.05:  # Range-bound
            if vol_surge > 1.5:
                phase = MarketPhase.DISTRIBUTION
                confidence = 0.65
            else:
                phase = MarketPhase.ACCUMULATION
                confidence = 0.6
        else:  # Trending
            if trend_direction > 0.02:
                phase = MarketPhase.MARKUP
                confidence = 0.7 + min(0.2, trend_direction * 5)
            elif trend_direction < -0.02:
                phase = MarketPhase.MARKDOWN
                confidence = 0.7 + min(0.2, abs(trend_direction) * 5)
            else:
                # Could be transition
                if self._current_phase.get(symbol):
                    prev_phase = self._current_phase[symbol].value
                    if prev_phase == MarketPhase.MARKUP.value:
                        phase = MarketPhase.DISTRIBUTION
                    elif prev_phase == MarketPhase.MARKDOWN.value:
                        phase = MarketPhase.ACCUMULATION
                    else:
                        phase = MarketPhase.UNKNOWN
                else:
                    phase = MarketPhase.UNKNOWN
                confidence = 0.5

        # Check for regime change
        old_regime = self._current_phase.get(symbol)
        if old_regime is None or old_regime.value != phase.value:
            if old_regime:
                old_regime.end_time = timestamp
                old_regime.duration = timestamp - old_regime.start_time

                change = RegimeChange(
                    timestamp=timestamp,
                    regime_type=RegimeType.PHASE,
                    from_regime=old_regime.value,
                    to_regime=phase.value,
                    confidence=confidence,
                    trigger=f"trend={trend_direction:.3f}, range={range_pct:.3f}",
                )
                self._change_history[symbol].append(change)
                self._notify_callbacks(symbol, change)

            new_regime = Regime(
                regime_type=RegimeType.PHASE,
                value=phase.value,
                confidence=confidence,
                start_time=timestamp,
                metadata={
                    "trend_direction": trend_direction,
                    "range_pct": range_pct,
                    "vol_surge": vol_surge,
                },
            )
            self._current_phase[symbol] = new_regime
            self._regime_history[symbol].append(new_regime)

    def get_current_regime(self, symbol: str) -> dict[str, Regime | None]:
        """
        Get all current regimes for a symbol.

        Returns:
            Dictionary with trend, volatility, and phase regimes
        """
        return {
            "trend": self._current_trend.get(symbol),
            "volatility": self._current_volatility.get(symbol),
            "phase": self._current_phase.get(symbol),
        }

    def get_trend_regime(self, symbol: str) -> TrendRegime | None:
        """Get current trend regime."""
        regime = self._current_trend.get(symbol)
        if regime:
            return TrendRegime(regime.value)
        return None

    def get_volatility_regime(self, symbol: str) -> VolatilityRegime | None:
        """Get current volatility regime."""
        regime = self._current_volatility.get(symbol)
        if regime:
            return VolatilityRegime(regime.value)
        return None

    def get_market_phase(self, symbol: str) -> MarketPhase | None:
        """Get current market phase."""
        regime = self._current_phase.get(symbol)
        if regime:
            return MarketPhase(regime.value)
        return None

    def get_regime_history(
        self,
        symbol: str,
        regime_type: RegimeType | None = None,
        limit: int = 100,
    ) -> list[Regime]:
        """
        Get regime history for a symbol.

        Args:
            symbol: Trading symbol
            regime_type: Optional filter by regime type
            limit: Maximum entries to return
        """
        history = self._regime_history.get(symbol, [])

        if regime_type:
            history = [r for r in history if r.regime_type == regime_type]

        return history[-limit:]

    def get_change_history(
        self,
        symbol: str,
        regime_type: RegimeType | None = None,
        limit: int = 100,
    ) -> list[RegimeChange]:
        """
        Get regime change history.

        Args:
            symbol: Trading symbol
            regime_type: Optional filter by regime type
            limit: Maximum entries to return
        """
        history = self._change_history.get(symbol, [])

        if regime_type:
            history = [c for c in history if c.regime_type == regime_type]

        return history[-limit:]

    def is_trending(self, symbol: str) -> bool:
        """Check if market is trending (not sideways)."""
        trend = self.get_trend_regime(symbol)
        if trend:
            return trend not in [TrendRegime.SIDEWAYS]
        return False

    def is_bullish(self, symbol: str) -> bool:
        """Check if market is bullish."""
        trend = self.get_trend_regime(symbol)
        if trend:
            return trend in [TrendRegime.BULLISH, TrendRegime.STRONG_BULLISH]
        return False

    def is_bearish(self, symbol: str) -> bool:
        """Check if market is bearish."""
        trend = self.get_trend_regime(symbol)
        if trend:
            return trend in [TrendRegime.BEARISH, TrendRegime.STRONG_BEARISH]
        return False

    def is_high_volatility(self, symbol: str) -> bool:
        """Check if volatility is high or extreme."""
        vol = self.get_volatility_regime(symbol)
        if vol:
            return vol in [VolatilityRegime.HIGH, VolatilityRegime.EXTREME]
        return False

    def get_composite_score(self, symbol: str) -> dict:
        """
        Get a composite regime score for trading decisions.

        Returns:
            Dictionary with:
            - bullish_score: -1 to 1 (bearish to bullish)
            - volatility_score: 0 to 1 (low to high)
            - trend_strength: 0 to 1
            - phase_score: Trading favorability
        """
        trend = self._current_trend.get(symbol)
        vol = self._current_volatility.get(symbol)
        phase = self._current_phase.get(symbol)

        # Bullish score
        bullish_score = 0.0
        if trend:
            trend_map = {
                TrendRegime.STRONG_BULLISH.value: 1.0,
                TrendRegime.BULLISH.value: 0.5,
                TrendRegime.SIDEWAYS.value: 0.0,
                TrendRegime.BEARISH.value: -0.5,
                TrendRegime.STRONG_BEARISH.value: -1.0,
            }
            bullish_score = trend_map.get(trend.value, 0.0)

        # Volatility score
        volatility_score = 0.5
        if vol:
            vol_map = {
                VolatilityRegime.LOW.value: 0.2,
                VolatilityRegime.NORMAL.value: 0.5,
                VolatilityRegime.HIGH.value: 0.75,
                VolatilityRegime.EXTREME.value: 1.0,
            }
            volatility_score = vol_map.get(vol.value, 0.5)

        # Trend strength (from ADX)
        trend_strength = 0.5
        if trend and "adx" in trend.metadata:
            trend_strength = min(1.0, trend.metadata["adx"] / 50)

        # Phase score (trading favorability)
        phase_score = 0.5
        if phase:
            phase_map = {
                MarketPhase.ACCUMULATION.value: 0.7,  # Good for buying
                MarketPhase.MARKUP.value: 0.9,  # Best for longs
                MarketPhase.DISTRIBUTION.value: 0.3,  # Caution
                MarketPhase.MARKDOWN.value: 0.1,  # Best for shorts
                MarketPhase.UNKNOWN.value: 0.5,
            }
            phase_score = phase_map.get(phase.value, 0.5)

        return {
            "bullish_score": bullish_score,
            "volatility_score": volatility_score,
            "trend_strength": trend_strength,
            "phase_score": phase_score,
            "overall_confidence": np.mean(
                [
                    trend.confidence if trend else 0.5,
                    vol.confidence if vol else 0.5,
                    phase.confidence if phase else 0.5,
                ]
            ),
        }

    def get_symbols(self) -> list[str]:
        """Get all tracked symbols."""
        return list(self._price_data.keys())

    def clear_symbol(self, symbol: str):
        """Clear all data for a symbol."""
        with self._lock:
            self._price_data.pop(symbol, None)
            self._high_data.pop(symbol, None)
            self._low_data.pop(symbol, None)
            self._volume_data.pop(symbol, None)
            self._timestamps.pop(symbol, None)
            self._current_trend.pop(symbol, None)
            self._current_volatility.pop(symbol, None)
            self._current_phase.pop(symbol, None)
            self._regime_history.pop(symbol, None)
            self._change_history.pop(symbol, None)

    def to_dict(self, symbol: str | None = None) -> dict:
        """
        Convert detector state to dictionary.

        Args:
            symbol: Optional specific symbol (returns all if None)
        """
        if symbol:
            # M1 FIX (2026-01-20): Use safe .get() pattern to avoid AttributeError on None
            trend_obj = self._current_trend.get(symbol)
            volatility_obj = self._current_volatility.get(symbol)
            phase_obj = self._current_phase.get(symbol)
            return {
                "symbol": symbol,
                "current_regime": {
                    "trend": trend_obj.to_dict() if trend_obj else None,
                    "volatility": volatility_obj.to_dict() if volatility_obj else None,
                    "phase": phase_obj.to_dict() if phase_obj else None,
                },
                "composite_score": self.get_composite_score(symbol),
                "data_points": len(self._price_data.get(symbol, [])),
            }
        else:
            return {
                "symbols": self.get_symbols(),
                "regimes": {s: self.to_dict(s) for s in self.get_symbols()},
            }
