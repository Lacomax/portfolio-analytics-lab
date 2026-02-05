"""
Performance Attribution Module
==============================
Tools for analyzing what factors drove portfolio returns.
"""

from .analyzer import (
    AttributionMethod,
    AttributionResult,
    FactorContribution,
    PerformanceAttribution,
    TimeSeriesAttribution,
)

__all__ = [
    "PerformanceAttribution",
    "AttributionResult",
    "FactorContribution",
    "TimeSeriesAttribution",
    "AttributionMethod",
]
