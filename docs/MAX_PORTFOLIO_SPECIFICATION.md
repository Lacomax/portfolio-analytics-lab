# MAX Portfolio Specification

## Overview

The MAX portfolio is a theoretical "best-of-breed" combination designed to extract the top-performing elements from 4 existing portfolios: CONSERVATIVE, HYBRID, SMART, and CARVER.

**Design Goal**: Achieve superior risk-adjusted returns by combining:
- Best entry filters (signal quality gates)
- Best exit rules (profit protection)
- Best position sizing (volatility-aware)
- Best regional allocation (performance-based)

---

## Backtest Results Summary

### 6-Month Backtest — 27 Symbols incl. International (2026-01-26, LATEST)

**Critical fix**: Previous backtests used only 17 symbols (US + crypto), missing European and Asian markets that represent 46% of live P&L. Adding 10 international symbols transformed ALL portfolios from losers to winners.

| Portfolio | Trades | WR% | P&L | MaxDD | Sharpe | PF | Return |
|-----------|--------|-----|-----|-------|--------|-----|--------|
| **CONSERVATIVE** | 1,595 | 48.2% | +$15,036 | 8.0% | 5.52 | 1.33 | +150% |
| **SMART** | 1,538 | 64.6% | +$8,531 | 9.8% | 19.68 | 1.25 | +85% |
| **MAX** | 1,563 | 61.0% | +$6,991 | 6.8% | 19.93 | 1.28 | +70% |
| **HYBRID** | 1,446 | 57.9% | +$6,739 | 9.8% | 12.76 | 1.19 | +67% |
| **CARVER** | 1,349 | 43.7% | +$5,113 | 9.0% | 3.11 | 1.18 | +51% |

#### Regional Breakdown (CON as example)

| Region | P&L | % of Total |
|--------|-----|------------|
| Crypto | $5,238 | 35% |
| Asia | $3,779 | 25% |
| Europe | $3,076 | 20% |
| US | $2,943 | 20% |

**International contributes $6,855 of $15,036 (46%)** — without these symbols, backtests were absurdly pessimistic.

### Previous Backtests (17 symbols, US + crypto only — SUPERSEDED)

<details>
<summary>Click to expand old results (kept for reference)</summary>

#### 3-Month Backtest (17 symbols)

| Portfolio | Trades | WR% | P&L | MaxDD | Sharpe | PF |
|-----------|--------|-----|-----|-------|--------|-----|
| MAX | 432 | 56.5% | -$19 | 0.4% | 9.22 | 0.88 |
| CARVER | 495 | 37.6% | -$49 | 0.6% | -3.09 | 0.69 |
| MAX_CONSENSUS | 520 | 35.8% | -$96 | 1.1% | -6.02 | 0.65 |
| SMART | 468 | 60.7% | -$983 | 11.4% | 8.81 | 0.86 |
| HYBRID | 518 | 51.7% | -$1,830 | 20.2% | 3.63 | 0.75 |
| CONSERVATIVE | 605 | 41.0% | -$2,326 | 30.3% | -2.76 | 0.83 |

#### 6-Month Backtest (17 symbols)

| Portfolio | Trades | WR% | P&L | MaxDD | Sharpe |
|-----------|--------|-----|-----|-------|--------|
| MAX | 880 | 56.9% | -$36 | 0.9% | 8.78 |
| CARVER | 998 | 38.4% | -$102 | 1.3% | -3.94 |
| SMART | 945 | 59.7% | -$1,944 | 27.0% | 8.29 |
| HYBRID | 1050 | 53.8% | -$2,536 | 32.1% | 4.41 |
| CONSERVATIVE | 1210 | 41.2% | -$4,382 | 53.5% | -3.14 |

</details>

### Key Findings

1. **ALL portfolios profitable** with full 27-symbol universe (+$5K to +$15K)
2. **MAX has best Sharpe** (19.93) and **lowest drawdown** (6.8%) — capital preservation champion
3. **CON wins on absolute P&L** (+$15,036, +150%) — simplicity works when universe is complete
4. **SMART has best WR** (64.6%) thanks to A1 partial exits
5. **International is critical**: 46% of P&L comes from Europe + Asia. Backtests without them are misleading
6. **CONSENSUS approach rejected** — requiring portfolio agreement diluted best filters (-$96, Sharpe -6.02)

