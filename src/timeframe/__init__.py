"""
Multi-Timeframe Analysis Module
===============================
Analyzes trends across multiple timeframes for trade confirmation.

Usage:
    from src.timeframe import MultiTimeframeAnalyzer

    analyzer = MultiTimeframeAnalyzer()
    alignment = analyzer.analyze(symbol, data_5m, data_15m, data_1h, data_daily)

    if alignment.score >= 0.7:
        # Strong alignment - proceed with trade
        pass
"""

from .analyzer import (
    MultiTimeframeAnalyzer,
    TimeframeAlignment,
    TimeframeTrend,
    Trend,
    resample_to_timeframe
)

__all__ = [
    'MultiTimeframeAnalyzer',
    'TimeframeAlignment',
    'TimeframeTrend',
    'Trend',
    'resample_to_timeframe'
]
