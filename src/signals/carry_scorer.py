"""
Carry Scorer — Interest rate differentials + cross-asset momentum for forex.

NSGA-III optimizer (2026-03-02) proved technical indicators have NO predictive
edge for forex (OOS corr=0.005, IS/OOS=1.92). This module provides the dominant
signal source: carry (interest rate differential) + cross-asset momentum
(DXY, oil, copper, gold, VIX, credit, US 10Y yields).

Score range: [-30, +30] per pair.
Positive = base currency bullish (buy pair).
Negative = base currency bearish (sell pair).

Component weights (when all tickers available):
  - Carry (rate differential):     35%
  - DXY (USD strength):            20%
  - Commodity (oil + copper + gold):15%
  - Risk (VIX + HYG/LQD credit):  20%
  - Yield (US 10Y momentum):       10%

Graceful degradation: missing components renormalize remaining weights.
If ALL Yahoo tickers fail, carry-only score is returned (always available
from hardcoded central bank rates).

Computes ALL 39 pairs in one batch (one set of 8 Yahoo fetches per 15 min).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from src.core.asset_class import AssetClass
from src.core.symbol_registry import get_all_forex_symbols
from src.signals.macro_scorer import _fetch_ticker_data, _rolling_zscore

logger = logging.getLogger(__name__)

# =============================================================================
# Constants
# =============================================================================
MAX_SCORE = 30.0  # Range: [-30, +30]
CACHE_TTL_SECONDS = 900  # 15 min (same as MacroScorer)
ZSCORE_WINDOW = 63
WINSORIZE_SIGMA = 3.0
HISTORY_DAYS = 120
STALE_RATES_DAYS = 120  # Log WARNING if rates older than this

# Component weights (must sum to 1.0)
CARRY_WEIGHT = 0.35  # Interest rate differential
DXY_WEIGHT = 0.20  # USD strength/weakness
COMMODITY_WEIGHT = 0.15  # Oil/copper/gold
RISK_WEIGHT = 0.20  # VIX + HYG/LQD credit
YIELD_WEIGHT = 0.10  # US 10Y momentum

SCALE_FACTOR = 12.0  # Maps [-3sigma, +3sigma] composite to ~+/-30 range

# Yahoo tickers to fetch (8 total, batch-fetchable)
CROSS_ASSET_TICKERS: dict[str, str] = {
    "dxy": "DX-Y.NYB",  # US Dollar Index
    "oil": "CL=F",  # Crude Oil
    "copper": "HG=F",  # Copper (also in MacroScorer)
    "gold": "GC=F",  # Gold
    "vix": "^VIX",  # VIX (also in MacroScorer/CfdScorer)
    "hyg": "HYG",  # High-yield bonds (also in MacroScorer)
    "lqd": "LQD",  # IG bonds (also in MacroScorer)
    "us10y": "^TNX",  # US 10Y yield
}

# =============================================================================
# Central Bank Rate Table (hardcoded, quarterly update)
# =============================================================================
LAST_RATES_UPDATE = "2026-03-01"

# G10 + major EM (21 currencies covering all 39 forex pairs)
CENTRAL_BANK_RATES: dict[str, float] = {
    "USD": 4.50,
    "EUR": 2.75,
    "GBP": 4.50,
    "JPY": 0.50,
    "AUD": 4.10,
    "NZD": 3.75,
    "CAD": 2.75,
    "CHF": 0.50,
    "NOK": 4.50,
    "SEK": 2.50,
    "MXN": 9.50,
    "ZAR": 7.50,
    "TRY": 42.50,
    "CNH": 3.10,
    "PLN": 5.75,
    "HUF": 6.50,
    "CZK": 3.75,
    "DKK": 2.85,
    "HKD": 4.75,
    "ILS": 4.50,
    "SGD": 3.50,
}

# =============================================================================
# Currency-to-Driver Mapping (structural, never changes)
# =============================================================================


@dataclass(frozen=True, slots=True)
class CurrencyProfile:
    """Structural beta of a currency to cross-asset drivers.

    Each beta represents how the currency moves with the driver:
    +1 = strengthens when driver rises, -1 = weakens when driver rises.
    """

    dxy_beta: float = 0.0  # +1 = strengthens with USD
    oil_beta: float = 0.0  # +1 = strengthens with oil
    copper_beta: float = 0.0  # +1 = strengthens with copper
    gold_beta: float = 0.0  # +1 = strengthens with gold
    risk_beta: float = 0.0  # +1 = strengthens in risk-on
    yield_beta: float = 0.0  # +1 = strengthens with rising US yields


CURRENCY_PROFILES: dict[str, CurrencyProfile] = {
    "USD": CurrencyProfile(dxy_beta=+1.0, yield_beta=+0.5),
    "EUR": CurrencyProfile(dxy_beta=-0.8, risk_beta=+0.2),
    "GBP": CurrencyProfile(dxy_beta=-0.7, risk_beta=+0.3),
    "JPY": CurrencyProfile(dxy_beta=-0.3, risk_beta=-0.8, gold_beta=+0.3),
    "AUD": CurrencyProfile(dxy_beta=-0.5, copper_beta=+0.6, risk_beta=+0.7),
    "NZD": CurrencyProfile(dxy_beta=-0.4, risk_beta=+0.6),
    "CAD": CurrencyProfile(dxy_beta=-0.4, oil_beta=+0.7),
    "CHF": CurrencyProfile(dxy_beta=-0.3, risk_beta=-0.6, gold_beta=+0.4),
    "NOK": CurrencyProfile(dxy_beta=-0.5, oil_beta=+0.6, risk_beta=+0.3),
    "SEK": CurrencyProfile(dxy_beta=-0.5, risk_beta=+0.3),
    # EM -- primarily risk-sentiment driven
    "MXN": CurrencyProfile(dxy_beta=-0.6, oil_beta=+0.4, risk_beta=+0.7),
    "ZAR": CurrencyProfile(dxy_beta=-0.7, gold_beta=+0.3, risk_beta=+0.8),
    "TRY": CurrencyProfile(dxy_beta=-0.8, risk_beta=+0.9),
    "CNH": CurrencyProfile(dxy_beta=-0.6, risk_beta=+0.4),
    "PLN": CurrencyProfile(dxy_beta=-0.5, risk_beta=+0.5),
    "HUF": CurrencyProfile(dxy_beta=-0.5, risk_beta=+0.6),
    "CZK": CurrencyProfile(dxy_beta=-0.5, risk_beta=+0.4),
    "DKK": CurrencyProfile(dxy_beta=-0.8),  # EUR peg
    "HKD": CurrencyProfile(dxy_beta=+0.95),  # USD peg
    "ILS": CurrencyProfile(dxy_beta=-0.4, risk_beta=+0.3),
    "SGD": CurrencyProfile(dxy_beta=-0.5, risk_beta=+0.3),
}

# Default profile for unknown currencies (all zeros = neutral)
_DEFAULT_PROFILE = CurrencyProfile()


# =============================================================================
# Helper: parse forex symbol into (base, quote)
# =============================================================================
def _parse_forex_pair(symbol: str) -> tuple[str, str] | None:
    """Extract (base, quote) currencies from a forex symbol like 'EURUSD-FX'.

    Returns None if the symbol cannot be parsed.
    """
    clean = symbol.upper().replace("-FX", "")
    if len(clean) != 6:
        return None
    return clean[:3], clean[3:]


# =============================================================================
# CarryScorer
# =============================================================================
class CarryScorer:
    """Cross-asset carry + momentum scorer for all forex pairs.

    Combines interest rate differentials (carry) with cross-asset momentum
    signals (DXY, oil, copper, gold, VIX, credit, US 10Y) to produce a
    score in [-30, +30] for each forex pair.

    Batch-computes all 39 pairs in one pass (8 Yahoo fetches per refresh).
    Cache TTL: 15 minutes (same as MacroScorer).
    """

    def __init__(self) -> None:
        self._pair_cache: dict[str, float] = {}  # symbol -> score
        self._cache_time: float = 0.0
        self._lock = threading.RLock()
        self._check_rates_staleness()

    def get_carry_score(self, symbol: str) -> float:
        """Return carry+momentum score for a forex symbol. Non-forex returns 0.0."""
        if AssetClass.for_symbol(symbol) is not AssetClass.FOREX:
            return 0.0

        with self._lock:
            now = time.monotonic()
            if self._pair_cache and (now - self._cache_time) < CACHE_TTL_SECONDS:
                return self._pair_cache.get(symbol, 0.0)

        self._refresh_all_pairs()
        with self._lock:
            return self._pair_cache.get(symbol, 0.0)

    def _refresh_all_pairs(self) -> None:
        """Batch-fetch cross-asset data, compute scores for all forex pairs."""
        # 1. Fetch 8 cross-asset tickers
        raw_data: dict[str, pd.DataFrame] = {}
        for key, ticker in CROSS_ASSET_TICKERS.items():
            df = _fetch_ticker_data(ticker)
            if df is not None:
                raw_data[key] = df

        # 2. Compute rolling z-scores for each available ticker
        zscores: dict[str, float] = {}
        for key, df in raw_data.items():
            col = "Close" if "Close" in df.columns else "close"
            series: pd.Series = pd.Series(df[col])
            if len(series) < ZSCORE_WINDOW:
                continue
            # DXY/VIX/us10y: level-based z-score; others: returns-based
            if key in ("vix", "us10y", "dxy"):
                z = _rolling_zscore(series, window=ZSCORE_WINDOW)
            else:
                ret = series.pct_change().dropna()
                if len(ret) < ZSCORE_WINDOW:
                    continue
                z = _rolling_zscore(ret, window=ZSCORE_WINDOW)
            zscores[key] = float(z.iloc[-1])

        # Handle VIX: negate (high VIX = risk-off = negative for risk currencies)
        if "vix" in zscores:
            zscores["vix"] = -zscores["vix"]

        # Credit spread: HYG/LQD ratio z-score (risk-on = positive)
        credit_z = self._compute_credit_zscore(raw_data)
        if credit_z is not None:
            zscores["credit"] = credit_z

        # 3. Compute carry differentials for normalization
        all_pairs = get_all_forex_symbols()
        carry_diffs: list[float] = []
        for sym in all_pairs:
            parsed = _parse_forex_pair(sym)
            if parsed:
                base, quote = parsed
                base_rate = CENTRAL_BANK_RATES.get(base, 0.0)
                quote_rate = CENTRAL_BANK_RATES.get(quote, 0.0)
                carry_diffs.append(base_rate - quote_rate)

        # Carry differential z-score normalization across all pairs
        carry_mean = np.mean(carry_diffs) if carry_diffs else 0.0
        carry_std = np.std(carry_diffs) if carry_diffs else 1.0
        if carry_std < 1e-9:
            carry_std = 1.0

        # 4. Score each pair
        new_cache: dict[str, float] = {}
        for sym in all_pairs:
            parsed = _parse_forex_pair(sym)
            if not parsed:
                new_cache[sym] = 0.0
                continue

            base, quote = parsed

            # Carry component (normalized across all pairs)
            carry_raw = CENTRAL_BANK_RATES.get(base, 0.0) - CENTRAL_BANK_RATES.get(quote, 0.0)
            carry_z = (carry_raw - carry_mean) / carry_std
            carry_z = float(np.clip(carry_z, -WINSORIZE_SIGMA, WINSORIZE_SIGMA))

            # Cross-asset momentum component
            cross_asset_z = self._compute_cross_asset_component(base, quote, zscores)

            # Weighted combination with renormalization for missing components
            components: list[tuple[float, float]] = []
            components.append((CARRY_WEIGHT, carry_z))

            if "dxy" in zscores:
                base_prof = CURRENCY_PROFILES.get(base, _DEFAULT_PROFILE)
                quote_prof = CURRENCY_PROFILES.get(quote, _DEFAULT_PROFILE)
                dxy_z = (base_prof.dxy_beta - quote_prof.dxy_beta) * zscores["dxy"]
                components.append((DXY_WEIGHT, dxy_z))

            if any(k in zscores for k in ("oil", "copper", "gold")):
                components.append((COMMODITY_WEIGHT, cross_asset_z))

            risk_available = "vix" in zscores or "credit" in zscores
            if risk_available:
                risk_z = self._compute_risk_component(base, quote, zscores)
                components.append((RISK_WEIGHT, risk_z))

            if "us10y" in zscores:
                base_prof = CURRENCY_PROFILES.get(base, _DEFAULT_PROFILE)
                quote_prof = CURRENCY_PROFILES.get(quote, _DEFAULT_PROFILE)
                yield_z = (base_prof.yield_beta - quote_prof.yield_beta) * zscores["us10y"]
                components.append((YIELD_WEIGHT, yield_z))

            # Renormalize weights
            total_weight = sum(w for w, _ in components)
            if total_weight > 0:
                composite = sum(w * z / total_weight for w, z in components)
            else:
                composite = 0.0

            score = float(np.clip(composite * SCALE_FACTOR, -MAX_SCORE, MAX_SCORE))
            new_cache[sym] = score

        with self._lock:
            self._pair_cache = new_cache
            self._cache_time = time.monotonic()

        n_cross = len(zscores)
        logger.info(
            "CarryScorer: refreshed %d pairs, %d/%d cross-asset z-scores available",
            len(new_cache),
            n_cross,
            len(CROSS_ASSET_TICKERS) + 1,  # +1 for credit composite
        )

    def _compute_cross_asset_component(
        self, base: str, quote: str, zscores: dict[str, float]
    ) -> float:
        """Commodity cross-asset momentum for one pair (oil + copper + gold)."""
        base_prof = CURRENCY_PROFILES.get(base, _DEFAULT_PROFILE)
        quote_prof = CURRENCY_PROFILES.get(quote, _DEFAULT_PROFILE)

        total = 0.0
        count = 0
        for driver, zscore_key in [
            ("oil_beta", "oil"),
            ("copper_beta", "copper"),
            ("gold_beta", "gold"),
        ]:
            if zscore_key in zscores:
                base_beta = getattr(base_prof, driver)
                quote_beta = getattr(quote_prof, driver)
                total += (base_beta - quote_beta) * zscores[zscore_key]
                count += 1

        return total / count if count > 0 else 0.0

    def _compute_risk_component(self, base: str, quote: str, zscores: dict[str, float]) -> float:
        """Risk sentiment component: VIX + credit spread."""
        base_prof = CURRENCY_PROFILES.get(base, _DEFAULT_PROFILE)
        quote_prof = CURRENCY_PROFILES.get(quote, _DEFAULT_PROFILE)
        risk_diff = base_prof.risk_beta - quote_prof.risk_beta

        total = 0.0
        count = 0
        if "vix" in zscores:
            total += risk_diff * zscores["vix"]
            count += 1
        if "credit" in zscores:
            total += risk_diff * zscores["credit"]
            count += 1

        return total / count if count > 0 else 0.0

    def _compute_credit_zscore(self, raw_data: dict[str, pd.DataFrame]) -> float | None:
        """Compute HYG/LQD ratio z-score (same as MacroScorer)."""
        if "hyg" not in raw_data or "lqd" not in raw_data:
            return None

        hyg_df = raw_data["hyg"]
        lqd_df = raw_data["lqd"]
        hyg_col = "Close" if "Close" in hyg_df.columns else "close"
        lqd_col = "Close" if "Close" in lqd_df.columns else "close"
        hyg_close = hyg_df[hyg_col]
        lqd_close = lqd_df[lqd_col]
        hyg_close, lqd_close = hyg_close.align(lqd_close, join="inner")

        if len(hyg_close) < ZSCORE_WINDOW or len(lqd_close) < ZSCORE_WINDOW:
            return None

        ratio = hyg_close / lqd_close
        z = _rolling_zscore(ratio, window=ZSCORE_WINDOW)
        return float(z.iloc[-1])

    def _check_rates_staleness(self) -> None:
        """Log WARNING if LAST_RATES_UPDATE is older than STALE_RATES_DAYS."""
        try:
            last_update = datetime.strptime(LAST_RATES_UPDATE, "%Y-%m-%d").replace(tzinfo=UTC)
            age_days = (datetime.now(tz=UTC) - last_update).days
            if age_days > STALE_RATES_DAYS:
                logger.warning(
                    "CarryScorer: central bank rates are %d days old (last update: %s). "
                    "Consider updating CENTRAL_BANK_RATES.",
                    age_days,
                    LAST_RATES_UPDATE,
                )
        except ValueError:
            logger.warning("CarryScorer: invalid LAST_RATES_UPDATE format: %s", LAST_RATES_UPDATE)


# =============================================================================
# Module-level singleton (lazy, same pattern as MacroScorer in unified_scorer)
# =============================================================================
_carry_scorer_instance: CarryScorer | None = None


def get_carry_scorer() -> CarryScorer:
    """Get or create the module-level CarryScorer singleton."""
    global _carry_scorer_instance
    if _carry_scorer_instance is None:
        _carry_scorer_instance = CarryScorer()
    return _carry_scorer_instance
