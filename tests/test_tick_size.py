"""
Tests for tick size lookup and rounding functions in src/ibkr/tick_sizing.py.

Coverage: get_tick_size(), round_to_tick_size(), _tick_decimals(),
          cache_ib_tick_table(), _ib_tick_cache
"""

from unittest.mock import MagicMock

import pytest

from src.ibkr.tick_sizing import (
    _ib_tick_cache,
    _tick_decimals,
    cache_ib_tick_table,
    get_tick_size,
    round_to_tick_protective,
    round_to_tick_size,
)

# =============================================================================
# _tick_decimals tests
# =============================================================================


class TestTickDecimals:
    """Tests for _tick_decimals helper."""

    def test_standard_two_decimals(self):
        assert _tick_decimals(0.01) == 2

    def test_three_decimals(self):
        assert _tick_decimals(0.001) == 3
        assert _tick_decimals(0.005) == 3

    def test_four_decimals(self):
        assert _tick_decimals(0.0001) == 4
        assert _tick_decimals(0.0005) == 4

    def test_six_decimals_bonds(self):
        # 10Y futures tick = 1/64 = 0.015625
        assert _tick_decimals(0.015625) == 6

    def test_quarter_tick(self):
        assert _tick_decimals(0.25) == 2

    def test_half_tick(self):
        assert _tick_decimals(0.50) == 1

    def test_whole_tick(self):
        assert _tick_decimals(1.0) == 0
        assert _tick_decimals(5.0) == 0


# =============================================================================
# get_tick_size tests
# =============================================================================


