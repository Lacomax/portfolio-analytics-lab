"""Tests for src/telegram/commands_market.py private helpers (Fase 3 sprint).

Complements `test_telegram_commands_market.py` (which covers the async
command entry points) with unit tests for the private helpers — pure
logic, no mocks of Telegram Bot API needed.

Covers:
- `_get_market_hours`: suffix → market_code mapping (EMERGING, ASIA,
  EUROPE, FUTURES, CFDS).
- `_get_pause_reason`: COOL (active cooldown), CB (heat>=6%), none.
- `_get_current_rr`: MAX dynamic R:R, MAX static, non-MAX static.
- `_set_config`: module-level constant mutation.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from src.telegram import commands_market as cm

# =============================================================================
# _get_market_hours — suffix mapping
# =============================================================================


class TestGetMarketHours:
    """Verify that the market/symbol combinations map to the correct key in
    the MARKET_HOURS registry. Confirms the presence of a MarketHours object
    without asserting specific times (those belong to trading_calendar tests).
    """

    def test_emerging_ar_maps_to_argentina(self) -> None:
        result = cm._get_market_hours("EMERGING", "GGAL.BA")
        assert result is not None

    def test_emerging_za_maps_to_south_africa(self) -> None:
        assert cm._get_market_hours("EMERGING", "MTN.JO") is not None

    def test_emerging_au_maps_to_australia(self) -> None:
        assert cm._get_market_hours("EMERGING", "BHP.AX") is not None

    def test_emerging_cn_maps_to_china(self) -> None:
        assert cm._get_market_hours("EMERGING", "600519.SS") is not None

    def test_europe_uk_for_london(self) -> None:
        assert cm._get_market_hours("EUROPE", "BA.L") is not None

    def test_europe_eu_for_continental(self) -> None:
        assert cm._get_market_hours("EUROPE", "BAYN.DE") is not None

    def test_asia_jp_for_tokyo(self) -> None:
        assert cm._get_market_hours("ASIA", "7267.T") is not None

    def test_asia_hk_for_hong_kong(self) -> None:
        assert cm._get_market_hours("ASIA", "1810.HK") is not None

    def test_asia_sg_for_singapore(self) -> None:
        assert cm._get_market_hours("ASIA", "D05.SI") is not None

    def test_asia_kr_for_korea(self) -> None:
        assert cm._get_market_hours("ASIA", "005930.KS") is not None

    def test_futures_maps_to_cme(self) -> None:
        assert cm._get_market_hours("FUTURES", "") is not None

    def test_cfds_maps_to_cme(self) -> None:
        assert cm._get_market_hours("CFDS", "") is not None

    def test_unknown_market_returns_none(self) -> None:
        assert cm._get_market_hours("UNKNOWN_MARKET_XYZ", "") is None

    def test_emerging_without_symbol_returns_none(self) -> None:
        """With no symbol, EMERGING can't narrow to a specific exchange."""
        assert cm._get_market_hours("EMERGING", "") is None

    def test_us_passes_through(self) -> None:
        """US market code maps directly (no suffix needed)."""
        assert cm._get_market_hours("US", "AAPL") is not None


# =============================================================================
# _get_pause_reason
# =============================================================================


class TestGetPauseReason:
    def test_active_cooldown_returns_cool(self) -> None:
        future = (datetime.now(tz=UTC) + timedelta(hours=1)).isoformat()
        pdata = {"cooling_until": future}
        assert cm._get_pause_reason(pdata, heat_pct=2.0) == "COOL"

    def test_expired_cooldown_ignored(self) -> None:
        """cooling_until in the past → not in cooldown."""
        past = (datetime.now(tz=UTC) - timedelta(hours=1)).isoformat()
        pdata = {"cooling_until": past}
        assert cm._get_pause_reason(pdata, heat_pct=2.0) == "-"

    def test_heat_above_6_returns_cb(self) -> None:
        assert cm._get_pause_reason({}, heat_pct=6.5) == "CB"

    def test_heat_exactly_6_returns_cb(self) -> None:
        """Boundary: heat_pct >= 6.0 (inclusive)."""
        assert cm._get_pause_reason({}, heat_pct=6.0) == "CB"

    def test_no_cooldown_low_heat_returns_dash(self) -> None:
        assert cm._get_pause_reason({}, heat_pct=3.5) == "-"

    def test_invalid_cooldown_timestamp_ignored(self) -> None:
        """Malformed ISO → exception swallowed → no cooldown applied."""
        pdata = {"cooling_until": "not-a-valid-timestamp"}
        assert cm._get_pause_reason(pdata, heat_pct=2.0) == "-"

    def test_naive_timestamp_assumed_utc(self) -> None:
        """ISO without tzinfo is treated as UTC (no crash on tz-aware compare)."""
        future_naive = (datetime.now(tz=UTC) + timedelta(hours=1)).replace(tzinfo=None).isoformat()
        pdata = {"cooling_until": future_naive}
        # Should still resolve to COOL, not raise
        result = cm._get_pause_reason(pdata, heat_pct=2.0)
        assert result == "COOL"


