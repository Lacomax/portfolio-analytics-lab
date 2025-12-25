"""
Sector Rotation Analysis Implementation
=======================================
Sector performance tracking and rotation strategy support.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Tuple, Any
import numpy as np
from collections import deque


class Sector(Enum):
    """Standard market sectors (GICS classification)"""
    TECHNOLOGY = "XLK"
    HEALTHCARE = "XLV"
    FINANCIALS = "XLF"
    CONSUMER_DISCRETIONARY = "XLY"
    CONSUMER_STAPLES = "XLP"
    ENERGY = "XLE"
    MATERIALS = "XLB"
    INDUSTRIALS = "XLI"
    UTILITIES = "XLU"
    REAL_ESTATE = "XLRE"
    COMMUNICATION = "XLC"


class BusinessCycle(Enum):
    """Business cycle phases"""
    EARLY_EXPANSION = "early_expansion"
    MID_EXPANSION = "mid_expansion"
    LATE_EXPANSION = "late_expansion"
    EARLY_CONTRACTION = "early_contraction"
    LATE_CONTRACTION = "late_contraction"


@dataclass
class SectorPerformance:
    """Performance data for a sector"""
    sector: str
    returns_1d: float
    returns_5d: float
    returns_20d: float
    returns_60d: float
    volatility_20d: float
    relative_strength: float  # vs benchmark
    rank: int
    timestamp: datetime

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sector": self.sector,
            "returns_1d": self.returns_1d,
            "returns_5d": self.returns_5d,
            "returns_20d": self.returns_20d,
            "returns_60d": self.returns_60d,
            "volatility_20d": self.volatility_20d,
            "relative_strength": self.relative_strength,
            "rank": self.rank,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class RotationSignal:
    """Sector rotation trading signal"""
    timestamp: datetime
    signal_type: str  # "upgrade", "downgrade", "momentum"
    from_sector: Optional[str]
    to_sector: Optional[str]
    strength: float  # 0-1
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "signal_type": self.signal_type,
            "from_sector": self.from_sector,
            "to_sector": self.to_sector,
            "strength": self.strength,
            "reason": self.reason,
        }


@dataclass
class SectorRanking:
    """Complete sector ranking snapshot"""
    timestamp: datetime
    rankings: List[SectorPerformance]
    top_sectors: List[str]
    bottom_sectors: List[str]
    rotation_momentum: float  # How fast rankings are changing

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "rankings": [r.to_dict() for r in self.rankings],
            "top_sectors": self.top_sectors,
            "bottom_sectors": self.bottom_sectors,
            "rotation_momentum": self.rotation_momentum,
        }


class RelativeStrengthRanker:
    """
    Sector Relative Strength Ranking

    Ranks sectors by their performance relative to a benchmark (e.g., SPY).
    """

    def __init__(
        self,
        sectors: Optional[List[str]] = None,
        lookback_periods: List[int] = [5, 20, 60]
    ):
        """
        Args:
            sectors: List of sector symbols
            lookback_periods: Periods for return calculation
        """
        self.sectors = sectors or [s.value for s in Sector]
        self.lookback_periods = lookback_periods

        # Price history for each sector
        self.prices: Dict[str, deque] = {
            s: deque(maxlen=max(lookback_periods) + 1)
            for s in self.sectors
        }
        self.benchmark_prices: deque = deque(maxlen=max(lookback_periods) + 1)
        self.history: List[SectorRanking] = []

    def update(
        self,
        sector_prices: Dict[str, float],
        benchmark_price: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[SectorRanking]:
        """
        Update with new prices and calculate rankings.

        Args:
            sector_prices: Dict of sector symbol to current price
            benchmark_price: Benchmark price
            timestamp: Current timestamp

        Returns:
            SectorRanking or None if not enough data
        """
        ts = timestamp or datetime.now()

        # Update price history
        for sector, price in sector_prices.items():
            if sector in self.prices:
                self.prices[sector].append(price)

        self.benchmark_prices.append(benchmark_price)

        # Check if we have enough data
        min_length = min(len(p) for p in self.prices.values())
        if min_length < max(self.lookback_periods) + 1:
            return None

        # Calculate returns and relative strength for each sector
        performances = []
        benchmark_returns = {}

        for period in self.lookback_periods:
            if len(self.benchmark_prices) > period:
                benchmark_returns[period] = (
                    self.benchmark_prices[-1] / self.benchmark_prices[-period - 1] - 1
                ) * 100

        for sector in self.sectors:
            if sector not in sector_prices:
                continue

            prices = list(self.prices[sector])

            # Calculate returns
            returns = {}
            for period in self.lookback_periods:
                if len(prices) > period:
                    returns[period] = (prices[-1] / prices[-period - 1] - 1) * 100

            # Calculate relative strength vs benchmark
            rs = 0.0
            for period, ret in returns.items():
                if period in benchmark_returns:
                    rs += ret - benchmark_returns[period]
            rs /= len(returns) if returns else 1

            # Calculate volatility
            if len(prices) > 20:
                daily_returns = np.diff(prices[-21:]) / prices[-21:-1]
                volatility = np.std(daily_returns) * np.sqrt(252) * 100
            else:
                volatility = 0.0

            performances.append(SectorPerformance(
                sector=sector,
                returns_1d=returns.get(1, 0.0) if 1 in self.lookback_periods else
                           (prices[-1] / prices[-2] - 1) * 100 if len(prices) > 1 else 0.0,
                returns_5d=returns.get(5, 0.0),
                returns_20d=returns.get(20, 0.0),
                returns_60d=returns.get(60, 0.0),
                volatility_20d=volatility,
                relative_strength=rs,
                rank=0,  # Will be set below
                timestamp=ts,
            ))

        # Rank by relative strength
        performances.sort(key=lambda x: x.relative_strength, reverse=True)
        for i, perf in enumerate(performances):
            perf.rank = i + 1

        # Calculate rotation momentum (how much rankings changed)
        rotation_momentum = 0.0
        if self.history:
            prev = {p.sector: p.rank for p in self.history[-1].rankings}
            for perf in performances:
                if perf.sector in prev:
                    rotation_momentum += abs(perf.rank - prev[perf.sector])
            rotation_momentum /= len(performances)

        top_sectors = [p.sector for p in performances[:3]]
        bottom_sectors = [p.sector for p in performances[-3:]]

        ranking = SectorRanking(
            timestamp=ts,
            rankings=performances,
            top_sectors=top_sectors,
            bottom_sectors=bottom_sectors,
            rotation_momentum=rotation_momentum,
        )

        self.history.append(ranking)
        return ranking

    def get_top_sectors(self, n: int = 3) -> List[str]:
        """Get top N ranked sectors"""
        if not self.history:
            return []
        return self.history[-1].top_sectors[:n]

    def get_bottom_sectors(self, n: int = 3) -> List[str]:
        """Get bottom N ranked sectors"""
        if not self.history:
            return []
        return self.history[-1].bottom_sectors[:n]

    def get_sector_rank(self, sector: str) -> Optional[int]:
        """Get current rank of a sector"""
        if not self.history:
            return None
        for perf in self.history[-1].rankings:
            if perf.sector == sector:
                return perf.rank
        return None

    def reset(self):
        """Reset ranker state"""
        for sector in self.prices:
            self.prices[sector].clear()
        self.benchmark_prices.clear()
        self.history.clear()


class RotationMomentum:
    """
    Sector Rotation Momentum Tracker

    Tracks momentum in sector rankings to identify rotation trends.
    """

    def __init__(
        self,
        lookback: int = 20,
        momentum_threshold: float = 2.0
    ):
        """
        Args:
            lookback: Lookback period for momentum
            momentum_threshold: Threshold for significant rotation
        """
        self.lookback = lookback
        self.momentum_threshold = momentum_threshold

        self.rank_history: Dict[str, deque] = {}
        self.rotation_scores: deque = deque(maxlen=lookback)
        self.signals: List[RotationSignal] = []

    def update(
        self,
        rankings: List[SectorPerformance],
        timestamp: Optional[datetime] = None
    ) -> List[RotationSignal]:
        """
        Update with new rankings and detect rotation signals.

        Args:
            rankings: Current sector rankings
            timestamp: Current timestamp

        Returns:
            List of rotation signals
        """
        ts = timestamp or datetime.now()
        new_signals = []

        for perf in rankings:
            if perf.sector not in self.rank_history:
                self.rank_history[perf.sector] = deque(maxlen=self.lookback)

            prev_ranks = list(self.rank_history[perf.sector])
            self.rank_history[perf.sector].append(perf.rank)

            # Check for significant rank changes
            if len(prev_ranks) >= 5:
                avg_prev_rank = np.mean(prev_ranks[-5:])
                rank_change = avg_prev_rank - perf.rank  # Positive = improving

                if rank_change >= self.momentum_threshold:
                    new_signals.append(RotationSignal(
                        timestamp=ts,
                        signal_type="upgrade",
                        from_sector=None,
                        to_sector=perf.sector,
                        strength=min(rank_change / 5, 1.0),
                        reason=f"Rank improved from {avg_prev_rank:.1f} to {perf.rank}",
                    ))
                elif rank_change <= -self.momentum_threshold:
                    new_signals.append(RotationSignal(
                        timestamp=ts,
                        signal_type="downgrade",
                        from_sector=perf.sector,
                        to_sector=None,
                        strength=min(abs(rank_change) / 5, 1.0),
                        reason=f"Rank fell from {avg_prev_rank:.1f} to {perf.rank}",
                    ))

        # Calculate overall rotation score
        total_movement = sum(
            abs(r.rank - np.mean(list(self.rank_history[r.sector])[-5:]))
            for r in rankings
            if len(self.rank_history.get(r.sector, [])) >= 5
        )
        self.rotation_scores.append(total_movement)

        self.signals.extend(new_signals)
        return new_signals

    def get_rotation_intensity(self) -> float:
        """Get current rotation intensity (0-1 scale)"""
        if len(self.rotation_scores) < 5:
            return 0.0

        current = self.rotation_scores[-1]
        max_score = max(self.rotation_scores)

        if max_score == 0:
            return 0.0

        return min(current / max_score, 1.0)

    def get_improving_sectors(self) -> List[str]:
        """Get sectors with improving momentum"""
        improving = []
        for sector, ranks in self.rank_history.items():
            if len(ranks) >= 5:
                recent = np.mean(list(ranks)[-3:])
                earlier = np.mean(list(ranks)[-5:-2])
                if recent < earlier:  # Lower rank = better
                    improving.append(sector)
        return improving

    def get_declining_sectors(self) -> List[str]:
        """Get sectors with declining momentum"""
        declining = []
        for sector, ranks in self.rank_history.items():
            if len(ranks) >= 5:
                recent = np.mean(list(ranks)[-3:])
                earlier = np.mean(list(ranks)[-5:-2])
                if recent > earlier:
                    declining.append(sector)
        return declining

    def reset(self):
        """Reset momentum tracker"""
        self.rank_history.clear()
        self.rotation_scores.clear()
        self.signals.clear()


class SectorBreadth:
    """
    Sector Breadth Analyzer

    Analyzes the breadth of sector participation in market moves.
    """

    def __init__(
        self,
        sectors: Optional[List[str]] = None,
        threshold: float = 0.0
    ):
        """
        Args:
            sectors: List of sector symbols
            threshold: Minimum return to count as positive
        """
        self.sectors = sectors or [s.value for s in Sector]
        self.threshold = threshold

        self.returns_history: Dict[str, deque] = {
            s: deque(maxlen=60) for s in self.sectors
        }
        self.breadth_history: List[Dict[str, Any]] = []

    def update(
        self,
        sector_returns: Dict[str, float],
        timestamp: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Update breadth metrics with new returns.

        Args:
            sector_returns: Dict of sector to daily return
            timestamp: Current timestamp

        Returns:
            Breadth metrics dict
        """
        ts = timestamp or datetime.now()

        for sector, ret in sector_returns.items():
            if sector in self.returns_history:
                self.returns_history[sector].append(ret)

        # Calculate breadth metrics
        positive = sum(1 for r in sector_returns.values() if r > self.threshold)
        negative = sum(1 for r in sector_returns.values() if r < -self.threshold)
        total = len(sector_returns)

        breadth_pct = (positive / total * 100) if total > 0 else 50.0

        # Calculate advance/decline ratio
        if negative > 0:
            ad_ratio = positive / negative
        else:
            ad_ratio = float('inf') if positive > 0 else 1.0

        # Calculate average sector return
        avg_return = np.mean(list(sector_returns.values())) if sector_returns else 0.0

        # Calculate return dispersion
        if len(sector_returns) > 1:
            dispersion = np.std(list(sector_returns.values()))
        else:
            dispersion = 0.0

        breadth = {
            "timestamp": ts,
            "positive_sectors": positive,
            "negative_sectors": negative,
            "neutral_sectors": total - positive - negative,
            "breadth_pct": breadth_pct,
            "ad_ratio": ad_ratio if ad_ratio != float('inf') else 999.0,
            "avg_return": avg_return,
            "dispersion": dispersion,
        }

        self.breadth_history.append(breadth)
        return breadth

    def get_breadth_thrust(self, window: int = 10) -> Optional[str]:
        """
        Detect breadth thrust (strong broad participation).

        Args:
            window: Window for thrust detection

        Returns:
            "bullish_thrust", "bearish_thrust", or None
        """
        if len(self.breadth_history) < window:
            return None

        recent_breadth = [b["breadth_pct"] for b in self.breadth_history[-window:]]

        # Bullish thrust: sustained high breadth
        if np.mean(recent_breadth) > 75 and min(recent_breadth) > 60:
            return "bullish_thrust"

        # Bearish thrust: sustained low breadth
        if np.mean(recent_breadth) < 25 and max(recent_breadth) < 40:
            return "bearish_thrust"

        return None

    def get_divergence(
        self,
        market_returns: List[float],
        window: int = 20
    ) -> Optional[str]:
        """
        Detect breadth-market divergence.

        Args:
            market_returns: Recent market returns
            window: Lookback window

        Returns:
            "bullish_divergence", "bearish_divergence", or None
        """
        if len(self.breadth_history) < window or len(market_returns) < window:
            return None

        recent_breadth = [b["breadth_pct"] for b in self.breadth_history[-window:]]
        cumulative_market = np.cumsum(market_returns[-window:])

        # Calculate slopes
        x = np.arange(window)
        breadth_slope = np.polyfit(x, recent_breadth, 1)[0]
        market_slope = np.polyfit(x, cumulative_market, 1)[0]

        if market_slope > 0 and breadth_slope < -1:
            return "bearish_divergence"
        elif market_slope < 0 and breadth_slope > 1:
            return "bullish_divergence"

        return None

    def reset(self):
        """Reset breadth analyzer"""
        for sector in self.returns_history:
            self.returns_history[sector].clear()
        self.breadth_history.clear()


