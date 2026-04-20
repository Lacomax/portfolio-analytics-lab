"""PaperExecutor -- thin adapter over existing entry/exit pipelines.

Implements BaseExecutor protocol by delegating to:
- entry_pipeline.enter_position() for entries
- exit_pipeline.exit_position() for exits
- Direct position.stop_loss mutation for stop modifications
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.executor import ExecutorResult

if TYPE_CHECKING:
    from src.core.types import SignalDict

logger = logging.getLogger(__name__)


class PaperExecutor:
    """Execute trades by writing to paper portfolio state (JSON)."""

    def __init__(
        self,
        entry_pipeline: Any,
        exit_pipeline: Any,
        portfolio: Any,
    ) -> None:
        self._entry_pipeline = entry_pipeline
        self._exit_pipeline = exit_pipeline
        self._portfolio = portfolio

    # ------------------------------------------------------------------
    # BaseExecutor.enter
    # ------------------------------------------------------------------

    def enter(
        self,
        symbol: str,
        direction: str,  # noqa: ARG002 — required by BaseExecutor protocol
        shares: float,  # noqa: ARG002 — required by BaseExecutor protocol
        entry_price: float,  # noqa: ARG002 — required by BaseExecutor protocol
        stop_loss: float,  # noqa: ARG002 — required by BaseExecutor protocol
        target: float,  # noqa: ARG002 — required by BaseExecutor protocol
        signal: SignalDict,
        **ctx: Any,
    ) -> ExecutorResult:
        """Enter position via paper portfolio (sync, writes to JSON state)."""
        try:
            success = self._entry_pipeline.enter_position(
                self._portfolio,
                signal,
                use_smart_sizing=ctx.get("use_smart_sizing", False),
                use_carver_sizing=ctx.get("use_carver_sizing", False),
                df=ctx.get("df"),
                entry_volume_ratio=ctx.get("entry_volume_ratio", 1.0),
            )

            if success:
                pos = self._portfolio.positions.get(symbol)
                commission = pos.entry_commission if pos else 0.0
                return ExecutorResult(
                    success=True,
                    fill_price=None,
                    fill_shares=None,
                    commission=commission,
                    order_ids=None,
                    error=None,
                )
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error="entry_pipeline rejected",
            )

        except Exception as e:
            logger.error("PaperExecutor.enter(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=str(e),
            )

    # ------------------------------------------------------------------
    # BaseExecutor.exit
    # ------------------------------------------------------------------

    def exit(
        self,
        symbol: str,
        shares: float,  # noqa: ARG002 — required by BaseExecutor protocol
        reason: str,
        exit_price: float,
        **ctx: Any,  # noqa: ARG002 — required by BaseExecutor protocol
    ) -> ExecutorResult:
        """Exit position via paper portfolio."""
        try:
            self._exit_pipeline.exit_position(
                self._portfolio,
                symbol,
                reason,
                exit_price,
            )
            return ExecutorResult(
                success=True,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=None,
            )
        except Exception as e:
            logger.error("PaperExecutor.exit(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=str(e),
            )

    # ------------------------------------------------------------------
    # BaseExecutor.modify_stop
    # ------------------------------------------------------------------

    def modify_stop(
        self,
        symbol: str,
        new_stop_price: float,
        **ctx: Any,  # noqa: ARG002 — required by BaseExecutor protocol
    ) -> bool:
        """Modify stop loss on paper position (direct field update)."""
        pos = self._portfolio.positions.get(symbol)
        if pos is None:
            return False
        pos.stop_loss = new_stop_price
        return True
