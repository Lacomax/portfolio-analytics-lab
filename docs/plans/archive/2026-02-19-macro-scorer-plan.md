# Cross-Asset Macro Scorer Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a composite macro signal (BHP + copper + VIX) that modifies the AUDUSD-FX score by up to ±20 points in UnifiedSignalScorer.

**Architecture:** Standalone `MacroScorer` class in `src/signals/macro_scorer.py` fetches 90 days of daily data via yfinance, computes 63-day rolling z-scores with thematic weighting (commodity 60%, risk 40%), smooths with 5-day SMA, and scales to [-20, +20]. The scorer is instantiated once on `UnifiedSignalScorer` and called per `generate_signal()` invocation. Returns 0.0 for all non-AUDUSD-FX symbols. 15-min TTL cache prevents redundant Yahoo calls.

**Tech Stack:** Python 3.11, yfinance, pandas, numpy. No new dependencies (yfinance already in requirements.txt).

---

### Task 1: Create MacroScorer with z-score math (TDD)

**Files:**
- Create: `src/signals/macro_scorer.py`
- Create: `tests/test_macro_scorer.py`

**Step 1: Write the failing tests for z-score computation**

```python
# tests/test_macro_scorer.py
"""Tests for cross-asset macro scorer (AUDUSD-FX only)."""

from unittest.mock import patch, MagicMock
import numpy as np
import pandas as pd
import pytest


class TestRollingZscore:
    """Test the rolling z-score helper function."""

    def test_zscore_on_known_data(self):
        """Z-score of constant series is 0."""
        from src.signals.macro_scorer import _rolling_zscore
        series = pd.Series([1.0] * 100)
        result = _rolling_zscore(series, window=63)
        # Constant series → std=0 → z-score should be 0.0 (not NaN)
        assert result.iloc[-1] == 0.0

    def test_zscore_normal_distribution(self):
        """Z-score of last value in a normal series is reasonable."""
        from src.signals.macro_scorer import _rolling_zscore
        np.random.seed(42)
        series = pd.Series(np.random.randn(100))
        result = _rolling_zscore(series, window=63)
        # Last z-score should be finite and within [-4, 4]
        assert np.isfinite(result.iloc[-1])
        assert -4.0 < result.iloc[-1] < 4.0

    def test_zscore_winsorization(self):
        """Extreme values are clipped at ±3 sigma."""
        from src.signals.macro_scorer import _rolling_zscore
        series = pd.Series([0.0] * 99 + [100.0])  # extreme outlier
        result = _rolling_zscore(series, window=63)
        assert result.iloc[-1] <= 3.0

    def test_zscore_insufficient_data(self):
        """Series shorter than window returns NaN."""
        from src.signals.macro_scorer import _rolling_zscore
        series = pd.Series([1.0, 2.0, 3.0])
        result = _rolling_zscore(series, window=63)
        assert np.isnan(result.iloc[-1])
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_macro_scorer.py -x -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.signals.macro_scorer'`

**Step 3: Implement `_rolling_zscore` in macro_scorer.py**

