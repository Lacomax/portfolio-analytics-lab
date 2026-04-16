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
import math
import sys
import time as _time
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

try:
    from ib_async import (
        IB,  # noqa: F401 - Used in OrderManager methods
        Contract,  # noqa: F401 - Used for type hints
        LimitOrder,
        MarketOrder,
        Order,
        OrderStatus,  # noqa: F401 - Used for status checking
        StopOrder,
        TagValue,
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
    TagValue: Any = object  # type: ignore[no-redef]


logger = logging.getLogger(__name__)


# =============================================================================
# TICK SIZE TABLES — Exchange-specific minimum price increments
# =============================================================================

# LSE (London Stock Exchange) — MiFID II RTS 11 Table 2 (prices in GBp / pence)
# This is a conservative fallback for liquid stocks (ADNT >= 2,000).
# The IB tick cache (_ib_tick_cache) takes priority when populated and
# accounts for the exact ADNT-dependent tick regime per contract.
# v3.70.3 fix: Old 9-band SETS table had tick=1.0 for all prices >= 1000 GBp,
# causing Error 110 for BA.L at 2054 GBp (correct tick = 5.0).
_LSE_TICK_BANDS: list[tuple[float, float]] = [
    (0.1, 0.0001),
    (0.2, 0.0002),
    (0.5, 0.0005),
    (1.0, 0.001),
    (2.0, 0.002),
    (5.0, 0.005),
    (10.0, 0.01),
    (20.0, 0.02),
    (50.0, 0.05),
    (100.0, 0.1),
    (200.0, 0.2),
    (500.0, 0.5),
    (1000.0, 1.0),
    (2000.0, 2.0),
    (5000.0, 5.0),
    (10000.0, 10.0),
    (20000.0, 20.0),
    (50000.0, 50.0),
    (100000.0, 100.0),
    (10000.0, 10.0),
    (20000.0, 20.0),
    (50000.0, 50.0),
    (float("inf"), 100.0),
]

# TSE (Tokyo Stock Exchange) — prices in JPY
_TSE_TICK_BANDS: list[tuple[float, float]] = [
    (1000.0, 0.1),
    (3000.0, 0.5),
    (5000.0, 1.0),
    (10000.0, 1.0),
    (30000.0, 5.0),
    (50000.0, 10.0),
    (100000.0, 50.0),
    (float("inf"), 100.0),
]

# HKEX (Hong Kong Exchange) — prices in HKD
_HK_TICK_BANDS: list[tuple[float, float]] = [
    (0.25, 0.001),
    (0.50, 0.005),
    (10.0, 0.01),
    (20.0, 0.02),
    (100.0, 0.05),
    (200.0, 0.10),
    (500.0, 0.20),
    (1000.0, 0.50),
    (2000.0, 1.00),
    (5000.0, 2.00),
    (float("inf"), 5.00),
]

# Futures tick sizes — per contract (IB-specific)
# Sources: CME Group contract specs, ICE Futures contract specs
_FUTURES_TICK_SIZES: dict[str, float] = {
    # --- Crypto futures ---
    "MET-FUT": 0.05,  # Micro Ether (CME)
    # --- Equity index micro futures ---
    "MES-FUT": 0.25,  # Micro E-mini S&P 500
    "MNQ-FUT": 0.25,  # Micro E-mini Nasdaq-100
    "M2K-FUT": 0.10,  # Micro E-mini Russell 2000
    # --- Equity index full-size futures ---
    "ES-FUT": 0.25,  # E-mini S&P 500
    "NQ-FUT": 0.25,  # E-mini Nasdaq-100
    "YM-FUT": 1.0,  # E-mini Dow ($5)
    "MYM-FUT": 1.0,  # Micro E-mini Dow ($0.50)
    "RTY-FUT": 0.10,  # E-mini Russell 2000
    "NKD-FUT": 5.0,  # Nikkei/USD (CME)
    # --- Commodity micro futures ---
    "MGC-FUT": 0.10,  # Micro Gold (COMEX)
    "MCL-FUT": 0.01,  # Micro WTI Crude Oil (NYMEX)
    "SIL-FUT": 0.005,  # Micro Silver (COMEX)
    # --- Energy futures ---
    "CL-FUT": 0.01,  # WTI Crude Oil (NYMEX)
    "BZ-FUT": 0.01,  # Brent Crude Oil (NYMEX)
    "RB-FUT": 0.0001,  # RBOB Gasoline (NYMEX)
    "HO-FUT": 0.0001,  # Heating Oil (NYMEX)
    "NG-FUT": 0.001,  # Natural Gas (NYMEX)
    # --- Precious metals futures ---
    "GC-FUT": 0.10,  # Gold (COMEX)
    "SI-FUT": 0.005,  # Silver (COMEX)
    "PL-FUT": 0.10,  # Platinum (NYMEX)
    "HG-FUT": 0.0005,  # Copper (COMEX)
    # --- Agricultural / Grains (CBOT) — 1/4 cent = 0.25 ---
    "ZC-FUT": 0.25,  # Corn
    "ZS-FUT": 0.25,  # Soybeans
    "ZW-FUT": 0.25,  # Wheat (Chicago SRW)
    # --- Softs (ICE US / NYBOT) ---
    "SB-FUT": 0.01,  # Sugar No. 11
    "KC-FUT": 0.05,  # Coffee C
    "CT-FUT": 0.01,  # Cotton No. 2
    "CC-FUT": 1.0,  # Cocoa
    # --- Livestock (CME) ---
    "LE-FUT": 0.025,  # Live Cattle
    "HE-FUT": 0.025,  # Lean Hogs
    # --- Treasury futures (CBOT) — 1/32 of a point ---
    "ZN-FUT": 0.015625,  # 10-Year T-Note (1/64)
    "10Y-FUT": 0.015625,  # 10-Year T-Note alias (1/64)
    "ZB-FUT": 0.03125,  # 30-Year T-Bond (1/32)
    "ZF-FUT": 0.0078125,  # 5-Year T-Note (1/128)
    "ZT-FUT": 0.0078125,  # 2-Year T-Note (1/128)
    # --- Volatility ---
    "VX-FUT": 0.05,  # VIX Futures (CFE)
    # --- Euro index ---
    "FESX-FUT": 1.0,  # Euro Stoxx 50 (EUREX)
    # --- FX futures (CME) ---
    "6E-FUT": 0.00005,  # Euro FX
    "6J-FUT": 0.0000005,  # Japanese Yen (1e-7 per JPY)
    "6B-FUT": 0.0001,  # British Pound
    "6S-FUT": 0.0001,  # Swiss Franc
    "6A-FUT": 0.0001,  # Australian Dollar
    "6C-FUT": 0.00005,  # Canadian Dollar
    "M6E-FUT": 0.0001,  # Micro Euro FX
}

# KRX (Korea Exchange) — prices in KRW
_KRX_TICK_BANDS: list[tuple[float, float]] = [
    (2000.0, 1.0),
    (5000.0, 5.0),
    (20000.0, 10.0),
    (50000.0, 50.0),
    (200000.0, 100.0),
    (500000.0, 500.0),
    (float("inf"), 1000.0),
]


# IB-sourced tick tables: per-contract, queried via reqMarketRule().
# These take priority over the hardcoded tables above because they
# account for MiFID II RTS 11 liquidity-dependent tick regimes.
# Format: symbol -> list of (lowEdge, increment) sorted ascending by lowEdge.
_ib_tick_cache: dict[str, list[tuple[float, float]]] = {}


def cache_ib_tick_table(symbol: str, contract: object, ib: object) -> bool:
    """Fetch and cache the real tick table from IB for a qualified contract.

    Uses ``reqContractDetails()`` → ``marketRuleIds`` → ``reqMarketRule()``
    to get the exchange-specific tick size bands.  This correctly handles
    MiFID II RTS 11 liquidity-dependent tick regimes (e.g. LSE stocks where
    tick size depends on both price AND Average Daily Number of Transactions).

    Args:
        symbol: Internal trading symbol (e.g., ``"AZN.L"``).
        contract: A qualified IB ``Contract`` (must have ``conId``).
        ib: Connected ``IB`` instance with ``reqContractDetails`` and
            ``reqMarketRule`` methods.

    Returns:
        True if the tick table was cached successfully.
    """
    try:
        details_list = ib.reqContractDetails(contract)  # type: ignore[attr-defined]
        if not details_list:
            logger.debug("No contract details for %s", symbol)
            return False

        rule_ids_str = getattr(details_list[0], "marketRuleIds", "")
        if not rule_ids_str:
            logger.debug("No marketRuleIds for %s", symbol)
            return False

        # Take the first rule ID (primary exchange)
        rule_id = int(rule_ids_str.split(",")[0])
        rules = ib.reqMarketRule(rule_id)  # type: ignore[attr-defined]
        if not rules:
            logger.debug("Empty market rule %d for %s", rule_id, symbol)
            return False

        # Convert to sorted (lowEdge, increment) bands
        bands = sorted(
            [(float(r.lowEdge), float(r.increment)) for r in rules],
            key=lambda x: x[0],
        )
        _ib_tick_cache[symbol.upper()] = bands
        logger.info(
            "Cached IB tick table for %s: %d bands (rule %d)",
            symbol,
            len(bands),
            rule_id,
        )
        return True
    except Exception as e:
        logger.debug("Failed to cache IB tick table for %s: %s", symbol, e)
        return False


def _tick_decimals(tick_size: float) -> int:
    """Get number of decimal places needed for a tick size.

    Examples: 0.01 → 2, 0.001 → 3, 0.25 → 2, 0.015625 → 6, 1.0 → 0
    """
    if tick_size >= 1.0:
        return 0
    s = f"{tick_size:.10f}".rstrip("0")
    return len(s.split(".")[1]) if "." in s else 2


def get_tick_size(symbol: str, price: float = 0.0) -> float:
    """Determine the minimum tick size for a symbol.

    Uses exchange-specific tick size tables for correct IB order submission.
    Prevents Error 110 ("Price does not conform to minimum price variation").

    Priority:
        1. Hardcoded per-contract tables (futures, LSE, TSE, HK, KRX) —
           manually verified, always correct. IB's reqMarketRule() returns
           generic exchange-level rules that may be too fine (e.g., CBOT
           rule 151 returns 0.01 for ZC-FUT but actual tick is 0.25).
        2. IB-sourced cache (from ``cache_ib_tick_table()``) — for symbols
           NOT in hardcoded tables (e.g., EU MiFID II stocks).
        3. Defaults (forex, US stocks).

    Args:
        symbol: Internal trading symbol (e.g., "MKS.L", "AAPL", "MES-FUT")
        price: Current price (needed for banded tick sizes like LSE)

    Returns:
        Minimum tick size for the exchange/instrument
    """
    sym_upper = symbol.upper()

    # Futures — specific tick per contract (hardcoded, always correct)
    # Must be checked BEFORE IB cache: IB's reqMarketRule() returns
    # exchange-level rules (e.g. CBOT rule 151 = 0.01) that don't reflect
    # contract-specific ticks (ZC/ZW = 0.25, YM = 1.0, etc.)
    if sym_upper in _FUTURES_TICK_SIZES:
        return _FUTURES_TICK_SIZES[sym_upper]

    # LSE — banded tick sizes (prices in GBp)
    # Checked before IB cache: IB's LSE rules can be too fine for
    # high-priced stocks (e.g. BA.L at 2054 GBp needs tick=5.0)
    if sym_upper.endswith(".L"):
        for threshold, tick in _LSE_TICK_BANDS:
            if price < threshold:
                return tick
        return 1.0

    # TSE — banded tick sizes (prices in JPY)
    if sym_upper.endswith(".T"):
        for threshold, tick in _TSE_TICK_BANDS:
            if price < threshold:
                return tick
        return 100.0

    # HKEX — banded tick sizes (prices in HKD)
    if sym_upper.endswith(".HK"):
        for threshold, tick in _HK_TICK_BANDS:
            if price < threshold:
                return tick
        return 5.0

    # KRX — banded tick sizes (prices in KRW)
    if sym_upper.endswith(".KS"):
        for threshold, tick in _KRX_TICK_BANDS:
            if price < threshold:
                return tick
        return 1000.0

    # Forex — 4 decimal places for most pairs, 2 for JPY
    if sym_upper.endswith("-FX"):
        return 0.01 if "JPY" in sym_upper else 0.0001

    # IB-sourced cache — for symbols NOT in hardcoded tables above.
    # Useful for EU MiFID II stocks (.MI, .MC, .PA, .DE) where
    # tick sizes depend on liquidity and change frequently.
    if sym_upper in _ib_tick_cache:
        bands = _ib_tick_cache[sym_upper]
        tick = bands[0][1]  # default: first band
        for low_edge, increment in bands:
            if price >= low_edge:
                tick = increment
            else:
                break
        return tick

    # Default (US stocks, .MI, .MC, .PA, .DE, .SI, .NS, .OL, .HE, .CO, .ST, CFDs)
    # MiFID II exchanges use IB tick cache when populated; this 0.01 fallback is
    # conservative (may be too fine for high-priced EU stocks, but never too coarse).
    return 0.01


def round_to_tick_size(price: float | None, tick_size: float = 0.01) -> float | None:
    """
    Round price to valid tick size for the exchange.

    Ensures prices conform to exchange minimum price variation (Error 110).
    Decimal places are derived from tick_size (not hardcoded to 2).

    Args:
        price: The price to round
        tick_size: Minimum price increment (default 0.01)

    Returns:
        Price rounded to tick size, or None if input is None
    """
    if price is None:
        return None
    # Convert to Python float first to avoid numpy precision issues
    price = float(price)
    # Round to tick size, then round to correct decimal places
    decimals = _tick_decimals(tick_size)
    return round(round(price / tick_size) * tick_size, decimals)


def round_to_tick_protective(
    price: float,
    tick_size: float,
    direction: str,
    price_type: str,
) -> float:
    """Round price to valid tick, biased for protective/conservative direction.

    For bracket orders, rounding to NEAREST tick can make the stop less
    protective or the target overshoot.  This function rounds in the
    direction that is always safe:

    ========== ============ ============================================
    direction  price_type   rounding
    ========== ============ ============================================
    long       stop_loss    floor (lower stop = more protective)
    long       target       floor (conservative target, easier to fill)
    short      stop_loss    ceil  (higher stop = more protective)
    short      target       ceil  (conservative target, easier to fill)
    ========== ============ ============================================

    Falls back to nearest-rounding if the inputs are invalid.

    Args:
        price:      Raw price to round.
        tick_size:  Minimum price increment for the contract.
        direction:  ``"long"`` or ``"short"``.
        price_type: ``"stop_loss"`` or ``"target"``.

    Returns:
        Price rounded to the nearest valid tick in the protective direction.
    """
    if tick_size <= 0 or math.isnan(price):
        return price

    price = float(price)
    decimals = _tick_decimals(tick_size)

    # Determine rounding direction:
    # Long SL/TP -> floor (lower), Short SL/TP -> ceil (higher)
    if direction == "long":
        rounded = math.floor(price / tick_size) * tick_size
    elif direction == "short":
        rounded = math.ceil(price / tick_size) * tick_size
    else:
        # Unknown direction — fall back to nearest
        rounded = round(price / tick_size) * tick_size

    result = round(rounded, decimals)

    if result != round(round(price / tick_size) * tick_size, decimals):
        logger.debug(
            "Protective tick rounding (%s %s): %.6f -> %.6f (tick=%.6f)",
            direction,
            price_type,
            price,
            result,
            tick_size,
        )

    return result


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
        self.on_order_filled: Callable[..., Any] | None = None
        self.on_order_cancelled: Callable[..., Any] | None = None
        self.on_order_error: Callable[..., Any] | None = None

        # Error message tracking (reqId -> error string), bounded to 500 entries
        self._last_error_messages: dict[int, str] = {}
        self._MAX_ERROR_MESSAGES = 500
        self.ib.errorEvent += self._on_order_error
        self.ib.orderStatusEvent += self._on_order_status

        logger.info(f"OrderManager initialized for account {account_id}")

    def create_order(self, order_request: OrderRequest) -> int | None:
        """
        Crea y envía una orden a IB

        Args:
            order_request: OrderRequest con detalles de la orden

        Returns:
            Order ID si exitoso, None si falla
        """
        from src.ibkr.exceptions import IBKRInsufficientFundsError

        try:
            # Validar request (raises on failure)
            self._validate_order_request(order_request)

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

            elif order_request.order_type == OrderType.ADAPTIVE:
                if order_request.limit_price is None:
                    logger.error("Limit price required for ADAPTIVE order (price cap)")
                    return None

                order = LimitOrder(
                    action=order_request.action,
                    totalQuantity=order_request.quantity,
                    lmtPrice=order_request.limit_price,
                )
                order.algoStrategy = "Adaptive"
                order.algoParams = [TagValue("adaptivePriority", "Normal")]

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
                bracket_orders = self._create_bracket_orders(order_request, parent_order_id)
                for i, bracket_order in enumerate(bracket_orders):
                    # Last bracket order triggers transmission of all orders
                    is_last = i == len(bracket_orders) - 1
                    bracket_order.transmit = is_last
                    # TWS API: 50ms delay between bracket submissions prevents Error 10006
                    _time.sleep(0.05)
                    bracket_trade = self.ib.placeOrder(order_request.contract, bracket_order)
                    self.active_orders[bracket_trade.order.orderId] = bracket_trade
                    logger.info(
                        f"Bracket order placed: ID={bracket_trade.order.orderId}, transmit={is_last}"
                    )

            logger.info(
                f"Order complete: ID={parent_order_id}, {order_request.action} {order_request.quantity} {order_request.contract.symbol}"
            )

            return int(parent_order_id)

        except IBKRInsufficientFundsError:
            raise  # Propagate — caller must cache rejection
        except Exception as e:
            logger.error(f"❌ Error placing order: {e}")
            return None

    def create_conditional_order(self, order_request: OrderRequest) -> int | None:
        """Place a conditional order that triggers on PriceCondition.

        The order sits dormant in IB until the trigger price is hit,
        then executes as a LMT order with bracket children (SL/TP).

        Requires ``order_request.price_condition`` to be set.
        Returns parent order ID on success, None on failure.
        """
        if order_request.price_condition is None:
            logger.error("create_conditional_order: price_condition is required")
            return None
        if not self.ib or not self.ib.isConnected():
            logger.warning("Cannot place conditional order: not connected")
            return None

        try:
            from ib_async import Order, PriceCondition

            trigger_price = order_request.price_condition
            is_buy = order_request.action == "BUY"

            # Build parent LMT order (dormant until condition met)
            parent = Order()
            parent.action = order_request.action
            parent.totalQuantity = order_request.quantity
            parent.orderType = "LMT"
            parent.lmtPrice = order_request.limit_price or trigger_price
            parent.tif = order_request.time_in_force.value
            parent.outsideRth = order_request.outside_rth
            parent.transmit = False  # Don't transmit until brackets attached

            # PriceCondition: trigger when price crosses threshold
            # BUY: trigger when price <= trigger (price drops to entry)
            # SELL: trigger when price >= trigger (price rises to entry)
            condition = PriceCondition(
                price=trigger_price,
                conId=order_request.contract.conId,
                exch="SMART",
                isMore=not is_buy,  # BUY triggers on price <=, SELL on >=
            )
            parent.conditions = [condition]
            parent.conditionsIgnoreRth = True
            parent.conditionsCancelOrder = False

            # Place parent
            parent_trade = self.ib.placeOrder(order_request.contract, parent)
            parent_order_id = parent_trade.order.orderId
            self.active_orders[parent_order_id] = parent_trade

            # Create bracket children (SL/TP) attached to parent
            bracket_orders = self._create_bracket_orders(order_request, parent_order_id)
            for i, bracket_order in enumerate(bracket_orders):
                is_last = i == len(bracket_orders) - 1
                bracket_order.transmit = is_last  # Last child transmits all
                bracket_trade = self.ib.placeOrder(order_request.contract, bracket_order)
                self.active_orders[bracket_trade.order.orderId] = bracket_trade

            logger.info(
                "Conditional order placed: ID=%d, %s %s %s, trigger=$%.2f",
                parent_order_id,
                order_request.action,
                order_request.quantity,
                order_request.contract.symbol,
                trigger_price,
            )
            return int(parent_order_id)

        except Exception:
            logger.error("Failed to place conditional order", exc_info=True)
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

        # Determine tick size from symbol (if provided) for Error 110 prevention
        tick = (
            get_tick_size(order_request.symbol, order_request.stop_loss or 0)
            if order_request.symbol
            else 0.01
        )

        # Stop Loss (with tick size rounding to avoid Error 110)
        if order_request.stop_loss:
            if order_request.trailing_amount is not None:
                # Native IB trailing stop — IB tracks highest price server-side
                sl_order = Order()
                sl_order.action = opposite_action
                sl_order.totalQuantity = order_request.quantity
                sl_order.orderType = "TRAIL"
                sl_order.auxPrice = order_request.trailing_amount
                sl_order.parentId = parent_order_id
                sl_order.tif = bracket_tif
                sl_order.transmit = False
                bracket_orders.append(sl_order)
                logger.debug(
                    f"TRAIL SL order: trailing ${order_request.trailing_amount:.2f} (tif={bracket_tif})"
                )
            else:
                # Fixed stop order (existing behavior)
                sl_price = (
                    round_to_tick_size(order_request.stop_loss, tick) or order_request.stop_loss
                )
                sl_order = StopOrder(
                    action=opposite_action,
                    totalQuantity=order_request.quantity,
                    stopPrice=sl_price,
                )
                sl_order.parentId = parent_order_id
                sl_order.tif = bracket_tif
                sl_order.transmit = False
                bracket_orders.append(sl_order)
                logger.debug(
                    f"SL order: {order_request.stop_loss} -> {sl_price} (tick rounded, tif={bracket_tif})"
                )

        # Take Profit (with tick size rounding to avoid Error 110)
        if order_request.take_profit:
            tp_tick = (
                get_tick_size(order_request.symbol, order_request.take_profit)
                if order_request.symbol
                else tick
            )
            tp_price = (
                round_to_tick_size(order_request.take_profit, tp_tick) or order_request.take_profit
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

    def _validate_order_request(self, order_request: OrderRequest) -> None:
        """
        Validate order request before submission.

        Raises:
            IBKROrderValidationError: If validation fails with details.
            IBKRInsufficientFundsError: If buying power check fails.
        """
        from src.ibkr.exceptions import (
            IBKRInsufficientFundsError,
            IBKROrderValidationError,
        )

        validation_errors = []

        # Validate quantity
        if order_request.quantity <= 0:
            validation_errors.append(f"Quantity must be positive: {order_request.quantity}")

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
                validation_errors.append(f"Stop price must be positive: {order_request.stop_price}")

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
                                symbol=getattr(order_request.contract, "symbol", "Unknown"),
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

    def _on_order_error(self, reqId: int, errorCode: int, errorString: str, *args: Any) -> None:
        """IB errorEvent callback — capture rejection reasons per order."""
        if reqId > 0:
            self._last_error_messages[reqId] = f"Error {errorCode}: {errorString}"
            # Evict oldest entries if over limit
            if len(self._last_error_messages) > self._MAX_ERROR_MESSAGES:
                oldest_key = next(iter(self._last_error_messages))
                del self._last_error_messages[oldest_key]

    def _on_order_status(self, trade: Any) -> None:
        """IB orderStatusEvent callback — move terminal orders to completed."""
        _terminal = {"Filled", "Cancelled", "Inactive", "ApiCancelled"}
        try:
            oid = trade.order.orderId
            status = trade.orderStatus.status
            if status in _terminal and oid in self.active_orders:
                self.completed_orders.append(self.active_orders.pop(oid))
        except Exception:
            logger.debug("Order status event error", exc_info=True)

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
        tick_size: float = 0.01,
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
                order.lmtPrice = round_to_tick_size(new_limit_price, tick_size) or new_limit_price

            if new_stop_price is not None:
                order.auxPrice = round_to_tick_size(new_stop_price, tick_size) or new_stop_price

            # Bug #66: Guard against stale/disconnected IB object.
            # After reconnection, OrderManager.ib may reference the OLD
            # IB instance. placeOrder() on a dead socket can block, and
            # ib.sleep() on a stopped event loop can hang the main thread.
            if not self.ib.isConnected():
                logger.warning(
                    "Order %d modify skipped — IB not connected (stale reference?)",
                    order_id,
                )
                return False

            # Re-enviar orden modificada
            self.ib.placeOrder(trade.contract, order)

            # Allow time for IB async validation (50-200ms typical, up to 1s under load)
            # Bug #66: Re-check connection before sleep — 1100 can fire between
            # placeOrder and sleep, leaving ib.sleep() on a dying event loop.
            if self.ib.isConnected():
                self.ib.sleep(1.0)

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

    def modify_trailing_amount(self, order_id: int, new_amount: float) -> bool:
        """Modify auxPrice on an existing TRAIL order (tier change).

        Used by exit engine when trailing tier thresholds are crossed.
        IB recalculates the stop based on highest price and new trail amount.

        Args:
            order_id: The SL order ID (must be a TRAIL order)
            new_amount: New trailing amount in dollars

        Returns:
            True if modification submitted successfully
        """
        try:
            if order_id not in self.active_orders:
                logger.warning(f"TRAIL order {order_id} not in active orders")
                return False

            # Bug #66: Guard against stale IB reference (same as modify_order)
            if not self.ib.isConnected():
                logger.warning("TRAIL order %d modify skipped — IB not connected", order_id)
                return False

            trade = self.active_orders[order_id]
            trade.order.auxPrice = new_amount
            self.ib.placeOrder(trade.contract, trade.order)
            logger.info(f"TRAIL order {order_id} auxPrice modified to ${new_amount:.2f}")
            return True

        except Exception as e:
            logger.error(f"Failed to modify TRAIL order {order_id}: {e}")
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
        start = _time.time()

        while _time.time() - start < timeout:
            result = self.get_bracket_order_ids(parent_order_id)

            # Return as soon as we find the SL order (critical for protection)
            if result["sl_order_id"] is not None:
                elapsed = _time.time() - start
                logger.info(
                    f"Bracket IDs found in {elapsed:.1f}s: "
                    f"SL={result['sl_order_id']}, TP={result['tp_order_id']}"
                )
                return result

            # Process IB events to let new orders register
            try:
                self.ib.sleep(poll_interval)
            except Exception as e:
                logger.debug("ib.sleep fallback (bracket poll): %s", e)
                _time.sleep(poll_interval)  # Fallback when IB event loop unavailable

        # Timeout
        logger.warning(
            f"Bracket IDs not found for parent {parent_order_id} after {timeout}s timeout"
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
        start = _time.time()
        trade = self.active_orders.get(order_id)
        if not trade:
            logger.error(f"wait_for_fill: order {order_id} not found")
            return False

        while _time.time() - start < timeout:
            # Process IB events to receive status updates
            try:
                self.ib.sleep(poll_interval)
            except Exception as e:
                logger.debug("ib.sleep fallback (fill poll): %s", e)
                _time.sleep(poll_interval)  # Fallback when IB event loop unavailable

            status = trade.orderStatus.status
            if status == "Filled":
                logger.info(f"Order {order_id} filled in {_time.time() - start:.1f}s")
                return True

            # Terminal failure states
            if status in ("Cancelled", "Inactive", "ApiCancelled"):
                logger.warning(
                    f"Order {order_id} rejected: status={status} after {_time.time() - start:.1f}s"
                )
                return False

        # Timeout — check one more time
        status = trade.orderStatus.status
        if status == "Filled":
            return True

        logger.warning(f"Order {order_id} fill timeout ({timeout}s): status={status}")
        return False

    def get_real_commission(self, order_id: int, timeout: float = 2.0) -> float | None:
        """Extract real commission from IB fill reports.

        After a fill, IB sends commissionReport asynchronously (typically
        0.5-2s after fill).  This polls until the report arrives or timeout.

        Args:
            order_id: Parent order ID.
            timeout: Max seconds to wait for commission report.

        Returns:
            Total commission in USD, or None if no report received.
        """
        trade = self.active_orders.get(order_id)
        if not trade:
            for ct in self.completed_orders:
                if ct.order.orderId == order_id:
                    trade = ct
                    break
        if not trade:
            return None

        start = _time.time()
        while _time.time() - start < timeout:
            if trade.fills:
                total: float = float(
                    sum(
                        f.commissionReport.commission
                        for f in trade.fills
                        if f.commissionReport and f.commissionReport.commission < 1e6
                    )
                )
                if total > 0:
                    return total
            try:
                self.ib.sleep(0.3)
            except Exception as e:
                logger.debug("ib.sleep fallback (commission poll): %s", e)
                _time.sleep(0.3)

        # Final check after timeout
        if trade.fills:
            total = float(
                sum(
                    f.commissionReport.commission
                    for f in trade.fills
                    if f.commissionReport and f.commissionReport.commission < 1e6
                )
            )
            if total > 0:
                return total
        return None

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
            fill_time = trade.fills[-1].time if hasattr(trade.fills[-1], "time") else None

        # Crear OrderInfo
        order_info = OrderInfo(
            order_id=trade.order.orderId,
            contract=trade.contract,
            action=trade.order.action,
            quantity=trade.order.totalQuantity,
            order_type=trade.order.orderType,
            limit_price=trade.order.lmtPrice if hasattr(trade.order, "lmtPrice") else None,
            stop_price=trade.order.auxPrice if hasattr(trade.order, "auxPrice") else None,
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
                [fill.commissionReport.commission for fill in trade.fills if fill.commissionReport]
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

    def cancel_all_orders(self) -> None:
        """Cancel ALL open orders via IB global cancel.

        Single atomic call — no race window between individual cancels.
        Used by: --close-all, /pause, circuit breaker halt.
        """
        self.ib.reqGlobalCancel()
        logger.warning("[GLOBAL_CANCEL] All orders cancelled via IB reqGlobalCancel()")

    def __repr__(self) -> str:
        return f"OrderManager(account={self.account_id}, active_orders={len(self.active_orders)})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")

    print("=" * 70)
    print("ORDER MANAGER - Example")
    print("=" * 70)

    if not IB_ASYNC_AVAILABLE:
        print("\n❌ ib-async not installed")
        print("   Install with: pip install ib-async")
        sys.exit(1)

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
