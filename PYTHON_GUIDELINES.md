# Python Code Quality Guidelines

This document provides guidelines for maintaining high-quality Python code in this project. These rules MUST be followed by all AI coding agents and contributors.

## Core Principles

All code MUST be fully optimized, which includes:

- Maximizing algorithmic big-O efficiency for memory and runtime
- Using parallelization and vectorization where appropriate
- Following proper style conventions (maximizing code reuse via DRY)
- No extra code beyond what is absolutely necessary (no technical debt)

## Preferred Tools

| Purpose | Tool | Notes |
|---------|------|-------|
| Package Management | `uv` | Create `.venv` if not present |
| Jupyter Notebooks | `ipykernel`, `ipywidgets` | Install in `.venv`, not in requirements |
| Progress Tracking | `tqdm` | Use contextually sensitive descriptions |
| JSON Processing | `orjson` | For loading/dumping JSON |
| Error Logging | `logger.error` | Use for errors in library code (see Output Rules below) |
| Data Frames | `pandas` | Standard for this project (consider `polars` for new high-performance modules) |
| Testing | `pytest` | Primary testing framework |
| Formatting/Linting | `ruff` | Replaces Black, isort, flake8 |
| Type Checking | `mypy` | Static type checking |

### Output Rules (print vs logger)

**Use `print()` for:**
- CLI tools showing user-facing output (status, results, progress)
- Interactive scripts and REPL environments
- Main entry point feedback (`if __name__ == "__main__"`)

**Use `logger.error/warning/info()` for:**
- Errors and exceptions in library code (`src/`)
- Debugging information that should be configurable
- Background services and daemons
- Any code that might be imported as a module

```python
# Good - CLI tool output
def main():
    print("Scanning market...")
    results = scan()
    print(f"Found {len(results)} signals")

# Good - library error handling
def process_symbol(symbol: str) -> dict:
    try:
        return fetch_data(symbol)
    except Exception as e:
        logger.error(f"Failed to process {symbol}: {e}")
        raise
```

### Data Science Rules

- Use `pandas` for data frame manipulation (project standard)
- Consider `polars` for new high-performance modules where speed is critical
- **NEVER** print dataframe row count or schema when printing the dataframe (redundant)
- In Jupyter Notebooks, DataFrame objects within conditional blocks must be explicitly `print()`

### Database Design Rules

- Do not denormalize unless explicitly prompted
- Always use appropriate datatypes (`DATETIME/TIMESTAMP` for datetime fields)
- Use `ARRAY` datatypes for nested fields, **NEVER** save as `TEXT/STRING`

## Code Style and Formatting

### Requirements

- **MUST** use meaningful, descriptive variable and function names
- **MUST** follow PEP 8 style guidelines
- **MUST** use 4 spaces for indentation (never tabs)
- **NEVER** use emoji or unicode that emulates emoji (e.g., checkmarks)
- Limit line length to 88 characters (ruff formatter standard)

### Naming Conventions

| Type | Convention | Example |
|------|------------|---------|
| Functions/Variables | snake_case | `calculate_total`, `user_name` |
| Classes | PascalCase | `TradeManager`, `SignalScorer` |
| Constants | UPPER_CASE | `MAX_POSITION_SIZE`, `API_KEY` |

## Documentation

### Docstring Requirements

- **MUST** include docstrings for all public functions, classes, and methods
- **MUST** document function parameters, return values, and exceptions raised
- Keep comments up-to-date with code changes
- Include examples in docstrings for complex functions

### Docstring Template

```python
def calculate_total(items: list[dict], tax_rate: float = 0.0) -> float:
    """Calculate the total cost of items including tax.

    Args:
        items: List of item dictionaries with 'price' keys
        tax_rate: Tax rate as decimal (e.g., 0.08 for 8%)

    Returns:
        Total cost including tax

    Raises:
        ValueError: If items is empty or tax_rate is negative
    """
```

## Type Hints

- **MUST** use type hints for all function signatures (parameters and return values)
- **NEVER** use `Any` type unless absolutely necessary
- **MUST** run mypy and resolve all type errors
- Use `Optional[T]` or `T | None` for nullable types

### Examples

```python
# Good
def process_signal(symbol: str, score: float) -> dict[str, float]:
    ...

def get_price(symbol: str) -> float | None:
    ...

# Bad - missing type hints
def process_signal(symbol, score):
    ...
```

