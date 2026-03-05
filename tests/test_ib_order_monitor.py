"""Tests for ibkr/order_monitor.py — OrderMonitor stop order health checks.

Also tests _handle_orphan_stop() from src/ib_live/connection_manager.py
since it's the callback handler for the OrderMonitor.
"""

import threading
from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

from src.ibkr.order_monitor import OrderMonitor

pytestmark = pytest.mark.ib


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
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="Submitted")
        monitor.track(42, "AAPL")
        # Force check (bypass throttle)
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 0

    def test_cancelled_order(self, monitor, mock_order_manager):
        """Cancelled order → reported as unhealthy."""
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="Cancelled")
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 1
        assert unhealthy[0][0] == 42
        assert unhealthy[0][1] == "AAPL"
        assert "Cancelled" in unhealthy[0][2]

    def test_inactive_order(self, monitor, mock_order_manager):
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="Inactive")
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 1

    def test_filled_order_fires_callback_and_untracks(self, monitor, mock_order_manager):
        """Filled stop → fires on_orphaned with 'Filled' reason + untracks.

        Bug #106 fix: The on_orphaned callback marks the position CLOSING,
        preventing the exit engine from placing a duplicate SELL on an
        already-flat position (which would create an unintended SHORT).
        The orphan handler handles 'Filled' reason specially — it marks
        CLOSING without placing a replacement stop (Bug Prevention #40).
        """
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="Filled")
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 1  # Reported to fire callback
        assert "Filled" in unhealthy[0][2]
        assert monitor.tracked_count == 0  # Auto-untracked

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
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="PreSubmitted")
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        unhealthy = monitor.check_all()
        assert len(unhealthy) == 0

    def test_callback_fired(self, monitor, mock_order_manager):
        """on_orphaned callback fires for unhealthy orders."""
        callback = MagicMock()
        monitor.on_orphaned = callback
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="Cancelled")
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        monitor.check_all()
        callback.assert_called_once()
        args = callback.call_args[0]
        assert args[0] == 42
        assert args[1] == "AAPL"
        assert "Cancelled" in args[2]

    def test_filled_order_callback_fired_with_filled_reason(self, monitor, mock_order_manager):
        """Filled stop MUST fire on_orphaned with 'Filled' reason (Bug #106).

        The orphan handler handles 'Filled' specially: marks CLOSING
        without placing a replacement stop (Bug Prevention #40 still safe).
        This prevents the exit engine from placing a duplicate close order
        on an already-flat position (which would create a phantom SHORT).
        """
        callback = MagicMock()
        monitor.on_orphaned = callback
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="Filled")
        monitor.track(42, "AAPL")
        monitor._tracked[42].last_check = 0

        monitor.check_all()
        callback.assert_called_once()
        assert "Filled" in callback.call_args[0][2]

    def test_throttle_skips_recent_check(self, monitor, mock_order_manager):
        """Orders checked recently should be skipped."""
        mock_order_manager.get_order_status.return_value = MockOrderInfo(status="Submitted")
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


# =========================================================================
# _handle_orphan_stop tests (Bug Prevention #40)
# =========================================================================


