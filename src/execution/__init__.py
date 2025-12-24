"""
Execution Analysis Module
=========================
Tools for analyzing trade execution quality and costs.
"""

from .analyzer import (
    ExecutionAnalyzer,
    ExecutionRecord,
    ExecutionStats,
    SlippageReport,
    OrderType,
    OrderSide,
    FillStatus,
)

from .analytics import (
    AdvancedExecutionAnalyzer,
    TradeExecution,
    ImplementationShortfall,
    BenchmarkComparison,
    ExecutionQualityScore,
    ExecutionQuality,
    TradeCostAnalysis,
    SlippageAnalysis,
    MarketImpactAnalysis,
    FillAnalysis,
    ExecutionMetrics,
    ExecutionReport,
    BenchmarkType,
)

__all__ = [
    # Base analyzer
    'ExecutionAnalyzer',
    'ExecutionRecord',
    'ExecutionStats',
    'SlippageReport',
    'OrderType',
    'OrderSide',
    'FillStatus',
    # Advanced analytics
    'AdvancedExecutionAnalyzer',
    'TradeExecution',
    'ImplementationShortfall',
    'BenchmarkComparison',
    'ExecutionQualityScore',
    'ExecutionQuality',
    'TradeCostAnalysis',
    'SlippageAnalysis',
    'MarketImpactAnalysis',
    'FillAnalysis',
    'ExecutionMetrics',
    'ExecutionReport',
    'BenchmarkType',
]
