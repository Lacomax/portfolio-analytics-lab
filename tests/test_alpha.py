"""
Tests for Alpha Model module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from typing import List, Dict

from src.alpha import (
    AlphaModel,
    AlphaSignal,
    AlphaScore,
    SignalWeight,
    CombinationMethod,
    AlphaConfig,
    SignalMetrics,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def model():
    """Create default alpha model."""
    return AlphaModel()


@pytest.fixture
def configured_model():
    """Create configured alpha model."""
    config = AlphaConfig(
        combination_method=CombinationMethod.CUSTOM_WEIGHT,
        normalize_scores=True,
        min_signals_required=1,
        decay_enabled=True,
    )
    return AlphaModel(config=config)


@pytest.fixture
def model_with_sources(model):
    """Create model with registered sources."""
    model.register_signal_source("momentum", weight=1.5)
    model.register_signal_source("mean_reversion", weight=1.0)
    model.register_signal_source("sentiment", weight=0.5)
    return model


# =============================================================================
# AlphaSignal Tests
# =============================================================================


class TestAlphaSignal:
    """Tests for AlphaSignal class."""

    def test_create_signal(self):
        """Test creating a signal."""
        signal = AlphaSignal(
            signal_id="test_1",
            symbol="AAPL",
            value=0.75,
            confidence=0.9,
            source="momentum",
        )

        assert signal.symbol == "AAPL"
        assert signal.value == 0.75
        assert signal.confidence == 0.9

    def test_signal_validity(self):
        """Test signal validity check."""
        # Valid signal (no expiry)
        signal1 = AlphaSignal(
            signal_id="test_1",
            symbol="AAPL",
            value=0.5,
            confidence=1.0,
            source="test",
        )
        assert signal1.is_valid()

        # Valid signal (future expiry)
        signal2 = AlphaSignal(
            signal_id="test_2",
            symbol="AAPL",
            value=0.5,
            confidence=1.0,
            source="test",
            expiry=datetime.now() + timedelta(hours=1),
        )
        assert signal2.is_valid()

        # Expired signal
        signal3 = AlphaSignal(
            signal_id="test_3",
            symbol="AAPL",
            value=0.5,
            confidence=1.0,
            source="test",
            expiry=datetime.now() - timedelta(hours=1),
        )
        assert not signal3.is_valid()

    def test_signal_age(self):
        """Test signal age calculation."""
        signal = AlphaSignal(
            signal_id="test",
            symbol="AAPL",
            value=0.5,
            confidence=1.0,
            source="test",
            timestamp=datetime.now() - timedelta(seconds=60),
        )

        age = signal.age_seconds()
        assert 59 <= age <= 61

    def test_signal_to_dict(self):
        """Test converting to dictionary."""
        signal = AlphaSignal(
            signal_id="test_1",
            symbol="AAPL",
            value=0.5,
            confidence=0.8,
            source="momentum",
        )

        d = signal.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["value"] == 0.5
        assert d["is_valid"] == True


# =============================================================================
# AlphaScore Tests
# =============================================================================


class TestAlphaScore:
    """Tests for AlphaScore class."""

    def test_create_score(self):
        """Test creating a score."""
        score = AlphaScore(
            symbol="AAPL",
            score=0.65,
            raw_score=0.70,
            z_score=1.5,
            percentile=85,
            contributing_signals=3,
            confidence=0.8,
        )

        assert score.symbol == "AAPL"
        assert score.score == 0.65
        assert score.contributing_signals == 3

    def test_score_to_dict(self):
        """Test converting to dictionary."""
        score = AlphaScore(
            symbol="AAPL",
            score=0.5,
            raw_score=0.55,
            z_score=1.0,
            percentile=70,
            contributing_signals=2,
            confidence=0.9,
            signal_breakdown={"momentum": 0.3, "sentiment": 0.2},
        )

        d = score.to_dict()
        assert d["symbol"] == "AAPL"
        assert "breakdown" in d


# =============================================================================
# SignalWeight Tests
# =============================================================================


class TestSignalWeight:
    """Tests for SignalWeight class."""

    def test_create_weight(self):
        """Test creating weight config."""
        weight = SignalWeight(
            source="momentum",
            weight=1.5,
            decay_half_life=3600,
        )

        assert weight.source == "momentum"
        assert weight.weight == 1.5

    def test_weight_to_dict(self):
        """Test converting to dictionary."""
        weight = SignalWeight(
            source="test",
            weight=1.0,
            min_confidence=0.5,
        )

        d = weight.to_dict()
        assert d["source"] == "test"
        assert d["min_confidence"] == 0.5


# =============================================================================
# AlphaConfig Tests
# =============================================================================


class TestAlphaConfig:
    """Tests for AlphaConfig class."""

    def test_default_config(self):
        """Test default configuration."""
        config = AlphaConfig()

        assert config.combination_method == CombinationMethod.EQUAL_WEIGHT
        assert config.normalize_scores == True

    def test_custom_config(self):
        """Test custom configuration."""
        config = AlphaConfig(
            combination_method=CombinationMethod.INFORMATION_RATIO,
            min_signals_required=2,
            decay_enabled=False,
        )

        assert config.combination_method == CombinationMethod.INFORMATION_RATIO
        assert config.min_signals_required == 2


# =============================================================================
# Source Registration Tests
# =============================================================================


class TestSourceRegistration:
    """Tests for signal source registration."""

    def test_register_source(self, model):
        """Test registering a source."""
        model.register_signal_source("momentum", weight=1.5)

        sources = model.get_sources()
        assert "momentum" in sources
        assert sources["momentum"].weight == 1.5

    def test_register_source_with_decay(self, model):
        """Test registering source with decay."""
        model.register_signal_source(
            "short_term",
            weight=1.0,
            decay_half_life=300,  # 5 minutes
        )

        sources = model.get_sources()
        assert sources["short_term"].decay_half_life == 300

    def test_unregister_source(self, model_with_sources):
        """Test unregistering a source."""
        model_with_sources.unregister_signal_source("sentiment")

        sources = model_with_sources.get_sources()
        assert "sentiment" not in sources

    def test_set_source_weight(self, model_with_sources):
        """Test setting source weight."""
        model_with_sources.set_source_weight("momentum", 2.0)

        sources = model_with_sources.get_sources()
        assert sources["momentum"].weight == 2.0

    def test_set_source_active(self, model_with_sources):
        """Test enabling/disabling source."""
        model_with_sources.set_source_active("momentum", False)

        sources = model_with_sources.get_sources()
        assert sources["momentum"].active == False


# =============================================================================
# Signal Addition Tests
# =============================================================================


class TestSignalAddition:
    """Tests for adding signals."""

    def test_add_signal(self, model):
        """Test adding a signal."""
        signal = model.add_signal(
            symbol="AAPL",
            value=0.5,
            source="momentum",
            confidence=0.8,
        )

        assert signal is not None
        assert signal.symbol == "AAPL"
        assert signal.value == 0.5

    def test_add_signal_auto_registers_source(self, model):
        """Test that unknown source is auto-registered."""
        model.add_signal(
            symbol="AAPL",
            value=0.5,
            source="new_source",
        )

        sources = model.get_sources()
        assert "new_source" in sources

    def test_add_signal_with_expiry(self, model):
        """Test adding signal with expiry."""
        signal = model.add_signal(
            symbol="AAPL",
            value=0.5,
            source="test",
            expiry_seconds=60,
        )

        assert signal.expiry is not None
        assert signal.expiry > datetime.now()

    def test_add_multiple_signals(self, model):
        """Test adding multiple signals."""
        signals = model.add_signals([
            {"symbol": "AAPL", "value": 0.5, "source": "momentum"},
            {"symbol": "GOOGL", "value": 0.3, "source": "momentum"},
            {"symbol": "MSFT", "value": -0.2, "source": "sentiment"},
        ])

        assert len(signals) == 3

    def test_signal_below_confidence_threshold(self, model):
        """Test that low confidence signal is rejected."""
        model.register_signal_source("strict", min_confidence=0.8)

        signal = model.add_signal(
            symbol="AAPL",
            value=0.5,
            source="strict",
            confidence=0.5,
        )

        assert signal is None


# =============================================================================
# Alpha Score Calculation Tests
# =============================================================================


class TestAlphaScoreCalculation:
    """Tests for alpha score calculation."""

    def test_get_alpha_score(self, model):
        """Test getting alpha score."""
        model.add_signal("AAPL", 0.5, "momentum", 0.9)
        model.add_signal("AAPL", 0.3, "sentiment", 0.7)

        score = model.get_alpha_score("AAPL")

        assert score is not None
        assert score.symbol == "AAPL"
        assert score.contributing_signals == 2

    def test_alpha_score_no_signals(self, model):
        """Test score when no signals."""
        score = model.get_alpha_score("AAPL")

        assert score is None

    def test_get_all_alpha_scores(self, model):
        """Test getting all scores."""
        model.add_signal("AAPL", 0.5, "momentum")
        model.add_signal("GOOGL", 0.3, "momentum")
        model.add_signal("MSFT", -0.2, "momentum")

        scores = model.get_all_alpha_scores()

        assert len(scores) == 3
        assert "AAPL" in scores

    def test_get_ranked_symbols(self, model):
        """Test getting ranked symbols."""
        model.add_signal("AAPL", 0.8, "momentum")
        model.add_signal("GOOGL", 0.3, "momentum")
        model.add_signal("MSFT", -0.2, "momentum")

        ranked = model.get_ranked_symbols(n=2)

        assert len(ranked) == 2
        assert ranked[0].score > ranked[1].score

    def test_get_ranked_ascending(self, model):
        """Test getting ranked symbols ascending."""
        model.add_signal("AAPL", 0.8, "momentum")
        model.add_signal("GOOGL", 0.3, "momentum")
        model.add_signal("MSFT", -0.5, "momentum")

        ranked = model.get_ranked_symbols(n=2, ascending=True)

        assert ranked[0].score < ranked[1].score


# =============================================================================
# Combination Method Tests
# =============================================================================


class TestCombinationMethods:
    """Tests for different combination methods."""

    def test_equal_weight(self):
        """Test equal weight combination."""
        config = AlphaConfig(combination_method=CombinationMethod.EQUAL_WEIGHT)
        model = AlphaModel(config=config)

        model.add_signal("AAPL", 0.6, "source1", 1.0)
        model.add_signal("AAPL", 0.4, "source2", 1.0)

        score = model.get_alpha_score("AAPL")

        # Should be average
        assert 0.4 <= score.score <= 0.6

    def test_custom_weight(self):
        """Test custom weight combination."""
        config = AlphaConfig(combination_method=CombinationMethod.CUSTOM_WEIGHT)
        model = AlphaModel(config=config)

        model.register_signal_source("high_weight", weight=2.0)
        model.register_signal_source("low_weight", weight=0.5)

        model.add_signal("AAPL", 0.8, "high_weight", 1.0)
        model.add_signal("AAPL", 0.2, "low_weight", 1.0)

        score = model.get_alpha_score("AAPL")

        # Should favor high weight signal
        assert score.score > 0.5

    def test_rank_based(self):
        """Test rank-based combination."""
        config = AlphaConfig(combination_method=CombinationMethod.RANK_BASED)
        model = AlphaModel(config=config)

        model.add_signal("AAPL", 0.1, "source1", 1.0)
        model.add_signal("AAPL", 0.5, "source2", 1.0)
        model.add_signal("AAPL", 0.9, "source3", 1.0)

        score = model.get_alpha_score("AAPL")

        assert score is not None

    def test_ensemble(self):
        """Test ensemble combination."""
        config = AlphaConfig(combination_method=CombinationMethod.ENSEMBLE)
        model = AlphaModel(config=config)

        model.add_signal("AAPL", 0.5, "source1", 1.0)
        model.add_signal("AAPL", 0.6, "source2", 1.0)

        score = model.get_alpha_score("AAPL")

        assert score is not None
        assert "ensemble" in score.signal_breakdown


# =============================================================================
# Signal Decay Tests
# =============================================================================


class TestSignalDecay:
    """Tests for signal decay."""

    def test_decay_reduces_signal(self):
        """Test that decay reduces signal value."""
        config = AlphaConfig(decay_enabled=True)
        model = AlphaModel(config=config)

        model.register_signal_source("decaying", decay_half_life=1)  # 1 second

        # Add signal with past timestamp
        signal = AlphaSignal(
            signal_id="test",
            symbol="AAPL",
            value=1.0,
            confidence=1.0,
            source="decaying",
            timestamp=datetime.now() - timedelta(seconds=2),  # 2 seconds old
        )
        model._active_signals["AAPL"].append(signal)
        model._signal_weights["decaying"].decay_half_life = 1

        # Force update
        model._update_alpha_score("AAPL")

        score = model.get_alpha_score("AAPL")

        # After 2 half-lives, value should be ~0.25
        assert score is not None
        assert score.score < 0.5

    def test_no_decay_when_disabled(self):
        """Test no decay when disabled."""
        config = AlphaConfig(decay_enabled=False)
        model = AlphaModel(config=config)

        model.add_signal("AAPL", 1.0, "test")

        score = model.get_alpha_score("AAPL")

        assert score.score == 1.0


# =============================================================================
# Signal Expiry Tests
# =============================================================================


class TestSignalExpiry:
    """Tests for signal expiry."""

    def test_expired_signals_removed(self, model):
        """Test that expired signals are removed."""
        # Add expired signal manually
        expired_signal = AlphaSignal(
            signal_id="expired",
            symbol="AAPL",
            value=0.5,
            confidence=1.0,
            source="test",
            expiry=datetime.now() - timedelta(seconds=1),
        )
        model._active_signals["AAPL"].append(expired_signal)

        # Add valid signal
        model.add_signal("AAPL", 0.3, "test")

        # Get score should cleanup
        score = model.get_alpha_score("AAPL")

        assert score.contributing_signals == 1

    def test_no_score_when_all_expired(self, model):
        """Test no score when all signals expired."""
        expired_signal = AlphaSignal(
            signal_id="expired",
            symbol="AAPL",
            value=0.5,
            confidence=1.0,
            source="test",
            expiry=datetime.now() - timedelta(seconds=1),
        )
        model._active_signals["AAPL"].append(expired_signal)

        score = model.get_alpha_score("AAPL")

        assert score is None


# =============================================================================
# Signal Metrics Tests
# =============================================================================


class TestSignalMetrics:
    """Tests for signal metrics."""

    def test_record_return(self, model):
        """Test recording returns."""
        model.record_return("AAPL", 0.02)
        model.record_return("AAPL", -0.01)

        assert len(model._returns_history["AAPL"]) == 2

    def test_update_signal_metrics(self, model):
        """Test updating signal metrics."""
        # Add many signals
        for i in range(20):
            model.add_signal("AAPL", 0.5 if i % 2 == 0 else -0.5, "test")
            model.record_return("AAPL", 0.01 if i % 2 == 0 else -0.01)

        model.update_signal_metrics("test")

        metrics = model.get_signal_metrics("test")
        # May or may not have enough data
        # Just check it doesn't crash

    def test_get_all_signal_metrics(self, model):
        """Test getting all metrics."""
        model.register_signal_source("source1")
        model.register_signal_source("source2")

        metrics = model.get_all_signal_metrics()

        assert isinstance(metrics, dict)


# =============================================================================
# Signal Correlation Tests
# =============================================================================


class TestSignalCorrelation:
    """Tests for signal correlation."""

    def test_correlation_matrix(self, model):
        """Test correlation matrix calculation."""
        # Add signals from multiple sources
        for i in range(20):
            val = np.sin(i * 0.1)
            model.add_signal("AAPL", val, "source1")
            model.add_signal("AAPL", val * 0.9, "source2")  # Correlated
            model.add_signal("AAPL", -val, "source3")  # Anti-correlated

        matrix = model.get_signal_correlation_matrix()

        assert "source1" in matrix
        # Self-correlation should be 1
        assert matrix["source1"]["source1"] == 1.0

    def test_correlation_insufficient_data(self, model):
        """Test correlation with insufficient data."""
        model.add_signal("AAPL", 0.5, "source1")
        model.add_signal("AAPL", 0.3, "source2")

        matrix = model.get_signal_correlation_matrix()

        # Should handle gracefully
        assert isinstance(matrix, dict)


# =============================================================================
# Active Signal Management Tests
# =============================================================================


class TestActiveSignalManagement:
    """Tests for active signal management."""

    def test_get_active_signals_for_symbol(self, model):
        """Test getting active signals for a symbol."""
        model.add_signal("AAPL", 0.5, "momentum")
        model.add_signal("AAPL", 0.3, "sentiment")
        model.add_signal("GOOGL", 0.2, "momentum")

        signals = model.get_active_signals("AAPL")

        assert len(signals) == 2
        assert all(s.symbol == "AAPL" for s in signals)

    def test_get_all_active_signals(self, model):
        """Test getting all active signals."""
        model.add_signal("AAPL", 0.5, "momentum")
        model.add_signal("GOOGL", 0.3, "momentum")

        signals = model.get_active_signals()

        assert len(signals) == 2

    def test_clear_signals_for_symbol(self, model):
        """Test clearing signals for a symbol."""
        model.add_signal("AAPL", 0.5, "momentum")
        model.add_signal("GOOGL", 0.3, "momentum")

        model.clear_signals("AAPL")

        signals = model.get_active_signals()
        assert len(signals) == 1
        assert signals[0].symbol == "GOOGL"

    def test_clear_all_signals(self, model):
        """Test clearing all signals."""
        model.add_signal("AAPL", 0.5, "momentum")
        model.add_signal("GOOGL", 0.3, "momentum")

        model.clear_signals()

        signals = model.get_active_signals()
        assert len(signals) == 0


# =============================================================================
# Callback Tests
# =============================================================================


class TestCallbacks:
    """Tests for callback system."""

    def test_add_callback(self, model):
        """Test adding a callback."""
        events = []

        def callback(event, data):
            events.append(event)

        model.add_callback(callback)
        model.add_signal("AAPL", 0.5, "test")

        assert "signal_added" in events

    def test_remove_callback(self, model):
        """Test removing a callback."""
        events = []

        def callback(event, data):
            events.append(event)

        model.add_callback(callback)
        model.remove_callback(callback)
        model.add_signal("AAPL", 0.5, "test")

        assert len(events) == 0

    def test_callback_exception_handled(self, model):
        """Test that callback exceptions are handled."""
        def bad_callback(event, data):
            raise RuntimeError("Callback error")

        model.add_callback(bad_callback)

        # Should not raise
        signal = model.add_signal("AAPL", 0.5, "test")
        assert signal is not None


# =============================================================================
# Summary and Export Tests
# =============================================================================


class TestSummaryExport:
    """Tests for summary and export."""

    def test_summary(self, model_with_sources):
        """Test getting summary."""
        model_with_sources.add_signal("AAPL", 0.5, "momentum")
        model_with_sources.add_signal("GOOGL", 0.3, "sentiment")

        summary = model_with_sources.summary()

        assert "config" in summary
        assert "sources" in summary
        assert summary["active_signals"] == 2

    def test_to_dict(self, model):
        """Test converting to dictionary."""
        model.add_signal("AAPL", 0.5, "momentum")

        d = model.to_dict()

        assert "summary" in d
        assert "scores" in d


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases."""

    def test_single_signal(self, model):
        """Test with single signal."""
        model.add_signal("AAPL", 0.5, "momentum")

        score = model.get_alpha_score("AAPL")

        assert score is not None
        assert score.contributing_signals == 1

    def test_extreme_signal_values(self, model):
        """Test with extreme signal values."""
        model.add_signal("AAPL", 100, "momentum")  # Very high
        model.add_signal("GOOGL", -100, "momentum")  # Very low

        score_aapl = model.get_alpha_score("AAPL")
        score_googl = model.get_alpha_score("GOOGL")

        # Should be normalized to range
        assert -1 <= score_aapl.score <= 1
        assert -1 <= score_googl.score <= 1

    def test_zero_confidence(self, model):
        """Test with zero confidence."""
        model.add_signal("AAPL", 0.5, "momentum", confidence=0.0)

        score = model.get_alpha_score("AAPL")

        assert score is not None

    def test_many_signals_same_symbol(self, model):
        """Test many signals for same symbol."""
        for i in range(100):
            model.add_signal("AAPL", np.random.uniform(-1, 1), "momentum")

        score = model.get_alpha_score("AAPL")

        assert score is not None
        assert score.contributing_signals == 100

    def test_min_signals_required(self):
        """Test minimum signals requirement."""
        config = AlphaConfig(min_signals_required=3)
        model = AlphaModel(config=config)

        model.add_signal("AAPL", 0.5, "source1")
        model.add_signal("AAPL", 0.3, "source2")

        score = model.get_alpha_score("AAPL")

        # Should be None, not enough signals
        assert score is None


