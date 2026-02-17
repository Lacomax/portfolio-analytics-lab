"""
Integration test for IB reconnect flow (LOW-A6).

Tests the full connect → disconnect → reconnect → verify stops cycle
using mock objects (no actual IB Gateway required).

Scenario:
1. Initial connect succeeds
2. OrderManager and OrderMonitor are set up
3. Positions have stop orders tracked
4. Disconnect event fires
5. Reconnect with retry succeeds
6. OrderManager and OrderMonitor are re-created
7. Stop orders are re-tracked on the new monitor
"""

from __future__ import annotations

import threading
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from src.core.types import Position
from src.ib_live.connection_manager import (
    connect_with_retry,
    on_ib_error,
    setup_order_manager,
    start_order_monitor,
)
from src.ibkr.connector import ConnectionStatus, IBKRConnector
from src.ibkr.orders import OrderManager
from src.ibkr.position_bridge import IBPositionBridge

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def mock_connector():
    """Create a mock IBKRConnector."""
    conn = MagicMock(spec=IBKRConnector)
    conn.ib = MagicMock()
    conn.account_id = "DU123456"
    conn.status = ConnectionStatus.CONNECTED
    conn.is_connected = True
    conn.on_error_callback = None
    return conn


@pytest.fixture
def mock_positions():
    """Create mock positions with stop orders."""
    pos1 = Position(
        symbol="AAPL",
        entry_price=150.0,
        shares=10,
        direction="long",
        stop_loss=145.0,
        target=160.0,
        trailing_stop=146.0,
        entry_time=datetime.now(),
    )
    bridge1 = MagicMock(spec=IBPositionBridge)
    bridge1.position = pos1
    bridge1.orders = MagicMock()
    bridge1.orders.sl_order_id = 101
    bridge1.orders.state = "FILLED"
    bridge1.is_open = True

    pos2 = Position(
        symbol="MSFT",
        entry_price=400.0,
        shares=5,
        direction="long",
        stop_loss=390.0,
        target=420.0,
        trailing_stop=392.0,
        entry_time=datetime.now(),
    )
    bridge2 = MagicMock(spec=IBPositionBridge)
    bridge2.position = pos2
    bridge2.orders = MagicMock()
    bridge2.orders.sl_order_id = 102
    bridge2.orders.state = "FILLED"
    bridge2.is_open = True

    return {"AAPL": bridge1, "MSFT": bridge2}


# =============================================================================
# Tests
# =============================================================================


class TestConnectWithRetry:
    """Test the connect_with_retry function."""

    @patch("src.ib_live.connection_manager.get_config")
    def test_connects_on_first_attempt(self, mock_get_config, mock_connector):
        """Should return True when connect succeeds immediately."""
        mock_get_config.return_value = MagicMock()
        mock_get_config.return_value.ib_live_v4 = MagicMock(
            max_reconnect_attempts=3,
            zombie_wait_seconds=5,
        )
        mock_connector.connect.return_value = True

        heartbeats = []
        result = connect_with_retry(
            connector=mock_connector,
            shutdown_check_fn=lambda: False,
            write_heartbeat_fn=lambda s: heartbeats.append(s),
        )

        assert result is True
        mock_connector.connect.assert_called_once()

    @patch("src.ib_live.connection_manager.get_config")
    @patch("src.ib_live.connection_manager.time.sleep")
    def test_retries_then_connects(self, mock_sleep, mock_get_config, mock_connector):
        """Should retry on failure, then succeed."""
        mock_get_config.return_value = MagicMock()
        mock_get_config.return_value.ib_live_v4 = MagicMock(
            max_reconnect_attempts=3,
            zombie_wait_seconds=5,
        )
        # Fail twice, then succeed
        mock_connector.connect.side_effect = [False, False, True]

        heartbeats = []
        result = connect_with_retry(
            connector=mock_connector,
            shutdown_check_fn=lambda: False,
            write_heartbeat_fn=lambda s: heartbeats.append(s),
        )

        assert result is True
        assert mock_connector.connect.call_count == 3
        assert "connecting" in heartbeats  # Wrote heartbeat during retry

    @patch("src.ib_live.connection_manager.get_config")
    def test_respects_shutdown(self, mock_get_config, mock_connector):
        """Should return False immediately if shutdown requested."""
        mock_get_config.return_value = MagicMock()
        mock_get_config.return_value.ib_live_v4 = MagicMock(
            max_reconnect_attempts=3,
            zombie_wait_seconds=5,
        )

        result = connect_with_retry(
            connector=mock_connector,
            shutdown_check_fn=lambda: True,  # Shutdown immediately
            write_heartbeat_fn=lambda s: None,
        )

        assert result is False
        mock_connector.connect.assert_not_called()


class TestSetupOrderManager:
    """Test order manager creation after (re)connect."""

    def test_creates_new_order_manager(self, mock_connector):
        """Should create OrderManager from connector.ib."""
        om = setup_order_manager(
            connector=mock_connector,
            existing_order_manager=None,
            on_error_callback=MagicMock(),
        )

        assert om is not None
        # Error callback should be registered
        assert mock_connector.on_error_callback is not None

    def test_reuses_existing_order_manager(self, mock_connector):
        """Should return existing OrderManager if provided."""
        existing = MagicMock(spec=OrderManager)
        existing.active_orders = {}
        om = setup_order_manager(
            connector=mock_connector,
            existing_order_manager=existing,
            on_error_callback=MagicMock(),
        )

        assert om is existing


