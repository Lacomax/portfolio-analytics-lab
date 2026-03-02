"""
Signal module for trading signal generation.

The UnifiedSignalScorer is the active implementation for all signal generation.
Legacy modules (generator.py, aggregator.py, confirmation.py) were removed in v3.25.3.

Signal validation (added 2026-02-05):
- validate_signal: Full validation before caching
- is_valid_signal: Quick check when reading from cache
- sanitize_signal: Clean up invalid optional fields
"""

from .carry_scorer import CarryScorer
from .cfd_scorer import CfdIndexScorer
from .forex_scorer import ForexScorer
from .macro_scorer import MacroScorer
from .unified_scorer import (
    TradingSignal,
    UnifiedSignalScorer,
    print_scan_results,
    scan_with_unified_scorer,
)
from .validation import (
    is_valid_signal,
    sanitize_signal,
    validate_signal,
)

__all__ = [
    "CarryScorer",
    "CfdIndexScorer",
    "ForexScorer",
    "MacroScorer",
    "TradingSignal",
    "UnifiedSignalScorer",
    "is_valid_signal",
    "print_scan_results",
    "sanitize_signal",
    "scan_with_unified_scorer",
    "validate_signal",
]