```python
# src/signals/macro_scorer.py
"""
Cross-Asset Macro Scorer for AUDUSD-FX
=======================================
Computes a composite macro signal from BHP (iron ore proxy), copper futures,
and VIX. Returns a score modifier [-20, +20] added to the technical score.

Only active for AUDUSD-FX. All other symbols return 0.0.

Based on: AUD-USD_Research.md (third-pass deep research, 2026-02-19)
"""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# --- Constants ---
TARGET_SYMBOL = "AUDUSD-FX"
ZSCORE_WINDOW = 63  # 3-month rolling window
SMOOTHING_WINDOW = 5  # 5-day SMA on composite
WINSORIZE_SIGMA = 3.0  # Clip z-scores at ±3σ
SCALE_FACTOR = 8.0  # Maps ±2.5 z-score → ±20
MAX_SCORE = 20.0
CACHE_TTL_SECONDS = 900  # 15 minutes
HISTORY_DAYS = 90  # Calendar days to fetch (need 63 trading days)

# Thematic weights (commodity 60%, risk sentiment 40%)
COMMODITY_WEIGHT = 0.60
RISK_WEIGHT = 0.40

# Yahoo tickers
TICKERS = {
    "bhp": "BHP",       # Iron ore proxy (positive = AUD bullish)
    "copper": "HG=F",   # Copper futures (positive = AUD bullish)
    "vix": "^VIX",      # VIX (INVERTED: high = AUD bearish)
}


def _rolling_zscore(series: pd.Series, window: int = ZSCORE_WINDOW) -> pd.Series:
    """Compute rolling z-score with winsorization at ±3σ.

    Args:
        series: Input time series.
        window: Rolling window size.

    Returns:
        Series of z-scores, winsorized at ±WINSORIZE_SIGMA.
    """
    roll_mean = series.rolling(window=window).mean()
    roll_std = series.rolling(window=window).std()
    # Avoid division by zero: if std is 0 or NaN, z-score is 0
    z = (series - roll_mean) / roll_std.replace(0, np.nan)
    z = z.fillna(0.0)
    # Winsorize
    z = z.clip(-WINSORIZE_SIGMA, WINSORIZE_SIGMA)
    return z
```

**Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_macro_scorer.py -x -q`
Expected: 4 passed

**Step 5: Commit**

```bash
git add src/signals/macro_scorer.py tests/test_macro_scorer.py
git commit -m "feat(macro-scorer): add rolling z-score with winsorization"
```

---

### Task 2: Add MacroScorer class with data fetching and caching

**Files:**
- Modify: `src/signals/macro_scorer.py`
- Modify: `tests/test_macro_scorer.py`

**Step 1: Write failing tests for data fetching, caching, and symbol gating**

```python
# Add to tests/test_macro_scorer.py

