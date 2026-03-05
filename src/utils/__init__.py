"""
Trading Bot Utilities
=====================
Common utilities for retry logic, circuit breakers, rate limiting, math, and file I/O.
"""

from .currency import (
    get_currency_for_symbol,
    get_fx_rate,
    get_price_in_usd,
)
from .file_io import (
    append_jsonl,
    atomic_write_json,
    read_jsonl,
    safe_file_lock,
    safe_read_json,
    safe_write_json,
)
from .ib_status import (
    IbHeartbeatStatus,
    check_ib_heartbeat,
)
from .math_utils import (
    clamp,
    safe_divide,
    safe_pct_change,
    safe_ratio,
)
from .pnl_calculator import (
    calc_portfolio_pnl,
    calc_position_pnl,
    calc_position_pnl_from_dict,
    calc_position_pnl_net,
    calc_trade_pnl,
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
from .symbol_utils import get_market_prefix
from .timeout import run_with_timeout
from .trade_stats import (
    TradeStatsResult,
    calc_closed_trades_stats,
    calc_profit_factor,
    calc_win_rate,
)

__all__ = [
    "APIClient",
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitBreakerState",
    "CircuitOpenError",
    "IbHeartbeatStatus",
    "RateLimitError",
    "RateLimiter",
    "RetryConfig",
    "TradeStatsResult",
    "append_jsonl",
    "atomic_write_json",
    "calc_closed_trades_stats",
    "calc_portfolio_pnl",
    "calc_position_pnl",
    "calc_position_pnl_from_dict",
    "calc_position_pnl_net",
    "calc_profit_factor",
    "calc_trade_pnl",
    "calc_win_rate",
    "check_ib_heartbeat",
    "clamp",
    "get_currency_for_symbol",
    "get_fx_rate",
    "get_market_prefix",
    "get_price_in_usd",
    "read_jsonl",
    "retry_with_backoff",
    "run_with_timeout",
    "safe_divide",
    "safe_file_lock",
    "safe_pct_change",
    "safe_ratio",
    "safe_read_json",
    "safe_write_json",
]
