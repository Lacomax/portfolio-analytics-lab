"""
Comprehensive tests for Dynamic Correlation Analysis module.

Tests cover:
- RollingCorrelation
- ExponentialCorrelation
- CorrelationRegimeDetector
- DynamicCorrelationTracker
- CorrelationRiskAnalyzer
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from src.correlation_dynamics import (
    CorrelationRegime,
    CorrelationBreakdown,
    CorrelationPair,
    RollingCorrelation,
    ExponentialCorrelation,
    CorrelationRegimeDetector,
    DynamicCorrelationTracker,
    CorrelationRiskAnalyzer,
)


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def sample_timestamp():
    return datetime(2024, 1, 15, 9, 30, 0)


@pytest.fixture
def rolling_corr():
    return RollingCorrelation(window=20)


@pytest.fixture
def exp_corr():
    return ExponentialCorrelation(halflife=10)


@pytest.fixture
def regime_detector():
    return CorrelationRegimeDetector(lookback=100)


@pytest.fixture
def corr_tracker():
    return DynamicCorrelationTracker(
        assets=["SPY", "QQQ", "IWM"],
        rolling_window=20,
        ewma_halflife=10
    )


@pytest.fixture
def correlated_returns():
    """Generate correlated return series"""
    np.random.seed(42)
    n = 100
    base = np.random.randn(n) * 0.01

    returns1 = base + np.random.randn(n) * 0.005
    returns2 = base * 0.8 + np.random.randn(n) * 0.005  # 80% correlated

    return returns1, returns2


@pytest.fixture
def uncorrelated_returns():
    """Generate uncorrelated return series"""
    np.random.seed(42)
    n = 100
    returns1 = np.random.randn(n) * 0.01
    returns2 = np.random.randn(n) * 0.01

    return returns1, returns2


# ============================================================================
# Enum Tests
# ============================================================================

class TestCorrelationEnums:
    """Test enum types"""

    def test_correlation_regime_values(self):
        assert CorrelationRegime.LOW.value == "low"
        assert CorrelationRegime.NORMAL.value == "normal"
        assert CorrelationRegime.HIGH.value == "high"
        assert CorrelationRegime.CRISIS.value == "crisis"


# ============================================================================
# Dataclass Tests
# ============================================================================

class TestCorrelationBreakdown:
    """Test CorrelationBreakdown dataclass"""

    def test_create_breakdown(self, sample_timestamp):
        breakdown = CorrelationBreakdown(
            timestamp=sample_timestamp,
            pair=("SPY", "QQQ"),
            pre_crisis_corr=0.7,
            crisis_corr=0.95,
            change=0.25,
            duration_periods=5
        )
        assert breakdown.pair == ("SPY", "QQQ")
        assert breakdown.change == 0.25

    def test_to_dict(self, sample_timestamp):
        breakdown = CorrelationBreakdown(
            timestamp=sample_timestamp,
            pair=("SPY", "QQQ"),
            pre_crisis_corr=0.7,
            crisis_corr=0.95,
            change=0.25
        )
        d = breakdown.to_dict()
        assert d["pair"] == "SPY/QQQ"
        assert d["change"] == 0.25


class TestCorrelationPair:
    """Test CorrelationPair dataclass"""

    def test_create_pair(self):
        pair = CorrelationPair(
            asset1="SPY",
            asset2="QQQ",
            current_correlation=0.85,
            rolling_correlation=0.82,
            ewma_correlation=0.88,
            percentile=75.0,
            regime=CorrelationRegime.HIGH,
            is_elevated=True,
            trend="rising"
        )
        assert pair.current_correlation == 0.85
        assert pair.is_elevated is True

    def test_to_dict(self):
        pair = CorrelationPair(
            asset1="SPY",
            asset2="QQQ",
            current_correlation=0.85,
            rolling_correlation=0.82,
            ewma_correlation=0.88,
            percentile=75.0,
            regime=CorrelationRegime.HIGH,
            is_elevated=True,
            trend="rising"
        )
        d = pair.to_dict()
        assert d["pair"] == "SPY/QQQ"
        assert d["regime"] == "high"


# ============================================================================
# RollingCorrelation Tests
# ============================================================================

class TestRollingCorrelation:
    """Tests for RollingCorrelation"""

    def test_init(self, rolling_corr):
        assert rolling_corr.window == 20

    def test_insufficient_data(self, rolling_corr):
        for i in range(15):
            result = rolling_corr.update(0.01, 0.01)
        assert result is None

    def test_sufficient_data(self, rolling_corr, correlated_returns):
        returns1, returns2 = correlated_returns
        result = None
        for r1, r2 in zip(returns1, returns2):
            result = rolling_corr.update(r1, r2)

        assert result is not None
        assert -1 <= result <= 1

    def test_perfect_correlation(self, rolling_corr):
        for i in range(30):
            rolling_corr.update(0.01 * i, 0.01 * i)

        corr = rolling_corr.get_current()
        assert corr is not None
        assert corr > 0.99

    def test_perfect_negative_correlation(self, rolling_corr):
        for i in range(30):
            rolling_corr.update(0.01 * i, -0.01 * i)

        corr = rolling_corr.get_current()
        assert corr is not None
        assert corr < -0.99

    def test_uncorrelated(self, rolling_corr, uncorrelated_returns):
        returns1, returns2 = uncorrelated_returns
        for r1, r2 in zip(returns1, returns2):
            rolling_corr.update(r1, r2)

        corr = rolling_corr.get_current()
        assert corr is not None
        assert abs(corr) < 0.5  # Should be low

    def test_correlation_series(self, rolling_corr, correlated_returns):
        returns1, returns2 = correlated_returns
        for r1, r2 in zip(returns1, returns2):
            rolling_corr.update(r1, r2)

        series = rolling_corr.get_correlation_series()
        assert len(series) > 0
        assert all(-1 <= c <= 1 for c in series)

    def test_statistics(self, rolling_corr, correlated_returns):
        returns1, returns2 = correlated_returns
        for r1, r2 in zip(returns1, returns2):
            rolling_corr.update(r1, r2)

        stats = rolling_corr.get_statistics()
        assert "mean" in stats
        assert "std" in stats
        assert "min" in stats
        assert "max" in stats
        assert stats["min"] <= stats["max"]

    def test_reset(self, rolling_corr, correlated_returns):
        returns1, returns2 = correlated_returns
        for r1, r2 in zip(returns1[:30], returns2[:30]):
            rolling_corr.update(r1, r2)

        rolling_corr.reset()

        assert len(rolling_corr.returns1) == 0
        assert len(rolling_corr.correlations) == 0

    def test_timestamp_tracking(self, rolling_corr, sample_timestamp):
        for i in range(25):
            ts = sample_timestamp + timedelta(days=i)
            rolling_corr.update(0.01, 0.02, ts)

        assert len(rolling_corr.timestamps) == 25


# ============================================================================
# ExponentialCorrelation Tests
# ============================================================================

class TestExponentialCorrelation:
    """Tests for ExponentialCorrelation"""

    def test_init(self, exp_corr):
        assert exp_corr.halflife == 10

    def test_first_update(self, exp_corr):
        result = exp_corr.update(0.01, 0.02)
        assert result == 0.0  # First update returns 0

    def test_builds_correlation(self, exp_corr, correlated_returns):
        returns1, returns2 = correlated_returns
        for r1, r2 in zip(returns1, returns2):
            result = exp_corr.update(r1, r2)

        assert result is not None
        assert -1 <= result <= 1

    def test_responds_to_changes(self, exp_corr):
        # Positive correlation period - use varying returns
        np.random.seed(42)
        for i in range(50):
            base = np.random.randn() * 0.01
            exp_corr.update(base, base * 0.8 + np.random.randn() * 0.002)

        pos_corr = exp_corr.get_current()

        # Switch to negative correlation
        for i in range(50):
            base = np.random.randn() * 0.01
            exp_corr.update(base, -base * 0.8 + np.random.randn() * 0.002)

        neg_corr = exp_corr.get_current()

        # Positive correlation should be higher than negative
        assert pos_corr is not None
        assert neg_corr is not None
        assert pos_corr > neg_corr

    def test_get_current(self, exp_corr, correlated_returns):
        returns1, returns2 = correlated_returns
        for r1, r2 in zip(returns1[:30], returns2[:30]):
            exp_corr.update(r1, r2)

        current = exp_corr.get_current()
        assert current is not None
        assert -1 <= current <= 1

    def test_reset(self, exp_corr, correlated_returns):
        returns1, returns2 = correlated_returns
        for r1, r2 in zip(returns1[:30], returns2[:30]):
            exp_corr.update(r1, r2)

        exp_corr.reset()

        assert exp_corr.ewma_var1 is None
        assert len(exp_corr.correlations) == 0


# ============================================================================
# CorrelationRegimeDetector Tests
# ============================================================================

class TestCorrelationRegimeDetector:
    """Tests for CorrelationRegimeDetector"""

    def test_init(self, regime_detector):
        assert regime_detector.lookback == 100

    def test_normal_regime_initially(self, regime_detector):
        regime, percentile = regime_detector.update(0.5)
        assert regime == CorrelationRegime.NORMAL

    def test_regime_classification(self, regime_detector):
        # Build history
        for i in range(50):
            regime_detector.update(0.5 + np.random.randn() * 0.1)

        # Low correlation
        regime, pct = regime_detector.update(0.2)
        # May or may not be LOW depending on history

        # High correlation
        regime, pct = regime_detector.update(0.95)
        assert regime in [CorrelationRegime.HIGH, CorrelationRegime.CRISIS]

    def test_crisis_detection(self, regime_detector):
        # Build normal history
        for i in range(100):
            regime_detector.update(0.5)

        # Spike to crisis level
        regime, pct = regime_detector.update(0.99)
        assert regime == CorrelationRegime.CRISIS

    def test_regime_change_detection(self, regime_detector):
        for i in range(50):
            regime_detector.update(0.3)

        for i in range(10):
            regime_detector.update(0.95)

        change = regime_detector.detect_regime_change()
        # May have detected a change
        assert change is None or "_to_" in change

    def test_is_elevated(self, regime_detector):
        # First establish a varied baseline with correlations from 0.2 to 0.8
        # This creates a distribution where 0.3 will be in the lower percentiles
        np.random.seed(42)
        for i in range(50):
            # Random correlations between 0.2 and 0.8 to establish baseline
            regime_detector.update(0.2 + np.random.rand() * 0.6)

        # Now update with low correlations - should not be elevated
        for i in range(10):
            regime_detector.update(0.25)

        assert regime_detector.is_elevated() is False

        # Switch to very high correlations
        for i in range(50):
            regime_detector.update(0.95)

        # Should be elevated after high correlations
        assert regime_detector.is_elevated() is True

    def test_regime_duration(self, regime_detector):
        for i in range(30):
            regime_detector.update(0.5)

        duration = regime_detector.get_regime_duration()
        assert duration > 0

    def test_reset(self, regime_detector):
        for i in range(30):
            regime_detector.update(0.5)

        regime_detector.reset()

        assert len(regime_detector.correlation_history) == 0
        assert len(regime_detector.regime_history) == 0


# ============================================================================
# DynamicCorrelationTracker Tests
# ============================================================================

class TestDynamicCorrelationTracker:
    """Tests for DynamicCorrelationTracker"""

    def test_init(self, corr_tracker):
        assert "SPY" in corr_tracker.assets
        assert "QQQ" in corr_tracker.assets
        assert len(corr_tracker.pairs) == 3  # 3 pairs for 3 assets

    def test_update_basic(self, corr_tracker):
        returns = {"SPY": 0.01, "QQQ": 0.015, "IWM": 0.008}
        result = corr_tracker.update(returns)

        # First updates may not return correlations
        assert isinstance(result, dict)

    def test_update_builds_correlations(self, corr_tracker):
        np.random.seed(42)

        for i in range(30):
            base = np.random.randn() * 0.01
            returns = {
                "SPY": base + np.random.randn() * 0.002,
                "QQQ": base + np.random.randn() * 0.002,
                "IWM": base + np.random.randn() * 0.002
            }
            result = corr_tracker.update(returns)

        # Should have correlation data after warmup
        assert len(result) > 0

    def test_get_correlation_matrix(self, corr_tracker):
        np.random.seed(42)

        for i in range(30):
            returns = {
                "SPY": np.random.randn() * 0.01,
                "QQQ": np.random.randn() * 0.01,
                "IWM": np.random.randn() * 0.01
            }
            corr_tracker.update(returns)

        matrix = corr_tracker.get_correlation_matrix()

        assert "SPY" in matrix
        assert "QQQ" in matrix
        assert matrix["SPY"]["SPY"] == 1.0  # Diagonal = 1

    def test_get_average_correlation(self, corr_tracker):
        np.random.seed(42)

        for i in range(30):
            base = np.random.randn() * 0.01
            returns = {
                "SPY": base,
                "QQQ": base * 0.9,
                "IWM": base * 0.8
            }
            corr_tracker.update(returns)

        avg = corr_tracker.get_average_correlation()
        assert -1 <= avg <= 1

    def test_get_elevated_pairs(self, corr_tracker):
        np.random.seed(42)

        for i in range(100):
            base = np.random.randn() * 0.01
            returns = {
                "SPY": base,
                "QQQ": base,  # Perfect correlation
                "IWM": base
            }
            corr_tracker.update(returns)

        elevated = corr_tracker.get_elevated_pairs()
        assert isinstance(elevated, list)

    def test_get_recent_breakdowns(self, corr_tracker):
        breakdowns = corr_tracker.get_recent_breakdowns()
        assert isinstance(breakdowns, list)

    def test_get_summary(self, corr_tracker):
        np.random.seed(42)

        for i in range(30):
            returns = {
                "SPY": np.random.randn() * 0.01,
                "QQQ": np.random.randn() * 0.01,
                "IWM": np.random.randn() * 0.01
            }
            corr_tracker.update(returns)

        summary = corr_tracker.get_summary()

        assert "timestamp" in summary
        assert "average_correlation" in summary
        assert "elevated_pairs" in summary
        assert "total_pairs" in summary
        assert "pairs" in summary

    def test_reset(self, corr_tracker):
        for i in range(30):
            returns = {"SPY": 0.01, "QQQ": 0.01, "IWM": 0.01}
            corr_tracker.update(returns)

        corr_tracker.reset()

        for calcs in corr_tracker.pairs.values():
            assert len(calcs["rolling"].correlations) == 0

    def test_missing_asset_in_update(self, corr_tracker):
        # Only update two assets
        returns = {"SPY": 0.01, "QQQ": 0.01}  # Missing IWM
        result = corr_tracker.update(returns)

        # Should handle gracefully
        assert isinstance(result, dict)


# ============================================================================
# CorrelationRiskAnalyzer Tests
# ============================================================================

class TestCorrelationRiskAnalyzer:
    """Tests for CorrelationRiskAnalyzer"""

    @pytest.fixture
    def risk_analyzer(self, corr_tracker):
        # Build up some correlation data
        np.random.seed(42)
        for i in range(50):
            base = np.random.randn() * 0.01
            returns = {
                "SPY": base + np.random.randn() * 0.003,
                "QQQ": base + np.random.randn() * 0.003,
                "IWM": base + np.random.randn() * 0.003
            }
            corr_tracker.update(returns)

        return CorrelationRiskAnalyzer(corr_tracker)

    def test_init(self, corr_tracker):
        analyzer = CorrelationRiskAnalyzer(corr_tracker)
        assert analyzer.tracker is not None

    def test_diversification_ratio(self, risk_analyzer):
        weights = {"SPY": 0.4, "QQQ": 0.4, "IWM": 0.2}
        dr = risk_analyzer.get_diversification_ratio(weights)

        assert dr > 0  # Should be positive

    def test_diversification_ratio_single_asset(self, risk_analyzer):
        weights = {"SPY": 1.0}
        dr = risk_analyzer.get_diversification_ratio(weights)
        assert dr == 1.0

    def test_concentration_risk(self, risk_analyzer):
        risk = risk_analyzer.get_concentration_risk()
        assert 0 <= risk <= 1

    def test_stress_correlation_estimate(self, risk_analyzer):
        stress = risk_analyzer.get_stress_correlation_estimate()

        assert isinstance(stress, dict)
        for pair, data in stress.items():
            assert "normal" in data
            assert "stress" in data
            # Stress correlation should be higher
            assert data["stress"] >= data["normal"]

    def test_correlation_var_contribution(self, risk_analyzer):
        weights = {"SPY": 0.4, "QQQ": 0.4, "IWM": 0.2}
        var_data = risk_analyzer.get_correlation_var_contribution(weights)

        assert "normal_var" in var_data
        assert "stress_var" in var_data
        assert "var_increase_pct" in var_data
        assert var_data["stress_var"] >= var_data["normal_var"]

    def test_analysis_summary_without_weights(self, risk_analyzer):
        summary = risk_analyzer.get_analysis_summary()

        assert "timestamp" in summary
        assert "average_correlation" in summary
        assert "concentration_risk" in summary

    def test_analysis_summary_with_weights(self, risk_analyzer):
        weights = {"SPY": 0.4, "QQQ": 0.4, "IWM": 0.2}
        summary = risk_analyzer.get_analysis_summary(weights)

        assert "diversification_ratio" in summary
        assert "var_analysis" in summary


# ============================================================================
# Integration Tests
# ============================================================================

class TestCorrelationIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        """Test complete correlation tracking workflow"""
        tracker = DynamicCorrelationTracker(
            assets=["AAPL", "MSFT", "GOOGL", "AMZN"],
            rolling_window=20
        )

        np.random.seed(42)

        # Simulate market data
        for day in range(100):
            market_factor = np.random.randn() * 0.01
            returns = {
                "AAPL": market_factor + np.random.randn() * 0.005,
                "MSFT": market_factor * 0.9 + np.random.randn() * 0.005,
                "GOOGL": market_factor * 0.8 + np.random.randn() * 0.005,
                "AMZN": market_factor * 0.7 + np.random.randn() * 0.005
            }
            tracker.update(returns)

        # Analyze
        analyzer = CorrelationRiskAnalyzer(tracker)
        weights = {"AAPL": 0.25, "MSFT": 0.25, "GOOGL": 0.25, "AMZN": 0.25}

        summary = analyzer.get_analysis_summary(weights)

        assert summary["average_correlation"] > 0
        assert summary["diversification_ratio"] > 1  # Should benefit from diversification

    def test_stress_period_detection(self):
        """Test detection of correlation spike during stress"""
        tracker = DynamicCorrelationTracker(
            assets=["SPY", "TLT"],  # Equity and bonds
            rolling_window=20
        )

        np.random.seed(42)

        # Normal period - slight negative correlation
        for i in range(50):
            returns = {
                "SPY": np.random.randn() * 0.01,
                "TLT": -np.random.randn() * 0.01 * 0.3
            }
            tracker.update(returns)

        normal_corr = tracker.get_average_correlation()

        # Stress period - correlations spike
        for i in range(30):
            shock = np.random.randn() * 0.02
            returns = {
                "SPY": shock,
                "TLT": shock * 0.8  # Now positively correlated
            }
            tracker.update(returns)

        stress_corr = tracker.get_average_correlation()

        # Correlation should have increased
        assert stress_corr > normal_corr


# ============================================================================
# Edge Case Tests
# ============================================================================

class TestCorrelationEdgeCases:
    """Edge case tests"""

    def test_single_asset(self):
        tracker = DynamicCorrelationTracker(assets=["SPY"])
        assert len(tracker.pairs) == 0  # No pairs with single asset

    def test_two_assets(self):
        tracker = DynamicCorrelationTracker(assets=["SPY", "QQQ"])
        assert len(tracker.pairs) == 1

    def test_constant_returns(self, rolling_corr):
        for i in range(30):
            rolling_corr.update(0.01, 0.01)

        corr = rolling_corr.get_current()
        # Constant returns = undefined correlation, should be handled
        assert corr is not None

    def test_zero_returns(self, rolling_corr):
        for i in range(30):
            rolling_corr.update(0.0, 0.0)

        stats = rolling_corr.get_statistics()
        # Should handle gracefully
        assert isinstance(stats, dict)

    def test_extreme_returns(self, rolling_corr):
        for i in range(30):
            rolling_corr.update(0.5 * (-1)**i, 0.5 * (-1)**i)

        corr = rolling_corr.get_current()
        assert corr is not None
        assert -1 <= corr <= 1

    def test_nan_handling(self, exp_corr):
        # Should not crash with edge cases
        for i in range(30):
            exp_corr.update(0.01, 0.01)

        result = exp_corr.get_current()
        assert result is not None
        assert not np.isnan(result)

    def test_very_short_halflife(self):
        corr = ExponentialCorrelation(halflife=1)
        for i in range(30):
            corr.update(0.01, 0.02)

        result = corr.get_current()
        assert result is not None

    def test_very_long_window(self):
        corr = RollingCorrelation(window=1000)
        for i in range(100):
            corr.update(np.random.randn() * 0.01, np.random.randn() * 0.01)

        # Should not have enough data
        result = corr.get_current()
        assert result is None

    def test_empty_weights(self, corr_tracker):
        np.random.seed(42)
        for i in range(30):
            returns = {"SPY": 0.01, "QQQ": 0.01, "IWM": 0.01}
            corr_tracker.update(returns)

        analyzer = CorrelationRiskAnalyzer(corr_tracker)
        dr = analyzer.get_diversification_ratio({})
        assert dr == 1.0  # Empty weights = no diversification
