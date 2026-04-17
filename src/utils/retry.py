#!/usr/bin/env python3
"""
Retry Utilities
===============
Exponential-backoff retry decorator for unreliable I/O (yfinance, HTTP APIs).

F052 (Phase 3b): The previous module also exported APIClient, CircuitBreaker,
CircuitBreakerState, CircuitOpenError, RateLimiter, RateLimitError. None of
them had any production import site; the active circuit breaker lives in
`src/risk/circuit_breaker.py::CircuitBreakerManager` (domain-specific),
unrelated to the generic class that used to live here. All six unused
classes removed to avoid confusion with the domain one.
"""

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class RetryConfig:
    """Configuration for retry behavior."""

    max_retries: int = 3
    base_delay: float = 1.0  # seconds
    max_delay: float = 60.0  # seconds
    exponential_base: float = 2.0
    jitter: bool = True
    retry_exceptions: tuple[type[Exception], ...] = (Exception,)


def retry_with_backoff(
    config: RetryConfig | None = None,
    on_retry: Callable[[int, Exception], None] | None = None,
) -> Callable[..., Any]:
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

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exception: Exception | None = None

            for attempt in range(config.max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except config.retry_exceptions as e:
                    last_exception = e

                    if attempt < config.max_retries:
                        # Calculate delay with exponential backoff
                        delay = min(
                            config.base_delay * (config.exponential_base**attempt),
                            config.max_delay,
                        )

                        # Add jitter to prevent thundering herd
                        if config.jitter:
                            delay = delay * (0.5 + random.random())  # noqa: S311

                        logger.warning(
                            "Attempt %d/%d failed for %s: %s. Retrying in %.2fs...",
                            attempt + 1,
                            config.max_retries,
                            func.__name__,
                            e,
                            delay,
                        )

                        if on_retry:
                            on_retry(attempt + 1, e)

                        time.sleep(delay)
                    else:
                        logger.error(
                            "All %d retries exhausted for %s: %s",
                            config.max_retries,
                            func.__name__,
                            e,
                        )

            raise last_exception  # type: ignore[misc]

        return wrapper

    return decorator
