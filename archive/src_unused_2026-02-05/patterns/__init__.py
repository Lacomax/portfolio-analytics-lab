"""
Chart Pattern Recognition Module
================================
Automated detection of classic technical chart patterns.

Features:
- Double Top/Bottom detection
- Head and Shoulders patterns
- Triangle patterns (ascending, descending, symmetrical)
- Wedge patterns (rising, falling)
- Channel detection
- Support/Resistance levels
- Pattern completion and target calculation
"""

from .detector import (
    ChartPattern,
    PatternDetector,
    PatternDirection,
    PatternScanner,
    PatternStatus,
    PatternType,
    PivotDetector,
    PivotPoint,
    SupportResistance,
    TrendLine,
    TrendLineDetector,
)

__all__ = [
    'PatternType',
    'PatternDirection',
    'PatternStatus',
    'PivotPoint',
    'TrendLine',
    'SupportResistance',
    'ChartPattern',
    'PivotDetector',
    'TrendLineDetector',
    'PatternDetector',
    'PatternScanner',
]
