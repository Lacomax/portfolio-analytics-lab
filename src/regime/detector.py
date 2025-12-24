"""
Market Regime Detector
======================
Identifies market conditions to optimize trading strategy selection.

Detects:
- Trend direction and strength
- Volatility levels
- Range-bound vs trending markets
- Breakout potential (squeeze detection)
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd


class MarketRegime(Enum):
    """Primary market regime classification"""
    STRONG_UPTREND = "strong_uptrend"
    UPTREND = "uptrend"
    SIDEWAYS = "sideways"
    DOWNTREND = "downtrend"
    STRONG_DOWNTREND = "strong_downtrend"
    SQUEEZE = "squeeze"  # Low volatility, breakout imminent


class TrendDirection(Enum):
    """Trend direction"""
    UP = 1
    NEUTRAL = 0
    DOWN = -1


class VolatilityLevel(Enum):
    """Volatility classification"""
    VERY_LOW = "very_low"
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    EXTREME = "extreme"


@dataclass
class RegimeState:
    """Current regime state with all metrics"""
    regime: MarketRegime
    trend_direction: TrendDirection
    trend_strength: float  # 0-100 (ADX-based)
    volatility_level: VolatilityLevel
    volatility_percentile: float  # 0-100

    # Price position relative to key levels
    price_vs_sma20: float  # % above/below
    price_vs_sma50: float
    price_vs_sma200: float

    # Bollinger metrics
    bb_width_percentile: float  # 0-100, low = squeeze
    bb_position: float  # 0-1 within bands

    # Volume analysis
    volume_trend: float  # Ratio of recent to average

    # Breakout potential
    squeeze_active: bool
    squeeze_bars: int  # How many bars in squeeze

    # Momentum
    momentum_score: float  # -100 to 100

    # Confidence in regime detection
    confidence: float  # 0-1

    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        return {
            "regime": self.regime.value,
            "trend_direction": self.trend_direction.name,
            "trend_strength": round(self.trend_strength, 1),
            "volatility": self.volatility_level.value,
            "volatility_percentile": round(self.volatility_percentile, 1),
            "price_vs_sma20": round(self.price_vs_sma20, 2),
            "price_vs_sma50": round(self.price_vs_sma50, 2),
            "price_vs_sma200": round(self.price_vs_sma200, 2),
            "bb_width_percentile": round(self.bb_width_percentile, 1),
            "bb_position": round(self.bb_position, 2),
            "volume_trend": round(self.volume_trend, 2),
            "squeeze_active": self.squeeze_active,
            "squeeze_bars": self.squeeze_bars,
            "momentum_score": round(self.momentum_score, 1),
            "confidence": round(self.confidence, 2),
            "timestamp": self.timestamp.isoformat()
        }

    @property
    def is_trending(self) -> bool:
        """Check if market is trending"""
        return self.regime in [
            MarketRegime.STRONG_UPTREND,
            MarketRegime.UPTREND,
            MarketRegime.DOWNTREND,
            MarketRegime.STRONG_DOWNTREND
        ]

    @property
    def is_bullish(self) -> bool:
        """Check if regime is bullish"""
        return self.regime in [MarketRegime.STRONG_UPTREND, MarketRegime.UPTREND]

    @property
    def is_bearish(self) -> bool:
        """Check if regime is bearish"""
        return self.regime in [MarketRegime.STRONG_DOWNTREND, MarketRegime.DOWNTREND]

    def strategy_recommendation(self) -> str:
        """Get recommended strategy type for current regime"""
        if self.regime == MarketRegime.STRONG_UPTREND:
            return "trend_following_aggressive"
        elif self.regime == MarketRegime.UPTREND:
            return "trend_following"
        elif self.regime == MarketRegime.SIDEWAYS:
            return "mean_reversion"
        elif self.regime == MarketRegime.DOWNTREND:
            return "trend_following_short"
        elif self.regime == MarketRegime.STRONG_DOWNTREND:
            return "trend_following_short_aggressive"
        elif self.regime == MarketRegime.SQUEEZE:
            return "breakout"
        return "neutral"


@dataclass
class RegimeChange:
    """Records a regime change event"""
    timestamp: datetime
    from_regime: MarketRegime
    to_regime: MarketRegime
    from_state: RegimeState
    to_state: RegimeState

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "from_regime": self.from_regime.value,
            "to_regime": self.to_regime.value,
            "direction": self._change_direction()
        }

    def _change_direction(self) -> str:
        """Describe the change direction"""
        bullish = [MarketRegime.UPTREND, MarketRegime.STRONG_UPTREND]
        bearish = [MarketRegime.DOWNTREND, MarketRegime.STRONG_DOWNTREND]

        if self.to_regime in bullish and self.from_regime not in bullish:
            return "bullish_shift"
        elif self.to_regime in bearish and self.from_regime not in bearish:
            return "bearish_shift"
        elif self.to_regime == MarketRegime.SQUEEZE:
            return "entering_squeeze"
        elif self.from_regime == MarketRegime.SQUEEZE:
            return "breakout_potential"
        return "neutral_shift"


class RegimeDetector:
    """
    Detects market regime using multiple technical indicators.

    Uses:
    - ADX for trend strength
    - Moving average alignment for trend direction
    - ATR/Bollinger for volatility
    - Volume analysis for confirmation
    """

    def __init__(
        self,
        adx_period: int = 14,
        atr_period: int = 14,
        sma_periods: Tuple[int, int, int] = (20, 50, 200),
        bb_period: int = 20,
        bb_std: float = 2.0,
        squeeze_threshold: float = 20,  # BB width percentile for squeeze
        trend_adx_threshold: float = 25,  # ADX above this = trending
        strong_trend_adx_threshold: float = 40,
        lookback_period: int = 100  # For percentile calculations
    ):
        self.adx_period = adx_period
        self.atr_period = atr_period
        self.sma_periods = sma_periods
        self.bb_period = bb_period
        self.bb_std = bb_std
        self.squeeze_threshold = squeeze_threshold
        self.trend_adx_threshold = trend_adx_threshold
        self.strong_trend_adx_threshold = strong_trend_adx_threshold
        self.lookback_period = lookback_period

        # State tracking
        self.current_state: Optional[RegimeState] = None
        self.state_history: List[RegimeState] = []
        self.regime_changes: List[RegimeChange] = []
        self.squeeze_start_idx: Optional[int] = None

    def detect(self, df: pd.DataFrame) -> RegimeState:
        """
        Detect current market regime from OHLCV data.

        Args:
            df: DataFrame with columns: open, high, low, close, volume

        Returns:
            RegimeState with current regime classification
        """
        if len(df) < self.lookback_period:
            return self._create_neutral_state()

        # Calculate all indicators
        close = df['close'].values
        high = df['high'].values
        low = df['low'].values
        volume = df['volume'].values

        # Trend strength (ADX)
        adx = self._calculate_adx(high, low, close)
        trend_strength = adx[-1] if len(adx) > 0 and not np.isnan(adx[-1]) else 0

        # Moving averages
        sma20 = self._sma(close, self.sma_periods[0])
        sma50 = self._sma(close, self.sma_periods[1])
        sma200 = self._sma(close, self.sma_periods[2])

        current_price = close[-1]
        price_vs_sma20 = ((current_price / sma20[-1]) - 1) * 100 if sma20[-1] > 0 else 0
        price_vs_sma50 = ((current_price / sma50[-1]) - 1) * 100 if sma50[-1] > 0 else 0
        price_vs_sma200 = ((current_price / sma200[-1]) - 1) * 100 if not np.isnan(sma200[-1]) and sma200[-1] > 0 else 0

        # Trend direction from MA alignment
        trend_direction = self._determine_trend_direction(
            current_price, sma20[-1], sma50[-1], sma200[-1]
        )

        # Volatility (ATR-based)
        atr = self._calculate_atr(high, low, close)
        volatility_pct = (atr[-1] / current_price) * 100 if current_price > 0 else 0

        # Calculate volatility percentile over lookback
        atr_history = atr[-self.lookback_period:]
        valid_atr = atr_history[~np.isnan(atr_history)]
        if len(valid_atr) > 0:
            volatility_percentile = (np.sum(valid_atr < atr[-1]) / len(valid_atr)) * 100
        else:
            volatility_percentile = 50

        volatility_level = self._classify_volatility(volatility_percentile)

        # Bollinger Bands
        bb_upper, bb_middle, bb_lower = self._bollinger_bands(close)
        bb_width = bb_upper - bb_lower
        bb_width_pct = (bb_width / bb_middle) * 100

        # BB width percentile
        bb_width_history = bb_width_pct[-self.lookback_period:]
        valid_bb = bb_width_history[~np.isnan(bb_width_history)]
        if len(valid_bb) > 0:
            bb_width_percentile = (np.sum(valid_bb < bb_width_pct[-1]) / len(valid_bb)) * 100
        else:
            bb_width_percentile = 50

        # Position within Bollinger Bands (0 = lower, 1 = upper)
        bb_range = bb_upper[-1] - bb_lower[-1]
        if bb_range > 0:
            bb_position = (current_price - bb_lower[-1]) / bb_range
            bb_position = max(0, min(1, bb_position))
        else:
            bb_position = 0.5

        # Volume trend
        avg_volume = np.mean(volume[-20:])
        recent_volume = np.mean(volume[-5:])
        volume_trend = recent_volume / avg_volume if avg_volume > 0 else 1.0

        # Squeeze detection
        squeeze_active = bb_width_percentile < self.squeeze_threshold

        if squeeze_active:
            if self.squeeze_start_idx is None:
                self.squeeze_start_idx = len(df)
            squeeze_bars = len(df) - self.squeeze_start_idx
        else:
            self.squeeze_start_idx = None
            squeeze_bars = 0

        # Momentum score
        momentum_score = self._calculate_momentum_score(close, sma20, sma50)

        # Determine regime
        regime = self._classify_regime(
            trend_direction,
            trend_strength,
            squeeze_active,
            volatility_percentile
        )

        # Calculate confidence
        confidence = self._calculate_confidence(
            trend_strength,
            volatility_percentile,
            volume_trend
        )

        state = RegimeState(
            regime=regime,
            trend_direction=trend_direction,
            trend_strength=trend_strength,
            volatility_level=volatility_level,
            volatility_percentile=volatility_percentile,
            price_vs_sma20=price_vs_sma20,
            price_vs_sma50=price_vs_sma50,
            price_vs_sma200=price_vs_sma200,
            bb_width_percentile=bb_width_percentile,
            bb_position=bb_position,
            volume_trend=volume_trend,
            squeeze_active=squeeze_active,
            squeeze_bars=squeeze_bars,
            momentum_score=momentum_score,
            confidence=confidence
        )

        # Check for regime change
        if self.current_state is not None and self.current_state.regime != regime:
            change = RegimeChange(
                timestamp=datetime.now(),
                from_regime=self.current_state.regime,
                to_regime=regime,
                from_state=self.current_state,
                to_state=state
            )
            self.regime_changes.append(change)

        self.current_state = state
        self.state_history.append(state)

        return state

    def _create_neutral_state(self) -> RegimeState:
        """Create neutral state for insufficient data"""
        return RegimeState(
            regime=MarketRegime.SIDEWAYS,
            trend_direction=TrendDirection.NEUTRAL,
            trend_strength=0,
            volatility_level=VolatilityLevel.NORMAL,
            volatility_percentile=50,
            price_vs_sma20=0,
            price_vs_sma50=0,
            price_vs_sma200=0,
            bb_width_percentile=50,
            bb_position=0.5,
            volume_trend=1.0,
            squeeze_active=False,
            squeeze_bars=0,
            momentum_score=0,
            confidence=0
        )

    def _sma(self, data: np.ndarray, period: int) -> np.ndarray:
        """Simple Moving Average"""
        result = np.full_like(data, np.nan, dtype=float)
        for i in range(period - 1, len(data)):
            result[i] = np.mean(data[i - period + 1:i + 1])
        return result

    def _ema(self, data: np.ndarray, period: int) -> np.ndarray:
        """Exponential Moving Average"""
        result = np.zeros_like(data, dtype=float)
        multiplier = 2 / (period + 1)
        result[0] = data[0]
        for i in range(1, len(data)):
            result[i] = (data[i] * multiplier) + (result[i-1] * (1 - multiplier))
        return result

    def _calculate_atr(self, high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
        """Average True Range"""
        tr = np.zeros(len(high))
        tr[0] = high[0] - low[0]

        for i in range(1, len(high)):
            hl = high[i] - low[i]
            hc = abs(high[i] - close[i-1])
            lc = abs(low[i] - close[i-1])
            tr[i] = max(hl, hc, lc)

        atr = self._ema(tr, self.atr_period)
        return atr

    def _calculate_adx(self, high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
        """Average Directional Index"""
        period = self.adx_period
        n = len(close)

        if n < period * 2:
            return np.full(n, np.nan)

        # Calculate +DM and -DM
        plus_dm = np.zeros(n)
        minus_dm = np.zeros(n)

        for i in range(1, n):
            up_move = high[i] - high[i-1]
            down_move = low[i-1] - low[i]

            if up_move > down_move and up_move > 0:
                plus_dm[i] = up_move
            if down_move > up_move and down_move > 0:
                minus_dm[i] = down_move

        # Calculate ATR
        atr = self._calculate_atr(high, low, close)

        # Smooth +DM and -DM
        plus_dm_smooth = self._ema(plus_dm, period)
        minus_dm_smooth = self._ema(minus_dm, period)

        # Calculate +DI and -DI
        plus_di = np.zeros(n)
        minus_di = np.zeros(n)

        for i in range(n):
            if atr[i] > 0:
                plus_di[i] = (plus_dm_smooth[i] / atr[i]) * 100
                minus_di[i] = (minus_dm_smooth[i] / atr[i]) * 100

        # Calculate DX
        dx = np.zeros(n)
        for i in range(n):
            di_sum = plus_di[i] + minus_di[i]
            if di_sum > 0:
                dx[i] = (abs(plus_di[i] - minus_di[i]) / di_sum) * 100

        # Calculate ADX (smoothed DX)
        adx = self._ema(dx, period)

        return adx

    def _bollinger_bands(self, close: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Bollinger Bands"""
        middle = self._sma(close, self.bb_period)

        std = np.full_like(close, np.nan, dtype=float)
        for i in range(self.bb_period - 1, len(close)):
            std[i] = np.std(close[i - self.bb_period + 1:i + 1])

        upper = middle + (std * self.bb_std)
        lower = middle - (std * self.bb_std)

        return upper, middle, lower

    def _determine_trend_direction(
        self,
        price: float,
        sma20: float,
        sma50: float,
        sma200: float
    ) -> TrendDirection:
        """Determine trend direction from MA alignment"""
        # Count bullish alignments
        bullish_signals = 0
        bearish_signals = 0

        if price > sma20:
            bullish_signals += 1
        else:
            bearish_signals += 1

        if price > sma50:
            bullish_signals += 1
        else:
            bearish_signals += 1

        if not np.isnan(sma200):
            if price > sma200:
                bullish_signals += 1
            else:
                bearish_signals += 1

        if sma20 > sma50:
            bullish_signals += 1
        else:
            bearish_signals += 1

        if bullish_signals >= 3:
            return TrendDirection.UP
        elif bearish_signals >= 3:
            return TrendDirection.DOWN
        return TrendDirection.NEUTRAL

    def _classify_volatility(self, percentile: float) -> VolatilityLevel:
        """Classify volatility level from percentile"""
        if percentile < 10:
            return VolatilityLevel.VERY_LOW
        elif percentile < 30:
            return VolatilityLevel.LOW
        elif percentile < 70:
            return VolatilityLevel.NORMAL
        elif percentile < 90:
            return VolatilityLevel.HIGH
        return VolatilityLevel.EXTREME

    def _classify_regime(
        self,
        trend_direction: TrendDirection,
        trend_strength: float,
        squeeze_active: bool,
        volatility_percentile: float
    ) -> MarketRegime:
        """Classify market regime"""

        # Squeeze takes priority if volatility is very low
        if squeeze_active and volatility_percentile < 15:
            return MarketRegime.SQUEEZE

        # Strong trends
        if trend_strength >= self.strong_trend_adx_threshold:
            if trend_direction == TrendDirection.UP:
                return MarketRegime.STRONG_UPTREND
            elif trend_direction == TrendDirection.DOWN:
                return MarketRegime.STRONG_DOWNTREND

        # Normal trends
        if trend_strength >= self.trend_adx_threshold:
            if trend_direction == TrendDirection.UP:
                return MarketRegime.UPTREND
            elif trend_direction == TrendDirection.DOWN:
                return MarketRegime.DOWNTREND

        return MarketRegime.SIDEWAYS

    def _calculate_momentum_score(
        self,
        close: np.ndarray,
        sma20: np.ndarray,
        sma50: np.ndarray
    ) -> float:
        """Calculate momentum score from -100 to 100"""
        score = 0

        # Price vs SMA20 (max 30 points)
        if sma20[-1] > 0:
            pct_diff = ((close[-1] / sma20[-1]) - 1) * 100
            score += max(-30, min(30, pct_diff * 10))

        # Price vs SMA50 (max 30 points)
        if sma50[-1] > 0:
            pct_diff = ((close[-1] / sma50[-1]) - 1) * 100
            score += max(-30, min(30, pct_diff * 5))

        # SMA20 vs SMA50 alignment (max 20 points)
        if sma50[-1] > 0:
            if sma20[-1] > sma50[-1]:
                score += 20
            elif sma20[-1] < sma50[-1]:
                score -= 20

        # Price momentum (5-bar vs 20-bar) (max 20 points)
        if len(close) >= 20:
            short_change = (close[-1] / close[-5] - 1) * 100 if close[-5] > 0 else 0
            long_change = (close[-1] / close[-20] - 1) * 100 if close[-20] > 0 else 0

            # Short-term acceleration
            if short_change > long_change / 4:
                score += min(20, short_change * 5)
            else:
                score -= min(20, abs(short_change) * 5)

        return max(-100, min(100, score))

    def _calculate_confidence(
        self,
        trend_strength: float,
        volatility_percentile: float,
        volume_trend: float
    ) -> float:
        """Calculate confidence in regime detection (0-1)"""
        confidence = 0.5  # Base

        # Higher ADX = more confident in trend
        if trend_strength > 30:
            confidence += 0.2
        elif trend_strength > 20:
            confidence += 0.1

        # Extreme volatility reduces confidence
        if volatility_percentile > 90 or volatility_percentile < 10:
            confidence -= 0.1

        # Volume confirmation
        if 0.8 <= volume_trend <= 1.5:
            confidence += 0.1
        elif volume_trend > 2.0:
            confidence += 0.05  # High volume = significant move

        return max(0, min(1, confidence))

    def get_regime_history(self, last_n: int = 10) -> List[Dict]:
        """Get recent regime states"""
        return [s.to_dict() for s in self.state_history[-last_n:]]

    def get_regime_changes(self, last_n: int = 5) -> List[Dict]:
        """Get recent regime changes"""
        return [c.to_dict() for c in self.regime_changes[-last_n:]]

    def regime_duration(self) -> int:
        """How many observations since last regime change"""
        if not self.regime_changes:
            return len(self.state_history)
        return len(self.state_history) - len(self.regime_changes)

    def reset(self):
        """Reset detector state"""
        self.current_state = None
        self.state_history = []
        self.regime_changes = []
        self.squeeze_start_idx = None

    def analyze_multiple(self, symbols_data: Dict[str, pd.DataFrame]) -> Dict[str, RegimeState]:
        """
        Analyze multiple symbols and return their regimes.

        Args:
            symbols_data: Dict mapping symbol to DataFrame

        Returns:
            Dict mapping symbol to RegimeState
        """
        results = {}
        for symbol, df in symbols_data.items():
            # Create fresh detector for each symbol to avoid state mixing
            detector = RegimeDetector(
                adx_period=self.adx_period,
                atr_period=self.atr_period,
                sma_periods=self.sma_periods,
                bb_period=self.bb_period,
                bb_std=self.bb_std,
                squeeze_threshold=self.squeeze_threshold,
                trend_adx_threshold=self.trend_adx_threshold,
                strong_trend_adx_threshold=self.strong_trend_adx_threshold,
                lookback_period=self.lookback_period
            )
            results[symbol] = detector.detect(df)
        return results

    def market_breadth(self, regimes: Dict[str, RegimeState]) -> Dict:
        """
        Calculate market breadth from multiple regime states.

        Args:
            regimes: Dict mapping symbol to RegimeState

        Returns:
            Dict with breadth statistics
        """
        if not regimes:
            return {"total": 0}

        bullish = sum(1 for r in regimes.values() if r.is_bullish)
        bearish = sum(1 for r in regimes.values() if r.is_bearish)
        trending = sum(1 for r in regimes.values() if r.is_trending)
        squeeze = sum(1 for r in regimes.values() if r.regime == MarketRegime.SQUEEZE)

        total = len(regimes)
        avg_momentum = np.mean([r.momentum_score for r in regimes.values()])
        avg_volatility = np.mean([r.volatility_percentile for r in regimes.values()])

        return {
            "total": total,
            "bullish": bullish,
            "bearish": bearish,
            "neutral": total - bullish - bearish,
            "trending": trending,
            "sideways": total - trending,
            "squeeze": squeeze,
            "bullish_pct": round(bullish / total * 100, 1),
            "bearish_pct": round(bearish / total * 100, 1),
            "trending_pct": round(trending / total * 100, 1),
            "avg_momentum": round(avg_momentum, 1),
            "avg_volatility_percentile": round(avg_volatility, 1),
            "market_bias": "bullish" if bullish > bearish else "bearish" if bearish > bullish else "neutral"
        }
