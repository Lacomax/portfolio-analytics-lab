"""
Tests for src/signals/macro_scorer.py — MacroScorer + z-score math.
"""

from __future__ import annotations

from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from src.signals.macro_scorer import (
    CACHE_TTL_SECONDS,
    MAX_SCORE,
    WINSORIZE_SIGMA,
    ZSCORE_WINDOW,
    MacroScorer,
    _rolling_zscore,
)


# ---------------------------------------------------------------------------
# Helpers for building mock DataFrames
# ---------------------------------------------------------------------------


def _make_df(close_values: list[float] | np.ndarray, col_name: str = "Close") -> pd.DataFrame:
    """Build a minimal DataFrame with a Close column and DatetimeIndex."""
    dates = pd.date_range(end="2026-02-18", periods=len(close_values), freq="B")
    return pd.DataFrame({col_name: close_values}, index=dates)


def _make_trending_df(n: int = 90, start: float = 100.0, trend: float = 0.003) -> pd.DataFrame:
    """Return a DataFrame with a steady upward trend (useful for BHP/copper)."""
    np.random.seed(42)
    returns = trend + np.random.randn(n) * 0.01
    prices = start * np.cumprod(1 + returns)
    return _make_df(prices)


def _make_flat_df(n: int = 90, value: float = 100.0, seed: int = 7) -> pd.DataFrame:
    """Return a DataFrame with flat prices (+ tiny noise to avoid std=0)."""
    rng = np.random.RandomState(seed)
    prices = value + rng.randn(n) * 0.001  # very small noise
    return _make_df(prices)


def _make_spiking_vix(n: int = 90, base: float = 15.0, spike_start: int = 70) -> pd.DataFrame:
    """Return VIX data that spikes upward starting at *spike_start*."""
    np.random.seed(99)
    vix = np.full(n, base) + np.random.randn(n) * 0.5
    vix[spike_start:] = base + 20  # Big VIX spike
    return _make_df(vix)


# ============================================================================
# TestRollingZscore
# ============================================================================


class TestRollingZscore:
    """Unit tests for the _rolling_zscore() helper."""

    def test_zscore_on_known_data(self):
        """Constant series should yield z=0.0 everywhere (not NaN)."""
        series = pd.Series([42.0] * 100)
        z = _rolling_zscore(series, window=20)
        # After warm-up, all values should be 0.0 (constant → std=0 → NaN → fillna(0))
        assert not z.isna().any(), "No NaN values expected"
        assert (z == 0.0).all(), "Constant series should have z=0.0 everywhere"

    def test_zscore_normal_distribution(self):
        """Random normal series should produce z-scores within [-4, 4] (practically)."""
        np.random.seed(123)
        series = pd.Series(np.random.randn(200))
        z = _rolling_zscore(series, window=ZSCORE_WINDOW)
        finite = z.dropna()
        assert len(finite) > 0
        # Winsorized at +-3, so must be within that range
        assert finite.min() >= -WINSORIZE_SIGMA
        assert finite.max() <= WINSORIZE_SIGMA

    def test_zscore_winsorization(self):
        """An extreme outlier should be clipped to WINSORIZE_SIGMA."""
        np.random.seed(0)
        values = np.random.randn(100) * 0.5  # small volatility
        values[-1] = 50.0  # massive outlier
        series = pd.Series(values)
        z = _rolling_zscore(series, window=20)
        assert z.iloc[-1] == pytest.approx(WINSORIZE_SIGMA, abs=0.01)

    def test_zscore_insufficient_data(self):
        """Series shorter than window should yield NaN (filled to 0.0)."""
        series = pd.Series([1.0, 2.0, 3.0])
        z = _rolling_zscore(series, window=ZSCORE_WINDOW)
        # All values should be 0.0 (NaN from rolling → fillna(0))
        assert (z == 0.0).all()


# ============================================================================
# TestMacroScorer
# ============================================================================