class TestGetTickSize:
    """Tests for exchange-aware tick size lookup."""

    # --- US stocks (default) ---
    def test_us_stock_default(self):
        assert get_tick_size("AAPL") == 0.01

    def test_us_stock_with_price(self):
        assert get_tick_size("AAPL", 150.0) == 0.01

    # --- LSE banded (.L) — MiFID II RTS 11 Table 2 (prices in GBp) ---
    def test_lse_very_low_price(self):
        """Below 0.1p: tick = 0.0001"""
        assert get_tick_size("ABC.L", 0.05) == 0.0001

    def test_lse_low_price(self):
        """0.1-0.2p: tick = 0.0002"""
        assert get_tick_size("ABC.L", 0.15) == 0.0002

    def test_lse_low_penny(self):
        """0.2-0.5p: tick = 0.0005"""
        assert get_tick_size("ABC.L", 0.30) == 0.0005

    def test_lse_penny_stock(self):
        """0.5-1.0p: tick = 0.001"""
        assert get_tick_size("ABC.L", 0.75) == 0.001

    def test_lse_1_to_2(self):
        """1-2p: tick = 0.002"""
        assert get_tick_size("ABC.L", 1.50) == 0.002

    def test_lse_under_5(self):
        """2-5p: tick = 0.005"""
        assert get_tick_size("MKS.L", 3.50) == 0.005

    def test_lse_5_to_10(self):
        """5-10p: tick = 0.01"""
        assert get_tick_size("MKS.L", 7.0) == 0.01

    def test_lse_10_to_20(self):
        """10-20p: tick = 0.02"""
        assert get_tick_size("MKS.L", 15.0) == 0.02

    def test_lse_20_to_50(self):
        """20-50p: tick = 0.05"""
        assert get_tick_size("MKS.L", 25.0) == 0.05

    def test_lse_50_to_100(self):
        """50-100p: tick = 0.1"""
        assert get_tick_size("MKS.L", 80.0) == 0.1

    def test_lse_100_to_200(self):
        """100-200p: tick = 0.2"""
        assert get_tick_size("MKS.L", 150.0) == 0.2

    def test_lse_200_to_500(self):
        """200-500p: tick = 0.5"""
        assert get_tick_size("MKS.L", 280.0) == 0.5

    def test_lse_500_to_1000(self):
        """500-1000p: tick = 1.0"""
        assert get_tick_size("AZN.L", 700.0) == 1.0

    def test_lse_1000_to_2000(self):
        """1000-2000p: tick = 2.0"""
        assert get_tick_size("AZN.L", 1500.0) == 2.0

    def test_lse_2000_to_5000(self):
        """2000-5000p: tick = 5.0 (BA.L Error 110 fix)"""
        assert get_tick_size("BA.L", 2054.0) == 5.0

    def test_lse_5000_to_10000(self):
        """5000-10000p: tick = 10.0"""
        assert get_tick_size("AZN.L", 8000.0) == 10.0

    def test_lse_above_50000(self):
        """50000+p: tick = 100.0"""
        assert get_tick_size("AZN.L", 60000.0) == 100.0

    # --- Futures ---
    def test_futures_mes(self):
        assert get_tick_size("MES-FUT") == 0.25

    def test_futures_mnq(self):
        assert get_tick_size("MNQ-FUT") == 0.25

    def test_futures_m2k(self):
        assert get_tick_size("M2K-FUT") == 0.10

    def test_futures_mgc(self):
        assert get_tick_size("MGC-FUT") == 0.10

    def test_futures_mcl(self):
        assert get_tick_size("MCL-FUT") == 0.01

    def test_futures_sil(self):
        assert get_tick_size("SIL-FUT") == 0.005

    def test_futures_ng(self):
        assert get_tick_size("NG-FUT") == 0.001

    def test_futures_vx(self):
        assert get_tick_size("VX-FUT") == 0.05

    def test_futures_fesx(self):
        assert get_tick_size("FESX-FUT") == 1.0

    def test_futures_10y(self):
        assert get_tick_size("10Y-FUT") == 0.015625

    def test_futures_met(self):
        assert get_tick_size("MET-FUT") == 0.05

    # --- Tokyo (.T) ---
    def test_tse_under_1000(self):
        assert get_tick_size("7203.T", 500.0) == 0.1

    def test_tse_1000_to_3000(self):
        assert get_tick_size("7203.T", 2000.0) == 0.5

    def test_tse_3000_to_5000(self):
        assert get_tick_size("7203.T", 4000.0) == 1.0

    def test_tse_above_50000(self):
        assert get_tick_size("7203.T", 60000.0) == 50.0

    # --- Hong Kong (.HK) ---
    def test_hk_under_025(self):
        assert get_tick_size("9988.HK", 0.10) == 0.001

    def test_hk_10_to_20(self):
        assert get_tick_size("9988.HK", 15.0) == 0.02

    def test_hk_100_to_200(self):
        assert get_tick_size("9988.HK", 150.0) == 0.10

    # --- Forex ---
    def test_forex_eurusd(self):
        assert get_tick_size("EURUSD-FX") == 0.0001

    def test_forex_usdjpy(self):
        assert get_tick_size("USDJPY-FX") == 0.01

    # --- Other exchanges (default 0.01) ---
    def test_milan(self):
        assert get_tick_size("INW.MI", 9.50) == 0.01

    def test_madrid(self):
        assert get_tick_size("CLNX.MC", 30.0) == 0.01

    def test_paris(self):
        assert get_tick_size("AIR.PA", 140.0) == 0.01

    def test_cfd(self):
        assert get_tick_size("IBUS500-CFD", 5000.0) == 0.01

    # --- Korea (.KS) ---
    def test_krx_under_2000(self):
        assert get_tick_size("005930.KS", 500.0) == 1.0

    def test_krx_2000_to_5000(self):
        assert get_tick_size("005930.KS", 3000.0) == 5.0

    def test_krx_50000_to_200000(self):
        """Samsung at ~80,000 KRW"""
        assert get_tick_size("005930.KS", 80000.0) == 100.0

    def test_krx_above_500000(self):
        assert get_tick_size("005930.KS", 600000.0) == 1000.0

    # --- Case insensitivity ---
    def test_case_insensitive(self):
        assert get_tick_size("mes-fut") == 0.25
        assert get_tick_size("mks.l", 280.0) == 0.5


# =============================================================================
# round_to_tick_size tests
# =============================================================================


