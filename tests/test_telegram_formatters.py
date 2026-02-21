"""
Tests for src/telegram/formatters.py - Pure formatting functions.

These functions have no I/O, no state, no network calls.
All tests are fast and deterministic.
"""

from datetime import UTC, datetime, timedelta

import pytest

from src.telegram.formatters import (
    PORTFOLIO_FLAG_LETTERS,
    PORTFOLIO_KEYS,
    PORTFOLIO_NAMES,
    PORTFOLIO_SHORT_NAMES,
    calc_position_pnl,
    extract_portfolios,
    format_countdown,
    format_duration,
    format_entry_time,
    format_shares,
    format_signal_detail,
    get_market,
    get_market_prefix,
    market_sort_key,
    short_exit_reason,
    truncate_message,
)

# =========================================================================
# extract_portfolios
# =========================================================================


class TestExtractPortfolios:
    """Tests for extract_portfolios()."""

    def test_v4_structure(self):
        """V4 state has nested 'portfolios' key."""
        state = {
            "portfolios": {
                "conservative": {"equity": 10000},
                "hybrid": {"equity": 9500},
            },
            "metadata": {"version": "v4"},
        }
        result = extract_portfolios(state)
        assert "conservative" in result
        assert "hybrid" in result
        assert "metadata" not in result

    def test_v3_structure_fallback(self):
        """V3 state has flat structure (no 'portfolios' key)."""
        state = {"con": {"equity": 10000}, "hybrid": {"equity": 9500}}
        result = extract_portfolios(state)
        assert "con" in result
        assert "hybrid" in result

    def test_empty_state(self):
        """Empty state returns empty dict."""
        assert extract_portfolios({}) == {}


# =========================================================================
# format_shares
# =========================================================================


class TestFormatShares:
    """Tests for format_shares()."""

    def test_fractional_shares(self):
        assert format_shares(0.02) == "x0.02"
        assert format_shares(0.95) == "x0.95"

    def test_integer_shares(self):
        assert format_shares(215) == "x215"
        assert format_shares(1) == "x1"

    def test_thousands(self):
        assert format_shares(1500) == "x1.5K"
        assert format_shares(25900) == "x25.9K"

    def test_millions(self):
        assert format_shares(1500000) == "x1.5M"

    def test_zero(self):
        assert format_shares(0) == "x0.00"

    def test_boundary_999(self):
        assert format_shares(999) == "x999"

    def test_boundary_1000(self):
        assert format_shares(1000) == "x1.0K"


# =========================================================================
# calc_position_pnl
# =========================================================================


class TestCalcPositionPnl:
    """Tests for calc_position_pnl()."""

    def test_long_profit(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "long"}
        assert calc_position_pnl(pos, 110) == pytest.approx(100.0)

    def test_long_loss(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "long"}
        assert calc_position_pnl(pos, 90) == pytest.approx(-100.0)

    def test_short_profit(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "short"}
        assert calc_position_pnl(pos, 90) == pytest.approx(100.0)

    def test_short_loss(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "short"}
        assert calc_position_pnl(pos, 110) == pytest.approx(-100.0)

    def test_breakeven(self):
        pos = {"entry_price": 50, "shares": 5, "direction": "long"}
        assert calc_position_pnl(pos, 50) == pytest.approx(0.0)

    def test_missing_fields_default(self):
        """Empty position dict -> 0.0 P&L (no crash)."""
        pos = {}
        assert calc_position_pnl(pos, 100) == pytest.approx(0.0)

    def test_direction_case_insensitive(self):
        """Direction string is case-insensitive (LONG == long)."""
        pos = {"entry_price": 100, "shares": 10, "direction": "LONG"}
        assert calc_position_pnl(pos, 110) == pytest.approx(100.0)

    def test_direction_short_uppercase(self):
        """Direction SHORT (uppercase) works correctly."""
        pos = {"entry_price": 100, "shares": 10, "direction": "SHORT"}
        assert calc_position_pnl(pos, 90) == pytest.approx(100.0)


# =========================================================================
# format_countdown
# =========================================================================


class TestFormatCountdown:
    """Tests for format_countdown()."""

    def test_zero(self):
        assert format_countdown(0) == "now"

    def test_negative(self):
        assert format_countdown(-5) == "now"

    def test_minutes_only(self):
        assert format_countdown(45) == "45m"

    def test_hours_and_minutes(self):
        assert format_countdown(83) == "1h23m"

    def test_exact_hour(self):
        assert format_countdown(60) == "1h00m"

    def test_days_and_hours(self):
        assert format_countdown(1500) == "1d1h"

    def test_one_minute(self):
        assert format_countdown(1) == "1m"

    def test_59_minutes(self):
        assert format_countdown(59) == "59m"


# =========================================================================
# format_duration
# =========================================================================


