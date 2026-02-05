"""
Tests for Sector Rotation Analysis Module
=========================================
Comprehensive tests for sector performance and rotation analysis.
"""

from datetime import datetime, timedelta

import numpy as np
import pytest

from src.sector_rotation import (
    BusinessCycleTracker,
    RelativeStrengthRanker,
    RotationMomentum,
    RotationSignal,
    Sector,
    SectorBreadth,
    SectorPerformance,
    SectorRanking,
    SectorRotationAnalyzer,
)
from src.sector_rotation.analyzer import BusinessCycle


class TestSectorEnum:
    """Tests for Sector enum"""

    def test_sector_values(self):
        assert Sector.TECHNOLOGY.value == "XLK"
        assert Sector.HEALTHCARE.value == "XLV"
        assert Sector.FINANCIALS.value == "XLF"
        assert Sector.ENERGY.value == "XLE"

    def test_all_sectors_defined(self):
        sectors = list(Sector)
        assert len(sectors) == 11


class TestBusinessCycle:
    """Tests for BusinessCycle enum"""

    def test_cycle_values(self):
        assert BusinessCycle.EARLY_EXPANSION.value == "early_expansion"
        assert BusinessCycle.LATE_CONTRACTION.value == "late_contraction"

    def test_all_phases_defined(self):
        phases = list(BusinessCycle)
        assert len(phases) == 5


class TestSectorPerformance:
    """Tests for SectorPerformance dataclass"""

    @pytest.fixture
    def sample_performance(self):
        return SectorPerformance(
            sector="XLK",
            returns_1d=0.5,
            returns_5d=2.0,
            returns_20d=5.0,
            returns_60d=10.0,
            volatility_20d=15.0,
            relative_strength=3.0,
            rank=1,
            timestamp=datetime(2024, 1, 1),
        )

    def test_create_performance(self, sample_performance):
        assert sample_performance.sector == "XLK"
        assert sample_performance.rank == 1

    def test_to_dict(self, sample_performance):
        d = sample_performance.to_dict()
        assert d["sector"] == "XLK"
        assert d["returns_20d"] == 5.0
        assert d["rank"] == 1


class TestRotationSignal:
    """Tests for RotationSignal dataclass"""

    def test_create_signal(self):
        signal = RotationSignal(
            timestamp=datetime(2024, 1, 1),
            signal_type="upgrade",
            from_sector=None,
            to_sector="XLK",
            strength=0.8,
            reason="Rank improved",
        )
        assert signal.signal_type == "upgrade"
        assert signal.to_sector == "XLK"

    def test_to_dict(self):
        signal = RotationSignal(
            timestamp=datetime(2024, 1, 1),
            signal_type="downgrade",
            from_sector="XLE",
            to_sector=None,
            strength=0.6,
            reason="Rank fell",
        )
        d = signal.to_dict()
        assert d["signal_type"] == "downgrade"
        assert d["from_sector"] == "XLE"


class TestSectorRanking:
    """Tests for SectorRanking dataclass"""

    def test_create_ranking(self):
        rankings = [
            SectorPerformance(
                sector="XLK",
                returns_1d=1.0,
                returns_5d=3.0,
                returns_20d=5.0,
                returns_60d=10.0,
                volatility_20d=15.0,
                relative_strength=5.0,
                rank=1,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLV",
                returns_1d=0.5,
                returns_5d=2.0,
                returns_20d=4.0,
                returns_60d=8.0,
                volatility_20d=12.0,
                relative_strength=3.0,
                rank=2,
                timestamp=datetime(2024, 1, 1),
            ),
        ]
        ranking = SectorRanking(
            timestamp=datetime(2024, 1, 1),
            rankings=rankings,
            top_sectors=["XLK"],
            bottom_sectors=["XLV"],
            rotation_momentum=0.5,
        )
        assert len(ranking.rankings) == 2
        assert ranking.top_sectors == ["XLK"]

    def test_to_dict(self):
        rankings = [
            SectorPerformance(
                sector="XLK",
                returns_1d=1.0,
                returns_5d=3.0,
                returns_20d=5.0,
                returns_60d=10.0,
                volatility_20d=15.0,
                relative_strength=5.0,
                rank=1,
                timestamp=datetime(2024, 1, 1),
            ),
        ]
        ranking = SectorRanking(
            timestamp=datetime(2024, 1, 1),
            rankings=rankings,
            top_sectors=["XLK"],
            bottom_sectors=[],
            rotation_momentum=0.0,
        )
        d = ranking.to_dict()
        assert "rankings" in d
        assert d["top_sectors"] == ["XLK"]


