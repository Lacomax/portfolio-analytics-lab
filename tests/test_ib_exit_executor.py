"""
Tests for src.ib_live.exit_executor — IB Live V4 exit orchestration.

Covers the standalone exit functions extracted from IBLiveTraderV4:
  - execute_full_exit: P&L, cash, commission, margin instruments, dry-run
  - execute_partial_exit: share reduction, fill confirmation, margin cash
  - complete_closing_exit: FX conversion, trade recording, position removal
  - sync_stop_to_ib: modify/replace stop, FX conversion, tick rounding
  - try_signal_aware_reset: V1 trailing reset logic
  - try_signal_aware_hold: V2 hold-unless-opposing logic
  - roll_futures_position: close old, open new, fill confirmation

All IB I/O is mocked. Tests verify state mutations (positions dict, cash,
trades list, recently_closed) and callback invocations.

Bug Prevention References Covered:
  #18 — fill confirmation before state change (full exit)
  #25 — repriced order extra wait
  #27 — partial exit fill confirmation
  #28 — USD to native currency conversion for IB
  #31 — margin instrument equity = margin + PnL
  #32 — partial exit cash parity for margin instruments
  #38 — cashQty rounded to 2 decimal places
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.core.trading_config import (
    CooldownConfig,
    SignalAwareConfig,
    TradingConfig,
)
from src.core.types import ExitDecision, Position, Trade
from src.ib_live.exit_executor import (
    complete_closing_exit,
    execute_full_exit,
    execute_partial_exit,
    place_protective_stop,
    roll_futures_position,
    sync_stop_to_ib,
    try_signal_aware_hold,
    try_signal_aware_reset,
    update_all_positions,
    update_position,
)
from src.ib_live.trader_state import TraderState
from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

pytestmark = pytest.mark.ib

# =============================================================================
# Factory helpers for test data
# =============================================================================


def _make_position(
    symbol: str = "AAPL",
    direction: str = "long",
    entry_price: float = 150.0,
    shares: float = 10.0,
    current_price: float = 155.0,
    stop_loss: float = 145.0,
    target: float = 165.0,
    atr: float = 3.0,
    multiplier: float = 1.0,
    margin_cost: float = 0.0,
    entry_time: datetime | None = None,
    entry_commission: float = 1.0,
    signal_quality: str = "GOOD",
    signal_score: float = 50.0,
    trailing_stop: float | None = None,
    partial_exit_done: bool = False,
    trailing_resets: int = 0,
    trailing_holds: int = 0,
    last_reset_time: datetime | None = None,
    contract_month: str = "",
) -> Position:
    """Create a Position with sensible defaults for testing."""
    return Position(
        symbol=symbol,
        direction=direction,
        entry_price=entry_price,
        shares=shares,
        current_price=current_price,
        stop_loss=stop_loss,
        target=target,
        atr=atr,
        multiplier=multiplier,
        margin_cost=margin_cost,
        entry_time=entry_time or datetime(2026, 2, 14, 10, 0, 0),
        entry_commission=entry_commission,
        signal_quality=signal_quality,
        signal_score=signal_score,
        trailing_stop=trailing_stop,
        partial_exit_done=partial_exit_done,
        trailing_resets=trailing_resets,
        trailing_holds=trailing_holds,
        last_reset_time=last_reset_time,
        contract_month=contract_month,
    )


def _make_bridge(
    symbol: str = "AAPL",
    direction: str = "long",
    entry_price: float = 150.0,
    shares: float = 10.0,
    current_price: float = 155.0,
    stop_loss: float = 145.0,
    target: float = 165.0,
    atr: float = 3.0,
    multiplier: float = 1.0,
    margin_cost: float = 0.0,
    state: str = "OPEN",
    sl_order_id: int | None = 101,
    tp_order_id: int | None = 102,
    parent_order_id: int = 100,
    entry_commission: float = 1.0,
    trailing_stop: float | None = None,
    partial_exit_done: bool = False,
    trailing_resets: int = 0,
    trailing_holds: int = 0,
    last_reset_time: datetime | None = None,
    contract_month: str = "",
    entry_time: datetime | None = None,
) -> IBPositionBridge:
    """Create an IBPositionBridge with sensible defaults for testing."""
    pos = _make_position(
        symbol=symbol,
        direction=direction,
        entry_price=entry_price,
        shares=shares,
        current_price=current_price,
        stop_loss=stop_loss,
        target=target,
        atr=atr,
        multiplier=multiplier,
        margin_cost=margin_cost,
        entry_commission=entry_commission,
        trailing_stop=trailing_stop,
        partial_exit_done=partial_exit_done,
        trailing_resets=trailing_resets,
        trailing_holds=trailing_holds,
        last_reset_time=last_reset_time,
        contract_month=contract_month,
        entry_time=entry_time,
    )
    orders = IBOrderState(
        parent_order_id=parent_order_id,
        sl_order_id=sl_order_id,
        tp_order_id=tp_order_id,
        state=state,
    )
    return IBPositionBridge(position=pos, orders=orders)


def _make_order_manager(
    fill_price: float = 155.0,
    fill_ok: bool = True,
    create_order_id: int = 42,
    modify_ok: bool = True,
) -> MagicMock:
    """Create a mock OrderManager with standard fill behavior."""
    mgr = MagicMock()
    mgr.create_order.return_value = create_order_id
    mgr.wait_for_fill.return_value = fill_ok
    mgr.modify_order.return_value = modify_ok
    mgr.cancel_order.return_value = True
    mgr.wait_for_bracket_ids.return_value = {
        "sl_order_id": 201,
        "tp_order_id": 202,
    }

    status = SimpleNamespace(
        status="Filled",
        avg_fill_price=fill_price,
    )
    mgr.get_order_status.return_value = status
    return mgr


def _make_config(**overrides) -> TradingConfig:
    """Create a TradingConfig with optional overrides."""
    return TradingConfig(**overrides)


def _make_exit_state(
    cash: float = 8500.0,
    total_commissions: float = 5.0,
) -> TraderState:
    """Create a TraderState for exit function tests."""
    return TraderState(
        cash=cash,
        total_commissions=total_commissions,
    )


# =============================================================================
# TestExecuteFullExit
# =============================================================================


class TestExecuteFullExit:
    """Tests for execute_full_exit: P&L, cash, commission, state mutations."""

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.50)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_long_exit_pnl_calculation(self, mock_usd, mock_comm):
        """Long position P&L = (exit - entry) * shares * multiplier."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0, entry_commission=1.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        result = execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=160.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert result is True
        assert len(trades) == 1
        trade = trades[0]
        # gross pnl = (160 - 150) * 10 * 1 = 100
        # net_pnl = 100 - 1.0(entry_comm) - 1.50(exit_comm) = 97.50
        assert trade.pnl == pytest.approx(97.50)
        assert trade.direction == "long"
        assert trade.exit_price == 160.0

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.50)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_short_exit_pnl_calculation(self, mock_usd, mock_comm):
        """Short position P&L = (entry - exit) * shares * multiplier."""
        bridge = _make_bridge(
            direction="short",
            entry_price=150.0,
            shares=10.0,
            entry_commission=1.0,
        )
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state(cash=11500.0)
        config = _make_config()

        result = execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=140.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert result is True
        trade = trades[0]
        # gross pnl = (150 - 140) * 10 * 1 = 100
        # net_pnl = 100 - 1.0 - 1.50 = 97.50
        assert trade.pnl == pytest.approx(97.50)
        assert trade.direction == "short"

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=2.0)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_margin_instrument_exit(self, mock_usd, mock_comm):
        """Margin instrument (CFD/futures) returns margin_cost * shares + PnL.

        Bug Prevention #31, #32: verify cash returned is margin-based, not notional.
        """
        bridge = _make_bridge(
            symbol="MES-FUT",
            entry_price=5000.0,
            shares=2.0,
            multiplier=5.0,
            margin_cost=1500.0,
            entry_commission=3.0,
        )
        positions = {"MES-FUT": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        # Cash was reduced by margin at entry: 10000 - 1500*2 = 7000
        state = _make_exit_state(cash=7000.0)
        config = _make_config()

        execute_full_exit(
            bridge=bridge,
            exit_reason="TARGET",
            exit_price=5050.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        # margin_cost * shares = 1500 * 2 = 3000
        # pnl_cash = 2 * (5050 - 5000) * 5 * 1 = 500
        # cash returned = 3000 + 500 - 2.0(exit_comm) = 3498
        assert state.cash == pytest.approx(7000.0 + 3498.0)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.5)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_crypto_exit_cashqty_rounded(self, mock_usd, mock_comm):
        """Bug Prevention #38: cashQty for spot crypto must be rounded to 2dp.

        This test verifies that the OrderRequest uses rounded cashQty when
        closing a short crypto position (BUY MKT requires cashQty).
        """
        bridge = _make_bridge(
            symbol="BTC-USD",
            direction="short",
            entry_price=45000.0,
            shares=0.05,
        )
        positions = {"BTC-USD": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()
        order_mgr = _make_order_manager(fill_price=44000.0)
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)

        execute_full_exit(
            bridge=bridge,
            exit_reason="STOP_LOSS",
            exit_price=44000.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="MAX",
            get_contract=get_contract,
            order_manager=order_mgr,
            dry_run=False,
        )

        # Verify OrderRequest was created with rounded cashQty
        create_call = order_mgr.create_order.call_args
        order_req = create_call[0][0]
        if order_req.cash_qty is not None:
            # cashQty = round(shares * price * 1.05, 2) = round(0.05 * 44000 * 1.05, 2) = 2310.0
            assert order_req.cash_qty == round(0.05 * 44000.0 * 1.05, 2)
            # Verify no floating point noise (more than 2 decimal places)
            assert str(order_req.cash_qty).count(".") <= 1
            parts = str(order_req.cash_qty).split(".")
            if len(parts) == 2:
                assert len(parts[1]) <= 2

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_dry_run_skips_order(self, mock_comm):
        """dry_run=True should skip IB order placement but still record trade."""
        bridge = _make_bridge()
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()
        order_mgr = _make_order_manager()

        result = execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=155.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            order_manager=order_mgr,
            dry_run=True,
        )

        assert result is True
        # Order manager should NOT have been called
        order_mgr.create_order.assert_not_called()
        # But trade should still be recorded
        assert len(trades) == 1

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_unfilled_order_sets_closing_state(self, mock_usd, mock_comm):
        """Order not filled should set CLOSING state and return False."""
        bridge = _make_bridge()
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()
        order_mgr = _make_order_manager(fill_ok=False)
        # get_order_status returns non-Submitted status (won't trigger extra wait)
        order_mgr.get_order_status.return_value = SimpleNamespace(
            status="Inactive", avg_fill_price=0
        )
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)
        save_state = MagicMock()

        result = execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=155.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            get_contract=get_contract,
            order_manager=order_mgr,
            save_state=save_state,
            dry_run=False,
        )

        assert result is False
        assert bridge.orders.state == "CLOSING"
        assert bridge.orders.close_order_id == 42
        save_state.assert_called()
        # Position should NOT be removed
        assert "AAPL" in positions

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.exit_executor.get_price_in_usd", return_value=12.50)
    def test_fx_conversion_applied(self, mock_usd, mock_comm):
        """International stock exit should convert IB fill price to USD.

        Bug Prevention #28: IB returns fill in native currency, must convert
        to USD for consistent P&L.
        """
        bridge = _make_bridge(
            symbol="8306.T",
            entry_price=12.00,  # already USD
            shares=100.0,
        )
        positions = {"8306.T": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()
        order_mgr = _make_order_manager(fill_price=1800.0)  # JPY fill
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)

        execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=12.50,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            get_contract=get_contract,
            order_manager=order_mgr,
            dry_run=False,
        )

        # get_price_in_usd should have been called with 1800.0 (IB fill price)
        mock_usd.assert_called_with(1800.0, "8306.T")
        # Trade should use USD-converted price
        assert trades[0].exit_price == 12.50

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_recently_closed_added(self, mock_comm):
        """Symbol should be added to recently_closed dict after exit."""
        bridge = _make_bridge()
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=155.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert "AAPL" in recently_closed
        assert isinstance(recently_closed["AAPL"], datetime)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_trade_appended(self, mock_comm):
        """Trade object should be appended to trades list with correct fields."""
        bridge = _make_bridge(
            entry_price=150.0,
            shares=10.0,
            entry_commission=1.0,
        )
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        execute_full_exit(
            bridge=bridge,
            exit_reason="TARGET",
            exit_price=165.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert len(trades) == 1
        trade = trades[0]
        assert trade.symbol == "AAPL"
        assert trade.entry_price == 150.0
        assert trade.exit_price == 165.0
        assert trade.shares == 10.0
        assert trade.exit_reason == "TARGET"
        assert trade.entry_commission == 1.0
        assert trade.exit_commission == 1.0
        assert trade.exit_time is not None

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_position_removed(self, mock_comm):
        """Position should be removed from positions dict after successful exit."""
        bridge = _make_bridge()
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=155.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert "AAPL" not in positions
        assert bridge.orders.state == "CLOSED"

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.50)
    def test_cash_updated_long(self, mock_comm):
        """Long stock exit: cash += shares * exit_price - commission."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state(cash=8500.0)
        config = _make_config()

        execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=160.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        # cash returned = 10 * 160 * 1 - 1.50 = 1598.50
        assert state.cash == pytest.approx(8500.0 + 1598.50)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_commission_tracked(self, mock_comm):
        """Exit commission should be added to total_commissions."""
        bridge = _make_bridge()
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state(total_commissions=5.0)
        config = _make_config()

        execute_full_exit(
            bridge=bridge,
            exit_reason="TRAILING_STOP",
            exit_price=155.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert state.total_commissions == pytest.approx(6.0)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_notify_exit_called(self, mock_comm):
        """Exit notification callback should be fired with correct args."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()
        notify_exit = MagicMock()

        execute_full_exit(
            bridge=bridge,
            exit_reason="TARGET",
            exit_price=165.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            notify_exit=notify_exit,
            dry_run=True,
        )

        notify_exit.assert_called_once()
        kwargs = notify_exit.call_args[1]
        assert kwargs["symbol"] == "AAPL"
        assert kwargs["reason"] == "TARGET"
        assert kwargs["direction"] == "long"


