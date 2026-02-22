"""
Tests for intra-cycle correlation filter (Sprint 1.1, v3.42.0).

Verifies that correlated candidates within the same scan cycle are blocked.
For example, if BTC-USD enters in cycle N, ETH-USD (corr ~0.85) should be
rejected in the same cycle even though it's not yet in portfolio.positions.

Covers:
  - Scanner.check_correlation with additional_symbols parameter
  - EntryPipeline.check_base_entry_criteria with cycle_entries parameter
"""

from datetime import datetime
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from src.paper_trading.scanner import Scanner

# Frozen time for deterministic date_range generation
FROZEN_TIME = "2026-01-15 10:30:00"

# =============================================================================
# Helpers
# =============================================================================


def _make_ohlcv(
    n_rows: int = 60,
    base_price: float = 100.0,
    trend: str = "up",
    noise: float = 0.5,
    seed: int = 42,
) -> pd.DataFrame:
    """Create synthetic OHLCV DataFrame."""
    np.random.seed(seed)
    if trend == "up":
        closes = (
            base_price + np.linspace(0, 20, n_rows) + np.random.randn(n_rows) * noise
        )
    elif trend == "down":
        closes = (
            base_price - np.linspace(0, 20, n_rows) + np.random.randn(n_rows) * noise
        )
    else:
        closes = base_price + np.random.randn(n_rows) * noise

    highs = closes + np.abs(np.random.randn(n_rows)) * 1.5
    lows = closes - np.abs(np.random.randn(n_rows)) * 1.5
    opens = closes - np.random.randn(n_rows) * 0.3
    volumes = np.random.randint(1_000_000, 10_000_000, n_rows).astype(float)

    ref_time = datetime(2026, 1, 15, 10, 30, 0)
    dates = pd.date_range(end=ref_time, periods=n_rows, freq="h")
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes},
        index=dates,
    )


def _make_correlated_pair(n_rows: int = 60, correlation: float = 0.95, seed: int = 42):
    """Create two OHLCV DataFrames with a controlled correlation level.

    Uses Cholesky decomposition for precise correlation control.

    Returns:
        (df_a, df_b) where close columns have approximately the target correlation.
    """
    np.random.seed(seed)

    # Generate two independent random walks
    z1 = np.cumsum(np.random.randn(n_rows))
    z2 = np.cumsum(np.random.randn(n_rows))

    # Use Cholesky-style mixing for precise correlation
    closes_a = 100.0 + z1
    closes_b = 50.0 + correlation * z1 + np.sqrt(1 - correlation**2) * z2

    ref_time = datetime(2026, 1, 15, 10, 30, 0)
    dates = pd.date_range(end=ref_time, periods=n_rows, freq="h")

    def _build_df(closes):
        np_rng = np.random.randn(n_rows)
        return pd.DataFrame(
            {
                "open": closes - np_rng * 0.3,
                "high": closes + np.abs(np_rng) * 1.5,
                "low": closes - np.abs(np_rng) * 1.5,
                "close": closes,
                "volume": np.random.randint(1_000_000, 10_000_000, n_rows).astype(
                    float
                ),
            },
            index=dates,
        )

    return _build_df(closes_a), _build_df(closes_b)


