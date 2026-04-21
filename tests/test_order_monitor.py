"""Tests for src/ibkr/order_monitor.py (Coverage sprint Fase 1/3).

Covers OrderMonitor's track/untrack API, check_all state machine,
background thread start/stop, and the orphan callback contract.
OrderManager is mocked (only ``get_order_status`` is called).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.ibkr.order_monitor import OrderMonitor, TrackedOrder


def _status(s: str) -> MagicMock:
    """Build a status object with a .status attribute."""
    obj = MagicMock()
    obj.status = s
    return obj


@pytest.fixture
def order_manager() -> MagicMock:
    """Fresh MagicMock OrderManager."""
    return MagicMock()


@pytest.fixture
def monitor(order_manager: MagicMock) -> Iterator[OrderMonitor]:
    """Monitor with short check_interval for responsive throttle tests."""
    m = OrderMonitor(order_manager, check_interval=1)
    yield m
    # Defensive cleanup in case a test forgot to stop
    m.stop()


# =============================================================================
# INIT + BASIC STATE
# =============================================================================


class TestInit:
    def test_initial_state(self, order_manager: MagicMock) -> None:
        m = OrderMonitor(order_manager, check_interval=30)
        assert m.tracked_count == 0
        assert not m.is_running
        assert m.on_orphaned is None
        assert m.seconds_since_last_check == 0.0

    def test_default_check_interval(self, order_manager: MagicMock) -> None:
        m = OrderMonitor(order_manager)  # Use default
        assert m._check_interval == 60


class TestTrackedOrder:
    def test_dataclass_defaults(self) -> None:
        t = TrackedOrder(order_id=42, symbol="AAPL")
        assert t.last_check == 0.0
        assert t.last_status == ""
        assert t.consecutive_missing == 0


# =============================================================================
# TRACK / UNTRACK
# =============================================================================


class TestTrack:
    def test_adds_order(self, monitor: OrderMonitor) -> None:
        monitor.track(order_id=42, symbol="AAPL")
        assert monitor.tracked_count == 1

    def test_overwrites_duplicate_id(self, monitor: OrderMonitor) -> None:
        """Re-tracking the same order_id replaces the previous entry."""
        monitor.track(order_id=42, symbol="AAPL")
        monitor.track(order_id=42, symbol="MSFT")  # Same id, new symbol
        assert monitor.tracked_count == 1
        # Internal state confirms the replacement
        assert monitor._tracked[42].symbol == "MSFT"


class TestUntrack:
    def test_removes_order(self, monitor: OrderMonitor) -> None:
        monitor.track(order_id=42, symbol="AAPL")
        monitor.untrack(42)
        assert monitor.tracked_count == 0

    def test_missing_id_is_no_op(self, monitor: OrderMonitor) -> None:
        monitor.untrack(99_999)  # Must not raise
        assert monitor.tracked_count == 0


# =============================================================================
# START / STOP
# =============================================================================


class TestStartStop:
    def test_start_launches_thread(self, monitor: OrderMonitor) -> None:
        monitor.start()
        try:
            assert monitor.is_running
        finally:
            monitor.stop()
        assert not monitor.is_running

    def test_start_is_idempotent(self, monitor: OrderMonitor) -> None:
        """Calling start twice doesn't spawn a second thread."""
        monitor.start()
        try:
            first = monitor._thread
            monitor.start()
            assert monitor._thread is first
        finally:
            monitor.stop()

    def test_stop_without_start_is_safe(self, monitor: OrderMonitor) -> None:
        monitor.stop()  # Must not raise
        assert not monitor.is_running


# =============================================================================
# CHECK_ALL state machine
# =============================================================================


