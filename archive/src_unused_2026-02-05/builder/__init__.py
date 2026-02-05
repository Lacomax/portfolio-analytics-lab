"""
Strategy Builder Module

Fluent API for composing trading strategies declaratively.
"""

from .strategy_builder import (
    Condition,
    ConditionGroup,
    Indicator,
    IndicatorType,
    PositionSizer,
    RiskManager,
    Signal,
    SignalType,
    SizingMethod,
    Strategy,
    StrategyBuilder,
    StrategyResult,
    TimeFilter,
    Trade,
    TrendFilter,
    VolatilityFilter,
)

__all__ = [
    "StrategyBuilder",
    "Condition",
    "ConditionGroup",
    "Signal",
    "SignalType",
    "Indicator",
    "IndicatorType",
    "TimeFilter",
    "VolatilityFilter",
    "TrendFilter",
    "PositionSizer",
    "SizingMethod",
    "RiskManager",
    "Strategy",
    "StrategyResult",
    "Trade",
]