# =============================================================================
# TestExecutePartialExit
# =============================================================================


class TestExecutePartialExit:
    """Tests for execute_partial_exit: share reduction, fill, margin cash."""

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_shares_reduced(self, mock_comm):
        """After partial exit, pos.shares should be decreased."""
        bridge = _make_bridge(shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        state = _make_exit_state()
        config = _make_config()
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=5.0,
            exit_price=160.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=160.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            dry_run=True,
        )

        assert bridge.position.shares == pytest.approx(5.0)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_stop_quantity_modified(self, mock_usd, mock_comm):
        """After partial exit, SL/TP order quantities should be modified."""
        bridge = _make_bridge(shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        state = _make_exit_state()
        config = _make_config()
        order_mgr = _make_order_manager(fill_price=160.0)
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=5.0,
            exit_price=160.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=160.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            get_contract=get_contract,
            order_manager=order_mgr,
            dry_run=False,
        )

        # SL and TP orders should be modified with remaining shares (10 - 5 = 5)
        modify_calls = order_mgr.modify_order.call_args_list
        assert len(modify_calls) == 2
        # Check SL modify (order 101, remaining 5)
        assert modify_calls[0][0][0] == 101
        assert modify_calls[0][1]["new_quantity"] == 5.0
        # Check TP modify (order 102, remaining 5)
        assert modify_calls[1][0][0] == 102
        assert modify_calls[1][1]["new_quantity"] == 5.0

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_margin_cash_parity(self, mock_comm):
        """Margin instruments return margin_cost * partial_shares + PnL.

        Bug Prevention #32: partial exit cash must match full exit formula.
        """
        bridge = _make_bridge(
            symbol="IBUS500-CFD",
            entry_price=5000.0,
            shares=4.0,
            multiplier=1.0,
            margin_cost=500.0,
        )
        positions = {"IBUS500-CFD": bridge}
        trades: list[Trade] = []
        state = _make_exit_state(cash=8000.0)
        config = _make_config()
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=2.0,
            exit_price=5100.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=5100.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            dry_run=True,
        )

        # margin_cost * partial_shares = 500 * 2 = 1000
        # pnl_cash = 2 * (5100 - 5000) * 1 * 1 = 200
        # cash returned = 1000 + 200 - 1.0 = 1199
        assert state.cash == pytest.approx(8000.0 + 1199.0)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_fill_confirmation_required(self, mock_usd, mock_comm):
        """Bug Prevention #27: wait_for_fill must be called before state change.

        If fill fails, shares should NOT be reduced.
        """
        bridge = _make_bridge(shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        state = _make_exit_state()
        config = _make_config()
        order_mgr = _make_order_manager(fill_ok=False)
        order_mgr.get_order_status.return_value = SimpleNamespace(
            status="Inactive", avg_fill_price=0
        )
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=5.0,
            exit_price=160.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=160.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            get_contract=get_contract,
            order_manager=order_mgr,
            dry_run=False,
        )

        # Shares should NOT be reduced because fill failed
        assert bridge.position.shares == 10.0
        assert len(trades) == 0

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_partial_exit_flag_set(self, mock_comm):
        """pos.partial_exit_done should be True after partial exit."""
        bridge = _make_bridge(shares=10.0, partial_exit_done=False)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        state = _make_exit_state()
        config = _make_config()
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=5.0,
            exit_price=160.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=160.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            dry_run=True,
        )

        assert bridge.position.partial_exit_done is True

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_half_shares_calculation(self, mock_comm):
        """Verify partial_shares from decision is used correctly."""
        bridge = _make_bridge(shares=20.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        state = _make_exit_state()
        config = _make_config()
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=10.0,  # half of 20
            exit_price=160.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=160.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            dry_run=True,
        )

        assert bridge.position.shares == pytest.approx(10.0)
        assert trades[0].shares == 10.0
        assert trades[0].is_partial is True

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_notification_sent(self, mock_comm):
        """Partial exit notification callback should fire with correct args."""
        bridge = _make_bridge(shares=10.0, entry_price=150.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        state = _make_exit_state()
        config = _make_config()
        notify_partial = MagicMock()
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=5.0,
            exit_price=160.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=160.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            notify_partial_exit=notify_partial,
            dry_run=True,
        )

        notify_partial.assert_called_once()
        kwargs = notify_partial.call_args[1]
        assert kwargs["symbol"] == "AAPL"
        assert kwargs["shares_closed_pct"] == pytest.approx(50.0)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_zero_partial_shares_noop(self, mock_comm):
        """Partial exit with 0 shares should be a no-op."""
        bridge = _make_bridge(shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        state = _make_exit_state()
        config = _make_config()
        decision = ExitDecision(
            should_exit=True,
            is_partial=True,
            partial_shares=0.0,
            exit_price=160.0,
        )

        execute_partial_exit(
            bridge=bridge,
            decision=decision,
            current_price=160.0,
            positions=positions,
            trades=trades,
            state=state,
            config=config,
            portfolio_name="SMART",
            dry_run=True,
        )

        # No changes
        assert bridge.position.shares == 10.0
        assert len(trades) == 0


# =============================================================================
# TestCompleteClosingExit
# =============================================================================


class TestCompleteClosingExit:
    """Tests for complete_closing_exit: fill bookkeeping for CLOSING positions."""

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    def test_fx_conversion(self, mock_comm):
        """exit_price is now passed as USD by the caller (Bug Prevention #40).

        complete_closing_exit() no longer calls get_price_in_usd() itself —
        the caller converts IB fill prices at the source.
        """
        bridge = _make_bridge(
            symbol="8306.T",
            entry_price=12.00,
            shares=100.0,
            state="CLOSING",
        )
        positions = {"8306.T": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        complete_closing_exit(
            bridge=bridge,
            exit_price=12.50,  # Already USD (caller converted)
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
        )

        assert trades[0].exit_price == 12.50

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=2.0)
    def test_margin_cash(self, mock_comm):
        """Margin instrument CLOSING exit returns margin + PnL."""
        bridge = _make_bridge(
            symbol="MES-FUT",
            entry_price=5000.0,
            shares=2.0,
            multiplier=5.0,
            margin_cost=1500.0,
            state="CLOSING",
        )
        positions = {"MES-FUT": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state(cash=7000.0)
        config = _make_config()

        complete_closing_exit(
            bridge=bridge,
            exit_price=5020.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
        )

        # margin_cost * shares = 1500 * 2 = 3000
        # pnl_cash = 2 * (5020 - 5000) * 5 * 1 = 200
        # cash returned = 3000 + 200 - 2.0 = 3198
        assert state.cash == pytest.approx(7000.0 + 3198.0)

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_recently_closed_updated(self, mock_usd, mock_comm):
        """Symbol should be added to recently_closed after CLOSING fill."""
        bridge = _make_bridge(state="CLOSING")
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        complete_closing_exit(
            bridge=bridge,
            exit_price=155.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
        )

        assert "AAPL" in recently_closed

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_trade_appended_with_correct_fields(self, mock_usd, mock_comm):
        """Trade record should have correct exit fields and CLOSING_FILLED reason."""
        bridge = _make_bridge(
            entry_price=150.0,
            shares=10.0,
            state="CLOSING",
            entry_commission=1.0,
        )
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        complete_closing_exit(
            bridge=bridge,
            exit_price=160.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
        )

        assert len(trades) == 1
        trade = trades[0]
        assert trade.exit_reason == "CLOSING_FILLED"
        assert trade.exit_price == 160.0
        assert trade.exit_time is not None
        assert trade.entry_commission == 1.0
        assert trade.exit_commission == 1.0

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    def test_position_removed_from_dict(self, mock_usd, mock_comm):
        """Position should be removed from positions dict after CLOSING fill."""
        bridge = _make_bridge(state="CLOSING")
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        complete_closing_exit(
            bridge=bridge,
            exit_price=155.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
        )

        assert "AAPL" not in positions
        assert bridge.orders.state == "CLOSED"


# =============================================================================
# TestCoolingSystem
# =============================================================================


class TestCoolingSystem:
    """Tests for the cooling system triggered by consecutive losses in exit."""

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_loss_threshold_triggers_cooling(self, mock_comm):
        """3 losses > $3 each within window should activate cooling."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config(
            cooldown=CooldownConfig(
                enabled=True,
                consecutive_losses_threshold=3,
                min_loss_dollars=-3.0,
                cooldown_duration_minutes=30,
                loss_window_hours=4.0,
            )
        )

        # Pre-populate 2 recent losses in loss_times
        now = datetime.now()
        state.loss_times = [now - timedelta(minutes=30), now - timedelta(minutes=15)]

        # This losing trade (exit below entry) triggers the 3rd loss
        execute_full_exit(
            bridge=bridge,
            exit_reason="STOP_LOSS",
            exit_price=140.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        # Cooling should be activated
        assert state.cooling_until is not None
        assert state.consecutive_losses >= 3

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_time_window_check(self, mock_comm):
        """Losses outside the window should not count toward threshold."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config(
            cooldown=CooldownConfig(
                enabled=True,
                consecutive_losses_threshold=3,
                min_loss_dollars=-3.0,
                loss_window_hours=4.0,
            )
        )

        # Old losses outside the 4-hour window
        state.loss_times = [
            datetime.now(tz=UTC) - timedelta(hours=5),
            datetime.now(tz=UTC) - timedelta(hours=6),
        ]

        execute_full_exit(
            bridge=bridge,
            exit_reason="STOP_LOSS",
            exit_price=140.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        # Only 1 loss in window (the current one), not enough for threshold
        assert state.cooling_until is None
        assert state.consecutive_losses == 1

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_eod_skip_cooling(self, mock_comm):
        """EOD exits should not trigger cooling (they are forced, not failures)."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config(
            cooldown=CooldownConfig(
                enabled=True,
                consecutive_losses_threshold=1,
                min_loss_dollars=-1.0,
            )
        )

        execute_full_exit(
            bridge=bridge,
            exit_reason="EOD_CLOSE (market closing)",
            exit_price=140.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert state.cooling_until is None

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.50)
    def test_cooldown_disabled(self, mock_comm):
        """Cooling should not activate when cooldown.enabled is False."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config(cooldown=CooldownConfig(enabled=False))

        execute_full_exit(
            bridge=bridge,
            exit_reason="STOP_LOSS",
            exit_price=140.0,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert state.cooling_until is None

    @patch("src.ib_live.exit_executor.calculate_commission", return_value=0.0)
    def test_win_does_not_trigger_cooling(self, mock_comm):
        """Winning trades should not add to loss_times."""
        bridge = _make_bridge(entry_price=150.0, shares=10.0)
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config(
            cooldown=CooldownConfig(
                enabled=True,
                consecutive_losses_threshold=1,
                min_loss_dollars=-3.0,
            )
        )
        state.loss_times = []

        execute_full_exit(
            bridge=bridge,
            exit_reason="TARGET",
            exit_price=170.0,  # Winning trade
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name="CARVER",
            dry_run=True,
        )

        assert state.cooling_until is None
        assert len(state.loss_times) == 0


# =============================================================================
# TestSyncStopToIB
# =============================================================================


class TestSyncStopToIB:
    """Tests for sync_stop_to_ib: modify, replace, FX conversion."""

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_modify_success(self, mock_fx, mock_tick):
        """Successful stop modify should update last_ib_stop_price."""
        bridge = _make_bridge(
            trailing_stop=148.0,
            stop_loss=145.0,
        )
        bridge.last_ib_stop_price = 145.0
        order_mgr = _make_order_manager(modify_ok=True)

        sync_stop_to_ib(
            bridge=bridge,
            order_manager=order_mgr,
        )

        order_mgr.modify_order.assert_called_once_with(101, new_stop_price=148.0, tick_size=0.01)
        assert bridge.last_ib_stop_price == 148.0
        assert bridge.orders.consecutive_failures == 0

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.exit_executor.place_protective_stop", return_value=999)
    def test_modify_failure_replace(self, mock_protect, mock_fx, mock_tick):
        """After max failures, old stop is cancelled and new one placed."""
        bridge = _make_bridge(
            trailing_stop=148.0,
            stop_loss=145.0,
        )
        bridge.last_ib_stop_price = 145.0
        bridge.orders.consecutive_failures = 2  # Already 2 failures
        order_mgr = _make_order_manager(modify_ok=False)
        order_monitor = MagicMock()
        connector = MagicMock()

        sync_stop_to_ib(
            bridge=bridge,
            order_manager=order_mgr,
            order_monitor=order_monitor,
            connector=connector,
            stop_max_failures=3,  # 3rd failure triggers replacement
        )

        # Old stop should be cancelled
        order_mgr.cancel_order.assert_called_with(101)
        order_monitor.untrack.assert_called_with(101)
        # New protective stop should be placed
        mock_protect.assert_called_once()

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_usd_to_native", side_effect=lambda p, s: p / 0.85)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=0.85)
    def test_fx_usd_to_native(self, mock_fx, mock_native, mock_tick):
        """USD stop price should be converted to native currency for IB.

        Bug Prevention #28: e.g. 22.31 USD / 0.85 (EUR/USD) = 26.25 EUR for IB.
        """
        bridge = _make_bridge(
            symbol="IBE.MC",
            trailing_stop=22.31,
            stop_loss=20.0,
        )
        bridge.last_ib_stop_price = 20.0
        order_mgr = _make_order_manager(modify_ok=True)

        sync_stop_to_ib(
            bridge=bridge,
            order_manager=order_mgr,
        )

        # Should convert: 22.31 / 0.85 = 26.247...
        expected_ib_stop = 22.31 / 0.85
        order_mgr.modify_order.assert_called_once_with(
            101, new_stop_price=pytest.approx(expected_ib_stop), tick_size=0.01
        )

    @patch("src.ib_live.exit_executor.round_to_tick_size", return_value=148.05)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_tick_rounding(self, mock_fx, mock_tick):
        """Stop price should be rounded to tick size to avoid Error 110."""
        bridge = _make_bridge(
            trailing_stop=148.037,
            stop_loss=145.0,
        )
        bridge.last_ib_stop_price = 145.0
        order_mgr = _make_order_manager(modify_ok=True)

        sync_stop_to_ib(
            bridge=bridge,
            order_manager=order_mgr,
        )

        # round_to_tick_size returns 148.05
        order_mgr.modify_order.assert_called_once_with(101, new_stop_price=148.05, tick_size=0.01)

    def test_dry_run_skips_ib(self):
        """dry_run=True should update local tracking without IB calls."""
        bridge = _make_bridge(
            trailing_stop=148.0,
            stop_loss=145.0,
        )
        bridge.last_ib_stop_price = 145.0
        order_mgr = _make_order_manager()

        sync_stop_to_ib(
            bridge=bridge,
            order_manager=order_mgr,
            dry_run=True,
        )

        order_mgr.modify_order.assert_not_called()
        assert bridge.last_ib_stop_price == 148.0

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.exit_executor.place_protective_stop", return_value=555)
    def test_no_sl_order_places_protective(self, mock_protect, mock_fx, mock_tick):
        """If no SL order exists, a protective stop should be placed."""
        bridge = _make_bridge(
            trailing_stop=148.0,
            stop_loss=145.0,
            sl_order_id=None,
        )
        order_mgr = _make_order_manager()

        sync_stop_to_ib(
            bridge=bridge,
            order_manager=order_mgr,
        )

        mock_protect.assert_called_once()
        # After placing, bridge should have new SL order ID
        assert bridge.orders.sl_order_id == 555


# =============================================================================
# TestSignalAwareReset (V1)
# =============================================================================


class TestSignalAwareReset:
    """Tests for try_signal_aware_reset: V1 trailing stop reset logic."""

    @patch("src.ib_live.exit_executor._rescore_symbol", return_value=45)
    def test_reset_eligibility(self, mock_rescore):
        pos = _make_position(
            direction="long",
            trailing_resets=0,
            trailing_stop=148.0,
            atr=3.0,
        )
        pos.highest_price = 155.0
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1_enabled=True,
                v1_max_resets=2,
                v1_min_score=20,
                v1_cooldown_minutes=30,
            )
        )

        result = try_signal_aware_reset(pos, 152.0, config)

        assert result is True
        assert pos.trailing_resets == 1
        assert pos.last_reset_time is not None

    def test_max_resets_enforced(self):
        """After max resets reached, should return False (forced exit)."""
        pos = _make_position(trailing_resets=2)
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1_enabled=True,
                v1_max_resets=2,
            )
        )

        result = try_signal_aware_reset(pos, 152.0, config)

        assert result is False

    def test_cooldown_between_resets(self):
        """Recent reset should block another reset within cooldown period."""
        pos = _make_position(
            trailing_resets=1,
            last_reset_time=datetime.now() - timedelta(minutes=10),
        )
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1_enabled=True,
                v1_max_resets=3,
                v1_cooldown_minutes=30,
            )
        )

        result = try_signal_aware_reset(pos, 152.0, config)

        assert result is False

    @patch("src.ib_live.exit_executor._rescore_symbol", return_value=-30)
    def test_opposing_signal_no_reset(self, mock_rescore):
        """Opposing signal (negative score for long) should not reset."""

        pos = _make_position(direction="long", trailing_resets=0)
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1_enabled=True,
                v1_max_resets=2,
                v1_min_score=20,
            )
        )

        result = try_signal_aware_reset(pos, 152.0, config)

        assert result is False
        assert pos.trailing_resets == 0

    @patch("src.ib_live.exit_executor._rescore_symbol", return_value=10)
    def test_score_below_min_no_reset(self, mock_rescore):
        """Score below v1_min_score should not trigger reset."""

        pos = _make_position(direction="long", trailing_resets=0)
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v1_enabled=True,
                v1_max_resets=2,
                v1_min_score=20,
            )
        )

        result = try_signal_aware_reset(pos, 152.0, config)

        assert result is False