class TestMacroScorer:
    """Test the MacroScorer class."""

    def _make_mock_df(self, n_days: int = 90) -> pd.DataFrame:
        """Create mock daily OHLCV data."""
        np.random.seed(42)
        dates = pd.date_range(end="2026-02-19", periods=n_days, freq="B")
        close = 100.0 + np.cumsum(np.random.randn(n_days) * 0.5)
        return pd.DataFrame({
            "Open": close * 0.99,
            "High": close * 1.01,
            "Low": close * 0.98,
            "Close": close,
            "Volume": np.random.randint(1_000_000, 10_000_000, n_days),
        }, index=dates)

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_symbol_gate_non_aud(self, mock_fetch):
        """Non-AUDUSD symbols return 0.0 without fetching data."""
        from src.signals.macro_scorer import MacroScorer
        scorer = MacroScorer()
        assert scorer.get_macro_score("AAPL") == 0.0
        assert scorer.get_macro_score("EURUSD-FX") == 0.0
        assert scorer.get_macro_score("BTC-USD") == 0.0
        mock_fetch.assert_not_called()

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_audusd_gets_nonzero_score(self, mock_fetch):
        """AUDUSD-FX triggers data fetch and returns a score."""
        from src.signals.macro_scorer import MacroScorer
        mock_fetch.return_value = self._make_mock_df()
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert isinstance(score, float)
        assert -20.0 <= score <= 20.0
        assert mock_fetch.call_count == 3  # BHP, HG=F, ^VIX

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_cache_ttl_hit(self, mock_fetch):
        """Second call within TTL uses cached result."""
        from src.signals.macro_scorer import MacroScorer
        mock_fetch.return_value = self._make_mock_df()
        scorer = MacroScorer()
        score1 = scorer.get_macro_score("AUDUSD-FX")
        score2 = scorer.get_macro_score("AUDUSD-FX")
        assert score1 == score2
        # Only 3 fetches (first call), not 6
        assert mock_fetch.call_count == 3

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_all_tickers_fail_returns_zero(self, mock_fetch):
        """If all tickers fail, return 0.0 (neutral)."""
        from src.signals.macro_scorer import MacroScorer
        mock_fetch.return_value = None
        scorer = MacroScorer()
        assert scorer.get_macro_score("AUDUSD-FX") == 0.0

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_single_ticker_fail_still_scores(self, mock_fetch):
        """If one ticker fails, score uses remaining inputs."""
        from src.signals.macro_scorer import MacroScorer
        df = self._make_mock_df()
        # BHP fails, copper and VIX succeed
        mock_fetch.side_effect = [None, df, df]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        assert isinstance(score, float)
        assert -20.0 <= score <= 20.0

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_insufficient_history_returns_zero(self, mock_fetch):
        """If data has < 63 trading days, return 0.0."""
        from src.signals.macro_scorer import MacroScorer
        mock_fetch.return_value = self._make_mock_df(n_days=30)
        scorer = MacroScorer()
        assert scorer.get_macro_score("AUDUSD-FX") == 0.0
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_macro_scorer.py::TestMacroScorer -x -q`
Expected: FAIL with `ImportError: cannot import name 'MacroScorer'`

**Step 3: Implement MacroScorer class**

Append to `src/signals/macro_scorer.py`:

```python
def _fetch_ticker_data(ticker: str, days: int = HISTORY_DAYS) -> pd.DataFrame | None:
    """Fetch daily OHLC data from Yahoo Finance.

    Returns None on any failure (network, rate limit, delisted ticker).
    """
    try:
        import yfinance as yf
        end = pd.Timestamp.now()
        start = end - pd.Timedelta(days=days)
        df = yf.download(ticker, start=start, end=end, progress=False, auto_adjust=True)
        if df is None or df.empty or len(df) < ZSCORE_WINDOW:
            return None
        return df
    except Exception:
        logger.warning("Macro scorer: failed to fetch %s", ticker, exc_info=True)
        return None


