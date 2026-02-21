"""
IBKR Custom Exceptions
======================
Custom exception types for better error handling and diagnostics.

Benefits:
- Specific exception types for different error conditions
- Better error messages with context
- Easier to catch and handle specific errors
- Improved logging and debugging

Usage:
    from src.ibkr.exceptions import IBKRConnectionError, IBKROrderRejectedError

    try:
        connector.connect()
    except IBKRConnectionError as e:
        logger.error(f"Connection failed: {e}")
        logger.error(f"Reason: {e.reason}")
"""


class IBKRError(Exception):
    """Base exception for all IBKR errors."""

    def __init__(self, message: str, **context: object) -> None:
        """
        Initialize IBKR error.

        Args:
            message: Error message
            **context: Additional context (stored as attributes)
        """
        super().__init__(message)
        self.message = message
        self.context = context

        # Store context as attributes
        for key, value in context.items():
            setattr(self, key, value)

    def __str__(self) -> str:
        """String representation with context."""
        parts = [self.message]

        if self.context:
            context_str = ", ".join(f"{k}={v}" for k, v in self.context.items())
            parts.append(f"({context_str})")

        return " ".join(parts)


class IBKRConnectionError(IBKRError):
    """Connection to TWS/Gateway failed or lost."""

    def __init__(
        self,
        message: str,
        host: str | None = None,
        port: int | None = None,
        **context: object,
    ) -> None:
        """
        Initialize connection error.

        Args:
            message: Error message
            host: Connection host
            port: Connection port
            **context: Additional context
        """
        super().__init__(message, host=host, port=port, **context)
        self.host = host
        self.port = port


class IBKRAuthenticationError(IBKRError):
    """Authentication failed (invalid credentials, account locked, etc.)."""

    def __init__(
        self, message: str, account_id: str | None = None, **context: object
    ) -> None:
        """
        Initialize authentication error.

        Args:
            message: Error message
            account_id: Account ID
            **context: Additional context
        """
        super().__init__(message, account_id=account_id, **context)
        self.account_id = account_id


class IBKROrderError(IBKRError):
    """Base class for order-related errors."""

    def __init__(
        self,
        message: str,
        order_id: int | None = None,
        symbol: str | None = None,
        **context: object,
    ) -> None:
        """
        Initialize order error.

        Args:
            message: Error message
            order_id: Order ID
            symbol: Stock/crypto symbol
            **context: Additional context
        """
        super().__init__(message, order_id=order_id, symbol=symbol, **context)
        self.order_id = order_id
        self.symbol = symbol


class IBKROrderRejectedError(IBKROrderError):
    """Order was rejected by IBKR."""

    def __init__(
        self,
        message: str,
        reason: str | None = None,
        order_id: int | None = None,
        symbol: str | None = None,
        **context: object,
    ) -> None:
        """
        Initialize order rejected error.

        Args:
            message: Error message
            reason: Rejection reason
            order_id: Order ID
            symbol: Symbol
            **context: Additional context
        """
        super().__init__(
            message, order_id=order_id, symbol=symbol, reason=reason, **context
        )
        self.reason = reason


class IBKRInsufficientFundsError(IBKROrderError):
    """Insufficient funds to place order."""

    def __init__(
        self,
        message: str,
        required: float | None = None,
        available: float | None = None,
        order_id: int | None = None,
        symbol: str | None = None,
        **context: object,
    ) -> None:
        """
        Initialize insufficient funds error.

        Args:
            message: Error message
            required: Required funds
            available: Available funds
            order_id: Order ID
            symbol: Symbol
            **context: Additional context
        """
        super().__init__(
            message,
            order_id=order_id,
            symbol=symbol,
            required=required,
            available=available,
            **context,
        )
        self.required = required
        self.available = available


class IBKROrderValidationError(IBKROrderError):
    """Order failed pre-submission validation."""

    def __init__(
        self,
        message: str,
        validation_errors: list[str] | None = None,
        order_id: int | None = None,
        symbol: str | None = None,
        **context: object,
    ) -> None:
        """
        Initialize order validation error.

        Args:
            message: Error message
            validation_errors: List of validation errors
            order_id: Order ID
            symbol: Symbol
            **context: Additional context
        """
        super().__init__(
            message,
            order_id=order_id,
            symbol=symbol,
            validation_errors=validation_errors or [],
            **context,
        )
        self.validation_errors = validation_errors or []


class IBKRDataError(IBKRError):
    """Data request failed or returned invalid data."""

    def __init__(
        self,
        message: str,
        symbol: str | None = None,
        interval: str | None = None,
        **context: object,
    ) -> None:
        """
        Initialize data error.

        Args:
            message: Error message
            symbol: Symbol
            interval: Data interval
            **context: Additional context
        """
        super().__init__(message, symbol=symbol, interval=interval, **context)
        self.symbol = symbol
        self.interval = interval


