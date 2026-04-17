"""IB order enums and DTOs — OrderType, OrderSide, TimeInForce, OrderRequest, OrderInfo.

Extracted from src/ibkr/orders.py (LOC_AUDIT_2026-04-17) to isolate type
definitions from OrderManager's runtime logic. OrderManager still uses
these via re-export from orders.py — existing imports continue to work.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime


class OrderType(Enum):
    """Tipos de orden"""

    MARKET = "MKT"
    LIMIT = "LMT"
    STOP = "STP"
    STOP_LIMIT = "STP LMT"
    TRAILING_STOP = "TRAIL"
    ADAPTIVE = "ADAPTIVE"  # Handled specially in create_order(): LMT + algoStrategy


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
    symbol: str = ""  # Internal symbol for tick size lookup (e.g., "MKS.L")
    price_condition: float | None = None  # Trigger price for conditional order (Phase 4B)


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "symbol": self.contract.symbol if hasattr(self.contract, "symbol") else "Unknown",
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
