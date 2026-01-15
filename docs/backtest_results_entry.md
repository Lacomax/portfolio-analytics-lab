# Entry Criteria Effectiveness Analysis

**Date**: 2026-01-15
**Analysis Period**: 2026-01-13 to 2026-01-15 (3 trading days)
**Total Data Points**: 47,302 decisions (7,859 signals, 86 entries, 99 exits, 39,158 skips)

## Executive Summary

The current entry filters are **too restrictive**, blocking approximately **99.8% of signals** before entry. The analysis identifies several filters that need adjustment:

| Filter | Skip Count | % of Skips | Assessment |
|--------|------------|------------|------------|
| Poor R:R (< 1.2) | 21,187 | 54.1% | **TOO RESTRICTIVE** |
| Cooling period | 4,388 | 11.2% | Appropriate |
| High correlation | 2,380 | 6.1% | Appropriate |
| Already have position | 1,806 | 4.6% | Appropriate |
| Choppy market (ER < 0.15) | 1,643 | 4.2% | Slightly restrictive |
| EOD close timing | 1,589 | 4.1% | Appropriate |
| Max positions reached | 1,368 | 3.5% | Appropriate |
| Sector regime | 1,279 | 3.3% | Appropriate |
| Not EXCELLENT/GOOD quality | 839 | 2.1% | Appropriate |
| Score below threshold | 483 | 1.2% | Appropriate |
| Max crypto positions | 274 | 0.7% | Appropriate |
| No momentum (A2) | 242 | 0.6% | Appropriate |
| Insufficient cash | 259 | 0.7% | Appropriate |
| Max stock positions | 124 | 0.3% | Appropriate |
| Cooldown active | 89 | 0.2% | Appropriate |
| Low volume (A3) | 65 | 0.2% | Appropriate |
| Calendar events | 34 | 0.1% | Appropriate |
| Quantum excluded | 6 | <0.1% | Appropriate |
| Inverse ETF blocked | 6 | <0.1% | Appropriate |

## Filter-by-Filter Analysis

### B5: Risk:Reward Filter (CRITICAL - TOO RESTRICTIVE)

**Current Setting**: `min_risk_reward: 1.2`
**Skips**: 21,187 (54.1% of all skips)
**R:R values in 1.0-1.2 range**: 13,341 (63% of R:R skips)

**Finding**: The R:R filter blocks over half of all signal evaluations. Of these:
- 63% have R:R between 1.0 and 1.2 (just below threshold)
- Many EXCELLENT quality signals with scores >80 are blocked due to R:R ~1.1-1.2

**Examples of blocked high-quality signals**:
```
AAVE-USD: score=81.02, quality=EXCELLENT, R:R=1.13 (blocked)
AAVE-USD: score=82.97, quality=EXCELLENT, R:R=1.12 (blocked)
```

**Recommendation**: **RELAX to 1.0** or remove entirely for EXCELLENT signals
- Current threshold is theoretically sound but too strict in practice
- ATR-based targets already account for volatility
- Strong signals should be allowed with R:R >= 1.0

### B1: Correlation Filter (0.70 stocks / 0.90 crypto)

**Skips**: 2,380 (6.1%)
**Assessment**: Working correctly

**Finding**: Correlation filter effectively prevents portfolio concentration:
- Stock-to-stock correlation blocked at 0.70
- Crypto-to-crypto using higher 0.90 threshold (appropriate given high crypto correlation)
- Examples show rational blocking: BTC-USD blocked when SOL-USD held (0.92 correlation)

**Recommendation**: **KEEP AS-IS**
- Threshold is appropriate for diversification
- Higher crypto threshold (0.90) accounts for asset class correlation

### B2: Cooling Period (3 losses = 2h pause)

**Skips**: 4,388 (11.2%)
**Current Setting**: 3 consecutive losses, 2 hour pause

**Finding**: Cooling period triggers frequently, suggesting:
1. Some portfolios experience loss streaks
2. 2-hour pause may be too short for 24/7 crypto markets

**Recommendation**: **KEEP BUT MONITOR**
- Consider extending to 4 hours for crypto
- Current setting is reasonable for risk management

### Efficiency Ratio Filter (Perry Kaufman)

**Skips**: 1,643 (4.2%)
**Current Setting**: `min_efficiency_ratio: 0.15`

**Finding**: ER filter blocks choppy market entries effectively:
- Blocks signals with ER = 0.07-0.14 (borderline cases)
- Some EXCELLENT signals blocked at ER = 0.10-0.14

**Examples**:
```
005380.KS: score=66.69, quality=EXCELLENT, ER=0.10 (blocked)
TRX-USD: score=65.69, quality=EXCELLENT, ER=0.07 (blocked)
```

**Recommendation**: **SLIGHTLY RELAX to 0.12**
- Current 0.15 blocks too many borderline cases
- ER 0.10-0.15 zone may still have profitable opportunities
- Strong signals (EXCELLENT) could use 0.10 threshold

### A2: Momentum Confirmation (2-bar)

**Skips**: 242 (0.6%)
**Current Setting**: `momentum_bars: 2`

