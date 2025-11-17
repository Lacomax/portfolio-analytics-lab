# Trading Bot Examples

Quick start examples for using the DAX trading system.

## Available Examples

### Example 1: Simple Backtest (`example_1_simple_backtest.py`)

Run a basic backtest with a single strategy.

```bash
python examples/example_1_simple_backtest.py
```

**What it does:**
- Loads historical data
- Runs backtest with default strategy
- Displays performance metrics
- Shows returns, Sharpe ratio, win rate, etc.

**Use when:** You want to quickly test a strategy on historical data.

---

### Example 2: Parameter Optimization (`example_2_optimization.py`)

Optimize strategy parameters using genetic algorithms.

```bash
python examples/example_2_optimization.py
```

**What it does:**
- Defines parameter space to optimize
- Runs improved genetic algorithm
- Finds best parameter combination
- Saves results to JSON

**Use when:** You want to find optimal parameters for your strategy.

**Advanced:** Change `method` to:
- `"improved_genetic"` - Enhanced genetic algorithm (default)
- `"bayesian"` - Bayesian optimization (efficient)
- `"multi_objective"` - Optimize multiple objectives
- `"hybrid"` - Combines multiple methods (best)

---

### Example 3: Live Trading Setup (`example_3_live_trading.py`)

Configure and run live trading or notification-only mode.

```bash
python examples/example_3_live_trading.py
```

**What it does:**
- Shows different trading mode configurations
- Explains paper/live/notify_only modes
- Demonstrates execution modes (automatic/manual/notify)
- Creates trading engine (doesn't actually start trading)

**Use when:** You're ready to move from backtesting to live trading.

**IMPORTANT:**
- Start with `mode="paper"` and `execution_mode="manual_approval"`
- Test thoroughly before using `mode="live"`
- Never use `mode="live"` without extensive testing

**Trading Modes:**
- `backtest`: Historical testing
- `paper`: Paper trading with live data (no real money)
- `live`: Live trading with real money ⚠️
- `notify_only`: Generate signals without execution

**Execution Modes:**
- `automatic`: Execute trades automatically
- `manual_approval`: Wait for Telegram approval
- `notify_only`: Only send notifications

---

## Complete Workflow

### 1. Backtest Your Strategy
```bash
python examples/example_1_simple_backtest.py
```

Check if strategy is profitable on historical data.

### 2. Optimize Parameters
```bash
python examples/example_2_optimization.py
```

Find optimal parameters for maximum performance.

### 3. Walk-Forward Validation
```python
from tests import WalkForwardAnalyzer, WalkForwardConfig

analyzer = WalkForwardAnalyzer(data)
results = analyzer.run_analysis(strategy, params, fitness)
```

Validate strategy robustness with out-of-sample testing.

### 4. Paper Trading
```bash
python examples/example_3_live_trading.py
```

Test in paper trading mode with live data (no real money).

### 5. Live Trading (After Extensive Testing!)
Only after:
- ✅ Profitable in backtest
- ✅ Optimized parameters
- ✅ Passed walk-forward validation
- ✅ Tested in paper trading for weeks
- ✅ Understood all risks

Then consider live trading with small capital.

---

## Running Examples

### Prerequisites

Install dependencies:
```bash
pip install -r requirements.txt
```

### Data Requirements

Most examples require historical data. You can:

1. **Use existing data:**
   ```bash
   # If you have OHLC_data.csv
   python examples/example_1_simple_backtest.py
   ```

2. **Download data:**
   ```python
   from data_providers import download_dax_data

   df = download_dax_data(
       start_date="2020-01-01",
       end_date="2024-12-31",
       interval="1h"
   )
   df.to_csv("OHLC_data.csv")
   ```

3. **Use demo data:**
   Some examples work with generated sample data.

### Interactive Brokers Setup

For paper/live trading (Example 3):

1. **Install TWS or IB Gateway:**
   - Download from Interactive Brokers website
   - Install and configure

2. **Enable API:**
   - Open TWS/Gateway
   - File → Global Configuration → API → Settings
   - Enable "Enable ActiveX and Socket Clients"
   - Socket Port: 7497 (paper) or 7496 (live)

3. **Test Connection:**
   ```python
   from ibkr import IBKRConnector

   connector = IBKRConnector(host="127.0.0.1", port=7497)
   if connector.connect():
       print("✅ Connected to IB")
   ```

### Telegram Bot Setup

For notifications:

1. **Create Bot:**
   - Message @BotFather on Telegram
   - Send `/newbot` and follow instructions
   - Save your bot token

2. **Get Chat ID:**
   - Message your bot
   - Visit: `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`
   - Find your chat_id in the response

3. **Configure:**
   ```python
   config = TradingConfig(
       telegram_enabled=True,
       telegram_token="YOUR_BOT_TOKEN",
       telegram_chat_id="YOUR_CHAT_ID"
   )
   ```

---

## Customization

### Create Your Own Strategy

```python
# In strategies/ directory
from .base_strategy import BaseStrategy

class MyStrategy(BaseStrategy):
    def calculate_indicators(self, df):
        # Add your indicators
        df['my_indicator'] = ...
        return df

    def generate_signals(self, df):
        # Generate signals
        signals = []
        for i in range(len(df)):
            if df['my_indicator'].iloc[i] > threshold:
                signals.append(1)  # Buy
            else:
                signals.append(0)  # Hold
        return signals
```

### Add to Backtest

```python
from strategies.my_strategy import MyStrategy

strategy = MyStrategy()
results = bot.run_backtest(df, strategy=strategy)
```

### Optimize Custom Parameters

```python
param_space = {
    'my_param1': (0, 100, 'int'),
    'my_param2': (0.1, 1.0),
    'my_threshold': (50, 150, 'int')
}

optimizer = UnifiedOptimizer(param_space, evaluate_strategy)
result = optimizer.optimize()
```

---

## Common Issues

### "No module named 'ib_async'"
```bash
pip install ib-async
```

### "Connection failed to IB"
- Check TWS/Gateway is running
- Verify API is enabled
- Check port number (7497 for paper, 7496 for live)
- Check firewall settings

### "Not enough data for indicators"
- Need minimum bars for longest indicator period
- For 50-period SMA, need at least 50 bars

### "Telegram bot not responding"
- Verify bot token is correct
- Check chat_id is correct
- Ensure bot is started: `await bot.start()`

---

## Best Practices

1. **Always Start with Backtest**
   - Test strategy on historical data first
   - Verify profitability over long period

2. **Optimize Carefully**
   - Don't overfit to historical data
   - Use walk-forward validation
   - Test on out-of-sample data

3. **Paper Trade First**
   - Test in paper trading for weeks
   - Verify execution logic works
   - Check order fills and slippage

4. **Start Small**
   - Begin with minimum capital
   - Increase gradually if profitable
   - Never risk more than you can afford to lose

5. **Monitor Closely**
   - Check logs daily
   - Review performance weekly
   - Adjust if strategy degrades

6. **Risk Management**
   - Use stop losses always
   - Limit position sizes
   - Diversify strategies
   - Never use full leverage

---

## Additional Resources

- **Documentation:** See README.md in each module directory
- **Advanced Optimization:** `optimization/README.md`
- **Metrics Guide:** `metrics/README.md`
- **Logging:** `utils/LOGGING_README.md`

---

## Support

For issues or questions:
1. Check module documentation
2. Review example code
3. Check logs for errors
4. Create GitHub issue if problem persists

---

## License

Part of DAX Trading System v2.0

**DISCLAIMER:** Trading involves risk. Past performance does not guarantee future results. Only trade with money you can afford to lose.
