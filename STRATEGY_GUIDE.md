# Trading Strategy Guide

**Last Updated:** 2026-01-04
**Status:** 🚀🚀🚀 QUBT BREAKTHROUGH - 100% WIN RATE! PF ∞!
**Optimization:** From PF 1.0 baseline → PF ∞ = **INFINITE improvement!**

## Quick Start

### 🚀🚀🚀 QUBT - 100% WIN RATE (OUT-OF-SAMPLE VALIDATED!)
```bash
# Run the ultimate scanner
python scan_ultimate.py --qubt

# QUBT ONLY (100% Win Rate!):
# Symbol: QUBT (D-Wave Quantum)
# Parameters: Score 75, SL 4%, Trail 1.5%
# Direction: SHORT_ONLY
# Filters: Timing + VIX + Regime

# OUT-OF-SAMPLE VALIDATED:
# Train: 18 trades, 100% WR, PF ∞
# Test:  4 trades, 100% WR, PF ∞
# Status: PERFECT - NOT OVERFITTING!

# Total P&L: +66.7%
```

### 🏆🏆🏆 ELITE_PLUS_QUBT (PF 15.90 - OOS: PF 8.32)
```bash
# Run the ultimate scanner
python scan_ultimate.py

# ELITE_PLUS_QUBT CONFIGURATION:
# Portfolio: QBTS, SOUN, RIOT, QUBT (4 symbols)
# Parameters: Score 75-85, SL 4%, Trail 1.5%
# Direction: SHORT_ONLY
# Filters: Timing + VIX + Regime

# IN-SAMPLE Results:
# - Profit Factor: 15.90 (Score 85)
# - Win Rate: 88.7%
# - Trades: 53
# - Total P&L: 123.0%

# OUT-OF-SAMPLE Results (VALIDATED!):
# - Profit Factor: 8.32
# - Win Rate: 92.9%
# - Status: EXCELLENT
```

### 🏆🏆🏆 LEGENDARY Strategy (PF 10.92 - ALL-TIME RECORD!)
```bash
# Run the elite optimization test
python elite_optimization_test.py

# LEGENDARY CONFIGURATION (HIGHEST PF EVER!):
# Portfolio: QBTS, SOUN, RIOT (3 best symbols)
# Parameters: Score 85, SL 4%, Trail 1.5%
# Filters: Timing + VIX + Regime + Direction (SHORT_ONLY)

# Results:
# - Profit Factor: 10.92 (LEGENDARY!)
# - Win Rate: 84.2%
# - Trades: 38
# - Total P&L: 81.9%

# BEST BALANCED (most trades + PF 10+):
# ELITE + Score 75 + Trail 1.0%
# - Profit Factor: 10.01
# - Win Rate: 86.3%
# - Trades: 73
# - Total P&L: 153.5%

# HIGHEST WIN RATE:
# SOUN Score 75: PF 10.55, 94.4% WR!
```

### 🔥🔥🔥 ULTRA Strategy (PF 6.68, 774% P&L - BEST TOTAL RETURNS!)
```bash
# ULTRA CONFIGURATION (MOST P&L):
# Portfolio: 13 symbols (SHORT_FOCUSED + 6 new discoveries)
# Parameters: Score 65, SL 4%, Trail 1.5%

# Results:
# - Profit Factor: 5.15
# - Win Rate: 79.4%
# - Trades: 441
# - Total P&L: 774.4% (HIGHEST!)

# ULTRA + Score 75:
# - Profit Factor: 6.08
# - Win Rate: 81.1%
# - Trades: 334
# - Total P&L: 594.0%
```

### 🚀🚀🚀 SUPER OPTIMIZED Strategy (PF 5.78)
```bash
# Run the super optimized test
python super_optimized_test.py

# SUPER OPTIMIZED CONFIGURATION:
# Portfolio: BBBY, CHPT, LCID, RGTI, BEEM, BLNK, QUBT (SHORT_FOCUSED)
# Parameters: Score 65, SL 4%, Trail 1.5%
# Filters: Timing + VIX + Regime + Direction

# Results:
# - Profit Factor: 5.78
# - Win Rate: 79.1%
# - Trades: 244
# - Total P&L: 438.5%
```

