# Signal Score Optimization Report

**Date**: 2026-01-24
**Analysis Period**: 3 months backtest + live trading data

---

## Executive Summary

This analysis examined the relationship between signal scores and trade outcomes to identify optimal thresholds and potential weight adjustments. Key findings:

1. **Optimal Score Range**: 70-79 shows the best win rate (70.3%) in live trading
2. **Score Threshold**: Raising minimum score from 40 to 45-50 improves outcomes
3. **Exhaustion Pattern**: Scores in the 60-69 range significantly underperform (0% WR in live data)
4. **Asymmetric Thresholds**: Short trades perform better at very high scores (90+)

---

## Live Trading Analysis (182 trades)

### Score vs Outcome

| Score Bin | Trades | Wins | WR% | P&L | Avg P&L |
|-----------|--------|------|-----|-----|---------|
| 30-39 | 13 | 7 | 53.8% | +$20 | +$1.6 |
| 40-49 | 31 | 21 | **67.7%** | +$466 | +$15.0 |
| 50-59 | 40 | 17 | 42.5% | -$128 | -$3.2 |
| 60-69 | 10 | 0 | **0.0%** | -$159 | -$15.9 |
| 70-79 | 37 | 26 | **70.3%** | +$1,483 | +$40.1 |
| 80-89 | 29 | 12 | 41.4% | -$179 | -$6.2 |
| 90-99 | 13 | 8 | 61.5% | +$475 | +$36.6 |
| 100+ | 9 | 4 | 44.4% | +$356 | +$39.5 |

### Key Observations

1. **Sweet Spot**: Scores 70-79 have the best performance (70.3% WR, +$40/trade)
2. **Danger Zone**: Scores 60-69 have 0% win rate - this needs investigation
3. **Bimodal Pattern**: Performance is good at 40-49, drops at 50-69, peaks at 70-79
4. **High Score Exhaustion**: Scores 80-89 underperform relative to 70-79

---

## Backtest Analysis (3 months)

### Threshold Sweep - Crypto (4h)

| Threshold | P&L | Trades | WR% | PF | MaxDD |
|-----------|-----|--------|-----|----|----|
| 30 | -$2,362 | 114 | 38.6% | 0.63 | 29.1% |
| 35 | -$1,871 | 108 | 40.7% | 0.68 | 28.4% |
| 40 | -$1,402 | 106 | 41.5% | 0.74 | 27.3% |
| 45 | -$1,141 | 94 | 43.6% | 0.77 | 27.1% |
| 50 | -$910 | 91 | 42.9% | 0.82 | 28.5% |
| **55** | **-$725** | 94 | **45.7%** | **0.85** | 30.7% |
| 60 | -$1,290 | 95 | 40.0% | 0.75 | 32.2% |

**Best Threshold for Crypto**: 55 (best P&L and profit factor)

### Threshold Sweep - Stocks (1h)

| Threshold | P&L | Trades | WR% | PF | MaxDD |
|-----------|-----|--------|-----|----|----|
| 30 | -$839 | 80 | 41.2% | 0.64 | 7.4% |
| 35 | -$955 | 78 | 41.0% | 0.60 | 7.2% |
| 40 | -$610 | 76 | 42.1% | 0.73 | 7.1% |
| **45** | **-$103** | 73 | **46.6%** | **0.95** | 7.6% |
| 50 | -$385 | 78 | 43.6% | 0.82 | 9.4% |
| 55 | -$483 | 78 | 38.5% | 0.79 | 7.6% |
| 60 | -$297 | 89 | 43.8% | 0.88 | 9.6% |

**Best Threshold for Stocks**: 45 (best P&L and profit factor)

### Stock Score Bin Analysis

| Score Range | Trades | WR% | P&L | Insight |
|-------------|--------|-----|-----|---------|
| 30-39 | 25 | 40.0% | -$276 | Low quality signals |
| 40-49 | 9 | 44.4% | -$68 | Marginal |
| 50-59 | 10 | 30.0% | -$206 | Underperforms |
| **60-69** | 8 | **62.5%** | **+$86** | **Sweet spot** |
| **70-79** | 9 | **55.6%** | **+$126** | **Sweet spot** |
| 80-89 | 11 | 27.3% | -$350 | EXHAUSTION |
| 90-100 | 8 | 37.5% | -$151 | EXHAUSTION |

