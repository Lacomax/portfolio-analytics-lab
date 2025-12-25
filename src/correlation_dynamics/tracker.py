"""
Dynamic Correlation Tracker
============================
Track and analyze time-varying correlations between assets.

Understanding how correlations change over time is crucial for:
- Portfolio risk management
- Diversification effectiveness
- Stress testing
- Regime-aware allocation
"""

import numpy as np
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Union
import logging

logger = logging.getLogger(__name__)


class CorrelationRegime(Enum):
    """Correlation regime classification"""
    LOW = "low"              # Correlations below normal
    NORMAL = "normal"        # Typical correlation levels
    HIGH = "high"            # Elevated correlations
    CRISIS = "crisis"        # Crisis-level correlations (breakdown)


@dataclass
class CorrelationBreakdown:
    """Represents a correlation breakdown event (stress period)"""
    timestamp: datetime
    pair: Tuple[str, str]
    pre_crisis_corr: float
    crisis_corr: float
    change: float
    duration_periods: int = 0

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "pair": f"{self.pair[0]}/{self.pair[1]}",
            "pre_crisis_correlation": round(self.pre_crisis_corr, 4),
            "crisis_correlation": round(self.crisis_corr, 4),
            "change": round(self.change, 4),
            "duration": self.duration_periods
        }


@dataclass
class CorrelationPair:
    """Correlation data for an asset pair"""
    asset1: str
    asset2: str
    current_correlation: float
    rolling_correlation: float
    ewma_correlation: float
    percentile: float  # Where current falls in historical distribution
    regime: CorrelationRegime
    is_elevated: bool
    trend: str  # "rising", "falling", "stable"

    def to_dict(self) -> Dict:
        return {
            "pair": f"{self.asset1}/{self.asset2}",
            "current": round(self.current_correlation, 4),
            "rolling": round(self.rolling_correlation, 4),
            "ewma": round(self.ewma_correlation, 4),
            "percentile": round(self.percentile, 2),
            "regime": self.regime.value,
            "is_elevated": self.is_elevated,
            "trend": self.trend
        }


class RollingCorrelation:
    """
    Calculate rolling correlations between two return series.

    Simple rolling window correlation with configurable lookback.
    """

    def __init__(self, window: int = 60):
        """
        Initialize rolling correlation calculator.

        Args:
            window: Rolling window size (default 60 periods)
        """
        self.window = window
        self.returns1: List[float] = []
        self.returns2: List[float] = []
        self.correlations: List[float] = []
        self.timestamps: List[datetime] = []

    def update(
        self,
        return1: float,
        return2: float,
        timestamp: Optional[datetime] = None
    ) -> Optional[float]:
        """
        Update with new returns and calculate rolling correlation.

        Args:
            return1: Return of first asset
            return2: Return of second asset
            timestamp: Optional timestamp

        Returns:
            Rolling correlation if enough data
        """
        ts = timestamp or datetime.now()

        self.returns1.append(return1)
        self.returns2.append(return2)
        self.timestamps.append(ts)

        if len(self.returns1) < self.window:
            return None

        # Calculate rolling correlation
        r1 = np.array(self.returns1[-self.window:])
        r2 = np.array(self.returns2[-self.window:])

        # Correlation calculation
        corr = np.corrcoef(r1, r2)[0, 1]

        if np.isnan(corr):
            corr = 0.0

        self.correlations.append(corr)
        return corr

    def get_correlation_series(self) -> np.ndarray:
        """Get full correlation time series"""
        return np.array(self.correlations)

    def get_current(self) -> Optional[float]:
        """Get current correlation"""
        return self.correlations[-1] if self.correlations else None

    def get_statistics(self) -> Dict:
        """Get correlation statistics"""
        if not self.correlations:
            return {}

        corrs = np.array(self.correlations)
        return {
            "mean": float(np.mean(corrs)),
            "std": float(np.std(corrs)),
            "min": float(np.min(corrs)),
            "max": float(np.max(corrs)),
            "current": float(corrs[-1]),
            "percentile_25": float(np.percentile(corrs, 25)),
            "percentile_75": float(np.percentile(corrs, 75))
        }

    def reset(self):
        """Reset calculator"""
        self.returns1 = []
        self.returns2 = []
        self.correlations = []
        self.timestamps = []


