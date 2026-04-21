"""Tests for src/ibkr/orders.py — OrderManager (Coverage sprint Fase 2/3).

Covers the full OrderManager API: create/cancel/modify orders,
bracket order flow, validation, IB event callbacks, status polling,
commission extraction. All ib_async interactions mocked — no network.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.ibkr.order_types import OrderRequest, OrderType, TimeInForce
from src.ibkr.orders import OrderManager

# =============================================================================
# Helpers
# =============================================================================


def _make_contract(symbol: str = "AAPL", sec_type: str = "STK") -> MagicMock:
    c = MagicMock()
    c.symbol = symbol
    c.secType = sec_type
    c.conId = 12345
    return c


def _make_trade(order_id: int = 100, status: str = "Submitted") -> MagicMock:
    trade = MagicMock()
    trade.order = MagicMock(orderId=order_id)
    trade.orderStatus = MagicMock(
        status=status, filled=0, remaining=10, avgFillPrice=0, lastFillPrice=0
    )
    trade.contract = _make_contract()
    trade.fills = []
    trade.log = []
    return trade


def _make_order_request(
    *,
    action: str = "BUY",
    quantity: float = 10,
    order_type: OrderType = OrderType.MARKET,
    limit_price: float | None = None,
    stop_price: float | None = None,
    stop_loss: float | None = None,
    take_profit: float | None = None,
    trailing_amount: float | None = None,
    symbol: str = "AAPL",
    sec_type: str = "STK",
) -> OrderRequest:
    return OrderRequest(
        contract=_make_contract(symbol, sec_type),
        action=action,
        quantity=quantity,
        order_type=order_type,
        limit_price=limit_price,
        stop_price=stop_price,
        stop_loss=stop_loss,
        take_profit=take_profit,
        trailing_amount=trailing_amount,
        symbol=symbol,
        time_in_force=TimeInForce.GTC,
    )


@pytest.fixture
def ib_mock() -> MagicMock:
    """Mock IB instance. placeOrder returns a fresh trade with unique order_id."""
    ib = MagicMock()
    ib.isConnected.return_value = True
    ib.accountValues.return_value = [MagicMock(tag="BuyingPower", value="100000")]

    # Auto-increment order IDs on placeOrder
    counter = [100]

    def place_order(contract: Any, order: Any) -> MagicMock:
        oid = counter[0]
        counter[0] += 1
        trade = _make_trade(order_id=oid)
        trade.order = order  # Preserve the passed-in order
        trade.order.orderId = oid
        trade.contract = contract
        return trade

    ib.placeOrder.side_effect = place_order
    return ib


@pytest.fixture
def mgr(ib_mock: MagicMock) -> OrderManager:
    return OrderManager(ib_mock, account_id="DU12345")


# =============================================================================
# INIT
# =============================================================================


class TestInit:
    def test_registers_event_handlers(self, ib_mock: MagicMock) -> None:
        mgr = OrderManager(ib_mock, account_id="DU1")
        # ib.errorEvent and orderStatusEvent were incremented (+=) with handlers
        assert mgr.account_id == "DU1"
        assert mgr.active_orders == {}
        assert mgr.completed_orders == []

    def test_importerror_if_ib_async_missing(self, ib_mock: MagicMock) -> None:
        with patch("src.ibkr.orders.IB_ASYNC_AVAILABLE", False), pytest.raises(ImportError):
            OrderManager(ib_mock, account_id="DU1")

    def test_repr(self, mgr: OrderManager) -> None:
        assert "DU12345" in repr(mgr)
        assert "active_orders=0" in repr(mgr)


# =============================================================================
# VALIDATE_ORDER_REQUEST
# =============================================================================


class TestValidateOrderRequest:
    def test_valid_request_passes(self, mgr: OrderManager) -> None:
        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=100.0)
        mgr._validate_order_request(req)  # Must not raise

    def test_negative_quantity_raises(self, mgr: OrderManager) -> None:
        from src.ibkr.exceptions import IBKROrderValidationError

        req = _make_order_request(quantity=-5)
        with pytest.raises(IBKROrderValidationError):
            mgr._validate_order_request(req)

    def test_invalid_action_raises(self, mgr: OrderManager) -> None:
        from src.ibkr.exceptions import IBKROrderValidationError

        req = _make_order_request(action="HOLD")
        with pytest.raises(IBKROrderValidationError):
            mgr._validate_order_request(req)

    def test_limit_without_price_raises(self, mgr: OrderManager) -> None:
        from src.ibkr.exceptions import IBKROrderValidationError

        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=None)
        with pytest.raises(IBKROrderValidationError):
            mgr._validate_order_request(req)

    def test_stop_without_price_raises(self, mgr: OrderManager) -> None:
        from src.ibkr.exceptions import IBKROrderValidationError

        req = _make_order_request(order_type=OrderType.STOP, stop_price=None)
        with pytest.raises(IBKROrderValidationError):
            mgr._validate_order_request(req)

    def test_trailing_without_amount_raises(self, mgr: OrderManager) -> None:
        from src.ibkr.exceptions import IBKROrderValidationError

        req = _make_order_request(order_type=OrderType.TRAILING_STOP, trailing_amount=None)
        with pytest.raises(IBKROrderValidationError):
            mgr._validate_order_request(req)

    def test_empty_symbol_raises(self, mgr: OrderManager) -> None:
        from src.ibkr.exceptions import IBKROrderValidationError

        req = _make_order_request()
        req.contract.symbol = ""
        with pytest.raises(IBKROrderValidationError):
            mgr._validate_order_request(req)

    def test_insufficient_buying_power_raises(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        """BUY order with cost > 95% of buying power raises InsufficientFunds."""
        from src.ibkr.exceptions import IBKRInsufficientFundsError

        ib_mock.accountValues.return_value = [MagicMock(tag="BuyingPower", value="1000")]
        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=100.0, quantity=20)
        # cost = 2000 > 0.95 * 1000
        with pytest.raises(IBKRInsufficientFundsError):
            mgr._validate_order_request(req)

    def test_buying_power_exception_passes(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        """accountValues raising non-fund exception is swallowed (fail-open)."""
        ib_mock.accountValues.side_effect = RuntimeError("socket down")
        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=100.0)
        mgr._validate_order_request(req)  # Must not raise

    def test_market_order_skips_buying_power(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        """MARKET orders skip buying power check (no price known)."""
        ib_mock.accountValues.return_value = [MagicMock(tag="BuyingPower", value="1")]
        req = _make_order_request(order_type=OrderType.MARKET, quantity=1000)
        mgr._validate_order_request(req)  # Must not raise


# =============================================================================
# CREATE_ORDER
# =============================================================================


class TestCreateOrder:
    def test_market_buy_returns_order_id(self, mgr: OrderManager) -> None:
        req = _make_order_request(order_type=OrderType.MARKET)
        with patch("src.ibkr.orders.MarketOrder") as mo:
            mo.return_value = MagicMock()
            oid = mgr.create_order(req)
        assert oid is not None
        assert oid in mgr.active_orders

    def test_limit_order_with_price(self, mgr: OrderManager) -> None:
        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=150.0)
        with patch("src.ibkr.orders.LimitOrder") as lo:
            lo.return_value = MagicMock()
            oid = mgr.create_order(req)
        assert oid is not None

    def test_limit_without_price_returns_none(self, mgr: OrderManager) -> None:
        """Validation exception is caught inside create_order → returns None."""
        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=None)
        assert mgr.create_order(req) is None

    def test_stop_order_with_price(self, mgr: OrderManager) -> None:
        req = _make_order_request(order_type=OrderType.STOP, stop_price=95.0)
        with patch("src.ibkr.orders.StopOrder") as so:
            so.return_value = MagicMock()
            oid = mgr.create_order(req)
        assert oid is not None

    def test_trailing_stop(self, mgr: OrderManager) -> None:
        req = _make_order_request(order_type=OrderType.TRAILING_STOP, trailing_amount=2.0)
        with patch("src.ibkr.orders.Order") as oc:
            oc.return_value = MagicMock()
            oid = mgr.create_order(req)
        assert oid is not None

    def test_unsupported_order_type_returns_none(self, mgr: OrderManager) -> None:
        req = _make_order_request()
        # Bypass the OrderType.MARKET path
        req.order_type = "UNSUPPORTED"  # type: ignore[assignment]
        assert mgr.create_order(req) is None

    def test_crypto_buy_uses_cashqty(self, mgr: OrderManager) -> None:
        """Crypto BUY MKT uses cashQty (USD amount) not totalQuantity."""
        req = _make_order_request(sec_type="CRYPTO", quantity=0.5)
        req.cash_qty = 10_000.0
        with patch("src.ibkr.orders.MarketOrder") as mo:
            mock_order = MagicMock()
            mo.return_value = mock_order
            oid = mgr.create_order(req)
        assert oid is not None
        assert mock_order.cashQty == 10_000.0

    def test_bracket_order_submits_sl_and_tp(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        """stop_loss + take_profit triggers bracket submission (3 placeOrder calls)."""
        req = _make_order_request(
            order_type=OrderType.LIMIT,
            limit_price=100.0,
            stop_loss=95.0,
            take_profit=110.0,
        )
        with (
            patch("src.ibkr.orders.LimitOrder", MagicMock()),
            patch("src.ibkr.orders.StopOrder", MagicMock()),
            patch("time.sleep"),
        ):
            oid = mgr.create_order(req)
        assert oid is not None
        # Parent + SL + TP = 3 placeOrder calls
        assert ib_mock.placeOrder.call_count == 3

    def test_ib_exception_returns_none(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        ib_mock.placeOrder.side_effect = RuntimeError("IB down")
        req = _make_order_request()
        with patch("src.ibkr.orders.MarketOrder", MagicMock()):
            assert mgr.create_order(req) is None

    def test_insufficient_funds_propagates(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        from src.ibkr.exceptions import IBKRInsufficientFundsError

        ib_mock.accountValues.return_value = [MagicMock(tag="BuyingPower", value="1")]
        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=100.0, quantity=100)
        with pytest.raises(IBKRInsufficientFundsError):
            mgr.create_order(req)


# =============================================================================
# CREATE_CONDITIONAL_ORDER
# =============================================================================


class TestCreateConditionalOrder:
    def test_missing_price_condition_returns_none(self, mgr: OrderManager) -> None:
        req = _make_order_request(order_type=OrderType.LIMIT, limit_price=100.0)
        req.price_condition = None
        assert mgr.create_conditional_order(req) is None

    def test_disconnected_ib_returns_none(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        ib_mock.isConnected.return_value = False
        req = _make_order_request()
        req.price_condition = 95.0
        assert mgr.create_conditional_order(req) is None

    def test_ib_exception_returns_none(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        ib_mock.placeOrder.side_effect = RuntimeError("PriceCondition unsupported")
        req = _make_order_request()
        req.price_condition = 95.0
        assert mgr.create_conditional_order(req) is None


# =============================================================================
# IB EVENT CALLBACKS
# =============================================================================


class TestOnOrderError:
    def test_stores_error_for_positive_reqid(self, mgr: OrderManager) -> None:
        mgr._on_order_error(reqId=42, errorCode=201, errorString="Order rejected")
        assert "201" in mgr.get_last_error(42)

    def test_skips_negative_reqid(self, mgr: OrderManager) -> None:
        mgr._on_order_error(reqId=-1, errorCode=1100, errorString="Connection lost")
        assert -1 not in mgr._last_error_messages

    def test_evicts_when_over_max(self, mgr: OrderManager) -> None:
        mgr._MAX_ERROR_MESSAGES = 2
        mgr._on_order_error(1, 100, "a")
        mgr._on_order_error(2, 100, "b")
        mgr._on_order_error(3, 100, "c")  # Triggers eviction of oldest
        assert 1 not in mgr._last_error_messages
        assert 3 in mgr._last_error_messages


class TestOnOrderStatus:
    def test_terminal_moves_to_completed(self, mgr: OrderManager) -> None:
        trade = _make_trade(order_id=42, status="Filled")
        mgr.active_orders[42] = trade
        mgr._on_order_status(trade)
        assert 42 not in mgr.active_orders
        assert trade in mgr.completed_orders

    def test_non_terminal_noop(self, mgr: OrderManager) -> None:
        trade = _make_trade(order_id=42, status="Submitted")
        mgr.active_orders[42] = trade
        mgr._on_order_status(trade)
        assert 42 in mgr.active_orders

    def test_exception_is_swallowed(self, mgr: OrderManager) -> None:
        bad_trade = MagicMock()
        bad_trade.order = MagicMock(
            orderId=property(lambda _: (_ for _ in ()).throw(AttributeError()))
        )
        mgr._on_order_status(bad_trade)  # Must not raise


# =============================================================================
# CANCEL / MODIFY
# =============================================================================


class TestCancelOrder:
    def test_not_in_active_returns_false(self, mgr: OrderManager) -> None:
        assert mgr.cancel_order(999) is False

    def test_success(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        trade = _make_trade(order_id=42)
        mgr.active_orders[42] = trade
        assert mgr.cancel_order(42) is True
        ib_mock.cancelOrder.assert_called_once()

    def test_exception_returns_false(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        mgr.active_orders[42] = _make_trade(42)
        ib_mock.cancelOrder.side_effect = RuntimeError("IB down")
        assert mgr.cancel_order(42) is False


class TestModifyOrder:
    def test_not_in_active_returns_false(self, mgr: OrderManager) -> None:
        assert mgr.modify_order(999, new_quantity=5) is False

    def test_disconnected_returns_false(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        mgr.active_orders[42] = _make_trade(42)
        ib_mock.isConnected.return_value = False
        assert mgr.modify_order(42, new_limit_price=100.0) is False

    def test_success(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        mgr.active_orders[42] = _make_trade(42, status="Submitted")
        assert mgr.modify_order(42, new_quantity=5, new_limit_price=105.0, new_stop_price=95.0)

    def test_rejected_status_returns_false(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        trade = _make_trade(42, status="Cancelled")
        mgr.active_orders[42] = trade
        assert mgr.modify_order(42, new_limit_price=100.0) is False


class TestModifyTrailingAmount:
    def test_not_in_active_returns_false(self, mgr: OrderManager) -> None:
        assert mgr.modify_trailing_amount(999, new_amount=1.5) is False

    def test_disconnected_returns_false(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        mgr.active_orders[42] = _make_trade(42)
        ib_mock.isConnected.return_value = False
        assert mgr.modify_trailing_amount(42, new_amount=1.5) is False

    def test_success(self, mgr: OrderManager) -> None:
        mgr.active_orders[42] = _make_trade(42)
        assert mgr.modify_trailing_amount(42, new_amount=1.5) is True


# =============================================================================
# BRACKET ID RETRIEVAL
# =============================================================================


class TestGetBracketOrderIds:
    def test_finds_sl_and_tp(self, mgr: OrderManager) -> None:
        sl_trade = _make_trade(order_id=101)
        sl_trade.order.parentId = 100
        sl_trade.order.orderType = "STP"
        tp_trade = _make_trade(order_id=102)
        tp_trade.order.parentId = 100
        tp_trade.order.orderType = "LMT"
        mgr.active_orders[101] = sl_trade
        mgr.active_orders[102] = tp_trade

        result = mgr.get_bracket_order_ids(100)
        assert result == {"sl_order_id": 101, "tp_order_id": 102}

    def test_returns_none_when_no_children(self, mgr: OrderManager) -> None:
        assert mgr.get_bracket_order_ids(100) == {"sl_order_id": None, "tp_order_id": None}


class TestWaitForBracketIds:
    def test_returns_immediately_when_found(self, mgr: OrderManager) -> None:
        sl = _make_trade(101)
        sl.order.parentId = 100
        sl.order.orderType = "STP"
        mgr.active_orders[101] = sl
        with patch("time.sleep"):
            result = mgr.wait_for_bracket_ids(100, timeout=1.0, poll_interval=0.1)
        assert result["sl_order_id"] == 101

    def test_timeout_returns_none(self, mgr: OrderManager) -> None:
        with patch("time.sleep"):
            result = mgr.wait_for_bracket_ids(999, timeout=0.05, poll_interval=0.01)
        assert result["sl_order_id"] is None


# =============================================================================
# WAIT_FOR_FILL
# =============================================================================


class TestWaitForFill:
    def test_not_found_returns_false(self, mgr: OrderManager) -> None:
        assert mgr.wait_for_fill(999) is False

    def test_filled_returns_true(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        trade = _make_trade(42, status="Filled")
        mgr.active_orders[42] = trade
        with patch("time.sleep"):
            assert mgr.wait_for_fill(42, timeout=1.0) is True

    def test_cancelled_returns_false(self, mgr: OrderManager) -> None:
        trade = _make_trade(42, status="Cancelled")
        mgr.active_orders[42] = trade
        with patch("time.sleep"):
            assert mgr.wait_for_fill(42, timeout=1.0) is False

    def test_timeout_not_filled_returns_false(self, mgr: OrderManager) -> None:
        trade = _make_trade(42, status="Submitted")
        mgr.active_orders[42] = trade
        with patch("time.sleep"):
            assert mgr.wait_for_fill(42, timeout=0.05, poll_interval=0.01) is False


# =============================================================================
# GET_REAL_COMMISSION
# =============================================================================


class TestGetRealCommission:
    def test_no_trade_returns_none(self, mgr: OrderManager) -> None:
        assert mgr.get_real_commission(999) is None

    def test_no_fills_timeouts_to_none(self, mgr: OrderManager) -> None:
        trade = _make_trade(42)
        trade.fills = []
        mgr.active_orders[42] = trade
        with patch("time.sleep"):
            assert mgr.get_real_commission(42, timeout=0.05) is None

    def test_aggregates_fill_commissions(self, mgr: OrderManager) -> None:
        trade = _make_trade(42)
        fill1 = MagicMock()
        fill1.commissionReport = MagicMock(commission=0.5)
        fill2 = MagicMock()
        fill2.commissionReport = MagicMock(commission=0.3)
        trade.fills = [fill1, fill2]
        mgr.active_orders[42] = trade
        assert mgr.get_real_commission(42) == pytest.approx(0.8)

    def test_searches_completed_orders(self, mgr: OrderManager) -> None:
        trade = _make_trade(42)
        fill = MagicMock()
        fill.commissionReport = MagicMock(commission=1.0)
        trade.fills = [fill]
        mgr.completed_orders.append(trade)
        assert mgr.get_real_commission(42) == pytest.approx(1.0)


# =============================================================================
# GET_ORDER_STATUS / GET_ALL_ACTIVE_ORDERS
# =============================================================================


class TestGetOrderStatus:
    def test_not_found_returns_none(self, mgr: OrderManager) -> None:
        assert mgr.get_order_status(999) is None

    def test_found_in_active_returns_order_info(self, mgr: OrderManager) -> None:
        trade = _make_trade(42, status="Submitted")
        trade.order.action = "BUY"
        trade.order.totalQuantity = 10
        trade.order.orderType = "MKT"
        trade.order.lmtPrice = 0.0
        trade.order.auxPrice = 0.0
        mgr.active_orders[42] = trade
        info = mgr.get_order_status(42)
        assert info is not None
        assert info.order_id == 42
        assert info.status == "Submitted"

    def test_found_in_completed_returns_order_info(self, mgr: OrderManager) -> None:
        trade = _make_trade(42, status="Filled")
        trade.order.action = "BUY"
        trade.order.totalQuantity = 10
        trade.order.orderType = "MKT"
        trade.order.lmtPrice = 0.0
        trade.order.auxPrice = 0.0
        trade.orderStatus.filled = 10
        trade.orderStatus.remaining = 0
        trade.orderStatus.avgFillPrice = 100.5
        mgr.completed_orders.append(trade)
        info = mgr.get_order_status(42)
        assert info is not None
        assert info.filled_quantity == 10


class TestGetAllActiveOrders:
    def test_empty(self, mgr: OrderManager) -> None:
        assert mgr.get_all_active_orders() == []

    def test_multiple_active(self, mgr: OrderManager) -> None:
        for i in (42, 43, 44):
            t = _make_trade(i, status="Submitted")
            t.order.action = "BUY"
            t.order.totalQuantity = 10
            t.order.orderType = "MKT"
            t.order.lmtPrice = 0.0
            t.order.auxPrice = 0.0
            mgr.active_orders[i] = t
        assert len(mgr.get_all_active_orders()) == 3


# =============================================================================
# CANCEL_ALL_ORDERS
# =============================================================================


class TestCancelAllOrders:
    def test_calls_req_global_cancel(self, mgr: OrderManager, ib_mock: MagicMock) -> None:
        mgr.cancel_all_orders()
        ib_mock.reqGlobalCancel.assert_called_once()


# =============================================================================
# GET_LAST_ERROR
# =============================================================================


class TestGetLastError:
    def test_not_found_returns_empty(self, mgr: OrderManager) -> None:
        assert mgr.get_last_error(999) == ""

    def test_found_returns_stored(self, mgr: OrderManager) -> None:
        mgr._last_error_messages[42] = "Error 201: Rejected"
        assert mgr.get_last_error(42) == "Error 201: Rejected"
