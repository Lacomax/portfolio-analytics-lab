"""
Tests for ibkr.connector — IBKRConnector mock-based tests.

Tests without requiring TWS/Gateway:
    - AccountInfo dataclass
    - ConnectionStatus enum
    - IBKRConnector initialization
    - Event handlers (_on_error, _on_connected, _on_disconnected)
    - Connection health check
    - get_positions / get_account_summary (disconnected behavior)
    - create_contract (contract type routing)
    - reconnect (max attempts guard)
"""

import time
from unittest.mock import MagicMock, patch

import pytest

# Use conditional import since ib_async may not be installed
from src.ibkr.connector import (
    IB_ASYNC_AVAILABLE,
    AccountInfo,
    ConnectionStatus,
    IBKRConnector,
)

# =============================================================================
# AccountInfo
# =============================================================================


class TestAccountInfo:
    def test_creation(self):
        info = AccountInfo(
            account_id="DU123456",
            net_liquidation=50000.0,
            total_cash=25000.0,
            buying_power=100000.0,
            gross_position_value=25000.0,
            maintenance_margin=5000.0,
            available_funds=45000.0,
            excess_liquidity=40000.0,
        )
        assert info.account_id == "DU123456"
        assert info.net_liquidation == 50000.0

    def test_to_dict(self):
        info = AccountInfo(
            account_id="DU123456",
            net_liquidation=50000.0,
            total_cash=25000.0,
            buying_power=100000.0,
            gross_position_value=25000.0,
            maintenance_margin=5000.0,
            available_funds=45000.0,
            excess_liquidity=40000.0,
        )
        d = info.to_dict()
        assert isinstance(d, dict)
        assert d["account_id"] == "DU123456"
        assert d["net_liquidation"] == 50000.0
        assert len(d) == 8  # All 8 fields


# =============================================================================
# ConnectionStatus
# =============================================================================


class TestConnectionStatus:
    def test_values(self):
        assert ConnectionStatus.DISCONNECTED.value == "disconnected"
        assert ConnectionStatus.CONNECTING.value == "connecting"
        assert ConnectionStatus.CONNECTED.value == "connected"
        assert ConnectionStatus.RECONNECTING.value == "reconnecting"
        assert ConnectionStatus.ERROR.value == "error"

    def test_all_statuses(self):
        """Verify all 5 statuses exist."""
        assert len(ConnectionStatus) == 5


# =============================================================================
# IBKRConnector initialization
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestIBKRConnectorInit:
    def test_default_paper_trading(self):
        """Default port 4002 = PAPER mode."""
        with patch("src.ibkr.connector.atexit"):
            conn = IBKRConnector(port=4002)
            assert conn.account_type == "PAPER"
            assert conn.host == "127.0.0.1"
            assert conn.port == 4002
            assert conn.status == ConnectionStatus.DISCONNECTED

    def test_live_port_warning(self):
        """Port 7496 = LIVE mode."""
        with patch("src.ibkr.connector.atexit"):
            conn = IBKRConnector(port=7496)
            assert conn.account_type == "LIVE"

    def test_custom_client_id(self):
        with patch("src.ibkr.connector.atexit"):
            conn = IBKRConnector(client_id=10)
            assert conn.base_client_id == 10
            assert conn.client_id == 10

    def test_readonly_mode(self):
        with patch("src.ibkr.connector.atexit"):
            conn = IBKRConnector(readonly=True)
            assert conn.readonly is True

    def test_auto_reconnect_default_true(self):
        with patch("src.ibkr.connector.atexit"):
            conn = IBKRConnector()
            assert conn.auto_reconnect is True

    def test_initial_state(self):
        """Verify initial state flags."""
        with patch("src.ibkr.connector.atexit"):
            conn = IBKRConnector()
            assert conn.ib is None
            assert conn._reconnecting is False
            assert conn._initial_connecting is False
            assert conn._error_326_seen is False
            assert conn.reconnect_attempts == 0
            assert conn.market_data_farm_ok is False


