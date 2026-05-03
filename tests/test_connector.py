"""Tests for src/ibkr/connector.py — IBKRConnector (Coverage sprint Fase 2/3).

Focused on connection lifecycle, error handling (Error 1100 cooldown),
event callbacks (_on_error / _on_connected / _on_disconnected), and
context manager. The complex `connect()` retry+fallback loop and
market-data paths are exercised lightly — they depend heavily on
ib_async internals.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.ibkr.connector import (
    AccountInfo,
    ConnectionStatus,
    IBKRConnector,
)


@pytest.fixture
def conn() -> IBKRConnector:
    """Minimal connector (not actually connected). Paper port 7497."""
    with patch("src.ibkr.connector.atexit.register"):  # Don't pollute atexit
        return IBKRConnector(host="127.0.0.1", port=7497, client_id=1)


@pytest.fixture
def connected_conn(conn: IBKRConnector) -> IBKRConnector:
    """Connector with a mocked `ib` attribute that reports connected."""
    conn.ib = MagicMock()
    conn.ib.isConnected.return_value = True
    conn.status = ConnectionStatus.CONNECTED
    return conn


# =============================================================================
# AccountInfo
# =============================================================================


class TestAccountInfo:
    def test_to_dict_round_trip(self) -> None:
        info = AccountInfo(
            account_id="DU12345",
            net_liquidation=124_000.0,
            total_cash=50_000.0,
            buying_power=200_000.0,
            gross_position_value=74_000.0,
            maintenance_margin=20_000.0,
            available_funds=54_000.0,
            excess_liquidity=80_000.0,
        )
        d = info.to_dict()
        assert d["account_id"] == "DU12345"
        assert d["net_liquidation"] == 124_000.0
        assert d["buying_power"] == 200_000.0
        assert len(d) == 8  # All 8 fields present


# =============================================================================
# INIT
# =============================================================================


class TestInit:
    def test_paper_port_detected(self) -> None:
        with patch("src.ibkr.connector.atexit.register"):
            c = IBKRConnector(port=7497)
        assert c.account_type == "PAPER"

    def test_gateway_paper_port_detected(self) -> None:
        with patch("src.ibkr.connector.atexit.register"):
            c = IBKRConnector(port=4002)
        assert c.account_type == "PAPER"

    def test_live_port_detected(self) -> None:
        with patch("src.ibkr.connector.atexit.register"):
            c = IBKRConnector(port=4001)
        assert c.account_type == "LIVE"

    def test_initial_state(self, conn: IBKRConnector) -> None:
        assert conn.status == ConnectionStatus.DISCONNECTED
        assert conn.reconnect_attempts == 0
        assert conn.ib is None
        assert conn._needs_reconnect is False
        assert conn._data_lost_on_reconnect is False
        assert conn._last_error_1100_time == 0.0

    def test_importerror_if_ib_async_missing(self) -> None:
        with (
            patch("src.ibkr.connector.IB_ASYNC_AVAILABLE", False),
            patch("src.ibkr.connector.atexit.register"),
            pytest.raises(ImportError),
        ):
            IBKRConnector()

    def test_repr_disconnected(self, conn: IBKRConnector) -> None:
        assert "127.0.0.1" in repr(conn)
        assert "PAPER" in repr(conn)


# =============================================================================
# is_connected / is_connection_alive
# =============================================================================


class TestIsConnected:
    def test_no_ib_returns_false(self, conn: IBKRConnector) -> None:
        assert conn.is_connected() is False

    def test_ib_disconnected_returns_false(self, conn: IBKRConnector) -> None:
        conn.ib = MagicMock()
        conn.ib.isConnected.return_value = False
        assert conn.is_connected() is False

    def test_ib_connected_returns_true(self, connected_conn: IBKRConnector) -> None:
        assert connected_conn.is_connected() is True


class TestIsConnectionAlive:
    def test_not_connected_returns_false(self, conn: IBKRConnector) -> None:
        assert conn.is_connection_alive() is False

    def test_heartbeat_success_returns_true(self, connected_conn: IBKRConnector) -> None:
        connected_conn.ib.reqCurrentTime.return_value = "2026-04-21 15:00:00"
        assert connected_conn.is_connection_alive() is True

    def test_heartbeat_empty_response_returns_false(self, connected_conn: IBKRConnector) -> None:
        connected_conn.ib.reqCurrentTime.return_value = None
        assert connected_conn.is_connection_alive() is False

    def test_heartbeat_exception_returns_false(self, connected_conn: IBKRConnector) -> None:
        connected_conn.ib.reqCurrentTime.side_effect = RuntimeError("socket reset")
        assert connected_conn.is_connection_alive() is False


# =============================================================================
# ENSURE_CONNECTED — Bug #66 cooldown logic
# =============================================================================


class TestEnsureConnected:
    def test_alive_connection_short_circuits(self, connected_conn: IBKRConnector) -> None:
        """When connection is alive, no reconnect attempted."""
        connected_conn.ib.reqCurrentTime.return_value = "2026-04-21 15:00:00"
        assert connected_conn.ensure_connected() is True

    def test_cooldown_blocks_reconnect_after_1100(self, connected_conn: IBKRConnector) -> None:
        """Error 1100 timestamp within cooldown window → skip reconnect.

        Contract clarified 2026-05-03: the cooldown only blocks when the
        connection is genuinely dead. If 1102 already arrived (or the
        heartbeat round-trip succeeds) ``ensure_connected`` short-circuits
        to True instead — that prevents phantom DISCONNECTED Telegram
        alerts during a brief 1100→1102 flap. So the test stubs
        ``is_connection_alive`` to False to validate the blocking path.
        """
        import time as _time

        connected_conn._needs_reconnect = True
        connected_conn._last_error_1100_time = _time.time()  # Just now
        with patch.object(connected_conn, "is_connection_alive", return_value=False):
            result = connected_conn.ensure_connected(cooldown_seconds=300.0)
        assert result is False
        # Flag NOT cleared — will retry next cycle
        assert connected_conn._needs_reconnect is True

    def test_cooldown_expired_clears_flag(self, connected_conn: IBKRConnector) -> None:
        """Error 1100 timestamp older than cooldown → clear flag + attempt reconnect."""
        connected_conn._needs_reconnect = True
        connected_conn._last_error_1100_time = 1.0  # Ancient epoch
        # is_connection_alive returns False to trigger reconnect path
        connected_conn.ib.reqCurrentTime.side_effect = RuntimeError("down")
        # Patch reconnect to return True to avoid full lifecycle
        with patch.object(connected_conn, "reconnect", return_value=True):
            connected_conn.ensure_connected(cooldown_seconds=300.0)
        # Flag cleared after cooldown expired + reconnect attempt
        assert connected_conn._last_error_1100_time == 0.0


# =============================================================================
# DISCONNECT
# =============================================================================


class TestDisconnect:
    def test_not_connected_noop(self, conn: IBKRConnector) -> None:
        conn.disconnect()  # Must not raise with ib=None

    def test_disconnected_ib_noop(self, conn: IBKRConnector) -> None:
        conn.ib = MagicMock()
        conn.ib.isConnected.return_value = False
        conn.disconnect()
        conn.ib.disconnect.assert_not_called()

    def test_connected_triggers_cleanup_and_disconnect(self, connected_conn: IBKRConnector) -> None:
        connected_conn.disconnect()
        connected_conn.ib.disconnect.assert_called_once()
        assert connected_conn.status == ConnectionStatus.DISCONNECTED


# =============================================================================
# DATA_LOST_ON_RECONNECT getter
# =============================================================================


class TestDataLostOnReconnect:
    """@property — no parens on access."""

    def test_default_false(self, conn: IBKRConnector) -> None:
        assert conn.data_lost_on_reconnect is False

    def test_set_by_error_1101(self, conn: IBKRConnector) -> None:
        conn._data_lost_on_reconnect = True
        assert conn.data_lost_on_reconnect is True


# =============================================================================
# CHECK_CONNECTION_HEALTH
# =============================================================================


class TestCheckConnectionHealth:
    def test_disconnected_minimal_health(self, conn: IBKRConnector) -> None:
        health = conn.check_connection_health()
        assert health["connected"] is False
        assert health["host"] == "127.0.0.1"
        assert health["port"] == 7497
        assert "net_liquidation" not in health  # Only added when connected

    def test_connected_includes_account_summary(self, connected_conn: IBKRConnector) -> None:
        account_info = AccountInfo(
            account_id="DU1",
            net_liquidation=100_000.0,
            total_cash=50_000.0,
            buying_power=200_000.0,
            gross_position_value=50_000.0,
            maintenance_margin=10_000.0,
            available_funds=40_000.0,
            excess_liquidity=50_000.0,
        )
        with patch.object(connected_conn, "get_account_summary", return_value=account_info):
            health = connected_conn.check_connection_health()
        assert health["connected"] is True
        assert health["net_liquidation"] == 100_000.0
        assert health["buying_power"] == 200_000.0


# =============================================================================
# EVENT CALLBACKS
# =============================================================================


class TestOnConnected:
    def test_calls_user_callback(self, conn: IBKRConnector) -> None:
        cb = MagicMock()
        conn.on_connected_callback = cb
        conn._on_connected()
        cb.assert_called_once()

    def test_no_callback_safe(self, conn: IBKRConnector) -> None:
        conn._on_connected()  # Must not raise without callback


class TestOnDisconnected:
    def test_sets_status_disconnected(self, connected_conn: IBKRConnector) -> None:
        connected_conn._on_disconnected()
        assert connected_conn.status == ConnectionStatus.DISCONNECTED

    def test_user_callback_fires(self, connected_conn: IBKRConnector) -> None:
        cb = MagicMock()
        connected_conn.on_disconnected_callback = cb
        connected_conn._on_disconnected()
        cb.assert_called_once()

    def test_auto_reconnect_sets_deferred_flag(self, connected_conn: IBKRConnector) -> None:
        connected_conn.auto_reconnect = True
        connected_conn._reconnecting = False
        connected_conn._initial_connecting = False
        connected_conn._on_disconnected()
        assert connected_conn._needs_reconnect is True

    def test_during_reconnect_no_flag(self, connected_conn: IBKRConnector) -> None:
        """Don't set _needs_reconnect if already in a reconnect cycle."""
        connected_conn.auto_reconnect = True
        connected_conn._reconnecting = True  # In progress
        connected_conn._needs_reconnect = False
        connected_conn._on_disconnected()
        assert connected_conn._needs_reconnect is False


