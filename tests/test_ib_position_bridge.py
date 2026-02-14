"""Tests for ibkr/position_bridge.py — IBPositionBridge and IBOrderState."""

from datetime import datetime

import pytest

from src.core.types import Position
from src.ibkr.position_bridge import IBOrderState, IBPositionBridge


@pytest.fixture
def sample_position():
    return Position(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        shares=10,
        stop_loss=145.0,
        target=160.0,
        entry_time=datetime(2026, 2, 6, 10, 30),
        atr=2.5,
        signal_quality="EXCELLENT",
        signal_score=67.5,
    )


@pytest.fixture
def sample_bridge(sample_position):
    return IBPositionBridge(
        position=sample_position,
        orders=IBOrderState(
            parent_order_id=42,
            sl_order_id=43,
            tp_order_id=44,
            state="OPEN",
        ),
        last_ib_stop_price=145.0,
    )


class TestIBOrderState:
    def test_default_values(self):
        state = IBOrderState()
        assert state.parent_order_id == 0
        assert state.sl_order_id is None
        assert state.tp_order_id is None
        assert state.state == "PENDING"
        assert state.consecutive_failures == 0
        assert state.last_stop_check is None

    def test_custom_values(self):
        state = IBOrderState(
            parent_order_id=100,
            sl_order_id=101,
            tp_order_id=102,
            state="OPEN",
            consecutive_failures=2,
        )
        assert state.parent_order_id == 100
        assert state.sl_order_id == 101
        assert state.state == "OPEN"
        assert state.consecutive_failures == 2


class TestIBPositionBridge:
    def test_symbol_property(self, sample_bridge):
        assert sample_bridge.symbol == "AAPL"

    def test_is_open_states(self, sample_position):
        for state in ("PENDING", "OPEN", "PARTIAL"):
            bridge = IBPositionBridge(
                position=sample_position,
                orders=IBOrderState(state=state),
            )
            assert bridge.is_open is True

        bridge = IBPositionBridge(
            position=sample_position,
            orders=IBOrderState(state="CLOSED"),
        )
        assert bridge.is_open is False

    def test_effective_stop_uses_trailing(self, sample_bridge):
        sample_bridge.position.trailing_stop = 148.0
        assert sample_bridge.effective_stop() == 148.0

    def test_effective_stop_falls_back_to_initial(self, sample_bridge):
        sample_bridge.position.trailing_stop = None
        assert sample_bridge.effective_stop() == 145.0

    def test_stop_needs_update_when_sl_missing(self, sample_position):
        bridge = IBPositionBridge(
            position=sample_position,
            orders=IBOrderState(sl_order_id=None),
        )
        assert bridge.stop_needs_update() is True

    def test_stop_needs_update_when_never_confirmed(self, sample_position):
        bridge = IBPositionBridge(
            position=sample_position,
            orders=IBOrderState(sl_order_id=43),
            last_ib_stop_price=0.0,
        )
        assert bridge.stop_needs_update() is True

    def test_stop_needs_update_when_price_diverged(self, sample_bridge):
        # Core trailing stop moved but IB still has old price
        sample_bridge.position.trailing_stop = 148.0
        sample_bridge.last_ib_stop_price = 145.0
        assert sample_bridge.stop_needs_update() is True

    def test_stop_no_update_when_aligned(self, sample_bridge):
        sample_bridge.position.trailing_stop = 145.005
        sample_bridge.last_ib_stop_price = 145.0
        assert sample_bridge.stop_needs_update() is False

    def test_stop_missing(self, sample_position):
        bridge = IBPositionBridge(
            position=sample_position,
            orders=IBOrderState(sl_order_id=None),
        )
        assert bridge.stop_missing() is True

        bridge.orders.sl_order_id = 99
        assert bridge.stop_missing() is False

    def test_record_stop_failure(self, sample_bridge):
        assert sample_bridge.orders.consecutive_failures == 0
        count = sample_bridge.record_stop_failure()
        assert count == 1
        count = sample_bridge.record_stop_failure()
        assert count == 2

    def test_reset_stop_failures(self, sample_bridge):
        sample_bridge.record_stop_failure()
        sample_bridge.record_stop_failure()
        sample_bridge.reset_stop_failures()
        assert sample_bridge.orders.consecutive_failures == 0
        assert sample_bridge.orders.last_stop_check is not None


class TestBridgeSerialization:
    def test_round_trip(self, sample_bridge):
        """Serialize → deserialize should produce equivalent bridge."""
        data = sample_bridge.to_dict()
        restored = IBPositionBridge.from_dict(data)

        assert restored.symbol == "AAPL"
        assert restored.position.entry_price == 150.0
        assert restored.position.shares == 10
        assert restored.position.direction == "long"
        assert restored.position.stop_loss == 145.0
        assert restored.position.target == 160.0
        assert restored.position.signal_quality == "EXCELLENT"
        assert restored.position.signal_score == 67.5
        assert restored.orders.parent_order_id == 42
        assert restored.orders.sl_order_id == 43
        assert restored.orders.tp_order_id == 44
        assert restored.orders.state == "OPEN"
        assert restored.last_ib_stop_price == 145.0

    def test_round_trip_with_trailing(self, sample_bridge):
        sample_bridge.position.trailing_stop = 148.5
        sample_bridge.position.at_breakeven = True
        data = sample_bridge.to_dict()
        restored = IBPositionBridge.from_dict(data)
        assert restored.position.trailing_stop == 148.5
        assert restored.position.at_breakeven is True

    def test_round_trip_with_datetime(self, sample_bridge):
        data = sample_bridge.to_dict()
        restored = IBPositionBridge.from_dict(data)
        assert restored.position.entry_time == datetime(2026, 2, 6, 10, 30)

    def test_round_trip_with_stop_check_time(self, sample_bridge):
        sample_bridge.orders.last_stop_check = datetime(2026, 2, 6, 11, 0)
        data = sample_bridge.to_dict()
        restored = IBPositionBridge.from_dict(data)
        assert restored.orders.last_stop_check == datetime(2026, 2, 6, 11, 0)

    def test_round_trip_minimal_position(self):
        """Minimal position with only required fields."""
        pos = Position(
            symbol="BTC-USD",
            direction="long",
            entry_price=45000.0,
            shares=0.05,
            stop_loss=44000.0,
            target=47000.0,
        )
        bridge = IBPositionBridge(position=pos)
        data = bridge.to_dict()
        restored = IBPositionBridge.from_dict(data)
        assert restored.symbol == "BTC-USD"
        assert restored.position.entry_price == 45000.0
        assert restored.orders.state == "PENDING"

    def test_dict_structure(self, sample_bridge):
        data = sample_bridge.to_dict()
        assert "position" in data
        assert "orders" in data
        assert "last_ib_stop_price" in data
        assert data["position"]["symbol"] == "AAPL"
        assert data["orders"]["parent_order_id"] == 42

    def test_missing_orders_key(self):
        """Handle state file missing orders key (backwards compat)."""
        Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
        )
        data = {
            "position": {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "shares": 10,
                "stop_loss": 145.0,
                "target": 160.0,
            },
        }
        restored = IBPositionBridge.from_dict(data)
        assert restored.orders.state == "PENDING"
        assert restored.orders.sl_order_id is None