class BusinessCycleTracker:
    """
    Business Cycle Phase Tracker

    Maps sector performance to business cycle phases.
    """

    # Sector preferences by cycle phase
    CYCLE_PREFERENCES = {
        BusinessCycle.EARLY_EXPANSION: [
            Sector.TECHNOLOGY.value,
            Sector.CONSUMER_DISCRETIONARY.value,
            Sector.INDUSTRIALS.value,
            Sector.FINANCIALS.value,
        ],
        BusinessCycle.MID_EXPANSION: [
            Sector.TECHNOLOGY.value,
            Sector.INDUSTRIALS.value,
            Sector.MATERIALS.value,
            Sector.ENERGY.value,
        ],
        BusinessCycle.LATE_EXPANSION: [
            Sector.ENERGY.value,
            Sector.MATERIALS.value,
            Sector.CONSUMER_STAPLES.value,
            Sector.HEALTHCARE.value,
        ],
        BusinessCycle.EARLY_CONTRACTION: [
            Sector.CONSUMER_STAPLES.value,
            Sector.HEALTHCARE.value,
            Sector.UTILITIES.value,
        ],
        BusinessCycle.LATE_CONTRACTION: [
            Sector.UTILITIES.value,
            Sector.CONSUMER_STAPLES.value,
            Sector.FINANCIALS.value,
        ],
    }

    def __init__(self):
        self.current_phase: Optional[BusinessCycle] = None
        self.phase_history: List[Tuple[datetime, BusinessCycle]] = []
        self.confidence: float = 0.0

    def update(
        self,
        rankings: List[SectorPerformance],
        timestamp: Optional[datetime] = None
    ) -> Tuple[BusinessCycle, float]:
        """
        Infer business cycle phase from sector performance.

        Args:
            rankings: Current sector rankings
            timestamp: Current timestamp

        Returns:
            (inferred_phase, confidence)
        """
        ts = timestamp or datetime.now()

        # Get top performing sectors
        top_sectors = [r.sector for r in rankings[:4]]

        # Score each phase by how many of its preferred sectors are in top
        phase_scores = {}
        for phase, preferred in self.CYCLE_PREFERENCES.items():
            score = sum(1 for s in top_sectors if s in preferred)
            phase_scores[phase] = score / len(preferred)

        # Find best matching phase
        best_phase = max(phase_scores, key=phase_scores.get)
        confidence = phase_scores[best_phase]

        # Only update if confident enough
        if confidence >= 0.5:
            if self.current_phase != best_phase:
                self.phase_history.append((ts, best_phase))
            self.current_phase = best_phase
            self.confidence = confidence

        return self.current_phase or BusinessCycle.MID_EXPANSION, self.confidence

    def get_preferred_sectors(self) -> List[str]:
        """Get preferred sectors for current phase"""
        if self.current_phase is None:
            return []
        return self.CYCLE_PREFERENCES.get(self.current_phase, [])

    def get_phase_duration(self) -> int:
        """Get number of updates in current phase"""
        if not self.phase_history:
            return 0

        current = self.phase_history[-1][1]
        duration = 0

        for _, phase in reversed(self.phase_history):
            if phase == current:
                duration += 1
            else:
                break

        return duration

    def reset(self):
        """Reset tracker"""
        self.current_phase = None
        self.phase_history.clear()
        self.confidence = 0.0


