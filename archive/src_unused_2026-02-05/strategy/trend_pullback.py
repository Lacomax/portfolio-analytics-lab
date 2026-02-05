#!/usr/bin/env python3
"""
Trend Pullback Strategy v2.0
============================
Simple but effective: Buy pullbacks in uptrends, sell rallies in downtrends.

Key principle: Trade WITH the trend, not against it.

Entry Conditions (LONG):
1. Price > EMA21 > EMA50 (uptrend confirmed)
2. RSI between 40-50 (pullback, not oversold)
3. Price touches or approaches EMA21 (support)
4. Volume decreasing during pullback
5. Reversal candle pattern (hammer, engulfing, etc.)

Exit:
- Stop: Below recent swing low or 2x ATR
- Target: 1.5x to 2x risk (R:R minimum 1.5)
- Trailing stop after +2%
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class SignalStrength(Enum):
    STRONG = "STRONG"
    MODERATE = "MODERATE"
    WEAK = "WEAK"
    NONE = "NONE"


@dataclass
class TrendPullbackSignal:
    """Signal from trend pullback strategy"""

    symbol: str
    direction: str  # 'long' or 'short'
    strength: SignalStrength
    score: float  # 0-100
    entry_price: float
    stop_loss: float
    target: float
    risk_reward: float
    reasons: list[str]
    timestamp: datetime

    # Technical details
    trend_aligned: bool
    rsi: float
    pullback_depth: float  # % from recent high/low
    volume_declining: bool
    reversal_candle: str  # 'hammer', 'engulfing', 'doji', 'none'
    ema21: float
    ema50: float
    atr: float

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "direction": self.direction,
            "strength": self.strength.value,
            "score": round(self.score, 1),
            "entry_price": round(self.entry_price, 4),
            "stop_loss": round(self.stop_loss, 4),
            "target": round(self.target, 4),
            "risk_reward": round(self.risk_reward, 2),
            "reasons": self.reasons,
            "rsi": round(self.rsi, 1),
            "pullback_depth": round(self.pullback_depth, 2),
            "reversal_candle": self.reversal_candle,
        }


class TrendPullbackStrategy:
    """
    Trend Pullback Strategy - Simple and effective.

    Only looks for pullback entries in established trends.
    Much higher win rate than trying to catch reversals.
    """

    def __init__(
        self,
        ema_fast: int = 21,
        ema_slow: int = 50,
        rsi_period: int = 14,
        atr_period: int = 14,
        pullback_rsi_low: float = 40,
        pullback_rsi_high: float = 55,
        min_rr: float = 1.5,
    ):
        self.ema_fast = ema_fast
        self.ema_slow = ema_slow
        self.rsi_period = rsi_period
        self.atr_period = atr_period
        self.pullback_rsi_low = pullback_rsi_low
        self.pullback_rsi_high = pullback_rsi_high
        self.min_rr = min_rr

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate all required indicators."""
        df = df.copy()

        # Normalize column names to lowercase
        df.columns = df.columns.str.lower()

        # EMAs
        df["ema21"] = df["close"].ewm(span=self.ema_fast, adjust=False).mean()
        df["ema50"] = df["close"].ewm(span=self.ema_slow, adjust=False).mean()

        # RSI
        delta = df["close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=self.rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.rsi_period).mean()
        rs = gain / loss
        df["rsi"] = 100 - (100 / (1 + rs))

        # ATR
        high_low = df["high"] - df["low"]
        high_close = np.abs(df["high"] - df["close"].shift())
        low_close = np.abs(df["low"] - df["close"].shift())
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df["atr"] = tr.rolling(window=self.atr_period).mean()

        # Volume SMA
        df["volume_sma"] = df["volume"].rolling(20).mean()
        df["volume_ratio"] = df["volume"] / df["volume_sma"]

        # Recent high/low (for pullback calculation)
        df["recent_high"] = df["high"].rolling(20).max()
        df["recent_low"] = df["low"].rolling(20).min()

        return df

    def detect_reversal_candle(self, df: pd.DataFrame) -> str:
        """Detect reversal candle patterns in last candle."""
        if len(df) < 3:
            return "none"

        last = df.iloc[-1]
        prev = df.iloc[-2]

        body = abs(last["close"] - last["open"])
        upper_wick = last["high"] - max(last["close"], last["open"])
        lower_wick = min(last["close"], last["open"]) - last["low"]
        total_range = last["high"] - last["low"]

        if total_range == 0:
            return "none"

        # Hammer (bullish) - small body, long lower wick
        if (
            lower_wick > body * 2
            and upper_wick < body * 0.5
            and last["close"] > last["open"]
        ):
            return "hammer"

        # Inverted Hammer / Shooting Star
        if (
            upper_wick > body * 2
            and lower_wick < body * 0.5
            and last["close"] < last["open"]
        ):
            return "shooting_star"

        # Bullish Engulfing
        if (
            prev["close"] < prev["open"]  # Previous was red
            and last["close"] > last["open"]  # Current is green
            and last["open"] < prev["close"]  # Opens below prev close
            and last["close"] > prev["open"]
        ):  # Closes above prev open
            return "bullish_engulfing"

        # Bearish Engulfing
        if (
            prev["close"] > prev["open"]  # Previous was green
            and last["close"] < last["open"]  # Current is red
            and last["open"] > prev["close"]  # Opens above prev close
            and last["close"] < prev["open"]
        ):  # Closes below prev open
            return "bearish_engulfing"

        # Doji
        if body < total_range * 0.1:
            return "doji"

        return "none"

    def check_volume_declining(self, df: pd.DataFrame, lookback: int = 5) -> bool:
        """Check if volume is declining (typical during pullbacks)."""
        if len(df) < lookback:
            return False

        recent_vol = df["volume"].iloc[-lookback:]
        # Check if recent volume is below average and declining
        vol_sma = df["volume_sma"].iloc[-1]
        avg_recent = recent_vol.mean()

        return avg_recent < vol_sma

    def calculate_pullback_depth(self, df: pd.DataFrame, direction: str) -> float:
        """Calculate how deep the pullback is from recent extreme."""
        current = df["close"].iloc[-1]

        if direction == "long":
            recent_high = df["recent_high"].iloc[-1]
            if recent_high > 0:
                return ((recent_high - current) / recent_high) * 100
        else:
            recent_low = df["recent_low"].iloc[-1]
            if recent_low > 0:
                return ((current - recent_low) / recent_low) * 100

        return 0.0

    def check_trend_alignment(self, df: pd.DataFrame) -> tuple[bool, str]:
        """
        Check if trend is aligned for trading.

        Returns: (is_aligned, direction)
        """
        if len(df) < 50:
            return False, "none"

        last = df.iloc[-1]

        # Uptrend: Price > EMA21 > EMA50
        if last["close"] > last["ema21"] > last["ema50"]:
            # Also check EMA21 is rising
            ema21_slope = (
                (last["ema21"] - df["ema21"].iloc[-5]) / df["ema21"].iloc[-5] * 100
            )
            if ema21_slope > 0:
                return True, "long"

        # Downtrend: Price < EMA21 < EMA50
        if last["close"] < last["ema21"] < last["ema50"]:
            ema21_slope = (
                (last["ema21"] - df["ema21"].iloc[-5]) / df["ema21"].iloc[-5] * 100
            )
            if ema21_slope < 0:
                return True, "short"

        return False, "none"

    def check_pullback_entry(
        self, df: pd.DataFrame, direction: str
    ) -> tuple[bool, list[str]]:
        """
        Check if current price is at a good pullback entry point.

        Returns: (is_good_entry, reasons)
        """
        reasons = []
        last = df.iloc[-1]

        if direction == "long":
            # Price should be near EMA21 (within 1% above it)
            distance_to_ema = (last["close"] - last["ema21"]) / last["ema21"] * 100

            if 0 <= distance_to_ema <= 1.5:
                reasons.append(f"Price near EMA21 support ({distance_to_ema:.1f}%)")
            elif distance_to_ema > 3:
                return False, ["Price too far from EMA21 - wait for pullback"]

            # RSI should be in pullback zone (40-55)
            if self.pullback_rsi_low <= last["rsi"] <= self.pullback_rsi_high:
                reasons.append(f"RSI in pullback zone ({last['rsi']:.0f})")
            elif last["rsi"] > 65:
                return False, ["RSI too high - overbought"]
            elif last["rsi"] < 35:
                return False, ["RSI too low - might be trend change"]

        else:  # short
            distance_to_ema = (last["ema21"] - last["close"]) / last["ema21"] * 100

            if 0 <= distance_to_ema <= 1.5:
                reasons.append(f"Price near EMA21 resistance ({distance_to_ema:.1f}%)")
            elif distance_to_ema > 3:
                return False, ["Price too far from EMA21 - wait for rally"]

            # RSI should be in rally zone (45-60)
            if 45 <= last["rsi"] <= 60:
                reasons.append(f"RSI in rally zone ({last['rsi']:.0f})")
            elif last["rsi"] < 35:
                return False, ["RSI too low - oversold"]
            elif last["rsi"] > 65:
                return False, ["RSI too high - might be trend change"]

        return len(reasons) > 0, reasons

    def calculate_stop_target(
        self, df: pd.DataFrame, direction: str, entry_price: float
    ) -> tuple[float, float, float]:
        """
        Calculate stop loss and target.

        Returns: (stop_loss, target, risk_reward)
        """
        atr = df["atr"].iloc[-1]

        # Minimum stop distance: 2% for crypto, 1.5% for stocks
        is_crypto = (
            entry_price < 1000 and df["close"].iloc[-1] > 50000
        )  # Rough BTC check
        min_stop_pct = 0.02 if is_crypto else 0.015

        if direction == "long":
            # Stop below recent swing low or 2x ATR, whichever is closer
            recent_low = df["low"].iloc[-10:].min()
            atr_stop = entry_price - (2 * atr)
            min_stop = entry_price * (1 - min_stop_pct)

            stop_loss = max(recent_low * 0.995, atr_stop, min_stop)

            # Target: minimum 1.5x risk
            risk = entry_price - stop_loss
            target = entry_price + (risk * self.min_rr * 1.5)

        else:  # short
            recent_high = df["high"].iloc[-10:].max()
            atr_stop = entry_price + (2 * atr)
            max_stop = entry_price * (1 + min_stop_pct)

            stop_loss = min(recent_high * 1.005, atr_stop, max_stop)

            risk = stop_loss - entry_price
            target = entry_price - (risk * self.min_rr * 1.5)

        risk = abs(entry_price - stop_loss)
        reward = abs(target - entry_price)
        risk_reward = reward / risk if risk > 0 else 0

        return stop_loss, target, risk_reward

    def generate_signal(
        self, df: pd.DataFrame, symbol: str
    ) -> TrendPullbackSignal | None:
        """
        Generate a trading signal for the symbol.

        Returns None if no valid setup, otherwise returns TrendPullbackSignal.
        """
        if len(df) < 100:
            return None

        df = self.calculate_indicators(df)
        last = df.iloc[-1]

        # Step 1: Check trend alignment
        trend_aligned, direction = self.check_trend_alignment(df)
        if not trend_aligned:
            return None

        # Step 2: Check pullback entry conditions
        is_good_entry, entry_reasons = self.check_pullback_entry(df, direction)
        if not is_good_entry:
            return None

        # Step 3: Check volume
        volume_declining = self.check_volume_declining(df)

        # Step 4: Check for reversal candle
        reversal_candle = self.detect_reversal_candle(df)

        # Step 5: Calculate score
        score = 0
        reasons = entry_reasons.copy()

        # Base score for trend alignment
        score += 30
        reasons.append(f"Trend aligned ({direction})")

        # Volume confirmation
        if volume_declining:
            score += 15
            reasons.append("Volume declining during pullback")

        # Reversal candle bonus
        if reversal_candle != "none":
            if (
                direction == "long"
                and reversal_candle in ["hammer", "bullish_engulfing", "doji"]
            ) or (
                direction == "short"
                and reversal_candle in ["shooting_star", "bearish_engulfing", "doji"]
            ):
                score += 20
                reasons.append(f"Reversal candle: {reversal_candle}")

        # Pullback depth score (ideal is 2-5%)
        pullback_depth = self.calculate_pullback_depth(df, direction)
        if 2 <= pullback_depth <= 5:
            score += 15
            reasons.append(f"Ideal pullback depth ({pullback_depth:.1f}%)")
        elif 1 <= pullback_depth <= 7:
            score += 10

        # RSI positioning (ideal pullback zone)
        rsi = last["rsi"]
        if (
            direction == "long"
            and 40 <= rsi <= 50
            or direction == "short"
            and 50 <= rsi <= 60
        ):
            score += 10

        # Calculate stops and targets
        entry_price = last["close"]
        stop_loss, target, risk_reward = self.calculate_stop_target(
            df, direction, entry_price
        )

        # Risk/reward bonus
        if risk_reward >= 2.0:
            score += 10
            reasons.append(f"Excellent R:R ({risk_reward:.1f}x)")
        elif risk_reward >= 1.5:
            score += 5

        # Determine strength
        if score >= 70:
            strength = SignalStrength.STRONG
        elif score >= 50:
            strength = SignalStrength.MODERATE
        elif score >= 35:
            strength = SignalStrength.WEAK
        else:
            return None  # Not worth trading

        return TrendPullbackSignal(
            symbol=symbol,
            direction=direction,
            strength=strength,
            score=score,
            entry_price=entry_price,
            stop_loss=stop_loss,
            target=target,
            risk_reward=risk_reward,
            reasons=reasons,
            timestamp=datetime.now(),
            trend_aligned=trend_aligned,
            rsi=rsi,
            pullback_depth=pullback_depth,
            volume_declining=volume_declining,
            reversal_candle=reversal_candle,
            ema21=last["ema21"],
            ema50=last["ema50"],
            atr=last["atr"],
        )


def scan_for_pullbacks(
    symbols: list[str], min_score: float = 50, interval: str = "1h"
) -> list[TrendPullbackSignal]:
    """
    Scan multiple symbols for pullback setups.

    Args:
        symbols: List of symbols to scan
        min_score: Minimum score to include
        interval: Timeframe ('15m', '1h', '4h', '1d')

    Returns:
        List of TrendPullbackSignal sorted by score
    """
    from src.market_data.live_fetcher import LiveMarketFetcher

    fetcher = LiveMarketFetcher()
    strategy = TrendPullbackStrategy()
    signals = []

    days_map = {"15m": 10, "1h": 20, "4h": 45, "1d": 150}
    days = days_map.get(interval, 20)

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval=interval, days=days)
            if len(df) >= 100:
                signal = strategy.generate_signal(df, symbol)
                if signal and signal.score >= min_score:
                    signals.append(signal)
        except Exception as e:
            logger.warning(f"Error scanning {symbol}: {e}")

    signals.sort(key=lambda x: x.score, reverse=True)
    return signals


