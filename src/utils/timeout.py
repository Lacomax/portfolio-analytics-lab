"""Timeout wrapper for blocking calls (e.g. yfinance).

Uses a shared ThreadPoolExecutor to run blocking functions with a deadline.
On timeout or exception, returns a caller-supplied default value.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable

T = TypeVar("T")

logger = logging.getLogger(__name__)

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="timeout")


def run_with_timeout(
    fn: Callable[..., T],
    timeout: float = 30.0,
    *,
    default: T | None = None,
    label: str = "",
) -> T | None:
    """Run *fn()* in a background thread with a timeout.

    Args:
        fn: Zero-argument callable to execute.
        timeout: Maximum seconds to wait for a result.
        default: Value returned when the call times out.
        label: Human-readable label for log messages (e.g. "SPY history").

    Returns:
        The return value of *fn()*, or *default* on timeout.
    """
    try:
        future = _EXECUTOR.submit(fn)
        return future.result(timeout=timeout)
    except FuturesTimeoutError:
        tag = f" [{label}]" if label else ""
        logger.warning("run_with_timeout: timed out after %.0fs%s", timeout, tag)
        return default
    except Exception:
        tag = f" [{label}]" if label else ""
        logger.debug("run_with_timeout: exception%s", tag, exc_info=True)
        return default
