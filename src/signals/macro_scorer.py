"""
Macro Scorer — Cross-asset macro signal for AUDUSD-FX.

Computes a composite z-score from commodity proxies (BHP, copper futures),
risk sentiment (VIX), and credit spread (HYG/LQD ratio) to generate a
macro overlay score in [-20, +20].

Positive score = AUD-bullish (commodity rally, low VIX, risk-on credit).
Negative score = AUD-bearish (commodity weakness, high VIX, credit stress).

Only fires for AUDUSD-FX; all other symbols receive 0.0.

Component weights (when all tickers available):
  - Commodity (BHP + copper avg): 50%
  - Risk (inverted VIX):          30%
  - Credit (HYG/LQD ratio):       20%

Graceful degradation: missing components renormalize remaining weights.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from src.utils.timeout import run_with_timeout

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
TARGET_SYMBOL = "AUDUSD-FX"
ZSCORE_WINDOW = 63
WINSORIZE_SIGMA = 3.0
SCALE_FACTOR = 8.0
MAX_SCORE = 20.0
CACHE_TTL_SECONDS = 900  # 15 minutes
HISTORY_DAYS = 120  # Need ≥63 trading days; 90 calendar days only yields ~59
COMMODITY_WEIGHT = 0.50
RISK_WEIGHT = 0.30
CREDIT_WEIGHT = 0.20
TICKERS: dict[str, str] = {
    "bhp": "BHP",
    "copper": "HG=F",
    "vix": "^VIX",
    "hyg": "HYG",
    "lqd": "LQD",
}


# ---------------------------------------------------------------------------
# Helper: rolling z-score
# ---------------------------------------------------------------------------
def _rolling_zscore(series: pd.Series, window: int = ZSCORE_WINDOW) -> pd.Series:
    """Compute rolling z-score, winsorized at +/- WINSORIZE_SIGMA.

    - std == 0 is replaced with NaN to avoid division-by-zero, then filled with 0.0.
    - Result is clipped to [-WINSORIZE_SIGMA, +WINSORIZE_SIGMA].
    """
    rolling_mean = series.rolling(window=window).mean()
    rolling_std = series.rolling(window=window).std()

    # Replace zero std with NaN to avoid inf
    rolling_std = rolling_std.replace(0.0, np.nan)

    zscore = (series - rolling_mean) / rolling_std
    zscore = zscore.fillna(0.0)
    zscore = zscore.clip(lower=-WINSORIZE_SIGMA, upper=WINSORIZE_SIGMA)
    return zscore


# ---------------------------------------------------------------------------
# Helper: fetch ticker data via yfinance
# ---------------------------------------------------------------------------
def _fetch_ticker_data(ticker: str, days: int = HISTORY_DAYS) -> pd.DataFrame | None:
    """Download *days* of daily OHLCV via yfinance. Returns None on failure."""
    try:
        import yfinance as yf

        end = datetime.now(tz=timezone.utc)
        start = end - timedelta(days=days)
        start_str = start.strftime("%Y-%m-%d")
        end_str = end.strftime("%Y-%m-%d")
        df = run_with_timeout(
            lambda: yf.download(
                ticker,
                start=start_str,
                end=end_str,
                progress=False,
                auto_adjust=True,
                threads=False,  # Sequential — avoids Yahoo 429 rate limit
            ),
            timeout=30.0,
            label=f"macro {ticker}",
        )
        if df is None or df.empty:
            logger.warning(
                "No data returned for %s",
                ticker,
            )
            return None
        # yfinance may return MultiIndex columns for single ticker
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if len(df) < ZSCORE_WINDOW:
            logger.warning(
                "Insufficient data for %s: got %d rows, need %d",
                ticker,
                len(df) if df is not None else 0,
                ZSCORE_WINDOW,
            )
            return None
        return df
    except Exception:
        logger.warning("Failed to fetch %s", ticker, exc_info=True)
        return None


# ---------------------------------------------------------------------------
# MacroScorer
# ---------------------------------------------------------------------------
class MacroScorer:
    """Cross-asset macro overlay scorer for AUDUSD-FX.

    Combines commodity momentum (BHP + copper, 50%), risk sentiment
    (inverted VIX, 30%), and credit spread (HYG/LQD ratio, 20%) into
    a single score in [-20, +20].

    When one or more components are unavailable, remaining weights are
    renormalized so they still sum to 1.0.
    """

    def __init__(self) -> None:
        self._cache_score: float | None = None
        self._cache_time: float = 0.0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def get_macro_score(self, symbol: str) -> float:
        """Return macro score for *symbol*. Non-AUDUSD symbols always get 0.0."""
        if symbol != TARGET_SYMBOL:
            return 0.0

        now = time.monotonic()
        if (
            self._cache_score is not None
            and (now - self._cache_time) < CACHE_TTL_SECONDS
        ):
            return self._cache_score

        score, has_data = self._compute_score()
        # Cache if at least one component succeeded (even if score is 0.0)
        if has_data:
            self._cache_score = score
            self._cache_time = now
        return score

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _compute_score(self) -> tuple[float, bool]:  # noqa: C901
        """Fetch BHP, copper, VIX, HYG, LQD and compute composite z-score."""
        bhp_df = _fetch_ticker_data(TICKERS["bhp"])
        copper_df = _fetch_ticker_data(TICKERS["copper"])
        vix_df = _fetch_ticker_data(TICKERS["vix"])
        hyg_df = _fetch_ticker_data(TICKERS["hyg"])
        lqd_df = _fetch_ticker_data(TICKERS["lqd"])

        commodity_zscores: list[float] = []

        # --- BHP z-score (returns-based, positive = AUD bullish) ---
        if bhp_df is not None:
            col = "Close" if "Close" in bhp_df.columns else "close"
            bhp_close: pd.Series = pd.Series(bhp_df[col])
            bhp_ret = bhp_close.pct_change().dropna()
            if len(bhp_ret) >= ZSCORE_WINDOW:
                bhp_z = _rolling_zscore(bhp_ret)
                commodity_zscores.append(float(bhp_z.iloc[-1]))

        # --- Copper z-score (returns-based, positive = AUD bullish) ---
        if copper_df is not None:
            col = "Close" if "Close" in copper_df.columns else "close"
            copper_close: pd.Series = pd.Series(copper_df[col])
            copper_ret = copper_close.pct_change().dropna()
            if len(copper_ret) >= ZSCORE_WINDOW:
                copper_z = _rolling_zscore(copper_ret)
                commodity_zscores.append(float(copper_z.iloc[-1]))

        # --- VIX z-score (level-based, NEGATED: high VIX = AUD bearish) ---
        vix_z_value: float | None = None
        if vix_df is not None:
            col = "Close" if "Close" in vix_df.columns else "close"
            vix_series: pd.Series = pd.Series(vix_df[col])
            if len(vix_series) >= ZSCORE_WINDOW:
                vix_z = _rolling_zscore(vix_series)
                vix_z_value = -float(vix_z.iloc[-1])  # negate

        # --- Credit spread z-score (HYG/LQD ratio, positive = risk-on = AUD bullish) ---
        credit_z_value: float | None = None
        if hyg_df is not None and lqd_df is not None:
            hyg_col = "Close" if "Close" in hyg_df.columns else "close"
            lqd_col = "Close" if "Close" in lqd_df.columns else "close"
            hyg_close = hyg_df[hyg_col]
            lqd_close = lqd_df[lqd_col]
            # Align on common index in case lengths differ
            hyg_close, lqd_close = hyg_close.align(lqd_close, join="inner")
            if len(hyg_close) >= ZSCORE_WINDOW and len(lqd_close) >= ZSCORE_WINDOW:
                hyg_lqd_ratio = hyg_close / lqd_close
                credit_z = _rolling_zscore(hyg_lqd_ratio)
                credit_z_value = float(credit_z.iloc[-1])
                # Positive ratio z-score = HYG outperforming = risk-on = AUD bullish

        # --- Thematic combination with renormalization ---
        components: list[tuple[float, float]] = []  # (weight, z_value)

        if commodity_zscores:
            avg_commodity = sum(commodity_zscores) / len(commodity_zscores)
            components.append((COMMODITY_WEIGHT, avg_commodity))

        if vix_z_value is not None:
            components.append((RISK_WEIGHT, vix_z_value))

        if credit_z_value is not None:
            components.append((CREDIT_WEIGHT, credit_z_value))

        if not components:
            logger.info("MacroScorer: all tickers failed, returning 0.0")
            return 0.0, False

        # Renormalize weights so they sum to 1.0
        total_weight = sum(w for w, _ in components)
        composite = sum(w * z / total_weight for w, z in components)

        score = float(np.clip(composite * SCALE_FACTOR, -MAX_SCORE, MAX_SCORE))
        logger.info(
            "MacroScorer: commodity_z=%s vix_z=%s credit_z=%s composite=%.4f score=%.2f",
            commodity_zscores or "N/A",
            vix_z_value if vix_z_value is not None else "N/A",
            credit_z_value if credit_z_value is not None else "N/A",
            composite,
            score,
        )
        return score, True
