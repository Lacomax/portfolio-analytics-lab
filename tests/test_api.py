"""
Comprehensive tests for REST API module.
"""

import pytest
from datetime import datetime, timedelta
from src.api.api_server import (
    TradingAPI,
    APIConfig,
    APIResponse,
    OrderRequest,
    OrderSide,
    OrderType,
    OrderStatus,
    TimeInForce,
    PositionResponse,
    PortfolioResponse,
    TradeHistoryResponse,
    AlertRequest,
    BacktestRequest,
    BacktestResponse,
    HealthResponse,
    RateLimiter,
    APIKeyManager,
)


class TestAPIConfig:
    """Tests for APIConfig."""

    def test_default_config(self):
        """Test default configuration values."""
        config = APIConfig()
        assert config.host == "0.0.0.0"
        assert config.port == 8080
        assert config.debug is False
        assert config.api_key_required is True
        assert config.rate_limit_requests == 100
        assert config.rate_limit_window_seconds == 60

    def test_custom_config(self):
        """Test custom configuration."""
        config = APIConfig(
            host="127.0.0.1",
            port=9000,
            debug=True,
            rate_limit_requests=50,
        )
        assert config.host == "127.0.0.1"
        assert config.port == 9000
        assert config.debug is True
        assert config.rate_limit_requests == 50

    def test_cors_origins_default(self):
        """Test CORS origins default."""
        config = APIConfig()
        assert config.cors_origins == ["*"]

    def test_cors_origins_custom(self):
        """Test custom CORS origins."""
        config = APIConfig(cors_origins=["http://localhost:3000"])
        assert "http://localhost:3000" in config.cors_origins


class TestAPIResponse:
    """Tests for APIResponse."""

    def test_success_response(self):
        """Test successful response creation."""
        response = APIResponse(success=True, data={"key": "value"})
        assert response.success is True
        assert response.data == {"key": "value"}
        assert response.error is None

    def test_error_response(self):
        """Test error response creation."""
        response = APIResponse(success=False, error="Something went wrong")
        assert response.success is False
        assert response.error == "Something went wrong"

    def test_to_dict(self):
        """Test conversion to dictionary."""
        response = APIResponse(
            success=True,
            data={"test": 123},
            request_id="abc123",
        )
        result = response.to_dict()
        assert result["success"] is True
        assert result["data"] == {"test": 123}
        assert result["request_id"] == "abc123"
        assert "timestamp" in result

    def test_timestamp_default(self):
        """Test timestamp is set by default."""
        response = APIResponse(success=True)
        assert isinstance(response.timestamp, datetime)


class TestOrderRequest:
    """Tests for OrderRequest."""

    def test_market_order_valid(self):
        """Test valid market order."""
        order = OrderRequest(
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=100,
        )
        errors = order.validate()
        assert len(errors) == 0

    def test_limit_order_valid(self):
        """Test valid limit order."""
        order = OrderRequest(
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=100,
            price=150.0,
        )
        errors = order.validate()
        assert len(errors) == 0

    def test_limit_order_missing_price(self):
        """Test limit order without price."""
        order = OrderRequest(
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=100,
        )
        errors = order.validate()
        assert "Price required for limit orders" in errors

    def test_stop_order_missing_stop_price(self):
        """Test stop order without stop price."""
        order = OrderRequest(
            symbol="AAPL",
            side=OrderSide.SELL,
            order_type=OrderType.STOP,
            quantity=100,
        )
        errors = order.validate()
        assert "Stop price required for stop orders" in errors

    def test_missing_symbol(self):
        """Test order without symbol."""
        order = OrderRequest(
            symbol="",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=100,
        )
        errors = order.validate()
        assert "Symbol is required" in errors

    def test_invalid_quantity(self):
        """Test order with invalid quantity."""
        order = OrderRequest(
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0,
        )
        errors = order.validate()
        assert "Quantity must be positive" in errors

    def test_negative_quantity(self):
        """Test order with negative quantity."""
        order = OrderRequest(
            symbol="AAPL",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=-10,
        )
        errors = order.validate()
        assert "Quantity must be positive" in errors


