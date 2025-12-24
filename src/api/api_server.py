"""
REST API Server for Trading Bot Control

Provides HTTP endpoints for:
- Portfolio monitoring
- Order management
- Position tracking
- Trade history
- Backtesting
- Alerts and notifications
- System health
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Callable
from datetime import datetime, timedelta
from enum import Enum
import json
import hashlib
import hmac
import secrets
import time
from functools import wraps


class OrderSide(Enum):
    """Order side enumeration."""
    BUY = "buy"
    SELL = "sell"


class OrderType(Enum):
    """Order type enumeration."""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class OrderStatus(Enum):
    """Order status enumeration."""
    PENDING = "pending"
    SUBMITTED = "submitted"
    PARTIAL = "partial"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class TimeInForce(Enum):
    """Time in force enumeration."""
    DAY = "day"
    GTC = "gtc"  # Good till cancelled
    IOC = "ioc"  # Immediate or cancel
    FOK = "fok"  # Fill or kill


@dataclass
class APIConfig:
    """Configuration for the REST API server."""
    host: str = "0.0.0.0"
    port: int = 8080
    debug: bool = False
    api_key_required: bool = True
    rate_limit_requests: int = 100
    rate_limit_window_seconds: int = 60
    cors_origins: List[str] = field(default_factory=lambda: ["*"])
    max_request_size_mb: int = 10
    request_timeout_seconds: int = 30
    enable_swagger: bool = True
    log_requests: bool = True


@dataclass
class APIResponse:
    """Standard API response wrapper."""
    success: bool
    data: Optional[Any] = None
    error: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)
    request_id: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "timestamp": self.timestamp.isoformat(),
            "request_id": self.request_id,
        }


@dataclass
class OrderRequest:
    """Request to submit an order."""
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: float
    price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: TimeInForce = TimeInForce.DAY
    client_order_id: Optional[str] = None
    notes: Optional[str] = None

    def validate(self) -> List[str]:
        """Validate order request."""
        errors = []
        if not self.symbol:
            errors.append("Symbol is required")
        if self.quantity <= 0:
            errors.append("Quantity must be positive")
        if self.order_type in [OrderType.LIMIT, OrderType.STOP_LIMIT] and self.price is None:
            errors.append("Price required for limit orders")
        if self.order_type in [OrderType.STOP, OrderType.STOP_LIMIT] and self.stop_price is None:
            errors.append("Stop price required for stop orders")
        return errors


@dataclass
class PositionResponse:
    """Position information response."""
    symbol: str
    quantity: float
    average_cost: float
    current_price: float
    market_value: float
    unrealized_pnl: float
    unrealized_pnl_percent: float
    realized_pnl: float
    opened_at: datetime
    last_updated: datetime

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "quantity": self.quantity,
            "average_cost": self.average_cost,
            "current_price": self.current_price,
            "market_value": self.market_value,
            "unrealized_pnl": self.unrealized_pnl,
            "unrealized_pnl_percent": self.unrealized_pnl_percent,
            "realized_pnl": self.realized_pnl,
            "opened_at": self.opened_at.isoformat(),
            "last_updated": self.last_updated.isoformat(),
        }


@dataclass
class PortfolioResponse:
    """Portfolio summary response."""
    total_value: float
    cash_balance: float
    positions_value: float
    unrealized_pnl: float
    realized_pnl: float
    day_pnl: float
    day_pnl_percent: float
    positions: List[PositionResponse]
    buying_power: float
    margin_used: float
    margin_available: float

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "total_value": self.total_value,
            "cash_balance": self.cash_balance,
            "positions_value": self.positions_value,
            "unrealized_pnl": self.unrealized_pnl,
            "realized_pnl": self.realized_pnl,
            "day_pnl": self.day_pnl,
            "day_pnl_percent": self.day_pnl_percent,
            "positions": [p.to_dict() for p in self.positions],
            "buying_power": self.buying_power,
            "margin_used": self.margin_used,
            "margin_available": self.margin_available,
        }


@dataclass
class TradeHistoryResponse:
    """Trade history entry."""
    trade_id: str
    symbol: str
    side: str
    quantity: float
    price: float
    total_value: float
    commission: float
    executed_at: datetime
    order_id: str
    strategy: Optional[str] = None
    pnl: Optional[float] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "trade_id": self.trade_id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "price": self.price,
            "total_value": self.total_value,
            "commission": self.commission,
            "executed_at": self.executed_at.isoformat(),
            "order_id": self.order_id,
            "strategy": self.strategy,
            "pnl": self.pnl,
        }


@dataclass
class AlertRequest:
    """Alert configuration request."""
    alert_type: str  # price, pnl, drawdown, volume
    symbol: Optional[str] = None
    condition: str = "above"  # above, below, crosses
    threshold: float = 0.0
    notify_email: bool = False
    notify_telegram: bool = True
    notify_webhook: Optional[str] = None
    expires_at: Optional[datetime] = None
    notes: Optional[str] = None


@dataclass
class BacktestRequest:
    """Backtest configuration request."""
    strategy: str
    symbols: List[str]
    start_date: datetime
    end_date: datetime
    initial_capital: float = 100000.0
    parameters: Dict[str, Any] = field(default_factory=dict)
    commission: float = 0.001
    slippage: float = 0.001


@dataclass
class BacktestResponse:
    """Backtest results response."""
    strategy: str
    total_return: float
    annual_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    total_trades: int
    profit_factor: float
    avg_trade_pnl: float
    equity_curve: List[Dict]
    trades: List[Dict]

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "strategy": self.strategy,
            "total_return": self.total_return,
            "annual_return": self.annual_return,
            "sharpe_ratio": self.sharpe_ratio,
            "max_drawdown": self.max_drawdown,
            "win_rate": self.win_rate,
            "total_trades": self.total_trades,
            "profit_factor": self.profit_factor,
            "avg_trade_pnl": self.avg_trade_pnl,
            "equity_curve": self.equity_curve,
            "trades": self.trades,
        }


@dataclass
class HealthResponse:
    """System health response."""
    status: str  # healthy, degraded, unhealthy
    uptime_seconds: float
    version: str
    components: Dict[str, str]
    last_heartbeat: datetime
    memory_usage_mb: float
    cpu_usage_percent: float
    active_connections: int
    pending_orders: int
    open_positions: int

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "status": self.status,
            "uptime_seconds": self.uptime_seconds,
            "version": self.version,
            "components": self.components,
            "last_heartbeat": self.last_heartbeat.isoformat(),
            "memory_usage_mb": self.memory_usage_mb,
            "cpu_usage_percent": self.cpu_usage_percent,
            "active_connections": self.active_connections,
            "pending_orders": self.pending_orders,
            "open_positions": self.open_positions,
        }


class RateLimiter:
    """Simple rate limiter for API requests."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: Dict[str, List[float]] = {}

    def is_allowed(self, client_id: str) -> bool:
        """Check if request is allowed."""
        now = time.time()
        if client_id not in self._requests:
            self._requests[client_id] = []

        # Clean old requests
        self._requests[client_id] = [
            ts for ts in self._requests[client_id]
            if now - ts < self.window_seconds
        ]

        # Check limit
        if len(self._requests[client_id]) >= self.max_requests:
            return False

        # Record request
        self._requests[client_id].append(now)
        return True

    def get_remaining(self, client_id: str) -> int:
        """Get remaining requests for client."""
        now = time.time()
        if client_id not in self._requests:
            return self.max_requests

        valid_requests = [
            ts for ts in self._requests[client_id]
            if now - ts < self.window_seconds
        ]
        return max(0, self.max_requests - len(valid_requests))

    def reset(self, client_id: str):
        """Reset rate limit for client."""
        if client_id in self._requests:
            del self._requests[client_id]


