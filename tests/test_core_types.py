"""
Tests for src.core.types - Position, Trade, PortfolioSnapshot, ExitDecision.

Golden-value tests for P&L calculations, MAE/MFE tracking, and __post_init__.
"""

from datetime import datetime

import pytest

from src.core.types import ExitDecision, ExitReason, PortfolioSnapshot, Position, Trade

# =============================================================================
# ExitDecision
# =============================================================================


class TestExitDecision:
    def test_no_exit(self):
        d = ExitDecision(should_exit=False)
        assert not d.should_exit
        assert d.exit_reason is None
        assert d.exit_price is None
        assert not d.is_partial
        assert d.partial_shares == 0.0

    def test_full_exit(self):
        d = ExitDecision(should_exit=True, exit_reason="STOP_LOSS", exit_price=99.0)
        assert d.should_exit
        assert d.exit_reason == "STOP_LOSS"
        assert d.exit_price == 99.0
        assert not d.is_partial

    def test_partial_exit(self):
        d = ExitDecision(
            should_exit=True,
            exit_reason="PARTIAL_PROFIT",
            exit_price=110.0,
            is_partial=True,
            partial_shares=50.0,
        )
        assert d.is_partial
        assert d.partial_shares == 50.0


class TestExitReason:
    def test_all_reasons_are_strings(self):
        for reason in ExitReason:
            assert isinstance(reason.value, str)

    def test_canonical_reasons(self):
        expected = {
            "STOP_LOSS",
            "TRAILING_STOP",
            "TARGET",
            "TIME_EXIT",
            "PARTIAL_PROFIT",
            "EOD_CLOSE",
            "SIGNAL_EXIT",
            "MANUAL",
            # Overnight holding strategy exits (2026-01-31)
            "FRIDAY_CLOSE",
            "PROTECTIVE_CLOSE",
        }
        actual = {r.value for r in ExitReason}
        assert actual == expected


# =============================================================================
# Position - __post_init__
# =============================================================================


class TestPositionInit:
    def test_derived_fields_set_from_entry_price(self):
        """__post_init__ should set current/highest/lowest to entry_price."""
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=100,
            stop_loss=145.0,
            target=160.0,
        )
        assert p.current_price == 150.0
        assert p.highest_price == 150.0
        assert p.lowest_price == 150.0
        assert p.initial_shares == 100
        assert p.original_shares == 100

    def test_explicit_prices_preserved(self):
        """If explicit prices are > 0, __post_init__ should keep them."""
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=100,
            stop_loss=145.0,
            target=160.0,
            current_price=155.0,
            highest_price=158.0,
            lowest_price=148.0,
        )
        assert p.current_price == 155.0
        assert p.highest_price == 158.0
        assert p.lowest_price == 148.0

    def test_initial_shares_alias(self):
        """initial_shares and original_shares are both set from shares."""
        p = Position(
            symbol="BTC-USD",
            direction="long",
            entry_price=50000.0,
            shares=0.5,
            stop_loss=48000.0,
            target=55000.0,
        )
        assert p.initial_shares == 0.5
        assert p.original_shares == 0.5

    def test_optional_time_fields(self):
        """Both entry_time and entry_bar can be None (for unit tests)."""
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            shares=10,
            stop_loss=95.0,
            target=110.0,
        )
        assert p.entry_time is None
        assert p.entry_bar is None

    def test_entry_time_set(self):
        now = datetime(2026, 1, 27, 10, 0, 0)
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            shares=10,
            stop_loss=95.0,
            target=110.0,
            entry_time=now,
        )
        assert p.entry_time == now

    def test_entry_bar_set(self):
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            shares=10,
            stop_loss=95.0,
            target=110.0,
            entry_bar=42,
        )
        assert p.entry_bar == 42


# =============================================================================
# Position - P&L Calculations (Golden Values)
# =============================================================================


