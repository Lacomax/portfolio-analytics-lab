#!/usr/bin/env python3
"""
Comprehensive tests for src/utils/notification_queue.py

Tests cover:
- add_notification: basic write, timestamp injection, lock fallback
- add_entry_notification: field mapping and risk calculation
- add_exit_notification: field mapping
- add_partial_exit_notification: field mapping
- add_cooling_notification, add_cooling_expired_notification
- add_manual_close_notification
- format_notification_message: all notification types (ENTRY, EXIT,
  PARTIAL_EXIT, COOLING, COOLING_EXPIRED, MANUAL_CLOSE, SYSTEM, unknown)
- get_pending_notifications: read + clear cycle
- get_daily_summary_data: V4 state structure parsing
- format_daily_summary: output formatting
- Queue rotation (sent list capped at 100)
- File queue read/write cycle
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from src.utils.notification_queue import (
    add_cooling_expired_notification,
    add_cooling_notification,
    add_entry_notification,
    add_exit_notification,
    add_manual_close_notification,
    add_notification,
    add_partial_exit_notification,
    format_daily_summary,
    format_notification_message,
    get_daily_summary_data,
    get_pending_notifications,
)

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def tmp_notification_file(tmp_path):
    """Override StateStore + NOTIFICATION_FILE to use a temporary path.

    Yields the StateStore-backed path (``data/state/ipc_queue/pending.json``
    under ``tmp_path``) so tests can read the on-disk payload directly.
    The legacy NOTIFICATION_FILE is also redirected so migration tests
    don't touch production.
    """
    from src.persistence.store import StateStore

    legacy = tmp_path / "telegram_notifications.json"
    store_file = tmp_path / "state" / "ipc_queue" / "pending.json"
    with (
        patch("src.utils.notification_queue._NQ_STORE", StateStore(tmp_path / "state")),
        patch("src.utils.notification_queue.NOTIFICATION_FILE", legacy),
    ):
        yield store_file


# =============================================================================
# add_notification tests
# =============================================================================


class TestAddNotification:
    """Tests for add_notification()."""

    def test_basic_add(self, tmp_notification_file):
        """Should write notification to file."""
        notif = {"type": "ENTRY", "portfolio": "SMART", "symbol": "AAPL"}
        result = add_notification(notif)
        assert result is True
        assert tmp_notification_file.exists()

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert len(data["pending"]) == 1
        assert data["pending"][0]["type"] == "ENTRY"

    def test_injects_timestamp(self, tmp_notification_file):
        """Should add timestamp if not provided."""
        notif = {"type": "EXIT", "portfolio": "CON", "symbol": "BTC-USD"}
        add_notification(notif)

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert "timestamp" in data["pending"][0]

    def test_preserves_existing_timestamp(self, tmp_notification_file):
        """Should not overwrite timestamp if already present."""
        notif = {
            "type": "ENTRY",
            "portfolio": "CARVER",
            "symbol": "MSFT",
            "timestamp": "2026-01-15T10:00:00",
        }
        add_notification(notif)

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert data["pending"][0]["timestamp"] == "2026-01-15T10:00:00"

    def test_multiple_additions(self, tmp_notification_file):
        """Multiple notifications should accumulate in pending."""
        for i in range(5):
            add_notification({"type": "SYSTEM", "message": f"msg {i}"})

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert len(data["pending"]) == 5

    def test_sent_rotation_caps_at_100(self, tmp_notification_file):
        """Sent list should be capped at 100 entries."""
        # Pre-populate with 120 sent entries via StateStore (handles dirs + schema).
        import src.utils.notification_queue as nq

        nq._NQ_STORE.write(
            nq._NQ_NAMESPACE,
            nq._KEY_PENDING,
            {"pending": [], "sent": [{"type": "OLD", "idx": i} for i in range(120)]},
            schema_version=nq._NQ_SCHEMA_VERSION,
        )

        add_notification({"type": "ENTRY", "symbol": "AAPL"})

        updated = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert len(updated["sent"]) <= 100

    def test_handles_corrupt_json(self, tmp_notification_file):
        """Should recover from corrupt JSON file."""
        tmp_notification_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_notification_file.write_text("not valid json", encoding="utf-8")

        result = add_notification({"type": "SYSTEM", "message": "test"})
        assert result is True

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert len(data["pending"]) == 1

    def test_creates_directory_if_missing(self, tmp_path):
        """Should create StateStore directory tree if it doesn't exist."""
        from src.persistence.store import StateStore

        deep_root = tmp_path / "sub" / "dir" / "state"
        with patch("src.utils.notification_queue._NQ_STORE", StateStore(deep_root)):
            result = add_notification({"type": "SYSTEM", "message": "test"})
            assert result is True
            assert (deep_root / "ipc_queue" / "pending.json").exists()