class APIKeyManager:
    """Manage API keys for authentication."""

    def __init__(self):
        self._keys: Dict[str, Dict] = {}

    def create_key(self, name: str, permissions: List[str] = None) -> str:
        """Create a new API key."""
        key = secrets.token_urlsafe(32)
        key_hash = hashlib.sha256(key.encode()).hexdigest()
        self._keys[key_hash] = {
            "name": name,
            "permissions": permissions or ["read"],
            "created_at": datetime.now(),
            "last_used": None,
            "active": True,
        }
        return key

    def validate_key(self, key: str) -> Optional[Dict]:
        """Validate an API key and return its metadata."""
        key_hash = hashlib.sha256(key.encode()).hexdigest()
        if key_hash in self._keys and self._keys[key_hash]["active"]:
            self._keys[key_hash]["last_used"] = datetime.now()
            return self._keys[key_hash]
        return None

    def has_permission(self, key: str, permission: str) -> bool:
        """Check if key has specific permission."""
        metadata = self.validate_key(key)
        if not metadata:
            return False
        return permission in metadata["permissions"] or "admin" in metadata["permissions"]

    def revoke_key(self, key: str) -> bool:
        """Revoke an API key."""
        key_hash = hashlib.sha256(key.encode()).hexdigest()
        if key_hash in self._keys:
            self._keys[key_hash]["active"] = False
            return True
        return False

    def list_keys(self) -> List[Dict]:
        """List all API keys (without the actual key values)."""
        return [
            {
                "name": meta["name"],
                "permissions": meta["permissions"],
                "created_at": meta["created_at"].isoformat(),
                "last_used": meta["last_used"].isoformat() if meta["last_used"] else None,
                "active": meta["active"],
            }
            for meta in self._keys.values()
        ]


