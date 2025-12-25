"""
Tests for Liquidity Analysis Module
===================================
Comprehensive tests for market liquidity analysis.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from src.liquidity import (
    SpreadMetrics,
    LiquidityScore,
    MarketImpact,
    ExecutionQuality,
    SpreadAnalyzer,
    DepthEstimator,
    MarketImpactModel,
    LiquidityRiskAnalyzer,
    LiquidityAnalyzer,
)
from src.liquidity.analyzer import LiquidityLevel, ExecutionAnalyzer


class TestLiquidityLevel:
    """Tests for LiquidityLevel enum"""

    def test_level_values(self):
        assert LiquidityLevel.VERY_HIGH.value == "very_high"
        assert LiquidityLevel.LOW.value == "low"

    def test_all_levels_defined(self):
        levels = list(LiquidityLevel)
        assert len(levels) == 5


class TestSpreadMetrics:
    """Tests for SpreadMetrics dataclass"""

    def test_create_metrics(self):
        metrics = SpreadMetrics(
            timestamp=datetime(2024, 1, 1),
            bid=99.95,
            ask=100.05,
            mid=100.0,
            spread_abs=0.10,
            spread_bps=10.0,
            spread_pct=0.1
        )
        assert metrics.bid == 99.95
        assert metrics.ask == 100.05

    def test_to_dict(self):
        metrics = SpreadMetrics(
            timestamp=datetime(2024, 1, 1),
            bid=99.95,
            ask=100.05,
            mid=100.0,
            spread_abs=0.10,
            spread_bps=10.0,
            spread_pct=0.1
        )
        d = metrics.to_dict()
        assert d["spread_bps"] == 10.0
        assert "timestamp" in d


class TestLiquidityScore:
    """Tests for LiquidityScore dataclass"""

    def test_create_score(self):
        score = LiquidityScore(
            timestamp=datetime(2024, 1, 1),
            score=75.0,
            level=LiquidityLevel.HIGH,
            spread_component=80.0,
            volume_component=70.0,
            depth_component=60.0
        )
        assert score.score == 75.0
        assert score.level == LiquidityLevel.HIGH

    def test_to_dict(self):
        score = LiquidityScore(
            timestamp=datetime(2024, 1, 1),
            score=75.0,
            level=LiquidityLevel.HIGH,
            spread_component=80.0,
            volume_component=70.0,
            depth_component=60.0
        )
        d = score.to_dict()
        assert d["level"] == "high"


class TestMarketImpact:
    """Tests for MarketImpact dataclass"""

    def test_create_impact(self):
        impact = MarketImpact(
            timestamp=datetime(2024, 1, 1),
            order_size=10000,
            expected_impact_pct=0.5,
            expected_slippage=0.50,
            recommended_algo="VWAP",
            urgency="normal"
        )
        assert impact.order_size == 10000
        assert impact.recommended_algo == "VWAP"

    def test_to_dict(self):
        impact = MarketImpact(
            timestamp=datetime(2024, 1, 1),
            order_size=10000,
            expected_impact_pct=0.5,
            expected_slippage=0.50,
            recommended_algo="VWAP",
            urgency="normal"
        )
        d = impact.to_dict()
        assert d["recommended_algo"] == "VWAP"


class TestExecutionQuality:
    """Tests for ExecutionQuality dataclass"""

    def test_create_quality(self):
        quality = ExecutionQuality(
            timestamp=datetime(2024, 1, 1),
            fill_price=100.05,
            arrival_price=100.0,
            vwap=100.02,
            implementation_shortfall=0.05,
            slippage_bps=3.0,
            quality_score=85.0
        )
        assert quality.fill_price == 100.05
        assert quality.quality_score == 85.0

    def test_to_dict(self):
        quality = ExecutionQuality(
            timestamp=datetime(2024, 1, 1),
            fill_price=100.05,
            arrival_price=100.0,
            vwap=100.02,
            implementation_shortfall=0.05,
            slippage_bps=3.0,
            quality_score=85.0
        )
        d = quality.to_dict()
        assert d["slippage_bps"] == 3.0


class TestSpreadAnalyzer:
    """Tests for SpreadAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return SpreadAnalyzer(window=50)

    def test_init(self, analyzer):
        assert analyzer.window == 50

    def test_update_calculates_metrics(self, analyzer):
        metrics = analyzer.update(99.95, 100.05)
        assert metrics.mid == 100.0
        assert metrics.spread_abs == pytest.approx(0.10)
        assert metrics.spread_pct == pytest.approx(0.1)

    def test_spread_in_basis_points(self, analyzer):
        metrics = analyzer.update(99.95, 100.05)
        assert metrics.spread_bps == pytest.approx(10.0)

    def test_average_spread(self, analyzer):
        for _ in range(10):
            analyzer.update(99.95, 100.05)
        avg = analyzer.get_average_spread()
        assert avg == pytest.approx(10.0)

    def test_spread_volatility(self, analyzer):
        # Add varying spreads
        for i in range(20):
            spread = 0.05 + (i % 5) * 0.02
            analyzer.update(100 - spread/2, 100 + spread/2)

        vol = analyzer.get_spread_volatility()
        assert vol > 0

    def test_spread_volatility_insufficient_data(self, analyzer):
        analyzer.update(99.95, 100.05)
        assert analyzer.get_spread_volatility() == 0.0

    def test_spread_percentile(self, analyzer):
        for i in range(20):
            analyzer.update(99.95 - i*0.01, 100.05 + i*0.01)

        # Current spread should be at high percentile
        current = analyzer.spreads[-1]
        pct = analyzer.get_spread_percentile(current)
        assert pct > 90  # Should be near top

    def test_spread_percentile_empty(self, analyzer):
        pct = analyzer.get_spread_percentile(10.0)
        assert pct == 50.0

    def test_is_spread_widening(self, analyzer):
        # Add narrow spreads first
        for _ in range(5):
            analyzer.update(99.99, 100.01)
        # Then wider spreads
        for _ in range(5):
            analyzer.update(99.90, 100.10)

        assert analyzer.is_spread_widening()

    def test_is_spread_not_widening(self, analyzer):
        # Consistent spreads
        for _ in range(15):
            analyzer.update(99.95, 100.05)

        assert not analyzer.is_spread_widening()

    def test_is_spread_widening_insufficient_data(self, analyzer):
        analyzer.update(99.95, 100.05)
        assert not analyzer.is_spread_widening()

    def test_reset(self, analyzer):
        for _ in range(10):
            analyzer.update(99.95, 100.05)
        analyzer.reset()
        assert len(analyzer.spreads) == 0
        assert len(analyzer.history) == 0


