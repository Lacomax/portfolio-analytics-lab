"""
Interactive Brokers Integration Module
=======================================
Complete integration with Interactive Brokers using ib_async
"""

from .connector import IBKRConnector
from .data_feed import DataFeed
from .orders import OrderManager
from .positions import PositionManager

__all__ = [
    'IBKRConnector',
    'OrderManager',
    'PositionManager',
    'DataFeed'
]

__version__ = '2.0.0'
