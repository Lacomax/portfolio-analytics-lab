"""
Interactive Brokers Integration Module
=======================================
Complete integration with Interactive Brokers using ib_async
"""

from .connector import IBKRConnector
from .data_feed import DataFeed
from .order_monitor import OrderMonitor
from .orders import OrderManager
from .position_bridge import IBOrderState, IBPositionBridge
from .positions import PositionManager
from .symbol_router import create_ib_contract, parse_symbol

__all__ = [
    "IBKRConnector",
    "OrderManager",
    "OrderMonitor",
    "PositionManager",
    "DataFeed",
    "IBPositionBridge",
    "IBOrderState",
    "parse_symbol",
    "create_ib_contract",
]

__version__ = "3.0.0"
