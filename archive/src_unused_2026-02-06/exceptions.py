"""
Custom exception hierarchy for the trading bot.

Usage:
    from src.exceptions import ConfigError, DataFetchError, StateCorruptedError

    try:
        config = load_config()
    except ConfigError as e:
        logger.error(f"Configuration error: {e}")

Exception Hierarchy:
    TradeBotError (base)
    ├── ConfigError - Configuration file or dataclass issues
    ├── DataError - Data fetching/processing issues
    │   ├── DataFetchError - Network/API failures
    │   ├── DataValidationError - Invalid data format
    │   └── InsufficientDataError - Not enough data for analysis
    ├── StateError - State file issues
    │   ├── StateCorruptedError - JSON parse failure or invalid state
    │   └── StateLockError - File lock acquisition failed
    ├── TradingError - Trading logic issues
    │   ├── PositionSizingError - Invalid position size calculation
    │   ├── RiskLimitError - Risk limit exceeded
    │   └── OrderError - Order execution issues
    └── ServiceError - External service issues
        ├── IBKRConnectionError - IBKR gateway connection failure
        └── TelegramError - Telegram API issues
"""


class TradeBotError(Exception):
    """Base exception for all trading bot errors."""

    def __init__(self, message: str, details: dict = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        if self.details:
            return f"{self.message} | Details: {self.details}"
        return self.message


# =============================================================================
# Configuration Errors
# =============================================================================


class ConfigError(TradeBotError):
    """Configuration file or dataclass issues."""

    pass


# =============================================================================
# Data Errors
# =============================================================================


class DataError(TradeBotError):
    """Base class for data-related errors."""

    pass


class DataFetchError(DataError):
    """Network/API failures when fetching data."""

    def __init__(self, message: str, symbol: str = None, source: str = None):
        details = {}
        if symbol:
            details["symbol"] = symbol
        if source:
            details["source"] = source
        super().__init__(message, details)
        self.symbol = symbol
        self.source = source


class DataValidationError(DataError):
    """Invalid data format or schema."""

    pass


class InsufficientDataError(DataError):
    """Not enough data points for analysis."""

    def __init__(self, message: str, required: int = None, actual: int = None):
        details = {}
        if required is not None:
            details["required"] = required
        if actual is not None:
            details["actual"] = actual
        super().__init__(message, details)


# =============================================================================
# State Errors
# =============================================================================


class StateError(TradeBotError):
    """Base class for state file errors."""

    pass


class StateCorruptedError(StateError):
    """JSON parse failure or invalid state structure."""

    def __init__(self, message: str, file_path: str = None):
        details = {"file_path": file_path} if file_path else {}
        super().__init__(message, details)
        self.file_path = file_path


class StateLockError(StateError):
    """File lock acquisition failed."""

    def __init__(self, message: str, file_path: str = None, timeout: float = None):
        details = {}
        if file_path:
            details["file_path"] = file_path
        if timeout is not None:
            details["timeout"] = timeout
        super().__init__(message, details)


# =============================================================================
# Trading Errors
# =============================================================================


class TradingError(TradeBotError):
    """Base class for trading logic errors."""

    pass


class PositionSizingError(TradingError):
    """Invalid position size calculation."""

    def __init__(self, message: str, symbol: str = None, calculated_size: float = None):
        details = {}
        if symbol:
            details["symbol"] = symbol
        if calculated_size is not None:
            details["calculated_size"] = calculated_size
        super().__init__(message, details)


class RiskLimitError(TradingError):
    """Risk limit exceeded (circuit breaker, position limit, etc.)."""

    def __init__(
        self,
        message: str,
        limit_type: str = None,
        current_value: float = None,
        limit_value: float = None,
    ):
        details = {}
        if limit_type:
            details["limit_type"] = limit_type
        if current_value is not None:
            details["current_value"] = current_value
        if limit_value is not None:
            details["limit_value"] = limit_value
        super().__init__(message, details)


class OrderError(TradingError):
    """Order execution issues."""

    def __init__(self, message: str, symbol: str = None, order_type: str = None):
        details = {}
        if symbol:
            details["symbol"] = symbol
        if order_type:
            details["order_type"] = order_type
        super().__init__(message, details)


# =============================================================================
# Service Errors
# =============================================================================


class ServiceError(TradeBotError):
    """Base class for external service errors."""

    pass


class IBKRConnectionError(ServiceError):
    """IBKR gateway connection failure."""

    def __init__(self, message: str, host: str = None, port: int = None):
        details = {}
        if host:
            details["host"] = host
        if port is not None:
            details["port"] = port
        super().__init__(message, details)


class TelegramError(ServiceError):
    """Telegram API issues."""

    pass
