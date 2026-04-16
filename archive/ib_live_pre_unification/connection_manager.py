"""
IB Live V4 Connection Manager — Standalone Functions
=====================================================

Extracted from IBLiveTraderV4 methods (ib_live_v4.py):
  - _connect_with_retry  (line 2901) → connect_with_retry
  - _setup_order_manager (line 2934) → setup_order_manager
  - _start_order_monitor (line 2945) → start_order_monitor
  - _on_ib_error         (line 2879) → on_ib_error
  - _on_orphaned_order   (line 2806) → on_orphaned_order
  - _shutdown            (line 3572) → shutdown

Each function takes explicit parameters instead of ``self``, making them
testable without instantiating the full trader class.

Created: 2026-02-11
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from src.config import get_config
from src.core.symbol_registry import get_fx_rate, get_usd_to_native
from src.ibkr.order_monitor import OrderMonitor
from src.ibkr.orders import OrderManager, get_tick_size, round_to_tick_size

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable
    from concurrent.futures import ThreadPoolExecutor

    from src.ibkr.connector import IBKRConnector
    from src.ibkr.position_bridge import IBPositionBridge

logger = logging.getLogger(__name__)

# Max consecutive orphan recovery attempts before giving up
MAX_ORPHAN_RETRIES = 5

# Rate-limit orphan warnings: symbol → last_warning_time
_orphan_warn_times: dict[str, float] = {}
_ORPHAN_WARN_INTERVAL = 3600  # Log WARNING at most once per hour per symbol


# =========================================================================
# CONNECT WITH RETRY
# =========================================================================


def connect_with_retry(
    connector: IBKRConnector,
    shutdown_check_fn: Callable[[], bool],
    write_heartbeat_fn: Callable[[str], None],
    log: logging.Logger | None = None,
    notify_fn: Callable[[str], None] | None = None,
) -> bool:
    """Connect to IB Gateway with infinite retry.

    Instead of giving up after N attempts (which kills the daemon),
    this loops forever with exponential backoff (30s, 60s, 90s, ...
    capped at 5 minutes). The watchdog can see the "connecting" status
    in the heartbeat file.

    After 10 minutes of continuous failure, sends a Telegram escalation
    alert via *notify_fn*.  Subsequent reminders fire every 30 minutes.

    Args:
        connector: IBKRConnector instance (must not be None).
        shutdown_check_fn: Callable that returns True when shutdown is
            requested — used to break out of the retry loop.
        write_heartbeat_fn: Callable(status) to write heartbeat with
            a status string (e.g. "connecting").
        log: Logger instance (falls back to module logger).
        notify_fn: Optional callable(msg) to send Telegram alerts
            for prolonged disconnection.

    Returns:
        True if connected successfully, False if shutdown was requested
        before a connection could be established.
    """
    _log = log or logger

    app_cfg = get_config()
    ib_cfg = app_cfg.ib_live_v4

    attempt = 0
    start_time = time.time()
    last_escalation_time = 0.0
    escalation_sent = False

    while not shutdown_check_fn():
        attempt += 1
        try:
            if connector.connect(
                max_retries=ib_cfg.max_reconnect_attempts,
                zombie_wait_seconds=ib_cfg.zombie_wait_seconds,
            ):
                if escalation_sent and notify_fn:
                    elapsed_min = int((time.time() - start_time) / 60)
                    notify_fn(f"IB CONNECTION RESTORED after {elapsed_min} min of retries")
                return True
        except Exception as e:
            _log.error("[CONNECT] Attempt %s error: %s", attempt, e)

        wait = min(30 * attempt, 300)  # 30s, 60s, 90s, ... cap 5min
        _log.warning("[CONNECT] Retry in %ss (attempt %s)...", wait, attempt)
        write_heartbeat_fn("connecting")

        # ── Prolonged disconnection alert ────────────────────────
        elapsed = time.time() - start_time
        if (
            notify_fn
            and elapsed >= 600  # 10 minutes
            and (not escalation_sent or (time.time() - last_escalation_time >= 1800))
        ):
            mins = int(elapsed / 60)
            notify_fn(
                f"IB DISCONNECTED {mins} min — check if TWS/Gateway is running (attempt {attempt})"
            )
            last_escalation_time = time.time()
            escalation_sent = True

        # Sleep in 1s increments for responsive shutdown
        for _ in range(wait):
            if shutdown_check_fn():
                return False
            time.sleep(1)
    return False


# =========================================================================
# SETUP ORDER MANAGER
# =========================================================================


def setup_order_manager(
    connector: IBKRConnector,
    existing_order_manager: OrderManager | None,
    on_error_callback: Callable[..., Any],
    log: logging.Logger | None = None,
) -> OrderManager | None:
    """Create OrderManager from connector if not already injected.

    Also registers the IB error callback (Layer 3 stop protection)
    on the connector.

    Args:
        connector: IBKRConnector instance.
        existing_order_manager: If already injected (e.g. for testing),
            this will be returned as-is. Pass None to create a new one.
        on_error_callback: IB error event handler to register on the
            connector (Layer 3 stop protection).
        log: Logger instance (falls back to module logger).

    Returns:
        The OrderManager instance (new or existing), or None if the
        connector's IB app is not available.
    """
    _log = log or logger

    order_manager = existing_order_manager

    if order_manager is None and connector.ib:
        order_manager = OrderManager(
            connector.ib,
            connector.account_id,  # type: ignore[arg-type]
        )
        _log.info("[CONNECT] OrderManager created")

    # Re-adopt existing IB orders so get_order_status() / cancel_order()
    # work after daemon restart.  Without this, active_orders is empty
    # and OrderMonitor treats every pre-existing stop as "orphaned",
    # placing duplicate stops on IB.  Bug Prevention #60.
    if order_manager and connector.ib:
        for trade in connector.ib.trades():
            oid = trade.order.orderId
            if oid and oid not in order_manager.active_orders:
                order_manager.active_orders[oid] = trade
        if order_manager.active_orders:
            _log.info(
                "[CONNECT] Re-adopted %d existing IB orders",
                len(order_manager.active_orders),
            )

    # Register IB error callback (Layer 3 stop protection)
    if connector.ib:
        connector.on_error_callback = on_error_callback

    return order_manager


# =========================================================================
# PnL STREAMING
# =========================================================================


def setup_pnl_streaming(
    connector: IBKRConnector,
    state: Any,
    log: logging.Logger | None = None,
) -> None:
    """Subscribe to IB account PnL streaming and wire to TraderState.

    Updates ``state.ib_daily_pnl``, ``state.ib_unrealized_pnl``,
    ``state.ib_realized_pnl`` in real time via IB's ``reqPnL`` callback.

    Args:
        connector: Connected IBKRConnector.
        state: TraderState with ib_*_pnl fields.
        log: Logger (falls back to module logger).
    """
    _log = log or logger

    def on_pnl(daily: float | None, unrealized: float | None, realized: float | None) -> None:
        state.ib_daily_pnl = daily
        state.ib_unrealized_pnl = unrealized
        state.ib_realized_pnl = realized

    req_id = connector.subscribe_pnl(on_pnl_update=on_pnl)
    if req_id is not None:
        _log.info("PnL streaming active (reqId=%s)", req_id)
    else:
        _log.warning("PnL streaming not available — using calculated P&L only")


# =========================================================================
# START ORDER MONITOR
# =========================================================================


def start_order_monitor(
    order_manager: OrderManager | None,
    positions: dict[str, IBPositionBridge],
    on_orphan_fn: Callable[[int, str, str], None],
    dry_run: bool = False,
    log: logging.Logger | None = None,
) -> OrderMonitor | None:
    """Start or restart the OrderMonitor (Layer 2 stop protection).

    Creates a new OrderMonitor, registers the orphan callback, starts
    its background thread, and re-tracks all existing stop orders from
    the positions dict.

    Args:
        order_manager: OrderManager instance. If None or if dry_run is
            True, no monitor is created.
        positions: Dict of open positions (symbol -> IBPositionBridge).
            Existing stop order IDs are re-tracked on the new monitor.
        on_orphan_fn: Callback(order_id, symbol, reason) invoked when
            a stop order becomes unhealthy.
        dry_run: If True, skip monitor creation (no real orders).
        log: Logger instance (falls back to module logger).

    Returns:
        The new OrderMonitor instance, or None if skipped.
    """
    _log = log or logger

    if dry_run or not order_manager:
        return None

    app_cfg = get_config()
    ib_cfg = app_cfg.ib_live_v4

    order_monitor = OrderMonitor(
        order_manager=order_manager,
        check_interval=ib_cfg.order_monitor_interval,
    )
    order_monitor.on_orphaned = on_orphan_fn
    order_monitor.start()

    # Re-track existing stop orders
    tracked_count = 0
    for sym, bridge in positions.items():
        if bridge.orders.sl_order_id:
            order_monitor.track(bridge.orders.sl_order_id, sym)
            tracked_count += 1

    if tracked_count:
        _log.info(
            "[MONITOR] Started — re-tracked %d existing stop orders",
            tracked_count,
        )
        # Immediate verification: pre-set consecutive_missing=1 for re-tracked
        # orders so the FIRST check_all() miss triggers orphan recovery instead
        # of requiring 2 misses (~120s unprotected window). Bug fix v3.48.9.
        with order_monitor._lock:
            for tracked in order_monitor._tracked.values():
                tracked.consecutive_missing = 1
        _log.info(
            "[MONITOR] Pre-set consecutive_missing=1 for %d re-tracked orders "
            "(immediate orphan detection on first check)",
            tracked_count,
        )
    else:
        _log.info("[MONITOR] Started — no existing stop orders to track")

    return order_monitor


# =========================================================================
# IB ERROR CALLBACK (Layer 3 stop protection)
# =========================================================================


def on_ib_error(
    reqId: int,
    errorCode: int,
    errorString: str,
    positions: dict[str, IBPositionBridge],
    on_orphan_fn: Callable[[int, str, str], None],
    log: logging.Logger | None = None,
    _contract: Any = None,
) -> None:
    """IB error event handler -- detect stop order cancellations.

    When IB reports a critical error on a tracked stop order, this
    delegates to the orphan handler to attempt recovery.

    This function is designed to be used as the ``on_error_callback``
    on ``IBKRConnector``. The connector calls it with
    ``(reqId, errorCode, errorString)``; ``contract`` is optional and
    passed by some IB error paths.

    Args:
        reqId: IB request/order ID that triggered the error.
        errorCode: IB error code.
        errorString: Human-readable error description from IB.
        positions: Dict of open positions (symbol -> IBPositionBridge).
            Used to match the errored order ID to a symbol.
        on_orphan_fn: Callback(order_id, symbol, reason) to handle the
            orphaned stop order.
        log: Logger instance (falls back to module logger).
        contract: IB Contract object (optional, not used in logic but
            part of the IB error callback signature).
    """
    _log = log or logger

    critical_codes = {201, 202, 104, 105, 110, 161}
    if errorCode not in critical_codes:
        return

    for sym, bridge in positions.items():
        if bridge.orders.sl_order_id == reqId:
            _log.error(
                "[IB_ERROR] Stop order %s for %s: %s — %s",
                reqId,
                sym,
                errorCode,
                errorString,
            )
            on_orphan_fn(reqId, sym, f"IB error {errorCode}")
            break


# =========================================================================
# ORPHANED ORDER HANDLER (Layer 2+3 stop protection)
# =========================================================================


def on_orphaned_order(
    order_id: int,
    symbol: str,
    reason: str,
    order_monitor: OrderMonitor | None,
    positions: dict[str, IBPositionBridge],
    positions_lock: threading.Lock,
    place_protective_stop_fn: Callable[[str, str, float, float], int | None],
    save_state_fn: Callable[[], None],
    log: logging.Logger | None = None,
    max_retries: int = MAX_ORPHAN_RETRIES,
    order_manager: OrderManager | None = None,
) -> None:
    """Callback when OrderMonitor detects an unhealthy stop order.

    Wrapped in try/except because this runs from the OrderMonitor
    background thread -- an unhandled exception here would kill the
    monitor thread silently.

    Limits recovery attempts to ``max_retries`` to prevent infinite
    loops for positions that don't exist in IB.

    Args:
        order_id: The IB order ID of the unhealthy stop order.
        symbol: The trading symbol associated with the order.
        reason: Human-readable reason for the orphan detection
            (e.g. "Cancelled", "IB error 202").
        order_monitor: The OrderMonitor instance (for track/untrack).
            May be None if the monitor was stopped.
        positions: Dict of open positions (symbol -> IBPositionBridge).
        positions_lock: Threading lock for safe position dict access.
        place_protective_stop_fn: Callback
            ``(symbol, direction, shares, stop_price) -> order_id | None``
            that places a new standalone protective stop order.
        save_state_fn: Callback to persist state after updating order IDs.
        log: Logger instance (falls back to module logger).
        max_retries: Max consecutive failures before giving up on a symbol.
        order_manager: OrderManager for cancelling old stop before replacement.
            If None, old stop is not explicitly cancelled (legacy behavior).
    """
    _log = log or logger

    try:
        bridge = positions.get(symbol)
        if not bridge or not bridge.is_open:
            # Untrack -- position gone or CLOSING
            if order_monitor:
                order_monitor.untrack(order_id)
            return

        # Bug Prevention #41: Do NOT recover stops for CLOSING positions.
        # EOD close cancels the existing SL then places a market close order.
        # If orphan recovery fires during the close wait window and places
        # a replacement stop, both orders fill at market open → phantom
        # position. Defense-in-depth: execute_full_exit() now sets CLOSING
        # before wait_for_fill(), so is_open above should already catch
        # this. But check explicitly in case of edge timing.
        if bridge.orders.state == "CLOSING":
            _log.info(
                "[ORPHAN] %s: Skipping recovery — position is CLOSING "
                "(close order %s pending). Untracking stop %s.",
                symbol,
                bridge.orders.close_order_id,
                order_id,
            )
            if order_monitor:
                order_monitor.untrack(order_id)
            return

        # Bug Prevention #40: Stop FILLED = position legitimately exited.
        # Do NOT place replacement (would create unwanted naked position
        # that fills immediately if price is past stop → infinite loop).
        # Mark CLOSING so the exit cycle's CLOSING check records the
        # trade with proper fill price from IB.
        if "filled" in reason.lower():
            _log.info(
                "[ORPHAN] %s: Stop order %s FILLED — position stopped "
                "out. Marking CLOSING for exit cycle cleanup "
                "(NOT replacing stop).",
                symbol,
                order_id,
            )
            with positions_lock:
                if order_monitor:
                    order_monitor.untrack(order_id)
                bridge.orders.state = "CLOSING"
                bridge.orders.close_order_id = order_id
                bridge.orders.sl_order_id = None
                save_state_fn()
            return

        # C2 fix: Error 201 = IB paper account restriction for certain
        # exchanges (e.g. Oslo .OL). Stop orders will NEVER work here.
        # Fall back to software-managed stops (same as spot crypto).
        if "error 201" in reason.lower():
            _log.warning(
                "[ORPHAN] %s: Error 201 — falling back to software-managed "
                "stop (exchange does not support hardware stops)",
                symbol,
            )
            with positions_lock:
                if order_monitor:
                    order_monitor.untrack(order_id)
                bridge.orders.software_stop = True
                bridge.orders.sl_order_id = None
                bridge.last_ib_stop_price = bridge.effective_stop()
                bridge.reset_stop_failures()
                save_state_fn()
            return

        # Check retry limit
        failures = bridge.record_stop_failure()
        if failures > max_retries:
            _log.error(
                "[ORPHAN] %s: %d consecutive failures — "
                "STOPPING recovery (likely phantom position). "
                "Reconciliation will auto-remove if confirmed.",
                symbol,
                failures,
            )
            if order_monitor:
                order_monitor.untrack(order_id)
            return

        # Rate-limit orphan warnings: WARNING once per hour per symbol,
        # DEBUG for subsequent attempts (prevents 45K+ warning lines)
        now = time.time()
        last_warn = _orphan_warn_times.get(symbol, 0.0)
        if now - last_warn >= _ORPHAN_WARN_INTERVAL:
            _orphan_warn_times[symbol] = now
            _log.warning(
                "[ORPHAN] %s: %s — auto-recovering (attempt %d/%d)",
                symbol,
                reason,
                failures,
                max_retries,
            )
        else:
            _log.debug(
                "[ORPHAN] %s: %s — auto-recovering (attempt %d/%d)",
                symbol,
                reason,
                failures,
                max_retries,
            )

        # Cancel old stop on IB before placing replacement (Bug Prevention #60).
        # Matches the cancel-before-replace pattern in sync_stop_to_ib().
        if order_manager:
            try:
                order_manager.cancel_order(order_id)
            except Exception:
                _log.debug("Old stop %s cancel failed (may already be gone)", order_id)

        # Round stop price to contract tick size before placement (C1 fix).
        # place_protective_stop() also rounds internally, but hardcoded tick
        # bands may not match IB's actual MiFID II bands (e.g. BA.L Error 110
        # repeated 6 times). Rounding here in native currency ensures the
        # price is on a valid tick boundary before the second conversion.
        raw_stop_usd = bridge.effective_stop()
        native_stop = get_usd_to_native(raw_stop_usd, symbol)
        tick = get_tick_size(symbol, native_stop)
        rounded_native = round_to_tick_size(native_stop, tick_size=tick)
        if rounded_native and rounded_native > 0:
            fx = get_fx_rate(symbol)
            stop_usd = rounded_native * fx if fx > 0 else raw_stop_usd
        else:
            stop_usd = raw_stop_usd

        # Place replacement stop
        new_id = place_protective_stop_fn(
            symbol,
            bridge.position.direction,
            bridge.position.shares,
            stop_usd,
        )

        if new_id:
            # Untrack old, track new
            with positions_lock:
                if order_monitor:
                    order_monitor.untrack(order_id)
                    order_monitor.track(new_id, symbol)
                bridge.orders.sl_order_id = new_id
                bridge.last_ib_stop_price = bridge.effective_stop()
                # NOTE: Do NOT reset_stop_failures() here.
                # placeOrder() returns an ID immediately (async), but IB may
                # reject 20-200ms later (e.g. Error 110 tick size). Resetting
                # the counter here prevented MAX_ORPHAN_RETRIES from ever
                # being reached, causing infinite recovery loops (v3.59.2 fix).
                # The counter resets naturally via sync_stop_to_ib() on a
                # successful modify (confirmed synchronously).
                save_state_fn()
            _log.info("[ORPHAN] %s: Replaced stop %s → %s", symbol, order_id, new_id)
    except Exception:
        _log.error(
            "[ORPHAN] Recovery failed for %s (order_id=%s)",
            symbol,
            order_id,
            exc_info=True,
        )


# =========================================================================
# GRACEFUL SHUTDOWN
# =========================================================================


def shutdown(
    connector: IBKRConnector | None,
    order_monitor: OrderMonitor | None,
    fetch_executor: ThreadPoolExecutor,
    positions: dict[str, IBPositionBridge],
    save_state_fn: Callable[[], None],
    dry_run: bool,
    equity: float,
    notify_fn: Callable[[str], None],
    log: logging.Logger | None = None,
) -> None:
    """Graceful shutdown: save state, stop monitors, disconnect.

    Args:
        connector: IBKRConnector instance (may be None in dry-run).
        order_monitor: OrderMonitor instance (may be None).
        fetch_executor: ThreadPoolExecutor used for async price fetches.
        positions: Dict of open positions (for count in notification).
        save_state_fn: Callback to persist current state to disk.
        dry_run: If True, skip IB disconnect.
        equity: Current equity value (for shutdown notification).
        notify_fn: Callback(message) to send shutdown notification
            (e.g. via Telegram).
        log: Logger instance (falls back to module logger).
    """
    _log = log or logger

    _log.info("Shutting down...")
    notify_fn(f"SHUTDOWN | Equity: ${equity:,.2f} | Positions: {len(positions)}")

    if order_monitor:
        order_monitor.stop()

    fetch_executor.shutdown(wait=False)

    save_state_fn()

    if connector and not dry_run:
        connector.disconnect()

    _log.info("Shutdown complete")
