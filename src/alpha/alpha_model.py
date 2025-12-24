"""
Alpha Model for Signal Combination and Alpha Generation.

Features:
- Multiple signal sources
- Signal weighting and combination
- Alpha score normalization
- Signal decay and freshness
- Information ratio tracking
- Signal correlation analysis
- Dynamic weight adjustment
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple, Callable, Any
import numpy as np
from collections import defaultdict


class CombinationMethod(Enum):
    """Methods for combining alpha signals."""
    EQUAL_WEIGHT = "equal_weight"
    CUSTOM_WEIGHT = "custom_weight"
    INFORMATION_RATIO = "information_ratio"
    INVERSE_VOLATILITY = "inverse_volatility"
    RANK_BASED = "rank_based"
    ENSEMBLE = "ensemble"


@dataclass
class AlphaSignal:
    """An individual alpha signal."""
    signal_id: str
    symbol: str
    value: float  # Raw signal value (-1 to 1 typically)
    confidence: float  # 0 to 1
    source: str  # Signal source name
    timestamp: datetime = field(default_factory=datetime.now)
    expiry: Optional[datetime] = None
    metadata: Dict = field(default_factory=dict)

    def is_valid(self) -> bool:
        """Check if signal is still valid."""
        if self.expiry is None:
            return True
        return datetime.now() < self.expiry

    def age_seconds(self) -> float:
        """Get signal age in seconds."""
        return (datetime.now() - self.timestamp).total_seconds()

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "signal_id": self.signal_id,
            "symbol": self.symbol,
            "value": round(self.value, 6),
            "confidence": round(self.confidence, 4),
            "source": self.source,
            "timestamp": self.timestamp.isoformat(),
            "is_valid": self.is_valid(),
            "age_seconds": round(self.age_seconds(), 1),
        }


@dataclass
class AlphaScore:
    """Combined alpha score for a symbol."""
    symbol: str
    score: float  # Combined alpha score
    raw_score: float  # Before normalization
    z_score: float  # Standardized score
    percentile: float  # Percentile rank (0-100)
    contributing_signals: int
    confidence: float  # Weighted confidence
    timestamp: datetime = field(default_factory=datetime.now)
    signal_breakdown: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "score": round(self.score, 6),
            "raw_score": round(self.raw_score, 6),
            "z_score": round(self.z_score, 4),
            "percentile": round(self.percentile, 2),
            "contributing_signals": self.contributing_signals,
            "confidence": round(self.confidence, 4),
            "timestamp": self.timestamp.isoformat(),
            "breakdown": self.signal_breakdown,
        }


@dataclass
class SignalWeight:
    """Weight configuration for a signal source."""
    source: str
    weight: float
    decay_half_life: Optional[float] = None  # Seconds
    min_confidence: float = 0.0
    active: bool = True

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "source": self.source,
            "weight": round(self.weight, 4),
            "decay_half_life": self.decay_half_life,
            "min_confidence": self.min_confidence,
            "active": self.active,
        }


@dataclass
class SignalMetrics:
    """Performance metrics for a signal source."""
    source: str
    information_ratio: float
    hit_rate: float
    avg_return: float
    volatility: float
    correlation_with_returns: float
    num_signals: int
    last_updated: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "source": self.source,
            "information_ratio": round(self.information_ratio, 4),
            "hit_rate": round(self.hit_rate, 4),
            "avg_return": round(self.avg_return, 6),
            "volatility": round(self.volatility, 6),
            "correlation": round(self.correlation_with_returns, 4),
            "num_signals": self.num_signals,
        }


@dataclass
class AlphaConfig:
    """Alpha model configuration."""
    combination_method: CombinationMethod = CombinationMethod.EQUAL_WEIGHT
    normalize_scores: bool = True
    score_range: Tuple[float, float] = (-1.0, 1.0)
    default_signal_expiry: float = 3600  # 1 hour in seconds
    min_signals_required: int = 1
    decay_enabled: bool = True
    correlation_threshold: float = 0.8  # For signal redundancy
    update_weights_period: int = 1000  # Update weights every N signals


class AlphaModel:
    """
    Alpha model for combining signals into alpha scores.

    Aggregates signals from multiple sources into a unified
    alpha score for each symbol.
    """

    def __init__(
        self,
        config: Optional[AlphaConfig] = None,
    ):
        """
        Initialize the alpha model.

        Args:
            config: Alpha model configuration
        """
        self._config = config or AlphaConfig()
        self._signal_weights: Dict[str, SignalWeight] = {}
        self._active_signals: Dict[str, List[AlphaSignal]] = defaultdict(list)
        self._signal_history: List[AlphaSignal] = []
        self._alpha_scores: Dict[str, AlphaScore] = {}
        self._signal_metrics: Dict[str, SignalMetrics] = {}
        self._returns_history: Dict[str, List[Tuple[datetime, float]]] = defaultdict(list)
        self._callbacks: List[Callable] = []
        self._signal_count = 0

    def add_callback(self, callback: Callable):
        """Add callback for alpha events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, event: str, data: Dict):
        """Notify callbacks."""
        for callback in self._callbacks:
            try:
                callback(event, data)
            except Exception:
                pass

    def register_signal_source(
        self,
        source: str,
        weight: float = 1.0,
        decay_half_life: Optional[float] = None,
        min_confidence: float = 0.0,
    ):
        """
        Register a signal source.

        Args:
            source: Source name
            weight: Initial weight
            decay_half_life: Signal decay half-life in seconds
            min_confidence: Minimum confidence threshold
        """
        self._signal_weights[source] = SignalWeight(
            source=source,
            weight=weight,
            decay_half_life=decay_half_life,
            min_confidence=min_confidence,
        )

    def unregister_signal_source(self, source: str):
        """Unregister a signal source."""
        self._signal_weights.pop(source, None)

    def set_source_weight(self, source: str, weight: float):
        """Set weight for a source."""
        if source in self._signal_weights:
            self._signal_weights[source].weight = weight

    def set_source_active(self, source: str, active: bool):
        """Enable or disable a source."""
        if source in self._signal_weights:
            self._signal_weights[source].active = active

    def get_sources(self) -> Dict[str, SignalWeight]:
        """Get all registered sources."""
        return self._signal_weights.copy()

    def add_signal(
        self,
        symbol: str,
        value: float,
        source: str,
        confidence: float = 1.0,
        expiry_seconds: Optional[float] = None,
        metadata: Optional[Dict] = None,
    ) -> AlphaSignal:
        """
        Add a new signal.

        Args:
            symbol: Symbol the signal applies to
            value: Signal value (-1 to 1 typically)
            source: Signal source name
            confidence: Signal confidence (0-1)
            expiry_seconds: Time until signal expires
            metadata: Additional signal metadata

        Returns:
            Created AlphaSignal
        """
        # Check source is registered
        if source not in self._signal_weights:
            self.register_signal_source(source)

        # Check confidence threshold
        if confidence < self._signal_weights[source].min_confidence:
            return None

        # Create signal
        expiry = None
        if expiry_seconds is not None:
            expiry = datetime.now() + timedelta(seconds=expiry_seconds)
        elif self._config.default_signal_expiry:
            expiry = datetime.now() + timedelta(seconds=self._config.default_signal_expiry)

        self._signal_count += 1
        signal = AlphaSignal(
            signal_id=f"{source}_{symbol}_{self._signal_count}",
            symbol=symbol,
            value=value,
            confidence=confidence,
            source=source,
            expiry=expiry,
            metadata=metadata or {},
        )

        # Store signal
        self._active_signals[symbol].append(signal)
        self._signal_history.append(signal)

        # Limit history size
        if len(self._signal_history) > 10000:
            self._signal_history = self._signal_history[-10000:]

        # Update alpha score
        self._update_alpha_score(symbol)

        self._notify_callbacks("signal_added", signal.to_dict())

        # Periodically update weights
        if self._signal_count % self._config.update_weights_period == 0:
            self._update_dynamic_weights()

        return signal

    def add_signals(self, signals: List[Dict]) -> List[AlphaSignal]:
        """
        Add multiple signals.

        Args:
            signals: List of signal dictionaries

        Returns:
            List of created signals
        """
        created = []
        for sig in signals:
            result = self.add_signal(
                symbol=sig.get("symbol"),
                value=sig.get("value"),
                source=sig.get("source"),
                confidence=sig.get("confidence", 1.0),
                expiry_seconds=sig.get("expiry_seconds"),
                metadata=sig.get("metadata"),
            )
            if result:
                created.append(result)

        return created

    def get_alpha_score(self, symbol: str) -> Optional[AlphaScore]:
        """Get alpha score for a symbol."""
        self._cleanup_expired_signals(symbol)
        self._update_alpha_score(symbol)
        return self._alpha_scores.get(symbol)

    def get_all_alpha_scores(self) -> Dict[str, AlphaScore]:
        """Get all current alpha scores."""
        # Update all scores
        for symbol in list(self._active_signals.keys()):
            self._cleanup_expired_signals(symbol)
            self._update_alpha_score(symbol)

        return self._alpha_scores.copy()

    def get_ranked_symbols(self, n: int = 10, ascending: bool = False) -> List[AlphaScore]:
        """
        Get top/bottom ranked symbols by alpha score.

        Args:
            n: Number of symbols to return
            ascending: If True, return lowest scores

        Returns:
            List of AlphaScore objects
        """
        scores = self.get_all_alpha_scores()
        sorted_scores = sorted(
            scores.values(),
            key=lambda x: x.score,
            reverse=not ascending,
        )
        return sorted_scores[:n]

    def _update_alpha_score(self, symbol: str):
        """Update alpha score for a symbol."""
        signals = self._active_signals.get(symbol, [])

        # Filter valid signals
        valid_signals = [s for s in signals if s.is_valid()]

        if len(valid_signals) < self._config.min_signals_required:
            self._alpha_scores.pop(symbol, None)
            return

        # Combine signals based on method
        method = self._config.combination_method

        if method == CombinationMethod.EQUAL_WEIGHT:
            raw_score, confidence, breakdown = self._combine_equal_weight(valid_signals)

        elif method == CombinationMethod.CUSTOM_WEIGHT:
            raw_score, confidence, breakdown = self._combine_custom_weight(valid_signals)

        elif method == CombinationMethod.INFORMATION_RATIO:
            raw_score, confidence, breakdown = self._combine_ir_weight(valid_signals)

        elif method == CombinationMethod.INVERSE_VOLATILITY:
            raw_score, confidence, breakdown = self._combine_inverse_vol(valid_signals)

        elif method == CombinationMethod.RANK_BASED:
            raw_score, confidence, breakdown = self._combine_rank_based(valid_signals)

        elif method == CombinationMethod.ENSEMBLE:
            raw_score, confidence, breakdown = self._combine_ensemble(valid_signals)

        else:
            raw_score, confidence, breakdown = self._combine_equal_weight(valid_signals)

        # Normalize score
        if self._config.normalize_scores:
            score = self._normalize_score(raw_score)
        else:
            score = raw_score

        # Calculate z-score and percentile
        z_score, percentile = self._calculate_statistics(symbol, score)

        self._alpha_scores[symbol] = AlphaScore(
            symbol=symbol,
            score=score,
            raw_score=raw_score,
            z_score=z_score,
            percentile=percentile,
            contributing_signals=len(valid_signals),
            confidence=confidence,
            signal_breakdown=breakdown,
        )

    def _combine_equal_weight(
        self,
        signals: List[AlphaSignal],
    ) -> Tuple[float, float, Dict[str, float]]:
        """Combine with equal weights."""
        if not signals:
            return 0.0, 0.0, {}

        breakdown = {}
        total_value = 0
        total_confidence = 0

        for signal in signals:
            if self._signal_weights.get(signal.source, SignalWeight(signal.source, 1.0)).active:
                value = self._apply_decay(signal)
                total_value += value * signal.confidence
                total_confidence += signal.confidence
                breakdown[signal.source] = breakdown.get(signal.source, 0) + value

        if total_confidence > 0:
            raw_score = total_value / total_confidence
            avg_confidence = total_confidence / len(signals)
        else:
            raw_score = 0
            avg_confidence = 0

        return raw_score, avg_confidence, breakdown

    def _combine_custom_weight(
        self,
        signals: List[AlphaSignal],
    ) -> Tuple[float, float, Dict[str, float]]:
        """Combine with custom weights."""
        if not signals:
            return 0.0, 0.0, {}

        breakdown = {}
        total_weighted = 0
        total_weight = 0
        total_confidence = 0

        for signal in signals:
            weight_config = self._signal_weights.get(
                signal.source,
                SignalWeight(signal.source, 1.0)
            )

            if not weight_config.active:
                continue

            value = self._apply_decay(signal)
            weight = weight_config.weight * signal.confidence

            total_weighted += value * weight
            total_weight += weight
            total_confidence += signal.confidence

            breakdown[signal.source] = breakdown.get(signal.source, 0) + value * weight_config.weight

        if total_weight > 0:
            raw_score = total_weighted / total_weight
            avg_confidence = total_confidence / len(signals)
        else:
            raw_score = 0
            avg_confidence = 0

        return raw_score, avg_confidence, breakdown

    def _combine_ir_weight(
        self,
        signals: List[AlphaSignal],
    ) -> Tuple[float, float, Dict[str, float]]:
        """Combine weighted by information ratio."""
        if not signals:
            return 0.0, 0.0, {}

        breakdown = {}
        total_weighted = 0
        total_weight = 0
        total_confidence = 0

        for signal in signals:
            if not self._signal_weights.get(signal.source, SignalWeight(signal.source, 1.0)).active:
                continue

            # Get IR for this source
            metrics = self._signal_metrics.get(signal.source)
            ir = metrics.information_ratio if metrics else 1.0
            weight = max(0, ir)  # Use positive IR as weight

            value = self._apply_decay(signal)

            total_weighted += value * weight * signal.confidence
            total_weight += weight
            total_confidence += signal.confidence

            breakdown[signal.source] = breakdown.get(signal.source, 0) + value * weight

        if total_weight > 0:
            raw_score = total_weighted / total_weight
            avg_confidence = total_confidence / len(signals)
        else:
            raw_score = 0
            avg_confidence = 0

        return raw_score, avg_confidence, breakdown

    def _combine_inverse_vol(
        self,
        signals: List[AlphaSignal],
    ) -> Tuple[float, float, Dict[str, float]]:
        """Combine weighted by inverse volatility."""
        if not signals:
            return 0.0, 0.0, {}

        breakdown = {}
        total_weighted = 0
        total_weight = 0
        total_confidence = 0

        for signal in signals:
            if not self._signal_weights.get(signal.source, SignalWeight(signal.source, 1.0)).active:
                continue

            # Get volatility for this source
            metrics = self._signal_metrics.get(signal.source)
            vol = metrics.volatility if metrics and metrics.volatility > 0 else 1.0
            weight = 1.0 / vol

            value = self._apply_decay(signal)

            total_weighted += value * weight * signal.confidence
            total_weight += weight
            total_confidence += signal.confidence

            breakdown[signal.source] = breakdown.get(signal.source, 0) + value * weight

        if total_weight > 0:
            raw_score = total_weighted / total_weight
            avg_confidence = total_confidence / len(signals)
        else:
            raw_score = 0
            avg_confidence = 0

        return raw_score, avg_confidence, breakdown

    def _combine_rank_based(
        self,
        signals: List[AlphaSignal],
    ) -> Tuple[float, float, Dict[str, float]]:
        """Combine using rank-based approach."""
        if not signals:
            return 0.0, 0.0, {}

        # Sort signals by value
        sorted_signals = sorted(signals, key=lambda s: s.value)

        breakdown = {}
        n = len(sorted_signals)
        total_rank_weighted = 0
        total_confidence = 0

        for i, signal in enumerate(sorted_signals):
            if not self._signal_weights.get(signal.source, SignalWeight(signal.source, 1.0)).active:
                continue

            # Convert rank to score (-1 to 1)
            rank_score = 2 * (i / (n - 1)) - 1 if n > 1 else 0
            value = self._apply_decay(signal)

            # Weight by confidence
            total_rank_weighted += rank_score * signal.confidence
            total_confidence += signal.confidence

            breakdown[signal.source] = breakdown.get(signal.source, 0) + rank_score

        if total_confidence > 0:
            raw_score = total_rank_weighted / total_confidence
            avg_confidence = total_confidence / len(signals)
        else:
            raw_score = 0
            avg_confidence = 0

        return raw_score, avg_confidence, breakdown

    def _combine_ensemble(
        self,
        signals: List[AlphaSignal],
    ) -> Tuple[float, float, Dict[str, float]]:
        """Combine using ensemble of methods."""
        if not signals:
            return 0.0, 0.0, {}

        # Use multiple combination methods and average
        eq_score, _, _ = self._combine_equal_weight(signals)
        cw_score, _, _ = self._combine_custom_weight(signals)
        rank_score, _, _ = self._combine_rank_based(signals)

        raw_score = (eq_score + cw_score + rank_score) / 3

        # Simple confidence calculation
        avg_confidence = np.mean([s.confidence for s in signals])

        breakdown = {"ensemble": raw_score}

        return raw_score, avg_confidence, breakdown

    def _apply_decay(self, signal: AlphaSignal) -> float:
        """Apply time decay to signal value."""
        if not self._config.decay_enabled:
            return signal.value

        weight_config = self._signal_weights.get(signal.source)
        if weight_config is None or weight_config.decay_half_life is None:
            return signal.value

        age = signal.age_seconds()
        decay = 0.5 ** (age / weight_config.decay_half_life)

        return signal.value * decay

    def _normalize_score(self, score: float) -> float:
        """Normalize score to configured range."""
        min_val, max_val = self._config.score_range

        # Clip to range
        normalized = np.clip(score, min_val, max_val)

        return float(normalized)

    def _calculate_statistics(
        self,
        symbol: str,
        score: float,
    ) -> Tuple[float, float]:
        """Calculate z-score and percentile."""
        all_scores = [s.score for s in self._alpha_scores.values()]
        all_scores.append(score)

        if len(all_scores) < 2:
            return 0.0, 50.0

        mean = np.mean(all_scores)
        std = np.std(all_scores)

        z_score = (score - mean) / std if std > 0 else 0
        percentile = float(np.percentile(
            [1 if x <= score else 0 for x in all_scores],
            100
        )) * 100

        # More accurate percentile
        below = sum(1 for x in all_scores if x <= score)
        percentile = (below / len(all_scores)) * 100

        return float(z_score), float(percentile)

    def _cleanup_expired_signals(self, symbol: str):
        """Remove expired signals."""
        signals = self._active_signals.get(symbol, [])
        self._active_signals[symbol] = [s for s in signals if s.is_valid()]

        if not self._active_signals[symbol]:
            self._alpha_scores.pop(symbol, None)

    def record_return(self, symbol: str, return_value: float, timestamp: Optional[datetime] = None):
        """Record actual return for a symbol."""
        timestamp = timestamp or datetime.now()
        self._returns_history[symbol].append((timestamp, return_value))

        # Limit history
        if len(self._returns_history[symbol]) > 1000:
            self._returns_history[symbol] = self._returns_history[symbol][-1000:]

    def update_signal_metrics(self, source: str):
        """Update metrics for a signal source."""
        # Get signals from this source
        source_signals = [s for s in self._signal_history if s.source == source]

        if len(source_signals) < 10:
            return

        # Match signals to returns
        signal_values = []
        actual_returns = []

        for signal in source_signals:
            symbol = signal.symbol
            signal_time = signal.timestamp

            # Find return after signal
            returns = self._returns_history.get(symbol, [])
            for ret_time, ret_val in returns:
                if ret_time > signal_time:
                    signal_values.append(signal.value)
                    actual_returns.append(ret_val)
                    break

        if len(signal_values) < 5:
            return

        signal_arr = np.array(signal_values)
        returns_arr = np.array(actual_returns)

        # Calculate metrics
        hit_rate = np.mean((signal_arr > 0) == (returns_arr > 0))
        avg_return = np.mean(returns_arr[signal_arr > 0]) if any(signal_arr > 0) else 0
        volatility = np.std(signal_arr) if len(signal_arr) > 1 else 0.0001

        # Correlation
        if len(signal_arr) > 1 and np.std(signal_arr) > 0 and np.std(returns_arr) > 0:
            correlation = np.corrcoef(signal_arr, returns_arr)[0, 1]
        else:
            correlation = 0

        # Information ratio
        if volatility > 0:
            ir = np.mean(signal_arr * returns_arr) / volatility
        else:
            ir = 0

        self._signal_metrics[source] = SignalMetrics(
            source=source,
            information_ratio=float(ir),
            hit_rate=float(hit_rate),
            avg_return=float(avg_return),
            volatility=float(volatility),
            correlation_with_returns=float(correlation) if not np.isnan(correlation) else 0,
            num_signals=len(signal_values),
        )

    def _update_dynamic_weights(self):
        """Update weights based on signal performance."""
        for source in self._signal_weights:
            self.update_signal_metrics(source)

            metrics = self._signal_metrics.get(source)
            if metrics and metrics.information_ratio > 0:
                # Increase weight for better performing signals
                new_weight = 1.0 + 0.5 * min(metrics.information_ratio, 2.0)
                self._signal_weights[source].weight = new_weight

    def get_signal_metrics(self, source: str) -> Optional[SignalMetrics]:
        """Get metrics for a signal source."""
        return self._signal_metrics.get(source)

    def get_all_signal_metrics(self) -> Dict[str, SignalMetrics]:
        """Get all signal metrics."""
        return self._signal_metrics.copy()

    def get_signal_correlation_matrix(self) -> Dict[str, Dict[str, float]]:
        """Calculate correlation between signal sources."""
        sources = list(self._signal_weights.keys())

        if len(sources) < 2:
            return {}

        # Group signals by source
        signals_by_source = defaultdict(list)
        for signal in self._signal_history:
            signals_by_source[signal.source].append(signal.value)

        # Calculate pairwise correlations
        matrix = {}
        for i, source1 in enumerate(sources):
            matrix[source1] = {}
            for source2 in sources:
                if source1 == source2:
                    matrix[source1][source2] = 1.0
                else:
                    vals1 = signals_by_source.get(source1, [])
                    vals2 = signals_by_source.get(source2, [])

                    min_len = min(len(vals1), len(vals2))
                    if min_len < 5:
                        matrix[source1][source2] = 0.0
                    else:
                        corr = np.corrcoef(vals1[:min_len], vals2[:min_len])[0, 1]
                        matrix[source1][source2] = float(corr) if not np.isnan(corr) else 0.0

        return matrix

    def get_active_signals(self, symbol: Optional[str] = None) -> List[AlphaSignal]:
        """Get active signals."""
        if symbol:
            self._cleanup_expired_signals(symbol)
            return self._active_signals.get(symbol, []).copy()

        all_signals = []
        for sym in list(self._active_signals.keys()):
            self._cleanup_expired_signals(sym)
            all_signals.extend(self._active_signals.get(sym, []))

        return all_signals

    def clear_signals(self, symbol: Optional[str] = None):
        """Clear signals."""
        if symbol:
            self._active_signals.pop(symbol, None)
            self._alpha_scores.pop(symbol, None)
        else:
            self._active_signals.clear()
            self._alpha_scores.clear()

    def summary(self) -> Dict:
        """Get model summary."""
        return {
            "config": {
                "combination_method": self._config.combination_method.value,
                "normalize_scores": self._config.normalize_scores,
                "decay_enabled": self._config.decay_enabled,
            },
            "sources": {k: v.to_dict() for k, v in self._signal_weights.items()},
            "active_signals": sum(len(v) for v in self._active_signals.values()),
            "symbols_with_scores": len(self._alpha_scores),
            "total_signals_processed": self._signal_count,
        }

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "summary": self.summary(),
            "scores": {k: v.to_dict() for k, v in self._alpha_scores.items()},
            "metrics": {k: v.to_dict() for k, v in self._signal_metrics.items()},
        }