class TestOnError:
    def test_info_code_2104_sets_farm_ok(self, conn: IBKRConnector) -> None:
        """2104 = market data farm connection OK."""
        conn._on_error(reqId=-1, errorCode=2104, errorString="farm ok", contract=None)
        assert conn.market_data_farm_ok is True

    def test_info_code_2108_sets_farm_not_ok(self, conn: IBKRConnector) -> None:
        """2108 = market data farm inactive."""
        conn.market_data_farm_ok = True
        conn._on_error(reqId=-1, errorCode=2108, errorString="farm inactive", contract=None)
        assert conn.market_data_farm_ok is False

    def test_info_code_2158_sets_secdefil_recovered(self, conn: IBKRConnector) -> None:
        conn._on_error(reqId=-1, errorCode=2158, errorString="secdefil ok", contract=None)
        assert conn.secdefil_recovered is True

    def test_info_code_1102_clears_data_loss(self, conn: IBKRConnector) -> None:
        """1102 = connectivity restored, data maintained — clear data-loss flag."""
        conn._data_lost_on_reconnect = True
        conn._on_error(reqId=-1, errorCode=1102, errorString="restored", contract=None)
        assert conn._data_lost_on_reconnect is False

    def test_error_326_sets_flag(self, conn: IBKRConnector) -> None:
        """326 = client ID already in use (not a real error)."""
        conn._on_error(reqId=-1, errorCode=326, errorString="ID in use", contract=None)
        assert conn._error_326_seen is True

    def test_critical_1100_sets_reconnect_and_timestamp(self, conn: IBKRConnector) -> None:
        """1100 = TWS connectivity lost — deferred reconnect + cooldown timestamp."""
        conn.auto_reconnect = True
        conn._reconnecting = False
        conn._on_error(reqId=-1, errorCode=1100, errorString="tws down", contract=None)
        assert conn._needs_reconnect is True
        assert conn._last_error_1100_time > 0

    def test_critical_1101_sets_data_lost(self, conn: IBKRConnector) -> None:
        """1101 = data lost on reconnect — must re-verify orders."""
        conn.auto_reconnect = True
        conn._reconnecting = False
        conn._on_error(reqId=-1, errorCode=1101, errorString="data lost", contract=None)
        assert conn._needs_reconnect is True
        assert conn._data_lost_on_reconnect is True

    def test_critical_504_sets_data_lost(self, conn: IBKRConnector) -> None:
        """504 = server disconnected → assume data lost."""
        conn.auto_reconnect = True
        conn._reconnecting = False
        conn._on_error(reqId=-1, errorCode=504, errorString="not connected", contract=None)
        assert conn._data_lost_on_reconnect is True

    def test_critical_skipped_when_reconnecting(self, conn: IBKRConnector) -> None:
        """While already reconnecting, don't set flag again."""
        conn.auto_reconnect = True
        conn._reconnecting = True
        conn._on_error(reqId=-1, errorCode=1100, errorString="tws down", contract=None)
        assert conn._needs_reconnect is False

    def test_user_error_callback_fires(self, conn: IBKRConnector) -> None:
        cb = MagicMock()
        conn.on_error_callback = cb
        conn._on_error(reqId=5, errorCode=200, errorString="no security", contract=None)
        cb.assert_called_once_with(5, 200, "no security")


