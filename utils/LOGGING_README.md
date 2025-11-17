# Professional Logging System

Advanced logging system using `loguru` with specialized handlers for trading applications.

## Features

- **Colored Console Output**: Easy-to-read colored logs in terminal
- **Separate Log Files**: Different files for trades, errors, performance, optimization
- **Automatic Rotation**: Rotate logs by size or time
- **Log Retention**: Automatically delete old logs
- **Compression**: Compress old logs to save space
- **Structured Logging**: Add context to log messages
- **Backtrace & Diagnostics**: Detailed error tracebacks
- **Performance Tracking**: Dedicated performance metrics logging

## Log Files Created

| File | Purpose | Rotation | Retention |
|------|---------|----------|-----------|
| `app_{date}.log` | General application logs | 100 MB | 30 days |
| `trades_{date}.log` | Trade signals, orders, fills | 100 MB | 30 days |
| `errors_{date}.log` | Errors and exceptions | 100 MB | 90 days |
| `performance_{date}.log` | Performance metrics | 1 day | 30 days |
| `optimization_{date}.log` | Optimization results | 1 day | 30 days |

## Quick Start

```python
from utils.logger import TradingLogger

# Initialize logger
logger = TradingLogger(
    log_dir="logs",
    level="INFO",
    rotation="100 MB",
    retention="30 days",
    compression="zip"
)

# Log a trade signal
logger.log_trade_signal(
    symbol="FDAX",
    signal_type="LONG",
    price=18500.0,
    confidence=0.75,
    strategy="MACD_Triple",
    reason="MACD bullish crossover"
)

# Log an order
logger.log_order_placement(
    order_id="ORD_001",
    symbol="FDAX",
    side="BUY",
    quantity=1.0,
    order_type="MARKET",
    stop_loss=18400.0,
    take_profit=18650.0
)

# Log trade closure
logger.log_trade_closed(
    symbol="FDAX",
    side="LONG",
    entry_price=18502.5,
    exit_price=18645.0,
    quantity=1.0,
    pnl=142.5,
    pnl_percent=0.0077,
    duration="2h 15m"
)

# Log daily summary
logger.log_daily_summary(
    date="2025-11-17",
    total_trades=5,
    winning_trades=3,
    losing_trades=2,
    daily_pnl=450.75,
    cumulative_pnl=12500.0,
    win_rate=0.60,
    sharpe_ratio=1.85
)

# Log performance metrics
logger.log_performance_metrics({
    'calmar_ratio': 1.65,
    'sortino_ratio': 2.10,
    'omega_ratio': 1.75
})

# Log errors with context
try:
    # Your code
    pass
except Exception as e:
    logger.log_error_with_context(
        e,
        context={'symbol': 'FDAX', 'action': 'order_placement'},
        critical=False
    )
```

## Convenience Functions

```python
from utils.logger import log_signal, log_trade, log_error, log_performance

# Quick logging
log_signal("FDAX", "LONG", 18500.0, 0.75, "MACD_Triple", "Bullish crossover")
log_trade("ORD_001", "FDAX", "BUY", 1.0, 18502.5)
log_error(exception, context={'symbol': 'FDAX'})
log_performance({'sharpe': 1.85, 'calmar': 1.65})
```

## Integration with Trading Bot

### In Main Trading Loop

```python
from utils.logger import TradingLogger

logger = TradingLogger()

# At bot startup
logger.log_system_status(
    status="STARTING",
    capital=100000.0,
    positions=0,
    open_orders=0,
    connection_status="CONNECTING"
)

# During trading
for signal in strategy.generate_signals(data):
    if signal['action'] != 'HOLD':
        logger.log_trade_signal(
            symbol=signal['symbol'],
            signal_type=signal['action'],
            price=signal['price'],
            confidence=signal['confidence'],
            strategy=signal['strategy'],
            reason=signal['reason']
        )

        # Place order
        try:
            order = broker.place_order(signal)
            logger.log_order_placement(
                order_id=order.id,
                symbol=signal['symbol'],
                side=signal['action'],
                quantity=signal['quantity'],
                order_type='MARKET'
            )
        except Exception as e:
            logger.log_error_with_context(
                e,
                context={'signal': signal, 'action': 'place_order'}
            )

# End of day
logger.log_daily_summary(
    date=today,
    total_trades=stats['total_trades'],
    winning_trades=stats['winning_trades'],
    losing_trades=stats['losing_trades'],
    daily_pnl=stats['daily_pnl'],
    cumulative_pnl=stats['cumulative_pnl'],
    win_rate=stats['win_rate'],
    sharpe_ratio=stats['sharpe_ratio']
)
```

