"""
Alpaca order management.

Handles order submission, tracking, and cancellation with:
- Market and limit orders
- Stop loss and take profit (bracket orders)
- Order status monitoring
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Try to import alpaca-py SDK
try:
    from alpaca.trading.enums import (
        OrderSide,
        OrderStatus,
        QueryOrderStatus,
        TimeInForce,
    )
    from alpaca.trading.requests import (
        GetOrdersRequest,
        LimitOrderRequest,
        MarketOrderRequest,
        StopLimitOrderRequest,
        StopOrderRequest,
    )
    ALPACA_AVAILABLE = True
except ImportError:
    ALPACA_AVAILABLE = False
    OrderSide = None
    TimeInForce = None


class AlpacaOrderManager:
    """
    Manages orders on Alpaca.

    Features:
    - Market, limit, stop, stop-limit orders
    - Order status tracking
    - Order cancellation
    - Order history

    Usage:
        from alpaca.connector import get_alpaca_connector
        from alpaca.orders import AlpacaOrderManager

        connector = get_alpaca_connector(paper=True)
        orders = AlpacaOrderManager(connector)

        order_id = orders.submit_market_order("AAPL", 10, "BUY")
        status = orders.get_order_status(order_id)
    """

    def __init__(self, connector: 'AlpacaConnector'):
        """
        Initialize order manager.

        Args:
            connector: AlpacaConnector instance
        """
        from alpaca.connector import AlpacaConnector
        if not isinstance(connector, AlpacaConnector):
            raise TypeError("Expected AlpacaConnector instance")

        self.connector = connector
        self._order_cache: Dict[str, Dict] = {}

    @property
    def client(self):
        """Get the trading client from connector."""
        if not self.connector.is_connected():
            raise ConnectionError("Not connected to Alpaca")
        return self.connector.trading_client

    def submit_market_order(
        self,
        symbol: str,
        qty: float,
        side: str,
        time_in_force: str = "day"
    ) -> str:
        """
        Submit a market order.

        Args:
            symbol: Stock symbol (e.g., 'AAPL')
            qty: Number of shares (can be fractional)
            side: 'BUY' or 'SELL'
            time_in_force: 'day', 'gtc', 'ioc', 'fok'

        Returns:
            Order ID string
        """
        if not ALPACA_AVAILABLE:
            raise ImportError("alpaca-py not installed")

        order_side = OrderSide.BUY if side.upper() == 'BUY' else OrderSide.SELL
        tif = self._parse_time_in_force(time_in_force)

        request = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=order_side,
            time_in_force=tif
        )

        order = self.client.submit_order(request)
        order_id = str(order.id)

        self._order_cache[order_id] = {
            'symbol': symbol,
            'qty': qty,
            'side': side.upper(),
            'type': 'market',
            'submitted_at': datetime.now(),
            'status': order.status.value,
        }

        logger.info(f"Market order submitted: {side} {qty} {symbol} -> {order_id}")
        return order_id

    def submit_limit_order(
        self,
        symbol: str,
        qty: float,
        side: str,
        limit_price: float,
        time_in_force: str = "day"
    ) -> str:
        """
        Submit a limit order.

        Args:
            symbol: Stock symbol
            qty: Number of shares
            side: 'BUY' or 'SELL'
            limit_price: Limit price
            time_in_force: 'day', 'gtc', 'ioc', 'fok'

        Returns:
            Order ID string
        """
        if not ALPACA_AVAILABLE:
            raise ImportError("alpaca-py not installed")

        order_side = OrderSide.BUY if side.upper() == 'BUY' else OrderSide.SELL
        tif = self._parse_time_in_force(time_in_force)

        request = LimitOrderRequest(
            symbol=symbol,
            qty=qty,
            side=order_side,
            limit_price=limit_price,
            time_in_force=tif
        )

        order = self.client.submit_order(request)
        order_id = str(order.id)

        self._order_cache[order_id] = {
            'symbol': symbol,
            'qty': qty,
            'side': side.upper(),
            'type': 'limit',
            'limit_price': limit_price,
            'submitted_at': datetime.now(),
            'status': order.status.value,
        }

        logger.info(f"Limit order submitted: {side} {qty} {symbol} @ {limit_price} -> {order_id}")
        return order_id

    def submit_stop_order(
        self,
        symbol: str,
        qty: float,
        side: str,
        stop_price: float,
        time_in_force: str = "gtc"
    ) -> str:
        """
        Submit a stop (market) order.

        Args:
            symbol: Stock symbol
            qty: Number of shares
            side: 'BUY' or 'SELL'
            stop_price: Trigger price
            time_in_force: 'day', 'gtc'

        Returns:
            Order ID string
        """
        if not ALPACA_AVAILABLE:
            raise ImportError("alpaca-py not installed")

        order_side = OrderSide.BUY if side.upper() == 'BUY' else OrderSide.SELL
        tif = self._parse_time_in_force(time_in_force)

        request = StopOrderRequest(
            symbol=symbol,
            qty=qty,
            side=order_side,
            stop_price=stop_price,
            time_in_force=tif
        )

        order = self.client.submit_order(request)
        order_id = str(order.id)

        self._order_cache[order_id] = {
            'symbol': symbol,
            'qty': qty,
            'side': side.upper(),
            'type': 'stop',
            'stop_price': stop_price,
            'submitted_at': datetime.now(),
            'status': order.status.value,
        }

        logger.info(f"Stop order submitted: {side} {qty} {symbol} @ stop {stop_price} -> {order_id}")
        return order_id

    def submit_stop_limit_order(
        self,
        symbol: str,
        qty: float,
        side: str,
        stop_price: float,
        limit_price: float,
        time_in_force: str = "gtc"
    ) -> str:
        """
        Submit a stop-limit order.

        Args:
            symbol: Stock symbol
            qty: Number of shares
            side: 'BUY' or 'SELL'
            stop_price: Trigger price
            limit_price: Limit price after trigger
            time_in_force: 'day', 'gtc'

        Returns:
            Order ID string
        """
        if not ALPACA_AVAILABLE:
            raise ImportError("alpaca-py not installed")

        order_side = OrderSide.BUY if side.upper() == 'BUY' else OrderSide.SELL
        tif = self._parse_time_in_force(time_in_force)

        request = StopLimitOrderRequest(
            symbol=symbol,
            qty=qty,
            side=order_side,
            stop_price=stop_price,
            limit_price=limit_price,
            time_in_force=tif
        )

        order = self.client.submit_order(request)
        order_id = str(order.id)

        self._order_cache[order_id] = {
            'symbol': symbol,
            'qty': qty,
            'side': side.upper(),
            'type': 'stop_limit',
            'stop_price': stop_price,
            'limit_price': limit_price,
            'submitted_at': datetime.now(),
            'status': order.status.value,
        }

        logger.info(f"Stop-limit order submitted: {side} {qty} {symbol} @ stop {stop_price} limit {limit_price} -> {order_id}")
        return order_id

    def get_order_status(self, order_id: str) -> str:
        """
        Get order status.

        Args:
            order_id: Order ID

        Returns:
            Status string: 'new', 'partially_filled', 'filled', 'canceled', 'expired', 'rejected'
        """
        try:
            order = self.client.get_order_by_id(order_id)
            status = order.status.value

            # Update cache
            if order_id in self._order_cache:
                self._order_cache[order_id]['status'] = status
                if order.filled_at:
                    self._order_cache[order_id]['filled_at'] = order.filled_at
                    self._order_cache[order_id]['filled_qty'] = float(order.filled_qty)
                    self._order_cache[order_id]['filled_avg_price'] = float(order.filled_avg_price) if order.filled_avg_price else None

            return status

        except Exception as e:
            logger.error(f"Error getting order status for {order_id}: {e}")
            return "unknown"

    def get_order_details(self, order_id: str) -> Dict:
        """
        Get detailed order information.

        Args:
            order_id: Order ID

        Returns:
            Dict with order details
        """
        try:
            order = self.client.get_order_by_id(order_id)
            return {
                'id': str(order.id),
                'symbol': order.symbol,
                'side': order.side.value,
                'type': order.type.value,
                'qty': float(order.qty),
                'filled_qty': float(order.filled_qty) if order.filled_qty else 0,
                'filled_avg_price': float(order.filled_avg_price) if order.filled_avg_price else None,
                'status': order.status.value,
                'submitted_at': order.submitted_at,
                'filled_at': order.filled_at,
                'limit_price': float(order.limit_price) if order.limit_price else None,
                'stop_price': float(order.stop_price) if order.stop_price else None,
            }
        except Exception as e:
            logger.error(f"Error getting order details for {order_id}: {e}")
            return {}

    def cancel_order(self, order_id: str) -> bool:
        """
        Cancel an open order.

        Args:
            order_id: Order ID

        Returns:
            True if canceled, False otherwise
        """
        try:
            self.client.cancel_order_by_id(order_id)

            if order_id in self._order_cache:
                self._order_cache[order_id]['status'] = 'canceled'

            logger.info(f"Order canceled: {order_id}")
            return True

        except Exception as e:
            logger.error(f"Error canceling order {order_id}: {e}")
            return False

    def cancel_all_orders(self) -> int:
        """
        Cancel all open orders.

        Returns:
            Number of orders canceled
        """
        try:
            statuses = self.client.cancel_orders()
            count = len(statuses)
            logger.info(f"Canceled {count} orders")
            return count
        except Exception as e:
            logger.error(f"Error canceling all orders: {e}")
            return 0

    def get_open_orders(self, symbol: Optional[str] = None) -> List[Dict]:
        """
        Get all open orders.

        Args:
            symbol: Filter by symbol (optional)

        Returns:
            List of order dicts
        """
        try:
            request = GetOrdersRequest(
                status=QueryOrderStatus.OPEN,
                symbols=[symbol] if symbol else None
            )
            orders = self.client.get_orders(request)

            return [
                {
                    'id': str(o.id),
                    'symbol': o.symbol,
                    'side': o.side.value,
                    'type': o.type.value,
                    'qty': float(o.qty),
                    'filled_qty': float(o.filled_qty) if o.filled_qty else 0,
                    'status': o.status.value,
                    'limit_price': float(o.limit_price) if o.limit_price else None,
                    'stop_price': float(o.stop_price) if o.stop_price else None,
                }
                for o in orders
            ]

        except Exception as e:
            logger.error(f"Error getting open orders: {e}")
            return []

    def _parse_time_in_force(self, tif: str) -> 'TimeInForce':
        """Convert time-in-force string to Alpaca enum."""
        tif_map = {
            'day': TimeInForce.DAY,
            'gtc': TimeInForce.GTC,
            'ioc': TimeInForce.IOC,
            'fok': TimeInForce.FOK,
            'opg': TimeInForce.OPG,
            'cls': TimeInForce.CLS,
        }
        return tif_map.get(tif.lower(), TimeInForce.DAY)
