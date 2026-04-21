"""Tests for src/paper_trading/scanner.py helpers (Fase 3 sprint).

Complements the existing test_scanner.py (61 tests on full pipeline)
with unit tests for the simple helpers: cached per-market scorer
dispatch, calculation wrappers, symbol classification, sort-by-priority.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.paper_trading import scanner as sc
from src.paper_trading.scanner import Scanner


@pytest.fixture(autouse=True)
def _reset_scorer_cache() -> None:
    """Clear the module-level per-market scorer cache between tests."""
    sc._scorer_cache.clear()


# =============================================================================
# _get_scorer_for_symbol — per-market dispatch
# =============================================================================


class TestGetScorerForSymbol:
    def test_cfd_returns_cfd_scorer(self) -> None:
        """CFD market → CfdIndexScorer (not the fallback)."""
        fallback = MagicMock()
        with patch("src.paper_trading.scanner.get_market_group", return_value="cfd"):
            scorer = sc._get_scorer_for_symbol("IBUS500-CFD", MagicMock(), fallback)
        # Returned a CfdIndexScorer, not the fallback
        assert scorer is not fallback

    def test_forex_returns_forex_scorer(self) -> None:
        fallback = MagicMock()
        with patch("src.paper_trading.scanner.get_market_group", return_value="forex"):
            scorer = sc._get_scorer_for_symbol("EURUSD-FX", MagicMock(), fallback)
        assert scorer is not fallback

    def test_default_market_uses_fallback_when_no_params(self) -> None:
        """Stock market with no per-market indicator params → uses fallback."""
        fallback = MagicMock()
        cfg = MagicMock()
        cfg.get_indicator_params.return_value = {}
        with patch("src.paper_trading.scanner.get_market_group", return_value="us_stock"):
            scorer = sc._get_scorer_for_symbol("AAPL", cfg, fallback)
        assert scorer is fallback

    def test_cached_instance_returned_on_second_call(self) -> None:
        """Second call for the same market returns the cached instance."""
        fallback = MagicMock()
        cfg = MagicMock()
        cfg.get_indicator_params.return_value = {}
        with patch("src.paper_trading.scanner.get_market_group", return_value="us_stock"):
            first = sc._get_scorer_for_symbol("AAPL", cfg, fallback)
            second = sc._get_scorer_for_symbol("MSFT", cfg, fallback)
        assert first is second

    def test_config_attribute_error_uses_fallback(self) -> None:
        """If cfg.get_indicator_params raises AttributeError → fallback used."""
        fallback = MagicMock()
        cfg = MagicMock()
        cfg.get_indicator_params.side_effect = AttributeError("no method")
        with patch("src.paper_trading.scanner.get_market_group", return_value="us_stock"):
            scorer = sc._get_scorer_for_symbol("AAPL", cfg, fallback)
        assert scorer is fallback


# =============================================================================
# Scanner.calculate_atr / calculate_efficiency_ratio — thin wrappers
# =============================================================================


class TestCalculations:
    def test_calculate_atr_delegates(self) -> None:
        df = pd.DataFrame({"high": [1.0], "low": [0.9], "close": [0.95]})
        with patch("src.paper_trading.scanner.atr_scalar", return_value=0.05) as m:
            result = Scanner.calculate_atr(df, period=14)
        assert result == 0.05
        m.assert_called_once_with(df, 14)

    def test_calculate_efficiency_ratio_delegates(self) -> None:
        df = pd.DataFrame({"close": [100.0, 101.0, 102.0]})
        with patch("src.paper_trading.scanner.efficiency_ratio_from_df", return_value=0.75) as m:
            result = Scanner.calculate_efficiency_ratio(df, period=10)
        assert result == 0.75
        m.assert_called_once_with(df, 10)


# =============================================================================
# Scanner._is_international — symbol classification
# =============================================================================


class TestIsInternational:
    def test_us_stock_not_international(self) -> None:
        assert Scanner._is_international("AAPL") is False

    def test_european_stock_is_international(self) -> None:
        assert Scanner._is_international("BA.L") is True

    def test_asian_stock_is_international(self) -> None:
        assert Scanner._is_international("7267.T") is True

    def test_crypto_not_international(self) -> None:
        """Crypto is NOT 'international' in this predicate (separate category)."""
        assert Scanner._is_international("BTC-USD") is False


# =============================================================================
# Scanner.sort_symbols_by_priority — market priority ordering
# =============================================================================


def _make_scanner() -> Scanner:
    """Minimal Scanner instance for pure-logic tests."""
    cfg = MagicMock()
    cfg.leveraged_etfs = {"TQQQ", "SPXL", "SOXL"}
    scanner = Scanner.__new__(Scanner)
    scanner.config = cfg
    scanner.validated_symbols = {"AAPL": "5m", "BA.L": "1h", "BTC-USD": "4h"}
    return scanner


class TestSortSymbolsByPriority:
    def test_international_first(self) -> None:
        """International (priority=0) comes before US (priority=3)."""
        scanner = _make_scanner()
        result = scanner.sort_symbols_by_priority(["AAPL", "BA.L"])
        assert result == ["BA.L", "AAPL"]

    def test_leveraged_etf_before_crypto_before_us(self) -> None:
        """Order: international > leveraged > crypto > US."""
        scanner = _make_scanner()
        result = scanner.sort_symbols_by_priority(["AAPL", "BTC-USD", "TQQQ", "BA.L"])
        assert result == ["BA.L", "TQQQ", "BTC-USD", "AAPL"]

    def test_empty_list_returns_empty(self) -> None:
        scanner = _make_scanner()
        assert scanner.sort_symbols_by_priority([]) == []

    def test_sort_is_stable_within_bucket(self) -> None:
        """Two US stocks retain insertion order."""
        scanner = _make_scanner()
        result = scanner.sort_symbols_by_priority(["MSFT", "AAPL", "GOOGL"])
        assert result == ["MSFT", "AAPL", "GOOGL"]


# =============================================================================
# Scanner.get_timeframe — thin wrapper
# =============================================================================


class TestGetTimeframe:
    def test_delegates_to_shared_utility(self) -> None:
        scanner = _make_scanner()
        with patch("src.paper_trading.scanner._get_timeframe_shared", return_value="1h") as m:
            result = scanner.get_timeframe("BA.L")
        assert result == "1h"
        m.assert_called_once_with("BA.L", scanner.validated_symbols)


# =============================================================================
# Scanner.shutdown — thread pool cleanup
# =============================================================================


class TestShutdown:
    def test_shuts_down_thread_pool(self) -> None:
        """shutdown() calls _scan_executor.shutdown(wait=False). Calling twice
        must not raise (ThreadPoolExecutor's shutdown is idempotent)."""
        import logging as _logging
        from concurrent.futures import ThreadPoolExecutor

        scanner = Scanner.__new__(Scanner)
        scanner._scan_executor = ThreadPoolExecutor(max_workers=1)
        scanner._logger = _logging.getLogger(__name__)
        scanner.shutdown()
        scanner.shutdown()