class TestDepthEstimator:
    """Tests for DepthEstimator"""

    @pytest.fixture
    def estimator(self):
        return DepthEstimator(window=50, adv_period=20)

    def test_init(self, estimator):
        assert estimator.adv_period == 20

    def test_update(self, estimator):
        estimator.update(100.0, 10000)
        assert len(estimator.prices) == 1
        assert len(estimator.volumes) == 1

    def test_get_adv(self, estimator):
        for _ in range(25):
            estimator.update(100.0, 10000)
        assert estimator.get_adv() == 10000

    def test_get_adv_empty(self, estimator):
        assert estimator.get_adv() == 0.0

    def test_depth_estimate(self, estimator):
        for i in range(30):
            # Low volatility prices
            estimator.update(100.0 + np.random.randn() * 0.01, 1000000)
        depth = estimator.get_depth_estimate()
        assert depth > 0

    def test_depth_estimate_insufficient_data(self, estimator):
        estimator.update(100.0, 10000)
        depth = estimator.get_depth_estimate()
        # Should return conservative estimate
        assert depth >= 0

    def test_liquidity_level_very_high(self, estimator):
        for _ in range(25):
            estimator.update(100.0, 15_000_000)
        assert estimator.estimate_liquidity_level() == LiquidityLevel.VERY_HIGH

    def test_liquidity_level_high(self, estimator):
        for _ in range(25):
            estimator.update(100.0, 2_000_000)
        assert estimator.estimate_liquidity_level() == LiquidityLevel.HIGH

    def test_liquidity_level_normal(self, estimator):
        for _ in range(25):
            estimator.update(100.0, 500_000)
        assert estimator.estimate_liquidity_level() == LiquidityLevel.NORMAL

    def test_liquidity_level_low(self, estimator):
        for _ in range(25):
            estimator.update(100.0, 50_000)
        assert estimator.estimate_liquidity_level() == LiquidityLevel.LOW

    def test_liquidity_level_very_low(self, estimator):
        for _ in range(25):
            estimator.update(100.0, 5_000)
        assert estimator.estimate_liquidity_level() == LiquidityLevel.VERY_LOW

    def test_reset(self, estimator):
        for _ in range(10):
            estimator.update(100.0, 10000)
        estimator.reset()
        assert len(estimator.volumes) == 0
        assert len(estimator.prices) == 0


