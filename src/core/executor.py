"""Executor protocol and result types for unified trade execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.core.types import SignalDict


@dataclass
class ExecutorResult:
    """Result of an executor operation (enter/exit/modify)."""

    success: bool
    fill_price: float | None
    fill_shares: float | None
    commission: float
    order_ids: dict[str, int] | None
    error: str | None


class BaseExecutor(Protocol):
    """Protocol that all executors must implement."""

    def enter(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: SignalDict,
        **ctx: Any,
    ) -> ExecutorResult: ...

    def exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult: ...

    def modify_stop(
        self,
        symbol: str,
        new_stop_price: float,
        **ctx: Any,
    ) -> bool: ...
