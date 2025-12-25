"""
Strategy Builder Module

Fluent API for composing trading strategies declaratively.
"""

from .strategy_builder import (
    StrategyBuilder,
    Condition,
    ConditionGroup,
    Signal,
    SignalType,
    Indicator,
    IndicatorType,
    TimeFilter,
    VolatilityFilter,
    TrendFilter,
    PositionSizer,
    SizingMethod,
    RiskManager,
    Strategy,
    StrategyResult,
    Trade,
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