# =============================================================================
# Event handlers
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestEventHandlers:
    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_on_error_farm_status_ok(self, connector):
        """Farm status codes (2104, 2106, 2158) set market_data_farm_ok=True."""
        connector._on_error(reqId=-1, errorCode=2104, errorString="OK", contract=None)
        assert connector.market_data_farm_ok is True

    def test_on_error_farm_inactive(self, connector):
        """Farm inactive codes (2107, 2108) set market_data_farm_ok=False."""
        connector.market_data_farm_ok = True
        connector._on_error(reqId=-1, errorCode=2108, errorString="inactive", contract=None)
        assert connector.market_data_farm_ok is False

    def test_on_error_326_sets_flag(self, connector):
        """Error 326 (client ID in use) sets _error_326_seen flag."""
        connector._on_error(reqId=-1, errorCode=326, errorString="Client ID in use", contract=None)
        assert connector._error_326_seen is True

    def test_on_error_critical_sets_deferred_reconnect_flag(self, connector):
        """Critical error codes (504, 1100, etc.) set deferred reconnect flag.

        v3.59.2: _on_error() no longer calls reconnect() directly because
        that causes 'event loop already running' from within ib_async callback.
        Instead it sets _needs_reconnect flag for ensure_connected() to handle.
        """
        connector.auto_reconnect = True
        connector._reconnecting = False
        connector._needs_reconnect = False
        connector._on_error(reqId=-1, errorCode=504, errorString="Not connected", contract=None)
        assert connector._needs_reconnect is True

    def test_on_error_critical_no_flag_when_reconnecting(self, connector):
        """Critical error doesn't set flag when already reconnecting."""
        connector.auto_reconnect = True
        connector._reconnecting = True
        connector._needs_reconnect = False
        connector._on_error(reqId=-1, errorCode=504, errorString="Not connected", contract=None)
        assert connector._needs_reconnect is False

    def test_on_error_callback(self, connector):
        """Error callback is invoked for non-info errors."""
        callback = MagicMock()
        connector.on_error_callback = callback
        connector.auto_reconnect = False
        connector._on_error(reqId=42, errorCode=200, errorString="Test error", contract=None)
        callback.assert_called_once_with(42, 200, "Test error")

    def test_on_connected_callback(self, connector):
        """on_connected_callback is called on connect event."""
        callback = MagicMock()
        connector.on_connected_callback = callback
        connector._on_connected()
        callback.assert_called_once()

    def test_on_disconnected_sets_status(self, connector):
        """Disconnected event sets status to DISCONNECTED."""
        connector.status = ConnectionStatus.CONNECTED
        connector.auto_reconnect = False
        connector._on_disconnected()
        assert connector.status == ConnectionStatus.DISCONNECTED

    def test_on_disconnected_no_auto_reconnect_during_initial(self, connector):
        """Auto-reconnect suppressed during initial connect."""
        connector.auto_reconnect = True
        connector._initial_connecting = True
        with patch.object(connector, "reconnect") as mock:
            connector._on_disconnected()
            mock.assert_not_called()


# =============================================================================
# Disconnected behavior
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestDisconnectedBehavior:
    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_is_connected_false_when_no_ib(self, connector):
        assert connector.is_connected() is False

    def test_get_positions_empty_when_disconnected(self, connector):
        result = connector.get_positions()
        assert result == []

    def test_get_account_summary_none_when_disconnected(self, connector):
        result = connector.get_account_summary()
        assert result is None

    def test_get_market_data_none_when_disconnected(self, connector):
        result = connector.get_market_data("AAPL")
        assert result is None

    def test_get_historical_data_none_when_disconnected(self, connector):
        result = connector.get_historical_data("AAPL")
        assert result is None


