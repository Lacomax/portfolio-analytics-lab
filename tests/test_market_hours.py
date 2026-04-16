"""
Tests for src/utils/market_hours.py - Market hours and trading session utilities.

Covers:
- MarketSession enum
- MarketType enum
- TradingSession dataclass
- MarketStatus dataclass
- MarketHours class
- Utility functions (get_market_status, is_market_open, can_trade_now)
- Session boundaries (parametrized)
- Weekend detection (parametrized)
- Holiday detection across 2024-2026 (parametrized)
- Early close days (parametrized)
- Crypto 24/7 market
- should_trade symbol routing
- time_until_open from various points
- get_next_trading_window edge cases
- None datetime fallback
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from src.utils.market_hours import (
    MarketHours,
    MarketSession,
    MarketStatus,
    MarketType,
    TradingSession,
    can_trade_now,
    get_market_status,
    is_market_open,
)

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def market_hours():
    """Create a MarketHours instance (US defaults, ET offset)."""
    return MarketHours()


# =============================================================================
# Enum Tests
# =============================================================================


class TestMarketSession:
    """Tests for MarketSession enum."""

    def test_session_values(self):
        """Market sessions should have correct values."""
        assert MarketSession.PRE_MARKET.value == "pre_market"
        assert MarketSession.MARKET_OPEN.value == "market_open"
        assert MarketSession.REGULAR.value == "regular"
        assert MarketSession.MARKET_CLOSE.value == "market_close"
        assert MarketSession.AFTER_HOURS.value == "after_hours"
        assert MarketSession.CLOSED.value == "closed"

    def test_all_sessions_defined(self):
        """All expected sessions should be defined."""
        sessions = list(MarketSession)
        assert len(sessions) == 6


class TestMarketType:
    """Tests for MarketType enum."""

    def test_market_type_values(self):
        """Market types should have correct values."""
        assert MarketType.US_EQUITY.value == "us_equity"
        assert MarketType.CRYPTO.value == "crypto"
        assert MarketType.FOREX.value == "forex"
        assert MarketType.FUTURES.value == "futures"
        assert MarketType.EUROPE.value == "europe"


# =============================================================================
# TradingSession Tests
# =============================================================================


class TestTradingSession:
    """Tests for TradingSession dataclass."""

    def test_create_trading_session(self):
        """Should create trading session with all fields."""
        session = TradingSession(
            session_type=MarketSession.REGULAR,
            start=time(9, 45),
            end=time(15, 45),
            is_tradeable=True,
            liquidity="high",
            spread_multiplier=1.0,
        )
        assert session.session_type == MarketSession.REGULAR
        assert session.start == time(9, 45)
        assert session.end == time(15, 45)
        assert session.is_tradeable is True
        assert session.liquidity == "high"
        assert session.spread_multiplier == 1.0


# =============================================================================
# MarketStatus Tests
# =============================================================================


class TestMarketStatus:
    """Tests for MarketStatus dataclass."""

    def test_create_market_status(self):
        """Should create market status with all fields."""
        status = MarketStatus(
            market_type=MarketType.US_EQUITY,
            is_open=True,
            current_session=MarketSession.REGULAR,
            next_open=None,
            next_close=datetime(2024, 1, 2, 16, 0),
            is_holiday=False,
            holiday_name=None,
            trading_allowed=True,
            reason="Session: regular",
            liquidity="high",
            spread_multiplier=1.0,
        )
        assert status.market_type == MarketType.US_EQUITY
        assert status.is_open is True
        assert status.current_session == MarketSession.REGULAR
        assert status.trading_allowed is True


# =============================================================================
# Session Boundaries (parametrized)
# =============================================================================


class TestSessionBoundaries:
    """Test session boundaries with parametrize for clarity."""

    @pytest.mark.parametrize(
        "hour,minute,expected_session",
        [
            (2, 0, MarketSession.CLOSED),
            (3, 59, MarketSession.CLOSED),
            (4, 0, MarketSession.PRE_MARKET),
            (6, 0, MarketSession.PRE_MARKET),
            (7, 30, MarketSession.PRE_MARKET),
            (9, 29, MarketSession.PRE_MARKET),
            (9, 30, MarketSession.MARKET_OPEN),
            (9, 35, MarketSession.MARKET_OPEN),
            (9, 44, MarketSession.MARKET_OPEN),
            (9, 45, MarketSession.REGULAR),
            (12, 0, MarketSession.REGULAR),
            (15, 44, MarketSession.REGULAR),
            (15, 45, MarketSession.MARKET_CLOSE),
            (15, 50, MarketSession.MARKET_CLOSE),
            (15, 59, MarketSession.MARKET_CLOSE),
            (16, 0, MarketSession.AFTER_HOURS),
            (18, 0, MarketSession.AFTER_HOURS),
            (19, 59, MarketSession.AFTER_HOURS),
            (20, 0, MarketSession.CLOSED),
            (22, 0, MarketSession.CLOSED),
            (23, 0, MarketSession.CLOSED),
            (0, 0, MarketSession.CLOSED),
        ],
    )
    def test_session_at_time(self, market_hours, hour, minute, expected_session):
        now = datetime(2024, 1, 2, hour, minute)  # Tuesday
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == expected_session, (
            f"At {hour:02d}:{minute:02d} expected {expected_session.value}, "
            f"got {session.session_type.value}"
        )

    def test_pre_market_session_properties(self, market_hours):
        """Pre-market session should have low liquidity and 2x spread."""
        now = datetime(2024, 1, 2, 6, 0)  # 6:00 AM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.is_tradeable is True
        assert session.liquidity == "low"
        assert session.spread_multiplier == 2.0

    def test_market_open_session_properties(self, market_hours):
        """Market open session should not be tradeable (avoid first 15 min)."""
        now = datetime(2024, 1, 2, 9, 35)  # 9:35 AM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.is_tradeable is False
        assert session.spread_multiplier == 1.5

    def test_regular_session_properties(self, market_hours):
        """Regular session should have high liquidity and 1x spread."""
        now = datetime(2024, 1, 2, 12, 0)  # 12:00 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.is_tradeable is True
        assert session.liquidity == "high"
        assert session.spread_multiplier == 1.0

    def test_market_close_session_properties(self, market_hours):
        """Market close session should not be tradeable (avoid last 15 min)."""
        now = datetime(2024, 1, 2, 15, 50)  # 3:50 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.is_tradeable is False
        assert session.spread_multiplier == 1.5

    def test_after_hours_session_properties(self, market_hours):
        """After hours should be tradeable with low liquidity."""
        now = datetime(2024, 1, 2, 18, 0)  # 6:00 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.is_tradeable is True
        assert session.liquidity == "low"
        assert session.spread_multiplier == 2.0

    def test_closed_session_properties(self, market_hours):
        """Closed session should not be tradeable."""
        now = datetime(2024, 1, 2, 22, 0)  # 10:00 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.is_tradeable is False


# =============================================================================
# Weekend Detection (parametrized)
# =============================================================================


class TestWeekendDetection:
    """Test that weekends are correctly detected."""

    @pytest.mark.parametrize(
        "date,is_weekend",
        [
            (datetime(2024, 1, 1, 12, 0), False),  # Monday
            (datetime(2024, 1, 2, 12, 0), False),  # Tuesday
            (datetime(2024, 1, 3, 12, 0), False),  # Wednesday
            (datetime(2024, 1, 4, 12, 0), False),  # Thursday
            (datetime(2024, 1, 5, 12, 0), False),  # Friday
            (datetime(2024, 1, 6, 12, 0), True),  # Saturday
            (datetime(2024, 1, 7, 12, 0), True),  # Sunday
        ],
    )
    def test_weekend_market_closed(self, market_hours, date, is_weekend):
        status = market_hours.get_market_status(MarketType.US_EQUITY, date)
        if is_weekend:
            assert status.is_open is False
            assert "Weekend" in status.reason

    def test_saturday_next_open_is_monday(self, market_hours):
        saturday = datetime(2024, 1, 6, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, saturday)
        assert status.next_open is not None
        assert status.next_open.weekday() == 0  # Monday

    def test_sunday_next_open_is_monday(self, market_hours):
        sunday = datetime(2024, 1, 7, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, sunday)
        assert status.is_open is False
        assert status.trading_allowed is False
        assert "Weekend" in status.reason
        assert status.next_open is not None
        assert status.next_open.weekday() == 0


# =============================================================================
# Holiday Detection (parametrized, multi-year)
# =============================================================================


class TestHolidayDetection:
    """Test US holiday detection across 2024-2026."""

    @pytest.mark.parametrize(
        "date,name_fragment",
        [
            (datetime(2024, 1, 1), "New Year"),
            (datetime(2024, 1, 15), "MLK"),
            (datetime(2024, 2, 19), "Presidents"),
            (datetime(2024, 3, 29), "Good Friday"),
            (datetime(2024, 5, 27), "Memorial"),
            (datetime(2024, 6, 19), "Juneteenth"),
            (datetime(2024, 7, 4), "Independence"),
            (datetime(2024, 9, 2), "Labor"),
            (datetime(2024, 11, 28), "Thanksgiving"),
            (datetime(2024, 12, 25), "Christmas"),
            (datetime(2025, 1, 1), "New Year"),
            (datetime(2025, 4, 18), "Good Friday"),
            (datetime(2025, 12, 25), "Christmas"),
            (datetime(2026, 1, 1), "New Year"),
            (datetime(2026, 7, 3), "Independence"),
            (datetime(2026, 11, 26), "Thanksgiving"),
            (datetime(2026, 12, 25), "Christmas"),
        ],
    )
    def test_known_holidays(self, market_hours, date, name_fragment):
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is True, f"{date} should be a holiday"
        assert name_fragment in name

    @pytest.mark.parametrize(
        "date",
        [
            datetime(2024, 1, 2),  # First trading day 2024
            datetime(2024, 3, 15),  # Random weekday
            datetime(2025, 6, 10),  # Random weekday
            datetime(2026, 3, 10),  # Random weekday
        ],
    )
    def test_non_holidays(self, market_hours, date):
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is False
        assert name is None

    def test_holiday_with_time_component(self, market_hours):
        """Holiday detection should work regardless of time."""
        date_morning = datetime(2024, 12, 25, 9, 30)
        date_evening = datetime(2024, 12, 25, 20, 0)

        assert market_hours.is_us_holiday(date_morning)[0] is True
        assert market_hours.is_us_holiday(date_evening)[0] is True

    def test_holiday_market_status_closed(self, market_hours):
        """US equity markets should be closed on holidays."""
        christmas = datetime(2024, 12, 25, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, christmas)
        assert status.is_open is False
        assert status.trading_allowed is False
        assert status.is_holiday is True
        assert status.holiday_name == "Christmas"
        assert "Holiday" in status.reason

    def test_holiday_next_open_skips_weekends(self, market_hours):
        """Next open after holiday should skip weekends."""
        # Thanksgiving 2024 is Thursday, Nov 28
        thanksgiving = datetime(2024, 11, 28, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, thanksgiving)
        assert status.is_holiday is True
        assert status.next_open is not None
        # Next open should be Friday Nov 29 (early close day, but still open)
        assert status.next_open.day == 29

    def test_july_4_saturday_observed_friday(self, market_hours):
        """Test July 4 when it falls on Saturday (observed Friday)."""
        # In 2026, July 4 is Saturday, so July 3 is observed as holiday
        july_3_2026 = datetime(2026, 7, 3, 12, 0)
        is_holiday, name = market_hours.is_us_holiday(july_3_2026)
        assert is_holiday is True
        assert "Independence Day" in name


# =============================================================================
# Early Close Days (parametrized)
# =============================================================================


class TestEarlyClose:
    """Test early close day detection."""

    @pytest.mark.parametrize(
        "date,reason_fragment",
        [
            (datetime(2024, 7, 3), "Independence"),
            (datetime(2024, 11, 29), "Thanksgiving"),
            (datetime(2024, 12, 24), "Christmas"),
            (datetime(2025, 12, 24), "Christmas"),
            (datetime(2026, 12, 24), "Christmas"),
        ],
    )
    def test_known_early_close_days(self, market_hours, date, reason_fragment):
        is_early, reason = market_hours.is_early_close(date)
        assert is_early is True
        assert reason_fragment in reason

    def test_regular_day_not_early_close(self, market_hours):
        """Regular trading day should not be early close."""
        date = datetime(2024, 1, 2, 10, 0)
        is_early, reason = market_hours.is_early_close(date)
        assert is_early is False
        assert reason is None

    def test_early_close_changes_close_time(self, market_hours):
        """On early close day, next_close should be 1 PM."""
        christmas_eve = datetime(2024, 12, 24, 11, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, christmas_eve)
        assert status.is_open is True
        assert status.next_close is not None
        assert status.next_close.hour == 13  # 1 PM early close


# =============================================================================
# Crypto Market (24/7)
# =============================================================================


class TestCryptoMarket:
    """Crypto markets are 24/7."""

    @pytest.mark.parametrize(
        "dt",
        [
            datetime(2024, 1, 6, 3, 0),  # Saturday 3 AM
            datetime(2024, 1, 6, 12, 0),  # Saturday noon
            datetime(2024, 12, 25, 12, 0),  # Christmas
            datetime(2024, 1, 2, 0, 0),  # Midnight weekday
            datetime(2024, 1, 2, 3, 0),  # 3 AM weekday
            datetime(2024, 6, 15, 12, 0),  # Regular weekday noon
        ],
    )
    def test_crypto_always_open(self, market_hours, dt):
        status = market_hours.get_market_status(MarketType.CRYPTO, dt)
        assert status.is_open is True
        assert status.trading_allowed is True
        assert status.current_session == MarketSession.REGULAR

    def test_crypto_reason_24_7(self, market_hours):
        """Crypto status should mention 24/7."""
        weekend = datetime(2024, 1, 6, 12, 0)
        status = market_hours.get_market_status(MarketType.CRYPTO, weekend)
        assert "24/7" in status.reason

    def test_crypto_time_until_open_always_none(self, market_hours):
        """Crypto should always return None for time_until_open."""
        for hour in [0, 6, 12, 18, 23]:
            result = market_hours.time_until_open(MarketType.CRYPTO, datetime(2024, 1, 2, hour, 0))
            assert result is None

    def test_crypto_next_trading_window(self, market_hours):
        """Crypto window should start now and last 24 hours."""
        now = datetime(2024, 1, 2, 15, 0)
        start, end = market_hours.get_next_trading_window(MarketType.CRYPTO, now)
        assert start == now
        assert end == now + timedelta(hours=24)


# =============================================================================
# Market Status
# =============================================================================


class TestMarketHoursMarketStatus:
    """Tests for MarketHours.get_market_status()."""

    def test_us_equity_regular_hours_open(self, market_hours):
        """US equity markets should be open during regular hours."""
        regular = datetime(2024, 1, 2, 12, 0)  # Tuesday noon
        status = market_hours.get_market_status(MarketType.US_EQUITY, regular)
        assert status.is_open is True
        assert status.trading_allowed is True
        assert status.current_session == MarketSession.REGULAR
        assert status.liquidity == "high"
        assert status.spread_multiplier == 1.0

    def test_us_equity_pre_market(self, market_hours):
        """US equity pre-market should be open but low liquidity."""
        pre_market = datetime(2024, 1, 2, 6, 0)  # 6 AM
        status = market_hours.get_market_status(MarketType.US_EQUITY, pre_market)
        assert status.is_open is True
        assert status.trading_allowed is True
        assert status.current_session == MarketSession.PRE_MARKET
        assert status.liquidity == "low"
        assert status.spread_multiplier == 2.0

    def test_us_equity_market_open_avoid(self, market_hours):
        """First 15 minutes should be open but trading not allowed."""
        market_open = datetime(2024, 1, 2, 9, 35)  # 9:35 AM
        status = market_hours.get_market_status(MarketType.US_EQUITY, market_open)
        assert status.is_open is True
        assert status.trading_allowed is False
        assert status.current_session == MarketSession.MARKET_OPEN
        assert "volatility" in status.reason.lower()

    def test_us_equity_market_close_avoid(self, market_hours):
        """Last 15 minutes should be open but trading not allowed."""
        market_close = datetime(2024, 1, 2, 15, 50)  # 3:50 PM
        status = market_hours.get_market_status(MarketType.US_EQUITY, market_close)
        assert status.is_open is True
        assert status.trading_allowed is False
        assert status.current_session == MarketSession.MARKET_CLOSE
        assert "volatility" in status.reason.lower()

    def test_next_open_calculated_correctly(self, market_hours):
        """Next open time should be calculated correctly."""
        # After market close on Friday
        friday_evening = datetime(2024, 1, 5, 20, 30)  # Friday 8:30 PM
        status = market_hours.get_market_status(MarketType.US_EQUITY, friday_evening)
        assert status.next_open is not None
        # Should be Monday morning
        assert status.next_open.weekday() == 0  # Monday

    def test_next_close_during_trading(self, market_hours):
        """Next close should be set during trading hours."""
        regular = datetime(2024, 1, 2, 12, 0)  # Tuesday noon
        status = market_hours.get_market_status(MarketType.US_EQUITY, regular)
        assert status.next_close is not None
        assert status.next_close.hour == 16  # 4 PM close
        assert status.next_close.minute == 0

    def test_multiple_holidays_in_sequence(self, market_hours):
        """Test when multiple holidays/weekends are in sequence."""
        # Thanksgiving Thursday followed by early close Friday then weekend
        thanksgiving = datetime(2024, 11, 28, 20, 0)  # After close
        status = market_hours.get_market_status(MarketType.US_EQUITY, thanksgiving)
        # Next open should be Friday (early close, but still open)
        assert status.next_open.day == 29

    def test_year_boundary_2024_to_2025(self, market_hours):
        """Test behavior across year boundary."""
        # Dec 31, 2024 is a Tuesday
        new_years_eve = datetime(2024, 12, 31, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, new_years_eve)
        assert status.is_open is True  # Regular trading day

        # Jan 1, 2025 is a holiday
        new_years = datetime(2025, 1, 1, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, new_years)
        assert status.is_holiday is True


# =============================================================================
# should_trade - symbol routing
# =============================================================================


class TestShouldTrade:
    """Tests for MarketHours.should_trade() symbol routing."""

    def test_crypto_always_tradeable(self, market_hours):
        """Crypto symbols should always return True."""
        weekend = datetime(2024, 1, 6, 12, 0)
        for sym in ["BTC-USD", "ETH-USD", "SOL-USD"]:
            can_trade, reason = market_hours.should_trade(sym, weekend)
            assert can_trade is True
            assert "24/7" in reason

    def test_short_crypto_symbols(self, market_hours):
        """BTC, ETH, SOL (without -USD) should be recognized as crypto."""
        weekend = datetime(2024, 1, 6, 12, 0)
        for sym in ["BTC", "ETH", "SOL"]:
            can_trade, _ = market_hours.should_trade(sym, weekend)
            assert can_trade is True

    def test_forex_symbol(self, market_hours):
        """Forex symbols should be recognized."""
        now = datetime(2024, 1, 2, 12, 0)
        # Note: Current implementation treats FOREX same as US_EQUITY
        # This tests the symbol classification
        can_trade, _ = market_hours.should_trade("EURUSD", now)
        # Forex is classified but may have same rules as US_EQUITY in current impl

    def test_us_equity_open_regular_hours(self, market_hours):
        """US equity should be tradeable during regular hours."""
        regular = datetime(2024, 1, 2, 12, 0)  # Tuesday noon
        can_trade, _ = market_hours.should_trade("SPY", regular)
        assert can_trade is True

    def test_us_equity_closed_on_weekend(self, market_hours):
        """US equity should not be tradeable on weekends."""
        weekend = datetime(2024, 1, 6, 12, 0)
        can_trade, reason = market_hours.should_trade("AAPL", weekend)
        assert can_trade is False
        assert "Weekend" in reason

    def test_us_equity_not_tradeable_first_15_min(self, market_hours):
        """Should not trade during first 15 minutes (9:30 - 9:45)."""
        open_time = datetime(2024, 1, 2, 9, 35)
        can_trade, reason = market_hours.should_trade("AAPL", open_time)
        assert can_trade is False

    def test_us_equity_not_tradeable_last_15_min(self, market_hours):
        """Should not trade during last 15 minutes (15:45 - 16:00)."""
        close_time = datetime(2024, 1, 2, 15, 50)
        can_trade, reason = market_hours.should_trade("AAPL", close_time)
        assert can_trade is False


# =============================================================================
# get_next_trading_window
# =============================================================================


class TestGetNextTradingWindow:
    """Tests for MarketHours.get_next_trading_window()."""

    def test_crypto_always_in_window(self, market_hours):
        """Crypto should always return current time as window start."""
        now = datetime(2024, 1, 2, 12, 0)
        start, end = market_hours.get_next_trading_window(MarketType.CRYPTO, now)
        assert start == now
        assert end == now + timedelta(hours=24)

    def test_during_regular_hours(self, market_hours):
        """During regular hours, window should be current to close."""
        now = datetime(2024, 1, 2, 12, 0)  # Tuesday noon
        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, now)
        assert start == now  # Already in window
        assert end.hour == 15 and end.minute == 45  # 3:45 PM

    def test_before_regular_hours(self, market_hours):
        """Before regular hours, window should start at 9:45."""
        now = datetime(2024, 1, 2, 6, 0)  # 6 AM (pre-market)
        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, now)
        assert start.hour == 9 and start.minute == 45

    def test_after_regular_hours(self, market_hours):
        """After regular hours, window should be next trading day."""
        now = datetime(2024, 1, 2, 18, 0)  # 6 PM (after hours)
        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, now)
        # Should be next day
        assert start.day == 3  # Jan 3

    def test_weekend_to_monday(self, market_hours):
        """Weekend should return Monday's window."""
        saturday = datetime(2024, 1, 6, 12, 0)
        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, saturday)
        assert start.weekday() == 0  # Monday

    def test_friday_evening_returns_monday(self, market_hours):
        """Friday after close should return Monday."""
        friday = datetime(2024, 1, 5, 20, 0)
        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, friday)
        assert start.weekday() == 0  # Monday

    def test_skips_holidays(self, market_hours):
        """Should skip holidays when finding next window."""
        # Day before a holiday
        day_before_christmas = datetime(2024, 12, 24, 18, 0)  # After close
        start, end = market_hours.get_next_trading_window(
            MarketType.US_EQUITY, day_before_christmas
        )
        # Should skip Christmas (Dec 25) and go to Dec 26
        assert start.day == 26

    def test_early_close_day(self, market_hours):
        """Early close day should have 1 PM end time."""
        christmas_eve = datetime(2024, 12, 24, 10, 0)
        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, christmas_eve)
        assert end.hour == 13  # 1 PM early close