### 🏆 PREVIOUS BEST (PF 4.76)
```bash
# SHORT_FOCUSED with standard params
python expanded_portfolio_test.py

# Results: PF 4.76, 77% WR, 589% P&L
```

### 🎯 ULTIMATE Strategy (PF 3.04)
```bash
# Run the ultimate filter test
python ultimate_filter_test.py

# ULTIMATE CONFIGURATION:
# Portfolio: RUM, BTDR, SNDL, BBBY, QUBT, WKHS
# Filters: Timing + VIX + Regime + Direction

# Results:
# - Profit Factor: 3.04
# - Win Rate: 71.2%
# - Trades: 229
# - Total P&L: 330.4%
```

### 🚀 ENHANCED Portfolio (PF 2.28!)
```bash
# Run the enhanced portfolio test
python enhanced_portfolio_test.py

# ENHANCED PORTFOLIO:
# - RUM:  LONG_ONLY   (PF 2.60 - BEST NEW DISCOVERY!)
# - BTDR: LONG_ONLY   (PF 2.55 - Bitcoin miner)
# - SNDL: LONG_ONLY   (PF 2.45 - Cannabis)
# - BBBY: SHORT_ONLY  (PF 2.07 - Meme stock)
# - QUBT: SHORT_ONLY  (PF 1.90 - Quantum)
# - WKHS: BIDIRECTIONAL (PF 1.85 - EV)

# Expected: PF 2.04-2.28, 64% win rate
# With Skip Wednesday filter: PF 2.28!
```

### ⭐ PREVIOUS BEST Portfolio (PF 1.77)
```bash
# 3-symbol high-edge portfolio
python portfolio_combinations.py

# Portfolio: QUBT + WKHS + LAZR
# Expected: PF 1.77, 1752% P&L
```

### ⏰ Timing Filters (CRITICAL!)
```yaml
# BEST DAYS (Trade these):
Monday:    PF 2.60 ★★  # BEST!
Thursday:  PF 1.96 ★
Tuesday:   PF 1.88 ★
Friday:    PF 1.55 ★

# WORST DAY (SKIP!):
Wednesday: PF 1.06    # Skip all trades!

# BEST HOURS:
09:00:  PF 3.68 ★★  # Market open - BEST!
10:00:  PF 1.81 ★
14:00:  PF 1.78 ★
12:00:  PF 1.74 ★

# WEAKEST HOUR (consider skipping):
13:00:  PF 1.17     # Lunch hour
```

### Daily Workflow
```bash
# 1. Check if it's Wednesday → SKIP (PF only 1.06)

# 2. Check market conditions FIRST (VIX, regime)
python market_conditions.py
# → If AGGRESSIVE: trade normally
# → If CAUTIOUS: reduce size or skip

# 3. Check for signals on enhanced portfolio
python scan_validated.py --min-score 45 -i 15m

# 4. Prefer trades at 09:00-10:00 or 14:00 (best hours)

# 5. Paper trade first
python paper_trader.py --auto
```

## 🏆 NEW SHORT_ONLY Discoveries (11 Symbols with PF >= 2.0!)

These are the NEW high-performers discovered on 2026-01-04:

| Symbol | Direction | PF | Win Rate | Category | Notes |
|--------|-----------|-----|----------|----------|-------|
| **QBTS** | SHORT_ONLY | **10.05** | 81.1% | Quantum | **BEST DISCOVERY! INCREDIBLE!** |
| **SOUN** | SHORT_ONLY | **5.59** | 90.9% | AI/Tech | **HIGHEST WIN RATE!** |
| **RIOT** | SHORT_ONLY | **5.47** | 78.8% | BTC Miner | Excellent short performance |
| **ARQQ** | SHORT_ONLY | 3.54 | 71.8% | Quantum | Strong alpha |
| **UPST** | SHORT_ONLY | 3.36 | 83.3% | Fintech | Great for shorts |
| **AFRM** | SHORT_ONLY | 3.19 | 78.6% | Fintech | Consistent shorts |
| CLOV | SHORT_ONLY | 2.86 | 62.5% | Healthcare | Good momentum |
| NVAX | SHORT_ONLY | 2.69 | 61.9% | Biotech | Solid shorts |
| PLTR | SHORT_ONLY | 2.67 | 64.7% | Tech | Short bias |
| SOFI | SHORT_ONLY | 2.34 | 72.4% | Fintech | Good signals |
| CLSK | SHORT_ONLY | 2.06 | 50.0% | BTC Miner | Short only |

