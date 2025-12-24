"""
Pair Trading module for statistical arbitrage strategies.
"""

from .pair_trader import (
    PairTrader,
    TradingPair,
    PairSignal,
    SpreadStats,
    CointegrationResult,
    PairConfig,
    SignalType,
)

__all__ = [
    "PairTrader",
    "TradingPair",
    "PairSignal",
    "SpreadStats",
    "CointegrationResult",
    "PairConfig",
    "SignalType",
]
