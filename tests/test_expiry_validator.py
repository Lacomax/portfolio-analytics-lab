"""Tests for src.ib_live.expiry_validator — futures expiry date validation against IB."""

from __future__ import annotations

import logging
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.ib_live.expiry_validator import (
    MAX_ACCEPTABLE_DELTA_DAYS,
    _parse_ib_date,
    validate_futures_expiry,
)

# ---------------------------------------------------------------------------
# _parse_ib_date
# ---------------------------------------------------------------------------


class TestParseIBDate:
    def test_yyyymmdd(self) -> None:
        assert _parse_ib_date("20260620") == date(2026, 6, 20)

    def test_yyyymm_returns_last_day(self) -> None:
        # Unresolved month — returns last day of month
        assert _parse_ib_date("202603") == date(2026, 3, 31)

    def test_empty_string(self) -> None:
        assert _parse_ib_date("") is None

    def test_invalid_string(self) -> None:
        assert _parse_ib_date("not-a-date") is None

    def test_short_string(self) -> None:
        assert _parse_ib_date("2026") is None


# ---------------------------------------------------------------------------
# validate_futures_expiry — skip conditions
# ---------------------------------------------------------------------------


class TestValidateSkips:
    def test_skip_non_futures(self) -> None:
        """Non-FUT contracts are silently skipped."""
        contract = SimpleNamespace(secType="STK", lastTradeDateOrContractMonth="20260620")
        cache: dict[str, bool] = {}
        validate_futures_expiry("AAPL", contract, cache)
        assert len(cache) == 0

    def test_skip_no_date(self) -> None:
        """Futures without lastTradeDateOrContractMonth are skipped."""
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="")
        cache: dict[str, bool] = {}
        validate_futures_expiry("MES-FUT", contract, cache)
        assert len(cache) == 0

    def test_cache_hit_skips(self) -> None:
        """Second call with same symbol+date hits cache and skips."""
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260620")
        cache: dict[str, bool] = {"MES-FUT_20260620": True}
        notify = MagicMock()
        validate_futures_expiry("MES-FUT", contract, cache, notify_fn=notify)
        notify.assert_not_called()

    def test_unknown_symbol_skips(self) -> None:
        """Symbol not in registry is skipped gracefully."""
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260620")
        cache: dict[str, bool] = {}
        # UNKNOWN-FUT won't be in symbol_registry
        validate_futures_expiry("UNKNOWN-FUT", contract, cache)
        assert "UNKNOWN-FUT_20260620" in cache  # Still cached (no-op)


# ---------------------------------------------------------------------------
# validate_futures_expiry — matching dates
# ---------------------------------------------------------------------------


class TestValidateMatching:
    def test_exact_match_no_alert(self) -> None:
        """When our date matches IB's date exactly, no alert is sent."""
        # MES-FUT uses third_friday. June 2026 third Friday = June 19.
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260619")
        cache: dict[str, bool] = {}
        notify = MagicMock()
        validate_futures_expiry("MES-FUT", contract, cache, notify_fn=notify)
        notify.assert_not_called()
        assert "MES-FUT_20260619" in cache

    def test_small_delta_no_telegram(self, caplog: pytest.LogCaptureFixture) -> None:
        """Delta of 1-2 days logs INFO but does NOT send Telegram."""
        # MES-FUT third_friday June 2026 = June 19.
        # Simulate IB returning June 20 (1 day off).
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260620")
        cache: dict[str, bool] = {}
        notify = MagicMock()
        with caplog.at_level(logging.INFO):
            validate_futures_expiry("MES-FUT", contract, cache, notify_fn=notify)
        notify.assert_not_called()
        assert "minor delta" in caplog.text.lower() or "delta=1d" in caplog.text


# ---------------------------------------------------------------------------
# validate_futures_expiry — mismatches (alert path)
# ---------------------------------------------------------------------------


class TestValidateMismatch:
    def test_large_delta_sends_telegram(self) -> None:
        """Delta > 2 days triggers WARNING + Telegram notification."""
        # MES-FUT third_friday June 2026 = June 19.
        # Simulate IB returning June 25 (6 days off).
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260625")
        cache: dict[str, bool] = {}
        notify = MagicMock()
        validate_futures_expiry("MES-FUT", contract, cache, notify_fn=notify)
        notify.assert_called_once()
        call_html = notify.call_args[0][0]
        assert "EXPIRY MISMATCH" in call_html
        assert "MES-FUT" in call_html
        assert "6 day(s)" in call_html

    def test_large_delta_logs_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        """Delta > 2 days logs WARNING message."""
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260625")
        cache: dict[str, bool] = {}
        with caplog.at_level(logging.WARNING):
            validate_futures_expiry("MES-FUT", contract, cache)
        assert "EXPIRY MISMATCH" in caplog.text

    def test_notify_fn_exception_swallowed(self, caplog: pytest.LogCaptureFixture) -> None:
        """If notify_fn raises, the exception is caught (no crash)."""
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260625")
        cache: dict[str, bool] = {}
        notify = MagicMock(side_effect=RuntimeError("Telegram down"))
        with caplog.at_level(logging.DEBUG):
            validate_futures_expiry("MES-FUT", contract, cache, notify_fn=notify)
        notify.assert_called_once()
        # Should not raise, and should have been cached
        assert "MES-FUT_20260625" in cache


# ---------------------------------------------------------------------------
# validate_futures_expiry — cache key includes contract month
# ---------------------------------------------------------------------------


class TestValidateCacheKey:
    def test_different_months_both_validated(self) -> None:
        """After a roll, the new contract month generates a new cache key."""
        cache: dict[str, bool] = {}
        notify = MagicMock()

        # June contract
        c1 = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260619")
        validate_futures_expiry("MES-FUT", c1, cache, notify_fn=notify)
        assert "MES-FUT_20260619" in cache

        # September contract (after roll)
        c2 = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260918")
        validate_futures_expiry("MES-FUT", c2, cache, notify_fn=notify)
        assert "MES-FUT_20260918" in cache
        assert len(cache) == 2

    def test_max_acceptable_delta_constant(self) -> None:
        """Verify the threshold constant is 2 days."""
        assert MAX_ACCEPTABLE_DELTA_DAYS == 2


# ---------------------------------------------------------------------------
# validate_futures_expiry — grain contracts with biz_day_before_15th
# ---------------------------------------------------------------------------


class TestValidateGrains:
    def test_zw_correct_expiry_no_alert(self) -> None:
        """ZW-FUT March 2026: biz_day_before_15th = March 13 (Friday).
        If IB says March 13, no alert."""
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260313")
        cache: dict[str, bool] = {}
        notify = MagicMock()
        validate_futures_expiry("ZW-FUT", contract, cache, notify_fn=notify)
        notify.assert_not_called()

    def test_zc_wrong_would_alert(self) -> None:
        """If ZC-FUT IB says March 31 but we calculate March 13, delta=18 → alert."""
        contract = SimpleNamespace(secType="FUT", lastTradeDateOrContractMonth="20260331")
        cache: dict[str, bool] = {}
        notify = MagicMock()
        validate_futures_expiry("ZC-FUT", contract, cache, notify_fn=notify)
        notify.assert_called_once()
        call_html = notify.call_args[0][0]
        assert "18 day(s)" in call_html