# =============================================================================
# CONTEXT MANAGER
# =============================================================================


class TestContextManager:
    def test_enter_calls_connect(self, conn: IBKRConnector) -> None:
        with patch.object(conn, "connect", return_value=True) as mock_connect:
            result = conn.__enter__()
        mock_connect.assert_called_once()
        assert result is conn

    def test_exit_calls_disconnect(self, conn: IBKRConnector) -> None:
        with patch.object(conn, "disconnect") as mock_disconnect:
            conn.__exit__(None, None, None)
        mock_disconnect.assert_called_once()


# =============================================================================
# _CLEAR_STALE_SESSION / _REGISTER_CLEANUP
# =============================================================================


class TestClearStaleSession:
    def test_success_path(self, conn: IBKRConnector) -> None:
        """Happy path: temp IB instance connects + disconnects cleanly."""
        temp_ib = MagicMock()
        with (
            patch("src.ibkr.connector.IB", return_value=temp_ib),
            patch("src.ibkr.connector.time.sleep"),
        ):
            conn._clear_stale_session(cid=1)
        temp_ib.connect.assert_called_once()
        temp_ib.disconnect.assert_called_once()

    def test_exception_swallowed(self, conn: IBKRConnector) -> None:
        """If temp_ib.connect raises, _clear_stale_session must not propagate."""
        temp_ib = MagicMock()
        temp_ib.connect.side_effect = RuntimeError("zombie session")
        with patch("src.ibkr.connector.IB", return_value=temp_ib):
            conn._clear_stale_session(cid=1)  # Must not raise