# =============================================================================
# add_entry_notification tests
# =============================================================================


class TestAddEntryNotification:
    """Tests for add_entry_notification()."""

    def test_basic_entry(self, tmp_notification_file):
        """Should create ENTRY notification with correct fields."""
        result = add_entry_notification(
            portfolio="SMART",
            symbol="AAPL",
            price=150.0,
            shares=10,
            direction="long",
            stop_loss=145.0,
            target=165.0,
            score=55,
            risk_reward=2.1,
            quality="EXCELLENT",
        )
        assert result is True

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        entry = data["pending"][0]
        assert entry["type"] == "ENTRY"
        assert entry["portfolio"] == "SMART"
        assert entry["symbol"] == "AAPL"
        assert entry["price"] == 150.0
        assert entry["shares"] == 10
        assert entry["direction"] == "long"
        assert entry["stop_loss"] == 145.0
        assert entry["target"] == 165.0
        assert entry["score"] == 55
        assert entry["risk_reward"] == 2.1
        assert entry["quality"] == "EXCELLENT"

    def test_risk_amount_calculation(self, tmp_notification_file):
        """Risk amount should be |price - stop_loss| * shares."""
        add_entry_notification(
            portfolio="CON",
            symbol="GOOGL",
            price=100.0,
            shares=20,
            direction="long",
            stop_loss=95.0,
        )

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        entry = data["pending"][0]
        assert entry["risk_amount"] == pytest.approx(100.0)  # |100-95| * 20

    def test_position_value_calculation(self, tmp_notification_file):
        """Position value should be price * shares."""
        add_entry_notification(
            portfolio="HYBRID",
            symbol="MSFT",
            price=350.0,
            shares=5,
            direction="long",
            stop_loss=340.0,
        )

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert data["pending"][0]["position_value"] == pytest.approx(1750.0)

    def test_portfolio_uppercased(self, tmp_notification_file):
        """Portfolio name should be uppercased."""
        add_entry_notification(
            portfolio="carver",
            symbol="AAPL",
            price=150.0,
            shares=10,
            direction="long",
            stop_loss=145.0,
        )

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert data["pending"][0]["portfolio"] == "CARVER"


# =============================================================================
# add_exit_notification tests
# =============================================================================


class TestAddExitNotification:
    """Tests for add_exit_notification()."""

    def test_basic_exit(self, tmp_notification_file):
        """Should create EXIT notification with correct fields."""
        result = add_exit_notification(
            portfolio="SMART",
            symbol="AAPL",
            pnl=25.50,
            pnl_pct=1.7,
            reason="TRAILING_STOP",
            entry_price=150.0,
            exit_price=152.55,
            direction="long",
            entry_time="2026-01-15T10:00:00",
        )
        assert result is True

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        ex = data["pending"][0]
        assert ex["type"] == "EXIT"
        assert ex["pnl"] == 25.50
        assert ex["pnl_pct"] == 1.7
        assert ex["reason"] == "TRAILING_STOP"
        assert ex["entry_price"] == 150.0
        assert ex["exit_price"] == 152.55

    def test_defaults(self, tmp_notification_file):
        """Should use default direction and empty entry_time."""
        add_exit_notification(
            portfolio="CON",
            symbol="BTC-USD",
            pnl=-10.0,
            pnl_pct=-0.5,
            reason="STOP_LOSS",
            entry_price=50000.0,
            exit_price=49750.0,
        )

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        ex = data["pending"][0]
        assert ex["direction"] == "long"
        assert ex["entry_time"] == ""


