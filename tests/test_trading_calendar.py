#!/usr/bin/env python3
"""
Tests for src/calendar/trading_calendar.py - Trading calendar utilities.

Covers:
- get_market_for_symbol: symbol-to-market classification
- MARKET_HOURS definitions completeness
- TradingCalendar.should_close_for_eod
- TradingCalendar.is_fomc_day
"""

from __future__ import annotations

from datetime import time

import pytest
from freezegun import freeze_time

from src.calendar.trading_calendar import (
    MARKET_HOURS,
    SYMBOL_MARKET_MAP,
    TradingCalendar,
    get_market_for_symbol,
)

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def calendar():
    """Create a TradingCalendar instance."""
    return TradingCalendar()


# =============================================================================
# get_market_for_symbol - symbol classification
# =============================================================================


class TestGetMarketForSymbol:
    """Tests for get_market_for_symbol() in trading_calendar.py."""

    # -- Crypto --

    @pytest.mark.parametrize(
        "symbol",
        ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD", "DOGE-USD", "SUI-USD"],
    )
    def test_crypto_symbols(self, symbol):
        assert get_market_for_symbol(symbol) == "CRYPTO"

    # -- UK --

    @pytest.mark.parametrize("symbol", ["BA.L", "RIO.L", "BARC.L", "HSBA.L"])
    def test_uk_symbols(self, symbol):
        assert get_market_for_symbol(symbol) == "UK"

    # -- Europe --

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

    # -- Asia --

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

    # -- Emerging markets --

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

    # -- US (default) --

    @pytest.mark.parametrize("symbol", ["AAPL", "MSFT", "GOOGL", "PLTR", "SOXS", "LABD", "HOOD"])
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
            assert market in MARKET_HOURS, (
                f"Market '{market}' from SYMBOL_MARKET_MAP has no entry in MARKET_HOURS."
            )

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

    # -- Overnight markets (CME, FOREX, CBOT_GRAIN) --

    # -- Overnight markets (CME, FOREX, CBOT_GRAIN) --
    # Note: freeze_time uses UTC; March 4, 2026 is EST (UTC-5, DST starts Mar 8)

    @freeze_time("2026-03-05 03:00:00")  # = 22:00 ET Wednesday
    def test_cme_overnight_session_not_eod(self, calendar):
        """CME at 22:00 ET is mid-session (open 18:00, close 17:00) — NOT EOD."""
        should_close, reason = calendar.should_close_for_eod("ES-FUT")
        assert should_close is False
        assert "Market open" in reason

    @freeze_time("2026-03-04 21:35:00")  # = 16:35 ET Wednesday
    def test_cme_eod_window(self, calendar):
        """CME at 16:35 ET is 25 min before 17:00 close — in EOD window."""
        should_close, reason = calendar.should_close_for_eod("ES-FUT", minutes_before_close=30)
        assert should_close is True
        assert "closes" in reason.lower() or "CME" in reason

    @freeze_time("2026-03-04 22:30:00")  # = 17:30 ET Wednesday
    def test_cme_past_close_in_break(self, calendar):
        """CME at 17:30 ET is in daily maintenance break — market closed."""
        should_close, reason = calendar.should_close_for_eod("ES-FUT")
        assert should_close is True
        assert "closed" in reason.lower()

    @freeze_time("2026-03-04 07:00:00")  # = 02:00 ET Wednesday
    def test_forex_overnight_not_eod(self, calendar):
        """Forex at 02:00 ET midweek is in session — NOT EOD."""
        should_close, _reason = calendar.should_close_for_eod("EURUSD-FX")
        assert should_close is False

    @freeze_time("2026-03-05 02:00:00")  # = 21:00 ET Wednesday
    def test_cbot_grain_overnight(self, calendar):
        """CBOT Grain at 21:00 ET is in evening session (open 20:00) — NOT EOD."""
        from unittest.mock import patch

        with patch(
            "src.calendar.trading_calendar.get_market_for_symbol", return_value="CBOT_GRAIN"
        ):
            should_close, _reason = calendar.should_close_for_eod("ZC-FUT")
            assert should_close is False

    # --- After-close behaviour (incident 2026-04-29) ---

    @freeze_time("2026-04-29 17:00:00")  # 19:00 CET — Milan closed at 17:30 CET
    def test_milan_after_close_does_not_force_eod(self, calendar):
        """Once a daytime exchange has CLOSED, ``should_close_for_eod`` must
        NOT return ``True`` — the EOD window already passed and the position
        will be held overnight. The previous ``t >= close_time`` branch
        eagerly fired ``EOD_CLOSE`` after Milan closed, paper went through,
        IB couldn't execute (exchange shut), and the IB orphan persisted.
        See incident 2026-04-29.
        """
        from unittest.mock import patch

        with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value="EU"):
            should_close, reason = calendar.should_close_for_eod("SPM.MI")
        assert should_close is False, (
            f"After-close EOD must NOT fire (got reason={reason!r}). "
            f"That is what produced the SPM/VAR orphans on 2026-04-29."
        )

    @freeze_time("2026-04-29 14:55:00")  # 16:55 CET — EU closes 17:30 CET
    def test_eu_within_eod_window_still_fires(self, calendar):
        """The legitimate pre-close EOD window must keep firing — only the
        ``t >= close_time`` branch is wrong, not the pre-close window."""
        from unittest.mock import patch

        with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value="EU"):
            should_close, _ = calendar.should_close_for_eod("SPM.MI", minutes_before_close=45)
        # 16:55 CET is 35 min before 17:30 close → inside 45-min window
        assert should_close is True

    # --- Exchange holidays (incident-prep 2026-05-01) ---

    @freeze_time("2026-05-01 09:00:00")  # 11:00 CET, regular EU trading hours
    def test_may_1_eu_markets_closed(self, calendar):
        """May 1 (Labour Day) is a holiday in all major Eurozone exchanges.
        ``should_close_for_eod`` must return False (the bot must not eagerly
        close paper at a stale price like SPM/VAR did on 2026-04-29) AND
        ``is_market_open`` must return False so the trail-stop gate from
        PR #53 short-circuits exit evaluation."""
        from unittest.mock import patch

        markets = ["EU"]
        for market in markets:
            with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value=market):
                # is_market_open must return False on the holiday
                assert calendar.is_market_open("SPM.MI") is False, (
                    f"{market} should be CLOSED on 2026-05-01 (Labour Day)"
                )
                # should_close_for_eod must NOT fire (we want to hold over the
                # holiday, not close at stale prices)
                should_close, _ = calendar.should_close_for_eod("SPM.MI")
                assert should_close is False, (
                    f"{market} should_close_for_eod must be False on holiday "
                    f"(otherwise paper closes at stale price -> IB orphan)"
                )

    @freeze_time("2026-05-01 09:00:00")  # 11:00 CET / 04:00 ET / 20:00 JST
    def test_may_1_uk_us_jp_still_open(self, calendar):
        """May 1 is NOT a UK / US / Japan holiday — those exchanges open
        normally. UK Early May Bank Holiday is Mon May 4 (different day).
        Regression guard: holiday handling must be per-market, not global."""
        from unittest.mock import patch

        # UK at 11:00 CET = 10:00 BST → London open (8:00-16:30 BST)
        with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value="UK"):
            assert calendar.is_market_open("BARC.L") is True

    @freeze_time("2026-05-04 09:00:00")  # 10:00 BST — UK Early May Bank Holiday
    def test_may_4_uk_closed_eu_open(self, calendar):
        """Mon May 4, 2026 is UK's Early May Bank Holiday. EU markets are
        open that day (their Labour Day was Friday)."""
        from unittest.mock import patch

        with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value="UK"):
            assert calendar.is_market_open("BARC.L") is False
        with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value="EU"):
            assert calendar.is_market_open("SPM.MI") is True

    @freeze_time("2026-04-29 16:00:00")  # 18:00 CET — Milan closed since 17:30
    def test_eu_after_close_us_still_open(self, calendar):
        """At 16:00 UTC = 12:00 ET, NYSE is mid-session (hours from close).
        Milan has been closed 30 min. After fix, NEITHER should fire EOD."""
        from unittest.mock import patch

        # NYSE: 12:00 ET, close at 16:00 ET → 4h before close, well outside
        # 30-min EOD window; should be False (regression guard).
        with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value="US"):
            should_close_us, _ = calendar.should_close_for_eod("AAPL")
        assert should_close_us is False

        # Milan: closed at 17:30 CET = 15:30 UTC; at 16:00 UTC the exchange
        # has been shut for 30 min. EOD window already passed; should be
        # False (the bug branch must not fire).
        with patch("src.calendar.trading_calendar.get_market_for_symbol", return_value="EU"):
            should_close_eu, _ = calendar.should_close_for_eod("SPM.MI")
        assert should_close_eu is False


# =============================================================================
# TradingCalendar.is_fomc_day
# =============================================================================


class TestFomcDay:
    """Tests for TradingCalendar.is_fomc_day()."""

    def test_non_fomc_day(self, calendar):
        """Regular day should not be FOMC."""
        from datetime import datetime

        # Pick a day unlikely to be FOMC
        date = datetime(2026, 2, 2)
        assert calendar.is_fomc_day(date) is False

    def test_returns_boolean(self, calendar):
        from datetime import datetime

        result = calendar.is_fomc_day(datetime(2025, 6, 18))
        assert isinstance(result, bool)