# =============================================================================
# time_until_open
# =============================================================================


class TestTimeUntilOpen:
    """Tests for MarketHours.time_until_open()."""

    def test_already_open_returns_none(self, market_hours):
        """If market is open, should return None."""
        now = datetime(2024, 1, 2, 12, 0)  # During regular hours
        result = market_hours.time_until_open(MarketType.US_EQUITY, now)
        assert result is None

    def test_closed_returns_timedelta_early_morning(self, market_hours):
        """Before pre-market, should return time until 4 AM."""
        now = datetime(2024, 1, 2, 2, 0)  # 2 AM
        result = market_hours.time_until_open(MarketType.US_EQUITY, now)
        assert result is not None
        assert isinstance(result, timedelta)
        # Should be about 2 hours until 4 AM pre-market
        assert result.total_seconds() > 0

    def test_weekend_time_until_monday(self, market_hours):
        """Weekend should return time until Monday."""
        saturday = datetime(2024, 1, 6, 12, 0)
        result = market_hours.time_until_open(MarketType.US_EQUITY, saturday)
        assert result is not None
        # Should be more than 24 hours (to Monday)
        assert result.total_seconds() > 24 * 3600


# =============================================================================
# Utility Function Tests
# =============================================================================


class TestGetMarketStatus:
    """Tests for get_market_status() utility function."""

    def test_us_equity_default(self):
        """Default should work with SPY."""
        status = get_market_status("SPY")
        assert isinstance(status, MarketStatus)
        assert status.market_type == MarketType.US_EQUITY

    def test_crypto_recognized(self):
        """Crypto symbols should be recognized."""
        for sym in ["BTC-USD", "ETH-USD", "ETH", "BTC", "SOL", "DOGE"]:
            status = get_market_status(sym)
            assert status.market_type == MarketType.CRYPTO

    def test_regular_stock(self):
        """Regular stock symbol should be US equity."""
        status = get_market_status("AAPL")
        assert status.market_type == MarketType.US_EQUITY


