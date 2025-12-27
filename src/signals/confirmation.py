#!/usr/bin/env python3
"""
Signal Confirmation System
==========================
Confirms trading signals using multiple independent factors.
"""

import logging
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

logger = logging.getLogger(__name__)


class ConfirmationStrength(Enum):
    """Signal confirmation strength."""
    VERY_WEAK = "very_weak"  # 0-20%
    WEAK = "weak"  # 20-40%
    MODERATE = "moderate"  # 40-60%
    STRONG = "strong"  # 60-80%
    VERY_STRONG = "very_strong"  # 80-100%


class ConfirmationFactor(Enum):
    """Types of confirmation factors."""
    TREND = "trend"
    MOMENTUM = "momentum"
    VOLUME = "volume"
    VOLATILITY = "volatility"
    SUPPORT_RESISTANCE = "support_resistance"
    TIMEFRAME = "timeframe"
    MARKET_REGIME = "market_regime"
    SEASONALITY = "seasonality"


@dataclass
class FactorResult:
    """Result of a single confirmation factor."""
    factor: ConfirmationFactor
    confirms: bool
    score: float  # 0-100
    weight: float
    details: str


@dataclass
class ConfirmationResult:
    """Overall confirmation result."""
    symbol: str
    direction: str
    overall_score: float
    strength: ConfirmationStrength
    factors: List[FactorResult]
    confirmed: bool
    action: str
    confidence: float
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def confirming_factors(self) -> int:
        """Count of confirming factors."""
        return sum(1 for f in self.factors if f.confirms)

    @property
    def total_factors(self) -> int:
        """Total number of factors checked."""
        return len(self.factors)


