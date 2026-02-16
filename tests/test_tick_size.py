"""
Tests for tick size lookup and rounding functions in src/ibkr/orders.py.

Coverage: get_tick_size(), round_to_tick_size(), _tick_decimals()
"""

import pytest

from src.ibkr.orders import _tick_decimals, get_tick_size, round_to_tick_size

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

    # --- LSE banded (.L) ---
    def test_lse_low_price(self):
        """Below 0.50p: tick = 0.0001"""
        assert get_tick_size("ABC.L", 0.30) == 0.0001

    def test_lse_penny_stock(self):
        """0.50-0.9995p: tick = 0.0005"""
        assert get_tick_size("ABC.L", 0.75) == 0.0005

    def test_lse_under_5(self):
        """1-4.999p: tick = 0.001"""
        assert get_tick_size("MKS.L", 3.50) == 0.001

    def test_lse_5_to_10(self):
        """5-9.995p: tick = 0.005"""
        assert get_tick_size("MKS.L", 7.0) == 0.005

    def test_lse_10_to_50(self):
        """10-49.95p: tick = 0.05"""
        assert get_tick_size("MKS.L", 25.0) == 0.05

    def test_lse_50_to_100(self):
        """50-99.95p: tick = 0.05"""
        assert get_tick_size("MKS.L", 80.0) == 0.05

    def test_lse_100_to_500(self):
        """100-499.5p: tick = 0.50"""
        assert get_tick_size("MKS.L", 280.0) == 0.50

    def test_lse_500_to_1000(self):
        """500-999p: tick = 1.00"""
        assert get_tick_size("AZN.L", 700.0) == 1.00

    def test_lse_above_1000(self):
        """1000+p: tick = 1.00"""
        assert get_tick_size("AZN.L", 1500.0) == 1.00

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

    # --- Case insensitivity ---
    def test_case_insensitive(self):
        assert get_tick_size("mes-fut") == 0.25
        assert get_tick_size("mks.l", 280.0) == 0.50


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