# =============================================================================
# Connection health check
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestConnectionHealth:
    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_health_disconnected(self, connector):
        health = connector.check_connection_health()
        assert health["connected"] is False
        assert health["status"] == "disconnected"
        assert health["account_type"] == "PAPER"
        assert health["client_id"] == 1

    def test_health_has_all_fields(self, connector):
        health = connector.check_connection_health()
        expected_keys = {
            "connected",
            "status",
            "account_id",
            "account_type",
            "host",
            "port",
            "client_id",
            "reconnect_attempts",
        }
        assert expected_keys.issubset(set(health.keys()))


# =============================================================================
# Reconnect guards
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestReconnect:
    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector(max_reconnect_attempts=3)

    def test_max_attempts_guard(self, connector):
        """Reconnect fails when max attempts exceeded."""
        connector.reconnect_attempts = 3
        result = connector.reconnect()
        assert result is False

    def test_recursive_reconnect_guard(self, connector):
        """Reconnect prevented when already reconnecting."""
        connector._reconnecting = True
        result = connector.reconnect()
        assert result is False

    def test_reconnect_increments_attempts(self, connector):
        """Each reconnect attempt increments counter."""
        with patch.object(connector, "connect", return_value=False):
            connector.reconnect()
            assert connector.reconnect_attempts == 1


# =============================================================================
# Create contract routing
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestCreateContract:
    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_stock_contract(self, connector):
        """STK creates Stock contract."""
        contract = connector.create_contract("AAPL", "STK", "SMART", "USD")
        assert contract.symbol == "AAPL"

    def test_future_contract(self, connector):
        """FUT creates Future contract."""
        contract = connector.create_contract("ES", "FUT", "CME", "USD")
        assert contract.symbol == "ES"

    def test_crypto_contract(self, connector):
        """CRYPTO creates Crypto contract."""
        contract = connector.create_contract("BTC", "CRYPTO", "PAXOS", "USD")
        assert contract.symbol == "BTC"


# =============================================================================
# is_connection_alive
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestIsConnectionAlive:
    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_not_alive_when_disconnected(self, connector):
        assert connector.is_connection_alive() is False

    def test_alive_when_heartbeat_ok(self, connector):
        """Connection alive if reqCurrentTime succeeds."""
        mock_ib = MagicMock()
        mock_ib.isConnected.return_value = True
        mock_ib.reqCurrentTime.return_value = "2026-02-07 12:00:00"
        connector.ib = mock_ib
        assert connector.is_connection_alive() is True

    def test_not_alive_when_heartbeat_fails(self, connector):
        """Connection not alive if reqCurrentTime returns None."""
        mock_ib = MagicMock()
        mock_ib.isConnected.return_value = True
        mock_ib.reqCurrentTime.return_value = None
        connector.ib = mock_ib
        assert connector.is_connection_alive() is False

    def test_not_alive_when_heartbeat_throws(self, connector):
        """Connection not alive if reqCurrentTime raises."""
        mock_ib = MagicMock()
        mock_ib.isConnected.return_value = True
        mock_ib.reqCurrentTime.side_effect = ConnectionError("Lost connection")
        connector.ib = mock_ib
        assert connector.is_connection_alive() is False


# =============================================================================
# Deferred reconnect (v3.59.2)
# =============================================================================


