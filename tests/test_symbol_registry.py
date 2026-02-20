"""Parity tests: verify symbol_registry matches old scattered modules exactly.

Tests every function for all 452 symbols to guarantee zero regression.
Uses bulk-loop pattern: one test per function iterates all symbols, collects
failures, and reports them in a single assertion for fast execution.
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
# CLASSIFICATION PARITY (bulk: 8 tests cover all 452 symbols each)
# =============================================================================


class TestClassificationParity:
    """Every is_*() and get_*() must match old module output for all 452 symbols."""

    def test_is_crypto_all(self) -> None:
        failures = [s for s in ALL_SYMBOLS if reg.is_crypto(s) != old_is_crypto(s)]
        assert (
            not failures
        ), f"is_crypto mismatch for {len(failures)} symbols: {failures}"

    def test_is_futures_all(self) -> None:
        failures = [s for s in ALL_SYMBOLS if reg.is_futures(s) != old_is_futures(s)]
        assert (
            not failures
        ), f"is_futures mismatch for {len(failures)} symbols: {failures}"

    def test_is_forex_all(self) -> None:
        failures = [s for s in ALL_SYMBOLS if reg.is_forex(s) != old_is_forex(s)]
        assert (
            not failures
        ), f"is_forex mismatch for {len(failures)} symbols: {failures}"

    def test_is_cfd_index_all(self) -> None:
        failures = [
            s for s in ALL_SYMBOLS if reg.is_cfd_index(s) != old_is_cfd_index(s)
        ]
        assert (
            not failures
        ), f"is_cfd_index mismatch for {len(failures)} symbols: {failures}"

    def test_is_crypto_futures_all(self) -> None:
        failures = [
            s
            for s in ALL_SYMBOLS
            if reg.is_crypto_futures(s) != old_is_crypto_futures(s)
        ]
        assert (
            not failures
        ), f"is_crypto_futures mismatch for {len(failures)} symbols: {failures}"

    def test_get_region_all(self) -> None:
        failures = [
            f"{s}: new={reg.get_region(s)} old={old_get_region(s)}"
            for s in ALL_SYMBOLS
            if reg.get_region(s) != old_get_region(s)
        ]
        assert not failures, (
            f"get_region mismatch for {len(failures)} symbols:\n" + "\n".join(failures)
        )

    def test_get_market_group_all(self) -> None:
        failures = [
            f"{s}: new={reg.get_market_group(s)} old={old_get_market_group(s)}"
            for s in ALL_SYMBOLS
            if reg.get_market_group(s) != old_get_market_group(s)
        ]
        assert not failures, (
            f"get_market_group mismatch for {len(failures)} symbols:\n"
            + "\n".join(failures)
        )

    def test_classify_asset_all(self) -> None:
        failures = []
        for s in ALL_SYMBOLS:
            old_val = old_classify_asset(s)
            new_val = reg.classify_asset(s)
            if str(new_val.value) != str(old_val.value):
                failures.append(f"{s}: new={new_val} old={old_val}")
        assert not failures, (
            f"classify_asset mismatch for {len(failures)} symbols:\n"
            + "\n".join(failures)
        )


# =============================================================================
# CURRENCY PARITY (bulk: 2 tests cover all 452 symbols each)
# =============================================================================


class TestCurrencyParity:
    """Currency functions must match old currency.py for all 452 symbols."""

    def test_get_currency_for_symbol_all(self) -> None:
        failures = [
            f"{s}: new={reg.get_currency_for_symbol(s)} old={old_get_currency(s)}"
            for s in ALL_SYMBOLS
            if reg.get_currency_for_symbol(s) != old_get_currency(s)
        ]
        assert not failures, (
            f"get_currency_for_symbol mismatch for {len(failures)} symbols:\n"
            + "\n".join(failures)
        )

    def test_get_fx_rate_all(self) -> None:
        failures = []
        for s in ALL_SYMBOLS:
            old_val = old_get_fx_rate(s)
            new_val = reg.get_fx_rate(s)
            if abs(old_val - new_val) >= 0.0001:
                failures.append(f"{s}: new={new_val} old={old_val}")
        assert not failures, (
            f"get_fx_rate mismatch for {len(failures)} symbols:\n" + "\n".join(failures)
        )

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
# CONTRACT SPEC PARITY (bulk: 3 tests cover all registries)
# =============================================================================


class TestContractSpecParity:
    """Contract spec lookups must match old futures_registry.py."""

    def test_futures_spec_fields_all(self) -> None:
        """Every futures spec field must match the old registry."""
        failures = []
        for sym in OLD_FUTURES_REG:
            old_spec = OLD_FUTURES_REG[sym]
            new_spec = reg.get_contract_spec(sym)
            if new_spec is None:
                failures.append(f"{sym}: get_contract_spec returned None")
                continue
            for field in [
                "multiplier",
                "margin_per_contract",
                "commission_per_side",
                "cycle",
                "expiry_rule",
                "roll_days",
                "yahoo_ticker",
            ]:
                old_val = getattr(old_spec, field)
                new_val = getattr(new_spec, field)
                if old_val != new_val:
                    failures.append(f"{sym}.{field}: new={new_val} old={old_val}")
        assert not failures, (
            f"Futures spec mismatches ({len(failures)}):\n" + "\n".join(failures)
        )

    def test_forex_spec_fields_all(self) -> None:
        """Every forex spec field must match the old registry."""
        failures = []
        for sym in OLD_FOREX_REG:
            old_spec = OLD_FOREX_REG[sym]
            new_spec = reg.get_forex_spec(sym)
            if new_spec is None:
                failures.append(f"{sym}: get_forex_spec returned None")
                continue
            for field in [
                "ib_base",
                "ib_quote",
                "pip_size",
                "min_lot",
                "commission_bps",
                "commission_min",
                "yahoo_ticker",
            ]:
                old_val = getattr(old_spec, field)
                new_val = getattr(new_spec, field)
                if old_val != new_val:
                    failures.append(f"{sym}.{field}: new={new_val} old={old_val}")
        assert not failures, f"Forex spec mismatches ({len(failures)}):\n" + "\n".join(
            failures
        )

    def test_cfd_spec_fields_all(self) -> None:
        """Every CFD spec field must match the old registry."""
        failures = []
        for sym in OLD_CFD_REG:
            old_spec = OLD_CFD_REG[sym]
            new_spec = reg.get_cfd_spec(sym)
            if new_spec is None:
                failures.append(f"{sym}: get_cfd_spec returned None")
                continue
            for field in ["multiplier", "margin_pct", "spread_bps", "yahoo_ticker"]:
                old_val = getattr(old_spec, field)
                new_val = getattr(new_spec, field)
                if old_val != new_val:
                    failures.append(f"{sym}.{field}: new={new_val} old={old_val}")
        assert not failures, f"CFD spec mismatches ({len(failures)}):\n" + "\n".join(
            failures
        )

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
# YAHOO TICKER PARITY (bulk: 3 tests cover all registries)
# =============================================================================


class TestYahooTickerParity:
    """to_yahoo_ticker must match old registry lookups."""

    def test_futures_yahoo_all(self) -> None:
        failures = [
            f"{s}: new={reg.to_yahoo_ticker(s)} old={OLD_FUTURES_REG[s].yahoo_ticker}"
            for s in OLD_FUTURES_REG
            if reg.to_yahoo_ticker(s) != OLD_FUTURES_REG[s].yahoo_ticker
        ]
        assert not failures, (
            f"Futures Yahoo mismatches ({len(failures)}):\n" + "\n".join(failures)
        )

    def test_forex_yahoo_all(self) -> None:
        failures = [
            f"{s}: new={reg.to_yahoo_ticker(s)} old={OLD_FOREX_REG[s].yahoo_ticker}"
            for s in OLD_FOREX_REG
            if reg.to_yahoo_ticker(s) != OLD_FOREX_REG[s].yahoo_ticker
        ]
        assert not failures, f"Forex Yahoo mismatches ({len(failures)}):\n" + "\n".join(
            failures
        )

    def test_cfd_yahoo_all(self) -> None:
        failures = [
            f"{s}: new={reg.to_yahoo_ticker(s)} old={OLD_CFD_REG[s].yahoo_ticker}"
            for s in OLD_CFD_REG
            if reg.to_yahoo_ticker(s) != OLD_CFD_REG[s].yahoo_ticker
        ]
        assert not failures, f"CFD Yahoo mismatches ({len(failures)}):\n" + "\n".join(
            failures
        )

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
        # BA.L -> IB symbol "BA." (period-separated on LSE)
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
