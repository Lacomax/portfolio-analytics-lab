"""
Alpaca position tracking.

Provides real-time position monitoring with:
- Current holdings
- P&L calculations
- Position closing
"""

import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Try to import alpaca-py SDK
try:
    from alpaca.trading.requests import ClosePositionRequest
    ALPACA_AVAILABLE = True
except ImportError:
    ALPACA_AVAILABLE = False


class AlpacaPositionTracker:
    """
    Tracks and manages positions on Alpaca.

    Features:
    - Get current positions
    - Calculate unrealized P&L
    - Close positions (full or partial)
    - Portfolio value tracking

    Usage:
        from alpaca.connector import get_alpaca_connector
        from alpaca.positions import AlpacaPositionTracker

        connector = get_alpaca_connector(paper=True)
        positions = AlpacaPositionTracker(connector)

        all_positions = positions.get_all_positions()
        positions.close_position("AAPL")
    """

    def __init__(self, connector: 'AlpacaConnector'):
        """
        Initialize position tracker.

        Args:
            connector: AlpacaConnector instance
        """
        from alpaca.connector import AlpacaConnector
        if not isinstance(connector, AlpacaConnector):
            raise TypeError("Expected AlpacaConnector instance")

        self.connector = connector

    @property
    def client(self):
        """Get the trading client from connector."""
        if not self.connector.is_connected():
            raise ConnectionError("Not connected to Alpaca")
        return self.connector.trading_client

    def get_all_positions(self) -> List[Dict]:
        """
        Get all current positions.

        Returns:
            List of position dicts with symbol, qty, avg_entry_price, market_value, unrealized_pl, etc.
        """
        try:
            positions = self.client.get_all_positions()

            return [
                {
                    'symbol': p.symbol,
                    'qty': float(p.qty),
                    'side': 'long' if float(p.qty) > 0 else 'short',
                    'avg_entry_price': float(p.avg_entry_price),
                    'current_price': float(p.current_price),
                    'market_value': float(p.market_value),
                    'cost_basis': float(p.cost_basis),
                    'unrealized_pl': float(p.unrealized_pl),
                    'unrealized_plpc': float(p.unrealized_plpc),  # Percentage
                    'unrealized_intraday_pl': float(p.unrealized_intraday_pl),
                    'unrealized_intraday_plpc': float(p.unrealized_intraday_plpc),
                    'change_today': float(p.change_today),
                }
                for p in positions
            ]

        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []

    def get_position(self, symbol: str) -> Optional[Dict]:
        """
        Get position for a specific symbol.

        Args:
            symbol: Stock symbol

        Returns:
            Position dict or None if no position
        """
        try:
            p = self.client.get_open_position(symbol)

            return {
                'symbol': p.symbol,
                'qty': float(p.qty),
                'side': 'long' if float(p.qty) > 0 else 'short',
                'avg_entry_price': float(p.avg_entry_price),
                'current_price': float(p.current_price),
                'market_value': float(p.market_value),
                'cost_basis': float(p.cost_basis),
                'unrealized_pl': float(p.unrealized_pl),
                'unrealized_plpc': float(p.unrealized_plpc),
            }

        except Exception as e:
            # Position not found is not an error
            if "position does not exist" in str(e).lower():
                return None
            logger.error(f"Error getting position for {symbol}: {e}")
            return None

    def has_position(self, symbol: str) -> bool:
        """
        Check if we have a position in a symbol.

        Args:
            symbol: Stock symbol

        Returns:
            True if position exists
        """
        return self.get_position(symbol) is not None

    def close_position(
        self,
        symbol: str,
        qty: Optional[float] = None,
        percentage: Optional[float] = None
    ) -> bool:
        """
        Close a position (full or partial).

        Args:
            symbol: Stock symbol
            qty: Number of shares to close (optional)
            percentage: Percentage of position to close (0-100) (optional)

        If neither qty nor percentage specified, closes entire position.

        Returns:
            True if close order submitted successfully
        """
        if not ALPACA_AVAILABLE:
            raise ImportError("alpaca-py not installed")

        try:
            if qty is not None:
                # Close specific quantity
                request = ClosePositionRequest(qty=str(qty))
            elif percentage is not None:
                # Close percentage
                request = ClosePositionRequest(percentage=str(percentage))
            else:
                # Close entire position
                request = ClosePositionRequest()

            order = self.client.close_position(symbol, close_options=request)
            logger.info(f"Close order submitted for {symbol}: {order.id}")
            return True

        except Exception as e:
            logger.error(f"Error closing position {symbol}: {e}")
            return False

    def close_all_positions(self, cancel_orders: bool = True) -> int:
        """
        Close all positions.

        Args:
            cancel_orders: Also cancel all open orders

        Returns:
            Number of positions closed
        """
        try:
            if cancel_orders:
                self.client.cancel_orders()

            closed = self.client.close_all_positions(cancel_orders=cancel_orders)
            count = len(closed)
            logger.info(f"Closed {count} positions")
            return count

        except Exception as e:
            logger.error(f"Error closing all positions: {e}")
            return 0

    def get_portfolio_value(self) -> float:
        """
        Get total portfolio value (equity).

        Returns:
            Total equity value
        """
        try:
            account = self.connector.get_account()
            return account.get('portfolio_value', 0.0)
        except Exception as e:
            logger.error(f"Error getting portfolio value: {e}")
            return 0.0

    def get_total_unrealized_pl(self) -> float:
        """
        Get total unrealized P&L across all positions.

        Returns:
            Total unrealized P&L
        """
        positions = self.get_all_positions()
        return sum(p.get('unrealized_pl', 0) for p in positions)

    def get_position_summary(self) -> Dict:
        """
        Get portfolio summary.

        Returns:
            Dict with position count, total value, total P&L, etc.
        """
        positions = self.get_all_positions()

        total_value = sum(p.get('market_value', 0) for p in positions)
        total_cost = sum(p.get('cost_basis', 0) for p in positions)
        total_pl = sum(p.get('unrealized_pl', 0) for p in positions)

        long_positions = [p for p in positions if p.get('side') == 'long']
        short_positions = [p for p in positions if p.get('side') == 'short']

        return {
            'position_count': len(positions),
            'long_count': len(long_positions),
            'short_count': len(short_positions),
            'total_market_value': total_value,
            'total_cost_basis': total_cost,
            'total_unrealized_pl': total_pl,
            'total_unrealized_plpc': (total_pl / total_cost * 100) if total_cost > 0 else 0,
        }