@pytest.mark.skipif(not IB_ASYNC_AVAILABLE, reason="ib_async not installed")
class TestDeferredReconnect:
    """Tests for deferred reconnect flag set by _on_error/_on_disconnected.

    v3.59.2: _on_error() no longer calls reconnect() directly (causes
    'event loop already running' inside ib_async callback). Instead it
    sets _needs_reconnect for ensure_connected() to handle.
    """

    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_ensure_connected_honors_deferred_flag(self, connector):
        """ensure_connected() triggers reconnect when flag is set."""
        connector._needs_reconnect = True
        with patch.object(connector, "connect", return_value=True) as mock_conn:
            result = connector.ensure_connected()
            assert result is True
            mock_conn.assert_called_once()
        assert connector._needs_reconnect is False

    def test_ensure_connected_skips_when_alive(self, connector):
        """ensure_connected() skips reconnect when connection is alive."""
        connector._needs_reconnect = False
        mock_ib = MagicMock()
        mock_ib.isConnected.return_value = True
        mock_ib.reqCurrentTime.return_value = "2026-02-19 12:00:00"
        connector.ib = mock_ib
        with patch.object(connector, "connect") as mock_conn:
            result = connector.ensure_connected()
            assert result is True
            mock_conn.assert_not_called()

    def test_on_disconnected_sets_flag(self, connector):
        """_on_disconnected sets deferred flag instead of calling reconnect."""
        connector.auto_reconnect = True
        connector._reconnecting = False
        connector._initial_connecting = False
        connector._needs_reconnect = False
        connector._on_disconnected()
        assert connector._needs_reconnect is True

    def test_on_error_1100_sets_flag(self, connector):
        """Error 1100 (connectivity lost) sets deferred reconnect flag."""
        connector.auto_reconnect = True
        connector._reconnecting = False
        connector._needs_reconnect = False
        connector._on_error(
            reqId=-1,
            errorCode=1100,
            errorString="Connectivity between IB and TWS has been lost",
            contract=None,
        )
        assert connector._needs_reconnect is True


class TestDisconnectDuration:
    """Tests for ``disconnect_started_at`` timestamp + ``disconnect_duration_s`` property.

    The supervisor flow needs to know how long IB has been disconnected so it
    can decide whether to escalate to an IBC RESTART. The connector tracks
    the moment a disconnect begins (in ``_on_disconnected``) and clears the
    timestamp on a successful reconnect (in ``_on_connected``).
    """

    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_disconnect_started_at_is_none_initially(self, connector):
        """Fresh connector has no recorded disconnect."""
        assert connector._disconnect_started_at is None
        assert connector.disconnect_duration_s is None

    def test_on_disconnected_records_timestamp(self, connector):
        """``_on_disconnected`` stamps the start time once."""
        connector.auto_reconnect = True
        connector._reconnecting = False
        connector._initial_connecting = False
        before = time.time()
        connector._on_disconnected()
        after = time.time()
        assert connector._disconnect_started_at is not None
        assert before <= connector._disconnect_started_at <= after

    def test_on_disconnected_does_not_overwrite_existing_timestamp(self, connector):
        """A second disconnect event does not reset the start time —
        otherwise rapid flapping would hide a long outage."""
        connector.auto_reconnect = True
        connector._reconnecting = False
        connector._initial_connecting = False
        connector._disconnect_started_at = 1_000.0  # already disconnected
        connector._on_disconnected()
        assert connector._disconnect_started_at == 1_000.0

    def test_on_connected_clears_timestamp(self, connector):
        """A successful reconnect resets the disconnect tracker."""
        connector._disconnect_started_at = time.time() - 60
        connector._on_connected()
        assert connector._disconnect_started_at is None
        assert connector.disconnect_duration_s is None

    def test_disconnect_duration_s_returns_seconds_elapsed(self, connector):
        """The property returns wall-clock seconds since the disconnect."""
        connector._disconnect_started_at = time.time() - 42.0
        duration = connector.disconnect_duration_s
        assert duration is not None
        assert 41.0 < duration < 44.0  # tolerate ±1s scheduling jitter

    def test_disconnect_duration_s_after_reconnect_is_none(self, connector):
        """Once cleared, the property reports no active disconnect."""
        connector._disconnect_started_at = time.time() - 10
        connector._on_connected()
        assert connector.disconnect_duration_s is None


