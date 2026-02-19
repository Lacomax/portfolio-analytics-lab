# Analytics Modules - Complete Reference

## Overview

The trading bot includes comprehensive analytics for trade performance analysis, alpha decay detection, and risk metrics.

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

**Output**:
```python
{
    'sharpe_30d': 1.45,
    'sharpe_6m': 2.10,
    'sharpe_ratio': 0.69,  # 69% < 70% threshold
    'is_degrading': True,
    'severity': 'WARNING',
    'recommendation': 'Investigate recent performance, consider parameter adjustment'
}
```

---

#### check_all_portfolios(state)

Runs alpha decay check for all 5 portfolios:

```python
results = {}
for portfolio in ['conservative', 'hybrid', 'smart', 'carver', 'max']:
    trades = state[portfolio]['closed_trades']
    results[portfolio] = detect_alpha_decay(trades)

return results
```

**Usage** (via Telegram):
```
/alpha

# Output:
# CON: ✅ NO DEGRADATION (92%)
# HYB: ✅ NO DEGRADATION (85%)
# SMART: ⚠️ WARNING (67%)
# CVR: ✅ NO DEGRADATION (78%)
# MAX: ✅ NO DEGRADATION (91%)
```

---

## src/analytics/trade_analytics.py

### Purpose

Comprehensive trade performance analysis powering `/analytics` Telegram command.

### Key Functions

#### calculate_win_rate_by_dimension(trades, dimension)

Analyzes win rate by:
- **symbol**: Which symbols perform best?
- **hour**: Which trading hours are best?
- **day**: Monday vs Friday performance?
- **direction**: LONG vs SHORT performance?
- **exit_reason**: Target hit vs Stop hit vs Trailing?
- **quality**: EXCELLENT vs GOOD vs FAIR signals?

**Example Output**:
```python
# By hour
{
    9: {'trades': 15, 'wins': 7, 'win_rate': 0.47},
    10: {'trades': 28, 'wins': 20, 'win_rate': 0.71},  # Best hour
    11: {'trades': 22, 'wins': 14, 'win_rate': 0.64},
    ...
}
```

---

#### calculate_sharpe_sortino(trades, risk_free_rate=0.05)

**Sharpe Ratio**: Measures risk-adjusted return
```python
sharpe = (mean_return - risk_free / 250) / std_return * sqrt(250)
```

**Sortino Ratio**: Only penalizes downside volatility
```python
downside_returns = [r for r in returns if r < 0]
downside_std = np.std(downside_returns)
sortino = (mean_return - risk_free / 250) / downside_std * sqrt(250)
```

**Why Sortino?**: Upside volatility is good, Sortino only counts downside risk.

---

#### analyze_profit_factor(trades)

**Formula**:
```python
total_wins = sum(t['pnl'] for t in trades if t['pnl'] > 0)
total_losses = abs(sum(t['pnl'] for t in trades if t['pnl'] < 0))

profit_factor = total_wins / total_losses if total_losses > 0 else float('inf')
```

**Interpretation**:
| Profit Factor | Rating | Meaning |
|---------------|--------|---------|
| > 2.0 | Excellent | Win $2 for every $1 lost |
| 1.5 - 2.0 | Good | Profitable with cushion |
| 1.0 - 1.5 | Fair | Marginally profitable |
| < 1.0 | Poor | Losing strategy |

**Cap**: Limited to 100.0 to prevent infinity from zero losses.

---

#### find_best_worst_trades(trades, n=5)

Returns top N and bottom N trades by P&L:

```python
# Sort by P&L
sorted_trades = sorted(trades, key=lambda t: t['pnl'], reverse=True)

best = sorted_trades[:n]
worst = sorted_trades[-n:]

return {
    'best': best,
    'worst': worst
}
```

**Used in**:  `/analytics` command to show:
```
🏆 BEST TRADES:
  1. BTC-USD LONG +$350 (Jan 19, 16:45)
  2. ETH-USD LONG +$280 (Jan 18, 14:20)

😢 WORST TRADES:
  1. TSLA LONG -$150 (Jan 20, 10:15)
  2. AAPL SHORT -$120 (Jan 19, 13:45)
```

---

## src/analytics/performance.py

### Purpose

General performance metrics for analysis scripts.

### Key Functions

#### calculate_max_drawdown(equity_curve)

**Formula**:
```python
# Track running maximum
running_max = np.maximum.accumulate(equity_curve)

# Drawdown at each point
drawdown = (equity_curve - running_max) / running_max

# Maximum drawdown
max_dd = drawdown.min()
```

**Example**:
```
Equity curve: [10000, 10500, 10200, 9800, 10100]
Running max:  [10000, 10500, 10500, 10500, 10500]
Drawdown:     [0%, 0%, -2.86%, -6.67%, -3.81%]
Max DD: -6.67%
```

---

#### calculate_expectancy(trades)

**Formula**:
```python
win_rate = wins / total_trades
avg_win = mean([t['pnl'] for t in trades if t['pnl'] > 0])
avg_loss = mean([t['pnl'] for t in trades if t['pnl'] < 0])

expectancy = (win_rate * avg_win) - ((1 - win_rate) * abs(avg_loss))
```

**Interpretation**:
- Expectancy > 0: Profitable on average
- Expectancy = $50: Expect to make $50 per trade long-term

**Example**:
```
Win rate: 60%
Avg win: $100
Avg loss: $60

Expectancy = (0.60 × 100) - (0.40 × 60)
           = 60 - 24
           = $36 per trade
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

### alpha_decay Section (Recommended to Add)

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

### /analytics

**Powered by**: `src/analytics/trade_analytics.py`

**Shows**:
- P&L by direction (LONG vs SHORT)
- Top 5 symbols by P&L
- Best/worst trades
- Win rate by hour
- Exit reason distribution

**Implementation**:
```python
# telegram_daemon.py
async def cmd_analytics(self, update, context):
    from src.analytics.trade_analytics import TradeAnalytics

    state = self.load_state()
    portfolio = context.args[0] if context.args else 'reddit'

    analyzer = TradeAnalytics(state[portfolio]['closed_trades'])

    # Win rate by symbol
    by_symbol = analyzer.calculate_win_rate_by_dimension('symbol')

    # Format and send
    msg = format_analytics(by_symbol, ...)
    await context.bot.send_message(chat_id, msg)
```

---

### /alpha

**Powered by**: `src/analytics/alpha_decay.py`

**Shows**:
- 30-day vs 6-month Sharpe ratio
- Win rate change
- Profit factor change
- Degradation status (OK/WARNING/CRITICAL)

**Implementation**:
```python
# telegram_daemon.py
async def cmd_alpha(self, update, context):
    from src.analytics.alpha_decay import check_all_portfolios

    state = self.load_state()
    results = check_all_portfolios(state)

    # Format results
    msg = format_alpha_results(results)
    await context.bot.send_message(chat_id, msg)
```

---

## Related Documentation

- `docs/EXAMPLES.md` - Sample analytics outputs
- `docs/configuration.md` - Analytics config reference
- `CLAUDE.md` - Quick command reference