class TestPositionResponse:
    """Tests for PositionResponse."""

    def test_position_to_dict(self):
        """Test position conversion to dict."""
        position = PositionResponse(
            symbol="AAPL",
            quantity=100,
            average_cost=150.0,
            current_price=155.0,
            market_value=15500.0,
            unrealized_pnl=500.0,
            unrealized_pnl_percent=3.33,
            realized_pnl=0.0,
            opened_at=datetime.now(),
            last_updated=datetime.now(),
        )
        result = position.to_dict()
        assert result["symbol"] == "AAPL"
        assert result["quantity"] == 100
        assert result["market_value"] == 15500.0

    def test_position_pnl_calculation(self):
        """Test PnL values in position."""
        position = PositionResponse(
            symbol="MSFT",
            quantity=50,
            average_cost=300.0,
            current_price=290.0,
            market_value=14500.0,
            unrealized_pnl=-500.0,
            unrealized_pnl_percent=-3.33,
            realized_pnl=100.0,
            opened_at=datetime.now(),
            last_updated=datetime.now(),
        )
        assert position.unrealized_pnl < 0
        assert position.realized_pnl > 0


class TestPortfolioResponse:
    """Tests for PortfolioResponse."""

    def test_portfolio_to_dict(self):
        """Test portfolio conversion to dict."""
        portfolio = PortfolioResponse(
            total_value=100000.0,
            cash_balance=50000.0,
            positions_value=50000.0,
            unrealized_pnl=1000.0,
            realized_pnl=500.0,
            day_pnl=200.0,
            day_pnl_percent=0.2,
            positions=[],
            buying_power=100000.0,
            margin_used=25000.0,
            margin_available=75000.0,
        )
        result = portfolio.to_dict()
        assert result["total_value"] == 100000.0
        assert result["positions"] == []

    def test_portfolio_with_positions(self):
        """Test portfolio with positions."""
        position = PositionResponse(
            symbol="AAPL",
            quantity=100,
            average_cost=150.0,
            current_price=155.0,
            market_value=15500.0,
            unrealized_pnl=500.0,
            unrealized_pnl_percent=3.33,
            realized_pnl=0.0,
            opened_at=datetime.now(),
            last_updated=datetime.now(),
        )
        portfolio = PortfolioResponse(
            total_value=100000.0,
            cash_balance=84500.0,
            positions_value=15500.0,
            unrealized_pnl=500.0,
            realized_pnl=0.0,
            day_pnl=100.0,
            day_pnl_percent=0.1,
            positions=[position],
            buying_power=100000.0,
            margin_used=7750.0,
            margin_available=84500.0,
        )
        result = portfolio.to_dict()
        assert len(result["positions"]) == 1
        assert result["positions"][0]["symbol"] == "AAPL"


class TestTradeHistoryResponse:
    """Tests for TradeHistoryResponse."""

    def test_trade_to_dict(self):
        """Test trade conversion to dict."""
        trade = TradeHistoryResponse(
            trade_id="trade123",
            symbol="AAPL",
            side="buy",
            quantity=100,
            price=150.0,
            total_value=15000.0,
            commission=15.0,
            executed_at=datetime.now(),
            order_id="order123",
            strategy="momentum",
            pnl=None,
        )
        result = trade.to_dict()
        assert result["trade_id"] == "trade123"
        assert result["symbol"] == "AAPL"
        assert result["commission"] == 15.0


class TestBacktestResponse:
    """Tests for BacktestResponse."""

    def test_backtest_to_dict(self):
        """Test backtest result conversion."""
        result = BacktestResponse(
            strategy="momentum",
            total_return=15.5,
            annual_return=62.0,
            sharpe_ratio=1.8,
            max_drawdown=10.5,
            win_rate=55.0,
            total_trades=120,
            profit_factor=1.5,
            avg_trade_pnl=0.13,
            equity_curve=[],
            trades=[],
        )
        data = result.to_dict()
        assert data["strategy"] == "momentum"
        assert data["sharpe_ratio"] == 1.8


class TestHealthResponse:
    """Tests for HealthResponse."""

    def test_health_to_dict(self):
        """Test health response conversion."""
        health = HealthResponse(
            status="healthy",
            uptime_seconds=3600.0,
            version="2.1.0",
            components={"database": "healthy", "broker": "healthy"},
            last_heartbeat=datetime.now(),
            memory_usage_mb=256.0,
            cpu_usage_percent=15.0,
            active_connections=5,
            pending_orders=2,
            open_positions=3,
        )
        result = health.to_dict()
        assert result["status"] == "healthy"
        assert result["uptime_seconds"] == 3600.0