## Error Handling

- **NEVER** silently swallow exceptions without logging
- **MUST** never use bare `except:` clauses
- **MUST** catch specific exceptions rather than broad exception types
- **MUST** use context managers (`with` statements) for resource cleanup
- Provide meaningful error messages

### Examples

```python
# Good
try:
    result = fetch_market_data(symbol)
except ConnectionError as e:
    logger.error(f"Failed to fetch data for {symbol}: {e}")
    raise

# Bad - bare except
try:
    result = fetch_market_data(symbol)
except:
    pass
```

## Function Design

- **MUST** keep functions focused on a single responsibility
- **NEVER** use mutable objects (lists, dicts) as default argument values
- Limit function parameters to 5 or fewer
- Return early to reduce nesting

### Examples

```python
# Good - immutable default
def process_trades(trades: list[dict] | None = None) -> list[dict]:
    if trades is None:
        trades = []
    ...

# Bad - mutable default
def process_trades(trades: list[dict] = []) -> list[dict]:
    ...
```

## Class Design

- **MUST** keep classes focused on a single responsibility
- **MUST** keep `__init__` simple; avoid complex logic
- Use dataclasses for simple data containers
- Prefer composition over inheritance
- Avoid creating additional class functions if they are not necessary
- Use `@property` for computed attributes

### Example

```python
from dataclasses import dataclass

@dataclass
class TradeSignal:
    """Simple data container for trade signals."""
    symbol: str
    direction: str
    score: float
    entry_price: float
    stop_loss: float
    target: float

    @property
    def risk_reward(self) -> float:
        """Calculate risk/reward ratio."""
        risk = abs(self.entry_price - self.stop_loss)
        reward = abs(self.target - self.entry_price)
        return reward / risk if risk > 0 else 0.0
```

## Testing

- **MUST** write unit tests for all new functions and classes
- **MUST** mock external dependencies (APIs, databases, file systems)
- **MUST** use pytest as the testing framework
- **NEVER** run tests you generate without first saving them as discrete files
- **NEVER** delete files created as part of testing
- Ensure test output folders are in `.gitignore`
- Follow the Arrange-Act-Assert pattern
- Do not commit commented-out tests

### Example

```python
import pytest
from unittest.mock import Mock, patch

def test_calculate_position_size():
    # Arrange
    portfolio_value = 100000
    risk_per_trade = 0.02

    # Act
    result = calculate_position_size(portfolio_value, risk_per_trade)

    # Assert
    assert result == 2000
```

## Imports and Dependencies

- **MUST** avoid wildcard imports (`from module import *`)
- **MUST** document dependencies in `pyproject.toml`
- Use `uv` for fast package management and dependency resolution
- Use `isort` or `ruff` to automate import formatting

### Import Order

1. Standard library imports
2. Third-party imports
3. Local imports

```python
# Standard library
import json
from datetime import datetime
from pathlib import Path

# Third-party
import polars as pl
from tqdm import tqdm

# Local
from src.signals.unified_scorer import UnifiedSignalScorer
from src.risk.monitor import RiskMonitor
```

## Python Best Practices

- **NEVER** use mutable default arguments
- **MUST** use context managers (`with` statement) for file/resource management
- **MUST** use `is` for comparing with `None`, `True`, `False`
- **MUST** use f-strings for string formatting
- Use list comprehensions and generator expressions
- Use `enumerate()` instead of manual counter variables

### Examples

```python
# Good
if result is None:
    ...

message = f"Processing {symbol} at {price:.2f}"

# Using enumerate
for i, item in enumerate(items):
    ...

# List comprehension
valid_signals = [s for s in signals if s.score >= 25]

# Bad
if result == None:
    ...

message = "Processing {} at {:.2f}".format(symbol, price)
```

## Security

- **NEVER** store secrets, API keys, or passwords in code - only in `.env`
- Ensure `.env` is declared in `.gitignore`
- **NEVER** print or log URLs containing API keys
- **MUST** use environment variables for sensitive configuration
- **NEVER** log sensitive information (passwords, tokens, PII)

### Example

```python
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("ANTHROPIC_API_KEY")
if not API_KEY:
    raise ValueError("ANTHROPIC_API_KEY environment variable not set")
```

## Version Control

- **MUST** write clear, descriptive commit messages
- **NEVER** commit commented-out code; delete it
- **NEVER** commit debug print statements or breakpoints
- **NEVER** commit credentials or sensitive data