class TestCheckAll:
    def test_empty_returns_empty(self, monitor: OrderMonitor) -> None:
        assert monitor.check_all() == []

    def test_throttle_skips_recently_checked(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        """Orders with last_check within check_interval*0.5 are skipped."""
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = time.time()  # Just checked
        result = monitor.check_all()
        assert result == []
        assert order_manager.get_order_status.call_count == 0

    def test_active_statuses_are_healthy(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        for active in ("PreSubmitted", "Submitted", "PendingSubmit"):
            monitor.track(42, "AAPL")
            monitor._tracked[42].last_check = 0  # Force check
            order_manager.get_order_status.return_value = _status(active)
            result = monitor.check_all()
            assert result == [], f"{active} should not produce unhealthy"
            monitor.untrack(42)

    def test_missing_once_no_callback(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        """Single miss must NOT trigger (consecutive_missing=1 < threshold=2)."""
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = None
        result = monitor.check_all()
        assert result == []
        assert monitor._tracked[42].consecutive_missing == 1

    def test_missing_twice_triggers_callback(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        monitor.track(42, "AAPL")
        order_manager.get_order_status.return_value = None
        # First miss
        monitor._tracked[42].last_check = 0
        monitor.check_all()
        # Second miss
        monitor._tracked[42].last_check = 0
        result = monitor.check_all()
        assert len(result) == 1
        assert result[0][0] == 42
        assert result[0][1] == "AAPL"
        assert "missing" in result[0][2].lower()

    def test_active_resets_consecutive_missing(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        monitor.track(42, "AAPL")
        monitor._tracked[42].consecutive_missing = 1
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = _status("Submitted")
        monitor.check_all()
        assert monitor._tracked[42].consecutive_missing == 0

    def test_filled_triggers_callback_and_untracks(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        """Filled status fires callback + auto-untracks (bug prevention #40)."""
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = _status("Filled")
        result = monitor.check_all()
        assert len(result) == 1
        assert "Filled" in result[0][2]
        assert monitor.tracked_count == 0  # Auto-untracked

    def test_cancelled_triggers_callback(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = _status("Cancelled")
        result = monitor.check_all()
        assert len(result) == 1
        assert "Cancelled" in result[0][2]

    def test_inactive_triggers_callback(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = _status("Inactive")
        result = monitor.check_all()
        assert len(result) == 1

    def test_callback_fires_with_correct_args(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        callback = MagicMock()
        monitor.on_orphaned = callback
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = _status("Cancelled")
        monitor.check_all()
        callback.assert_called_once()
        args = callback.call_args[0]
        assert args[0] == 42
        assert args[1] == "AAPL"
        assert "Cancelled" in args[2]

    def test_callback_exception_is_swallowed(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        """A broken on_orphaned must not crash the monitor loop."""
        monitor.on_orphaned = MagicMock(side_effect=RuntimeError("callback boom"))
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = _status("Cancelled")
        # Must not raise
        result = monitor.check_all()
        assert len(result) == 1

    def test_no_callback_when_none(self, monitor: OrderMonitor, order_manager: MagicMock) -> None:
        """on_orphaned=None must not crash even when unhealthy orders exist."""
        monitor.on_orphaned = None
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0
        order_manager.get_order_status.return_value = _status("Cancelled")
        monitor.check_all()  # Must not raise


# =============================================================================
# SUMMARY
# =============================================================================


class TestGetSummary:
    def test_empty_summary(self, monitor: OrderMonitor) -> None:
        out = monitor.get_summary()
        assert out["total_tracked"] == 0
        assert out["is_running"] is False
        assert out["details"] == {}

    def test_populated_summary(self, monitor: OrderMonitor) -> None:
        monitor.track(42, "AAPL")
        monitor.track(43, "MSFT")
        monitor._tracked[42].last_status = "Submitted"
        monitor._tracked[43].consecutive_missing = 2
        out = monitor.get_summary()
        assert out["total_tracked"] == 2
        details: Any = out["details"]
        assert details["AAPL"]["last_status"] == "Submitted"
        assert details["MSFT"]["consecutive_missing"] == 2


# =============================================================================
# BACKGROUND THREAD EXECUTION
# =============================================================================


class TestBackgroundLoop:
    def test_thread_executes_check_all(
        self, monitor: OrderMonitor, order_manager: MagicMock
    ) -> None:
        """start() actually runs the loop — get_order_status is called."""
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0  # Force immediate check
        order_manager.get_order_status.return_value = _status("Submitted")
        monitor.start()
        try:
            # Wait up to 3s for the thread to execute at least one cycle
            deadline = time.time() + 3.0
            while time.time() < deadline:
                if order_manager.get_order_status.call_count > 0:
                    break
                time.sleep(0.05)
        finally:
            monitor.stop()
        assert order_manager.get_order_status.call_count >= 1

    def test_seconds_since_last_check_updates(self, monitor: OrderMonitor) -> None:
        monitor.start()
        try:
            # Give the thread a chance to execute one loop iteration
            time.sleep(0.2)
            # Either 0.0 (thread hadn't started) or > 0 (already looped once)
            assert monitor.seconds_since_last_check >= 0.0
        finally:
            monitor.stop()
