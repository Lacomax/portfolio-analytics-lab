"""
Strategy Ensemble Module
========================
Aggregates signals from all trading strategies for consensus-based trading.

Components:
- StrategyEnsemble: Core ensemble system with 7 strategies
- SignalScanner: Scan multiple symbols for opportunities
- EnsembleBacktester: Validate ensemble performance

Usage:
    from src.ensemble import StrategyEnsemble, SignalScanner

    # Get ensemble signal
    ensemble = StrategyEnsemble()
    signal = ensemble.get_ensemble_signal(df)

    # Scan for opportunities
    scanner = SignalScanner()
    opportunities = scanner.get_top_opportunities()
"""

from .strategy_ensemble import (
    StrategyEnsemble,
    StrategySignal,
    EnsembleSignal,
    StrategyPerformance,
    create_ensemble_mcp_tools
)

from .scanner import SignalScanner, ScanResult

from .backtester import EnsembleBacktester, BacktestResult

__all__ = [
    # Core ensemble
    'StrategyEnsemble',
    'StrategySignal',
    'EnsembleSignal',
    'StrategyPerformance',
    'create_ensemble_mcp_tools',
    # Scanner
    'SignalScanner',
    'ScanResult',
    # Backtester
    'EnsembleBacktester',
    'BacktestResult'
]

__version__ = '1.1.0'
