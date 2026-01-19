"""
Reddit Strategy - Trading techniques from r/Daytrading
======================================================
Based on analysis of 50+ posts with 4,400+ combined upvotes.

This strategy uses EXCLUSIVELY the techniques learned from r/Daytrading,
without mixing with the existing UnifiedScorer. It serves as an experimental
6th portfolio to compare pure price-action techniques vs indicator-heavy scoring.

Three core techniques:
1. Opening Range Breakout (ORB) - First 15-30 min of trading
2. SMA10 + MACD crossover - The "$300K Strategy" (4,417 pts)
3. Market Structure confirmation - Most mentioned concept (134+ mentions)

Entry rules:
- ORB Entry (first 2 hours): Breakout of Opening Range + Volume + Structure confirms
- SMA10+MACD Entry (rest of day): Price crosses SMA(10) + MACD histogram confirms + Structure confirms

Exit rules:
- Use ATR-based trailing stop (same as other portfolios)
- Signal-aware trailing V2 (hold unless opposing signal exists)
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Dict, Optional, Tuple, Union

import numpy as np
import pandas as pd

from src.config import get_config
from src.indicators import adx, atr, macd, sma
from src.indicators.market_structure import (
    MarketBias,
    MarketStructureResult,
    calculate_market_structure,
    get_structure_multiplier,
    structure_confirms_trade,
)
from src.indicators.opening_range import (
    OpeningRangeResult,
    calculate_opening_range,
    is_within_orb_window,
)

ArrayLike = Union[np.ndarray, pd.Series]


class SignalSource(Enum):
    """Source of the trading signal."""
    ORB = "ORB"           # Opening Range Breakout
    SMA_MACD = "SMA_MACD"  # SMA10 + MACD crossover
    NONE = "NONE"          # No valid signal


@dataclass
class RedditSignal:
    """Complete signal from Reddit strategy."""
    # Signal info
    direction: Optional[str]        # 'long', 'short', or None
    source: SignalSource            # Which technique generated the signal
    score: int                      # -100 to +100
    quality: str                    # 'EXCELLENT', 'GOOD', 'FAIR', 'POOR'

    # Entry levels
    entry_price: float
    stop_loss: float
    target: float

    # Position sizing multiplier (1.0 = normal)
    size_multiplier: float

    # Components
    orb_result: Optional[OpeningRangeResult]
    structure_result: Optional[MarketStructureResult]
    sma_macd_signal: Optional[int]  # -100 to +100

    # Metadata
    message: str
    is_valid: bool
    risk_reward: float


def _to_numpy(data: ArrayLike) -> np.ndarray:
    """Convert to numpy array."""
    if isinstance(data, pd.Series):
        return data.values
    return np.asarray(data)


def _calculate_sma_macd_signal(
    close: ArrayLike,
    sma_period: int = 10,
    macd_fast: int = 12,
    macd_slow: int = 26,
    macd_signal_period: int = 9
) -> Tuple[int, str]:
    """
    Calculate SMA10 + MACD combined signal.

    Based on the "$300K Strategy" from r/Daytrading (4,417 pts).

    Rules:
    - LONG: Price above SMA(10) AND MACD histogram > 0
    - SHORT: Price below SMA(10) AND MACD histogram < 0

    Args:
        close: Close prices
        sma_period: SMA period (default 10)
        macd_fast: MACD fast period (default 12)
        macd_slow: MACD slow period (default 26)
        macd_signal_period: MACD signal period (default 9)

    Returns:
        Tuple of (signal_score, message)
    """
    c = _to_numpy(close)

    if len(c) < max(macd_slow, sma_period) + 10:
        return 0, "Insufficient data for SMA+MACD"

    # Calculate indicators
    sma_values = sma(c, sma_period)
    _, _, macd_hist = macd(c, macd_fast, macd_slow, macd_signal_period)

    # Get current values
    current_close = c[-1]
    current_sma = sma_values[-1]
    current_hist = macd_hist[-1]

    # Previous values for crossover detection
    prev_close = c[-2] if len(c) > 1 else c[-1]
    prev_sma = sma_values[-2] if len(sma_values) > 1 else current_sma
    prev_hist = macd_hist[-2] if len(macd_hist) > 1 else 0

    if np.isnan(current_sma) or np.isnan(current_hist):
        return 0, "SMA/MACD values not ready"

    # Detect crossover
    crossed_above_sma = (prev_close <= prev_sma) and (current_close > current_sma)
    crossed_below_sma = (prev_close >= prev_sma) and (current_close < current_sma)

    # MACD histogram direction
    hist_positive = current_hist > 0
    hist_negative = current_hist < 0
    hist_turning_positive = (prev_hist <= 0) and (current_hist > 0)
    hist_turning_negative = (prev_hist >= 0) and (current_hist < 0)

    score = 0
    msg_parts = []

    # Price vs SMA
    if current_close > current_sma:
        score += 15
        msg_parts.append("Price > SMA10")
        if crossed_above_sma:
            score += 15  # Fresh crossover
            msg_parts.append("(CROSS)")
    else:
        score -= 15
        msg_parts.append("Price < SMA10")
        if crossed_below_sma:
            score -= 15
            msg_parts.append("(CROSS)")

    # MACD histogram
    if hist_positive:
        score += 15
        msg_parts.append("MACD hist+")
        if hist_turning_positive:
            score += 15
            msg_parts.append("(TURN)")
    else:
        score -= 15
        msg_parts.append("MACD hist-")
        if hist_turning_negative:
            score -= 15
            msg_parts.append("(TURN)")

    # Clamp score
    score = max(-100, min(100, score))

    message = " | ".join(msg_parts)
    return score, message


class RedditStrategy:
    """
    Complete Reddit-based trading strategy.

    Combines ORB, SMA10+MACD, and Market Structure into a unified entry system.
    """

    def __init__(self, config: Optional[Dict] = None):
        """
        Initialize Reddit Strategy.

        Args:
            config: Optional config dict. If None, loads from config.yaml
        """
        if config is None:
            cfg = get_config()
            config = cfg._raw.get('reddit', {})

        self.config = config

        # ORB settings
        orb_cfg = config.get('opening_range', {})
        self.orb_minutes = orb_cfg.get('minutes', 15)
        self.orb_volume_mult = orb_cfg.get('volume_multiplier', 1.3)
        self.orb_max_hours = orb_cfg.get('max_hours_active', 2.0)

        # SMA+MACD settings
        sma_macd_cfg = config.get('sma_macd', {})
        self.sma_period = sma_macd_cfg.get('sma_period', 10)
        self.macd_fast = sma_macd_cfg.get('macd_fast', 12)
        self.macd_slow = sma_macd_cfg.get('macd_slow', 26)
        self.macd_signal = sma_macd_cfg.get('macd_signal', 9)

        # Market structure settings
        struct_cfg = config.get('market_structure', {})
        self.swing_lookback = struct_cfg.get('swing_lookback', 5)
        self.min_swings_for_trend = struct_cfg.get('min_swings_for_trend', 2)

        # Entry thresholds
        self.min_score = config.get('min_score', 30)
        self.min_rr_ratio = config.get('min_rr_ratio', 1.5)

    def evaluate(
        self,
        symbol: str,
        df: pd.DataFrame,
        current_time: Optional[datetime] = None,
        is_crypto: bool = False
    ) -> RedditSignal:
        """
        Evaluate a symbol using Reddit strategy.

        Args:
            symbol: Symbol to evaluate
            df: DataFrame with OHLCV data (must have 'Open', 'High', 'Low', 'Close', 'Volume')
            current_time: Current datetime (for ORB window check)
            is_crypto: True if symbol is crypto (disables ORB)

        Returns:
            RedditSignal with entry decision
        """
        if df is None or len(df) < 50:
            return self._invalid_signal("Insufficient data")

        # Ensure we have required columns (lowercase - paper_trader_v3 converts to lowercase)
        required_cols = ['high', 'low', 'close']
        if not all(col in df.columns for col in required_cols):
            return self._invalid_signal("Missing required columns")

        high = df['high'].values
        low = df['low'].values
        close = df['close'].values
        volume = df['volume'].values if 'volume' in df.columns else None

        # BUG FIX (2026-01-19): Check if index is DatetimeIndex before using
        # Without this check, calculate_opening_range could crash with TypeError
        if not isinstance(df.index, pd.DatetimeIndex):
            return self._invalid_signal("DataFrame index must be DatetimeIndex")
        timestamps = df.index

        current_price = close[-1]
        current_time = current_time or datetime.now()

        # Calculate ATR for stop/target levels
        atr_values = atr(high, low, close, period=14)
        current_atr = atr_values[-1] if not np.isnan(atr_values[-1]) else (high[-1] - low[-1])

        # Calculate ADX for structure validity check
        adx_values, _, _ = adx(high, low, close, period=14)
        current_adx = adx_values[-1] if not np.isnan(adx_values[-1]) else None

        # ===============================
        # 1. Market Structure Analysis
        # ===============================
        structure_result = calculate_market_structure(
            high, low, close,
            swing_lookback=self.swing_lookback,
            min_swings_for_trend=self.min_swings_for_trend,
            adx_value=current_adx,
            min_adx_for_structure=20.0
        )

        # ===============================
        # 2. Opening Range Breakout (stocks only, first 2 hours)
        # ===============================
        orb_result = None
        orb_signal = 0

        # Only check ORB for stocks during the active window
        if not is_crypto and is_within_orb_window(current_time, max_hours_active=self.orb_max_hours):
            orb_result = calculate_opening_range(
                high, low, close, timestamps,
                volume=volume,
                opening_minutes=self.orb_minutes,
                min_volume_ratio=self.orb_volume_mult
            )

            if orb_result.is_valid and orb_result.breakout_direction:
                orb_signal = orb_result.signal_strength

                # Check if structure confirms ORB direction
                if structure_confirms_trade(structure_result, orb_result.breakout_direction):
                    orb_signal = int(orb_signal * 1.3)  # Boost for confirmation
                else:
                    orb_signal = int(orb_signal * 0.6)  # Penalize contradiction

        # ===============================
        # 3. SMA10 + MACD Signal
        # ===============================
        sma_macd_signal, sma_macd_msg = _calculate_sma_macd_signal(
            close,
            self.sma_period,
            self.macd_fast,
            self.macd_slow,
            self.macd_signal
        )

        # Apply structure confirmation to SMA+MACD
        sma_macd_direction = 'long' if sma_macd_signal > 0 else 'short' if sma_macd_signal < 0 else None
        if sma_macd_direction and structure_confirms_trade(structure_result, sma_macd_direction):
            sma_macd_signal = int(sma_macd_signal * 1.3)
        elif sma_macd_direction:
            sma_macd_signal = int(sma_macd_signal * 0.7)

        # ===============================
        # 4. Select Best Signal
        # ===============================
        best_signal = 0
        source = SignalSource.NONE
        direction = None

        # ORB takes priority during first 2 hours
        if abs(orb_signal) >= abs(sma_macd_signal) and orb_signal != 0:
            best_signal = orb_signal
            source = SignalSource.ORB
            direction = orb_result.breakout_direction if orb_result else None
        elif sma_macd_signal != 0:
            best_signal = sma_macd_signal
            source = SignalSource.SMA_MACD
            direction = 'long' if sma_macd_signal > 0 else 'short'

        # ===============================
        # 5. Fallback: Use Market Structure if no clear signal
        # ===============================
        # If neither ORB nor SMA+MACD generated a signal, use structure alone
        if direction is None:
            # Use market structure to determine direction
            # BUG FIX (2026-01-19): Use MarketBias enum instead of string comparison
            # structure_result.bias is a MarketBias enum, not a string
            if structure_result.bias == MarketBias.BULLISH:
                direction = 'long'
                best_signal = 25  # Moderate signal based on structure alone
                source = SignalSource.SMA_MACD  # Use SMA_MACD as generic source
            elif structure_result.bias == MarketBias.BEARISH:
                direction = 'short'
                best_signal = -25
                source = SignalSource.SMA_MACD
            else:
                # No clear direction even from structure
                return self._invalid_signal("No valid signal direction")

        # ===============================
        # 6. Calculate Entry/Stop/Target
        # ===============================
        if source == SignalSource.ORB and orb_result and orb_result.stop_loss:
            # Use ORB levels
            stop_loss = orb_result.stop_loss
            target = orb_result.target_1
        else:
            # Use ATR-based levels
            if direction == 'long':
                stop_loss = current_price - (2.0 * current_atr)
                target = current_price + (3.0 * current_atr)
            else:
                stop_loss = current_price + (2.0 * current_atr)
                target = current_price - (3.0 * current_atr)

        # Calculate R:R
        if direction == 'long':
            risk = current_price - stop_loss
            reward = target - current_price
        else:
            risk = stop_loss - current_price
            reward = current_price - target

        rr_ratio = reward / risk if risk > 0 else 0

        # BUG FIX (2026-01-19): Cap R:R ratio at 10:1 to prevent unrealistic values
        # Extreme R:R ratios (e.g., 100:1) are often data errors and cause position sizing issues
        rr_ratio = min(rr_ratio, 10.0)

        # ===============================
        # 7. Determine Quality
        # ===============================
        abs_score = abs(best_signal)
        if abs_score >= 60:
            quality = 'EXCELLENT'
        elif abs_score >= 40:
            quality = 'GOOD'
        elif abs_score >= 20:
            quality = 'FAIR'
        else:
            quality = 'POOR'

        # ===============================
        # 8. Size Multiplier from Structure
        # ===============================
        size_mult = get_structure_multiplier(structure_result, direction)

        # ===============================
        # 9. Build Message
        # ===============================
        msg_parts = [
            f"{source.value}: {direction.upper()} @ {current_price:.2f}",
            f"Score: {best_signal}",
            f"R:R: {rr_ratio:.2f}",
            structure_result.message
        ]
        message = " | ".join(msg_parts)

        # ===============================
        # 10. Validate Entry
        # ===============================
        # Allow FAIR quality for backtesting; production may want stricter
        is_valid = (
            abs(best_signal) >= self.min_score and
            rr_ratio >= self.min_rr_ratio and
            quality in ['EXCELLENT', 'GOOD', 'FAIR']
        )

        return RedditSignal(
            direction=direction if is_valid else None,
            source=source,
            score=best_signal,
            quality=quality,
            entry_price=current_price,
            stop_loss=stop_loss,
            target=target,
            size_multiplier=size_mult,
            orb_result=orb_result,
            structure_result=structure_result,
            sma_macd_signal=sma_macd_signal,
            message=message,
            is_valid=is_valid,
            risk_reward=rr_ratio
        )

    def _invalid_signal(self, reason: str) -> RedditSignal:
        """Create an invalid signal response."""
        return RedditSignal(
            direction=None,
            source=SignalSource.NONE,
            score=0,
            quality='POOR',
            entry_price=0,
            stop_loss=0,
            target=0,
            size_multiplier=1.0,
            orb_result=None,
            structure_result=None,
            sma_macd_signal=None,
            message=reason,
            is_valid=False,
            risk_reward=0
        )

    def get_signal_explanation(self, signal: RedditSignal) -> str:
        """
        Get a detailed explanation of the signal for logging/display.

        Args:
            signal: The RedditSignal to explain

        Returns:
            Multi-line explanation string
        """
        lines = [
            "=== Reddit Strategy Signal ===",
            f"Direction: {signal.direction or 'NONE'}",
            f"Source: {signal.source.value}",
            f"Score: {signal.score} ({signal.quality})",
            "",
            f"Entry: {signal.entry_price:.4f}",
            f"Stop: {signal.stop_loss:.4f}",
            f"Target: {signal.target:.4f}",
            f"R:R Ratio: {signal.risk_reward:.2f}",
            f"Size Mult: {signal.size_multiplier:.2f}x",
            ""
        ]

        if signal.orb_result and signal.orb_result.is_valid:
            lines.extend([
                "--- ORB Analysis ---",
                f"Range: {signal.orb_result.range_low:.4f} - {signal.orb_result.range_high:.4f}",
                f"Range Size: {signal.orb_result.range_size:.4f}",
                f"Breakout: {signal.orb_result.breakout_direction or 'None'}",
                ""
            ])

        if signal.structure_result:
            lines.extend([
                "--- Market Structure ---",
                f"Bias: {signal.structure_result.bias.value}",
                f"Bullish count: {signal.structure_result.bullish_count}",
                f"Bearish count: {signal.structure_result.bearish_count}",
                f"Structure score: {signal.structure_result.structure_score}",
                ""
            ])

        if signal.sma_macd_signal is not None:
            lines.extend([
                "--- SMA10 + MACD ---",
                f"Combined score: {signal.sma_macd_signal}",
                ""
            ])

        lines.append(f"Valid Entry: {'YES' if signal.is_valid else 'NO'}")
        lines.append(f"Message: {signal.message}")

        return "\n".join(lines)