# =============================================================================
# add_partial_exit_notification tests
# =============================================================================


class TestAddPartialExitNotification:
    """Tests for add_partial_exit_notification()."""

    def test_basic_partial(self, tmp_notification_file):
        """Should create PARTIAL_EXIT notification."""
        result = add_partial_exit_notification(
            portfolio="SMART",
            symbol="AAPL",
            pnl_pct=2.5,
            shares_closed_pct=50.0,
            pnl=12.50,
        )
        assert result is True

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        notif = data["pending"][0]
        assert notif["type"] == "PARTIAL_EXIT"
        assert notif["pnl_pct"] == 2.5
        assert notif["shares_closed_pct"] == 50.0
        assert notif["pnl"] == 12.50

    def test_default_shares_pct(self, tmp_notification_file):
        """Default shares_closed_pct should be 50."""
        add_partial_exit_notification(
            portfolio="SMART",
            symbol="AAPL",
            pnl_pct=3.0,
        )

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert data["pending"][0]["shares_closed_pct"] == 50.0


# =============================================================================
# add_cooling / cooling_expired / manual_close notification tests
# =============================================================================


class TestSpecialNotifications:
    """Tests for cooling, cooling_expired, and manual_close notifications."""

    def test_cooling_notification(self, tmp_notification_file):
        result = add_cooling_notification(
            portfolio="CON",
            consecutive_losses=3,
            cooling_until="2026-01-15T12:30:00",
        )
        assert result is True

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        notif = data["pending"][0]
        assert notif["type"] == "COOLING"
        assert notif["portfolio"] == "CON"
        assert notif["consecutive_losses"] == 3
        assert notif["cooling_until"] == "2026-01-15T12:30:00"

    def test_cooling_expired_notification(self, tmp_notification_file):
        result = add_cooling_expired_notification(portfolio="hybrid")
        assert result is True

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        notif = data["pending"][0]
        assert notif["type"] == "COOLING_EXPIRED"
        assert notif["portfolio"] == "HYBRID"

    def test_manual_close_notification(self, tmp_notification_file):
        result = add_manual_close_notification(portfolio="carver", symbol="MSFT", pnl=-5.50)
        assert result is True

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        notif = data["pending"][0]
        assert notif["type"] == "MANUAL_CLOSE"
        assert notif["portfolio"] == "CARVER"
        assert notif["symbol"] == "MSFT"
        assert notif["pnl"] == -5.50


# =============================================================================
# get_pending_notifications tests
# =============================================================================


class TestGetPendingNotifications:
    """Tests for get_pending_notifications()."""

    def test_returns_pending_and_clears(self, tmp_notification_file):
        """Should return pending notifications and clear them."""
        add_notification({"type": "ENTRY", "symbol": "AAPL"})
        add_notification({"type": "EXIT", "symbol": "MSFT"})

        pending = get_pending_notifications()
        assert len(pending) == 2
        assert pending[0]["type"] == "ENTRY"
        assert pending[1]["type"] == "EXIT"

        # Pending should now be empty
        pending2 = get_pending_notifications()
        assert len(pending2) == 0

    def test_moves_to_sent(self, tmp_notification_file):
        """Pending notifications should move to sent."""
        add_notification({"type": "SYSTEM", "message": "test"})
        get_pending_notifications()

        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert len(data["pending"]) == 0
        assert len(data["sent"]) == 1
        assert data["sent"][0]["type"] == "SYSTEM"

    def test_empty_queue(self, tmp_notification_file):
        """Should return empty list for empty queue."""
        pending = get_pending_notifications()
        assert pending == []

    def test_nonexistent_file(self, tmp_notification_file):
        """Should return empty list if file doesn't exist."""
        # tmp_notification_file doesn't exist yet
        pending = get_pending_notifications()
        assert pending == []

    def test_sent_capped_at_100(self, tmp_notification_file):
        """Sent list should stay capped at 100 after get_pending."""
        import src.utils.notification_queue as nq

        # Pre-populate with 99 sent and 5 pending via StateStore.
        nq._NQ_STORE.write(
            nq._NQ_NAMESPACE,
            nq._KEY_PENDING,
            {
                "pending": [{"type": "NEW", "idx": i} for i in range(5)],
                "sent": [{"type": "OLD", "idx": i} for i in range(99)],
            },
            schema_version=nq._NQ_SCHEMA_VERSION,
        )

        pending = get_pending_notifications()
        assert len(pending) == 5

        updated = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert len(updated["sent"]) <= 100


