"""
Multi-Strategy Allocator module for capital allocation across trading strategies.
"""

from .allocator import (
    StrategyAllocator,
    Strategy,
    StrategyMetrics,
    AllocationMethod,
    AllocationResult,
    RebalanceEvent,
)

__all__ = [
    "StrategyAllocator",
    "Strategy",
    "StrategyMetrics",
    "AllocationMethod",
    "AllocationResult",
    "RebalanceEvent",
]
