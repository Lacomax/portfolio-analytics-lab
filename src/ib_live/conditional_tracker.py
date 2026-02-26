"""
Conditional Order Tracker — Phase 4B
=====================================

Manages pending conditional orders with TTL expiry.

Lifecycle:
    1. Scanner decides signal is valid but price is far from ideal entry
       → place_conditional() creates PriceCondition order in IB
    2. Every scan cycle, main loop calls check_and_process()
    3. If order filled → return for Position + Bridge creation
    4. If TTL expired → cancel order, remove from pending
    5. On shutdown / kill switch → cancel_all()

Design decisions:
    - Uses IB PriceCondition attached to a LMT parent order.
      The order sits dormant until the trigger price is touched,
      then executes as a LMT order with brackets.
    - One conditional per symbol (no duplicates).
    - Thread-safe: all mutations under a lock.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.ibkr.orders import OrderManager

logger = logging.getLogger(__name__)


@dataclass
class PendingConditional:
    """Tracks a pending conditional order."""

    symbol: str
    order_id: int
    trigger_price: float  # PriceCondition trigger level
    entry_price: float  # Intended fill price (limit)
    direction: str  # "long" or "short"
    shares: float
    stop_loss: float
    target: float
    signal: dict[str, Any]  # Original signal for bridge creation
    placed_at: float  # time.time() epoch
    expires_at: float  # placed_at + TTL seconds
    portfolio_name: str


class ConditionalTracker:
    """Manages pending conditional orders with TTL expiry.

    Args:
        order_manager: OrderManager instance for placing/cancelling IB orders.
        ttl_minutes: Time-to-live for pending conditional orders.
        max_pending: Maximum number of concurrent pending conditionals.
    """

    def __init__(
        self,
        order_manager: OrderManager,
        ttl_minutes: int = 30,
        max_pending: int = 5,
    ) -> None:
        self.order_manager = order_manager
        self.ttl_seconds = ttl_minutes * 60
        self.max_pending = max_pending
        self.pending: dict[str, PendingConditional] = {}  # symbol -> PendingConditional
        self._lock = threading.Lock()

    def can_place(self) -> bool:
        """True if under max pending limit."""
        with self._lock:
            return len(self.pending) < self.max_pending

    def place(self, conditional: PendingConditional) -> bool:
        """Track a conditional order that has been placed in IB.

        Returns True if tracked, False if at limit or duplicate.
        """
        with self._lock:
            if len(self.pending) >= self.max_pending:
                logger.warning(
                    "[CONDITIONAL] At max pending limit (%d), cannot place %s",
                    self.max_pending,
                    conditional.symbol,
                )
                return False
            if conditional.symbol in self.pending:
                logger.info(
                    "[CONDITIONAL] %s already has pending conditional, skipping",
                    conditional.symbol,
                )
                return False
            self.pending[conditional.symbol] = conditional
            logger.info(
                "[CONDITIONAL] Tracking %s: trigger=$%.2f, entry=$%.2f, "
                "expires in %dm, order_id=%d",
                conditional.symbol,
                conditional.trigger_price,
                conditional.entry_price,
                self.ttl_seconds // 60,
                conditional.order_id,
            )
            return True

    def check_and_process(self) -> list[PendingConditional]:
        """Check all pending orders. Return list of filled ones.

        - Filled → remove from pending, return for Position creation
        - Expired → cancel order, remove from pending
        - Still pending → keep
        """
        now = time.time()
        filled: list[PendingConditional] = []
        expired: list[str] = []
        cancelled: list[str] = []

        with self._lock:
            for sym, cond in list(self.pending.items()):
                # Check if expired
                if now >= cond.expires_at:
                    expired.append(sym)
                    continue

                # Check order status in IB
                order_info = self.order_manager.get_order_status(cond.order_id)
                if order_info is None:
                    # Order disappeared — IB cancelled it or connection issue
                    cancelled.append(sym)
                    continue

                if order_info.status == "Filled":
                    filled.append(cond)
                    del self.pending[sym]
                    logger.info(
                        "[CONDITIONAL] %s: FILLED at trigger=$%.2f",
                        sym,
                        cond.trigger_price,
                    )
                elif order_info.status in ("Cancelled", "Inactive", "ApiCancelled"):
                    cancelled.append(sym)

            # Cancel expired orders
            for sym in expired:
                cond = self.pending.pop(sym)
                try:
                    self.order_manager.cancel_order(cond.order_id)
                except Exception:
                    logger.debug(
                        "[CONDITIONAL] Failed to cancel expired order %d for %s",
                        cond.order_id,
                        sym,
                        exc_info=True,
                    )
                logger.info(
                    "[CONDITIONAL] %s: EXPIRED after %dm",
                    sym,
                    self.ttl_seconds // 60,
                )

            # Clean up cancelled
            for sym in cancelled:
                if sym in self.pending:
                    del self.pending[sym]
                    logger.info("[CONDITIONAL] %s: removed (cancelled/inactive)", sym)

        return filled

    def cancel_all(self) -> int:
        """Cancel all pending conditional orders (for kill switch / shutdown).

        Returns number of orders cancelled.
        """
        with self._lock:
            count = len(self.pending)
            for sym, cond in list(self.pending.items()):
                try:
                    self.order_manager.cancel_order(cond.order_id)
                except Exception:
                    logger.debug(
                        "[CONDITIONAL] Failed to cancel order %d for %s",
                        cond.order_id,
                        sym,
                        exc_info=True,
                    )
            self.pending.clear()
            if count:
                logger.info("[CONDITIONAL] Cancelled all %d pending orders", count)
            return count

    @property
    def count(self) -> int:
        """Number of pending conditional orders."""
        with self._lock:
            return len(self.pending)

    def get_symbols(self) -> list[str]:
        """Symbols with pending conditional orders."""
        with self._lock:
            return list(self.pending.keys())