# =============================================================================
# format_notification_message tests
# =============================================================================


class TestFormatNotificationMessage:
    """Tests for format_notification_message() - all notification types."""

    def test_entry_message(self):
        """ENTRY notification should format with price, shares, stop, etc."""
        notif = {
            "type": "ENTRY",
            "portfolio": "SMART",
            "symbol": "AAPL",
            "price": 150.0,
            "shares": 10,
            "direction": "long",
            "stop_loss": 145.0,
            "target": 165.0,
            "score": 55,
            "risk_reward": 2.1,
            "risk_amount": 50.0,
            "position_value": 1500.0,
            "quality": "EXCELLENT",
        }
        msg = format_notification_message(notif)
        assert "ENTRY LONG" in msg
        assert "SMART" in msg
        assert "AAPL" in msg
        assert "$150.00" in msg
        assert "Stop:" in msg
        assert "Target:" in msg
        assert "Scr:+55" in msg
        assert "R:R 2.1" in msg
        assert "Q:E" in msg
        assert "[US]" in msg

    def test_entry_crypto_symbol(self):
        """Crypto symbol should show [CR] market prefix."""
        notif = {
            "type": "ENTRY",
            "portfolio": "MAX",
            "symbol": "BTC-USD",
            "price": 50000.0,
            "shares": 0.02,
            "direction": "long",
            "stop_loss": 48000.0,
        }
        msg = format_notification_message(notif)
        assert "[CR]" in msg
        assert "BTC-USD" in msg

    def test_entry_european_symbol(self):
        """European symbol should show [EU] market prefix."""
        notif = {
            "type": "ENTRY",
            "portfolio": "CON",
            "symbol": "SAP.DE",
            "price": 180.0,
            "shares": 5,
            "direction": "long",
            "stop_loss": 175.0,
        }
        msg = format_notification_message(notif)
        assert "[EU]" in msg

    def test_entry_asian_symbol(self):
        """Asian symbol should show [AS] market prefix."""
        notif = {
            "type": "ENTRY",
            "portfolio": "HYBRID",
            "symbol": "9984.T",
            "price": 8000.0,
            "shares": 1,
            "direction": "long",
            "stop_loss": 7800.0,
        }
        msg = format_notification_message(notif)
        assert "[AS]" in msg

    def test_entry_short_direction(self):
        """Short entries should show SHORT direction."""
        notif = {
            "type": "ENTRY",
            "portfolio": "CARVER",
            "symbol": "SOXS",
            "price": 30.0,
            "shares": 50,
            "direction": "short",
            "stop_loss": 33.0,
        }
        msg = format_notification_message(notif)
        assert "ENTRY SHORT" in msg

    def test_exit_winning_trade(self):
        """Exit with positive P&L should show green emoji."""
        notif = {
            "type": "EXIT",
            "portfolio": "SMART",
            "symbol": "AAPL",
            "pnl": 25.50,
            "pnl_pct": 1.7,
            "reason": "TRAILING_STOP",
            "direction": "long",
            "timestamp": "2026-01-15T14:30:00",
        }
        msg = format_notification_message(notif)
        assert "EXIT LONG" in msg
        assert "$+25.50" in msg
        assert "+1.7%" in msg
        assert "Trailing Stop" in msg

    def test_exit_losing_trade(self):
        """Exit with negative P&L should show red emoji."""
        notif = {
            "type": "EXIT",
            "portfolio": "CON",
            "symbol": "MSFT",
            "pnl": -15.00,
            "pnl_pct": -1.5,
            "reason": "STOP_LOSS",
            "direction": "long",
            "timestamp": "2026-01-15T14:30:00",
        }
        msg = format_notification_message(notif)
        assert "$-15.00" in msg
        assert "-1.5%" in msg
        assert "Stop Loss" in msg

    def test_exit_eod_close_with_reason(self):
        """EOD close reason with details should parse inner text."""
        notif = {
            "type": "EXIT",
            "portfolio": "HYBRID",
            "symbol": "BA.L",
            "pnl": 5.00,
            "pnl_pct": 0.5,
            "reason": "EOD_CLOSE (EOD close (UK closes at 16:30))",
            "direction": "long",
            "timestamp": "2026-01-15T16:15:00",
        }
        msg = format_notification_message(notif)
        assert "Cierre EOD" in msg

    def test_exit_target_hit(self):
        """Target exit should show target emoji in reason."""
        notif = {
            "type": "EXIT",
            "portfolio": "CARVER",
            "symbol": "GOOGL",
            "pnl": 100.00,
            "pnl_pct": 3.0,
            "reason": "TARGET",
            "direction": "long",
            "timestamp": "2026-01-15T14:30:00",
        }
        msg = format_notification_message(notif)
        assert "Target" in msg

    def test_exit_with_hold_duration(self):
        """Exit with entry_time should show hold duration."""
        notif = {
            "type": "EXIT",
            "portfolio": "SMART",
            "symbol": "AAPL",
            "pnl": 10.00,
            "pnl_pct": 0.7,
            "reason": "TRAILING_STOP",
            "direction": "long",
            "timestamp": "2026-01-15T18:00:00",
            "entry_time": "2026-01-15T10:00:00",
        }
        msg = format_notification_message(notif)
        assert "Hold:" in msg

    def test_cooling_message(self):
        """COOLING notification formatting — UTC converted to Munich (CET/CEST)."""
        notif = {
            "type": "COOLING",
            "portfolio": "CON",
            "consecutive_losses": 3,
            # UTC 12:30 = Munich 13:30 (CET = UTC+1 in January)
            "cooling_until": "2026-01-15T12:30:00+00:00",
        }
        msg = format_notification_message(notif)
        assert "COOLING" in msg
        assert "CON" in msg
        assert "3" in msg
        assert "13:30" in msg  # Munich time (CET = UTC+1)

    def test_cooling_expired_message(self):
        """COOLING_EXPIRED notification formatting."""
        notif = {
            "type": "COOLING_EXPIRED",
            "portfolio": "HYBRID",
        }
        msg = format_notification_message(notif)
        assert "COOLING EXPIRED" in msg
        assert "HYBRID" in msg

    def test_partial_exit_message(self):
        """PARTIAL_EXIT notification formatting."""
        notif = {
            "type": "PARTIAL_EXIT",
            "portfolio": "SMART",
            "symbol": "AAPL",
            "pnl_pct": 2.5,
            "shares_closed_pct": 50,
            "pnl": 12.50,
        }
        msg = format_notification_message(notif)
        assert "PARTIAL EXIT" in msg
        assert "SMART" in msg
        assert "+2.5%" in msg
        assert "50%" in msg
        assert "$+12.50" in msg

    def test_manual_close_message(self):
        """MANUAL_CLOSE notification formatting."""
        notif = {
            "type": "MANUAL_CLOSE",
            "portfolio": "CARVER",
            "symbol": "MSFT",
            "pnl": -5.50,
        }
        msg = format_notification_message(notif)
        assert "MANUAL CLOSE" in msg
        assert "CARVER" in msg
        assert "MSFT" in msg
        assert "$-5.50" in msg

    def test_system_message(self):
        """SYSTEM notification formatting."""
        notif = {
            "type": "SYSTEM",
            "portfolio": "ALL",
            "message": "Kill switch activated",
        }
        msg = format_notification_message(notif)
        assert "ALL" in msg
        assert "Kill switch activated" in msg

    def test_unknown_type(self):
        """Unknown notification type should produce a fallback message."""
        notif = {
            "type": "WEIRD",
            "portfolio": "X",
            "symbol": "Y",
        }
        msg = format_notification_message(notif)
        assert "WEIRD" in msg
        assert "X" in msg

    def test_small_price_formatting(self):
        """Very small prices should use extended decimals."""
        notif = {
            "type": "ENTRY",
            "portfolio": "MAX",
            "symbol": "DOGE-USD",
            "price": 0.000025,
            "shares": 1000000,
            "direction": "long",
            "stop_loss": 0.000020,
        }
        msg = format_notification_message(notif)
        # Should use 8 decimal places for very small prices
        assert "0.0000" in msg

    def test_large_shares_formatting(self):
        """Large share counts should use K/M formatting."""
        notif = {
            "type": "ENTRY",
            "portfolio": "MAX",
            "symbol": "DOGE-USD",
            "price": 0.000025,
            "shares": 2000000,
            "direction": "long",
            "stop_loss": 0.000020,
        }
        msg = format_notification_message(notif)
        assert "2.0M" in msg

    def test_emerging_market_prefix(self):
        """Emerging market symbols should show [EM] prefix."""
        notif = {
            "type": "ENTRY",
            "portfolio": "CON",
            "symbol": "TCS.NS",
            "price": 3500.0,
            "shares": 1,
            "direction": "long",
            "stop_loss": 3400.0,
        }
        msg = format_notification_message(notif)
        assert "[EM]" in msg


