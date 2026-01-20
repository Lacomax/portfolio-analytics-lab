"""
Signal Generator module for creating trading signals from technical indicators.
"""

from .generator import (
    Indicator,
    IndicatorType,
    Signal,
    SignalConfig,
    SignalGenerator,
    SignalStrength,
    SignalType,
)
from .unified_scorer import (
    TradingSignal,
    UnifiedSignalScorer,
    print_scan_results,
    scan_with_unified_scorer,
)

__all__ = [
    "SignalGenerator",
    "Signal",
    "SignalType",
    "SignalStrength",
    "Indicator",
    "IndicatorType",
    "SignalConfig",
    # Unified scorer
    "UnifiedSignalScorer",
    "TradingSignal",
    "scan_with_unified_scorer",
    "print_scan_results",
]
