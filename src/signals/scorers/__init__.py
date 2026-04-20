"""
Modular signal scorers (Task #7 foundation).

Split target for ``src/signals/unified_scorer.py`` per
``docs/plans/2026-04-19-god-class-split.md``. Each scorer dimension
(trend, momentum, volatility, volume, mean-reversion) gets its own
module implementing :class:`BaseScorer`; a future ``SignalComposer``
will orchestrate them into a ``TradingSignal``.

Current state: foundation only (BaseScorer protocol + ScorerResult).
The five per-dimension scorers and the composer will be extracted
incrementally; ``UnifiedSignalScorer`` remains the authoritative
implementation until that migration is complete.
"""

from __future__ import annotations

from .base import BaseScorer, ScorerResult
from .mean_reversion import MeanReversionScorer
from .momentum import MomentumScorer
from .trend import TrendScorer
from .volatility import VolatilityScorer
from .volume import VolumeScorer

__all__ = [
    "BaseScorer",
    "MeanReversionScorer",
    "MomentumScorer",
    "ScorerResult",
    "TrendScorer",
    "VolatilityScorer",
    "VolumeScorer",
]