class ExponentialCorrelation:
    """
    Calculate exponentially weighted correlation.

    More responsive to recent data, useful for fast-moving markets.
    """

    def __init__(self, halflife: int = 20):
        """
        Initialize exponential correlation calculator.

        Args:
            halflife: Halflife for exponential weighting
        """
        self.halflife = halflife
        self.decay = 1 - np.exp(-np.log(2) / halflife)

        self.ewma_var1: Optional[float] = None
        self.ewma_var2: Optional[float] = None
        self.ewma_cov: Optional[float] = None
        self.ewma_mean1: Optional[float] = None
        self.ewma_mean2: Optional[float] = None

        self.correlations: List[float] = []

    def update(self, return1: float, return2: float) -> float:
        """
        Update with new returns and calculate EWMA correlation.

        Args:
            return1: Return of first asset
            return2: Return of second asset

        Returns:
            EWMA correlation
        """
        if self.ewma_mean1 is None:
            self.ewma_mean1 = return1
            self.ewma_mean2 = return2
            self.ewma_var1 = 0.0
            self.ewma_var2 = 0.0
            self.ewma_cov = 0.0
            self.correlations.append(0.0)
            return 0.0

        # Update EWMA means
        self.ewma_mean1 = self.decay * return1 + (1 - self.decay) * self.ewma_mean1
        self.ewma_mean2 = self.decay * return2 + (1 - self.decay) * self.ewma_mean2

        # Deviations from mean
        dev1 = return1 - self.ewma_mean1
        dev2 = return2 - self.ewma_mean2

        # Update EWMA variance and covariance
        self.ewma_var1 = self.decay * dev1 ** 2 + (1 - self.decay) * self.ewma_var1
        self.ewma_var2 = self.decay * dev2 ** 2 + (1 - self.decay) * self.ewma_var2
        self.ewma_cov = self.decay * dev1 * dev2 + (1 - self.decay) * self.ewma_cov

        # Calculate correlation
        denom = np.sqrt(self.ewma_var1 * self.ewma_var2)
        if denom > 0:
            corr = self.ewma_cov / denom
            corr = max(-1, min(1, corr))  # Ensure valid range
        else:
            corr = 0.0

        self.correlations.append(corr)
        return corr

    def get_current(self) -> Optional[float]:
        """Get current EWMA correlation"""
        return self.correlations[-1] if self.correlations else None

    def reset(self):
        """Reset calculator"""
        self.ewma_var1 = None
        self.ewma_var2 = None
        self.ewma_cov = None
        self.ewma_mean1 = None
        self.ewma_mean2 = None
        self.correlations = []


class CorrelationRegimeDetector:
    """
    Detect correlation regimes and transitions.

    Identifies when correlations shift from normal to elevated levels.
    """

    def __init__(
        self,
        lookback: int = 252,
        low_threshold: float = 0.25,
        high_threshold: float = 0.75,
        crisis_threshold: float = 0.90
    ):
        """
        Initialize regime detector.

        Args:
            lookback: Lookback period for percentile calculation
            low_threshold: Percentile below which regime is "low"
            high_threshold: Percentile above which regime is "high"
            crisis_threshold: Percentile above which regime is "crisis"
        """
        self.lookback = lookback
        self.low_threshold = low_threshold
        self.high_threshold = high_threshold
        self.crisis_threshold = crisis_threshold

        self.correlation_history: List[float] = []
        self.regime_history: List[CorrelationRegime] = []

    def update(self, correlation: float) -> Tuple[CorrelationRegime, float]:
        """
        Update with new correlation and determine regime.

        Args:
            correlation: Current correlation value

        Returns:
            (regime, percentile)
        """
        self.correlation_history.append(correlation)

        if len(self.correlation_history) < 10:
            self.regime_history.append(CorrelationRegime.NORMAL)
            return CorrelationRegime.NORMAL, 50.0

        # Calculate percentile of current correlation
        history = self.correlation_history[-self.lookback:]
        percentile = sum(c <= correlation for c in history) / len(history)

        # Determine regime
        if percentile >= self.crisis_threshold:
            regime = CorrelationRegime.CRISIS
        elif percentile >= self.high_threshold:
            regime = CorrelationRegime.HIGH
        elif percentile <= self.low_threshold:
            regime = CorrelationRegime.LOW
        else:
            regime = CorrelationRegime.NORMAL

        self.regime_history.append(regime)
        return regime, percentile * 100

    def detect_regime_change(self) -> Optional[str]:
        """Detect if regime just changed"""
        if len(self.regime_history) < 2:
            return None

        prev = self.regime_history[-2]
        curr = self.regime_history[-1]

        if prev != curr:
            return f"{prev.value}_to_{curr.value}"
        return None

    def is_elevated(self) -> bool:
        """Check if currently in elevated regime"""
        if not self.regime_history:
            return False
        return self.regime_history[-1] in [CorrelationRegime.HIGH, CorrelationRegime.CRISIS]

    def get_regime_duration(self) -> int:
        """Get duration of current regime"""
        if not self.regime_history:
            return 0

        current = self.regime_history[-1]
        duration = 0

        for regime in reversed(self.regime_history):
            if regime == current:
                duration += 1
            else:
                break

        return duration

    def reset(self):
        """Reset detector"""
        self.correlation_history = []
        self.regime_history = []


