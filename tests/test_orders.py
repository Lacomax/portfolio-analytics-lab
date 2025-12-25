"""
Tests for Order Manager Module
==============================
Comprehensive tests for order lifecycle management.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from src.orders import (
    OrderManager,
    Order,
    OrderType,
    OrderSide,
    OrderStatus,
    Fill,
    OrderBook
)
from src.orders.manager import TimeInForce


# ==================== Enum Tests ====================

class TestOrderEnums:
    """Test order-related enumerations."""

    def test_order_type_values(self):
        """Test OrderType enum values."""
        assert OrderType.MARKET.value == "market"
        assert OrderType.LIMIT.value == "limit"
        assert OrderType.STOP.value == "stop"
        assert OrderType.STOP_LIMIT.value == "stop_limit"
        assert OrderType.TRAILING_STOP.value == "trailing_stop"
        assert OrderType.MOC.value == "market_on_close"
        assert OrderType.LOC.value == "limit_on_close"

    def test_order_side_values(self):
        """Test OrderSide enum values."""
        assert OrderSide.BUY.value == "buy"
        assert OrderSide.SELL.value == "sell"

    def test_order_status_values(self):
        """Test OrderStatus enum values."""
        assert OrderStatus.PENDING.value == "pending"
        assert OrderStatus.SUBMITTED.value == "submitted"
        assert OrderStatus.ACKNOWLEDGED.value == "acknowledged"
        assert OrderStatus.PARTIAL_FILL.value == "partial_fill"
        assert OrderStatus.FILLED.value == "filled"
        assert OrderStatus.CANCELLED.value == "cancelled"
        assert OrderStatus.REJECTED.value == "rejected"
        assert OrderStatus.EXPIRED.value == "expired"

    def test_time_in_force_values(self):
        """Test TimeInForce enum values."""
        assert TimeInForce.DAY.value == "day"
        assert TimeInForce.GTC.value == "gtc"
        assert TimeInForce.GTD.value == "gtd"
        assert TimeInForce.IOC.value == "ioc"
        assert TimeInForce.FOK.value == "fok"
        assert TimeInForce.OPG.value == "opg"


# ==================== Fill Tests ====================

class TestFill:
    """Test Fill dataclass."""

    def test_fill_creation(self):
        """Test basic fill creation."""
        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            price=150.25
        )

        assert fill.fill_id == "FIL-001"
        assert fill.order_id == "ORD-001"
        assert fill.symbol == "AAPL"
        assert fill.side == OrderSide.BUY
        assert fill.quantity == 100
        assert fill.price == 150.25
        assert fill.commission == 0.0

    def test_fill_value(self):
        """Test fill value calculation."""
        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            price=150.25
        )

        assert fill.value == 15025.0

    def test_fill_net_value_buy(self):
        """Test net value for buy (negative cash flow)."""
        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            price=150.25,
            commission=1.50
        )

        # Buy: -(value + commission)
        assert fill.net_value == -(15025.0 + 1.50)

    def test_fill_net_value_sell(self):
        """Test net value for sell (positive cash flow)."""
        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.SELL,
            quantity=100,
            price=155.00,
            commission=1.50
        )

        # Sell: value - commission
        assert fill.net_value == 15500.0 - 1.50

    def test_fill_to_dict(self):
        """Test fill serialization."""
        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            price=150.25,
            commission=1.50,
            exchange="NASDAQ",
            liquidity="remove"
        )

        data = fill.to_dict()

        assert data["fill_id"] == "FIL-001"
        assert data["order_id"] == "ORD-001"
        assert data["symbol"] == "AAPL"
        assert data["side"] == "buy"
        assert data["quantity"] == 100
        assert data["price"] == 150.25
        assert data["commission"] == 1.50
        assert data["exchange"] == "NASDAQ"
        assert data["liquidity"] == "remove"


# ==================== Order Tests ====================

class TestOrder:
    """Test Order dataclass."""

    def test_order_creation(self):
        """Test basic order creation."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        assert order.order_id == "ORD-001"
        assert order.symbol == "AAPL"
        assert order.side == OrderSide.BUY
        assert order.quantity == 100
        assert order.order_type == OrderType.MARKET
        assert order.status == OrderStatus.PENDING
        assert order.filled_quantity == 0.0
        assert order.avg_fill_price == 0.0

    def test_remaining_quantity(self):
        """Test remaining quantity calculation."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            filled_quantity=30
        )

        assert order.remaining_quantity == 70

    def test_is_active_pending(self):
        """Test is_active for pending order."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            status=OrderStatus.PENDING
        )

        assert order.is_active is True

    def test_is_active_partial_fill(self):
        """Test is_active for partially filled order."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            status=OrderStatus.PARTIAL_FILL
        )

        assert order.is_active is True

    def test_is_active_filled(self):
        """Test is_active for filled order."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            status=OrderStatus.FILLED
        )

        assert order.is_active is False

    def test_is_complete(self):
        """Test is_complete for various statuses."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        order.status = OrderStatus.FILLED
        assert order.is_complete is True

        order.status = OrderStatus.CANCELLED
        assert order.is_complete is True

        order.status = OrderStatus.REJECTED
        assert order.is_complete is True

        order.status = OrderStatus.EXPIRED
        assert order.is_complete is True

        order.status = OrderStatus.PENDING
        assert order.is_complete is False

    def test_fill_rate(self):
        """Test fill rate calculation."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            filled_quantity=50
        )

        assert order.fill_rate == 0.5

    def test_fill_rate_zero_quantity(self):
        """Test fill rate with zero quantity."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=0
        )

        assert order.fill_rate == 0.0

    def test_add_fill(self):
        """Test adding a fill to order."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=50,
            price=150.00
        )

        order.add_fill(fill)

        assert order.filled_quantity == 50
        assert order.avg_fill_price == 150.00
        assert order.status == OrderStatus.PARTIAL_FILL
        assert len(order.fills) == 1

    def test_add_fill_complete(self):
        """Test fill that completes order."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            price=150.00
        )

        order.add_fill(fill)

        assert order.filled_quantity == 100
        assert order.status == OrderStatus.FILLED
        assert order.filled_at is not None

    def test_add_multiple_fills_avg_price(self):
        """Test average price with multiple fills."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        # First fill: 50 @ 150.00
        fill1 = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=50,
            price=150.00
        )
        order.add_fill(fill1)

        # Second fill: 50 @ 152.00
        fill2 = Fill(
            fill_id="FIL-002",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=50,
            price=152.00
        )
        order.add_fill(fill2)

        # Average: (50*150 + 50*152) / 100 = 151.00
        assert order.avg_fill_price == 151.00
        assert order.filled_quantity == 100
        assert order.status == OrderStatus.FILLED

    def test_total_value(self):
        """Test total value of fills."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        fill1 = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=50,
            price=150.00
        )
        fill2 = Fill(
            fill_id="FIL-002",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=50,
            price=152.00
        )

        order.add_fill(fill1)
        order.add_fill(fill2)

        assert order.total_value == 50 * 150 + 50 * 152

    def test_total_commission(self):
        """Test total commission."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        fill1 = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=50,
            price=150.00,
            commission=1.25
        )
        fill2 = Fill(
            fill_id="FIL-002",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=50,
            price=152.00,
            commission=1.50
        )

        order.add_fill(fill1)
        order.add_fill(fill2)

        assert order.total_commission == 2.75

    def test_can_modify(self):
        """Test can_modify for various statuses."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        order.status = OrderStatus.PENDING
        assert order.can_modify() is True

        order.status = OrderStatus.SUBMITTED
        assert order.can_modify() is True

        order.status = OrderStatus.ACKNOWLEDGED
        assert order.can_modify() is True

        order.status = OrderStatus.PARTIAL_FILL
        assert order.can_modify() is False

        order.status = OrderStatus.FILLED
        assert order.can_modify() is False

    def test_can_cancel(self):
        """Test can_cancel for various statuses."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        order.status = OrderStatus.PENDING
        assert order.can_cancel() is True

        order.status = OrderStatus.PARTIAL_FILL
        assert order.can_cancel() is True

        order.status = OrderStatus.FILLED
        assert order.can_cancel() is False

        order.status = OrderStatus.CANCELLED
        assert order.can_cancel() is False

    def test_order_to_dict(self):
        """Test order serialization."""
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            order_type=OrderType.LIMIT,
            limit_price=150.00,
            strategy="momentum"
        )

        data = order.to_dict()

        assert data["order_id"] == "ORD-001"
        assert data["symbol"] == "AAPL"
        assert data["side"] == "buy"
        assert data["quantity"] == 100
        assert data["order_type"] == "limit"
        assert data["limit_price"] == 150.00
        assert data["strategy"] == "momentum"
        assert data["is_active"] is True