# =============================================================================
# get_daily_summary_data tests
# =============================================================================


class TestGetDailySummaryData:
    """Tests for get_daily_summary_data() with V4 state structure."""

    def _make_v4_state(self, tmp_path, portfolios_data):
        """Helper to create V4-format state file."""
        state = {"portfolios": portfolios_data}
        state_file = tmp_path / "test_state.json"
        state_file.write_text(json.dumps(state), encoding="utf-8")
        return state_file

    def test_basic_summary(self, tmp_path):
        """Should parse V4 state and return summary for each portfolio."""
        today = datetime.now(tz=UTC).isoformat()
        state_file = self._make_v4_state(
            tmp_path,
            {
                "conservative": {
                    "equity": 10250.0,
                    "trades_history": [
                        {"pnl": 30.0, "exit_time": today},
                        {"pnl": -10.0, "exit_time": today},
                    ],
                },
                "hybrid": {
                    "equity": 9800.0,
                    "trades_history": [],
                },
            },
        )

        summary = get_daily_summary_data(state_file)
        assert summary is not None
        assert "conservative" in summary
        assert "hybrid" in summary

        con = summary["conservative"]
        assert con["equity"] == 10250.0
        assert con["wins"] == 1
        assert con["losses"] == 1
        assert con["today_pnl"] == pytest.approx(20.0)

    def test_empty_state(self, tmp_path):
        """Should handle empty portfolios."""
        state_file = self._make_v4_state(tmp_path, {})
        summary = get_daily_summary_data(state_file)
        assert summary is not None
        assert len(summary) == 0

    def test_nonexistent_file(self, tmp_path):
        """Should return None for nonexistent file."""
        state_file = tmp_path / "nonexistent.json"
        result = get_daily_summary_data(state_file)
        assert result is None

    def test_five_portfolios(self, tmp_path):
        """Should handle all 5 portfolios."""
        portfolios = {}
        for name in ["conservative", "hybrid", "smart", "carver", "max"]:
            portfolios[name] = {"equity": 10000.0, "trades_history": []}

        state_file = self._make_v4_state(tmp_path, portfolios)
        summary = get_daily_summary_data(state_file)
        assert len(summary) == 5

    def test_total_pnl_pct_calculation(self, tmp_path):
        """Total P&L % should be calculated from equity vs initial capital."""
        state_file = self._make_v4_state(
            tmp_path,
            {
                "smart": {
                    "equity": 10500.0,  # +5%
                    "trades_history": [],
                }
            },
        )

        summary = get_daily_summary_data(state_file)
        assert summary["smart"]["total_pnl_pct"] == pytest.approx(5.0)

    def test_v3_compatible_state(self, tmp_path):
        """Should also work with V3 state (no 'portfolios' key)."""
        # V3 format: portfolios at top level
        state = {
            "conservative": {"equity": 10100.0, "trades_history": []},
        }
        state_file = tmp_path / "v3_state.json"
        state_file.write_text(json.dumps(state), encoding="utf-8")

        summary = get_daily_summary_data(state_file)
        assert summary is not None
        assert "conservative" in summary

    def test_trades_from_different_days_excluded(self, tmp_path):
        """Trades from other days should not be included in today's summary."""
        state_file = self._make_v4_state(
            tmp_path,
            {
                "smart": {
                    "equity": 10000.0,
                    "trades_history": [
                        {"pnl": 100.0, "exit_time": "2025-01-01T12:00:00"},
                        {"pnl": -50.0, "exit_time": "2025-06-15T12:00:00"},
                    ],
                }
            },
        )

        summary = get_daily_summary_data(state_file)
        # No trades from today
        assert summary["smart"]["today_pnl"] == pytest.approx(0.0)
        assert summary["smart"]["wins"] == 0
        assert summary["smart"]["losses"] == 0


