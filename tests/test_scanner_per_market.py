"""Test that scanners use per-market indicator params.

Verifies scorer caching works correctly: same market reuses the same
scorer instance, different markets get different scorers with different
indicator parameters.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.core.symbol_classifier import get_market_group
from src.signals.unified_scorer import UnifiedSignalScorer

# =========================================================================
# Paper Trading Scanner: _get_scorer_for_symbol
# =========================================================================


class TestPaperTradingScannerPerMarket:
    """Tests for src.paper_trading.scanner._get_scorer_for_symbol."""

    def setup_method(self) -> None:
        """Clear scorer cache before each test."""
        from src.paper_trading import scanner

        scanner._scorer_cache.clear()

    def test_scorer_cache_reuses_same_market(self) -> None:
        """Same market group should reuse the same scorer instance."""
        from src.paper_trading.scanner import _get_scorer_for_symbol

        mock_config = MagicMock()
        mock_config.get_indicator_params.return_value = {
            "ema_fast": 7,
            "rsi_period": 10,
        }
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("BTC-USD", mock_config, fallback)
        s2 = _get_scorer_for_symbol("ETH-USD", mock_config, fallback)
        assert s1 is s2, "Crypto symbols should share the same scorer"

    def test_scorer_cache_different_markets(self) -> None:
        """Different market groups should get different scorers."""
        from src.paper_trading.scanner import _get_scorer_for_symbol

        mock_config = MagicMock()
        mock_config.get_indicator_params.side_effect = lambda m: (
            {"ema_fast": 7} if m == "crypto" else {"ema_fast": 12}
        )
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("BTC-USD", mock_config, fallback)
        s2 = _get_scorer_for_symbol("AAPL", mock_config, fallback)
        assert s1 is not s2, "Crypto and US stock should have different scorers"
        assert s1.ema_fast == 7
        assert s2.ema_fast == 12

    def test_scorer_fallback_on_empty_params(self) -> None:
        """Empty indicator params should fall back to the default scorer."""
        from src.paper_trading.scanner import _get_scorer_for_symbol

        mock_config = MagicMock()
        mock_config.get_indicator_params.return_value = {}
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("AAPL", mock_config, fallback)
        assert s1 is fallback

    def test_scorer_fallback_on_attribute_error(self) -> None:
        """Config without get_indicator_params should fall back gracefully."""
        from src.paper_trading.scanner import _get_scorer_for_symbol

        mock_config = MagicMock(spec=[])  # No attributes at all
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("AAPL", mock_config, fallback)
        assert s1 is fallback

    def test_european_symbols_share_scorer(self) -> None:
        """European symbols with different suffixes should share one scorer."""
        from src.paper_trading.scanner import _get_scorer_for_symbol

        mock_config = MagicMock()
        mock_config.get_indicator_params.return_value = {"ema_fast": 8}
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("AZN.L", mock_config, fallback)
        s2 = _get_scorer_for_symbol("SAP.DE", mock_config, fallback)
        s3 = _get_scorer_for_symbol("SAN.MC", mock_config, fallback)
        assert s1 is s2 is s3, "All European stocks should share one scorer"
        assert s1.ema_fast == 8


# =========================================================================
# IB Live Scanner: _get_scorer_for_symbol
# =========================================================================


class TestIBLiveScannerPerMarket:
    """Tests for src.ib_live.scanner._get_scorer_for_symbol."""

    def setup_method(self) -> None:
        """Clear IB scorer cache before each test."""
        from src.ib_live import scanner

        scanner._ib_scorer_cache.clear()

    def test_ib_scorer_cache_reuses_same_market(self) -> None:
        """Same market group should reuse the same scorer instance."""
        from src.ib_live.scanner import _get_scorer_for_symbol

        mock_config = MagicMock()
        mock_config.get_indicator_params.return_value = {
            "ema_fast": 7,
            "rsi_period": 10,
        }
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("BTC-USD", mock_config, fallback)
        s2 = _get_scorer_for_symbol("ETH-USD", mock_config, fallback)
        assert s1 is s2, "Crypto symbols should share the same scorer"

    def test_ib_scorer_cache_different_markets(self) -> None:
        """Different market groups should get different scorers."""
        from src.ib_live.scanner import _get_scorer_for_symbol

        mock_config = MagicMock()
        mock_config.get_indicator_params.side_effect = lambda m: (
            {"ema_fast": 7} if m == "crypto" else {"ema_fast": 12}
        )
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("BTC-USD", mock_config, fallback)
        s2 = _get_scorer_for_symbol("AAPL", mock_config, fallback)
        assert s1 is not s2
        assert s1.ema_fast == 7
        assert s2.ema_fast == 12

    def test_ib_scorer_fallback_on_empty_params(self) -> None:
        """Empty indicator params should fall back to the default scorer."""
        from src.ib_live.scanner import _get_scorer_for_symbol

        mock_config = MagicMock()
        mock_config.get_indicator_params.return_value = {}
        fallback = UnifiedSignalScorer()

        s1 = _get_scorer_for_symbol("AAPL", mock_config, fallback)
        assert s1 is fallback


# =========================================================================
# get_market_group integration
# =========================================================================


class TestGetMarketGroupIntegration:
    """Verify market grouping works for common symbols."""

    def test_crypto(self) -> None:
        assert get_market_group("BTC-USD") == "crypto"

    def test_us_stock(self) -> None:
        assert get_market_group("AAPL") == "us_stock"

    def test_european(self) -> None:
        assert get_market_group("AZN.L") == "european"

    def test_asian(self) -> None:
        assert get_market_group("7203.T") == "asian"

    def test_futures(self) -> None:
        assert get_market_group("MES-FUT") == "futures"

    def test_forex(self) -> None:
        assert get_market_group("EURUSD-FX") == "forex"

    def test_cfd(self) -> None:
        assert get_market_group("IBUS500-CFD") == "cfd"


# =========================================================================
# Backtest: _precompute_symbol_data uses per-market params
# =========================================================================


class TestBacktestPerMarketParams:
    """Test that backtest precomputation uses per-market indicator params."""

    @patch("backtests.backtest_production_v2.TradingConfig.from_config_yaml")
    def test_precompute_uses_market_group(self, mock_from_yaml: MagicMock) -> None:
        """_precompute_symbol_data should call get_indicator_params with the
        correct market group for the symbol."""
        mock_config = MagicMock()
        mock_config.get_indicator_params.return_value = {"ema_fast": 7}
        mock_from_yaml.return_value = mock_config

        import numpy as np
        import pandas as pd

        # Create minimal valid DataFrame (>= 60 rows)
        n = 80
        dates = pd.date_range("2025-01-01", periods=n, freq="1h")
        df = pd.DataFrame(
            {
                "open": np.random.uniform(100, 110, n),
                "high": np.random.uniform(110, 120, n),
                "low": np.random.uniform(90, 100, n),
                "close": np.random.uniform(100, 110, n),
                "volume": np.random.uniform(1000, 5000, n),
            },
            index=dates,
        )

        from backtests.backtest_production_v2 import _precompute_symbol_data

        # This may return None if scoring fails (random data), but the
        # important thing is that the config was called with the right market
        _precompute_symbol_data("BTC-USD", "4h", df)
        mock_config.get_indicator_params.assert_called_once_with("crypto")