class IBKRTimeoutError(IBKRError):
    """Operation timed out."""

    def __init__(
        self,
        message: str,
        timeout: float | None = None,
        operation: str | None = None,
        **context: object,
    ) -> None:
        """
        Initialize timeout error.

        Args:
            message: Error message
            timeout: Timeout value in seconds
            operation: Operation that timed out
            **context: Additional context
        """
        super().__init__(message, timeout=timeout, operation=operation, **context)
        self.timeout = timeout
        self.operation = operation


class IBKRMarketClosedError(IBKRError):
    """Market is closed, operation not allowed."""

    def __init__(
        self, message: str, symbol: str | None = None, **context: object
    ) -> None:
        """
        Initialize market closed error.

        Args:
            message: Error message
            symbol: Symbol
            **context: Additional context
        """
        super().__init__(message, symbol=symbol, **context)
        self.symbol = symbol


class IBKRPermissionError(IBKRError):
    """Insufficient permissions for operation."""

    def __init__(
        self, message: str, operation: str | None = None, **context: object
    ) -> None:
        """
        Initialize permission error.

        Args:
            message: Error message
            operation: Operation that requires permission
            **context: Additional context
        """
        super().__init__(message, operation=operation, **context)
        self.operation = operation


class IBKRContractError(IBKRError):
    """Contract/symbol not found or invalid."""

    def __init__(
        self, message: str, symbol: str | None = None, **context: object
    ) -> None:
        """
        Initialize contract error.

        Args:
            message: Error message
            symbol: Symbol that failed
            **context: Additional context
        """
        super().__init__(message, symbol=symbol, **context)
        self.symbol = symbol


# =============================================================================
# Error Code Mapping
# =============================================================================

# Common IBKR error codes and their corresponding exceptions
ERROR_CODE_MAP = {
    # Connection errors
    502: (IBKRConnectionError, "Couldn't connect to TWS"),
    504: (IBKRConnectionError, "Not connected"),
    1100: (IBKRConnectionError, "Connectivity lost"),
    1102: (IBKRConnectionError, "Connectivity restored"),
    2103: (IBKRDataError, "Market data farm connection broken"),
    2105: (IBKRDataError, "Market data farm connection restored"),
    # Authentication errors
    505: (IBKRAuthenticationError, "Fatal error during login"),
    # Order errors
    103: (IBKROrderRejectedError, "Duplicate order ID"),
    104: (IBKROrderRejectedError, "Can't modify filled order"),
    105: (IBKROrderRejectedError, "Order locked (being processed)"),
    106: (IBKROrderRejectedError, "Cannot transmit incomplete order"),
    110: (IBKROrderRejectedError, "Price violates limit"),
    201: (IBKROrderRejectedError, "Order cancelled"),
    202: (IBKROrderRejectedError, "Order cancelled by system"),
    # Insufficient funds
    101: (IBKRInsufficientFundsError, "Max order size exceeded"),
    2109: (IBKRInsufficientFundsError, "Order size exceeds available cash"),
    # Market data errors
    162: (IBKRDataError, "Historical data error"),
    165: (IBKRDataError, "Historical data service query message"),
    200: (IBKRContractError, "No security definition found"),
    321: (IBKRDataError, "Server validation error"),
    # Permission errors
    354: (IBKRPermissionError, "Requested market data not subscribed"),
    # Market hours
    399: (IBKRMarketClosedError, "Order message error: market closed"),
}


def get_exception_for_code(error_code: int, default_message: str = "") -> IBKRError:
    """
    Get appropriate exception for IBKR error code.

    Args:
        error_code: IBKR error code
        default_message: Default message if code not found

    Returns:
        IBKRError instance
    """
    if error_code in ERROR_CODE_MAP:
        exception_class, message = ERROR_CODE_MAP[error_code]
        exc: IBKRError = exception_class(message, error_code=error_code)
        return exc
    else:
        # Unknown error code, return generic error
        return IBKRError(
            default_message or f"IBKR error {error_code}", error_code=error_code
        )


if __name__ == "__main__":
    # Example usage
    print("IBKR Custom Exceptions Example\n" + "=" * 50)

    # Connection error
    try:
        raise IBKRConnectionError(
            "Failed to connect to IB Gateway",
            host="127.0.0.1",
            port=4002,
            reason="Connection refused",
        )
    except IBKRConnectionError as e:
        print(f"Connection Error: {e}")
        print(f"  Host: {e.host}")
        print(f"  Port: {e.port}")
        print(f"  Reason: {getattr(e, 'reason', '')}")

    print()

    # Order rejected error
    try:
        raise IBKROrderRejectedError(
            "Order rejected due to insufficient margin",
            reason="Insufficient buying power",
            order_id=12345,
            symbol="AAPL",
            required=10000,
            available=5000,
        )
    except IBKROrderRejectedError as e:
        print(f"Order Rejected: {e}")
        print(f"  Order ID: {e.order_id}")
        print(f"  Symbol: {e.symbol}")
        print(f"  Reason: {e.reason}")

    print()

    # Error code mapping
    print("Error Code Mapping:")
    for code in [502, 504, 201, 354, 399]:
        exc = get_exception_for_code(code)
        print(f"  {code}: {exc.__class__.__name__} - {exc.message}")