class TestPositionPnL:
    """Golden-value tests: exact P&L outputs for known inputs."""

    # --- get_pnl() ---
    @pytest.mark.parametrize(
        "direction,entry,shares,price,expected_pnl",
        [
            # Long positions
            ("long", 100.0, 10, 110.0, 100.0),  # +10%
            ("long", 100.0, 10, 90.0, -100.0),  # -10%
            ("long", 100.0, 10, 100.0, 0.0),  # flat
            ("long", 50000.0, 0.1, 55000.0, 500.0),  # BTC long
            ("long", 50000.0, 0.1, 45000.0, -500.0),  # BTC long loss
            # Short positions
            ("short", 100.0, 10, 90.0, 100.0),  # short profit
            ("short", 100.0, 10, 110.0, -100.0),  # short loss
            ("short", 100.0, 10, 100.0, 0.0),  # short flat
        ],
    )
    def test_get_pnl_golden(self, direction, entry, shares, price, expected_pnl):
        p = Position(
            symbol="TEST",
            direction=direction,
            entry_price=entry,
            shares=shares,
            stop_loss=entry * 0.95,
            target=entry * 1.10,
        )
        assert p.get_pnl(price) == pytest.approx(expected_pnl)

    # --- get_pnl_pct() ---
    @pytest.mark.parametrize(
        "direction,entry,price,expected_pct",
        [
            ("long", 100.0, 110.0, 10.0),
            ("long", 100.0, 90.0, -10.0),
            ("long", 100.0, 100.0, 0.0),
            ("long", 200.0, 210.0, 5.0),
            ("short", 100.0, 90.0, 10.0),
            ("short", 100.0, 110.0, -10.0),
            ("short", 100.0, 100.0, 0.0),
        ],
    )
    def test_get_pnl_pct_golden(self, direction, entry, price, expected_pct):
        p = Position(
            symbol="TEST",
            direction=direction,
            entry_price=entry,
            shares=10,
            stop_loss=entry * 0.95,
            target=entry * 1.10,
        )
        assert p.get_pnl_pct(price) == pytest.approx(expected_pct)

    def test_get_pnl_pct_zero_entry(self):
        """Zero entry price should return 0% (no division by zero)."""
        p = Position(
            symbol="TEST",
            direction="long",
            entry_price=0.0,
            shares=10,
            stop_loss=0.0,
            target=0.0,
        )
        assert p.get_pnl_pct(100.0) == 0.0


# =============================================================================
# Position - MAE/MFE Tracking
# =============================================================================


class TestPositionMAEMFE:
    def test_long_mfe_tracks_highest(self):
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            shares=10,
            stop_loss=95.0,
            target=110.0,
        )
        p.update_mae_mfe(105.0)
        assert p.mfe == pytest.approx(5.0)
        assert p.mae == pytest.approx(0.0)

        p.update_mae_mfe(108.0)
        assert p.mfe == pytest.approx(8.0)  # Higher

        p.update_mae_mfe(106.0)
        assert p.mfe == pytest.approx(8.0)  # Still 8% (high watermark)

    def test_long_mae_tracks_lowest(self):
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            shares=10,
            stop_loss=95.0,
            target=110.0,
        )
        p.update_mae_mfe(97.0)
        assert p.mae == pytest.approx(-3.0)

        p.update_mae_mfe(95.0)
        assert p.mae == pytest.approx(-5.0)  # Worse

        p.update_mae_mfe(98.0)
        assert p.mae == pytest.approx(-5.0)  # Still -5% (low watermark)

    def test_short_mfe_tracks_down_moves(self):
        """For shorts, MFE = entry went down (price dropped = profit)."""
        p = Position(
            symbol="TEST",
            direction="short",
            entry_price=100.0,
            shares=10,
            stop_loss=105.0,
            target=90.0,
        )
        p.update_mae_mfe(95.0)
        assert p.mfe == pytest.approx(5.0)  # Price dropped 5% = short profit

    def test_short_mae_tracks_up_moves(self):
        """For shorts, MAE = price went up (short loss)."""
        p = Position(
            symbol="TEST",
            direction="short",
            entry_price=100.0,
            shares=10,
            stop_loss=105.0,
            target=90.0,
        )
        p.update_mae_mfe(103.0)
        assert p.mae == pytest.approx(-3.0)  # Price up 3% = short adverse

    def test_zero_entry_price_no_crash(self):
        p = Position(
            symbol="TEST",
            direction="long",
            entry_price=0.0,
            shares=10,
            stop_loss=0.0,
            target=0.0,
        )
        p.update_mae_mfe(100.0)  # Should not crash
        assert p.mae == 0.0
        assert p.mfe == 0.0


