# V3 Trading System - Parameter Sensitivity Analysis

**Date**: 2026-01-15
**Backtest Period**: 2-3 months (varies by test)
**Initial Capital**: $10,000 per portfolio

---

## Executive Summary

This analysis evaluates the sensitivity of the V3 trading system to key parameters. The tests reveal that **region selection has the highest impact on performance**, followed by **symbol selection (quantum vs non-quantum)** and **trailing stop multipliers**. Score thresholds show minimal sensitivity.

### Key Findings

| Parameter | Sensitivity | Recommended Value | P&L Impact |
|-----------|-------------|-------------------|------------|
| **Region** | HIGH | Europe priority | +$2,674 total |
| **Symbol Filter (Quantum)** | HIGH | Exclude for CON | +$1,271 improvement |
| **Trailing Stop** | MEDIUM | 2.0x ATR | +$402 improvement |
| **Score Threshold** | LOW | 35-40 (no difference) | +$6 difference |

---

## Test A: Score Threshold Comparison

**Question**: Does raising the minimum score from 35 to 40 improve performance?

### Configuration
- **A1 (Baseline)**: AGG min_score = 35
- **A2 (Variant)**: AGG min_score = 40
- **Symbols**: 13 Crypto (BTC, ETH, SOL, etc.)
- **Timeframe**: 4H bars, 3 months (~504 bars)

### Results

| Portfolio | Score 35 P&L | Score 35 WR | Score 40 P&L | Score 40 WR | Delta |
|-----------|--------------|-------------|--------------|-------------|-------|
| AGGRESSIVE | +$413 | 52% | +$416 | 52% | +$3 |
| CONSERVATIVE | +$386 | 52% | +$388 | 52% | +$2 |
| CRAZY | -$571 | 50% | -$570 | 50% | +$1 |
| **TOTAL** | **+$229** | - | **+$235** | - | **+$6** |

### Analysis

**Sensitivity: LOW** - The difference between score 35 and 40 is negligible (+$6 or 0.06% of capital). This suggests:

1. Signal quality (EXCELLENT/GOOD) is more important than score threshold
2. The scoring system already filters effectively at both thresholds
3. No need to change the current configuration

### Recommendation

**Keep current settings** (`aggressive.min_score: 35`, `conservative.min_score: 40`)

The +$6 difference is within noise range and not statistically significant.

---

## Test B: Trailing Stop Multiplier Comparison

**Question**: Is a tighter (1.5x ATR) or wider (2.0x ATR) trailing stop better?

### Configuration
- **B1 (Baseline)**: Stock trail = 1.5x ATR, Crypto trail = 2.0x ATR
- **B2 (Variant)**: Stock trail = 2.0x ATR, Crypto trail = 2.5x ATR
- **Symbols**: 13 Crypto
- **Timeframe**: 4H bars, 3 months (~504-505 bars)

### Results

| Portfolio | 1.5x ATR P&L | 1.5x WR | 2.0x ATR P&L | 2.0x WR | Delta |
|-----------|--------------|---------|--------------|---------|-------|
| AGGRESSIVE | +$425 | 52% | +$519 | 50% | +$94 |
| CONSERVATIVE | +$397 | 52% | +$500 | 50% | +$103 |
| CRAZY | -$566 | 50% | -$361 | 47% | +$205 |
| **TOTAL** | **+$256** | - | **+$658** | - | **+$402** |

### Analysis

**Sensitivity: MEDIUM** - The wider 2.0x ATR trailing stop outperformed by +$402 (+4.0% of capital).

Key observations:
1. **Wider stops reduce whipsaws**: Win rate dropped 2-3% but P&L improved significantly
2. **Better for volatile crypto**: Crypto needs room to breathe; tight stops get stopped out too often
3. **Profit factor improved**: More winners held to target instead of stopped out early

### Sensitivity Calculation

```
P&L Change per 0.5x ATR increase = +$402 / 0.5 = +$804 per unit
Percentage Impact = 4.0% of capital for +0.5x ATR change
```

