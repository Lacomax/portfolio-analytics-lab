"""
Market Breadth Analysis Module
==============================
Analyze market internals and breadth indicators for market health assessment.

Features:
- Advance/Decline Line and Ratio
- McClellan Oscillator and Summation Index
- Percentage above Moving Averages (50/200 day)
- New Highs/Lows Analysis
- TRIN (Arms Index)
- Cumulative Breadth metrics
- Divergence Detection
"""

from .analyzer import (
    BreadthIndicatorType,
    MarketBreadthSignal,
    BreadthReading,
    DivergenceType,
    BreadthDivergence,
    MarketBreadthAnalyzer,
    AdvanceDeclineCalculator,
    McClellanCalculator,
    BreadthSignalGenerator,
)

__all__ = [
    'BreadthIndicatorType',
    'MarketBreadthSignal',
    'BreadthReading',
    'DivergenceType',
    'BreadthDivergence',
    'MarketBreadthAnalyzer',
    'AdvanceDeclineCalculator',
    'McClellanCalculator',
    'BreadthSignalGenerator',
]
