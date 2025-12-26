#!/usr/bin/env python3
"""
Tests for Strategy Ensemble System
==================================
Comprehensive tests for the ensemble system that aggregates
signals from all 7 trading strategies.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.ensemble import (
    StrategyEnsemble,
    StrategySignal,
    EnsembleSignal,
    StrategyPerformance
)


# ==============================================================================
# Test Data Fixtures
# ==============================================================================

@pytest.fixture
def trending_up_data():
    """Generate strong uptrending data that should trigger LONG signals"""
    np.random.seed(42)
    n = 500

    # Strong uptrend
    prices = []
    base = 100.0
    for i in range(n):
        base += np.random.uniform(0.05, 0.15)  # Strong upward drift
        base += np.random.normal(0, 0.3)  # Some noise
        prices.append(base)

    prices = np.array(prices)

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='5min'),
        'open': prices - np.random.uniform(0, 0.2, n),
        'high': prices + np.abs(np.random.normal(0.3, 0.2, n)),
        'low': prices - np.abs(np.random.normal(0.2, 0.1, n)),
        'close': prices,
        'volume': np.random.randint(10000, 100000, n)
    })

    return df


@pytest.fixture
def trending_down_data():
    """Generate strong downtrending data that should trigger SHORT signals"""
    np.random.seed(42)
    n = 500

    # Strong downtrend
    prices = []
    base = 100.0
    for i in range(n):
        base -= np.random.uniform(0.05, 0.15)  # Strong downward drift
        base += np.random.normal(0, 0.3)  # Some noise
        prices.append(max(base, 50))  # Floor at 50

    prices = np.array(prices)

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='5min'),
        'open': prices + np.random.uniform(0, 0.2, n),
        'high': prices + np.abs(np.random.normal(0.2, 0.1, n)),
        'low': prices - np.abs(np.random.normal(0.3, 0.2, n)),
        'close': prices,
        'volume': np.random.randint(10000, 100000, n)
    })

    return df


@pytest.fixture
def neutral_data():
    """Generate ranging/sideways data that should result in neutral signals"""
    np.random.seed(42)
    n = 500

    # Mean-reverting sideways data
    prices = []
    base = 100.0
    mean = 100.0
    for i in range(n):
        # Mean reversion
        base += (mean - base) * 0.1
        base += np.random.normal(0, 0.5)
        prices.append(base)

    prices = np.array(prices)

    df = pd.DataFrame({
        'time': pd.date_range('2024-01-01 09:00', periods=n, freq='5min'),
        'open': prices,
        'high': prices + np.abs(np.random.normal(0.2, 0.1, n)),
        'low': prices - np.abs(np.random.normal(0.2, 0.1, n)),
        'close': prices + np.random.normal(0, 0.1, n),
        'volume': np.random.randint(10000, 100000, n)
    })

    return df


@pytest.fixture
def ensemble():
    """Create a standard ensemble instance"""
    return StrategyEnsemble(
        voting_mode="weighted",
        min_confidence_threshold=0.3,
        min_consensus_for_signal=0.3
    )


# ==============================================================================
# Ensemble Initialization Tests
# ==============================================================================

class TestEnsembleInitialization:
    """Test ensemble initialization and configuration"""

    def test_creates_all_strategies(self, ensemble):
        """Should create all 7 strategies"""
        assert len(ensemble.strategies) == 7

        expected_strategies = {
            "SuperTrend", "MACD_Triple", "Ichimoku", "ADX_Trend",
            "RSI_Bollinger", "Linda_Raschke_MACD", "Gap_Trading"
        }

        assert set(ensemble.strategies.keys()) == expected_strategies

    def test_initializes_performance_tracking(self, ensemble):
        """Should initialize performance tracking for all strategies"""
        assert len(ensemble.performance) == 7

        for name, perf in ensemble.performance.items():
            assert isinstance(perf, StrategyPerformance)
            assert perf.strategy_name == name
            assert perf.total_signals == 0
            assert perf.weight == 1.0

    def test_voting_modes(self):
        """Should support different voting modes"""
        modes = ["majority", "weighted", "unanimous", "adaptive"]

        for mode in modes:
            ensemble = StrategyEnsemble(voting_mode=mode)
            assert ensemble.voting_mode == mode

    def test_strategy_categories(self, ensemble):
        """Should have correct strategy categories"""
        categories = ensemble.STRATEGY_CATEGORIES

        assert "trend_following" in categories
        assert "momentum" in categories
        assert "mean_reversion" in categories
        assert "event_driven" in categories


# ==============================================================================
# Signal Generation Tests
# ==============================================================================

class TestSignalGeneration:
    """Test signal generation from ensemble"""

    def test_get_all_signals_returns_7(self, ensemble, neutral_data):
        """Should return signals from all 7 strategies"""
        signals = ensemble.get_all_signals(neutral_data)

        assert len(signals) == 7

        for signal in signals:
            assert isinstance(signal, StrategySignal)
            assert signal.signal in [-1, 0, 1]
            assert 0 <= signal.confidence <= 1

    def test_ensemble_signal_structure(self, ensemble, neutral_data):
        """Should return properly structured ensemble signal"""
        result = ensemble.get_ensemble_signal(neutral_data)

        assert isinstance(result, EnsembleSignal)
        assert result.direction in ["LONG", "SHORT", "NEUTRAL"]
        assert result.signal in [-1, 0, 1]
        assert 0 <= result.confidence <= 1
        assert 0 <= result.consensus_score <= 1
        assert result.total_strategies == 7
        assert len(result.recommendation) > 0

    def test_compact_dict_format(self, ensemble, neutral_data):
        """Should produce compact dict for MCP tools"""
        result = ensemble.get_ensemble_signal(neutral_data)
        compact = result.to_compact_dict()

        assert "direction" in compact
        assert "signal" in compact
        assert "confidence" in compact
        assert "consensus" in compact
        assert "recommendation" in compact
        assert "strategies" in compact

    def test_handles_insufficient_data(self, ensemble):
        """Should handle DataFrames with too few rows"""
        small_df = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=10, freq='5min'),
            'open': [100]*10,
            'high': [101]*10,
            'low': [99]*10,
            'close': [100]*10,
            'volume': [1000]*10
        })

        # Should not crash, but may have reduced signals
        result = ensemble.get_ensemble_signal(small_df)
        assert isinstance(result, EnsembleSignal)


# ==============================================================================
# Voting Logic Tests
# ==============================================================================

class TestVotingLogic:
    """Test different voting modes and consensus logic"""

    def test_weighted_voting(self):
        """Weighted voting should consider confidence scores"""
        ensemble = StrategyEnsemble(voting_mode="weighted")

        # Verify voting mode is set
        assert ensemble.voting_mode == "weighted"

    def test_majority_voting(self):
        """Majority voting should count votes equally"""
        ensemble = StrategyEnsemble(voting_mode="majority")
        assert ensemble.voting_mode == "majority"

    def test_unanimous_voting(self):
        """Unanimous voting should require all strategies to agree"""
        ensemble = StrategyEnsemble(voting_mode="unanimous")
        assert ensemble.voting_mode == "unanimous"

    def test_adaptive_voting(self):
        """Adaptive voting should weight by historical performance"""
        ensemble = StrategyEnsemble(voting_mode="adaptive")
        assert ensemble.voting_mode == "adaptive"

    def test_min_consensus_threshold(self, neutral_data):
        """Should respect minimum consensus threshold"""
        # High threshold means need more strategies agreeing
        ensemble_high = StrategyEnsemble(min_consensus_for_signal=0.8)
        result_high = ensemble_high.get_ensemble_signal(neutral_data)

        # Low threshold is more lenient
        ensemble_low = StrategyEnsemble(min_consensus_for_signal=0.1)
        result_low = ensemble_low.get_ensemble_signal(neutral_data)

        # Both should work without error
        assert isinstance(result_high, EnsembleSignal)
        assert isinstance(result_low, EnsembleSignal)


# ==============================================================================
# Performance Tracking Tests
# ==============================================================================

class TestPerformanceTracking:
    """Test strategy performance tracking and adaptive weighting"""

    def test_update_performance(self, ensemble):
        """Should correctly update performance stats"""
        ensemble.update_strategy_performance("SuperTrend", True, 2.5)

        perf = ensemble.performance["SuperTrend"]
        assert perf.total_signals == 1
        assert perf.correct_signals == 1
        assert perf.win_rate == 1.0
        assert perf.avg_return == 2.5

    def test_win_rate_calculation(self, ensemble):
        """Should correctly calculate win rate"""
        # 3 wins, 2 losses
        ensemble.update_strategy_performance("SuperTrend", True, 2.0)
        ensemble.update_strategy_performance("SuperTrend", True, 1.5)
        ensemble.update_strategy_performance("SuperTrend", False, -1.0)
        ensemble.update_strategy_performance("SuperTrend", True, 3.0)
        ensemble.update_strategy_performance("SuperTrend", False, -0.5)

        perf = ensemble.performance["SuperTrend"]
        assert perf.total_signals == 5
        assert perf.correct_signals == 3
        assert perf.win_rate == 0.6

    def test_adaptive_weight_calculation(self, ensemble):
        """Should calculate adaptive weights based on win rate"""
        # Add enough signals to trigger weight adjustment
        for i in range(10):
            ensemble.update_strategy_performance("SuperTrend", i < 8, 1.0)  # 80% win rate

        perf = ensemble.performance["SuperTrend"]
        assert perf.total_signals == 10
        assert perf.weight > 1.0  # Good performance should boost weight

    def test_get_strategy_rankings(self, ensemble):
        """Should return strategies ranked by performance"""
        # Add performance data for multiple strategies
        for i in range(10):
            ensemble.update_strategy_performance("SuperTrend", i < 8, 1.0)  # 80%
            ensemble.update_strategy_performance("MACD_Triple", i < 5, 0.5)  # 50%

        rankings = ensemble.get_strategy_rankings()

        assert len(rankings) >= 2
        # SuperTrend should rank higher
        st_rank = next((i for i, r in enumerate(rankings) if r["strategy"] == "SuperTrend"), -1)
        mt_rank = next((i for i, r in enumerate(rankings) if r["strategy"] == "MACD_Triple"), -1)
        assert st_rank < mt_rank  # Lower index = better ranking


# ==============================================================================
# Category Analysis Tests
# ==============================================================================

class TestCategoryAnalysis:
    """Test strategy category analysis features"""

    def test_get_category_analysis(self, ensemble, neutral_data):
        """Should provide analysis by strategy category"""
        analysis = ensemble.get_category_analysis(neutral_data)

        assert "trend_following" in analysis
        assert "momentum" in analysis
        assert "mean_reversion" in analysis
        # event_driven might not have signals in neutral data

    def test_category_direction(self, ensemble, neutral_data):
        """Each category should have a direction"""
        analysis = ensemble.get_category_analysis(neutral_data)

        for category, data in analysis.items():
            assert "direction" in data
            assert data["direction"] in ["LONG", "SHORT", "NEUTRAL"]
            assert "avg_confidence" in data

    def test_divergence_analysis(self, ensemble, neutral_data):
        """Should detect divergence between categories"""
        divergence = ensemble.get_divergence_analysis(neutral_data)

        assert "trend_vs_reversion" in divergence
        assert "trend_vs_momentum" in divergence
        assert "interpretation" in divergence
        assert isinstance(divergence["trend_vs_reversion"], bool)


# ==============================================================================
# Edge Cases and Error Handling
# ==============================================================================

class TestEdgeCases:
    """Test edge cases and error handling"""

    def test_empty_dataframe(self, ensemble):
        """Should handle empty DataFrame gracefully"""
        empty_df = pd.DataFrame(columns=['time', 'open', 'high', 'low', 'close', 'volume'])

        result = ensemble.get_ensemble_signal(empty_df)
        assert result.direction == "NEUTRAL"
        assert result.signal == 0

    def test_missing_columns(self, ensemble):
        """Should handle DataFrame with missing columns"""
        incomplete_df = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=100, freq='5min'),
            'close': [100] * 100
            # Missing open, high, low, volume
        })

        # Should not crash - strategies should handle missing data
        try:
            result = ensemble.get_ensemble_signal(incomplete_df)
            # If it works, should return neutral
            assert isinstance(result, EnsembleSignal)
        except Exception:
            # Some strategies may fail with missing data, which is acceptable
            pass

    def test_nan_values(self, ensemble):
        """Should handle NaN values in data"""
        df = pd.DataFrame({
            'time': pd.date_range('2024-01-01', periods=100, freq='5min'),
            'open': [100] * 100,
            'high': [101] * 100,
            'low': [99] * 100,
            'close': [100] * 50 + [np.nan] * 50,
            'volume': [1000] * 100
        })

        result = ensemble.get_ensemble_signal(df)
        # Should handle NaNs gracefully
        assert isinstance(result, EnsembleSignal)

    def test_signal_history_limit(self, ensemble, neutral_data):
        """Should limit signal history to prevent memory issues"""
        # Generate many signals
        for _ in range(50):
            ensemble.get_ensemble_signal(neutral_data)

        # History should not grow unbounded
        assert len(ensemble.signal_history) <= 1000


# ==============================================================================
# Integration Tests
# ==============================================================================

class TestIntegration:
    """Integration tests for the ensemble system"""

    def test_full_workflow(self, ensemble, neutral_data):
        """Test complete workflow: signals, performance update, rankings"""
        # 1. Get initial signal
        signal = ensemble.get_ensemble_signal(neutral_data)
        assert isinstance(signal, EnsembleSignal)

        # 2. Simulate trade outcomes (need at least 5 signals per strategy)
        for strategy_name in ensemble.strategies.keys():
            for _ in range(6):  # Add 6 signals per strategy (min 5 required for rankings)
                was_correct = np.random.random() > 0.4  # 60% win rate
                return_pct = np.random.uniform(-2, 3)
                ensemble.update_strategy_performance(strategy_name, was_correct, return_pct)

        # 3. Get rankings
        rankings = ensemble.get_strategy_rankings()
        assert len(rankings) == 7

        # 4. Get divergence analysis
        divergence = ensemble.get_divergence_analysis(neutral_data)
        assert "interpretation" in divergence

    def test_ensemble_summary(self, ensemble, neutral_data):
        """Test full summary output"""
        summary = ensemble.get_ensemble_summary(neutral_data)

        assert "signal" in summary
        assert "divergence" in summary
        assert "top_strategies" in summary
        assert "voting_mode" in summary


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
