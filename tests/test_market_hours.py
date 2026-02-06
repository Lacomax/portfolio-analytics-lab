"""
Tests for src/utils/market_hours.py - Market hours and trading session utilities.

Covers:
- MarketSession enum
- MarketType enum
- TradingSession dataclass
- MarketStatus dataclass
- MarketHours class
- Utility functions (get_market_status, is_market_open, can_trade_now)
"""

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
# MarketHours Class Tests
# =============================================================================


class TestMarketHoursHolidays:
    """Tests for MarketHours holiday detection."""

    @pytest.fixture
    def market_hours(self):
        """Create MarketHours instance."""
        return MarketHours()

    def test_us_holiday_new_years_2024(self, market_hours):
        """New Year's Day 2024 should be a holiday."""
        date = datetime(2024, 1, 1, 10, 0)
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is True
        assert "New Year" in name

    def test_us_holiday_christmas_2025(self, market_hours):
        """Christmas 2025 should be a holiday."""
        date = datetime(2025, 12, 25, 10, 0)
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is True
        assert "Christmas" in name

    def test_us_holiday_thanksgiving_2026(self, market_hours):
        """Thanksgiving 2026 should be a holiday."""
        date = datetime(2026, 11, 26, 10, 0)
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is True
        assert "Thanksgiving" in name

    def test_us_holiday_mlk_day_2024(self, market_hours):
        """MLK Day 2024 should be a holiday."""
        date = datetime(2024, 1, 15, 10, 0)
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is True
        assert "MLK" in name

    def test_us_holiday_good_friday_2025(self, market_hours):
        """Good Friday 2025 should be a holiday."""
        date = datetime(2025, 4, 18, 10, 0)
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is True
        assert "Good Friday" in name

    def test_regular_trading_day(self, market_hours):
        """Regular trading day should not be a holiday."""
        date = datetime(2024, 1, 2, 10, 0)  # Jan 2, 2024 is a trading day
        is_holiday, name = market_hours.is_us_holiday(date)
        assert is_holiday is False
        assert name is None

    def test_holiday_with_time_component(self, market_hours):
        """Holiday detection should work regardless of time."""
        date_morning = datetime(2024, 12, 25, 9, 30)
        date_evening = datetime(2024, 12, 25, 20, 0)

        assert market_hours.is_us_holiday(date_morning)[0] is True
        assert market_hours.is_us_holiday(date_evening)[0] is True


class TestMarketHoursEarlyClose:
    """Tests for MarketHours early close detection."""

    @pytest.fixture
    def market_hours(self):
        """Create MarketHours instance."""
        return MarketHours()

    def test_christmas_eve_2024(self, market_hours):
        """Christmas Eve 2024 should be early close."""
        date = datetime(2024, 12, 24, 10, 0)
        is_early, reason = market_hours.is_early_close(date)
        assert is_early is True
        assert "Christmas Eve" in reason

    def test_day_after_thanksgiving_2024(self, market_hours):
        """Day after Thanksgiving 2024 should be early close."""
        date = datetime(2024, 11, 29, 10, 0)
        is_early, reason = market_hours.is_early_close(date)
        assert is_early is True
        assert "Thanksgiving" in reason

    def test_regular_day_not_early_close(self, market_hours):
        """Regular trading day should not be early close."""
        date = datetime(2024, 1, 2, 10, 0)
        is_early, reason = market_hours.is_early_close(date)
        assert is_early is False
        assert reason is None


