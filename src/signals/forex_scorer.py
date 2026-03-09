"""
Forex Scorer — Dedicated scoring for forex instruments.

NSGA-III optimizer (2026-03-02) proved technical indicators have NO predictive
edge for forex (OOS corr=0.005, IS/OOS=1.92). This scorer:
1. Downweights technical composite by 0.5x (weak but still useful for timing)
2. Adds CarryScorer overlay (+/-30) for carry + cross-asset momentum
3. Removes choppy/counter-trend penalties (forex is inherently choppy on 4H)
4. Neutralizes volume (OTC volume is meaningless)

Score composition: Technical ~[-30,+30] after 0.5x + Carry ~[-30,+30] = ~[-60,+60].
Clipped to [-100, +100].

Weight allocation (reversion-heavy, like CFD):
  - trend: 25%  (mild trend-following)
  - momentum: 20%  (RSI/MACD still valuable for timing)
  - volatility: 15%  (BB position)
  - volume: 0%  (OTC volume unreliable)
  - reversion: 40%  (primary technical edge)

AUDUSD-FX compatibility: CarryScorer subsumes MacroScorer's AUDUSD signals
(same drivers: copper, VIX, HYG/LQD). Base class MacroScorer won't fire
since ForexScorer overrides _apply_post_composition completely.

Inherits generate_signal() unchanged from UnifiedSignalScorer.
Mirrors CfdIndexScorer architecture (Template Method, 3 hooks).
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from src.signals.carry_scorer import get_carry_scorer
from src.signals.unified_scorer import UnifiedSignalScorer

logger = logging.getLogger(__name__)

# =============================================================================
# Forex-specific constants
# =============================================================================

FOREX_SCORER_WEIGHTS: dict[str, float] = {
    "trend": 0.25,
    "momentum": 0.20,
    "volatility": 0.15,
    "volume": 0.00,
    "reversion": 0.40,
}

# NSGA-II optimizer-found params (config.yaml per_market.forex)
FOREX_DEFAULT_PARAMS: dict[str, Any] = {
    "ema_fast": 14,
    "ema_medium": 31,
    "ema_trend": 35,
    "macd_fast": 11,
    "macd_slow": 19,
    "macd_signal": 10,
    "rsi_period": 12,
    "bollinger_period": 10,
    "bollinger_std": 1.534,
    "atr_adx_period": 14,
    "roc_short": 3,
    "roc_medium": 8,
    "roc_long": 20,
    "volume_sma_period": 14,
    "obv_ema_period": 14,
}

# Scale factor for technical composite (proven to have no edge, keep for timing)
TECHNICAL_SCALE = 0.5


# =============================================================================
# ForexScorer
# =============================================================================
class ForexScorer(UnifiedSignalScorer):
    """Dedicated scorer for forex instruments.

    Inherits the full generate_signal() pipeline from UnifiedSignalScorer.
    Overrides 3 hooks to:
    - Use forex-specific weights (reversion-heavy, zero volume)
    - Neutralize volume scoring (OTC volume meaningless)
    - Add carry overlay, scale down technical, remove penalties
    """

    def __init__(self, **kwargs: Any) -> None:
        # Build base params from optimizer-found defaults, allow overrides
        base_params = FOREX_DEFAULT_PARAMS.copy()
        for k, v in kwargs.items():
            base_params[k] = v

        # Use from_params on the parent class to map param names correctly
        temp = UnifiedSignalScorer.from_params(base_params)

        super().__init__(
            ema_fast=temp.ema_fast,
            ema_slow=temp.ema_slow,
            ema_trend=temp.ema_trend,
            rsi_period=temp.rsi_period,
            atr_period=temp.atr_period,
            adx_period=temp.adx_period,
            bb_period=temp.bb_period,
            bb_std=temp.bb_std,
            macd_fast=temp.macd_fast,
            macd_slow=temp.macd_slow,
            macd_signal=temp.macd_signal,
            roc_short=temp.roc_short,
            roc_medium=temp.roc_medium,
            roc_long=temp.roc_long,
            obv_ema_period=temp.obv_ema_period,
            volume_avg_bars=temp.volume_avg_bars,
            er_period=temp.er_period,
            kama_fast=temp.kama_fast,
            kama_slow=temp.kama_slow,
            kama_slope_bars=temp.kama_slope_bars,
        )

    # --- Hook overrides -------------------------------------------------------

    def _select_weights(
        self,
        symbol: str,  # noqa: ARG002
        adx: float,  # noqa: ARG002
    ) -> dict[str, float]:
        """Forex: always use reversion-heavy weights, regardless of ADX."""
        return FOREX_SCORER_WEIGHTS

    def _neutralize_volume(
        self,
        symbol: str,  # noqa: ARG002
        volume_score: float,  # noqa: ARG002
        volume_details: dict[str, object],
    ) -> float:
        """Forex OTC volume is unreliable. Always neutralize."""
        volume_details["neutralized"] = True
        volume_details["reason"] = "forex_otc"
        return 0.0

    def _apply_post_composition(
        self,
        symbol: str,
        composite_score: float,
        major_trend_up: bool,
        major_trend_strength: float,
        trendiness: float,  # noqa: ARG002
    ) -> tuple[float, float]:
        """Forex post-composition: scale technical, add carry overlay.

        - Scale technical composite by 0.5x (no proven edge)
        - Mild trend-alignment boost (1.05x, same as CFD)
        - NO choppy market penalty (forex is inherently choppy on 4H)
        - NO counter-trend penalty (reversion is a valid forex strategy)
        - Add CarryScorer overlay (+/-30)
        - Clip to [-100, +100]
        """
        # 1. Scale down technical (proven to have no edge on forex)
        composite_score *= TECHNICAL_SCALE

        # 2. Mild trend-alignment boost only
        trend_aligned = (major_trend_up and composite_score > 0) or (
            not major_trend_up and composite_score < 0
        )
        if major_trend_strength > 0.3 and trend_aligned:
            composite_score *= 1.05

        # 3. Add carry overlay
        carry_score = get_carry_scorer().get_carry_score(symbol)

        composite_score = float(np.clip(composite_score + carry_score, -100, 100))
        return composite_score, carry_score

    def _classify_quality(self, confidence: float, abs_score: float) -> str:
        """Forex quality: lower thresholds to compensate for 0.5x technical scaling.

        Forex scores range ~[-60, +60] vs stocks ~[-100, +100] due to
        TECHNICAL_SCALE = 0.5. Without adjustment, forex never reaches EXCELLENT.

        Forex thresholds:
            EXCELLENT: confidence >= 0.6 AND |score| >= 25
            GOOD:      confidence >= 0.4 AND |score| >= 15
            FAIR:      confidence >= 0.3 OR  |score| >= 10
            POOR:      else
        """
        if confidence >= 0.6 and abs_score >= 25:
            return "EXCELLENT"
        if confidence >= 0.4 and abs_score >= 15:
            return "GOOD"
        if confidence >= 0.3 or abs_score >= 10:
            return "FAIR"
        return "POOR"
