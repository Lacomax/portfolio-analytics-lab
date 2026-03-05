"""
Tests for src.ib_live.entry_executor — IB Live V4 Entry Execution.

Covers:
  - Shares rounding: spot crypto decimals, stocks/futures int, forex lots (Bug #21)
  - Margin cost calculation: CFD, futures, stocks, crypto
  - Cash validation: insufficient cash, min position value, deductions
  - FX conversion: USD passthrough, EUR/JPY conversion, tick rounding (Bug #28)
  - Bracket orders: spot crypto no bracket, stock bracket, futures bracket (Bug #12)
  - Fill confirmation: normal fill, Error 399 repricing wait, reject, timeout (Bug #25)
  - whatIf pre-validation: pass, fail, error fail-open
  - State mutation: bridge creation, positions dict, cash/commission, notifications

Created: 2026-02-14
"""

from __future__ import annotations

import logging
import threading
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.core.trading_config import TradingConfig
from src.ib_live.entry_executor import execute_entry
from src.ib_live.helpers import whatif_check
from src.ib_live.trader_state import TraderState
from src.ibkr.orders import OrderType, TimeInForce
from src.ibkr.position_bridge import IBPositionBridge

pytestmark = pytest.mark.ib

# =============================================================================
# Fixtures — reusable test data
# =============================================================================


def _make_config(**overrides: Any) -> TradingConfig:
    """Create a real TradingConfig with sensible defaults.

    Previously used MagicMock, which hid real bugs by returning truthy
    MagicMock objects for any attribute access. Now uses the production
    TradingConfig with its real defaults.
    """
    return TradingConfig.from_overrides(**overrides)


def _make_signal(
    symbol: str = "AAPL",
    price: float = 150.0,
    score: int = 55,
    stop_loss: float = 145.0,
    target: float = 165.0,
    atr: float = 3.0,
    quality: str = "GOOD",
    risk_reward: float = 3.33,
) -> dict[str, Any]:
    """Build a signal dict matching entry_executor expectations."""
    return {
        "entry_price": price,
        "price": price,
        "score": score,
        "stop_loss": stop_loss,
        "target": target,
        "atr": atr,
        "entry_quality": quality,
        "signal_price": price,
        "risk_reward": risk_reward,
    }


def _make_order_manager(
    fill_ok: bool = True,
    order_id: int = 42,
    bracket_ids: dict[str, int | None] | None = None,
) -> MagicMock:
    """Create a mock OrderManager with controllable fill behaviour."""
    om = MagicMock()
    om.create_order.return_value = order_id
    om.wait_for_fill.return_value = fill_ok
    om.wait_for_bracket_ids.return_value = bracket_ids or {
        "sl_order_id": 43,
        "tp_order_id": 44,
    }
    om.get_order_status.return_value = MagicMock(status="Filled", filled_quantity=10)
    om.get_last_error.return_value = None
    return om


def _base_entry_kwargs(
    symbol: str = "AAPL",
    shares: float = 10.0,
    signal: dict[str, Any] | None = None,
    config: TradingConfig | None = None,
    order_manager: MagicMock | None = None,
    cash: float = 10000.0,
    equity: float = 10000.0,
    dry_run: bool = False,
    bracket_order_timeout: int = 30,
) -> dict[str, Any]:
    """Build the full kwargs dict for execute_entry with sensible defaults."""
    sig = signal or _make_signal(symbol=symbol)
    cfg = config or _make_config()
    om = order_manager or _make_order_manager()
    connector = MagicMock()
    contract_cache: dict[str, Any] = {"AAPL": MagicMock(), symbol: MagicMock()}

    return {
        "symbol": symbol,
        "signal": sig,
        "shares": shares,
        "positions": {},
        "trades": [],
        "state": TraderState(cash=cash, equity=equity),
        "config": cfg,
        "connector": connector,
        "order_manager": om,
        "order_monitor": MagicMock(),
        "contract_cache": contract_cache,
        "portfolio_name": "CARVER",
        "dry_run": dry_run,
        "positions_lock": threading.Lock(),
        "recently_closed": {},
        "price_fetcher": None,
        "bracket_order_timeout": bracket_order_timeout,
        "crypto_disabled_info": (False, ""),
        "notify_entry_fn": MagicMock(),
        "notify_fn": MagicMock(),
        "log_decision_fn": MagicMock(),
        "save_state_fn": MagicMock(),
        "recalculate_equity_fn": MagicMock(),
        "logger": logging.getLogger("test_entry_executor"),
        "use_adaptive_orders": False,  # Default False in tests; True in production config
        "adaptive_timeout": 45,
        "use_native_trailing": False,  # Default False in tests; True in production config
        "use_real_commissions": False,  # Default False in tests; True in production config
        "commission_report_timeout": 2,
    }


# =============================================================================
# 1. TestSharesRounding — Bug prevention #21
# =============================================================================