# =============================================================================
# Position - Price Tracking
# =============================================================================


class TestPositionPriceTracking:
    def test_update_price_tracking(self):
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            shares=10,
            stop_loss=95.0,
            target=110.0,
        )
        p.update_price_tracking(105.0)
        assert p.current_price == 105.0
        assert p.highest_price == 105.0
        assert p.lowest_price == 100.0  # Entry price from __post_init__

        p.update_price_tracking(98.0)
        assert p.current_price == 98.0
        assert p.highest_price == 105.0  # Unchanged
        assert p.lowest_price == 98.0  # New low

    def test_price_tracking_updates_mae_mfe(self):
        """update_price_tracking also calls update_mae_mfe."""
        p = Position(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            shares=10,
            stop_loss=95.0,
            target=110.0,
        )
        p.update_price_tracking(108.0)
        assert p.mfe == pytest.approx(8.0)

        p.update_price_tracking(96.0)
        assert p.mae == pytest.approx(-4.0)


# =============================================================================
# Trade dataclass
# =============================================================================


class TestTrade:
    def test_basic_trade(self):
        t = Trade(
            symbol="AAPL",
            direction="long",
            entry_price=100.0,
            exit_price=110.0,
            shares=10,
            pnl=100.0,
            pnl_pct=10.0,
            exit_reason="TARGET",
        )
        assert t.pnl == 100.0
        assert t.pnl_pct == 10.0
        assert t.exit_reason == "TARGET"

    def test_trade_optional_fields(self):
        t = Trade(
            symbol="BTC-USD",
            direction="long",
            entry_price=50000.0,
            exit_price=55000.0,
            shares=0.1,
            pnl=500.0,
            pnl_pct=10.0,
            exit_reason="TRAILING_STOP",
            entry_commission=7.0,
            exit_commission=7.7,
            mae=-2.5,
            mfe=12.0,
            portfolio="SMART",
        )
        assert t.entry_commission == 7.0
        assert t.exit_commission == 7.7
        assert t.mae == -2.5
        assert t.mfe == 12.0
        assert t.portfolio == "SMART"


# =============================================================================
# PortfolioSnapshot
# =============================================================================


class TestPortfolioSnapshot:
    def test_defaults(self):
        s = PortfolioSnapshot(name="CON", equity=10000.0, cash=8000.0, num_positions=2)
        assert s.num_crypto == 0
        assert s.num_stocks == 0
        assert s.num_us_stocks == 0
        assert s.open_symbols == []
        assert s.recent_trades == []
        assert s.peak_equity == 0.0

    def test_populated(self):
        s = PortfolioSnapshot(
            name="SMART",
            equity=10500.0,
            cash=6000.0,
            num_positions=5,
            num_crypto=2,
            num_stocks=3,
            num_us_stocks=1,
            num_international=2,
            open_symbols=["AAPL", "BTC-USD", "SAP.DE", "TEF.MC", "ETH-USD"],
        )
        assert s.num_positions == 5
        assert len(s.open_symbols) == 5


# =============================================================================
# Property-based: P&L symmetry
# =============================================================================