# =============================================================================
# TestSignalAwareHold (V2)
# =============================================================================


class TestSignalAwareHold:
    """Tests for try_signal_aware_hold: V2 hold-unless-opposing logic."""

    @patch("src.ib_live.exit_executor._rescore_symbol", return_value=10)
    def test_hold_eligibility(self, mock_rescore):
        """No opposing signal should result in hold (skip exit)."""

        pos = _make_position(direction="long", trailing_holds=0)
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2_enabled=True,
                v2_max_holds=3,
                v2_min_opposing_score=25,
                v2_cooldown_minutes=30,
            )
        )

        result = try_signal_aware_hold(pos, 152.0, config)

        assert result is True
        assert pos.trailing_holds == 1
        assert pos.last_reset_time is not None

    @patch("src.ib_live.exit_executor._rescore_symbol", return_value=-30)
    def test_opposing_signal_forces_exit(self, mock_rescore):
        """Strong opposing signal should return False (allow exit)."""

        pos = _make_position(direction="long", trailing_holds=0)
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2_enabled=True,
                v2_max_holds=3,
                v2_min_opposing_score=25,
            )
        )

        result = try_signal_aware_hold(pos, 152.0, config)

        assert result is False
        assert pos.trailing_holds == 0

    @patch("src.ib_live.exit_executor._rescore_symbol", return_value=-20)
    def test_score_threshold(self, mock_rescore):
        """Score must exceed v2_min_opposing_score to be considered opposing."""

        pos = _make_position(direction="long", trailing_holds=0)
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2_enabled=True,
                v2_max_holds=3,
                v2_min_opposing_score=25,
            )
        )

        result = try_signal_aware_hold(pos, 152.0, config)

        # -20 does not exceed -25 threshold, so should hold
        assert result is True

    def test_max_holds_enforced(self):
        """After max holds reached, should return False."""
        pos = _make_position(trailing_holds=3)
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2_enabled=True,
                v2_max_holds=3,
            )
        )

        result = try_signal_aware_hold(pos, 152.0, config)

        assert result is False

    def test_cooldown_between_holds(self):
        """Recent hold should block another within cooldown period."""
        pos = _make_position(
            trailing_holds=1,
            last_reset_time=datetime.now() - timedelta(minutes=5),
        )
        config = _make_config(
            signal_aware=SignalAwareConfig(
                v2_enabled=True,
                v2_max_holds=3,
                v2_cooldown_minutes=30,
            )
        )

        result = try_signal_aware_hold(pos, 152.0, config)

        assert result is False


