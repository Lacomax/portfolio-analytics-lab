"""
Strategy Ensemble Module
========================
Aggregates signals from all trading strategies for consensus-based trading.
"""

from .strategy_ensemble import (
    StrategyEnsemble,
    StrategySignal,
    EnsembleSignal,
    StrategyPerformance,
    create_ensemble_mcp_tools
)

__all__ = [
    'StrategyEnsemble',
    'StrategySignal',
    'EnsembleSignal',
    'StrategyPerformance',
    'create_ensemble_mcp_tools'
]

__version__ = '1.0.0'
