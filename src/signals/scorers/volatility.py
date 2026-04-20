"""
VolatilityScorer — ATR + Bollinger Bands percentile + regime amplifier.

Task #7 step 4. Extracted verbatim from
``UnifiedSignalScorer.score_volatility``. Logic bit-identical.

Score shape:

- **Base** from Bollinger position:
  - Upper half (bb_pos > 0.5): +30 to +70.
  - Lower half (bb_pos < -0.5): -30 to -70.
  - Middle (|bb_pos| <= 0.5): linear -30 to +30.
- **Regime amplifier** from ATR percentile:
  - ATR pct > 75 (HIGH vol): score x 1.2 (amplify).
  - ATR pct < 25 (LOW vol): score x 0.8 (dampen).
  - Otherwise NORMAL: no change.

Final clip to [-100, +100].
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from .base import BaseScorer, ScorerResult

if TYPE_CHECKING:
    import pandas as pd


class VolatilityScorer(BaseScorer):
    """Volatility-dimension scorer (stateless)."""

    def score(self, df: pd.DataFrame) -> ScorerResult:
        """Score volatility context (-100 to +100)."""
        row = df.iloc[-1]
        details: dict[str, object] = {}

        # ATR percentile (compare current ATR to recent history)
        atr_history = df["atr"].dropna()
        if len(atr_history) >= 20:
            atr_percentile = (atr_history < row["atr"]).mean() * 100
        else:
            atr_percentile = 50
        details["atr_percentile"] = round(atr_percentile, 1)

        # Bollinger width percentile
        bb_history = df["bb_width"].dropna()
        if len(bb_history) >= 20:
            bb_percentile = (bb_history < row["bb_width"]).mean() * 100
        else:
            bb_percentile = 50
        details["bb_width_percentile"] = round(bb_percentile, 1)

        # Score based on Bollinger position
        bb_pos = row["bb_position"] if not np.isnan(row["bb_position"]) else 0

        if bb_pos > 0.5:  # Upper half of bands
            score = 30 + (bb_pos - 0.5) * 80  # 30 -> 70
        elif bb_pos < -0.5:  # Lower half of bands
            score = -30 + (bb_pos + 0.5) * 80  # -30 -> -70
        else:
            score = bb_pos * 60  # -30 -> 30

        # Modify based on volatility regime
        if atr_percentile > 75:  # High volatility
            score *= 1.2  # Amplify
            details["volatility_regime"] = "HIGH"
        elif atr_percentile < 25:  # Low volatility
            score *= 0.8  # Dampen
            details["volatility_regime"] = "LOW"
        else:
            details["volatility_regime"] = "NORMAL"

        details["bb_position"] = round(bb_pos, 2)

        return ScorerResult(score=float(np.clip(score, -100, 100)), details=details)
