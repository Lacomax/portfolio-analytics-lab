# Historical Research & Optimization Archive (2024)

This document consolidates historical research and optimization work from 2024.
For current trading parameters, see `CLAUDE.md`.

---

## Research Summary (Nov 2024)

### Key Findings for DAX Trading

**Sources consulted:**
- QuantifiedStrategies.com - DAX Trading Strategy Backtest (2024)
- Unger Academy - Winning Trading Strategies for DAX Futures
- Linda Raschke - MACD 3-10-16 Settings (Industry Standard)
- 2025 Study - RSI+Bollinger reliability over 100 years data

**Conclusions:**
- DAX is mean-reverting (reversal strategies work best)
- Linda Raschke MACD (3-10-16) outperforms standard (12-26-9) for intraday
- RSI + Bollinger Bands most reliable combination (60-65% win rate)
- Gap Trading works BETTER on DAX than S&P 500
- Optimal stop loss: 100 points for DAX futures
- Best hours: 10:00-16:00 CET

---

## Optimized Parameters (2024)

### RSI
```python
rsi_period = 14
oversold = 30
overbought = 70
```

### MACD (Linda Raschke)
```python
macd_fast = 3
macd_slow = 10
macd_signal = 16
use_sma = True  # SMA instead of EMA
```

### Bollinger Bands
```python
bb_period = 20
bb_std = 2.0
```

### Stochastic
```python
stoch_period = 14
oversold = 20
overbought = 80
```

---

## Validated Symbols (Jan 2024)

Original 12 symbols validated after 0.12% transaction costs:

| Symbol | Category | Alpha | Win Rate | PF |
|--------|----------|-------|----------|-----|
| LAZR | Lidar | +114.84% | 66.2% | 1.55 |
| ARQQ | Quantum | +71.08% | 68.2% | 1.49 |
| WKHS | EV | +65.04% | 61.6% | 1.23 |
| RGTI | Quantum | +63.58% | 76.6% | 1.69 |
| QUBT | Quantum | +63.22% | 75.1% | 1.70 |
| IONQ | Quantum | +53.72% | 74.6% | 1.76 |
| LCID | EV | +52.29% | 59.4% | 1.23 |
| RIOT | BTC Miner | +43.87% | 74.8% | 1.59 |
| BITF | BTC Miner | +41.70% | 74.2% | 1.61 |
| OPEN | Tech | +39.38% | 63.2% | 1.19 |
| QBTS | Quantum | +39.11% | 67.1% | 1.50 |
| FCEL | Clean Energy | +27.50% | 60.4% | 1.28 |

---

## Transaction Cost Model

Applied realistic costs:
- Spread: 0.03% (half-spread per side)
- Slippage: 0.02% (market impact)
- Commission: 0.01%
- **Total round-trip: 0.12%**

---

## Walk-Forward Validation Settings

```python
train_period = 180 days  # 6 months
test_period = 60 days    # 2 months
step_forward = 30 days   # 1 month
min_windows = 10

# Acceptance criteria
consistency_score > 70%
profitable_windows > 70%
degradation < 20%
sharpe_ratio_oos > 1.5
```

---

## Risk Management Guidelines

```python
risk_per_trade = 1.5%
max_positions = 3
stop_loss = 8%
target_gain = 12%
max_daily_loss = 5%
max_consecutive_losses = 3
```

---

## Archived Files

This document consolidates:
- OPTIMIZATION_REPORT.md
- OPTIMIZATION_RESULTS.md
- OPTIMIZATION_SUMMARY_2024.md
- STRATEGY_RESEARCH_2024.md

---

*Archive created: 2026-01-08*
*For current parameters, see CLAUDE.md*
