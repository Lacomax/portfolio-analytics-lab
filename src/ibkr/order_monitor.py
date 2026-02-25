#!/usr/bin/env python3
"""
IB ORDER MONITOR - Continuous stop order health monitoring
============================================================

Background thread that periodically checks all tracked stop orders
and fires a callback when an order becomes orphaned (cancelled/inactive).

Three-layer defense strategy:
    L1 (Immediate)  — _modify_stop_order() failure → auto-recover
    L2 (Periodic)   — This module checks all orders every N seconds
    L3 (Event)      — IB error callback for real-time detection

Usage:
    from src.ibkr.order_monitor import OrderMonitor

    monitor = OrderMonitor(order_manager, check_interval=60)
    monitor.on_orphaned = lambda order_id, symbol, reason: ...
    monitor.track(order_id=43, symbol="AAPL")
    monitor.start()

    # ... later ...
    monitor.untrack(43)
    monitor.stop()
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.ibkr.orders import OrderManager

logger = logging.getLogger(__name__)


@dataclass
class TrackedOrder:
    """State for a single tracked order."""

    order_id: int
    symbol: str
    last_check: float = 0.0
    last_status: str = ""
    consecutive_missing: int = 0


class OrderMonitor:
    """Continuous monitoring of IB stop loss orders.

    Runs a daemon background thread that periodically queries
    ``OrderManager.get_order_status()`` for each tracked order.
    When an order is Missing/Cancelled/Inactive, fires the
    ``on_orphaned`` callback so the trader can auto-recover.

    Attributes:
        on_orphaned: Callback(order_id, symbol, reason) when order unhealthy.
    """

    def __init__(
        self,
        order_manager: OrderManager,
        check_interval: int = 60,
    ):
        self._order_manager = order_manager
        self._check_interval = check_interval

        # Tracked orders: order_id → TrackedOrder
        self._tracked: dict[int, TrackedOrder] = {}
        self._lock = threading.Lock()

        # Callback for unhealthy orders
        self.on_orphaned: Callable[[int, str, str], None] | None = None

        # Thread management
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        # Health tracking: detect frozen/dead thread
        self._last_alive_time: float = 0.0

    def track(self, order_id: int, symbol: str) -> None:
        """Register an order for health monitoring.

        Args:
            order_id: IB order ID to monitor.
            symbol: Associated symbol (for logging/callbacks).
        """
        with self._lock:
            self._tracked[order_id] = TrackedOrder(
                order_id=order_id,
                symbol=symbol,
                last_check=time.time(),
            )
        logger.debug(f"[MONITOR] Tracking order {order_id} ({symbol})")

    def untrack(self, order_id: int) -> None:
        """Remove an order from monitoring.

        Args:
            order_id: IB order ID to stop monitoring.
        """
        with self._lock:
            removed = self._tracked.pop(order_id, None)
        if removed:
            logger.debug(f"[MONITOR] Untracked order {order_id} ({removed.symbol})")

    def start(self) -> None:
        """Start the background monitoring thread."""
        if self._thread and self._thread.is_alive():
            logger.warning("[MONITOR] Already running")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True, name="OrderMonitor")
        self._thread.start()
        logger.info(f"[MONITOR] Started (interval={self._check_interval}s)")

    def stop(self) -> None:
        """Stop the background monitoring thread."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("[MONITOR] Stopped")

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def tracked_count(self) -> int:
        with self._lock:
            return len(self._tracked)

    @property
    def seconds_since_last_check(self) -> float:
        """Seconds since the monitor thread last executed a check loop.

        Returns 0.0 if the thread hasn't started yet. Useful for detecting
        a frozen thread (alive but not executing).
        """
        if self._last_alive_time == 0.0:
            return 0.0
        return time.time() - self._last_alive_time

    def check_all(self) -> list[tuple[int, str, str]]:
        """Check all tracked orders and return list of unhealthy ones.

        Can be called directly (in addition to the background thread).

        Returns:
            List of (order_id, symbol, reason) for unhealthy orders.
        """
        now = time.time()
        unhealthy = []
        to_untrack: list[int] = []  # Filled orders to untrack after iteration

        with self._lock:
            orders_to_check = list(self._tracked.values())

        for tracked in orders_to_check:
            # Throttle: skip if checked recently
            if now - tracked.last_check < self._check_interval * 0.5:
                continue

            status_info = self._order_manager.get_order_status(tracked.order_id)
            tracked.last_check = now

            if status_info is None:
                tracked.consecutive_missing += 1
                reason = (
                    f"Order {tracked.order_id} not found (missing {tracked.consecutive_missing}x)"
                )
                logger.warning(f"[MONITOR] {tracked.symbol}: {reason}")

                # Require 2 consecutive misses before triggering recovery
                # (avoids false positives during IB event processing)
                if tracked.consecutive_missing >= 2:
                    unhealthy.append((tracked.order_id, tracked.symbol, reason))
                continue

            tracked.last_status = status_info.status

            # Active statuses — order is healthy
            if status_info.status in (
                "PreSubmitted",
                "Submitted",
                "PendingSubmit",
            ):
                tracked.consecutive_missing = 0
                continue

            # Filled — stop was legitimately triggered. Position exited via
            # hardware stop on IB. Fire on_orphaned with "Filled" reason
            # so the handler marks CLOSING (prevents exit engine from
            # placing a duplicate SELL on an already-flat position, which
            # would create an unintended SHORT). Bug Prevention #40 + #106.
            # NOTE: The orphan handler (connection_manager.py) handles
            # "filled" specially — it marks CLOSING without placing a
            # replacement stop order.
            if status_info.status == "Filled":
                logger.info(
                    "[MONITOR] %s: Order %s filled (stop triggered) — marking CLOSING + untracking",
                    tracked.symbol,
                    tracked.order_id,
                )
                unhealthy.append(
                    (tracked.order_id, tracked.symbol, f"Filled (stop {tracked.order_id})")
                )
                to_untrack.append(tracked.order_id)
                continue

            # Cancelled/Inactive/Error — needs recovery
            reason = f"Order {tracked.order_id} is {status_info.status}"
            logger.warning(f"[MONITOR] {tracked.symbol}: {reason}")
            unhealthy.append((tracked.order_id, tracked.symbol, reason))

        # Untrack filled orders (safe: iteration used a copy of _tracked)
        for oid in to_untrack:
            self.untrack(oid)

        # Fire callbacks
        for order_id, symbol, reason in unhealthy:
            if self.on_orphaned:
                try:
                    self.on_orphaned(order_id, symbol, reason)
                except Exception:
                    logger.error(
                        f"[MONITOR] Callback error for {symbol}",
                        exc_info=True,
                    )

        return unhealthy

    def _monitor_loop(self) -> None:
        """Background thread main loop."""
        logger.debug("[MONITOR] Thread started")
        while not self._stop_event.is_set():
            self._last_alive_time = time.time()
            try:
                self.check_all()
            except Exception:
                logger.error("[MONITOR] Error in check loop", exc_info=True)

            # Sleep in 1-second increments for responsive shutdown
            for _ in range(self._check_interval):
                if self._stop_event.is_set():
                    break
                time.sleep(1)

        logger.debug("[MONITOR] Thread exiting")

    def get_summary(self) -> dict[str, object]:
        """Get summary of tracked order health."""
        with self._lock:
            total = len(self._tracked)
            details = {}
            for oid, t in self._tracked.items():
                details[t.symbol] = {
                    "order_id": oid,
                    "last_status": t.last_status,
                    "consecutive_missing": t.consecutive_missing,
                }

        return {
            "total_tracked": total,
            "is_running": self.is_running,
            "details": details,
        }