class TestPositionProperties:
    """Mathematical invariants that must always hold."""

    @pytest.mark.parametrize("entry_price", [1.0, 50.0, 100.0, 50000.0])
    def test_pnl_sign_long(self, entry_price):
        """Long P&L positive when price > entry, negative when price < entry."""
        p = Position(
            symbol="T",
            direction="long",
            entry_price=entry_price,
            shares=1,
            stop_loss=0,
            target=0,
        )
        assert p.get_pnl(entry_price * 1.1) > 0
        assert p.get_pnl(entry_price * 0.9) < 0
        assert p.get_pnl(entry_price) == 0.0

    @pytest.mark.parametrize("entry_price", [1.0, 50.0, 100.0, 50000.0])
    def test_pnl_sign_short(self, entry_price):
        """Short P&L positive when price < entry, negative when price > entry."""
        p = Position(
            symbol="T",
            direction="short",
            entry_price=entry_price,
            shares=1,
            stop_loss=0,
            target=0,
        )
        assert p.get_pnl(entry_price * 0.9) > 0
        assert p.get_pnl(entry_price * 1.1) < 0
        assert p.get_pnl(entry_price) == 0.0

    @pytest.mark.parametrize("shares", [1, 10, 100, 0.001])
    def test_pnl_scales_with_shares(self, shares):
        """P&L should scale linearly with number of shares."""
        p = Position(
            symbol="T",
            direction="long",
            entry_price=100.0,
            shares=shares,
            stop_loss=0,
            target=0,
        )
        expected = (110.0 - 100.0) * shares
        assert p.get_pnl(110.0) == pytest.approx(expected)

    def test_mae_never_exceeds_mfe(self):
        """MAE should always be <= MFE (they track different directions)."""
        p = Position(
            symbol="T",
            direction="long",
            entry_price=100.0,
            shares=1,
            stop_loss=0,
            target=0,
        )
        for price in [105, 95, 110, 92, 108, 88]:
            p.update_mae_mfe(float(price))
        assert p.mae <= p.mfe

    def test_mfe_always_non_negative(self):
        """MFE starts at 0 and only goes up."""
        p = Position(
            symbol="T",
            direction="long",
            entry_price=100.0,
            shares=1,
            stop_loss=0,
            target=0,
        )
        for price in [99, 98, 97, 96, 95]:
            p.update_mae_mfe(float(price))
        assert p.mfe >= 0

    def test_mae_always_non_positive(self):
        """MAE starts at 0 and only goes down."""
        p = Position(
            symbol="T",
            direction="long",
            entry_price=100.0,
            shares=1,
            stop_loss=0,
            target=0,
        )
        for price in [101, 102, 103, 104, 105]:
            p.update_mae_mfe(float(price))
        assert p.mae <= 0


# =============================================================================
# Position.from_dict factory
# =============================================================================


