"""Tests for Phase 4B: ConditionalTracker + conditional order creation."""

from __future__ import annotations

import time
from unittest.mock import MagicMock

from src.ib_live.conditional_tracker import ConditionalTracker, PendingConditional


def _make_pending(
    symbol: str = "AAPL",
    order_id: int = 100,
    ttl_seconds: int = 1800,
) -> PendingConditional:
    """Create a PendingConditional for testing."""
    now = time.time()
    return PendingConditional(
        symbol=symbol,
        order_id=order_id,
        trigger_price=150.0,
        entry_price=150.0,
        direction="long",
        shares=10.0,
        stop_loss=145.0,
        target=160.0,
        signal={"score": 55, "direction": "long", "entry_price": 150.0},
        placed_at=now,
        expires_at=now + ttl_seconds,
        portfolio_name="SMART",
    )


class TestConditionalTracker:
    """Test ConditionalTracker lifecycle management."""

    def test_place_tracks_pending(self):
        """Placed conditional is tracked in pending dict."""
        om = MagicMock()
        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)

        cond = _make_pending("AAPL", order_id=100)
        result = tracker.place(cond)

        assert result is True
        assert tracker.count == 1
        assert "AAPL" in tracker.get_symbols()

    def test_max_pending_enforced(self):
        """can_place() returns False when at limit."""
        om = MagicMock()
        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=2)

        tracker.place(_make_pending("AAPL", order_id=100))
        tracker.place(_make_pending("TSLA", order_id=101))

        assert tracker.can_place() is False

        # Trying to place a third should fail
        result = tracker.place(_make_pending("MSFT", order_id=102))
        assert result is False
        assert tracker.count == 2

    def test_duplicate_symbol_rejected(self):
        """Cannot place conditional for same symbol twice."""
        om = MagicMock()
        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)

        tracker.place(_make_pending("AAPL", order_id=100))
        result = tracker.place(_make_pending("AAPL", order_id=101))

        assert result is False
        assert tracker.count == 1

    def test_expired_orders_cancelled(self):
        """check_and_process cancels orders past TTL."""
        om = MagicMock()
        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)

        # Place an already-expired conditional
        cond = _make_pending("AAPL", order_id=100, ttl_seconds=-1)
        tracker.pending["AAPL"] = cond  # Bypass place() to set expired

        filled = tracker.check_and_process()

        assert filled == []
        assert tracker.count == 0
        om.cancel_order.assert_called_once_with(100)

    def test_filled_orders_returned(self):
        """check_and_process returns filled conditionals."""
        om = MagicMock()
        # Mock get_order_status to return Filled
        order_info = MagicMock()
        order_info.status = "Filled"
        om.get_order_status.return_value = order_info

        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)
        tracker.place(_make_pending("AAPL", order_id=100))

        filled = tracker.check_and_process()

        assert len(filled) == 1
        assert filled[0].symbol == "AAPL"
        assert tracker.count == 0  # Removed from pending

    def test_pending_orders_stay(self):
        """check_and_process keeps pending (non-expired, non-filled) orders."""
        om = MagicMock()
        order_info = MagicMock()
        order_info.status = "PreSubmitted"
        om.get_order_status.return_value = order_info

        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)
        tracker.place(_make_pending("AAPL", order_id=100))

        filled = tracker.check_and_process()

        assert filled == []
        assert tracker.count == 1  # Still tracked

    def test_cancelled_orders_removed(self):
        """Orders cancelled by IB are cleaned up."""
        om = MagicMock()
        order_info = MagicMock()
        order_info.status = "Cancelled"
        om.get_order_status.return_value = order_info

        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)
        tracker.place(_make_pending("AAPL", order_id=100))

        filled = tracker.check_and_process()

        assert filled == []
        assert tracker.count == 0  # Removed

    def test_disappeared_order_removed(self):
        """Order not found in IB (get_order_status returns None) is cleaned up."""
        om = MagicMock()
        om.get_order_status.return_value = None

        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)
        tracker.place(_make_pending("AAPL", order_id=100))

        filled = tracker.check_and_process()

        assert filled == []
        assert tracker.count == 0

    def test_cancel_all_clears_pending(self):
        """cancel_all removes all pending and cancels IB orders."""
        om = MagicMock()
        tracker = ConditionalTracker(order_manager=om, ttl_minutes=30, max_pending=5)

        tracker.place(_make_pending("AAPL", order_id=100))
        tracker.place(_make_pending("TSLA", order_id=101))

        count = tracker.cancel_all()

        assert count == 2
        assert tracker.count == 0
        assert om.cancel_order.call_count == 2