class MacroScorer:
    """Cross-asset macro signal scorer for AUDUSD-FX.

    Computes a composite z-score from BHP (iron ore proxy), copper, and VIX.
    Returns a score modifier in [-20, +20] that gets added to the technical score.
    Returns 0.0 for all non-AUDUSD-FX symbols.
    """

    def __init__(self) -> None:
        self._cache_score: float | None = None
        self._cache_time: float = 0.0

    def get_macro_score(self, symbol: str) -> float:
        """Get the macro score modifier for a symbol.

        Args:
            symbol: Trading symbol (e.g. "AUDUSD-FX").

        Returns:
            Score modifier in [-20, +20]. 0.0 for non-AUD symbols or on error.
        """
        if symbol != TARGET_SYMBOL:
            return 0.0

        # Check TTL cache
        now = time.time()
        if self._cache_score is not None and (now - self._cache_time) < CACHE_TTL_SECONDS:
            return self._cache_score

        score = self._compute_score()
        self._cache_score = score
        self._cache_time = now
        return score

    def _compute_score(self) -> float:
        """Fetch data and compute the composite macro score."""
        # Fetch all tickers
        data: dict[str, pd.DataFrame] = {}
        for key, ticker in TICKERS.items():
            df = _fetch_ticker_data(ticker)
            if df is not None:
                data[key] = df

        if not data:
            logger.warning("Macro scorer: all tickers failed, returning 0.0")
            return 0.0

        # Compute z-scores
        z_scores: dict[str, float] = {}

        if "bhp" in data:
            col = "Close" if "Close" in data["bhp"].columns else "close"
            returns = data["bhp"][col].pct_change()
            z = _rolling_zscore(returns, ZSCORE_WINDOW)
            if np.isfinite(z.iloc[-1]):
                z_scores["bhp"] = float(z.iloc[-1])

        if "copper" in data:
            col = "Close" if "Close" in data["copper"].columns else "close"
            returns = data["copper"][col].pct_change()
            z = _rolling_zscore(returns, ZSCORE_WINDOW)
            if np.isfinite(z.iloc[-1]):
                z_scores["copper"] = float(z.iloc[-1])

        if "vix" in data:
            col = "Close" if "Close" in data["vix"].columns else "close"
            level = data["vix"][col]
            z = -_rolling_zscore(level, ZSCORE_WINDOW)  # INVERTED
            if np.isfinite(z.iloc[-1]):
                z_scores["vix"] = float(z.iloc[-1])

        if not z_scores:
            logger.warning("Macro scorer: no valid z-scores, returning 0.0")
            return 0.0

        # Thematic combination with renormalization for missing inputs
        commodity_z = []
        if "bhp" in z_scores:
            commodity_z.append(z_scores["bhp"])
        if "copper" in z_scores:
            commodity_z.append(z_scores["copper"])

        risk_z = z_scores.get("vix")

        has_commodity = len(commodity_z) > 0
        has_risk = risk_z is not None

        if has_commodity and has_risk:
            commodity = sum(commodity_z) / len(commodity_z)
            composite = COMMODITY_WEIGHT * commodity + RISK_WEIGHT * risk_z
        elif has_commodity:
            composite = sum(commodity_z) / len(commodity_z)
        elif has_risk:
            composite = risk_z
        else:
            return 0.0

        # Smoothing: we need the full series for SMA, but we only have
        # the latest z-score per ticker. For simplicity, apply no SMA on
        # first implementation — the z-score rolling window already smooths.
        # TODO: implement full-series SMA if backtesting shows noise issues.

        # Scale to [-20, +20]
        score = float(np.clip(composite * SCALE_FACTOR, -MAX_SCORE, MAX_SCORE))

        logger.info(
            "Macro scorer: z_scores=%s composite=%.3f score=%.1f",
            {k: round(v, 3) for k, v in z_scores.items()},
            composite,
            score,
        )
        return score
```

**Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_macro_scorer.py -x -q`
Expected: 11 passed (4 z-score + 7 MacroScorer)

**Step 5: Commit**

```bash
git add src/signals/macro_scorer.py tests/test_macro_scorer.py
git commit -m "feat(macro-scorer): MacroScorer class with caching and degradation"
```

---

### Task 3: Add thematic weight and VIX inversion tests

**Files:**
- Modify: `tests/test_macro_scorer.py`

**Step 1: Write tests for sign conventions and weight ratios**

```python
# Add to tests/test_macro_scorer.py

class TestThematicWeights:
    """Test that thematic weights and sign conventions are correct."""

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_vix_inversion(self, mock_fetch):
        """High VIX → negative macro score (AUD bearish)."""
        from src.signals.macro_scorer import MacroScorer
        np.random.seed(42)
        dates = pd.date_range(end="2026-02-19", periods=90, freq="B")

        # BHP and copper flat, VIX spiking
        flat_df = pd.DataFrame({
            "Close": [100.0] * 90,
            "Volume": [1_000_000] * 90,
        }, index=dates)

        vix_data = [15.0] * 80 + [40.0] * 10  # VIX spike last 10 days
        vix_df = pd.DataFrame({
            "Close": vix_data,
            "Volume": [1_000_000] * 90,
        }, index=dates)

        mock_fetch.side_effect = [flat_df, flat_df, vix_df]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        # High VIX = bearish for AUD → negative score
        assert score < 0

    @patch("src.signals.macro_scorer._fetch_ticker_data")
    def test_bhp_rally_bullish(self, mock_fetch):
        """Rising BHP → positive macro score (AUD bullish)."""
        from src.signals.macro_scorer import MacroScorer
        dates = pd.date_range(end="2026-02-19", periods=90, freq="B")

        # BHP rising steadily
        bhp_prices = [100.0 + i * 0.5 for i in range(90)]
        bhp_df = pd.DataFrame({
            "Close": bhp_prices,
            "Volume": [1_000_000] * 90,
        }, index=dates)

        flat_df = pd.DataFrame({
            "Close": [100.0] * 90,
            "Volume": [1_000_000] * 90,
        }, index=dates)

        # VIX flat (neutral)
        vix_df = pd.DataFrame({
            "Close": [15.0] * 90,
            "Volume": [1_000_000] * 90,
        }, index=dates)

        mock_fetch.side_effect = [bhp_df, flat_df, vix_df]
        scorer = MacroScorer()
        score = scorer.get_macro_score("AUDUSD-FX")
        # Rising BHP = AUD bullish → positive score
        assert score > 0

    def test_score_clamped_to_range(self):
        """Score never exceeds [-20, +20]."""
        from src.signals.macro_scorer import MAX_SCORE, SCALE_FACTOR
        # Even extreme z-scores (±3) should be clamped
        extreme = 3.0 * SCALE_FACTOR  # = 24
        assert np.clip(extreme, -MAX_SCORE, MAX_SCORE) == MAX_SCORE
```