if __name__ == "__main__":
    # Test with sample data
    print("Trend Pullback Strategy Test")
    print("=" * 50)

    # Create sample trending data
    np.random.seed(42)
    n = 150
    trend = np.linspace(100, 120, n)  # Uptrend
    noise = np.random.randn(n) * 0.5
    prices = trend + noise

    df = pd.DataFrame(
        {
            "open": prices - np.abs(np.random.randn(n) * 0.3),
            "high": prices + np.abs(np.random.randn(n) * 0.5),
            "low": prices - np.abs(np.random.randn(n) * 0.5),
            "close": prices,
            "volume": np.random.randint(1000, 10000, n),
        }
    )

    strategy = TrendPullbackStrategy()
    signal = strategy.generate_signal(df, "TEST")

    if signal:
        print("\nSignal Found!")
        print(f"  Direction: {signal.direction}")
        print(f"  Strength: {signal.strength.value}")
        print(f"  Score: {signal.score}")
        print(f"  Entry: ${signal.entry_price:.2f}")
        print(f"  Stop: ${signal.stop_loss:.2f}")
        print(f"  Target: ${signal.target:.2f}")
        print(f"  R:R: {signal.risk_reward:.1f}x")
        print(f"  Reasons: {signal.reasons}")
    else:
        print("\nNo valid signal - conditions not met")
