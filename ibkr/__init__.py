"""
Interactive Brokers Integration Module
=======================================
Complete integration with Interactive Brokers using ib_async
"""

from .connector import IBKRConnector
from .orders import OrderManager
from .positions import PositionManager
from .data_feed import DataFeed

__all__ = [
    'IBKRConnector',
    'OrderManager',
    'PositionManager',
    'DataFeed'
]

__version__ = '2.0.0'