class TestMarketImpactModel:
    """Tests for MarketImpactModel"""

    @pytest.fixture
    def model(self):
        return MarketImpactModel(volatility=0.02, participation_rate=0.1)

    def test_init(self, model):
        assert model.volatility == 0.02

    def test_estimate_impact_small_order(self, model):
        impact = model.estimate_impact(
            order_size=1000,
            adv=1_000_000,
            price=100.0
        )
        assert impact.expected_impact_pct < 1.0
        assert impact.recommended_algo == "DMA"

    def test_estimate_impact_medium_order(self, model):
        impact = model.estimate_impact(
            order_size=100_000,
            adv=1_000_000,
            price=100.0
        )
        assert impact.recommended_algo in ["IS", "VWAP"]

    def test_estimate_impact_large_order(self, model):
        impact = model.estimate_impact(
            order_size=500_000,
            adv=1_000_000,
            price=100.0
        )
        assert impact.expected_impact_pct > 0.5
        assert impact.recommended_algo in ["VWAP", "TWAP"]

    def test_urgency_affects_impact(self, model):
        normal = model.estimate_impact(1000, 100000, 100.0, urgency="normal")
        high = model.estimate_impact(1000, 100000, 100.0, urgency="high")
        low = model.estimate_impact(1000, 100000, 100.0, urgency="low")

        assert high.expected_impact_pct > normal.expected_impact_pct
        assert low.expected_impact_pct < normal.expected_impact_pct

    def test_buy_vs_sell_slippage(self, model):
        buy = model.estimate_impact(1000, 100000, 100.0, is_buy=True)
        sell = model.estimate_impact(1000, 100000, 100.0, is_buy=False)

        assert buy.expected_slippage > 0
        assert sell.expected_slippage < 0

    def test_optimal_horizon_small(self, model):
        horizon = model.estimate_optimal_horizon(1000, 1_000_000)
        assert horizon <= 30  # Quick execution

    def test_optimal_horizon_large(self, model):
        horizon = model.estimate_optimal_horizon(500_000, 1_000_000)
        assert horizon >= 60  # Longer horizon