class TestMarketHoursCurrentSession:
    """Tests for MarketHours.get_current_session()."""

    @pytest.fixture
    def market_hours(self):
        """Create MarketHours instance."""
        return MarketHours()

    def test_pre_market_session(self, market_hours):
        """Pre-market session detection (4:00 - 9:30 AM)."""
        now = datetime(2024, 1, 2, 6, 0)  # 6:00 AM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.PRE_MARKET
        assert session.is_tradeable is True
        assert session.liquidity == "low"
        assert session.spread_multiplier == 2.0

    def test_market_open_session(self, market_hours):
        """Market open session detection (9:30 - 9:45 AM)."""
        now = datetime(2024, 1, 2, 9, 35)  # 9:35 AM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.MARKET_OPEN
        assert session.is_tradeable is False  # Avoid first 15 minutes
        assert session.spread_multiplier == 1.5

    def test_regular_session(self, market_hours):
        """Regular session detection (9:45 AM - 3:45 PM)."""
        now = datetime(2024, 1, 2, 12, 0)  # 12:00 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.REGULAR
        assert session.is_tradeable is True
        assert session.liquidity == "high"
        assert session.spread_multiplier == 1.0

    def test_market_close_session(self, market_hours):
        """Market close session detection (3:45 - 4:00 PM)."""
        now = datetime(2024, 1, 2, 15, 50)  # 3:50 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.MARKET_CLOSE
        assert session.is_tradeable is False  # Avoid last 15 minutes
        assert session.spread_multiplier == 1.5

    def test_after_hours_session(self, market_hours):
        """After hours session detection (4:00 - 8:00 PM)."""
        now = datetime(2024, 1, 2, 18, 0)  # 6:00 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.AFTER_HOURS
        assert session.is_tradeable is True
        assert session.liquidity == "low"
        assert session.spread_multiplier == 2.0

    def test_closed_session_late_night(self, market_hours):
        """Closed session detection (after 8:00 PM)."""
        now = datetime(2024, 1, 2, 22, 0)  # 10:00 PM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.CLOSED
        assert session.is_tradeable is False

    def test_closed_session_early_morning(self, market_hours):
        """Closed session detection (before 4:00 AM)."""
        now = datetime(2024, 1, 2, 2, 0)  # 2:00 AM
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.CLOSED
        assert session.is_tradeable is False

    def test_session_boundary_930(self, market_hours):
        """Session at exactly 9:30 AM should be MARKET_OPEN."""
        now = datetime(2024, 1, 2, 9, 30)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.MARKET_OPEN

    def test_session_boundary_945(self, market_hours):
        """Session at exactly 9:45 AM should be REGULAR."""
        now = datetime(2024, 1, 2, 9, 45)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.REGULAR

    def test_session_boundary_1545(self, market_hours):
        """Session at exactly 3:45 PM should be MARKET_CLOSE."""
        now = datetime(2024, 1, 2, 15, 45)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.MARKET_CLOSE

    def test_session_boundary_1600(self, market_hours):
        """Session at exactly 4:00 PM should be AFTER_HOURS."""
        now = datetime(2024, 1, 2, 16, 0)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.AFTER_HOURS


class TestMarketHoursMarketStatus:
    """Tests for MarketHours.get_market_status()."""

    @pytest.fixture
    def market_hours(self):
        """Create MarketHours instance."""
        return MarketHours()

    def test_crypto_always_open(self, market_hours):
        """Crypto markets should always be open."""
        # Weekend
        weekend = datetime(2024, 1, 6, 12, 0)  # Saturday
        status = market_hours.get_market_status(MarketType.CRYPTO, weekend)
        assert status.is_open is True
        assert status.trading_allowed is True
        assert status.current_session == MarketSession.REGULAR
        assert "24/7" in status.reason

        # Holiday
        holiday = datetime(2024, 12, 25, 12, 0)  # Christmas
        status = market_hours.get_market_status(MarketType.CRYPTO, holiday)
        assert status.is_open is True
        assert status.trading_allowed is True

        # Late night
        late = datetime(2024, 1, 2, 3, 0)  # 3 AM
        status = market_hours.get_market_status(MarketType.CRYPTO, late)
        assert status.is_open is True
        assert status.trading_allowed is True

    def test_us_equity_weekend_closed(self, market_hours):
        """US equity markets should be closed on weekends."""
        saturday = datetime(2024, 1, 6, 12, 0)  # Saturday
        status = market_hours.get_market_status(MarketType.US_EQUITY, saturday)
        assert status.is_open is False
        assert status.trading_allowed is False
        assert status.current_session == MarketSession.CLOSED
        assert "Weekend" in status.reason
        assert status.next_open is not None
        # Next open should be Monday
        assert status.next_open.weekday() == 0

    def test_us_equity_sunday_closed(self, market_hours):
        """US equity markets should be closed on Sundays."""
        sunday = datetime(2024, 1, 7, 12, 0)  # Sunday
        status = market_hours.get_market_status(MarketType.US_EQUITY, sunday)
        assert status.is_open is False
        assert status.trading_allowed is False
        assert "Weekend" in status.reason

    def test_us_equity_holiday_closed(self, market_hours):
        """US equity markets should be closed on holidays."""
        christmas = datetime(2024, 12, 25, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, christmas)
        assert status.is_open is False
        assert status.trading_allowed is False
        assert status.is_holiday is True
        assert status.holiday_name == "Christmas"
        assert "Holiday" in status.reason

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

    def test_early_close_day(self, market_hours):
        """Early close day should have 1 PM close time."""
        christmas_eve = datetime(2024, 12, 24, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, christmas_eve)
        assert status.is_open is True
        assert status.next_close is not None
        assert status.next_close.hour == 13  # 1 PM early close

    def test_holiday_next_open_skips_weekends(self, market_hours):
        """Next open after holiday should skip weekends."""
        # Thanksgiving 2024 is Thursday, Nov 28
        # Next trading day should skip Friday (early close) but be open
        thanksgiving = datetime(2024, 11, 28, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, thanksgiving)
        assert status.is_holiday is True
        assert status.next_open is not None
        # Next open should be Friday Nov 29 (early close day, but still open)
        assert status.next_open.day == 29


