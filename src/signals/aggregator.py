"""
Signal Aggregator
=================
Combines signals from multiple trading strategies.

Provides:
- Multiple aggregation methods (majority vote, weighted, adaptive)
- Performance tracking per strategy
- Confidence-weighted combined signals
- Automatic weight adjustment based on historical performance
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from datetime import datetime
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class SignalType(Enum):
    """Trading signal types"""
    STRONG_SELL = -2
    SELL = -1
    NEUTRAL = 0
    BUY = 1
    STRONG_BUY = 2


class AggregationMethod(Enum):
    """Signal aggregation methods"""
    MAJORITY_VOTE = "majority_vote"       # Simple majority
    WEIGHTED_AVERAGE = "weighted_average"  # Weight by strategy performance
    CONFIDENCE_WEIGHTED = "confidence_weighted"  # Weight by signal confidence
    ADAPTIVE = "adaptive"                  # Adaptive weights based on recent performance
    UNANIMOUS = "unanimous"                # Only signal if all agree


@dataclass
class StrategySignal:
    """Signal from a single strategy"""
    strategy_name: str
    signal: int  # -2 to 2
    confidence: float  # 0 to 1
    timestamp: datetime = field(default_factory=datetime.now)
    reason: str = ""
    metadata: Dict = field(default_factory=dict)

    @property
    def direction(self) -> str:
        """Get signal direction as string"""
        if self.signal > 0:
            return "LONG"
        elif self.signal < 0:
            return "SHORT"
        return "NEUTRAL"

    @property
    def strength(self) -> float:
        """Signal strength (0 to 1) based on signal value and confidence"""
        return abs(self.signal) / 2 * self.confidence


@dataclass
class AggregatedSignal:
    """Aggregated signal from multiple strategies"""
    signal: int  # -2 to 2 (rounded)
    raw_score: float  # Continuous score before rounding
    confidence: float  # Overall confidence
    agreement_ratio: float  # Percentage of strategies agreeing
    contributing_strategies: List[str]
    dissenting_strategies: List[str]
    timestamp: datetime = field(default_factory=datetime.now)
    method: AggregationMethod = AggregationMethod.WEIGHTED_AVERAGE
    breakdown: Dict = field(default_factory=dict)

    @property
    def direction(self) -> str:
        """Get signal direction"""
        if self.signal > 0:
            return "LONG"
        elif self.signal < 0:
            return "SHORT"
        return "NEUTRAL"

    @property
    def is_strong_signal(self) -> bool:
        """Check if this is a strong signal"""
        return abs(self.signal) >= 2 and self.confidence >= 0.7 and self.agreement_ratio >= 0.6

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        return {
            "signal": self.signal,
            "direction": self.direction,
            "raw_score": round(self.raw_score, 3),
            "confidence": round(self.confidence, 3),
            "agreement": round(self.agreement_ratio, 3),
            "contributing": self.contributing_strategies,
            "dissenting": self.dissenting_strategies,
            "method": self.method.value,
            "is_strong": self.is_strong_signal,
            "timestamp": self.timestamp.isoformat()
        }

    def summary(self) -> str:
        """Human-readable summary"""
        strength = "STRONG " if self.is_strong_signal else ""
        return (
            f"{strength}{self.direction} (score={self.raw_score:.2f}, "
            f"conf={self.confidence:.1%}, agree={self.agreement_ratio:.1%})"
        )


@dataclass
class StrategyPerformance:
    """Performance metrics for a single strategy"""
    strategy_name: str
    total_signals: int = 0
    correct_signals: int = 0
    total_pnl: float = 0.0
    win_rate: float = 0.0
    avg_return: float = 0.0
    sharpe_ratio: float = 0.0
    recent_accuracy: float = 0.0  # Last 20 signals
    weight: float = 1.0  # Current weight in aggregation
    recent_signals: List[Tuple[int, bool]] = field(default_factory=list)

    def record_outcome(self, signal: int, was_correct: bool, pnl: float = 0.0):
        """Record signal outcome"""
        self.total_signals += 1
        if was_correct:
            self.correct_signals += 1
        self.total_pnl += pnl

        # Track recent signals for adaptive weighting
        self.recent_signals.append((signal, was_correct))
        if len(self.recent_signals) > 20:
            self.recent_signals.pop(0)

        # Update metrics
        self.win_rate = self.correct_signals / self.total_signals if self.total_signals > 0 else 0
        self.recent_accuracy = sum(1 for _, c in self.recent_signals if c) / len(self.recent_signals) if self.recent_signals else 0

    def update_weight(self, base_weight: float = 1.0, performance_factor: float = 0.5):
        """Update weight based on performance"""
        if self.total_signals < 5:
            self.weight = base_weight
        else:
            # Blend historical and recent performance
            blended_accuracy = 0.3 * self.win_rate + 0.7 * self.recent_accuracy
            # Scale weight: 0.5 at 40% accuracy, 1.0 at 50%, 1.5 at 60%
            self.weight = base_weight * (0.5 + blended_accuracy * performance_factor)


class SignalAggregator:
    """
    Aggregates signals from multiple trading strategies.

    Features:
    - Multiple aggregation methods
    - Performance-based weighting
    - Adaptive weight adjustment
    - Confidence scoring
    """

    def __init__(
        self,
        method: AggregationMethod = AggregationMethod.WEIGHTED_AVERAGE,
        min_strategies_for_signal: int = 2,
        min_confidence: float = 0.5,
        min_agreement: float = 0.5
    ):
        """
        Initialize signal aggregator.

        Args:
            method: Aggregation method to use
            min_strategies_for_signal: Minimum strategies required for signal
            min_confidence: Minimum confidence for signal
            min_agreement: Minimum agreement ratio for signal
        """
        self.method = method
        self.min_strategies = min_strategies_for_signal
        self.min_confidence = min_confidence
        self.min_agreement = min_agreement

        self.strategy_performance: Dict[str, StrategyPerformance] = {}
        self.strategy_weights: Dict[str, float] = {}
        self.signal_history: List[AggregatedSignal] = []

    def register_strategy(self, name: str, initial_weight: float = 1.0):
        """Register a strategy for tracking"""
        if name not in self.strategy_performance:
            self.strategy_performance[name] = StrategyPerformance(strategy_name=name)
        self.strategy_weights[name] = initial_weight

    def aggregate(self, signals: List[StrategySignal]) -> AggregatedSignal:
        """
        Aggregate multiple strategy signals.

        Args:
            signals: List of StrategySignal from different strategies

        Returns:
            AggregatedSignal with combined recommendation
        """
        if not signals:
            return self._neutral_signal("No signals provided")

        # Filter valid signals
        valid_signals = [s for s in signals if s.signal != 0]

        if len(valid_signals) < self.min_strategies:
            return self._neutral_signal(f"Only {len(valid_signals)} active signals (need {self.min_strategies})")

        # Ensure all strategies are registered
        for sig in signals:
            if sig.strategy_name not in self.strategy_weights:
                self.register_strategy(sig.strategy_name)

        # Aggregate based on method
        if self.method == AggregationMethod.MAJORITY_VOTE:
            result = self._majority_vote(signals)
        elif self.method == AggregationMethod.WEIGHTED_AVERAGE:
            result = self._weighted_average(signals)
        elif self.method == AggregationMethod.CONFIDENCE_WEIGHTED:
            result = self._confidence_weighted(signals)
        elif self.method == AggregationMethod.ADAPTIVE:
            result = self._adaptive_weighted(signals)
        elif self.method == AggregationMethod.UNANIMOUS:
            result = self._unanimous(signals)
        else:
            result = self._weighted_average(signals)

        # Apply minimum thresholds
        if result.confidence < self.min_confidence:
            result.signal = 0
            result.raw_score = 0

        if result.agreement_ratio < self.min_agreement:
            result.signal = 0
            result.raw_score = 0

        self.signal_history.append(result)
        return result

    def _majority_vote(self, signals: List[StrategySignal]) -> AggregatedSignal:
        """Simple majority vote"""
        long_count = sum(1 for s in signals if s.signal > 0)
        short_count = sum(1 for s in signals if s.signal < 0)
        neutral_count = sum(1 for s in signals if s.signal == 0)

        total = len(signals)

        if long_count > short_count and long_count > neutral_count:
            direction = 1
            agreement = long_count / total
            contributing = [s.strategy_name for s in signals if s.signal > 0]
            dissenting = [s.strategy_name for s in signals if s.signal <= 0]
        elif short_count > long_count and short_count > neutral_count:
            direction = -1
            agreement = short_count / total
            contributing = [s.strategy_name for s in signals if s.signal < 0]
            dissenting = [s.strategy_name for s in signals if s.signal >= 0]
        else:
            direction = 0
            agreement = neutral_count / total if neutral_count > 0 else 0
            contributing = [s.strategy_name for s in signals if s.signal == 0]
            dissenting = [s.strategy_name for s in signals if s.signal != 0]

        # Average confidence of contributing signals
        contrib_sigs = [s for s in signals if (s.signal > 0 and direction > 0) or (s.signal < 0 and direction < 0)]
        avg_confidence = np.mean([s.confidence for s in contrib_sigs]) if contrib_sigs else 0

        # Determine strength
        if direction != 0:
            strong_signals = [s for s in contrib_sigs if abs(s.signal) == 2]
            if len(strong_signals) > len(contrib_sigs) / 2:
                direction = direction * 2

        return AggregatedSignal(
            signal=direction,
            raw_score=float(direction) * agreement,
            confidence=avg_confidence,
            agreement_ratio=agreement,
            contributing_strategies=contributing,
            dissenting_strategies=dissenting,
            method=AggregationMethod.MAJORITY_VOTE,
            breakdown={"long": long_count, "short": short_count, "neutral": neutral_count}
        )

    def _weighted_average(self, signals: List[StrategySignal]) -> AggregatedSignal:
        """Weight by strategy base weights"""
        total_weight = 0
        weighted_signal = 0

        for sig in signals:
            weight = self.strategy_weights.get(sig.strategy_name, 1.0)
            weighted_signal += sig.signal * weight
            total_weight += weight

        raw_score = weighted_signal / total_weight if total_weight > 0 else 0

        # Determine direction and strength
        if raw_score > 0.5:
            signal = 2 if raw_score > 1.5 else 1
        elif raw_score < -0.5:
            signal = -2 if raw_score < -1.5 else -1
        else:
            signal = 0

        # Calculate agreement
        direction = np.sign(raw_score) if raw_score != 0 else 0
        agreeing = [s for s in signals if np.sign(s.signal) == direction]
        agreement = len(agreeing) / len(signals) if signals else 0

        # Average confidence weighted by contribution
        if agreeing:
            conf_weights = [self.strategy_weights.get(s.strategy_name, 1.0) * s.confidence for s in agreeing]
            avg_confidence = np.mean(conf_weights)
        else:
            avg_confidence = 0

        contributing = [s.strategy_name for s in signals if np.sign(s.signal) == direction]
        dissenting = [s.strategy_name for s in signals if np.sign(s.signal) != direction]

        return AggregatedSignal(
            signal=signal,
            raw_score=raw_score,
            confidence=avg_confidence,
            agreement_ratio=agreement,
            contributing_strategies=contributing,
            dissenting_strategies=dissenting,
            method=AggregationMethod.WEIGHTED_AVERAGE,
            breakdown={"weighted_score": raw_score, "total_weight": total_weight}
        )

    def _confidence_weighted(self, signals: List[StrategySignal]) -> AggregatedSignal:
        """Weight by signal confidence"""
        total_confidence = 0
        weighted_signal = 0

        for sig in signals:
            weighted_signal += sig.signal * sig.confidence
            total_confidence += sig.confidence

        raw_score = weighted_signal / total_confidence if total_confidence > 0 else 0

        # Determine signal
        if raw_score > 0.5:
            signal = 2 if raw_score > 1.5 else 1
        elif raw_score < -0.5:
            signal = -2 if raw_score < -1.5 else -1
        else:
            signal = 0

        # Agreement
        direction = np.sign(raw_score) if raw_score != 0 else 0
        agreeing = [s for s in signals if np.sign(s.signal) == direction]
        agreement = len(agreeing) / len(signals) if signals else 0

        # Confidence is the max of agreeing signals
        avg_confidence = max([s.confidence for s in agreeing]) if agreeing else 0

        contributing = [s.strategy_name for s in signals if np.sign(s.signal) == direction]
        dissenting = [s.strategy_name for s in signals if np.sign(s.signal) != direction]

        return AggregatedSignal(
            signal=signal,
            raw_score=raw_score,
            confidence=avg_confidence,
            agreement_ratio=agreement,
            contributing_strategies=contributing,
            dissenting_strategies=dissenting,
            method=AggregationMethod.CONFIDENCE_WEIGHTED,
            breakdown={"confidence_weighted_score": raw_score}
        )

    def _adaptive_weighted(self, signals: List[StrategySignal]) -> AggregatedSignal:
        """Weight by recent strategy performance"""
        # Update weights based on performance
        for name, perf in self.strategy_performance.items():
            perf.update_weight(base_weight=self.strategy_weights.get(name, 1.0))

        total_weight = 0
        weighted_signal = 0

        for sig in signals:
            perf = self.strategy_performance.get(sig.strategy_name)
            weight = perf.weight if perf else 1.0
            weighted_signal += sig.signal * weight * sig.confidence
            total_weight += weight

        raw_score = weighted_signal / total_weight if total_weight > 0 else 0

        # Determine signal
        if raw_score > 0.5:
            signal = 2 if raw_score > 1.5 else 1
        elif raw_score < -0.5:
            signal = -2 if raw_score < -1.5 else -1
        else:
            signal = 0

        # Agreement
        direction = np.sign(raw_score) if raw_score != 0 else 0
        agreeing = [s for s in signals if np.sign(s.signal) == direction]
        agreement = len(agreeing) / len(signals) if signals else 0

        avg_confidence = np.mean([s.confidence for s in agreeing]) if agreeing else 0

        contributing = [s.strategy_name for s in signals if np.sign(s.signal) == direction]
        dissenting = [s.strategy_name for s in signals if np.sign(s.signal) != direction]

        return AggregatedSignal(
            signal=signal,
            raw_score=raw_score,
            confidence=avg_confidence,
            agreement_ratio=agreement,
            contributing_strategies=contributing,
            dissenting_strategies=dissenting,
            method=AggregationMethod.ADAPTIVE,
            breakdown={
                "adaptive_weights": {n: p.weight for n, p in self.strategy_performance.items()},
                "raw_score": raw_score
            }
        )

    def _unanimous(self, signals: List[StrategySignal]) -> AggregatedSignal:
        """Only signal if all strategies agree"""
        active_signals = [s for s in signals if s.signal != 0]

        if not active_signals:
            return self._neutral_signal("No active signals")

        directions = [np.sign(s.signal) for s in active_signals]

        if len(set(directions)) == 1:
            # All agree
            direction = directions[0]
            avg_signal = np.mean([s.signal for s in active_signals])
            signal = int(np.round(avg_signal))
            confidence = np.mean([s.confidence for s in active_signals])

            return AggregatedSignal(
                signal=signal,
                raw_score=avg_signal,
                confidence=confidence,
                agreement_ratio=1.0,
                contributing_strategies=[s.strategy_name for s in active_signals],
                dissenting_strategies=[],
                method=AggregationMethod.UNANIMOUS,
                breakdown={"unanimous": True, "direction": int(direction)}
            )
        else:
            # Disagreement
            return self._neutral_signal("Strategies disagree")

    def _neutral_signal(self, reason: str) -> AggregatedSignal:
        """Return neutral signal"""
        return AggregatedSignal(
            signal=0,
            raw_score=0,
            confidence=0,
            agreement_ratio=0,
            contributing_strategies=[],
            dissenting_strategies=[],
            method=self.method,
            breakdown={"reason": reason}
        )

    def record_outcome(self, signals: List[StrategySignal], actual_direction: int, pnl: float = 0.0):
        """
        Record the outcome of signals for performance tracking.

        Args:
            signals: The signals that were generated
            actual_direction: What actually happened (1=up, -1=down, 0=flat)
            pnl: Actual P&L if a trade was taken
        """
        for sig in signals:
            if sig.strategy_name not in self.strategy_performance:
                self.register_strategy(sig.strategy_name)

            perf = self.strategy_performance[sig.strategy_name]
            was_correct = np.sign(sig.signal) == actual_direction if sig.signal != 0 else actual_direction == 0
            perf.record_outcome(sig.signal, was_correct, pnl if was_correct else -abs(pnl))

    def get_strategy_rankings(self) -> List[Tuple[str, float, float]]:
        """
        Get strategies ranked by performance.

        Returns:
            List of (strategy_name, win_rate, recent_accuracy)
        """
        rankings = []
        for name, perf in self.strategy_performance.items():
            if perf.total_signals >= 5:  # Minimum signals for ranking
                rankings.append((name, perf.win_rate, perf.recent_accuracy))

        return sorted(rankings, key=lambda x: (x[2], x[1]), reverse=True)

    def get_status(self) -> Dict:
        """Get aggregator status"""
        return {
            "method": self.method.value,
            "strategies_registered": len(self.strategy_weights),
            "min_strategies": self.min_strategies,
            "min_confidence": self.min_confidence,
            "min_agreement": self.min_agreement,
            "signal_history_count": len(self.signal_history),
            "strategy_weights": dict(self.strategy_weights),
            "strategy_performance": {
                name: {
                    "total_signals": perf.total_signals,
                    "win_rate": round(perf.win_rate, 3),
                    "recent_accuracy": round(perf.recent_accuracy, 3),
                    "current_weight": round(perf.weight, 3)
                }
                for name, perf in self.strategy_performance.items()
            }
        }

    def reset_performance(self):
        """Reset all performance tracking"""
        for perf in self.strategy_performance.values():
            perf.total_signals = 0
            perf.correct_signals = 0
            perf.total_pnl = 0.0
            perf.win_rate = 0.0
            perf.recent_accuracy = 0.0
            perf.recent_signals = []
            perf.weight = 1.0
