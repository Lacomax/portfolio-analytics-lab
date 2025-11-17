## Advanced Trading Metrics

Professional risk and performance metrics beyond the basic Sharpe Ratio.

## Why Advanced Metrics Matter

The Sharpe Ratio is a good starting point, but it has limitations:
- Assumes returns are normally distributed (often not true)
- Penalizes upside volatility equally with downside
- Doesn't capture tail risk or extreme events
- Doesn't help with position sizing

Advanced metrics provide:
- Better understanding of downside risk
- More accurate risk-adjusted returns
- Optimal position sizing guidance
- Tail risk quantification

## Metrics Implemented

### 1. Calmar Ratio

**Formula**: `Annualized Return / Maximum Drawdown`

**What it measures**: Return per unit of worst-case loss

**Interpretation**:
- **> 2.0**: Excellent
- **1.0 - 2.0**: Good
- **0.5 - 1.0**: Fair
- **< 0.5**: Poor

**When to use**: When you want to understand returns relative to worst drawdown (better than Sharpe for strategies with fat tails)

**Example**:
```python
from metrics import CalmarRatio

calmar = CalmarRatio.calculate(returns, periods_per_year=252)
print(f"Calmar Ratio: {calmar:.2f}")
```

### 2. Sortino Ratio

**Formula**: `(Return - Risk Free Rate) / Downside Deviation`

**What it measures**: Return per unit of *bad* volatility (ignores upside volatility)

**Interpretation**:
- **> 2.0**: Excellent
- **1.0 - 2.0**: Good
- **0.5 - 1.0**: Fair
- **< 0.5**: Poor

**When to use**: Better than Sharpe for asymmetric strategies (e.g., trend following with big winners). Only penalizes downside volatility.

**Example**:
```python
from metrics import SortinoRatio

sortino = SortinoRatio.calculate(returns, risk_free_rate=0.02, periods_per_year=252)
print(f"Sortino Ratio: {sortino:.2f}")
```

### 3. Omega Ratio

**Formula**: `Probability-weighted gains / Probability-weighted losses`

**What it measures**: Ratio of gains vs losses above/below threshold

**Interpretation**:
- **> 2.0**: Excellent
- **1.5 - 2.0**: Very Good
- **1.0 - 1.5**: Good
- **< 1.0**: More losses than gains

**When to use**: Considers entire return distribution. Great for strategies with non-normal returns.

**Example**:
```python
from metrics import OmegaRatio

omega = OmegaRatio.calculate(returns, threshold=0.0)
print(f"Omega Ratio: {omega:.2f}")
```

### 4. Information Ratio

**Formula**: `(Portfolio Return - Benchmark Return) / Tracking Error`

**What it measures**: Risk-adjusted outperformance vs benchmark

**Interpretation**:
- **> 1.0**: Excellent
- **0.5 - 1.0**: Good
- **0.0 - 0.5**: Fair
- **< 0.0**: Underperforming

**When to use**: When comparing to a benchmark (e.g., DAX index)

**Example**:
```python
from metrics import InformationRatio

info_ratio = InformationRatio.calculate(
    returns=portfolio_returns,
    benchmark_returns=dax_returns,
    periods_per_year=252
)
print(f"Information Ratio: {info_ratio:.2f}")
```

### 5. Kelly Criterion

**Formula**: `(Win Rate × Avg Win - Loss Rate × Avg Loss) / Avg Win`

**What it measures**: Optimal fraction of capital to risk per trade

**Interpretation**:
- **> 0.25**: Aggressive (high edge, use cautiously)
- **0.10 - 0.25**: Moderate
- **0.05 - 0.10**: Conservative
- **< 0.05**: Very conservative or weak edge

**When to use**: For position sizing. Most traders use **Half-Kelly** or **Quarter-Kelly** for safety.

**Example**:
```python
from metrics import KellyCriterion

# From trade statistics
kelly_full = KellyCriterion.calculate(
    win_rate=0.55,
    avg_win=150,
    avg_loss=100
)

# Use half-Kelly for safety
kelly_half = kelly_full * 0.5
print(f"Recommended position size: {kelly_half*100:.1f}% of capital")

# Or from trade history
kelly_full, kelly_half, kelly_quarter = KellyCriterion.calculate_from_trades(trades_df)
```

### 6. Value at Risk (VaR)

**Formula**: `5th percentile of returns distribution (for 95% VaR)`

**What it measures**: Maximum expected loss at given confidence level

**Interpretation**: "In 95% of cases, I won't lose more than VaR"

**When to use**: Risk management, setting position limits

**Example**:
```python
from metrics import ValueAtRisk

# Historical VaR
var_95 = ValueAtRisk.calculate_historical(returns, confidence_level=0.95)
print(f"VaR (95%): {var_95*100:.2f}%")
print(f"Max expected daily loss: ${abs(var_95) * capital:,.0f}")

# Parametric VaR (assumes normal distribution)
var_95_parametric = ValueAtRisk.calculate_parametric(returns, confidence_level=0.95)
```

### 7. Conditional VaR (CVaR / Expected Shortfall)

**Formula**: `Average loss beyond VaR`

**What it measures**: Expected loss when things go *really* bad

**Interpretation**: More conservative than VaR. Better captures tail risk.

**When to use**: Stress testing, understanding worst-case scenarios

**Example**:
```python
from metrics import ConditionalVaR

cvar_95 = ConditionalVaR.calculate(returns, confidence_level=0.95)
print(f"CVaR (95%): {cvar_95*100:.2f}%")
print(f"Average tail loss: ${abs(cvar_95) * capital:,.0f}")
```

### 8. Maximum Adverse Excursion (MAE)

**What it measures**: Largest unrealized loss during a trade before exit

