"""Tests for IBExecutor -- IB API adapter behind BaseExecutor protocol."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.core.executor import ExecutorResult
from src.ib_live.ib_executor import IBExecutor

pytestmark = pytest.mark.ib


def _make_connector(**overrides: object) -> MagicMock:
    """Factory for a mock connector with is_connected() returning True."""
    c = MagicMock()
    c.is_connected.return_value = True
    for k, v in overrides.items():
        setattr(c, k, v)
    return c


def _make_executor(**overrides: object) -> IBExecutor:
    """Factory for IBExecutor with sensible test defaults."""
    defaults: dict[str, object] = {
        "connector": _make_connector(),
        "order_manager": MagicMock(),
        "order_monitor": MagicMock(),
        "contract_cache": {},
        "config": MagicMock(),
        "portfolio_name": "CARVER",
    }
    defaults.update(overrides)
    return IBExecutor(**defaults)


class TestIBExecutorEnter:
    def test_enter_without_connection_returns_failure(self) -> None:
        """If IB is not connected, enter should fail gracefully."""
        executor = IBExecutor(
            connector=None,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        signal = {"symbol": "AAPL", "score": 55, "atr": 3.0}
        result = executor.enter(
            symbol="AAPL",
            direction="long",
            shares=10,
            entry_price=150.0,
            stop_loss=145.0,
            target=160.0,
            signal=signal,
        )
        assert result.success is False
        assert "not connected" in (result.error or "").lower()

    def test_enter_success_returns_fill_data(self) -> None:
        """Successful entry returns fill price and order IDs."""
        executor = _make_executor()

        # Mock the internal _execute_entry to return success
        executor._execute_entry = MagicMock(  # type: ignore[assignment]
            return_value=ExecutorResult(
                success=True,
                fill_price=150.1,
                fill_shares=10,
                commission=2.0,
                order_ids={"parent": 42, "sl": 43, "tp": 44},
                error=None,
            )
        )

        signal = {"symbol": "AAPL", "score": 55, "atr": 3.0}
        result = executor.enter(
            symbol="AAPL",
            direction="long",
            shares=10,
            entry_price=150.0,
            stop_loss=145.0,
            target=160.0,
            signal=signal,
        )
        assert result.success is True
        assert result.fill_price == 150.1
        assert result.order_ids is not None
        assert result.order_ids["parent"] == 42

    def test_enter_exception_returns_failure(self) -> None:
        """If _execute_entry raises, enter catches and returns failure."""
        executor = _make_executor()
        executor._execute_entry = MagicMock(  # type: ignore[assignment]
            side_effect=RuntimeError("IB timeout"),
        )

        signal: dict[str, object] = {"symbol": "AAPL", "score": 55}
        result = executor.enter(
            symbol="AAPL",
            direction="long",
            shares=10,
            entry_price=150.0,
            stop_loss=145.0,
            target=160.0,
            signal=signal,
        )
        assert result.success is False
        assert result.error is not None
        assert "IB timeout" in result.error

    def test_is_connected_true_when_connector_set(self) -> None:
        executor = _make_executor()
        assert executor.is_connected is True

    def test_is_connected_true_without_order_manager(self) -> None:
        executor = IBExecutor(
            connector=_make_connector(),
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.is_connected is True
        # v3.114.1: is_operational no longer requires order_manager
        assert executor.is_operational is True

    def test_is_connected_false_when_connector_disconnected(self) -> None:
        """Connector exists but TCP socket is down — is_connected should be False."""
        connector = _make_connector()
        connector.is_connected.return_value = False
        executor = IBExecutor(
            connector=connector,
            order_manager=MagicMock(),
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.is_connected is False

    def test_is_connected_false_when_connector_none(self) -> None:
        executor = IBExecutor(
            connector=None,
            order_manager=MagicMock(),
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.is_connected is False

    def test_is_operational_true_when_both_set(self) -> None:
        executor = _make_executor()
        assert executor.is_operational is True

    def test_is_operational_false_when_connector_disconnected(self) -> None:
        """Bug #39: is_operational must check live TCP socket, not just object refs."""
        connector = _make_connector()
        connector.is_connected.return_value = False
        executor = _make_executor(connector=connector)
        assert executor.is_operational is False

    def test_is_operational_false_when_connector_none(self) -> None:
        executor = IBExecutor(
            connector=None,
            order_manager=MagicMock(),
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.is_operational is False

    def test_is_operational_true_when_order_manager_none(self) -> None:
        """v3.114.1: is_operational only needs connector + socket, not order_manager."""
        executor = IBExecutor(
            connector=_make_connector(),
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.is_operational is True

    def test_modify_stop_returns_false_when_order_manager_none(self) -> None:
        """v3.114.1: modify_stop has its own order_manager guard."""
        executor = IBExecutor(
            connector=_make_connector(),
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.modify_stop("AAPL", 145.0) is False


class TestIBExecutorModifyStop:
    def test_modify_stop_without_connection_returns_false(self) -> None:
        executor = IBExecutor(
            connector=None,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.modify_stop("AAPL", 148.0) is False

    def test_modify_stop_calls_order_manager(self) -> None:
        order_manager = MagicMock()
        order_manager.modify_order.return_value = True

        executor = _make_executor(order_manager=order_manager)
        executor._stop_order_ids = {"AAPL": 43}

        result = executor.modify_stop("AAPL", 148.0)
        assert result is True
        order_manager.modify_order.assert_called_once_with(43, 148.0)

    def test_modify_stop_no_tracked_order_returns_false(self) -> None:
        executor = _make_executor()
        # No stop order tracked for MSFT
        result = executor.modify_stop("MSFT", 300.0)
        assert result is False

    def test_modify_stop_order_manager_fails_returns_false(self) -> None:
        order_manager = MagicMock()
        order_manager.modify_order.return_value = False

        executor = _make_executor(order_manager=order_manager)
        executor._stop_order_ids = {"AAPL": 43}

        result = executor.modify_stop("AAPL", 148.0)
        assert result is False

    def test_modify_stop_exception_returns_false(self) -> None:
        order_manager = MagicMock()
        order_manager.modify_order.side_effect = RuntimeError("IB error")

        executor = _make_executor(order_manager=order_manager)
        executor._stop_order_ids = {"AAPL": 43}

        result = executor.modify_stop("AAPL", 148.0)
        assert result is False


class TestIBExecutorExit:
    def test_exit_without_connection_returns_failure(self) -> None:
        executor = IBExecutor(
            connector=None,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        result = executor.exit("AAPL", 10, "TRAILING_STOP", 155.0)
        assert result.success is False

    def test_exit_exception_returns_failure(self) -> None:
        executor = _make_executor()
        executor._execute_exit = MagicMock(  # type: ignore[assignment]
            side_effect=RuntimeError("exit error"),
        )

        result = executor.exit("AAPL", 10, "STOP_LOSS", 140.0)
        assert result.success is False
        assert result.error is not None
        assert "exit error" in result.error


class TestIBExecutorTracking:
    def test_track_and_untrack_stop_order(self) -> None:
        executor = _make_executor()
        executor.track_stop_order("AAPL", 43)
        assert executor._stop_order_ids["AAPL"] == 43

        executor.untrack_stop_order("AAPL")
        assert "AAPL" not in executor._stop_order_ids

    def test_untrack_nonexistent_is_noop(self) -> None:
        executor = _make_executor()
        executor.untrack_stop_order("MSFT")  # Should not raise

    def test_shutdown_does_not_raise(self) -> None:
        executor = _make_executor()
        executor.shutdown()  # Should not raise


class TestIBExecutorReconnect:
    def test_ensure_connected_delegates_to_connector(self) -> None:
        """ensure_connected() should call connector.ensure_connected()."""
        connector = _make_connector()
        connector.ensure_connected.return_value = True
        executor = _make_executor(connector=connector)
        assert executor.ensure_connected() is True
        connector.ensure_connected.assert_called_once()

    def test_ensure_connected_returns_false_when_connector_none(self) -> None:
        executor = IBExecutor(
            connector=None,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert executor.ensure_connected() is False

    def test_ensure_connected_returns_false_on_reconnect_failure(self) -> None:
        connector = _make_connector()
        connector.ensure_connected.return_value = False
        executor = _make_executor(connector=connector)
        assert executor.ensure_connected() is False

    def test_ensure_connected_catches_exception(self) -> None:
        """If connector.ensure_connected() raises, return False gracefully."""
        connector = _make_connector()
        connector.ensure_connected.side_effect = RuntimeError("TWS crashed")
        executor = _make_executor(connector=connector)
        assert executor.ensure_connected() is False


class TestIBFillCallback:
    def test_bracket_fill_updates_paper_position(self) -> None:
        """When IB stop fills, paper position should be marked closed."""
        from src.core.types import Position

        executor = _make_executor()
        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
        )
        position.ib_execution = {
            "fill_price": 150.1,
            "current_stop": 148.0,
            "status": "OPEN",
        }
        executor.track_stop_order("AAPL", 43)

        positions: dict[str, object] = {"AAPL": position}
        executor.on_bracket_filled("AAPL", 147.95, "STP_FILLED", positions)

        assert position.ib_execution["status"] == "CLOSED"
        assert position.ib_execution["exit_fill_price"] == 147.95
        assert position.ib_execution["exit_reason"] == "STP_FILLED"
        assert "AAPL" not in executor._stop_order_ids

    def test_bracket_fill_unknown_symbol_logs_warning(self) -> None:
        """Unknown symbol should log warning, not crash."""
        executor = _make_executor()
        executor.on_bracket_filled("UNKNOWN", 100.0, "STP_FILLED", {})
        # Should not raise

    def test_bracket_fill_no_ib_execution_is_noop(self) -> None:
        """Position without ib_execution should be silently skipped."""
        from src.core.types import Position

        executor = _make_executor()
        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
        )
        # No ib_execution set
        positions: dict[str, object] = {"AAPL": position}
        executor.on_bracket_filled("AAPL", 147.95, "STP_FILLED", positions)
        assert position.ib_execution is None

    def test_tca_slippage_from_fill(self) -> None:
        """Can calculate TCA slippage from fill callback data."""
        from src.core.types import Position

        executor = _make_executor()
        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"current_stop": 148.0, "status": "OPEN"}

        executor.on_bracket_filled("AAPL", 147.95, "STP_FILLED", {"AAPL": position})

        assert position.ib_execution is not None
        slippage = position.ib_execution["exit_fill_price"] - 148.0
        assert abs(slippage - (-0.05)) < 0.01


class TestIBExecutorEntryIntegration:
    """v3.114.2: _execute_entry uses direct MKT order via get_contract + placeOrder."""

    def test_execute_entry_places_mkt_order(self) -> None:
        """Verify _execute_entry qualifies contract and places MKT order."""
        mock_contract = MagicMock()
        mock_contract.secType = "STK"
        executor = _make_executor(contract_cache={"AAPL": mock_contract})

        # Mock placeOrder to return filled trade
        mock_trade = MagicMock()
        mock_trade.order.orderId = 42
        mock_trade.orderStatus.status = "Filled"
        mock_trade.orderStatus.avgFillPrice = 150.25
        executor._connector.ib.placeOrder.return_value = mock_trade

        signal: dict[str, object] = {"symbol": "AAPL", "score": 55}
        result = executor._execute_entry(
            "AAPL",
            "long",
            10,
            150.0,
            145.0,
            160.0,
            signal,
        )
        assert result.success is True
        assert result.fill_price == 150.25
        assert result.fill_shares == 10.0
        assert result.order_ids == {"parent": 42}
        executor._connector.ib.placeOrder.assert_called_once()

    def test_execute_entry_contract_failure(self) -> None:
        """Verify failed contract qualification returns error."""
        executor = _make_executor(contract_cache={})

        with patch("src.ib_live.helpers.get_contract", return_value=None):
            signal: dict[str, object] = {"symbol": "AAPL", "score": 55}
            result = executor._execute_entry(
                "AAPL",
                "long",
                10,
                150.0,
                145.0,
                160.0,
                signal,
            )
            assert result.success is False
            assert "qualify" in (result.error or "").lower()

    def test_execute_entry_dry_run(self) -> None:
        """Verify dry_run returns success without placing order."""
        executor = _make_executor(dry_run=True)
        signal: dict[str, object] = {"symbol": "AAPL", "score": 55}
        result = executor._execute_entry(
            "AAPL",
            "long",
            10,
            150.0,
            145.0,
            160.0,
            signal,
        )
        assert result.success is True
        assert result.fill_price == 150.0
        executor._connector.ib.placeOrder.assert_not_called()

    def test_execute_entry_rejects_hkex_below_1000_shares(self) -> None:
        """F005: HKEX (.HK) requires 1000-share board lots (IB Error 10318/388).

        Regression: pre-unification src/ib_live/entry_executor.py checked both
        .T and .HK board lots; unified IBExecutor only checks .T, letting
        0700.HK / 9988.HK orders of 100-999 shares reach IB and bounce.
        """
        mock_contract = MagicMock()
        mock_contract.secType = "STK"
        executor = _make_executor(contract_cache={"0700.HK": mock_contract})

        signal: dict[str, object] = {"symbol": "0700.HK", "score": 55}
        result = executor._execute_entry(
            "0700.HK",
            "long",
            500,  # below HKEX 1000-share board lot
            400.0,
            390.0,
            420.0,
            signal,
        )
        assert result.success is False
        assert result.error is not None
        assert "HKEX" in result.error or "1000" in result.error or "lot" in result.error.lower()
        # Ensure no order reached IB
        executor._connector.ib.placeOrder.assert_not_called()

    def test_execute_entry_short_direction(self) -> None:
        """Verify short direction uses SELL action."""
        mock_contract = MagicMock()
        mock_contract.secType = "STK"
        executor = _make_executor(contract_cache={"AAPL": mock_contract})

        mock_trade = MagicMock()
        mock_trade.order.orderId = 43
        mock_trade.orderStatus.status = "Filled"
        mock_trade.orderStatus.avgFillPrice = 149.0
        executor._connector.ib.placeOrder.return_value = mock_trade

        signal: dict[str, object] = {"symbol": "AAPL", "score": -55}
        result = executor._execute_entry(
            "AAPL",
            "short",
            10,
            150.0,
            155.0,
            140.0,
            signal,
        )
        assert result.success is True
        # Verify SELL action was used
        call_args = executor._connector.ib.placeOrder.call_args
        order_arg = call_args[1].get("order", call_args[0][1])
        assert order_arg.action == "SELL"

    def test_execute_entry_strong_long_maps_to_buy(self) -> None:
        """v3.114.3: STRONG_LONG from unified scorer must map to BUY."""
        mock_contract = MagicMock()
        mock_contract.secType = "STK"
        executor = _make_executor(contract_cache={"PLTR": mock_contract})

        mock_trade = MagicMock()
        mock_trade.order.orderId = 50
        mock_trade.orderStatus.status = "Filled"
        mock_trade.orderStatus.avgFillPrice = 157.27
        executor._connector.ib.placeOrder.return_value = mock_trade

        signal: dict[str, object] = {"symbol": "PLTR", "score": 65}
        result = executor._execute_entry("PLTR", "STRONG_LONG", 10, 156.86, 153.50, 163.59, signal)
        assert result.success is True
        call_args = executor._connector.ib.placeOrder.call_args
        order_arg = call_args[1].get("order", call_args[0][1])
        assert order_arg.action == "BUY"

    def test_execute_entry_strong_short_maps_to_sell(self) -> None:
        """v3.114.3: STRONG_SHORT from unified scorer must map to SELL."""
        mock_contract = MagicMock()
        mock_contract.secType = "STK"
        executor = _make_executor(contract_cache={"AAPL": mock_contract})

        mock_trade = MagicMock()
        mock_trade.order.orderId = 51
        mock_trade.orderStatus.status = "Filled"
        mock_trade.orderStatus.avgFillPrice = 149.0
        executor._connector.ib.placeOrder.return_value = mock_trade

        signal: dict[str, object] = {"symbol": "AAPL", "score": -65}
        result = executor._execute_entry("AAPL", "STRONG_SHORT", 10, 150.0, 155.0, 140.0, signal)
        assert result.success is True
        call_args = executor._connector.ib.placeOrder.call_args
        order_arg = call_args[1].get("order", call_args[0][1])
        assert order_arg.action == "SELL"

    def test_execute_entry_inactive_order_returns_failure(self) -> None:
        """v3.114.3: Inactive (rejected) IB orders must return success=False."""
        mock_contract = MagicMock()
        mock_contract.secType = "FUT"
        executor = _make_executor(contract_cache={"ZW-FUT": mock_contract})

        mock_trade = MagicMock()
        mock_trade.order.orderId = 52
        mock_trade.orderStatus.status = "Inactive"
        executor._connector.ib.placeOrder.return_value = mock_trade

        signal: dict[str, object] = {"symbol": "ZW-FUT", "score": 55}
        result = executor._execute_entry("ZW-FUT", "long", 1, 602.75, 568.56, 660.20, signal)
        assert result.success is False
        assert "Inactive" in (result.error or "")

    def test_execute_entry_cancelled_order_returns_failure(self) -> None:
        """v3.114.3: Cancelled IB orders must return success=False."""
        mock_contract = MagicMock()
        mock_contract.secType = "STK"
        executor = _make_executor(contract_cache={"AAPL": mock_contract})

        mock_trade = MagicMock()
        mock_trade.order.orderId = 53
        mock_trade.orderStatus.status = "Cancelled"
        executor._connector.ib.placeOrder.return_value = mock_trade

        signal: dict[str, object] = {"symbol": "AAPL", "score": 55}
        result = executor._execute_entry("AAPL", "long", 10, 150.0, 145.0, 160.0, signal)
        assert result.success is False
        assert "Cancelled" in (result.error or "")