class TestError1102ClearsCooldown:
    """Tests for IB Error 1102 handling — connectivity restored, data maintained.

    Bug observed in production 2026-05-03 06:21–06:29 UTC: Error 1100 fired
    at 06:21:46, immediately followed by 1102 ("data maintained") at 06:23:04.
    Despite 1102 being explicit confirmation that connectivity was restored,
    the bot continued sending false "IB DISCONNECTED" Telegram alerts at
    06:24 and 06:26 because the 5-min Bug #66 cooldown blocked
    ``ensure_connected`` from acknowledging the recovery.

    Fix: when 1102 arrives, clear both the cooldown timer
    (``_last_error_1100_time``) and the deferred reconnect flag
    (``_needs_reconnect``). 1102 is IBKR telling us "you're fine, no action
    needed" — honoring it is correct.
    """

    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_1102_clears_last_error_1100_time(self, connector):
        """``_last_error_1100_time`` is reset to 0.0 when 1102 arrives —
        cancels the cooldown so the next ``ensure_connected`` can proceed."""
        connector._last_error_1100_time = time.time()
        connector._on_error(
            reqId=-1,
            errorCode=1102,
            errorString="Connectivity between IBKR and TWS has been restored - data maintained.",
            contract=None,
        )
        assert connector._last_error_1100_time == 0.0

    def test_1102_clears_needs_reconnect_flag(self, connector):
        """``_needs_reconnect`` is cleared when 1102 arrives — IBKR is telling
        us the connection is fine; we should not force a reconnect."""
        connector._needs_reconnect = True
        connector._on_error(
            reqId=-1,
            errorCode=1102,
            errorString="Connectivity between IBKR and TWS has been restored - data maintained.",
            contract=None,
        )
        assert connector._needs_reconnect is False

    def test_1102_clears_data_lost_flag(self, connector):
        """Pre-existing behaviour: 1102 clears ``_data_lost_on_reconnect``."""
        connector._data_lost_on_reconnect = True
        connector._on_error(
            reqId=-1,
            errorCode=1102,
            errorString="Connectivity between IBKR and TWS has been restored - data maintained.",
            contract=None,
        )
        assert connector._data_lost_on_reconnect is False

    def test_1100_then_1102_sequence_clears_all_state(self, connector):
        """Realistic 1100→1102 flapping: after both errors the connector
        should be in a clean state, not stuck in cooldown."""
        connector.auto_reconnect = True
        connector._reconnecting = False
        connector._on_error(
            reqId=-1,
            errorCode=1100,
            errorString="Connectivity lost",
            contract=None,
        )
        assert connector._needs_reconnect is True
        assert connector._last_error_1100_time > 0

        connector._on_error(
            reqId=-1,
            errorCode=1102,
            errorString="Connectivity restored - data maintained.",
            contract=None,
        )
        assert connector._needs_reconnect is False
        assert connector._last_error_1100_time == 0.0


class TestEnsureConnectedDuringCooldownButAlive:
    """Tests for ``ensure_connected`` short-circuit when cooldown is active
    but the connection is actually alive.

    Defense in depth for the 1102-clears-cooldown fix above. Even if the
    1102 event handler hasn't run yet (race window), if
    ``is_connection_alive()`` reports True during cooldown, we treat the
    cooldown as expired (real recovery) and clear the flags.
    """

    @pytest.fixture
    def connector(self):
        with patch("src.ibkr.connector.atexit"):
            return IBKRConnector()

    def test_cooldown_short_circuits_when_connection_alive(self, connector):
        """During the 5-min Bug #66 cooldown, if the connection is actually
        alive, ``ensure_connected`` returns True and clears cooldown — no
        false 'still disconnected' result, no false Telegram alert."""
        connector._needs_reconnect = True
        connector._last_error_1100_time = time.time()  # cooldown just started
        with patch.object(connector, "is_connection_alive", return_value=True):
            result = connector.ensure_connected()
        assert result is True
        assert connector._needs_reconnect is False
        assert connector._last_error_1100_time == 0.0

    def test_cooldown_blocks_when_connection_dead(self, connector):
        """Inverse: if the connection is genuinely dead, the cooldown
        still blocks reconnection attempts so we don't thrash a wedged
        TWS during the post-1100 instability window."""
        connector._needs_reconnect = True
        connector._last_error_1100_time = time.time()
        with patch.object(connector, "is_connection_alive", return_value=False):
            result = connector.ensure_connected()
        assert result is False
        # Cooldown timer should still be active for next cycle to retry.
        assert connector._needs_reconnect is True
        assert connector._last_error_1100_time > 0
