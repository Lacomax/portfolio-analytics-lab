# src/core - Pure Trading Logic

**Single Source of Truth** for trading types and logic shared between production and backtests.

## Design Principles

1. **Pure Functions**: No I/O, no network, no filesystem, no logging
2. **Immutable Config**: `TradingConfig` is frozen after construction
3. **Shared Types**: One `Position`, `Trade`, `PortfolioSnapshot` for all code paths
4. **Dependency Injection**: All state passed via parameters, config via `TradingConfig`

## Module Overview

| Module | Purpose |
|--------|---------|
| `types.py` | Core dataclasses: Position, Trade, PortfolioSnapshot, ExitDecision |
| `trading_config.py` | Frozen TradingConfig with factory methods |
| `entry_filters.py` | Entry decision logic per portfolio (CON/HYBRID/SMART/CARVER/MAX) |
| `exit_engine.py` | Exit logic: stops, trailing, breakeven, targets, time exits |
| `position_sizer.py` | Standard, SMART A5, and CARVER ATR+Kelly sizing |
| `kelly.py` | Half-Kelly fraction calculation |
| `commission.py` | Commission + spread + non-linear slippage model |
| `symbol_classifier.py` | Asset type classification (crypto, leveraged, regional) — deprecated |
| `symbol_registry.py` | Centralized symbol metadata (424 symbols, ~784 LOC) |
| `futures_registry.py` | Contract specs (45 futures + 39 forex + 10 CFDs) — deprecated |
| `futures_roll.py` | Auto-roll logic (5 expiry rules) |
| `executor.py` | BaseExecutor protocol + ExecutorResult |

## Key Types

```python
from src.core import Position, Trade, PortfolioSnapshot, TradingConfig

# Position - open position with all tracking fields
pos = Position(
    symbol="AAPL",
    direction="long",
    entry_price=150.0,
    shares=10,
    stop_loss=145.0,
    target=165.0,
)

# Trade - closed trade record
trade = Trade(
    symbol="AAPL",
    direction="long",
    entry_price=150.0,
    exit_price=160.0,
    shares=10,
    pnl=100.0,
    pnl_pct=6.67,
    exit_reason="TARGET",
)

# PortfolioSnapshot - lightweight state for pure functions
snapshot = PortfolioSnapshot(
    name="CONSERVATIVE",
    equity=10500.0,
    cash=5000.0,
    num_positions=3,
)
```

## Usage Examples

### Entry Filters

```python
from src.core import can_enter_conservative, TradingConfig, PortfolioSnapshot

config = TradingConfig.from_config_yaml()
snapshot = PortfolioSnapshot(name="CON", equity=10000, cash=8000, num_positions=1)
signal = {"symbol": "AAPL", "score": 55, "entry_quality": "GOOD", "risk_reward": 2.0}

decision = can_enter_conservative(signal, snapshot, config)
if decision.can_enter:
    print(f"Enter {decision.direction}")
else:
    print(f"Skip: {decision.reason}")
```

### Exit Engine

```python
from src.core import evaluate_exit, Position, TradingConfig
from datetime import datetime

config = TradingConfig.from_config_yaml()
position = Position(symbol="AAPL", direction="long", entry_price=150, shares=10,
                    stop_loss=145, target=165, atr=2.5, entry_time=datetime.now())

exit_decision = evaluate_exit(position, current_price=162.0, config=config,
                              now=datetime.now(), portfolio_name="smart")
if exit_decision.should_exit:
    print(f"Exit at {exit_decision.exit_price}: {exit_decision.exit_reason}")
```

### Position Sizing

```python
from src.core import calculate_standard_size, calculate_carver_size, TradingConfig

config = TradingConfig.from_config_yaml()

# Standard sizing
shares = calculate_standard_size(equity=10000, entry_price=150, max_position_pct=20)

# CARVER sizing with Kelly
shares = calculate_carver_size(
    equity=10000,
    entry_price=150,
    atr=2.5,
    trades_pnl=[50, -20, 30, -15, 40],  # Recent trade P&L
    config=config,
    transition_multiplier=0.8,  # From regime detection
)
```

### Configuration

```python
from src.core import TradingConfig

# Production: load from config.yaml
config = TradingConfig.from_config_yaml()

# Backtest: override specific parameters
from src.core.trading_config import ExitConfig
config = TradingConfig.from_overrides(
    exit=ExitConfig(atr_trail_stock=1.5, atr_trail_crypto=2.0)
)
```

## Why This Matters

Before `src/core`, production (`paper_trader_v3.py`) and backtests had **divergent implementations**:
- 21 different Position definitions
- 18 different commission calculations
- Inverted ATR multipliers (stock vs crypto) in some backtests

Now there is **one source of truth**. Changes to Position fields, exit logic, or commission models propagate everywhere automatically.

## Rules

1. **Never add I/O here** - No `open()`, no `requests`, no `logging.info()`
2. **Never import production modules** - No `paper_trader_v3`, no `telegram_daemon`
3. **Always use TradingConfig** - Never read `config.yaml` directly in core modules
4. **Types are canonical** - Import Position/Trade from here, never redefine