class TestLiquidityRiskAnalyzer:
    """Tests for LiquidityRiskAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return LiquidityRiskAnalyzer(
            spread_threshold_bps=50.0,
            volume_threshold_pct=20.0
        )

    def test_init(self, analyzer):
        assert analyzer.spread_threshold_bps == 50.0

    def test_update_no_alert(self, analyzer):
        alert = analyzer.update(10.0, 100000)
        assert alert is None

    def test_spread_warning(self, analyzer):
        alert = analyzer.update(75.0, 100000)
        assert alert is not None
        assert alert["type"] == "spread_warning"

    def test_spread_warning_severity(self, analyzer):
        medium = analyzer.update(75.0, 100000)
        high = analyzer.update(150.0, 100000)

        assert medium["severity"] == "medium"
        assert high["severity"] == "high"

    def test_volume_warning(self, analyzer):
        # Build baseline
        for _ in range(25):
            analyzer.update(10.0, 100000)

        # Volume drop
        alert = analyzer.update(10.0, 10000)  # 10% of average
        assert alert is not None
        assert alert["type"] == "volume_warning"

    def test_liquidity_var(self, analyzer):
        for i in range(20):
            analyzer.update(10 + i * 2, 100000)

        var = analyzer.get_liquidity_var(0.95)
        assert var > 0

    def test_liquidity_var_insufficient_data(self, analyzer):
        analyzer.update(10.0, 100000)
        assert analyzer.get_liquidity_var() == 0.0

    def test_is_stressed_true(self, analyzer):
        for _ in range(15):
            analyzer.update(75.0, 100000)
        assert analyzer.is_stressed()

    def test_is_stressed_false(self, analyzer):
        for _ in range(15):
            analyzer.update(10.0, 100000)
        assert not analyzer.is_stressed()

    def test_get_recent_alerts(self, analyzer):
        for _ in range(5):
            analyzer.update(75.0, 100000)  # Generate alerts

        alerts = analyzer.get_recent_alerts(3)
        assert len(alerts) <= 3

    def test_reset(self, analyzer):
        analyzer.update(75.0, 100000)
        analyzer.reset()
        assert len(analyzer.spread_history) == 0
        assert len(analyzer.alerts) == 0


class TestExecutionAnalyzer:
    """Tests for ExecutionAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return ExecutionAnalyzer()

    def test_analyze_good_execution(self, analyzer):
        quality = analyzer.analyze_execution(
            fill_price=100.01,
            arrival_price=100.0,
            order_size=1000,
            vwap=100.02,
            side="buy"
        )
        assert quality.slippage_bps < 0  # Beat VWAP
        assert quality.quality_score == 100

    def test_analyze_poor_execution(self, analyzer):
        quality = analyzer.analyze_execution(
            fill_price=101.0,
            arrival_price=100.0,
            order_size=1000,
            vwap=100.2,
            side="buy"
        )
        assert quality.slippage_bps > 50
        assert quality.quality_score < 50

    def test_sell_side_slippage(self, analyzer):
        quality = analyzer.analyze_execution(
            fill_price=99.90,
            arrival_price=100.0,
            order_size=1000,
            vwap=99.95,
            side="sell"
        )
        # Sold below VWAP = bad
        assert quality.slippage_bps > 0

    def test_average_quality(self, analyzer):
        analyzer.analyze_execution(100.01, 100.0, 1000, 100.02, "buy")
        analyzer.analyze_execution(100.05, 100.0, 1000, 100.02, "buy")

        avg = analyzer.get_average_quality()
        assert 0 <= avg <= 100

    def test_average_slippage(self, analyzer):
        analyzer.analyze_execution(100.01, 100.0, 1000, 100.02, "buy")
        analyzer.analyze_execution(100.05, 100.0, 1000, 100.02, "buy")

        slippage = analyzer.get_average_slippage()
        # Should be mixed
        assert isinstance(slippage, float)

    def test_execution_stats(self, analyzer):
        for i in range(10):
            fill = 100.0 + (i % 3 - 1) * 0.02
            analyzer.analyze_execution(fill, 100.0, 1000, 100.0, "buy")

        stats = analyzer.get_execution_stats()
        assert stats["count"] == 10
        assert "beat_vwap_pct" in stats

    def test_execution_stats_empty(self, analyzer):
        stats = analyzer.get_execution_stats()
        assert stats["count"] == 0

    def test_reset(self, analyzer):
        analyzer.analyze_execution(100.01, 100.0, 1000, 100.02, "buy")
        analyzer.reset()
        assert len(analyzer.executions) == 0


