"""
Signal Quality Degradation Tracker
===================================
Tracks how signal quality degrades over time within positions.

Research Question:
  Do EXCELLENT signals degrade to GOOD/FAIR before exit?

Metrics:
- Entry quality distribution
- Quality transition rates (EXCELLENT→GOOD, GOOD→FAIR, etc.)
- Degradation rate (linear regression slope)
- Time to degradation
- Quality at exit

Usage:
    from backtests.analysis.signal_degradation import SignalDegradationTracker

    tracker = SignalDegradationTracker()

    # Track position
    tracker.track_entry('AAPL', entry_quality='EXCELLENT', entry_score=75)
    tracker.track_update('AAPL', bar=10, quality='EXCELLENT', score=72)
    tracker.track_update('AAPL', bar=20, quality='GOOD', score=55)
    tracker.track_exit('AAPL', bar=30, quality='FAIR', score=35, exit_reason='STOP_HIT')

    # Analyze
    analysis = tracker.analyze()
    print(f"Mean degradation rate: {analysis['mean_degradation_rate']:.3f} quality/bar")
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)


# Quality mapping for regression analysis
QUALITY_MAP = {"EXCELLENT": 4, "GOOD": 3, "FAIR": 2, "POOR": 1, "UNKNOWN": 0}


@dataclass
class QualityHistory:
    """Quality history for a position."""

    symbol: str
    entry_bar: int
    entry_quality: str
    entry_score: float
    history: List[Tuple[int, str, float]] = field(
        default_factory=list
    )  # (bar, quality, score)
    exit_bar: Optional[int] = None
    exit_quality: Optional[str] = None
    exit_score: Optional[float] = None
    exit_reason: Optional[str] = None

    @property
    def bars_held(self) -> int:
        """Number of bars position was held."""
        if self.exit_bar is not None:
            return self.exit_bar - self.entry_bar
        elif self.history:
            return self.history[-1][0] - self.entry_bar
        return 0

    @property
    def degradation_rate(self) -> float:
        """
        Linear regression slope of quality over time.

        Negative = degrading quality over time
        Positive = improving quality over time
        """
        if len(self.history) < 2:
            return 0.0

        # Map qualities to numeric values
        y_values = [QUALITY_MAP.get(q, 0) for _, q, _ in self.history]
        x_values = [bar for bar, _, _ in self.history]

        # Linear regression
        if len(x_values) >= 2:
            slope, _ = np.polyfit(x_values, y_values, 1)
            return float(slope)

        return 0.0

    @property
    def degraded_before_exit(self) -> bool:
        """Did quality degrade before exit?"""
        if not self.exit_quality or not self.history:
            return False

        entry_quality_val = QUALITY_MAP.get(self.entry_quality, 0)
        exit_quality_val = QUALITY_MAP.get(self.exit_quality, 0)

        return exit_quality_val < entry_quality_val


class SignalDegradationTracker:
    """Track signal quality degradation across backtests."""

    def __init__(self):
        self.positions: Dict[str, QualityHistory] = {}  # symbol -> history
        self.completed: List[QualityHistory] = []

    def track_entry(
        self, symbol: str, entry_bar: int, entry_quality: str, entry_score: float
    ):
        """Track position entry."""
        self.positions[symbol] = QualityHistory(
            symbol=symbol,
            entry_bar=entry_bar,
            entry_quality=entry_quality,
            entry_score=entry_score,
            history=[(entry_bar, entry_quality, entry_score)],
        )

    def track_update(self, symbol: str, bar: int, quality: str, score: float):
        """Track quality update during position."""
        if symbol in self.positions:
            self.positions[symbol].history.append((bar, quality, score))

    def track_exit(
        self, symbol: str, bar: int, quality: str, score: float, exit_reason: str
    ):
        """Track position exit."""
        if symbol in self.positions:
            pos = self.positions[symbol]
            pos.exit_bar = bar
            pos.exit_quality = quality
            pos.exit_score = score
            pos.exit_reason = exit_reason

            # Move to completed
            self.completed.append(pos)
            del self.positions[symbol]

    def analyze(self) -> Dict:
        """
        Analyze signal degradation patterns.

        Returns:
            Dictionary with degradation statistics
        """
        if not self.completed:
            return {
                "total_positions": 0,
                "mean_degradation_rate": 0.0,
                "pct_degraded_before_exit": 0.0,
                "transitions": {},
            }

        # Calculate degradation rates
        degradation_rates = [p.degradation_rate for p in self.completed]
        mean_degradation = float(np.mean(degradation_rates))
        median_degradation = float(np.median(degradation_rates))

        # Count degradations
        degraded_count = sum(1 for p in self.completed if p.degraded_before_exit)
        pct_degraded = degraded_count / len(self.completed)

        # Quality transitions
        transitions = {}
        for pos in self.completed:
            key = f"{pos.entry_quality} → {pos.exit_quality}"
            transitions[key] = transitions.get(key, 0) + 1

        # Entry quality distribution
        entry_dist = {}
        for pos in self.completed:
            entry_dist[pos.entry_quality] = entry_dist.get(pos.entry_quality, 0) + 1

        # Exit reasons by degradation
        exit_reasons_degraded = {}
        exit_reasons_maintained = {}

        for pos in self.completed:
            if pos.degraded_before_exit:
                exit_reasons_degraded[pos.exit_reason] = (
                    exit_reasons_degraded.get(pos.exit_reason, 0) + 1
                )
            else:
                exit_reasons_maintained[pos.exit_reason] = (
                    exit_reasons_maintained.get(pos.exit_reason, 0) + 1
                )

        return {
            "total_positions": len(self.completed),
            "mean_degradation_rate": mean_degradation,
            "median_degradation_rate": median_degradation,
            "pct_degraded_before_exit": pct_degraded * 100,
            "degraded_count": degraded_count,
            "maintained_count": len(self.completed) - degraded_count,
            "transitions": transitions,
            "entry_distribution": entry_dist,
            "exit_reasons_degraded": exit_reasons_degraded,
            "exit_reasons_maintained": exit_reasons_maintained,
        }


def print_degradation_analysis(analysis: Dict):
    """Print signal degradation analysis."""
    print("\n" + "=" * 60)
    print("SIGNAL DEGRADATION ANALYSIS")
    print("=" * 60)

    print("\nOverview:")
    print(f"  Total positions:          {analysis['total_positions']}")
    print(
        f"  Degraded before exit:     {analysis['degraded_count']} ({analysis['pct_degraded_before_exit']:.1f}%)"
    )
    print(f"  Maintained quality:       {analysis['maintained_count']}")

    print("\nDegradation Rate:")
    print(f"  Mean:   {analysis['mean_degradation_rate']:.4f} quality/bar")
    print(f"  Median: {analysis['median_degradation_rate']:.4f} quality/bar")

    if analysis["transitions"]:
        print("\nQuality Transitions:")
        for transition, count in sorted(
            analysis["transitions"].items(), key=lambda x: x[1], reverse=True
        ):
            pct = count / analysis["total_positions"] * 100
            print(f"  {transition:20}: {count:3} ({pct:5.1f}%)")

    if analysis["entry_distribution"]:
        print("\nEntry Quality Distribution:")
        for quality, count in sorted(
            analysis["entry_distribution"].items(), key=lambda x: x[1], reverse=True
        ):
            pct = count / analysis["total_positions"] * 100
            print(f"  {quality:15}: {count:3} ({pct:5.1f}%)")


if __name__ == "__main__":
    # Example usage
    print("Signal Degradation Tracker Example\n" + "=" * 50)

    tracker = SignalDegradationTracker()

    # Simulate some positions
    # Position 1: EXCELLENT → GOOD → FAIR (degrades)
    tracker.track_entry("AAPL", 0, "EXCELLENT", 80)
    tracker.track_update("AAPL", 10, "EXCELLENT", 75)
    tracker.track_update("AAPL", 20, "GOOD", 55)
    tracker.track_update("AAPL", 30, "FAIR", 35)
    tracker.track_exit("AAPL", 35, "FAIR", 30, "STOP_HIT")

    # Position 2: EXCELLENT → EXCELLENT (maintains)
    tracker.track_entry("MSFT", 0, "EXCELLENT", 85)
    tracker.track_update("MSFT", 10, "EXCELLENT", 82)
    tracker.track_update("MSFT", 20, "EXCELLENT", 80)
    tracker.track_exit("MSFT", 25, "EXCELLENT", 78, "TARGET_HIT")

    # Position 3: GOOD → FAIR (degrades)
    tracker.track_entry("GOOGL", 0, "GOOD", 60)
    tracker.track_update("GOOGL", 15, "GOOD", 55)
    tracker.track_update("GOOGL", 30, "FAIR", 40)
    tracker.track_exit("GOOGL", 35, "FAIR", 38, "STOP_HIT")

    # Analyze
    analysis = tracker.analyze()
    print_degradation_analysis(analysis)
