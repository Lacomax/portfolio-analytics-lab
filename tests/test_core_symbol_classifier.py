"""
Tests for src.core.symbol_classifier - Asset classification.

Verifies correct classification for all symbol types in the validated watchlist.
"""

import pytest

from src.core.symbol_registry import (
    DEFAULT_LEVERAGED_ETFS,
    AssetType,
    classify_asset,
    get_region,
    get_symbols_by_region,
    is_asian,
    is_crypto,
    is_emerging,
    is_european,
    is_international,
    is_leveraged_etf,
    is_us_stock,
)

# =============================================================================
# is_crypto
# =============================================================================


class TestIsCrypto:
    @pytest.mark.parametrize(
        "symbol",
        [
            "BTC-USD",
            "ETH-USD",
            "SOL-USD",
            "SUI-USD",
            "BCH-USD",
            "XRP-USD",
            "AVAX-USD",
            "LINK-USD",
        ],
    )
    def test_crypto_symbols(self, symbol):
        assert is_crypto(symbol)

    @pytest.mark.parametrize(
        "symbol",
        [
            "AAPL",
            "MSFT",
            "SAP.DE",
            "SOXL",
            "9984.T",
        ],
    )
    def test_non_crypto_symbols(self, symbol):
        assert not is_crypto(symbol)


# =============================================================================
# is_leveraged_etf
# =============================================================================


class TestIsLeveragedETF:
    @pytest.mark.parametrize(
        "symbol",
        [
            "SOXL",
            "SOXS",
            "LABD",
            "LABU",
            "TZA",
            "TQQQ",
            "SQQQ",
            "UVXY",
            "BOIL",
            "JDST",
            "DUST",
        ],
    )
    def test_default_leveraged(self, symbol):
        assert is_leveraged_etf(symbol)

    @pytest.mark.parametrize(
        "symbol",
        [
            "AAPL",
            "BTC-USD",
            "SAP.DE",
        ],
    )
    def test_not_leveraged(self, symbol):
        assert not is_leveraged_etf(symbol)

    def test_custom_set(self):
        assert is_leveraged_etf("AAPL", {"AAPL"})
        assert not is_leveraged_etf("SOXL", {"AAPL"})

    def test_case_insensitive(self):
        """Upper-cased symbol matches."""
        assert is_leveraged_etf("soxl")  # symbol.upper() in set


# =============================================================================
# is_european / is_asian
# =============================================================================


class TestRegionalClassification:
    @pytest.mark.parametrize(
        "symbol",
        [
            "SAP.DE",
            "BA.L",
            "RIO.L",
            "TEF.MC",
            "SAN.MC",
            "BNP.PA",
            "ENEL.MI",
        ],
    )
    def test_european_symbols(self, symbol):
        assert is_european(symbol)

    @pytest.mark.parametrize(
        "symbol",
        [
            "9432.T",
            "9984.T",
            "D05.SI",
            "1810.HK",
            "TCS.NS",
        ],
    )
    def test_asian_symbols(self, symbol):
        assert is_asian(symbol)

    @pytest.mark.parametrize(
        "symbol",
        [
            "AAPL",
            "BTC-USD",
            "SOXL",
        ],
    )
    def test_non_regional(self, symbol):
        assert not is_european(symbol)
        assert not is_asian(symbol)


# =============================================================================
# is_emerging
# =============================================================================


class TestIsEmerging:
    @pytest.mark.parametrize(
        "symbol",
        [
            "GGAL.BA",
            "YPF.BA",
            "BMA.BA",  # Argentine
            "NPN.JO",
            "BTI.JO",
            "AMS.JO",  # South African
        ],
    )
    def test_emerging_symbols(self, symbol):
        assert is_emerging(symbol)

    @pytest.mark.parametrize(
        "symbol",
        [
            "AAPL",
            "SAP.DE",
            "BTC-USD",
            "SOXL",
        ],
    )
    def test_not_emerging(self, symbol):
        assert not is_emerging(symbol)


# =============================================================================
# is_international
# =============================================================================


class TestIsInternational:
    def test_european_is_international(self):
        assert is_international("SAP.DE")

    def test_asian_is_international(self):
        assert is_international("9984.T")

    def test_emerging_is_international(self):
        assert is_international("GGAL.BA")

    def test_us_not_international(self):
        assert not is_international("AAPL")

    def test_crypto_not_international(self):
        assert not is_international("BTC-USD")


