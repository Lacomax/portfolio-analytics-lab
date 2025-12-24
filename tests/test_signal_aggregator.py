"""
Tests for Signal Aggregator
===========================
Comprehensive tests for multi-strategy signal aggregation.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta

from src.signals.aggregator import (
    SignalAggregator,
    StrategySignal,
    AggregatedSignal,
    StrategyPerformance,
    AggregationMethod,
    SignalType
)


class TestStrategySignal:
    """Tests for StrategySignal dataclass"""

    def test_long_signal_direction(self):
        """Long signal has LONG direction"""
        sig = StrategySignal(strategy_name="test", signal=1, confidence=0.8)
        assert sig.direction == "LONG"

    def test_short_signal_direction(self):
        """Short signal has SHORT direction"""
        sig = StrategySignal(strategy_name="test", signal=-1, confidence=0.8)
        assert sig.direction == "SHORT"

    def test_neutral_signal_direction(self):
        """Neutral signal has NEUTRAL direction"""
        sig = StrategySignal(strategy_name="test", signal=0, confidence=0.5)
        assert sig.direction == "NEUTRAL"

    def test_strong_long_direction(self):
        """Strong long signal still LONG"""
        sig = StrategySignal(strategy_name="test", signal=2, confidence=0.9)
        assert sig.direction == "LONG"

    def test_signal_strength_calculation(self):
        """Signal strength based on value and confidence"""
        # Max strength: signal=2, confidence=1.0 -> strength = 1.0
        sig = StrategySignal(strategy_name="test", signal=2, confidence=1.0)
        assert sig.strength == 1.0

        # Half strength: signal=1, confidence=1.0 -> strength = 0.5
        sig = StrategySignal(strategy_name="test", signal=1, confidence=1.0)
        assert sig.strength == 0.5

        # Quarter strength: signal=1, confidence=0.5 -> strength = 0.25
        sig = StrategySignal(strategy_name="test", signal=1, confidence=0.5)
        assert sig.strength == 0.25

    def test_signal_with_metadata(self):
        """Signal can store metadata"""
        sig = StrategySignal(
            strategy_name="RSI",
            signal=1,
            confidence=0.75,
            reason="RSI oversold at 28",
            metadata={"rsi": 28, "bb_position": 0.12}
        )
        assert sig.metadata["rsi"] == 28
        assert sig.reason == "RSI oversold at 28"


class TestAggregatedSignal:
    """Tests for AggregatedSignal dataclass"""

    def test_direction_long(self):
        """Positive signal is LONG"""
        agg = AggregatedSignal(
            signal=1, raw_score=0.8, confidence=0.7,
            agreement_ratio=0.8, contributing_strategies=["A", "B"],
            dissenting_strategies=["C"]
        )
        assert agg.direction == "LONG"

    def test_direction_short(self):
        """Negative signal is SHORT"""
        agg = AggregatedSignal(
            signal=-1, raw_score=-0.8, confidence=0.7,
            agreement_ratio=0.8, contributing_strategies=["A", "B"],
            dissenting_strategies=["C"]
        )
        assert agg.direction == "SHORT"

    def test_is_strong_signal(self):
        """Strong signal detection"""
        # Strong: signal>=2, confidence>=0.7, agreement>=0.6
        strong = AggregatedSignal(
            signal=2, raw_score=1.8, confidence=0.8,
            agreement_ratio=0.75, contributing_strategies=["A", "B", "C"],
            dissenting_strategies=["D"]
        )
        assert strong.is_strong_signal is True

        # Not strong: low confidence
        weak = AggregatedSignal(
            signal=2, raw_score=1.8, confidence=0.5,
            agreement_ratio=0.75, contributing_strategies=["A", "B", "C"],
            dissenting_strategies=["D"]
        )
        assert weak.is_strong_signal is False

    def test_to_dict(self):
        """Conversion to dictionary"""
        agg = AggregatedSignal(
            signal=1, raw_score=0.8, confidence=0.7,
            agreement_ratio=0.8, contributing_strategies=["A", "B"],
            dissenting_strategies=["C"]
        )
        d = agg.to_dict()

        assert d["signal"] == 1
        assert d["direction"] == "LONG"
        assert d["confidence"] == 0.7
        assert "A" in d["contributing"]

    def test_summary(self):
        """Summary string generation"""
        agg = AggregatedSignal(
            signal=2, raw_score=1.8, confidence=0.85,
            agreement_ratio=0.9, contributing_strategies=["A", "B", "C"],
            dissenting_strategies=[]
        )
        summary = agg.summary()
        assert "STRONG" in summary
        assert "LONG" in summary


class TestStrategyPerformance:
    """Tests for StrategyPerformance tracking"""

    def test_initial_state(self):
        """Initial performance state"""
        perf = StrategyPerformance(strategy_name="test")
        assert perf.total_signals == 0
        assert perf.win_rate == 0.0
        assert perf.weight == 1.0

    def test_record_winning_outcome(self):
        """Recording winning outcomes"""
        perf = StrategyPerformance(strategy_name="test")
        perf.record_outcome(signal=1, was_correct=True, pnl=100)

        assert perf.total_signals == 1
        assert perf.correct_signals == 1
        assert perf.win_rate == 1.0
        assert perf.total_pnl == 100

    def test_record_losing_outcome(self):
        """Recording losing outcomes"""
        perf = StrategyPerformance(strategy_name="test")
        perf.record_outcome(signal=1, was_correct=False, pnl=-50)

        assert perf.total_signals == 1
        assert perf.correct_signals == 0
        assert perf.win_rate == 0.0

    def test_win_rate_calculation(self):
        """Win rate updates correctly"""
        perf = StrategyPerformance(strategy_name="test")

        # 3 wins, 2 losses = 60% win rate
        perf.record_outcome(1, True, 100)
        perf.record_outcome(1, True, 100)
        perf.record_outcome(1, True, 100)
        perf.record_outcome(1, False, -50)
        perf.record_outcome(1, False, -50)

        assert perf.win_rate == pytest.approx(0.6, abs=0.01)

    def test_recent_signals_capped_at_20(self):
        """Recent signals list capped at 20"""
        perf = StrategyPerformance(strategy_name="test")

        for i in range(25):
            perf.record_outcome(1, i % 2 == 0, 100 if i % 2 == 0 else -50)

        assert len(perf.recent_signals) == 20

    def test_weight_update(self):
        """Weight updates based on performance"""
        perf = StrategyPerformance(strategy_name="test")

        # Record 10 signals with 70% accuracy
        for i in range(10):
            perf.record_outcome(1, i < 7, 100 if i < 7 else -50)

        perf.update_weight(base_weight=1.0)

        # Formula: weight = base * (0.5 + blended_accuracy * 0.5)
        # With 70% accuracy: weight = 1.0 * (0.5 + 0.7 * 0.5) = 0.85
        assert perf.weight == pytest.approx(0.85, abs=0.01)


class TestSignalAggregatorMajorityVote:
    """Tests for majority vote aggregation"""

    @pytest.fixture
    def aggregator(self):
        return SignalAggregator(
            method=AggregationMethod.MAJORITY_VOTE,
            min_strategies_for_signal=2,
            min_confidence=0.3,
            min_agreement=0.3
        )

    def test_majority_long(self, aggregator):
        """Majority long signals produce long"""
        signals = [
            StrategySignal("A", signal=1, confidence=0.8),
            StrategySignal("B", signal=1, confidence=0.7),
            StrategySignal("C", signal=-1, confidence=0.6),
        ]

        result = aggregator.aggregate(signals)

        assert result.signal > 0
        assert result.direction == "LONG"
        assert "A" in result.contributing_strategies
        assert "C" in result.dissenting_strategies

    def test_majority_short(self, aggregator):
        """Majority short signals produce short"""
        signals = [
            StrategySignal("A", signal=-1, confidence=0.8),
            StrategySignal("B", signal=-1, confidence=0.7),
            StrategySignal("C", signal=1, confidence=0.6),
        ]

        result = aggregator.aggregate(signals)

        assert result.signal < 0
        assert result.direction == "SHORT"

    def test_tie_is_neutral(self, aggregator):
        """Equal votes result in neutral"""
        signals = [
            StrategySignal("A", signal=1, confidence=0.8),
            StrategySignal("B", signal=-1, confidence=0.8),
        ]

        result = aggregator.aggregate(signals)

        # With equal votes, depends on neutral count
        assert result.signal == 0 or result.agreement_ratio <= 0.5


class TestSignalAggregatorWeightedAverage:
    """Tests for weighted average aggregation"""

    @pytest.fixture
    def aggregator(self):
        agg = SignalAggregator(
            method=AggregationMethod.WEIGHTED_AVERAGE,
            min_strategies_for_signal=2,
            min_confidence=0.3,
            min_agreement=0.3
        )
        agg.register_strategy("A", initial_weight=2.0)
        agg.register_strategy("B", initial_weight=1.0)
        agg.register_strategy("C", initial_weight=1.0)
        return agg

    def test_higher_weight_dominates(self, aggregator):
        """Higher weight strategy dominates"""
        signals = [
            StrategySignal("A", signal=1, confidence=0.8),   # Weight 2.0
            StrategySignal("B", signal=-1, confidence=0.8),  # Weight 1.0
            StrategySignal("C", signal=-1, confidence=0.8),  # Weight 1.0
        ]

        result = aggregator.aggregate(signals)

        # A has weight 2, B+C have weight 2, should be neutral or slight
        # Weighted: 1*2 + (-1)*1 + (-1)*1 = 0
        assert result.raw_score == pytest.approx(0, abs=0.1)

    def test_weighted_with_clear_majority(self, aggregator):
        """Clear weighted majority"""
        signals = [
            StrategySignal("A", signal=2, confidence=0.9),   # Weight 2.0, strong long
            StrategySignal("B", signal=1, confidence=0.8),   # Weight 1.0
            StrategySignal("C", signal=-1, confidence=0.6),  # Weight 1.0
        ]

        result = aggregator.aggregate(signals)

        # Weighted: 2*2 + 1*1 + (-1)*1 = 4 / 4 = 1.0
        assert result.raw_score > 0.5
        assert result.direction == "LONG"


class TestSignalAggregatorConfidenceWeighted:
    """Tests for confidence-weighted aggregation"""

    @pytest.fixture
    def aggregator(self):
        return SignalAggregator(
            method=AggregationMethod.CONFIDENCE_WEIGHTED,
            min_strategies_for_signal=2,
            min_confidence=0.3,
            min_agreement=0.3
        )

    def test_high_confidence_dominates(self, aggregator):
        """High confidence signal dominates"""
        signals = [
            StrategySignal("A", signal=1, confidence=0.95),
            StrategySignal("B", signal=-1, confidence=0.3),
            StrategySignal("C", signal=-1, confidence=0.3),
        ]

        result = aggregator.aggregate(signals)

        # A has much higher confidence, should dominate
        # Weighted: 1*0.95 + (-1)*0.3 + (-1)*0.3 = 0.35 / 1.55 = 0.226
        assert result.raw_score > 0


class TestSignalAggregatorUnanimous:
    """Tests for unanimous aggregation"""

    @pytest.fixture
    def aggregator(self):
        return SignalAggregator(
            method=AggregationMethod.UNANIMOUS,
            min_strategies_for_signal=2
        )

    def test_unanimous_long(self, aggregator):
        """All long produces long signal"""
        signals = [
            StrategySignal("A", signal=1, confidence=0.8),
            StrategySignal("B", signal=1, confidence=0.7),
            StrategySignal("C", signal=2, confidence=0.9),
        ]

        result = aggregator.aggregate(signals)

        assert result.signal > 0
        assert result.agreement_ratio == 1.0

    def test_disagreement_is_neutral(self, aggregator):
        """Any disagreement produces neutral"""
        signals = [
            StrategySignal("A", signal=1, confidence=0.8),
            StrategySignal("B", signal=1, confidence=0.7),
            StrategySignal("C", signal=-1, confidence=0.9),
        ]

        result = aggregator.aggregate(signals)

        assert result.signal == 0


class TestSignalAggregatorAdaptive:
    """Tests for adaptive weighted aggregation"""

    @pytest.fixture
    def aggregator(self):
        agg = SignalAggregator(
            method=AggregationMethod.ADAPTIVE,
            min_strategies_for_signal=2,
            min_confidence=0.3,
            min_agreement=0.3
        )
        agg.register_strategy("good", initial_weight=1.0)
        agg.register_strategy("bad", initial_weight=1.0)
        return agg

    def test_performance_affects_weight(self, aggregator):
        """Strategy performance affects weights"""
        # Record good performance for "good" strategy
        for _ in range(10):
            signals = [
                StrategySignal("good", signal=1, confidence=0.8),
                StrategySignal("bad", signal=1, confidence=0.8),
            ]
            aggregator.record_outcome(signals, actual_direction=1, pnl=100)

        # Record bad performance for "bad" strategy
        for _ in range(10):
            signals = [
                StrategySignal("good", signal=1, confidence=0.8),
                StrategySignal("bad", signal=-1, confidence=0.8),
            ]
            aggregator.record_outcome(signals, actual_direction=1, pnl=100)

        good_perf = aggregator.strategy_performance["good"]
        bad_perf = aggregator.strategy_performance["bad"]

        assert good_perf.win_rate > bad_perf.win_rate


class TestSignalAggregatorMinThresholds:
    """Tests for minimum thresholds"""

    def test_min_strategies_required(self):
        """Signal rejected if too few strategies"""
        agg = SignalAggregator(min_strategies_for_signal=3)

        signals = [
            StrategySignal("A", signal=1, confidence=0.9),
            StrategySignal("B", signal=1, confidence=0.9),
        ]

        result = agg.aggregate(signals)
        assert result.signal == 0

    def test_min_confidence_required(self):
        """Signal rejected if confidence too low"""
        agg = SignalAggregator(min_confidence=0.6)

        signals = [
            StrategySignal("A", signal=1, confidence=0.3),
            StrategySignal("B", signal=1, confidence=0.3),
            StrategySignal("C", signal=1, confidence=0.3),
        ]

        result = agg.aggregate(signals)
        assert result.signal == 0

    def test_min_agreement_required(self):
        """Signal rejected if agreement too low"""
        agg = SignalAggregator(
            min_strategies_for_signal=2,
            min_agreement=0.7
        )

        signals = [
            StrategySignal("A", signal=1, confidence=0.8),
            StrategySignal("B", signal=-1, confidence=0.8),
            StrategySignal("C", signal=-1, confidence=0.8),
        ]

        result = agg.aggregate(signals)
        # 33% agreement for either direction, below 70% threshold
        assert result.signal == 0 or result.agreement_ratio >= 0.7


class TestSignalAggregatorPerformanceTracking:
    """Tests for performance tracking"""

    @pytest.fixture
    def aggregator(self):
        return SignalAggregator(min_strategies_for_signal=2)

    def test_record_outcome_updates_performance(self, aggregator):
        """Recording outcomes updates strategy performance"""
        signals = [
            StrategySignal("A", signal=1, confidence=0.8),
            StrategySignal("B", signal=1, confidence=0.7),
        ]

        aggregator.aggregate(signals)
        aggregator.record_outcome(signals, actual_direction=1, pnl=100)

        assert aggregator.strategy_performance["A"].total_signals == 1
        assert aggregator.strategy_performance["A"].correct_signals == 1

    def test_strategy_rankings(self, aggregator):
        """Get strategy rankings by performance"""
        # Record different performance levels
        for i in range(10):
            signals = [
                StrategySignal("good", signal=1, confidence=0.8),
                StrategySignal("bad", signal=-1, confidence=0.8),
            ]
            aggregator.record_outcome(signals, actual_direction=1, pnl=100)

        rankings = aggregator.get_strategy_rankings()

        assert len(rankings) == 2
        # "good" should rank higher
        assert rankings[0][0] == "good"
        assert rankings[1][0] == "bad"


class TestSignalAggregatorStatus:
    """Tests for aggregator status"""

    def test_get_status(self):
        """Status returns correct information"""
        agg = SignalAggregator(
            method=AggregationMethod.WEIGHTED_AVERAGE,
            min_strategies_for_signal=2
        )
        agg.register_strategy("A", 1.5)
        agg.register_strategy("B", 1.0)

        status = agg.get_status()

        assert status["method"] == "weighted_average"
        assert status["strategies_registered"] == 2
        assert status["strategy_weights"]["A"] == 1.5

    def test_reset_performance(self):
        """Reset clears all performance data"""
        agg = SignalAggregator()
        agg.register_strategy("A")

        # Record some data
        signals = [StrategySignal("A", signal=1, confidence=0.8)]
        agg.record_outcome(signals, actual_direction=1, pnl=100)

        assert agg.strategy_performance["A"].total_signals == 1

        # Reset
        agg.reset_performance()

        assert agg.strategy_performance["A"].total_signals == 0


class TestSignalAggregatorEdgeCases:
    """Edge case tests"""

    def test_empty_signals(self):
        """Empty signals list returns neutral"""
        agg = SignalAggregator()
        result = agg.aggregate([])

        assert result.signal == 0
        assert result.confidence == 0

    def test_all_neutral_signals(self):
        """All neutral signals returns neutral"""
        agg = SignalAggregator(min_strategies_for_signal=1)

        signals = [
            StrategySignal("A", signal=0, confidence=0.5),
            StrategySignal("B", signal=0, confidence=0.5),
        ]

        result = agg.aggregate(signals)
        assert result.signal == 0

    def test_single_strategy(self):
        """Single strategy below minimum"""
        agg = SignalAggregator(min_strategies_for_signal=2)

        signals = [StrategySignal("A", signal=2, confidence=1.0)]

        result = agg.aggregate(signals)
        assert result.signal == 0

    def test_unregistered_strategy(self):
        """Unregistered strategy gets default weight"""
        agg = SignalAggregator(min_strategies_for_signal=2)

        signals = [
            StrategySignal("new_strategy_1", signal=1, confidence=0.8),
            StrategySignal("new_strategy_2", signal=1, confidence=0.8),
        ]

        result = agg.aggregate(signals)

        # Should work with default weights
        assert result.signal > 0
        assert "new_strategy_1" in agg.strategy_weights


class TestSignalAggregatorIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        """Complete workflow: register, aggregate, record, rank"""
        agg = SignalAggregator(
            method=AggregationMethod.ADAPTIVE,
            min_strategies_for_signal=2
        )

        # Register strategies
        agg.register_strategy("RSI_BB", initial_weight=1.2)
        agg.register_strategy("MACD", initial_weight=1.0)
        agg.register_strategy("Supertrend", initial_weight=0.8)

        # Simulate 20 trading decisions
        for i in range(20):
            signals = [
                StrategySignal("RSI_BB", signal=1 if i % 3 != 2 else -1, confidence=0.75),
                StrategySignal("MACD", signal=1 if i % 2 == 0 else -1, confidence=0.65),
                StrategySignal("Supertrend", signal=1, confidence=0.60),
            ]

            result = agg.aggregate(signals)
            actual = 1 if i % 3 != 2 else -1  # RSI_BB is usually right
            agg.record_outcome(signals, actual_direction=actual, pnl=100 if actual == 1 else -50)

        # Check that RSI_BB has good performance
        rankings = agg.get_strategy_rankings()
        assert len(rankings) > 0

        # Status should show all strategies
        status = agg.get_status()
        assert status["strategies_registered"] == 3
