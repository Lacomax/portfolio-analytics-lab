"""
Market Regime Detection Module
==============================
Identifies market conditions to optimize trading strategy selection.
"""

from .detector import (
    RegimeDetector,
    MarketRegime,
    TrendDirection,
    VolatilityLevel,
    RegimeState,
    RegimeChange
)

__all__ = [
    'RegimeDetector',
    'MarketRegime',
    'TrendDirection',
    'VolatilityLevel',
    'RegimeState',
    'RegimeChange'
]
