"""Tests for exit pipeline IB stop modification."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.core.executor import ExecutorResult
from src.core.types import Position


class TestExitPipelineIBStopSync:
    def test_trailing_stop_modifies_ib_bracket(self):
        """When trailing stop tightens, IB bracket should be modified."""
        ib_executor = MagicMock()
        ib_executor.modify_stop.return_value = True

        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
            current_price=155.0,
            highest_price=155.0,
        )
        position.ib_execution = {
            "current_stop": 145.0,
            "stop_order_id": 43,
            "status": "OPEN",
        }

        # Simulate trailing stop update
        position.stop_loss = 152.0

        # Call the helper directly
        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep._sync_ib_stop("AAPL", position)

        ib_executor.modify_stop.assert_called_once_with("AAPL", 152.0)
        assert position.ib_execution["current_stop"] == 152.0

    def test_paper_only_position_no_ib_call(self):
        """Paper-only positions should not trigger any IB calls."""
        ib_executor = MagicMock()

        position = Position(
            symbol="MSFT",
            direction="long",
            entry_price=300.0,
            shares=5,
            stop_loss=290.0,
            target=320.0,
        )

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep._sync_ib_stop("MSFT", position)

        ib_executor.modify_stop.assert_not_called()

    def test_no_sync_when_stop_unchanged(self):
        """No IB call when stop hasn't changed (within tolerance)."""
        ib_executor = MagicMock()

        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.005,
            target=160.0,
        )
        position.ib_execution = {
            "current_stop": 145.0,
            "status": "OPEN",
        }

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep._sync_ib_stop("AAPL", position)

        ib_executor.modify_stop.assert_not_called()

    def test_no_executor_no_crash(self):
        """When ib_executor is None, _sync_ib_stop should be a no-op."""
        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"current_stop": 145.0, "status": "OPEN"}

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = None
        ep._logger = MagicMock()
        ep._sync_ib_stop("AAPL", position)
        # Should not crash

    def test_closed_position_no_sync(self):
        """Already closed IB position should not get stop sync."""
        ib_executor = MagicMock()

        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"current_stop": 145.0, "status": "CLOSED"}

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep._sync_ib_stop("AAPL", position)

        ib_executor.modify_stop.assert_not_called()


class TestExitPipelineIBExitSync:
    def test_exit_syncs_to_ib(self):
        """When paper position exits, IB should be notified."""
        ib_executor = MagicMock()
        ib_executor.exit.return_value = ExecutorResult(
            success=True,
            fill_price=155.0,
            fill_shares=10,
            commission=1.0,
            order_ids=None,
            error=None,
        )

        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"status": "OPEN", "current_stop": 148.0}

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep.calendar = MagicMock()
        ep.calendar.is_market_open.return_value = True
        ep._sync_ib_exit("AAPL", position, "TRAILING_STOP", 155.0)

        ib_executor.exit.assert_called_once_with("AAPL", 10, "TRAILING_STOP", 155.0)
        assert position.ib_execution["status"] == "CLOSED"
        # TCA fields: IB fill vs paper (Yahoo) price
        assert position.ib_execution["exit_fill_price"] == 155.0
        assert position.ib_execution["exit_paper_price"] == 155.0
        assert position.ib_execution["exit_commission"] == 1.0
        assert position.ib_execution["exit_reason"] == "TRAILING_STOP"

    def test_exit_captures_ib_slippage(self):
        """IB exit should capture fill price vs paper price for TCA."""
        ib_executor = MagicMock()
        ib_executor.exit.return_value = ExecutorResult(
            success=True,
            fill_price=154.80,  # IB fills 20c worse than paper
            fill_shares=10,
            commission=1.50,
            order_ids=None,
            error=None,
        )

        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"status": "OPEN", "current_stop": 148.0}

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep.calendar = MagicMock()
        ep.calendar.is_market_open.return_value = True
        # Paper (Yahoo) price is 155.0, IB fills at 154.80
        ep._sync_ib_exit("AAPL", position, "TARGET", 155.0)

        assert position.ib_execution["exit_fill_price"] == 154.80
        assert position.ib_execution["exit_paper_price"] == 155.0
        assert position.ib_execution["exit_commission"] == 1.50
        # Slippage logged in info message
        ep._logger.info.assert_called_once()
        log_msg = ep._logger.info.call_args[0][0]
        assert "slippage" in log_msg

    def test_paper_only_exit_no_ib_call(self):
        """Paper-only position exit should not call IB."""
        ib_executor = MagicMock()

        position = Position(
            symbol="MSFT",
            direction="long",
            entry_price=300.0,
            shares=5,
            stop_loss=290.0,
            target=320.0,
        )

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep._sync_ib_exit("MSFT", position, "STOP_LOSS", 290.0)

        ib_executor.exit.assert_not_called()

    def test_ib_exit_failure_logged_not_blocking(self):
        """IB exit failure should log warning but not block paper exit."""
        ib_executor = MagicMock()
        ib_executor.exit.return_value = ExecutorResult(
            success=False,
            fill_price=None,
            fill_shares=None,
            commission=0.0,
            order_ids=None,
            error="Connection lost",
        )

        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"status": "OPEN", "current_stop": 148.0}

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep.calendar = MagicMock()
        ep.calendar.is_market_open.return_value = True
        ep._sync_ib_exit("AAPL", position, "STOP_LOSS", 148.0)

        # IB was called
        ib_executor.exit.assert_called_once()
        # Status stays OPEN since exit failed
        assert position.ib_execution["status"] == "OPEN"
        # Warning was logged
        ep._logger.warning.assert_called_once()

    def test_no_executor_exit_no_crash(self):
        """When ib_executor is None, _sync_ib_exit should be a no-op."""
        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"status": "OPEN", "current_stop": 145.0}

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = None
        ep._logger = MagicMock()
        ep._sync_ib_exit("AAPL", position, "TARGET", 160.0)
        # Should not crash

    def test_closed_ib_position_exit_no_call(self):
        """Already closed IB position should not get exit call."""
        ib_executor = MagicMock()

        position = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=148.0,
            target=160.0,
        )
        position.ib_execution = {"status": "CLOSED", "current_stop": 148.0}

        from src.paper_trading.exit_pipeline import ExitPipeline

        ep = ExitPipeline.__new__(ExitPipeline)
        ep._ib_executor = ib_executor
        ep._logger = MagicMock()
        ep._sync_ib_exit("AAPL", position, "TARGET", 160.0)

        ib_executor.exit.assert_not_called()
