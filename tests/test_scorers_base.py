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