# =============================================================================
# CANCEL_ACTIVE_SUBSCRIPTIONS
# =============================================================================


class TestCancelActiveSubscriptions:
    def test_noop_without_ib(self, conn: IBKRConnector) -> None:
        conn.ib = None
        conn._cancel_active_subscriptions()  # Must not raise

    def test_cancels_pending_futures(self, connected_conn: IBKRConnector) -> None:
        """Iterates wrapper._futures and calls cancelAccountSummary for each."""
        client = MagicMock()
        wrapper = MagicMock()
        wrapper._futures = {10: MagicMock(), 11: MagicMock()}
        connected_conn.ib.client = client
        connected_conn.ib.wrapper = wrapper
        connected_conn._cancel_active_subscriptions()
        assert client.cancelAccountSummary.call_count == 2

    def test_exception_swallowed(self, connected_conn: IBKRConnector) -> None:
        """Attribute errors on client/wrapper traversal are logged, not raised."""
        connected_conn.ib.client = None
        connected_conn.ib.wrapper = None
        connected_conn._cancel_active_subscriptions()  # Must not raise


# =============================================================================
# __REPR__
# =============================================================================


class TestRepr:
    def test_includes_connection_info(self, conn: IBKRConnector) -> None:
        r = repr(conn)
        assert "127.0.0.1" in r
        assert "7497" in r
        assert "PAPER" in r
