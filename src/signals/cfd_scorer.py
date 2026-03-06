"""
CFD Index Scorer — Dedicated scoring for CFD index instruments.

The unified scorer produces OOS correlation of -0.074 for CFD indices (predicts
the OPPOSITE direction). Root causes:
1. Choppy penalty: ADX on 4H indices rarely exceeds 30 → 0.6x crushes signals
2. Counter-trend penalty: Indices mean-revert, but contrarian signals get 0.5x
3. Volume: Yahoo CFD volume is synthetic/zero — pure noise
4. Bollinger too wide: 2.0 std default vs 1.21 std optimal (NSGA-II, 2026-03)
5. No VIX overlay: VIX inversely correlates with all major indices

Solution: Inherit UnifiedSignalScorer, override 3 hooks + 3 scoring methods.
The 300-line generate_signal() is inherited untouched.

Weight allocation (mean-reversion dominant):
  - trend: 15%  (indices trend weakly on 4H)
  - momentum: 25%  (RSI/MACD still valuable)
  - volatility: 20%  (BB position + VIX z-score)
  - volume: 0%  (unreliable CFD volume)
  - reversion: 40%  (primary edge: mean reversion)
"""

from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np
import pandas as pd

from src.signals.unified_scorer import UnifiedSignalScorer

logger = logging.getLogger(__name__)

# =============================================================================
# CFD-specific constants
# =============================================================================

CFD_WEIGHTS: dict[str, float] = {
    "trend": 0.15,
    "momentum": 0.25,
    "volatility": 0.20,
    "volume": 0.00,
    "reversion": 0.40,
}

# NSGA-II optimizer-found params (2026-03, 20-param search)
CFD_DEFAULT_PARAMS: dict[str, Any] = {
    "ema_fast": 3,
    "ema_medium": 16,
    "ema_trend": 98,
    "rsi_period": 6,
    "macd_fast": 4,
    "macd_slow": 15,
    "macd_signal": 6,
    "bollinger_period": 9,
    "bollinger_std": 1.21,
    "atr_adx_period": 10,
    "roc_short": 3,
    "roc_medium": 8,
    "roc_long": 20,
    "volume_sma_period": 14,
    "obv_ema_period": 14,
}

# VIX z-score cache (module-level, 15-min TTL — same pattern as MacroScorer)
_VIX_CACHE_TTL = 900  # seconds
_vix_cache_value: float = 0.0
_vix_cache_time: float = 0.0
_VIX_ZSCORE_WINDOW = 63


# =============================================================================
# VIX helper
# =============================================================================
def _get_vix_zscore() -> float:
    """Fetch ^VIX and compute 63-bar rolling z-score (negated: high VIX = bearish).

    Module-level cache with 15-min TTL. Returns 0.0 on any failure (graceful degradation).
    """
    global _vix_cache_value, _vix_cache_time

    now = time.monotonic()
    if _vix_cache_time > 0 and (now - _vix_cache_time) < _VIX_CACHE_TTL:
        return _vix_cache_value

    try:
        from src.signals.macro_scorer import _fetch_ticker_data, _rolling_zscore

        vix_df = _fetch_ticker_data("^VIX")
        if vix_df is None:
            return _vix_cache_value  # Return stale value if fetch fails

        col = "Close" if "Close" in vix_df.columns else "close"
        vix_series: pd.Series = pd.Series(vix_df[col])
        if len(vix_series) < _VIX_ZSCORE_WINDOW:
            return _vix_cache_value

        vix_z = _rolling_zscore(vix_series, window=_VIX_ZSCORE_WINDOW)
        # Negate: high VIX z-score = bearish for indices
        result = -float(vix_z.iloc[-1])

        _vix_cache_value = result
        _vix_cache_time = now
        return result
    except Exception:
        logger.debug("VIX z-score fetch failed, returning cached/zero", exc_info=True)
        return _vix_cache_value