## Pre-Commit Checklist

Before committing code, verify:

- [ ] All tests pass (`pytest tests/ -v`)
- [ ] Type checking passes (`mypy src/`)
- [ ] Code formatter and linter pass (`ruff check . && ruff format .`)
- [ ] All functions have docstrings and type hints
- [ ] No commented-out code or debug statements
- [ ] No hardcoded credentials
- [ ] Coverage maintained above 80%

## Running Quality Checks

```bash
# Run all tests
pytest tests/ -v

# Run tests with coverage
pytest tests/ -v --cov=src --cov-report=html

# Type checking
mypy src/

# Linting and formatting
ruff check .
ruff format .

# All checks at once
ruff check . && ruff format . && mypy src/ && pytest tests/ -v
```

## Project-Specific Notes

This trading bot project has additional considerations:

1. **Risk Management Logic**: Document thoroughly - these rules protect capital
2. **MCP Tool Responses**: Keep compact for token efficiency
3. **Trading Rules**: Never modify without approval (see CLAUDE.md)
4. **Memory System**: Always call `save_decision_to_memory()` after trades

---

## Polars Migration Guide

As of v2.55.0, this project is migrating from Pandas to Polars for performance. Follow these patterns:

### Converting from yfinance/Pandas

```python
import polars as pl
import yfinance as yf

# Fetch data (returns Pandas DataFrame)
pdf = yf.Ticker(symbol).history(period="30d", interval="5m")

# CRITICAL: Preserve timestamps when converting to Polars
df = pl.DataFrame({
    'timestamp': pdf.index.to_pydatetime(),  # Preserve datetime objects
    'open': pdf['Open'].values,
    'high': pdf['High'].values,
    'low': pdf['Low'].values,
    'close': pdf['Close'].values,
    'volume': pdf['Volume'].values,
})
```

### Type Conversion Gotchas

Polars is strict about types. Always convert explicitly:

```python
# BAD: May fail with mixed Int64/Float64
equity_curve = [100000, 100500.0, 101000]

# GOOD: Explicit conversion
equity_floats = [float(x) for x in equity_curve]
df = pl.DataFrame({'equity': equity_floats})
```

### Efficient Vectorized Operations

```python
# Use lazy evaluation for complex queries
result = (
    df.lazy()
    .filter(pl.col('score') > 25)
    .with_columns([
        (pl.col('close') / pl.col('open') - 1).alias('return'),
        pl.col('volume').rolling_mean(20).alias('avg_volume'),
    ])
    .collect()
)

# RSI calculation - vectorized
delta = df['close'].diff()
gain = pl.when(delta > 0).then(delta).otherwise(0)
loss = pl.when(delta < 0).then(-delta).otherwise(0)
```

---

## Backtesting Patterns (Validated - Updated 2026-01-03)

### Optimal Settings Discovered

From 60-day backtests with 0.12% transaction costs:

```yaml
# OPTIMIZED parameters (2026-01-03)
score_threshold: 35              # OPTIMIZED: improves PF by 0.1-0.3
trail_stop_activation: 0.0025    # OPTIMIZED: 0.25% (was 0.5%)
interval: "5m"                   # Best balance of trades/quality
position_size_pct: 0.15          # 15% per position (conservative)
trail_lock_pct: 0.50             # Lock 50% of gains
adaptive_sizing: true            # 1.5x at 40+, 2x at 60+
max_bars_held: 20                # ~100 min max hold on 5m
use_mtf_filter: false            # MTF hurts alpha in current market
```

### Combined Optimization Results (60-day, 5 symbols)

| Symbol | Trades | Win Rate | Profit Factor | Alpha |
|--------|--------|----------|---------------|-------|
| RGTI | 410 | 76.6% | 1.69 | +63.58% |
| QUBT | 433 | 75.1% | 1.70 | +63.22% |
| IONQ | 406 | 74.6% | 1.76 | +53.72% |
| RIOT | 428 | 74.8% | 1.59 | +43.87% |
| BITF | 419 | 74.2% | 1.61 | +41.70% |

**Average: WR 75%, PF 1.67, Alpha +53%, ~2100 trades**

### Adaptive Position Sizing