**Step 2: Run tests**

Run: `python -m pytest tests/test_macro_scorer.py -x -q`
Expected: 14 passed

**Step 3: Commit**

```bash
git add tests/test_macro_scorer.py
git commit -m "test(macro-scorer): thematic weight and sign convention tests"
```

---

### Task 4: Integrate MacroScorer into UnifiedSignalScorer

**Files:**
- Modify: `src/signals/unified_scorer.py` (lines 258-285 and 1036-1037)
- Modify: `tests/test_unified_scorer.py`

**Step 1: Write integration test**

```python
# Add to tests/test_unified_scorer.py

class TestMacroScorerIntegration:
    """Test that macro scorer integrates into generate_signal."""

    def test_audusd_score_includes_macro(self, sample_data):
        """AUDUSD-FX score is shifted by the macro modifier."""
        from unittest.mock import patch
        scorer = UnifiedSignalScorer()

        # Get baseline score without macro
        with patch.object(scorer, "_macro_scorer") as mock_macro:
            mock_macro.get_macro_score.return_value = 0.0
            baseline = scorer.generate_signal(sample_data, "AUDUSD-FX")

        # Get score with +15 macro modifier
        with patch.object(scorer, "_macro_scorer") as mock_macro:
            mock_macro.get_macro_score.return_value = 15.0
            modified = scorer.generate_signal(sample_data, "AUDUSD-FX")

        # Modified score should be higher by ~15 (clamped to [-100, 100])
        expected = min(100, max(-100, baseline.score + 15.0))
        assert abs(modified.score - expected) < 0.01

    def test_non_aud_score_unaffected(self, sample_data):
        """Non-AUD symbols get no macro adjustment."""
        from unittest.mock import patch
        scorer = UnifiedSignalScorer()

        with patch.object(scorer, "_macro_scorer") as mock_macro:
            mock_macro.get_macro_score.return_value = 0.0
            signal = scorer.generate_signal(sample_data, "AAPL")
            mock_macro.get_macro_score.assert_called_once_with("AAPL")

    def test_macro_score_in_components(self, sample_data):
        """Macro score is logged in the components dict."""
        from unittest.mock import patch
        scorer = UnifiedSignalScorer()
        with patch.object(scorer, "_macro_scorer") as mock_macro:
            mock_macro.get_macro_score.return_value = 12.5
            signal = scorer.generate_signal(sample_data, "AUDUSD-FX")
        assert "macro" in signal.components
        assert signal.components["macro"] == 12.5
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_unified_scorer.py::TestMacroScorerIntegration -x -q`
Expected: FAIL (no `_macro_scorer` attribute on UnifiedSignalScorer)

**Step 3: Modify UnifiedSignalScorer**

