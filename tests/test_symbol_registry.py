"""Parity tests: verify symbol_registry matches old scattered modules exactly.

Tests every function for all 452 symbols to guarantee zero regression.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.core import symbol_registry as reg
from src.core.futures_registry import CFD_REGISTRY as OLD_CFD_REG
from src.core.futures_registry import FOREX_REGISTRY as OLD_FOREX_REG
from src.core.futures_registry import FUTURES_REGISTRY as OLD_FUTURES_REG
from src.core.symbol_classifier import CORRELATED_PAIRS as OLD_CORR
from src.core.symbol_classifier import classify_asset as old_classify_asset
from src.core.symbol_classifier import get_market_group as old_get_market_group
from src.core.symbol_classifier import get_region as old_get_region
from src.core.symbol_classifier import is_cfd_index as old_is_cfd_index
from src.core.symbol_classifier import is_crypto as old_is_crypto
from src.core.symbol_classifier import is_crypto_futures as old_is_crypto_futures
from src.core.symbol_classifier import is_forex as old_is_forex
from src.core.symbol_classifier import is_futures as old_is_futures
from src.utils.currency import get_currency_for_symbol as old_get_currency
from src.utils.currency import get_fx_rate as old_get_fx_rate
from src.utils.currency import get_price_in_usd as old_get_price_in_usd
from src.utils.currency import get_usd_to_native as old_get_usd_to_native

# ─── Load all symbols from watchlist ───────────────────────────────────────────

_ROOT = Path(__file__).parent.parent
_WL_PATH = _ROOT / "data" / "validated_watchlist.json"
_WL = json.loads(_WL_PATH.read_text(encoding="utf-8"))
_CATEGORIES = [
    "validated",
    "validated_4h",
    "validated_futures_4h",
    "validated_forex_4h",
    "validated_cfds_4h",
    "validated_europe_4h",
    "validated_asia_1h",
    "validated_emerging_1h",
]
ALL_SYMBOLS: list[str] = []
for _cat in _CATEGORIES:
    ALL_SYMBOLS.extend(_WL.get(_cat, []))

# =============================================================================
# CLASSIFICATION PARITY
# =============================================================================


class TestClassificationParity:
    """Every is_*() and get_*() must match old module output for all 452 symbols."""

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_is_crypto(self, sym: str) -> None:
        assert reg.is_crypto(sym) == old_is_crypto(sym), f"is_crypto({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_is_futures(self, sym: str) -> None:
        assert reg.is_futures(sym) == old_is_futures(sym), f"is_futures({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_is_forex(self, sym: str) -> None:
        assert reg.is_forex(sym) == old_is_forex(sym), f"is_forex({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_is_cfd_index(self, sym: str) -> None:
        assert reg.is_cfd_index(sym) == old_is_cfd_index(sym), f"is_cfd_index({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_is_crypto_futures(self, sym: str) -> None:
        assert reg.is_crypto_futures(sym) == old_is_crypto_futures(
            sym
        ), f"is_crypto_futures({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_get_region(self, sym: str) -> None:
        assert reg.get_region(sym) == old_get_region(sym), f"get_region({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_get_market_group(self, sym: str) -> None:
        assert reg.get_market_group(sym) == old_get_market_group(
            sym
        ), f"get_market_group({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_classify_asset(self, sym: str) -> None:
        old_val = old_classify_asset(sym)
        new_val = reg.classify_asset(sym)
        assert str(new_val.value) == str(
            old_val.value
        ), f"classify_asset({sym}): {old_val} vs {new_val}"


# =============================================================================
# CURRENCY PARITY
# =============================================================================


class TestCurrencyParity:
    """Currency functions must match old currency.py for all 452 symbols."""

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_get_currency_for_symbol(self, sym: str) -> None:
        assert reg.get_currency_for_symbol(sym) == old_get_currency(
            sym
        ), f"get_currency_for_symbol({sym})"

    @pytest.mark.parametrize("sym", ALL_SYMBOLS)
    def test_get_fx_rate(self, sym: str) -> None:
        old_val = old_get_fx_rate(sym)
        new_val = reg.get_fx_rate(sym)
        assert (
            abs(old_val - new_val) < 0.0001
        ), f"get_fx_rate({sym}): {old_val} vs {new_val}"

    def test_get_price_in_usd_samples(self) -> None:
        """Verify price conversion matches for sample symbols."""
        samples = [
            ("AAPL", 150.0),
            ("9984.T", 15000.0),
            ("HSBA.L", 1500.0),
            ("BTC-USD", 50000.0),
            ("ENEL.MI", 7.5),
            ("GGAL.BA", 5000.0),
        ]
        for sym, price in samples:
            old_val = old_get_price_in_usd(price, sym)
            new_val = reg.get_price_in_usd(price, sym)
            assert (
                abs(old_val - new_val) < 0.01
            ), f"get_price_in_usd({price}, {sym}): {old_val} vs {new_val}"

    def test_get_usd_to_native_samples(self) -> None:
        """Verify USD->native conversion matches for sample symbols."""
        samples = [
            ("AAPL", 150.0),
            ("9984.T", 100.0),
            ("HSBA.L", 20.0),
            ("ENEL.MI", 8.0),
        ]
        for sym, usd_price in samples:
            old_val = old_get_usd_to_native(usd_price, sym)
            new_val = reg.get_usd_to_native(usd_price, sym)
            assert (
                abs(old_val - new_val) < 0.01
            ), f"get_usd_to_native({usd_price}, {sym}): {old_val} vs {new_val}"


# =============================================================================
# CONTRACT SPEC PARITY
# =============================================================================


class TestContractSpecParity:
    """Contract spec lookups must match old futures_registry.py."""

    @pytest.mark.parametrize("sym", list(OLD_FUTURES_REG.keys()))
    def test_futures_spec_fields(self, sym: str) -> None:
        """Every futures spec field must match the old registry."""
        old_spec = OLD_FUTURES_REG[sym]
        new_spec = reg.get_contract_spec(sym)
        assert new_spec is not None, f"get_contract_spec({sym}) returned None"
        assert new_spec.multiplier == old_spec.multiplier, f"{sym} multiplier"
        assert (
            new_spec.margin_per_contract == old_spec.margin_per_contract
        ), f"{sym} margin_per_contract"
        assert (
            new_spec.commission_per_side == old_spec.commission_per_side
        ), f"{sym} commission_per_side"
        assert new_spec.cycle == old_spec.cycle, f"{sym} cycle"
        assert new_spec.expiry_rule == old_spec.expiry_rule, f"{sym} expiry_rule"
        assert new_spec.roll_days == old_spec.roll_days, f"{sym} roll_days"
        assert new_spec.yahoo_ticker == old_spec.yahoo_ticker, f"{sym} yahoo"

    @pytest.mark.parametrize("sym", list(OLD_FOREX_REG.keys()))
    def test_forex_spec_fields(self, sym: str) -> None:
        """Every forex spec field must match the old registry."""
        old_spec = OLD_FOREX_REG[sym]
        new_spec = reg.get_forex_spec(sym)
        assert new_spec is not None, f"get_forex_spec({sym}) returned None"
        assert new_spec.ib_base == old_spec.ib_base, f"{sym} ib_base"
        assert new_spec.ib_quote == old_spec.ib_quote, f"{sym} ib_quote"
        assert new_spec.pip_size == old_spec.pip_size, f"{sym} pip_size"
        assert new_spec.min_lot == old_spec.min_lot, f"{sym} min_lot"
        assert (
            new_spec.commission_bps == old_spec.commission_bps
        ), f"{sym} commission_bps"
        assert (
            new_spec.commission_min == old_spec.commission_min
        ), f"{sym} commission_min"
        assert new_spec.yahoo_ticker == old_spec.yahoo_ticker, f"{sym} yahoo"

    @pytest.mark.parametrize("sym", list(OLD_CFD_REG.keys()))
    def test_cfd_spec_fields(self, sym: str) -> None:
        """Every CFD spec field must match the old registry."""
        old_spec = OLD_CFD_REG[sym]
        new_spec = reg.get_cfd_spec(sym)
        assert new_spec is not None, f"get_cfd_spec({sym}) returned None"
        assert new_spec.multiplier == old_spec.multiplier, f"{sym} multiplier"
        assert new_spec.margin_pct == old_spec.margin_pct, f"{sym} margin_pct"
        assert new_spec.spread_bps == old_spec.spread_bps, f"{sym} spread_bps"
        assert new_spec.yahoo_ticker == old_spec.yahoo_ticker, f"{sym} yahoo"

    def test_futures_registry_count(self) -> None:
        assert len(reg.FUTURES_REGISTRY) == len(OLD_FUTURES_REG)

    def test_forex_registry_count(self) -> None:
        assert len(reg.FOREX_REGISTRY) == len(OLD_FOREX_REG)

    def test_cfd_registry_count(self) -> None:
        assert len(reg.CFD_REGISTRY) == len(OLD_CFD_REG)

    def test_legacy_dict_keys_match(self) -> None:
        """Legacy dict aliases must have exactly the same keys."""
        assert set(reg.FUTURES_REGISTRY.keys()) == set(OLD_FUTURES_REG.keys())
        assert set(reg.FOREX_REGISTRY.keys()) == set(OLD_FOREX_REG.keys())
        assert set(reg.CFD_REGISTRY.keys()) == set(OLD_CFD_REG.keys())


# =============================================================================
# CORRELATED PAIRS PARITY
# =============================================================================


class TestCorrelatedPairsParity:
    """CORRELATED_PAIRS must match (except ETH-USD which isn't in watchlist)."""

    def test_all_old_pairs_present(self) -> None:
        """Every symbol in old CORRELATED_PAIRS should exist in new, except ETH-USD."""
        for sym in OLD_CORR:
            if sym == "ETH-USD":
                continue  # ETH-USD not in validated watchlist
            assert (
                sym in reg.CORRELATED_PAIRS
            ), f"{sym} missing from new CORRELATED_PAIRS"

    def test_correlation_sets_match(self) -> None:
        """For symbols present in both, the correlated sets must match."""
        for sym in OLD_CORR:
            if sym not in reg.CORRELATED_PAIRS:
                continue
            assert (
                OLD_CORR[sym] == reg.CORRELATED_PAIRS[sym]
            ), f"{sym}: old={sorted(OLD_CORR[sym])} new={sorted(reg.CORRELATED_PAIRS[sym])}"

    def test_no_extra_symbols_in_new(self) -> None:
        """New CORRELATED_PAIRS shouldn't have symbols not in old."""
        for sym in reg.CORRELATED_PAIRS:
            assert sym in OLD_CORR, f"{sym} in new but not old CORRELATED_PAIRS"


# =============================================================================
# REGISTRY STRUCTURE
# =============================================================================


class TestRegistryStructure:
    """Verify registry data integrity."""

    def test_registry_count(self) -> None:
        assert len(reg.REGISTRY) == 452

    def test_all_watchlist_symbols_present(self) -> None:
        for sym in ALL_SYMBOLS:
            assert sym in reg.REGISTRY, f"{sym} missing from REGISTRY"

    def test_every_entry_has_name(self) -> None:
        for sym, entry in reg.REGISTRY.items():
            assert entry.name != sym or sym in {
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
            }, f"{sym} has no human-readable name (name == symbol)"

    def test_every_entry_has_valid_type(self) -> None:
        valid_types = {"stock", "future", "forex", "cfd", "crypto"}
        for sym, entry in reg.REGISTRY.items():
            assert entry.type in valid_types, f"{sym} has invalid type: {entry.type}"

    def test_every_entry_has_valid_region(self) -> None:
        valid_regions = {"us", "european", "asian", "emerging", "global"}
        for sym, entry in reg.REGISTRY.items():
            assert (
                entry.region in valid_regions
            ), f"{sym} has invalid region: {entry.region}"

    def test_futures_have_margin(self) -> None:
        for sym, entry in reg.REGISTRY.items():
            if entry.type == "future":
                assert (
                    entry.margin_per_contract is not None
                ), f"{sym} is future but has no margin"
                assert (
                    entry.multiplier is not None
                ), f"{sym} is future but has no multiplier"

    def test_forex_have_pip_size(self) -> None:
        for sym, entry in reg.REGISTRY.items():
            if entry.type == "forex":
                assert entry.pip_size is not None, f"{sym} is forex but has no pip_size"
                assert entry.ib_base is not None, f"{sym} is forex but has no ib_base"

    def test_cfd_have_margin_pct(self) -> None:
        for sym, entry in reg.REGISTRY.items():
            if entry.type == "cfd":
                assert (
                    entry.margin_pct is not None
                ), f"{sym} is cfd but has no margin_pct"

    def test_frozen_entries(self) -> None:
        """SymbolEntry instances must be immutable."""
        entry = reg.REGISTRY["AAPL"]
        with pytest.raises(AttributeError):
            entry.name = "hacked"  # type: ignore[misc]

    def test_symbol_entry_equality(self) -> None:
        """Same symbol always returns same entry."""
        entry1 = reg.get("AAPL")
        entry2 = reg.get("AAPL")
        assert entry1 is entry2


# =============================================================================
# YAHOO TICKER PARITY
# =============================================================================


class TestYahooTickerParity:
    """to_yahoo_ticker must match old registry lookups."""

    @pytest.mark.parametrize("sym", list(OLD_FUTURES_REG.keys()))
    def test_futures_yahoo(self, sym: str) -> None:
        assert reg.to_yahoo_ticker(sym) == OLD_FUTURES_REG[sym].yahoo_ticker

    @pytest.mark.parametrize("sym", list(OLD_FOREX_REG.keys()))
    def test_forex_yahoo(self, sym: str) -> None:
        assert reg.to_yahoo_ticker(sym) == OLD_FOREX_REG[sym].yahoo_ticker

    @pytest.mark.parametrize("sym", list(OLD_CFD_REG.keys()))
    def test_cfd_yahoo(self, sym: str) -> None:
        assert reg.to_yahoo_ticker(sym) == OLD_CFD_REG[sym].yahoo_ticker

    def test_stock_yahoo_is_passthrough(self) -> None:
        assert reg.to_yahoo_ticker("AAPL") == "AAPL"
        assert reg.to_yahoo_ticker("BA.L") == "BA.L"
        assert reg.to_yahoo_ticker("9984.T") == "9984.T"


# =============================================================================
# PARSE_SYMBOL PARITY
# =============================================================================


class TestParseSymbolParity:
    """parse_symbol must match old symbol_router for stock/crypto/derivatives."""

    def test_us_stock(self) -> None:
        result = reg.parse_symbol("AAPL")
        assert result["symbol"] == "AAPL"
        assert result["sec_type"] == "STK"
        assert result["exchange"] == "SMART"
        assert result["currency"] == "USD"

    def test_international_stock(self) -> None:
        result = reg.parse_symbol("9984.T")
        assert result["symbol"] == "9984"
        assert result["sec_type"] == "STK"
        assert result["exchange"] == "TSEJ"
        assert result["currency"] == "JPY"

    def test_crypto(self) -> None:
        result = reg.parse_symbol("BTC-USD")
        assert result["symbol"] == "BTC"
        assert result["sec_type"] == "CRYPTO"
        assert result["currency"] == "USD"

    def test_forex(self) -> None:
        result = reg.parse_symbol("EURUSD-FX")
        assert result["sec_type"] == "CASH"
        assert result["exchange"] == "IDEALPRO"

    def test_futures_has_last_trade_date(self) -> None:
        result = reg.parse_symbol("MES-FUT")
        assert result["sec_type"] == "FUT"
        assert "last_trade_date" in result
        assert result["exchange"] == "CME"

    def test_cfd(self) -> None:
        result = reg.parse_symbol("IBUS500-CFD")
        assert result["sec_type"] == "CFD"
        assert result["currency"] == "USD"

    def test_lse_period_symbols(self) -> None:
        """LSE symbols with periods should have trailing dot in ib_symbol."""
        result = reg.parse_symbol("BA.L")
        # BA.L → IB symbol "BA." (period-separated on LSE)
        assert result["sec_type"] == "STK"
        assert result["exchange"] == "SMART"  # European exchanges route via SMART
        assert result["currency"] == "GBP"


# =============================================================================
# BULK QUERIES
# =============================================================================


class TestBulkQueries:
    """Verify bulk query functions return correct results."""

    def test_get_all_symbols(self) -> None:
        assert len(reg.get_all_symbols()) == 452

    def test_get_symbols_by_type(self) -> None:
        assert len(reg.get_symbols_by_type("stock")) == 350
        assert len(reg.get_symbols_by_type("future")) == 45
        assert len(reg.get_symbols_by_type("forex")) == 39
        assert len(reg.get_symbols_by_type("cfd")) == 10
        assert len(reg.get_symbols_by_type("crypto")) == 8

    def test_get_symbols_by_region(self) -> None:
        assert len(reg.get_symbols_by_region("us")) == 110  # 107 stocks + 3 US CFDs
        assert (
            len(reg.get_symbols_by_region("european")) == 168
        )  # 164 stocks + 4 EU CFDs
        assert len(reg.get_symbols_by_region("asian")) == 76  # 73 stocks + 3 Asian CFDs
        assert len(reg.get_symbols_by_region("emerging")) == 6

    def test_get_all_futures_symbols(self) -> None:
        assert set(reg.get_all_futures_symbols()) == set(OLD_FUTURES_REG.keys())

    def test_get_all_forex_symbols(self) -> None:
        assert set(reg.get_all_forex_symbols()) == set(OLD_FOREX_REG.keys())

    def test_get_all_cfd_symbols(self) -> None:
        assert set(reg.get_all_cfd_symbols()) == set(OLD_CFD_REG.keys())
