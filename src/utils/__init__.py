"""
Trading Bot Utilities
=====================
Common utilities for retry logic, circuit breakers, rate limiting, math, and file I/O.
"""

from .retry import (
    APIClient,
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerState,
    CircuitOpenError,
    RateLimiter,
    RateLimitError,
    RetryConfig,
    retry_with_backoff,
)

from .math_utils import (
    safe_divide,
    safe_pct_change,
    safe_ratio,
    clamp,
)

from .file_io import (
    safe_read_json,
    safe_write_json,
    atomic_write_json,
    append_jsonl,
    read_jsonl,
    safe_file_lock,
)

__all__ = [
    # Retry & Circuit Breaker
    'RetryConfig',
    'retry_with_backoff',
    'CircuitBreaker',
    'CircuitBreakerConfig',
    'CircuitBreakerState',
    'CircuitOpenError',
    'RateLimiter',
    'RateLimitError',
    'APIClient',
    # Math utilities
    'safe_divide',
    'safe_pct_change',
    'safe_ratio',
    'clamp',
    # File I/O
    'safe_read_json',
    'safe_write_json',
    'atomic_write_json',
    'append_jsonl',
    'read_jsonl',
    'safe_file_lock',
]