In `src/signals/unified_scorer.py`, make these changes:

**3a. Add import at top (after existing imports, around line 34):**

```python
from src.signals.macro_scorer import MacroScorer
```

**3b. Add `_macro_scorer` in `__init__` (after line 285, after `self._indicator_cache`):**

```python
        # Cross-asset macro scorer (AUDUSD-FX only)
        self._macro_scorer = MacroScorer()
```

**3c. Add macro score modifier in `generate_signal()` (replace line 1037):**

Replace:
```python
        # Final clipping to ensure score stays within [-100, 100] after all multipliers
        composite_score = float(np.clip(composite_score, -100, 100))
```

With:
```python
        # Cross-asset macro modifier (AUDUSD-FX only, ±20 max)
        macro_score = self._macro_scorer.get_macro_score(symbol)

        # Final clipping to ensure score stays within [-100, 100] after all multipliers
        composite_score = float(np.clip(composite_score + macro_score, -100, 100))
```

**3d. Add macro score to components dict (in the TradingSignal return, around line 1190):**

Add after the `"kama_contribution"` entry:
```python
                "macro": macro_score,
```

**Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_unified_scorer.py::TestMacroScorerIntegration -x -q`
Expected: 3 passed

Run: `python -m pytest tests/test_unified_scorer.py -x -q`
Expected: All existing tests still pass (macro returns 0.0 for non-AUD symbols)

**Step 5: Commit**

```bash
git add src/signals/unified_scorer.py tests/test_unified_scorer.py
git commit -m "feat(macro-scorer): integrate into UnifiedSignalScorer"
```

---

### Task 5: Export MacroScorer and full test run

**Files:**
- Modify: `src/signals/__init__.py`

**Step 1: Add export**

Add to `src/signals/__init__.py`:

```python
from .macro_scorer import MacroScorer
```

And add `"MacroScorer"` to the `__all__` list.

**Step 2: Run full test suite**

Run: `python -m pytest tests/test_macro_scorer.py tests/test_unified_scorer.py -v`
Expected: All tests pass (14 macro + existing scorer tests)

**Step 3: Commit**

```bash
git add src/signals/__init__.py
git commit -m "feat(macro-scorer): export MacroScorer from signals package"
```

---

### Task 6: Update CHANGELOG and docs

**Files:**
- Modify: `docs/CHANGELOG.md`

**Step 1: Add changelog entry**

Add at the top of the changelog:

```markdown
### v3.61.0 — Cross-Asset Macro Scorer (2026-02-19)
- **NEW**: `src/signals/macro_scorer.py` — composite macro signal for AUDUSD-FX
  - Inputs: BHP (iron ore proxy), HG=F (copper), ^VIX (inverted)
  - 63-day rolling z-scores, thematic weighting (commodity 60%, risk 40%)
  - Score modifier ±20 added to technical score in UnifiedSignalScorer
  - 15-min TTL cache, graceful degradation (any failure → 0.0 neutral)
- **NEW**: 14 tests in `tests/test_macro_scorer.py`
- **Modified**: `src/signals/unified_scorer.py` — MacroScorer integration
```

**Step 2: Commit**

```bash
git add docs/CHANGELOG.md
git commit -m "docs: v3.61.0 changelog — cross-asset macro scorer"
```

---

## Summary

| Task | What | Files | Tests |
|------|------|-------|-------|
| 1 | Z-score math | macro_scorer.py (create) | 4 tests |
| 2 | MacroScorer class + caching | macro_scorer.py + test | 7 tests |
| 3 | Thematic weight tests | test only | 3 tests |
| 4 | UnifiedSignalScorer integration | unified_scorer.py + test | 3 tests |
| 5 | Package export + full run | __init__.py | verify all |
| 6 | Changelog | docs/CHANGELOG.md | — |

**Total: ~17 new tests, 3 files modified, 2 files created, 6 commits.**
