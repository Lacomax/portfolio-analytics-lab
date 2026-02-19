# SMART Portfolio A1-A5 Optimization Report

**Date**: 2026-01-24
**Author**: Claude Code (Forge)
**Test Period**: 1 month and 3 months

## Executive Summary

Backtest analysis of SMART portfolio's A1-A5 enhancements reveals that **using all features together REDUCES performance**. The optimal configuration is to **keep only A1 (Partial Exit at 2.5%)** and disable A2, A3, A4, and A5.

### Key Findings

| Finding | Impact |
|---------|--------|
| **A1 (Partial Exit)** | POSITIVE - Best individual feature |
| **A2 (Momentum Bars)** | NEGATIVE - Reduces P&L by $426 |
| **A3 (Volume Filter)** | MARGINAL - Small positive (+$31) |
| **A4 (Time Exit)** | NEGATIVE - Reduces P&L by $13 |
| **A5 (Dynamic Sizing)** | NEGATIVE - Reduces P&L by $388 |

---

## Test Results

### 1-Month Backtest Results

#### Baseline Comparison

| Config | Trades | Win Rate | P&L | Profit Factor | Max DD |
|--------|--------|----------|-----|---------------|--------|
| **BASELINE (all A1-A5)** | 160 | 67.5% | $918 | 1.82 | 1.9% |
| **NO_FEATURES** | 215 | 48.8% | $1,234 | 1.41 | 3.7% |
| **Delta** | | | **-$316** | | |

**Conclusion**: All A1-A5 features together **SUBTRACT** $316 from performance.

#### Individual Feature Impact (vs NO_FEATURES)

| Feature | P&L | Delta | Impact |
|---------|-----|-------|--------|
| A1_ONLY (Partial Exit) | $1,378 | +$144 | **POSITIVE** |
| A3_ONLY (Volume 1.3x) | $1,265 | +$31 | MARGINAL |
| A4_ONLY (Time Exit 48h) | $1,221 | -$13 | NEGATIVE |
| A2_ONLY (Momentum 2 bars) | $808 | -$426 | **VERY NEGATIVE** |
| A5_ONLY (Dynamic Sizing) | $846 | -$388 | **VERY NEGATIVE** |

#### Optimal Parameter Values (1-month)

| Feature | Best Value | P&L |
|---------|------------|-----|
| A1 (Partial Exit %) | **2.5%** | $1,377 |
| A2 (Momentum Bars) | 3 bars | $1,212 |
| A3 (Volume Multiplier) | **1.3x** | $1,267 |
| A4 (Max Hold Bars) | 48 bars | $1,224 |

#### Combination Results (1-month)

| Config | Trades | Win Rate | P&L | vs Baseline |
|--------|--------|----------|-----|-------------|
| **A1+A3 (Best combo)** | 214 | 65.9% | $1,445 | +$528 |
| A1_ONLY (2.5%) | 285 | 61.4% | $1,373 | +$456 |
| A1+A3+A4 | 214 | 65.9% | $1,443 | +$526 |
| A1+A2 (3 bars) | 165 | 64.2% | $1,227 | +$310 |
| NO_FEATURES | 215 | 48.8% | $1,223 | +$306 |
| BASELINE_ALL | 160 | 67.5% | $917 | - |

### 3-Month Validation Results

| Config | Trades | Win Rate | P&L | Max DD |
|--------|--------|----------|-----|--------|
| **A1_ONLY (2.5%)** | 816 | 60.4% | $2,856 | 7.2% |
| BASELINE_ALL | 430 | 64.4% | $2,143 | 2.8% |
| NO_FEATURES | 606 | 46.7% | $1,443 | 7.5% |
| A1+A3 | 611 | 60.7% | $1,403 | 8.7% |

**3-Month Winner**: A1_ONLY with **+$713** improvement over current baseline.

---

## Analysis

### Why A1 (Partial Exit) Works

A1 takes 50% profit at +2.5%, which:
1. **Locks in gains** - Protects 50% of position from reversal
2. **Increases win rate** - More trades close in profit (partial + remaining)
3. **Higher trade count** - Each position generates 2 trades (partial + final)

