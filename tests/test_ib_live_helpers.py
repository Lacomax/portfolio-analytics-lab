"""Tests for src/ib_live/helpers.py (Coverage sprint Fase 1/3 final module).

Covers the 10 helper functions: watchlist loading, contract prequalification
(early abort + retry), whatIf pre-validation, ATR/ER wrappers, contract cache,
price lookup, margin-aware equity recalculation, IB↔Yahoo symbol mapping.
All IB / yfinance interactions mocked.
"""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import MagicMock, patch

import pandas as pd

from src.ib_live import helpers as h

# =============================================================================
# LOAD_VALIDATED_SYMBOLS_FOR_IB
# =============================================================================


class TestLoadValidatedSymbolsForIB:
    def test_filters_crypto_when_max_crypto_zero(self) -> None:
        """If both max_crypto and max_crypto_weekend are 0, BTC-USD etc are dropped."""
        fake_symbols = {"AAPL": "5m", "BTC-USD": "4h", "ETH-USD": "4h"}
        pos_limits = MagicMock(max_crypto=0, max_crypto_weekend=0)
        cfg = MagicMock(positions=pos_limits)

        with (
            patch("src.utils.watchlist.load_validated_symbols", return_value=fake_symbols.copy()),
            patch("src.config.get_config", return_value=cfg),
        ):
            out = h.load_validated_symbols_for_ib()

        assert "AAPL" in out
        assert "BTC-USD" not in out
        assert "ETH-USD" not in out

    def test_keeps_crypto_when_weekend_allowed(self) -> None:
        fake = {"AAPL": "5m", "BTC-USD": "4h"}
        pos_limits = MagicMock(max_crypto=0, max_crypto_weekend=2)
        cfg = MagicMock(positions=pos_limits)
        with (
            patch("src.utils.watchlist.load_validated_symbols", return_value=fake.copy()),
            patch("src.config.get_config", return_value=cfg),
        ):
            out = h.load_validated_symbols_for_ib()
        assert "BTC-USD" in out


# =============================================================================
# PREQUALIFY_CONTRACTS
# =============================================================================


class TestPrequalifyContracts:
    def test_dry_run_is_noop(self) -> None:
        symbols = {"AAPL": "5m"}
        cache: dict[str, Any] = {}
        h.prequalify_contracts(symbols, connector=None, contract_cache=cache, dry_run=True)
        assert symbols == {"AAPL": "5m"}
        assert cache == {}

    def test_none_connector_is_noop(self) -> None:
        symbols = {"AAPL": "5m"}
        cache: dict[str, Any] = {}
        h.prequalify_contracts(symbols, connector=None, contract_cache=cache)
        assert symbols == {"AAPL": "5m"}

    def test_successful_qualification(self) -> None:
        """Every symbol qualifies → validated_symbols and cache unchanged in size."""
        conn = MagicMock()
        conn.ib = MagicMock()
        symbols = {"AAPL": "5m", "MSFT": "5m"}
        cache: dict[str, Any] = {}

        with (
            patch("src.ib_live.helpers.get_contract", return_value=MagicMock()),
            patch("src.ib_live.helpers.cache_ib_tick_table", return_value=True),
            patch("time.sleep"),  # Skip 50ms throttle
        ):
            h.prequalify_contracts(symbols, connector=conn, contract_cache=cache)

        assert set(symbols.keys()) == {"AAPL", "MSFT"}

    def test_failed_symbols_removed_after_retry(self) -> None:
        """Symbols that fail twice (initial + retry) are removed from the dict."""
        conn = MagicMock()
        symbols = {"AAPL": "5m", "BOGUS": "5m"}
        cache: dict[str, Any] = {}

        # get_contract returns None for BOGUS on both passes, MagicMock for AAPL
        def side_effect(sym: str, *args: Any, **kwargs: Any) -> Any:
            return None if sym == "BOGUS" else MagicMock()

        with (
            patch("src.ib_live.helpers.get_contract", side_effect=side_effect),
            patch("src.ib_live.helpers.cache_ib_tick_table", return_value=False),
            patch("time.sleep"),
        ):
            h.prequalify_contracts(symbols, connector=conn, contract_cache=cache)

        assert "AAPL" in symbols
        assert "BOGUS" not in symbols

    def test_early_abort_when_first_10_fail(self) -> None:
        """If the first 10 symbols ALL fail, qualification aborts for the rest."""
        conn = MagicMock()
        symbols = {f"SYM{i}": "5m" for i in range(20)}
        cache: dict[str, Any] = {}

        # All fail
        with (
            patch("src.ib_live.helpers.get_contract", return_value=None),
            patch("time.sleep"),
        ):
            h.prequalify_contracts(symbols, connector=conn, contract_cache=cache)

        # All 20 removed (aborted, no retry)
        assert len(symbols) == 0

    def test_excluded_symbols_skipped(self) -> None:
        """Symbols in IB_EXCLUDE_SYMBOLS never reach get_contract."""
        conn = MagicMock()
        cache: dict[str, Any] = {}

        with patch("src.ib_live.constants.IB_EXCLUDE_SYMBOLS", {"BADCOIN"}):
            symbols = {"AAPL": "5m", "BADCOIN": "1h"}
            gc = MagicMock(return_value=MagicMock())
            with (
                patch("src.ib_live.helpers.get_contract", gc),
                patch("src.ib_live.helpers.cache_ib_tick_table", return_value=True),
                patch("time.sleep"),
            ):
                h.prequalify_contracts(symbols, connector=conn, contract_cache=cache)

            called_syms = [c.args[0] for c in gc.call_args_list]
            assert "BADCOIN" not in called_syms


