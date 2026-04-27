# Analytics Modules - Complete Reference

## Overview

The trading bot includes comprehensive analytics for trade performance analysis, alpha decay detection, transaction cost analysis, and risk metrics.

**Current modules**:
- `src/analytics/alpha_decay.py` -- Strategy degradation detection
- `src/risk/var_calculator.py` -- VaR/CVaR risk calculator
- `src/utils/trade_stats.py` -- Trade statistics (win rate, profit factor, expectancy)

**TCA (Transaction Cost Analysis)** is NOT a standalone module; it is distributed:
- `src.core.types.Position.ib_execution` -- per-position fill data captured at entry
- `src/ib_live/ib_executor.py` -- updates `ib_execution` for dual paper/IB tracking
- `src/paper_trading/entry_pipeline.py` -- records signal price for slippage measurement
- `src/telegram/commands_basic.py::cmd_slippage` -- Telegram `/slippage` aggregates and reports

TCA was inlined into the unified executor (v3.103.0+) and lives at the call sites above; there is no standalone `src/analytics/tca.py`.

---

## src/analytics/alpha_decay.py

### Purpose

Monitors **strategy degradation** by comparing recent performance (30 days) vs historical performance (6 months).

**Research basis**: Reddit research found strategies degrade 5-10% annually. Early detection prevents losses.

### Key Functions

#### calculate_sharpe(trades, risk_free_rate=0.05)

**Formula**:
```python
# Daily returns
returns = [trade['pnl_pct'] for trade in trades]
mean_return = np.mean(returns)
std_return = np.std(returns)

# Sharpe Ratio (annualized)
sharpe = (mean_return - risk_free_rate / 250) / std_return * np.sqrt(250)
```

**Parameters**:
- `risk_free_rate`: Annual risk-free rate (default: 5% = 0.05)
- Returns: 250 trading days per year

**Interpretation**:
| Sharpe Ratio | Rating | Meaning |
|--------------|--------|---------|
| > 2.0 | Excellent | Institutional-grade |
| 1.0 - 2.0 | Good | Retail acceptable |
| 0.5 - 1.0 | Fair | Marginal |
| < 0.5 | Poor | Not viable |

---

#### detect_alpha_decay(trades, min_trades_30d=10, sharpe_threshold=0.70)

**Logic**:
```python
# Split trades
trades_30d = [t for t in trades if days_ago(t) <= 30]
trades_6m = [t for t in trades if days_ago(t) <= 180]

# Calculate metrics for both periods
sharpe_30d = calculate_sharpe(trades_30d)
sharpe_6m = calculate_sharpe(trades_6m)

# Compare
sharpe_ratio = sharpe_30d / sharpe_6m

if sharpe_ratio < sharpe_threshold:  # < 70%
    is_degrading = True
    severity = "WARNING"
    if sharpe_ratio < 0.50:  # < 50%
        severity = "CRITICAL"
```

**Thresholds** (from config):
- `sharpe_threshold: 0.70` - Alert if 30d Sharpe < 70% of 6m
- `wr_drop_threshold: 15.0` - Alert if win rate drops > 15 percentage points
- `min_trades_30d: 10` - Minimum trades in 30d for valid analysis

**Output** (AlphaDecayMetrics dataclass):
```python
AlphaDecayMetrics(
    sharpe_30d=1.45,
    sharpe_6m=2.10,
    sharpe_ratio=0.69,      # 69% < 70% threshold
    win_rate_30d=0.55,
    win_rate_6m=0.62,
    wr_delta=-7.0,
    profit_factor_30d=1.3,
    profit_factor_6m=1.8,
    is_degrading=True,
    alert_level='WARNING',
    message='Investigate recent performance, consider parameter adjustment'
)
```

---

## Transaction Cost Analysis (TCA)

TCA is event-driven and lives where the events occur. Since v3.103.0 (unified executor), there is no standalone `src/analytics/tca.py`; slippage data is captured inline and aggregated on demand.

| Location | What happens |
|----------|-------------|
| `src/core/types.py` — `Position.ib_execution` | Each `Position` carries an `ib_execution: dict[str, Any] \| None` field that stores fill data (price, order ID, status) captured at IB entry for paper-vs-IB comparison. |
| `src/ib_live/ib_executor.py` (~line 614) | Updates `ib_execution` when an IB fill arrives and records exit fill price + reason on close. |
| `src/paper_trading/entry_pipeline.py` (~line 1105) | Records the signal price at entry time so slippage (signal price vs actual fill) can be measured later. |
| `src/telegram/commands_basic.py::cmd_slippage` | `/slippage` Telegram command — aggregates per-symbol slippage from closed trades' `ib_execution` data and reports to the user. This is the sole user-facing entry point for TCA. |