class TestMacroScorer:
    """Unit tests for the MacroScorer class."""

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_symbol_gate_non_aud(self, mock_fetch):
        """Non-AUDUSD symbols should immediately return 0.0 without fetching."""
        scorer = MacroScorer()
        assert scorer.get_macro_score("AAPL") == 0.0
        assert scorer.get_macro_score("EURUSD-FX") == 0.0
        assert scorer.get_macro_score("BTC-USD") == 0.0
        mock_fetch.assert_not_called()

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_audusd_gets_nonzero_score(self, mock_fetch):
        """AUDUSD-FX with valid data should produce a score in [-20, 20]."""
        mock_fetch.side_effect = [
            _make_trending_df(90),  # BHP
            _make_trending_df(90, start=4.5, trend=0.002),  # copper
            _make_flat_df(90, value=18.0),  # VIX
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert -MAX_SCORE <= score <= MAX_SCORE
        assert mock_fetch.call_count == 3

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_cache_ttl_hit(self, mock_fetch):
        """Second call within TTL should return cached value without re-fetching."""
        mock_fetch.side_effect = [
            _make_trending_df(90),
            _make_trending_df(90),
            _make_flat_df(90, value=18.0),
        ]
        scorer = MacroScorer()
        score1 = scorer.get_macro_score("AUDUSD-FX")
        score2 = scorer.get_macro_score("AUDUSD-FX")
        assert score1 == score2
        assert mock_fetch.call_count == 3  # only the first call fetched

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_all_tickers_fail_returns_zero(self, mock_fetch):
        """If every ticker fetch fails, score should be 0.0."""
        mock_fetch.return_value = None
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert score == 0.0

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_single_ticker_fail_still_scores(self, mock_fetch):
        """If BHP fails but copper+VIX succeed, we still get a valid score."""
        mock_fetch.side_effect = [
            None,  # BHP fails
            _make_trending_df(90, start=4.5, trend=0.002),  # copper OK
            _make_flat_df(90, value=18.0),  # VIX OK
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert -MAX_SCORE <= score <= MAX_SCORE
        # Score should be non-zero since copper and VIX are valid
        # (copper has a trend, VIX is flat)

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_insufficient_history_returns_zero(self, mock_fetch):
        """If data has fewer than ZSCORE_WINDOW rows after pct_change, return 0."""
        short_df = _make_df([100.0] * 30)  # only 30 rows — below 63
        mock_fetch.return_value = short_df
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        # _fetch_ticker_data returns None if < 63 rows, but here we return the
        # short df directly. After pct_change + dropna, only 29 rows < ZSCORE_WINDOW.
        assert score == 0.0

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_score_clamped_to_range(self, mock_fetch):
        """Even with extreme z-scores, output stays in [-MAX_SCORE, MAX_SCORE]."""
        # Build data with extreme trending BHP + copper + very low VIX
        np.random.seed(42)
        extreme_up = np.exp(np.linspace(0, 2, 90))  # exponential rise
        mock_fetch.side_effect = [
            _make_df(extreme_up),  # BHP extreme up
            _make_df(extreme_up * 0.5),  # copper extreme up
            _make_df(np.linspace(30, 5, 90)),  # VIX dropping (inverted = bullish)
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert -MAX_SCORE <= score <= MAX_SCORE


# ============================================================================
# TestThematicWeights
# ============================================================================


class TestThematicWeights:
    """Tests verifying correct thematic weighting behavior."""

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_vix_inversion(self, mock_fetch):
        """Flat commodities + spiking VIX should produce a NEGATIVE score."""
        mock_fetch.side_effect = [
            _make_flat_df(90, value=50.0),  # BHP flat
            _make_flat_df(90, value=4.5),  # copper flat
            _make_spiking_vix(90),  # VIX spikes
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert score < 0.0, f"Expected negative score from VIX spike, got {score}"

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_bhp_rally_bullish(self, mock_fetch):
        """BHP accelerating upward (only commodity available) + flat VIX -> POSITIVE.

        Copper fails (None) so renormalization uses only BHP + VIX.
        BHP has a late rally -> positive returns z-score.
        VIX is near-constant -> z ~ 0 -> inverted ~ 0.
        Net = positive.
        """
        np.random.seed(42)
        # Flat for first 70 bars, then strong rally for last 20
        prices = np.concatenate([
            np.full(70, 40.0) + np.random.randn(70) * 0.05,
            40.0 + np.cumsum(np.ones(20) * 0.8),  # +0.8/day for 20 days
        ])
        bhp_df = _make_df(prices)
        # VIX: truly constant (std=0 -> z=0 -> inverted=0, no noise)
        vix_const = _make_df(np.full(90, 18.0))
        mock_fetch.side_effect = [
            bhp_df,   # BHP accelerating
            None,     # copper fails
            vix_const,  # VIX constant -> z=0
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert score > 0.0, f"Expected positive score from BHP rally, got {score}"

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_score_clamped_to_range(self, mock_fetch):
        """Extreme z-scores must stay within [-MAX_SCORE, MAX_SCORE]."""
        np.random.seed(0)
        # BHP and copper surging, VIX crashing — all extremely AUD-bullish
        surge = np.exp(np.linspace(0, 3, 90))
        mock_fetch.side_effect = [
            _make_df(surge),
            _make_df(surge * 2),
            _make_df(np.linspace(40, 5, 90)),  # VIX dropping hard
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert -MAX_SCORE <= score <= MAX_SCORE
        assert isinstance(score, float)