# ==================== OrderBook Tests ====================

class TestOrderBook:
    """Test OrderBook dataclass."""

    def test_orderbook_creation(self):
        """Test orderbook creation."""
        book = OrderBook()

        assert len(book.orders) == 0
        assert len(book.fills) == 0

    def test_add_order(self):
        """Test adding order to book."""
        book = OrderBook()
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        book.add_order(order)

        assert len(book.orders) == 1
        assert book.orders["ORD-001"] == order

    def test_get_order(self):
        """Test getting order from book."""
        book = OrderBook()
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )

        book.add_order(order)

        assert book.get_order("ORD-001") == order
        assert book.get_order("ORD-999") is None

    def test_add_fill(self):
        """Test adding fill to book."""
        book = OrderBook()
        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )
        book.add_order(order)

        fill = Fill(
            fill_id="FIL-001",
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            price=150.00
        )

        book.add_fill(fill)

        assert len(book.fills) == 1
        assert order.filled_quantity == 100

    def test_active_orders(self):
        """Test active orders property."""
        book = OrderBook()

        order1 = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            status=OrderStatus.PENDING
        )
        order2 = Order(
            order_id="ORD-002",
            symbol="AAPL",
            side=OrderSide.SELL,
            quantity=100,
            status=OrderStatus.FILLED
        )

        book.add_order(order1)
        book.add_order(order2)

        active = book.active_orders
        assert len(active) == 1
        assert active[0].order_id == "ORD-001"

    def test_completed_orders(self):
        """Test completed orders property."""
        book = OrderBook()

        order1 = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            status=OrderStatus.PENDING
        )
        order2 = Order(
            order_id="ORD-002",
            symbol="AAPL",
            side=OrderSide.SELL,
            quantity=100,
            status=OrderStatus.FILLED
        )

        book.add_order(order1)
        book.add_order(order2)

        completed = book.completed_orders
        assert len(completed) == 1
        assert completed[0].order_id == "ORD-002"

    def test_get_by_symbol(self):
        """Test filtering orders by symbol."""
        book = OrderBook()

        order1 = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )
        order2 = Order(
            order_id="ORD-002",
            symbol="GOOGL",
            side=OrderSide.BUY,
            quantity=50
        )

        book.add_order(order1)
        book.add_order(order2)

        aapl_orders = book.get_by_symbol("AAPL")
        assert len(aapl_orders) == 1
        assert aapl_orders[0].symbol == "AAPL"

    def test_get_by_status(self):
        """Test filtering orders by status."""
        book = OrderBook()

        order1 = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            status=OrderStatus.PENDING
        )
        order2 = Order(
            order_id="ORD-002",
            symbol="AAPL",
            side=OrderSide.SELL,
            quantity=100,
            status=OrderStatus.FILLED
        )

        book.add_order(order1)
        book.add_order(order2)

        pending = book.get_by_status(OrderStatus.PENDING)
        assert len(pending) == 1

    def test_orderbook_to_dict(self):
        """Test orderbook serialization."""
        book = OrderBook()

        order = Order(
            order_id="ORD-001",
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100
        )
        book.add_order(order)

        data = book.to_dict()

        assert data["order_count"] == 1
        assert data["active_count"] == 1
        assert data["completed_count"] == 0
        assert data["total_fills"] == 0


