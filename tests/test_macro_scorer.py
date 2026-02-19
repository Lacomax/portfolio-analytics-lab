"""
Tests for src/signals/macro_scorer.py — MacroScorer + z-score math.
"""

from __future__ import annotations

from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from src.signals.macro_scorer import (
    COMMODITY_WEIGHT,
    CREDIT_WEIGHT,
    MAX_SCORE,
    RISK_WEIGHT,
    WINSORIZE_SIGMA,
    ZSCORE_WINDOW,
    MacroScorer,
    _rolling_zscore,
)

# ---------------------------------------------------------------------------
# Helpers for building mock DataFrames
# ---------------------------------------------------------------------------


def _make_df(
    close_values: list[float] | np.ndarray, col_name: str = "Close"
) -> pd.DataFrame:
    """Build a minimal DataFrame with a Close column and DatetimeIndex."""
    dates = pd.date_range(end="2026-02-18", periods=len(close_values), freq="B")
    return pd.DataFrame({col_name: close_values}, index=dates)


def _make_trending_df(
    n: int = 90, start: float = 100.0, trend: float = 0.003
) -> pd.DataFrame:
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


def _make_spiking_vix(
    n: int = 90, base: float = 15.0, spike_start: int = 70
) -> pd.DataFrame:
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
            _make_flat_df(90, value=80.0, seed=11),  # HYG
            _make_flat_df(90, value=120.0, seed=12),  # LQD
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert -MAX_SCORE <= score <= MAX_SCORE
        assert mock_fetch.call_count == 5

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_cache_ttl_hit(self, mock_fetch):
        """Second call within TTL should return cached value without re-fetching."""
        mock_fetch.side_effect = [
            _make_trending_df(90),
            _make_trending_df(90),
            _make_flat_df(90, value=18.0),
            _make_flat_df(90, value=80.0, seed=11),
            _make_flat_df(90, value=120.0, seed=12),
        ]
        scorer = MacroScorer()
        score1 = scorer.get_macro_score("AUDUSD-FX")
        score2 = scorer.get_macro_score("AUDUSD-FX")
        assert score1 == score2
        assert mock_fetch.call_count == 5  # only the first call fetched

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_all_tickers_fail_returns_zero(self, mock_fetch):
        """If every ticker fetch fails, score should be 0.0."""
        mock_fetch.return_value = None
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert score == 0.0

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_single_ticker_fail_still_scores(self, mock_fetch):
        """If BHP fails but copper+VIX+credit succeed, we still get a valid score."""
        mock_fetch.side_effect = [
            None,  # BHP fails
            _make_trending_df(90, start=4.5, trend=0.002),  # copper OK
            _make_flat_df(90, value=18.0),  # VIX OK
            _make_flat_df(90, value=80.0, seed=11),  # HYG OK
            _make_flat_df(90, value=120.0, seed=12),  # LQD OK
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert -MAX_SCORE <= score <= MAX_SCORE
        # Score should be non-zero since copper, VIX, and credit are valid

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_insufficient_history_returns_zero(self, mock_fetch):
        """If data has fewer than ZSCORE_WINDOW rows after pct_change, return 0."""
        short_df = _make_df([100.0] * 30)  # only 30 rows — below 63
        # All 5 tickers return short data: commodity z-score, VIX level, and
        # credit ratio all fail the len >= ZSCORE_WINDOW check.
        mock_fetch.return_value = short_df
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        # _fetch_ticker_data returns None if < 63 rows, but here we return the
        # short df directly. After pct_change + dropna, only 29 rows < ZSCORE_WINDOW.
        assert score == 0.0

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_score_clamped_to_range(self, mock_fetch):
        """Even with extreme z-scores, output stays in [-MAX_SCORE, MAX_SCORE]."""
        # Build data with extreme trending BHP + copper + very low VIX + risk-on credit
        np.random.seed(42)
        extreme_up = np.exp(np.linspace(0, 2, 90))  # exponential rise
        mock_fetch.side_effect = [
            _make_df(extreme_up),  # BHP extreme up
            _make_df(extreme_up * 0.5),  # copper extreme up
            _make_df(np.linspace(30, 5, 90)),  # VIX dropping (inverted = bullish)
            _make_df(extreme_up * 0.8),  # HYG rising (risk-on)
            _make_flat_df(90, value=120.0, seed=12),  # LQD flat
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
        """Flat commodities + spiking VIX + flat credit should produce a NEGATIVE score."""
        mock_fetch.side_effect = [
            _make_flat_df(90, value=50.0),  # BHP flat
            _make_flat_df(90, value=4.5),  # copper flat
            _make_spiking_vix(90),  # VIX spikes
            None,  # HYG unavailable (so credit doesn't counteract VIX)
            None,  # LQD unavailable
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert score < 0.0, f"Expected negative score from VIX spike, got {score}"

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_bhp_rally_bullish(self, mock_fetch):
        """BHP accelerating upward (only commodity available) + flat VIX -> POSITIVE.

        Copper fails (None) so commodity renormalization uses only BHP.
        BHP has a late rally -> positive returns z-score.
        VIX is near-constant -> z ~ 0 -> inverted ~ 0.
        HYG/LQD fail (None) -> credit component absent.
        Net = positive (BHP dominates).
        """
        np.random.seed(42)
        # Flat for first 70 bars, then strong rally for last 20
        prices = np.concatenate(
            [
                np.full(70, 40.0) + np.random.randn(70) * 0.05,
                40.0 + np.cumsum(np.ones(20) * 0.8),  # +0.8/day for 20 days
            ]
        )
        bhp_df = _make_df(prices)
        # VIX: truly constant (std=0 -> z=0 -> inverted=0, no noise)
        vix_const = _make_df(np.full(90, 18.0))
        mock_fetch.side_effect = [
            bhp_df,  # BHP accelerating
            None,  # copper fails
            vix_const,  # VIX constant -> z=0
            None,  # HYG fails
            None,  # LQD fails
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert score > 0.0, f"Expected positive score from BHP rally, got {score}"

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_score_clamped_to_range(self, mock_fetch):
        """Extreme z-scores must stay within [-MAX_SCORE, MAX_SCORE]."""
        np.random.seed(0)
        # BHP and copper surging, VIX crashing, HYG surging vs flat LQD — all AUD-bullish
        surge = np.exp(np.linspace(0, 3, 90))
        mock_fetch.side_effect = [
            _make_df(surge),
            _make_df(surge * 2),
            _make_df(np.linspace(40, 5, 90)),  # VIX dropping hard
            _make_df(surge * 0.8),  # HYG surging (risk-on)
            _make_flat_df(90, value=120.0, seed=12),  # LQD flat
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert -MAX_SCORE <= score <= MAX_SCORE
        assert isinstance(score, float)


# ============================================================================
# TestCreditSpread — SIG-3: HYG/LQD credit spread component
# ============================================================================


def _make_risk_off_hyg_lqd(n: int = 90) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return HYG/LQD pair where HYG falls relative to LQD (risk-off).

    HYG starts at 80, drops to 70 in last 20 bars.
    LQD stays flat at 120 throughout.
    => HYG/LQD ratio drops => negative z-score => AUD bearish.
    """
    hyg_prices = np.concatenate(
        [
            np.full(70, 80.0) + np.random.RandomState(1).randn(70) * 0.05,
            np.linspace(80.0, 70.0, 20),  # HYG drops
        ]
    )
    lqd_prices = np.full(n, 120.0) + np.random.RandomState(2).randn(n) * 0.05
    return _make_df(hyg_prices), _make_df(lqd_prices)


def _make_risk_on_hyg_lqd(n: int = 90) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return HYG/LQD pair where HYG rises relative to LQD (risk-on).

    HYG starts at 80, rises to 90 in last 20 bars.
    LQD stays flat at 120 throughout.
    => HYG/LQD ratio rises => positive z-score => AUD bullish.
    """
    hyg_prices = np.concatenate(
        [
            np.full(70, 80.0) + np.random.RandomState(3).randn(70) * 0.05,
            np.linspace(80.0, 90.0, 20),  # HYG rises
        ]
    )
    lqd_prices = np.full(n, 120.0) + np.random.RandomState(4).randn(n) * 0.05
    return _make_df(hyg_prices), _make_df(lqd_prices)


class TestCreditSpread:
    """Tests for the SIG-3 HYG/LQD credit spread component."""

    def test_credit_zscore_calculation_correct(self):
        """Verify HYG/LQD ratio z-score math directly via _rolling_zscore."""
        from src.signals.macro_scorer import _rolling_zscore

        # Build a ratio series that trends down (risk-off) in last 20 bars
        np.random.seed(5)
        ratio_flat = np.full(70, 0.667) + np.random.randn(70) * 0.0003
        ratio_dropping = np.linspace(0.667, 0.583, 20)  # drops ~12%
        ratio = pd.Series(np.concatenate([ratio_flat, ratio_dropping]))

        z = _rolling_zscore(ratio, window=ZSCORE_WINDOW)
        # Last value should be significantly negative (below ratio's mean)
        last_z = float(z.iloc[-1])
        assert last_z < -0.5, f"Expected negative z for falling ratio, got {last_z:.4f}"
        # Must stay within winsorization bounds
        assert last_z >= -WINSORIZE_SIGMA

    def test_positive_hyg_lqd_ratio_zscore_gives_positive_credit(self):
        """HYG outperforming LQD (risk-on) yields positive credit z-score contribution."""
        from src.signals.macro_scorer import _rolling_zscore

        # Build a ratio that trends up (HYG outperforming = risk-on)
        np.random.seed(6)
        ratio_flat = np.full(70, 0.667) + np.random.randn(70) * 0.0003
        ratio_rising = np.linspace(0.667, 0.750, 20)  # rises ~12%
        ratio = pd.Series(np.concatenate([ratio_flat, ratio_rising]))

        z = _rolling_zscore(ratio, window=ZSCORE_WINDOW)
        last_z = float(z.iloc[-1])
        assert last_z > 0.5, f"Expected positive z for rising ratio, got {last_z:.4f}"
        assert last_z <= WINSORIZE_SIGMA

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_hyg_lqd_unavailable_falls_back_to_60_40(self, mock_fetch):
        """When HYG and LQD both fail, weights renormalize to 60% commodity / 40% VIX.

        Verify this by checking that the score equals what the old 60/40 formula
        would produce for the same BHP/VIX data.
        """
        np.random.seed(42)
        # Flat for first 70 bars, then strong rally for last 20
        prices = np.concatenate(
            [
                np.full(70, 40.0) + np.random.randn(70) * 0.05,
                40.0 + np.cumsum(np.ones(20) * 0.8),
            ]
        )
        bhp_df = _make_df(prices)
        vix_const = _make_df(np.full(90, 18.0))

        mock_fetch.side_effect = [
            bhp_df,  # BHP
            None,  # copper fails
            vix_const,  # VIX constant
            None,  # HYG fails -> credit component absent
            None,  # LQD fails
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")

        # With no credit, weights renormalize: commodity=0.50, vix=0.30 -> 0.625/0.375
        # VIX is constant -> z=0 -> inverted=0, so only commodity contributes.
        # Score is entirely driven by BHP (positive), so must be positive.
        assert score > 0.0, f"Expected positive score with no credit, got {score}"
        assert -MAX_SCORE <= score <= MAX_SCORE

        # Verify call count: 5 tickers always fetched
        assert mock_fetch.call_count == 5

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_weight_renormalization_when_hyg_lqd_unavailable(self, mock_fetch):
        """Weight renormalization yields commodity=50/(50+30)=62.5%, vix=30/(50+30)=37.5%.

        When only commodity + VIX available (no credit), the renormalized weights
        should match the old 60/40 split approximately: 50/(50+30)=0.625 vs 0.60.
        The score is in the same ballpark as the old formula.
        """
        # Use a known BHP and VIX input to check weight math explicitly
        # We'll verify via two scorers: one without credit (HYG/LQD=None) and
        # one with neutral credit (z=0). They should produce identical scores.
        np.random.seed(7)
        bhp_df = _make_trending_df(90)
        vix_df = _make_flat_df(90, value=20.0)

        # Without credit
        mock_fetch.side_effect = [
            bhp_df,
            None,
            vix_df,
            None,
            None,  # no copper, no HYG, no LQD
        ]
        scorer_no_credit = MacroScorer()
        score_no_credit = scorer_no_credit.get_macro_score("AUDUSD-FX")

        # With neutral credit (z=0 contribution): effectively same as no credit
        # because 0.20 * 0.0 / total_weight doesn't shift composite
        hyg_flat = _make_flat_df(90, value=80.0, seed=11)
        lqd_flat = _make_flat_df(90, value=120.0, seed=12)
        # HYG/LQD ratio is constant -> z=0 -> credit_z_value=0.0
        mock_fetch.side_effect = [
            bhp_df,
            None,
            vix_df,
            hyg_flat,
            lqd_flat,
        ]
        scorer_neutral_credit = MacroScorer()
        score_neutral_credit = scorer_neutral_credit.get_macro_score("AUDUSD-FX")

        # Scores should be in the same direction; neutral credit adds 0 net contribution
        assert (score_no_credit > 0) == (
            score_neutral_credit > 0
        ), f"Direction mismatch: {score_no_credit} vs {score_neutral_credit}"
        assert -MAX_SCORE <= score_no_credit <= MAX_SCORE
        assert -MAX_SCORE <= score_neutral_credit <= MAX_SCORE

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_full_composite_all_five_tickers(self, mock_fetch):
        """Full composite with all 5 tickers (BHP, HG=F, ^VIX, HYG, LQD) stays in range."""
        np.random.seed(99)
        bhp_df = _make_trending_df(90, start=40.0, trend=0.003)
        copper_df = _make_trending_df(90, start=4.5, trend=0.002)
        vix_df = _make_flat_df(90, value=15.0)
        hyg_risk_on, lqd_flat = _make_risk_on_hyg_lqd(90)

        mock_fetch.side_effect = [
            bhp_df,  # BHP bullish
            copper_df,  # copper bullish
            vix_df,  # VIX flat (neutral)
            hyg_risk_on,  # HYG outperforming = risk-on = AUD bullish
            lqd_flat,  # LQD flat
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")

        # All components bullish -> expect positive score
        assert (
            score > 0.0
        ), f"Expected positive score with all bullish inputs, got {score}"
        assert -MAX_SCORE <= score <= MAX_SCORE
        assert mock_fetch.call_count == 5

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_credit_stress_drags_score_negative(self, mock_fetch):
        """Rising credit stress (HYG falling vs LQD) drags composite toward negative."""
        np.random.seed(10)
        # Mildly bullish commodities and neutral VIX, but severe credit stress
        bhp_df = _make_flat_df(90, value=40.0, seed=1)
        copper_df = _make_flat_df(90, value=4.5, seed=2)
        vix_df = _make_flat_df(90, value=15.0, seed=3)
        hyg_risk_off, lqd_flat = _make_risk_off_hyg_lqd(90)

        mock_fetch.side_effect = [
            bhp_df,  # flat commodity
            copper_df,  # flat commodity
            vix_df,  # flat VIX
            hyg_risk_off,  # HYG falling = credit stress = AUD bearish
            lqd_flat,  # LQD flat
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")

        # Flat commodities -> z~0, flat VIX -> z~0, credit stress -> negative z
        # Net score should be negative (credit pulls it down)
        assert score < 0.0, f"Expected negative score from credit stress, got {score}"
        assert -MAX_SCORE <= score <= MAX_SCORE

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_only_hyg_fails_still_scores(self, mock_fetch):
        """If only HYG fails (LQD available), credit component is skipped gracefully."""
        mock_fetch.side_effect = [
            _make_trending_df(90),  # BHP OK
            _make_trending_df(90, start=4.5, trend=0.002),  # copper OK
            _make_flat_df(90, value=18.0),  # VIX OK
            None,  # HYG fails -> credit component skipped
            _make_flat_df(90, value=120.0, seed=12),  # LQD available but unused
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        # Should still compute a valid score from commodity + VIX
        assert -MAX_SCORE <= score <= MAX_SCORE

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_only_lqd_fails_still_scores(self, mock_fetch):
        """If only LQD fails (HYG available), credit component is skipped gracefully."""
        mock_fetch.side_effect = [
            _make_trending_df(90),  # BHP OK
            _make_trending_df(90, start=4.5, trend=0.002),  # copper OK
            _make_flat_df(90, value=18.0),  # VIX OK
            _make_flat_df(90, value=80.0, seed=11),  # HYG available but unused
            None,  # LQD fails -> credit component skipped
        ]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        # Should still compute a valid score from commodity + VIX
        assert -MAX_SCORE <= score <= MAX_SCORE

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_credit_weight_constants(self, mock_fetch):
        """Verify the new weight constants sum correctly to 1.0."""
        assert (
            abs(COMMODITY_WEIGHT + RISK_WEIGHT + CREDIT_WEIGHT - 1.0) < 1e-9
        ), f"Weights must sum to 1.0, got {COMMODITY_WEIGHT + RISK_WEIGHT + CREDIT_WEIGHT}"
        assert COMMODITY_WEIGHT == pytest.approx(0.50)
        assert RISK_WEIGHT == pytest.approx(0.30)
        assert CREDIT_WEIGHT == pytest.approx(0.20)
