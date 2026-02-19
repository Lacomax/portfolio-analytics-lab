# Magic Numbers Audit - 2026-01-31

This document catalogs magic numbers (hardcoded values) found in critical trading files.
For each magic number, we note whether it should be moved to config.yaml or is context-specific.

## Status Legend
- **CONFIG**: Should be migrated to config.yaml
- **CONTEXT**: Context-specific, needs inline comment explaining meaning
- **OK**: Already documented or loaded from config

---

## 1. paper_trader_v3.py

### Already Config-Driven (OK)
The following are correctly loaded from `config.yaml`:
- Position limits (MAX_POSITIONS, MAX_STOCK_POSITIONS, etc.)
- Entry thresholds (CONSERVATIVE_MIN_SCORE, HYBRID_MIN_SCORE, etc.)
- Exit settings (BREAKEVEN_PCT, ATR_TRAIL_*)
- Timing settings (REOPEN_COOLDOWN_MINUTES, etc.)
- Indicator periods (VOLUME_AVG_BARS, MIN_TREND_BARS, etc.)

### Magic Numbers Found

| Line | Value | Context | Status | Recommended Action |
|------|-------|---------|--------|-------------------|
| 459 | `0.0001` | FLOAT_EPSILON for floating point comparisons | OK | Already documented |
| 1174 | `0.01` | 1% tolerance for equity validation | CONTEXT | Add comment |
| 2122 | `0.02` | 2% ATR fallback when ATR unavailable | CONTEXT | Add comment |
| 2127-2128 | `2.0`, `3.0` | Stop/target multipliers for cached signals | CONFIG | Move to config.yaml |
| 2245 | `2000.0` | Typical retail trade size for slippage model | CONTEXT | Add comment |
| 2267 | `0.0001` | Quadratic slippage impact factor | CONTEXT | Add comment |
| 2284 | `0.0001` | Quadratic slippage impact factor (duplicate) | CONTEXT | Add comment |
| 2802 | `9.5`, `16.0` | US market hours (9:30 AM - 4:00 PM ET) | CONTEXT | Add comment |
| 2822 | `15.833`, `16.0` | EOD close period (3:50 PM - 4:00 PM ET) | CONTEXT | Add comment |
| 2750-2755 | `30.0` | VIX fail-close fallback value | CONFIG | Move to config.yaml |
| 2960 | `0.01` | Minimum crypto shares | CONTEXT | Add comment |
| 3296 | `0.75` | SMART position sizing for GOOD score | OK | From config |
| 3300 | `0.25` | SMART position sizing for POOR score | OK | From config |
| 4101 | `0.98` | 98% of cash available (2% buffer for commission) | CONTEXT | Add comment |
| 4108 | `0.01` | Minimum crypto shares | CONTEXT | Add comment |
| 4454 | `0.02` | 2% fallback trailing when ATR unavailable | CONTEXT | Add comment |
| 4513 | `2` | Partial exit closes 50% of position (shares/2) | CONFIG | Move to config.yaml |

### VIX Threshold Magic Numbers
| Line | Value | Context | Status |
|------|-------|---------|--------|
| 1665-1668 | `25`, `15` | VIX thresholds for dynamic R:R | OK | From config.yaml |
| 2762-2764 | `30`, `25` | VIX thresholds for position sizing | OK | From config.yaml |
| 3416-3418 | `25`, `15` | VIX thresholds for MAX portfolio R:R | OK | From config.yaml |

---

## 2. paper_trader_v4.py

### Already Config-Driven (OK)
Similar to V3, most values are loaded from `config.yaml` or `TradingConfig`.

### Magic Numbers Found

| Line | Value | Context | Status | Recommended Action |
|------|-------|---------|--------|-------------------|
| 119 | `5 * 1024 * 1024` | 5MB log file default | OK | Matches config |
| 283 | `0.0001` | FLOAT_EPSILON | OK | Already documented |
| 620 | `5` | max_consecutive_errors | CONFIG | Move to config.yaml |
| 993 | `0.01` | 1% equity tolerance for validation | CONTEXT | Add comment |

---

## 3. src/signals/unified_scorer.py

### Already Config-Driven (OK)
The following are correctly loaded from `config.yaml`:
- Indicator periods (EMA, MACD, RSI, ATR, BB, ROC, etc.)
- Score weights (weights_trending, weights_ranging)
- Multipliers (OBV, trend, choppiness, volatility stops)
- ADX trend threshold

### Magic Numbers Found (Scoring Component Weights)