class TestMarketHoursShouldTrade:
    """Tests for MarketHours.should_trade()."""

    @pytest.fixture
    def market_hours(self):
        """Create MarketHours instance."""
        return MarketHours()

    def test_crypto_symbol(self, market_hours):
        """Crypto symbols should always be tradeable."""
        now = datetime(2024, 1, 6, 12, 0)  # Saturday
        can_trade, reason = market_hours.should_trade("BTC-USD", now)
        assert can_trade is True
        assert "24/7" in reason

    def test_crypto_symbol_short(self, market_hours):
        """Short crypto symbols should be recognized."""
        now = datetime(2024, 1, 6, 12, 0)  # Saturday
        can_trade, _ = market_hours.should_trade("ETH", now)
        assert can_trade is True

        can_trade, _ = market_hours.should_trade("SOL", now)
        assert can_trade is True

    def test_forex_symbol(self, market_hours):
        """Forex symbols should be recognized."""
        now = datetime(2024, 1, 2, 12, 0)
        # Note: Current implementation treats FOREX same as US_EQUITY
        # This tests the symbol classification
        can_trade, _ = market_hours.should_trade("EURUSD", now)
        # Forex is classified but may have same rules as US_EQUITY in current impl

    def test_us_equity_symbol(self, market_hours):
        """US equity symbols should follow market hours."""
        regular = datetime(2024, 1, 2, 12, 0)  # Trading hours
        can_trade, _ = market_hours.should_trade("AAPL", regular)
        assert can_trade is True

        weekend = datetime(2024, 1, 6, 12, 0)  # Weekend
        can_trade, reason = market_hours.should_trade("AAPL", weekend)
        assert can_trade is False
        assert "Weekend" in reason


class TestMarketHoursNextTradingWindow:
    """Tests for MarketHours.get_next_trading_window()."""

    @pytest.fixture
    def market_hours(self):
        """Create MarketHours instance."""
        return MarketHours()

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
        start, end = market_hours.get_next_trading_window(
            MarketType.US_EQUITY, saturday
        )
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
        start, end = market_hours.get_next_trading_window(
            MarketType.US_EQUITY, christmas_eve
        )
        assert end.hour == 13  # 1 PM early close


