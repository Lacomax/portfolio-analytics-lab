"""
Market Scanner
==============
Scan multiple symbols for trading opportunities.

Features:
- Multi-symbol technical analysis
- Customizable scan filters
- Signal strength ranking
- Real-time and batch scanning
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Callable, Any, Tuple
from datetime import datetime
from enum import Enum
import logging

from src.indicators.core import (
    rsi, macd, bollinger_bands, atr, sma, ema,
    stochastic, adx, obv, momentum, roc
)

logger = logging.getLogger(__name__)


class SignalStrength(Enum):
    """Signal strength levels"""
    STRONG_BUY = 2
    BUY = 1
    NEUTRAL = 0
    SELL = -1
    STRONG_SELL = -2


@dataclass
class ScanResult:
    """Result for a single symbol scan"""
    symbol: str
    signal: SignalStrength
    score: float  # -100 to 100
    indicators: Dict[str, float]
    conditions_met: List[str]
    conditions_failed: List[str]
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: Dict = field(default_factory=dict)

    @property
    def is_bullish(self) -> bool:
        return self.signal.value > 0

    @property
    def is_bearish(self) -> bool:
        return self.signal.value < 0

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "signal": self.signal.name,
            "score": round(self.score, 1),
            "is_bullish": self.is_bullish,
            "is_bearish": self.is_bearish,
            "indicators": {k: round(v, 2) if isinstance(v, float) else v
                          for k, v in self.indicators.items()},
            "conditions_met": self.conditions_met,
            "conditions_failed": self.conditions_failed,
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class ScanFilter:
    """Filter criteria for scanning"""
    name: str
    condition: Callable[[Dict], bool]
    weight: float = 1.0
    description: str = ""


class MarketScanner:
    """
    Market scanner for finding trading opportunities.

    Usage:
        scanner = MarketScanner()
        scanner.add_filter("RSI Oversold", lambda d: d["rsi"] < 30)
        results = scanner.scan(market_data)
    """

    def __init__(self):
        """Initialize market scanner"""
        self.filters: List[ScanFilter] = []
        self._setup_default_filters()

    def _setup_default_filters(self):
        """Set up default technical analysis filters"""
        # RSI filters
        self.add_filter(
            "RSI Oversold",
            lambda d: d.get("rsi", 50) < 30,
            weight=1.5,
            description="RSI below 30 (oversold)"
        )
        self.add_filter(
            "RSI Overbought",
            lambda d: d.get("rsi", 50) > 70,
            weight=-1.5,
            description="RSI above 70 (overbought)"
        )

        # MACD filters
        self.add_filter(
            "MACD Bullish Cross",
            lambda d: d.get("macd", 0) > d.get("macd_signal", 0) and d.get("macd_hist", 0) > 0,
            weight=1.0,
            description="MACD above signal line, positive histogram"
        )
        self.add_filter(
            "MACD Bearish Cross",
            lambda d: d.get("macd", 0) < d.get("macd_signal", 0) and d.get("macd_hist", 0) < 0,
            weight=-1.0,
            description="MACD below signal line, negative histogram"
        )

        # Bollinger Band filters
        self.add_filter(
            "BB Lower Touch",
            lambda d: d.get("bb_position", 0.5) < 0.1,
            weight=1.2,
            description="Price near lower Bollinger Band"
        )
        self.add_filter(
            "BB Upper Touch",
            lambda d: d.get("bb_position", 0.5) > 0.9,
            weight=-1.2,
            description="Price near upper Bollinger Band"
        )

        # Trend filters
        self.add_filter(
            "Price Above SMA20",
            lambda d: d.get("price", 0) > d.get("sma_20", float('inf')),
            weight=0.5,
            description="Price above 20-period SMA (uptrend)"
        )
        self.add_filter(
            "Price Below SMA20",
            lambda d: d.get("price", 0) < d.get("sma_20", 0),
            weight=-0.5,
            description="Price below 20-period SMA (downtrend)"
        )

        # Momentum filters
        self.add_filter(
            "Strong Upward Momentum",
            lambda d: d.get("momentum", 0) > d.get("atr", 1) * 2,
            weight=1.0,
            description="Momentum exceeds 2x ATR"
        )
        self.add_filter(
            "Strong Downward Momentum",
            lambda d: d.get("momentum", 0) < -d.get("atr", 1) * 2,
            weight=-1.0,
            description="Negative momentum exceeds 2x ATR"
        )

        # Volume filters
        self.add_filter(
            "High Volume",
            lambda d: d.get("volume_ratio", 1) > 1.5,
            weight=0.3,
            description="Volume 50% above average"
        )

        # ADX trend strength
        self.add_filter(
            "Strong Trend",
            lambda d: d.get("adx", 0) > 25,
            weight=0.5,
            description="ADX above 25 (strong trend)"
        )

    def add_filter(
        self,
        name: str,
        condition: Callable[[Dict], bool],
        weight: float = 1.0,
        description: str = ""
    ):
        """Add a scan filter"""
        self.filters.append(ScanFilter(
            name=name,
            condition=condition,
            weight=weight,
            description=description
        ))

    def remove_filter(self, name: str):
        """Remove a filter by name"""
        self.filters = [f for f in self.filters if f.name != name]

    def clear_filters(self):
        """Remove all filters"""
        self.filters = []

    def calculate_indicators(self, df: pd.DataFrame) -> Dict[str, float]:
        """
        Calculate all indicators for a symbol.

        Args:
            df: DataFrame with OHLCV data

        Returns:
            Dict of indicator values
        """
        if len(df) < 30:
            return {}

        close = df["close"].values
        high = df["high"].values
        low = df["low"].values
        volume = df["volume"].values if "volume" in df.columns else np.ones(len(df))

        indicators = {}

        # Current price
        indicators["price"] = close[-1]

        # RSI
        rsi_values = rsi(close, 14)
        indicators["rsi"] = rsi_values[-1] if not np.isnan(rsi_values[-1]) else 50

        # MACD
        macd_line, signal_line, histogram = macd(close)
        indicators["macd"] = macd_line[-1] if not np.isnan(macd_line[-1]) else 0
        indicators["macd_signal"] = signal_line[-1] if not np.isnan(signal_line[-1]) else 0
        indicators["macd_hist"] = histogram[-1] if not np.isnan(histogram[-1]) else 0

        # Bollinger Bands
        bb_upper, bb_middle, bb_lower = bollinger_bands(close, 20)
        if not np.isnan(bb_upper[-1]) and bb_upper[-1] != bb_lower[-1]:
            bb_pos = (close[-1] - bb_lower[-1]) / (bb_upper[-1] - bb_lower[-1])
            indicators["bb_position"] = max(0, min(1, bb_pos))
        else:
            indicators["bb_position"] = 0.5
        indicators["bb_upper"] = bb_upper[-1] if not np.isnan(bb_upper[-1]) else close[-1]
        indicators["bb_lower"] = bb_lower[-1] if not np.isnan(bb_lower[-1]) else close[-1]

        # Moving Averages
        sma_20 = sma(close, 20)
        sma_50 = sma(close, 50)
        ema_12 = ema(close, 12)

        indicators["sma_20"] = sma_20[-1] if not np.isnan(sma_20[-1]) else close[-1]
        indicators["sma_50"] = sma_50[-1] if not np.isnan(sma_50[-1]) else close[-1]
        indicators["ema_12"] = ema_12[-1] if not np.isnan(ema_12[-1]) else close[-1]

        # ATR
        atr_values = atr(high, low, close, 14)
        indicators["atr"] = atr_values[-1] if not np.isnan(atr_values[-1]) else 0

        # Momentum
        mom_values = momentum(close, 10)
        indicators["momentum"] = mom_values[-1] if not np.isnan(mom_values[-1]) else 0

        # ROC
        roc_values = roc(close, 10)
        indicators["roc"] = roc_values[-1] if not np.isnan(roc_values[-1]) else 0

        # Stochastic
        k_values, d_values = stochastic(high, low, close)
        indicators["stoch_k"] = k_values[-1] if not np.isnan(k_values[-1]) else 50
        indicators["stoch_d"] = d_values[-1] if not np.isnan(d_values[-1]) else 50

        # ADX
        adx_values, plus_di, minus_di = adx(high, low, close)
        indicators["adx"] = adx_values[-1] if not np.isnan(adx_values[-1]) else 0
        indicators["plus_di"] = plus_di[-1] if not np.isnan(plus_di[-1]) else 0
        indicators["minus_di"] = minus_di[-1] if not np.isnan(minus_di[-1]) else 0

        # Volume ratio
        if len(volume) >= 20:
            avg_volume = np.mean(volume[-20:])
            if avg_volume > 0:
                indicators["volume_ratio"] = volume[-1] / avg_volume
            else:
                indicators["volume_ratio"] = 1.0
        else:
            indicators["volume_ratio"] = 1.0

        # Price change
        if len(close) >= 2:
            indicators["price_change_pct"] = ((close[-1] - close[-2]) / close[-2]) * 100
        else:
            indicators["price_change_pct"] = 0

        return indicators

    def scan_symbol(self, symbol: str, df: pd.DataFrame) -> ScanResult:
        """
        Scan a single symbol.

        Args:
            symbol: Symbol name
            df: DataFrame with OHLCV data

        Returns:
            ScanResult for the symbol
        """
        indicators = self.calculate_indicators(df)

        if not indicators:
            return ScanResult(
                symbol=symbol,
                signal=SignalStrength.NEUTRAL,
                score=0,
                indicators={},
                conditions_met=[],
                conditions_failed=["Insufficient data"]
            )

        # Evaluate filters
        conditions_met = []
        conditions_failed = []
        total_score = 0

        for f in self.filters:
            try:
                if f.condition(indicators):
                    conditions_met.append(f.name)
                    total_score += f.weight * 10
                else:
                    conditions_failed.append(f.name)
            except Exception as e:
                logger.debug(f"Filter {f.name} failed: {e}")
                conditions_failed.append(f.name)

        # Normalize score to -100 to 100
        max_possible = sum(abs(f.weight) * 10 for f in self.filters)
        if max_possible > 0:
            normalized_score = (total_score / max_possible) * 100
        else:
            normalized_score = 0

        # Determine signal strength
        if normalized_score >= 40:
            signal = SignalStrength.STRONG_BUY
        elif normalized_score >= 15:
            signal = SignalStrength.BUY
        elif normalized_score <= -40:
            signal = SignalStrength.STRONG_SELL
        elif normalized_score <= -15:
            signal = SignalStrength.SELL
        else:
            signal = SignalStrength.NEUTRAL

        return ScanResult(
            symbol=symbol,
            signal=signal,
            score=normalized_score,
            indicators=indicators,
            conditions_met=conditions_met,
            conditions_failed=conditions_failed
        )

    def scan(
        self,
        market_data: Dict[str, pd.DataFrame],
        min_score: Optional[float] = None,
        signal_filter: Optional[List[SignalStrength]] = None
    ) -> List[ScanResult]:
        """
        Scan multiple symbols.

        Args:
            market_data: Dict of {symbol: DataFrame}
            min_score: Minimum absolute score to include
            signal_filter: Only include these signal types

        Returns:
            List of ScanResult sorted by absolute score
        """
        results = []

        for symbol, df in market_data.items():
            try:
                result = self.scan_symbol(symbol, df)

                # Apply filters
                if min_score is not None and abs(result.score) < min_score:
                    continue

                if signal_filter is not None and result.signal not in signal_filter:
                    continue

                results.append(result)

            except Exception as e:
                logger.error(f"Error scanning {symbol}: {e}")

        # Sort by absolute score (strongest signals first)
        results.sort(key=lambda r: abs(r.score), reverse=True)

        return results

    def scan_for_setups(
        self,
        market_data: Dict[str, pd.DataFrame],
        setup_type: str = "oversold_bounce"
    ) -> List[ScanResult]:
        """
        Scan for specific setup types.

        Args:
            market_data: Dict of {symbol: DataFrame}
            setup_type: Type of setup to scan for

        Returns:
            List of matching ScanResult
        """
        results = []

        for symbol, df in market_data.items():
            indicators = self.calculate_indicators(df)
            if not indicators:
                continue

            matches = False
            conditions = []

            if setup_type == "oversold_bounce":
                # RSI oversold + near BB lower + positive momentum starting
                rsi_oversold = indicators.get("rsi", 50) < 35
                near_bb_lower = indicators.get("bb_position", 0.5) < 0.2
                momentum_positive = indicators.get("momentum", 0) > 0

                matches = rsi_oversold and near_bb_lower
                if rsi_oversold:
                    conditions.append("RSI oversold")
                if near_bb_lower:
                    conditions.append("Near BB lower")
                if momentum_positive:
                    conditions.append("Positive momentum")

            elif setup_type == "overbought_reversal":
                # RSI overbought + near BB upper + negative momentum
                rsi_overbought = indicators.get("rsi", 50) > 65
                near_bb_upper = indicators.get("bb_position", 0.5) > 0.8
                momentum_negative = indicators.get("momentum", 0) < 0

                matches = rsi_overbought and near_bb_upper
                if rsi_overbought:
                    conditions.append("RSI overbought")
                if near_bb_upper:
                    conditions.append("Near BB upper")
                if momentum_negative:
                    conditions.append("Negative momentum")

            elif setup_type == "trend_continuation":
                # Strong ADX + price above SMA + MACD positive
                strong_trend = indicators.get("adx", 0) > 25
                above_sma = indicators.get("price", 0) > indicators.get("sma_20", float('inf'))
                macd_positive = indicators.get("macd_hist", 0) > 0

                matches = strong_trend and above_sma and macd_positive
                if strong_trend:
                    conditions.append("Strong ADX")
                if above_sma:
                    conditions.append("Above SMA20")
                if macd_positive:
                    conditions.append("MACD positive")

            elif setup_type == "breakout":
                # Price at BB upper + high volume + positive momentum
                at_bb_upper = indicators.get("bb_position", 0.5) > 0.95
                high_volume = indicators.get("volume_ratio", 1) > 1.5
                strong_momentum = indicators.get("momentum", 0) > indicators.get("atr", 1)

                matches = at_bb_upper and high_volume
                if at_bb_upper:
                    conditions.append("At BB upper")
                if high_volume:
                    conditions.append("High volume")
                if strong_momentum:
                    conditions.append("Strong momentum")

            if matches:
                result = ScanResult(
                    symbol=symbol,
                    signal=SignalStrength.BUY if "oversold" in setup_type or "continuation" in setup_type or "breakout" in setup_type else SignalStrength.SELL,
                    score=50 if matches else 0,
                    indicators=indicators,
                    conditions_met=conditions,
                    conditions_failed=[],
                    metadata={"setup_type": setup_type}
                )
                results.append(result)

        return sorted(results, key=lambda r: len(r.conditions_met), reverse=True)

    def get_top_movers(
        self,
        market_data: Dict[str, pd.DataFrame],
        n: int = 10,
        direction: str = "both"
    ) -> List[ScanResult]:
        """
        Get top price movers.

        Args:
            market_data: Dict of {symbol: DataFrame}
            n: Number of results
            direction: "up", "down", or "both"

        Returns:
            List of top movers
        """
        results = []

        for symbol, df in market_data.items():
            if len(df) < 2:
                continue

            price_change = ((df["close"].iloc[-1] - df["close"].iloc[-2]) /
                           df["close"].iloc[-2]) * 100

            if direction == "up" and price_change <= 0:
                continue
            if direction == "down" and price_change >= 0:
                continue

            indicators = self.calculate_indicators(df)

            result = ScanResult(
                symbol=symbol,
                signal=SignalStrength.BUY if price_change > 0 else SignalStrength.SELL,
                score=price_change,
                indicators=indicators,
                conditions_met=[f"Price change: {price_change:.2f}%"],
                conditions_failed=[],
                metadata={"price_change_pct": price_change}
            )
            results.append(result)

        results.sort(key=lambda r: abs(r.score), reverse=True)
        return results[:n]

    def summary(self, results: List[ScanResult]) -> Dict:
        """Generate summary of scan results"""
        if not results:
            return {"count": 0, "bullish": 0, "bearish": 0, "neutral": 0}

        bullish = sum(1 for r in results if r.is_bullish)
        bearish = sum(1 for r in results if r.is_bearish)
        neutral = len(results) - bullish - bearish

        return {
            "count": len(results),
            "bullish": bullish,
            "bearish": bearish,
            "neutral": neutral,
            "strong_signals": sum(1 for r in results if abs(r.score) >= 40),
            "avg_score": np.mean([r.score for r in results]),
            "top_bullish": [r.symbol for r in results if r.is_bullish][:5],
            "top_bearish": [r.symbol for r in results if r.is_bearish][:5]
        }
