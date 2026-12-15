"""Tests for executor protocol, result dataclass, and config integration."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.core.executor import ExecutorResult
from src.core.trading_config import TradingConfig
from src.core.types import Position


class TestExecutorResult:
    def test_success_result(self):
        r = ExecutorResult(
            success=True,
            fill_price=100.5,
            fill_shares=10,
            commission=2.0,
            order_ids={"parent": 42},
            error=None,
        )
        assert r.success is True
        assert r.fill_price == 100.5
        assert r.order_ids == {"parent": 42}

    def test_failure_result(self):
        r = ExecutorResult(
            success=False,
            fill_price=None,
            fill_shares=None,
            commission=0.0,
            order_ids=None,
            error="IB timeout",
        )
        assert r.success is False
        assert r.error == "IB timeout"

    def test_paper_result_no_fill_details(self):
        r = ExecutorResult(
            success=True,
            fill_price=None,
            fill_shares=None,
            commission=1.5,
            order_ids=None,
            error=None,
        )
        assert r.success is True
        assert r.fill_price is None
        assert r.order_ids is None


class TestPositionIBExecution:
    def test_default_ib_execution_is_none(self):
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
        )
        assert p.ib_execution is None

    def test_ib_execution_with_data(self):
        ib_data = {
            "fill_price": 150.1,
            "fill_shares": 10,
            "fill_time": "2026-03-02T12:00:03Z",
            "commission": 2.41,
            "parent_order_id": 142,
            "stop_order_id": 143,
            "target_order_id": 144,
            "current_stop": 145.0,
            "status": "OPEN",
        }
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
            ib_execution=ib_data,
        )
        assert p.ib_execution is not None
        assert p.ib_execution["fill_price"] == 150.1
        assert p.ib_execution["status"] == "OPEN"

    def test_ib_execution_does_not_break_existing_tests(self):
        """Backward compat — old code creating Position without ib_execution still works."""
        p = Position(
            symbol="BTC-USD",
            direction="long",
            entry_price=50000.0,
            shares=0.1,
            stop_loss=48000.0,
            target=55000.0,
            is_crypto=True,
            multiplier=1.0,
        )
        assert p.ib_execution is None
        assert p.is_crypto is True


class TestExecutorConfig:
    def test_default_executor_is_paper(self):
        config = TradingConfig.from_config_yaml()
        assert config.get_executor("CONSERVATIVE") == "paper"
        assert config.get_executor("HYBRID") == "paper"
        assert config.get_executor("SMART") == "paper"
        assert config.get_executor("CARVER") == "paper"  # IB executor switched off 2026-10-23
        assert config.get_executor("MAX") == "paper"

    def test_ib_executor_defaults(self):
        config = TradingConfig.from_config_yaml()
        assert config.ib_executor_enabled is True
        assert config.ib_executor_host == "127.0.0.1"
        assert config.ib_executor_port == 7497
        assert config.ib_executor_client_id == 10
        assert config.ib_executor_dry_run is False
        assert config.ib_executor_bracket_order_timeout == 30
        assert config.ib_executor_contract_cache_ttl == 86400
        assert config.ib_executor_use_native_trailing is False

    def test_unknown_portfolio_defaults_to_paper(self):
        config = TradingConfig.from_config_yaml()
        assert config.get_executor("NONEXISTENT") == "paper"

    def test_executor_case_insensitive(self):
        config = TradingConfig.from_config_yaml()
        assert config.get_executor("conservative") == "paper"
        assert config.get_executor("Conservative") == "paper"


class TestShouldInitIB:
    """Test _should_init_ib() helper function."""

    def test_paper_only_no_ib(self):
        config = MagicMock()
        config.get_executor.return_value = "paper"
        config.ib_executor_enabled = False
        from paper_trader_v4 import _should_init_ib

        assert (
            _should_init_ib(config, ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]) is False
        )

    def test_both_portfolio_triggers_ib(self):
        config = MagicMock()
        config.get_executor.side_effect = lambda p: "both" if p == "CARVER" else "paper"
        config.ib_executor_enabled = True
        from paper_trader_v4 import _should_init_ib

        assert _should_init_ib(config, ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]) is True

    def test_ib_disabled_overrides_both(self):
        config = MagicMock()
        config.get_executor.return_value = "both"
        config.ib_executor_enabled = False
        from paper_trader_v4 import _should_init_ib

        assert _should_init_ib(config, ["CARVER"]) is False

    def test_ib_executor_only(self):
        config = MagicMock()
        config.get_executor.return_value = "ib"
        config.ib_executor_enabled = True
        from paper_trader_v4 import _should_init_ib

        assert _should_init_ib(config, ["CARVER"]) is True

    def test_empty_portfolio_list(self):
        config = MagicMock()
        config.ib_executor_enabled = True
        from paper_trader_v4 import _should_init_ib

        assert _should_init_ib(config, []) is False

    def test_all_paper_with_ib_enabled(self):
        config = MagicMock()
        config.get_executor.return_value = "paper"
        config.ib_executor_enabled = True
        from paper_trader_v4 import _should_init_ib

        assert (
            _should_init_ib(config, ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]) is False
        )