class SignalConfirmation:
    """
    Confirms trading signals using multiple factors.

    Factors checked:
    - Trend alignment (higher timeframe trend)
    - Momentum (RSI, MACD alignment)
    - Volume (above average, confirming direction)
    - Volatility (appropriate for strategy)
    - Support/Resistance (near key levels)
    - Multiple timeframes (alignment)
    - Market regime (favorable conditions)
    - Seasonality (historical patterns)
    """

    DEFAULT_WEIGHTS = {
        ConfirmationFactor.TREND: 0.20,
        ConfirmationFactor.MOMENTUM: 0.15,
        ConfirmationFactor.VOLUME: 0.15,
        ConfirmationFactor.VOLATILITY: 0.10,
        ConfirmationFactor.SUPPORT_RESISTANCE: 0.15,
        ConfirmationFactor.TIMEFRAME: 0.10,
        ConfirmationFactor.MARKET_REGIME: 0.10,
        ConfirmationFactor.SEASONALITY: 0.05,
    }

    def __init__(
        self,
        weights: Optional[Dict[ConfirmationFactor, float]] = None,
        min_confirmation_score: float = 60.0,
        min_factors_required: int = 4
    ):
        """
        Initialize the confirmation system.

        Args:
            weights: Custom factor weights
            min_confirmation_score: Minimum score to confirm (0-100)
            min_factors_required: Minimum number of confirming factors
        """
        self.weights = weights or self.DEFAULT_WEIGHTS
        self.min_confirmation_score = min_confirmation_score
        self.min_factors_required = min_factors_required

    def check_trend(
        self,
        direction: str,
        price: float,
        ema_20: float,
        ema_50: float,
        ema_200: float
    ) -> FactorResult:
        """Check trend confirmation."""
        is_long = direction.lower() in ['long', 'buy']

        # Count EMA alignment
        alignments = 0
        if is_long:
            if price > ema_20:
                alignments += 1
            if ema_20 > ema_50:
                alignments += 1
            if ema_50 > ema_200:
                alignments += 1
        else:
            if price < ema_20:
                alignments += 1
            if ema_20 < ema_50:
                alignments += 1
            if ema_50 < ema_200:
                alignments += 1

        score = alignments / 3 * 100
        confirms = score >= 66  # At least 2 of 3 alignments

        return FactorResult(
            factor=ConfirmationFactor.TREND,
            confirms=confirms,
            score=score,
            weight=self.weights[ConfirmationFactor.TREND],
            details=f"EMA alignment: {alignments}/3"
        )

    def check_momentum(
        self,
        direction: str,
        rsi: float,
        macd: float,
        macd_signal: float
    ) -> FactorResult:
        """Check momentum confirmation."""
        is_long = direction.lower() in ['long', 'buy']
        score = 50  # Neutral base

        # RSI check
        if is_long:
            if 40 < rsi < 70:
                score += 25  # Good RSI for longs
            elif rsi < 30:
                score += 35  # Oversold, good entry
            elif rsi > 70:
                score -= 20  # Overbought, risky
        else:
            if 30 < rsi < 60:
                score += 25
            elif rsi > 70:
                score += 35  # Overbought, good short entry
            elif rsi < 30:
                score -= 20  # Oversold, risky short

        # MACD check
        if is_long:
            if macd > macd_signal:
                score += 25  # Bullish crossover
        else:
            if macd < macd_signal:
                score += 25  # Bearish crossover

        score = max(0, min(100, score))
        confirms = score >= 60

        return FactorResult(
            factor=ConfirmationFactor.MOMENTUM,
            confirms=confirms,
            score=score,
            weight=self.weights[ConfirmationFactor.MOMENTUM],
            details=f"RSI: {rsi:.1f}, MACD: {'above' if macd > macd_signal else 'below'} signal"
        )

    def check_volume(
        self,
        current_volume: float,
        average_volume: float,
        price_change_pct: float
    ) -> FactorResult:
        """Check volume confirmation."""
        volume_ratio = current_volume / average_volume if average_volume > 0 else 1.0

        # Volume should confirm price movement
        volume_confirms_move = (
            (price_change_pct > 0 and volume_ratio > 1.2) or
            (price_change_pct < 0 and volume_ratio > 1.2)
        )

        if volume_ratio > 2.0:
            score = 100
        elif volume_ratio > 1.5:
            score = 80
        elif volume_ratio > 1.2:
            score = 60
        elif volume_ratio > 0.8:
            score = 40
        else:
            score = 20  # Low volume - caution

        confirms = volume_confirms_move and score >= 50

        return FactorResult(
            factor=ConfirmationFactor.VOLUME,
            confirms=confirms,
            score=score,
            weight=self.weights[ConfirmationFactor.VOLUME],
            details=f"Volume ratio: {volume_ratio:.2f}x average"
        )

    def check_volatility(
        self,
        current_atr_pct: float,
        normal_atr_pct: float = 2.0
    ) -> FactorResult:
        """Check volatility conditions."""
        vol_ratio = current_atr_pct / normal_atr_pct

        if 0.5 <= vol_ratio <= 1.5:
            score = 100  # Normal volatility
            confirms = True
            details = "Normal volatility"
        elif 1.5 < vol_ratio <= 2.0:
            score = 70  # Elevated but manageable
            confirms = True
            details = "Elevated volatility - reduce size"
        elif vol_ratio > 2.0:
            score = 40  # Too volatile
            confirms = False
            details = "High volatility - caution"
        else:
            score = 60  # Low volatility
            confirms = True
            details = "Low volatility - expect breakout"

        return FactorResult(
            factor=ConfirmationFactor.VOLATILITY,
            confirms=confirms,
            score=score,
            weight=self.weights[ConfirmationFactor.VOLATILITY],
            details=f"ATR: {current_atr_pct:.2f}% ({details})"
        )

    def check_levels(
        self,
        direction: str,
        price: float,
        nearest_support: float,
        nearest_resistance: float
    ) -> FactorResult:
        """Check support/resistance confirmation."""
        is_long = direction.lower() in ['long', 'buy']

        # Calculate distances
        dist_to_support = abs(price - nearest_support) / price * 100
        dist_to_resistance = abs(nearest_resistance - price) / price * 100

        if is_long:
            # For longs, want to be near support, far from resistance
            if dist_to_support < 1.0:
                score = 90  # Very close to support - good
            elif dist_to_support < 2.0:
                score = 70
            elif dist_to_resistance < 1.0:
                score = 30  # Near resistance - bad for longs
            else:
                score = 50
        else:
            # For shorts, want to be near resistance, far from support
            if dist_to_resistance < 1.0:
                score = 90  # Very close to resistance - good for shorts
            elif dist_to_resistance < 2.0:
                score = 70
            elif dist_to_support < 1.0:
                score = 30  # Near support - bad for shorts
            else:
                score = 50

        confirms = score >= 60

        return FactorResult(
            factor=ConfirmationFactor.SUPPORT_RESISTANCE,
            confirms=confirms,
            score=score,
            weight=self.weights[ConfirmationFactor.SUPPORT_RESISTANCE],
            details=f"Distance to S/R: support {dist_to_support:.1f}%, resistance {dist_to_resistance:.1f}%"
        )

    def check_timeframe_alignment(
        self,
        direction: str,
        tf_5m: str,
        tf_15m: str,
        tf_1h: str,
        tf_daily: str
    ) -> FactorResult:
        """Check multi-timeframe alignment."""
        is_long = direction.lower() in ['long', 'buy']
        target = 'bullish' if is_long else 'bearish'

        timeframes = [tf_5m, tf_15m, tf_1h, tf_daily]
        weights = [0.1, 0.2, 0.3, 0.4]  # Higher weight for longer timeframes

        aligned_score = sum(
            w * 100 for tf, w in zip(timeframes, weights)
            if tf.lower() == target
        )

        confirms = aligned_score >= 60  # At least 60% weighted alignment

        return FactorResult(
            factor=ConfirmationFactor.TIMEFRAME,
            confirms=confirms,
            score=aligned_score,
            weight=self.weights[ConfirmationFactor.TIMEFRAME],
            details=f"Timeframe alignment: {sum(1 for tf in timeframes if tf.lower() == target)}/4"
        )

    def check_market_regime(
        self,
        direction: str,
        regime: str,
        regime_strength: float
    ) -> FactorResult:
        """Check market regime confirmation."""
        is_long = direction.lower() in ['long', 'buy']

        # Regime compatibility
        favorable_regimes = {
            'long': ['bullish', 'strong_bullish'],
            'short': ['bearish', 'strong_bearish']
        }

        trade_type = 'long' if is_long else 'short'
        is_favorable = regime.lower() in favorable_regimes.get(trade_type, [])

        if is_favorable:
            score = 70 + (regime_strength * 30)
        elif regime.lower() == 'sideways':
            score = 40  # Neutral
        else:
            score = 20  # Counter-trend

        confirms = score >= 50

        return FactorResult(
            factor=ConfirmationFactor.MARKET_REGIME,
            confirms=confirms,
            score=score,
            weight=self.weights[ConfirmationFactor.MARKET_REGIME],
            details=f"Regime: {regime} (strength: {regime_strength:.2f})"
        )

    def confirm_signal(
        self,
        symbol: str,
        direction: str,
        factors: List[FactorResult]
    ) -> ConfirmationResult:
        """
        Confirm a trading signal based on multiple factors.

        Args:
            symbol: Trading symbol
            direction: 'long' or 'short'
            factors: List of factor results

        Returns:
            ConfirmationResult with overall assessment
        """
        # Calculate weighted score
        total_weight = sum(f.weight for f in factors)
        weighted_score = sum(
            f.score * f.weight for f in factors
        ) / total_weight if total_weight > 0 else 0

        # Count confirming factors
        confirming = sum(1 for f in factors if f.confirms)

        # Determine strength
        if weighted_score >= 80:
            strength = ConfirmationStrength.VERY_STRONG
        elif weighted_score >= 60:
            strength = ConfirmationStrength.STRONG
        elif weighted_score >= 40:
            strength = ConfirmationStrength.MODERATE
        elif weighted_score >= 20:
            strength = ConfirmationStrength.WEAK
        else:
            strength = ConfirmationStrength.VERY_WEAK

        # Determine if confirmed
        confirmed = (
            weighted_score >= self.min_confirmation_score and
            confirming >= self.min_factors_required
        )

        # Determine action
        if confirmed:
            if strength in [ConfirmationStrength.VERY_STRONG, ConfirmationStrength.STRONG]:
                action = "PROCEED - Full position"
            else:
                action = "PROCEED - Reduced position"
        else:
            if confirming >= self.min_factors_required - 1:
                action = "WAIT - Near confirmation"
            else:
                action = "SKIP - Insufficient confirmation"

        # Calculate confidence
        confidence = min(1.0, confirming / max(self.min_factors_required, 1)) * (weighted_score / 100)

        return ConfirmationResult(
            symbol=symbol,
            direction=direction,
            overall_score=weighted_score,
            strength=strength,
            factors=factors,
            confirmed=confirmed,
            action=action,
            confidence=confidence
        )