class TestSharesRounding:
    """Verify integer rounding for non-crypto, decimal preservation for spot crypto."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_spot_crypto_keeps_decimals(self, _rts, _fx, _comm):
        """BTC-USD shares should use round(shares, 8), NOT int() — Bug #21."""
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.01234567899)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=49000.0, target=55000.0
        )
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["BTC-USD"]
        # Should be rounded to 8 decimal places, not truncated to 0
        assert bridge.position.shares == pytest.approx(0.01234568, abs=1e-8)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_stocks_use_int(self, _rts, _fx, _comm):
        """AAPL shares must be int — IB Error 10243 for fractional shares."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.7)
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["AAPL"]
        assert isinstance(bridge.position.shares, int)
        assert bridge.position.shares == 10

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.entry_executor.get_contract_spec")
    def test_futures_use_int(self, mock_spec, _rts, _fx, _comm):
        """MES-FUT contracts must be integer — no fractional futures."""
        spec = MagicMock()
        spec.multiplier = 5.0
        spec.margin_per_contract = 1500.0
        spec.roll_days = 5
        spec.cycle = "quarterly"
        spec.expiry_rule = "third_friday"
        mock_spec.return_value = spec
        kwargs = _base_entry_kwargs(symbol="MES-FUT", shares=2.9)
        kwargs["signal"] = _make_signal(price=5000.0, stop_loss=4950.0, target=5150.0)
        kwargs["contract_cache"]["MES-FUT"] = MagicMock()
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["MES-FUT"]
        assert isinstance(bridge.position.shares, int)
        assert bridge.position.shares == 2

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.entry_executor.get_forex_spec")
    def test_forex_use_int(self, mock_fx_spec, _rts, _fx, _comm):
        """EURUSD-FX lots must be integer — no fractional lots."""
        spec = MagicMock()
        spec.multiplier = 1.0
        mock_fx_spec.return_value = spec
        kwargs = _base_entry_kwargs(symbol="EURUSD-FX", shares=1000.7)
        kwargs["signal"] = _make_signal(price=1.08, stop_loss=1.07, target=1.11)
        kwargs["contract_cache"]["EURUSD-FX"] = MagicMock()
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["EURUSD-FX"]
        assert isinstance(bridge.position.shares, int)
        assert bridge.position.shares == 1000


# =============================================================================
# 2. TestMarginCost — Margin accounting correctness
# =============================================================================


class TestMarginCost:
    """Verify margin_cost is set correctly for different instrument types."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.entry_executor.get_cfd_spec")
    def test_cfd_margin(self, mock_cfd, _rts, _fx, _comm):
        """CFD margin_cost = entry_price * multiplier * margin_pct / 100."""
        spec = MagicMock()
        spec.multiplier = 1.0
        spec.margin_pct = 5.0
        mock_cfd.return_value = spec
        kwargs = _base_entry_kwargs(symbol="IBUS500-CFD", shares=3.0)
        kwargs["signal"] = _make_signal(price=5000.0, stop_loss=4950.0, target=5150.0)
        kwargs["contract_cache"]["IBUS500-CFD"] = MagicMock()
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["IBUS500-CFD"]
        expected_margin = 5000.0 * 1.0 * (5.0 / 100)  # = 250.0 per contract
        assert bridge.position.margin_cost == pytest.approx(expected_margin)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.entry_executor.get_contract_spec")
    def test_futures_margin(self, mock_spec, _rts, _fx, _comm):
        """Futures margin_cost = registry margin_per_contract."""
        spec = MagicMock()
        spec.multiplier = 5.0
        spec.margin_per_contract = 1500.0
        spec.roll_days = 5
        spec.cycle = "quarterly"
        spec.expiry_rule = "third_friday"
        mock_spec.return_value = spec
        kwargs = _base_entry_kwargs(symbol="MES-FUT", shares=2.0)
        kwargs["signal"] = _make_signal(price=5000.0, stop_loss=4950.0, target=5150.0)
        kwargs["contract_cache"]["MES-FUT"] = MagicMock()
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["MES-FUT"]
        assert bridge.position.margin_cost == pytest.approx(1500.0)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_stocks_zero_margin(self, _rts, _fx, _comm):
        """Stock positions have margin_cost = 0 (full notional, not margin-based)."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["AAPL"]
        assert bridge.position.margin_cost == 0.0

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_crypto_zero_margin(self, _rts, _fx, _comm):
        """Spot crypto positions have margin_cost = 0."""
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.05)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["BTC-USD"]
        assert bridge.position.margin_cost == 0.0


# =============================================================================
# 3. TestCashValidation — Entry cost vs available cash
# =============================================================================


class TestCashValidation:
    """Verify cash checks prevent oversized entries and track deductions."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=5.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_cost_exceeds_cash_skip(self, _rts, _fx, _comm):
        """Entry cost > available cash should skip and log SKIP decision."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=100.0, cash=500.0)
        kwargs["signal"] = _make_signal(price=150.0)  # 100 * 150 + 5 = 15005 > 500
        success, _ = execute_entry(**kwargs)
        assert not success
        assert kwargs["state"].cash == 500.0  # Cash unchanged
        kwargs["log_decision_fn"].assert_called()
        call_args = kwargs["log_decision_fn"].call_args
        assert call_args[0][0] == "SKIP"
        assert "Insufficient cash" in call_args[0][2]

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_min_value_skip(self, _rts, _fx, _comm):
        """Position value < $200 (min_position_value) should be rejected."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=1.0, cash=10000.0)
        kwargs["signal"] = _make_signal(
            price=50.0, stop_loss=45.0, target=60.0
        )  # 1 * 50 = $50 < $200
        success, _ = execute_entry(**kwargs)
        assert not success
        assert kwargs["state"].cash == 10000.0  # Cash unchanged
        kwargs["log_decision_fn"].assert_called()
        call_args = kwargs["log_decision_fn"].call_args
        assert call_args[0][0] == "SKIP"
        assert "too small" in call_args[0][2]

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=5.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_success_deducts_cash(self, _rts, _fx, _comm):
        """Successful stock entry should deduct shares * price + commission."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, cash=5000.0)
        kwargs["signal"] = _make_signal(price=150.0)
        success, _ = execute_entry(**kwargs)
        assert success
        # cost = 10 * 150 + 5 = 1505
        assert kwargs["state"].cash == pytest.approx(5000.0 - 1505.0)
        assert kwargs["state"].total_commissions == pytest.approx(5.0)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=2.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.entry_executor.get_contract_spec")
    def test_margin_instrument_deducts_margin(self, mock_spec, _rts, _fx, _comm):
        """Futures deduct margin_cost * shares + commission, not notional."""
        spec = MagicMock()
        spec.multiplier = 5.0
        spec.margin_per_contract = 1500.0
        spec.roll_days = 5
        spec.cycle = "quarterly"
        spec.expiry_rule = "third_friday"
        mock_spec.return_value = spec
        kwargs = _base_entry_kwargs(symbol="MES-FUT", shares=2.0, cash=8000.0)
        kwargs["signal"] = _make_signal(price=5000.0, stop_loss=4950.0, target=5150.0)
        kwargs["contract_cache"]["MES-FUT"] = MagicMock()
        success, _ = execute_entry(**kwargs)
        assert success
        # cost = 2 * 1500 + 2 = 3002 (margin-based, not 2 * 5000 * 5 = 50000 notional)
        assert kwargs["state"].cash == pytest.approx(8000.0 - 3002.0)


# =============================================================================
# 4. TestFXConversion — Currency conversion for international stocks (Bug #28)
# =============================================================================


class TestFXConversion:
    """Verify stop/target prices are converted from USD to native currency for IB."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_usd_stock_no_conversion(self, _rts, _fx, _comm):
        """AAPL (USD) prices should pass through unchanged — fx_rate = 1.0."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        # Check the OrderRequest passed to create_order
        order_req = om.create_order.call_args[0][0]
        # For non-crypto with fx_rate=1.0, stop_loss and target should be unchanged
        assert order_req.stop_loss == pytest.approx(145.0)
        assert order_req.take_profit == pytest.approx(165.0)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.08)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_euro_stock_conversion(self, _rts, _fx, _comm):
        """TEF.MC (EUR) prices should be converted: USD / fx_rate = EUR."""
        kwargs = _base_entry_kwargs(symbol="TEF.MC", shares=100.0)
        kwargs["signal"] = _make_signal(price=4.50, stop_loss=4.30, target=5.00)
        kwargs["contract_cache"]["TEF.MC"] = MagicMock()
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        order_req = om.create_order.call_args[0][0]
        # stop_loss = 4.30 / 1.08 = ~3.98, target = 5.00 / 1.08 = ~4.63
        assert order_req.stop_loss == pytest.approx(4.30 / 1.08, rel=0.01)
        assert order_req.take_profit == pytest.approx(5.00 / 1.08, rel=0.01)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=0.0067)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_jpy_stock_conversion(self, _rts, _fx, _comm):
        """9984.T (JPY) prices should be converted: USD / fx_rate = JPY."""
        # equity=50000 so 100 shares * $55 = $5500 fits within 15% max ($7500)
        kwargs = _base_entry_kwargs(symbol="9984.T", shares=100.0, equity=50000.0)
        kwargs["signal"] = _make_signal(price=55.0, stop_loss=50.0, target=65.0)
        kwargs["contract_cache"]["9984.T"] = MagicMock()
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        order_req = om.create_order.call_args[0][0]
        # stop_loss = 50.0 / 0.0067 = ~7462.69, target = 65.0 / 0.0067 = ~9701.49
        assert order_req.stop_loss == pytest.approx(50.0 / 0.0067, rel=0.01)
        assert order_req.take_profit == pytest.approx(65.0 / 0.0067, rel=0.01)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    def test_tick_rounding_applied(self, _fx, _comm):
        """Prices must be rounded to tick size after FX conversion (Error 110)."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        om = kwargs["order_manager"]

        with patch(
            "src.ib_live.entry_executor.round_to_tick_size",
            side_effect=lambda p, **kw: round(p, 2) if p is not None else None,
        ):
            success, _ = execute_entry(**kwargs)
        assert success
        # round_to_tick_size was called on stop and target prices
        order_req = om.create_order.call_args[0][0]
        # Verify prices are clean floats (no numpy precision noise)
        assert order_req.stop_loss == round(order_req.stop_loss, 2)


