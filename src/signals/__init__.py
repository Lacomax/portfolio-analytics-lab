"""
Signal module for trading signal generation.

The UnifiedSignalScorer is the active implementation for all signal generation.
Legacy modules (generator.py, aggregator.py, confirmation.py) were removed in v3.25.3.
"""

from .unified_scorer import (
    TradingSignal,
    UnifiedSignalScorer,
    print_scan_results,
    scan_with_unified_scorer,
)

__all__ = [
    "UnifiedSignalScorer",
    "TradingSignal",
    "scan_with_unified_scorer",
    "print_scan_results",
]