class TestStartOrderMonitor:
    """Test order monitor creation with stop order re-tracking."""

    @patch("src.ib_live.connection_manager.get_config")
    def test_tracks_existing_stops(self, mock_get_config, mock_positions):
        """Should re-track all existing stop orders on new monitor."""
        mock_get_config.return_value = MagicMock()
        mock_get_config.return_value.ib_live_v4 = MagicMock(
            order_monitor_interval=60,
        )
        mock_om = MagicMock(spec=OrderManager)

        with patch("src.ib_live.connection_manager.OrderMonitor") as MockMonitor:
            monitor_instance = MagicMock()
            monitor_instance._lock = threading.Lock()
            monitor_instance._tracked = {}
            MockMonitor.return_value = monitor_instance

            result = start_order_monitor(
                order_manager=mock_om,
                positions=mock_positions,
                on_orphan_fn=MagicMock(),
                dry_run=False,
            )

            assert result is not None
            # Should have tracked 2 stop orders (AAPL=101, MSFT=102)
            assert monitor_instance.track.call_count == 2
            track_calls = {
                call.args[0] for call in monitor_instance.track.call_args_list
            }
            assert 101 in track_calls
            assert 102 in track_calls
            monitor_instance.start.assert_called_once()

    @patch("src.ib_live.connection_manager.get_config")
    def test_skips_in_dry_run(self, mock_get_config):
        """Should not create monitor in dry-run mode."""
        result = start_order_monitor(
            order_manager=MagicMock(),
            positions={},
            on_orphan_fn=MagicMock(),
            dry_run=True,
        )

        assert result is None


class TestFullReconnectFlow:
    """Integration test: connect → setup → disconnect → reconnect → verify."""

    @patch("src.ib_live.connection_manager.get_config")
    @patch("src.ib_live.connection_manager.time.sleep")
    def test_full_reconnect_cycle(
        self, mock_sleep, mock_get_config, mock_connector, mock_positions
    ):
        """Simulate the full reconnect lifecycle."""
        mock_cfg = MagicMock()
        mock_cfg.ib_live_v4 = MagicMock(
            max_reconnect_attempts=3,
            zombie_wait_seconds=5,
            order_monitor_interval=60,
        )
        mock_get_config.return_value = mock_cfg

        # ── Phase 1: Initial connect ─────────────────────────────────
        mock_connector.connect.return_value = True
        connected = connect_with_retry(
            connector=mock_connector,
            shutdown_check_fn=lambda: False,
            write_heartbeat_fn=lambda s: None,
        )
        assert connected is True

        # ── Phase 2: Setup order infrastructure ──────────────────────
        on_error = MagicMock()
        om = setup_order_manager(
            connector=mock_connector,
            existing_order_manager=None,
            on_error_callback=on_error,
        )
        assert om is not None

        with patch("src.ib_live.connection_manager.OrderMonitor") as MockMonitor:
            monitor1 = MagicMock()
            monitor1._lock = threading.Lock()
            monitor1._tracked = {}
            MockMonitor.return_value = monitor1

            monitor = start_order_monitor(
                order_manager=om,
                positions=mock_positions,
                on_orphan_fn=MagicMock(),
            )
            assert monitor is not None
            assert monitor1.track.call_count == 2

        # ── Phase 3: Simulate disconnect ─────────────────────────────
        mock_connector.is_connected = False
        mock_connector.status = ConnectionStatus.DISCONNECTED

        # ── Phase 4: Reconnect ───────────────────────────────────────
        mock_connector.connect.reset_mock()
        mock_connector.connect.side_effect = [False, True]  # Fail once, then succeed
        mock_connector.is_connected = True
        mock_connector.status = ConnectionStatus.CONNECTED

        heartbeats = []
        reconnected = connect_with_retry(
            connector=mock_connector,
            shutdown_check_fn=lambda: False,
            write_heartbeat_fn=lambda s: heartbeats.append(s),
        )
        assert reconnected is True
        assert mock_connector.connect.call_count == 2

        # ── Phase 5: Re-setup order infrastructure ───────────────────
        om2 = setup_order_manager(
            connector=mock_connector,
            existing_order_manager=None,  # Fresh after reconnect
            on_error_callback=on_error,
        )
        assert om2 is not None

        with patch("src.ib_live.connection_manager.OrderMonitor") as MockMonitor2:
            monitor2 = MagicMock()
            monitor2._lock = threading.Lock()
            monitor2._tracked = {}
            MockMonitor2.return_value = monitor2

            new_monitor = start_order_monitor(
                order_manager=om2,
                positions=mock_positions,
                on_orphan_fn=MagicMock(),
            )
            assert new_monitor is not None
            # Stops should be re-tracked on new monitor
            assert monitor2.track.call_count == 2
            monitor2.start.assert_called_once()


class TestOnIbError:
    """Test IB error handler behavior."""

    def test_error_handler_callable(self):
        """on_ib_error should be importable and callable."""
        # Verify on_ib_error can be imported and is a function
        # (it's a standalone function — we test it exists and is callable)
        assert callable(on_ib_error)