---

## Component Design

### Entry Rules (Combined Best)

| Rule | Source | Implementation |
|------|--------|----------------|
| Quality Gate | ALL | EXCELLENT or GOOD only |
| Score Threshold | CON | >= 40 (>= 50 for US stocks) |
| Regime Alignment | CON/SMART | Long in BULL/SIDEWAYS, Short in BEAR/SIDEWAYS |
| Momentum (A2) | SMART | 2 consecutive bars (1 for crypto) |
| Volume (A3) | SMART | Current > 1.3x 20-bar avg (0.8x for crypto) |
| Efficiency Ratio | CON | >= 0.12 (>= 0.20 for US stocks) |
| Quantum Exclusion | CON | IONQ, RGTI, QBTS, ARQQ, QUBT excluded |

### Exit Rules (Combined Best)

| Rule | Source | Implementation |
|------|--------|----------------|
| Partial Exit (A1) | SMART | Take 50% at +2.5% profit |
| Time Exit (A4) | SMART | 24h for crypto, 48h for stocks |
| Tiered Trailing | CARVER | Tighten at +1.5% (1.0x ATR), +3% (0.75x ATR) |
| Signal-Aware V2 | HYBRID | Hold on trailing stop if no opposing signal |
| Breakeven | CON | Move stop to entry at +0.75% |

### Position Sizing (CARVER-based)

| Component | Formula |
|-----------|---------|
| Base Risk | 1% of equity per trade |
| Stop Distance | 1.5x ATR (CARVER style) |
| Kelly Adjustment | Half-Kelly after 20 trades (2-10% range) |
| Transition Multiplier | 0.5x in LATE phase, 0.7x in SIDEWAYS |
| Score Adjustment | 100% at score 80+, 85% at 60+, 70% below |

### Regional Allocation

| Market | Priority | Max Positions | Special Rules |
|--------|----------|---------------|---------------|
| International | 1st | 7 | Best performer (55.8% WR) |
| Crypto | 2nd | 2 | 24h time exit, BTC/ETH first |
| Leveraged ETFs | 3rd | 1 | 3.0x ATR trailing |
| US Stocks | 4th | 2 | Score >= 50, ER >= 0.20 |

---

## Implementation Options

### Option A: Consensus (Enter when 3+ agree) [TESTED]
- **Pros**: High conviction, fewer false signals
- **Cons**: Lower win rate (35.8%), worse performance than individual portfolios
- **Result**: -$96 P&L, -6.02 Sharpe - REJECTED

### Option B: Best-of (Asset-class specific rules) [IMPLEMENTED - WINNER]
- **Pros**: Optimized per market type, combines best filters
- **Cons**: Complexity, may overfit (pending CPCV validation)
- **Result (17 sym)**: -$19 P&L, 9.22 Sharpe, 0.4% MaxDD
- **Result (27 sym)**: +$6,991 P&L, 19.93 Sharpe, 6.8% MaxDD - BEST

### Option C: Ensemble (Average scores) [NOT TESTED]
- **Pros**: Smooth signal, reduces noise
- **Cons**: Dilutes strong signals

### Option D: Adaptive (Switch by regime) [NOT TESTED]
- **Pros**: Context-aware
- **Cons**: Regime detection lag, transition risk

---

## Expected Performance

Based on 6-month backtest with 27 symbols (2026-01-26):

| Metric | MAX | CON (Best P&L) | SMART (Best WR) |
|--------|-----|-----------------|-----------------|
| Win Rate | 61.0% | 48.2% | 64.6% |
| Max Drawdown | **6.8%** | 8.0% | 9.8% |
| Sharpe Ratio | **19.93** | 5.52 | 19.68 |
| Profit Factor | **1.28** | 1.33 | 1.25 |
| P&L (6mo) | +$6,991 | +$15,036 | +$8,531 |
| Return | +70% | +150% | +85% |

**MAX's role**: Best risk-adjusted returns (highest Sharpe, lowest MaxDD). Not the highest P&L — CON wins there — but the smoothest equity curve.