def _make_uncorrelated_pair(n_rows: int = 60, seed: int = 42):
    """Create two OHLCV DataFrames with low absolute correlation.

    Uses orthogonal construction: one uses sin, other uses cos.
    """
    t = np.linspace(0, 4 * np.pi, n_rows)
    np.random.seed(seed)
    closes_a = 100.0 + 10 * np.sin(t) + np.random.randn(n_rows) * 0.5
    closes_b = 50.0 + 10 * np.cos(t) + np.random.randn(n_rows) * 0.5

    actual_corr = np.corrcoef(closes_a, closes_b)[0, 1]
    assert abs(actual_corr) < 0.50, f"Uncorrelated pair has corr={actual_corr:.2f}"

    ref_time = datetime(2026, 1, 15, 10, 30, 0)
    dates = pd.date_range(end=ref_time, periods=n_rows, freq="h")

    def _build_df(closes, s):
        np.random.seed(s)
        return pd.DataFrame(
            {
                "open": closes - np.random.randn(n_rows) * 0.3,
                "high": closes + np.abs(np.random.randn(n_rows)) * 1.5,
                "low": closes - np.abs(np.random.randn(n_rows)) * 1.5,
                "close": closes,
                "volume": np.random.randint(1_000_000, 10_000_000, n_rows).astype(
                    float
                ),
            },
            index=dates,
        )

    return _build_df(closes_a, seed + 2000), _build_df(closes_b, seed + 3000)


def _make_mock_scanner(**overrides) -> Scanner:
    """Create a Scanner with all dependencies mocked."""
    config = MagicMock()
    config.leveraged_etfs = ["TQQQ", "SQQQ", "TZA"]
    config.risk.correlation_threshold_stock = 0.70
    config.crypto.correlation_threshold = 0.90
    config.positions.max_position_pct = 20.0
    config.risk.min_risk_reward = 1.2
    config.get_entry_thresholds.return_value = MagicMock(min_score=45)

    defaults = {
        "config": config,
        "strategy": MagicMock(),
        "data_fetcher": MagicMock(),
        "price_fetcher": MagicMock(),
        "calendar": MagicMock(),
        "sector_regime": MagicMock(),
        "validated_symbols": {
            "AAPL": "5m",
            "BTC-USD": "4h",
            "ETH-USD": "4h",
            "BA.L": "4h",
        },
        "portfolios": {},
        "state_manager": MagicMock(),
    }
    defaults.update(overrides)
    return Scanner(**defaults)


# =============================================================================
# check_correlation with additional_symbols
# =============================================================================


