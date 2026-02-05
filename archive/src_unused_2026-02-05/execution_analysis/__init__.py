"""
Trade Execution Analysis Module
===============================
Comprehensive trade execution quality analysis.

Features:
- Slippage analysis
- Market impact estimation
- VWAP/TWAP benchmark comparison
- Implementation shortfall
- Execution timing analysis
- Transaction cost analysis (TCA)
"""

from .analyzer import (
    ExecutionBenchmark,
    ExecutionFill,
    ExecutionQualityMetrics,
    ExecutionReport,
    ExecutionSide,
    ImplementationShortfall,
    MarketImpactModel,
    SlippageAnalysis,
    Trade,
    TransactionCostAnalyzer,
    TWAPCalculator,
    VWAPCalculator,
)

__all__ = [
    'ExecutionSide',
    'ExecutionBenchmark',
    'Trade',
    'ExecutionFill',
    'SlippageAnalysis',
    'MarketImpactModel',
    'VWAPCalculator',
    'TWAPCalculator',
    'ImplementationShortfall',
    'ExecutionQualityMetrics',
    'TransactionCostAnalyzer',
    'ExecutionReport',
]