# ==================== OrderManager Tests ====================

class TestOrderManagerCreation:
    """Test order creation methods."""

    def test_manager_creation(self):
        """Test manager initialization."""
        manager = OrderManager()

        assert len(manager.get_active_orders()) == 0
        assert manager.get_statistics()["total_orders"] == 0

    def test_create_market_order(self):
        """Test market order creation."""
        manager = OrderManager()

        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        assert order.order_id.startswith("ORD-")
        assert order.symbol == "AAPL"
        assert order.side == OrderSide.BUY
        assert order.quantity == 100
        assert order.order_type == OrderType.MARKET
        assert order.status == OrderStatus.PENDING

    def test_create_limit_order(self):
        """Test limit order creation."""
        manager = OrderManager()

        order = manager.create_limit_order(
            "AAPL",
            OrderSide.BUY,
            100,
            150.00,
            TimeInForce.GTC
        )

        assert order.order_type == OrderType.LIMIT
        assert order.limit_price == 150.00
        assert order.time_in_force == TimeInForce.GTC

    def test_create_stop_order(self):
        """Test stop order creation."""
        manager = OrderManager()

        order = manager.create_stop_order("AAPL", OrderSide.SELL, 100, 145.00)

        assert order.order_type == OrderType.STOP
        assert order.stop_price == 145.00

    def test_create_stop_limit_order(self):
        """Test stop-limit order creation."""
        manager = OrderManager()

        order = manager.create_stop_limit_order(
            "AAPL",
            OrderSide.SELL,
            100,
            stop_price=145.00,
            limit_price=144.50
        )

        assert order.order_type == OrderType.STOP_LIMIT
        assert order.stop_price == 145.00
        assert order.limit_price == 144.50

    def test_create_bracket_order(self):
        """Test bracket order creation."""
        manager = OrderManager()

        orders = manager.create_bracket_order(
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            entry_price=150.00,
            take_profit=165.00,
            stop_loss=140.00,
            strategy="breakout"
        )

        assert len(orders) == 3

        entry = orders[0]
        tp = orders[1]
        sl = orders[2]

        # Entry order
        assert entry.order_type == OrderType.LIMIT
        assert entry.limit_price == 150.00
        assert entry.side == OrderSide.BUY

        # Take profit (sell)
        assert tp.order_type == OrderType.LIMIT
        assert tp.limit_price == 165.00
        assert tp.side == OrderSide.SELL
        assert tp.parent_order_id == entry.order_id

        # Stop loss (sell)
        assert sl.order_type == OrderType.STOP
        assert sl.stop_price == 140.00
        assert sl.side == OrderSide.SELL
        assert sl.parent_order_id == entry.order_id

        # Parent links to children
        assert entry.child_order_ids == [tp.order_id, sl.order_id]

    def test_order_with_strategy_and_tags(self):
        """Test order with strategy and tags."""
        manager = OrderManager()

        order = manager.create_order(
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            strategy="momentum",
            tags={"source": "scanner", "signal": "strong"}
        )

        assert order.strategy == "momentum"
        assert order.tags["source"] == "scanner"
        assert order.tags["signal"] == "strong"