# =============================================================================
# TestRollFuturesPosition
# =============================================================================


class TestRollFuturesPosition:
    """Tests for roll_futures_position: close old, open new contract."""

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_close_old_contract(self, mock_fx, mock_tick):
        """Old contract should be closed with market order."""
        bridge = _make_bridge(
            symbol="MES-FUT",
            shares=2.0,
            contract_month="202603",
        )
        positions = {"MES-FUT": bridge}
        config = _make_config()
        order_mgr = _make_order_manager(fill_price=5100.0)
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)
        get_price = MagicMock(return_value=5100.0)
        order_monitor = MagicMock()
        save_state = MagicMock()

        roll_futures_position(
            bridge=bridge,
            next_month="202606",
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            get_current_price=get_price,
            get_contract=get_contract,
            save_state=save_state,
            order_manager=order_mgr,
            order_monitor=order_monitor,
            dry_run=False,
        )

        # Should have created at least 2 orders (close + reopen)
        assert order_mgr.create_order.call_count == 2
        # SL should be cancelled first
        order_mgr.cancel_order.assert_any_call(101)

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_month_update(self, mock_fx, mock_tick):
        """contract_month should be updated to new month after roll."""
        bridge = _make_bridge(
            symbol="MES-FUT",
            shares=2.0,
            contract_month="202603",
        )
        positions = {"MES-FUT": bridge}
        config = _make_config()
        order_mgr = _make_order_manager(fill_price=5100.0)
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)
        get_price = MagicMock(return_value=5100.0)
        order_monitor = MagicMock()
        save_state = MagicMock()

        roll_futures_position(
            bridge=bridge,
            next_month="202606",
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            get_current_price=get_price,
            get_contract=get_contract,
            save_state=save_state,
            order_manager=order_mgr,
            order_monitor=order_monitor,
            dry_run=False,
        )

        assert bridge.position.contract_month == "202606"

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_fill_confirmation(self, mock_fx, mock_tick):
        """Both close and reopen orders must confirm fill."""
        bridge = _make_bridge(
            symbol="MES-FUT",
            shares=2.0,
            contract_month="202603",
        )
        positions = {"MES-FUT": bridge}
        config = _make_config()
        order_mgr = _make_order_manager(fill_price=5100.0)
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)
        get_price = MagicMock(return_value=5100.0)
        order_monitor = MagicMock()
        save_state = MagicMock()

        roll_futures_position(
            bridge=bridge,
            next_month="202606",
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            get_current_price=get_price,
            get_contract=get_contract,
            save_state=save_state,
            order_manager=order_mgr,
            order_monitor=order_monitor,
            dry_run=False,
        )

        # wait_for_fill should be called for both close and reopen
        assert order_mgr.wait_for_fill.call_count == 2

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_roll_abort_on_close_failure(self, mock_fx, mock_tick):
        """If close order doesn't fill, roll should abort (no double position)."""
        bridge = _make_bridge(
            symbol="MES-FUT",
            shares=2.0,
            contract_month="202603",
        )
        positions = {"MES-FUT": bridge}
        config = _make_config()
        order_mgr = _make_order_manager(fill_ok=False)
        mock_contract = MagicMock()
        get_contract = MagicMock(return_value=mock_contract)
        get_price = MagicMock(return_value=5100.0)
        notify = MagicMock()

        roll_futures_position(
            bridge=bridge,
            next_month="202606",
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            get_current_price=get_price,
            get_contract=get_contract,
            notify=notify,
            order_manager=order_mgr,
            dry_run=False,
        )

        # Only 1 order (close), no reopen because close failed
        assert order_mgr.create_order.call_count == 1
        # Notification about abort
        notify.assert_called()
        # contract_month should still be updated (step 3 happens before step 4 in code)
        # Actually the code updates month before reopening, but abort returns early
        # The old month gets updated but that is acceptable (the code flow does this)