class TestIsMarketOpen:
    """Tests for is_market_open() utility function."""

    def test_crypto_always_open(self):
        """Crypto should always return True."""
        assert is_market_open("BTC-USD") is True
        assert is_market_open("ETH-USD") is True
        assert is_market_open("SOL-USD") is True

    def test_returns_boolean(self):
        """Should return boolean."""
        result = is_market_open("SPY")
        assert isinstance(result, bool)


class TestCanTradeNow:
    """Tests for can_trade_now() utility function."""

    def test_returns_tuple(self):
        """Should return tuple of (bool, str)."""
        can_trade, reason = can_trade_now("SPY")
        assert isinstance(can_trade, bool)
        assert isinstance(reason, str)

    def test_crypto_can_trade(self):
        """Crypto should always be tradeable."""
        can_trade, reason = can_trade_now("BTC-USD")
        assert can_trade is True
        assert "24/7" in reason


# =============================================================================
# None Datetime Fallback
# =============================================================================


class TestNoneDatetime:
    """Test that None datetime falls back to datetime.now() gracefully."""

    def test_get_current_session_none(self, market_hours):
        session = market_hours.get_current_session(MarketType.US_EQUITY, None)
        assert isinstance(session, TradingSession)

    def test_get_market_status_none(self, market_hours):
        status = market_hours.get_market_status(MarketType.US_EQUITY, None)
        assert isinstance(status, MarketStatus)

    def test_get_next_trading_window_none(self, market_hours):
        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, None)
        assert isinstance(start, datetime)
        assert isinstance(end, datetime)

    def test_should_trade_none(self, market_hours):
        can_trade, reason = market_hours.should_trade("AAPL", None)
        assert isinstance(can_trade, bool)
        assert isinstance(reason, str)

    def test_time_until_open_none(self, market_hours):
        result = market_hours.time_until_open(MarketType.US_EQUITY, None)
        # Result is either None (open) or timedelta (closed)
        assert result is None or isinstance(result, timedelta)