class TestRoundToTickSize:
    """Tests for price rounding to tick size."""

    def test_none_returns_none(self):
        assert round_to_tick_size(None) is None

    def test_default_tick_001(self):
        assert round_to_tick_size(150.037) == 150.04
        assert round_to_tick_size(150.034) == 150.03

    # --- LSE banded ticks ---
    def test_lse_half_penny_tick(self):
        """MKS.L at 280p: tick=0.50 → round to nearest 0.50"""
        assert round_to_tick_size(280.30, tick_size=0.50) == 280.5
        assert round_to_tick_size(280.10, tick_size=0.50) == 280.0
        assert round_to_tick_size(280.75, tick_size=0.50) == 281.0

    def test_lse_whole_penny_tick(self):
        """AZN.L at 700p: tick=1.00 → round to nearest 1.00"""
        assert round_to_tick_size(699.6, tick_size=1.0) == 700
        assert round_to_tick_size(700.4, tick_size=1.0) == 700
        assert round_to_tick_size(700.5, tick_size=1.0) == 700  # round-half-even

    def test_lse_ba_error_110_fix(self):
        """BA.L at 2054 GBp: tick=5.0 → must round to valid multiple of 5.
        Old fallback returned tick=1.0 → 2054.0 was NOT valid (2054/5=410.8).
        New MiFID II table returns tick=5.0 → 2055.0 is valid (2055/5=411)."""
        tick = get_tick_size("BA.L", 2054.33)
        assert tick == 5.0
        result = round_to_tick_size(2054.33, tick_size=tick)
        assert result == 2055.0
        # Verify the old wrong tick=1.0 would have produced an invalid price
        wrong_result = round_to_tick_size(2054.33, tick_size=1.0)
        assert wrong_result == 2054.0  # This is NOT a valid multiple of 5.0
        assert wrong_result % 5.0 != 0  # Confirms it's invalid

    def test_lse_five_hundredths_tick(self):
        """Stock at 25p: tick=0.05"""
        assert round_to_tick_size(25.03, tick_size=0.05) == 25.05
        assert round_to_tick_size(25.02, tick_size=0.05) == 25.00

    # --- Futures ticks ---
    def test_futures_quarter_tick(self):
        """MES at 5000: tick=0.25"""
        assert round_to_tick_size(5000.60, tick_size=0.25) == 5000.50
        assert round_to_tick_size(5000.63, tick_size=0.25) == 5000.75
        assert round_to_tick_size(5000.00, tick_size=0.25) == 5000.00

    def test_futures_three_decimal_tick(self):
        """NG at 2.5: tick=0.001 — needs 3 decimal places (not 2!)"""
        assert round_to_tick_size(2.5456, tick_size=0.001) == 2.546
        assert round_to_tick_size(2.5454, tick_size=0.001) == 2.545

    def test_futures_five_thousandths_tick(self):
        """SIL at 23.5: tick=0.005 — needs 3 decimal places"""
        assert round_to_tick_size(23.456, tick_size=0.005) == 23.455
        assert round_to_tick_size(23.458, tick_size=0.005) == 23.460

    def test_futures_bonds_tick(self):
        """10Y at 112: tick=0.015625 (1/64) — needs 6 decimal places"""
        result = round_to_tick_size(112.234, tick_size=0.015625)
        assert result is not None
        # 112.234 / 0.015625 = 7183.04 → 7183 * 0.015625 = 112.234375
        assert result == pytest.approx(112.234375)

    # --- Forex ticks ---
    def test_forex_four_decimal_tick(self):
        """EURUSD: tick=0.0001"""
        assert round_to_tick_size(1.08567, tick_size=0.0001) == 1.0857

    # --- Numpy precision edge case (original bug) ---
    def test_numpy_float_precision(self):
        """Ensure numpy float64 noise is cleaned up."""
        import numpy as np

        price = np.float64(150.03000000000001)
        result = round_to_tick_size(price)
        assert result == 150.03

    # --- Edge: very small price with small tick ---
    def test_very_small_price(self):
        result = round_to_tick_size(0.3456, tick_size=0.0001)
        assert result == 0.3456

    # --- Zero price ---
    def test_zero_price(self):
        assert round_to_tick_size(0.0) == 0.0


# =============================================================================
# IB tick cache tests (v3.59.2)
# =============================================================================


