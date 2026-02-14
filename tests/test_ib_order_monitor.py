"""Tests for ibkr/order_monitor.py — OrderMonitor stop order health checks."""

from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

from src.ibkr.order_monitor import OrderMonitor


@dataclass
class MockOrderInfo:
    """Minimal mock of ibkr.orders.OrderInfo for testing."""

    status: str


@pytest.fixture
def mock_order_manager():
    mgr = MagicMock()
    mgr.get_order_status = MagicMock(return_value=None)
    return mgr


@pytest.fixture
def monitor(mock_order_manager):
    m = OrderMonitor(order_manager=mock_order_manager, check_interval=1)
    yield m
    if m.is_running:
        m.stop()


class TestTrackUntrack:
    def test_track_adds_order(self, monitor):
        monitor.track(42, "AAPL")
        assert monitor.tracked_count == 1

    def test_untrack_removes_order(self, monitor):
        monitor.track(42, "AAPL")
        monitor.untrack(42)
        assert monitor.tracked_count == 0

    def test_untrack_nonexistent_no_error(self, monitor):
        monitor.untrack(999)  # Should not raise

    def test_multiple_tracks(self, monitor):
        monitor.track(42, "AAPL")
        monitor.track(43, "BTC-USD")
        monitor.track(44, "SAP.DE")
        assert monitor.tracked_count == 3


class TestCheckAll:
    def test_healthy_order(self, monitor, mock_order_manager):
        """Active stop order → no unhealthy reports."""
        mock_order_manager.get_order_status.return_value = MockOrderInfo(
            status="Submitted"
        )
        monitor.track(42, "AAPL")
        # Force check (bypass throttle)
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 0

    def test_cancelled_order(self, monitor, mock_order_manager):
        """Cancelled order → reported as unhealthy."""
        mock_order_manager.get_order_status.return_value = MockOrderInfo(
            status="Cancelled"
        )
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 1
        assert unhealthy[0][0] == 42
        assert unhealthy[0][1] == "AAPL"
        assert "Cancelled" in unhealthy[0][2]

    def test_inactive_order(self, monitor, mock_order_manager):
        mock_order_manager.get_order_status.return_value = MockOrderInfo(
            status="Inactive"
        )
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 1

    def test_filled_order(self, monitor, mock_order_manager):
        """Filled stop → reported (stop triggered, not error)."""
        mock_order_manager.get_order_status.return_value = MockOrderInfo(
            status="Filled"
        )
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 1
        assert "filled" in unhealthy[0][2].lower()

    def test_missing_order_requires_two_misses(self, monitor, mock_order_manager):
        """Missing order needs 2 consecutive misses before triggering."""
        mock_order_manager.get_order_status.return_value = None
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        # First miss → not yet unhealthy
        unhealthy = monitor.check_all()
        assert len(unhealthy) == 0

        # Second miss → now unhealthy
        monitor._tracked[42].last_check = 0
        unhealthy = monitor.check_all()
        assert len(unhealthy) == 1

    def test_presubmitted_is_healthy(self, monitor, mock_order_manager):
        mock_order_manager.get_order_status.return_value = MockOrderInfo(
            status="PreSubmitted"
        )
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 0

    def test_callback_fired(self, monitor, mock_order_manager):
        """on_orphaned callback fires for unhealthy orders."""
        callback = MagicMock()
        monitor.on_orphaned = callback
        mock_order_manager.get_order_status.return_value = MockOrderInfo(
            status="Cancelled"
        )
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        monitor.check_all()
        callback.assert_called_once()
        args = callback.call_args[0]
        assert args[0] == 42
        assert args[1] == "AAPL"
        assert "Cancelled" in args[2]

    def test_throttle_skips_recent_check(self, monitor, mock_order_manager):
        """Orders checked recently should be skipped."""
        mock_order_manager.get_order_status.return_value = MockOrderInfo(
            status="Submitted"
        )
        monitor.track(42, "AAPL")
        # Already checked just now (default from track)

        monitor.check_all()
        # get_order_status should NOT be called due to throttle
        mock_order_manager.get_order_status.assert_not_called()


class TestBackgroundThread:
    def test_start_stop(self, monitor):
        monitor.start()
        assert monitor.is_running
        monitor.stop()
        assert not monitor.is_running

    def test_double_start(self, monitor):
        """Starting twice should not create duplicate threads."""
        monitor.start()
        monitor.start()  # Should warn but not crash
        assert monitor.is_running
        monitor.stop()

    def test_stop_without_start(self, monitor):
        """Stopping without starting should not crash."""
        monitor.stop()


class TestGetSummary:
    def test_summary_structure(self, monitor):
        monitor.track(42, "AAPL")
        summary = monitor.get_summary()
        assert summary["total_tracked"] == 1
        assert "AAPL" in summary["details"]
        assert summary["details"]["AAPL"]["order_id"] == 42

    def test_empty_summary(self, monitor):
        summary = monitor.get_summary()
        assert summary["total_tracked"] == 0
        assert summary["details"] == {}