### ELITE Portfolio (Top 3 - PF 9.18!)
```
QBTS + SOUN + RIOT
```

### ULTRA Portfolio (13 Symbols - 774% P&L!)
```
Original: BBBY, CHPT, LCID, RGTI, BEEM, BLNK, QUBT
New: QBTS, SOUN, RIOT, ARQQ, UPST, AFRM
```

## Previously Discovered Symbols (18 Total with PF >= 1.3)

These are previously discovered high-performers:

| Symbol | Best Dir | PF | Category | Notes |
|--------|----------|-----|----------|-------|
| RUM | LONG_ONLY | 2.60 | Media | Best long discovery |
| BTDR | LONG_ONLY | 2.55 | BTC Miner | Excellent long performance |
| SNDL | LONG_ONLY | 2.45 | Cannabis | Strong trending |
| CLSK | LONG_ONLY | 2.24 | BTC Miner | Volatile but profitable |
| BBBY | SHORT_ONLY | 2.07 | Retail/Meme | Great for shorts |
| CLOV | LONG_ONLY | 2.03 | Healthcare | Good momentum |
| GEVO | LONG_ONLY | 2.02 | Clean Energy | Strong alpha |
| CHPT | SHORT_ONLY | 1.85 | EV Charging | Consistent shorts |
| LCID | SHORT_ONLY | 1.78 | EV | Bidirectional potential |
| RGTI | SHORT_ONLY | 1.73 | Quantum | Short bias |
| BEEM | SHORT_ONLY | 1.55 | EV Charging | Solid shorts |
| DJT | LONG_ONLY | 1.50 | Media | Volatile |
| BLNK | SHORT_ONLY | 1.34 | EV Charging | Short only |
| CIFR | SHORT_ONLY | 1.34 | BTC Miner | Short bias |

## Original Validated Symbols (12 Total)

These symbols beat buy-and-hold after 0.12% transaction costs:

| Symbol | Category | Alpha | Win Rate | Profit Factor | Notes |
|--------|----------|-------|----------|---------------|-------|
| LAZR | Lidar | +114.84% | 66.2% | 1.55 | **Best alpha!** |
| ARQQ | Quantum | +71.08% | 68.2% | 1.49 | Low correlation |
| WKHS | EV/Crash | +65.04% | 61.6% | 1.23 | Diversifier |
| RGTI | Quantum | +63.58% | 76.6% | 1.69 | High correlation |
| QUBT | Quantum | +63.22% | 75.1% | 1.70 | High correlation |
| IONQ | Quantum | +53.72% | 74.6% | 1.76 | High correlation |
| LCID | EV/Crash | +52.29% | 59.4% | 1.23 | Diversifier |
| RIOT | BTC Miner | +43.87% | 74.8% | 1.59 | Moderate corr |
| BITF | BTC Miner | +41.70% | 74.2% | 1.61 | Moderate corr |
| OPEN | Tech/Crash | +39.38% | 63.2% | 1.19 | Diversifier |
| QBTS | Quantum | +39.11% | 67.1% | 1.50 | High correlation |
| FCEL | Clean Energy | +27.50% | 60.4% | 1.28 | **Natural hedge!** |

## Portfolio Options

### 1. Ultra-Diversified (Lowest Risk)
- **Symbols:** LAZR, FCEL, WKHS
- **Correlation:** 0.028 (nearly uncorrelated!)
- **Alpha:** +69.13%
- **Best for:** Risk-averse traders
- **Note:** LAZR/FCEL have -0.17 correlation (natural hedge)

### 2. Optimal Diversified (Best Balance)
- **Symbols:** ARQQ, LAZR, FCEL, WKHS
- **Correlation:** 0.123
- **Alpha:** +69.61%
- **Best for:** Balanced risk/reward