class TestRateLimiter:
    """Tests for RateLimiter."""

    def test_allow_under_limit(self):
        """Test requests under limit are allowed."""
        limiter = RateLimiter(max_requests=10, window_seconds=60)
        for _ in range(10):
            assert limiter.is_allowed("client1") is True

    def test_block_over_limit(self):
        """Test requests over limit are blocked."""
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        for _ in range(5):
            limiter.is_allowed("client1")
        assert limiter.is_allowed("client1") is False

    def test_different_clients_independent(self):
        """Test different clients have independent limits."""
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        for _ in range(5):
            limiter.is_allowed("client1")
        assert limiter.is_allowed("client1") is False
        assert limiter.is_allowed("client2") is True

    def test_get_remaining(self):
        """Test getting remaining requests."""
        limiter = RateLimiter(max_requests=10, window_seconds=60)
        assert limiter.get_remaining("client1") == 10
        limiter.is_allowed("client1")
        assert limiter.get_remaining("client1") == 9

    def test_reset(self):
        """Test resetting rate limit."""
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        for _ in range(5):
            limiter.is_allowed("client1")
        assert limiter.is_allowed("client1") is False
        limiter.reset("client1")
        assert limiter.is_allowed("client1") is True


class TestAPIKeyManager:
    """Tests for APIKeyManager."""

    def test_create_key(self):
        """Test creating API key."""
        manager = APIKeyManager()
        key = manager.create_key("test_key", ["read", "write"])
        assert key is not None
        assert len(key) > 0

    def test_validate_key_valid(self):
        """Test validating a valid key."""
        manager = APIKeyManager()
        key = manager.create_key("test_key", ["read"])
        metadata = manager.validate_key(key)
        assert metadata is not None
        assert metadata["name"] == "test_key"
        assert "read" in metadata["permissions"]

    def test_validate_key_invalid(self):
        """Test validating an invalid key."""
        manager = APIKeyManager()
        metadata = manager.validate_key("invalid_key")
        assert metadata is None

    def test_has_permission(self):
        """Test checking permissions."""
        manager = APIKeyManager()
        key = manager.create_key("test_key", ["read", "trade"])
        assert manager.has_permission(key, "read") is True
        assert manager.has_permission(key, "trade") is True
        assert manager.has_permission(key, "admin") is False

    def test_admin_has_all_permissions(self):
        """Test admin has all permissions."""
        manager = APIKeyManager()
        key = manager.create_key("admin_key", ["admin"])
        assert manager.has_permission(key, "read") is True
        assert manager.has_permission(key, "trade") is True
        assert manager.has_permission(key, "write") is True

    def test_revoke_key(self):
        """Test revoking a key."""
        manager = APIKeyManager()
        key = manager.create_key("test_key", ["read"])
        assert manager.validate_key(key) is not None
        manager.revoke_key(key)
        assert manager.validate_key(key) is None

    def test_list_keys(self):
        """Test listing all keys."""
        manager = APIKeyManager()
        manager.create_key("key1", ["read"])
        manager.create_key("key2", ["read", "write"])
        keys = manager.list_keys()
        assert len(keys) == 2