class TestConditionalOrderCreation:
    """Test OrderManager.create_conditional_order()."""

    def test_create_conditional_order_places_with_condition(self):
        """create_conditional_order attaches PriceCondition to parent order."""
        from src.ibkr.orders import OrderManager, OrderRequest, OrderType, TimeInForce

        om = OrderManager.__new__(OrderManager)
        om.ib = MagicMock()
        om.ib.isConnected.return_value = True
        om.active_orders = {}

        # Mock placeOrder to return a trade with orderId
        mock_trade = MagicMock()
        mock_trade.order.orderId = 42
        om.ib.placeOrder.return_value = mock_trade

        contract = MagicMock()
        contract.conId = 12345
        contract.symbol = "AAPL"

        req = OrderRequest(
            contract=contract,
            action="BUY",
            quantity=10,
            order_type=OrderType.LIMIT,
            limit_price=150.0,
            stop_loss=145.0,
            take_profit=160.0,
            time_in_force=TimeInForce.GTC,
            price_condition=148.0,
            symbol="AAPL",
        )

        result = om.create_conditional_order(req)

        assert result == 42
        # Parent + bracket children placed
        assert om.ib.placeOrder.call_count >= 1

    def test_create_conditional_order_no_condition_returns_none(self):
        """create_conditional_order returns None if price_condition not set."""
        from src.ibkr.orders import OrderManager, OrderRequest, OrderType

        om = OrderManager.__new__(OrderManager)
        om.ib = MagicMock()
        om.ib.isConnected.return_value = True

        contract = MagicMock()
        req = OrderRequest(
            contract=contract,
            action="BUY",
            quantity=10,
            order_type=OrderType.LIMIT,
            limit_price=150.0,
        )

        result = om.create_conditional_order(req)
        assert result is None

    def test_create_conditional_order_not_connected(self):
        """create_conditional_order returns None when not connected."""
        from src.ibkr.orders import OrderManager, OrderRequest, OrderType

        om = OrderManager.__new__(OrderManager)
        om.ib = None

        contract = MagicMock()
        req = OrderRequest(
            contract=contract,
            action="BUY",
            quantity=10,
            order_type=OrderType.LIMIT,
            limit_price=150.0,
            price_condition=148.0,
        )

        result = om.create_conditional_order(req)
        assert result is None


class TestPriceTooFar:
    """Test _price_too_far() helper function."""

    def test_price_far_returns_true(self):
        """Returns True when current price > trigger_pct% from entry."""
        from src.ib_live.scanner import _price_too_far

        signal = {"symbol": "AAPL", "entry_price": 150.0}
        # Price is 1% above entry (> 0.3% trigger)
        get_price = lambda sym: 151.5  # noqa: ARG005, E731

        assert _price_too_far(signal, trigger_pct=0.3, get_price_fn=get_price) is True

    def test_price_close_returns_false(self):
        """Returns False when current price is within trigger_pct%."""
        from src.ib_live.scanner import _price_too_far

        signal = {"symbol": "AAPL", "entry_price": 150.0}
        # Price is 0.1% above entry (< 0.3% trigger)
        get_price = lambda sym: 150.15  # noqa: ARG005, E731

        assert _price_too_far(signal, trigger_pct=0.3, get_price_fn=get_price) is False

    def test_no_price_fn_returns_false(self):
        """Returns False when no price function available."""
        from src.ib_live.scanner import _price_too_far

        signal = {"symbol": "AAPL", "entry_price": 150.0}
        assert _price_too_far(signal, trigger_pct=0.3) is False

    def test_no_entry_price_returns_false(self):
        """Returns False when signal has no entry_price."""
        from src.ib_live.scanner import _price_too_far

        signal = {"symbol": "AAPL"}
        get_price = lambda sym: 150.0  # noqa: ARG005, E731

        assert _price_too_far(signal, trigger_pct=0.3, get_price_fn=get_price) is False
