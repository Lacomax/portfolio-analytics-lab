"""
Execution Analysis Module
=========================
Tools for analyzing trade execution quality and costs.
"""

from .analyzer import (
    ExecutionAnalyzer,
    ExecutionRecord,
    ExecutionStats,
    SlippageReport
)

__all__ = [
    'ExecutionAnalyzer',
    'ExecutionRecord',
    'ExecutionStats',
    'SlippageReport'
]