class TestTradingAPI:
    """Tests for TradingAPI."""

    @pytest.fixture
    def api(self):
        """Create API instance for testing."""
        config = APIConfig(api_key_required=False)
        return TradingAPI(config)

    @pytest.fixture
    def api_with_auth(self):
        """Create API instance with authentication."""
        config = APIConfig(api_key_required=True)
        api = TradingAPI(config)
        return api

    # Health endpoints

    def test_get_health(self, api):
        """Test health endpoint."""
        response = api.handle_request("GET", "/health")
        assert response.success is True
        assert response.data["status"] == "healthy"
        assert "uptime_seconds" in response.data

    def test_get_version(self, api):
        """Test version endpoint."""
        response = api.handle_request("GET", "/version")
        assert response.success is True
        assert "version" in response.data

    # Portfolio endpoints

    def test_get_portfolio(self, api):
        """Test portfolio endpoint."""
        response = api.handle_request("GET", "/portfolio")
        assert response.success is True
        assert "total_value" in response.data
        assert "cash_balance" in response.data

    def test_get_positions_empty(self, api):
        """Test getting positions when empty."""
        response = api.handle_request("GET", "/positions")
        assert response.success is True
        assert response.data == []

    def test_get_position_not_found(self, api):
        """Test getting non-existent position."""
        response = api.handle_request("GET", "/positions/AAPL")
        assert response.success is False
        assert "No position" in response.error

    # Order endpoints

    def test_submit_market_order(self, api):
        """Test submitting a market order."""
        response = api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        assert response.success is True
        assert response.data["symbol"] == "AAPL"
        assert response.data["status"] == "filled"

    def test_submit_limit_order(self, api):
        """Test submitting a limit order."""
        response = api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "MSFT",
                "side": "buy",
                "order_type": "limit",
                "quantity": 50,
                "price": 300.0,
            },
        )
        assert response.success is True
        assert response.data["status"] == "pending"

    def test_get_orders(self, api):
        """Test getting all orders."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "limit",
                "quantity": 100,
                "price": 150.0,
            },
        )
        response = api.handle_request("GET", "/orders")
        assert response.success is True
        assert len(response.data) >= 1

    def test_get_order_by_id(self, api):
        """Test getting order by ID."""
        submit_response = api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "limit",
                "quantity": 100,
                "price": 150.0,
            },
        )
        order_id = submit_response.data["order_id"]
        response = api.handle_request("GET", f"/orders/{order_id}")
        assert response.success is True
        assert response.data["order_id"] == order_id

    def test_cancel_order(self, api):
        """Test cancelling an order."""
        submit_response = api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "limit",
                "quantity": 100,
                "price": 150.0,
            },
        )
        order_id = submit_response.data["order_id"]
        response = api.handle_request("DELETE", f"/orders/{order_id}")
        assert response.success is True
        assert response.data["status"] == "cancelled"

    def test_cancel_filled_order_fails(self, api):
        """Test cancelling a filled order fails."""
        submit_response = api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        order_id = submit_response.data["order_id"]
        response = api.handle_request("DELETE", f"/orders/{order_id}")
        assert response.success is False
        assert "Cannot cancel" in response.error

    def test_submit_order_missing_fields(self, api):
        """Test submitting order with missing fields."""
        response = api.handle_request(
            "POST",
            "/orders",
            body={"symbol": "AAPL"},
        )
        assert response.success is False
        assert "Missing required field" in response.error

    def test_submit_order_no_body(self, api):
        """Test submitting order without body."""
        response = api.handle_request("POST", "/orders")
        assert response.success is False
        assert "required" in response.error.lower()

    # Trade history endpoints

    def test_get_trades_after_order(self, api):
        """Test getting trades after executing order."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        response = api.handle_request("GET", "/trades")
        assert response.success is True
        assert len(response.data) >= 1

    def test_get_trades_with_limit(self, api):
        """Test getting trades with limit."""
        for _ in range(5):
            api.handle_request(
                "POST",
                "/orders",
                body={
                    "symbol": "AAPL",
                    "side": "buy",
                    "order_type": "market",
                    "quantity": 10,
                    "price": 150.0,
                },
            )
        response = api.handle_request("GET", "/trades", params={"limit": "2"})
        assert response.success is True
        assert len(response.data) == 2

    def test_get_trade_by_id(self, api):
        """Test getting trade by ID."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        trades_response = api.handle_request("GET", "/trades")
        trade_id = trades_response.data[0]["trade_id"]
        response = api.handle_request("GET", f"/trades/{trade_id}")
        assert response.success is True
        assert response.data["trade_id"] == trade_id

    def test_get_trade_not_found(self, api):
        """Test getting non-existent trade."""
        response = api.handle_request("GET", "/trades/nonexistent")
        assert response.success is False
        assert "not found" in response.error.lower()

    # Alert endpoints

    def test_create_alert(self, api):
        """Test creating an alert."""
        response = api.handle_request(
            "POST",
            "/alerts",
            body={
                "alert_type": "price",
                "symbol": "AAPL",
                "condition": "above",
                "threshold": 200.0,
            },
        )
        assert response.success is True
        assert response.data["symbol"] == "AAPL"
        assert response.data["threshold"] == 200.0

    def test_get_alerts(self, api):
        """Test getting alerts."""
        api.handle_request(
            "POST",
            "/alerts",
            body={
                "alert_type": "price",
                "symbol": "AAPL",
                "threshold": 200.0,
            },
        )
        response = api.handle_request("GET", "/alerts")
        assert response.success is True
        assert len(response.data) >= 1

    def test_delete_alert(self, api):
        """Test deleting an alert."""
        create_response = api.handle_request(
            "POST",
            "/alerts",
            body={
                "alert_type": "price",
                "symbol": "AAPL",
                "threshold": 200.0,
            },
        )
        alert_id = create_response.data["alert_id"]
        response = api.handle_request("DELETE", f"/alerts/{alert_id}")
        assert response.success is True
        assert response.data["deleted"] is True

    def test_delete_alert_not_found(self, api):
        """Test deleting non-existent alert."""
        response = api.handle_request("DELETE", "/alerts/nonexistent")
        assert response.success is False
        assert "not found" in response.error.lower()

    # Backtest endpoint

    def test_run_backtest(self, api):
        """Test running a backtest."""
        response = api.handle_request(
            "POST",
            "/backtest",
            body={
                "strategy": "momentum",
                "symbols": ["AAPL", "MSFT"],
                "start_date": "2023-01-01",
                "end_date": "2023-12-31",
            },
        )
        assert response.success is True
        assert response.data["strategy"] == "momentum"
        assert "sharpe_ratio" in response.data

    def test_run_backtest_no_config(self, api):
        """Test running backtest without config."""
        response = api.handle_request("POST", "/backtest")
        assert response.success is False
        assert "required" in response.error.lower()

    # Market data endpoints

    def test_get_market_data(self, api):
        """Test getting market data."""
        response = api.handle_request("GET", "/market/AAPL")
        assert response.success is True
        assert response.data["symbol"] == "AAPL"
        assert "last_price" in response.data

    def test_get_quote(self, api):
        """Test getting quote."""
        response = api.handle_request("GET", "/market/AAPL/quote")
        assert response.success is True
        assert response.data["symbol"] == "AAPL"
        assert "bid" in response.data
        assert "ask" in response.data

    # Strategy endpoints

    def test_get_strategies(self, api):
        """Test getting strategies."""
        response = api.handle_request("GET", "/strategies")
        assert response.success is True
        assert len(response.data) >= 1

    def test_start_strategy(self, api):
        """Test starting a strategy."""
        response = api.handle_request("POST", "/strategies/momentum/start")
        assert response.success is True
        assert response.data["status"] == "running"

    def test_stop_strategy(self, api):
        """Test stopping a strategy."""
        response = api.handle_request("POST", "/strategies/momentum/stop")
        assert response.success is True
        assert response.data["status"] == "stopped"

    # Route not found

    def test_route_not_found(self, api):
        """Test handling unknown routes."""
        response = api.handle_request("GET", "/unknown/route")
        assert response.success is False
        assert "not found" in response.error.lower()

    # Authentication tests

    def test_auth_required_no_key(self, api_with_auth):
        """Test authentication required without key."""
        response = api_with_auth.handle_request("GET", "/portfolio")
        assert response.success is False
        assert "API key required" in response.error

    def test_auth_invalid_key(self, api_with_auth):
        """Test authentication with invalid key."""
        response = api_with_auth.handle_request(
            "GET",
            "/portfolio",
            headers={"X-API-Key": "invalid_key"},
        )
        assert response.success is False
        assert "Invalid API key" in response.error

    def test_auth_valid_key(self, api_with_auth):
        """Test authentication with valid key."""
        key = api_with_auth.create_api_key("test", ["read"])
        response = api_with_auth.handle_request(
            "GET",
            "/portfolio",
            headers={"X-API-Key": key},
        )
        assert response.success is True

    def test_auth_missing_permission(self, api_with_auth):
        """Test authentication with missing permission."""
        key = api_with_auth.create_api_key("test", ["read"])
        response = api_with_auth.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
            },
            headers={"X-API-Key": key},
        )
        assert response.success is False
        assert "Missing permission" in response.error

    def test_auth_with_trade_permission(self, api_with_auth):
        """Test authentication with trade permission."""
        key = api_with_auth.create_api_key("trader", ["read", "trade"])
        response = api_with_auth.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
            headers={"X-API-Key": key},
        )
        assert response.success is True

    def test_auth_bearer_token(self, api_with_auth):
        """Test authentication with Bearer token."""
        key = api_with_auth.create_api_key("test", ["read"])
        response = api_with_auth.handle_request(
            "GET",
            "/portfolio",
            headers={"Authorization": f"Bearer {key}"},
        )
        assert response.success is True

    # Rate limiting tests

    def test_rate_limit_exceeded(self):
        """Test rate limiting."""
        config = APIConfig(
            api_key_required=False,
            rate_limit_requests=3,
            rate_limit_window_seconds=60,
        )
        api = TradingAPI(config)

        for _ in range(3):
            response = api.handle_request("GET", "/health")
            assert response.success is True

        response = api.handle_request("GET", "/health")
        assert response.success is False
        assert "Rate limit" in response.error

    # Position management

    def test_position_created_after_buy(self, api):
        """Test position created after buy order."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        response = api.handle_request("GET", "/positions/AAPL")
        assert response.success is True
        assert response.data["quantity"] == 100

    def test_position_updated_after_additional_buy(self, api):
        """Test position updated after additional buy."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 50,
                "price": 160.0,
            },
        )
        response = api.handle_request("GET", "/positions/AAPL")
        assert response.success is True
        assert response.data["quantity"] == 150

    def test_position_closed_after_sell(self, api):
        """Test position closed after sell."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "sell",
                "order_type": "market",
                "quantity": 100,
                "price": 155.0,
            },
        )
        response = api.handle_request("GET", "/positions/AAPL")
        assert response.success is False
        assert "No position" in response.error

    # Utility methods

    def test_get_routes(self, api):
        """Test getting all routes."""
        routes = api.get_routes()
        assert len(routes) > 0
        assert any(r["path"] == "/health" for r in routes)

    def test_update_position_price(self, api):
        """Test updating position price."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        api.update_position_price("AAPL", 160.0)
        response = api.handle_request("GET", "/positions/AAPL")
        assert response.data["current_price"] == 160.0

    def test_set_cash(self, api):
        """Test setting cash balance."""
        api.set_cash(50000.0)
        response = api.handle_request("GET", "/portfolio")
        assert response.data["cash_balance"] == 50000.0


class TestEnums:
    """Tests for enum classes."""

    def test_order_side_values(self):
        """Test OrderSide enum values."""
        assert OrderSide.BUY.value == "buy"
        assert OrderSide.SELL.value == "sell"

    def test_order_type_values(self):
        """Test OrderType enum values."""
        assert OrderType.MARKET.value == "market"
        assert OrderType.LIMIT.value == "limit"
        assert OrderType.STOP.value == "stop"
        assert OrderType.STOP_LIMIT.value == "stop_limit"

    def test_order_status_values(self):
        """Test OrderStatus enum values."""
        assert OrderStatus.PENDING.value == "pending"
        assert OrderStatus.FILLED.value == "filled"
        assert OrderStatus.CANCELLED.value == "cancelled"

    def test_time_in_force_values(self):
        """Test TimeInForce enum values."""
        assert TimeInForce.DAY.value == "day"
        assert TimeInForce.GTC.value == "gtc"
        assert TimeInForce.IOC.value == "ioc"
        assert TimeInForce.FOK.value == "fok"


class TestEdgeCases:
    """Tests for edge cases."""

    @pytest.fixture
    def api(self):
        """Create API instance for testing."""
        config = APIConfig(api_key_required=False)
        return TradingAPI(config)

    def test_empty_order_filter(self, api):
        """Test getting orders with status filter."""
        response = api.handle_request(
            "GET",
            "/orders",
            params={"status": "pending"},
        )
        assert response.success is True
        assert response.data == []

    def test_trades_symbol_filter(self, api):
        """Test filtering trades by symbol."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "MSFT",
                "side": "buy",
                "order_type": "market",
                "quantity": 50,
                "price": 300.0,
            },
        )
        response = api.handle_request(
            "GET",
            "/trades",
            params={"symbol": "AAPL"},
        )
        assert response.success is True
        assert all(t["symbol"] == "AAPL" for t in response.data)

    def test_request_id_unique(self, api):
        """Test request IDs are unique."""
        response1 = api.handle_request("GET", "/health")
        response2 = api.handle_request("GET", "/health")
        assert response1.request_id != response2.request_id

    def test_alert_defaults(self, api):
        """Test alert creation with defaults."""
        response = api.handle_request(
            "POST",
            "/alerts",
            body={"alert_type": "price"},
        )
        assert response.success is True
        assert response.data["condition"] == "above"
        assert response.data["threshold"] == 0.0

    def test_portfolio_pnl_calculation(self, api):
        """Test portfolio PnL calculations."""
        api.handle_request(
            "POST",
            "/orders",
            body={
                "symbol": "AAPL",
                "side": "buy",
                "order_type": "market",
                "quantity": 100,
                "price": 150.0,
            },
        )
        api.update_position_price("AAPL", 160.0)
        response = api.handle_request("GET", "/portfolio")
        assert response.data["unrealized_pnl"] == 1000.0  # 100 * (160 - 150)
