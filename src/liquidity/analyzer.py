"""
Liquidity Analysis Implementation
=================================
Market liquidity metrics and execution quality analysis.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Tuple, Any
import numpy as np
from collections import deque


class LiquidityLevel(Enum):
    """Liquidity classification levels"""
    VERY_HIGH = "very_high"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"
    VERY_LOW = "very_low"


@dataclass
class SpreadMetrics:
    """Bid-ask spread metrics"""
    timestamp: datetime
    bid: float
    ask: float
    mid: float
    spread_abs: float  # Absolute spread
    spread_bps: float  # Spread in basis points
    spread_pct: float  # Spread as percentage

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "bid": self.bid,
            "ask": self.ask,
            "mid": self.mid,
            "spread_abs": self.spread_abs,
            "spread_bps": self.spread_bps,
            "spread_pct": self.spread_pct,
        }


@dataclass
class LiquidityScore:
    """Overall liquidity assessment"""
    timestamp: datetime
    score: float  # 0-100
    level: LiquidityLevel
    spread_component: float
    volume_component: float
    depth_component: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "score": self.score,
            "level": self.level.value,
            "spread_component": self.spread_component,
            "volume_component": self.volume_component,
            "depth_component": self.depth_component,
        }


@dataclass
class MarketImpact:
    """Market impact estimation"""
    timestamp: datetime
    order_size: int
    expected_impact_pct: float
    expected_slippage: float
    recommended_algo: str
    urgency: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "order_size": self.order_size,
            "expected_impact_pct": self.expected_impact_pct,
            "expected_slippage": self.expected_slippage,
            "recommended_algo": self.recommended_algo,
            "urgency": self.urgency,
        }


@dataclass
class ExecutionQuality:
    """Trade execution quality metrics"""
    timestamp: datetime
    fill_price: float
    arrival_price: float
    vwap: float
    implementation_shortfall: float
    slippage_bps: float
    quality_score: float  # 0-100

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "fill_price": self.fill_price,
            "arrival_price": self.arrival_price,
            "vwap": self.vwap,
            "implementation_shortfall": self.implementation_shortfall,
            "slippage_bps": self.slippage_bps,
            "quality_score": self.quality_score,
        }


class SpreadAnalyzer:
    """
    Bid-Ask Spread Analyzer

    Tracks and analyzes bid-ask spreads for liquidity assessment.
    """

    def __init__(self, window: int = 100):
        """
        Args:
            window: Number of quotes to track
        """
        self.window = window
        self.spreads: deque = deque(maxlen=window)
        self.history: List[SpreadMetrics] = []

    def update(
        self,
        bid: float,
        ask: float,
        timestamp: Optional[datetime] = None
    ) -> SpreadMetrics:
        """
        Update with new quote data.

        Args:
            bid: Bid price
            ask: Ask price
            timestamp: Quote timestamp

        Returns:
            SpreadMetrics for current quote
        """
        ts = timestamp or datetime.now()

        mid = (bid + ask) / 2
        spread_abs = ask - bid
        spread_pct = (spread_abs / mid) * 100 if mid > 0 else 0.0
        spread_bps = spread_pct * 100  # Basis points

        metrics = SpreadMetrics(
            timestamp=ts,
            bid=bid,
            ask=ask,
            mid=mid,
            spread_abs=spread_abs,
            spread_bps=spread_bps,
            spread_pct=spread_pct,
        )

        self.spreads.append(spread_bps)
        self.history.append(metrics)

        return metrics

    def get_average_spread(self) -> float:
        """Get average spread in basis points"""
        if not self.spreads:
            return 0.0
        return np.mean(list(self.spreads))

    def get_spread_volatility(self) -> float:
        """Get spread volatility"""
        if len(self.spreads) < 2:
            return 0.0
        return np.std(list(self.spreads))

    def get_spread_percentile(self, current_spread: float) -> float:
        """Get percentile of current spread vs history"""
        if not self.spreads:
            return 50.0
        return sum(s <= current_spread for s in self.spreads) / len(self.spreads) * 100

    def is_spread_widening(self, lookback: int = 10) -> bool:
        """Check if spread is widening"""
        if len(self.spreads) < lookback:
            return False

        recent = list(self.spreads)[-lookback:]
        first_half = np.mean(recent[:lookback//2])
        second_half = np.mean(recent[lookback//2:])

        return second_half > first_half * 1.1  # 10% wider

    def reset(self):
        """Reset analyzer"""
        self.spreads.clear()
        self.history.clear()


class DepthEstimator:
    """
    Market Depth Estimator

    Estimates market depth from volume and price impact.
    """

    def __init__(
        self,
        window: int = 50,
        adv_period: int = 20
    ):
        """
        Args:
            window: Analysis window
            adv_period: Average daily volume period
        """
        self.window = window
        self.adv_period = adv_period

        self.volumes: deque = deque(maxlen=adv_period)
        self.prices: deque = deque(maxlen=window)
        self.trades: List[Dict[str, Any]] = []

    def update(
        self,
        price: float,
        volume: int,
        timestamp: Optional[datetime] = None
    ):
        """
        Update with new trade data.

        Args:
            price: Trade price
            volume: Trade volume
            timestamp: Trade timestamp
        """
        ts = timestamp or datetime.now()

        self.prices.append(price)
        self.volumes.append(volume)
        self.trades.append({
            "timestamp": ts,
            "price": price,
            "volume": volume,
        })

    def get_adv(self) -> float:
        """Get Average Daily Volume"""
        if not self.volumes:
            return 0.0
        return np.mean(list(self.volumes))

    def get_depth_estimate(self) -> float:
        """
        Estimate market depth as multiple of ADV.

        Returns:
            Estimated depth (volume that can be traded
            with minimal impact)
        """
        adv = self.get_adv()
        if adv == 0:
            return 0.0

        # Estimate based on price stability
        if len(self.prices) < 10:
            return adv * 0.1  # Conservative

        price_volatility = np.std(list(self.prices)) / np.mean(list(self.prices))

        # Lower volatility = more depth
        if price_volatility < 0.001:
            depth_factor = 0.2
        elif price_volatility < 0.005:
            depth_factor = 0.1
        elif price_volatility < 0.01:
            depth_factor = 0.05
        else:
            depth_factor = 0.02

        return adv * depth_factor

    def estimate_liquidity_level(self) -> LiquidityLevel:
        """Classify liquidity level based on depth"""
        adv = self.get_adv()

        if adv >= 10_000_000:  # 10M+ shares
            return LiquidityLevel.VERY_HIGH
        elif adv >= 1_000_000:  # 1M+
            return LiquidityLevel.HIGH
        elif adv >= 100_000:  # 100K+
            return LiquidityLevel.NORMAL
        elif adv >= 10_000:  # 10K+
            return LiquidityLevel.LOW
        else:
            return LiquidityLevel.VERY_LOW

    def reset(self):
        """Reset estimator"""
        self.volumes.clear()
        self.prices.clear()
        self.trades.clear()


class MarketImpactModel:
    """
    Market Impact Model

    Estimates expected market impact for different order sizes.
    Uses square-root market impact model.
    """

    def __init__(
        self,
        volatility: float = 0.02,
        participation_rate: float = 0.1
    ):
        """
        Args:
            volatility: Daily volatility estimate
            participation_rate: Expected participation rate
        """
        self.volatility = volatility
        self.participation_rate = participation_rate

    def estimate_impact(
        self,
        order_size: int,
        adv: float,
        price: float,
        is_buy: bool = True,
        urgency: str = "normal"
    ) -> MarketImpact:
        """
        Estimate market impact for an order.

        Args:
            order_size: Order size in shares
            adv: Average daily volume
            price: Current price
            is_buy: Buy order (vs sell)
            urgency: "low", "normal", "high"

        Returns:
            MarketImpact estimate
        """
        if adv == 0:
            adv = 1  # Prevent division by zero

        # Participation rate (how much of volume we'll consume)
        participation = order_size / adv

        # Square-root impact model: Impact = sigma * sqrt(Q/V)
        impact_pct = self.volatility * np.sqrt(participation) * 100

        # Adjust for urgency
        if urgency == "high":
            impact_pct *= 1.5
        elif urgency == "low":
            impact_pct *= 0.7

        # Calculate expected slippage
        slippage = price * (impact_pct / 100)
        if not is_buy:
            slippage = -slippage

        # Recommend algorithm based on participation
        if participation > 0.5:
            algo = "TWAP"  # Time-weighted for large orders
        elif participation > 0.2:
            algo = "VWAP"  # Volume-weighted for medium
        elif participation > 0.05:
            algo = "IS"    # Implementation shortfall
        else:
            algo = "DMA"   # Direct market access for small

        return MarketImpact(
            timestamp=datetime.now(),
            order_size=order_size,
            expected_impact_pct=impact_pct,
            expected_slippage=slippage,
            recommended_algo=algo,
            urgency=urgency,
        )

    def estimate_optimal_horizon(
        self,
        order_size: int,
        adv: float
    ) -> int:
        """
        Estimate optimal trading horizon in minutes.

        Args:
            order_size: Order size
            adv: Average daily volume

        Returns:
            Recommended trading horizon in minutes
        """
        participation = order_size / adv if adv > 0 else 1

        if participation > 0.5:
            return 390  # Full day
        elif participation > 0.2:
            return 195  # Half day
        elif participation > 0.1:
            return 60   # 1 hour
        elif participation > 0.05:
            return 30   # 30 minutes
        else:
            return 5    # Quick execution


class LiquidityRiskAnalyzer:
    """
    Liquidity Risk Analyzer

    Assesses and monitors liquidity risk.
    """

    def __init__(
        self,
        spread_threshold_bps: float = 50.0,
        volume_threshold_pct: float = 20.0
    ):
        """
        Args:
            spread_threshold_bps: Spread threshold for illiquidity
            volume_threshold_pct: Volume drop threshold
        """
        self.spread_threshold_bps = spread_threshold_bps
        self.volume_threshold_pct = volume_threshold_pct

        self.spread_history: deque = deque(maxlen=100)
        self.volume_history: deque = deque(maxlen=50)
        self.alerts: List[Dict[str, Any]] = []

    def update(
        self,
        spread_bps: float,
        volume: int,
        timestamp: Optional[datetime] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Update with new data and check for liquidity risk.

        Args:
            spread_bps: Current spread in basis points
            volume: Current volume
            timestamp: Current timestamp

        Returns:
            Alert dict if risk detected, else None
        """
        ts = timestamp or datetime.now()

        self.spread_history.append(spread_bps)
        self.volume_history.append(volume)

        alert = None

        # Check for spread widening
        if spread_bps > self.spread_threshold_bps:
            alert = {
                "timestamp": ts,
                "type": "spread_warning",
                "message": f"Spread widened to {spread_bps:.1f} bps",
                "severity": "high" if spread_bps > self.spread_threshold_bps * 2 else "medium",
            }

        # Check for volume drop
        if len(self.volume_history) >= 20:
            avg_volume = np.mean(list(self.volume_history)[-20:])
            if avg_volume > 0:
                current_ratio = volume / avg_volume
                if current_ratio < (self.volume_threshold_pct / 100):
                    alert = {
                        "timestamp": ts,
                        "type": "volume_warning",
                        "message": f"Volume dropped to {current_ratio*100:.1f}% of average",
                        "severity": "high" if current_ratio < 0.1 else "medium",
                    }

        if alert:
            self.alerts.append(alert)

        return alert

    def get_liquidity_var(self, confidence: float = 0.95) -> float:
        """
        Calculate liquidity-adjusted VaR.

        Args:
            confidence: VaR confidence level

        Returns:
            Additional VaR from liquidity risk (in bps)
        """
        if len(self.spread_history) < 10:
            return 0.0

        spreads = list(self.spread_history)
        percentile = np.percentile(spreads, confidence * 100)

        return percentile

    def is_stressed(self) -> bool:
        """Check if market is in liquidity stress"""
        if len(self.spread_history) < 10:
            return False

        recent_spreads = list(self.spread_history)[-10:]
        avg_spread = np.mean(recent_spreads)

        return avg_spread > self.spread_threshold_bps

    def get_recent_alerts(self, count: int = 10) -> List[Dict[str, Any]]:
        """Get recent liquidity alerts"""
        return self.alerts[-count:]

    def reset(self):
        """Reset analyzer"""
        self.spread_history.clear()
        self.volume_history.clear()
        self.alerts.clear()