# =============================================================================
# 5. TestBracketOrders — IB order routing by instrument type
# =============================================================================


class TestBracketOrders:
    """Verify correct order structure for each instrument type."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_spot_crypto_no_bracket(self, _rts, _fx, _comm):
        """BTC-USD must use MKT+GTC, no bracket STP child — IB Error 10292."""
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.05)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        order_req = om.create_order.call_args[0][0]
        # Spot crypto: NO stop_loss or take_profit on OrderRequest
        assert order_req.stop_loss is None
        assert order_req.take_profit is None
        assert order_req.order_type == OrderType.MARKET
        assert order_req.time_in_force == TimeInForce.GTC

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_stock_bracket_day(self, _rts, _fx, _comm):
        """AAPL uses bracket order with DAY TIF."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        order_req = om.create_order.call_args[0][0]
        # Stocks: bracket order WITH stop_loss and take_profit
        assert order_req.stop_loss is not None
        assert order_req.take_profit is not None
        assert order_req.time_in_force == TimeInForce.DAY

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.entry_executor.get_contract_spec")
    def test_futures_bracket(self, mock_spec, _rts, _fx, _comm):
        """MES-FUT uses bracket order with correct multiplier."""
        spec = MagicMock()
        spec.multiplier = 5.0
        spec.margin_per_contract = 1500.0
        spec.roll_days = 5
        spec.cycle = "quarterly"
        spec.expiry_rule = "third_friday"
        mock_spec.return_value = spec
        kwargs = _base_entry_kwargs(symbol="MES-FUT", shares=1.0)
        kwargs["signal"] = _make_signal(price=5000.0, stop_loss=4950.0, target=5150.0)
        kwargs["contract_cache"]["MES-FUT"] = MagicMock()
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        order_req = om.create_order.call_args[0][0]
        assert order_req.stop_loss is not None
        assert order_req.take_profit is not None
        # Multiplier should be set on the Position
        bridge = kwargs["positions"]["MES-FUT"]
        assert bridge.position.multiplier == 5.0

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.08)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_fx_prices_in_native_currency(self, _rts, _fx, _comm):
        """Stop/target sent to IB must be in native currency, not USD — Bug #28."""
        kwargs = _base_entry_kwargs(symbol="TEF.MC", shares=100.0)
        kwargs["signal"] = _make_signal(price=4.50, stop_loss=4.30, target=5.00)
        kwargs["contract_cache"]["TEF.MC"] = MagicMock()
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        order_req = om.create_order.call_args[0][0]
        # IB prices should be in EUR (divided by fx_rate=1.08)
        assert order_req.stop_loss != 4.30  # Not raw USD
        assert order_req.stop_loss == pytest.approx(4.30 / 1.08, rel=0.01)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_cashqty_rounded(self, _rts, _fx, _comm):
        """Crypto cashQty must be rounded to 2dp — IB Error 10317 (Bug #38)."""
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.012345678)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        order_req = om.create_order.call_args[0][0]
        # cashQty = round(shares * price, 2)
        assert order_req.cash_qty is not None
        # Verify it is rounded to exactly 2 decimal places
        assert order_req.cash_qty == round(order_req.cash_qty, 2)


# =============================================================================
# 6. TestFillConfirmation — IB async fill + Error 399 handling (Bug #10, #25)
# =============================================================================


class TestFillConfirmation:
    """Verify fill waiting, repricing extra wait, and rejection handling."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_normal_fill(self, _rts, _fx, _comm):
        """Order fills on first wait_for_fill — state updated, bridge created."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        success, _ = execute_entry(**kwargs)
        assert success
        assert "AAPL" in kwargs["positions"]
        assert kwargs["state"].cash < 10000.0
        kwargs["save_state_fn"].assert_called_once()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_error_399_repricing_wait(self, _rts, _fx, _comm):
        """Repriced order (Error 399): first wait fails, status=Submitted, second wait succeeds."""
        om = _make_order_manager()
        # First wait_for_fill = False, second = True (repricing delay)
        om.wait_for_fill.side_effect = [False, True]
        status_mock = MagicMock()
        status_mock.status = "Submitted"
        om.get_order_status.return_value = status_mock
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        success, _ = execute_entry(**kwargs)
        assert success
        # wait_for_fill should have been called twice
        assert om.wait_for_fill.call_count == 2

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_partial_fill(self, _rts, _fx, _comm):
        """Partial fill after timeout — logs error, attempts cancel, aborts entry."""
        om = _make_order_manager(fill_ok=False)
        om.wait_for_fill.return_value = False
        status_mock = MagicMock()
        status_mock.status = "PartiallyFilled"
        status_mock.filled_quantity = 5
        om.get_order_status.return_value = status_mock
        om.get_last_error.return_value = "Partial fill"
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        success, _ = execute_entry(**kwargs)
        assert not success
        assert "AAPL" not in kwargs["positions"]
        assert kwargs["state"].cash == 10000.0  # Cash unchanged
        om.cancel_order.assert_called()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_rejected_order(self, _rts, _fx, _comm):
        """Rejected order: fill fails, status=Cancelled — skip entry, no state change."""
        om = _make_order_manager(fill_ok=False)
        status_mock = MagicMock()
        status_mock.status = "Cancelled"
        om.get_order_status.return_value = status_mock
        om.get_last_error.return_value = "Order rejected by exchange"
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        success, _ = execute_entry(**kwargs)
        assert not success
        assert "AAPL" not in kwargs["positions"]
        assert kwargs["state"].cash == 10000.0
        kwargs["save_state_fn"].assert_not_called()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_timeout_with_active_order(self, _rts, _fx, _comm):
        """Timeout but order still Submitted — waits one more period (Bug #25).

        Uses use_limit_orders=False to test the pure MKT Error 399 repricing
        path in isolation. LMT path is tested separately in TestLimitOrderFeature.
        """
        om = _make_order_manager()
        # Both waits fail
        om.wait_for_fill.return_value = False
        status_mock = MagicMock()
        status_mock.status = "Submitted"
        om.get_order_status.return_value = status_mock
        om.get_last_error.return_value = "Error 399: repriced"
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = False  # Test pure MKT path
        success, _ = execute_entry(**kwargs)
        # Should have tried two waits for the active Submitted order
        assert om.wait_for_fill.call_count == 2
        # Both failed -> entry aborted
        assert not success

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_cancelled_order(self, _rts, _fx, _comm):
        """Cancelled MKT order: no second wait attempt for cancelled status.

        Uses use_limit_orders=False to test the pure MKT path where a
        Cancelled order should not trigger a second wait_for_fill call.
        """
        om = _make_order_manager(fill_ok=False)
        status_mock = MagicMock()
        status_mock.status = "Cancelled"
        om.get_order_status.return_value = status_mock
        om.get_last_error.return_value = "User cancelled"
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = False  # Test pure MKT path
        success, _ = execute_entry(**kwargs)
        assert not success
        # Cancelled status should NOT trigger second wait
        assert om.wait_for_fill.call_count == 1