# =============================================================================
# Integration Tests
# =============================================================================


class TestIntegration:
    """Integration tests."""

    def test_full_workflow(self):
        """Test complete alpha model workflow."""
        # Configure
        config = AlphaConfig(
            combination_method=CombinationMethod.CUSTOM_WEIGHT,
            normalize_scores=True,
            decay_enabled=True,
        )
        model = AlphaModel(config=config)

        # Register sources
        model.register_signal_source("momentum", weight=1.5, decay_half_life=3600)
        model.register_signal_source("sentiment", weight=0.8)
        model.register_signal_source("fundamental", weight=1.2)

        # Add signals
        symbols = ["AAPL", "GOOGL", "MSFT", "AMZN", "META"]
        for symbol in symbols:
            model.add_signal(symbol, np.random.uniform(-1, 1), "momentum", 0.9)
            model.add_signal(symbol, np.random.uniform(-1, 1), "sentiment", 0.7)
            model.add_signal(symbol, np.random.uniform(-1, 1), "fundamental", 0.85)

        # Get scores
        scores = model.get_all_alpha_scores()
        assert len(scores) == 5

        # Get ranked
        top = model.get_ranked_symbols(n=3)
        assert len(top) == 3

        # Get summary
        summary = model.summary()
        assert summary["symbols_with_scores"] == 5

    def test_dynamic_weight_update(self):
        """Test dynamic weight updating."""
        config = AlphaConfig(update_weights_period=10)
        model = AlphaModel(config=config)

        model.register_signal_source("test", weight=1.0)

        # Add many signals with returns
        for i in range(25):
            model.add_signal("AAPL", 0.5, "test")
            model.record_return("AAPL", 0.01)

        # Weights may have been updated
        summary = model.summary()
        assert summary["total_signals_processed"] == 25

    def test_multiple_symbols_ranking(self):
        """Test ranking across multiple symbols."""
        model = AlphaModel()

        # Create spread of signals
        model.add_signal("BEST", 0.9, "momentum", 1.0)
        model.add_signal("GOOD", 0.5, "momentum", 1.0)
        model.add_signal("NEUTRAL", 0.0, "momentum", 1.0)
        model.add_signal("BAD", -0.5, "momentum", 1.0)
        model.add_signal("WORST", -0.9, "momentum", 1.0)

        # Top should be BEST
        top = model.get_ranked_symbols(n=1)
        assert top[0].symbol == "BEST"

        # Bottom should be WORST
        bottom = model.get_ranked_symbols(n=1, ascending=True)
        assert bottom[0].symbol == "WORST"