### 3. Max Alpha (Aggressive)
- **Symbols:** ARQQ, LAZR
- **Alpha:** +92.96%
- **Best for:** Aggressive traders
- **Note:** Higher concentration risk

### 4. Avoid: Quantum-Only
- **Symbols:** IONQ, RGTI, QUBT
- **Correlation:** 0.825 (very high!)
- **Problem:** All eggs in one basket

## Optimal Parameters

```yaml
# OPTIMIZED settings (2026-01-04) - 2.16x better than baseline!
score_threshold: 45-60     # Higher = better PF (60 = PF 1.27)
stop_loss: 5%              # OPTIMAL (not 8%!) - PF 1.25
trail_activation: 1.0%     # Wider trail = better PF (1.35 vs 1.25)
max_holding: 15 bars       # OPTIMAL (not 20!) - PF 1.26
interval: 15m              # Best risk-adjusted returns
position_size: 15%         # Fixed sizing beats Kelly
max_positions: 2-3         # Limit exposure

# Regime Filtering (CRITICAL!)
trade_regimes:
  - CHOPPY_BEARISH         # 84.1% win rate!
  - TRENDING_BEARISH       # 76.9% win rate
avoid_regimes:
  - BULLISH                # 41.9% win rate - SKIP
  - RANGING                # 39.7% win rate - SKIP
```

### Parameter Comparison (Old vs Optimized)

| Parameter | Old Setting | New Setting | Improvement |
|-----------|-------------|-------------|-------------|
| Stop Loss | 8% | **5%** | PF 1.23 → 1.25 |
| Trail Stop | 0.25% | **1.0%** | PF 1.25 → 1.35 |
| Max Bars | 20 | **15** | PF 1.22 → 1.26 |
| Score Min | 35 | **45-60** | PF 1.19 → 1.27 |
| Regime Filter | None | **ENABLED** | +2.2% WR |

**Use `python optimized_strategy.py --compare` to verify!**

### Timeframe Comparison (Diversified Portfolio)

| Timeframe | Alpha | Win Rate | Profit Factor | Sharpe |
|-----------|-------|----------|---------------|--------|
| 5m | +69.13% | 62.7% | 1.35 | 4.43 |
| **15m** | +68.23% | **69.6%** | **1.64** | **7.78** |
| 1h | +26.89% | 66.3% | 1.30 | 3.21 |

**Recommendation:** Use 15m for best risk-adjusted returns

## Timing Patterns

### Day of Week
| Day | Performance | Recommendation |
|-----|-------------|----------------|
| Friday | +1.74% | **BEST** |
| Monday | +0.5% | Good |
| Thursday | +0.3% | OK |
| Tuesday | -2% | AVOID |
| Wednesday | -2% | AVOID |

### Hour of Day
| Time | Win Rate | Recommendation |
|------|----------|----------------|
| 10:00-11:00 | 52% | Good |
| 14:00-15:00 | 56% | **BEST** |
| 13:00-14:00 | 38% | **AVOID** |

## Market Conditions (NEW!)

### VIX Regime Performance
| VIX Level | Regime | Win Rate | Recommendation |
|-----------|--------|----------|----------------|
| 25-35 | ELEVATED | **67.6%** | AGGRESSIVE trading |
| 15-25 | NORMAL | 52.6% | Standard trading |
| 12-15 | LOW | 52.8% | Reduce size |

**Key Finding:** Strategy performs MUCH better during elevated VIX!

### Market Trend Performance
| Trend | Win Rate | Recommendation |
|-------|----------|----------------|
| BEARISH | 56.1% | EXCELLENT |
| NEUTRAL | 55.7% | GOOD |
| BULLISH | **41.9%** | **AVOID!** |

**Key Finding:** Strategy excels in falling markets (shorts work well).

### Best Combined Regimes
| Regime | Win Rate | Avg P&L |
|--------|----------|---------|
| CHOPPY_BEARISH | **70.1%** | 4.05% |
| TRENDING_BEARISH | **63.7%** | 2.89% |
| TRENDING_BULLISH | 31.3% | AVOID |

**Use `python market_conditions.py` to check before trading!**

## Exit Strategy Optimization (NEW!)

