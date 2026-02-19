"""
Opening Range Breakout (ORB) Indicator
======================================
Based on r/Daytrading strategies - tracks the price range in the first N minutes
after market open and generates signals on breakouts.

Methodology (from "This setup helped me quit my 9-5" - 1,940 pts):
1. Track the high and low of the first N minutes (typically 15-30 min)
2. Entry: When price breaks above/below the opening range
3. Stop: Opposite side of the range
4. Target: 1.5x-2x the size of the range

This is ONE OF THE MOST CONSISTENTLY mentioned strategies by profitable traders.
"""

from dataclasses import dataclass
from datetime import datetime, time
from typing import Optional, Union

import numpy as np
import pandas as pd

ArrayLike = Union[np.ndarray, pd.Series]


@dataclass
class OpeningRangeResult:
    """Result from Opening Range calculation."""

    range_high: float  # High of the opening range
    range_low: float  # Low of the opening range
    range_size: float  # Size of the range (high - low)
    breakout_direction: Optional[str]  # 'long', 'short', or None
    breakout_price: Optional[float]  # Price at breakout
    stop_loss: float  # Stop loss level
    target_1: float  # First target (1.5x range)
    target_2: float  # Second target (2x range)
    signal_strength: int  # -100 to +100 score
    is_valid: bool  # True if we have valid data
    range_complete: bool  # True if opening range period is over
    message: str  # Human-readable status


def _to_numpy(data: ArrayLike) -> np.ndarray:
    """Convert to numpy array."""
    if isinstance(data, pd.Series):
        return data.values
    return np.asarray(data)


def _get_bar_time(bar_datetime: datetime) -> time:
    """Extract time from datetime."""
    if isinstance(bar_datetime, pd.Timestamp):
        return bar_datetime.time()
    return bar_datetime.time()


