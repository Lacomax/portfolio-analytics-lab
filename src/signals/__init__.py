"""
Signal processing module.

Provides signal aggregation and combination from multiple strategies.
"""

from .aggregator import (
    SignalAggregator,
    StrategySignal,
    AggregatedSignal,
    StrategyPerformance,
    AggregationMethod
)

__all__ = [
    'SignalAggregator',
    'StrategySignal',
    'AggregatedSignal',
    'StrategyPerformance',
    'AggregationMethod'
]
