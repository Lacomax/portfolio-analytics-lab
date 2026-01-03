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

**Remember:** Prioritize clarity and maintainability over cleverness.