# =============================================================================
# WHATIF_CHECK
# =============================================================================


class TestWhatifCheck:
    def test_dry_run_returns_ok(self) -> None:
        ok, reason = h.whatif_check(
            connector=None,
            contract=MagicMock(),
            action="BUY",
            quantity=10,
            tif="GTC",
            dry_run=True,
        )
        assert ok is True
        assert reason == ""

    def test_none_connector_returns_ok(self) -> None:
        ok, reason = h.whatif_check(None, MagicMock(), "BUY", 10, "GTC")
        assert ok is True
        assert reason == ""

    def test_warning_with_margin_keyword_rejects(self) -> None:
        """warningText containing MARGIN → reject."""
        conn = MagicMock()
        trade = MagicMock()
        trade.orderState = MagicMock(warningText="INSUFFICIENT MARGIN for this order")
        conn.ib.placeOrder.return_value = trade

        with patch("ib_async.MarketOrder"):
            ok, reason = h.whatif_check(conn, MagicMock(), "BUY", 10, "GTC")

        assert ok is False
        assert "MARGIN" in reason

    def test_benign_warning_returns_ok(self) -> None:
        """warningText without block keywords → ok."""
        conn = MagicMock()
        trade = MagicMock()
        trade.orderState = MagicMock(warningText="Benign note about commission")
        conn.ib.placeOrder.return_value = trade

        with patch("ib_async.MarketOrder"):
            ok, _ = h.whatif_check(conn, MagicMock(), "BUY", 10, "GTC")

        assert ok is True

    def test_exception_fails_open(self) -> None:
        """Any whatIf exception must fail open (let real order try)."""
        conn = MagicMock()
        conn.ib.placeOrder.side_effect = RuntimeError("whatIf endpoint down")

        with patch("ib_async.MarketOrder"):
            ok, reason = h.whatif_check(conn, MagicMock(), "BUY", 10, "GTC")

        assert ok is True
        assert reason == ""


# =============================================================================
# THIN WRAPPERS
# =============================================================================


class TestThinWrappers:
    def test_get_timeframe_delegates(self) -> None:
        """get_timeframe delegates to utils.timeframe.get_timeframe."""
        with patch("src.ib_live.helpers._get_timeframe_shared", return_value="1h") as m:
            out = h.get_timeframe("AAPL", {"AAPL": "1h"})
        assert out == "1h"
        m.assert_called_once_with("AAPL", {"AAPL": "1h"})

    def test_get_timeframe_none_validated_defaults_to_empty(self) -> None:
        with patch("src.ib_live.helpers._get_timeframe_shared", return_value="5m") as m:
            h.get_timeframe("AAPL")
        m.assert_called_once_with("AAPL", {})

    def test_calculate_atr_delegates(self) -> None:
        df = pd.DataFrame({"high": [1], "low": [0.9], "close": [0.95]})
        with patch("src.ib_live.helpers.atr_scalar", return_value=0.05) as m:
            out = h.calculate_atr(df, period=14)
        assert out == 0.05
        m.assert_called_once_with(df, 14)

    def test_calculate_er_delegates(self) -> None:
        df = pd.DataFrame({"close": [100, 101, 102]})
        with patch("src.ib_live.helpers.efficiency_ratio_from_df", return_value=0.8) as m:
            out = h.calculate_efficiency_ratio(df, period=10)
        assert out == 0.8
        m.assert_called_once_with(df, 10)


