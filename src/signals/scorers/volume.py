"""
VolumeScorer — volume-ratio + price-direction + OBV confirmation/divergence.

Task #7 step 5. Extracted verbatim from
``UnifiedSignalScorer.score_volume``. Logic bit-identical.

Unlike the other scorers, VolumeScorer is **not fully stateless** — it
needs ``roc_short`` (price-change lookback window) at construction.
The OBV confirmation/divergence multipliers come from ``config.yaml``
scoring section and are imported as module-level constants from
``UnifiedSignalScorer`` to preserve behavior.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from src.signals.unified_scorer import OBV_CONFIRM_MULT, OBV_DIVERGE_MULT, ROC_SHORT

from .base import BaseScorer, ScorerResult

if TYPE_CHECKING:
    import pandas as pd


class VolumeScorer(BaseScorer):
    """Volume-dimension scorer.

    Args:
        roc_short: Price-change lookback window (bars). Must match the
            roc_short used by the indicator pipeline. Defaults to the
            same ROC_SHORT constant used by UnifiedSignalScorer.
    """

    def __init__(self, roc_short: int = ROC_SHORT) -> None:
        self.roc_short = roc_short

    def score(self, df: pd.DataFrame) -> ScorerResult:
        """Score volume confirmation (-100 to +100)."""
        row = df.iloc[-1]
        details: dict[str, object] = {}

        # Volume ratio
        vol_ratio = row["volume_ratio"] if not np.isnan(row["volume_ratio"]) else 1
        details["volume_ratio"] = round(vol_ratio, 2)

        # Price direction (using roc_short bars, with length check)
        lookback = self.roc_short + 1
        if len(df) >= lookback:
            close_prev = df["close"].iloc[-lookback]
            if abs(close_prev) > 1e-9:
                price_change = (df["close"].iloc[-1] - close_prev) / close_prev * 100
            else:
                price_change = 0
        else:
            price_change = 0

        # OBV trend
        obv_trend = row["obv"] - row["obv_ema"] if not np.isnan(row["obv_ema"]) else 0

        # Score based on volume confirming price
        if price_change > 0:
            score = (50 + min(vol_ratio - 1, 1) * 50) if vol_ratio > 1.2 else 25
        elif price_change < 0:
            score = (-50 - min(vol_ratio - 1, 1) * 50) if vol_ratio > 1.2 else -25
        else:
            score = 0

        # OBV confirmation (multipliers from config)
        if np.sign(obv_trend) == np.sign(price_change):
            score *= OBV_CONFIRM_MULT
            details["obv_confirms"] = True
        else:
            score *= OBV_DIVERGE_MULT
            details["obv_confirms"] = False

        return ScorerResult(score=float(np.clip(score, -100, 100)), details=details)