| Line | Value | Context | Status | Recommended Action |
|------|-------|---------|--------|-------------------|
| 444 | `100` | Max indicator cache size | CONFIG | Move to config.yaml |
| 522-534 | `30`, `12` | EMA alignment contribution to trend score | CONTEXT | Document score breakdown |
| 541-560 | `15`, `10`, `5` | KAMA contribution to trend score | CONTEXT | Document score breakdown |
| 567-576 | `25`, `8`, `15` | ADX contribution to trend score | CONTEXT | Document score breakdown |
| 589 | `8` | EMA distance multiplier | CONTEXT | Document score breakdown |
| 616-628 | `70`, `30`, `35`, `20` | RSI thresholds and score mapping | CONTEXT | Standard TA values |
| 638 | `100` | MACD score normalization | CONTEXT | Maps to -35/+35 max |
| 646 | `10` | ROC score multiplier | CONTEXT | Document score breakdown |
| 691-696 | `30`, `0.5`, `80`, `60` | Bollinger band score calculation | CONTEXT | Document score breakdown |
| 699-704 | `75`, `25`, `1.2`, `0.8` | Volatility regime thresholds | CONFIG | Move to config.yaml |
| 747-749 | `50`, `1.2`, `25` | Volume confirmation scores | CONTEXT | Document score breakdown |
| 793-801 | `0.9`, `50`, `500`, `30` | Mean reversion score calculation | CONTEXT | Document score breakdown |
| 806 | `1.3` | RSI confirmation amplifier | CONFIG | Move to config.yaml |
| 911 | `0.1` | Minimum major trend strength | CONFIG | Move to config.yaml |
| 920 | `0.2` | Trend strength for alignment boost | CONFIG | Move to config.yaml |
| 931-937 | `30`, `40`, `60` | Trendiness thresholds | OK | Matches multiplier config |
| 944-951 | `40`, `15`, `-40`, `-15` | Direction score thresholds | OK | Documented in module docstring |
| 963-964 | `50`, `1.2` | Extreme score confidence boost | CONFIG | Move to config.yaml |
| 967-974 | `0.8`, `40`, `0.6`, `25`, `0.4`, `15` | Entry quality thresholds | CONFIG | Move to config.yaml |
| 977 | `0.02` | ATR fallback (2% of price) | CONTEXT | Industry standard fallback |
| 996-997 | `20` | Minimum score for trend/momentum boost | CONFIG | Move to config.yaml |
| 1011 | `2.5`, `0.02` | Minimum stop distance (2.5x ATR or 2%) | CONFIG | Move to config.yaml |
| 1143-1158 | `85`, `70`, `30`, `0.5`, `0.7`, `1.0`, `1.2` | Volatility regime thresholds | CONFIG | Move to config.yaml |
| 1164 | `20` | Minimum absolute score for scan | CONFIG | Function parameter default |
| 1197 | `45` | Days to fetch for 4h interval | CONTEXT | Document bar calculation |
| 1205 | `100` | Minimum bars required for signal | OK | Uses MIN_BARS_REQUIRED |

---

## Summary of Recommended Changes

### High Priority (Move to config.yaml)
1. **Volatility regime thresholds**: `85/70/30` and multipliers `0.5/0.7/1.0/1.2`
2. **Entry quality thresholds**: `0.8/40`, `0.6/25`, `0.4/15`
3. **Confidence boost thresholds**: `50` score, `1.2` multiplier
4. **Minimum stop distance**: `2.5x ATR`, `2%` minimum
5. **Max indicator cache size**: `100`
6. **VIX fail-close fallback**: `30.0`
7. **RSI confirmation amplifier**: `1.3`
8. **Trend strength thresholds**: `0.1`, `0.2`

### Medium Priority (Add Inline Comments)
1. **Market hours constants**: Document `9.5-16.0` as 9:30 AM - 4:00 PM ET
2. **EOD close period**: Document `15.833-16.0` as 3:50 PM - 4:00 PM ET
3. **Slippage model**: Document `2000.0` typical trade size and `0.0001` quadratic factor
4. **ATR fallback**: Document `0.02` (2%) as industry standard fallback
5. **Cache recalculation multipliers**: Document `2.0/3.0` as matching unified_scorer
6. **Equity tolerance**: Document `0.01` (1%) for integrity validation
7. **Commission buffer**: Document `0.98` (2% buffer) for cash allocation

### Low Priority (Already Acceptable)
1. Score component weights in unified_scorer.py (complex scoring system, documented in module docstring)
2. FLOAT_EPSILON (standard floating point comparison tolerance)
3. Values already loaded from config.yaml with fallbacks

---

## Proposed config.yaml Additions

```yaml
# Add to scoring section
scoring:
  # Volatility regime classification (ATR percentile thresholds)
  volatility_regimes:
    extreme_percentile: 85
    high_percentile: 70
    low_percentile: 30
    extreme_size_mult: 0.5
    high_size_mult: 0.7
    normal_size_mult: 1.0
    low_size_mult: 1.2

  # Entry quality classification
  entry_quality:
    excellent_confidence: 0.8
    excellent_score: 40
    good_confidence: 0.6
    good_score: 25
    fair_confidence: 0.4
    fair_score: 15

  # Confidence boost settings
  confidence_boost:
    extreme_score_threshold: 50
    extreme_score_multiplier: 1.2
    trend_momentum_min_score: 20
    trend_momentum_multiplier: 1.15

  # Minimum stop distance
  min_stop:
    atr_multiplier: 2.5
    price_pct: 0.02

  # Trend strength thresholds
  trend_strength:
    min_for_penalty: 0.1
    min_for_boost: 0.2

  # RSI confirmation
  rsi_confirm_amplifier: 1.3

# Add to indicators section
indicators:
  cache_max_size: 100

# Add to risk section
risk:
  vix_fail_close_fallback: 30.0
```

---

## Notes

1. **Scoring weights**: The unified_scorer.py has many magic numbers for score calculation.
   These are intentional design choices for the scoring algorithm. Moving all to config
   would make the system over-configurable. Document in code comments instead.

2. **Standard TA values**: RSI 70/30 overbought/oversold, etc. are industry standards.
   These can remain hardcoded but should have comments explaining their meaning.

3. **Performance constants**: Cache sizes, batch timeouts, etc. are operational
   and less critical than trading logic constants.
