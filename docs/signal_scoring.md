# Signal Scoring System - Complete Reference

## Overview

The trading bot uses **UnifiedSignalScorer** to generate signals with scores from -100 to +100. This document explains the complete scoring algorithm.

---

## Score Components

### 1. Trend Score (Weight: 35% trending, 10% ranging)

**Indicators Used**:
- EMA fast (9), EMA medium (21), EMA trend (50)
- SMA short (20), SMA long (200)
- KAMA (Kaufman Adaptive Moving Average)

**Calculation**:
```python
trend_score = 0

# EMA alignment (+30 if all aligned)
if close > ema9 > ema21 > ema50:
    trend_score += 30  # Strong uptrend
elif close < ema9 < ema21 < ema50:
    trend_score -= 30  # Strong downtrend

# SMA position (+20 points)
if close > sma200:
    trend_score += 10
if close > sma20:
    trend_score += 10

# KAMA slope (+20 points)
kama_slope = (kama[i] - kama[i - 5]) / kama[i - 5]
if kama_slope > 0.01:  # 1% upward slope
    trend_score += 20
elif kama_slope < -0.01:
    trend_score -= 20

# Range: -50 to +50
```

---

### 2. Momentum Score (Weight: 30% trending, 20% ranging)

**Indicators Used**:
- RSI (Relative Strength Index)
- MACD (Moving Average Convergence Divergence)
- ROC (Rate of Change)

**Calculation**:
```python
momentum_score = 0

# RSI (+30 points)
if rsi < 30:  # Oversold
    momentum_score += 30
elif rsi > 70:  # Overbought
    momentum_score -= 30
elif rsi > 50:  # Mildly bullish
    momentum_score += 10
elif rsi < 50:  # Mildly bearish
    momentum_score -= 10

# MACD (+20 points)
macd_hist = macd - signal
if macd_hist > 0 and macd > 0:  # Bullish
    momentum_score += 20
elif macd_hist < 0 and macd < 0:  # Bearish
    momentum_score -= 20

# ROC (Rate of Change) (+20 points)
if roc > 2.0:  # Strong positive momentum
    momentum_score += 20
elif roc < -2.0:  # Strong negative momentum
    momentum_score -= 20

# Range: -70 to +70
```

---

### 3. Volume Score (Weight: 15% both)

**Indicators Used**:
- Volume vs average
- OBV (On-Balance Volume)

**Calculation**:
```python
volume_score = 0

# Volume confirmation (+25 points)
volume_avg = volume.rolling(21).mean()
if current_volume > volume_avg * 1.5:  # High volume
    volume_score += 25
elif current_volume < volume_avg * 0.5:  # Low volume (concern)
    volume_score -= 15

# OBV trend (+15 points)
obv_slope = (obv[i] - obv[i - 5]) / abs(obv[i - 5])
if obv_slope > 0.05:  # OBV rising
    volume_score += 15
elif obv_slope < -0.05:  # OBV falling
    volume_score -= 15

# Range: -30 to +40
```

---

### 4. Reversion Score (Weight: 5% trending, 20% ranging)

**Indicators Used**:
- RSI extremes
- Bollinger Bands position
- Distance from moving averages

**Calculation**:
```python
reversion_score = 0

# Bollinger Bands position (+30 points)
bb_position = (close - bb_lower) / (bb_upper - bb_lower)

if bb_position < 0.1:  # Near lower band (oversold)
    reversion_score += 30  # Expect bounce
elif bb_position > 0.9:  # Near upper band (overbought)
    reversion_score -= 30  # Expect pullback

# Distance from EMA50 (+20 points)
distance_from_ema = (close - ema50) / ema50

if distance_from_ema > 0.05:  # 5% above EMA
    reversion_score -= 20  # Overextended, expect pullback
elif distance_from_ema < -0.05:  # 5% below EMA
    reversion_score += 20  # Oversold, expect bounce

# Range: -50 to +50
```

---

### 5. Volatility Score (Weight: 15% trending, 35% ranging)

**Indicators Used**:
- ATR (Average True Range)
- Bollinger Bands width
- ADX (Average Directional Index)

