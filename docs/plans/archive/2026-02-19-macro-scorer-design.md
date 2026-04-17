# Cross-Asset Macro Scorer for AUDUSD-FX

**Date**: 2026-02-19
**Status**: Approved
**Approach**: Standalone macro module (Approach A)

## Goal

Add a composite macro signal (iron ore proxy + copper + VIX) that produces a score modifier (-20 to +20) for AUDUSD-FX only, fetched live per scan cycle, added to the existing technical score in UnifiedSignalScorer.

## Research Basis

From `AUD-USD_Research.md` (third-pass deep research):
- Iron ore spot has r=0.76 correlation with AUD/USD
- Composite macro signals predict AUD direction 52.9-54.3% of months (Macrosynergy)
- Thematic grouping (commodity + risk sentiment) is more robust than flat weighting
- 63-day rolling z-scores with winsorization at +/-3 sigma is the institutional standard

## Data Layer

| Input | Yahoo Ticker | Sign Convention | Rationale |
|-------|-------------|-----------------|-----------|
| Iron ore proxy | `BHP` | Positive (BHP up = AUD bullish) | r~0.85 with iron ore spot |
| Copper | `HG=F` | Positive (copper up = AUD bullish) | Global demand / risk-on |
| VIX | `^VIX` | **Inverted** (VIX up = AUD bearish) | Risk-off = AUD weakness |

- Fetch via `yfinance.download()` for 90 calendar days of daily OHLC
- TTL cache: 15 minutes (macro data doesn't change at 5-min granularity)
- Graceful degradation: any ticker failure returns 0.0 (neutral)

## Signal Computation

1. **Daily returns**: `pct_change()` for BHP and copper; raw level for VIX
2. **Rolling z-scores**: 63-day window, winsorized at +/-3 sigma
   - `z_bhp = rolling_zscore(bhp_returns, 63)` (positive = AUD bullish)
   - `z_copper = rolling_zscore(copper_returns, 63)` (positive = AUD bullish)
   - `z_vix = -rolling_zscore(vix_level, 63)` (inverted: high VIX = bearish)
3. **Thematic combination**:
   - Commodity theme (60%): `0.5 * z_bhp + 0.5 * z_copper`
   - Risk sentiment (40%): `z_vix` (inverted)
   - Raw composite: `0.60 * commodity + 0.40 * risk`
4. **Smoothing**: 5-day SMA on the composite
5. **Scaling**: `clamp(smoothed * 8.0, -20, +20)` maps +/-2.5 z-score to +/-20

## Integration

Score modifier added in `UnifiedSignalScorer.generate_signal()` after technical score computation:

```python
raw_score = ...  # existing technical score (-100 to +100)
macro_score = self._macro_scorer.get_macro_score(symbol)  # 0.0 for non-AUD
raw_score += macro_score
final_score = max(-100, min(100, raw_score))
```

- `MacroScorer` instance lives on `UnifiedSignalScorer` (created once, reused)
- Macro score logged in signal dict for debugging (v4_decisions.jsonl, /signals)
- Symbol gate: `if symbol != "AUDUSD-FX": return 0.0`

## Files Changed

| File | Change |
|------|--------|
| `src/signals/macro_scorer.py` | **NEW** (~150 LOC) - MacroScorer class |
| `src/signals/unified_scorer.py` | Import MacroScorer, call get_macro_score(), log result |
| `src/signals/__init__.py` | Export MacroScorer |
| `tests/test_macro_scorer.py` | **NEW** (~25-30 tests) |
| `tests/test_unified_scorer.py` | Add AUDUSD-FX macro adjustment test |

## NOT Changed

- `config.yaml` (no new tunable constants)
- `src/core/` (stays pure, no I/O)
- Entry filters, position sizer, exit engine
- Any of the 5 portfolio strategies

## Error Handling

1. Yahoo fetch failure (timeout, rate limit): return 0.0, log warning once
2. Insufficient history (<63 days): return 0.0
3. NaN in any z-score: renormalize remaining components
4. First-call latency: ~0.5s extra (3 Yahoo downloads), cached after

## Test Plan

| Category | Tests |
|----------|-------|
| Z-score math | Correct z-score on known data, winsorization, zero-variance |
| Thematic weights | 60/40 split, sign conventions (VIX inverted) |
| Caching | TTL hit/miss behavior |
| Graceful degradation | Single/all ticker failure, partial data |
| Symbol gating | AUDUSD-FX gets score, all others get 0.0 |
| Integration | UnifiedSignalScorer output shift matches macro amount |