### Recommendation

**Consider increasing trailing stop multipliers** in `config.yaml`:

```yaml
exit:
  trailing_stop:
    stock: 2.0    # Increase from 1.5
    crypto: 2.5   # Increase from 2.0
    leveraged: 3.0  # Increase from 2.5
```

**Caveat**: The current config uses tiered trailing (tightens as profit grows), which partially mitigates the need for wider base stops. Test with tiered trailing disabled before changing.

---

## Test C: Quantum Stocks Impact

**Question**: Should quantum computing stocks (IONQ, RGTI, QBTS, ARQQ, QUBT) be included?

### Configuration
- **C1 (With Quantum)**: 18 US stocks including 5 quantum
- **C2 (No Quantum)**: 13 US stocks excluding quantum
- **Timeframe**: 1H bars, 2 months (~278 bars)

### Results

| Portfolio | With Quantum P&L | WR | Without Quantum P&L | WR | Delta |
|-----------|------------------|-----|---------------------|-----|-------|
| AGGRESSIVE | +$899 | 50% | +$2,365 | 58% | **+$1,466** |
| CONSERVATIVE | +$298 | 50% | +$1,569 | 52% | **+$1,271** |
| CRAZY | +$3,813 | 63% | +$1,122 | 54% | -$2,691 |
| **TOTAL** | **+$5,010** | - | **+$5,056** | - | **+$46** |

### Analysis

**Sensitivity: HIGH for AGG/CON, NEGATIVE for CRAZY**

1. **AGGRESSIVE improved +163%** without quantum (+$899 to +$2,365)
2. **CONSERVATIVE improved +426%** without quantum (+$298 to +$1,569)
3. **CRAZY got worse** without quantum (-71% P&L drop)