class DynamicCorrelationTracker:
    """
    Track dynamic correlations between multiple assets.

    Manages correlation calculations for all asset pairs and
    detects significant changes.
    """

    def __init__(
        self,
        assets: List[str],
        rolling_window: int = 60,
        ewma_halflife: int = 20,
        breakdown_threshold: float = 0.3
    ):
        """
        Initialize tracker.

        Args:
            assets: List of asset names
            rolling_window: Window for rolling correlation
            ewma_halflife: Halflife for EWMA correlation
            breakdown_threshold: Change threshold for breakdown detection
        """
        self.assets = assets
        self.rolling_window = rolling_window
        self.ewma_halflife = ewma_halflife
        self.breakdown_threshold = breakdown_threshold

        # Create correlation calculators for each pair
        self.pairs: Dict[Tuple[str, str], Dict] = {}
        for i, asset1 in enumerate(assets):
            for asset2 in assets[i+1:]:
                pair = (asset1, asset2)
                self.pairs[pair] = {
                    "rolling": RollingCorrelation(rolling_window),
                    "ewma": ExponentialCorrelation(ewma_halflife),
                    "regime": CorrelationRegimeDetector()
                }

        self.breakdowns: List[CorrelationBreakdown] = []
        self.returns_buffer: Dict[str, List[float]] = {a: [] for a in assets}

    def update(
        self,
        returns: Dict[str, float],
        timestamp: Optional[datetime] = None
    ) -> Dict[Tuple[str, str], CorrelationPair]:
        """
        Update with new returns for all assets.

        Args:
            returns: Dict of {asset: return}
            timestamp: Optional timestamp

        Returns:
            Dict of correlation pairs
        """
        ts = timestamp or datetime.now()

        # Store returns
        for asset, ret in returns.items():
            if asset in self.returns_buffer:
                self.returns_buffer[asset].append(ret)

        results = {}

        for pair, calcs in self.pairs.items():
            asset1, asset2 = pair

            if asset1 not in returns or asset2 not in returns:
                continue

            r1 = returns[asset1]
            r2 = returns[asset2]

            # Update calculators
            rolling_corr = calcs["rolling"].update(r1, r2, ts)
            ewma_corr = calcs["ewma"].update(r1, r2)

            if rolling_corr is None:
                continue

            # Update regime detector
            regime, percentile = calcs["regime"].update(rolling_corr)

            # Check for breakdown
            self._check_breakdown(pair, rolling_corr, ts)

            # Calculate trend
            trend = self._calculate_trend(calcs["rolling"].correlations)

            results[pair] = CorrelationPair(
                asset1=asset1,
                asset2=asset2,
                current_correlation=rolling_corr,
                rolling_correlation=rolling_corr,
                ewma_correlation=ewma_corr,
                percentile=percentile,
                regime=regime,
                is_elevated=calcs["regime"].is_elevated(),
                trend=trend
            )

        return results

    def _check_breakdown(
        self,
        pair: Tuple[str, str],
        current_corr: float,
        timestamp: datetime
    ):
        """Check for correlation breakdown"""
        history = self.pairs[pair]["rolling"].correlations

        if len(history) < 30:
            return

        # Compare current to recent average
        recent_avg = np.mean(history[-30:-10])
        change = current_corr - recent_avg

        if abs(change) >= self.breakdown_threshold:
            breakdown = CorrelationBreakdown(
                timestamp=timestamp,
                pair=pair,
                pre_crisis_corr=recent_avg,
                crisis_corr=current_corr,
                change=change
            )
            self.breakdowns.append(breakdown)

    def _calculate_trend(self, correlations: List[float]) -> str:
        """Calculate correlation trend"""
        if len(correlations) < 5:
            return "stable"

        recent = np.array(correlations[-10:])
        if len(recent) < 5:
            return "stable"

        # Simple linear regression
        x = np.arange(len(recent))
        slope = np.polyfit(x, recent, 1)[0]

        if slope > 0.01:
            return "rising"
        elif slope < -0.01:
            return "falling"
        else:
            return "stable"

    def get_correlation_matrix(self) -> Dict[str, Dict[str, float]]:
        """Get current correlation matrix"""
        matrix = {a: {a: 1.0} for a in self.assets}

        for pair, calcs in self.pairs.items():
            corr = calcs["rolling"].get_current()
            if corr is not None:
                matrix[pair[0]][pair[1]] = corr
                matrix[pair[1]][pair[0]] = corr

        return matrix

    def get_average_correlation(self) -> float:
        """Get average correlation across all pairs"""
        correlations = []
        for calcs in self.pairs.values():
            corr = calcs["rolling"].get_current()
            if corr is not None:
                correlations.append(corr)

        return float(np.mean(correlations)) if correlations else 0.0

    def get_elevated_pairs(self) -> List[CorrelationPair]:
        """Get pairs with elevated correlations"""
        elevated = []
        for pair, calcs in self.pairs.items():
            if calcs["regime"].is_elevated():
                corr = calcs["rolling"].get_current()
                ewma = calcs["ewma"].get_current()
                _, percentile = calcs["regime"].update(corr) if corr else (None, 50)

                if corr is not None:
                    elevated.append(CorrelationPair(
                        asset1=pair[0],
                        asset2=pair[1],
                        current_correlation=corr,
                        rolling_correlation=corr,
                        ewma_correlation=ewma or 0,
                        percentile=percentile,
                        regime=calcs["regime"].regime_history[-1],
                        is_elevated=True,
                        trend=self._calculate_trend(calcs["rolling"].correlations)
                    ))

        return elevated

    def get_recent_breakdowns(self, n: int = 5) -> List[CorrelationBreakdown]:
        """Get most recent breakdown events"""
        return self.breakdowns[-n:] if self.breakdowns else []

    def get_summary(self) -> Dict:
        """Get comprehensive correlation summary"""
        pairs_data = []
        for pair, calcs in self.pairs.items():
            corr = calcs["rolling"].get_current()
            if corr is not None:
                pairs_data.append({
                    "pair": f"{pair[0]}/{pair[1]}",
                    "correlation": round(corr, 4),
                    "elevated": calcs["regime"].is_elevated()
                })

        return {
            "timestamp": datetime.now().isoformat(),
            "average_correlation": round(self.get_average_correlation(), 4),
            "elevated_pairs": len([p for p in pairs_data if p["elevated"]]),
            "total_pairs": len(pairs_data),
            "recent_breakdowns": len(self.get_recent_breakdowns()),
            "pairs": pairs_data
        }

    def reset(self):
        """Reset all trackers"""
        for calcs in self.pairs.values():
            calcs["rolling"].reset()
            calcs["ewma"].reset()
            calcs["regime"].reset()
        self.breakdowns = []
        self.returns_buffer = {a: [] for a in self.assets}