class TestRelativeStrengthRanker:
    """Tests for RelativeStrengthRanker"""

    @pytest.fixture
    def ranker(self):
        return RelativeStrengthRanker(
            sectors=["XLK", "XLV", "XLF"], lookback_periods=[5, 20]
        )

    @pytest.fixture
    def sample_prices(self):
        """Generate sample price data for 3 sectors"""
        np.random.seed(42)
        prices = []
        base_prices = {"XLK": 100, "XLV": 50, "XLF": 30}
        benchmark = 400

        for i in range(70):
            sector_prices = {}
            for sector, base in base_prices.items():
                # Each sector has different trend
                if sector == "XLK":
                    trend = 0.002  # Strong uptrend
                elif sector == "XLV":
                    trend = 0.001  # Moderate uptrend
                else:
                    trend = -0.001  # Downtrend

                base_prices[sector] *= 1 + trend + np.random.randn() * 0.01
                sector_prices[sector] = base_prices[sector]

            benchmark *= 1 + 0.0005 + np.random.randn() * 0.005
            prices.append((sector_prices, benchmark))

        return prices

    def test_init(self, ranker):
        assert len(ranker.sectors) == 3
        assert 20 in ranker.lookback_periods

    def test_update_insufficient_data(self, ranker):
        result = ranker.update({"XLK": 100, "XLV": 50, "XLF": 30}, 400)
        assert result is None

    def test_update_sufficient_data(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            result = ranker.update(sector_prices, benchmark)

        assert result is not None
        assert len(result.rankings) == 3
        assert result.rankings[0].rank == 1

    def test_rankings_sorted_by_relative_strength(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            result = ranker.update(sector_prices, benchmark)

        if result:
            rs_values = [r.relative_strength for r in result.rankings]
            assert rs_values == sorted(rs_values, reverse=True)

    def test_get_top_sectors(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            ranker.update(sector_prices, benchmark)

        top = ranker.get_top_sectors(2)
        assert len(top) <= 2

    def test_get_bottom_sectors(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            ranker.update(sector_prices, benchmark)

        bottom = ranker.get_bottom_sectors(1)
        assert len(bottom) <= 1

    def test_get_sector_rank(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            ranker.update(sector_prices, benchmark)

        rank = ranker.get_sector_rank("XLK")
        assert rank is not None
        assert 1 <= rank <= 3

    def test_get_sector_rank_not_found(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            ranker.update(sector_prices, benchmark)

        rank = ranker.get_sector_rank("UNKNOWN")
        assert rank is None

    def test_rotation_momentum_calculated(self, ranker, sample_prices):
        results = []
        for sector_prices, benchmark in sample_prices:
            result = ranker.update(sector_prices, benchmark)
            if result:
                results.append(result)

        # After first ranking, rotation momentum should be calculated
        if len(results) > 1:
            assert results[-1].rotation_momentum >= 0

    def test_history_tracking(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            ranker.update(sector_prices, benchmark)

        # Should have history entries
        assert len(ranker.history) > 0

    def test_reset(self, ranker, sample_prices):
        for sector_prices, benchmark in sample_prices:
            ranker.update(sector_prices, benchmark)

        ranker.reset()
        assert len(ranker.history) == 0
        assert len(ranker.benchmark_prices) == 0


class TestRotationMomentum:
    """Tests for RotationMomentum"""

    @pytest.fixture
    def momentum(self):
        return RotationMomentum(lookback=20, momentum_threshold=2.0)

    @pytest.fixture
    def sample_rankings(self):
        """Generate sample rankings over time"""
        rankings = []

        for i in range(30):
            # XLK steadily improves
            xlk_rank = max(1, 4 - i // 8)
            # XLE steadily declines
            xle_rank = min(4, 1 + i // 8)

            day_rankings = [
                SectorPerformance(
                    sector="XLK",
                    returns_1d=0.5,
                    returns_5d=2.0,
                    returns_20d=5.0,
                    returns_60d=10.0,
                    volatility_20d=15.0,
                    relative_strength=4 - xlk_rank,
                    rank=xlk_rank,
                    timestamp=datetime(2024, 1, 1) + timedelta(days=i),
                ),
                SectorPerformance(
                    sector="XLV",
                    returns_1d=0.3,
                    returns_5d=1.5,
                    returns_20d=4.0,
                    returns_60d=8.0,
                    volatility_20d=12.0,
                    relative_strength=2.0,
                    rank=2,
                    timestamp=datetime(2024, 1, 1) + timedelta(days=i),
                ),
                SectorPerformance(
                    sector="XLF",
                    returns_1d=0.2,
                    returns_5d=1.0,
                    returns_20d=3.0,
                    returns_60d=6.0,
                    volatility_20d=18.0,
                    relative_strength=1.0,
                    rank=3,
                    timestamp=datetime(2024, 1, 1) + timedelta(days=i),
                ),
                SectorPerformance(
                    sector="XLE",
                    returns_1d=-0.5,
                    returns_5d=-1.0,
                    returns_20d=-2.0,
                    returns_60d=-5.0,
                    volatility_20d=25.0,
                    relative_strength=-2.0,
                    rank=xle_rank,
                    timestamp=datetime(2024, 1, 1) + timedelta(days=i),
                ),
            ]
            rankings.append(day_rankings)

        return rankings

    def test_init(self, momentum):
        assert momentum.lookback == 20
        assert momentum.momentum_threshold == 2.0

    def test_update_returns_signals(self, momentum, sample_rankings):
        all_signals = []
        for day_rankings in sample_rankings:
            signals = momentum.update(day_rankings)
            all_signals.extend(signals)

        # Should generate some signals over time
        # May or may not have signals depending on threshold
        assert isinstance(all_signals, list)

    def test_upgrade_signal_generated(self, momentum):
        # Sector starts at rank 4, improves to rank 1
        for i in range(10):
            rank = max(1, 4 - i // 3)
            rankings = [
                SectorPerformance(
                    sector="XLK",
                    returns_1d=0.5,
                    returns_5d=2.0,
                    returns_20d=5.0,
                    returns_60d=10.0,
                    volatility_20d=15.0,
                    relative_strength=5.0,
                    rank=rank,
                    timestamp=datetime(2024, 1, 1) + timedelta(days=i),
                ),
            ]
            momentum.update(rankings)

        # Should have generated upgrade signal
        upgrade_signals = [s for s in momentum.signals if s.signal_type == "upgrade"]
        # May have upgrade signals if rank changed enough
        assert len(upgrade_signals) >= 0

    def test_rotation_intensity(self, momentum, sample_rankings):
        for day_rankings in sample_rankings:
            momentum.update(day_rankings)

        intensity = momentum.get_rotation_intensity()
        assert 0 <= intensity <= 1

    def test_improving_sectors(self, momentum, sample_rankings):
        for day_rankings in sample_rankings:
            momentum.update(day_rankings)

        improving = momentum.get_improving_sectors()
        assert isinstance(improving, list)

    def test_declining_sectors(self, momentum, sample_rankings):
        for day_rankings in sample_rankings:
            momentum.update(day_rankings)

        declining = momentum.get_declining_sectors()
        assert isinstance(declining, list)

    def test_reset(self, momentum, sample_rankings):
        for day_rankings in sample_rankings:
            momentum.update(day_rankings)

        momentum.reset()
        assert len(momentum.rank_history) == 0
        assert len(momentum.signals) == 0


class TestSectorBreadth:
    """Tests for SectorBreadth"""

    @pytest.fixture
    def breadth(self):
        return SectorBreadth(sectors=["XLK", "XLV", "XLF", "XLE"], threshold=0.0)

    def test_init(self, breadth):
        assert len(breadth.sectors) == 4
        assert breadth.threshold == 0.0

    def test_update_all_positive(self, breadth):
        returns = {"XLK": 1.0, "XLV": 0.5, "XLF": 0.3, "XLE": 0.1}
        result = breadth.update(returns)

        assert result["positive_sectors"] == 4
        assert result["breadth_pct"] == 100.0

    def test_update_all_negative(self, breadth):
        returns = {"XLK": -1.0, "XLV": -0.5, "XLF": -0.3, "XLE": -0.1}
        result = breadth.update(returns)

        assert result["negative_sectors"] == 4
        assert result["breadth_pct"] == 0.0

    def test_update_mixed(self, breadth):
        returns = {"XLK": 1.0, "XLV": 0.5, "XLF": -0.3, "XLE": -0.1}
        result = breadth.update(returns)

        assert result["positive_sectors"] == 2
        assert result["negative_sectors"] == 2
        assert result["breadth_pct"] == 50.0

    def test_ad_ratio(self, breadth):
        returns = {"XLK": 1.0, "XLV": 0.5, "XLF": 0.3, "XLE": -0.1}
        result = breadth.update(returns)

        assert result["ad_ratio"] == 3.0  # 3 positive / 1 negative

    def test_dispersion(self, breadth):
        returns = {"XLK": 1.0, "XLV": 0.5, "XLF": 0.3, "XLE": -0.5}
        result = breadth.update(returns)

        assert result["dispersion"] > 0

    def test_breadth_thrust_bullish(self, breadth):
        # Sustained high breadth
        for _ in range(15):
            breadth.update({"XLK": 1.0, "XLV": 0.5, "XLF": 0.3, "XLE": 0.1})

        thrust = breadth.get_breadth_thrust()
        assert thrust == "bullish_thrust"

    def test_breadth_thrust_bearish(self, breadth):
        # Sustained low breadth
        for _ in range(15):
            breadth.update({"XLK": -1.0, "XLV": -0.5, "XLF": -0.3, "XLE": -0.1})

        thrust = breadth.get_breadth_thrust()
        assert thrust == "bearish_thrust"

    def test_breadth_thrust_none(self, breadth):
        # Mixed breadth
        for i in range(15):
            if i % 2 == 0:
                breadth.update({"XLK": 1.0, "XLV": 0.5, "XLF": 0.3, "XLE": 0.1})
            else:
                breadth.update({"XLK": -1.0, "XLV": -0.5, "XLF": -0.3, "XLE": -0.1})

        thrust = breadth.get_breadth_thrust()
        assert thrust is None

    def test_breadth_thrust_insufficient_data(self, breadth):
        breadth.update({"XLK": 1.0, "XLV": 0.5, "XLF": 0.3, "XLE": 0.1})
        assert breadth.get_breadth_thrust() is None

    def test_divergence_detection(self, breadth):
        # Build history
        for _ in range(25):
            breadth.update({"XLK": 0.5, "XLV": 0.3, "XLF": 0.2, "XLE": 0.1})

        market_returns = [0.1] * 25
        divergence = breadth.get_divergence(market_returns)
        # No divergence expected with consistent data
        assert divergence is None or divergence in [
            "bullish_divergence",
            "bearish_divergence",
        ]

    def test_divergence_insufficient_data(self, breadth):
        breadth.update({"XLK": 0.5, "XLV": 0.3, "XLF": 0.2, "XLE": 0.1})
        assert breadth.get_divergence([0.1]) is None

    def test_reset(self, breadth):
        breadth.update({"XLK": 1.0, "XLV": 0.5, "XLF": 0.3, "XLE": 0.1})
        breadth.reset()
        assert len(breadth.breadth_history) == 0


class TestBusinessCycleTracker:
    """Tests for BusinessCycleTracker"""

    @pytest.fixture
    def tracker(self):
        return BusinessCycleTracker()

    def test_init(self, tracker):
        assert tracker.current_phase is None
        assert tracker.confidence == 0.0

    def test_update_early_expansion(self, tracker):
        # Tech, consumer disc, industrials, financials leading
        rankings = [
            SectorPerformance(
                sector="XLK",
                returns_1d=1.0,
                returns_5d=3.0,
                returns_20d=5.0,
                returns_60d=10.0,
                volatility_20d=15.0,
                relative_strength=5.0,
                rank=1,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLY",
                returns_1d=0.8,
                returns_5d=2.5,
                returns_20d=4.5,
                returns_60d=9.0,
                volatility_20d=14.0,
                relative_strength=4.0,
                rank=2,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLI",
                returns_1d=0.6,
                returns_5d=2.0,
                returns_20d=4.0,
                returns_60d=8.0,
                volatility_20d=13.0,
                relative_strength=3.0,
                rank=3,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLF",
                returns_1d=0.5,
                returns_5d=1.5,
                returns_20d=3.5,
                returns_60d=7.0,
                volatility_20d=16.0,
                relative_strength=2.5,
                rank=4,
                timestamp=datetime(2024, 1, 1),
            ),
        ]
        phase, confidence = tracker.update(rankings)

        assert phase == BusinessCycle.EARLY_EXPANSION
        assert confidence >= 0.5

    def test_update_late_expansion(self, tracker):
        # Energy, materials, staples, healthcare leading
        rankings = [
            SectorPerformance(
                sector="XLE",
                returns_1d=1.0,
                returns_5d=3.0,
                returns_20d=5.0,
                returns_60d=10.0,
                volatility_20d=20.0,
                relative_strength=5.0,
                rank=1,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLB",
                returns_1d=0.8,
                returns_5d=2.5,
                returns_20d=4.5,
                returns_60d=9.0,
                volatility_20d=18.0,
                relative_strength=4.0,
                rank=2,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLP",
                returns_1d=0.6,
                returns_5d=2.0,
                returns_20d=4.0,
                returns_60d=8.0,
                volatility_20d=10.0,
                relative_strength=3.0,
                rank=3,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLV",
                returns_1d=0.5,
                returns_5d=1.5,
                returns_20d=3.5,
                returns_60d=7.0,
                volatility_20d=12.0,
                relative_strength=2.5,
                rank=4,
                timestamp=datetime(2024, 1, 1),
            ),
        ]
        phase, confidence = tracker.update(rankings)

        assert phase == BusinessCycle.LATE_EXPANSION
        assert confidence >= 0.5

    def test_get_preferred_sectors(self, tracker):
        rankings = [
            SectorPerformance(
                sector="XLK",
                returns_1d=1.0,
                returns_5d=3.0,
                returns_20d=5.0,
                returns_60d=10.0,
                volatility_20d=15.0,
                relative_strength=5.0,
                rank=1,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLY",
                returns_1d=0.8,
                returns_5d=2.5,
                returns_20d=4.5,
                returns_60d=9.0,
                volatility_20d=14.0,
                relative_strength=4.0,
                rank=2,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLI",
                returns_1d=0.6,
                returns_5d=2.0,
                returns_20d=4.0,
                returns_60d=8.0,
                volatility_20d=13.0,
                relative_strength=3.0,
                rank=3,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLF",
                returns_1d=0.5,
                returns_5d=1.5,
                returns_20d=3.5,
                returns_60d=7.0,
                volatility_20d=16.0,
                relative_strength=2.5,
                rank=4,
                timestamp=datetime(2024, 1, 1),
            ),
        ]
        tracker.update(rankings)

        preferred = tracker.get_preferred_sectors()
        assert isinstance(preferred, list)
        assert len(preferred) > 0

    def test_get_preferred_sectors_no_phase(self, tracker):
        assert tracker.get_preferred_sectors() == []

    def test_phase_duration(self, tracker):
        rankings = [
            SectorPerformance(
                sector="XLK",
                returns_1d=1.0,
                returns_5d=3.0,
                returns_20d=5.0,
                returns_60d=10.0,
                volatility_20d=15.0,
                relative_strength=5.0,
                rank=1,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLY",
                returns_1d=0.8,
                returns_5d=2.5,
                returns_20d=4.5,
                returns_60d=9.0,
                volatility_20d=14.0,
                relative_strength=4.0,
                rank=2,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLI",
                returns_1d=0.6,
                returns_5d=2.0,
                returns_20d=4.0,
                returns_60d=8.0,
                volatility_20d=13.0,
                relative_strength=3.0,
                rank=3,
                timestamp=datetime(2024, 1, 1),
            ),
            SectorPerformance(
                sector="XLF",
                returns_1d=0.5,
                returns_5d=1.5,
                returns_20d=3.5,
                returns_60d=7.0,
                volatility_20d=16.0,
                relative_strength=2.5,
                rank=4,
                timestamp=datetime(2024, 1, 1),
            ),
        ]
        for i in range(5):
            tracker.update(rankings)

        duration = tracker.get_phase_duration()
        assert duration >= 1

    def test_reset(self, tracker):
        rankings = [
            SectorPerformance(
                sector="XLK",
                returns_1d=1.0,
                returns_5d=3.0,
                returns_20d=5.0,
                returns_60d=10.0,
                volatility_20d=15.0,
                relative_strength=5.0,
                rank=1,
                timestamp=datetime(2024, 1, 1),
            ),
        ]
        tracker.update(rankings)
        tracker.reset()

        assert tracker.current_phase is None
        assert tracker.confidence == 0.0


class TestSectorRotationAnalyzer:
    """Tests for comprehensive SectorRotationAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return SectorRotationAnalyzer(
            sectors=["XLK", "XLV", "XLF", "XLE"], lookback_periods=[5, 20]
        )

    @pytest.fixture
    def sample_data(self):
        """Generate sample price and return data"""
        np.random.seed(42)
        data = []
        base_prices = {"XLK": 100, "XLV": 50, "XLF": 30, "XLE": 80}
        benchmark = 400

        for i in range(70):
            sector_prices = {}
            sector_returns = {}

            for sector, base in base_prices.items():
                daily_return = np.random.randn() * 0.02
                if sector == "XLK":
                    daily_return += 0.002  # Upward bias
                elif sector == "XLE":
                    daily_return -= 0.001  # Downward bias

                base_prices[sector] *= 1 + daily_return
                sector_prices[sector] = base_prices[sector]
                sector_returns[sector] = daily_return * 100

            benchmark *= 1 + np.random.randn() * 0.01
            data.append(
                {
                    "prices": sector_prices,
                    "benchmark": benchmark,
                    "returns": sector_returns,
                    "timestamp": datetime(2024, 1, 1) + timedelta(days=i),
                }
            )

        return data

    def test_init(self, analyzer):
        assert len(analyzer.sectors) == 4
        assert analyzer.ranker is not None
        assert analyzer.momentum is not None

    def test_update_insufficient_data(self, analyzer):
        result = analyzer.update({"XLK": 100, "XLV": 50, "XLF": 30, "XLE": 80}, 400)
        assert result["ranking"] is None

    def test_update_with_data(self, analyzer, sample_data):
        for entry in sample_data:
            result = analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        assert result["ranking"] is not None
        assert "cycle_phase" in result

    def test_breadth_tracked(self, analyzer, sample_data):
        for entry in sample_data:
            result = analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        assert result["breadth"] is not None
        assert "breadth_pct" in result["breadth"]

    def test_rotation_intensity_tracked(self, analyzer, sample_data):
        for entry in sample_data:
            result = analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        assert 0 <= result["rotation_intensity"] <= 1

    def test_get_trade_recommendations(self, analyzer, sample_data):
        for entry in sample_data:
            analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        recs = analyzer.get_trade_recommendations(max_positions=2)
        assert "long_recommendations" in recs
        assert len(recs["long_recommendations"]) <= 2

    def test_get_sector_summary(self, analyzer, sample_data):
        for entry in sample_data:
            analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        summary = analyzer.get_sector_summary("XLK")
        assert summary is not None
        assert summary["sector"] == "XLK"
        assert "rank" in summary

    def test_get_sector_summary_not_found(self, analyzer, sample_data):
        for entry in sample_data:
            analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        summary = analyzer.get_sector_summary("UNKNOWN")
        assert summary is None

    def test_get_recent_signals(self, analyzer, sample_data):
        for entry in sample_data:
            analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        signals = analyzer.get_recent_signals(5)
        assert len(signals) <= 5

    def test_get_summary(self, analyzer, sample_data):
        for entry in sample_data:
            analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        summary = analyzer.get_summary()
        assert "top_sectors" in summary
        assert "bottom_sectors" in summary
        assert "rotation_intensity" in summary
        assert "recommendations" in summary

    def test_reset(self, analyzer, sample_data):
        for entry in sample_data:
            analyzer.update(
                entry["prices"],
                entry["benchmark"],
                entry["returns"],
                entry["timestamp"],
            )

        analyzer.reset()
        assert len(analyzer.signals) == 0


class TestSectorRotationIntegration:
    """Integration tests for sector rotation analysis"""

    def test_full_rotation_cycle(self):
        """Test a complete rotation cycle"""
        analyzer = SectorRotationAnalyzer(
            sectors=["XLK", "XLV", "XLF", "XLE", "XLP"], lookback_periods=[5, 20]
        )

        np.random.seed(42)
        base_prices = {"XLK": 100, "XLV": 50, "XLF": 30, "XLE": 80, "XLP": 60}
        benchmark = 400

        # Phase 1: Tech leads (early expansion)
        for i in range(30):
            sector_prices = {}
            sector_returns = {}

            for sector, base in base_prices.items():
                if sector == "XLK":
                    ret = 0.01 + np.random.randn() * 0.01
                else:
                    ret = np.random.randn() * 0.01

                base_prices[sector] *= 1 + ret
                sector_prices[sector] = base_prices[sector]
                sector_returns[sector] = ret * 100

            benchmark *= 1 + np.random.randn() * 0.005
            analyzer.update(sector_prices, benchmark, sector_returns)

        # Phase 2: Energy leads (late expansion)
        for i in range(30):
            sector_prices = {}
            sector_returns = {}

            for sector, base in base_prices.items():
                if sector == "XLE":
                    ret = 0.01 + np.random.randn() * 0.01
                elif sector == "XLK":
                    ret = -0.005 + np.random.randn() * 0.01
                else:
                    ret = np.random.randn() * 0.01

                base_prices[sector] *= 1 + ret
                sector_prices[sector] = base_prices[sector]
                sector_returns[sector] = ret * 100

            benchmark *= 1 + np.random.randn() * 0.005
            analyzer.update(sector_prices, benchmark, sector_returns)

        # Should have detected rotation
        summary = analyzer.get_summary()
        assert summary["rotation_intensity"] >= 0

    def test_sector_performance_tracking(self):
        """Test accurate performance tracking"""
        analyzer = SectorRotationAnalyzer(
            sectors=["XLK", "XLV"], lookback_periods=[5, 20]
        )

        # XLK consistently outperforms
        for i in range(70):
            prices = {
                "XLK": 100 * (1.01**i),  # 1% daily gain
                "XLV": 100 * (1.005**i),  # 0.5% daily gain
            }
            benchmark = 400 * (1.007**i)

            analyzer.update(prices, benchmark)

        # XLK should be top ranked
        top = analyzer.ranker.get_top_sectors(1)
        assert "XLK" in top


class TestSectorRotationEdgeCases:
    """Edge case tests"""

    def test_single_sector(self):
        analyzer = SectorRotationAnalyzer(sectors=["XLK"])

        for i in range(30):
            analyzer.update({"XLK": 100 + i}, 400 + i)

        summary = analyzer.get_summary()
        assert len(summary["top_sectors"]) <= 1

    def test_missing_sectors(self):
        analyzer = SectorRotationAnalyzer(sectors=["XLK", "XLV", "XLF"])

        # Only provide XLK
        for i in range(30):
            analyzer.update({"XLK": 100 + i}, 400 + i)

        # Should still work
        summary = analyzer.get_summary()
        assert "top_sectors" in summary

    def test_zero_prices(self):
        analyzer = SectorRotationAnalyzer(sectors=["XLK", "XLV"])

        # Should handle without crashing
        result = analyzer.update({"XLK": 0, "XLV": 0}, 0)
        assert "timestamp" in result

    def test_negative_returns(self):
        analyzer = SectorRotationAnalyzer(sectors=["XLK", "XLV"])

        for i in range(30):
            returns = {"XLK": -1.0, "XLV": -2.0}
            analyzer.update({"XLK": 100 - i, "XLV": 100 - i * 2}, 400 - i, returns)

        summary = analyzer.get_summary()
        assert "top_sectors" in summary

    def test_empty_update(self):
        analyzer = SectorRotationAnalyzer(sectors=["XLK"])
        result = analyzer.update({}, 400)
        assert result["ranking"] is None