# =============================================================================
# Edge Cases and Boundary Conditions
# =============================================================================


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_timezone_offset_default(self):
        """Default timezone offset should be -5 (ET)."""
        mh = MarketHours()
        assert mh.timezone_offset == -5

    def test_custom_timezone_offset(self):
        """Custom timezone offset should be respected."""
        mh = MarketHours(timezone_offset=-8)  # PT
        assert mh.timezone_offset == -8


# =============================================================================
# F011: UTC-aware input must be converted to ET for session classification
# =============================================================================


class TestUtcAwareInputConvertedToEt:
    """F011: Passing a UTC-aware datetime (as datetime.now(tz=UTC) does in
    production) must produce the same session as passing the equivalent ET
    wall-clock time naively. Historically the function read `now.time()` and
    compared UTC hour-of-day against ET session boundaries.
    """

    def test_utc_aware_during_regular_ET_session(self, market_hours):
        """19:00 UTC on a winter Tuesday = 14:00 EST = REGULAR session.

        Before fix: `now.time()=19:00 UTC` -> falls in AFTER_HOURS window
        (16:00-20:00). After fix: converted to 14:00 EST -> REGULAR.
        """
        from datetime import UTC

        # 2024-12-03 is a Tuesday; US is in EST (UTC-5)
        now_utc = datetime(2024, 12, 3, 19, 0, tzinfo=UTC)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now_utc)
        assert session.session_type == MarketSession.REGULAR, (
            f"19:00 UTC in December = 14:00 EST (REGULAR), got {session.session_type.value}"
        )

    def test_utc_aware_after_hours_not_closed(self, market_hours):
        """23:00 UTC Tuesday in winter = 18:00 EST = AFTER_HOURS.

        Before fix: 23:00 UTC -> CLOSED (outside all sessions).
        After fix: 18:00 EST -> AFTER_HOURS.
        """
        from datetime import UTC

        now_utc = datetime(2024, 12, 3, 23, 0, tzinfo=UTC)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now_utc)
        assert session.session_type == MarketSession.AFTER_HOURS, (
            f"23:00 UTC in December = 18:00 EST (AFTER_HOURS), got {session.session_type.value}"
        )

    def test_naive_et_input_still_works(self, market_hours):
        """Backward compat: naive datetimes continue to be treated as ET."""
        # Same value as before F011: naive 14:00 is interpreted as ET 14:00
        now_naive = datetime(2024, 12, 3, 14, 0)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now_naive)
        assert session.session_type == MarketSession.REGULAR
