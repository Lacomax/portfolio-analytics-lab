"""
Signal Generator module for creating trading signals from technical indicators.
"""

from .generator import (
    SignalGenerator,
    Signal,
    SignalType,
    SignalStrength,
    Indicator,
    IndicatorType,
    SignalConfig,
)

from .unified_scorer import (
    UnifiedSignalScorer,
    TradingSignal,
    scan_with_unified_scorer,
    print_scan_results,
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