class TestOrderManagerSubmission:
    """Test order submission and acknowledgment."""

    def test_submit_order(self):
        """Test order submission."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        result = manager.submit_order(order.order_id)

        assert result is True
        assert order.status == OrderStatus.SUBMITTED
        assert order.submitted_at is not None

    def test_submit_nonexistent_order(self):
        """Test submitting non-existent order."""
        manager = OrderManager()

        result = manager.submit_order("ORD-999")

        assert result is False

    def test_submit_already_submitted(self):
        """Test submitting already submitted order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        manager.submit_order(order.order_id)
        result = manager.submit_order(order.order_id)

        assert result is False

    def test_acknowledge_order(self):
        """Test order acknowledgment."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        result = manager.acknowledge_order(order.order_id)

        assert result is True
        assert order.status == OrderStatus.ACKNOWLEDGED

    def test_acknowledge_not_submitted(self):
        """Test acknowledging non-submitted order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        result = manager.acknowledge_order(order.order_id)

        assert result is False


class TestOrderManagerFills:
    """Test order fill handling."""

    def test_fill_order(self):
        """Test filling an order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        fill = manager.fill_order(order.order_id, 100, 150.25)

        assert fill is not None
        assert fill.fill_id.startswith("FIL-")
        assert fill.quantity == 100
        assert fill.price == 150.25
        assert order.status == OrderStatus.FILLED

    def test_partial_fill(self):
        """Test partial fill."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        fill = manager.partial_fill(order.order_id, 50, 150.25)

        assert fill is not None
        assert fill.quantity == 50
        assert order.status == OrderStatus.PARTIAL_FILL
        assert order.remaining_quantity == 50

    def test_multiple_partial_fills(self):
        """Test multiple partial fills."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        manager.partial_fill(order.order_id, 30, 150.00)
        manager.partial_fill(order.order_id, 40, 150.50)
        fill3 = manager.partial_fill(order.order_id, 30, 151.00)

        assert order.status == OrderStatus.FILLED
        assert order.filled_quantity == 100
        assert len(order.fills) == 3

    def test_fully_fill(self):
        """Test fully filling remaining quantity."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        # Partial fill first
        manager.partial_fill(order.order_id, 30, 150.00)

        # Fully fill rest
        fill = manager.fully_fill(order.order_id, 151.00)

        assert fill.quantity == 70
        assert order.status == OrderStatus.FILLED

    def test_fill_with_commission(self):
        """Test fill with commission."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        fill = manager.fill_order(
            order.order_id,
            100,
            150.25,
            commission=2.50,
            exchange="NASDAQ"
        )

        assert fill.commission == 2.50
        assert fill.exchange == "NASDAQ"
        assert order.total_commission == 2.50

    def test_fill_nonexistent_order(self):
        """Test filling non-existent order."""
        manager = OrderManager()

        fill = manager.fill_order("ORD-999", 100, 150.00)

        assert fill is None

    def test_fill_inactive_order(self):
        """Test filling cancelled order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.cancel_order(order.order_id)

        fill = manager.fill_order(order.order_id, 100, 150.00)

        assert fill is None

    def test_overfill_prevention(self):
        """Test that overfills are prevented."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        # Try to fill 150 on 100 quantity order
        fill = manager.fill_order(order.order_id, 150, 150.25)

        assert fill.quantity == 100  # Clamped to remaining
        assert order.filled_quantity == 100


class TestOrderManagerModification:
    """Test order modification."""

    def test_modify_quantity(self):
        """Test modifying order quantity."""
        manager = OrderManager()
        order = manager.create_limit_order("AAPL", OrderSide.BUY, 100, 150.00)

        result = manager.modify_order(order.order_id, quantity=150)

        assert result is True
        assert order.quantity == 150

    def test_modify_limit_price(self):
        """Test modifying limit price."""
        manager = OrderManager()
        order = manager.create_limit_order("AAPL", OrderSide.BUY, 100, 150.00)

        result = manager.modify_order(order.order_id, limit_price=148.00)

        assert result is True
        assert order.limit_price == 148.00

    def test_modify_stop_price(self):
        """Test modifying stop price."""
        manager = OrderManager()
        order = manager.create_stop_order("AAPL", OrderSide.SELL, 100, 145.00)

        result = manager.modify_order(order.order_id, stop_price=143.00)

        assert result is True
        assert order.stop_price == 143.00

    def test_cannot_modify_filled_order(self):
        """Test that filled orders cannot be modified."""
        manager = OrderManager()
        order = manager.create_limit_order("AAPL", OrderSide.BUY, 100, 150.00)
        manager.submit_order(order.order_id)
        manager.fill_order(order.order_id, 100, 150.00)

        result = manager.modify_order(order.order_id, quantity=150)

        assert result is False

    def test_cannot_reduce_below_filled(self):
        """Test cannot reduce quantity below filled."""
        manager = OrderManager()
        order = manager.create_limit_order("AAPL", OrderSide.BUY, 100, 150.00)
        manager.submit_order(order.order_id)
        manager.partial_fill(order.order_id, 50, 150.00)
        order.status = OrderStatus.ACKNOWLEDGED  # Hack to allow modify

        result = manager.modify_order(order.order_id, quantity=30)

        assert result is False

    def test_modify_limit_on_market_order(self):
        """Test cannot set limit on market order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        result = manager.modify_order(order.order_id, limit_price=150.00)

        assert result is False