# =============================================================================
# is_us_stock
# =============================================================================


class TestIsUSStock:
    def test_us_stocks(self):
        assert is_us_stock("AAPL")
        assert is_us_stock("MSFT")
        assert is_us_stock("PLTR")

    def test_not_us(self):
        assert not is_us_stock("BTC-USD")
        assert not is_us_stock("SAP.DE")
        assert not is_us_stock("9984.T")
        # Leveraged ETFs may or may not be classified as US stocks
        # depending on symbol_utils logic


# =============================================================================
# classify_asset
# =============================================================================


class TestClassifyAsset:
    def test_crypto(self):
        assert classify_asset("BTC-USD") == AssetType.CRYPTO
        assert classify_asset("ETH-USD") == AssetType.CRYPTO

    def test_leveraged(self):
        assert classify_asset("SOXL") == AssetType.LEVERAGED_ETF
        assert classify_asset("TZA") == AssetType.LEVERAGED_ETF

    def test_european(self):
        assert classify_asset("SAP.DE") == AssetType.EUROPEAN
        assert classify_asset("BA.L") == AssetType.EUROPEAN

    def test_asian(self):
        assert classify_asset("9984.T") == AssetType.ASIAN
        assert classify_asset("D05.SI") == AssetType.ASIAN

    def test_emerging(self):
        assert classify_asset("GGAL.BA") == AssetType.EMERGING
        assert classify_asset("NPN.JO") == AssetType.EMERGING

    def test_us_stock_default(self):
        assert classify_asset("AAPL") == AssetType.US_STOCK
        assert classify_asset("MSFT") == AssetType.US_STOCK

    def test_priority_crypto_over_everything(self):
        """Crypto takes priority (most specific classification)."""
        assert classify_asset("BTC-USD") == AssetType.CRYPTO

    def test_custom_leveraged_set(self):
        """Custom leveraged set changes classification."""
        assert classify_asset("AAPL", leveraged_set={"AAPL"}) == AssetType.LEVERAGED_ETF


# =============================================================================
# get_region
# =============================================================================


class TestGetRegion:
    def test_known_regions(self):
        """Smoke test for get_region."""
        # European symbols should return a region string
        region = get_region("SAP.DE")
        assert isinstance(region, str)
        assert len(region) > 0

    def test_us_region(self):
        region = get_region("AAPL")
        assert isinstance(region, str)


# =============================================================================
# Symbol sets
# =============================================================================


class TestSymbolSets:
    def test_default_leveraged_set(self):
        """Default leveraged set contains expected symbols."""
        expected = {
            "SOXL",
            "SOXS",
            "LABD",
            "LABU",
            "TZA",
            "TQQQ",
            "SQQQ",
            "UVXY",
            "BOIL",
            "JDST",
            "DUST",
        }
        assert DEFAULT_LEVERAGED_ETFS == expected

    def test_emerging_set_has_content(self):
        assert (
            len(get_symbols_by_region("emerging")) > 0
        )  # At least some emerging symbols


# =============================================================================
# AssetType enum
# =============================================================================


class TestAssetType:
    def test_all_types(self):
        expected = {
            "crypto",
            "crypto_futures",
            "leveraged_etf",
            "european",
            "asian",
            "emerging",
            "us_stock",
            "futures",
            "forex",
            "cfd_index",
        }
        actual = {t.value for t in AssetType}
        assert actual == expected

    def test_string_enum(self):
        """AssetType is a string enum for easy serialization."""
        assert str(AssetType.CRYPTO) == "AssetType.CRYPTO"
        assert AssetType.CRYPTO.value == "crypto"


# =============================================================================
# Property-based: mutually exclusive classification
# =============================================================================


class TestClassificationProperties:
    @pytest.mark.parametrize(
        "symbol",
        [
            "BTC-USD",
            "ETH-USD",
            "SOXL",
            "TZA",
            "SAP.DE",
            "BA.L",
            "9984.T",
            "D05.SI",
            "GGAL.BA",
            "NPN.JO",
            "AAPL",
            "MSFT",
        ],
    )
    def test_classify_always_returns_valid_type(self, symbol):
        """Every symbol gets exactly one AssetType."""
        result = classify_asset(symbol)
        assert isinstance(result, AssetType)