### In Backtest Engine

```python
from utils.logger import TradingLogger

logger = TradingLogger()

def run_backtest(strategy, data, config):
    logger.log_backtest_start(
        strategy=strategy.name,
        start_date=data.index[0].strftime('%Y-%m-%d'),
        end_date=data.index[-1].strftime('%Y-%m-%d'),
        initial_capital=config.initial_capital
    )

    # Run backtest
    results = backtest_engine.run(strategy, data)

    logger.log_backtest_complete(
        strategy=strategy.name,
        total_return=results['total_return'],
        sharpe_ratio=results['sharpe_ratio'],
        max_drawdown=results['max_drawdown'],
        num_trades=results['num_trades'],
        win_rate=results['win_rate']
    )

    return results
```

### In Optimization

```python
from utils.logger import TradingLogger

logger = TradingLogger()

def optimize_strategy(strategy, data, param_space):
    logger.log_optimization_start(
        method="Improved Genetic",
        parameter_space=param_space,
        n_evaluations=1000
    )

    start_time = time.time()
    best_params, best_fitness = optimizer.optimize()
    duration = time.time() - start_time

    logger.log_optimization_result(
        method="Improved Genetic",
        best_fitness=best_fitness,
        best_parameters=best_params,
        duration_seconds=duration
    )

    return best_params
```

### With Interactive Brokers

```python
from utils.logger import TradingLogger

logger = TradingLogger()

# Connection events
def on_connected():
    logger.log_connection_event("CONNECTED", "Interactive Brokers")

def on_disconnected():
    logger.log_connection_event("DISCONNECTED", "Interactive Brokers")

def on_error(error):
    logger.log_error_with_context(
        error,
        context={'broker': 'IB', 'connection_state': ib.isConnected()}
    )

# Order fills
def on_order_filled(trade):
    logger.log_order_fill(
        order_id=trade.order.orderId,
        symbol=trade.contract.symbol,
        side=trade.order.action,
        quantity=trade.order.totalQuantity,
        fill_price=trade.orderStatus.avgFillPrice,
        commission=trade.orderStatus.commission
    )
```

## Log Levels

- **DEBUG**: Detailed information for debugging (data updates, calculations)
- **INFO**: General information (signals, orders, status)
- **WARNING**: Warning messages (unusual but not error)
- **ERROR**: Error messages (recoverable errors)
- **CRITICAL**: Critical errors (system failure)

## Configuration Options

### Log Directory
```python
logger = TradingLogger(log_dir="logs")  # Default
logger = TradingLogger(log_dir="/var/log/trading")  # Custom path
```

### Log Level
```python
logger = TradingLogger(level="INFO")  # Production
logger = TradingLogger(level="DEBUG")  # Development
logger = TradingLogger(level="WARNING")  # Quiet mode
```

### Rotation
```python
logger = TradingLogger(rotation="100 MB")  # By size
logger = TradingLogger(rotation="1 day")  # Daily
logger = TradingLogger(rotation="1 week")  # Weekly
logger = TradingLogger(rotation="500 MB")  # Custom size
```

### Retention
```python
logger = TradingLogger(retention="30 days")  # Keep 30 days
logger = TradingLogger(retention="3 months")  # Keep 3 months
logger = TradingLogger(retention="1 year")  # Keep 1 year
```

### Compression
```python
logger = TradingLogger(compression="zip")  # ZIP format
logger = TradingLogger(compression="gz")  # GZIP format
logger = TradingLogger(compression="bz2")  # BZIP2 format
```

## Best Practices

### 1. Initialize Once
```python
# At application startup
from utils.logger import TradingLogger

logger = TradingLogger()
```

### 2. Use Appropriate Log Levels
```python
# DEBUG: Detailed flow information
logger.log_data_update("FDAX", datetime.now(), "1min_bar")

# INFO: Normal operations
logger.log_trade_signal(...)

# ERROR: Recoverable errors
logger.log_error_with_context(exception, context)

# CRITICAL: System failures
logger.log_error_with_context(exception, context, critical=True)
```

### 3. Add Context to Errors
```python
try:
    order = place_order(symbol, quantity)
except Exception as e:
    logger.log_error_with_context(
        e,
        context={
            'symbol': symbol,
            'quantity': quantity,
            'capital': current_capital,
            'positions': len(open_positions)
        }
    )
```

### 4. Log Performance Regularly
```python
# End of day
logger.log_daily_summary(...)

# After optimization
logger.log_optimization_result(...)

# During trading
logger.log_performance_metrics({
    'current_capital': capital,
    'unrealized_pnl': unrealized,
    'num_positions': len(positions)
})
```

