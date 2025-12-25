"""
Momentum Analyzer
=================
Technical momentum analysis with multiple indicators and multi-timeframe support.

Provides comprehensive momentum analysis for identifying trend strength,
overbought/oversold conditions, and momentum-based trading signals.
"""

import numpy as np
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Union
import logging

logger = logging.getLogger(__name__)


class MomentumIndicator(Enum):
    """Types of momentum indicators"""
    RSI = "rsi"
    MACD = "macd"
    STOCHASTIC = "stochastic"
    ROC = "roc"
    MOMENTUM = "momentum"
    WILLIAMS_R = "williams_r"
    CCI = "cci"


class MomentumSignal(Enum):
    """Momentum-based trading signals"""
    STRONG_BUY = "strong_buy"
    BUY = "buy"
    NEUTRAL = "neutral"
    SELL = "sell"
    STRONG_SELL = "strong_sell"


class MomentumStrength(Enum):
    """Momentum strength classification"""
    VERY_STRONG = "very_strong"
    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"
    NONE = "none"


@dataclass
class RSIReading:
    """RSI indicator reading"""
    timestamp: datetime
    value: float
    signal: MomentumSignal
    is_overbought: bool
    is_oversold: bool
    divergence: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "value": round(self.value, 2),
            "signal": self.signal.value,
            "is_overbought": self.is_overbought,
            "is_oversold": self.is_oversold,
            "divergence": self.divergence
        }


@dataclass
class MACDReading:
    """MACD indicator reading"""
    timestamp: datetime
    macd_line: float
    signal_line: float
    histogram: float
    signal: MomentumSignal
    crossover: Optional[str] = None  # "bullish" or "bearish"

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "macd_line": round(self.macd_line, 4),
            "signal_line": round(self.signal_line, 4),
            "histogram": round(self.histogram, 4),
            "signal": self.signal.value,
            "crossover": self.crossover
        }


@dataclass
class StochasticReading:
    """Stochastic Oscillator reading"""
    timestamp: datetime
    k_value: float
    d_value: float
    signal: MomentumSignal
    is_overbought: bool
    is_oversold: bool
    crossover: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "k": round(self.k_value, 2),
            "d": round(self.d_value, 2),
            "signal": self.signal.value,
            "is_overbought": self.is_overbought,
            "is_oversold": self.is_oversold,
            "crossover": self.crossover
        }


