"""
Trading Bot Utilities
=====================
Common utilities for retry logic, circuit breakers, rate limiting, math, and file I/O.
"""

from .file_io import (
    append_jsonl,
    atomic_write_json,
    read_jsonl,
    safe_file_lock,
    safe_read_json,
    safe_write_json,
)
from .math_utils import (
    clamp,
    safe_divide,
    safe_pct_change,
    safe_ratio,
)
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
from .trade_stats import (
    TradeStatsResult,
    calc_closed_trades_stats,
    calc_profit_factor,
    calc_win_rate,
)

__all__ = [
    # Retry & Circuit Breaker
    "RetryConfig",
    "retry_with_backoff",
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitBreakerState",
    "CircuitOpenError",
    "RateLimiter",
    "RateLimitError",
    "APIClient",
    # Math utilities
    "safe_divide",
    "safe_pct_change",
    "safe_ratio",
    "clamp",
    # File I/O
    "safe_read_json",
    "safe_write_json",
    "atomic_write_json",
    "append_jsonl",
    "read_jsonl",
    "safe_file_lock",
    # Trade statistics
    "TradeStatsResult",
    "calc_closed_trades_stats",
    "calc_win_rate",
    "calc_profit_factor",
]