**Recommendation**: MAX complements rather than replaces. Consider:
1. Adding as 5th portfolio for risk-adjusted benchmark
2. Or replacing CARVER (lowest Sharpe at 3.11, lowest PF at 1.18)
3. Pending: CPCV parameter validation before production deployment

---

## Config.yaml Settings

```yaml
# MAX Portfolio (if implemented)
max:
  enabled: true

  # Entry thresholds
  entry:
    min_quality: "GOOD"
    min_score: 40
    us_stocks:
      min_score: 50
      min_efficiency_ratio: 0.20

  # Exit rules
  exit:
    partial_exit_pct: 2.5        # A1
    partial_exit_ratio: 0.50     # Take 50%
    time_exit_hours_crypto: 24   # A4 crypto
    time_exit_hours_stocks: 48   # A4 stocks

  # Position sizing (CARVER-based)
  sizing:
    atr_risk_pct: 1.0
    atr_multiplier: 1.5
    kelly_min_trades: 20
    kelly_default: 0.02
    kelly_max: 0.10

  # Regime adjustments
  regime:
    late_multiplier: 0.5
    sideways_multiplier: 0.7
    neutral_multiplier: 0.7

  # Score-based sizing
  score_scaling:
    excellent_threshold: 80
    good_threshold: 60
    excellent_mult: 1.0
    good_mult: 0.85
    default_mult: 0.7
```

---

## Files

- **Backtests**: `backtests/backtest_max_portfolio.py`, `backtest_max_improved.py`, `backtest_max_extended.py`
- **CPCV Optimizer**: `backtests/cpcv_parameter_optimizer.py` (parameter validation)
- **Documentation**: `docs/MAX_PORTFOLIO_SPECIFICATION.md`

---

## Conclusion

With the full 27-symbol universe (including international markets), MAX achieves:
- **Best Sharpe ratio** (19.93) across all 5 portfolios
- **Lowest drawdown** (6.8%) — best capital preservation
- **Strong P&L** (+$6,991, +70%) — profitable, not just breakeven
- **High win rate** (61.0%) — second only to SMART (64.6%)

### Why MAX Outperforms on Risk Metrics

1. **Stricter US stock filters** (score >= 50, ER >= 0.20) - Limits exposure to worst-performing region
2. **CARVER position sizing** - ATR-based sizing limits exposure to volatile moves
3. **Combined momentum + volume + regime** - Multiple confirmation layers reduce false entries
4. **Crypto position limits** (max 2) - Prevents over-concentration in correlated assets
5. **24h crypto time exit** - Avoids holding losers too long
6. **International priority** - Emphasizes best-performing markets (Europe + Asia = 46% of P&L)

### Trade-offs

- **Lower P&L** (+$6,991 vs +$15,036 for CON) - Tighter filters mean fewer trades
- **Lower WR** (61.0% vs 64.6% for SMART) - More selective entry criteria
- **Complexity** - Combines 4 different rule sets

### Use Cases

MAX is ideal for:
- **Risk-adjusted benchmark** — highest Sharpe across all portfolios
- **Capital preservation** — lowest drawdown (6.8%)
- **Smooth equity curve** — fewer large swings than CON or SMART
- **CPCV validation candidate** — complex rules need overfitting verification

### Ranking by Use Case

| Goal | Best Portfolio | Runner-up |
|------|---------------|-----------|
| Max absolute P&L | CON (+$15K) | SMART (+$8.5K) |
| Best risk-adjusted | **MAX** (Sharpe 19.93) | SMART (19.68) |
| Lowest drawdown | **MAX** (6.8%) | CON (8.0%) |
| Highest win rate | SMART (64.6%) | **MAX** (61.0%) |
| Simplest rules | CON | CARVER |

---

## Future Enhancements

Potential improvements to test:
1. **Adaptive regime switching** - Use SMART in BULL, CARVER in BEAR
2. **Dynamic position sizing** - Scale up after consecutive wins
3. **Sector rotation** - Prioritize best-performing sectors
4. **Machine learning ensemble** - Train model on portfolio agreement signals