def get_signal_confirmation(
    symbol: str,
    direction: str,
    **kwargs
) -> ConfirmationResult:
    """
    Quick function to get signal confirmation.

    Pass in the factor data as kwargs.
    """
    confirmation = SignalConfirmation()
    factors = []

    # Check each factor if data provided
    if 'price' in kwargs and 'ema_20' in kwargs:
        factors.append(confirmation.check_trend(
            direction,
            kwargs['price'],
            kwargs.get('ema_20', 0),
            kwargs.get('ema_50', 0),
            kwargs.get('ema_200', 0)
        ))

    if 'rsi' in kwargs:
        factors.append(confirmation.check_momentum(
            direction,
            kwargs['rsi'],
            kwargs.get('macd', 0),
            kwargs.get('macd_signal', 0)
        ))

    if 'current_volume' in kwargs:
        factors.append(confirmation.check_volume(
            kwargs['current_volume'],
            kwargs.get('average_volume', kwargs['current_volume']),
            kwargs.get('price_change_pct', 0)
        ))

    if 'current_atr_pct' in kwargs:
        factors.append(confirmation.check_volatility(
            kwargs['current_atr_pct']
        ))

    if not factors:
        factors = [
            FactorResult(
                ConfirmationFactor.TREND, True, 50, 1.0, "No data provided"
            )
        ]

    return confirmation.confirm_signal(symbol, direction, factors)