class TestFormatDuration:
    """Tests for format_duration()."""

    def test_minutes(self):
        assert format_duration(23) == "23m"

    def test_hours(self):
        assert format_duration(120) == "2h"

    def test_days(self):
        assert format_duration(1440) == "1d"

    def test_multi_days(self):
        assert format_duration(2880) == "2d"

    def test_zero(self):
        assert format_duration(0) == "0m"


# =========================================================================
# get_market
# =========================================================================


_GET_MARKET_CASES = [
    ("BTC-USD", "crypto"),
    ("ETH-USD", "crypto"),
    ("BA.L", "europe"),
    ("TEF.MC", "europe"),
    ("BNP.PA", "europe"),
    ("SAP.DE", "europe"),
    ("ENEL.MI", "europe"),
    ("9984.T", "asia"),
    ("1810.HK", "asia"),
    ("D05.SI", "asia"),
    ("TCS.NS", "asia"),
    ("VOD.JO", "emerging"),
    ("YPF.BA", "emerging"),
    ("AAPL", "us"),
    ("GOOGL", "us"),
    ("SHOP.CA", "us"),
]


class TestGetMarket:
    """Tests for get_market()."""

    @pytest.mark.parametrize(
        "symbol,expected",
        _GET_MARKET_CASES,
        ids=[s for s, _ in _GET_MARKET_CASES],
    )
    def test_market_classification(self, symbol, expected):
        """Symbol suffix -> correct market category."""
        assert get_market(symbol) == expected


# =========================================================================
# get_market_prefix
# =========================================================================


_GET_MARKET_PREFIX_CASES = [
    ("BTC-USD", "CR"),
    ("BA.L", "EU"),
    ("SAP.DE", "EU"),
    ("9984.T", "AS"),
    ("D05.SI", "AS"),
    ("TCS.NS", "EM"),
    ("VOD.JO", "EM"),
    ("AAPL", "US"),
    ("TSLA", "US"),
]


class TestGetMarketPrefix:
    """Tests for get_market_prefix()."""

    @pytest.mark.parametrize(
        "symbol,expected",
        _GET_MARKET_PREFIX_CASES,
        ids=[s for s, _ in _GET_MARKET_PREFIX_CASES],
    )
    def test_prefix_for_symbol(self, symbol, expected):
        """Symbol -> 2-letter market prefix for Telegram display."""
        assert get_market_prefix(symbol) == expected


# =========================================================================
# short_exit_reason
# =========================================================================


_SHORT_EXIT_CASES = [
    ("TRAILING_STOP", "TRL"),
    ("trailing_stop_hit", "TRL"),
    ("trailing_stop", "TRL"),
    ("Trailing_Stop", "TRL"),
    ("STOP_LOSS", "STP"),
    ("BREAKEVEN_STOP", "BEV"),
    ("TARGET_HIT", "TGT"),
    ("TIME_EXIT", "TIM"),
    ("24H_EXIT", "TIM"),
    ("MANUAL_CLOSE", "MAN"),
    ("EOD_CLOSE", "EOD"),
    ("MARKET_CLOSE", "EOD"),
    ("US_MARKET_CLOSE", "EOD"),
    ("PARTIAL_EXIT", "50%"),
    ("PROTECTIVE_STOP", "PRO"),
    ("SOMETHING", "SOM"),
    ("", ""),
]


class TestShortExitReason:
    """Tests for short_exit_reason()."""

    @pytest.mark.parametrize(
        "reason,expected",
        _SHORT_EXIT_CASES,
        ids=[f"{r or 'empty'}->{e or 'empty'}" for r, e in _SHORT_EXIT_CASES],
    )
    def test_exit_reason_abbreviation(self, reason, expected):
        """Exit reason string -> 3-char abbreviation."""
        assert short_exit_reason(reason) == expected


# =========================================================================
# truncate_message
# =========================================================================


class TestTruncateMessage:
    """Tests for truncate_message()."""

    def test_short_message_unchanged(self):
        msg = "Hello world"
        assert truncate_message(msg) == msg

    def test_exactly_at_limit(self):
        msg = "x" * 4096
        assert truncate_message(msg) == msg

    def test_over_limit_truncated(self):
        """Message over 4096 chars -> truncated with suffix."""
        msg = "x" * 5000
        result = truncate_message(msg)
        assert len(result) <= 4096
        assert result.endswith("... (truncated)</i>")

    def test_custom_limit(self):
        msg = "x" * 100
        result = truncate_message(msg, max_length=50)
        assert len(result) <= 50

    def test_newline_break_preferred(self):
        """Truncation prefers breaking at newline boundaries."""
        msg = "line1\n" * 800  # ~4800 chars
        result = truncate_message(msg, max_length=100)
        assert result.endswith("... (truncated)</i>")


# =========================================================================
# format_signal_detail
# =========================================================================


