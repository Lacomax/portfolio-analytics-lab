"""
Signal Generator for creating trading signals from technical indicators.

Features:
- Multiple indicator types (RSI, MACD, Bollinger Bands, etc.)
- Signal aggregation with configurable weights
- Confirmation requirements across indicators
- Signal strength scoring
- Entry/exit signal generation
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from threading import Lock
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)


class SignalType(Enum):
    """Types of trading signals."""
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    STRONG_BUY = "strong_buy"
    STRONG_SELL = "strong_sell"


class SignalStrength(Enum):
    """Signal strength levels."""
    WEAK = "weak"
    MODERATE = "moderate"
    STRONG = "strong"
    VERY_STRONG = "very_strong"


class IndicatorType(Enum):
    """Types of technical indicators."""
    RSI = "rsi"
    MACD = "macd"
    BOLLINGER = "bollinger"
    SMA_CROSS = "sma_cross"
    EMA_CROSS = "ema_cross"
    STOCHASTIC = "stochastic"
    ADX = "adx"
    ATR = "atr"
    VOLUME = "volume"
    PRICE_ACTION = "price_action"
    MOMENTUM = "momentum"
    CUSTOM = "custom"


@dataclass
class Indicator:
    """Represents a calculated indicator value."""
    indicator_type: IndicatorType
    value: float
    signal: SignalType
    strength: float  # 0-1
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "indicator_type": self.indicator_type.value,
            "value": self.value,
            "signal": self.signal.value,
            "strength": self.strength,
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata,
        }


@dataclass
class Signal:
    """Represents a trading signal."""
    signal_type: SignalType
    strength: SignalStrength
    confidence: float  # 0-1
    symbol: str
    timestamp: datetime = field(default_factory=datetime.now)
    price: float = 0.0
    indicators: List[Indicator] = field(default_factory=list)
    reasoning: str = ""
    metadata: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "signal_type": self.signal_type.value,
            "strength": self.strength.value,
            "confidence": self.confidence,
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "price": self.price,
            "indicators": [i.to_dict() for i in self.indicators],
            "reasoning": self.reasoning,
            "metadata": self.metadata,
        }


@dataclass
class SignalConfig:
    """Configuration for signal generation."""
    # RSI
    rsi_period: int = 14
    rsi_overbought: float = 70.0
    rsi_oversold: float = 30.0
    rsi_weight: float = 1.0

    # MACD
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    macd_weight: float = 1.0

    # Bollinger Bands
    bb_period: int = 20
    bb_std: float = 2.0
    bb_weight: float = 1.0

    # Moving Average Crossover
    sma_fast: int = 10
    sma_slow: int = 30
    sma_weight: float = 1.0

    ema_fast: int = 12
    ema_slow: int = 26
    ema_weight: float = 1.0

    # Stochastic
    stoch_k: int = 14
    stoch_d: int = 3
    stoch_overbought: float = 80.0
    stoch_oversold: float = 20.0
    stoch_weight: float = 1.0

    # ADX
    adx_period: int = 14
    adx_threshold: float = 25.0
    adx_weight: float = 0.5

    # Volume
    volume_ma_period: int = 20
    volume_surge_threshold: float = 1.5
    volume_weight: float = 0.5

    # General
    min_confirmation: int = 2  # Minimum indicators agreeing
    signal_threshold: float = 0.6  # Minimum score for signal


class SignalGenerator:
    """
    Trading Signal Generator combining multiple technical indicators.

    Calculates various indicators and aggregates them into actionable signals
    with confidence scores based on indicator agreement.
    """

    def __init__(
        self,
        config: Optional[SignalConfig] = None,
        enabled_indicators: Optional[List[IndicatorType]] = None,
    ):
        """
        Initialize the signal generator.

        Args:
            config: Signal configuration
            enabled_indicators: List of indicators to use (all by default)
        """
        self._config = config or SignalConfig()
        self._enabled_indicators = enabled_indicators or [
            IndicatorType.RSI,
            IndicatorType.MACD,
            IndicatorType.BOLLINGER,
            IndicatorType.SMA_CROSS,
            IndicatorType.STOCHASTIC,
            IndicatorType.VOLUME,
        ]

        # Price data per symbol
        self._prices: Dict[str, List[float]] = {}
        self._highs: Dict[str, List[float]] = {}
        self._lows: Dict[str, List[float]] = {}
        self._volumes: Dict[str, List[float]] = {}
        self._timestamps: Dict[str, List[datetime]] = {}

        # Signal history
        self._signal_history: Dict[str, List[Signal]] = {}
        self._indicator_cache: Dict[str, Dict[IndicatorType, Indicator]] = {}

        # Custom indicator functions
        self._custom_indicators: Dict[str, Callable] = {}

        self._lock = Lock()
        self._callbacks: List[Callable] = []

    def add_callback(self, callback: Callable):
        """Add callback for new signals."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, signal: Signal):
        """Notify callbacks of new signal."""
        for callback in self._callbacks:
            try:
                callback(signal)
            except Exception as e:
                # H2-SIG FIX: Log callback errors instead of silent swallowing
                logger.warning(f"Callback error for {signal.symbol}: {e}")

    def register_custom_indicator(
        self,
        name: str,
        func: Callable[[List[float], List[float], List[float], List[float]], Tuple[float, SignalType, float]],
    ):
        """
        Register a custom indicator function.

        Args:
            name: Indicator name
            func: Function(prices, highs, lows, volumes) -> (value, signal, strength)
        """
        self._custom_indicators[name] = func

    def update(
        self,
        symbol: str,
        price: float,
        high: Optional[float] = None,
        low: Optional[float] = None,
        volume: Optional[float] = None,
        timestamp: Optional[datetime] = None,
    ) -> Optional[Signal]:
        """
        Update with new price data and generate signal.

        Args:
            symbol: Trading symbol
            price: Close price
            high: High price
            low: Low price
            volume: Trading volume
            timestamp: Data timestamp

        Returns:
            Generated signal or None
        """
        with self._lock:
            timestamp = timestamp or datetime.now()
            high = high if high is not None else price
            low = low if low is not None else price
            volume = volume if volume is not None else 0.0

            # Initialize if needed
            if symbol not in self._prices:
                self._prices[symbol] = []
                self._highs[symbol] = []
                self._lows[symbol] = []
                self._volumes[symbol] = []
                self._timestamps[symbol] = []
                self._signal_history[symbol] = []
                self._indicator_cache[symbol] = {}

            # Add data
            self._prices[symbol].append(price)
            self._highs[symbol].append(high)
            self._lows[symbol].append(low)
            self._volumes[symbol].append(volume)
            self._timestamps[symbol].append(timestamp)

            # Trim to reasonable size
            max_len = 500
            if len(self._prices[symbol]) > max_len:
                self._prices[symbol] = self._prices[symbol][-max_len:]
                self._highs[symbol] = self._highs[symbol][-max_len:]
                self._lows[symbol] = self._lows[symbol][-max_len:]
                self._volumes[symbol] = self._volumes[symbol][-max_len:]
                self._timestamps[symbol] = self._timestamps[symbol][-max_len:]

            # Generate signal
            return self._generate_signal(symbol, timestamp, price)

    def _generate_signal(
        self,
        symbol: str,
        timestamp: datetime,
        current_price: float,
    ) -> Optional[Signal]:
        """Generate trading signal from indicators."""
        indicators = []

        # Calculate enabled indicators
        for ind_type in self._enabled_indicators:
            indicator = self._calculate_indicator(symbol, ind_type)
            if indicator:
                indicators.append(indicator)
                self._indicator_cache[symbol][ind_type] = indicator

        # Calculate custom indicators
        for name, func in self._custom_indicators.items():
            try:
                value, signal, strength = func(
                    self._prices[symbol],
                    self._highs[symbol],
                    self._lows[symbol],
                    self._volumes[symbol],
                )
                indicator = Indicator(
                    indicator_type=IndicatorType.CUSTOM,
                    value=value,
                    signal=signal,
                    strength=strength,
                    timestamp=timestamp,
                    metadata={"name": name},
                )
                indicators.append(indicator)
            except Exception as e:
                # H2-SIG FIX: Log indicator errors instead of silent swallowing
                logger.debug(f"Custom indicator {name} error for {symbol}: {e}")

        if not indicators:
            return None

        # Aggregate signals
        signal = self._aggregate_signals(symbol, indicators, timestamp, current_price)

        if signal:
            self._signal_history[symbol].append(signal)
            # Trim history
            if len(self._signal_history[symbol]) > 1000:
                self._signal_history[symbol] = self._signal_history[symbol][-1000:]
            self._notify_callbacks(signal)

        return signal

    def _calculate_indicator(
        self,
        symbol: str,
        ind_type: IndicatorType,
    ) -> Optional[Indicator]:
        """Calculate a specific indicator."""
        prices = self._prices.get(symbol, [])
        highs = self._highs.get(symbol, [])
        lows = self._lows.get(symbol, [])
        volumes = self._volumes.get(symbol, [])

        if ind_type == IndicatorType.RSI:
            return self._calculate_rsi(prices)
        elif ind_type == IndicatorType.MACD:
            return self._calculate_macd(prices)
        elif ind_type == IndicatorType.BOLLINGER:
            return self._calculate_bollinger(prices)
        elif ind_type == IndicatorType.SMA_CROSS:
            return self._calculate_sma_cross(prices)
        elif ind_type == IndicatorType.EMA_CROSS:
            return self._calculate_ema_cross(prices)
        elif ind_type == IndicatorType.STOCHASTIC:
            return self._calculate_stochastic(prices, highs, lows)
        elif ind_type == IndicatorType.ADX:
            return self._calculate_adx(prices, highs, lows)
        elif ind_type == IndicatorType.VOLUME:
            return self._calculate_volume_signal(volumes)
        elif ind_type == IndicatorType.MOMENTUM:
            return self._calculate_momentum(prices)

        return None

    def _sma(self, data: List[float], period: int) -> Optional[float]:
        """Calculate Simple Moving Average."""
        if len(data) < period:
            return None
        return float(np.mean(data[-period:]))

    def _ema(self, data: List[float], period: int) -> Optional[float]:
        """Calculate Exponential Moving Average."""
        if len(data) < period:
            return None
        arr = np.array(data)
        alpha = 2 / (period + 1)
        ema = arr[0]
        for price in arr[1:]:
            ema = alpha * price + (1 - alpha) * ema
        return float(ema)

    def _calculate_rsi(self, prices: List[float]) -> Optional[Indicator]:
        """Calculate RSI indicator."""
        period = self._config.rsi_period
        if len(prices) < period + 1:
            return None

        # Calculate price changes
        deltas = np.diff(prices[-(period + 1):])
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)

        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)

        if avg_loss == 0:
            rsi = 100.0
        else:
            rs = avg_gain / avg_loss
            rsi = 100 - (100 / (1 + rs))

        # Determine signal
        if rsi <= self._config.rsi_oversold:
            signal = SignalType.BUY
            strength = (self._config.rsi_oversold - rsi) / self._config.rsi_oversold
        elif rsi >= self._config.rsi_overbought:
            signal = SignalType.SELL
            strength = (rsi - self._config.rsi_overbought) / (100 - self._config.rsi_overbought)
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.RSI,
            value=rsi,
            signal=signal,
            strength=min(1.0, strength),
            metadata={"period": period},
        )

    def _calculate_macd(self, prices: List[float]) -> Optional[Indicator]:
        """Calculate MACD indicator."""
        fast = self._config.macd_fast
        slow = self._config.macd_slow
        signal_period = self._config.macd_signal

        if len(prices) < slow + signal_period:
            return None

        # Calculate EMAs
        fast_ema = self._ema(prices, fast)
        slow_ema = self._ema(prices, slow)

        if fast_ema is None or slow_ema is None:
            return None

        macd_line = fast_ema - slow_ema

        # Calculate signal line (EMA of MACD values)
        # Build historical MACD values for signal line calculation
        macd_values = []
        for i in range(signal_period - 1, -1, -1):  # Oldest to newest order
            if len(prices) >= slow + i:
                fe = self._ema(prices[:-i] if i > 0 else prices, fast)
                se = self._ema(prices[:-i] if i > 0 else prices, slow)
                if fe and se:
                    macd_values.append(fe - se)

        if len(macd_values) < signal_period:
            signal_line = macd_line
        else:
            # Use EMA of MACD values (not simple mean)
            signal_ema = self._ema(macd_values, signal_period)
            signal_line = signal_ema if signal_ema is not None else macd_line

        histogram = macd_line - signal_line

        # Determine signal
        if macd_line > signal_line and histogram > 0:
            signal = SignalType.BUY
            strength = min(1.0, abs(histogram) / abs(macd_line) if macd_line != 0 else 0.5)
        elif macd_line < signal_line and histogram < 0:
            signal = SignalType.SELL
            strength = min(1.0, abs(histogram) / abs(macd_line) if macd_line != 0 else 0.5)
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.MACD,
            value=macd_line,
            signal=signal,
            strength=strength,
            metadata={
                "macd": macd_line,
                "signal_line": signal_line,
                "histogram": histogram,
            },
        )

    def _calculate_bollinger(self, prices: List[float]) -> Optional[Indicator]:
        """Calculate Bollinger Bands indicator."""
        period = self._config.bb_period
        std_dev = self._config.bb_std

        if len(prices) < period:
            return None

        sma = np.mean(prices[-period:])
        std = np.std(prices[-period:])

        upper_band = sma + std_dev * std
        lower_band = sma - std_dev * std

        current_price = prices[-1]

        # Calculate %B (position within bands)
        if upper_band != lower_band:
            percent_b = (current_price - lower_band) / (upper_band - lower_band)
        else:
            percent_b = 0.5

        # Determine signal
        if current_price <= lower_band:
            signal = SignalType.BUY
            strength = min(1.0, (lower_band - current_price) / (std * std_dev) + 0.5)
        elif current_price >= upper_band:
            signal = SignalType.SELL
            strength = min(1.0, (current_price - upper_band) / (std * std_dev) + 0.5)
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.BOLLINGER,
            value=percent_b,
            signal=signal,
            strength=strength,
            metadata={
                "upper": upper_band,
                "middle": sma,
                "lower": lower_band,
                "percent_b": percent_b,
            },
        )

    def _calculate_sma_cross(self, prices: List[float]) -> Optional[Indicator]:
        """Calculate SMA crossover signal."""
        fast_period = self._config.sma_fast
        slow_period = self._config.sma_slow

        if len(prices) < slow_period + 1:
            return None

        fast_sma = self._sma(prices, fast_period)
        slow_sma = self._sma(prices, slow_period)
        prev_fast_sma = self._sma(prices[:-1], fast_period)
        prev_slow_sma = self._sma(prices[:-1], slow_period)

        if not all([fast_sma, slow_sma, prev_fast_sma, prev_slow_sma]):
            return None

        # Check for crossover
        cross_up = prev_fast_sma <= prev_slow_sma and fast_sma > slow_sma
        cross_down = prev_fast_sma >= prev_slow_sma and fast_sma < slow_sma

        spread = (fast_sma - slow_sma) / slow_sma if slow_sma != 0 else 0

        if cross_up:
            signal = SignalType.STRONG_BUY
            strength = 0.9
        elif cross_down:
            signal = SignalType.STRONG_SELL
            strength = 0.9
        elif fast_sma > slow_sma:
            signal = SignalType.BUY
            strength = min(0.7, 0.3 + abs(spread) * 10)
        elif fast_sma < slow_sma:
            signal = SignalType.SELL
            strength = min(0.7, 0.3 + abs(spread) * 10)
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.SMA_CROSS,
            value=spread,
            signal=signal,
            strength=strength,
            metadata={
                "fast_sma": fast_sma,
                "slow_sma": slow_sma,
                "cross_up": cross_up,
                "cross_down": cross_down,
            },
        )

    def _calculate_ema_cross(self, prices: List[float]) -> Optional[Indicator]:
        """Calculate EMA crossover signal."""
        fast_period = self._config.ema_fast
        slow_period = self._config.ema_slow

        if len(prices) < slow_period + 1:
            return None

        fast_ema = self._ema(prices, fast_period)
        slow_ema = self._ema(prices, slow_period)
        prev_fast_ema = self._ema(prices[:-1], fast_period)
        prev_slow_ema = self._ema(prices[:-1], slow_period)

        if not all([fast_ema, slow_ema, prev_fast_ema, prev_slow_ema]):
            return None

        cross_up = prev_fast_ema <= prev_slow_ema and fast_ema > slow_ema
        cross_down = prev_fast_ema >= prev_slow_ema and fast_ema < slow_ema

        spread = (fast_ema - slow_ema) / slow_ema if slow_ema != 0 else 0

        if cross_up:
            signal = SignalType.STRONG_BUY
            strength = 0.9
        elif cross_down:
            signal = SignalType.STRONG_SELL
            strength = 0.9
        elif fast_ema > slow_ema:
            signal = SignalType.BUY
            strength = min(0.7, 0.3 + abs(spread) * 10)
        elif fast_ema < slow_ema:
            signal = SignalType.SELL
            strength = min(0.7, 0.3 + abs(spread) * 10)
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.EMA_CROSS,
            value=spread,
            signal=signal,
            strength=strength,
            metadata={
                "fast_ema": fast_ema,
                "slow_ema": slow_ema,
                "cross_up": cross_up,
                "cross_down": cross_down,
            },
        )

    def _calculate_stochastic(
        self,
        prices: List[float],
        highs: List[float],
        lows: List[float],
    ) -> Optional[Indicator]:
        """Calculate Stochastic oscillator."""
        k_period = self._config.stoch_k
        d_period = self._config.stoch_d

        if len(prices) < k_period + d_period:
            return None

        # Calculate %K
        highest_high = max(highs[-k_period:])
        lowest_low = min(lows[-k_period:])

        if highest_high == lowest_low:
            k = 50.0
        else:
            k = ((prices[-1] - lowest_low) / (highest_high - lowest_low)) * 100

        # Calculate %D (SMA of %K)
        k_values = []
        for i in range(d_period):
            if len(prices) >= k_period + i:
                hh = max(highs[-(k_period + i):-(i) if i > 0 else None])
                ll = min(lows[-(k_period + i):-(i) if i > 0 else None])
                close = prices[-(i + 1)]
                if hh != ll:
                    k_values.append(((close - ll) / (hh - ll)) * 100)
                else:
                    k_values.append(50.0)

        d = np.mean(k_values) if k_values else k

        # Determine signal
        if k <= self._config.stoch_oversold and d <= self._config.stoch_oversold:
            signal = SignalType.BUY
            strength = (self._config.stoch_oversold - k) / self._config.stoch_oversold + 0.3
        elif k >= self._config.stoch_overbought and d >= self._config.stoch_overbought:
            signal = SignalType.SELL
            strength = (k - self._config.stoch_overbought) / (100 - self._config.stoch_overbought) + 0.3
        elif k > d and k < 50:
            signal = SignalType.BUY
            strength = 0.4
        elif k < d and k > 50:
            signal = SignalType.SELL
            strength = 0.4
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.STOCHASTIC,
            value=k,
            signal=signal,
            strength=min(1.0, strength),
            metadata={"k": k, "d": d},
        )

    def _calculate_adx(
        self,
        prices: List[float],
        highs: List[float],
        lows: List[float],
    ) -> Optional[Indicator]:
        """Calculate ADX for trend strength."""
        period = self._config.adx_period

        if len(prices) < period * 2:
            return None

        # Simplified ADX calculation
        plus_dm = []
        minus_dm = []
        true_ranges = []

        for i in range(-period, 0):
            high = highs[i]
            low = lows[i]
            prev_high = highs[i - 1]
            prev_low = lows[i - 1]
            prev_close = prices[i - 1]

            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            true_ranges.append(tr)

            up_move = high - prev_high
            down_move = prev_low - low

            if up_move > down_move and up_move > 0:
                plus_dm.append(up_move)
                minus_dm.append(0)
            elif down_move > up_move and down_move > 0:
                plus_dm.append(0)
                minus_dm.append(down_move)
            else:
                plus_dm.append(0)
                minus_dm.append(0)

        atr = np.mean(true_ranges)
        if atr == 0:
            return None

        plus_di = 100 * np.mean(plus_dm) / atr
        minus_di = 100 * np.mean(minus_dm) / atr

        di_sum = plus_di + minus_di
        if di_sum == 0:
            adx = 0
        else:
            dx = 100 * abs(plus_di - minus_di) / di_sum
            adx = dx  # Simplified

        # ADX doesn't give direction, just strength
        if adx > self._config.adx_threshold:
            if plus_di > minus_di:
                signal = SignalType.BUY
            else:
                signal = SignalType.SELL
            strength = min(1.0, adx / 50)
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.ADX,
            value=adx,
            signal=signal,
            strength=strength,
            metadata={
                "adx": adx,
                "plus_di": plus_di,
                "minus_di": minus_di,
            },
        )

    def _calculate_volume_signal(self, volumes: List[float]) -> Optional[Indicator]:
        """Calculate volume-based signal."""
        period = self._config.volume_ma_period

        if len(volumes) < period:
            return None

        vol_ma = np.mean(volumes[-period:])
        current_vol = volumes[-1]

        if vol_ma == 0:
            return None

        vol_ratio = current_vol / vol_ma

        # Volume surge often confirms price moves
        if vol_ratio >= self._config.volume_surge_threshold:
            # High volume - confirms the move
            signal = SignalType.HOLD  # Volume doesn't give direction
            strength = min(1.0, vol_ratio / 2)
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.VOLUME,
            value=vol_ratio,
            signal=signal,
            strength=strength,
            metadata={
                "current_volume": current_vol,
                "volume_ma": vol_ma,
                "ratio": vol_ratio,
            },
        )

    def _calculate_momentum(self, prices: List[float]) -> Optional[Indicator]:
        """Calculate price momentum."""
        period = 10  # Momentum lookback

        if len(prices) < period + 1:
            return None

        momentum = (prices[-1] - prices[-period]) / prices[-period] * 100

        if momentum > 5:
            signal = SignalType.STRONG_BUY
            strength = min(1.0, momentum / 10)
        elif momentum > 2:
            signal = SignalType.BUY
            strength = 0.6
        elif momentum < -5:
            signal = SignalType.STRONG_SELL
            strength = min(1.0, abs(momentum) / 10)
        elif momentum < -2:
            signal = SignalType.SELL
            strength = 0.6
        else:
            signal = SignalType.HOLD
            strength = 0.3

        return Indicator(
            indicator_type=IndicatorType.MOMENTUM,
            value=momentum,
            signal=signal,
            strength=strength,
            metadata={"period": period},
        )

    def _aggregate_signals(
        self,
        symbol: str,
        indicators: List[Indicator],
        timestamp: datetime,
        current_price: float,
    ) -> Optional[Signal]:
        """Aggregate multiple indicator signals into one."""
        if not indicators:
            return None

        # Count buy/sell signals with weights
        buy_score = 0.0
        sell_score = 0.0
        total_weight = 0.0

        weight_map = {
            IndicatorType.RSI: self._config.rsi_weight,
            IndicatorType.MACD: self._config.macd_weight,
            IndicatorType.BOLLINGER: self._config.bb_weight,
            IndicatorType.SMA_CROSS: self._config.sma_weight,
            IndicatorType.EMA_CROSS: self._config.ema_weight,
            IndicatorType.STOCHASTIC: self._config.stoch_weight,
            IndicatorType.ADX: self._config.adx_weight,
            IndicatorType.VOLUME: self._config.volume_weight,
            IndicatorType.MOMENTUM: 1.0,
            IndicatorType.CUSTOM: 1.0,
        }

        buy_indicators = []
        sell_indicators = []

        for ind in indicators:
            weight = weight_map.get(ind.indicator_type, 1.0)
            total_weight += weight

            if ind.signal in [SignalType.BUY, SignalType.STRONG_BUY]:
                multiplier = 1.5 if ind.signal == SignalType.STRONG_BUY else 1.0
                buy_score += weight * ind.strength * multiplier
                buy_indicators.append(ind)
            elif ind.signal in [SignalType.SELL, SignalType.STRONG_SELL]:
                multiplier = 1.5 if ind.signal == SignalType.STRONG_SELL else 1.0
                sell_score += weight * ind.strength * multiplier
                sell_indicators.append(ind)

        if total_weight == 0:
            return None

        # Normalize scores
        buy_score /= total_weight
        sell_score /= total_weight

        # Check confirmation requirement
        if len(buy_indicators) >= self._config.min_confirmation and buy_score > sell_score:
            if buy_score >= self._config.signal_threshold:
                if buy_score >= 0.8:
                    signal_type = SignalType.STRONG_BUY
                    strength = SignalStrength.VERY_STRONG
                elif buy_score >= 0.7:
                    signal_type = SignalType.BUY
                    strength = SignalStrength.STRONG
                else:
                    signal_type = SignalType.BUY
                    strength = SignalStrength.MODERATE

                return Signal(
                    signal_type=signal_type,
                    strength=strength,
                    confidence=buy_score,
                    symbol=symbol,
                    timestamp=timestamp,
                    price=current_price,
                    indicators=indicators,
                    reasoning=f"{len(buy_indicators)} indicators bullish, score={buy_score:.2f}",
                )

        elif len(sell_indicators) >= self._config.min_confirmation and sell_score > buy_score:
            if sell_score >= self._config.signal_threshold:
                if sell_score >= 0.8:
                    signal_type = SignalType.STRONG_SELL
                    strength = SignalStrength.VERY_STRONG
                elif sell_score >= 0.7:
                    signal_type = SignalType.SELL
                    strength = SignalStrength.STRONG
                else:
                    signal_type = SignalType.SELL
                    strength = SignalStrength.MODERATE

                return Signal(
                    signal_type=signal_type,
                    strength=strength,
                    confidence=sell_score,
                    symbol=symbol,
                    timestamp=timestamp,
                    price=current_price,
                    indicators=indicators,
                    reasoning=f"{len(sell_indicators)} indicators bearish, score={sell_score:.2f}",
                )

        # No strong signal
        return Signal(
            signal_type=SignalType.HOLD,
            strength=SignalStrength.WEAK,
            confidence=max(buy_score, sell_score),
            symbol=symbol,
            timestamp=timestamp,
            price=current_price,
            indicators=indicators,
            reasoning=f"No consensus: buy={buy_score:.2f}, sell={sell_score:.2f}",
        )

    def get_current_indicators(self, symbol: str) -> Dict[IndicatorType, Indicator]:
        """Get current indicator values for a symbol."""
        return self._indicator_cache.get(symbol, {}).copy()

    def get_signal_history(
        self,
        symbol: str,
        signal_type: Optional[SignalType] = None,
        limit: int = 100,
    ) -> List[Signal]:
        """Get signal history for a symbol."""
        history = self._signal_history.get(symbol, [])

        if signal_type:
            history = [s for s in history if s.signal_type == signal_type]

        return history[-limit:]

    def get_symbols(self) -> List[str]:
        """Get all tracked symbols."""
        return list(self._prices.keys())

    def clear_symbol(self, symbol: str):
        """Clear data for a symbol."""
        with self._lock:
            self._prices.pop(symbol, None)
            self._highs.pop(symbol, None)
            self._lows.pop(symbol, None)
            self._volumes.pop(symbol, None)
            self._timestamps.pop(symbol, None)
            self._signal_history.pop(symbol, None)
            self._indicator_cache.pop(symbol, None)

    def to_dict(self, symbol: Optional[str] = None) -> Dict:
        """Convert generator state to dictionary."""
        if symbol:
            return {
                "symbol": symbol,
                "indicators": {
                    k.value: v.to_dict()
                    for k, v in self._indicator_cache.get(symbol, {}).items()
                },
                "recent_signals": [
                    s.to_dict() for s in self.get_signal_history(symbol, limit=10)
                ],
                "data_points": len(self._prices.get(symbol, [])),
            }
        else:
            return {
                "symbols": self.get_symbols(),
                "enabled_indicators": [i.value for i in self._enabled_indicators],
                "config": {
                    "rsi_period": self._config.rsi_period,
                    "macd_fast": self._config.macd_fast,
                    "macd_slow": self._config.macd_slow,
                    "min_confirmation": self._config.min_confirmation,
                    "signal_threshold": self._config.signal_threshold,
                },
            }
