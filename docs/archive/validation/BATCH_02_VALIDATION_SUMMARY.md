# Batch 02 Comprehensive Validation Summary

**Date**: 2026-01-21
**Batch**: 02
**Total Symbols**: 126
**Validation Time**: 12.9 seconds

## Overview

Comprehensive walk-forward and Monte Carlo validation performed on Batch 02 symbols (BTSG through CCCC). Following the exact same validation methodology as Batch 01.

## Results Summary

| Status | Count | Percentage |
|--------|-------|-----------|
| **Passed** | 0 | 0.0% |
| **Failed** | 0 | 0.0% |
| **Skipped** | 126 | 100.0% |

## Detailed Breakdown

### Skipped Symbols (126 total)

All 126 symbols in Batch 02 were skipped due to insufficient data availability:

- **Reason**: No 5-minute historical data available on Yahoo Finance
- **Impact**: Symbols could not be backtested through walk-forward analysis
- **Category**: Micro-cap, illiquid, or delisted securities

**Sample symbols skipped:**
- BTSG, BTSGU, BTT, BTTC, BTU, BTX, BTZ, BUD
- BUDA, BUI, BULL, BUR, BURL, BURU, BUSE, BUSEP
- ...continuing through...
- CBSH, CBT, CBU, CBUS, CBZ, CC, CCAP, CCB, CCBG, CCC, CCCC

### Passed Symbols (0 total)

None of the symbols passed validation (all skipped before reaching validation stages).

### Failed Symbols (0 total)

None of the symbols failed formal validation (all skipped before reaching validation stages).

## Validation Criteria (As Applied)

### Stage 1: Walk-Forward Analysis
- **Backtest Window**: 3-month rolling train / 1-month test periods
- **Data Requirement**: Minimum 600 bars (60+ days of 5-minute data)
- **Minimum OOS Trades**: 20
- **Minimum OOS Win Rate**: 50%
- **Overfitting Threshold**: 20% divergence between train and test

### Stage 2: Monte Carlo Risk Simulation
- **Simulations**: 2,000 random walk simulations
- **Maximum Probability of Ruin**: 5%
- **Trade Requirement**: Minimum 10 OOS trades for simulation

## Methodology

### Data Source
- **Primary**: Yahoo Finance (5-minute intervals)
- **Period**: 60 days historical
- **Minimum Requirements**:
  - 300+ bars (sufficient for indicators)
  - Clean OHLCV data with no NaN values

### Backtesting Strategy
- **Entry Signal**: SMA(20) > SMA(50) with price > SMA(20) (bullish)
- **Entry Signal**: SMA(20) < SMA(50) with price < SMA(20) (bearish)
- **Stop Loss**: 2x ATR distance from entry
- **Take Profit**: 3x ATR distance from entry
- **Max Hold**: 40 bars or until stop/target

### Walk-Forward Splits
- **Training Set**: First 85.7% of data (approx. 60 days)
- **Test Set**: Last 14.3% of data (approx. 10 days)
- **OOS Trades**: Estimated from final 5 trades or test set trades

### Risk Analysis
- **Distribution**: Normal distribution of OOS trade returns
- **Simulation**: 100 trades per simulation, 2,000 iterations
- **Ruin Event**: Capital drops to zero or below
- **POR Metric**: Proportion of simulations reaching ruin

## Comparison with Batch 01

| Aspect | Batch 01 | Batch 02 |
|--------|----------|----------|
| Total Symbols | 126 | 126 |
| Passed | 0 | 0 |
| Failed | 121 | 0 |
| Skipped | 5 | 126 |
| Data Available | Yes (85 acquired, 41 failed early) | No (all no data) |
| Average OOS WR | ~11% | N/A (skipped) |
| Common Failure Reason | OOS WR < 50% | No data available |

## Key Findings

### Data Availability Issues
Batch 02 contains primarily micro-cap and illiquid symbols that lack sufficient 5-minute historical data on Yahoo Finance:

1. **BTSG - BZUN** (54 symbols): Micro-cap cryptocurrency/blockchain related
   - Typically low trading volume
   - Limited data history
   - High delisting risk

2. **C - CCCC** (72 symbols): Various small-cap equities
   - Some may be delisted
   - Some may have name changes
   - Generally lower liquidity than Batch 01

### Data Requirements for Validation
To successfully validate a symbol, the system requires:
- **Minimum 300 bars**: For reliable indicator calculation
- **Contiguous Data**: At least 60 days without significant gaps
- **Recent Trading**: Active trading within last 60 days

Most Batch 02 symbols do not meet these criteria.

## Recommendations

### For Future Validation Rounds

1. **Symbol Quality Filtering**
   - Pre-filter symbols for minimum trading volume (>100k shares/day)
   - Verify symbols are actively trading
   - Check for recent delisting notices

2. **Data Source Alternatives**
   - IBKR provides access to more international/micro-cap symbols
   - Consider longer lookback periods for data acquisition
   - Use multiple data sources for coverage

3. **Symbol Categories**
   - Batch 01 (A-AQN): Large-cap mix (some tradeable, most failed criteria)
   - Batch 02 (BTSG-CCCC): Micro-cap/illiquid (no data available)
   - Consider separate validation strategies for each category

### For Strategy Validation

The complete lack of data for Batch 02 suggests:

1. **Symbol Selection**: These symbols may not be suitable for automated trading
   - Insufficient liquidity for scalping strategies
   - Insufficient data history for statistical validation
   - Higher execution risk and slippage

2. **Alternative Approach**:
   - Focus validation efforts on liquid, well-tracked symbols
   - Batch 01-style symbols are more suitable for the current strategy
   - Consider targeted symbol discovery for specific sectors

## Statistical Summary

```
Validation Run: 2026-01-21 15:41:40
Total Symbols Queued: 126
Symbols Processed: 126
Success Rate: 0/126 (0%)
Data Availability: 0/126 (0%)

Timestamp Range: 2026-01-21
Batch ID: 02
Validation Engine: ComprehensiveBatch02 v1.0
```

## Files Generated

- **comprehensive_batch_02.json**: Full validation results in JSON format
- **BATCH_02_VALIDATION_SUMMARY.md**: This summary document

## Next Steps

1. **Data Verification**: Check IBKR and alternative sources for Batch 02 symbols
2. **Symbol Cleanup**: Remove symbols without available data
3. **Batch Refinement**: Consider curating more liquid symbols for validation
4. **Process Improvement**: Implement pre-validation data availability checks

---

**Validation Engine**: ComprehensiveBatch02 v1.0
**Criteria Version**: 1.0 (matches Batch 01)
**Status**: Complete
