"""Tests for src/ib_live/ib_executor.py read APIs (Coverage sprint Fase 2/3).

Complements `test_ib_executor.py` which already covers enter/exit/
modify_stop/ensure_connected. This file adds coverage for the read-path
APIs that inspect IB portfolio and account state — they were under-tested
because they depend on full `ib.portfolio()` / `get_account_summary()`
shapes.

Covers:
- `get_ib_positions`: portfolio iteration, currency→USD conversion,
  zero-position filter, FUT suffix, unknown currency fallback, exception
  handling.
- `get_ib_account_summary`: None summary, populated summary, exception.
- `_find_ib_position`: found, not-found, sec_type mismatch, exception.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.ib_live.ib_executor import IBExecutor


def _make_portfolio_item(
    symbol: str = "AAPL",
    sec_type: str = "STK",
    currency: str = "USD",
    position: float = 10.0,
    avg_cost: float = 100.0,
    market_price: float = 110.0,
    market_value: float = 1100.0,
    unrealized_pnl: float = 100.0,
) -> MagicMock:
    item = MagicMock()
    item.contract = MagicMock(symbol=symbol, secType=sec_type, currency=currency)
    item.position = position
    item.averageCost = avg_cost
    item.marketPrice = market_price
    item.marketValue = market_value
    item.unrealizedPNL = unrealized_pnl
    return item


@pytest.fixture
def connector() -> MagicMock:
    c = MagicMock()
    c.is_connected.return_value = True
    c.ib = MagicMock()
    c.ib.isConnected.return_value = True
    c.ib.portfolio.return_value = []
    return c


@pytest.fixture
def executor(connector: MagicMock) -> IBExecutor:
    return IBExecutor(
        connector=connector,
        order_manager=MagicMock(),
        order_monitor=MagicMock(),
        contract_cache={},
        config=MagicMock(),
        portfolio_name="SMART",
    )


@pytest.fixture
def executor_no_connector() -> IBExecutor:
    return IBExecutor(
        connector=None,
        order_manager=None,
        order_monitor=None,
        contract_cache={},
        config=MagicMock(),
        portfolio_name="SMART",
    )


# =============================================================================
# GET_IB_POSITIONS
# =============================================================================


class TestGetIBPositions:
    def test_no_connector_returns_empty(self, executor_no_connector: IBExecutor) -> None:
        assert executor_no_connector.get_ib_positions() == []

    def test_empty_portfolio_returns_empty(self, executor: IBExecutor) -> None:
        assert executor.get_ib_positions() == []

    def test_single_usd_stock(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.return_value = [_make_portfolio_item(symbol="AAPL", currency="USD")]
        result = executor.get_ib_positions()
        assert len(result) == 1
        assert result[0]["symbol"] == "AAPL"
        assert result[0]["shares"] == 10.0
        assert result[0]["fx_rate"] == 1.0

    def test_eur_stock_fx_converts_to_usd(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.return_value = [
            _make_portfolio_item(symbol="BAYN", currency="EUR", avg_cost=100.0, market_price=110.0)
        ]
        result = executor.get_ib_positions()
        assert result[0]["fx_rate"] == 1.08
        assert result[0]["entry_price_usd"] == pytest.approx(108.0)

    def test_jpy_stock_fx_converts(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.return_value = [
            _make_portfolio_item(currency="JPY", avg_cost=8000.0, market_price=8100.0)
        ]
        result = executor.get_ib_positions()
        assert result[0]["fx_rate"] == 0.0067
        assert result[0]["entry_price_usd"] == pytest.approx(8000.0 * 0.0067)

    def test_zero_position_filtered_out(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.return_value = [_make_portfolio_item(position=0.0)]
        assert executor.get_ib_positions() == []

    def test_multiple_positions_all_included(
        self, executor: IBExecutor, connector: MagicMock
    ) -> None:
        connector.ib.portfolio.return_value = [
            _make_portfolio_item(symbol="AAPL"),
            _make_portfolio_item(symbol="MSFT"),
            _make_portfolio_item(symbol="GOOGL"),
        ]
        assert len(executor.get_ib_positions()) == 3

    def test_exception_returns_empty(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.side_effect = RuntimeError("IB down")
        assert executor.get_ib_positions() == []

    def test_unknown_currency_uses_1_fx(self, executor: IBExecutor, connector: MagicMock) -> None:
        """Currency not in ccy_to_usd dict → fx=1.0 fallback (no crash)."""
        connector.ib.portfolio.return_value = [_make_portfolio_item(currency="XYZ")]
        result = executor.get_ib_positions()
        assert result[0]["fx_rate"] == 1.0

    def test_futures_contract(self, executor: IBExecutor, connector: MagicMock) -> None:
        """FUT secType is preserved in output."""
        connector.ib.portfolio.return_value = [
            _make_portfolio_item(symbol="ES", sec_type="FUT", avg_cost=4500.0)
        ]
        result = executor.get_ib_positions()
        assert result[0]["sec_type"] == "FUT"


# =============================================================================
# GET_IB_ACCOUNT_SUMMARY
# =============================================================================


class TestGetIBAccountSummary:
    def test_no_connector_returns_empty(self, executor_no_connector: IBExecutor) -> None:
        assert executor_no_connector.get_ib_account_summary() == {}

    def test_none_summary_returns_empty(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.get_account_summary.return_value = None
        assert executor.get_ib_account_summary() == {}

    def test_populated_summary_returns_5_fields(
        self, executor: IBExecutor, connector: MagicMock
    ) -> None:
        """Result dict has exactly the 5 documented heartbeat fields."""
        info = MagicMock(
            net_liquidation=124_000.0,
            total_cash=50_000.0,
            gross_position_value=74_000.0,
            maintenance_margin=20_000.0,
            available_funds=54_000.0,
        )
        connector.get_account_summary.return_value = info
        result = executor.get_ib_account_summary()
        assert set(result.keys()) == {
            "net_liquidation",
            "total_cash",
            "gross_position_value",
            "maintenance_margin",
            "available_funds",
        }
        assert result["net_liquidation"] == 124_000.0

    def test_exception_returns_empty(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.get_account_summary.side_effect = RuntimeError("API error")
        assert executor.get_ib_account_summary() == {}


# =============================================================================
# _FIND_IB_POSITION
# =============================================================================


class TestFindIBPosition:
    def test_no_connector_returns_none(self, executor_no_connector: IBExecutor) -> None:
        assert executor_no_connector._find_ib_position("AAPL") is None

    def test_position_found(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.return_value = [
            _make_portfolio_item(symbol="AAPL", sec_type="STK", position=50.0)
        ]
        assert executor._find_ib_position("AAPL", sec_type="STK") == 50.0

    def test_negative_position_found(self, executor: IBExecutor, connector: MagicMock) -> None:
        """Short positions (negative shares) must be returned."""
        connector.ib.portfolio.return_value = [_make_portfolio_item(symbol="AAPL", position=-25.0)]
        assert executor._find_ib_position("AAPL") == -25.0

    def test_position_not_found(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.return_value = [_make_portfolio_item(symbol="MSFT")]
        assert executor._find_ib_position("AAPL") is None

    def test_sec_type_mismatch(self, executor: IBExecutor, connector: MagicMock) -> None:
        """Same symbol, different secType → not matched (ES-STK vs ES-FUT)."""
        connector.ib.portfolio.return_value = [_make_portfolio_item(symbol="ES", sec_type="FUT")]
        assert executor._find_ib_position("ES", sec_type="STK") is None

    def test_zero_position_not_matched(self, executor: IBExecutor, connector: MagicMock) -> None:
        """abs(position) < 1e-9 is treated as no position."""
        connector.ib.portfolio.return_value = [_make_portfolio_item(symbol="AAPL", position=0.0)]
        assert executor._find_ib_position("AAPL") is None

    def test_exception_returns_none(self, executor: IBExecutor, connector: MagicMock) -> None:
        connector.ib.portfolio.side_effect = RuntimeError("boom")
        assert executor._find_ib_position("AAPL") is None


# =============================================================================
# INIT / default state
# =============================================================================


class TestInit:
    def test_thread_pool_created(self, executor: IBExecutor) -> None:
        """__init__ spins up a ThreadPoolExecutor with 2 workers."""
        assert executor._thread_pool is not None
        assert executor._thread_pool._max_workers == 2

    def test_default_state_empty(self, executor: IBExecutor) -> None:
        assert executor._stop_order_ids == {}
        assert executor._expiry_validation_cache == {}
        assert executor._last_flatten_result is None

    def test_custom_positions_lock(self, connector: MagicMock) -> None:
        import threading as _t

        lock = _t.Lock()
        ex = IBExecutor(
            connector=connector,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="SMART",
            positions_lock=lock,
        )
        assert ex._positions_lock is lock


# =============================================================================
# Dry-run mode guard (from __init__ kwarg)
# =============================================================================


class TestDryRunMode:
    def test_dry_run_flag_stored(self, connector: MagicMock) -> None:
        ex = IBExecutor(
            connector=connector,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="SMART",
            dry_run=True,
        )
        assert ex._dry_run is True

    def test_dry_run_default_false(self, executor: IBExecutor) -> None:
        assert executor._dry_run is False


# =============================================================================
# Separate instances don't share state
# =============================================================================


class TestSeparateInstances:
    def test_stop_order_ids_isolated(self, connector: MagicMock) -> None:
        ex1 = IBExecutor(connector, None, None, {}, MagicMock(), "SMART")
        ex2 = IBExecutor(connector, None, None, {}, MagicMock(), "CARVER")
        ex1.track_stop_order("AAPL", 42)
        assert "AAPL" not in ex2._stop_order_ids

    def test_contract_cache_shared_by_reference(self, connector: MagicMock) -> None:
        """contract_cache is passed by reference — intentional (scanner shares it)."""
        shared_cache: dict[str, Any] = {}
        ex1 = IBExecutor(connector, None, None, shared_cache, MagicMock(), "SMART")
        ex2 = IBExecutor(connector, None, None, shared_cache, MagicMock(), "CARVER")
        shared_cache["AAPL"] = MagicMock()
        assert "AAPL" in ex1._contract_cache
        assert "AAPL" in ex2._contract_cache