class TestPositionFromDict:
    def test_basic_from_dict(self):
        """from_dict creates Position with correct field values."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 100,
            "stop_loss": 145.0,
            "target": 160.0,
            "entry_time": "2026-01-15T10:30:00",
        }
        p = Position.from_dict(data)
        assert p.symbol == "AAPL"
        assert p.direction == "long"
        assert p.entry_price == 150.0
        assert p.shares == 100
        assert p.stop_loss == 145.0
        assert p.target == 160.0
        assert p.entry_time == datetime(2026, 1, 15, 10, 30, 0)

    def test_unknown_fields_filtered(self):
        """Unknown keys in dict are silently dropped (forward compatibility)."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 100,
            "stop_loss": 145.0,
            "target": 160.0,
            "unknown_field": "should_be_ignored",
            "future_feature": 42,
        }
        p = Position.from_dict(data)
        assert p.symbol == "AAPL"
        assert not hasattr(p, "unknown_field")

    def test_optional_fields_default(self):
        """Missing optional fields get dataclass defaults."""
        data = {
            "symbol": "BTC-USD",
            "direction": "long",
            "entry_price": 50000.0,
            "shares": 0.5,
            "stop_loss": 48000.0,
            "target": 55000.0,
        }
        p = Position.from_dict(data)
        assert p.entry_time is None
        assert p.atr == 0.0
        assert p.signal_quality == ""
        assert p.mae == 0.0
        assert p.mfe == 0.0

    def test_datetime_parsing(self):
        """Datetime strings are parsed via fromisoformat."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 100,
            "stop_loss": 145.0,
            "target": 160.0,
            "entry_time": "2026-01-15T10:30:00",
            "last_reset_time": "2026-01-15T14:00:00",
        }
        p = Position.from_dict(data)
        assert p.entry_time == datetime(2026, 1, 15, 10, 30, 0)
        assert p.last_reset_time == datetime(2026, 1, 15, 14, 0, 0)

    def test_datetime_none_preserved(self):
        """None datetime values are preserved as None."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 100,
            "stop_loss": 145.0,
            "target": 160.0,
            "entry_time": None,
            "last_reset_time": None,
        }
        p = Position.from_dict(data)
        assert p.entry_time is None
        assert p.last_reset_time is None

    def test_datetime_already_parsed(self):
        """datetime objects pass through unchanged."""
        now = datetime(2026, 1, 15, 10, 30, 0)
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 100,
            "stop_loss": 145.0,
            "target": 160.0,
            "entry_time": now,
        }
        p = Position.from_dict(data)
        assert p.entry_time is now

    def test_invalid_datetime_becomes_none(self):
        """Invalid datetime strings become None."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 100,
            "stop_loss": 145.0,
            "target": 160.0,
            "entry_time": "not-a-date",
        }
        p = Position.from_dict(data)
        assert p.entry_time is None

    def test_post_init_runs(self):
        """__post_init__ should run after from_dict (derived fields set)."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 100,
            "stop_loss": 145.0,
            "target": 160.0,
        }
        p = Position.from_dict(data)
        # __post_init__ sets these from entry_price when <= 0
        assert p.current_price == 150.0
        assert p.highest_price == 150.0
        assert p.lowest_price == 150.0
        assert p.initial_shares == 100
        assert p.original_shares == 100

    def test_all_optional_fields(self):
        """from_dict handles all optional Position fields."""
        data = {
            "symbol": "SAP.DE",
            "direction": "long",
            "entry_price": 200.0,
            "shares": 5,
            "stop_loss": 195.0,
            "target": 210.0,
            "entry_time": "2026-01-15T09:00:00",
            "entry_commission": 2.5,
            "atr": 3.5,
            "current_price": 202.0,
            "highest_price": 205.0,
            "lowest_price": 199.0,
            "signal_quality": "EXCELLENT",
            "signal_score": 65.0,
            "partial_exit_done": True,
            "entry_volume_ratio": 1.8,
            "original_shares": 10,
            "mae": -1.5,
            "mfe": 2.5,
            "trailing_resets": 1,
            "trailing_holds": 2,
            "last_reset_time": "2026-01-15T12:00:00",
            "portfolio": "SMART",
            "is_crypto": False,
            "region": "EU",
        }
        p = Position.from_dict(data)
        assert p.entry_commission == 2.5
        assert p.atr == 3.5
        assert p.current_price == 202.0
        assert p.highest_price == 205.0
        assert p.lowest_price == 199.0
        assert p.signal_quality == "EXCELLENT"
        assert p.signal_score == 65.0
        assert p.partial_exit_done is True
        assert p.entry_volume_ratio == 1.8
        assert p.original_shares == 10
        assert p.mae == -1.5
        assert p.mfe == 2.5
        assert p.trailing_resets == 1
        assert p.trailing_holds == 2
        assert p.last_reset_time == datetime(2026, 1, 15, 12, 0, 0)
        assert p.portfolio == "SMART"
        assert p.is_crypto is False
        assert p.region == "EU"


# =============================================================================
# Trade.from_dict factory
# =============================================================================