class ExecutionAnalyzer:
    """
    Execution Quality Analyzer

    Analyzes trade execution quality and tracks performance.
    """

    def __init__(self):
        self.executions: List[ExecutionQuality] = []

    def analyze_execution(
        self,
        fill_price: float,
        arrival_price: float,
        order_size: int,
        vwap: float,
        side: str = "buy",
        timestamp: Optional[datetime] = None
    ) -> ExecutionQuality:
        """
        Analyze a completed execution.

        Args:
            fill_price: Average fill price
            arrival_price: Price at order arrival
            order_size: Order size
            vwap: VWAP during execution
            side: "buy" or "sell"
            timestamp: Execution timestamp

        Returns:
            ExecutionQuality metrics
        """
        ts = timestamp or datetime.now()

        # Implementation shortfall
        if side == "buy":
            shortfall = (fill_price - arrival_price) / arrival_price * 100
        else:
            shortfall = (arrival_price - fill_price) / arrival_price * 100

        # Slippage vs VWAP
        if side == "buy":
            slippage_bps = (fill_price - vwap) / vwap * 10000
        else:
            slippage_bps = (vwap - fill_price) / vwap * 10000

        # Quality score (100 = beat VWAP, 0 = significant slippage)
        if slippage_bps <= 0:
            quality_score = 100
        elif slippage_bps < 10:
            quality_score = 80
        elif slippage_bps < 25:
            quality_score = 60
        elif slippage_bps < 50:
            quality_score = 40
        else:
            quality_score = max(0, 20 - slippage_bps / 10)

        execution = ExecutionQuality(
            timestamp=ts,
            fill_price=fill_price,
            arrival_price=arrival_price,
            vwap=vwap,
            implementation_shortfall=shortfall,
            slippage_bps=slippage_bps,
            quality_score=quality_score,
        )

        self.executions.append(execution)
        return execution

    def get_average_quality(self) -> float:
        """Get average execution quality score"""
        if not self.executions:
            return 0.0
        return np.mean([e.quality_score for e in self.executions])

    def get_average_slippage(self) -> float:
        """Get average slippage in basis points"""
        if not self.executions:
            return 0.0
        return np.mean([e.slippage_bps for e in self.executions])

    def get_execution_stats(self) -> Dict[str, Any]:
        """Get execution statistics"""
        if not self.executions:
            return {
                "count": 0,
                "avg_quality": 0.0,
                "avg_slippage_bps": 0.0,
                "beat_vwap_pct": 0.0,
            }

        beat_vwap = sum(1 for e in self.executions if e.slippage_bps <= 0)

        return {
            "count": len(self.executions),
            "avg_quality": self.get_average_quality(),
            "avg_slippage_bps": self.get_average_slippage(),
            "beat_vwap_pct": beat_vwap / len(self.executions) * 100,
        }

    def reset(self):
        """Reset analyzer"""
        self.executions.clear()