class SectorRotationAnalyzer:
    """
    Comprehensive Sector Rotation Analyzer

    Combines multiple analyses for sector rotation trading.
    """

    def __init__(
        self,
        sectors: Optional[List[str]] = None,
        lookback_periods: List[int] = [5, 20, 60]
    ):
        """
        Args:
            sectors: List of sector symbols
            lookback_periods: Periods for return calculation
        """
        self.sectors = sectors or [s.value for s in Sector]

        self.ranker = RelativeStrengthRanker(
            sectors=self.sectors,
            lookback_periods=lookback_periods
        )
        self.momentum = RotationMomentum()
        self.breadth = SectorBreadth(sectors=self.sectors)
        self.cycle_tracker = BusinessCycleTracker()

        self.signals: List[RotationSignal] = []

    def update(
        self,
        sector_prices: Dict[str, float],
        benchmark_price: float,
        sector_returns: Optional[Dict[str, float]] = None,
        timestamp: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Update all analyzers with new data.

        Args:
            sector_prices: Dict of sector to current price
            benchmark_price: Benchmark price
            sector_returns: Optional dict of sector returns
            timestamp: Current timestamp

        Returns:
            Analysis summary dict
        """
        ts = timestamp or datetime.now()

        # Update rankings
        ranking = self.ranker.update(sector_prices, benchmark_price, ts)

        result = {
            "timestamp": ts,
            "ranking": None,
            "rotation_signals": [],
            "breadth": None,
            "cycle_phase": None,
            "rotation_intensity": 0.0,
        }

        if ranking:
            result["ranking"] = ranking.to_dict()

            # Update momentum and get signals
            momentum_signals = self.momentum.update(ranking.rankings, ts)
            result["rotation_signals"] = [s.to_dict() for s in momentum_signals]
            result["rotation_intensity"] = self.momentum.get_rotation_intensity()

            # Update cycle tracker
            phase, confidence = self.cycle_tracker.update(ranking.rankings, ts)
            result["cycle_phase"] = {
                "phase": phase.value,
                "confidence": confidence,
                "preferred_sectors": self.cycle_tracker.get_preferred_sectors(),
            }

            self.signals.extend(momentum_signals)

        # Update breadth if returns provided
        if sector_returns:
            breadth = self.breadth.update(sector_returns, ts)
            result["breadth"] = breadth

        return result

    def get_trade_recommendations(
        self,
        max_positions: int = 3
    ) -> Dict[str, Any]:
        """
        Get sector trade recommendations.

        Args:
            max_positions: Maximum number of positions

        Returns:
            Trade recommendations
        """
        top_sectors = self.ranker.get_top_sectors(max_positions)
        bottom_sectors = self.ranker.get_bottom_sectors(max_positions)
        improving = self.momentum.get_improving_sectors()

        # Prefer sectors that are both top-ranked AND improving
        recommended_longs = [s for s in top_sectors if s in improving]
        if len(recommended_longs) < max_positions:
            # Fill with other top sectors
            for s in top_sectors:
                if s not in recommended_longs:
                    recommended_longs.append(s)
                if len(recommended_longs) >= max_positions:
                    break

        declining = self.momentum.get_declining_sectors()
        recommended_shorts = [s for s in bottom_sectors if s in declining]

        cycle_preferred = self.cycle_tracker.get_preferred_sectors()

        return {
            "long_recommendations": recommended_longs[:max_positions],
            "short_recommendations": recommended_shorts[:max_positions],
            "cycle_preferred": cycle_preferred,
            "rotation_intensity": self.momentum.get_rotation_intensity(),
            "breadth_thrust": self.breadth.get_breadth_thrust() if self.breadth.breadth_history else None,
        }

    def get_sector_summary(self, sector: str) -> Optional[Dict[str, Any]]:
        """Get summary for a specific sector"""
        if not self.ranker.history:
            return None

        for perf in self.ranker.history[-1].rankings:
            if perf.sector == sector:
                is_improving = sector in self.momentum.get_improving_sectors()
                is_cycle_preferred = sector in self.cycle_tracker.get_preferred_sectors()

                return {
                    "sector": sector,
                    "rank": perf.rank,
                    "relative_strength": perf.relative_strength,
                    "returns_20d": perf.returns_20d,
                    "volatility": perf.volatility_20d,
                    "is_improving": is_improving,
                    "is_cycle_preferred": is_cycle_preferred,
                }

        return None

    def get_recent_signals(self, count: int = 10) -> List[RotationSignal]:
        """Get recent rotation signals"""
        return self.signals[-count:]

    def get_summary(self) -> Dict[str, Any]:
        """Get comprehensive analysis summary"""
        recommendations = self.get_trade_recommendations()

        return {
            "top_sectors": self.ranker.get_top_sectors(),
            "bottom_sectors": self.ranker.get_bottom_sectors(),
            "improving_sectors": self.momentum.get_improving_sectors(),
            "declining_sectors": self.momentum.get_declining_sectors(),
            "rotation_intensity": self.momentum.get_rotation_intensity(),
            "cycle_phase": self.cycle_tracker.current_phase.value if self.cycle_tracker.current_phase else None,
            "cycle_confidence": self.cycle_tracker.confidence,
            "recommendations": recommendations,
            "recent_signals": len(self.signals),
        }

    def reset(self):
        """Reset all analyzers"""
        self.ranker.reset()
        self.momentum.reset()
        self.breadth.reset()
        self.cycle_tracker.reset()
        self.signals.clear()
