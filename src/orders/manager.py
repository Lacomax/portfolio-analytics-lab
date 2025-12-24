"""
Order Manager
==============
Manage order lifecycle from creation to fill/cancel.

Features:
- Order creation and validation
- Order status tracking
- Partial fill handling
- Order modification and cancellation
- Fill tracking and reconciliation
- Order book management
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Callable, Any
import uuid
import threading


class OrderType(Enum):
    """Order type classification."""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"
    TRAILING_STOP = "trailing_stop"
    MOC = "market_on_close"  # Market on close
    LOC = "limit_on_close"   # Limit on close


class OrderSide(Enum):
    """Order side."""
    BUY = "buy"
    SELL = "sell"


class OrderStatus(Enum):
    """Order lifecycle status."""
    PENDING = "pending"           # Created, not yet submitted
    SUBMITTED = "submitted"       # Sent to broker
    ACKNOWLEDGED = "acknowledged" # Broker received
    PARTIAL_FILL = "partial_fill" # Partially filled
    FILLED = "filled"             # Completely filled
    CANCELLED = "cancelled"       # Cancelled by user
    REJECTED = "rejected"         # Rejected by broker
    EXPIRED = "expired"           # Order expired (GTD, DAY)


class TimeInForce(Enum):
    """Order duration/validity."""
    DAY = "day"           # Valid for trading day only
    GTC = "gtc"           # Good til cancelled
    GTD = "gtd"           # Good til date
    IOC = "ioc"           # Immediate or cancel
    FOK = "fok"           # Fill or kill (all or nothing)
    OPG = "opg"           # At the opening


@dataclass
class Fill:
    """Represents a trade execution (fill)."""
    fill_id: str
    order_id: str
    symbol: str
    side: OrderSide
    quantity: float
    price: float
    commission: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    exchange: str = ""
    liquidity: str = ""  # "add" or "remove"

    @property
    def value(self) -> float:
        """Total fill value."""
        return self.quantity * self.price

    @property
    def net_value(self) -> float:
        """Value minus commission."""
        if self.side == OrderSide.BUY:
            return -(self.value + self.commission)
        return self.value - self.commission

    def to_dict(self) -> Dict:
        return {
            "fill_id": self.fill_id,
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "quantity": self.quantity,
            "price": round(self.price, 4),
            "value": round(self.value, 2),
            "commission": round(self.commission, 2),
            "net_value": round(self.net_value, 2),
            "timestamp": self.timestamp.isoformat(),
            "exchange": self.exchange,
            "liquidity": self.liquidity
        }


@dataclass
class Order:
    """Trading order with full lifecycle tracking."""
    order_id: str
    symbol: str
    side: OrderSide
    quantity: float
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: TimeInForce = TimeInForce.DAY
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    avg_fill_price: float = 0.0
    fills: List[Fill] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    submitted_at: Optional[datetime] = None
    filled_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    expire_at: Optional[datetime] = None
    reject_reason: str = ""
    parent_order_id: Optional[str] = None
    child_order_ids: List[str] = field(default_factory=list)
    tags: Dict[str, str] = field(default_factory=dict)
    strategy: str = ""

    @property
    def remaining_quantity(self) -> float:
        """Quantity still to be filled."""
        return self.quantity - self.filled_quantity

    @property
    def is_active(self) -> bool:
        """Whether order is still active (can be filled)."""
        return self.status in [
            OrderStatus.PENDING,
            OrderStatus.SUBMITTED,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.PARTIAL_FILL
        ]

    @property
    def is_complete(self) -> bool:
        """Whether order is in terminal state."""
        return self.status in [
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED
        ]

    @property
    def fill_rate(self) -> float:
        """Percentage filled."""
        if self.quantity == 0:
            return 0.0
        return self.filled_quantity / self.quantity

    @property
    def total_value(self) -> float:
        """Total value of fills."""
        return sum(f.value for f in self.fills)

    @property
    def total_commission(self) -> float:
        """Total commission paid."""
        return sum(f.commission for f in self.fills)

    def add_fill(self, fill: Fill):
        """Add a fill to this order."""
        self.fills.append(fill)
        self.filled_quantity += fill.quantity

        # Update average price
        total_value = sum(f.quantity * f.price for f in self.fills)
        if self.filled_quantity > 0:
            self.avg_fill_price = total_value / self.filled_quantity

        # Update status
        if self.filled_quantity >= self.quantity:
            self.status = OrderStatus.FILLED
            self.filled_at = datetime.now()
        else:
            self.status = OrderStatus.PARTIAL_FILL

    def can_modify(self) -> bool:
        """Check if order can be modified."""
        return self.status in [OrderStatus.PENDING, OrderStatus.SUBMITTED, OrderStatus.ACKNOWLEDGED]

    def can_cancel(self) -> bool:
        """Check if order can be cancelled."""
        return self.status in [
            OrderStatus.PENDING,
            OrderStatus.SUBMITTED,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.PARTIAL_FILL
        ]

    def to_dict(self) -> Dict:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "quantity": self.quantity,
            "order_type": self.order_type.value,
            "limit_price": self.limit_price,
            "stop_price": self.stop_price,
            "time_in_force": self.time_in_force.value,
            "status": self.status.value,
            "filled_quantity": self.filled_quantity,
            "remaining_quantity": self.remaining_quantity,
            "avg_fill_price": round(self.avg_fill_price, 4) if self.avg_fill_price else None,
            "fill_rate": round(self.fill_rate * 100, 1),
            "total_value": round(self.total_value, 2),
            "total_commission": round(self.total_commission, 2),
            "created_at": self.created_at.isoformat(),
            "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
            "filled_at": self.filled_at.isoformat() if self.filled_at else None,
            "strategy": self.strategy,
            "is_active": self.is_active,
            "fills": [f.to_dict() for f in self.fills]
        }


@dataclass
class OrderBook:
    """Collection of orders with tracking."""
    orders: Dict[str, Order] = field(default_factory=dict)
    fills: List[Fill] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)

    def add_order(self, order: Order):
        """Add order to book."""
        self.orders[order.order_id] = order

    def get_order(self, order_id: str) -> Optional[Order]:
        """Get order by ID."""
        return self.orders.get(order_id)

    def add_fill(self, fill: Fill):
        """Add fill to book and update order."""
        self.fills.append(fill)
        if fill.order_id in self.orders:
            self.orders[fill.order_id].add_fill(fill)

    @property
    def active_orders(self) -> List[Order]:
        """Get all active orders."""
        return [o for o in self.orders.values() if o.is_active]

    @property
    def completed_orders(self) -> List[Order]:
        """Get all completed orders."""
        return [o for o in self.orders.values() if o.is_complete]

    def get_by_symbol(self, symbol: str) -> List[Order]:
        """Get orders for symbol."""
        return [o for o in self.orders.values() if o.symbol == symbol]

    def get_by_status(self, status: OrderStatus) -> List[Order]:
        """Get orders by status."""
        return [o for o in self.orders.values() if o.status == status]

    def to_dict(self) -> Dict:
        return {
            "order_count": len(self.orders),
            "active_count": len(self.active_orders),
            "completed_count": len(self.completed_orders),
            "total_fills": len(self.fills),
            "created_at": self.created_at.isoformat()
        }


class OrderManager:
    """
    Manage trading orders throughout their lifecycle.

    Handles order creation, submission, modification, cancellation,
    and fill tracking.

    Usage:
        manager = OrderManager()

        # Create market order
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        # Submit order
        manager.submit_order(order.order_id)

        # Simulate fill
        manager.fill_order(order.order_id, 100, 150.25)

        # Get order status
        status = manager.get_order(order.order_id)
    """

    def __init__(self):
        self._order_book = OrderBook()
        self._order_counter = 0
        self._fill_counter = 0
        self._lock = threading.Lock()
        self._callbacks: Dict[str, List[Callable]] = {
            "on_order_created": [],
            "on_order_submitted": [],
            "on_order_filled": [],
            "on_order_cancelled": [],
            "on_order_rejected": [],
            "on_fill": []
        }

    # ==================== Order Creation ====================

    def create_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        order_type: OrderType = OrderType.MARKET,
        limit_price: Optional[float] = None,
        stop_price: Optional[float] = None,
        time_in_force: TimeInForce = TimeInForce.DAY,
        strategy: str = "",
        tags: Optional[Dict[str, str]] = None
    ) -> Order:
        """
        Create a new order.

        Args:
            symbol: Trading symbol
            side: Buy or sell
            quantity: Order quantity
            order_type: Type of order
            limit_price: Limit price (for limit orders)
            stop_price: Stop price (for stop orders)
            time_in_force: Order duration
            strategy: Strategy name
            tags: Custom tags

        Returns:
            Created Order object
        """
        with self._lock:
            self._order_counter += 1
            order_id = f"ORD-{self._order_counter:06d}"

        order = Order(
            order_id=order_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type=order_type,
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
            strategy=strategy,
            tags=tags or {}
        )

        self._order_book.add_order(order)
        self._notify("on_order_created", order)

        return order

    def create_market_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        strategy: str = ""
    ) -> Order:
        """Create a market order."""
        return self.create_order(
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type=OrderType.MARKET,
            strategy=strategy
        )

    def create_limit_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        limit_price: float,
        time_in_force: TimeInForce = TimeInForce.DAY,
        strategy: str = ""
    ) -> Order:
        """Create a limit order."""
        return self.create_order(
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type=OrderType.LIMIT,
            limit_price=limit_price,
            time_in_force=time_in_force,
            strategy=strategy
        )

    def create_stop_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        stop_price: float,
        strategy: str = ""
    ) -> Order:
        """Create a stop order."""
        return self.create_order(
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type=OrderType.STOP,
            stop_price=stop_price,
            strategy=strategy
        )

    def create_stop_limit_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        stop_price: float,
        limit_price: float,
        strategy: str = ""
    ) -> Order:
        """Create a stop-limit order."""
        return self.create_order(
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type=OrderType.STOP_LIMIT,
            stop_price=stop_price,
            limit_price=limit_price,
            strategy=strategy
        )

    def create_bracket_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        entry_price: float,
        take_profit: float,
        stop_loss: float,
        strategy: str = ""
    ) -> List[Order]:
        """
        Create a bracket order (entry + take profit + stop loss).

        Returns list of 3 orders: entry, take profit, stop loss.
        """
        # Entry order
        entry = self.create_limit_order(
            symbol=symbol,
            side=side,
            quantity=quantity,
            limit_price=entry_price,
            strategy=strategy
        )

        # Take profit (opposite side)
        tp_side = OrderSide.SELL if side == OrderSide.BUY else OrderSide.BUY
        take_profit_order = self.create_limit_order(
            symbol=symbol,
            side=tp_side,
            quantity=quantity,
            limit_price=take_profit,
            strategy=strategy
        )
        take_profit_order.parent_order_id = entry.order_id

        # Stop loss (opposite side)
        stop_loss_order = self.create_stop_order(
            symbol=symbol,
            side=tp_side,
            quantity=quantity,
            stop_price=stop_loss,
            strategy=strategy
        )
        stop_loss_order.parent_order_id = entry.order_id

        # Link children to parent
        entry.child_order_ids = [take_profit_order.order_id, stop_loss_order.order_id]

        return [entry, take_profit_order, stop_loss_order]

    # ==================== Order Submission ====================

    def submit_order(self, order_id: str) -> bool:
        """
        Submit order to broker.

        Args:
            order_id: Order ID to submit

        Returns:
            True if submitted successfully
        """
        order = self.get_order(order_id)
        if not order:
            return False

        if order.status != OrderStatus.PENDING:
            return False

        order.status = OrderStatus.SUBMITTED
        order.submitted_at = datetime.now()

        self._notify("on_order_submitted", order)
        return True

    def acknowledge_order(self, order_id: str) -> bool:
        """
        Mark order as acknowledged by broker.

        Args:
            order_id: Order ID

        Returns:
            True if acknowledged successfully
        """
        order = self.get_order(order_id)
        if not order:
            return False

        if order.status != OrderStatus.SUBMITTED:
            return False

        order.status = OrderStatus.ACKNOWLEDGED
        return True

    # ==================== Order Execution ====================

    def fill_order(
        self,
        order_id: str,
        quantity: float,
        price: float,
        commission: float = 0.0,
        exchange: str = ""
    ) -> Optional[Fill]:
        """
        Record a fill for an order.

        Args:
            order_id: Order ID
            quantity: Fill quantity
            price: Fill price
            commission: Commission charged
            exchange: Exchange where filled

        Returns:
            Fill object if successful
        """
        order = self.get_order(order_id)
        if not order:
            return None

        if not order.is_active:
            return None

        # Don't overfill
        actual_qty = min(quantity, order.remaining_quantity)
        if actual_qty <= 0:
            return None

        with self._lock:
            self._fill_counter += 1
            fill_id = f"FIL-{self._fill_counter:06d}"

        fill = Fill(
            fill_id=fill_id,
            order_id=order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=actual_qty,
            price=price,
            commission=commission,
            exchange=exchange
        )

        self._order_book.add_fill(fill)
        self._notify("on_fill", fill)

        if order.status == OrderStatus.FILLED:
            self._notify("on_order_filled", order)

        return fill

    def partial_fill(
        self,
        order_id: str,
        quantity: float,
        price: float,
        commission: float = 0.0
    ) -> Optional[Fill]:
        """Convenience method for partial fill."""
        return self.fill_order(order_id, quantity, price, commission)

    def fully_fill(
        self,
        order_id: str,
        price: float,
        commission: float = 0.0
    ) -> Optional[Fill]:
        """Fill remaining quantity at given price."""
        order = self.get_order(order_id)
        if not order:
            return None

        return self.fill_order(
            order_id,
            order.remaining_quantity,
            price,
            commission
        )

    # ==================== Order Modification ====================

    def modify_order(
        self,
        order_id: str,
        quantity: Optional[float] = None,
        limit_price: Optional[float] = None,
        stop_price: Optional[float] = None
    ) -> bool:
        """
        Modify an existing order.

        Args:
            order_id: Order ID
            quantity: New quantity (optional)
            limit_price: New limit price (optional)
            stop_price: New stop price (optional)

        Returns:
            True if modified successfully
        """
        order = self.get_order(order_id)
        if not order:
            return False

        if not order.can_modify():
            return False

        # Can only increase quantity if partially filled
        if quantity is not None:
            if quantity < order.filled_quantity:
                return False
            order.quantity = quantity

        if limit_price is not None:
            if order.order_type not in [OrderType.LIMIT, OrderType.STOP_LIMIT]:
                return False
            order.limit_price = limit_price

        if stop_price is not None:
            if order.order_type not in [OrderType.STOP, OrderType.STOP_LIMIT, OrderType.TRAILING_STOP]:
                return False
            order.stop_price = stop_price

        return True

    # ==================== Order Cancellation ====================

    def cancel_order(self, order_id: str, reason: str = "") -> bool:
        """
        Cancel an order.

        Args:
            order_id: Order ID to cancel
            reason: Cancellation reason

        Returns:
            True if cancelled successfully
        """
        order = self.get_order(order_id)
        if not order:
            return False

        if not order.can_cancel():
            return False

        order.status = OrderStatus.CANCELLED
        order.cancelled_at = datetime.now()
        order.reject_reason = reason

        # Cancel child orders
        for child_id in order.child_order_ids:
            self.cancel_order(child_id, "Parent order cancelled")

        self._notify("on_order_cancelled", order)
        return True

    def cancel_all(self, symbol: Optional[str] = None) -> int:
        """
        Cancel all active orders.

        Args:
            symbol: Optional symbol filter

        Returns:
            Number of orders cancelled
        """
        cancelled = 0
        for order in self._order_book.active_orders:
            if symbol and order.symbol != symbol:
                continue
            if self.cancel_order(order.order_id):
                cancelled += 1
        return cancelled

    def reject_order(self, order_id: str, reason: str) -> bool:
        """
        Reject an order (broker rejection).

        Args:
            order_id: Order ID
            reason: Rejection reason

        Returns:
            True if rejected
        """
        order = self.get_order(order_id)
        if not order:
            return False

        order.status = OrderStatus.REJECTED
        order.reject_reason = reason

        self._notify("on_order_rejected", order)
        return True

    def expire_order(self, order_id: str) -> bool:
        """
        Expire an order.

        Args:
            order_id: Order ID

        Returns:
            True if expired
        """
        order = self.get_order(order_id)
        if not order or not order.is_active:
            return False

        order.status = OrderStatus.EXPIRED
        return True

    # ==================== Order Queries ====================

    def get_order(self, order_id: str) -> Optional[Order]:
        """Get order by ID."""
        return self._order_book.get_order(order_id)

    def get_orders(
        self,
        symbol: Optional[str] = None,
        status: Optional[OrderStatus] = None,
        side: Optional[OrderSide] = None,
        strategy: Optional[str] = None
    ) -> List[Order]:
        """
        Query orders with filters.

        Args:
            symbol: Filter by symbol
            status: Filter by status
            side: Filter by side
            strategy: Filter by strategy

        Returns:
            List of matching orders
        """
        orders = list(self._order_book.orders.values())

        if symbol:
            orders = [o for o in orders if o.symbol == symbol]
        if status:
            orders = [o for o in orders if o.status == status]
        if side:
            orders = [o for o in orders if o.side == side]
        if strategy:
            orders = [o for o in orders if o.strategy == strategy]

        return orders

    def get_active_orders(self, symbol: Optional[str] = None) -> List[Order]:
        """Get all active orders."""
        if symbol:
            return [o for o in self._order_book.active_orders if o.symbol == symbol]
        return self._order_book.active_orders

    def get_filled_orders(self, symbol: Optional[str] = None) -> List[Order]:
        """Get all filled orders."""
        orders = [o for o in self._order_book.orders.values()
                  if o.status == OrderStatus.FILLED]
        if symbol:
            orders = [o for o in orders if o.symbol == symbol]
        return orders

    def get_fills(
        self,
        symbol: Optional[str] = None,
        order_id: Optional[str] = None,
        since: Optional[datetime] = None
    ) -> List[Fill]:
        """
        Query fills with filters.

        Args:
            symbol: Filter by symbol
            order_id: Filter by order
            since: Filter by timestamp

        Returns:
            List of matching fills
        """
        fills = self._order_book.fills

        if symbol:
            fills = [f for f in fills if f.symbol == symbol]
        if order_id:
            fills = [f for f in fills if f.order_id == order_id]
        if since:
            fills = [f for f in fills if f.timestamp >= since]

        return fills

    # ==================== Statistics ====================

    def get_statistics(self) -> Dict:
        """Get order statistics."""
        orders = list(self._order_book.orders.values())
        fills = self._order_book.fills

        total_orders = len(orders)
        active_orders = len([o for o in orders if o.is_active])
        filled_orders = len([o for o in orders if o.status == OrderStatus.FILLED])
        cancelled_orders = len([o for o in orders if o.status == OrderStatus.CANCELLED])
        rejected_orders = len([o for o in orders if o.status == OrderStatus.REJECTED])

        total_fills = len(fills)
        total_volume = sum(f.quantity for f in fills)
        total_value = sum(f.value for f in fills)
        total_commission = sum(f.commission for f in fills)

        # Fill rate
        completed = filled_orders + cancelled_orders + rejected_orders
        fill_rate = filled_orders / completed if completed > 0 else 0

        return {
            "total_orders": total_orders,
            "active_orders": active_orders,
            "filled_orders": filled_orders,
            "cancelled_orders": cancelled_orders,
            "rejected_orders": rejected_orders,
            "fill_rate": round(fill_rate * 100, 1),
            "total_fills": total_fills,
            "total_volume": total_volume,
            "total_value": round(total_value, 2),
            "total_commission": round(total_commission, 2)
        }

    def get_position_summary(self, symbol: str) -> Dict:
        """
        Get position summary from filled orders.

        Args:
            symbol: Trading symbol

        Returns:
            Position summary dict
        """
        fills = self.get_fills(symbol=symbol)

        buy_qty = sum(f.quantity for f in fills if f.side == OrderSide.BUY)
        sell_qty = sum(f.quantity for f in fills if f.side == OrderSide.SELL)
        buy_value = sum(f.value for f in fills if f.side == OrderSide.BUY)
        sell_value = sum(f.value for f in fills if f.side == OrderSide.SELL)

        net_quantity = buy_qty - sell_qty
        net_value = sell_value - buy_value  # P&L if flat

        if buy_qty > 0:
            avg_buy_price = buy_value / buy_qty
        else:
            avg_buy_price = 0

        if sell_qty > 0:
            avg_sell_price = sell_value / sell_qty
        else:
            avg_sell_price = 0

        return {
            "symbol": symbol,
            "net_quantity": net_quantity,
            "buy_quantity": buy_qty,
            "sell_quantity": sell_qty,
            "buy_value": round(buy_value, 2),
            "sell_value": round(sell_value, 2),
            "avg_buy_price": round(avg_buy_price, 4),
            "avg_sell_price": round(avg_sell_price, 4),
            "realized_pnl": round(net_value, 2) if net_quantity == 0 else None
        }

    # ==================== Expiration Management ====================

    def check_expirations(self) -> List[str]:
        """
        Check and expire orders past their expiration.

        Returns:
            List of expired order IDs
        """
        now = datetime.now()
        expired = []

        for order in self._order_book.active_orders:
            if order.expire_at and now >= order.expire_at:
                if self.expire_order(order.order_id):
                    expired.append(order.order_id)

        return expired

    def expire_day_orders(self) -> List[str]:
        """
        Expire all DAY orders (end of day).

        Returns:
            List of expired order IDs
        """
        expired = []
        for order in self._order_book.active_orders:
            if order.time_in_force == TimeInForce.DAY:
                if self.expire_order(order.order_id):
                    expired.append(order.order_id)
        return expired

    # ==================== Callbacks ====================

    def register_callback(self, event: str, callback: Callable):
        """Register callback for order events."""
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _notify(self, event: str, data: Any):
        """Notify registered callbacks."""
        for callback in self._callbacks.get(event, []):
            try:
                callback(data)
            except Exception:
                pass

    # ==================== Utility ====================

    def reset(self):
        """Reset order manager state."""
        self._order_book = OrderBook()
        self._order_counter = 0
        self._fill_counter = 0

    def summary(self) -> Dict:
        """Get manager summary."""
        return {
            **self.get_statistics(),
            "order_book": self._order_book.to_dict()
        }