# =============================================================================
# format_daily_summary tests
# =============================================================================


class TestFormatDailySummary:
    """Tests for format_daily_summary()."""

    def test_basic_format(self):
        """Should produce formatted HTML message."""
        summary = {
            "conservative": {
                "name": "CONSERVATIVE",
                "today_pnl": 15.0,
                "today_pnl_pct": 0.15,
                "wins": 2,
                "losses": 1,
                "equity": 10015.0,
                "total_pnl_pct": 0.15,
            },
            "smart": {
                "name": "SMART",
                "today_pnl": -5.0,
                "today_pnl_pct": -0.05,
                "wins": 0,
                "losses": 1,
                "equity": 9995.0,
                "total_pnl_pct": -0.05,
            },
        }

        msg = format_daily_summary(summary)
        assert "RESUMEN" in msg
        assert "CON" in msg
        assert "SMART" in msg
        assert "Mejor" in msg

    def test_all_portfolios_present(self):
        """All 5 portfolios should appear when present in summary."""
        summary = {}
        for name in ["conservative", "hybrid", "smart", "carver", "max"]:
            summary[name] = {
                "name": name.upper(),
                "today_pnl": 0.0,
                "today_pnl_pct": 0.0,
                "wins": 0,
                "losses": 0,
                "equity": 10000.0,
                "total_pnl_pct": 0.0,
            }

        msg = format_daily_summary(summary)
        assert "CON" in msg
        assert "HYBRID" in msg
        assert "SMART" in msg
        assert "CARVER" in msg
        assert "MAX" in msg