class TestIBTickCache:
    """Tests for IB-sourced tick table cache via reqMarketRule."""

    def setup_method(self):
        """Clear IB tick cache before each test."""
        _ib_tick_cache.clear()

    def teardown_method(self):
        """Clean up IB tick cache after each test."""
        _ib_tick_cache.clear()

    def test_hardcoded_takes_priority_over_ib_cache_for_lse(self):
        """Hardcoded LSE table takes priority over IB cache (Error 110 fix).

        IB's reqMarketRule() returns MiFID II tick tables that can be too fine
        for the stock's actual ADNT category (e.g. BA.L Error 110 at 2054.6 GBp).
        Using our conservative hardcoded bands is safer: too-coarse ticks are
        valid, too-fine ticks cause Error 110.
        """
        _ib_tick_cache["AZN.L"] = [
            (0.0, 0.0001),
            (1000.0, 1.00),
            (10000.0, 2.00),  # MiFID II says 2.0, but hardcoded 20.0 is safer
        ]
        # Hardcoded table returns 20.0 (conservative), IB cache ignored for .L
        assert get_tick_size("AZN.L", 15187.0) == 20.0
        # Lower prices also from hardcoded (700 GBp < 1000 → tick=1.0)
        assert get_tick_size("AZN.L", 700.0) == 1.0

    def test_ib_cache_used_for_non_hardcoded_symbols(self):
        """IB cache is used for symbols not in hardcoded tables (e.g. .MI)."""
        _ib_tick_cache["ENI.MI"] = [(0.0, 0.001), (100.0, 0.01), (1000.0, 0.05)]
        assert get_tick_size("eni.mi", 500.0) == 0.01

    def test_hardcoded_lse_extended_range(self):
        """LSE hardcoded table covers high-priced stocks (10000+ GBp)."""
        assert "AZN.L" not in _ib_tick_cache
        assert get_tick_size("AZN.L", 15187.0) == 20.0  # 10000-20000 → tick 20.0
        assert get_tick_size("AZN.L", 25000.0) == 50.0  # 20000-50000 → tick 50.0

    def test_ib_cache_single_band_non_lse(self):
        """Cache with a single band works for non-hardcoded symbols."""
        _ib_tick_cache["TEST.MI"] = [(0.0, 0.01)]
        assert get_tick_size("TEST.MI", 500.0) == 0.01

    def test_cache_ib_tick_table_success(self):
        """cache_ib_tick_table() correctly parses IB response."""
        # Mock IB objects
        mock_ib = MagicMock()
        mock_contract = MagicMock()

        # Mock reqContractDetails
        mock_details = MagicMock()
        mock_details.marketRuleIds = "42,99"
        mock_ib.reqContractDetails.return_value = [mock_details]

        # Mock reqMarketRule with PriceIncrement-like objects
        rule1 = MagicMock()
        rule1.lowEdge = 0.0
        rule1.increment = 0.5
        rule2 = MagicMock()
        rule2.lowEdge = 1000.0
        rule2.increment = 2.0
        mock_ib.reqMarketRule.return_value = [rule1, rule2]

        result = cache_ib_tick_table("AZN.L", mock_contract, mock_ib)
        assert result is True
        assert "AZN.L" in _ib_tick_cache
        assert _ib_tick_cache["AZN.L"] == [(0.0, 0.5), (1000.0, 2.0)]

        # Verify reqMarketRule called with first rule ID
        mock_ib.reqMarketRule.assert_called_once_with(42)

    def test_cache_ib_tick_table_no_details(self):
        """Returns False when reqContractDetails returns empty."""
        mock_ib = MagicMock()
        mock_ib.reqContractDetails.return_value = []
        result = cache_ib_tick_table("FOO", MagicMock(), mock_ib)
        assert result is False

    def test_cache_ib_tick_table_no_market_rule_ids(self):
        """Returns False when contract has no marketRuleIds."""
        mock_ib = MagicMock()
        mock_details = MagicMock()
        mock_details.marketRuleIds = ""
        mock_ib.reqContractDetails.return_value = [mock_details]
        result = cache_ib_tick_table("FOO", MagicMock(), mock_ib)
        assert result is False

    def test_cache_ib_tick_table_exception_handled(self):
        """Exceptions are caught and return False."""
        mock_ib = MagicMock()
        mock_ib.reqContractDetails.side_effect = RuntimeError("Disconnected")
        result = cache_ib_tick_table("FOO", MagicMock(), mock_ib)
        assert result is False

    def test_round_to_tick_with_hardcoded_lse(self):
        """End-to-end: AZN.L at 15187 rounded with hardcoded tick=20."""
        # Hardcoded LSE table takes priority — IB cache ignored for .L
        tick = get_tick_size("AZN.L", 15187.0)
        assert tick == 20.0
        # 15187/20 = 759.35 → rounds to 759 → 759*20 = 15180
        result = round_to_tick_size(15187.0, tick_size=tick)
        assert result == 15180.0

    def test_round_to_tick_with_ib_cache_non_lse(self):
        """End-to-end: IB cache used for .MI stock (not in hardcoded tables)."""
        _ib_tick_cache["ENI.MI"] = [(0.0, 0.001), (10.0, 0.01), (100.0, 0.05)]
        tick = get_tick_size("ENI.MI", 14.5)
        assert tick == 0.01
        result = round_to_tick_size(14.57, tick_size=tick)
        assert result == 14.57