class TradingAPI:
    """
    REST API server for trading bot control.

    Provides endpoints for:
    - Portfolio monitoring
    - Order management
    - Position tracking
    - Trade history
    - Backtesting
    - Alerts
    - System health
    """

    def __init__(self, config: APIConfig = None):
        """
        Initialize trading API.

        Args:
            config: API configuration
        """
        self.config = config or APIConfig()
        self.rate_limiter = RateLimiter(
            self.config.rate_limit_requests,
            self.config.rate_limit_window_seconds
        )
        self.key_manager = APIKeyManager()
        self._start_time = datetime.now()
        self._version = "2.1.0"

        # Internal state (would be connected to actual trading engine)
        self._orders: Dict[str, Dict] = {}
        self._positions: Dict[str, Dict] = {}
        self._trades: List[Dict] = []
        self._alerts: Dict[str, Dict] = {}
        self._portfolio = {
            "cash": 100000.0,
            "initial_value": 100000.0,
        }

        # Route registry
        self._routes: Dict[str, Dict] = {}
        self._register_routes()

    def _register_routes(self):
        """Register all API routes."""
        # Health
        self._routes["GET /health"] = {
            "handler": self.get_health,
            "permissions": [],
            "description": "Get system health status",
        }
        self._routes["GET /version"] = {
            "handler": self.get_version,
            "permissions": [],
            "description": "Get API version",
        }

        # Portfolio
        self._routes["GET /portfolio"] = {
            "handler": self.get_portfolio,
            "permissions": ["read"],
            "description": "Get portfolio summary",
        }
        self._routes["GET /positions"] = {
            "handler": self.get_positions,
            "permissions": ["read"],
            "description": "Get all positions",
        }
        self._routes["GET /positions/{symbol}"] = {
            "handler": self.get_position,
            "permissions": ["read"],
            "description": "Get position for symbol",
        }

        # Orders
        self._routes["GET /orders"] = {
            "handler": self.get_orders,
            "permissions": ["read"],
            "description": "Get all orders",
        }
        self._routes["GET /orders/{order_id}"] = {
            "handler": self.get_order,
            "permissions": ["read"],
            "description": "Get order by ID",
        }
        self._routes["POST /orders"] = {
            "handler": self.submit_order,
            "permissions": ["trade"],
            "description": "Submit new order",
        }
        self._routes["DELETE /orders/{order_id}"] = {
            "handler": self.cancel_order,
            "permissions": ["trade"],
            "description": "Cancel order",
        }

        # Trades
        self._routes["GET /trades"] = {
            "handler": self.get_trades,
            "permissions": ["read"],
            "description": "Get trade history",
        }
        self._routes["GET /trades/{trade_id}"] = {
            "handler": self.get_trade,
            "permissions": ["read"],
            "description": "Get trade by ID",
        }

        # Alerts
        self._routes["GET /alerts"] = {
            "handler": self.get_alerts,
            "permissions": ["read"],
            "description": "Get all alerts",
        }
        self._routes["POST /alerts"] = {
            "handler": self.create_alert,
            "permissions": ["write"],
            "description": "Create new alert",
        }
        self._routes["DELETE /alerts/{alert_id}"] = {
            "handler": self.delete_alert,
            "permissions": ["write"],
            "description": "Delete alert",
        }

        # Backtest
        self._routes["POST /backtest"] = {
            "handler": self.run_backtest,
            "permissions": ["read"],
            "description": "Run backtest",
        }

        # Market Data
        self._routes["GET /market/{symbol}"] = {
            "handler": self.get_market_data,
            "permissions": ["read"],
            "description": "Get market data for symbol",
        }
        self._routes["GET /market/{symbol}/quote"] = {
            "handler": self.get_quote,
            "permissions": ["read"],
            "description": "Get quote for symbol",
        }

        # Strategies
        self._routes["GET /strategies"] = {
            "handler": self.get_strategies,
            "permissions": ["read"],
            "description": "Get available strategies",
        }
        self._routes["POST /strategies/{strategy}/start"] = {
            "handler": self.start_strategy,
            "permissions": ["trade"],
            "description": "Start a strategy",
        }
        self._routes["POST /strategies/{strategy}/stop"] = {
            "handler": self.stop_strategy,
            "permissions": ["trade"],
            "description": "Stop a strategy",
        }

    def handle_request(
        self,
        method: str,
        path: str,
        body: Optional[Dict] = None,
        headers: Optional[Dict] = None,
        params: Optional[Dict] = None,
    ) -> APIResponse:
        """
        Handle an incoming API request.

        Args:
            method: HTTP method
            path: Request path
            body: Request body (for POST/PUT)
            headers: Request headers
            params: Query parameters

        Returns:
            APIResponse with result
        """
        request_id = secrets.token_hex(8)
        headers = headers or {}
        params = params or {}

        # Extract API key
        api_key = headers.get("X-API-Key") or headers.get("Authorization", "").replace("Bearer ", "")

        # Check rate limit
        client_id = api_key or headers.get("X-Forwarded-For", "unknown")
        if not self.rate_limiter.is_allowed(client_id):
            return APIResponse(
                success=False,
                error="Rate limit exceeded",
                request_id=request_id,
            )

        # Find matching route
        route_key, path_params = self._match_route(method, path)
        if not route_key:
            return APIResponse(
                success=False,
                error=f"Route not found: {method} {path}",
                request_id=request_id,
            )

        route = self._routes[route_key]

        # Check authentication if required
        if route["permissions"] and self.config.api_key_required:
            if not api_key:
                return APIResponse(
                    success=False,
                    error="API key required",
                    request_id=request_id,
                )
            key_meta = self.key_manager.validate_key(api_key)
            if not key_meta:
                return APIResponse(
                    success=False,
                    error="Invalid API key",
                    request_id=request_id,
                )
            # Check permissions
            for perm in route["permissions"]:
                if not self.key_manager.has_permission(api_key, perm):
                    return APIResponse(
                        success=False,
                        error=f"Missing permission: {perm}",
                        request_id=request_id,
                    )

        # Call handler
        try:
            result = route["handler"](
                body=body,
                params={**params, **path_params},
            )
            return APIResponse(
                success=True,
                data=result,
                request_id=request_id,
            )
        except ValueError as e:
            return APIResponse(
                success=False,
                error=str(e),
                request_id=request_id,
            )
        except Exception as e:
            return APIResponse(
                success=False,
                error=f"Internal error: {str(e)}",
                request_id=request_id,
            )

    def _match_route(self, method: str, path: str) -> tuple:
        """Match request to route and extract path parameters."""
        # Try exact match first
        route_key = f"{method} {path}"
        if route_key in self._routes:
            return route_key, {}

        # Try pattern matching
        path_parts = path.strip("/").split("/")
        for key in self._routes:
            key_method, key_path = key.split(" ", 1)
            if key_method != method:
                continue

            key_parts = key_path.strip("/").split("/")
            if len(key_parts) != len(path_parts):
                continue

            params = {}
            match = True
            for key_part, path_part in zip(key_parts, path_parts):
                if key_part.startswith("{") and key_part.endswith("}"):
                    param_name = key_part[1:-1]
                    params[param_name] = path_part
                elif key_part != path_part:
                    match = False
                    break

            if match:
                return key, params

        return None, {}

    # Health endpoints

    def get_health(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get system health status."""
        uptime = (datetime.now() - self._start_time).total_seconds()
        return HealthResponse(
            status="healthy",
            uptime_seconds=uptime,
            version=self._version,
            components={
                "database": "healthy",
                "broker": "healthy",
                "market_data": "healthy",
            },
            last_heartbeat=datetime.now(),
            memory_usage_mb=0.0,  # Would get actual value
            cpu_usage_percent=0.0,  # Would get actual value
            active_connections=1,
            pending_orders=len([o for o in self._orders.values() if o["status"] == "pending"]),
            open_positions=len(self._positions),
        ).to_dict()

    def get_version(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get API version."""
        return {
            "version": self._version,
            "api_version": "v1",
            "build_date": "2024-12-24",
        }

    # Portfolio endpoints

    def get_portfolio(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get portfolio summary."""
        positions_value = sum(
            p["quantity"] * p["current_price"]
            for p in self._positions.values()
        )
        total_value = self._portfolio["cash"] + positions_value
        unrealized_pnl = sum(
            p["quantity"] * (p["current_price"] - p["average_cost"])
            for p in self._positions.values()
        )
        day_pnl = unrealized_pnl * 0.1  # Simplified

        return PortfolioResponse(
            total_value=total_value,
            cash_balance=self._portfolio["cash"],
            positions_value=positions_value,
            unrealized_pnl=unrealized_pnl,
            realized_pnl=0.0,
            day_pnl=day_pnl,
            day_pnl_percent=(day_pnl / total_value * 100) if total_value > 0 else 0.0,
            positions=[self._position_to_response(p) for p in self._positions.values()],
            buying_power=self._portfolio["cash"] * 2,  # 2x margin
            margin_used=positions_value * 0.5,
            margin_available=self._portfolio["cash"],
        ).to_dict()

    def get_positions(self, body: Dict = None, params: Dict = None) -> List[Dict]:
        """Get all positions."""
        return [self._position_to_response(p).to_dict() for p in self._positions.values()]

    def get_position(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get position for symbol."""
        symbol = params.get("symbol")
        if symbol not in self._positions:
            raise ValueError(f"No position for {symbol}")
        return self._position_to_response(self._positions[symbol]).to_dict()

    def _position_to_response(self, position: Dict) -> PositionResponse:
        """Convert internal position to response."""
        market_value = position["quantity"] * position["current_price"]
        unrealized_pnl = position["quantity"] * (position["current_price"] - position["average_cost"])
        return PositionResponse(
            symbol=position["symbol"],
            quantity=position["quantity"],
            average_cost=position["average_cost"],
            current_price=position["current_price"],
            market_value=market_value,
            unrealized_pnl=unrealized_pnl,
            unrealized_pnl_percent=(unrealized_pnl / (position["quantity"] * position["average_cost"]) * 100)
                if position["quantity"] > 0 else 0.0,
            realized_pnl=position.get("realized_pnl", 0.0),
            opened_at=position.get("opened_at", datetime.now()),
            last_updated=position.get("last_updated", datetime.now()),
        )

    # Order endpoints

    def get_orders(self, body: Dict = None, params: Dict = None) -> List[Dict]:
        """Get all orders."""
        status_filter = params.get("status")
        orders = list(self._orders.values())
        if status_filter:
            orders = [o for o in orders if o["status"] == status_filter]
        return orders

    def get_order(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get order by ID."""
        order_id = params.get("order_id")
        if order_id not in self._orders:
            raise ValueError(f"Order not found: {order_id}")
        return self._orders[order_id]

    def submit_order(self, body: Dict = None, params: Dict = None) -> Dict:
        """Submit a new order."""
        if not body:
            raise ValueError("Order details required")

        # Validate required fields
        required = ["symbol", "side", "order_type", "quantity"]
        for field in required:
            if field not in body:
                raise ValueError(f"Missing required field: {field}")

        # Create order
        order_id = secrets.token_hex(8)
        order = {
            "order_id": order_id,
            "symbol": body["symbol"],
            "side": body["side"],
            "order_type": body["order_type"],
            "quantity": body["quantity"],
            "price": body.get("price"),
            "stop_price": body.get("stop_price"),
            "time_in_force": body.get("time_in_force", "day"),
            "status": "pending",
            "filled_quantity": 0,
            "average_fill_price": None,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }

        self._orders[order_id] = order

        # Simulate immediate fill for market orders
        if body["order_type"] == "market":
            self._fill_order(order_id, body.get("price", 100.0))

        return order

    def cancel_order(self, body: Dict = None, params: Dict = None) -> Dict:
        """Cancel an order."""
        order_id = params.get("order_id")
        if order_id not in self._orders:
            raise ValueError(f"Order not found: {order_id}")

        order = self._orders[order_id]
        if order["status"] in ["filled", "cancelled"]:
            raise ValueError(f"Cannot cancel order in status: {order['status']}")

        order["status"] = "cancelled"
        order["updated_at"] = datetime.now().isoformat()
        return order

    def _fill_order(self, order_id: str, fill_price: float):
        """Simulate order fill."""
        order = self._orders[order_id]
        order["status"] = "filled"
        order["filled_quantity"] = order["quantity"]
        order["average_fill_price"] = fill_price
        order["updated_at"] = datetime.now().isoformat()

        # Update position
        symbol = order["symbol"]
        quantity = order["quantity"] if order["side"] == "buy" else -order["quantity"]

        if symbol in self._positions:
            pos = self._positions[symbol]
            new_qty = pos["quantity"] + quantity
            if new_qty == 0:
                del self._positions[symbol]
            else:
                if quantity > 0:
                    # Average cost for buys
                    total_cost = pos["quantity"] * pos["average_cost"] + quantity * fill_price
                    pos["average_cost"] = total_cost / new_qty
                pos["quantity"] = new_qty
                pos["last_updated"] = datetime.now()
        elif quantity > 0:
            self._positions[symbol] = {
                "symbol": symbol,
                "quantity": quantity,
                "average_cost": fill_price,
                "current_price": fill_price,
                "opened_at": datetime.now(),
                "last_updated": datetime.now(),
            }

        # Update cash
        self._portfolio["cash"] -= quantity * fill_price

        # Record trade
        self._trades.append({
            "trade_id": secrets.token_hex(8),
            "order_id": order_id,
            "symbol": symbol,
            "side": order["side"],
            "quantity": abs(quantity),
            "price": fill_price,
            "total_value": abs(quantity) * fill_price,
            "commission": abs(quantity) * fill_price * 0.001,
            "executed_at": datetime.now().isoformat(),
        })

    # Trade history endpoints

    def get_trades(self, body: Dict = None, params: Dict = None) -> List[Dict]:
        """Get trade history."""
        symbol_filter = params.get("symbol")
        limit = int(params.get("limit", 100))

        trades = self._trades.copy()
        if symbol_filter:
            trades = [t for t in trades if t["symbol"] == symbol_filter]

        return trades[-limit:]

    def get_trade(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get trade by ID."""
        trade_id = params.get("trade_id")
        for trade in self._trades:
            if trade["trade_id"] == trade_id:
                return trade
        raise ValueError(f"Trade not found: {trade_id}")

    # Alert endpoints

    def get_alerts(self, body: Dict = None, params: Dict = None) -> List[Dict]:
        """Get all alerts."""
        return list(self._alerts.values())

    def create_alert(self, body: Dict = None, params: Dict = None) -> Dict:
        """Create a new alert."""
        if not body:
            raise ValueError("Alert details required")

        alert_id = secrets.token_hex(8)
        alert = {
            "alert_id": alert_id,
            "alert_type": body.get("alert_type", "price"),
            "symbol": body.get("symbol"),
            "condition": body.get("condition", "above"),
            "threshold": body.get("threshold", 0.0),
            "notify_email": body.get("notify_email", False),
            "notify_telegram": body.get("notify_telegram", True),
            "created_at": datetime.now().isoformat(),
            "triggered": False,
            "triggered_at": None,
        }

        self._alerts[alert_id] = alert
        return alert

    def delete_alert(self, body: Dict = None, params: Dict = None) -> Dict:
        """Delete an alert."""
        alert_id = params.get("alert_id")
        if alert_id not in self._alerts:
            raise ValueError(f"Alert not found: {alert_id}")

        alert = self._alerts.pop(alert_id)
        return {"deleted": True, "alert_id": alert_id}

    # Backtest endpoint

    def run_backtest(self, body: Dict = None, params: Dict = None) -> Dict:
        """Run a backtest."""
        if not body:
            raise ValueError("Backtest configuration required")

        # Simplified backtest result
        import random

        total_return = random.uniform(-10, 30)
        sharpe = random.uniform(0.5, 2.5)

        return BacktestResponse(
            strategy=body.get("strategy", "unknown"),
            total_return=total_return,
            annual_return=total_return * 4,  # Simplified annualization
            sharpe_ratio=sharpe,
            max_drawdown=random.uniform(5, 20),
            win_rate=random.uniform(40, 60),
            total_trades=random.randint(50, 200),
            profit_factor=random.uniform(1.0, 2.5),
            avg_trade_pnl=total_return / 100,
            equity_curve=[],
            trades=[],
        ).to_dict()

    # Market data endpoints

    def get_market_data(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get market data for symbol."""
        symbol = params.get("symbol")
        return {
            "symbol": symbol,
            "last_price": 100.0,
            "bid": 99.95,
            "ask": 100.05,
            "volume": 1000000,
            "open": 99.0,
            "high": 101.0,
            "low": 98.5,
            "close": 100.0,
            "change": 1.0,
            "change_percent": 1.01,
            "timestamp": datetime.now().isoformat(),
        }

    def get_quote(self, body: Dict = None, params: Dict = None) -> Dict:
        """Get quote for symbol."""
        symbol = params.get("symbol")
        return {
            "symbol": symbol,
            "bid": 99.95,
            "bid_size": 100,
            "ask": 100.05,
            "ask_size": 150,
            "last": 100.0,
            "last_size": 50,
            "timestamp": datetime.now().isoformat(),
        }

    # Strategy endpoints

    def get_strategies(self, body: Dict = None, params: Dict = None) -> List[Dict]:
        """Get available strategies."""
        return [
            {
                "name": "momentum",
                "description": "Momentum-based trading strategy",
                "status": "stopped",
                "symbols": ["AAPL", "MSFT", "GOOGL"],
            },
            {
                "name": "mean_reversion",
                "description": "Mean reversion strategy",
                "status": "stopped",
                "symbols": ["SPY", "QQQ"],
            },
            {
                "name": "pairs_trading",
                "description": "Statistical arbitrage pairs trading",
                "status": "stopped",
                "symbols": ["KO-PEP", "XOM-CVX"],
            },
        ]

    def start_strategy(self, body: Dict = None, params: Dict = None) -> Dict:
        """Start a strategy."""
        strategy = params.get("strategy")
        return {
            "strategy": strategy,
            "status": "running",
            "started_at": datetime.now().isoformat(),
        }

    def stop_strategy(self, body: Dict = None, params: Dict = None) -> Dict:
        """Stop a strategy."""
        strategy = params.get("strategy")
        return {
            "strategy": strategy,
            "status": "stopped",
            "stopped_at": datetime.now().isoformat(),
        }

    # Utility methods

    def get_routes(self) -> List[Dict]:
        """Get all registered routes."""
        return [
            {
                "method": key.split(" ")[0],
                "path": key.split(" ")[1],
                "description": route["description"],
                "permissions": route["permissions"],
            }
            for key, route in self._routes.items()
        ]

    def create_api_key(self, name: str, permissions: List[str] = None) -> str:
        """Create a new API key."""
        return self.key_manager.create_key(name, permissions)

    def update_position_price(self, symbol: str, price: float):
        """Update position's current price."""
        if symbol in self._positions:
            self._positions[symbol]["current_price"] = price
            self._positions[symbol]["last_updated"] = datetime.now()

    def set_cash(self, amount: float):
        """Set cash balance."""
        self._portfolio["cash"] = amount