class TestHandleOrphanStop:
    """Test _handle_orphan_stop — the on_orphaned callback handler.

    Bug Prevention #40: When a stop order FILLS (legitimate exit), the
    handler must NOT place a replacement stop. It should mark the position
    CLOSING and let the exit cycle handle trade recording.

    HUBS bug (2026-02-17): Stop filled → replacement placed → filled
    immediately → infinite loop creating 144 unwanted shares.
    """

    @pytest.fixture
    def orphan_setup(self):
        """Create the dependencies for _handle_orphan_stop()."""
        from src.core.types import Position
        from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

        bridge = IBPositionBridge(
            position=Position(
                symbol="HUBS",
                direction="short",
                entry_price=243.36,
                shares=72.0,
                stop_loss=246.50,
                target=230.0,
            ),
            orders=IBOrderState(
                parent_order_id=100,
                sl_order_id=270,
                state="OPEN",
            ),
        )
        positions = {"HUBS": bridge}
        positions_lock = threading.Lock()
        mock_monitor = MagicMock(spec=OrderMonitor)
        place_stop_fn = MagicMock(return_value=999)
        save_state_fn = MagicMock()

        return {
            "bridge": bridge,
            "positions": positions,
            "positions_lock": positions_lock,
            "order_monitor": mock_monitor,
            "place_stop_fn": place_stop_fn,
            "save_state_fn": save_state_fn,
        }

    def _call_handler(self, setup, order_id, symbol, reason):
        from src.ib_live.connection_manager import on_orphaned_order

        on_orphaned_order(
            order_id=order_id,
            symbol=symbol,
            reason=reason,
            order_monitor=setup["order_monitor"],
            positions=setup["positions"],
            positions_lock=setup["positions_lock"],
            place_protective_stop_fn=setup["place_stop_fn"],
            save_state_fn=setup["save_state_fn"],
        )

    def test_filled_stop_does_not_place_replacement(self, orphan_setup):
        """Filled stop must NOT trigger replacement (prevents HUBS bug)."""
        self._call_handler(orphan_setup, 270, "HUBS", "Order 270 filled (stop triggered)")
        orphan_setup["place_stop_fn"].assert_not_called()

    def test_filled_stop_marks_closing(self, orphan_setup):
        """Filled stop marks position CLOSING for exit cycle cleanup."""
        self._call_handler(orphan_setup, 270, "HUBS", "Order 270 filled (stop triggered)")
        bridge = orphan_setup["bridge"]
        assert bridge.orders.state == "CLOSING"
        assert bridge.orders.close_order_id == 270
        assert bridge.orders.sl_order_id is None

    def test_filled_stop_saves_state(self, orphan_setup):
        """Filled stop must persist the CLOSING state."""
        self._call_handler(orphan_setup, 270, "HUBS", "Order 270 filled (stop triggered)")
        orphan_setup["save_state_fn"].assert_called_once()

    def test_filled_stop_untracks_order(self, orphan_setup):
        """Filled stop must untrack from OrderMonitor."""
        self._call_handler(orphan_setup, 270, "HUBS", "Order 270 filled (stop triggered)")
        orphan_setup["order_monitor"].untrack.assert_called_once_with(270)

    def test_cancelled_stop_still_places_replacement(self, orphan_setup):
        """Cancelled stop (not filled) should still place replacement."""
        self._call_handler(orphan_setup, 270, "HUBS", "Order 270 is Cancelled")
        orphan_setup["place_stop_fn"].assert_called_once()

    def test_missing_stop_still_places_replacement(self, orphan_setup):
        """Missing stop (not filled) should still place replacement."""
        self._call_handler(
            orphan_setup,
            270,
            "HUBS",
            "Order 270 not found (missing 2x)",
        )
        orphan_setup["place_stop_fn"].assert_called_once()

    def test_position_not_found_skips(self, orphan_setup):
        """No bridge for symbol → untrack and return."""
        self._call_handler(orphan_setup, 270, "UNKNOWN", "Order 270 filled (stop triggered)")
        orphan_setup["place_stop_fn"].assert_not_called()
        orphan_setup["save_state_fn"].assert_not_called()

    def test_closing_position_skips_recovery(self, orphan_setup):
        """CLOSING position must NOT trigger stop replacement (Bug #41).

        When EOD close cancels the existing SL and places a close order,
        the orphan monitor may detect the cancelled SL. If the position
        is already CLOSING, recovery must be skipped to prevent two BUY
        orders (close + replacement stop) both filling at market open.
        """
        bridge = orphan_setup["bridge"]
        bridge.orders.state = "CLOSING"
        bridge.orders.close_order_id = 500
        self._call_handler(orphan_setup, 270, "HUBS", "Order 270 is Cancelled")
        orphan_setup["place_stop_fn"].assert_not_called()
        orphan_setup["order_monitor"].untrack.assert_called_once_with(270)

    def test_closing_position_does_not_save_state(self, orphan_setup):
        """CLOSING skip should not modify or persist state."""
        bridge = orphan_setup["bridge"]
        bridge.orders.state = "CLOSING"
        bridge.orders.close_order_id = 500
        self._call_handler(orphan_setup, 270, "HUBS", "Order 270 is Cancelled")
        orphan_setup["save_state_fn"].assert_not_called()
        # State should remain CLOSING, unchanged
        assert bridge.orders.state == "CLOSING"
        assert bridge.orders.close_order_id == 500