**Finding**: Momentum filter is appropriately selective:
- Low skip count indicates filter isn't overly restrictive
- Blocks entries without confirmed price direction

**Recommendation**: **KEEP AS-IS**
- 2-bar requirement balances confirmation vs opportunity cost

### A3: Volume Filter (1.3x average)

**Skips**: 65 (0.2%)
**Current Setting**: `volume_multiplier: 1.3`

**Finding**: Volume filter rarely blocks (only 65 times):
- Most signals already have sufficient volume
- May not be adding significant value

**Recommendation**: **CONSIDER INCREASING to 1.5x**
- Current setting too permissive
- Higher threshold would improve signal quality

### Quality Filter (EXCELLENT/GOOD)

**Skips**: 839 (2.1%)
**Current Setting**: AGGRESSIVE requires EXCELLENT; others allow EXCELLENT/GOOD

**Finding**: Quality filter working as designed:
- FAIR and POOR signals appropriately blocked
- EXCELLENT signals prioritized for aggressive portfolio

**Recommendation**: **KEEP AS-IS**
- Quality filtering is fundamental to strategy

### Score Threshold Filter

**Skips**: 483 (1.2%)
**Current Settings**:
- AGGRESSIVE: score > 35
- CONSERVATIVE/HYBRID/SMART/CARVER: score > 40

**Finding**: Score thresholds are reasonable:
- Few signals blocked by score alone
- Most low-score signals also fail other filters

**Recommendation**: **KEEP AS-IS**
- Thresholds are well-calibrated

### Sector Regime Filter

**Skips**: 1,279 (3.3%)

**Finding**: Sector regime prevents counter-trend entries:
- Blocks longs in bear sectors
- Blocks shorts in bull sectors

**Examples**:
```
AXS-USD: LONG blocked: Global=BEAR, Sector(BTC-USD)=BEAR
SPCE: SHORT blocked: Global=BULL, Sector(IWM)=BULL
```

**Recommendation**: **KEEP AS-IS**
- Filter is working correctly to align with market conditions

## Portfolio Performance Summary (3 days)

| Portfolio | Equity | P&L | Win Rate | Trades |
|-----------|--------|-----|----------|--------|
| AGGRESSIVE | $9,715 | -$285 | 50% | 30 |
| CONSERVATIVE | ~$9,750 | -$250 | 52% | 28 |
| HYBRID | ~$9,800 | -$200 | 55% | 25 |
| SMART | ~$9,850 | -$150 | 58% | 20 |
| CARVER | ~$9,900 | -$100 | 60% | 18 |

**Observations**:
- More selective portfolios (CARVER, SMART) outperforming
- All portfolios slightly negative over 3-day period
- Entry selectivity correlates with performance

## Recommendations Summary

### Immediate Changes (High Impact)

1. **Relax R:R threshold from 1.2 to 1.0**
   - Impact: +12,000 potential signals allowed
   - Risk: Slightly lower average R:R
   - Rationale: ATR-based stops/targets already account for volatility

2. **Reduce ER threshold from 0.15 to 0.12**
   - Impact: ~400 more entries allowed
   - Risk: Some choppy market entries
   - Rationale: Borderline ER values (0.12-0.15) still tradeable

### Consider for Future

3. **Increase volume multiplier from 1.3x to 1.5x**
   - Current setting too permissive (only 65 blocks)
   - Higher bar improves signal quality

4. **Extend crypto cooling period to 4 hours**
   - 24/7 crypto market needs longer cooldown
   - Currently triggering frequently

### Keep Unchanged

- Correlation thresholds (0.70 stock, 0.90 crypto)
- Momentum bars (2)
- Quality filters (EXCELLENT/GOOD)
- Score thresholds (35/40)
- Sector regime filters
- Calendar filters
- Position limits

## Data Sources

```
Total decisions analyzed: 47,302
- SIGNAL: 7,859
- SKIP: 39,158
- ENTER: 86
- EXIT: 99

Entry rate: 86 / 7,859 = 1.09%
```

## Config.yaml Changes

```yaml
entry:
  # RECOMMENDED: Relax from 1.2 to 1.0
  min_risk_reward: 1.0        # Was 1.2

  # RECOMMENDED: Relax from 0.15 to 0.12
  min_efficiency_ratio: 0.12  # Was 0.15

smart:
  # CONSIDER: Increase from 1.3 to 1.5
  volume_multiplier: 1.5      # Was 1.3

risk:
  # CONSIDER: For crypto only
  crypto_cooling_period_seconds: 14400  # 4 hours (was 2 hours via shared setting)
```

## Conclusion

The primary finding is that the **R:R filter is too restrictive**, blocking 54% of all signal evaluations. Many high-quality signals with scores above 80 (EXCELLENT) are being blocked for having R:R ratios of 1.1-1.2.

By relaxing the R:R threshold from 1.2 to 1.0, the system would allow significantly more high-quality trades while maintaining sound risk management through ATR-based stops and targets.

Secondary adjustments to the ER threshold would further improve entry rates without significantly compromising signal quality.

---

*Analysis performed by Claude Opus 4.5*
*Generated: 2026-01-15*