Historical context: before v3.103.0 a standalone `src/analytics/tca.py` was planned; the unified executor inlined it instead.

---

## src/risk/var_calculator.py

### Purpose

**Value at Risk (VaR)** and **Conditional VaR (CVaR / Expected Shortfall)** calculator. Used by dynamic circuit breakers and the `/metrics` Telegram command.

### Key Functions

#### calculate_historical_var(returns, confidence=0.95)

Uses historical simulation (non-parametric) -- no distribution assumptions.

```python
from src.risk.var_calculator import calculate_historical_var

returns = [0.01, -0.02, 0.005, -0.03, ...]
var_95 = calculate_historical_var(returns, confidence=0.95)
# Returns: 2.5 (meaning 95% confident portfolio won't lose > 2.5% in one period)
```

#### calculate_cvar(returns, confidence=0.95)

CVaR (Expected Shortfall) answers: "If we exceed VaR, what is the average loss?"

```python
from src.risk.var_calculator import calculate_cvar
cvar_95 = calculate_cvar(returns, confidence=0.95)
```

---

## src/utils/trade_stats.py

### Purpose

Centralized trade statistics used by multiple modules (Telegram `/metrics`, dashboard, CLI).

### Key Function

#### calc_closed_trades_stats(trades)

Computes win rate, profit factor, expectancy, max drawdown, and related metrics from a list of closed trades.

**Profit Factor Interpretation**:
| Profit Factor | Rating | Meaning |
|---------------|--------|---------|
| > 2.0 | Excellent | Win $2 for every $1 lost |
| 1.5 - 2.0 | Good | Profitable with cushion |
| 1.0 - 1.5 | Fair | Marginally profitable |
| < 1.0 | Poor | Losing strategy |

**Expectancy Formula**:
```
Expectancy = (win_rate * avg_win) - ((1 - win_rate) * abs(avg_loss))

Example:
Win rate: 60%, Avg win: $100, Avg loss: $60
Expectancy = (0.60 x 100) - (0.40 x 60) = $36 per trade
```

---

## Configuration

### analytics Section

```yaml
analytics:
  risk_free_rate: 0.05           # 5% annual (T-Bill rate)
  default_initial_capital: 10000
  min_trades_for_analysis: 5     # Min trades for valid statistics
  lookback_days: 30              # Default lookback window
```

### alpha_decay Section

```yaml
alpha_decay:
  min_trades_30d: 10             # Min trades in 30d window
  min_trades_6m: 30              # Min trades in 6m window
  sharpe_threshold: 0.70         # Alert if 30d < 70% of 6m
  wr_drop_threshold: 15.0        # Alert if WR drops > 15pp
  pf_threshold: 1.0              # Alert if PF < 1.0
```

---

## Telegram Commands Using Analytics

### /metrics

**Powered by**: `src/analytics/alpha_decay.py` + `src/utils/trade_stats.py` + `src/risk/var_calculator.py`

**Shows** (unified metrics table for all 5 portfolios):
- Win rate, Sharpe ratio, profit factor
- Alpha decay status (30d vs 6m comparison)
- VaR/CVaR at 95% confidence
- Total trades, net P&L

**Implementation** (in `src/telegram/commands_analytics.py`):
```python
async def cmd_metrics(update, context, bot):
    from src.analytics.alpha_decay import detect_alpha_decay
    from src.risk.var_calculator import calculate_historical_var, calculate_cvar

    state = bot.load_state()
    for portfolio_name in ['conservative', 'hybrid', 'smart', 'carver', 'max']:
        trades = state[portfolio_name]['closed_trades']
        alpha_metrics = detect_alpha_decay(trades)
        # ... format and send
```

---

### /slippage

**Powered by**: `src/telegram/commands_basic.py::cmd_slippage` (reads `Position.ib_execution` data from closed trades)

**Shows**:
- Average slippage per symbol (signal price vs IB fill price)
- Per-portfolio execution quality summary

---

## Related Documentation

- `docs/configuration.md` - Analytics config reference
- `docs/portfolios.md` - Portfolio strategy documentation
- `CLAUDE.md` - Quick command reference
