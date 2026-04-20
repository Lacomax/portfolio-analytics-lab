"""
MomentumScorer — RSI + MACD histogram + rate-of-change.

Task #7 step 3. Extracted verbatim from
``UnifiedSignalScorer.score_momentum``. Logic bit-identical to the
pre-extraction implementation.

Score components (sum to [-100, +100] after final clip):

- **RSI** (±35): continuous mapping from 0-100 RSI to score, with
  overbought/oversold fade (momentum exhaustion).
- **MACD histogram** (±35): normalized by ATR.
- **Rate of change** (±30): averaged across 5/10/20-bar windows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from .base import BaseScorer, ScorerResult

if TYPE_CHECKING:
    import pandas as pd


class MomentumScorer(BaseScorer):
    """Momentum-dimension scorer (stateless)."""

    def score(self, df: pd.DataFrame) -> ScorerResult:
        """Score momentum (-100 to +100) using RSI, MACD histogram, RoC."""
        row = df.iloc[-1]
        details: dict[str, object] = {}
        score: float = 0

        # RSI contribution (35% of momentum score)
        # RSI 50 = 0, 70 = 35 (overbought), 30 = -35 (oversold). Beyond 70/30
        # the score fades toward 0 (momentum exhaustion). 70/30 are Wilder's
        # classic thresholds (1978).
        rsi = row["rsi"] if not np.isnan(row["rsi"]) else 50
        if rsi > 70:
            rsi_score = 35 * (1 - (rsi - 70) / 30)
            rsi_score = max(rsi_score, 0)
        elif rsi < 30:
            rsi_score = -35 * (1 - (30 - rsi) / 30)
            rsi_score = min(rsi_score, 0)
        else:
            rsi_score = (rsi - 50) * 35 / 20
        score += rsi_score
        details["rsi"] = round(rsi, 1)

        # MACD histogram contribution (35%)
        macd_hist = row["macd_hist"] if not np.isnan(row["macd_hist"]) else 0
        atr_val = row["atr"]
        atr = atr_val if not np.isnan(atr_val) and atr_val > 0 else 1
        macd_normalized = macd_hist / atr
        macd_score = float(np.clip(macd_normalized * 100, -35, 35))
        score += macd_score
        details["macd_hist"] = round(macd_hist, 3)

        # Rate of change contribution (30%)
        roc_5 = row["roc_5"] if not np.isnan(row["roc_5"]) else 0
        roc_10 = row["roc_10"] if not np.isnan(row["roc_10"]) else 0
        roc_20 = row["roc_20"] if not np.isnan(row["roc_20"]) else 0
        avg_roc = (roc_5 + roc_10 + roc_20) / 3
        roc_score = float(np.clip(avg_roc * 10, -30, 30))
        score += roc_score
        details["roc_5"] = round(roc_5, 2)
        details["roc_10"] = round(roc_10, 2)
        details["roc_20"] = round(roc_20, 2)

        return ScorerResult(score=float(np.clip(score, -100, 100)), details=details)