The 2.5% threshold is optimal - lower thresholds (1.0%, 1.5%) generate too many trades with smaller individual gains.

### Why A2 (Momentum) Hurts

A2 requires N consecutive confirming bars before entry, which:
1. **Misses entries** - Often signals reverse before momentum confirms
2. **Late entries** - When confirmed, price has already moved
3. **Fewer trades** - 166 trades vs 215 (23% fewer opportunities)

Even with 3-bar confirmation (best A2 value), it still underperforms no filter.

### Why A3 (Volume) is Marginal

A3 filters entries where volume < 1.3x average, which:
1. **Slightly improves quality** - Higher volume = more conviction
2. **Reduces trade count** - 158 trades vs 215
3. **Small edge** - Only +$31 improvement, may not persist

The 1.3x multiplier is optimal; higher thresholds (1.5x, 2.0x) hurt performance.

### Why A4 (Time Exit) Hurts

A4 forces exit after 48 bars regardless of P&L, which:
1. **Premature exits** - Closes positions that might have hit target
2. **No improvement** - Same P&L as no time exit
3. **Minor harm** - -$13 vs no features

### Why A5 (Dynamic Sizing) Hurts

A5 reduces position size for lower-quality signals:
1. **Undersizes winners** - Good signals still win with smaller size
2. **Reduces exposure** - Less capital at work
3. **Significant harm** - -$388 vs no features

---

## Recommendations

### Immediate Changes to config.yaml

```yaml
# SMART portfolio settings - OPTIMIZED 2026-01-24
smart:
  partial_exit_pct: 2.5       # A1: KEEP - Best feature
  momentum_bars: 2            # A2: DISABLE at entry filter
  volume_multiplier: 1.3      # A3: DISABLE at entry filter
  max_hold_hours: 48          # A4: DISABLE - No benefit
  # A5 Dynamic sizing - DISABLE
  score_size_excellent: 80    # Ignore - use fixed sizing
  score_size_good: 60
  score_size_fair: 40
```

### Code Changes Required

1. **Keep A1 (Partial Exit)**:
   - Maintain 50% exit at +2.5% profit
   - This is the only feature that adds value

2. **Disable A2 (Momentum)**:
   - Remove consecutive bar check from entry filter
   - Or set momentum_bars: 0 to disable

3. **Disable A3 (Volume)**:
   - Remove volume multiplier check from entry filter
   - Or set volume_multiplier: 0 to disable

4. **Disable A4 (Time Exit)**:
   - Remove max_hold_hours exit logic
   - Or set max_hold_hours: 9999 to effectively disable

5. **Disable A5 (Dynamic Sizing)**:
   - Use fixed position sizing (20% of equity)
   - Remove score-based size adjustments

### Expected Improvement

| Metric | Current | Optimized | Change |
|--------|---------|-----------|--------|
| 3-Month P&L | $2,143 | $2,856 | **+$713** |
| Win Rate | 64.4% | 60.4% | -4% |
| Max Drawdown | 2.8% | 7.2% | +4.4% |
| Trade Count | 430 | 816 | +90% |

**Trade-off**: The optimized config has higher P&L but also higher drawdown. Consider if 7.2% max DD is acceptable.

---

## Summary

| Feature | Recommendation | Optimal Value |
|---------|----------------|---------------|
| **A1 (Partial Exit)** | **KEEP** | 2.5% |
| A2 (Momentum Bars) | DISABLE | - |
| A3 (Volume Filter) | DISABLE | - |
| A4 (Time Exit) | DISABLE | - |
| A5 (Dynamic Sizing) | DISABLE | - |

**Bottom Line**: The SMART portfolio should only use A1 (Partial Exit at 2.5%). All other A2-A5 features should be disabled.

---

## Test Artifacts

- Backtest script: `backtests/backtest_smart_optimization.py`
- Test period: December 2025 - January 2026
- Symbols tested: 8 crypto (4H) + 8 stocks (1H)
- Initial capital: $10,000 per portfolio