class CorrelationRiskAnalyzer:
    """
    Analyze portfolio risk from correlation perspective.

    Provides metrics on diversification effectiveness and
    correlation-based risk.
    """

    def __init__(self, tracker: DynamicCorrelationTracker):
        """
        Initialize analyzer.

        Args:
            tracker: DynamicCorrelationTracker instance
        """
        self.tracker = tracker

    def get_diversification_ratio(self, weights: Dict[str, float]) -> float:
        """
        Calculate diversification ratio.

        DR = weighted avg volatility / portfolio volatility
        Higher = better diversification

        Args:
            weights: Dict of {asset: weight}

        Returns:
            Diversification ratio
        """
        assets = list(weights.keys())
        n = len(assets)

        if n < 2:
            return 1.0

        # Get volatilities (assuming equal for simplicity)
        # In practice, would use actual volatilities
        vols = {a: 0.20 for a in assets}  # 20% assumed

        # Weighted average volatility
        wavg_vol = sum(weights[a] * vols[a] for a in assets)

        # Portfolio volatility
        corr_matrix = self.tracker.get_correlation_matrix()
        port_var = 0.0

        for i, a1 in enumerate(assets):
            for j, a2 in enumerate(assets):
                w1, w2 = weights.get(a1, 0), weights.get(a2, 0)
                v1, v2 = vols[a1], vols[a2]
                corr = corr_matrix.get(a1, {}).get(a2, 1.0 if a1 == a2 else 0.5)
                port_var += w1 * w2 * v1 * v2 * corr

        port_vol = np.sqrt(max(port_var, 0))

        if port_vol > 0:
            return wavg_vol / port_vol
        return 1.0

    def get_concentration_risk(self) -> float:
        """
        Calculate correlation concentration risk.

        Returns value 0-1 where higher = more concentrated correlations
        """
        correlations = []
        for calcs in self.tracker.pairs.values():
            corr = calcs["rolling"].get_current()
            if corr is not None:
                correlations.append(abs(corr))

        if not correlations:
            return 0.0

        # High average absolute correlation = concentrated risk
        return float(np.mean(correlations))

    def get_stress_correlation_estimate(self, stress_factor: float = 1.5) -> Dict:
        """
        Estimate correlations under stress.

        Correlations typically increase during market stress.

        Args:
            stress_factor: Multiplier for stress scenario

        Returns:
            Dict with stress correlation estimates
        """
        stress_corrs = {}

        for pair, calcs in self.tracker.pairs.items():
            normal_corr = calcs["rolling"].get_current()
            if normal_corr is not None:
                # Stress pushes correlations toward 1
                stress_corr = 1 - (1 - normal_corr) / stress_factor
                stress_corr = max(-1, min(1, stress_corr))
                stress_corrs[f"{pair[0]}/{pair[1]}"] = {
                    "normal": round(normal_corr, 4),
                    "stress": round(stress_corr, 4),
                    "increase": round(stress_corr - normal_corr, 4)
                }

        return stress_corrs

    def get_correlation_var_contribution(
        self,
        weights: Dict[str, float],
        confidence: float = 0.95
    ) -> Dict:
        """
        Estimate VaR contribution from correlations.

        Args:
            weights: Portfolio weights
            confidence: VaR confidence level

        Returns:
            Dict with VaR estimates
        """
        # Simplified VaR calculation
        from scipy import stats

        assets = list(weights.keys())
        vols = {a: 0.20 for a in assets}

        # Normal correlation VaR
        corr_matrix = self.tracker.get_correlation_matrix()
        port_var = 0.0
        for a1 in assets:
            for a2 in assets:
                w1, w2 = weights.get(a1, 0), weights.get(a2, 0)
                v1, v2 = vols[a1], vols[a2]
                corr = corr_matrix.get(a1, {}).get(a2, 1.0 if a1 == a2 else 0.5)
                port_var += w1 * w2 * v1 * v2 * corr

        port_vol = np.sqrt(max(port_var, 0))
        z_score = stats.norm.ppf(confidence)
        normal_var = port_vol * z_score

        # Stress VaR (with elevated correlations)
        stress_factor = 1.5
        stress_port_var = 0.0
        for a1 in assets:
            for a2 in assets:
                w1, w2 = weights.get(a1, 0), weights.get(a2, 0)
                v1, v2 = vols[a1], vols[a2]
                normal_corr = corr_matrix.get(a1, {}).get(a2, 1.0 if a1 == a2 else 0.5)
                if a1 == a2:
                    stress_corr = 1.0
                else:
                    stress_corr = 1 - (1 - normal_corr) / stress_factor
                stress_port_var += w1 * w2 * v1 * v2 * stress_corr

        stress_port_vol = np.sqrt(max(stress_port_var, 0))
        stress_var = stress_port_vol * z_score

        return {
            "normal_var": round(normal_var * 100, 2),
            "stress_var": round(stress_var * 100, 2),
            "var_increase_pct": round((stress_var / normal_var - 1) * 100, 2) if normal_var > 0 else 0
        }

    def get_analysis_summary(self, weights: Optional[Dict[str, float]] = None) -> Dict:
        """Get comprehensive correlation risk analysis"""
        summary = {
            "timestamp": datetime.now().isoformat(),
            "average_correlation": round(self.tracker.get_average_correlation(), 4),
            "concentration_risk": round(self.get_concentration_risk(), 4),
            "elevated_pairs": len(self.tracker.get_elevated_pairs()),
            "recent_breakdowns": len(self.tracker.get_recent_breakdowns())
        }

        if weights:
            summary["diversification_ratio"] = round(
                self.get_diversification_ratio(weights), 4
            )
            summary["var_analysis"] = self.get_correlation_var_contribution(weights)

        return summary