class TestOrderManagerCancellation:
    """Test order cancellation."""

    def test_cancel_order(self):
        """Test cancelling an order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        result = manager.cancel_order(order.order_id)

        assert result is True
        assert order.status == OrderStatus.CANCELLED
        assert order.cancelled_at is not None

    def test_cancel_with_reason(self):
        """Test cancellation with reason."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        manager.cancel_order(order.order_id, "User requested")

        assert order.reject_reason == "User requested"

    def test_cancel_partial_fill(self):
        """Test cancelling partially filled order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)
        manager.partial_fill(order.order_id, 50, 150.00)

        result = manager.cancel_order(order.order_id)

        assert result is True
        assert order.status == OrderStatus.CANCELLED
        assert order.filled_quantity == 50  # Keep partial fill

    def test_cannot_cancel_filled(self):
        """Test cannot cancel filled order."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)
        manager.fill_order(order.order_id, 100, 150.00)

        result = manager.cancel_order(order.order_id)

        assert result is False

    def test_cancel_all(self):
        """Test cancel all orders."""
        manager = OrderManager()

        manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.create_market_order("GOOGL", OrderSide.BUY, 50)
        manager.create_market_order("MSFT", OrderSide.SELL, 75)

        cancelled = manager.cancel_all()

        assert cancelled == 3
        assert len(manager.get_active_orders()) == 0

    def test_cancel_all_by_symbol(self):
        """Test cancel all orders for symbol."""
        manager = OrderManager()

        manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.create_market_order("AAPL", OrderSide.SELL, 50)
        manager.create_market_order("GOOGL", OrderSide.BUY, 50)

        cancelled = manager.cancel_all("AAPL")

        assert cancelled == 2
        assert len(manager.get_active_orders()) == 1
        assert manager.get_active_orders()[0].symbol == "GOOGL"

    def test_cancel_bracket_cancels_children(self):
        """Test cancelling bracket order cancels children."""
        manager = OrderManager()

        orders = manager.create_bracket_order(
            "AAPL",
            OrderSide.BUY,
            100,
            150.00,
            165.00,
            140.00
        )

        entry = orders[0]
        tp = orders[1]
        sl = orders[2]

        manager.cancel_order(entry.order_id)

        assert entry.status == OrderStatus.CANCELLED
        assert tp.status == OrderStatus.CANCELLED
        assert sl.status == OrderStatus.CANCELLED

    def test_reject_order(self):
        """Test order rejection."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        result = manager.reject_order(order.order_id, "Insufficient funds")

        assert result is True
        assert order.status == OrderStatus.REJECTED
        assert order.reject_reason == "Insufficient funds"

    def test_expire_order(self):
        """Test order expiration."""
        manager = OrderManager()
        order = manager.create_limit_order("AAPL", OrderSide.BUY, 100, 150.00)
        manager.submit_order(order.order_id)

        result = manager.expire_order(order.order_id)

        assert result is True
        assert order.status == OrderStatus.EXPIRED


class TestOrderManagerQueries:
    """Test order query methods."""

    def test_get_order(self):
        """Test getting order by ID."""
        manager = OrderManager()
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        retrieved = manager.get_order(order.order_id)

        assert retrieved == order

    def test_get_nonexistent_order(self):
        """Test getting non-existent order."""
        manager = OrderManager()

        retrieved = manager.get_order("ORD-999")

        assert retrieved is None

    def test_get_orders_by_symbol(self):
        """Test filtering orders by symbol."""
        manager = OrderManager()

        manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.create_market_order("GOOGL", OrderSide.BUY, 50)
        manager.create_market_order("AAPL", OrderSide.SELL, 75)

        orders = manager.get_orders(symbol="AAPL")

        assert len(orders) == 2
        assert all(o.symbol == "AAPL" for o in orders)

    def test_get_orders_by_status(self):
        """Test filtering orders by status."""
        manager = OrderManager()

        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        order2 = manager.create_market_order("GOOGL", OrderSide.BUY, 50)
        manager.submit_order(order1.order_id)

        orders = manager.get_orders(status=OrderStatus.SUBMITTED)

        assert len(orders) == 1
        assert orders[0].order_id == order1.order_id

    def test_get_orders_by_side(self):
        """Test filtering orders by side."""
        manager = OrderManager()

        manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.create_market_order("GOOGL", OrderSide.SELL, 50)

        buy_orders = manager.get_orders(side=OrderSide.BUY)

        assert len(buy_orders) == 1
        assert buy_orders[0].side == OrderSide.BUY

    def test_get_orders_by_strategy(self):
        """Test filtering orders by strategy."""
        manager = OrderManager()

        manager.create_market_order("AAPL", OrderSide.BUY, 100, strategy="momentum")
        manager.create_market_order("GOOGL", OrderSide.BUY, 50, strategy="mean_reversion")

        orders = manager.get_orders(strategy="momentum")

        assert len(orders) == 1
        assert orders[0].strategy == "momentum"

    def test_get_active_orders(self):
        """Test getting active orders."""
        manager = OrderManager()

        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        order2 = manager.create_market_order("GOOGL", OrderSide.BUY, 50)
        manager.cancel_order(order1.order_id)

        active = manager.get_active_orders()

        assert len(active) == 1
        assert active[0].order_id == order2.order_id

    def test_get_active_orders_by_symbol(self):
        """Test getting active orders for symbol."""
        manager = OrderManager()

        manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.create_market_order("GOOGL", OrderSide.BUY, 50)

        active = manager.get_active_orders("AAPL")

        assert len(active) == 1
        assert active[0].symbol == "AAPL"

    def test_get_filled_orders(self):
        """Test getting filled orders."""
        manager = OrderManager()

        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        order2 = manager.create_market_order("GOOGL", OrderSide.BUY, 50)

        manager.submit_order(order1.order_id)
        manager.fill_order(order1.order_id, 100, 150.00)

        filled = manager.get_filled_orders()

        assert len(filled) == 1
        assert filled[0].order_id == order1.order_id

    def test_get_fills(self):
        """Test getting fills."""
        manager = OrderManager()

        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        order2 = manager.create_market_order("GOOGL", OrderSide.BUY, 50)

        manager.submit_order(order1.order_id)
        manager.submit_order(order2.order_id)

        manager.fill_order(order1.order_id, 100, 150.00)
        manager.fill_order(order2.order_id, 50, 2800.00)

        fills = manager.get_fills()
        assert len(fills) == 2

        aapl_fills = manager.get_fills(symbol="AAPL")
        assert len(aapl_fills) == 1

        order_fills = manager.get_fills(order_id=order1.order_id)
        assert len(order_fills) == 1

    def test_get_fills_since(self):
        """Test getting fills since timestamp."""
        manager = OrderManager()

        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        before = datetime.now()
        manager.fill_order(order.order_id, 100, 150.00)

        fills = manager.get_fills(since=before)

        assert len(fills) == 1


class TestOrderManagerStatistics:
    """Test order statistics."""

    def test_get_statistics(self):
        """Test getting order statistics."""
        manager = OrderManager()

        # Create and process orders
        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        order2 = manager.create_market_order("GOOGL", OrderSide.BUY, 50)
        order3 = manager.create_market_order("MSFT", OrderSide.SELL, 75)

        manager.submit_order(order1.order_id)
        manager.submit_order(order2.order_id)

        manager.fill_order(order1.order_id, 100, 150.00, commission=1.50)
        manager.cancel_order(order2.order_id)

        stats = manager.get_statistics()

        assert stats["total_orders"] == 3
        assert stats["active_orders"] == 1  # order3 pending
        assert stats["filled_orders"] == 1
        assert stats["cancelled_orders"] == 1
        assert stats["total_fills"] == 1
        assert stats["total_volume"] == 100
        assert stats["total_value"] == 15000.00
        assert stats["total_commission"] == 1.50

    def test_get_statistics_fill_rate(self):
        """Test fill rate calculation."""
        manager = OrderManager()

        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        order2 = manager.create_market_order("GOOGL", OrderSide.BUY, 50)

        manager.submit_order(order1.order_id)
        manager.submit_order(order2.order_id)

        manager.fill_order(order1.order_id, 100, 150.00)
        manager.cancel_order(order2.order_id)

        stats = manager.get_statistics()

        # 1 filled / 2 completed = 50%
        assert stats["fill_rate"] == 50.0

    def test_get_position_summary(self):
        """Test position summary calculation."""
        manager = OrderManager()

        # Buy 100 @ 150
        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order1.order_id)
        manager.fill_order(order1.order_id, 100, 150.00)

        # Sell 50 @ 155
        order2 = manager.create_market_order("AAPL", OrderSide.SELL, 50)
        manager.submit_order(order2.order_id)
        manager.fill_order(order2.order_id, 50, 155.00)

        summary = manager.get_position_summary("AAPL")

        assert summary["symbol"] == "AAPL"
        assert summary["net_quantity"] == 50  # 100 - 50
        assert summary["buy_quantity"] == 100
        assert summary["sell_quantity"] == 50
        assert summary["buy_value"] == 15000.00
        assert summary["sell_value"] == 7750.00
        assert summary["avg_buy_price"] == 150.00
        assert summary["avg_sell_price"] == 155.00

    def test_get_position_summary_flat(self):
        """Test realized P&L when position is flat."""
        manager = OrderManager()

        # Buy 100 @ 150
        order1 = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order1.order_id)
        manager.fill_order(order1.order_id, 100, 150.00)

        # Sell 100 @ 155
        order2 = manager.create_market_order("AAPL", OrderSide.SELL, 100)
        manager.submit_order(order2.order_id)
        manager.fill_order(order2.order_id, 100, 155.00)

        summary = manager.get_position_summary("AAPL")

        assert summary["net_quantity"] == 0
        assert summary["realized_pnl"] == 500.00  # 15500 - 15000


class TestOrderManagerExpiration:
    """Test order expiration handling."""

    def test_check_expirations(self):
        """Test checking order expirations."""
        manager = OrderManager()

        order = manager.create_limit_order("AAPL", OrderSide.BUY, 100, 150.00)
        order.expire_at = datetime.now() - timedelta(minutes=1)
        manager.submit_order(order.order_id)

        expired = manager.check_expirations()

        assert len(expired) == 1
        assert expired[0] == order.order_id
        assert order.status == OrderStatus.EXPIRED

    def test_expire_day_orders(self):
        """Test expiring day orders."""
        manager = OrderManager()

        order1 = manager.create_limit_order(
            "AAPL", OrderSide.BUY, 100, 150.00,
            time_in_force=TimeInForce.DAY
        )
        order2 = manager.create_limit_order(
            "GOOGL", OrderSide.BUY, 50, 2800.00,
            time_in_force=TimeInForce.GTC
        )

        manager.submit_order(order1.order_id)
        manager.submit_order(order2.order_id)

        expired = manager.expire_day_orders()

        assert len(expired) == 1
        assert order1.status == OrderStatus.EXPIRED
        assert order2.status == OrderStatus.SUBMITTED


class TestOrderManagerCallbacks:
    """Test callback system."""

    def test_on_order_created_callback(self):
        """Test order creation callback."""
        manager = OrderManager()
        callback = Mock()

        manager.register_callback("on_order_created", callback)
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        callback.assert_called_once_with(order)

    def test_on_order_submitted_callback(self):
        """Test order submission callback."""
        manager = OrderManager()
        callback = Mock()

        manager.register_callback("on_order_submitted", callback)
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)

        callback.assert_called_once_with(order)

    def test_on_fill_callback(self):
        """Test fill callback."""
        manager = OrderManager()
        callback = Mock()

        manager.register_callback("on_fill", callback)
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)
        manager.fill_order(order.order_id, 100, 150.00)

        assert callback.call_count == 1
        fill = callback.call_args[0][0]
        assert fill.quantity == 100

    def test_on_order_filled_callback(self):
        """Test order filled callback."""
        manager = OrderManager()
        callback = Mock()

        manager.register_callback("on_order_filled", callback)
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)
        manager.fill_order(order.order_id, 100, 150.00)

        callback.assert_called_once_with(order)

    def test_on_order_cancelled_callback(self):
        """Test order cancellation callback."""
        manager = OrderManager()
        callback = Mock()

        manager.register_callback("on_order_cancelled", callback)
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.cancel_order(order.order_id)

        callback.assert_called_once_with(order)

    def test_on_order_rejected_callback(self):
        """Test order rejection callback."""
        manager = OrderManager()
        callback = Mock()

        manager.register_callback("on_order_rejected", callback)
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)
        manager.reject_order(order.order_id, "Insufficient funds")

        callback.assert_called_once_with(order)

    def test_callback_exception_handling(self):
        """Test that callback exceptions don't break flow."""
        manager = OrderManager()

        def bad_callback(order):
            raise ValueError("Callback error")

        manager.register_callback("on_order_created", bad_callback)

        # Should not raise
        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        assert order is not None

    def test_multiple_callbacks(self):
        """Test multiple callbacks for same event."""
        manager = OrderManager()
        callback1 = Mock()
        callback2 = Mock()

        manager.register_callback("on_order_created", callback1)
        manager.register_callback("on_order_created", callback2)

        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)

        callback1.assert_called_once_with(order)
        callback2.assert_called_once_with(order)