if __name__ == "__main__":
    print("Signal Confirmation Test")
    print("=" * 50)

    confirmation = SignalConfirmation()

    # Simulate a long signal with various factors
    factors = [
        confirmation.check_trend("long", 155.0, 150.0, 145.0, 140.0),
        confirmation.check_momentum("long", 55.0, 0.5, 0.3),
        confirmation.check_volume(1500000, 1000000, 2.5),
        confirmation.check_volatility(1.8),
        confirmation.check_levels("long", 155.0, 150.0, 165.0),
        confirmation.check_timeframe_alignment("long", "bullish", "bullish", "bullish", "neutral"),
        confirmation.check_market_regime("long", "bullish", 0.7),
    ]

    result = confirmation.confirm_signal("AAPL", "long", factors)

    print(f"\nSymbol: {result.symbol}")
    print(f"Direction: {result.direction}")
    print(f"Overall Score: {result.overall_score:.1f}")
    print(f"Strength: {result.strength.value}")
    print(f"Confirmed: {result.confirmed}")
    print(f"Action: {result.action}")
    print(f"Confidence: {result.confidence:.2f}")
    print(f"\nFactor Details:")
    for f in result.factors:
        status = "OK" if f.confirms else "X"
        print(f"  [{status}] {f.factor.value}: {f.score:.0f} - {f.details}")