### 5. Structure Log Messages
```python
# Good: Structured, searchable
logger.log_trade_signal(symbol="FDAX", signal_type="LONG", ...)

# Bad: Unstructured string
logger.info("Got a long signal for FDAX")
```

## Monitoring and Analysis

### View Live Logs
```bash
# All logs
tail -f logs/app_2025-11-17.log

# Trades only
tail -f logs/trades_2025-11-17.log

# Errors only
tail -f logs/errors_2025-11-17.log

# Performance only
tail -f logs/performance_2025-11-17.log
```

### Search Logs
```bash
# Find all LONG signals
grep "LONG" logs/trades_*.log

# Find errors for specific symbol
grep "FDAX" logs/errors_*.log

# Count trades per day
grep "TRADE CLOSED" logs/trades_2025-11-17.log | wc -l
```

### Log Analysis Scripts
```python
import pandas as pd
from pathlib import Path

def analyze_trade_logs(log_dir="logs"):
    """Extract trading statistics from logs"""
    trades = []

    for log_file in Path(log_dir).glob("trades_*.log"):
        with open(log_file) as f:
            for line in f:
                if "TRADE CLOSED" in line:
                    # Parse trade info
                    # Extract P&L, symbol, duration, etc.
                    trades.append(parsed_trade)

    df = pd.DataFrame(trades)
    return df

# Analyze
df = analyze_trade_logs()
print(f"Total trades: {len(df)}")
print(f"Win rate: {(df['pnl'] > 0).mean():.1%}")
print(f"Total P&L: ${df['pnl'].sum():,.2f}")
```

## Performance Impact

Logging is asynchronous and has minimal performance impact:
- Console output: ~0.1ms per log
- File writing: ~0.05ms per log (buffered)
- Rotation/compression: Background thread

For high-frequency trading (>1000 logs/sec), consider:
```python
# Reduce log level
logger = TradingLogger(level="WARNING")

# Only log to file (disable console)
from loguru import logger
logger.remove()  # Remove console handler
# File handlers remain active
```

## Troubleshooting

**Problem**: Logs not appearing
```python
# Check log level
logger = TradingLogger(level="DEBUG")  # Lower threshold

# Check if binding is correct
logger.bind(TRADE=True).info("Test")  # For trades log
```

**Problem**: Disk space filling up
```python
# Reduce retention
logger = TradingLogger(retention="7 days")

# Increase rotation size
logger = TradingLogger(rotation="500 MB")

# Enable compression
logger = TradingLogger(compression="zip")
```

**Problem**: Slow performance
```python
# Use WARNING or ERROR level
logger = TradingLogger(level="WARNING")

# Disable backtrace for non-errors
# (backtrace is only on ERROR/CRITICAL by default)
```

## Example Output

### Console Output (Colored)
```
2025-11-17 14:32:15 | INFO     | trading_bot:execute_signal:245 | SIGNAL | FDAX | LONG | Price: 18500.00 | Confidence: 75.0% | Strategy: MACD_Triple | Reason: MACD bullish crossover
2025-11-17 14:32:15 | INFO     | trading_bot:place_order:312 | ORDER PLACED | ID: ORD_001 | FDAX | BUY | Qty: 1.0 | Type: MARKET | SL: 18400.00 | TP: 18650.00
2025-11-17 14:32:16 | INFO     | trading_bot:on_fill:356 | ORDER FILLED | ID: ORD_001 | FDAX | BUY | Qty: 1.0 | Fill: 18502.50 | Commission: 2.50
```

### Trade Log
```
2025-11-17 14:32:15.123 | INFO     | trading_bot:log_trade_signal:45 | SIGNAL | FDAX | LONG | Price: 18500.00 | Confidence: 75.0% | Strategy: MACD_Triple
2025-11-17 14:32:15.234 | INFO     | trading_bot:log_order_placement:67 | ORDER PLACED | ID: ORD_001 | FDAX | BUY | Qty: 1.0
2025-11-17 14:32:16.345 | INFO     | trading_bot:log_order_fill:89 | ORDER FILLED | ID: ORD_001 | FDAX | BUY | Fill: 18502.50
2025-11-17 16:47:22.567 | INFO     | trading_bot:log_trade_closed:112 | 🟢 TRADE CLOSED | FDAX | LONG | Entry: 18502.50 | Exit: 18645.00 | P&L: +142.50 (+0.77%)
```

## License

Part of DAX Trading System v2.0