class TestFormatSignalDetail:
    """Tests for format_signal_detail()."""

    def test_high_price(self):
        """Prices >= $10 -> integer formatting (E:150)."""
        signal = {
            "symbol": "AAPL",
            "entry_price": 150,
            "stop_loss": 140,
            "target": 170,
            "risk_reward": 2.0,
        }
        result = format_signal_detail(signal)
        assert "AAPL" in result
        assert "E:150" in result
        assert "R:R=2.00" in result

    def test_low_price(self):
        """Prices < $1 -> 4 decimal formatting (E:0.1500)."""
        signal = {
            "symbol": "DOGE-USD",
            "entry_price": 0.15,
            "stop_loss": 0.12,
            "target": 0.20,
            "risk_reward": 1.67,
        }
        result = format_signal_detail(signal)
        assert "DOGE-USD" in result
        assert "E:0.1500" in result

    def test_medium_price(self):
        """Prices $1-$10 -> 2 decimal formatting (E:2.50)."""
        signal = {
            "symbol": "BARC.L",
            "entry_price": 2.50,
            "stop_loss": 2.30,
            "target": 2.90,
            "risk_reward": 2.0,
        }
        result = format_signal_detail(signal)
        assert "E:2.50" in result


# =========================================================================
# format_entry_time
# =========================================================================


class TestFormatEntryTime:
    """Tests for format_entry_time()."""

    def test_empty_string(self):
        display, dur = format_entry_time("")
        assert display == "--/-- --:--"
        assert dur == "--"

    def test_valid_time(self):
        # Use a time 2 hours ago (tz-aware UTC)
        two_hours_ago = (datetime.now(tz=UTC) - timedelta(hours=2)).isoformat()
        display, dur = format_entry_time(two_hours_ago)
        assert display != "--/-- --:--"
        assert dur == "2h"

    def test_invalid_time(self):
        display, dur = format_entry_time("not-a-date")
        assert display == "--/-- --:--"
        assert dur == "--"

    def test_with_timezone(self):
        # ISO format with Z suffix (tz-aware UTC)
        two_days_ago = (datetime.now(tz=UTC) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        display, dur = format_entry_time(two_days_ago)
        assert display != "--/-- --:--"
        assert dur == "2d"


# =========================================================================
# market_sort_key
# =========================================================================


class TestMarketSortKey:
    """Tests for market_sort_key()."""

    def test_europe_first(self):
        assert market_sort_key("BA.L")[0] == 0
        assert market_sort_key("SAP.DE")[0] == 0

    def test_us_second(self):
        assert market_sort_key("AAPL")[0] == 1

    def test_crypto_third(self):
        assert market_sort_key("BTC-USD")[0] == 2

    def test_asia_fourth(self):
        assert market_sort_key("9984.T")[0] == 4

    def test_sort_order(self):
        symbols = ["AAPL", "BTC-USD", "BA.L", "9984.T"]
        sorted_symbols = sorted(symbols, key=market_sort_key)
        assert sorted_symbols[0] == "BA.L"  # Europe
        assert sorted_symbols[1] == "AAPL"  # US
        assert sorted_symbols[2] == "BTC-USD"  # Crypto
        assert sorted_symbols[3] == "9984.T"  # Asia


# =========================================================================
# Constants
# =========================================================================


class TestConstants:
    """Tests for exported constants."""

    def test_portfolio_short_names(self):
        assert PORTFOLIO_SHORT_NAMES["conservative"] == "CON"
        assert PORTFOLIO_SHORT_NAMES["hybrid"] == "HYB"
        assert PORTFOLIO_SHORT_NAMES["smart"] == "SMT"
        assert PORTFOLIO_SHORT_NAMES["carver"] == "CVR"
        assert PORTFOLIO_SHORT_NAMES["max"] == "MAX"
        assert len(PORTFOLIO_SHORT_NAMES) == 5

    def test_portfolio_flag_letters(self):
        assert PORTFOLIO_FLAG_LETTERS["conservative"] == "C"
        assert PORTFOLIO_FLAG_LETTERS["hybrid"] == "H"
        assert PORTFOLIO_FLAG_LETTERS["smart"] == "S"
        assert PORTFOLIO_FLAG_LETTERS["carver"] == "K"
        assert PORTFOLIO_FLAG_LETTERS["max"] == "M"
        assert len(PORTFOLIO_FLAG_LETTERS) == 5

    def test_portfolio_keys(self):
        assert len(PORTFOLIO_KEYS) == 5
        assert PORTFOLIO_KEYS[0] == "conservative"
        assert PORTFOLIO_KEYS[-1] == "max"

    def test_portfolio_names(self):
        assert len(PORTFOLIO_NAMES) == 5
        assert PORTFOLIO_NAMES[0] == "CON"
        assert PORTFOLIO_NAMES[-1] == "MAX"

    def test_keys_and_names_aligned(self):
        """PORTFOLIO_KEYS[i] maps to PORTFOLIO_NAMES[i] via SHORT_NAMES."""
        for key, name in zip(PORTFOLIO_KEYS, PORTFOLIO_NAMES, strict=True):
            assert PORTFOLIO_SHORT_NAMES[key] == name