class TestIntraCycleCorrelation:
    """Tests for additional_symbols parameter in check_correlation."""

    def test_no_additional_symbols_backward_compat(self):
        """Without additional_symbols, behaves exactly like before."""
        scanner = _make_mock_scanner()
        portfolio = MagicMock()
        portfolio.positions = {}

        can_enter, reason = scanner.check_correlation("AAPL", portfolio)
        assert can_enter is True
        assert "No existing" in reason

    def test_none_additional_symbols(self):
        """Explicit None for additional_symbols works like no arg."""
        scanner = _make_mock_scanner()
        portfolio = MagicMock()
        portfolio.positions = {}

        can_enter, reason = scanner.check_correlation(
            "AAPL", portfolio, additional_symbols=None
        )
        assert can_enter is True

    def test_empty_additional_symbols(self):
        """Empty list for additional_symbols works like no arg."""
        scanner = _make_mock_scanner()
        portfolio = MagicMock()
        portfolio.positions = {}

        can_enter, reason = scanner.check_correlation(
            "AAPL", portfolio, additional_symbols=[]
        )
        assert can_enter is True
        assert "No existing" in reason

    def test_correlated_additional_symbol_blocks_entry(self):
        """Highly correlated cycle entry blocks new candidate."""
        df_btc, df_eth = _make_correlated_pair(n_rows=60, correlation=0.95)

        scanner = _make_mock_scanner()
        scanner.config.crypto.correlation_threshold = 0.70
        portfolio = MagicMock()
        portfolio.positions = {}

        def mock_cached_data(symbol):
            if symbol == "BTC-USD":
                return df_btc
            elif symbol == "ETH-USD":
                return df_eth
            return None

        scanner.get_cached_price_data = MagicMock(side_effect=mock_cached_data)

        can_enter, reason = scanner.check_correlation(
            "ETH-USD", portfolio, additional_symbols=["BTC-USD"]
        )
        assert can_enter is False
        assert "correlation" in reason.lower() or "BTC-USD" in reason

    def test_uncorrelated_additional_symbol_allows_entry(self):
        """Uncorrelated cycle entry does not block new candidate."""
        df_a, df_b = _make_uncorrelated_pair(n_rows=60, seed=42)

        scanner = _make_mock_scanner()
        scanner.config.risk.correlation_threshold_stock = 0.70
        portfolio = MagicMock()
        portfolio.positions = {}

        def mock_cached_data(symbol):
            if symbol == "AAPL":
                return df_a
            elif symbol == "BA.L":
                return df_b
            return None

        scanner.get_cached_price_data = MagicMock(side_effect=mock_cached_data)

        can_enter, reason = scanner.check_correlation(
            "BA.L", portfolio, additional_symbols=["AAPL"]
        )
        assert can_enter is True

    def test_additional_symbols_combined_with_positions(self):
        """Both existing positions AND cycle entries are checked."""
        df_a, df_b = _make_correlated_pair(n_rows=60, correlation=0.95)
        df_c, _ = _make_uncorrelated_pair(n_rows=60, seed=77)

        scanner = _make_mock_scanner()
        scanner.config.risk.correlation_threshold_stock = 0.70
        portfolio = MagicMock()
        portfolio.positions = {"MSFT": MagicMock()}

        def mock_cached_data(symbol):
            if symbol == "AAPL":
                return df_a
            elif symbol == "GOOGL":
                return df_b  # Correlated with AAPL
            elif symbol == "MSFT":
                return df_c  # Uncorrelated
            return None

        scanner.get_cached_price_data = MagicMock(side_effect=mock_cached_data)

        can_enter, reason = scanner.check_correlation(
            "GOOGL", portfolio, additional_symbols=["AAPL"]
        )
        assert can_enter is False

    def test_additional_symbols_no_data_allows_entry(self):
        """If price data unavailable for cycle entry, allow (fail-open)."""
        scanner = _make_mock_scanner()
        portfolio = MagicMock()
        portfolio.positions = {}

        scanner.get_cached_price_data = MagicMock(return_value=None)

        can_enter, reason = scanner.check_correlation(
            "AAPL", portfolio, additional_symbols=["MSFT"]
        )
        assert can_enter is True

    def test_multiple_additional_symbols(self):
        """Multiple cycle entries are all checked."""
        df_a, df_b = _make_correlated_pair(n_rows=60, correlation=0.95, seed=42)

        scanner = _make_mock_scanner()
        scanner.config.risk.correlation_threshold_stock = 0.70
        portfolio = MagicMock()
        portfolio.positions = {}

        def mock_cached_data(symbol):
            if symbol == "AAPL":
                return df_a
            elif symbol == "MSFT":
                return df_b
            elif symbol == "GOOGL":
                return df_b  # Also correlated
            return None

        scanner.get_cached_price_data = MagicMock(side_effect=mock_cached_data)

        can_enter, reason = scanner.check_correlation(
            "AAPL", portfolio, additional_symbols=["MSFT", "GOOGL"]
        )
        assert can_enter is False

    def test_crypto_uses_crypto_threshold(self):
        """Crypto symbols use the higher crypto_correlation_threshold.

        With corr~0.80 and crypto threshold=0.90, entry should be allowed.
        With stock threshold=0.50, the same pair would be blocked for stocks.
        """
        # Use sin/cos-shifted approach for moderate, controlled correlation
        np.random.seed(42)
        n = 60
        t = np.linspace(0, 6 * np.pi, n)
        base = 10 * np.sin(t)
        noise_a = np.random.randn(n) * 2.0
        noise_b = np.random.randn(n) * 2.0
        closes_a = 100.0 + base + noise_a
        closes_b = 50.0 + 0.8 * base + 0.6 * 10 * np.cos(t) + noise_b

        actual_corr = np.corrcoef(closes_a, closes_b)[0, 1]

        ref_time = datetime(2026, 1, 15, 10, 30, 0)
        dates = pd.date_range(end=ref_time, periods=n, freq="h")
        df_a = pd.DataFrame(
            {
                "close": closes_a,
                "open": closes_a,
                "high": closes_a + 1,
                "low": closes_a - 1,
                "volume": [1e6] * n,
            },
            index=dates,
        )
        df_b = pd.DataFrame(
            {
                "close": closes_b,
                "open": closes_b,
                "high": closes_b + 1,
                "low": closes_b - 1,
                "volume": [1e6] * n,
            },
            index=dates,
        )

        scanner = _make_mock_scanner()
        # Set thresholds so stock would block but crypto would allow
        scanner.config.risk.correlation_threshold_stock = 0.50
        scanner.config.crypto.correlation_threshold = 0.95
        portfolio = MagicMock()
        portfolio.positions = {}

        def mock_cached_data(symbol):
            if symbol == "BTC-USD":
                return df_a
            elif symbol == "ETH-USD":
                return df_b
            return None

        scanner.get_cached_price_data = MagicMock(side_effect=mock_cached_data)

        can_enter, reason = scanner.check_correlation(
            "ETH-USD", portfolio, additional_symbols=["BTC-USD"]
        )
        # Crypto uses 0.95 threshold; actual corr should be below 0.95
        assert can_enter is True, (
            f"Expected entry allowed: actual_corr={actual_corr:.3f}, "
            f"crypto_threshold=0.95"
        )


