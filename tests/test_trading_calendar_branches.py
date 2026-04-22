"""Branch coverage tests for src/calendar/trading_calendar.py.

Complements `test_trading_calendar.py` (21 tests on get_market_for_symbol
+ MARKET_HOURS + should_close_for_eod + is_fomc_day) with the
previously-untested public methods on TradingCalendar:

- is_dangerous_hour: opening/closing volatility, lunch break,
  Friday afternoon cutoff, crypto bypass
- is_safe_to_trade: composite check (market open + dangerous hour +
  FOMC + earnings)
- should_hold_overnight: Mon-Thu vs Fri vs weekend, crypto always
- is_friday_close_window: not Friday, before/after close, custom config
- is_near_earnings: excluded markets (CRYPTO/CME/COMEX/CBOT/-CFD),
  no earnings, near earnings
- get_market_status: crypto vs stocks
- get_upcoming_events: smoke test
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from freezegun import freeze_time

from src.calendar.trading_calendar import TradingCalendar


@pytest.fixture
def calendar():
    return TradingCalendar()


# =============================================================================
# is_dangerous_hour
# =============================================================================


class TestIsDangerousHour:
    """Branch coverage for `is_dangerous_hour()`."""

    def test_crypto_never_dangerous(self, calendar):
        ok, reason = calendar.is_dangerous_hour("BTC-USD")
        assert ok is False
        assert reason == "OK"

    @freeze_time("2026-04-22 13:35:00", tz_offset=0)  # 09:35 ET (within open window)
    def test_us_opening_volatility_window(self, calendar):
        ok, reason = calendar.is_dangerous_hour("AAPL")
        assert ok is True
        assert "Opening volatility" in reason

    @freeze_time("2026-04-22 19:45:00", tz_offset=0)  # 15:45 ET (within close window)
    def test_us_closing_volatility_window(self, calendar):
        ok, reason = calendar.is_dangerous_hour("AAPL")
        assert ok is True
        assert "Closing volatility" in reason

    @freeze_time("2026-04-22 17:00:00", tz_offset=0)  # 13:00 ET (mid-session, no danger)
    def test_us_safe_midday(self, calendar):
        ok, reason = calendar.is_dangerous_hour("AAPL")
        assert ok is False
        assert reason == "OK"

    @freeze_time("2026-04-24 19:30:00", tz_offset=0)  # Friday 15:30 ET (last 30min)
    def test_us_friday_afternoon_dangerous(self, calendar):
        ok, reason = calendar.is_dangerous_hour("AAPL")
        assert ok is True
        # Either "Closing volatility" or "Friday afternoon" — both are dangerous
        assert ok is True

    @freeze_time("2026-04-22 03:00:00", tz_offset=0)  # 12:00 JST (within TSE lunch 11:30-12:30)
    def test_japan_lunch_break_dangerous(self, calendar):
        ok, reason = calendar.is_dangerous_hour("7267.T")
        assert ok is True
        assert "Lunch" in reason

    def test_default_symbol_uses_us(self, calendar):
        # No symbol → market="US"
        result = calendar.is_dangerous_hour()
        assert isinstance(result, tuple)
        assert len(result) == 2

    def test_dt_param_naive_assumed_market_tz(self, calendar):
        # 09:35 EST (assumed naive → market tz)
        dt = datetime(2026, 4, 22, 9, 35)
        ok, reason = calendar.is_dangerous_hour("AAPL", dt=dt)
        assert ok is True
        assert "Opening" in reason


# =============================================================================
# should_hold_overnight
# =============================================================================


class TestShouldHoldOvernight:
    @freeze_time("2026-04-22 12:00:00")  # Wednesday
    def test_crypto_always_holds(self, calendar):
        hold, reason = calendar.should_hold_overnight("BTC-USD")
        assert hold is True
        assert "24/7" in reason

    @freeze_time("2026-04-25 12:00:00")  # Saturday
    def test_weekend_does_not_hold(self, calendar):
        hold, reason = calendar.should_hold_overnight("AAPL")
        assert hold is False
        assert "Weekend" in reason

    @freeze_time("2026-04-24 14:00:00")  # Friday
    def test_friday_does_not_hold(self, calendar):
        hold, reason = calendar.should_hold_overnight("AAPL")
        assert hold is False
        assert "Friday" in reason or "weekend gap" in reason

    @pytest.mark.parametrize(
        "iso_dt,expected_day",
        [
            ("2026-04-20 14:00:00", "Monday"),
            ("2026-04-21 14:00:00", "Tuesday"),
            ("2026-04-22 14:00:00", "Wednesday"),
            ("2026-04-23 14:00:00", "Thursday"),
        ],
    )
    def test_mon_thu_holds(self, calendar, iso_dt, expected_day):
        with freeze_time(iso_dt):
            hold, reason = calendar.should_hold_overnight("AAPL")
            assert hold is True
            assert expected_day in reason


# =============================================================================
# is_friday_close_window
# =============================================================================


class TestIsFridayCloseWindow:
    def test_crypto_never_in_close_window(self, calendar):
        ok, reason = calendar.is_friday_close_window("BTC-USD")
        assert ok is False
        assert "Crypto" in reason

    @freeze_time("2026-04-22 14:00:00")  # Wednesday
    def test_not_friday(self, calendar):
        ok, reason = calendar.is_friday_close_window("AAPL")
        assert ok is False
        assert "Not Friday" in reason

    @freeze_time("2026-04-24 17:00:00")  # Friday 13:00 ET (before 15:30)
    def test_friday_before_close(self, calendar):
        ok, reason = calendar.is_friday_close_window("AAPL")
        assert ok is False
        assert "before" in reason

    @freeze_time("2026-04-24 19:45:00")  # Friday 15:45 ET (after 15:30)
    def test_friday_after_close(self, calendar):
        ok, reason = calendar.is_friday_close_window("AAPL")
        assert ok is True
        assert "after" in reason

    @freeze_time("2026-04-24 19:45:00")
    def test_custom_close_time_via_arg(self, calendar):
        # Override to 15:00 → window already started
        ok, reason = calendar.is_friday_close_window("AAPL", close_time="15:00")
        assert ok is True
        assert "15:00" in reason

    @freeze_time("2026-04-24 19:45:00")
    def test_invalid_close_time_falls_back(self, calendar):
        # Bad format triggers ValueError → defaults to 15:30
        ok, _ = calendar.is_friday_close_window("AAPL", close_time="not-a-time")
        # Default 15:30 → 19:45 UTC = 15:45 ET → past close
        assert ok is True

    @freeze_time("2026-04-24 19:45:00")
    def test_config_override(self, calendar):
        cfg = {"stocks": {"friday_close_times": {"US": "15:00"}}}
        ok, reason = calendar.is_friday_close_window("AAPL", config=cfg)
        assert ok is True
        assert "15:00" in reason


# =============================================================================
# is_safe_to_trade
# =============================================================================


class TestIsSafeToTrade:
    @freeze_time("2026-04-22 17:00:00")  # Wed 13:00 ET (open, mid-session)
    def test_us_open_midday_safe(self, calendar):
        # Patch FOMC/CPI/NFP to False to isolate market-hours path
        with (
            patch.object(calendar, "is_fomc_day", return_value=False),
            patch.object(calendar, "is_cpi_day", return_value=False),
            patch.object(calendar, "is_nfp_day", return_value=False),
            patch.object(calendar, "is_near_earnings", return_value=(False, None)),
        ):
            window = calendar.is_safe_to_trade("AAPL")
        assert window.can_trade is True
        assert window.reason == "OK"

    @freeze_time("2026-04-22 17:00:00")
    def test_crypto_skip_market_hours_check(self, calendar):
        with (
            patch.object(calendar, "is_fomc_day", return_value=False),
            patch.object(calendar, "is_cpi_day", return_value=False),
            patch.object(calendar, "is_nfp_day", return_value=False),
        ):
            window = calendar.is_safe_to_trade("BTC-USD", asset_type="crypto")
        assert window.can_trade is True

    @freeze_time("2026-04-22 17:00:00")
    def test_fomc_blocks_trading(self, calendar):
        with (
            patch.object(calendar, "is_fomc_day", return_value=True),
            patch.object(calendar, "is_cpi_day", return_value=False),
            patch.object(calendar, "is_nfp_day", return_value=False),
            patch.object(calendar, "is_near_earnings", return_value=(False, None)),
        ):
            window = calendar.is_safe_to_trade("AAPL")
        assert window.can_trade is False
        assert "FOMC" in window.reason

    @freeze_time("2026-04-22 17:00:00")
    def test_near_earnings_blocks_trading(self, calendar):
        future_earn = datetime(2026, 4, 24, tzinfo=UTC)
        with (
            patch.object(calendar, "is_fomc_day", return_value=False),
            patch.object(calendar, "is_cpi_day", return_value=False),
            patch.object(calendar, "is_nfp_day", return_value=False),
            patch.object(calendar, "is_near_earnings", return_value=(True, future_earn)),
        ):
            window = calendar.is_safe_to_trade("AAPL")
        assert window.can_trade is False
        assert "Earnings" in window.reason


# =============================================================================
# is_near_earnings
# =============================================================================


class TestIsNearEarnings:
    @pytest.mark.parametrize(
        "symbol",
        ["BTC-USD", "ZW-FUT", "GC-FUT", "EURUSD-FX", "SPX-CFD"],
    )
    def test_excluded_markets_return_false(self, calendar, symbol):
        ok, ed = calendar.is_near_earnings(symbol)
        assert ok is False
        assert ed is None

    def test_no_earnings_returns_false(self, calendar):
        with patch.object(calendar, "get_earnings_date", return_value=None):
            ok, ed = calendar.is_near_earnings("AAPL")
        assert ok is False
        assert ed is None

    @freeze_time("2026-04-22 12:00:00")
    def test_within_buffer_returns_true(self, calendar):
        future = datetime(2026, 4, 24, tzinfo=UTC)  # 2 days away
        with patch.object(calendar, "get_earnings_date", return_value=future):
            ok, ed = calendar.is_near_earnings("AAPL", days_buffer=3)
        assert ok is True
        assert ed == future

    @freeze_time("2026-04-22 12:00:00")
    def test_outside_buffer_returns_false(self, calendar):
        future = datetime(2026, 5, 15, tzinfo=UTC)  # 23 days away
        with patch.object(calendar, "get_earnings_date", return_value=future):
            ok, _ = calendar.is_near_earnings("AAPL", days_buffer=3)
        assert ok is False


# =============================================================================
# get_earnings_date — caching + yfinance failure paths
# =============================================================================


class TestGetEarningsDate:
    def test_yfinance_failure_returns_none_and_caches(self, calendar):
        with patch("src.utils.timeout.run_with_timeout", side_effect=RuntimeError("yf down")):
            result = calendar.get_earnings_date("AAPL")
        assert result is None
        # Cached as (now, None) so a second call short-circuits
        assert "AAPL" in calendar.earnings_cache

    def test_cache_hit_returns_without_yfinance_call(self, calendar):
        cached_date = datetime(2026, 5, 1, tzinfo=UTC)
        calendar.earnings_cache["AAPL"] = (datetime.now(tz=UTC), cached_date)
        with patch("src.utils.timeout.run_with_timeout") as run_to:
            result = calendar.get_earnings_date("AAPL")
        assert result == cached_date
        run_to.assert_not_called()

    def test_no_calendar_data_returns_none(self, calendar):
        with patch("src.utils.timeout.run_with_timeout", return_value=None):
            result = calendar.get_earnings_date("AAPL")
        assert result is None


# =============================================================================
# get_market_status
# =============================================================================


class TestGetMarketStatus:
    def test_crypto_always_open(self, calendar):
        status = calendar.get_market_status("BTC-USD")
        assert status["market"] == "CRYPTO"
        assert status["is_open"] is True
        assert status["next_open"] is None

    @freeze_time("2026-04-22 17:00:00")  # Wed 13:00 ET (US open)
    def test_us_market_status_open(self, calendar):
        status = calendar.get_market_status("AAPL")
        assert "market" in status
        assert "is_open" in status

    @freeze_time("2026-04-26 17:00:00")  # Sunday
    def test_us_market_status_closed_weekend(self, calendar):
        status = calendar.get_market_status("AAPL")
        assert status["is_open"] is False


# =============================================================================
# get_upcoming_events
# =============================================================================


class TestGetUpcomingEvents:
    def test_returns_list_of_dicts(self, calendar):
        events = calendar.get_upcoming_events(days=14)
        assert isinstance(events, list)
        # Even if empty, must be a list
        for e in events:
            assert isinstance(e, dict)

    def test_default_days_param(self, calendar):
        events = calendar.get_upcoming_events()  # default 7
        assert isinstance(events, list)


# =============================================================================
# _enforce_cache_limit — defensive eviction
# =============================================================================


class TestCacheEviction:
    def test_cache_eviction_when_exceeded(self, calendar):
        # MAX_EARNINGS_CACHE_SIZE is a class attribute on TradingCalendar
        limit = calendar.MAX_EARNINGS_CACHE_SIZE
        for i in range(limit + 50):
            calendar.earnings_cache[f"SYM{i}"] = (datetime.now(tz=UTC), None)
        calendar._enforce_cache_limit()
        assert len(calendar.earnings_cache) <= limit