```python
def calculate_position_size(self, score: float) -> float:
    """Adaptive sizing based on signal strength."""
    if not self.adaptive_sizing:
        return self.position_size_pct

    # Validated multipliers
    if abs(score) >= 60:
        return self.position_size_pct * 2.0
    elif abs(score) >= 40:
        return self.position_size_pct * 1.5
    return self.position_size_pct
```

### Multi-Timeframe Filter

Using 1h trend to filter 5m signals improves:
- Win rate: +4.9%
- Profit factor: +13%

```python
def signal_aligns_with_htf(self, direction: str, timestamp) -> bool:
    """Check if signal aligns with higher timeframe trend."""
    htf_trend = self.get_htf_trend(timestamp)

    if direction == "LONG" and htf_trend == "BULLISH":
        return True
    elif direction == "SHORT" and htf_trend == "BEARISH":
        return True

    return False  # Filter counter-trend trades
```

---

## Asset Class Performance (WITH REALISTIC COSTS - Updated 2026-01-03)

**CRITICAL: Previous results were inflated due to missing transaction costs!**

With 0.12% round-trip costs (spread + slippage + commission), only 5 symbols are recommended:

| Symbol | Alpha | Win Rate | Profit Factor | Category | Notes |
|--------|-------|----------|---------------|----------|-------|
| IONQ | +9.36% | 65.1% | 1.42 | Quantum | Best consistency |
| RGTI | +12.13% | 63.5% | 1.36 | Quantum | Strong alpha |
| QUBT | +13.20% | 60.8% | 1.19 | Quantum | Highest alpha |
| BITF | +11.75% | 62.3% | 1.45 | BTC Miner | NEW! Best miner |
| RIOT | +1.43% | 59.6% | 1.21 | BTC Miner | Marginal |

**MARGINAL (use with caution):**

| Symbol | Alpha | Win Rate | PF | Issue |
|--------|-------|----------|------|-------|
| ARQQ | +11.78% | 61.2% | 1.08 | PF barely > 1 |
| CLSK | -1.28% | 66.5% | 1.47 | Negative alpha! |

**REMOVED (unprofitable after costs):**

| Symbol | PF | Why Removed |
|--------|-----|-------------|
| MARA | 0.98 | Now unprofitable (was 1.05) |
| All crypto | <1.0 | Costs compound with high trade frequency |
| All ETFs | <1.0 | Low volatility, spreads eat edge |
| NVDA, AMD, TSLA, PLTR | <1.0 | Insufficient edge over costs |
| MSTR, COIN, SMCI | <1.0 | Positive alpha but net losing |

**Key Lesson:** Only trade symbols with:
- Profit Factor > 1.15 (covers costs + buffer)
- Positive alpha (beats buy-and-hold)
- High volatility (>2% daily moves)

---

## pytest-asyncio Configuration

Required for async tests in this project:

```toml
# pyproject.toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

Example async test:

```python
import pytest

@pytest.mark.asyncio
async def test_mcp_tool_execution():
    """Test MCP server tool execution."""
    server = TradingMCPServer()
    result = await server.get_live_signal(symbol="SPY")
    assert 'score' in result
```

---

## CLI Tool Pattern

All CLI tools should follow this structure:

```python
#!/usr/bin/env python3
"""
Tool Description
================
Brief description.

Usage:
    python tool.py                # Default action
    python tool.py SYMBOL         # With argument
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

def main():
    parser = argparse.ArgumentParser(description="Description")
    parser.add_argument('symbols', nargs='*')
    parser.add_argument('--all', '-a', action='store_true')

    args = parser.parse_args()

    try:
        result = process(args)
        print_results(result)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(0)

if __name__ == "__main__":
    main()
```

---

## Common Pitfalls to Avoid

1. **DataFrame Index Mismatch**: Always reset index or use integer indexing after fetching from yfinance
2. **Mixed Types in Polars**: Convert all values explicitly before creating DataFrames
3. **Missing pytest-asyncio**: Add `asyncio_mode = "auto"` to pyproject.toml
4. **Caching Mutable Data**: Return `.clone()` not the original when caching DataFrames
5. **Silent API Failures**: Always check for empty responses from market data APIs
6. **Wrong Method Names**: Use `get_intraday_data()` not `fetch()` on LiveMarketFetcher

---

*Last updated: 2026-01-03*
*Based on 62+ symbols backtested across 6+ asset classes*

---

**Remember:** Prioritize clarity and maintainability over cleverness.