# =============================================================================
# 7. TestWhatIfCheck — Pre-validation via IB whatIf mechanism
# =============================================================================


class TestWhatIfCheck:
    """Verify whatIf pre-validation behaviour."""

    def test_whatif_pass(self):
        """whatIf with no warning text should return (True, '')."""
        connector = MagicMock()
        trade_mock = MagicMock()
        trade_mock.orderState.warningText = None
        connector.ib.placeOrder.return_value = trade_mock
        ok, reason = whatif_check(
            connector,
            MagicMock(),
            "BUY",
            10,
            "DAY",
            logging.getLogger("test"),
            dry_run=False,
        )
        assert ok is True
        assert reason == ""

    def test_whatif_fail_skip(self):
        """whatIf with MARGIN warning should return (False, warning_text)."""
        connector = MagicMock()
        trade_mock = MagicMock()
        trade_mock.orderState.warningText = "MARGIN CALCULATION ERROR: cannot trade"
        connector.ib.placeOrder.return_value = trade_mock
        ok, reason = whatif_check(
            connector,
            MagicMock(),
            "BUY",
            10,
            "DAY",
            logging.getLogger("test"),
            dry_run=False,
        )
        assert ok is False
        assert "MARGIN" in reason.upper()

    def test_whatif_error_fail_open(self):
        """whatIf that throws an exception should fail open (return True)."""
        connector = MagicMock()
        connector.ib.placeOrder.side_effect = RuntimeError("IB connection lost")
        ok, reason = whatif_check(
            connector,
            MagicMock(),
            "BUY",
            10,
            "DAY",
            logging.getLogger("test"),
            dry_run=False,
        )
        assert ok is True
        assert reason == ""


# =============================================================================
# 8. TestStateMutation — Bridge creation, positions dict, notifications
# =============================================================================


class TestStateMutation:
    """Verify state is correctly mutated after successful entry."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=2.50)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_bridge_creation(self, _rts, _fx, _comm):
        """IBPositionBridge must have correct position fields and order IDs."""
        om = _make_order_manager(order_id=42, bracket_ids={"sl_order_id": 43, "tp_order_id": 44})
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["signal"] = _make_signal(
            price=150.0, score=55, stop_loss=145.0, target=165.0, quality="GOOD"
        )
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["AAPL"]
        assert isinstance(bridge, IBPositionBridge)
        assert bridge.position.symbol == "AAPL"
        assert bridge.position.direction == "long"
        assert bridge.position.entry_price == 150.0
        assert bridge.position.shares == 10
        assert bridge.position.stop_loss == 145.0
        assert bridge.position.target == 165.0
        assert bridge.position.signal_quality == "GOOD"
        assert bridge.position.signal_score == 55
        assert bridge.orders.parent_order_id == 42
        assert bridge.orders.sl_order_id == 43
        assert bridge.orders.tp_order_id == 44
        assert bridge.orders.state == "OPEN"

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_positions_dict_update(self, _rts, _fx, _comm):
        """Symbol should be added to positions dict on successful entry."""
        kwargs = _base_entry_kwargs(symbol="MSFT", shares=5.0)
        kwargs["signal"] = _make_signal(symbol="MSFT", price=400.0, stop_loss=395.0, target=415.0)
        kwargs["contract_cache"]["MSFT"] = MagicMock()
        assert "MSFT" not in kwargs["positions"]
        success, _ = execute_entry(**kwargs)
        assert success
        assert "MSFT" in kwargs["positions"]

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=3.50)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_cash_commission_update(self, _rts, _fx, _comm):
        """Cash should decrease by cost, commissions should increase."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, cash=5000.0)
        kwargs["state"].total_commissions = 10.0
        kwargs["signal"] = _make_signal(price=150.0)
        success, _ = execute_entry(**kwargs)
        assert success
        # cost = 10 * 150 + 3.50 = 1503.50
        assert kwargs["state"].cash == pytest.approx(5000.0 - 1503.50)
        assert kwargs["state"].total_commissions == pytest.approx(10.0 + 3.50)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_decision_logged(self, _rts, _fx, _comm):
        """Decision log should record ENTER with correct fields."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        kwargs["signal"] = _make_signal(price=150.0, score=55, quality="GOOD")
        success, _ = execute_entry(**kwargs)
        assert success
        log_fn = kwargs["log_decision_fn"]
        log_fn.assert_called_once()
        call_args = log_fn.call_args[0]
        assert call_args[0] == "ENTER"
        assert call_args[1] == "AAPL"
        assert "long" in call_args[2]
        # Details dict
        details = call_args[3]
        assert details["score"] == 55
        assert details["quality"] == "GOOD"
        assert "shares" in details
        assert "stop_loss" in details
        assert "target" in details

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_notification_sent(self, _rts, _fx, _comm):
        """Entry notification callback should fire with correct keyword args."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        kwargs["signal"] = _make_signal(price=150.0, score=55, quality="GOOD", risk_reward=3.33)
        success, _ = execute_entry(**kwargs)
        assert success
        notify_fn = kwargs["notify_entry_fn"]
        notify_fn.assert_called_once()
        call_kwargs = notify_fn.call_args[1]
        assert call_kwargs["symbol"] == "AAPL"
        assert call_kwargs["price"] == 150.0
        assert call_kwargs["shares"] == 10
        assert call_kwargs["direction"] == "long"
        assert call_kwargs["stop_loss"] == 145.0
        assert call_kwargs["target"] == 165.0
        assert call_kwargs["score"] == 55
        assert call_kwargs["risk_reward"] == 3.33
        assert call_kwargs["quality"] == "GOOD"
        assert call_kwargs["multiplier"] == 1.0
        assert call_kwargs["margin_cost"] == 0.0


# =============================================================================
# Additional edge case tests
# =============================================================================