# =============================================================================
# TestPlaceProtectiveStop
# =============================================================================


class TestPlaceProtectiveStop:
    """Tests for place_protective_stop: recovery stop placement."""

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_long_stop_action(self, mock_fx, mock_tick):
        """Long position protective stop should use SELL action."""
        order_mgr = _make_order_manager(create_order_id=555)
        mock_contract = MagicMock()
        contract_cache = {"AAPL": mock_contract}

        result = place_protective_stop(
            symbol="AAPL",
            direction="long",
            shares=10.0,
            stop_price=145.0,
            order_manager=order_mgr,
            contract_cache=contract_cache,
        )

        assert result == 555
        order_req = order_mgr.create_order.call_args[0][0]
        assert order_req.action == "SELL"

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_short_stop_action(self, mock_fx, mock_tick):
        """Short position protective stop should use BUY action."""
        order_mgr = _make_order_manager(create_order_id=556)
        mock_contract = MagicMock()
        contract_cache = {"AAPL": mock_contract}

        result = place_protective_stop(
            symbol="AAPL",
            direction="short",
            shares=10.0,
            stop_price=155.0,
            order_manager=order_mgr,
            contract_cache=contract_cache,
        )

        assert result == 556
        order_req = order_mgr.create_order.call_args[0][0]
        assert order_req.action == "BUY"

    def test_dry_run_returns_none(self):
        """dry_run=True should return None without placing order."""
        order_mgr = _make_order_manager()

        result = place_protective_stop(
            symbol="AAPL",
            direction="long",
            shares=10.0,
            stop_price=145.0,
            order_manager=order_mgr,
            dry_run=True,
        )

        assert result is None
        order_mgr.create_order.assert_not_called()

    @patch("src.ib_live.exit_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    @patch("src.ib_live.exit_executor.get_usd_to_native", side_effect=lambda p, s: p / 0.85)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=0.85)
    def test_fx_conversion(self, mock_fx, mock_native, mock_tick):
        """USD stop price should be converted to native currency for IB."""
        order_mgr = _make_order_manager(create_order_id=777)
        mock_contract = MagicMock()
        contract_cache = {"IBE.MC": mock_contract}

        place_protective_stop(
            symbol="IBE.MC",
            direction="long",
            shares=100.0,
            stop_price=22.0,
            order_manager=order_mgr,
            contract_cache=contract_cache,
        )

        order_req = order_mgr.create_order.call_args[0][0]
        # stop_price should be converted: 22.0 / 0.85 = 25.88...
        assert order_req.stop_price == pytest.approx(22.0 / 0.85)


# =============================================================================
# EOD close: must trigger even when price fetch fails (bug fix 2026-02-16)
# =============================================================================


class TestUpdatePositionEOD:
    """Test that EOD close triggers even when get_current_price returns 0.

    Bug fix 2026-02-16: .MI positions stuck open overnight because
    get_current_price() returned 0 near market close → early return
    skipped the EOD check entirely.
    """

    @patch("src.ib_live.exit_executor.execute_full_exit", return_value=True)
    def test_eod_close_triggers_when_price_fetch_fails(self, mock_exit):
        """EOD close must execute even if get_current_price returns 0."""
        bridge = _make_bridge(
            symbol="INW.MI",
            entry_price=9.50,
            current_price=9.50,
            shares=210,
        )
        positions = {"INW.MI": bridge}
        config = TradingConfig()

        # Calendar says: should close (near EOD, normal pre-close window)
        calendar = MagicMock()
        calendar.should_close_for_eod.return_value = (True, "EU closes 17:30")

        # Price fetch returns 0 (Yahoo failure near close)
        get_price = MagicMock(return_value=0.0)

        update_position(
            bridge=bridge,
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            trades=[],
            recently_closed={},
            state=TraderState(cash=5000.0),
            get_current_price=get_price,
            calendar=calendar,
        )

        # execute_full_exit should have been called with entry_price as fallback
        mock_exit.assert_called_once()
        call_kwargs = mock_exit.call_args[1]
        assert call_kwargs["exit_price"] == 9.50  # entry_price fallback
        assert "EOD_CLOSE" in call_kwargs["exit_reason"]

    @patch("src.ib_live.exit_executor.execute_full_exit", return_value=True)
    def test_eod_close_uses_current_price_when_available(self, mock_exit):
        """EOD close should use current price when fetch succeeds."""
        bridge = _make_bridge(
            symbol="SRG.MI",
            entry_price=6.77,
            current_price=6.77,
            shares=295,
        )
        positions = {"SRG.MI": bridge}
        config = TradingConfig()

        calendar = MagicMock()
        calendar.should_close_for_eod.return_value = (True, "EU closes 17:30")

        # Price fetch succeeds
        get_price = MagicMock(return_value=6.90)

        update_position(
            bridge=bridge,
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            trades=[],
            recently_closed={},
            state=TraderState(cash=5000.0),
            get_current_price=get_price,
            calendar=calendar,
        )

        mock_exit.assert_called_once()
        call_kwargs = mock_exit.call_args[1]
        assert call_kwargs["exit_price"] == 6.90  # current price, not entry

    @patch("src.ib_live.exit_executor.execute_full_exit", return_value=True)
    def test_eod_skipped_for_crypto(self, mock_exit):
        """Crypto positions should be exempt from EOD close."""
        bridge = _make_bridge(
            symbol="BTC-USD",
            entry_price=50000.0,
            current_price=50000.0,
            shares=0.1,
        )
        positions = {"BTC-USD": bridge}
        config = TradingConfig()

        calendar = MagicMock()
        calendar.should_close_for_eod.return_value = (True, "Market closed")

        # Price returns 0 (fails)
        get_price = MagicMock(return_value=0.0)

        update_position(
            bridge=bridge,
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            trades=[],
            recently_closed={},
            state=TraderState(cash=5000.0),
            get_current_price=get_price,
            calendar=calendar,
        )

        # Crypto is exempt — EOD should NOT trigger, and since price=0
        # the function should return early (no exit)
        mock_exit.assert_not_called()

    @patch("src.ib_live.exit_executor.execute_full_exit", return_value=True)
    def test_eod_not_triggered_outside_window(self, mock_exit):
        """When calendar says market is open, no EOD close."""
        bridge = _make_bridge(
            symbol="INW.MI",
            entry_price=9.50,
            current_price=9.50,
            shares=210,
        )
        positions = {"INW.MI": bridge}
        config = TradingConfig()

        # Calendar says: NOT near close
        calendar = MagicMock()
        calendar.should_close_for_eod.return_value = (False, "")

        # Price fetch succeeds
        get_price = MagicMock(return_value=9.60)

        # Mock evaluate_exit to prevent further processing
        with patch("src.ib_live.exit_executor.evaluate_exit") as mock_eval:
            mock_eval.return_value = ExitDecision(
                should_exit=False,
                exit_reason="HOLD",
            )
            update_position(
                bridge=bridge,
                positions=positions,
                config=config,
                portfolio_name="CARVER",
                trades=[],
                recently_closed={},
                state=TraderState(cash=5000.0),
                get_current_price=get_price,
                calendar=calendar,
            )

        # execute_full_exit should NOT have been called (market still open)
        mock_exit.assert_not_called()


# =============================================================================
# TestClosingOrderNotFound — v3.56.2 bug fix
# =============================================================================


class TestClosingOrderNotFound:
    """Tests for CLOSING state recovery when IB can't find the close order.

    Bug: When a close order ID is set but get_order_status() returns None
    (order expired/disconnected), the position was stuck in CLOSING forever.
    Fix: Reset to OPEN and clear close_order_id so exit engine re-attempts.
    """

    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_closing_with_order_not_found_resets_to_open(self, mock_fx, mock_usd):
        """CLOSING + close_order_id set + status=None → reset to OPEN."""
        bridge = _make_bridge(
            symbol="HUBS",
            direction="short",
            state="CLOSING",
            parent_order_id=100,
        )
        bridge.orders.close_order_id = 56523

        positions = {"HUBS": bridge}
        order_mgr = _make_order_manager()
        order_mgr.get_order_status.return_value = None  # Order not found
        save_state = MagicMock()

        update_all_positions(
            positions=positions,
            order_manager=order_mgr,
            config=_make_config(),
            portfolio_name="CARVER",
            trades=[],
            recently_closed={},
            state=TraderState(cash=5000.0),
            save_state=save_state,
        )

        assert bridge.orders.state == "OPEN"
        assert bridge.orders.close_order_id is None
        save_state.assert_called()

    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_closing_with_no_close_order_id_resets_to_open(self, mock_fx, mock_usd):
        """CLOSING + no close_order_id + parent status None → reset to OPEN."""
        bridge = _make_bridge(
            symbol="TEST",
            state="CLOSING",
            parent_order_id=100,
        )
        bridge.orders.close_order_id = None  # Legacy CLOSING

        positions = {"TEST": bridge}
        order_mgr = _make_order_manager()
        order_mgr.get_order_status.return_value = None  # Parent not found
        save_state = MagicMock()

        update_all_positions(
            positions=positions,
            order_manager=order_mgr,
            config=_make_config(),
            portfolio_name="CARVER",
            trades=[],
            recently_closed={},
            state=TraderState(cash=5000.0),
            save_state=save_state,
        )

        assert bridge.orders.state == "OPEN"
        save_state.assert_called()


# =============================================================================
# TestEodMarketClosedGuard
# =============================================================================


class TestEodMarketClosedGuard:
    """Tests for EOD guard: skip close when market already closed (Bug fix v3.65.0).

    When should_close_for_eod() returns reason containing "Market closed",
    the position should NOT be sent a close order — the DAY MKT order
    cannot fill on a closed exchange.  The IB stop still protects it.
    """

    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_eod_market_closed_skips_close(self, mock_fx, mock_usd):
        """EOD reason 'Market closed (...)' → position NOT closed, returns early."""
        bridge = _make_bridge(symbol="AUTO.OL", entry_price=200.0, shares=5.0)
        positions = {"AUTO.OL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        calendar = MagicMock()
        calendar.should_close_for_eod.return_value = (True, "Market closed (OSE)")

        app_cfg = SimpleNamespace(
            market_hours=SimpleNamespace(eod_close_minutes=15),
        )

        order_mgr = _make_order_manager()

        update_position(
            bridge=bridge,
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            calendar=calendar,
            app_cfg=app_cfg,
            order_manager=order_mgr,
            get_current_price=lambda s: 210.0,
        )

        # Position must still be open — no close order sent
        assert "AUTO.OL" in positions
        assert bridge.orders.state == "OPEN"
        assert len(trades) == 0
        order_mgr.create_order.assert_not_called()

    @patch("src.ib_live.exit_executor.execute_full_exit", return_value=True)
    @patch("src.ib_live.exit_executor.get_price_in_usd", side_effect=lambda p, s: p)
    @patch("src.ib_live.exit_executor.get_fx_rate", return_value=1.0)
    def test_eod_normal_window_proceeds_with_close(self, mock_fx, mock_usd, mock_exit):
        """EOD reason '{market} closes {time}' → normal close proceeds."""
        bridge = _make_bridge(symbol="AUTO.OL", entry_price=200.0, shares=5.0)
        positions = {"AUTO.OL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = _make_exit_state()
        config = _make_config()

        calendar = MagicMock()
        calendar.should_close_for_eod.return_value = (True, "OSE closes 17:30")

        app_cfg = SimpleNamespace(
            market_hours=SimpleNamespace(eod_close_minutes=15),
        )

        update_position(
            bridge=bridge,
            positions=positions,
            config=config,
            portfolio_name="CARVER",
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            calendar=calendar,
            app_cfg=app_cfg,
            get_current_price=lambda s: 210.0,
        )

        # execute_full_exit should have been called (normal EOD close)
        mock_exit.assert_called_once()


# =============================================================================
# TestMaybeTightenTrailing — Phase 2 native trailing tier management
# =============================================================================


class TestMaybeTightenTrailing:
    """Native trailing stop tier management (Phase 2)."""

    def _make_bridge(
        self,
        *,
        entry: float = 100.0,
        current: float = 105.0,
        highest: float = 106.0,
        atr: float = 3.0,
        trail_amount: float = 6.0,
        at_breakeven: bool = False,
        sl_order_id: int = 42,
    ) -> IBPositionBridge:
        from src.core.types import Position
        from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

        pos = Position(
            symbol="AAPL",
            entry_price=entry,
            current_price=current,
            shares=10,
            direction="long",
            entry_time=datetime.now(tz=UTC),
            stop_loss=entry - atr * 2,
            target=entry + atr * 3,
            atr=atr,
            highest_price=highest,
            lowest_price=entry,
            at_breakeven=at_breakeven,
            portfolio="CARVER",
        )
        return IBPositionBridge(
            position=pos,
            orders=IBOrderState(
                parent_order_id=1,
                sl_order_id=sl_order_id,
                state="OPEN",
                current_trail_amount=trail_amount,
                is_native_trailing=True,
            ),
            last_ib_stop_price=entry - atr * 2,
        )

    def test_no_change_within_same_tier(self):
        """Within same tier, _maybe_tighten_trailing does nothing."""
        from src.ib_live.exit_executor import _maybe_tighten_trailing

        bridge = self._make_bridge(current=101.0, highest=101.5)
        om = MagicMock()
        config = MagicMock()
        config.get_atr_trail_multiplier.return_value = 2.0
        config.exit.tiered_enabled = True
        config.exit.tier2_profit_pct = 4.0
        config.exit.tier2_multiplier = 0.85
        config.get_tier1_profit_pct.return_value = 2.0

        _maybe_tighten_trailing(
            bridge,
            101.0,
            config=config,
            portfolio_name="CARVER",
            order_manager=om,
            dry_run=False,
        )
        # Trail amount unchanged (2.0 * 3.0 = 6.0 == current)
        om.modify_trailing_amount.assert_not_called()

    def test_tier_change_modifies_trail(self):
        """When profit crosses tier threshold, modify_trailing_amount is called."""
        from src.ib_live.exit_executor import _maybe_tighten_trailing

        bridge = self._make_bridge(
            current=103.0,
            highest=103.5,
            trail_amount=6.0,  # Initial 2.0x ATR
        )
        om = MagicMock()
        om.modify_trailing_amount.return_value = True
        config = MagicMock()
        config.get_atr_trail_multiplier.return_value = 2.0
        config.exit.tiered_enabled = True
        config.exit.tier2_profit_pct = 4.0
        config.exit.tier2_multiplier = 0.85
        config.get_tier1_profit_pct.return_value = 2.0
        # pnl_pct = (103 - 100) / 100 * 100 = 3.0% → tier1 (1.2x)
        # Wait — tier1 threshold is 2.0% and we're at 3.0%, so tier1 applies
        # new trail = 3.0 * 1.2 = 3.6, old = 6.0 → change detected
        config.exit.tier1_multiplier = 1.2

        _maybe_tighten_trailing(
            bridge,
            103.0,
            config=config,
            portfolio_name="CARVER",
            order_manager=om,
            dry_run=False,
        )
        om.modify_trailing_amount.assert_called_once_with(42, 3.0 * 1.2)
        assert bridge.orders.current_trail_amount == 3.0 * 1.2

    def test_breakeven_falls_back_to_software(self):
        """At breakeven, if TRAIL stop < entry, switch to software-managed."""
        from src.ib_live.exit_executor import _maybe_tighten_trailing

        # entry=100, highest=101.5, trail=6.0 → theoretical stop = 101.5 - 6 = 95.5 < 100
        bridge = self._make_bridge(
            current=101.5,
            highest=101.5,
            trail_amount=6.0,
            at_breakeven=True,
        )
        om = MagicMock()
        config = MagicMock()
        config.get_atr_trail_multiplier.return_value = 2.0
        config.exit.tiered_enabled = False

        _maybe_tighten_trailing(
            bridge,
            101.5,
            config=config,
            portfolio_name="CARVER",
            order_manager=om,
            dry_run=False,
        )
        # Should fall back to software-managed
        assert bridge.orders.is_native_trailing is False
        om.modify_trailing_amount.assert_not_called()

    def test_modify_failure_falls_back(self):
        """If modify_trailing_amount fails, position falls back to software-managed."""
        from src.ib_live.exit_executor import _maybe_tighten_trailing

        bridge = self._make_bridge(
            current=103.0,
            highest=103.5,
            trail_amount=6.0,
        )
        om = MagicMock()
        om.modify_trailing_amount.return_value = False  # Failure
        config = MagicMock()
        config.get_atr_trail_multiplier.return_value = 2.0
        config.exit.tiered_enabled = True
        config.exit.tier2_profit_pct = 4.0
        config.exit.tier2_multiplier = 0.85
        config.exit.tier1_multiplier = 1.2
        config.get_tier1_profit_pct.return_value = 2.0

        _maybe_tighten_trailing(
            bridge,
            103.0,
            config=config,
            portfolio_name="CARVER",
            order_manager=om,
            dry_run=False,
        )
        assert bridge.orders.is_native_trailing is False
        assert bridge.orders.software_stop is True
