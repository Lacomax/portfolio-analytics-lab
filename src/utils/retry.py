#!/usr/bin/env python3
"""
Retry Utilities
===============
Provides robust retry logic with exponential backoff and circuit breaker pattern.
"""

import time
import logging
from functools import wraps
from typing import Callable, Optional, Type, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Lock

logger = logging.getLogger(__name__)


@dataclass
class RetryConfig:
    """Configuration for retry behavior."""
    max_retries: int = 3
    base_delay: float = 1.0  # seconds
    max_delay: float = 60.0  # seconds
    exponential_base: float = 2.0
    jitter: bool = True
    retry_exceptions: Tuple[Type[Exception], ...] = (Exception,)


def retry_with_backoff(
    config: Optional[RetryConfig] = None,
    on_retry: Optional[Callable[[int, Exception], None]] = None
) -> Callable:
    """
    Decorator for retrying functions with exponential backoff.

    Args:
        config: Retry configuration
        on_retry: Optional callback called on each retry (attempt_number, exception)

    Example:
        @retry_with_backoff(RetryConfig(max_retries=5))
        def fetch_data():
            return api.get_data()
    """
    if config is None:
        config = RetryConfig()

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None

            for attempt in range(config.max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except config.retry_exceptions as e:
                    last_exception = e

                    if attempt < config.max_retries:
                        # Calculate delay with exponential backoff
                        delay = min(
                            config.base_delay * (config.exponential_base ** attempt),
                            config.max_delay
                        )

                        # Add jitter to prevent thundering herd
                        if config.jitter:
                            import random
                            delay = delay * (0.5 + random.random())

                        logger.warning(
                            f"Attempt {attempt + 1}/{config.max_retries} failed for {func.__name__}: {e}. "
                            f"Retrying in {delay:.2f}s..."
                        )

                        if on_retry:
                            on_retry(attempt + 1, e)

                        time.sleep(delay)
                    else:
                        logger.error(
                            f"All {config.max_retries} retries exhausted for {func.__name__}: {e}"
                        )

            raise last_exception

        return wrapper
    return decorator


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breaker."""
    failure_threshold: int = 5  # Number of failures before opening
    success_threshold: int = 3  # Number of successes before closing
    timeout: float = 30.0  # Seconds before attempting to close


class CircuitBreakerState:
    """Tracks circuit breaker state."""
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitBreaker:
    """
    Circuit breaker implementation for fault tolerance.

    Prevents cascading failures by failing fast when a service is unavailable.
    """
    config: CircuitBreakerConfig = field(default_factory=CircuitBreakerConfig)
    _state: str = field(default=CircuitBreakerState.CLOSED, init=False)
    _failure_count: int = field(default=0, init=False)
    _success_count: int = field(default=0, init=False)
    _last_failure_time: Optional[datetime] = field(default=None, init=False)
    _lock: Lock = field(default_factory=Lock, init=False)

    @property
    def state(self) -> str:
        """Get current circuit breaker state."""
        with self._lock:
            if self._state == CircuitBreakerState.OPEN:
                # Check if timeout has passed
                if self._last_failure_time:
                    elapsed = (datetime.now() - self._last_failure_time).total_seconds()
                    if elapsed >= self.config.timeout:
                        self._state = CircuitBreakerState.HALF_OPEN
                        self._success_count = 0
            return self._state

    def record_success(self) -> None:
        """Record a successful operation."""
        with self._lock:
            if self._state == CircuitBreakerState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.config.success_threshold:
                    self._state = CircuitBreakerState.CLOSED
                    self._failure_count = 0
                    logger.info("Circuit breaker closed")
            else:
                self._failure_count = 0

    def record_failure(self) -> None:
        """Record a failed operation."""
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = datetime.now()

            if self._state == CircuitBreakerState.HALF_OPEN:
                self._state = CircuitBreakerState.OPEN
                logger.warning("Circuit breaker reopened")
            elif self._failure_count >= self.config.failure_threshold:
                self._state = CircuitBreakerState.OPEN
                logger.warning(
                    f"Circuit breaker opened after {self._failure_count} failures"
                )

    def is_allowed(self) -> bool:
        """Check if operation is allowed."""
        return self.state != CircuitBreakerState.OPEN

    def __call__(self, func: Callable) -> Callable:
        """Use as decorator."""
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not self.is_allowed():
                raise CircuitOpenError(
                    f"Circuit breaker is open. Try again in "
                    f"{self.config.timeout}s"
                )

            try:
                result = func(*args, **kwargs)
                self.record_success()
                return result
            except Exception as e:
                self.record_failure()
                raise

        return wrapper


class CircuitOpenError(Exception):
    """Raised when circuit breaker is open."""
    pass


class RateLimiter:
    """
    Token bucket rate limiter for API calls.
    """

    def __init__(
        self,
        rate: float = 10.0,  # tokens per second
        burst: int = 20  # maximum burst size
    ):
        self.rate = rate
        self.burst = burst
        self._tokens = float(burst)
        self._last_update = time.monotonic()
        self._lock = Lock()

    def acquire(self, tokens: int = 1) -> bool:
        """
        Try to acquire tokens. Returns True if successful.
        """
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_update
            self._last_update = now

            # Add new tokens based on elapsed time
            self._tokens = min(self.burst, self._tokens + elapsed * self.rate)

            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False

    def wait_for_token(self, tokens: int = 1, timeout: float = 10.0) -> bool:
        """
        Wait for tokens to be available. Returns True if acquired.
        """
        start = time.monotonic()
        while time.monotonic() - start < timeout:
            if self.acquire(tokens):
                return True
            time.sleep(0.1)
        return False

    def __call__(self, func: Callable) -> Callable:
        """Use as decorator."""
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not self.wait_for_token():
                raise RateLimitError("Rate limit exceeded")
            return func(*args, **kwargs)
        return wrapper


class RateLimitError(Exception):
    """Raised when rate limit is exceeded."""
    pass


class APIClient:
    """
    Base API client with built-in retry, circuit breaker, and rate limiting.
    """

    def __init__(
        self,
        retry_config: Optional[RetryConfig] = None,
        circuit_config: Optional[CircuitBreakerConfig] = None,
        rate_limit: float = 10.0,
        rate_burst: int = 20
    ):
        self.retry_config = retry_config or RetryConfig()
        self.circuit_breaker = CircuitBreaker(circuit_config or CircuitBreakerConfig())
        self.rate_limiter = RateLimiter(rate_limit, rate_burst)

    def execute(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute a function with full protection.
        """
        # Check circuit breaker
        if not self.circuit_breaker.is_allowed():
            raise CircuitOpenError("Circuit breaker is open")

        # Wait for rate limit
        if not self.rate_limiter.wait_for_token():
            raise RateLimitError("Rate limit exceeded")

        # Execute with retry
        last_exception = None
        for attempt in range(self.retry_config.max_retries + 1):
            try:
                result = func(*args, **kwargs)
                self.circuit_breaker.record_success()
                return result
            except self.retry_config.retry_exceptions as e:
                last_exception = e
                self.circuit_breaker.record_failure()

                if attempt < self.retry_config.max_retries:
                    delay = min(
                        self.retry_config.base_delay * (self.retry_config.exponential_base ** attempt),
                        self.retry_config.max_delay
                    )
                    time.sleep(delay)

        raise last_exception


if __name__ == "__main__":
    # Test the utilities

    # Test retry
    @retry_with_backoff(RetryConfig(max_retries=3, base_delay=0.1))
    def flaky_function():
        import random
        if random.random() < 0.7:
            raise ValueError("Random failure")
        return "Success!"

    try:
        result = flaky_function()
        print(f"Result: {result}")
    except Exception as e:
        print(f"Final error: {e}")

    # Test circuit breaker
    cb = CircuitBreaker(CircuitBreakerConfig(failure_threshold=2, timeout=1.0))

    @cb
    def failing_function():
        raise ConnectionError("Service unavailable")

    for i in range(5):
        try:
            failing_function()
        except CircuitOpenError as e:
            print(f"Circuit open: {e}")
        except ConnectionError as e:
            print(f"Connection error: {e}")
        time.sleep(0.3)

    print("\nWaiting for circuit to recover...")
    time.sleep(1.5)
    print(f"Circuit state: {cb.state}")
