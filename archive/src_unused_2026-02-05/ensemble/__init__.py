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

from .backtester import BacktestResult, EnsembleBacktester
from .scanner import ScanResult, SignalScanner
from .strategy_ensemble import (
    EnsembleSignal,
    StrategyEnsemble,
    StrategyPerformance,
    StrategySignal,
)

__all__ = [
    # Core ensemble
    "StrategyEnsemble",
    "StrategySignal",
    "EnsembleSignal",
    "StrategyPerformance",
    # Scanner
    "SignalScanner",
    "ScanResult",
    # Backtester
    "EnsembleBacktester",
    "BacktestResult",
]

__version__ = "1.1.0"