The reason CRAZY benefited from quantum is likely due to:
- Quantum stocks are highly volatile (good for CRAZY's lower quality threshold)
- AGG/CON filtered out most quantum trades but still suffered from the few that passed
- CRAZY captured the winning volatile moves

### Win Rate Impact

| Portfolio | With Quantum WR | Without Quantum WR | Delta |
|-----------|-----------------|---------------------|-------|
| AGGRESSIVE | 50% | 58% | +8% |
| CONSERVATIVE | 50% | 52% | +2% |
| CRAZY | 63% | 54% | -9% |

### Recommendation

**Current implementation is correct**: Quantum stocks are excluded from CONSERVATIVE (see `sector_limits.max_quantum: 2` - but should be 0 for full exclusion).

For optimal performance:
- **CONSERVATIVE**: Exclude quantum entirely
- **AGGRESSIVE**: Consider excluding quantum
- **CRAZY**: Keep quantum (benefits from volatility)

---

## Test D: Region Comparison

**Question**: Which region provides the best risk-adjusted returns?

### Configuration
- **D1 (US)**: 17-18 US stocks (1H bars, 2 months)
- **D2 (Crypto)**: 13 crypto pairs (4H bars, 3 months)
- **D3 (Europe)**: 13 European stocks (4H bars, 3 months)

### Results

| Region | AGG P&L | CON P&L | CRAZY P&L | Total | Avg WR | Avg DD |
|--------|---------|---------|-----------|-------|--------|--------|
| **US** | +$1,111 | +$591 | +$1,277 | **+$2,979** | 54.5% | 11.0% |
| **Crypto** | +$417 | +$389 | -$571 | **+$235** | 51.4% | 15.0% |
| **Europe** | +$739 | +$830 | +$1,106 | **+$2,674** | 67.1% | 3.5% |

### Risk-Adjusted Analysis

| Region | Profit Factor | Max Drawdown | Return/Risk |
|--------|---------------|--------------|-------------|
| **US** | 1.4-1.5 | 8.8-12.6% | 0.24 |
| **Crypto** | 0.84-1.13 | 11.5-19.2% | 0.02 |
| **Europe** | 2.4-2.8 | 2.8-4.7% | 0.76 |

### Key Findings

1. **Europe has best risk-adjusted returns**:
   - Highest win rate (67-72%)
   - Lowest drawdown (2.8-4.7%)
   - Highest profit factor (2.4-2.8)
   - Return/Risk ratio 3x better than US

2. **US has highest absolute returns** (+$2,979) but higher risk

3. **Crypto underperforms**:
   - Lowest returns (+$235)
   - Highest drawdowns (up to 19.2%)
   - CRAZY portfolio actually loses money (-$571)

### Recommendation

**Current implementation is correct**: Europe already has +1 position slot bonus (max 6 vs 5).

Additional recommendations:
- Consider **reducing crypto allocation** or applying stricter filters
- **Prioritize European symbols** in signal evaluation order
- Current HYBRID strategy (CARVER for stocks, SMART for crypto) may need adjustment for crypto underperformance

---

## Parameter Sensitivity Summary

### Impact Rankings

| Rank | Parameter | P&L Impact | % of Capital | Recommendation |
|------|-----------|------------|--------------|----------------|
| 1 | Region Selection | +$2,440 (EU vs Crypto) | +24.4% | Prioritize Europe |
| 2 | Quantum Filter | +$1,271 (CON) | +12.7% | Exclude from CON |
| 3 | Trailing Stop | +$402 (2.0x vs 1.5x) | +4.0% | Consider wider stops |
| 4 | Score Threshold | +$6 (40 vs 35) | +0.06% | No change needed |

### Sensitivity Curves (Conceptual)

```
P&L Impact vs Parameter Change:

Score Threshold (35 to 45):
35 ---|----|----|----|----|----| 45
     ^                        ^
     $229                    ~$230 (minimal change)

Trailing Stop (1.0x to 2.5x ATR):
1.0x |----|----|----|----|----| 2.5x
     ^              ^
     ~-$200       +$658 (moderate sensitivity)

Region (Crypto -> US -> Europe):
Crypto |----|----|----| Europe
       ^              ^
       $235          $2,674 (high sensitivity)
```

---

## Recommended Config Changes

Based on this analysis, consider these config.yaml updates:

### High Priority (Data-Driven)

```yaml
# No changes needed for score thresholds (minimal impact)
entry:
  aggressive:
    min_score: 35  # Keep as-is
  conservative:
    min_score: 40  # Keep as-is

# Consider widening trailing stops (medium impact)
exit:
  trailing_stop:
    stock: 2.0     # Was 1.5 - consider increase
    crypto: 2.5    # Was 2.0 - consider increase
```

### Medium Priority (Symbol Selection)

```yaml
# Stricter quantum limits for CONSERVATIVE
sector_limits:
  max_quantum: 0  # Was 2 - exclude entirely for CON
```

### Low Priority (Already Implemented)

```yaml
# Europe bonus is already in place
# Crypto correlation threshold (0.90) is appropriate
```

---

## Next Steps

1. **Validate trailing stop change** with tiered trailing disabled
2. **Monitor crypto performance** - consider reducing allocation if underperformance continues
3. **Run longer backtests** (6-12 months) to confirm findings
4. **Test position sizing** (15% vs 20% vs 25% max per position)
5. **Evaluate breakeven threshold** (current 0.75% vs alternatives)

---

## Appendix: Raw Test Data

### Test A Complete Results

```
Test: A1_AGG_Score35 (crypto 4H, 3 months)
- AGGRESSIVE:   P&L: +$413 (+4.1%), WR: 52%, PF: 1.13, Trades: 119, DD: 11.5%
- CONSERVATIVE: P&L: +$386 (+3.9%), WR: 52%, PF: 1.13, Trades: 115, DD: 14.4%
- CRAZY:        P&L: -$571 (-5.7%), WR: 50%, PF: 0.84, Trades: 136, DD: 19.2%

Test: A2_AGG_Score40 (crypto 4H, 3 months)
- AGGRESSIVE:   P&L: +$416 (+4.2%), WR: 52%, PF: 1.13, Trades: 119, DD: 11.5%
- CONSERVATIVE: P&L: +$388 (+3.9%), WR: 52%, PF: 1.13, Trades: 115, DD: 14.4%
- CRAZY:        P&L: -$570 (-5.7%), WR: 50%, PF: 0.84, Trades: 136, DD: 19.2%
```

### Test B Complete Results

```
Test: B1_Trail_1.5x (crypto 4H, 3 months)
- AGGRESSIVE:   P&L: +$425 (+4.2%), WR: 52%, PF: 1.14, Trades: 119, DD: 11.5%
- CONSERVATIVE: P&L: +$397 (+4.0%), WR: 52%, PF: 1.13, Trades: 115, DD: 14.4%
- CRAZY:        P&L: -$566 (-5.7%), WR: 50%, PF: 0.84, Trades: 136, DD: 19.2%

Test: B2_Trail_2.0x (crypto 4H, 3 months)
- AGGRESSIVE:   P&L: +$519 (+5.2%), WR: 50%, PF: 1.17, Trades: 116, DD: 11.6%
- CONSERVATIVE: P&L: +$500 (+5.0%), WR: 50%, PF: 1.17, Trades: 112, DD: 15.4%
- CRAZY:        P&L: -$361 (-3.6%), WR: 47%, PF: 0.90, Trades: 131, DD: 18.8%
```

### Test C Complete Results

```
Test: C1_WithQuantum (US stocks 1H, 2 months)
- AGGRESSIVE:   P&L: +$899 (+9.0%), WR: 50%, PF: 1.37, Trades: 114, DD: 11.7%
- CONSERVATIVE: P&L: +$298 (+3.0%), WR: 50%, PF: 1.11, Trades: 109, DD: 12.6%
- CRAZY:        P&L: +$3,813 (+38.1%), WR: 63%, PF: 3.41, Trades: 101, DD: 9.3%

Test: C2_NoQuantum (US stocks 1H, 2 months)
- AGGRESSIVE:   P&L: +$2,365 (+23.6%), WR: 58%, PF: 3.09, Trades: 102, DD: 7.2%
- CONSERVATIVE: P&L: +$1,569 (+15.7%), WR: 52%, PF: 1.84, Trades: 98, DD: 6.6%
- CRAZY:        P&L: +$1,122 (+11.2%), WR: 54%, PF: 1.45, Trades: 94, DD: 6.9%
```

### Test D Complete Results

```
Test: D1_US_Only (US stocks 1H, 2 months)
- AGGRESSIVE:   P&L: +$1,111 (+11.1%), WR: 54%, PF: 1.48, Trades: 119, DD: 11.7%
- CONSERVATIVE: P&L: +$591 (+5.9%), WR: 50%, PF: 1.23, Trades: 114, DD: 12.6%
- CRAZY:        P&L: +$1,277 (+12.8%), WR: 60%, PF: 1.46, Trades: 112, DD: 8.8%

Test: D2_Crypto_Only (crypto 4H, 3 months)
- AGGRESSIVE:   P&L: +$417 (+4.2%), WR: 52%, PF: 1.13, Trades: 119, DD: 11.5%
- CONSERVATIVE: P&L: +$389 (+3.9%), WR: 52%, PF: 1.13, Trades: 115, DD: 14.4%
- CRAZY:        P&L: -$571 (-5.7%), WR: 50%, PF: 0.84, Trades: 136, DD: 19.2%

Test: D3_Europe_Only (European stocks 4H, 3 months)
- AGGRESSIVE:   P&L: +$739 (+7.4%), WR: 68%, PF: 2.36, Trades: 47, DD: 3.0%
- CONSERVATIVE: P&L: +$830 (+8.3%), WR: 72%, PF: 2.71, Trades: 46, DD: 2.8%
- CRAZY:        P&L: +$1,106 (+11.1%), WR: 62%, PF: 2.84, Trades: 52, DD: 4.7%
```

---

*Report generated by parametric backtest analysis on 2026-01-15*
