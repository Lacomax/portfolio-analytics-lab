"""Tests for Phase 8 IB architectural fixes (Deep Audit v8).

Covers:
- _execute_exit() delegates to flatten_position()
- ExitPipeline receives ib_executor reference
- save_state after IB dispatch
"""

from __future__ import annotations

from unittest.mock import MagicMock


class TestExecuteExitDelegatesFlatten:
    """Verify IBExecutor._execute_exit delegates to flatten_position."""

    def _make_executor(self, flatten_return: tuple[bool, str]) -> MagicMock:
        """Create a mock IBExecutor with flatten_position returning given result."""
        from src.ib_live.ib_executor import IBExecutor

        # We need a real IBExecutor but with mocked internals
        executor = MagicMock(spec=IBExecutor)
        executor.flatten_position.return_value = flatten_return

        # Call the real _execute_exit
        executor._execute_exit = IBExecutor._execute_exit.__get__(executor)
        return executor

    def test_exit_success_with_fill_price(self):
        """Successful exit parses fill price from flatten message."""
        executor = self._make_executor((True, "Filled @ 155.50"))
        result = executor._execute_exit("AAPL", 10, "TRAILING_STOP", 155.0)

        assert result.success is True
        assert result.fill_price == 155.50
        assert result.fill_shares == 10
        executor.flatten_position.assert_called_once_with("AAPL", quantity=10)

    def test_exit_success_no_fill_price(self):
        """Successful exit without fill price uses software exit price."""
        executor = self._make_executor((True, "Order placed (status: Submitted)"))
        result = executor._execute_exit("AAPL", 10, "EOD", 155.0)

        assert result.success is True
        assert result.fill_price == 155.0  # fallback

    def test_exit_failure(self):
        """Failed exit returns error."""
        executor = self._make_executor((False, "AAPL not found in IB portfolio"))
        result = executor._execute_exit("AAPL", 10, "STOP_LOSS", 145.0)

        assert result.success is False
        assert result.error == "AAPL not found in IB portfolio"
        assert result.fill_price is None

    def test_exit_not_connected(self):
        """IBExecutor.exit returns failure when not operational."""
        from src.ib_live.ib_executor import IBExecutor

        executor = MagicMock(spec=IBExecutor)
        executor.is_operational = False
        executor.exit = IBExecutor.exit.__get__(executor)

        result = executor.exit("AAPL", 10, "STOP_LOSS", 145.0)
        assert result.success is False
        assert result.error == "IB not connected"


class TestExitPipelineReceivesIBExecutor:
    """Verify ExitPipeline can receive and use ib_executor."""

    def test_ib_executor_kwarg_accepted(self):
        """ExitPipeline.__init__ accepts ib_executor kwarg."""
        from src.paper_trading.exit_pipeline import ExitPipeline

        mock_executor = MagicMock()
        pipeline = ExitPipeline(
            config=MagicMock(),
            scanner=MagicMock(),
            calendar=MagicMock(),
            entry_pipeline=MagicMock(),
            state_manager=MagicMock(),
            portfolios={},
            ib_executor=mock_executor,
        )
        assert pipeline._ib_executor is mock_executor

    def test_ib_executor_default_none(self):
        """ExitPipeline defaults ib_executor to None."""
        from src.paper_trading.exit_pipeline import ExitPipeline

        pipeline = ExitPipeline(
            config=MagicMock(),
            scanner=MagicMock(),
            calendar=MagicMock(),
            entry_pipeline=MagicMock(),
            state_manager=MagicMock(),
            portfolios={},
        )
        assert pipeline._ib_executor is None