# =============================================================================
# Full queue read/write cycle test
# =============================================================================


class TestQueueCycle:
    """Integration test: write -> read -> verify cleared -> write again."""

    def test_full_cycle(self, tmp_notification_file):
        """Full cycle: add, retrieve, verify empty, add again."""
        # Add 3 notifications
        add_entry_notification("CON", "AAPL", 150.0, 10, "long", 145.0)
        add_exit_notification("SMART", "MSFT", 20.0, 1.3, "TARGET", 340.0, 344.4)
        add_partial_exit_notification("HYBRID", "BTC-USD", 2.0, 50.0, 10.0)

        # Retrieve all
        pending = get_pending_notifications()
        assert len(pending) == 3
        assert pending[0]["type"] == "ENTRY"
        assert pending[1]["type"] == "EXIT"
        assert pending[2]["type"] == "PARTIAL_EXIT"

        # Verify empty
        pending2 = get_pending_notifications()
        assert len(pending2) == 0

        # Add another notification
        add_cooling_notification("CARVER", 3, "2026-01-15T12:00:00")
        pending3 = get_pending_notifications()
        assert len(pending3) == 1
        assert pending3[0]["type"] == "COOLING"

        # Verify sent list accumulated
        data = json.loads(tmp_notification_file.read_text(encoding="utf-8"))
        assert len(data["sent"]) == 4  # 3 + 1


