"""
TrendScorer — EMA alignment + KAMA position/slope + ADX + price-distance.

Task #7 step 2 (per docs/plans/2026-04-19-god-class-split.md). Extracted
verbatim from ``UnifiedSignalScorer.score_trend`` to its own module as a
:class:`BaseScorer` implementation.

The scoring logic is **bit-identical** to the previous implementation —
this commit moves code, does not change behavior. ``UnifiedSignalScorer.
score_trend`` remains as a thin back-compat wrapper delegating to
``TrendScorer().score(df)`` and reshaping the :class:`ScorerResult` into
the legacy ``(float, dict)`` tuple.

Score components (sum to [-100, +100] after final clip):

- **EMA alignment** (±30): price vs EMA fast/slow/trend stack.
- **KAMA position + slope** (±25): adaptive trend filter.
- **ADX strength** (±25): trend-strength-weighted directional bias.
- **Price distance from EMA trend** (±20): magnitude of excursion.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from .base import BaseScorer, ScorerResult

if TYPE_CHECKING:
    import pandas as pd


class TrendScorer(BaseScorer):
    """Trend-dimension scorer.

    Stateless — the score is computed entirely from the input DataFrame's
    last row. No config injection; thresholds are constants baked into
    the scorer (matching the pre-extraction behavior). Future revisions
    that parameterize thresholds will take a config on ``__init__``.
    """

    def score(self, df: pd.DataFrame) -> ScorerResult:
        """Score trend strength (-100 to +100).

        Bullish when:
        - Price above EMAs and KAMA
        - EMAs aligned (fast > slow > trend)
        - ADX high with +DI > -DI
        - KAMA slope positive (adaptive trend confirmation)

        Args:
            df: DataFrame with calculated indicators (from
                ``calculate_indicators`` in ``UnifiedSignalScorer``).

        Returns:
            :class:`ScorerResult` with score in [-100, +100] and a details
            dict containing ``ema_alignment``, ``kama``, ``kama_slope``,
            ``kama_position_pct``, ``adx``, ``di_diff``, ``ema_distance_pct``.
        """
        row = df.iloc[-1]
        details: dict[str, object] = {}

        score: float = 0

        # EMA alignment (30% of trend score)
        if row["close"] > row["ema_fast"] > row["ema_slow"] > row["ema_trend"]:
            ema_score = 30
            details["ema_alignment"] = "bullish_aligned"
        elif row["close"] < row["ema_fast"] < row["ema_slow"] < row["ema_trend"]:
            ema_score = -30
            details["ema_alignment"] = "bearish_aligned"
        elif row["close"] > row["ema_trend"]:
            ema_score = 12
            details["ema_alignment"] = "above_trend"
        elif row["close"] < row["ema_trend"]:
            ema_score = -12
            details["ema_alignment"] = "below_trend"
        else:
            ema_score = 0
            details["ema_alignment"] = "mixed"
        score += ema_score

        # KAMA position and slope (25% of trend score) — adaptive trend
        kama = row["kama"] if not np.isnan(row.get("kama", np.nan)) else row["ema_trend"]
        kama_slope = row["kama_slope"] if not np.isnan(row.get("kama_slope", np.nan)) else 0

        # Price position relative to KAMA (guard against zero/NaN)
        kama_position = (row["close"] - kama) / kama * 100 if kama > 0 and not np.isnan(kama) else 0

        # KAMA contribution: position (15 pts max) + slope (10 pts max)
        kama_pos_score = float(np.clip(kama_position * 5, -15, 15))
        kama_slope_score = float(np.clip(kama_slope * 5, -10, 10))
        score += kama_pos_score + kama_slope_score

        details["kama"] = round(kama, 4)
        details["kama_slope"] = round(kama_slope, 4)
        details["kama_position_pct"] = round(kama_position, 2)

        # ADX strength (25% of trend score)
        adx = row["adx"] if not np.isnan(row["adx"]) else 20
        plus_di_val = row["plus_di"]
        minus_di_val = row["minus_di"]
        di_diff = (
            plus_di_val - minus_di_val
            if not np.isnan(plus_di_val) and not np.isnan(minus_di_val)
            else 0
        )

        # ADX > 25 = strong trend (industry standard); normalize by /50
        if adx > 25:
            adx_score = 25 * np.sign(di_diff) * min(adx / 50, 1)
        else:
            adx_score = 8 * np.sign(di_diff) if adx > 15 else 0
        score += adx_score

        details["adx"] = round(adx, 1)
        details["di_diff"] = round(di_diff, 1)

        # Price distance from EMA trend (20% of trend score)
        ema_trend_val = row["ema_trend"]
        if abs(ema_trend_val) < 1e-9 or np.isnan(ema_trend_val):
            ema_dist = 0
        else:
            ema_dist = (row["close"] - ema_trend_val) / ema_trend_val * 100
        dist_score = float(np.clip(ema_dist * 8, -20, 20))
        score += dist_score

        details["ema_distance_pct"] = round(ema_dist, 2)

        return ScorerResult(score=float(np.clip(score, -100, 100)), details=details)