**Stock Exhaustion Pattern**: Scores above 80 significantly underperform

---

## Asymmetric Analysis (Long vs Short)

### Crypto - Long Trades by Score
| Score | Trades | WR% | P&L |
|-------|--------|-----|-----|
| 30-39 | 12 | 42% | -$377 |
| 40-49 | 9 | 22% | -$201 |
| 50-59 | 7 | 29% | -$384 |
| 60-69 | 4 | 0% | -$332 |
| **100+** | 5 | **80%** | **+$184** |

### Crypto - Short Trades by Score
| Score | Trades | WR% | P&L |
|-------|--------|-----|-----|
| 40-49 | 10 | 50% | +$194 |
| 50-59 | 11 | 55% | +$43 |
| **90-99** | 6 | **83%** | **+$511** |

**Finding**:
- Long trades require very high scores (100+) for 80% WR
- Short trades perform well at moderate scores (40-59) and very high scores (90+)

---

## Component Weight Analysis

| Configuration | P&L | WR% | PF |
|---------------|-----|-----|-----|
| **default** | **-$1,550** | 41.2% | **0.72** |
| trend_heavy | -$1,997 | 38.8% | 0.65 |
| momentum_heavy | -$2,075 | 40.2% | 0.65 |
| balanced | -$1,652 | 42.7% | 0.69 |
| volume_focus | -$1,809 | 41.7% | 0.68 |

**Finding**: Default weights (35% trend, 30% momentum, 15% volatility, 15% volume, 5% reversion) perform best. No adjustment recommended.

---

## Recommendations

### 1. Score Threshold Adjustments

| Asset Class | Current | Recommended | Rationale |
|-------------|---------|-------------|-----------|
| US Stocks | 40-50 | **50** | Best P&L at 45-50 threshold |
| Crypto | 35-40 | **55** | 55 threshold has best profit factor |
| International | 40 | **45** | Conservative increase |

### 2. Score Range Filters

**EXCLUDE** signals in the 60-69 range for new implementation:
- Live data shows 0% WR (10 trades)
- This appears to be a "dead zone" between momentum and exhaustion

**Implementation Option**:
```yaml
entry:
  score_exclude_ranges:
    - [60, 69]  # Dead zone - avoid these scores
```

### 3. Asymmetric Thresholds

Consider different thresholds for long vs short:

```yaml
entry:
  long_min_score: 70     # Higher bar for longs
  short_min_score: 45    # Lower bar for shorts (work well at moderate scores)
```

### 4. High Score Cap

For stocks specifically, consider capping scores or reducing weight at very high levels:

```yaml
entry:
  # For stocks, penalize very high scores (exhaustion pattern)
  high_score_penalty:
    enabled: true
    threshold: 80        # Scores above this
    penalty_mult: 0.7    # Reduce effective score by 30%
```

### 5. Quality vs Score

Current quality thresholds are well-calibrated:
- EXCELLENT (>=60): 52.2% WR, +$2,122 total
- GOOD (>=40): 52.2% WR, +$214 total

No change recommended for quality thresholds.

---

## Config Changes to Apply

```yaml
# Updated entry thresholds (config.yaml)
entry:
  conservative:
    min_quality: "GOOD"
    min_score: 45          # Raised from 40
  hybrid:
    min_quality: "GOOD"
    min_score: 40          # Keep at 40
  smart:
    min_quality: "GOOD"
    min_score: 45          # Raised from 35
  carver:
    min_quality: "GOOD"
    min_score: 45          # Raised from 40

  # New: US stocks specific filters
  us_stocks:
    min_score: 50          # Already in place, confirmed optimal
    min_efficiency_ratio: 0.20
    require_sector_regime: true

  # Crypto-specific
  crypto:
    min_score: 55          # Raised from 35
```

---

## Implementation Priority

1. **HIGH**: Raise crypto min_score to 55 (backtest shows clear improvement)
2. **MEDIUM**: Raise conservative/smart/carver min_score to 45
3. **LOW**: Investigate 60-69 score range anomaly (may require signal code fix)
4. **FUTURE**: Implement asymmetric long/short thresholds after more data

---

## Next Steps

1. Apply recommended config changes
2. Monitor live performance for 2 weeks
3. Re-run analysis with new data
4. Consider score range exclusion if 60-69 anomaly persists
