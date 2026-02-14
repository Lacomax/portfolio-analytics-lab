#!/usr/bin/env python3
"""
ORDER MANAGER - Interactive Brokers Order Management
=====================================================
Gestión profesional de órdenes con IB

Features:
- Market, Limit, Stop, Stop-Limit orders
- Bracket orders (con SL y TP automáticos)
- Trailing stop orders
- Order status tracking
- Modificación y cancelación de órdenes
- Validación de órdenes antes de enviar

Requires:
    pip install ib-async
"""

from __future__ import annotations

import logging
import time as _time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

try:
    from ib_async import (
        IB,  # noqa: F401 - Used in OrderManager methods
        Contract,  # noqa: F401 - Used for type hints
        LimitOrder,
        MarketOrder,
        Order,
        OrderStatus,  # noqa: F401 - Used for status checking
        StopOrder,
        Trade,  # noqa: F401 - Used in OrderManager return types
    )

    IB_ASYNC_AVAILABLE = True
except ImportError:
    IB_ASYNC_AVAILABLE = False
    # Fallback: use Any so pyright doesn't report possibly unbound
    MarketOrder: Any = object  # type: ignore[no-redef]
    LimitOrder: Any = object  # type: ignore[no-redef]
    StopOrder: Any = object  # type: ignore[no-redef]
    Order: Any = object  # type: ignore[no-redef]


logger = logging.getLogger(__name__)


def round_to_tick_size(price: float | None, tick_size: float = 0.01) -> float | None:
    """
    Round price to valid tick size for the exchange.

    Most exchanges use 0.01 tick size for stocks > $1.
    This ensures numpy float64 noise doesn't cause Error 110.

    Args:
        price: The price to round
        tick_size: Minimum price increment (default 0.01)

    Returns:
        Price rounded to tick size
    """
    if price is None:
        return None
    # Convert to Python float first to avoid numpy precision issues
    price = float(price)
    # Round to tick size
    return round(round(price / tick_size) * tick_size, 2)


class OrderType(Enum):
    """Tipos de orden"""

    MARKET = "MKT"
    LIMIT = "LMT"
    STOP = "STP"
    STOP_LIMIT = "STP LMT"
    TRAILING_STOP = "TRAIL"


class OrderSide(Enum):
    """Lado de la orden"""

    BUY = "BUY"
    SELL = "SELL"


class TimeInForce(Enum):
    """Time in force"""

    DAY = "DAY"  # Válida por el día
    GTC = "GTC"  # Good Till Canceled
    IOC = "IOC"  # Immediate or Cancel
    GTD = "GTD"  # Good Till Date
    FOK = "FOK"  # Fill or Kill


@dataclass
class OrderRequest:
    """
    Request para crear una orden

    Example:
        order_req = OrderRequest(
            contract=contract,
            action='BUY',
            quantity=1,
            order_type=OrderType.LIMIT,
            limit_price=18500.0,
            stop_loss=18450.0,
            take_profit=18600.0
        )
    """

    contract: Any  # Contract object
    action: str  # 'BUY' o 'SELL'
    quantity: float
    order_type: OrderType = OrderType.MARKET
    limit_price: float | None = None
    stop_price: float | None = None
    trailing_amount: float | None = None
    time_in_force: TimeInForce = TimeInForce.DAY

    # Bracket order (SL/TP)
    stop_loss: float | None = None
    take_profit: float | None = None

    # Advanced options
    outside_rth: bool = False  # Permitir fuera de horario regular
    transmit: bool = True  # Transmitir inmediatamente
    parent_id: int | None = None  # Para órdenes bracket
    cash_qty: float | None = None  # For crypto BUY MKT: spend this USD amount