**When to use**: Optimizing stop-loss levels

**Example**:
```python
from metrics import MaximumAdverseExcursion

mae_stats = MaximumAdverseExcursion.calculate_from_trades(trades_df)
print(f"Mean MAE: {mae_stats['mean_mae']*100:.2f}%")
print(f"95th percentile MAE: {mae_stats['mae_95th']*100:.2f}%")
# Set stop-loss at 95th percentile MAE
```

### 9. Maximum Favorable Excursion (MFE)

**What it measures**: Largest unrealized profit during a trade before exit

**When to use**: Optimizing take-profit levels, measuring profit capture

**Example**:
```python
from metrics import MaximumFavorableExcursion

mfe_stats = MaximumFavorableExcursion.calculate_from_trades(trades_df)
print(f"Mean MFE: {mfe_stats['mean_mfe']*100:.2f}%")
print(f"Capture ratio: {mfe_stats['capture_ratio']*100:.1f}%")
# If capture ratio is low, take-profit might be too aggressive
```

### 10. Ulcer Index

**Formula**: `sqrt(mean of squared drawdowns)`

**What it measures**: Depth and duration of drawdowns

**Interpretation**:
- **< 5**: Excellent - Very stable
- **5 - 10**: Good
- **10 - 20**: Fair
- **> 20**: Poor - Severe drawdowns

**When to use**: Alternative to standard deviation. Better for strategies with long drawdowns.

**Example**:
```python
from metrics import UlcerIndex

ulcer = UlcerIndex.calculate(returns, periods_per_year=252)
print(f"Ulcer Index: {ulcer:.2f}")
```

### 11. Pain Index

**Formula**: `Average of all drawdowns`

**What it measures**: Average time/depth spent in drawdown

**When to use**: Simpler alternative to Ulcer Index

**Example**:
```python
from metrics import PainIndex

pain = PainIndex.calculate(returns)
print(f"Pain Index: {pain*100:.2f}%")
```

## Complete Example

```python
import pandas as pd
from metrics import MetricsCalculator

# Load your returns
returns = pd.Series([...])  # Your return series
trades_df = pd.DataFrame([...])  # Your trade history

# Calculate all metrics at once
calculator = MetricsCalculator(
    periods_per_year=252,  # Daily data
    risk_free_rate=0.02    # 2% annual risk-free rate
)

results = calculator.calculate_all(
    returns=returns,
    trades=trades_df,
    initial_capital=100000
)

# Print comprehensive report
calculator.print_report(results)

# Access individual metrics
calmar = results['calmar_ratio'].value
sortino = results['sortino_ratio'].value
kelly_half = results['kelly_half'].value

print(f"Use {kelly_half*100:.1f}% position size per trade")
```

## Integration with Backtest Engine

```python
# In your backtest engine, after running backtest:
from metrics import MetricsCalculator

def enhanced_backtest_metrics(backtest_result):
    """Add advanced metrics to backtest result"""

    # Extract returns
    returns = backtest_result['equity_curve'].pct_change().dropna()

    # Calculate advanced metrics
    calculator = MetricsCalculator(periods_per_year=252)
    advanced_metrics = calculator.calculate_all(
        returns=returns,
        trades=backtest_result['trades'],
        initial_capital=backtest_result['initial_capital']
    )

    # Add to result
    backtest_result['advanced_metrics'] = {
        'calmar_ratio': advanced_metrics['calmar_ratio'].value,
        'sortino_ratio': advanced_metrics['sortino_ratio'].value,
        'omega_ratio': advanced_metrics['omega_ratio'].value,
        'kelly_half': advanced_metrics['kelly_half'].value,
        'var_95': advanced_metrics['var_95'].value,
        'cvar_95': advanced_metrics['cvar_95'].value,
        'ulcer_index': advanced_metrics['ulcer_index'].value
    }

    return backtest_result
```

## Metric Selection Guide

**For general evaluation**:
- Calmar Ratio
- Sortino Ratio
- Omega Ratio

**For risk management**:
- VaR / CVaR
- Ulcer Index
- Maximum Drawdown

**For position sizing**:
- Kelly Criterion (use Half-Kelly)

**For strategy optimization**:
- MAE/MFE for stop-loss/take-profit
- Information Ratio for benchmark comparison

**For tail risk**:
- CVaR
- Ulcer Index
- Pain Index

## Comparison with Traditional Metrics

| Metric | Advantage | Limitation |
|--------|-----------|------------|
| **Sharpe Ratio** | Easy to understand | Penalizes upside volatility |
| **Calmar Ratio** | Focuses on worst loss | Single point (max DD) |
| **Sortino Ratio** | Only penalizes downside | Still assumes normality |
| **Omega Ratio** | Uses full distribution | Harder to interpret |
| **VaR/CVaR** | Tail risk quantification | Historical may not predict future |

## Recommended Metric Combinations

**For conservative strategies**:
- Calmar Ratio > 1.5
- Sortino Ratio > 2.0
- Ulcer Index < 10
- Kelly Half < 15%

**For aggressive strategies**:
- Omega Ratio > 1.5
- CVaR (95%) < 5%
- Kelly Half 15-25%

**For production systems**:
- Monitor all metrics
- Set alerts for metric degradation
- Adjust position sizing based on Kelly
- Use VaR/CVaR for risk limits

## References

- Sortino, F. A., & van der Meer, R. (1991). "Downside risk"
- Keating, C., & Shadwick, W. F. (2002). "The Omega function"
- Kelly, J. (1956). "A new interpretation of information rate"
- Martin, P., & McCann, B. (1989). "The Ulcer Index"
- Rockafellar, R. T., & Uryasev, S. (2000). "Optimization of conditional value-at-risk"

## License

Part of DAX Trading System v2.0
