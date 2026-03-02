"""IBExecutor -- IB API adapter behind BaseExecutor protocol.

Wraps existing entry_executor, exit functions, and order_manager
to execute trades via Interactive Brokers. All blocking IB operations
run in a ThreadPoolExecutor to avoid blocking the paper trader main loop.

Holds references to: connector, order_manager, order_monitor, contract_cache.
On IB disconnection, returns failure gracefully (never crashes caller).
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from src.core.executor import ExecutorResult

logger = logging.getLogger(__name__)


class IBExecutor:
    """Execute trades via Interactive Brokers API."""

    def __init__(
        self,
        connector: Any | None,
        order_manager: Any | None,
        order_monitor: Any | None,
        contract_cache: dict[str, Any],
        config: Any,
        portfolio_name: str,
        *,
        dry_run: bool = False,
        positions_lock: threading.Lock | None = None,
        notify_fn: Any | None = None,
        log_decision_fn: Any | None = None,
        save_state_fn: Any | None = None,
    ) -> None:
        self._connector = connector
        self._order_manager = order_manager
        self._order_monitor = order_monitor
        self._contract_cache = contract_cache
        self._config = config
        self._portfolio_name = portfolio_name
        self._dry_run = dry_run
        self._positions_lock = positions_lock or threading.Lock()
        self._notify_fn = notify_fn
        self._log_decision_fn = log_decision_fn
        self._save_state_fn = save_state_fn

        # Track stop order IDs per symbol for modify_stop()
        self._stop_order_ids: dict[str, int] = {}

        # Thread pool for async IB operations
        self._thread_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ib_exec")

    @property
    def is_connected(self) -> bool:
        """Check if IB connection is available."""
        return self._connector is not None and self._order_manager is not None

    def enter(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: dict[str, Any],
        **ctx: Any,
    ) -> ExecutorResult:
        """Enter position via IB bracket order."""
        if not self.is_connected:
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error="IB not connected",
            )

        try:
            return self._execute_entry(
                symbol,
                direction,
                shares,
                entry_price,
                stop_loss,
                target,
                signal,
                **ctx,
            )
        except Exception as e:
            logger.error("IBExecutor.enter(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=str(e),
            )

    def exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult:
        """Exit position via IB close order."""
        if not self.is_connected:
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error="IB not connected",
            )

        try:
            return self._execute_exit(symbol, shares, reason, exit_price, **ctx)
        except Exception as e:
            logger.error("IBExecutor.exit(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=str(e),
            )

    def modify_stop(
        self,
        symbol: str,
        new_stop_price: float,
        **ctx: Any,
    ) -> bool:
        """Modify bracket stop order price on IB."""
        if not self.is_connected:
            return False

        stop_order_id = self._stop_order_ids.get(symbol)
        if stop_order_id is None:
            logger.warning("IBExecutor.modify_stop(%s): no stop order ID tracked", symbol)
            return False

        try:
            assert self._order_manager is not None  # guarded by is_connected
            success: bool = bool(self._order_manager.modify_order(stop_order_id, new_stop_price))
            if success:
                logger.info(
                    "IBExecutor: modified stop %s -> %.2f (order %d)",
                    symbol,
                    new_stop_price,
                    stop_order_id,
                )
            else:
                logger.warning(
                    "IBExecutor: failed to modify stop %s (order %d)",
                    symbol,
                    stop_order_id,
                )
            return success
        except Exception as e:
            logger.error("IBExecutor.modify_stop(%s) failed: %s", symbol, e, exc_info=True)
            return False

    def track_stop_order(self, symbol: str, stop_order_id: int) -> None:
        """Register stop order ID for a symbol (called after entry)."""
        self._stop_order_ids[symbol] = stop_order_id

    def untrack_stop_order(self, symbol: str) -> None:
        """Remove stop order tracking (called after exit)."""
        self._stop_order_ids.pop(symbol, None)

    def _execute_entry(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: dict[str, Any],
        **ctx: Any,
    ) -> ExecutorResult:
        """Internal entry logic -- placeholder for Phase 1 integration (Task 7)."""
        raise NotImplementedError("IBExecutor._execute_entry -- connect in Task 7")

    def _execute_exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult:
        """Internal exit logic -- placeholder for Phase 2."""
        raise NotImplementedError("IBExecutor._execute_exit -- connect in Phase 2")

    def shutdown(self) -> None:
        """Clean shutdown of thread pool."""
        self._thread_pool.shutdown(wait=False)