@dataclass
class OrderInfo:
    """Información de una orden"""

    order_id: int
    contract: Any
    action: str
    quantity: float
    order_type: str
    limit_price: float | None
    stop_price: float | None
    status: str
    filled_quantity: float
    remaining_quantity: float
    avg_fill_price: float | None
    last_fill_price: float | None
    commission: float | None
    submit_time: datetime | None
    fill_time: datetime | None

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "symbol": self.contract.symbol
            if hasattr(self.contract, "symbol")
            else "Unknown",
            "action": self.action,
            "quantity": self.quantity,
            "order_type": self.order_type,
            "limit_price": self.limit_price,
            "stop_price": self.stop_price,
            "status": self.status,
            "filled_quantity": self.filled_quantity,
            "remaining_quantity": self.remaining_quantity,
            "avg_fill_price": self.avg_fill_price,
            "last_fill_price": self.last_fill_price,
            "commission": self.commission,
            "submit_time": str(self.submit_time) if self.submit_time else None,
            "fill_time": str(self.fill_time) if self.fill_time else None,
        }


class OrderManager:
    """
    Gestor de órdenes para Interactive Brokers

    Gestiona el ciclo completo de órdenes:
    - Creación y validación
    - Envío a IB
    - Tracking de estado
    - Modificación
    - Cancelación
    """

    def __init__(self, ib: Any, account_id: str):
        """
        Inicializa Order Manager

        Args:
            ib: Instancia de IB conectada
            account_id: ID de cuenta
        """
        if not IB_ASYNC_AVAILABLE:
            raise ImportError("ib-async is required")

        self.ib = ib
        self.account_id = account_id

        # Tracking de órdenes
        self.active_orders: dict[int, Any] = {}  # order_id -> Trade
        self.completed_orders: list[Any] = []

        # Callbacks
        self.on_order_filled: Callable | None = None
        self.on_order_cancelled: Callable | None = None
        self.on_order_error: Callable | None = None

        # Error message tracking (reqId -> error string)
        # Populated by IB errorEvent callback so callers can read rejection reasons
        self._last_error_messages: dict[int, str] = {}
        self.ib.errorEvent += self._on_order_error

        logger.info(f"OrderManager initialized for account {account_id}")

    def create_order(self, order_request: OrderRequest) -> int | None:
        """
        Crea y envía una orden a IB

        Args:
            order_request: OrderRequest con detalles de la orden

        Returns:
            Order ID si exitoso, None si falla
        """
        try:
            # Validar request
            if not self._validate_order_request(order_request):
                logger.error("Order request validation failed")
                return None

            # Detect crypto contracts
            is_crypto_contract = (
                hasattr(order_request.contract, "secType")
                and order_request.contract.secType == "CRYPTO"
            )

            # Crear orden segun tipo
            order: Any
            if order_request.order_type == OrderType.MARKET:
                if is_crypto_contract and order_request.action == "BUY":
                    # IB crypto BUY MKT requires cashQty (USD amount), not totalQuantity
                    cash_amount = order_request.cash_qty or (
                        order_request.quantity * 100  # fallback: estimate from qty
                    )
                    order = MarketOrder(action="BUY", totalQuantity=0)
                    order.cashQty = cash_amount
                    logger.info(
                        f"Crypto BUY MKT: cashQty=${cash_amount:.2f} "
                        f"(instead of qty={order_request.quantity})"
                    )
                else:
                    order = MarketOrder(
                        action=order_request.action,
                        totalQuantity=order_request.quantity,
                    )

            elif order_request.order_type == OrderType.LIMIT:
                if order_request.limit_price is None:
                    logger.error("Limit price required for LIMIT order")
                    return None

                order = LimitOrder(
                    action=order_request.action,
                    totalQuantity=order_request.quantity,
                    lmtPrice=order_request.limit_price,
                )

            elif order_request.order_type == OrderType.STOP:
                if order_request.stop_price is None:
                    logger.error("Stop price required for STOP order")
                    return None

                order = StopOrder(
                    action=order_request.action,
                    totalQuantity=order_request.quantity,
                    stopPrice=order_request.stop_price,
                )

            elif order_request.order_type == OrderType.TRAILING_STOP:
                if order_request.trailing_amount is None:
                    logger.error("Trailing amount required for TRAILING_STOP")
                    return None

                order = Order()
                order.action = order_request.action
                order.totalQuantity = order_request.quantity
                order.orderType = "TRAIL"
                # IBKR uses auxPrice for absolute trailing amount (in dollars)
                # Use trailingPercent for percentage-based trailing
                order.auxPrice = order_request.trailing_amount

            else:
                logger.error(f"Unsupported order type: {order_request.order_type}")
                return None

            # Configurar opciones comunes
            # IB crypto MKT orders MUST use IOC (Immediate or Cancel)
            if is_crypto_contract and order_request.order_type == OrderType.MARKET:
                order.tif = "IOC"
            else:
                order.tif = order_request.time_in_force.value
            order.outsideRth = order_request.outside_rth

            # IBKR Bracket Order Flow:
            # 1. Submit parent FIRST (transmit=False) to get orderId
            # 2. Create SL/TP with that orderId as parentId
            # 3. Submit SL (transmit=False), TP (transmit=True triggers all)
            has_brackets = order_request.stop_loss or order_request.take_profit

            if has_brackets:
                # Parent must NOT transmit until brackets are ready
                order.transmit = False
            else:
                order.transmit = order_request.transmit

            # Submit parent order FIRST to get orderId
            trade = self.ib.placeOrder(order_request.contract, order)
            parent_order_id = trade.order.orderId
            self.active_orders[parent_order_id] = trade
            logger.info(f"Parent order placed: ID={parent_order_id}")

            # Now create and submit bracket orders with correct parentId
            if has_brackets:
                bracket_orders = self._create_bracket_orders(
                    order_request, parent_order_id
                )
                for i, bracket_order in enumerate(bracket_orders):
                    # Last bracket order triggers transmission of all orders
                    is_last = i == len(bracket_orders) - 1
                    bracket_order.transmit = is_last
                    # TWS API: 50ms delay between bracket submissions prevents Error 10006
                    _time.sleep(0.05)
                    bracket_trade = self.ib.placeOrder(
                        order_request.contract, bracket_order
                    )
                    self.active_orders[bracket_trade.order.orderId] = bracket_trade
                    logger.info(
                        f"Bracket order placed: ID={bracket_trade.order.orderId}, transmit={is_last}"
                    )

            logger.info(
                f"Order complete: ID={parent_order_id}, {order_request.action} {order_request.quantity} {order_request.contract.symbol}"
            )

            return int(parent_order_id)

        except Exception as e:
            logger.error(f"❌ Error placing order: {e}")
            return None

    def _create_bracket_orders(
        self, order_request: OrderRequest, parent_order_id: int
    ) -> list[Any]:
        """
        Crea órdenes bracket (Stop Loss y Take Profit)

        Args:
            order_request: Order request with SL/TP prices
            parent_order_id: The orderId of the parent order (already submitted)

        Returns:
            Lista de órdenes bracket
        """
        bracket_orders: list[Any] = []

        # Determinar accion opuesta
        opposite_action = "SELL" if order_request.action == "BUY" else "BUY"

        # Determine TIF for bracket orders (inherit from parent request)
        # CRITICAL: Crypto requires GTC, DAY is invalid for crypto exchanges
        bracket_tif = order_request.time_in_force.value

        # Stop Loss (with tick size rounding to avoid Error 110)
        if order_request.stop_loss:
            sl_price = (
                round_to_tick_size(order_request.stop_loss) or order_request.stop_loss
            )
            sl_order = StopOrder(
                action=opposite_action,
                totalQuantity=order_request.quantity,
                stopPrice=sl_price,
            )
            sl_order.parentId = parent_order_id
            sl_order.tif = bracket_tif  # FIX: Apply TIF to bracket orders
            sl_order.transmit = False  # Will be set by caller
            bracket_orders.append(sl_order)
            logger.debug(
                f"SL order: {order_request.stop_loss} -> {sl_price} (tick rounded, tif={bracket_tif})"
            )

        # Take Profit (with tick size rounding to avoid Error 110)
        if order_request.take_profit:
            tp_price = (
                round_to_tick_size(order_request.take_profit)
                or order_request.take_profit
            )
            tp_order = LimitOrder(
                action=opposite_action,
                totalQuantity=order_request.quantity,
                lmtPrice=tp_price,
            )
            tp_order.parentId = parent_order_id
            tp_order.tif = bracket_tif  # FIX: Apply TIF to bracket orders
            tp_order.transmit = True  # Última orden transmite todas
            bracket_orders.append(tp_order)
            logger.debug(
                f"TP order: {order_request.take_profit} -> {tp_price} (tick rounded, tif={bracket_tif})"
            )

        return bracket_orders

    def _validate_order_request(self, order_request: OrderRequest) -> bool:
        """
        Validate order request before submission.

        Improvement (2026-01-20):
            - Buying power validation
            - Price validation (positive, reasonable)
            - Symbol format validation
            - Better error messages with custom exceptions

        Returns:
            True if valid, False if invalid

        Raises:
            IBKROrderValidationError: If validation fails with details
        """
        from src.ibkr.exceptions import (
            IBKRInsufficientFundsError,
            IBKROrderValidationError,
        )

        validation_errors = []

        # Validate quantity
        if order_request.quantity <= 0:
            validation_errors.append(
                f"Quantity must be positive: {order_request.quantity}"
            )

        # Validate action
        if order_request.action not in ["BUY", "SELL"]:
            validation_errors.append(f"Invalid action: {order_request.action}")

        # Validate limit price for LIMIT orders
        if order_request.order_type == OrderType.LIMIT:
            if not order_request.limit_price:
                validation_errors.append("Limit price required for LIMIT order")
            elif order_request.limit_price <= 0:
                validation_errors.append(
                    f"Limit price must be positive: {order_request.limit_price}"
                )

        # Validate stop price for STOP orders
        if order_request.order_type == OrderType.STOP:
            if not order_request.stop_price:
                validation_errors.append("Stop price required for STOP order")
            elif order_request.stop_price <= 0:
                validation_errors.append(
                    f"Stop price must be positive: {order_request.stop_price}"
                )

        # Validate trailing amount for TRAILING_STOP
        if order_request.order_type == OrderType.TRAILING_STOP:
            if not order_request.trailing_amount:
                validation_errors.append("Trailing amount required for TRAILING_STOP")
            elif order_request.trailing_amount <= 0:
                validation_errors.append(
                    f"Trailing amount must be positive: {order_request.trailing_amount}"
                )

        # Validate symbol format (basic check)
        if hasattr(order_request.contract, "symbol"):
            symbol = order_request.contract.symbol
            if not symbol or len(symbol.strip()) == 0:
                validation_errors.append("Symbol cannot be empty")

        # Check buying power (only for BUY orders)
        if order_request.action == "BUY" and order_request.order_type in [
            OrderType.MARKET,
            OrderType.LIMIT,
        ]:
            try:
                # Get account values
                account_values = self.ib.accountValues(self.account_id)
                buying_power = next(
                    (float(v.value) for v in account_values if v.tag == "BuyingPower"),
                    None,
                )

                if buying_power is not None:
                    # Estimate order cost
                    if order_request.order_type == OrderType.LIMIT:
                        estimated_price = order_request.limit_price
                    else:
                        # For market orders, we can't know exact price
                        # Skip buying power check (IBKR will reject if insufficient)
                        estimated_price = None

                    if estimated_price:
                        estimated_cost = estimated_price * order_request.quantity

                        # Check if we have enough (use 95% threshold for safety)
                        if estimated_cost > buying_power * 0.95:
                            logger.error(
                                f"Insufficient buying power: "
                                f"Need ${estimated_cost:.2f}, Available ${buying_power:.2f}"
                            )
                            raise IBKRInsufficientFundsError(
                                "Insufficient buying power",
                                required=estimated_cost,
                                available=buying_power,
                                symbol=getattr(
                                    order_request.contract, "symbol", "Unknown"
                                ),
                            )

            except IBKRInsufficientFundsError:
                raise  # Re-raise insufficient funds
            except Exception as e:
                logger.warning(f"Could not check buying power: {e}")
                # Don't fail validation, let IBKR reject if insufficient

        # If we have validation errors, raise exception
        if validation_errors:
            error_msg = "; ".join(validation_errors)
            logger.error(f"Order validation failed: {error_msg}")
            raise IBKROrderValidationError(
                error_msg,
                validation_errors=validation_errors,
                symbol=getattr(order_request.contract, "symbol", "Unknown"),
            )

        return True

    def _on_order_error(
        self, reqId: int, errorCode: int, errorString: str, *args
    ) -> None:
        """IB errorEvent callback — capture rejection reasons per order."""
        if reqId > 0:
            self._last_error_messages[reqId] = f"Error {errorCode}: {errorString}"

    def get_last_error(self, order_id: int) -> str:
        """Get the last IB error message for an order, or empty string."""
        return self._last_error_messages.get(order_id, "")

    def cancel_order(self, order_id: int) -> bool:
        """
        Cancela una orden

        Args:
            order_id: ID de la orden a cancelar

        Returns:
            True si cancelación exitosa
        """
        try:
            if order_id not in self.active_orders:
                logger.warning(f"Order {order_id} not found in active orders")
                return False

            trade = self.active_orders[order_id]
            self.ib.cancelOrder(trade.order)

            logger.info(f"✅ Order {order_id} cancelled")
            return True

        except Exception as e:
            logger.error(f"❌ Error cancelling order {order_id}: {e}")
            return False

    def modify_order(
        self,
        order_id: int,
        new_quantity: float | None = None,
        new_limit_price: float | None = None,
        new_stop_price: float | None = None,
    ) -> bool:
        """
        Modifica una orden existente

        Args:
            order_id: ID de la orden
            new_quantity: Nueva cantidad (opcional)
            new_limit_price: Nuevo precio límite (opcional)
            new_stop_price: Nuevo precio stop (opcional)

        Returns:
            True si modificación exitosa
        """
        try:
            if order_id not in self.active_orders:
                logger.warning(f"Order {order_id} not found")
                return False

            trade = self.active_orders[order_id]
            order = trade.order

            # Modificar parámetros
            if new_quantity is not None:
                order.totalQuantity = new_quantity

            if new_limit_price is not None:
                order.lmtPrice = new_limit_price

            if new_stop_price is not None:
                order.auxPrice = round_to_tick_size(new_stop_price) or new_stop_price

            # Re-enviar orden modificada
            self.ib.placeOrder(trade.contract, order)

            # Brief wait for IB async validation
            self.ib.sleep(0.3)

            # Verify modification was accepted
            if trade.orderStatus.status in ("Inactive", "Cancelled", "ApiCancelled"):
                logger.warning(
                    f"Order {order_id} modify rejected (status={trade.orderStatus.status})"
                )
                return False

            logger.info(f"Order {order_id} modified")
            return True

        except Exception as e:
            logger.error(f"❌ Error modifying order {order_id}: {e}")
            return False

    def get_bracket_order_ids(self, parent_order_id: int) -> dict[str, int | None]:
        """
        Get the child order IDs (SL and TP) for a bracket order.

        Args:
            parent_order_id: The parent order ID

        Returns:
            Dict with keys 'sl_order_id' and 'tp_order_id', values may be None
        """
        result: dict[str, int | None] = {"sl_order_id": None, "tp_order_id": None}

        for order_id, trade in self.active_orders.items():
            order = trade.order
            if hasattr(order, "parentId") and order.parentId == parent_order_id:
                # Determine if SL or TP based on order type
                if order.orderType == "STP":  # Stop Loss
                    result["sl_order_id"] = order_id
                elif order.orderType == "LMT":  # Take Profit (limit)
                    result["tp_order_id"] = order_id

        return result

    def wait_for_bracket_ids(
        self,
        parent_order_id: int,
        timeout: float = 10.0,
        poll_interval: float = 0.5,
    ) -> dict[str, int | None]:
        """
        Poll for bracket child order IDs until found or timeout.

        After placing a bracket order, IB may take a moment to register
        the child SL/TP orders. This method polls until at least the SL
        order ID is available, or the timeout expires.

        Args:
            parent_order_id: Parent order ID from create_order().
            timeout: Maximum seconds to wait.
            poll_interval: Seconds between polls.

        Returns:
            Dict with 'sl_order_id' and 'tp_order_id' (may be None on timeout).
        """
        import time

        start = time.time()

        while time.time() - start < timeout:
            result = self.get_bracket_order_ids(parent_order_id)

            # Return as soon as we find the SL order (critical for protection)
            if result["sl_order_id"] is not None:
                elapsed = time.time() - start
                logger.info(
                    f"Bracket IDs found in {elapsed:.1f}s: "
                    f"SL={result['sl_order_id']}, TP={result['tp_order_id']}"
                )
                return result

            # Process IB events to let new orders register
            try:
                self.ib.sleep(poll_interval)
            except Exception:
                time.sleep(poll_interval)  # Fallback when IB event loop unavailable

        # Timeout
        logger.warning(
            f"Bracket IDs not found for parent {parent_order_id} "
            f"after {timeout}s timeout"
        )
        return self.get_bracket_order_ids(parent_order_id)

    def wait_for_fill(
        self,
        order_id: int,
        timeout: float = 10.0,
        poll_interval: float = 0.2,
    ) -> bool:
        """Wait for a parent order to be filled or detect rejection.

        IB validates orders asynchronously — placeOrder() returns an ID
        immediately, but the order may be rejected 50-200ms later.
        This polls the order status until it reaches a terminal state.

        Args:
            order_id: Parent order ID from create_order().
            timeout: Maximum seconds to wait.
            poll_interval: Seconds between polls.

        Returns:
            True if the order was filled, False if rejected/cancelled/timeout.
        """
        import time

        start = time.time()
        trade = self.active_orders.get(order_id)
        if not trade:
            logger.error(f"wait_for_fill: order {order_id} not found")
            return False

        while time.time() - start < timeout:
            # Process IB events to receive status updates
            try:
                self.ib.sleep(poll_interval)
            except Exception:
                time.sleep(poll_interval)  # Fallback when IB event loop unavailable

            status = trade.orderStatus.status
            if status == "Filled":
                logger.info(f"Order {order_id} filled in {time.time() - start:.1f}s")
                return True

            # Terminal failure states
            if status in ("Cancelled", "Inactive", "ApiCancelled"):
                logger.warning(
                    f"Order {order_id} rejected: status={status} "
                    f"after {time.time() - start:.1f}s"
                )
                return False

        # Timeout — check one more time
        status = trade.orderStatus.status
        if status == "Filled":
            return True

        logger.warning(f"Order {order_id} fill timeout ({timeout}s): status={status}")
        return False

    def get_order_status(self, order_id: int) -> OrderInfo | None:
        """
        Obtiene el estado de una orden

        Args:
            order_id: ID de la orden

        Returns:
            OrderInfo con información de la orden
        """
        trade = self.active_orders.get(order_id)
        if not trade:
            # Buscar en órdenes completadas
            for completed_trade in self.completed_orders:
                if completed_trade.order.orderId == order_id:
                    trade = completed_trade
                    break

        if not trade:
            logger.warning(f"Order {order_id} not found")
            return None

        # Extract submit_time and fill_time from trade log
        submit_time = None
        fill_time = None
        if hasattr(trade, "log") and trade.log:
            # First log entry is typically the submit time
            if len(trade.log) > 0:
                submit_time = trade.log[0].time
            # Look for Filled status in log for fill_time
            for entry in trade.log:
                if hasattr(entry, "status") and entry.status == "Filled":
                    fill_time = entry.time
                    break
        # Fallback: use fills timestamp if available
        if fill_time is None and trade.fills:
            fill_time = (
                trade.fills[-1].time if hasattr(trade.fills[-1], "time") else None
            )

        # Crear OrderInfo
        order_info = OrderInfo(
            order_id=trade.order.orderId,
            contract=trade.contract,
            action=trade.order.action,
            quantity=trade.order.totalQuantity,
            order_type=trade.order.orderType,
            limit_price=trade.order.lmtPrice
            if hasattr(trade.order, "lmtPrice")
            else None,
            stop_price=trade.order.auxPrice
            if hasattr(trade.order, "auxPrice")
            else None,
            status=trade.orderStatus.status,
            filled_quantity=trade.orderStatus.filled,
            remaining_quantity=trade.orderStatus.remaining,
            avg_fill_price=trade.orderStatus.avgFillPrice
            if trade.orderStatus.avgFillPrice > 0
            else None,
            last_fill_price=trade.orderStatus.lastFillPrice
            if hasattr(trade.orderStatus, "lastFillPrice")
            else None,
            commission=sum(
                [
                    fill.commissionReport.commission
                    for fill in trade.fills
                    if fill.commissionReport
                ]
            )
            if trade.fills
            else None,
            submit_time=submit_time,
            fill_time=fill_time,
        )

        return order_info

    def get_all_active_orders(self) -> list[OrderInfo]:
        """
        Obtiene todas las órdenes activas

        Returns:
            Lista de OrderInfo
        """
        result = []
        for order_id in list(self.active_orders.keys()):
            order_info = self.get_order_status(order_id)
            if order_info:
                result.append(order_info)

        return result

    def cancel_all_orders(self) -> int:
        """
        Cancela todas las órdenes activas

        Returns:
            Número de órdenes canceladas
        """
        count = 0
        for order_id in list(self.active_orders.keys()):
            if self.cancel_order(order_id):
                count += 1

        logger.info(f"✅ Cancelled {count} orders")
        return count

    def __repr__(self) -> str:
        return f"OrderManager(account={self.account_id}, active_orders={len(self.active_orders)})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s"
    )

    print("=" * 70)
    print("ORDER MANAGER - Example")
    print("=" * 70)

    if not IB_ASYNC_AVAILABLE:
        print("\n❌ ib-async not installed")
        print("   Install with: pip install ib-async")
        exit(1)

    print("\n📝 OrderRequest example:")
    print("""
    from src.ibkr.connector import IBKRConnector
    from src.ibkr.orders import OrderManager, OrderRequest, OrderType

    # Connect to IB
    connector = IBKRConnector(host='127.0.0.1', port=7497)
    connector.connect()

    # Create order manager
    order_mgr = OrderManager(connector.ib, connector.account_id)

    # Create contract
    contract = connector.create_contract('FDAX', 'FUT', 'EUREX', 'EUR')

    # Create order request with bracket (SL/TP)
    order_req = OrderRequest(
        contract=contract,
        action='BUY',
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=18500.0,
        stop_loss=18450.0,  # SL 50 points below
        take_profit=18600.0  # TP 100 points above
    )

    # Place order
    order_id = order_mgr.create_order(order_req)
    print(f"Order placed: {order_id}")

    # Check status
    status = order_mgr.get_order_status(order_id)
    print(f"Status: {status.status}")

    # Modify order (if needed)
    order_mgr.modify_order(order_id, new_limit_price=18505.0)

    # Cancel order (if needed)
    order_mgr.cancel_order(order_id)
    """)

    print("\n" + "=" * 70)
