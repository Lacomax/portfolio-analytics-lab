"""
Backtesting module.

Provides strategy backtesting against historical data.
"""

from .engine import BacktestConfig, BacktestEngine, BacktestResult, Trade, TradeType

__all__ = [
    'BacktestEngine',
    'BacktestConfig',
    'BacktestResult',
    'Trade',
    'TradeType'
]
