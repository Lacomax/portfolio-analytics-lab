"""
Advanced Trading Strategies Module
===================================
Collection of professional trading strategies for intraday trading
"""

from .macd_triple import MACDTripleStrategy
from .ichimoku import IchimokuStrategy
from .adx_trend import ADXTrendStrategy
from .supertrend import SuperTrendStrategy

__all__ = [
    'MACDTripleStrategy',
    'IchimokuStrategy',
    'ADXTrendStrategy',
    'SuperTrendStrategy'
]

__version__ = '2.0.0'