**Calculation**:
```python
volatility_score = 0

# ADX (trend strength) (+25 points)
if adx > 40:  # Very strong trend
    volatility_score += 25
elif adx > 25:  # Moderate trend
    volatility_score += 15
elif adx < 15:  # Choppy market
    volatility_score -= 20

# Bollinger Band width (+15 points)
bb_width = (bb_upper - bb_lower) / bb_middle
if bb_width > historical_avg * 1.5:  # High volatility
    volatility_score -= 15  # Risky
elif bb_width < historical_avg * 0.5:  # Low volatility
    volatility_score += 15  # Breakout potential

# ATR percentile (+10 points)
atr_percentile = percentileofscore(atr_history, current_atr)
if atr_percentile < 30:  # Low volatility
    volatility_score += 10
elif atr_percentile > 70:  # High volatility
    volatility_score -= 10

# Range: -45 to +50
```

---

## Composite Score Calculation

### Weight Selection (ADX-based)

```python
adx = current_bar["adx"]

if adx > 30:  # Trending market
    weights = {
        "trend": 0.35,
        "momentum": 0.30,
        "volume": 0.15,
        "reversion": 0.05,  # Low weight in trends
        "volatility": 0.15,
    }
else:  # Ranging market (ADX <= 30)
    weights = {
        "trend": 0.10,  # Low weight in ranges
        "momentum": 0.20,
        "volume": 0.15,
        "reversion": 0.20,  # High weight in ranges
        "volatility": 0.35,  # Very high (volatility matters in choppy markets)
    }
```

### Weighted Composite

```python
composite_score = (
    trend_score * weights["trend"]
    + momentum_score * weights["momentum"]
    + volume_score * weights["volume"]
    + reversion_score * weights["reversion"]
    + volatility_score * weights["volatility"]
)

# Range: -100 to +100
```

---

## Adjustments & Filters

### Major Trend Filter

Penalizes counter-trend trades:

```python
# Calculate major trend (50-period EMA slope)
ema50_slope = (ema50[i] - ema50[i - 20]) / ema50[i - 20]
major_trend_up = ema50_slope > 0.001  # 0.1% upslope
major_trend_strength = abs(ema50_slope)

# Penalize counter-trend (-50%)
if major_trend_strength > 0.01:  # 1% slope
    if major_trend_up and composite_score < 0:  # Short in uptrend
        composite_score *= 0.5
    elif not major_trend_up and composite_score > 0:  # Long in downtrend
        composite_score *= 0.5

# Boost aligned trades (+15%)
if major_trend_strength > 0.02:  # 2% slope
    if (major_trend_up and composite_score > 0) or (not major_trend_up and composite_score < 0):
        composite_score *= 1.15
```

### Trendiness Adjustment

```python
# Calculate trendiness (0-100)
# Based on ADX, EMA alignment, price action consistency
trendiness = calculate_trendiness(df)

# Reduce score in choppy markets
if trendiness < 30:
    composite_score *= 0.6  # -40% in very choppy markets
elif trendiness < 40:
    composite_score *= 0.8  # -20% in moderately choppy
elif trendiness > 60:
    composite_score *= 1.1  # +10% in strong trends
```

### Efficiency Ratio Filter

Perry Kaufman's Efficiency Ratio filters choppy markets:

```python
# ER = |Total Price Change| / Sum(|Bar-to-Bar Changes|)
# Range: 0 to 1 (higher = stronger trend)

er = calculate_efficiency_ratio(close, period=10)

if er < 0.15:  # Very choppy
    composite_score *= 0.5  # -50% penalty
elif er < 0.20:  # Moderately choppy
    composite_score *= 0.7  # -30% penalty
elif er > 0.40:  # Strong trend
    composite_score *= 1.2  # +20% boost
```

---

## Signal Confidence Calculation

```python
# Confidence = Components agreeing with composite direction
component_scores = [trend_score, momentum_score, volume_score, reversion_score, volatility_score]

same_sign_count = 0
for score in component_scores:
    if np.sign(score) == np.sign(composite_score):
        same_sign_count += 1

confidence = same_sign_count / len(component_scores)

# Boost if score is extreme
if abs(composite_score) > 50:
    confidence = min(confidence * 1.2, 1.0)

# Range: 0.0 to 1.0
```

**Example**:
- All 5 components agree → 100% confidence
- 4 out of 5 agree → 80% confidence
- 3 out of 5 agree → 60% confidence

---

## Entry Quality Classification

Uses **both confidence and score**:

```python
if confidence >= 0.8 and abs(composite_score) >= 40:
    entry_quality = "EXCELLENT"
elif confidence >= 0.6 and abs(composite_score) >= 25:
    entry_quality = "GOOD"
elif confidence >= 0.4 or abs(composite_score) >= 15:
    entry_quality = "FAIR"
else:
    entry_quality = "POOR"
```

**vs config.yaml Quality Thresholds**:

| Context | EXCELLENT | GOOD | FAIR | POOR |
|---------|-----------|------|------|------|
| **UnifiedScorer** | Conf>=0.8 + Score>=40 | Conf>=0.6 + Score>=25 | Conf>=0.4 or Score>=15 | Below thresholds |
| **config.yaml** | Score >= 60 | Score >= 40 | Score >= 20 | Score < 20 |

---

## Signal Direction Classification

```python
if composite_score >= 40:
    direction = "STRONG_LONG"
elif composite_score >= 15:
    direction = "LONG"
elif composite_score <= -40:
    direction = "STRONG_SHORT"
elif composite_score <= -15:
    direction = "SHORT"
else:
    direction = "NEUTRAL"  # -14 to +14
```

---

## Portfolio-Specific Entry Criteria

All 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) use the UnifiedSignalScorer. AGGRESSIVE and REDDIT portfolios were eliminated 2026-01-22.

### CONSERVATIVE
- Quality: EXCELLENT or GOOD
- Score: > 45
- Filters: All defensive (regime, calendar, sector, no quantum)

### HYBRID
- Quality: EXCELLENT or GOOD
- Score: >= 45
- Uses: SMART entry filters (A3 volume, static R:R >= 1.2) + CARVER ATR+Kelly+Regime sizing

### SMART
- Quality: EXCELLENT or GOOD
- Score: > 45
- Uses: CON filters + A1-A5 enhancements

### CARVER
- Quality: EXCELLENT or GOOD
- Score: > 45
- Uses: ATR sizing + Half-Kelly + Regime filter

### MAX
- Quality: EXCELLENT or GOOD
- Score: >= 45
- Uses: CPCV-optimized params, 22 symbols, crypto-focused

### Shared Entry Filters (all portfolios)

All portfolios share these filters (applied in `src/core/entry_filters.py`):

| Filter | Purpose |
|--------|---------|
| `check_quality()` | EXCELLENT or GOOD required |
| `check_score()` | Score > threshold (40-45 by portfolio) |
| `check_neutral_guard()` | Block NEUTRAL signals |
| `check_risk_reward()` | R:R >= 1.2 |
| `check_efficiency_ratio()` | Perry Kaufman ER filter |
| `check_position_limits()` | Max 10 total, 9 stocks, 4 futures, etc. |
| `check_existing_position()` | No duplicate positions |
| `check_correlation()` | 0.70 stocks, 0.90 crypto |
| `check_commission_viable()` | Commission < threshold % of target (v3.78.0) |
| `check_symbol_performance()` | Auto-blacklist losing symbols (v3.78.0) |
| `check_daily_entry_limit()` | Max entries per day per portfolio (v3.78.0) |
| `check_leveraged_limit()` | Max leveraged ETF positions |
| `check_sector_limit()` | Max positions per sector |

---

## Macro Scorer (AUDUSD-FX)

The cross-asset macro scorer (`src/signals/macro_scorer.py`) applies a +/-20 additive modifier to the AUDUSD-FX signal score based on a composite z-score of:

- BHP Group price momentum (mining/commodities proxy)
- Copper futures momentum (global growth proxy)
- VIX level (risk sentiment)

This macro modifier is **only applied to AUDUSD-FX**, not to other symbols. It uses `run_with_timeout()` from `src/utils/timeout.py` to protect against yfinance hangs.

---

## Multi-Timeframe Adjustment (NOT CURRENTLY ACTIVE)

> **Status (2026-04-17)**: the multi-timeframe module was archived
> 2026-02-11 with zero production callers. The `multi_timeframe:`
> config block was also removed in v3.131.0 because the flag was
> dead code. Documented here only as design intent for backlog item
> BT-3 (feature restoration, ~3-5 days). The code below is the
> archived behavior that would be resurrected from
> `archive/src_unused_2026-02-11/indicators/multi_timeframe.py`.

Intended behavior when restored:

```python
# Check higher timeframe trend
mtf_trend = detect_trend(df_15m)  # For 5m base, check 15m

if mtf_trend == "BULLISH" and signal.direction == "long":
    signal.score *= 1.3  # +30% boost
elif mtf_trend == "BEARISH" and signal.direction == "long":
    signal.score *= 0.7  # -30% penalty
# Neutral trend: no adjustment (1.0x)
```

---

## Examples

### Example 1: Strong LONG Signal (EXCELLENT)

**Inputs**:
- Close: $150
- EMA9: $148, EMA21: $145, EMA50: $142
- SMA20: $146, SMA200: $135
- RSI: 65
- MACD: +2.5, Signal: +1.8, Hist: +0.7
- ADX: 35 (trending)
- Volume: 1.8x average
- Bollinger position: 0.75 (upper band)

**Calculation**:
```
Trend Score:
  EMA aligned: +30
  Close > SMA200: +10
  Close > SMA20: +10
  KAMA slope: +20
  ─────────
  Total: +70

Momentum Score:
  RSI 65 (>50): +10
  MACD hist > 0: +20
  ROC +3.5%: +20
  ─────────
  Total: +50

Volume Score:
  Volume 1.8x avg: +25
  OBV rising: +15
  ─────────
  Total: +40

Reversion Score:
  BB position 0.75: -15 (overextended)
  Distance from EMA: -10
  ─────────
  Total: -25

Volatility Score:
  ADX 35: +15 (strong trend)
  BB width normal: 0
  ATR low percentile: +10
  ─────────
  Total: +25

Composite (ADX=35, use trending weights):
  = 70×0.35 + 50×0.30 + 40×0.15 + (-25)×0.05 + 25×0.15
  = 24.5 + 15 + 6 - 1.25 + 3.75
  = 48 points

Adjustments:
  Major trend (EMA50 up): +15% → 48 × 1.15 = 55
  Trendiness (ADX=35, high): +10% → 55 × 1.10 = 61

Final Score: 61 (STRONG_LONG)

Confidence:
  Components agreeing: 4/5 (reversion disagrees)
  Confidence: 4/5 = 80%
  Boost (score >50): 80% × 1.2 = 96%

Entry Quality:
  Confidence 96% >= 0.8 AND Score 61 >= 40
  → EXCELLENT
```

---

### Example 2: Weak Signal (POOR)

**Inputs**:
- Close: $100
- Price between SMAs (choppy)
- RSI: 52 (neutral)
- MACD near zero
- ADX: 18 (low trend)
- Volume: 0.9x average (low)

**Calculation**:
```
Trend: +5 (mixed signals)
Momentum: +5 (RSI slightly bullish)
Volume: -15 (low volume concern)
Reversion: 0 (neutral)
Volatility: -20 (ADX low, choppy)

Composite (ADX=18, use ranging weights):
  = 5×0.10 + 5×0.20 + (-15)×0.15 + 0×0.20 + (-20)×0.35
  = 0.5 + 1 - 2.25 + 0 - 7
  = -7.75 points

Adjustments:
  Trendiness (ADX=18, low): -40% → -7.75 × 0.6 = -4.65
  ER (choppy): -30% → -4.65 × 0.7 = -3.26

Final Score: -3 (NEUTRAL)

Confidence:
  3/5 components agree with NEUTRAL (-14 to +14)
  Confidence: 60%

Entry Quality: POOR
  Confidence 60% < 0.8 and Score 3 < 15
```

**Result**: No entry (all portfolios require score > 30-40)

---

## Configuration

All scoring parameters in `config.yaml`:

```yaml
scoring:
  weights_trending:
    trend: 0.35
    momentum: 0.30
    volume: 0.15
    reversion: 0.05
    volatility: 0.15

  weights_ranging:
    trend: 0.10
    momentum: 0.20
    volume: 0.15
    reversion: 0.20  # Higher in ranging
    volatility: 0.35  # Much higher

  quality_excellent: 60  # Score >= 60
  quality_good: 40
  quality_fair: 20
```

**Note**: UnifiedScorer uses hybrid confidence+score logic internally. Config thresholds are score-only.

---

## Related Documentation

- `docs/portfolios.md` - Portfolio entry criteria
- `docs/configuration.md` - All indicator parameters
- `CLAUDE.md` - Score ranges and quality levels