class TestOrderManagerUtility:
    """Test utility methods."""

    def test_reset(self):
        """Test resetting manager state."""
        manager = OrderManager()

        manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.create_market_order("GOOGL", OrderSide.BUY, 50)

        manager.reset()

        assert len(manager.get_active_orders()) == 0
        assert manager.get_statistics()["total_orders"] == 0

    def test_summary(self):
        """Test getting manager summary."""
        manager = OrderManager()

        order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        manager.submit_order(order.order_id)
        manager.fill_order(order.order_id, 100, 150.00)

        summary = manager.summary()

        assert "total_orders" in summary
        assert "order_book" in summary
        assert summary["total_orders"] == 1
        assert summary["filled_orders"] == 1


class TestOrderManagerThreadSafety:
    """Test thread safety."""

    def test_concurrent_order_creation(self):
        """Test concurrent order creation generates unique IDs."""
        import threading

        manager = OrderManager()
        orders = []
        lock = threading.Lock()

        def create_orders():
            for _ in range(10):
                order = manager.create_market_order("AAPL", OrderSide.BUY, 100)
                with lock:
                    orders.append(order.order_id)

        threads = [threading.Thread(target=create_orders) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # All IDs should be unique
        assert len(orders) == 50
        assert len(set(orders)) == 50


class TestOrderManagerIntegration:
    """Integration tests."""

    def test_full_order_lifecycle(self):
        """Test complete order lifecycle."""
        manager = OrderManager()

        # Create
        order = manager.create_limit_order(
            "AAPL", OrderSide.BUY, 100, 150.00,
            strategy="momentum"
        )
        assert order.status == OrderStatus.PENDING

        # Submit
        manager.submit_order(order.order_id)
        assert order.status == OrderStatus.SUBMITTED

        # Acknowledge
        manager.acknowledge_order(order.order_id)
        assert order.status == OrderStatus.ACKNOWLEDGED

        # Partial fill
        manager.fill_order(order.order_id, 50, 149.75)
        assert order.status == OrderStatus.PARTIAL_FILL
        assert order.filled_quantity == 50

        # Complete fill
        manager.fill_order(order.order_id, 50, 149.80)
        assert order.status == OrderStatus.FILLED
        assert order.filled_quantity == 100

        # Verify average price
        # (50 * 149.75 + 50 * 149.80) / 100 = 149.775
        assert order.avg_fill_price == pytest.approx(149.775)

    def test_bracket_order_flow(self):
        """Test bracket order trading flow."""
        manager = OrderManager()

        # Create bracket
        orders = manager.create_bracket_order(
            "AAPL", OrderSide.BUY, 100,
            entry_price=150.00,
            take_profit=165.00,
            stop_loss=140.00
        )

        entry, tp, sl = orders

        # Submit and fill entry
        manager.submit_order(entry.order_id)
        manager.fill_order(entry.order_id, 100, 150.00)

        assert entry.status == OrderStatus.FILLED

        # Now submit exit orders
        manager.submit_order(tp.order_id)
        manager.submit_order(sl.order_id)

        # Price hits take profit
        manager.fill_order(tp.order_id, 100, 165.00)

        assert tp.status == OrderStatus.FILLED

        # Cancel stop loss (position closed)
        manager.cancel_order(sl.order_id)
        assert sl.status == OrderStatus.CANCELLED

    def test_cancel_replace_workflow(self):
        """Test cancel/replace order workflow."""
        manager = OrderManager()

        # Create original order
        order = manager.create_limit_order("AAPL", OrderSide.BUY, 100, 150.00)
        manager.submit_order(order.order_id)

        # Modify price (simulating cancel/replace)
        manager.modify_order(order.order_id, limit_price=148.00)

        assert order.limit_price == 148.00

    def test_multiple_symbols_tracking(self):
        """Test tracking orders across multiple symbols."""
        manager = OrderManager()

        # Create orders for multiple symbols
        aapl = manager.create_market_order("AAPL", OrderSide.BUY, 100)
        googl = manager.create_market_order("GOOGL", OrderSide.BUY, 10)
        msft = manager.create_market_order("MSFT", OrderSide.BUY, 50)

        # Submit and fill
        for order in [aapl, googl, msft]:
            manager.submit_order(order.order_id)

        manager.fill_order(aapl.order_id, 100, 150.00)
        manager.fill_order(googl.order_id, 10, 2800.00)
        manager.fill_order(msft.order_id, 50, 380.00)

        # Check position summaries
        aapl_pos = manager.get_position_summary("AAPL")
        googl_pos = manager.get_position_summary("GOOGL")
        msft_pos = manager.get_position_summary("MSFT")

        assert aapl_pos["net_quantity"] == 100
        assert googl_pos["net_quantity"] == 10
        assert msft_pos["net_quantity"] == 50

        # Check statistics
        stats = manager.get_statistics()
        assert stats["total_orders"] == 3
        assert stats["filled_orders"] == 3
        assert stats["total_value"] == 100 * 150 + 10 * 2800 + 50 * 380