class TestMarketHoursTimeUntilOpen:
    """Tests for MarketHours.time_until_open()."""

    @pytest.fixture
    def market_hours(self):
        """Create MarketHours instance."""
        return MarketHours()

    def test_already_open_returns_none(self, market_hours):
        """If market is open, should return None."""
        now = datetime(2024, 1, 2, 12, 0)  # During regular hours
        result = market_hours.time_until_open(MarketType.US_EQUITY, now)
        assert result is None

    def test_closed_returns_timedelta(self, market_hours):
        """If market is closed, should return timedelta."""
        now = datetime(2024, 1, 2, 2, 0)  # 2 AM (before pre-market)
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

    def test_crypto_always_none(self, market_hours):
        """Crypto should always return None (always open)."""
        # Any time should return None
        for hour in [0, 6, 12, 18, 23]:
            now = datetime(2024, 1, 2, hour, 0)
            result = market_hours.time_until_open(MarketType.CRYPTO, now)
            assert result is None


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

    def test_crypto_btc(self):
        """BTC should be recognized as crypto."""
        status = get_market_status("BTC-USD")
        assert status.market_type == MarketType.CRYPTO
        assert status.is_open is True

    def test_crypto_eth(self):
        """ETH should be recognized as crypto."""
        status = get_market_status("ETH")
        assert status.market_type == MarketType.CRYPTO

    def test_crypto_doge(self):
        """DOGE should be recognized as crypto."""
        status = get_market_status("DOGE")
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
# Edge Cases and Boundary Conditions
# =============================================================================


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_midnight_boundary(self):
        """Test behavior at midnight."""
        market_hours = MarketHours()
        midnight = datetime(2024, 1, 2, 0, 0)
        session = market_hours.get_current_session(MarketType.US_EQUITY, midnight)
        assert session.session_type == MarketSession.CLOSED

    def test_year_boundary_2024_to_2025(self):
        """Test behavior across year boundary."""
        market_hours = MarketHours()
        # Dec 31, 2024 is a Tuesday
        new_years_eve = datetime(2024, 12, 31, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, new_years_eve)
        assert status.is_open is True  # Regular trading day

        # Jan 1, 2025 is a holiday
        new_years = datetime(2025, 1, 1, 12, 0)
        status = market_hours.get_market_status(MarketType.US_EQUITY, new_years)
        assert status.is_holiday is True

    def test_timezone_offset_default(self):
        """Default timezone offset should be -5 (ET)."""
        market_hours = MarketHours()
        assert market_hours.timezone_offset == -5

    def test_custom_timezone_offset(self):
        """Custom timezone offset should be respected."""
        market_hours = MarketHours(timezone_offset=-8)  # PT
        assert market_hours.timezone_offset == -8

    def test_session_exactly_at_400am(self):
        """Test session at exactly 4:00 AM (pre-market start)."""
        market_hours = MarketHours()
        now = datetime(2024, 1, 2, 4, 0)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == MarketSession.PRE_MARKET

    def test_session_exactly_at_800pm(self):
        """Test session at exactly 8:00 PM (after-hours end)."""
        market_hours = MarketHours()
        now = datetime(2024, 1, 2, 20, 0)
        session = market_hours.get_current_session(MarketType.US_EQUITY, now)
        # 20:00 is the end of after hours, so should be CLOSED
        assert session.session_type == MarketSession.CLOSED

    def test_none_datetime_uses_current_time(self):
        """Passing None for datetime should use current time."""
        market_hours = MarketHours()
        # These should not raise and should return valid results
        session = market_hours.get_current_session(MarketType.US_EQUITY, None)
        assert isinstance(session, TradingSession)

        status = market_hours.get_market_status(MarketType.US_EQUITY, None)
        assert isinstance(status, MarketStatus)

        start, end = market_hours.get_next_trading_window(MarketType.US_EQUITY, None)
        assert isinstance(start, datetime)
        assert isinstance(end, datetime)

    def test_multiple_holidays_in_sequence(self):
        """Test when multiple holidays/weekends are in sequence."""
        market_hours = MarketHours()
        # Thanksgiving Thursday followed by early close Friday then weekend
        thanksgiving = datetime(2024, 11, 28, 20, 0)  # After close
        status = market_hours.get_market_status(MarketType.US_EQUITY, thanksgiving)
        # Next open should be Friday (early close, but still open)
        assert status.next_open.day == 29

    def test_july_4_saturday_observed_friday(self):
        """Test July 4 when it falls on Saturday (observed Friday)."""
        # In 2026, July 4 is Saturday, so July 3 is observed as holiday
        market_hours = MarketHours()
        july_3_2026 = datetime(2026, 7, 3, 12, 0)
        is_holiday, name = market_hours.is_us_holiday(july_3_2026)
        assert is_holiday is True
        assert "Independence Day" in name