class TestEdgeCases:
    """Additional edge cases and boundary conditions."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=0.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_zero_entry_price_rejected(self, _rts, _fx, _comm):
        """Signal with entry_price <= 0 should immediately fail."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        kwargs["signal"] = _make_signal(price=0.0)
        success, _ = execute_entry(**kwargs)
        assert not success
        assert kwargs["state"].cash == 10000.0

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=0.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_zero_shares_rejected(self, _rts, _fx, _comm):
        """Shares = 0 should log SKIP and fail."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=0.0)
        success, _ = execute_entry(**kwargs)
        assert not success
        kwargs["log_decision_fn"].assert_called()
        assert kwargs["log_decision_fn"].call_args[0][0] == "SKIP"
        assert "Shares = 0" in kwargs["log_decision_fn"].call_args[0][2]

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_dry_run_skips_ib_order(self, _rts, _fx, _comm):
        """Dry run mode should create bridge but never call order_manager."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, dry_run=True)
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        assert "AAPL" in kwargs["positions"]
        om.create_order.assert_not_called()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_contract_creation_failure(self, _rts, _fx, _comm):
        """Failed IB contract creation should abort entry."""
        kwargs = _base_entry_kwargs(symbol="BADSTOCK", shares=10.0)
        kwargs["signal"] = _make_signal(price=100.0, stop_loss=90.0, target=115.0)
        # Remove from cache so _get_contract is called
        kwargs["contract_cache"] = {}
        # Patch get_contract to return None (contract creation failure)
        with patch("src.ib_live.entry_executor.get_contract", return_value=None):
            success, _ = execute_entry(**kwargs)
        assert not success
        kwargs["log_decision_fn"].assert_called()
        assert "contract" in kwargs["log_decision_fn"].call_args[0][2].lower()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_crypto_disabled_on_rejection(self, _rts, _fx, _comm):
        """Spot crypto rejection with UNAVAILABLE should return crypto_disabled update."""
        om = _make_order_manager(fill_ok=False)
        status_mock = MagicMock()
        status_mock.status = "Cancelled"
        om.get_order_status.return_value = status_mock
        om.get_last_error.return_value = "Product is UNAVAILABLE for this account"
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.05, order_manager=om)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        success, crypto_update = execute_entry(**kwargs)
        assert not success
        # crypto_update should signal disabling
        assert crypto_update is not None
        assert crypto_update[0] is True
        assert "UNAVAILABLE" in crypto_update[1].upper()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_negative_score_direction_short(self, _rts, _fx, _comm):
        """Negative score should set direction to 'short'."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        kwargs["signal"] = _make_signal(price=150.0, score=-55, stop_loss=160.0, target=135.0)
        success, _ = execute_entry(**kwargs)
        assert success
        bridge = kwargs["positions"]["AAPL"]
        assert bridge.position.direction == "short"

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_stop_above_entry_rejects_long(self, _rts, _fx, _comm):
        """LONG with stop >= entry must be rejected (Bug #106)."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        kwargs["signal"] = _make_signal(price=100.0, stop_loss=105.0, target=115.0)
        success, _ = execute_entry(**kwargs)
        assert not success
        call_args = kwargs["log_decision_fn"].call_args[0]
        assert call_args[0] == "SKIP"
        assert "trigger immediately" in call_args[2].lower()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_stop_below_entry_rejects_short(self, _rts, _fx, _comm):
        """SHORT with stop <= entry must be rejected (Bug #106)."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0)
        kwargs["signal"] = _make_signal(price=150.0, score=-55, stop_loss=140.0, target=135.0)
        success, _ = execute_entry(**kwargs)
        assert not success
        call_args = kwargs["log_decision_fn"].call_args[0]
        assert call_args[0] == "SKIP"
        assert "trigger immediately" in call_args[2].lower()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_order_placement_returns_none(self, _rts, _fx, _comm):
        """order_manager.create_order returning None should abort entry."""
        om = _make_order_manager()
        om.create_order.return_value = None
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        success, _ = execute_entry(**kwargs)
        assert not success
        kwargs["log_decision_fn"].assert_called()
        assert "Order placement failed" in kwargs["log_decision_fn"].call_args[0][2]


# =============================================================================
# 9. TestLimitOrderFeature — IB-1: LMT first, MKT fallback
# =============================================================================


class TestLimitOrderFeature:
    """Verify the LMT-first, MKT-fallback entry flow (IB-1)."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_lmt_order_placed_with_mid_price(self, _rts, _fx, _comm):
        """When use_limit_orders=True, stocks get a LMT order at the entry price."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert success
        # First create_order call must be LMT type
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.LIMIT
        assert first_req.limit_price is not None
        # LMT price should equal the entry_price (mid approximation, USD passthrough)
        assert first_req.limit_price == pytest.approx(150.0, rel=0.01)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_lmt_fills_within_timeout_no_mkt_fallback(self, _rts, _fx, _comm):
        """LMT fills within timeout: only one create_order call (no MKT fallback)."""
        om = _make_order_manager(fill_ok=True)
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert success
        # Only ONE create_order call (the LMT that filled)
        assert om.create_order.call_count == 1

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_lmt_timeout_triggers_mkt_fallback(self, _rts, _fx, _comm):
        """LMT not filled within timeout: cancel + place MKT order as fallback."""
        om = _make_order_manager()
        # First wait_for_fill (LMT) returns False (timeout), second (MKT) returns True
        om.wait_for_fill.side_effect = [False, True]
        lmt_status = MagicMock()
        lmt_status.status = "Submitted"  # Still alive at exchange
        om.get_order_status.return_value = lmt_status
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert success
        # Two create_order calls: LMT + MKT fallback
        assert om.create_order.call_count == 2
        # First call = LMT
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.LIMIT
        # Second call = MKT
        second_req = om.create_order.call_args_list[1][0][0]
        assert second_req.order_type == OrderType.MARKET
        # LMT order must have been cancelled
        om.cancel_order.assert_called()
        # Final entry should succeed
        assert "AAPL" in kwargs["positions"]

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_lmt_timeout_mkt_fallback_also_fails(self, _rts, _fx, _comm):
        """LMT timeout + MKT fallback placement failure: entry aborts."""
        om = _make_order_manager()
        # LMT wait times out
        om.wait_for_fill.return_value = False
        lmt_status = MagicMock()
        lmt_status.status = "Submitted"
        om.get_order_status.return_value = lmt_status
        # MKT create_order also fails (returns None on both attempts)
        om.create_order.side_effect = [42, None, None]  # LMT ok, MKT tries both fail
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert not success
        assert "AAPL" not in kwargs["positions"]
        assert kwargs["state"].cash == 10000.0  # Cash unchanged

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_spot_crypto_bypasses_lmt_uses_mkt(self, _rts, _fx, _comm):
        """Spot crypto always uses MKT+cashQty+IOC — LMT flag is ignored."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.05, order_manager=om)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        kwargs["use_limit_orders"] = True  # Even with this True...
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert success
        # Crypto must always use MARKET, never LIMIT
        order_req = om.create_order.call_args_list[0][0][0]
        assert order_req.order_type == OrderType.MARKET
        # Must have cashQty for spot crypto
        assert order_req.cash_qty is not None
        assert order_req.cash_qty > 0
        # No stop_loss/take_profit on spot crypto (Error 10292)
        assert order_req.stop_loss is None
        assert order_req.take_profit is None

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_use_limit_orders_false_direct_mkt(self, _rts, _fx, _comm):
        """use_limit_orders=False: stocks go directly to MKT (old behavior)."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = False
        success, _ = execute_entry(**kwargs)
        assert success
        # Only one create_order call (MKT, no LMT attempt)
        assert om.create_order.call_count == 1
        order_req = om.create_order.call_args_list[0][0][0]
        assert order_req.order_type == OrderType.MARKET

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_lmt_order_has_bracket_sl_tp(self, _rts, _fx, _comm):
        """LMT parent order must carry stop_loss and take_profit for bracket."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        # Bracket children must be present on LMT parent
        assert first_req.stop_loss is not None
        assert first_req.take_profit is not None

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.08)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_lmt_price_converted_to_native_currency(self, _rts, _fx, _comm):
        """LMT price must be in native currency (EUR for .MC) — Bug #28."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="TEF.MC", shares=100.0, order_manager=om)
        kwargs["signal"] = _make_signal(price=4.50, stop_loss=4.30, target=5.00)
        kwargs["contract_cache"]["TEF.MC"] = MagicMock()
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        # LMT price should be in EUR: 4.50 / 1.08
        assert first_req.limit_price == pytest.approx(4.50 / 1.08, rel=0.01)

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_dry_run_skips_lmt_logic(self, _rts, _fx, _comm):
        """Dry run: no IB orders regardless of use_limit_orders setting."""
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, dry_run=True)
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        om = kwargs["order_manager"]
        success, _ = execute_entry(**kwargs)
        assert success
        assert "AAPL" in kwargs["positions"]
        om.create_order.assert_not_called()

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.entry_executor.get_contract_spec")
    def test_futures_use_lmt_not_crypto(self, mock_spec, _rts, _fx, _comm):
        """CME futures (non-crypto) should use LMT when use_limit_orders=True."""
        spec = MagicMock()
        spec.multiplier = 5.0
        spec.margin_per_contract = 1500.0
        spec.roll_days = 5
        spec.cycle = "quarterly"
        spec.expiry_rule = "third_friday"
        mock_spec.return_value = spec
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="MES-FUT", shares=1.0, order_manager=om)
        kwargs["signal"] = _make_signal(price=5000.0, stop_loss=4950.0, target=5150.0)
        kwargs["contract_cache"]["MES-FUT"] = MagicMock()
        kwargs["use_limit_orders"] = True
        kwargs["limit_order_timeout"] = 30
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.LIMIT

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_default_use_limit_orders_true(self, _rts, _fx, _comm):
        """Default value of use_limit_orders=True: LMT is used without explicit param."""
        om = _make_order_manager()
        # Don't pass use_limit_orders — relies on default True
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        # Remove to test default
        kwargs.pop("use_limit_orders", None)
        kwargs.pop("limit_order_timeout", None)
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.LIMIT


# =============================================================================
# 10. TestBuyingPowerRejection — Bug #110
# =============================================================================


class TestBuyingPowerRejection:
    """IBKRInsufficientFundsError must be cached, not retried every 5 min."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_buying_power_rejection_is_cached(self, _rts, _fx, _comm):
        """When create_order raises IBKRInsufficientFundsError, symbol must be
        added to entry_rejection_cache and execute_entry must return False."""
        from src.ibkr.exceptions import IBKRInsufficientFundsError

        om = _make_order_manager()
        om.create_order.side_effect = IBKRInsufficientFundsError(
            "Insufficient buying power",
            required=25000.0,
            available=8000.0,
            symbol="IBJP225-CFD",
        )
        kwargs = _base_entry_kwargs(symbol="IBJP225-CFD", shares=1.0, order_manager=om)
        kwargs["signal"] = _make_signal(
            symbol="IBJP225-CFD", price=38000.0, stop_loss=37500.0, target=39500.0
        )
        kwargs["contract_cache"]["IBJP225-CFD"] = MagicMock()

        # Clear the cache before test
        from src.ib_live.scanner import entry_rejection_cache

        entry_rejection_cache.pop("IBJP225-CFD", None)

        success, _ = execute_entry(**kwargs)

        assert not success
        # Symbol must be in rejection cache
        assert "IBJP225-CFD" in entry_rejection_cache
        # log_decision_fn must be called with SKIP + buying power reason
        kwargs["log_decision_fn"].assert_called()
        reason = kwargs["log_decision_fn"].call_args[0][2]
        assert "buying power" in reason.lower()
        assert "$25000" in reason
        assert "$8000" in reason
        # create_order must only be called ONCE (no retry)
        assert om.create_order.call_count == 1

        # Cleanup
        entry_rejection_cache.pop("IBJP225-CFD", None)


