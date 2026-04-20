"""
Tests for src/signals/scorers/base.py (Task #7 foundation).

Covers the BaseScorer protocol + ScorerResult contract.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.signals.scorers import BaseScorer, ScorerResult


class TestScorerResult:
    def test_constructs_with_valid_score(self) -> None:
        r = ScorerResult(score=50.0)
        assert r.score == 50.0
        assert r.details == {}

    def test_accepts_details_dict(self) -> None:
        r = ScorerResult(score=-25.0, details={"ema": "bullish", "adx": 30})
        assert r.details == {"ema": "bullish", "adx": 30}

    def test_frozen(self) -> None:
        r = ScorerResult(score=10.0)
        with pytest.raises(AttributeError):
            r.score = 20.0  # type: ignore[misc]

    @pytest.mark.parametrize("s", [-100.0, 0.0, 100.0])
    def test_accepts_boundary_scores(self, s: float) -> None:
        ScorerResult(score=s)  # must not raise

    @pytest.mark.parametrize("s", [-100.01, 100.01, 500.0, -200.0])
    def test_rejects_out_of_range_scores(self, s: float) -> None:
        with pytest.raises(ValueError, match="must be in"):
            ScorerResult(score=s)


class TestBaseScorerProtocol:
    def test_runtime_check_accepts_conforming_class(self) -> None:
        class _Good:
            def score(self, df: pd.DataFrame) -> ScorerResult:
                return ScorerResult(score=0.0)

        assert isinstance(_Good(), BaseScorer)

    def test_runtime_check_rejects_missing_score_method(self) -> None:
        class _Bad:
            def different_method(self, df: pd.DataFrame) -> ScorerResult:
                return ScorerResult(score=0.0)

        assert not isinstance(_Bad(), BaseScorer)

    def test_score_method_is_callable_on_conformant(self) -> None:
        class _Impl:
            def score(self, df: pd.DataFrame) -> ScorerResult:
                return ScorerResult(score=42.0, details={"from": "test"})

        scorer: BaseScorer = _Impl()
        r = scorer.score(pd.DataFrame())
        assert r.score == 42.0
        assert r.details == {"from": "test"}


class TestTrendScorerEquivalence:
    """TrendScorer output must match UnifiedSignalScorer.score_trend exactly.

    This is the regression canary for the Task #7 step 2 extraction:
    if the TrendScorer module drifts from the legacy score_trend method,
    this test surfaces it on CI. Once all scorers are extracted and the
    legacy methods become thin wrappers, this test can be retired.
    """

    def _sample_df(self) -> pd.DataFrame:
        """A plausible DataFrame with all indicators TrendScorer reads."""
        # One-row DF is enough; TrendScorer only reads df.iloc[-1].
        return pd.DataFrame(
            [
                {
                    "close": 105.0,
                    "ema_fast": 104.0,
                    "ema_slow": 103.0,
                    "ema_trend": 100.0,
                    "kama": 102.0,
                    "kama_slope": 0.5,
                    "adx": 30.0,
                    "plus_di": 25.0,
                    "minus_di": 15.0,
                }
            ]
        )

    def test_trend_scorer_matches_unified_score_trend(self) -> None:
        from src.signals.scorers import TrendScorer
        from src.signals.unified_scorer import UnifiedSignalScorer

        df = self._sample_df()
        unified_score, unified_details = UnifiedSignalScorer().score_trend(df)
        result = TrendScorer().score(df)
        assert result.score == unified_score
        assert result.details == unified_details

    def test_trend_scorer_returns_in_range(self) -> None:
        from src.signals.scorers import TrendScorer

        result = TrendScorer().score(self._sample_df())
        assert -100.0 <= result.score <= 100.0

    def test_trend_scorer_details_has_expected_keys(self) -> None:
        from src.signals.scorers import TrendScorer

        result = TrendScorer().score(self._sample_df())
        for key in (
            "ema_alignment",
            "kama",
            "kama_slope",
            "kama_position_pct",
            "adx",
            "di_diff",
            "ema_distance_pct",
        ):
            assert key in result.details


class TestMomentumScorerEquivalence:
    """MomentumScorer output must match UnifiedSignalScorer.score_momentum."""

    def _sample_df(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "rsi": 65.0,
                    "macd_hist": 0.5,
                    "atr": 1.5,
                    "roc_5": 1.2,
                    "roc_10": 2.1,
                    "roc_20": 3.5,
                }
            ]
        )

    def test_momentum_scorer_matches_unified(self) -> None:
        from src.signals.scorers import MomentumScorer
        from src.signals.unified_scorer import UnifiedSignalScorer

        df = self._sample_df()
        unified_score, unified_details = UnifiedSignalScorer().score_momentum(df)
        result = MomentumScorer().score(df)
        assert result.score == unified_score
        assert result.details == unified_details

    def test_momentum_scorer_returns_in_range(self) -> None:
        from src.signals.scorers import MomentumScorer

        result = MomentumScorer().score(self._sample_df())
        assert -100.0 <= result.score <= 100.0