def calculate_opening_range(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    timestamps: ArrayLike,
    volume: Optional[ArrayLike] = None,
    opening_minutes: int = 15,
    market_open_time: time = time(9, 30),
    target_multiplier_1: float = 1.5,
    target_multiplier_2: float = 2.0,
    min_volume_ratio: float = 1.3,
) -> OpeningRangeResult:
    """
    Calculate Opening Range and detect breakouts.

    Args:
        high: High prices (must be intraday 5m bars)
        low: Low prices
        close: Close prices
        timestamps: Datetime timestamps for each bar
        volume: Optional volume data for confirmation
        opening_minutes: Minutes after open for the range (default 15)
        market_open_time: Market open time (default 9:30 AM)
        target_multiplier_1: First target as multiple of range size
        target_multiplier_2: Second target as multiple of range size
        min_volume_ratio: Minimum volume ratio for valid breakout

    Returns:
        OpeningRangeResult with range levels and signals
    """
    h = _to_numpy(high)
    lo = _to_numpy(low)
    c = _to_numpy(close)

    if len(h) < 3:
        return OpeningRangeResult(
            range_high=0,
            range_low=0,
            range_size=0,
            breakout_direction=None,
            breakout_price=None,
            stop_loss=0,
            target_1=0,
            target_2=0,
            signal_strength=0,
            is_valid=False,
            range_complete=False,
            message="Insufficient data",
        )

    # Convert timestamps to list for easier iteration
    if isinstance(timestamps, pd.DatetimeIndex):
        ts_list = timestamps.tolist()
    else:
        ts_list = list(timestamps)

    # Find bars within opening range window
    opening_bars_idx = []
    for i, ts in enumerate(ts_list):
        bar_time = _get_bar_time(ts)
        # Check if bar is within opening_minutes of market open
        minutes_from_open = (bar_time.hour - market_open_time.hour) * 60 + (
            bar_time.minute - market_open_time.minute
        )
        if 0 <= minutes_from_open < opening_minutes:
            opening_bars_idx.append(i)

    if not opening_bars_idx:
        return OpeningRangeResult(
            range_high=0,
            range_low=0,
            range_size=0,
            breakout_direction=None,
            breakout_price=None,
            stop_loss=0,
            target_1=0,
            target_2=0,
            signal_strength=0,
            is_valid=False,
            range_complete=False,
            message="No bars in opening range window",
        )

    # Calculate opening range
    range_high = float(np.max(h[opening_bars_idx]))
    range_low = float(np.min(lo[opening_bars_idx]))
    range_size = range_high - range_low

    if range_size < 0.001:  # Avoid division by zero
        return OpeningRangeResult(
            range_high=range_high,
            range_low=range_low,
            range_size=0,
            breakout_direction=None,
            breakout_price=None,
            stop_loss=0,
            target_1=0,
            target_2=0,
            signal_strength=0,
            is_valid=False,
            range_complete=False,
            message="Range too small",
        )

    # Check if opening range period is complete
    last_bar_time = _get_bar_time(ts_list[-1])
    minutes_from_open = (last_bar_time.hour - market_open_time.hour) * 60 + (
        last_bar_time.minute - market_open_time.minute
    )
    range_complete = minutes_from_open >= opening_minutes

    # Calculate targets
    target_1_long = range_high + range_size * target_multiplier_1
    target_2_long = range_high + range_size * target_multiplier_2
    target_1_short = range_low - range_size * target_multiplier_1
    target_2_short = range_low - range_size * target_multiplier_2

    # Detect breakout
    breakout_direction = None
    breakout_price = None
    stop_loss = 0.0
    target_1 = 0.0
    target_2 = 0.0
    signal_strength = 0

    # Only check for breakout AFTER the opening range is complete
    if range_complete and len(c) > max(opening_bars_idx):
        # Get bars after opening range
        post_range_idx = [i for i in range(len(c)) if i > max(opening_bars_idx)]

        if post_range_idx:
            current_close = c[-1]
            h[-1]
            lo[-1]

            # Check volume confirmation if provided
            volume_confirmed = True
            if volume is not None:
                v = _to_numpy(volume)
                avg_volume = np.mean(v[:-1]) if len(v) > 1 else v[-1]
                current_volume = v[-1]
                volume_confirmed = current_volume >= avg_volume * min_volume_ratio

            # Bullish breakout: close above range high
            if current_close > range_high:
                breakout_direction = "long"
                breakout_price = current_close
                stop_loss = range_low
                target_1 = target_1_long
                target_2 = target_2_long

                # Signal strength based on:
                # - How much above range (0-40 pts)
                # - Volume confirmation (0-20 pts)
                # - Range size relative to price (0-20 pts)
                extension = (current_close - range_high) / range_size
                signal_strength = min(40, int(extension * 30))  # 0-40
                if volume_confirmed:
                    signal_strength += 20
                # Larger ranges = stronger signals
                range_pct = range_size / current_close * 100
                if range_pct > 1.0:
                    signal_strength += 20
                elif range_pct > 0.5:
                    signal_strength += 10

            # Bearish breakout: close below range low
            elif current_close < range_low:
                breakout_direction = "short"
                breakout_price = current_close
                stop_loss = range_high
                target_1 = target_1_short
                target_2 = target_2_short

                extension = (range_low - current_close) / range_size
                signal_strength = -min(40, int(extension * 30))  # -40 to 0
                if volume_confirmed:
                    signal_strength -= 20
                range_pct = range_size / current_close * 100
                if range_pct > 1.0:
                    signal_strength -= 20
                elif range_pct > 0.5:
                    signal_strength -= 10

    message = f"OR: {range_low:.2f}-{range_high:.2f}"
    if breakout_direction:
        message += f" | {breakout_direction.upper()} breakout @ {breakout_price:.2f}"
    elif not range_complete:
        message += " | Range building..."
    else:
        message += " | No breakout"

    return OpeningRangeResult(
        range_high=range_high,
        range_low=range_low,
        range_size=range_size,
        breakout_direction=breakout_direction,
        breakout_price=breakout_price,
        stop_loss=stop_loss,
        target_1=target_1
        if target_1 != 0
        else (target_1_long if breakout_direction != "short" else target_1_short),
        target_2=target_2
        if target_2 != 0
        else (target_2_long if breakout_direction != "short" else target_2_short),
        signal_strength=signal_strength,
        is_valid=True,
        range_complete=range_complete,
        message=message,
    )


def is_within_orb_window(
    current_time: datetime,
    market_open_time: time = time(9, 30),
    max_hours_active: float = 2.0,
) -> bool:
    """
    Check if current time is within the ORB active window.

    ORB is most effective in the first 2 hours of trading.

    Args:
        current_time: Current datetime
        market_open_time: Market open time (default 9:30 AM)
        max_hours_active: Hours after open when ORB is active

    Returns:
        True if within ORB window
    """
    bar_time = current_time.time()
    minutes_from_open = (bar_time.hour - market_open_time.hour) * 60 + (
        bar_time.minute - market_open_time.minute
    )
    return 0 <= minutes_from_open <= max_hours_active * 60


def get_orb_risk_reward(orb_result: OpeningRangeResult) -> float:
    """
    Calculate Risk:Reward ratio for an ORB trade.

    Args:
        orb_result: Opening range result with breakout

    Returns:
        Risk:Reward ratio (target / risk), or 0 if invalid
    """
    if not orb_result.breakout_price or not orb_result.stop_loss:
        return 0.0

    if orb_result.breakout_direction == "long":
        risk = orb_result.breakout_price - orb_result.stop_loss
        reward = orb_result.target_1 - orb_result.breakout_price
    else:
        risk = orb_result.stop_loss - orb_result.breakout_price
        reward = orb_result.breakout_price - orb_result.target_1

    if risk <= 0:
        return 0.0

    return reward / risk