class TestLiquidityAnalyzer:
    """Tests for comprehensive LiquidityAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return LiquidityAnalyzer(
            volatility=0.02,
            spread_window=50,
            adv_period=20
        )

    def test_init(self, analyzer):
        assert analyzer.spread_analyzer is not None
        assert analyzer.impact_model is not None

    def test_update(self, analyzer):
        result = analyzer.update(99.95, 100.05, 100.0, 100000)

        assert "spread" in result
        assert "liquidity_score" in result
        assert "adv" in result

    def test_update_multiple(self, analyzer):
        for i in range(30):
            result = analyzer.update(99.95, 100.05, 100.0, 100000)

        assert result["adv"] > 0
        assert result["depth_estimate"] > 0

    def test_liquidity_score_calculated(self, analyzer):
        for _ in range(30):
            analyzer.update(99.99, 100.01, 100.0, 1000000)

        assert analyzer.last_score is not None
        assert analyzer.last_score.score > 50  # Good liquidity

    def test_estimate_impact(self, analyzer):
        for _ in range(25):
            analyzer.update(99.95, 100.05, 100.0, 100000)

        impact = analyzer.estimate_impact(10000, 100.0)
        assert impact.order_size == 10000
        assert impact.expected_impact_pct > 0

    def test_analyze_execution(self, analyzer):
        quality = analyzer.analyze_execution(
            fill_price=100.02,
            arrival_price=100.0,
            order_size=1000,
            vwap=100.01
        )
        assert quality is not None
        assert quality.quality_score >= 0

    def test_summary(self, analyzer):
        for _ in range(30):
            analyzer.update(99.95, 100.05, 100.0, 100000)

        summary = analyzer.get_summary()
        assert "average_spread_bps" in summary
        assert "liquidity_level" in summary
        assert "execution_stats" in summary

    def test_stress_detection(self, analyzer):
        # Wide spreads = stress
        for _ in range(30):
            analyzer.update(99.0, 101.0, 100.0, 10000)

        assert analyzer.risk_analyzer.is_stressed()

    def test_reset(self, analyzer):
        for _ in range(30):
            analyzer.update(99.95, 100.05, 100.0, 100000)

        analyzer.reset()
        assert analyzer.last_score is None


class TestLiquidityIntegration:
    """Integration tests for liquidity analysis"""

    def test_high_liquidity_scenario(self):
        """Test high liquidity market conditions"""
        analyzer = LiquidityAnalyzer()

        # High liquidity: tight spreads, high volume
        for _ in range(50):
            analyzer.update(99.99, 100.01, 100.0, 5_000_000)

        summary = analyzer.get_summary()
        assert summary["liquidity_level"] in ["very_high", "high"]
        assert summary["average_spread_bps"] < 10

    def test_low_liquidity_scenario(self):
        """Test low liquidity market conditions"""
        analyzer = LiquidityAnalyzer()

        # Low liquidity: wide spreads, low volume
        for _ in range(50):
            analyzer.update(99.0, 101.0, 100.0, 10_000)

        summary = analyzer.get_summary()
        assert summary["liquidity_level"] in ["low", "very_low"]
        assert summary["average_spread_bps"] > 100

    def test_liquidity_deterioration(self):
        """Test detecting liquidity deterioration"""
        analyzer = LiquidityAnalyzer()

        # Good liquidity first
        for _ in range(20):
            analyzer.update(99.99, 100.01, 100.0, 1_000_000)

        # Capture the spread during transition
        widening_detected = False
        for _ in range(10):
            analyzer.update(99.50, 100.50, 100.0, 100_000)
            if analyzer.spread_analyzer.is_spread_widening():
                widening_detected = True
                break

        # Also check that average spread is now much higher
        avg_spread = analyzer.spread_analyzer.get_average_spread()
        assert avg_spread > 50 or widening_detected  # Spread has worsened significantly

    def test_impact_estimation_accuracy(self):
        """Test impact estimation scales with order size"""
        analyzer = LiquidityAnalyzer()

        for _ in range(30):
            analyzer.update(99.95, 100.05, 100.0, 1_000_000)

        small = analyzer.estimate_impact(1000, 100.0)
        large = analyzer.estimate_impact(500000, 100.0)

        assert large.expected_impact_pct > small.expected_impact_pct
        assert large.recommended_algo != small.recommended_algo


class TestLiquidityEdgeCases:
    """Edge case tests"""

    def test_zero_volume(self):
        analyzer = LiquidityAnalyzer()
        result = analyzer.update(99.95, 100.05, 100.0, 0)
        assert "liquidity_score" in result

    def test_zero_spread(self):
        analyzer = LiquidityAnalyzer()
        result = analyzer.update(100.0, 100.0, 100.0, 10000)
        assert result["spread"]["spread_bps"] == 0

    def test_negative_spread_handled(self):
        # Crossed market (invalid but should handle)
        analyzer = LiquidityAnalyzer()
        result = analyzer.update(100.05, 99.95, 100.0, 10000)
        assert "spread" in result

    def test_very_high_volume(self):
        analyzer = LiquidityAnalyzer()
        result = analyzer.update(99.95, 100.05, 100.0, 10**9)
        assert result["liquidity_level"] == "very_high"

    def test_impact_with_zero_adv(self):
        analyzer = LiquidityAnalyzer()
        # No updates yet, ADV is 0
        impact = analyzer.estimate_impact(10000, 100.0)
        assert impact is not None