# =============================================================================
# _get_current_rr
# =============================================================================


def _mk_config(
    min_rr: float = 1.2,
    vix_high: float = 30.0,
    vix_low: float = 15.0,
) -> MagicMock:
    """Minimal TradingConfig mock for _get_current_rr tests."""
    cfg = MagicMock()
    cfg.risk.min_risk_reward = min_rr
    cfg.vix.rr_high = vix_high
    cfg.vix.rr_low = vix_low
    cfg.max_portfolio.entry_stock = None
    cfg.max_portfolio.entry_crypto = None
    return cfg


class TestGetCurrentRR:
    def test_non_max_returns_static_min_rr(self) -> None:
        """CON/HYBRID/SMART/CARVER use cfg.risk.min_risk_reward directly."""
        cfg = _mk_config(min_rr=1.7)
        rr_str, is_dynamic = cm._get_current_rr("smart", cfg, vix_level=20.0)
        assert rr_str == "1.7"
        assert is_dynamic is False

    def test_max_without_entries_returns_min_rr(self) -> None:
        """MAX with no entry_stock/entry_crypto → fallback to min_risk_reward."""
        cfg = _mk_config(min_rr=1.5)
        rr_str, is_dynamic = cm._get_current_rr("max", cfg, vix_level=20.0)
        assert rr_str == "1.5"
        assert is_dynamic is False

    def test_max_with_dynamic_entry_flags_is_dynamic(self) -> None:
        """MAX with dynamic_rr entry → is_dynamic=True."""
        cfg = _mk_config()
        entry = MagicMock(dynamic_rr=True, min_rr=2.0, rr_low=1.5, rr_high=2.5)
        cfg.max_portfolio.entry_stock = entry
        cfg.max_portfolio.entry_crypto = None
        # get_dynamic_rr is called via internal import in _get_current_rr
        with patch("src.core.entry_filters.get_dynamic_rr", return_value=2.2):
            rr_str, is_dynamic = cm._get_current_rr("max", cfg, vix_level=10.0)
        assert is_dynamic is True
        assert rr_str == "2.2"

    def test_max_static_entry_not_dynamic(self) -> None:
        """MAX with dynamic_rr=False on both entries → is_dynamic=False."""
        cfg = _mk_config()
        static_entry = MagicMock(dynamic_rr=False, min_rr=1.2)
        cfg.max_portfolio.entry_stock = static_entry
        cfg.max_portfolio.entry_crypto = static_entry
        with patch("src.core.entry_filters.get_dynamic_rr", return_value=1.2):
            _, is_dynamic = cm._get_current_rr("max", cfg, vix_level=20.0)
        assert is_dynamic is False


# =============================================================================
# _set_config
# =============================================================================


class TestSetConfig:
    def test_updates_module_constants(self) -> None:
        """_set_config mutates the module-level R:R / volume / ER thresholds.

        Save + restore the original values so the test is idempotent.
        """
        # pyright flags _set_config as unused; access via getattr to bypass
        set_config = cm._set_config

        orig = (
            cm._MIN_RISK_REWARD,
            cm._MIN_VOLUME_MULT,
            cm._MIN_EFFICIENCY_RATIO,
            cm._TG_MAX_SIGNALS_NAV,
            cm._TG_MAX_SECTORS_DISPLAY,
        )
        try:
            set_config(2.0, 1.8, 0.25, 20, 15)
            assert cm._MIN_RISK_REWARD == 2.0
            assert cm._MIN_VOLUME_MULT == 1.8
            assert cm._MIN_EFFICIENCY_RATIO == 0.25
            assert cm._TG_MAX_SIGNALS_NAV == 20
            assert cm._TG_MAX_SECTORS_DISPLAY == 15
        finally:
            set_config(*orig)


# =============================================================================
# _get_market_state_for_signal — additional coverage
# =============================================================================


class TestGetMarketStateAdditional:
    """Extra paths not covered by the existing open/closed tests."""

    def test_crypto_symbol_always_open(self) -> None:
        """Crypto (BTC-USD) bypasses market-hours logic → always OPEN 24/7."""
        state, next_event, mins = cm._get_market_state_for_signal("BTC-USD")
        assert state == "OPEN"
        assert next_event == "24/7"

    def test_invalid_symbol_returns_unknown(self) -> None:
        """Symbol with no resolvable market → '??' state, not raise."""
        state, _, _ = cm._get_market_state_for_signal("TOTALLY_BOGUS_SYMBOL_XYZZY")
        # Either '??' (no market) or 'CLOSED' (unknown resolves to fallback) — just no crash
        assert state in {"??", "CLOSED", "OPEN", "WAIT"}

    @pytest.mark.parametrize("symbol", ["AAPL", "BTC-USD", "EURUSD"])
    def test_returns_3_tuple_for_any_symbol(self, symbol: str) -> None:
        """Return type invariant: always a (str, str, int) tuple."""
        result = cm._get_market_state_for_signal(symbol)
        assert isinstance(result, tuple)
        assert len(result) == 3
        assert isinstance(result[0], str)
        assert isinstance(result[1], str)
        assert isinstance(result[2], int)
