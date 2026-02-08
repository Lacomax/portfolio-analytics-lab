"""
Tests for src/utils/currency.py - Currency conversion utility.

Tests cover:
- get_currency_for_symbol(): Symbol -> ISO currency code
- get_fx_rate(): Symbol -> USD conversion rate
- get_price_in_usd(): Price * FX rate -> USD price
- Fallback behavior when config unavailable
- Config-driven rates loading
"""

import pytest


class TestGetCurrencyForSymbol:
    """Test currency code detection from symbol suffix."""

    def test_japanese_yen(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("9984.T") == "JPY"

    def test_hong_kong_dollar(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("1810.HK") == "HKD"

    def test_british_pence(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("HSBA.L") == "GBP_PENCE"

    def test_euro_paris(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("BNP.PA") == "EUR"

    def test_euro_germany(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("SAP.DE") == "EUR"

    def test_euro_milan(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("ENEL.MI") == "EUR"

    def test_euro_madrid(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("TEF.MC") == "EUR"

    def test_euro_amsterdam(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("INGA.AS") == "EUR"

    def test_swiss_franc(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("NESN.SW") == "CHF"

    def test_singapore_dollar(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("D05.SI") == "SGD"

    def test_indian_rupee(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("TCS.NS") == "INR"

    def test_korean_won(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("005930.KS") == "KRW"

    def test_australian_dollar(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("CBA.AX") == "AUD"

    def test_south_african_rand(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("NPN.JO") == "ZAR"

    def test_us_stock_returns_usd(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("AAPL") == "USD"

    def test_crypto_returns_usd(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("BTC-USD") == "USD"

    def test_leveraged_etf_returns_usd(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("SOXL") == "USD"

    def test_brazilian_real(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("VALE3.SA") == "BRL"

    def test_mexican_peso(self):
        from src.utils.currency import get_currency_for_symbol

        assert get_currency_for_symbol("AMXL.MX") == "MXN"


class TestGetFxRate:
    """Test FX rate lookup by symbol suffix."""

    def test_jpy_rate(self):
        from src.utils.currency import get_fx_rate

        rate = get_fx_rate("9984.T")
        assert 0.005 < rate < 0.01  # JPY around 0.0067

    def test_hkd_rate(self):
        from src.utils.currency import get_fx_rate

        rate = get_fx_rate("1810.HK")
        assert 0.10 < rate < 0.15  # HKD around 0.128

    def test_gbp_pence_rate(self):
        from src.utils.currency import get_fx_rate

        rate = get_fx_rate("HSBA.L")
        assert 0.01 < rate < 0.02  # GBP pence around 0.0127

    def test_eur_rate(self):
        from src.utils.currency import get_fx_rate

        rate = get_fx_rate("TEF.MC")
        assert 1.0 < rate < 1.2  # EUR around 1.08

    def test_sgd_rate(self):
        from src.utils.currency import get_fx_rate

        rate = get_fx_rate("D05.SI")
        assert 0.6 < rate < 0.9  # SGD around 0.74

    def test_inr_rate(self):
        from src.utils.currency import get_fx_rate

        rate = get_fx_rate("TCS.NS")
        assert 0.01 < rate < 0.02  # INR around 0.012

    def test_us_stock_returns_one(self):
        from src.utils.currency import get_fx_rate

        assert get_fx_rate("AAPL") == 1.0

    def test_crypto_returns_one(self):
        from src.utils.currency import get_fx_rate

        assert get_fx_rate("BTC-USD") == 1.0

    def test_unknown_suffix_returns_one(self):
        from src.utils.currency import get_fx_rate

        assert get_fx_rate("UNKNOWN.ZZ") == 1.0


class TestGetPriceInUsd:
    """Test full price conversion to USD."""

    def test_japanese_stock(self):
        from src.utils.currency import get_price_in_usd

        # 15000 JPY * 0.0067 = ~100.50 USD
        price_usd = get_price_in_usd(15000.0, "9984.T")
        assert 90.0 < price_usd < 120.0

    def test_london_stock_pence(self):
        from src.utils.currency import get_price_in_usd

        # 1500 pence * 0.0127 = ~19.05 USD
        price_usd = get_price_in_usd(1500.0, "HSBA.L")
        assert 15.0 < price_usd < 25.0

    def test_european_stock(self):
        from src.utils.currency import get_price_in_usd

        # 100 EUR * 1.08 = 108 USD
        price_usd = get_price_in_usd(100.0, "SAP.DE")
        assert 100.0 < price_usd < 120.0

    def test_us_stock_unchanged(self):
        from src.utils.currency import get_price_in_usd

        # US stocks are already in USD
        assert get_price_in_usd(150.0, "AAPL") == 150.0

    def test_crypto_unchanged(self):
        from src.utils.currency import get_price_in_usd

        # Crypto is already in USD
        assert get_price_in_usd(50000.0, "BTC-USD") == 50000.0

    def test_zero_price(self):
        from src.utils.currency import get_price_in_usd

        assert get_price_in_usd(0.0, "9984.T") == 0.0

    def test_negative_price(self):
        from src.utils.currency import get_price_in_usd

        # Should still multiply (edge case, but mathematically correct)
        result = get_price_in_usd(-100.0, "9984.T")
        assert result < 0

    def test_hong_kong_stock(self):
        from src.utils.currency import get_price_in_usd

        # 50 HKD * 0.128 = 6.40 USD
        price_usd = get_price_in_usd(50.0, "1810.HK")
        assert 5.0 < price_usd < 8.0

    def test_singapore_stock(self):
        from src.utils.currency import get_price_in_usd

        # 30 SGD * 0.74 = 22.20 USD
        price_usd = get_price_in_usd(30.0, "D05.SI")
        assert 18.0 < price_usd < 28.0

    def test_indian_stock(self):
        from src.utils.currency import get_price_in_usd

        # 3000 INR * 0.012 = 36.00 USD
        price_usd = get_price_in_usd(3000.0, "TCS.NS")
        assert 30.0 < price_usd < 45.0


class TestFallbackRates:
    """Test that fallback rates are consistent with config defaults."""

    def test_fallback_rates_match_config_defaults(self):
        """Verify FALLBACK_RATES dict matches CurrencyConfig defaults."""
        from src.config import CurrencyConfig
        from src.utils.currency import FALLBACK_RATES

        config_defaults = CurrencyConfig()
        for suffix, rate in FALLBACK_RATES.items():
            assert (
                suffix in config_defaults.rates
            ), f"Fallback suffix {suffix} not in CurrencyConfig defaults"
            assert config_defaults.rates[suffix] == rate, (
                f"Rate mismatch for {suffix}: "
                f"fallback={rate}, config_default={config_defaults.rates[suffix]}"
            )

    def test_fallback_rates_have_all_suffixes(self):
        """Verify fallback covers all expected suffixes."""
        from src.utils.currency import FALLBACK_RATES

        expected_suffixes = {
            ".T",
            ".HK",
            ".L",
            ".PA",
            ".DE",
            ".MI",
            ".MC",
            ".AS",
            ".SW",
            ".SI",
            ".NS",
            ".KS",
            ".AX",
            ".JO",
            ".SN",
            ".BA",
        }
        actual_suffixes = set(FALLBACK_RATES.keys())
        assert expected_suffixes == actual_suffixes

    def test_all_rates_positive(self):
        """All conversion rates must be positive."""
        from src.utils.currency import FALLBACK_RATES

        for suffix, rate in FALLBACK_RATES.items():
            assert rate > 0, f"Rate for {suffix} must be positive, got {rate}"


class TestConfigIntegration:
    """Test that config.yaml currency section loads correctly."""

    def test_config_currency_loads(self):
        """Verify config.currency property returns CurrencyConfig."""
        from src.config import get_config

        cfg = get_config()
        assert cfg.currency is not None
        assert isinstance(cfg.currency.rates, dict)
        assert len(cfg.currency.rates) >= 10  # At least 10 currencies defined

    def test_config_rates_match_fallback(self):
        """Config rates should match fallback (they are the source of truth)."""
        from src.config import get_config
        from src.utils.currency import FALLBACK_RATES

        cfg = get_config()
        for suffix, rate in FALLBACK_RATES.items():
            assert suffix in cfg.currency.rates, f"Config missing suffix {suffix}"
            assert cfg.currency.rates[suffix] == pytest.approx(rate, rel=0.01), (
                f"Rate mismatch for {suffix}: "
                f"config={cfg.currency.rates[suffix]}, fallback={rate}"
            )


class TestBackwardCompatibility:
    """Test that src/core/constants.py still works (for backtests)."""

    def test_core_constants_still_has_currency_to_usd(self):
        """src/core/constants.py CURRENCY_TO_USD must still exist."""
        from src.core.constants import CURRENCY_TO_USD

        assert isinstance(CURRENCY_TO_USD, dict)
        assert len(CURRENCY_TO_USD) >= 10

    def test_core_get_price_in_usd_still_works(self):
        """src/core/constants.get_price_in_usd must still work for backtests."""
        from src.core.constants import get_price_in_usd

        # Japanese stock
        result = get_price_in_usd(15000.0, "9984.T")
        assert 90.0 < result < 120.0
        # US stock (unchanged)
        assert get_price_in_usd(150.0, "AAPL") == 150.0

    def test_core_and_utils_produce_same_results(self):
        """Both modules should produce identical results for all symbols."""
        from src.core.constants import get_price_in_usd as core_fn
        from src.utils.currency import get_price_in_usd as utils_fn

        test_cases = [
            (15000.0, "9984.T"),
            (1500.0, "HSBA.L"),
            (100.0, "SAP.DE"),
            (50.0, "1810.HK"),
            (30.0, "D05.SI"),
            (3000.0, "TCS.NS"),
            (150.0, "AAPL"),
            (50000.0, "BTC-USD"),
        ]
        for price, symbol in test_cases:
            core_result = core_fn(price, symbol)
            utils_result = utils_fn(price, symbol)
            assert core_result == pytest.approx(
                utils_result, rel=0.01
            ), f"Divergence for {symbol}: core={core_result}, utils={utils_result}"
