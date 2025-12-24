"""
Market Regime Detector module for adaptive trading strategies.
"""

from .detector import (
    RegimeDetector,
    Regime,
    RegimeType,
    TrendRegime,
    VolatilityRegime,
    MarketPhase,
    RegimeChange,
)

__all__ = [
    "RegimeDetector",
    "Regime",
    "RegimeType",
    "TrendRegime",
    "VolatilityRegime",
    "MarketPhase",
    "RegimeChange",
]