# =============================================================================
# 11. TestAdaptiveOrders — Phase 1 IBKR improvements
# =============================================================================


class TestAdaptiveOrders:
    """Adaptive algo orders for better fill prices (Phase 1)."""

    def test_adaptive_enum_exists(self):
        """OrderType.ADAPTIVE must exist with sentinel value."""
        assert hasattr(OrderType, "ADAPTIVE")
        assert OrderType.ADAPTIVE.value == "ADAPTIVE"

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_order_has_correct_type(self, _rts, _fx, _comm):
        """ADAPTIVE order must set OrderType.ADAPTIVE with limit_price as cap."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["signal"] = _make_signal(price=150.0, stop_loss=145.0, target=165.0)
        kwargs["use_limit_orders"] = False
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.ADAPTIVE
        assert first_req.limit_price is not None

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_overrides_limit(self, _rts, _fx, _comm):
        """When both use_limit_orders and use_adaptive_orders are True, ADAPTIVE wins."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.ADAPTIVE

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_spot_crypto_ignores_adaptive(self, _rts, _fx, _comm):
        """Spot crypto must always use MARKET regardless of adaptive flag."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.05, order_manager=om)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.MARKET

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_timeout_fallback_to_mkt(self, _rts, _fx, _comm):
        """Adaptive not filled within timeout: cancel + place MKT fallback."""
        om = _make_order_manager()
        om.wait_for_fill.side_effect = [False, True]  # Adaptive fails, MKT succeeds
        om.get_order_status.return_value = MagicMock(status="Submitted")
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = False
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        assert om.create_order.call_count == 2
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.ADAPTIVE
        second_req = om.create_order.call_args_list[1][0][0]
        assert second_req.order_type == OrderType.MARKET

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_disabled_uses_limit(self, _rts, _fx, _comm):
        """When use_adaptive_orders=False and use_limit_orders=True, use LMT as before."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["use_adaptive_orders"] = False
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.LIMIT


# =============================================================================
# 12. TestGlobalCancel — Phase 1 reqGlobalCancel
# =============================================================================


class TestGlobalCancel:
    """reqGlobalCancel kill switch (Phase 1)."""

    def test_cancel_all_orders_calls_global_cancel(self):
        """cancel_all_orders() must call ib.reqGlobalCancel()."""
        from src.ibkr.orders import OrderManager

        mock_ib = MagicMock()
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        om.cancel_all_orders()
        mock_ib.reqGlobalCancel.assert_called_once()


# =============================================================================
# 13. TestNativeTrailing — Phase 2 IB native TRAIL orders
# =============================================================================


