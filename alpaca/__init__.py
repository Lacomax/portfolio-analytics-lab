"""
Alpaca Markets connector package.

Alternative broker to IBKR with:
- $0 commissions for US stocks
- Stable REST/WebSocket API
- Paper trading support
"""

from alpaca.connector import AlpacaConnector
from alpaca.orders import AlpacaOrderManager
from alpaca.positions import AlpacaPositionTracker

__all__ = [
    'AlpacaConnector',
    'AlpacaOrderManager',
    'AlpacaPositionTracker',
]
