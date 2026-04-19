"""
Tests for src/core/asset_class.py

Validates the AssetClass enum classifies symbols correctly via
`for_symbol`, that the predicate properties (`is_crypto_like`,
`is_equity_like`, `is_derivative`, `is_international`) are consistent,
and that the asset-specific defaults (`default_max_hold_hours`,
`default_min_rr_ratio`, `default_min_efficiency_ratio`) match the
values currently scattered across config.yaml and inline checks.
"""

from __future__ import annotations

import pytest

from src.core.asset_class import AssetClass


class TestForSymbolClassification:
    """AssetClass.for_symbol returns the expected class for each kind."""

    @pytest.mark.parametrize(
        ("symbol", "expected"),
        [
            # Spot crypto
            ("BTC-USD", AssetClass.CRYPTO),
            ("ETH-USD", AssetClass.CRYPTO),
            # Futures (non-crypto)
            ("ES-FUT", AssetClass.FUTURES),
            ("CL-FUT", AssetClass.FUTURES),
            # Forex
            ("EURUSD-FX", AssetClass.FOREX),
            ("GBPUSD-FX", AssetClass.FOREX),
            # CFD
            ("SPX-CFD", AssetClass.CFD_INDEX),
            # Leveraged ETF
            ("TQQQ", AssetClass.LEVERAGED_ETF),
            ("SOXL", AssetClass.LEVERAGED_ETF),
            # European
            ("BP.L", AssetClass.EUROPEAN_STOCK),
            ("VWRL.L", AssetClass.EUROPEAN_STOCK),
            # Asian
            ("7203.T", AssetClass.ASIAN_STOCK),
            # US stock (default)
            ("AAPL", AssetClass.US_STOCK),
            ("MSFT", AssetClass.US_STOCK),
        ],
    )
    def test_for_symbol_classifies_correctly(self, symbol: str, expected: AssetClass) -> None:
        assert AssetClass.for_symbol(symbol) == expected


class TestPredicateConsistency:
    """Predicate properties are mutually consistent (no overlap that
    shouldn't exist, complete coverage of all AssetClass values).
    """

    def test_crypto_like_excludes_equities_and_non_crypto_derivatives(self) -> None:
        crypto = {AssetClass.CRYPTO, AssetClass.CRYPTO_FUTURES}
        for ac in AssetClass:
            assert ac.is_crypto_like == (ac in crypto)

    def test_equity_like_covers_all_stock_variants(self) -> None:
        equities = {
            AssetClass.US_STOCK,
            AssetClass.EUROPEAN_STOCK,
            AssetClass.ASIAN_STOCK,
            AssetClass.EMERGING_STOCK,
            AssetClass.LEVERAGED_ETF,
        }
        for ac in AssetClass:
            assert ac.is_equity_like == (ac in equities)

    def test_derivative_covers_contract_based_instruments(self) -> None:
        derivs = {
            AssetClass.FUTURES,
            AssetClass.CRYPTO_FUTURES,
            AssetClass.FOREX,
            AssetClass.CFD_INDEX,
        }
        for ac in AssetClass:
            assert ac.is_derivative == (ac in derivs)

    def test_crypto_and_equity_like_are_disjoint(self) -> None:
        for ac in AssetClass:
            assert not (ac.is_crypto_like and ac.is_equity_like)

    def test_international_subset_of_equity_like(self) -> None:
        for ac in AssetClass:
            if ac.is_international:
                assert ac.is_equity_like


class TestDefaults:
    """Defaults are value-preserving vs config.yaml current values."""

    def test_crypto_max_hold_96h(self) -> None:
        assert AssetClass.CRYPTO.default_max_hold_hours == 96
        assert AssetClass.CRYPTO_FUTURES.default_max_hold_hours == 96

    def test_non_crypto_max_hold_720h(self) -> None:
        for ac in AssetClass:
            if not ac.is_crypto_like:
                assert ac.default_max_hold_hours == 720

    def test_crypto_min_rr_1_1(self) -> None:
        assert AssetClass.CRYPTO.default_min_rr_ratio == 1.1

    def test_non_crypto_min_rr_1_2(self) -> None:
        for ac in AssetClass:
            if not ac.is_crypto_like:
                assert ac.default_min_rr_ratio == 1.2

    def test_crypto_min_er_stricter(self) -> None:
        assert AssetClass.CRYPTO.default_min_efficiency_ratio == 0.30
        assert AssetClass.US_STOCK.default_min_efficiency_ratio == 0.20


class TestMarketCategory:
    """Market category strings match the legacy _classify_market output
    used as keys in portfolio_exit_overrides.market_overrides.
    """

    @pytest.mark.parametrize(
        ("ac", "expected"),
        [
            (AssetClass.CRYPTO, "crypto"),
            (AssetClass.CRYPTO_FUTURES, "crypto"),
            (AssetClass.FUTURES, "futures"),
            (AssetClass.FOREX, "forex"),
            (AssetClass.CFD_INDEX, "cfd"),
            (AssetClass.LEVERAGED_ETF, "leveraged"),
            (AssetClass.EUROPEAN_STOCK, "european"),
            (AssetClass.ASIAN_STOCK, "asian"),
            (AssetClass.EMERGING_STOCK, "emerging"),
            (AssetClass.US_STOCK, "us_stock"),
        ],
    )
    def test_market_category(self, ac: AssetClass, expected: str) -> None:
        assert ac.market_category == expected