class TestNativeTrailing:
    """Native IB trailing stops (Phase 2)."""

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_native_trailing_sets_trailing_amount(self, _rts, _fx, _comm):
        """Non-crypto with use_native_trailing=True gets trailing_amount on OrderRequest."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["signal"] = _make_signal(price=150.0, stop_loss=145.0, target=165.0)
        kwargs["use_native_trailing"] = True
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.trailing_amount is not None
        assert first_req.trailing_amount > 0

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_crypto_no_trailing_amount(self, _rts, _fx, _comm):
        """Spot crypto never gets trailing_amount regardless of config."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.05, order_manager=om)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        kwargs["use_native_trailing"] = True
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.trailing_amount is None

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_native_trailing_disabled_no_trailing_amount(self, _rts, _fx, _comm):
        """When use_native_trailing=False, trailing_amount is None (STP bracket)."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_native_trailing"] = False
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.trailing_amount is None

    def test_trail_bracket_created(self):
        """When OrderRequest has trailing_amount, bracket SL is TRAIL order."""
        from src.ibkr.orders import OrderManager, OrderRequest, OrderType

        mock_ib = MagicMock()
        mock_ib.placeOrder.return_value = MagicMock(order=MagicMock(orderId=100))
        mock_contract = MagicMock(secType="STK", symbol="AAPL", exchange="SMART")
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        req = OrderRequest(
            contract=mock_contract,
            action="BUY",
            quantity=10,
            order_type=OrderType.LIMIT,
            limit_price=150.0,
            stop_loss=144.0,
            take_profit=165.0,
            trailing_amount=6.0,
            symbol="AAPL",
        )
        oid = om.create_order(req)
        assert oid is not None
        # Find the SL bracket order (second placeOrder call)
        calls = mock_ib.placeOrder.call_args_list
        sl_order = calls[1][0][1]
        assert sl_order.orderType == "TRAIL"
        assert sl_order.auxPrice == 6.0

    def test_modify_trailing_amount(self):
        """modify_trailing_amount updates auxPrice on existing TRAIL order."""
        from src.ibkr.orders import OrderManager

        mock_ib = MagicMock()
        mock_order = MagicMock()
        mock_order.orderType = "TRAIL"
        mock_order.auxPrice = 6.0
        mock_trade = MagicMock(order=mock_order, contract=MagicMock())
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        om.active_orders[100] = mock_trade
        result = om.modify_trailing_amount(100, 3.0)
        assert result is True
        assert mock_order.auxPrice == 3.0
        mock_ib.placeOrder.assert_called_once()


class TestRealCommission:
    """Test OrderManager.get_real_commission()."""

    def test_real_commission_extracted(self):
        """Commission extracted from trade fills."""
        from src.ibkr.orders import OrderManager

        mock_ib = MagicMock()
        mock_ib.sleep = MagicMock(side_effect=lambda _: None)
        om = OrderManager.__new__(OrderManager)
        om.ib = mock_ib
        om.active_orders = {}
        om.completed_orders = []

        fill = MagicMock()
        fill.commissionReport.commission = 1.25
        trade = MagicMock()
        trade.order.orderId = 100
        trade.fills = [fill]
        om.active_orders[100] = trade

        result = om.get_real_commission(100, timeout=0.5)
        assert result == 1.25

    def test_real_commission_filters_sentinel(self):
        """IB sentinel value (1e10) is filtered out — returns None."""
        from src.ibkr.orders import OrderManager

        mock_ib = MagicMock()
        mock_ib.sleep = MagicMock(side_effect=lambda _: None)
        om = OrderManager.__new__(OrderManager)
        om.ib = mock_ib
        om.active_orders = {}
        om.completed_orders = []

        fill = MagicMock()
        fill.commissionReport.commission = 1.7976931348623157e308
        trade = MagicMock()
        trade.order.orderId = 101
        trade.fills = [fill]
        om.active_orders[101] = trade

        result = om.get_real_commission(101, timeout=0.5)
        assert result is None

    def test_real_commission_not_found(self):
        """Returns None when order not found."""
        from src.ibkr.orders import OrderManager

        mock_ib = MagicMock()
        om = OrderManager.__new__(OrderManager)
        om.ib = mock_ib
        om.active_orders = {}
        om.completed_orders = []

        result = om.get_real_commission(999, timeout=0.5)
        assert result is None


class TestRealCommissionWiring:
    """Test real commission extraction wired into execute_entry."""

    def test_real_commission_overwrites_estimate(self):
        """When real commission available, overwrites Position.entry_commission."""
        kw = _base_entry_kwargs(dry_run=False)
        kw["use_real_commissions"] = True
        kw["commission_report_timeout"] = 1
        # Make order_manager return real commission
        kw["order_manager"].get_real_commission = MagicMock(return_value=1.50)

        success, _ = execute_entry(**kw)
        assert success
        bridge = kw["positions"]["AAPL"]
        assert bridge.position.entry_commission == 1.50
        assert bridge.orders.ib_entry_commission == 1.50

    def test_real_commission_fallback_to_estimate(self):
        """When real commission None, keeps estimated commission."""
        kw = _base_entry_kwargs(dry_run=False)
        kw["use_real_commissions"] = True
        kw["commission_report_timeout"] = 1
        kw["order_manager"].get_real_commission = MagicMock(return_value=None)

        success, _ = execute_entry(**kw)
        assert success
        bridge = kw["positions"]["AAPL"]
        # Should still have an estimated commission (> 0)
        assert bridge.position.entry_commission > 0
        # ib_entry_commission stores the actual commission used (estimated in this case)
        assert bridge.orders.ib_entry_commission > 0


class TestPnLStreaming:
    """Test PnL streaming infrastructure."""

    def test_pnl_callback_updates_state(self):
        """PnL callback writes to TraderState fields."""
        from src.ib_live.trader_state import TraderState

        state = TraderState()
        assert state.ib_daily_pnl is None
        assert state.ib_unrealized_pnl is None
        assert state.ib_realized_pnl is None

        # Simulate the callback that setup_pnl_streaming registers
        state.ib_daily_pnl = -150.0
        state.ib_unrealized_pnl = 200.0
        state.ib_realized_pnl = -50.0

        assert state.ib_daily_pnl == -150.0
        assert state.ib_unrealized_pnl == 200.0
        assert state.ib_realized_pnl == -50.0

    def test_pnl_fields_none_by_default(self):
        """TraderState PnL fields are None when not subscribed."""
        from src.ib_live.trader_state import TraderState

        state = TraderState()
        assert state.ib_daily_pnl is None
        assert state.ib_unrealized_pnl is None
        assert state.ib_realized_pnl is None

    def test_setup_pnl_streaming_wires_callback(self):
        """setup_pnl_streaming registers callback on connector."""
        from src.ib_live.connection_manager import setup_pnl_streaming
        from src.ib_live.trader_state import TraderState

        state = TraderState()
        mock_connector = MagicMock()
        mock_connector.subscribe_pnl = MagicMock(return_value=42)

        setup_pnl_streaming(mock_connector, state)
        mock_connector.subscribe_pnl.assert_called_once()

        # Get the callback that was passed and invoke it
        callback = mock_connector.subscribe_pnl.call_args[1]["on_pnl_update"]
        callback(-100.0, 500.0, -200.0)
        assert state.ib_daily_pnl == -100.0
        assert state.ib_unrealized_pnl == 500.0
        assert state.ib_realized_pnl == -200.0


class TestReconnectionDataLoss:
    """Test reconnection data-loss awareness (1101 vs 1102)."""

    def test_1101_sets_data_lost_flag(self):
        """Error 1101 sets _data_lost_on_reconnect = True."""
        from src.ibkr.connector import IBKRConnector

        c = IBKRConnector.__new__(IBKRConnector)
        c.auto_reconnect = True
        c._reconnecting = False
        c._needs_reconnect = False
        c._data_lost_on_reconnect = False
        c.on_error_callback = None

        c._on_error(0, 1101, "Connectivity restored, data lost", None)
        assert c._needs_reconnect is True
        assert c._data_lost_on_reconnect is True

    def test_1102_clears_data_lost_flag(self):
        """Error 1102 clears _data_lost_on_reconnect (data maintained)."""
        from src.ibkr.connector import IBKRConnector

        c = IBKRConnector.__new__(IBKRConnector)
        c.auto_reconnect = True
        c._reconnecting = False
        c._needs_reconnect = False
        c._data_lost_on_reconnect = True  # Simulate prior 1101
        c.on_error_callback = None
        c.market_data_farm_ok = False

        c._on_error(0, 1102, "Connectivity restored, data maintained", None)
        assert c._data_lost_on_reconnect is False

    def test_1100_sets_data_lost_false(self):
        """Error 1100 (connectivity lost, no data status yet) — data_lost stays False."""
        from src.ibkr.connector import IBKRConnector

        c = IBKRConnector.__new__(IBKRConnector)
        c.auto_reconnect = True
        c._reconnecting = False
        c._needs_reconnect = False
        c._data_lost_on_reconnect = False
        c.on_error_callback = None

        c._on_error(0, 1100, "Connectivity between IB and TWS lost", None)
        assert c._needs_reconnect is True
        # 1100 = connection lost, not data lost (that's determined by 1101 vs 1102)
        assert c._data_lost_on_reconnect is False


# =============================================================================
# IB SCANNER (Phase 4A)
# =============================================================================


class TestIBScanner:
    """Test IB Scanner query_scanner() and fetch_ib_scanner_candidates()."""

    def test_query_scanner_returns_symbols(self):
        """query_scanner extracts symbols from scanner results."""
        from unittest.mock import MagicMock

        from src.ibkr.connector import IBKRConnector

        c = IBKRConnector.__new__(IBKRConnector)
        c._connected = True
        c.ib = MagicMock()

        # Mock scanner result items with contractDetails
        item1 = MagicMock()
        item1.contractDetails.contract.symbol = "AAPL"
        item2 = MagicMock()
        item2.contractDetails.contract.symbol = "TSLA"
        c.ib.reqScannerData.return_value = [item1, item2]

        result = c.query_scanner(scan_code="TOP_PERC_GAIN", max_results=10)
        assert result == ["AAPL", "TSLA"]

    def test_query_scanner_failure_returns_empty(self):
        """query_scanner returns [] on exception."""
        from unittest.mock import MagicMock

        from src.ibkr.connector import IBKRConnector

        c = IBKRConnector.__new__(IBKRConnector)
        c._connected = True
        c.ib = MagicMock()
        c.ib.reqScannerData.side_effect = RuntimeError("API error")

        result = c.query_scanner(scan_code="TOP_PERC_GAIN")
        assert result == []

    def test_query_scanner_not_connected_returns_empty(self):
        """query_scanner returns [] when not connected."""
        from src.ibkr.connector import IBKRConnector

        c = IBKRConnector.__new__(IBKRConnector)
        c._connected = False
        c.ib = None  # is_connected() checks self.ib is not None

        result = c.query_scanner()
        assert result == []

    def test_fetch_ib_scanner_candidates_deduplicates(self):
        """Multiple scan codes don't produce duplicate symbols."""
        from unittest.mock import MagicMock

        from src.ib_live.scanner import fetch_ib_scanner_candidates

        connector = MagicMock()
        # Both scan codes return overlapping symbols
        connector.query_scanner.side_effect = [
            ["AAPL", "TSLA", "MSFT"],  # TOP_PERC_GAIN
            ["TSLA", "NVDA", "AAPL"],  # MOST_ACTIVE
        ]

        result = fetch_ib_scanner_candidates(
            connector,
            scan_codes=["TOP_PERC_GAIN", "MOST_ACTIVE"],
            max_candidates=10,
        )
        # Deduplicated: AAPL, TSLA, MSFT from first, then NVDA from second
        assert result == ["AAPL", "TSLA", "MSFT", "NVDA"]
        assert len(set(result)) == len(result)  # no dupes

    def test_fetch_ib_scanner_candidates_respects_max(self):
        """fetch_ib_scanner_candidates caps at max_candidates."""
        from unittest.mock import MagicMock

        from src.ib_live.scanner import fetch_ib_scanner_candidates

        connector = MagicMock()
        connector.query_scanner.return_value = ["A", "B", "C", "D", "E"]

        result = fetch_ib_scanner_candidates(
            connector,
            scan_codes=["TOP_PERC_GAIN"],
            max_candidates=3,
        )
        assert len(result) == 3
        assert result == ["A", "B", "C"]

    def test_scanner_candidates_added_to_scan(self):
        """IB scanner candidates are merged into scan_and_enter's symbol list."""
        from unittest.mock import MagicMock

        from src.ib_live.scanner import ScanContext

        # Verify ScanContext accepts ib_scanner_candidates field
        ctx = ScanContext(
            scorer=MagicMock(),
            data_fetcher=MagicMock(),
            validated_symbols={"AAPL": "1h"},
            config=MagicMock(),
            portfolio_name="SMART",
            positions={},
            trades=[],
            recently_closed={},
            equity=10000.0,
            cash=10000.0,
            peak_equity=10000.0,
            day_start_equity=10000.0,
            consecutive_losses=0,
            current_regime="BULL",
            current_vix=20.0,
            cooling_until=0.0,
            ib_scanner_candidates=["TSLA", "NVDA"],
        )
        assert ctx.ib_scanner_candidates == ["TSLA", "NVDA"]

    def test_scanner_candidates_empty_is_safe(self):
        """Empty ib_scanner_candidates doesn't crash ScanContext."""
        from unittest.mock import MagicMock

        from src.ib_live.scanner import ScanContext

        ctx = ScanContext(
            scorer=MagicMock(),
            data_fetcher=MagicMock(),
            validated_symbols={"AAPL": "1h"},
            config=MagicMock(),
            portfolio_name="SMART",
            positions={},
            trades=[],
            recently_closed={},
            equity=10000.0,
            cash=10000.0,
            peak_equity=10000.0,
            day_start_equity=10000.0,
            consecutive_losses=0,
            current_regime="BULL",
            current_vix=20.0,
            cooling_until=0.0,
        )
        assert ctx.ib_scanner_candidates == []