# =============================================================================
# EntryPipeline.check_base_entry_criteria with cycle_entries
# =============================================================================


class TestEntryPipelineCycleEntries:
    """Tests that cycle_entries flows through to correlation check."""

    @patch("src.config.get_config")
    @patch("src.paper_trading.entry_pipeline.calculate_commission", return_value=1.0)
    def test_cycle_entries_passed_to_correlation(
        self, mock_commission, mock_get_config
    ):
        """check_base_entry_criteria passes cycle_entries to scanner.check_correlation."""
        from src.paper_trading.entry_pipeline import EntryPipeline

        mock_cfg = MagicMock()
        mock_cfg.market_hours.eod_close_minutes = 15
        mock_get_config.return_value = mock_cfg

        scanner = MagicMock()
        scanner.check_correlation.return_value = (True, "OK")

        config = MagicMock()
        config.leveraged_etfs = []

        pipeline = EntryPipeline(
            config=config,
            scanner=scanner,
            calendar=MagicMock(),
            sector_regime=MagicMock(),
            circuit_breaker=MagicMock(),
            state_manager=MagicMock(),
            get_vix_adjustment=MagicMock(return_value=1.0),
            get_transition_state=MagicMock(return_value=None),
            current_vix_getter=MagicMock(return_value=15.0),
            current_regime_getter=lambda: "SIDEWAYS",
        )

        pipeline._check_circuit_breakers = MagicMock(return_value=(True, "OK"))
        pipeline._check_cooling_period = MagicMock(return_value=(True, "OK"))
        pipeline._check_daily_loss_limit = MagicMock(return_value=(True, "OK"))
        pipeline._check_emergency_halt = MagicMock(return_value=(True, "OK"))

        signal = {"symbol": "BTC-USD", "entry_price": 50000}
        portfolio = MagicMock()
        portfolio.recently_closed = {}
        portfolio.cash = 100000  # Plenty of cash

        cycle_entries = ["ETH-USD", "SOL-USD"]
        pipeline.check_base_entry_criteria(
            signal, portfolio, cycle_entries=cycle_entries
        )

        scanner.check_correlation.assert_called_once_with(
            "BTC-USD", portfolio, additional_symbols=cycle_entries
        )

    @patch("src.config.get_config")
    @patch("src.paper_trading.entry_pipeline.calculate_commission", return_value=1.0)
    def test_cycle_entries_none_by_default(self, mock_commission, mock_get_config):
        """Without cycle_entries, additional_symbols is None."""
        from src.paper_trading.entry_pipeline import EntryPipeline

        mock_cfg = MagicMock()
        mock_cfg.market_hours.eod_close_minutes = 15
        mock_get_config.return_value = mock_cfg

        scanner = MagicMock()
        scanner.check_correlation.return_value = (True, "OK")

        config = MagicMock()
        config.leveraged_etfs = []

        pipeline = EntryPipeline(
            config=config,
            scanner=scanner,
            calendar=MagicMock(),
            sector_regime=MagicMock(),
            circuit_breaker=MagicMock(),
            state_manager=MagicMock(),
            get_vix_adjustment=MagicMock(return_value=1.0),
            get_transition_state=MagicMock(return_value=None),
            current_vix_getter=MagicMock(return_value=15.0),
            current_regime_getter=lambda: "SIDEWAYS",
        )

        pipeline._check_circuit_breakers = MagicMock(return_value=(True, "OK"))
        pipeline._check_cooling_period = MagicMock(return_value=(True, "OK"))
        pipeline._check_daily_loss_limit = MagicMock(return_value=(True, "OK"))
        pipeline._check_emergency_halt = MagicMock(return_value=(True, "OK"))
        pipeline.calendar.should_close_for_eod = MagicMock(return_value=(False, ""))

        signal = {"symbol": "AAPL", "entry_price": 150}
        portfolio = MagicMock()
        portfolio.recently_closed = {}
        portfolio.cash = 100000

        pipeline.check_base_entry_criteria(signal, portfolio)

        scanner.check_correlation.assert_called_once_with(
            "AAPL", portfolio, additional_symbols=None
        )

    @patch("src.config.get_config")
    @patch("src.paper_trading.entry_pipeline.calculate_commission", return_value=1.0)
    def test_can_enter_conservative_forwards_cycle_entries(
        self, mock_commission, mock_get_config
    ):
        """can_enter_conservative forwards cycle_entries to check_base_entry_criteria."""
        from src.paper_trading.entry_pipeline import EntryPipeline

        mock_cfg = MagicMock()
        mock_cfg.market_hours.eod_close_minutes = 15
        mock_get_config.return_value = mock_cfg

        scanner = MagicMock()
        scanner.check_correlation.return_value = (True, "OK")

        config = MagicMock()
        config.leveraged_etfs = []

        pipeline = EntryPipeline(
            config=config,
            scanner=scanner,
            calendar=MagicMock(),
            sector_regime=MagicMock(),
            circuit_breaker=MagicMock(),
            state_manager=MagicMock(),
            get_vix_adjustment=MagicMock(return_value=1.0),
            get_transition_state=MagicMock(return_value=None),
            current_vix_getter=MagicMock(return_value=15.0),
            current_regime_getter=lambda: "SIDEWAYS",
        )

        # Mock check_base_entry_criteria to verify it receives cycle_entries
        pipeline.check_base_entry_criteria = MagicMock(return_value=(False, "test"))

        signal = {
            "symbol": "AAPL",
            "score": 50,
            "entry_quality": "EXCELLENT",
            "entry_price": 150,
            "direction": "LONG",
        }
        portfolio = MagicMock()
        portfolio.recently_closed = {}
        portfolio.positions = {}
        portfolio.cash = 100000

        pipeline.can_enter_conservative(
            signal=signal,
            portfolio=portfolio,
            cycle_entries=["MSFT"],
        )

        # Verify cycle_entries was forwarded to check_base_entry_criteria
        pipeline.check_base_entry_criteria.assert_called_once()
        call_args = pipeline.check_base_entry_criteria.call_args
        # cycle_entries is the 3rd positional arg
        assert call_args[0][2] == ["MSFT"] or call_args[1].get("cycle_entries") == [
            "MSFT"
        ]