class RSICalculator:
    """
    Calculate Relative Strength Index (RSI).

    RSI measures the speed and magnitude of price changes to
    evaluate overbought or oversold conditions.
    """

    def __init__(
        self,
        period: int = 14,
        overbought: float = 70.0,
        oversold: float = 30.0
    ):
        """
        Initialize RSI calculator.

        Args:
            period: Lookback period (default 14)
            overbought: Overbought threshold (default 70)
            oversold: Oversold threshold (default 30)
        """
        self.period = period
        self.overbought = overbought
        self.oversold = oversold

        self.prices: List[float] = []
        self.avg_gain: Optional[float] = None
        self.avg_loss: Optional[float] = None
        self.history: List[RSIReading] = []

    def update(
        self,
        price: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[RSIReading]:
        """
        Update with new price and calculate RSI.

        Args:
            price: Current price
            timestamp: Optional timestamp

        Returns:
            RSIReading if enough data, None otherwise
        """
        ts = timestamp or datetime.now()
        self.prices.append(price)

        if len(self.prices) < self.period + 1:
            return None

        # Calculate RSI
        rsi = self._calculate_rsi()

        # Generate signal
        signal = self._get_signal(rsi)
        is_overbought = rsi >= self.overbought
        is_oversold = rsi <= self.oversold

        # Detect divergence
        divergence = self._detect_divergence(rsi)

        reading = RSIReading(
            timestamp=ts,
            value=rsi,
            signal=signal,
            is_overbought=is_overbought,
            is_oversold=is_oversold,
            divergence=divergence
        )

        self.history.append(reading)
        return reading

    def _calculate_rsi(self) -> float:
        """Calculate current RSI value"""
        changes = np.diff(self.prices[-self.period-1:])
        gains = np.where(changes > 0, changes, 0)
        losses = np.where(changes < 0, -changes, 0)

        if self.avg_gain is None:
            # First calculation - simple average
            self.avg_gain = np.mean(gains)
            self.avg_loss = np.mean(losses)
        else:
            # Subsequent - smoothed average
            self.avg_gain = (self.avg_gain * (self.period - 1) + gains[-1]) / self.period
            self.avg_loss = (self.avg_loss * (self.period - 1) + losses[-1]) / self.period

        if self.avg_loss == 0:
            return 100.0

        rs = self.avg_gain / self.avg_loss
        rsi = 100 - (100 / (1 + rs))

        return rsi

    def _get_signal(self, rsi: float) -> MomentumSignal:
        """Get trading signal from RSI"""
        if rsi >= 80:
            return MomentumSignal.STRONG_SELL
        elif rsi >= self.overbought:
            return MomentumSignal.SELL
        elif rsi <= 20:
            return MomentumSignal.STRONG_BUY
        elif rsi <= self.oversold:
            return MomentumSignal.BUY
        else:
            return MomentumSignal.NEUTRAL

    def _detect_divergence(self, current_rsi: float) -> Optional[str]:
        """Detect RSI divergence with price"""
        if len(self.history) < 5 or len(self.prices) < 5:
            return None

        # Compare current and previous RSI/price relationship
        prev_rsi = self.history[-5].value
        prev_price = self.prices[-5]
        curr_price = self.prices[-1]

        # Bullish divergence: price lower low, RSI higher low
        if curr_price < prev_price and current_rsi > prev_rsi:
            return "bullish"

        # Bearish divergence: price higher high, RSI lower high
        if curr_price > prev_price and current_rsi < prev_rsi:
            return "bearish"

        return None

    def reset(self):
        """Reset calculator state"""
        self.prices = []
        self.avg_gain = None
        self.avg_loss = None
        self.history = []


class MACDCalculator:
    """
    Calculate Moving Average Convergence Divergence (MACD).

    MACD shows the relationship between two EMAs of price,
    used to identify trend direction and momentum.
    """

    def __init__(
        self,
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9
    ):
        """
        Initialize MACD calculator.

        Args:
            fast_period: Fast EMA period (default 12)
            slow_period: Slow EMA period (default 26)
            signal_period: Signal line EMA period (default 9)
        """
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.signal_period = signal_period

        self.fast_mult = 2 / (fast_period + 1)
        self.slow_mult = 2 / (slow_period + 1)
        self.signal_mult = 2 / (signal_period + 1)

        self.fast_ema: Optional[float] = None
        self.slow_ema: Optional[float] = None
        self.signal_ema: Optional[float] = None

        self.prices: List[float] = []
        self.history: List[MACDReading] = []

    def update(
        self,
        price: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[MACDReading]:
        """
        Update with new price and calculate MACD.

        Args:
            price: Current price
            timestamp: Optional timestamp

        Returns:
            MACDReading if enough data
        """
        ts = timestamp or datetime.now()
        self.prices.append(price)

        if len(self.prices) < self.slow_period:
            # Update EMAs but don't return reading yet
            if self.fast_ema is None:
                self.fast_ema = price
                self.slow_ema = price
            else:
                self.fast_ema = (price - self.fast_ema) * self.fast_mult + self.fast_ema
                self.slow_ema = (price - self.slow_ema) * self.slow_mult + self.slow_ema
            return None

        # Update EMAs
        if self.fast_ema is None:
            self.fast_ema = np.mean(self.prices[-self.fast_period:])
            self.slow_ema = np.mean(self.prices[-self.slow_period:])
        else:
            self.fast_ema = (price - self.fast_ema) * self.fast_mult + self.fast_ema
            self.slow_ema = (price - self.slow_ema) * self.slow_mult + self.slow_ema

        # MACD Line
        macd_line = self.fast_ema - self.slow_ema

        # Signal Line
        if self.signal_ema is None:
            self.signal_ema = macd_line
        else:
            self.signal_ema = (macd_line - self.signal_ema) * self.signal_mult + self.signal_ema

        # Histogram
        histogram = macd_line - self.signal_ema

        # Detect crossover
        crossover = self._detect_crossover(macd_line)

        # Generate signal
        signal = self._get_signal(macd_line, histogram)

        reading = MACDReading(
            timestamp=ts,
            macd_line=macd_line,
            signal_line=self.signal_ema,
            histogram=histogram,
            signal=signal,
            crossover=crossover
        )

        self.history.append(reading)
        return reading

    def _detect_crossover(self, current_macd: float) -> Optional[str]:
        """Detect MACD/signal line crossover"""
        if not self.history:
            return None

        prev_macd = self.history[-1].macd_line
        prev_signal = self.history[-1].signal_line

        # Bullish crossover: MACD crosses above signal
        if prev_macd <= prev_signal and current_macd > self.signal_ema:
            return "bullish"

        # Bearish crossover: MACD crosses below signal
        if prev_macd >= prev_signal and current_macd < self.signal_ema:
            return "bearish"

        return None

    def _get_signal(self, macd_line: float, histogram: float) -> MomentumSignal:
        """Get trading signal from MACD"""
        if macd_line > 0 and histogram > 0:
            if histogram > abs(macd_line) * 0.1:
                return MomentumSignal.STRONG_BUY
            return MomentumSignal.BUY
        elif macd_line < 0 and histogram < 0:
            if abs(histogram) > abs(macd_line) * 0.1:
                return MomentumSignal.STRONG_SELL
            return MomentumSignal.SELL
        else:
            return MomentumSignal.NEUTRAL

    def reset(self):
        """Reset calculator state"""
        self.fast_ema = None
        self.slow_ema = None
        self.signal_ema = None
        self.prices = []
        self.history = []


class StochasticCalculator:
    """
    Calculate Stochastic Oscillator.

    Compares closing price to price range over a period,
    used to identify overbought/oversold conditions.
    """

    def __init__(
        self,
        k_period: int = 14,
        d_period: int = 3,
        overbought: float = 80.0,
        oversold: float = 20.0
    ):
        """
        Initialize Stochastic calculator.

        Args:
            k_period: %K lookback period (default 14)
            d_period: %D smoothing period (default 3)
            overbought: Overbought threshold (default 80)
            oversold: Oversold threshold (default 20)
        """
        self.k_period = k_period
        self.d_period = d_period
        self.overbought = overbought
        self.oversold = oversold

        self.highs: List[float] = []
        self.lows: List[float] = []
        self.closes: List[float] = []
        self.k_values: List[float] = []
        self.history: List[StochasticReading] = []

    def update(
        self,
        high: float,
        low: float,
        close: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[StochasticReading]:
        """
        Update with new OHLC data.

        Args:
            high: High price
            low: Low price
            close: Close price
            timestamp: Optional timestamp

        Returns:
            StochasticReading if enough data
        """
        ts = timestamp or datetime.now()

        self.highs.append(high)
        self.lows.append(low)
        self.closes.append(close)

        if len(self.closes) < self.k_period:
            return None

        # Calculate %K
        highest_high = max(self.highs[-self.k_period:])
        lowest_low = min(self.lows[-self.k_period:])

        if highest_high == lowest_low:
            k_value = 50.0
        else:
            k_value = ((close - lowest_low) / (highest_high - lowest_low)) * 100

        self.k_values.append(k_value)

        # Calculate %D (SMA of %K)
        if len(self.k_values) >= self.d_period:
            d_value = np.mean(self.k_values[-self.d_period:])
        else:
            d_value = k_value

        # Detect crossover
        crossover = self._detect_crossover(k_value, d_value)

        # Generate signal
        signal = self._get_signal(k_value, d_value)
        is_overbought = k_value >= self.overbought
        is_oversold = k_value <= self.oversold

        reading = StochasticReading(
            timestamp=ts,
            k_value=k_value,
            d_value=d_value,
            signal=signal,
            is_overbought=is_overbought,
            is_oversold=is_oversold,
            crossover=crossover
        )

        self.history.append(reading)
        return reading

    def _detect_crossover(self, k: float, d: float) -> Optional[str]:
        """Detect %K/%D crossover"""
        if not self.history:
            return None

        prev_k = self.history[-1].k_value
        prev_d = self.history[-1].d_value

        # Bullish crossover: %K crosses above %D
        if prev_k <= prev_d and k > d:
            return "bullish"

        # Bearish crossover: %K crosses below %D
        if prev_k >= prev_d and k < d:
            return "bearish"

        return None

    def _get_signal(self, k: float, d: float) -> MomentumSignal:
        """Get trading signal from Stochastic"""
        if k <= self.oversold and d <= self.oversold:
            if k > d:  # Turning up
                return MomentumSignal.STRONG_BUY
            return MomentumSignal.BUY
        elif k >= self.overbought and d >= self.overbought:
            if k < d:  # Turning down
                return MomentumSignal.STRONG_SELL
            return MomentumSignal.SELL
        else:
            return MomentumSignal.NEUTRAL

    def reset(self):
        """Reset calculator state"""
        self.highs = []
        self.lows = []
        self.closes = []
        self.k_values = []
        self.history = []


class RelativeStrengthCalculator:
    """
    Calculate Relative Strength vs benchmark.

    Compares asset performance to a benchmark to identify
    relative outperformers and underperformers.
    """

    def __init__(self, lookback: int = 20):
        """
        Initialize calculator.

        Args:
            lookback: Lookback period for RS calculations
        """
        self.lookback = lookback
        self.asset_prices: List[float] = []
        self.benchmark_prices: List[float] = []
        self.rs_history: List[Dict] = []

    def update(
        self,
        asset_price: float,
        benchmark_price: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[Dict]:
        """
        Update with new prices.

        Args:
            asset_price: Asset price
            benchmark_price: Benchmark price
            timestamp: Optional timestamp

        Returns:
            Dict with RS metrics if enough data
        """
        ts = timestamp or datetime.now()

        self.asset_prices.append(asset_price)
        self.benchmark_prices.append(benchmark_price)

        if len(self.asset_prices) < self.lookback:
            return None

        # Calculate relative strength ratio
        asset_return = (asset_price / self.asset_prices[-self.lookback]) - 1
        bench_return = (benchmark_price / self.benchmark_prices[-self.lookback]) - 1

        # Relative strength line (cumulative ratio)
        rs_line = asset_price / benchmark_price

        # RS ratio
        if bench_return != 0:
            rs_ratio = asset_return / bench_return
        else:
            rs_ratio = 1.0 if asset_return >= 0 else -1.0

        # Determine if outperforming
        is_outperforming = asset_return > bench_return

        # Calculate RS momentum (is RS line rising?)
        if len(self.rs_history) >= 5:
            prev_rs = self.rs_history[-5].get("rs_line", rs_line)
            rs_momentum = (rs_line - prev_rs) / prev_rs * 100
        else:
            rs_momentum = 0.0

        result = {
            "timestamp": ts.isoformat(),
            "asset_return": asset_return,
            "benchmark_return": bench_return,
            "rs_line": rs_line,
            "rs_ratio": rs_ratio,
            "is_outperforming": is_outperforming,
            "rs_momentum": rs_momentum
        }

        self.rs_history.append(result)
        return result

    def get_rs_rating(self) -> int:
        """
        Get RS rating (0-100).

        Similar to IBD RS Rating, 99 means outperforming
        99% of other securities.
        """
        if not self.rs_history:
            return 50

        recent_rs = [h["rs_ratio"] for h in self.rs_history[-20:]]
        avg_rs = np.mean(recent_rs)

        # Convert to percentile-style rating
        rating = 50 + avg_rs * 25
        return int(max(1, min(99, rating)))

    def reset(self):
        """Reset calculator state"""
        self.asset_prices = []
        self.benchmark_prices = []
        self.rs_history = []


class MultiTimeframeMomentum:
    """
    Multi-timeframe momentum analysis.

    Combines momentum readings from multiple timeframes
    for stronger trend confirmation.
    """

    def __init__(self, timeframes: List[str] = None):
        """
        Initialize multi-timeframe analyzer.

        Args:
            timeframes: List of timeframe labels (e.g., ["5m", "15m", "1h", "4h"])
        """
        self.timeframes = timeframes or ["short", "medium", "long"]
        self.momentum_data: Dict[str, List[MomentumSignal]] = {
            tf: [] for tf in self.timeframes
        }

    def update(
        self,
        timeframe: str,
        signal: MomentumSignal
    ):
        """
        Update momentum for a timeframe.

        Args:
            timeframe: Timeframe identifier
            signal: Momentum signal for this timeframe
        """
        if timeframe not in self.timeframes:
            self.timeframes.append(timeframe)
            self.momentum_data[timeframe] = []

        self.momentum_data[timeframe].append(signal)

        # Keep last 10 signals per timeframe
        if len(self.momentum_data[timeframe]) > 10:
            self.momentum_data[timeframe] = self.momentum_data[timeframe][-10:]

    def get_alignment(self) -> Tuple[bool, MomentumStrength]:
        """
        Check if all timeframes are aligned.

        Returns:
            (is_aligned, strength)
        """
        if not any(self.momentum_data.values()):
            return False, MomentumStrength.NONE

        current_signals = []
        for tf in self.timeframes:
            if self.momentum_data[tf]:
                current_signals.append(self.momentum_data[tf][-1])

        if not current_signals:
            return False, MomentumStrength.NONE

        # Check if all bullish
        all_bullish = all(
            s in [MomentumSignal.BUY, MomentumSignal.STRONG_BUY]
            for s in current_signals
        )

        # Check if all bearish
        all_bearish = all(
            s in [MomentumSignal.SELL, MomentumSignal.STRONG_SELL]
            for s in current_signals
        )

        if all_bullish or all_bearish:
            # All aligned
            strong_count = sum(
                1 for s in current_signals
                if s in [MomentumSignal.STRONG_BUY, MomentumSignal.STRONG_SELL]
            )
            if strong_count == len(current_signals):
                return True, MomentumStrength.VERY_STRONG
            elif strong_count > len(current_signals) / 2:
                return True, MomentumStrength.STRONG
            else:
                return True, MomentumStrength.MODERATE

        return False, MomentumStrength.WEAK

    def get_composite_signal(self) -> MomentumSignal:
        """Get composite signal from all timeframes"""
        if not any(self.momentum_data.values()):
            return MomentumSignal.NEUTRAL

        score = 0
        count = 0

        signal_scores = {
            MomentumSignal.STRONG_BUY: 2,
            MomentumSignal.BUY: 1,
            MomentumSignal.NEUTRAL: 0,
            MomentumSignal.SELL: -1,
            MomentumSignal.STRONG_SELL: -2
        }

        # Weight longer timeframes more
        weights = {tf: i + 1 for i, tf in enumerate(self.timeframes)}

        for tf in self.timeframes:
            if self.momentum_data[tf]:
                signal = self.momentum_data[tf][-1]
                weight = weights.get(tf, 1)
                score += signal_scores[signal] * weight
                count += weight

        if count == 0:
            return MomentumSignal.NEUTRAL

        avg_score = score / count

        if avg_score > 1.5:
            return MomentumSignal.STRONG_BUY
        elif avg_score > 0.5:
            return MomentumSignal.BUY
        elif avg_score < -1.5:
            return MomentumSignal.STRONG_SELL
        elif avg_score < -0.5:
            return MomentumSignal.SELL
        else:
            return MomentumSignal.NEUTRAL

    def get_summary(self) -> Dict:
        """Get multi-timeframe summary"""
        is_aligned, strength = self.get_alignment()

        summary = {
            "timeframes": {},
            "composite_signal": self.get_composite_signal().value,
            "is_aligned": is_aligned,
            "alignment_strength": strength.value
        }

        for tf in self.timeframes:
            if self.momentum_data[tf]:
                summary["timeframes"][tf] = self.momentum_data[tf][-1].value

        return summary

    def reset(self):
        """Reset all data"""
        self.momentum_data = {tf: [] for tf in self.timeframes}


class MomentumAnalyzer:
    """
    Comprehensive momentum analyzer.

    Combines multiple momentum indicators for trading signals.
    """

    def __init__(
        self,
        rsi_period: int = 14,
        macd_fast: int = 12,
        macd_slow: int = 26,
        macd_signal: int = 9,
        stoch_k: int = 14,
        stoch_d: int = 3
    ):
        """
        Initialize momentum analyzer.

        Args:
            rsi_period: RSI period
            macd_fast: MACD fast EMA period
            macd_slow: MACD slow EMA period
            macd_signal: MACD signal line period
            stoch_k: Stochastic %K period
            stoch_d: Stochastic %D period
        """
        self.rsi = RSICalculator(period=rsi_period)
        self.macd = MACDCalculator(
            fast_period=macd_fast,
            slow_period=macd_slow,
            signal_period=macd_signal
        )
        self.stochastic = StochasticCalculator(
            k_period=stoch_k,
            d_period=stoch_d
        )
        self.relative_strength = RelativeStrengthCalculator()
        self.multi_tf = MultiTimeframeMomentum()

    def update(
        self,
        close: float,
        high: Optional[float] = None,
        low: Optional[float] = None,
        benchmark: Optional[float] = None,
        timestamp: Optional[datetime] = None
    ) -> Dict:
        """
        Update all momentum indicators.

        Args:
            close: Close price
            high: High price (optional, uses close if not provided)
            low: Low price (optional, uses close if not provided)
            benchmark: Benchmark price for RS calculation
            timestamp: Optional timestamp

        Returns:
            Dict with all momentum readings
        """
        ts = timestamp or datetime.now()
        h = high if high is not None else close
        l = low if low is not None else close

        result = {
            "timestamp": ts.isoformat(),
            "indicators": {}
        }

        # RSI
        rsi_reading = self.rsi.update(close, ts)
        if rsi_reading:
            result["indicators"]["rsi"] = rsi_reading.to_dict()

        # MACD
        macd_reading = self.macd.update(close, ts)
        if macd_reading:
            result["indicators"]["macd"] = macd_reading.to_dict()

        # Stochastic
        stoch_reading = self.stochastic.update(h, l, close, ts)
        if stoch_reading:
            result["indicators"]["stochastic"] = stoch_reading.to_dict()

        # Relative Strength
        if benchmark is not None:
            rs_data = self.relative_strength.update(close, benchmark, ts)
            if rs_data:
                result["indicators"]["relative_strength"] = rs_data

        return result

    def get_composite_signal(self) -> MomentumSignal:
        """Get composite signal from all indicators"""
        signals = []
        weights = []

        # RSI signal
        if self.rsi.history:
            signals.append(self.rsi.history[-1].signal)
            weights.append(1.0)

        # MACD signal
        if self.macd.history:
            signals.append(self.macd.history[-1].signal)
            weights.append(1.5)  # MACD weighted higher

        # Stochastic signal
        if self.stochastic.history:
            signals.append(self.stochastic.history[-1].signal)
            weights.append(1.0)

        if not signals:
            return MomentumSignal.NEUTRAL

        signal_scores = {
            MomentumSignal.STRONG_BUY: 2,
            MomentumSignal.BUY: 1,
            MomentumSignal.NEUTRAL: 0,
            MomentumSignal.SELL: -1,
            MomentumSignal.STRONG_SELL: -2
        }

        total_score = sum(
            signal_scores[s] * w for s, w in zip(signals, weights)
        )
        total_weight = sum(weights)
        avg_score = total_score / total_weight

        if avg_score > 1.3:
            return MomentumSignal.STRONG_BUY
        elif avg_score > 0.5:
            return MomentumSignal.BUY
        elif avg_score < -1.3:
            return MomentumSignal.STRONG_SELL
        elif avg_score < -0.5:
            return MomentumSignal.SELL
        else:
            return MomentumSignal.NEUTRAL

    def get_momentum_strength(self) -> MomentumStrength:
        """Assess overall momentum strength"""
        if not self.rsi.history and not self.macd.history:
            return MomentumStrength.NONE

        indicators_aligned = 0
        total_indicators = 0

        signal = self.get_composite_signal()
        is_bullish = signal in [MomentumSignal.BUY, MomentumSignal.STRONG_BUY]
        is_bearish = signal in [MomentumSignal.SELL, MomentumSignal.STRONG_SELL]

        # Check RSI
        if self.rsi.history:
            total_indicators += 1
            rsi_signal = self.rsi.history[-1].signal
            if (is_bullish and rsi_signal in [MomentumSignal.BUY, MomentumSignal.STRONG_BUY]) or \
               (is_bearish and rsi_signal in [MomentumSignal.SELL, MomentumSignal.STRONG_SELL]):
                indicators_aligned += 1

        # Check MACD
        if self.macd.history:
            total_indicators += 1
            macd_signal = self.macd.history[-1].signal
            if (is_bullish and macd_signal in [MomentumSignal.BUY, MomentumSignal.STRONG_BUY]) or \
               (is_bearish and macd_signal in [MomentumSignal.SELL, MomentumSignal.STRONG_SELL]):
                indicators_aligned += 1

        # Check Stochastic
        if self.stochastic.history:
            total_indicators += 1
            stoch_signal = self.stochastic.history[-1].signal
            if (is_bullish and stoch_signal in [MomentumSignal.BUY, MomentumSignal.STRONG_BUY]) or \
               (is_bearish and stoch_signal in [MomentumSignal.SELL, MomentumSignal.STRONG_SELL]):
                indicators_aligned += 1

        if total_indicators == 0:
            return MomentumStrength.NONE

        alignment_ratio = indicators_aligned / total_indicators

        if alignment_ratio >= 1.0:
            return MomentumStrength.VERY_STRONG
        elif alignment_ratio >= 0.66:
            return MomentumStrength.STRONG
        elif alignment_ratio >= 0.33:
            return MomentumStrength.MODERATE
        else:
            return MomentumStrength.WEAK

    def get_summary(self) -> Dict:
        """Get comprehensive momentum summary"""
        summary = {
            "timestamp": datetime.now().isoformat(),
            "composite_signal": self.get_composite_signal().value,
            "momentum_strength": self.get_momentum_strength().value,
            "indicators": {}
        }

        if self.rsi.history:
            latest = self.rsi.history[-1]
            summary["indicators"]["rsi"] = {
                "value": round(latest.value, 2),
                "signal": latest.signal.value,
                "overbought": latest.is_overbought,
                "oversold": latest.is_oversold
            }

        if self.macd.history:
            latest = self.macd.history[-1]
            summary["indicators"]["macd"] = {
                "macd_line": round(latest.macd_line, 4),
                "signal_line": round(latest.signal_line, 4),
                "histogram": round(latest.histogram, 4),
                "signal": latest.signal.value
            }

        if self.stochastic.history:
            latest = self.stochastic.history[-1]
            summary["indicators"]["stochastic"] = {
                "k": round(latest.k_value, 2),
                "d": round(latest.d_value, 2),
                "signal": latest.signal.value
            }

        if self.relative_strength.rs_history:
            summary["indicators"]["relative_strength"] = {
                "rs_rating": self.relative_strength.get_rs_rating(),
                "is_outperforming": self.relative_strength.rs_history[-1].get("is_outperforming", False)
            }

        return summary

    def reset(self):
        """Reset all calculators"""
        self.rsi.reset()
        self.macd.reset()
        self.stochastic.reset()
        self.relative_strength.reset()
        self.multi_tf.reset()
