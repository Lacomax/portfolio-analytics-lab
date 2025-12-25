"""
Backtesting Visualization Module
================================
Tools for visualizing backtest results, equity curves, and trade analysis.
"""

from .charts import (
    BacktestVisualizer,
    ChartStyle,
    ChartConfig,
    EquityCurveChart,
    DrawdownChart,
    TradeChart,
    ReturnHeatmap,
    TradeDistributionChart,
    MonthlyReturnsChart,
    PerformanceDashboard,
    export_chart,
    create_report,
)

__all__ = [
    'BacktestVisualizer',
    'ChartStyle',
    'ChartConfig',
    'EquityCurveChart',
    'DrawdownChart',
    'TradeChart',
    'ReturnHeatmap',
    'TradeDistributionChart',
    'MonthlyReturnsChart',
    'PerformanceDashboard',
    'export_chart',
    'create_report',
]