# =============================================================================
# CfdIndexScorer
# =============================================================================
class CfdIndexScorer(UnifiedSignalScorer):
    """Dedicated scorer for CFD index instruments (DAX, FTSE, SPX500, etc.).

    Inherits the full generate_signal() pipeline from UnifiedSignalScorer.
    Overrides 3 scoring methods + 3 hooks to remove counter-productive
    penalties and add VIX-aware mean-reversion scoring.
    """

    def __init__(self, **kwargs: Any) -> None:
        # Build base params from optimizer-found defaults, allow overrides
        base_params = CFD_DEFAULT_PARAMS.copy()
        # Apply any explicit overrides
        for k, v in kwargs.items():
            base_params[k] = v

        # Use from_params on the parent class to map param names correctly
        # (bollinger_period → bb_period, ema_medium → ema_slow, etc.)
        temp = UnifiedSignalScorer.from_params(base_params)

        # Call super().__init__ with the resolved params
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

    # ─── Scoring method overrides ───────────────────────────────────────

    def score_volume(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:  # noqa: ARG002
        """CFD volume is synthetic/zero on Yahoo. Always return 0."""
        return 0.0, {"neutralized": True, "reason": "cfd_index"}

    def score_volatility(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:
        """CFD volatility: BB position (±50) + VIX z-score (±50).

        Standard scorer uses only BB position + ATR percentile.
        CFD override: tight bands (1.21 std via params) + VIX inverse correlation.
        """
        row = df.iloc[-1]
        details: dict[str, object] = {}

        # Sub-component 1 (±50): Bollinger position with tight bands
        bb_pos = row["bb_position"] if not np.isnan(row["bb_position"]) else 0.0

        if bb_pos > 0.5:
            bb_score = 15.0 + (bb_pos - 0.5) * 70.0  # 15 to 50
        elif bb_pos < -0.5:
            bb_score = -15.0 + (bb_pos + 0.5) * 70.0  # -15 to -50
        else:
            bb_score = bb_pos * 30.0  # -15 to 15

        bb_score = float(np.clip(bb_score, -50, 50))
        details["bb_position"] = round(bb_pos, 2)
        details["bb_score"] = round(bb_score, 1)

        # ATR percentile (informational, not driving score)
        atr_history = df["atr"].dropna()
        if len(atr_history) >= 20:
            atr_percentile = float((atr_history < row["atr"]).mean() * 100)
        else:
            atr_percentile = 50.0
        details["atr_percentile"] = round(atr_percentile, 1)

        # Sub-component 2 (±50): VIX z-score (high VIX = bearish for indices)
        vix_z = _get_vix_zscore()
        # Scale: vix_z typically in [-3, +3], multiply by ~17 to fill ±50 range
        vix_score = float(np.clip(vix_z * 17.0, -50, 50))
        details["vix_zscore"] = round(vix_z, 3)
        details["vix_score"] = round(vix_score, 1)

        total = float(np.clip(bb_score + vix_score, -100, 100))
        details["volatility_regime"] = (
            "HIGH" if atr_percentile > 75 else ("LOW" if atr_percentile < 25 else "NORMAL")
        )
        return total, details

    def score_mean_reversion(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:
        """CFD mean reversion: lower BB thresholds + amplified RSI + stronger IBS + BB squeeze.

        Indices mean-revert more reliably than individual stocks, especially on 4H.
        """
        row = df.iloc[-1]
        details: dict[str, object] = {}

        # Distance from BB middle
        bb_middle = row["bb_middle"]
        if abs(bb_middle) < 1e-9 or np.isnan(bb_middle):
            sma_dist = 0.0
        else:
            sma_dist = (row["close"] - bb_middle) / bb_middle * 100
        details["sma_distance_pct"] = round(sma_dist, 2)

        # Bollinger position
        bb_pos = row["bb_position"] if not np.isnan(row["bb_position"]) else 0.0

        # RSI for extremes
        rsi = row["rsi"] if not np.isnan(row["rsi"]) else 50.0

        # Mean reversion score — lower threshold (0.7 not 0.9)
        # With tight 1.21 std bands, 0.7 is already extended
        score: float
        if bb_pos > 0.7:
            score = -40.0 - (bb_pos - 0.7) * 200.0  # -40 to -100
            details["condition"] = "OVERBOUGHT"
        elif bb_pos < -0.7:
            score = 40.0 + (-0.7 - bb_pos) * 200.0  # 40 to 100
            details["condition"] = "OVERSOLD"
        else:
            score = -bb_pos * 40.0  # Mild: -28 to 28
            details["condition"] = "NORMAL"

        # RSI amplifier: x1.4 (not x1.3) — fast RSI(6) oscillates more
        if (rsi > 70 and bb_pos > 0.3) or (rsi < 30 and bb_pos < -0.3):
            score *= 1.4
            details["rsi_confirms"] = True
        else:
            details["rsi_confirms"] = False

        # IBS modifier: ±15 (not ±10) — Connors IBS+BB Sharpe 2.11
        ibs = row["ibs"] if not np.isnan(row["ibs"]) else 0.5
        ibs_modifier = 0.0
        if ibs < 0.2 and bb_pos < -0.3:
            ibs_modifier = 15.0
        elif ibs > 0.8 and bb_pos > 0.3:
            ibs_modifier = -15.0
        score += ibs_modifier
        details["ibs"] = round(ibs, 3)
        details["ibs_modifier"] = ibs_modifier

        # BB bandwidth squeeze: narrowing bands signal imminent mean reversion
        bb_width = (
            row["bb_width"] if "bb_width" in row.index and not np.isnan(row["bb_width"]) else 0.0
        )
        bb_width_history = df["bb_width"].dropna()
        if len(bb_width_history) >= 20 and bb_width > 0:
            bb_width_pctl = float((bb_width_history < bb_width).mean() * 100)
            # Low percentile = squeeze = amplify reversion signal
            if bb_width_pctl < 20:
                squeeze_modifier = 15.0 * np.sign(score) if abs(score) > 5 else 0.0
                score += squeeze_modifier
                details["bb_squeeze"] = True
                details["bb_width_pctl"] = round(bb_width_pctl, 1)
            else:
                details["bb_squeeze"] = False
                details["bb_width_pctl"] = round(bb_width_pctl, 1)
        else:
            details["bb_squeeze"] = False

        return float(np.clip(score, -100, 100)), details

    # ─── Hook overrides ─────────────────────────────────────────────────

    def _select_weights(
        self,
        symbol: str,  # noqa: ARG002
        adx: float,  # noqa: ARG002
    ) -> dict[str, float]:
        """CFD: always use mean-reversion-heavy weights, regardless of ADX."""
        return CFD_WEIGHTS

    def _neutralize_volume(
        self,
        symbol: str,  # noqa: ARG002
        volume_score: float,  # noqa: ARG002
        volume_details: dict[str, object],
    ) -> float:
        """CFD volume is unreliable. Always neutralize."""
        volume_details["neutralized"] = True
        volume_details["reason"] = "cfd_index"
        return 0.0

    def _apply_post_composition(
        self,
        symbol: str,  # noqa: ARG002
        composite_score: float,
        major_trend_up: bool,
        major_trend_strength: float,
        trendiness: float,  # noqa: ARG002
    ) -> tuple[float, float]:
        """CFD post-composition: no penalties, mild trend boost, VIX overlay.

        - NO choppy market penalty (indices are choppy by nature on 4H)
        - NO counter-trend penalty (mean reversion IS counter-trend)
        - Mild trend-alignment boost: 1.05x (not 1.15x) when strong macro trend aligns
        - VIX overlay: ±15 additive (macro direction shift)
        """
        # Mild trend-alignment boost only
        trend_aligned = (major_trend_up and composite_score > 0) or (
            not major_trend_up and composite_score < 0
        )
        if major_trend_strength > 0.3 and trend_aligned:
            composite_score *= 1.05

        # VIX overlay (separate from volatility score — this is macro direction)
        vix_z = _get_vix_zscore()
        vix_overlay = float(np.clip(vix_z * 5.0, -15, 15))

        composite_score = float(np.clip(composite_score + vix_overlay, -100, 100))
        return composite_score, vix_overlay