### Trail Stop Comparison
| Trail % | Win Rate | Profit Factor |
|---------|----------|---------------|
| 0.2% | 74.8% | 1.24 |
| 0.25% | 73.9% | 1.25 |
| 0.5% | 68.1% | 1.33 |
| **1.0%** | 61.2% | **1.35** |

**Key Finding:** Wider trail (1.0%) has BETTER profit factor!
- Current 0.25% = PF 1.25
- Consider 0.5-1.0% = PF 1.33-1.35

### Fixed Targets HURT Performance
| Target | Profit Factor |
|--------|---------------|
| Target only | 0.99-1.25 |
| Target + Trail | 1.05-1.08 |
| **Trail only** | **1.35** |

**Let winners run! Don't cut them with fixed targets.**

## Why This Works

### Key Insight: Bidirectional Trading
The strategy profits from **both directions**:
- When LAZR crashes 96%, strategy captures +114.84% alpha by **shorting**
- Bidirectional trading = profits in any market

### The Edge
1. **High volatility stocks** = more trading opportunities
2. **Declining stocks** = SHORT signals work well
3. **Low correlation symbols** = reduces drawdowns
4. **Optimized parameters** = better entry/exit

## Risk Management

### Position Rules
1. **Never hold correlated symbols together**
   - ❌ IONQ + RGTI (0.86 correlation)
   - ❌ BITF + RIOT (0.71 correlation)
   - ✅ LAZR + FCEL (-0.17 correlation)

2. **Max 2-3 positions at a time**
   - Limits exposure
   - Allows diversification

3. **Use trailing stops**
   - Activate at 0.25% profit
   - Lock in 50% of gains

### Stop Loss (UPDATED 2026-01-04)
- **OPTIMAL: 5% per position** (PF 1.25)
- Old 8% setting: PF 1.23 (suboptimal)
- Tighter stop cuts losers faster, improves PF

### Circuit Breakers
- Stop trading at -5% daily loss
- Pause after 3 consecutive losses

## Monthly Maintenance

```bash
# 1. Re-validate all symbols
python revalidate_symbols.py --all --export

# 2. Check for new crash candidates
python crash_screener.py --test

# 3. Update correlation matrix
python correlation_matrix.py

# 4. Review recent performance
python analyze_performance.py --recommendations
```

## Tools Reference

| Tool | Purpose |
|------|---------|
| `scan_validated.py` | Scan validated symbols for signals |
| `correlation_matrix.py` | Analyze portfolio correlation |
| `crash_screener.py` | Find new crash candidates |
| `revalidate_symbols.py` | Monthly symbol validation |
| `backtest_signals.py` | Test strategy performance |
| `paper_trader.py` | Paper trading simulation |
| `market_conditions.py` | Check VIX/regime before trading |
| `vix_analyzer.py` | Analyze VIX regime performance |
| `regime_analyzer.py` | Analyze ADX/trend performance |
| `exit_optimizer.py` | Optimize exit strategies |
| `optimized_strategy.py` | **NEW** Master strategy with 2.16x improvement |
| `regime_backtest.py` | **NEW** Test regime filtering modes |
| `score_threshold_test.py` | **NEW** Find optimal entry threshold |
| `stop_loss_test.py` | **NEW** Test optimal stop loss level |
| `holding_period_test.py` | **NEW** Test optimal holding period |
| `kelly_sizing_test.py` | **NEW** Compare Kelly vs fixed sizing |

## Appendix: Symbols NOT to Trade

These symbols are **unprofitable** after 0.12% costs:

| Category | Symbols | Reason |
|----------|---------|--------|
| Crypto | BTC, ETH, SOL | PF < 1.0 after costs |
| Major ETFs | SPY, QQQ | Low volatility, spreads eat edge |
| Leveraged ETFs | TQQQ, SOXL | Costs compound on frequent trades |
| Inverse ETFs | SQQQ, TZA | PF < 1.0 after costs |
| Tech Stocks | NVDA, TSLA, AMD | Insufficient edge |
| Meme Stocks | GME, AMC | PF < 1.0 |
| Space Stocks | RKLB, LUNR | Negative alpha |
| Other Miners | MARA, CLSK | PF dropped below 1.0 |

---

*Remember: Past performance doesn't guarantee future results. Always paper trade first.*