class TestTradeFromDict:
    def test_basic_from_dict(self):
        """from_dict creates Trade with correct field values."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "exit_price": 160.0,
            "shares": 100,
            "pnl": 1000.0,
            "pnl_pct": 6.67,
            "exit_reason": "TARGET",
            "entry_time": "2026-01-15T10:30:00",
            "exit_time": "2026-01-16T14:00:00",
        }
        t = Trade.from_dict(data)
        assert t.symbol == "AAPL"
        assert t.direction == "long"
        assert t.entry_price == 150.0
        assert t.exit_price == 160.0
        assert t.shares == 100
        assert t.pnl == 1000.0
        assert t.pnl_pct == 6.67
        assert t.exit_reason == "TARGET"
        assert t.entry_time == datetime(2026, 1, 15, 10, 30, 0)
        assert t.exit_time == datetime(2026, 1, 16, 14, 0, 0)

    def test_unknown_fields_filtered(self):
        """Unknown keys in dict are silently dropped."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "exit_price": 160.0,
            "shares": 100,
            "pnl": 1000.0,
            "pnl_pct": 6.67,
            "exit_reason": "TARGET",
            "unknown_field": "ignored",
        }
        t = Trade.from_dict(data)
        assert t.symbol == "AAPL"
        assert not hasattr(t, "unknown_field")

    def test_optional_fields_default(self):
        """Missing optional fields get dataclass defaults."""
        data = {
            "symbol": "BTC-USD",
            "direction": "long",
            "entry_price": 50000.0,
            "exit_price": 55000.0,
            "shares": 0.1,
            "pnl": 500.0,
            "pnl_pct": 10.0,
            "exit_reason": "TRAILING_STOP",
        }
        t = Trade.from_dict(data)
        assert t.entry_time is None
        assert t.exit_time is None
        assert t.entry_commission == 0.0
        assert t.exit_commission == 0.0
        assert t.mae == 0.0
        assert t.mfe == 0.0
        assert t.is_partial is False
        assert t.position_id == ""

    def test_datetime_parsing(self):
        """Datetime strings are parsed via fromisoformat."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "exit_price": 160.0,
            "shares": 100,
            "pnl": 1000.0,
            "pnl_pct": 6.67,
            "exit_reason": "TARGET",
            "entry_time": "2026-01-15T10:30:00",
            "exit_time": "2026-01-16T14:00:00",
        }
        t = Trade.from_dict(data)
        assert t.entry_time == datetime(2026, 1, 15, 10, 30, 0)
        assert t.exit_time == datetime(2026, 1, 16, 14, 0, 0)

    def test_datetime_none_preserved(self):
        """None datetime values are preserved as None."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "exit_price": 160.0,
            "shares": 100,
            "pnl": 1000.0,
            "pnl_pct": 6.67,
            "exit_reason": "TARGET",
            "entry_time": None,
            "exit_time": None,
        }
        t = Trade.from_dict(data)
        assert t.entry_time is None
        assert t.exit_time is None

    def test_all_optional_fields(self):
        """from_dict handles all optional Trade fields."""
        data = {
            "symbol": "SAP.DE",
            "direction": "long",
            "entry_price": 200.0,
            "exit_price": 210.0,
            "shares": 5,
            "pnl": 50.0,
            "pnl_pct": 5.0,
            "exit_reason": "TRAILING_STOP",
            "entry_time": "2026-01-15T09:00:00",
            "exit_time": "2026-01-16T16:00:00",
            "entry_commission": 2.5,
            "exit_commission": 2.8,
            "signal_quality": "EXCELLENT",
            "signal_score": 65.0,
            "mae": -1.5,
            "mfe": 7.0,
            "portfolio": "CARVER",
            "is_crypto": False,
            "region": "EU",
            "is_partial": True,
            "position_id": "SAP.DE_2026-01-15T09:00:00",
        }
        t = Trade.from_dict(data)
        assert t.entry_commission == 2.5
        assert t.exit_commission == 2.8
        assert t.signal_quality == "EXCELLENT"
        assert t.signal_score == 65.0
        assert t.mae == -1.5
        assert t.mfe == 7.0
        assert t.portfolio == "CARVER"
        assert t.is_crypto is False
        assert t.region == "EU"
        assert t.is_partial is True
        assert t.position_id == "SAP.DE_2026-01-15T09:00:00"

    def test_invalid_datetime_becomes_none(self):
        """Invalid datetime strings become None."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "exit_price": 160.0,
            "shares": 100,
            "pnl": 1000.0,
            "pnl_pct": 6.67,
            "exit_reason": "TARGET",
            "entry_time": "bad-date",
            "exit_time": "also-bad",
        }
        t = Trade.from_dict(data)
        assert t.entry_time is None
        assert t.exit_time is None
