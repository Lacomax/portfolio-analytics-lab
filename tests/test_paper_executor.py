"""Tests for PaperExecutor -- adapter over existing entry/exit pipeline."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.core.executor import ExecutorResult
from src.paper_trading.paper_executor import PaperExecutor


class TestPaperExecutorEnter:
    def test_successful_entry_returns_success(self) -> None:
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.return_value = True
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        signal = {
            "symbol": "AAPL",
            "score": 55,
            "stop_loss": 145.0,
            "target": 160.0,
            "atr": 3.0,
            "entry_quality": "GOOD",
        }
        result = executor.enter(
            symbol="AAPL",
            direction="long",
            shares=10,
            entry_price=150.0,
            stop_loss=145.0,
            target=160.0,
            signal=signal,
        )
        assert isinstance(result, ExecutorResult)
        assert result.success is True
        assert result.order_ids is None

    def test_failed_entry_returns_failure(self) -> None:
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.return_value = False
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        signal = {"symbol": "AAPL", "score": 55, "stop_loss": 145.0, "target": 160.0, "atr": 3.0}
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
        assert result.error == "entry_pipeline rejected"

    def test_entry_exception_returns_failure(self) -> None:
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.side_effect = RuntimeError("boom")
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        signal = {"symbol": "AAPL", "score": 55}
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
        assert "boom" in result.error

    def test_enter_passes_ctx_kwargs(self) -> None:
        """Verify use_smart_sizing, use_carver_sizing, df, entry_volume_ratio are forwarded."""
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.return_value = True
        exit_pipeline = MagicMock()
        portfolio = MagicMock()

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        signal = {"symbol": "AAPL", "score": 55}
        executor.enter(
            symbol="AAPL",
            direction="long",
            shares=10,
            entry_price=150.0,
            stop_loss=145.0,
            target=160.0,
            signal=signal,
            use_carver_sizing=True,
            entry_volume_ratio=1.5,
        )

        call_kwargs = entry_pipeline.enter_position.call_args
        assert call_kwargs[1]["use_carver_sizing"] is True
        assert call_kwargs[1]["entry_volume_ratio"] == 1.5

    def test_successful_entry_returns_commission_from_position(self) -> None:
        """After entry, commission is read from the newly-created position."""
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.return_value = True
        exit_pipeline = MagicMock()
        portfolio = MagicMock()

        position = MagicMock()
        position.entry_commission = 1.25
        portfolio.positions = {"AAPL": position}

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        signal = {"symbol": "AAPL", "score": 55}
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
        assert result.commission == 1.25


class TestPaperExecutorExit:
    def test_exit_delegates_to_exit_pipeline(self) -> None:
        entry_pipeline = MagicMock()
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        result = executor.exit(
            symbol="AAPL",
            shares=10,
            reason="TRAILING_STOP",
            exit_price=155.0,
        )
        assert isinstance(result, ExecutorResult)
        assert result.success is True
        exit_pipeline.exit_position.assert_called_once_with(
            portfolio, "AAPL", "TRAILING_STOP", 155.0
        )

    def test_exit_exception_returns_failure(self) -> None:
        entry_pipeline = MagicMock()
        exit_pipeline = MagicMock()
        exit_pipeline.exit_position.side_effect = RuntimeError("exit boom")
        portfolio = MagicMock()

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        result = executor.exit(
            symbol="AAPL",
            shares=10,
            reason="STOP_LOSS",
            exit_price=140.0,
        )
        assert result.success is False
        assert result.error is not None
        assert "exit boom" in result.error


class TestPaperExecutorModifyStop:
    def test_modify_stop_updates_position(self) -> None:
        entry_pipeline = MagicMock()
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"
        position = MagicMock()
        position.stop_loss = 145.0
        portfolio.positions = {"AAPL": position}

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        result = executor.modify_stop(symbol="AAPL", new_stop_price=148.0)
        assert result is True
        assert position.stop_loss == 148.0

    def test_modify_stop_unknown_symbol_returns_false(self) -> None:
        entry_pipeline = MagicMock()
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.positions = {}

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        result = executor.modify_stop(symbol="MSFT", new_stop_price=300.0)
        assert result is False
