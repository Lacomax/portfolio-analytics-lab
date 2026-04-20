"""
MeanReversionScorer — SMA distance + Bollinger position + RSI extremes + IBS.

Task #7 step 6. Extracted verbatim from
``UnifiedSignalScorer.score_mean_reversion``. Logic bit-identical.

Contrarian signal — high when price is extended from mean. Components:

- **Bollinger position** base score:
  - Near upper band (bb_pos > 0.9): strongly negative (OVERBOUGHT).
  - Near lower band (bb_pos < -0.9): strongly positive (OVERSOLD).
  - Otherwise: mild reversion tendency ``-bb_pos * 30``.
- **RSI confirmation**: ``score *= 1.3`` if RSI agrees with BB extreme.
- **IBS modifier** (+/-10): Internal Bar Strength + BB confirmation
  (Connors research: Sharpe 2.11 over 25 years with this combo).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from .base import BaseScorer, ScorerResult

if TYPE_CHECKING:
    import pandas as pd


class MeanReversionScorer(BaseScorer):
    """Mean-reversion dimension scorer (stateless)."""

    def score(self, df: pd.DataFrame) -> ScorerResult:
        """Score mean reversion potential (-100 to +100)."""
        row = df.iloc[-1]
        details: dict[str, object] = {}

        # Distance from 20-period SMA (guard against division by zero)
        bb_middle = row["bb_middle"]
        if abs(bb_middle) < 1e-9 or np.isnan(bb_middle):
            sma_dist = 0
        else:
            sma_dist = (row["close"] - bb_middle) / bb_middle * 100
        details["sma_distance_pct"] = round(sma_dist, 2)

        # Bollinger position
        bb_pos = row["bb_position"] if not np.isnan(row["bb_position"]) else 0

        # RSI for extremes
        rsi = row["rsi"] if not np.isnan(row["rsi"]) else 50

        # Mean reversion score (opposite to extended direction)
        score: float
        if bb_pos > 0.9:  # Near upper band
            score = -50 - (bb_pos - 0.9) * 500  # -50 to -100
            details["condition"] = "OVERBOUGHT"
        elif bb_pos < -0.9:  # Near lower band
            score = 50 + (-0.9 - bb_pos) * 500  # 50 to 100
            details["condition"] = "OVERSOLD"
        else:
            score = -bb_pos * 30  # Mild reversion tendency
            details["condition"] = "NORMAL"

        # Amplify if RSI confirms
        if (rsi > 70 and bb_pos > 0.5) or (rsi < 30 and bb_pos < -0.5):
            score *= 1.3
            details["rsi_confirms"] = True
        else:
            details["rsi_confirms"] = False

        # IBS (Internal Bar Strength) + BB confirmation (Connors research)
        ibs = row["ibs"] if not np.isnan(row["ibs"]) else 0.5
        ibs_modifier = 0.0
        if ibs < 0.2 and bb_pos < -0.3:
            ibs_modifier = 10.0  # Closed near low + below lower BB
        elif ibs > 0.8 and bb_pos > 0.3:
            ibs_modifier = -10.0  # Closed near high + above upper BB
        score += ibs_modifier
        details["ibs"] = round(ibs, 3)
        details["ibs_modifier"] = ibs_modifier

        return ScorerResult(score=float(np.clip(score, -100, 100)), details=details)
