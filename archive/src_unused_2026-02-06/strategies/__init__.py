"""
Advanced Trading Strategies Module
===================================
Collection of professional trading strategies for intraday trading
"""

from .adx_trend import ADXTrendStrategy
from .ichimoku import IchimokuStrategy
from .macd_triple import MACDTripleStrategy
from .supertrend import SuperTrendStrategy

__all__ = [
    "MACDTripleStrategy",
    "IchimokuStrategy",
    "ADXTrendStrategy",
    "SuperTrendStrategy",
]

__version__ = "2.0.0"