class LiquidityAnalyzer:
    """
    Comprehensive Liquidity Analyzer

    Combines all liquidity analysis components.
    """

    def __init__(
        self,
        volatility: float = 0.02,
        spread_window: int = 100,
        adv_period: int = 20
    ):
        """
        Args:
            volatility: Daily volatility estimate
            spread_window: Spread analysis window
            adv_period: ADV calculation period
        """
        self.spread_analyzer = SpreadAnalyzer(window=spread_window)
        self.depth_estimator = DepthEstimator(adv_period=adv_period)
        self.impact_model = MarketImpactModel(volatility=volatility)
        self.risk_analyzer = LiquidityRiskAnalyzer()
        self.execution_analyzer = ExecutionAnalyzer()

        self.last_score: Optional[LiquidityScore] = None

    def update(
        self,
        bid: float,
        ask: float,
        price: float,
        volume: int,
        timestamp: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Update all analyzers with new data.

        Args:
            bid: Current bid
            ask: Current ask
            price: Last trade price
            volume: Current volume
            timestamp: Current timestamp

        Returns:
            Analysis results dict
        """
        ts = timestamp or datetime.now()

        # Update components
        spread = self.spread_analyzer.update(bid, ask, ts)
        self.depth_estimator.update(price, volume, ts)
        alert = self.risk_analyzer.update(spread.spread_bps, volume, ts)

        # Calculate liquidity score
        score = self._calculate_score(spread, ts)
        self.last_score = score

        return {
            "timestamp": ts,
            "spread": spread.to_dict(),
            "liquidity_score": score.to_dict(),
            "adv": self.depth_estimator.get_adv(),
            "depth_estimate": self.depth_estimator.get_depth_estimate(),
            "liquidity_level": self.depth_estimator.estimate_liquidity_level().value,
            "is_stressed": self.risk_analyzer.is_stressed(),
            "alert": alert,
        }

    def _calculate_score(
        self,
        spread: SpreadMetrics,
        timestamp: datetime
    ) -> LiquidityScore:
        """Calculate composite liquidity score"""
        # Spread component (lower spread = higher score)
        if spread.spread_bps < 5:
            spread_score = 100
        elif spread.spread_bps < 10:
            spread_score = 80
        elif spread.spread_bps < 25:
            spread_score = 60
        elif spread.spread_bps < 50:
            spread_score = 40
        elif spread.spread_bps < 100:
            spread_score = 20
        else:
            spread_score = 0

        # Volume component
        level = self.depth_estimator.estimate_liquidity_level()
        volume_scores = {
            LiquidityLevel.VERY_HIGH: 100,
            LiquidityLevel.HIGH: 80,
            LiquidityLevel.NORMAL: 60,
            LiquidityLevel.LOW: 40,
            LiquidityLevel.VERY_LOW: 20,
        }
        volume_score = volume_scores.get(level, 50)

        # Depth component
        adv = self.depth_estimator.get_adv()
        depth = self.depth_estimator.get_depth_estimate()
        if adv > 0:
            depth_ratio = depth / adv
            depth_score = min(100, depth_ratio * 500)
        else:
            depth_score = 0

        # Composite score
        total_score = (
            spread_score * 0.4 +
            volume_score * 0.4 +
            depth_score * 0.2
        )

        # Determine level
        if total_score >= 80:
            level = LiquidityLevel.VERY_HIGH
        elif total_score >= 65:
            level = LiquidityLevel.HIGH
        elif total_score >= 45:
            level = LiquidityLevel.NORMAL
        elif total_score >= 25:
            level = LiquidityLevel.LOW
        else:
            level = LiquidityLevel.VERY_LOW

        return LiquidityScore(
            timestamp=timestamp,
            score=total_score,
            level=level,
            spread_component=spread_score,
            volume_component=volume_score,
            depth_component=depth_score,
        )

    def estimate_impact(
        self,
        order_size: int,
        price: float,
        is_buy: bool = True,
        urgency: str = "normal"
    ) -> MarketImpact:
        """Estimate market impact for an order"""
        adv = self.depth_estimator.get_adv()
        return self.impact_model.estimate_impact(
            order_size, adv, price, is_buy, urgency
        )

    def analyze_execution(
        self,
        fill_price: float,
        arrival_price: float,
        order_size: int,
        vwap: float,
        side: str = "buy"
    ) -> ExecutionQuality:
        """Analyze an execution"""
        return self.execution_analyzer.analyze_execution(
            fill_price, arrival_price, order_size, vwap, side
        )

    def get_summary(self) -> Dict[str, Any]:
        """Get comprehensive liquidity summary"""
        execution_stats = self.execution_analyzer.get_execution_stats()

        return {
            "current_score": self.last_score.to_dict() if self.last_score else None,
            "average_spread_bps": self.spread_analyzer.get_average_spread(),
            "spread_volatility": self.spread_analyzer.get_spread_volatility(),
            "is_spread_widening": self.spread_analyzer.is_spread_widening(),
            "adv": self.depth_estimator.get_adv(),
            "depth_estimate": self.depth_estimator.get_depth_estimate(),
            "liquidity_level": self.depth_estimator.estimate_liquidity_level().value,
            "liquidity_var_bps": self.risk_analyzer.get_liquidity_var(),
            "is_stressed": self.risk_analyzer.is_stressed(),
            "execution_stats": execution_stats,
        }

    def reset(self):
        """Reset all analyzers"""
        self.spread_analyzer.reset()
        self.depth_estimator.reset()
        self.risk_analyzer.reset()
        self.execution_analyzer.reset()
        self.last_score = None
