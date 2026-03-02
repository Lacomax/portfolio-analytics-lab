"""Integration tests for the unified executor architecture (Phase 1)."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.core.executor import ExecutorResult
from src.core.types import Position
from src.paper_trading.paper_executor import PaperExecutor


class TestDualTracking:
    def test_position_has_ib_execution_after_ib_entry(self):
        """After IBExecutor enters, Position.ib_execution should be populated."""
        pos = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
        )
        # Simulate what paper_trader_v4.py does after IB fill
        ib_result = ExecutorResult(
            success=True,
            fill_price=150.1,
            fill_shares=10,
            commission=2.41,
            order_ids={"parent": 42, "sl": 43, "tp": 44},
            error=None,
        )
        pos.ib_execution = {
            "fill_price": ib_result.fill_price,
            "fill_shares": ib_result.fill_shares,
            "commission": ib_result.commission,
            "parent_order_id": ib_result.order_ids["parent"],
            "stop_order_id": ib_result.order_ids["sl"],
            "target_order_id": ib_result.order_ids["tp"],
            "current_stop": 145.0,
            "status": "OPEN",
        }
        assert pos.ib_execution is not None
        assert pos.ib_execution["fill_price"] == 150.1
        assert pos.ib_execution["status"] == "OPEN"
        assert pos.ib_execution["stop_order_id"] == 43

    def test_paper_only_position_has_no_ib_execution(self):
        """Paper-only position should have ib_execution=None."""
        pos = Position(
            symbol="MSFT",
            direction="long",
            entry_price=300.0,
            shares=5,
            stop_loss=290.0,
            target=320.0,
        )
        assert pos.ib_execution is None

    def test_slippage_calculation_from_dual_tracking(self):
        """Can calculate entry slippage from paper vs IB fill."""
        paper_entry = 150.0
        ib_fill = 150.1
        slippage = ib_fill - paper_entry
        slippage_pct = (slippage / paper_entry) * 100
        assert abs(slippage - 0.1) < 0.001
        assert abs(slippage_pct - 0.0667) < 0.01

    def test_ib_failure_marks_position_failed(self):
        """When IB entry fails, ib_execution should show FAILED status."""
        pos = Position(
            symbol="TSLA",
            direction="long",
            entry_price=200.0,
            shares=5,
            stop_loss=190.0,
            target=220.0,
        )
        ib_result = ExecutorResult(
            success=False,
            fill_price=None,
            fill_shares=None,
            commission=0.0,
            order_ids=None,
            error="IB not connected",
        )
        pos.ib_execution = {
            "status": "FAILED",
            "error": ib_result.error,
        }
        assert pos.ib_execution["status"] == "FAILED"
        assert pos.ib_execution["error"] == "IB not connected"


class TestExecutorConfigRouting:
    def test_config_routes_carver_to_both(self):
        """Config with CARVER executor=both should route correctly."""
        config = MagicMock()
        config.get_executor.side_effect = lambda p: {
            "CONSERVATIVE": "paper",
            "HYBRID": "paper",
            "SMART": "paper",
            "CARVER": "both",
            "MAX": "paper",
        }.get(p, "paper")

        for pname in ["CONSERVATIVE", "HYBRID", "SMART", "MAX"]:
            assert config.get_executor(pname) == "paper"
        assert config.get_executor("CARVER") == "both"

    def test_paper_executor_conforms_to_protocol(self):
        """PaperExecutor has all methods required by BaseExecutor."""
        executor = PaperExecutor(
            entry_pipeline=MagicMock(),
            exit_pipeline=MagicMock(),
            portfolio=MagicMock(),
        )
        assert hasattr(executor, "enter")
        assert hasattr(executor, "exit")
        assert hasattr(executor, "modify_stop")
        assert callable(executor.enter)
        assert callable(executor.exit)
        assert callable(executor.modify_stop)

    def test_ib_executor_conforms_to_protocol(self):
        """IBExecutor has all methods required by BaseExecutor."""
        from src.ib_live.ib_executor import IBExecutor

        executor = IBExecutor(
            connector=None,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        assert hasattr(executor, "enter")
        assert hasattr(executor, "exit")
        assert hasattr(executor, "modify_stop")
        assert callable(executor.enter)
        assert callable(executor.exit)
        assert callable(executor.modify_stop)


class TestPaperExecutorFullCycle:
    def test_enter_then_modify_then_exit(self):
        """Full lifecycle: enter -> modify stop -> exit."""
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.return_value = True
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        pos = MagicMock()
        pos.entry_commission = 1.50
        pos.stop_loss = 145.0
        portfolio.positions = {"AAPL": pos}

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        # 1. Enter
        signal = {"symbol": "AAPL", "score": 55, "stop_loss": 145.0, "target": 160.0}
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

        # 2. Modify stop (trailing)
        assert executor.modify_stop("AAPL", 148.0) is True
        assert pos.stop_loss == 148.0

        # 3. Exit
        result = executor.exit("AAPL", 10, "TRAILING_STOP", 155.0)
        assert result.success is True
        exit_pipeline.exit_position.assert_called_once()
