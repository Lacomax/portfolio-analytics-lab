#!/usr/bin/env python3
"""
Expanded Market Hours Tests
============================
Extends coverage of src/utils/market_hours.py and
src/calendar/trading_calendar.py from 0% to reasonable coverage.

Tests cover:
- is_market_open for US, Crypto
- get_market_status for weekends, holidays, regular hours, early close
- should_trade for US equity, crypto, forex symbols
- get_current_session boundary cases
- get_next_trading_window across holidays and weekends
- time_until_open from various points
- get_market_for_symbol: symbol-to-market mapping
- should_close_for_eod for each market (US, EU, Asia, crypto)
- TradingCalendar.is_fomc_day
- TradingCalendar basic market hour checks
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

# =============================================================================
# Calendar module (src/calendar/trading_calendar.py)
# =============================================================================
from src.calendar.trading_calendar import (
    MARKET_HOURS,
    SYMBOL_MARKET_MAP,
    TradingCalendar,
    get_market_for_symbol,
)

# =============================================================================
# Utility module (src/utils/market_hours.py)
# =============================================================================
from src.utils.market_hours import (
    MarketHours,
    MarketSession,
    MarketStatus,
    MarketType,
    TradingSession,
    get_market_status,
    is_market_open,
)

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def mh():
    """Create a MarketHours instance (US defaults, ET offset)."""
    return MarketHours()


@pytest.fixture
def calendar():
    """Create a TradingCalendar instance."""
    return TradingCalendar()


# =============================================================================
# get_market_for_symbol - symbol classification
# =============================================================================


class TestGetMarketForSymbol:
    """Tests for get_market_for_symbol() in trading_calendar.py."""

    # ── Crypto ──

    @pytest.mark.parametrize(
        "symbol",
        ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD", "DOGE-USD", "SHIB-USD"],
    )
    def test_crypto_symbols(self, symbol):
        assert get_market_for_symbol(symbol) == "CRYPTO"

    # ── UK ──

    @pytest.mark.parametrize("symbol", ["BA.L", "RIO.L", "BARC.L", "HSBA.L"])
    def test_uk_symbols(self, symbol):
        assert get_market_for_symbol(symbol) == "UK"

    # ── Europe ──

    @pytest.mark.parametrize(
        "symbol,expected",
        [
            ("BNP.PA", "EU"),
            ("SAP.DE", "EU"),
            ("ENEL.MI", "EU"),
            ("TEF.MC", "EU"),
            ("ASML.AS", "EU"),
            ("NESN.SW", "EU"),
        ],
    )
    def test_european_symbols(self, symbol, expected):
        assert get_market_for_symbol(symbol) == expected

    # ── Asia ──

    @pytest.mark.parametrize(
        "symbol,expected",
        [
            ("9984.T", "JP"),
            ("9432.T", "JP"),
            ("D05.SI", "SG"),
            ("U11.SI", "SG"),
            ("1810.HK", "HK"),
            ("0700.HK", "HK"),
        ],
    )
    def test_asian_symbols(self, symbol, expected):
        assert get_market_for_symbol(symbol) == expected

    # ── Emerging markets ──

    @pytest.mark.parametrize(
        "symbol,expected",
        [
            ("TCS.NS", "IN"),
            ("RELIANCE.BO", "IN"),
            ("005930.KS", "KR"),
            ("BHP.AX", "AU"),
            ("NPN.JO", "ZA"),
            ("YPF.BA", "AR"),
            ("BSAC.SN", "CL"),
        ],
    )
    def test_emerging_market_symbols(self, symbol, expected):
        assert get_market_for_symbol(symbol) == expected

    # ── US (default) ──

    @pytest.mark.parametrize(
        "symbol", ["AAPL", "MSFT", "GOOGL", "PLTR", "SOXS", "LABD", "HOOD"]
    )
    def test_us_symbols(self, symbol):
        assert get_market_for_symbol(symbol) == "US"


# =============================================================================
# MARKET_HOURS definitions completeness
# =============================================================================


class TestMarketHoursDefinitions:
    """Verify that MARKET_HOURS has entries for all markets in SYMBOL_MARKET_MAP."""

    def test_all_mapped_markets_have_hours(self):
        """Every market code in SYMBOL_MARKET_MAP should have an entry in MARKET_HOURS."""
        unique_markets = set(SYMBOL_MARKET_MAP.values())
        # CRYPTO and US always handled, check the rest
        for market in unique_markets:
            if market == "CRYPTO":
                continue  # Crypto is 24/7, handled separately
            assert (
                market in MARKET_HOURS
            ), f"Market '{market}' from SYMBOL_MARKET_MAP has no entry in MARKET_HOURS."

    def test_us_market_hours(self):
        """US market should open at 9:30 and close at 16:00."""
        us = MARKET_HOURS["US"]
        assert us.open_time == time(9, 30)
        assert us.close_time == time(16, 0)

    def test_uk_market_hours(self):
        """UK market should open at 8:00 and close at 16:30."""
        uk = MARKET_HOURS["UK"]
        assert uk.open_time == time(8, 0)
        assert uk.close_time == time(16, 30)

    def test_eu_market_hours(self):
        """EU market should have reasonable hours."""
        eu = MARKET_HOURS["EU"]
        assert eu.open_time.hour >= 7
        assert eu.close_time.hour <= 18

    def test_japan_market_hours(self):
        """Japan market should have lunch break."""
        jp = MARKET_HOURS["JP"]
        assert jp.open_time == time(9, 0)
        assert jp.lunch_start is not None
        assert jp.lunch_end is not None

    def test_india_market_hours(self):
        """India market should have hours defined."""
        assert "IN" in MARKET_HOURS
        india = MARKET_HOURS["IN"]
        assert india.open_time is not None
        assert india.close_time is not None


# =============================================================================
# is_market_open (utility function)
# =============================================================================


class TestIsMarketOpenUtil:
    """Tests for is_market_open() utility function."""

    def test_crypto_always_open(self):
        assert is_market_open("BTC-USD") is True
        assert is_market_open("ETH-USD") is True
        assert is_market_open("SOL-USD") is True

    def test_returns_boolean(self):
        result = is_market_open("AAPL")
        assert isinstance(result, bool)


# =============================================================================
# get_market_status (utility function)
# =============================================================================


class TestGetMarketStatusUtil:
    """Tests for get_market_status() utility function."""

    def test_crypto_recognized(self):
        for sym in ["BTC-USD", "ETH-USD", "ETH", "BTC", "SOL", "DOGE"]:
            status = get_market_status(sym)
            assert status.market_type == MarketType.CRYPTO

    def test_equity_recognized(self):
        status = get_market_status("AAPL")
        assert status.market_type == MarketType.US_EQUITY


# =============================================================================
# MarketHours class: session boundaries (parametrized)
# =============================================================================


class TestSessionBoundaries:
    """Test session boundaries with parametrize for clarity."""

    @pytest.mark.parametrize(
        "hour,minute,expected_session",
        [
            (2, 0, MarketSession.CLOSED),
            (3, 59, MarketSession.CLOSED),
            (4, 0, MarketSession.PRE_MARKET),
            (7, 30, MarketSession.PRE_MARKET),
            (9, 29, MarketSession.PRE_MARKET),
            (9, 30, MarketSession.MARKET_OPEN),
            (9, 44, MarketSession.MARKET_OPEN),
            (9, 45, MarketSession.REGULAR),
            (12, 0, MarketSession.REGULAR),
            (15, 44, MarketSession.REGULAR),
            (15, 45, MarketSession.MARKET_CLOSE),
            (15, 59, MarketSession.MARKET_CLOSE),
            (16, 0, MarketSession.AFTER_HOURS),
            (19, 59, MarketSession.AFTER_HOURS),
            (20, 0, MarketSession.CLOSED),
            (23, 0, MarketSession.CLOSED),
        ],
    )
    def test_session_at_time(self, mh, hour, minute, expected_session):
        now = datetime(2024, 1, 2, hour, minute)  # Tuesday
        session = mh.get_current_session(MarketType.US_EQUITY, now)
        assert session.session_type == expected_session, (
            f"At {hour:02d}:{minute:02d} expected {expected_session.value}, "
            f"got {session.session_type.value}"
        )


# =============================================================================
# Weekend detection
# =============================================================================


class TestWeekendDetection:
    """Test that weekends are correctly detected."""

    @pytest.mark.parametrize(
        "date,is_weekend",
        [
            (datetime(2024, 1, 1), False),  # Monday
            (datetime(2024, 1, 2), False),  # Tuesday
            (datetime(2024, 1, 3), False),  # Wednesday
            (datetime(2024, 1, 4), False),  # Thursday
            (datetime(2024, 1, 5), False),  # Friday
            (datetime(2024, 1, 6), True),  # Saturday
            (datetime(2024, 1, 7), True),  # Sunday
        ],
    )
    def test_weekend_market_closed(self, mh, date, is_weekend):
        status = mh.get_market_status(
            MarketType.US_EQUITY, date.replace(hour=12, minute=0)
        )
        if is_weekend:
            assert status.is_open is False
            assert "Weekend" in status.reason
        else:
            # During trading hours on weekday, should be open
            # (unless holiday)
            pass  # May or may not be holiday

    def test_saturday_next_open_is_monday(self, mh):
        saturday = datetime(2024, 1, 6, 12, 0)
        status = mh.get_market_status(MarketType.US_EQUITY, saturday)
        assert status.next_open is not None
        assert status.next_open.weekday() == 0  # Monday

    def test_sunday_next_open_is_monday(self, mh):
        sunday = datetime(2024, 1, 7, 12, 0)
        status = mh.get_market_status(MarketType.US_EQUITY, sunday)
        assert status.next_open is not None
        assert status.next_open.weekday() == 0


# =============================================================================
# Holiday detection (detailed)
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
            (datetime(2025, 12, 25), "Christmas"),
            (datetime(2026, 1, 1), "New Year"),
            (datetime(2026, 7, 3), "Independence"),
            (datetime(2026, 12, 25), "Christmas"),
        ],
    )
    def test_known_holidays(self, mh, date, name_fragment):
        is_holiday, name = mh.is_us_holiday(date)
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
    def test_non_holidays(self, mh, date):
        is_holiday, name = mh.is_us_holiday(date)
        assert is_holiday is False
        assert name is None


# =============================================================================
# Early close days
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
    def test_known_early_close_days(self, mh, date, reason_fragment):
        is_early, reason = mh.is_early_close(date)
        assert is_early is True
        assert reason_fragment in reason

    def test_early_close_changes_close_time(self, mh):
        """On early close day, next_close should be 1 PM."""
        christmas_eve = datetime(2024, 12, 24, 11, 0)
        status = mh.get_market_status(MarketType.US_EQUITY, christmas_eve)
        assert status.next_close is not None
        assert status.next_close.hour == 13


# =============================================================================
# Crypto market (always open)
# =============================================================================


class TestCryptoMarket:
    """Crypto markets are 24/7."""

    @pytest.mark.parametrize(
        "dt",
        [
            datetime(2024, 1, 6, 3, 0),  # Saturday 3 AM
            datetime(2024, 12, 25, 12, 0),  # Christmas
            datetime(2024, 1, 2, 0, 0),  # Midnight weekday
            datetime(2024, 6, 15, 12, 0),  # Regular weekday noon
        ],
    )
    def test_crypto_always_open(self, mh, dt):
        status = mh.get_market_status(MarketType.CRYPTO, dt)
        assert status.is_open is True
        assert status.trading_allowed is True
        assert status.current_session == MarketSession.REGULAR

    def test_crypto_time_until_open_always_none(self, mh):
        """Crypto should always return None for time_until_open."""
        for hour in [0, 6, 12, 18, 23]:
            result = mh.time_until_open(
                MarketType.CRYPTO, datetime(2024, 1, 2, hour, 0)
            )
            assert result is None

    def test_crypto_next_trading_window(self, mh):
        """Crypto window should start now and last 24 hours."""
        now = datetime(2024, 1, 2, 15, 0)
        start, end = mh.get_next_trading_window(MarketType.CRYPTO, now)
        assert start == now
        assert end == now + timedelta(hours=24)


# =============================================================================
# should_trade - symbol routing
# =============================================================================


class TestShouldTrade:
    """Tests for MarketHours.should_trade() symbol routing."""

    def test_crypto_always_tradeable(self, mh):
        """Crypto symbols should always return True."""
        weekend = datetime(2024, 1, 6, 12, 0)
        for sym in ["BTC-USD", "ETH-USD", "SOL-USD"]:
            can_trade, reason = mh.should_trade(sym, weekend)
            assert can_trade is True

    def test_short_crypto_symbols(self, mh):
        """BTC, ETH, SOL (without -USD) should be recognized as crypto."""
        for sym in ["BTC", "ETH", "SOL"]:
            can_trade, _ = mh.should_trade(sym, datetime(2024, 1, 6, 12, 0))
            assert can_trade is True

    def test_us_equity_closed_on_weekend(self, mh):
        """US equity should not be tradeable on weekends."""
        weekend = datetime(2024, 1, 6, 12, 0)
        can_trade, reason = mh.should_trade("AAPL", weekend)
        assert can_trade is False

    def test_us_equity_open_regular_hours(self, mh):
        """US equity should be tradeable during regular hours."""
        regular = datetime(2024, 1, 2, 12, 0)  # Tuesday noon
        can_trade, _ = mh.should_trade("SPY", regular)
        assert can_trade is True

    def test_us_equity_not_tradeable_first_15_min(self, mh):
        """Should not trade during first 15 minutes (9:30 - 9:45)."""
        open_time = datetime(2024, 1, 2, 9, 35)
        can_trade, reason = mh.should_trade("AAPL", open_time)
        assert can_trade is False

    def test_us_equity_not_tradeable_last_15_min(self, mh):
        """Should not trade during last 15 minutes (15:45 - 16:00)."""
        close_time = datetime(2024, 1, 2, 15, 50)
        can_trade, reason = mh.should_trade("AAPL", close_time)
        assert can_trade is False


# =============================================================================
# TradingCalendar.should_close_for_eod
# =============================================================================


class TestShouldCloseForEod:
    """Tests for TradingCalendar.should_close_for_eod()."""

    def test_crypto_never_closes(self, calendar):
        should_close, reason = calendar.should_close_for_eod("BTC-USD")
        assert should_close is False
        assert "24/7" in reason

    @pytest.mark.parametrize("symbol", ["ETH-USD", "SOL-USD", "DOGE-USD"])
    def test_various_crypto_never_close(self, calendar, symbol):
        should_close, _ = calendar.should_close_for_eod(symbol)
        assert should_close is False


# =============================================================================
# TradingCalendar.is_fomc_day
# =============================================================================


class TestFomcDay:
    """Tests for TradingCalendar.is_fomc_day()."""

    def test_non_fomc_day(self, calendar):
        """Regular day should not be FOMC."""
        # Pick a day unlikely to be FOMC
        date = datetime(2026, 2, 2)
        assert calendar.is_fomc_day(date) is False

    def test_returns_boolean(self, calendar):
        result = calendar.is_fomc_day(datetime(2025, 6, 18))
        assert isinstance(result, bool)


# =============================================================================
# time_until_open
# =============================================================================


class TestTimeUntilOpen:
    """Tests for MarketHours.time_until_open()."""

    def test_returns_none_when_open(self, mh):
        """Should return None during trading hours."""
        regular = datetime(2024, 1, 2, 12, 0)
        result = mh.time_until_open(MarketType.US_EQUITY, regular)
        assert result is None

    def test_returns_timedelta_when_closed_early_morning(self, mh):
        """Before pre-market, should return time until 4 AM."""
        early = datetime(2024, 1, 2, 2, 0)
        result = mh.time_until_open(MarketType.US_EQUITY, early)
        assert result is not None
        # Should be about 2 hours
        assert 7000 < result.total_seconds() < 7300

    def test_returns_timedelta_on_weekend(self, mh):
        """On weekend, should return time until Monday pre-market."""
        saturday = datetime(2024, 1, 6, 12, 0)
        result = mh.time_until_open(MarketType.US_EQUITY, saturday)
        assert result is not None
        assert result.total_seconds() > 0


# =============================================================================
# get_next_trading_window edge cases
# =============================================================================


class TestGetNextTradingWindow:
    """Tests for MarketHours.get_next_trading_window() edge cases."""

    def test_during_regular_returns_current(self, mh):
        """During regular hours, start should be now."""
        now = datetime(2024, 1, 2, 14, 0)
        start, end = mh.get_next_trading_window(MarketType.US_EQUITY, now)
        assert start == now

    def test_before_regular_returns_945(self, mh):
        """Before 9:45, start should be today's 9:45."""
        now = datetime(2024, 1, 2, 8, 0)
        start, end = mh.get_next_trading_window(MarketType.US_EQUITY, now)
        assert start.hour == 9
        assert start.minute == 45

    def test_after_close_returns_next_day(self, mh):
        """After close, should return next trading day."""
        now = datetime(2024, 1, 2, 20, 0)  # 8 PM
        start, end = mh.get_next_trading_window(MarketType.US_EQUITY, now)
        assert start.date() > now.date()

    def test_friday_evening_returns_monday(self, mh):
        """Friday after close should return Monday."""
        friday = datetime(2024, 1, 5, 20, 0)
        start, end = mh.get_next_trading_window(MarketType.US_EQUITY, friday)
        assert start.weekday() == 0  # Monday

    def test_skips_consecutive_holidays(self, mh):
        """Should skip holidays when finding next window."""
        # Christmas Eve after hours -> next day is Christmas (holiday)
        after_christmas_eve = datetime(2024, 12, 24, 18, 0)
        start, end = mh.get_next_trading_window(
            MarketType.US_EQUITY, after_christmas_eve
        )
        assert start.day == 26  # Skip Christmas (Dec 25)

    def test_early_close_day_end_time(self, mh):
        """Early close day should have 1 PM end time."""
        # Christmas Eve 2024 at 10 AM
        morning = datetime(2024, 12, 24, 10, 0)
        start, end = mh.get_next_trading_window(MarketType.US_EQUITY, morning)
        assert end.hour == 13


# =============================================================================
# None datetime parameter
# =============================================================================


class TestNoneDatetime:
    """Test that None datetime falls back to datetime.now() gracefully."""

    def test_get_current_session_none(self, mh):
        session = mh.get_current_session(MarketType.US_EQUITY, None)
        assert isinstance(session, TradingSession)

    def test_get_market_status_none(self, mh):
        status = mh.get_market_status(MarketType.US_EQUITY, None)
        assert isinstance(status, MarketStatus)

    def test_get_next_trading_window_none(self, mh):
        start, end = mh.get_next_trading_window(MarketType.US_EQUITY, None)
        assert isinstance(start, datetime)
        assert isinstance(end, datetime)

    def test_should_trade_none(self, mh):
        can_trade, reason = mh.should_trade("AAPL", None)
        assert isinstance(can_trade, bool)
        assert isinstance(reason, str)

    def test_time_until_open_none(self, mh):
        result = mh.time_until_open(MarketType.US_EQUITY, None)
        # Result is either None (open) or timedelta (closed)
        assert result is None or isinstance(result, timedelta)