# =============================================================================
# New futures tick size tests (v3.83.0 — complete table)
# =============================================================================


class TestNewFuturesTickSizes:
    """Tests for newly-added futures in _FUTURES_TICK_SIZES."""

    # --- Grains (CBOT) — 1/4 cent = 0.25 ---
    def test_futures_zw_wheat(self):
        """ZW-FUT (wheat): tick=0.25 — root cause of IB Error 110."""
        assert get_tick_size("ZW-FUT") == 0.25

    def test_futures_zc_corn(self):
        assert get_tick_size("ZC-FUT") == 0.25

    def test_futures_zs_soybeans(self):
        assert get_tick_size("ZS-FUT") == 0.25

    # --- Full-size equity index futures ---
    def test_futures_es(self):
        assert get_tick_size("ES-FUT") == 0.25

    def test_futures_nq(self):
        assert get_tick_size("NQ-FUT") == 0.25

    def test_futures_ym(self):
        assert get_tick_size("YM-FUT") == 1.0

    def test_futures_mym(self):
        assert get_tick_size("MYM-FUT") == 1.0

    def test_futures_rty(self):
        assert get_tick_size("RTY-FUT") == 0.10

    def test_futures_nkd(self):
        assert get_tick_size("NKD-FUT") == 5.0

    # --- Energy ---
    def test_futures_cl(self):
        assert get_tick_size("CL-FUT") == 0.01

    def test_futures_bz(self):
        assert get_tick_size("BZ-FUT") == 0.01

    def test_futures_rb(self):
        assert get_tick_size("RB-FUT") == 0.0001

    def test_futures_ho(self):
        assert get_tick_size("HO-FUT") == 0.0001

    # --- Precious metals ---
    def test_futures_gc(self):
        assert get_tick_size("GC-FUT") == 0.10

    def test_futures_si(self):
        assert get_tick_size("SI-FUT") == 0.005

    def test_futures_pl(self):
        assert get_tick_size("PL-FUT") == 0.10

    def test_futures_hg(self):
        assert get_tick_size("HG-FUT") == 0.0005

    # --- Softs (ICE US) ---
    def test_futures_sb(self):
        assert get_tick_size("SB-FUT") == 0.01

    def test_futures_kc(self):
        assert get_tick_size("KC-FUT") == 0.05

    def test_futures_ct(self):
        assert get_tick_size("CT-FUT") == 0.01

    def test_futures_cc(self):
        assert get_tick_size("CC-FUT") == 1.0

    # --- Livestock ---
    def test_futures_le(self):
        assert get_tick_size("LE-FUT") == 0.025

    def test_futures_he(self):
        assert get_tick_size("HE-FUT") == 0.025

    # --- Treasuries ---
    def test_futures_zn(self):
        assert get_tick_size("ZN-FUT") == 0.015625

    def test_futures_zb(self):
        assert get_tick_size("ZB-FUT") == 0.03125

    def test_futures_zf(self):
        assert get_tick_size("ZF-FUT") == 0.0078125

    def test_futures_zt(self):
        assert get_tick_size("ZT-FUT") == 0.0078125

    # --- FX futures ---
    def test_futures_6e(self):
        assert get_tick_size("6E-FUT") == 0.00005

    def test_futures_6j(self):
        assert get_tick_size("6J-FUT") == 0.0000005

    def test_futures_6b(self):
        assert get_tick_size("6B-FUT") == 0.0001

    def test_futures_6s(self):
        assert get_tick_size("6S-FUT") == 0.0001

    def test_futures_6a(self):
        assert get_tick_size("6A-FUT") == 0.0001

    def test_futures_6c(self):
        assert get_tick_size("6C-FUT") == 0.00005

    def test_futures_m6e(self):
        assert get_tick_size("M6E-FUT") == 0.0001