# =============================================================================
# GET_CONTRACT
# =============================================================================


class TestGetContract:
    def test_cache_hit_returns_cached(self) -> None:
        cached = MagicMock()
        cache = {"AAPL": cached}
        out = h.get_contract("AAPL", cache, connector=MagicMock())
        assert out is cached

    def test_none_connector_returns_none(self) -> None:
        cache: dict[str, Any] = {}
        out = h.get_contract("AAPL", cache, connector=None)
        assert out is None

    def test_creates_and_caches_new(self) -> None:
        cache: dict[str, Any] = {}
        conn = MagicMock()
        new_contract = MagicMock()
        with patch("src.ib_live.helpers.create_ib_contract", return_value=new_contract):
            out = h.get_contract("AAPL", cache, connector=conn)
        assert out is new_contract
        assert cache["AAPL"] is new_contract

    def test_failed_creation_returns_none(self) -> None:
        cache: dict[str, Any] = {}
        conn = MagicMock()
        with patch("src.ib_live.helpers.create_ib_contract", return_value=None):
            out = h.get_contract("XXX", cache, connector=conn)
        assert out is None
        assert "XXX" not in cache


# =============================================================================
# GET_CURRENT_PRICE
# =============================================================================


class TestGetCurrentPrice:
    def test_none_fetcher_returns_zero(self) -> None:
        assert h.get_current_price("AAPL", price_fetcher=None) == 0.0

    def test_successful_fetch_converts_to_usd(self) -> None:
        fetcher = MagicMock()
        fetcher.get_price.return_value = 150.0
        with patch("src.ib_live.helpers.get_price_in_usd", return_value=150.0) as gc:
            out = h.get_current_price("AAPL", fetcher)
        assert out == 150.0
        gc.assert_called_once_with(150.0, "AAPL")

    def test_zero_price_returns_zero(self) -> None:
        fetcher = MagicMock()
        fetcher.get_price.return_value = 0.0
        assert h.get_current_price("AAPL", fetcher) == 0.0

    def test_none_price_returns_zero(self) -> None:
        fetcher = MagicMock()
        fetcher.get_price.return_value = None
        assert h.get_current_price("AAPL", fetcher) == 0.0

    def test_exception_returns_zero(self) -> None:
        fetcher = MagicMock()
        fetcher.get_price.side_effect = RuntimeError("network")
        assert h.get_current_price("AAPL", fetcher) == 0.0


# =============================================================================
# RECALCULATE_EQUITY
# =============================================================================


def _make_bridge(
    *,
    is_open: bool = True,
    state: str = "OPEN",
    margin_cost: float = 0.0,
    direction: str = "long",
    shares: float = 10.0,
    entry_price: float = 100.0,
    current_price: float = 110.0,
    multiplier: float = 1.0,
) -> Any:
    """Factory for position-bridge mocks used by recalculate_equity."""
    bridge = MagicMock()
    bridge.is_open = is_open
    bridge.orders = MagicMock(state=state)
    bridge.position = MagicMock(
        margin_cost=margin_cost,
        direction=direction,
        shares=shares,
        entry_price=entry_price,
        current_price=current_price,
        multiplier=multiplier,
    )
    return bridge