# =============================================================================
# TOCTOU atomicity tests
# =============================================================================


@pytest.fixture
def tmp_unsent_store(tmp_path):
    """Redirect the StateStore for unsent queue tests.

    Yields the StateStore-backed ``unsent.json`` path under ``tmp_path``.
    """
    from src.persistence.store import StateStore

    legacy = tmp_path / "unsent_notifications.json"
    store_file = tmp_path / "state" / "ipc_queue" / "unsent.json"
    with (
        patch("src.utils.notification_queue._NQ_STORE", StateStore(tmp_path / "state")),
        patch("src.utils.notification_queue.UNSENT_FILE", legacy),
    ):
        yield store_file


class TestUnsentNotificationsAtomic:
    """Verify unsent notification read+clear is atomic under single lock."""

    def test_notification_queue_atomic(self, tmp_unsent_store):
        """get_unsent_notifications reads and clears atomically."""
        from datetime import UTC, datetime

        import src.utils.notification_queue as nq

        now = datetime.now(tz=UTC).isoformat()
        nq._NQ_STORE.write(
            nq._NQ_NAMESPACE,
            nq._KEY_UNSENT,
            {
                "items": [
                    {"message": "Test msg 1", "failed_at": now},
                    {"message": "Test msg 2", "failed_at": now},
                ]
            },
            schema_version=nq._NQ_SCHEMA_VERSION,
        )

        result = nq.get_unsent_notifications()
        assert len(result) == 2
        assert result[0]["message"] == "Test msg 1"
        assert result[1]["message"] == "Test msg 2"

        # Store has been cleared (items list empty)
        stored = nq._NQ_STORE.read(
            nq._NQ_NAMESPACE, nq._KEY_UNSENT, schema_version=nq._NQ_SCHEMA_VERSION
        )
        assert stored == {"items": []}

    def test_notification_queue_atomic_empty_file(self, tmp_unsent_store):
        """Empty unsent queue returns empty list without error."""
        import src.utils.notification_queue as nq

        nq._NQ_STORE.write(
            nq._NQ_NAMESPACE,
            nq._KEY_UNSENT,
            {"items": []},
            schema_version=nq._NQ_SCHEMA_VERSION,
        )
        assert nq.get_unsent_notifications() == []

    def test_notification_queue_atomic_stale_filtered(self, tmp_unsent_store):
        """Stale notifications (>1h) are filtered out, fresh ones returned."""
        from datetime import timedelta

        import src.utils.notification_queue as nq

        now = datetime.now(tz=UTC)
        old = (now - timedelta(hours=2)).isoformat()
        fresh = now.isoformat()

        nq._NQ_STORE.write(
            nq._NQ_NAMESPACE,
            nq._KEY_UNSENT,
            {
                "items": [
                    {"message": "Old msg", "failed_at": old},
                    {"message": "Fresh msg", "failed_at": fresh},
                ]
            },
            schema_version=nq._NQ_SCHEMA_VERSION,
        )

        result = nq.get_unsent_notifications()
        assert len(result) == 1
        assert result[0]["message"] == "Fresh msg"

        # Store cleared regardless of stale entries.
        stored = nq._NQ_STORE.read(
            nq._NQ_NAMESPACE, nq._KEY_UNSENT, schema_version=nq._NQ_SCHEMA_VERSION
        )
        assert stored == {"items": []}