# =============================================================================
# round_to_tick_protective tests (v3.83.0)
# =============================================================================


class TestRoundToTickProtective:
    """Tests for directional tick rounding (SL/TP)."""

    # --- Long stop-loss: rounds DOWN (more protective) ---
    def test_long_sl_rounds_down(self):
        """Long SL at 553.8625 with tick=0.25 → 553.75 (floor)."""
        result = round_to_tick_protective(553.8625, 0.25, "long", "stop_loss")
        assert result == 553.75

    def test_long_sl_exact_tick(self):
        """Already on a tick boundary → no change."""
        result = round_to_tick_protective(553.75, 0.25, "long", "stop_loss")
        assert result == 553.75

    def test_long_sl_just_above_tick(self):
        """553.76 with tick=0.25 → 553.75 (floor)."""
        result = round_to_tick_protective(553.76, 0.25, "long", "stop_loss")
        assert result == 553.75

    # --- Long target: rounds DOWN (conservative) ---
    def test_long_tp_rounds_down(self):
        """Long TP at 560.13 with tick=0.25 → 560.00 (floor)."""
        result = round_to_tick_protective(560.13, 0.25, "long", "target")
        assert result == 560.00

    # --- Short stop-loss: rounds UP (more protective) ---
    def test_short_sl_rounds_up(self):
        """Short SL at 553.8625 with tick=0.25 → 554.00 (ceil)."""
        result = round_to_tick_protective(553.8625, 0.25, "short", "stop_loss")
        assert result == 554.00

    def test_short_sl_exact_tick(self):
        """Already on a tick boundary → no change."""
        result = round_to_tick_protective(554.00, 0.25, "short", "stop_loss")
        assert result == 554.00

    # --- Short target: rounds UP (conservative) ---
    def test_short_tp_rounds_up(self):
        """Short TP at 540.13 with tick=0.25 → 540.25 (ceil)."""
        result = round_to_tick_protective(540.13, 0.25, "short", "target")
        assert result == 540.25

    # --- Edge cases ---
    def test_nan_passthrough(self):
        """NaN price returns NaN unchanged."""
        import math

        result = round_to_tick_protective(float("nan"), 0.25, "long", "stop_loss")
        assert math.isnan(result)

    def test_zero_tick_passthrough(self):
        """Zero tick size returns price unchanged."""
        result = round_to_tick_protective(553.86, 0.0, "long", "stop_loss")
        assert result == 553.86

    def test_unknown_direction_nearest(self):
        """Unknown direction falls back to nearest rounding."""
        result = round_to_tick_protective(553.86, 0.25, "neutral", "stop_loss")
        assert result == 553.75  # 553.86 / 0.25 = 2215.44 → round to 2215 → 553.75

    def test_bond_tick_long_sl(self):
        """10Y bond with tick=0.015625 (1/64), long SL floor.
        112.234 / 0.015625 = 7182.976 → floor = 7182 → 7182 * 0.015625 = 112.21875
        """
        result = round_to_tick_protective(112.234, 0.015625, "long", "stop_loss")
        assert result == pytest.approx(112.21875)

    def test_wheat_error_110_scenario(self):
        """Exact ZW-FUT scenario: price 553.8625, tick 0.25."""
        tick = get_tick_size("ZW-FUT")
        assert tick == 0.25
        sl = round_to_tick_protective(553.8625, tick, "long", "stop_loss")
        assert sl == 553.75
        assert sl % 0.25 == 0  # Valid IB tick