class TestRecalculateEquity:
    def test_empty_positions_returns_cash(self) -> None:
        equity, peak = h.recalculate_equity(
            positions={},
            cash=5000.0,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        assert equity == 5000.0
        assert peak == 5000.0

    def test_long_stock_notional(self) -> None:
        """Stock (margin_cost=0) long: positions_value = shares * current_price * mult."""
        positions = {"AAPL": _make_bridge(current_price=110.0, entry_price=100.0, shares=10)}
        equity, _ = h.recalculate_equity(
            positions, cash=0.0, total_commissions=0, initial_capital=10000
        )
        assert equity == 1100.0  # 10 * 110

    def test_short_stock_uses_2e_minus_current(self) -> None:
        """Short stock equity: shares * (2*entry - current) * mult (synthetic long valuation)."""
        positions = {
            "X": _make_bridge(direction="short", entry_price=100, current_price=90, shares=10)
        }
        equity, _ = h.recalculate_equity(
            positions, cash=0.0, total_commissions=0, initial_capital=10000
        )
        assert equity == 1100.0  # 10 * (2*100 - 90) = 10*110

    def test_margin_long_position(self) -> None:
        """Margin instrument: value = margin_cost * shares + unrealized_pnl."""
        # margin=500/unit, 5 contracts => 2500 margin. +10 pts * mult=50 = +500 pnl
        positions = {
            "MES": _make_bridge(
                margin_cost=500,
                shares=5,
                direction="long",
                entry_price=4500,
                current_price=4510,
                multiplier=50,
            )
        }
        equity, _ = h.recalculate_equity(
            positions, cash=7500.0, total_commissions=0, initial_capital=10000
        )
        # cash + margin*shares + pnl = 7500 + 2500 + 2500 = 12500
        assert equity == 12500.0

    def test_margin_short_position(self) -> None:
        positions = {
            "FX": _make_bridge(
                margin_cost=300,
                shares=2,
                direction="short",
                entry_price=100,
                current_price=95,
                multiplier=10,
            )
        }
        equity, _ = h.recalculate_equity(
            positions, cash=400.0, total_commissions=0, initial_capital=1000
        )
        # cash + 300*2 + (100-95)*2*10 = 400 + 600 + 100 = 1100
        assert equity == 1100.0

    def test_closed_position_skipped(self) -> None:
        """Not open AND state != CLOSING → skipped entirely."""
        positions = {"X": _make_bridge(is_open=False, state="CLOSED", shares=10, current_price=100)}
        equity, _ = h.recalculate_equity(
            positions, cash=1000.0, total_commissions=0, initial_capital=10000
        )
        assert equity == 1000.0  # Position excluded

    def test_closing_position_included(self) -> None:
        """Not open but state=='CLOSING' → STILL counted (bug: HUBS short cash drift)."""
        positions = {
            "HUBS": _make_bridge(is_open=False, state="CLOSING", shares=10, current_price=100)
        }
        equity, _ = h.recalculate_equity(
            positions, cash=0.0, total_commissions=0, initial_capital=10000
        )
        assert equity == 1000.0  # 10 * 100


# =============================================================================
# IB_SYMBOL_TO_YAHOO
# =============================================================================


class TestIbSymbolToYahoo:
    def test_matches_via_parse_symbol(self) -> None:
        validated = {"ENEL.MI": "5m", "AAPL": "5m"}
        with patch(
            "src.ib_live.helpers.parse_symbol",
            side_effect=[{"symbol": "ENEL"}, {"symbol": "AAPL"}],
        ):
            out = h.ib_symbol_to_yahoo("ENEL", {}, validated)
        assert out == "ENEL.MI"

    def test_crypto_xxx_usd_fallback(self) -> None:
        """If no parse_symbol match, try 'XXX-USD' as Yahoo crypto convention."""
        validated = {"BTC-USD": "4h"}
        with patch("src.ib_live.helpers.parse_symbol", return_value={"symbol": "UNRELATED"}):
            out = h.ib_symbol_to_yahoo("BTC", {}, validated)
        assert out == "BTC-USD"

    def test_not_found_returns_none(self) -> None:
        validated = {"AAPL": "5m"}
        with patch("src.ib_live.helpers.parse_symbol", return_value={"symbol": "AAPL"}):
            out = h.ib_symbol_to_yahoo("UNKNOWN", {}, validated)
        assert out is None


# =============================================================================
# Smoke: ensure module logger exists (imports clean)
# =============================================================================


def test_module_has_logger() -> None:
    assert isinstance(h.logger, logging.Logger)
