# Testing Guide - Trading Bot

## Overview

The trading bot has **3,560 tests** across 65 test modules with **100% pass rate**. Tests are organized by module and use `pytest` as the test runner.

---

## Test Statistics

| Category | Test Count | Coverage |
|----------|------------|----------|
| **Total Tests** | 3,560 | 100% pass rate |
| **New (Jan 19-20)** | 162 | test_alpha_decay (60), test_multi_timeframe (49), test_reddit_strategy (53) |
| **Indicators** | ~500 | Opening Range, Market Structure, Core indicators |
| **Strategies** | ~400 | REDDIT, UnifiedScorer |
| **Portfolio Logic** | ~800 | Entry/exit rules, position management |
| **Analytics** | ~300 | Alpha decay, trade analytics |
| **Utilities** | ~200 | File I/O, symbol utils, retry logic |
| **Integration** | ~1,360 | End-to-end workflows |

---

## Running Tests

### All Tests

```bash
# Run all tests (takes ~2-5 minutes)
pytest

# With coverage report
pytest --cov=src --cov-report=html

# Parallel execution (faster)
pytest -n auto
```

### Specific Test Modules

```bash
# Test specific file
pytest tests/test_reddit_strategy.py

# Test specific module area
pytest tests/test_alpha_decay.py tests/test_multi_timeframe.py

# Test by pattern
pytest tests/test_*_strategy.py
```

### By Test Name

```bash
# Run tests matching pattern
pytest -k "test_orb"

# Run specific test function
pytest tests/test_reddit_strategy.py::test_orb_breakout_long
```

### Verbose Output

```bash
# Show each test name
pytest -v

# Show print statements
pytest -s

# Both
pytest -vs
```

### Failed Tests Only

```bash
# Run only failed tests from last run
pytest --lf

# Run failed first, then others
pytest --ff
```

---

## Test Organization

### Directory Structure

```
tests/
├── test_reddit_strategy.py         # REDDIT portfolio (53 tests)
├── test_opening_range.py            # ORB indicator (11 tests)
├── test_market_structure.py         # Market structure (15 tests)
├── test_alpha_decay.py              # Alpha decay (60 tests)
├── test_multi_timeframe.py          # Multi-TF (49 tests)
├── test_signal_aware_trailing.py    # Trailing stops (21 tests)
├── test_unified_scorer.py           # Signal scorer
├── test_portfolio_manager.py        # Position management
├── test_hybrid_fetcher.py           # Data fetching
├── test_market_data_store.py        # SQLite cache
├── test_symbol_utils.py             # Symbol classification
├── test_file_io.py                  # File locking
└── ... (60+ more test files)
```

### Naming Convention

| Pattern | Purpose | Example |
|---------|---------|---------|
| `test_*.py` | Test module | `test_reddit_strategy.py` |
| `test_*_ok()` | Positive test | `test_orb_breakout_long_ok()` |
| `test_*_fail()` | Negative test | `test_orb_no_breakout_fail()` |
| `test_*_edge()` | Edge case | `test_orb_exactly_at_range_edge()` |
| `test_*_integration()` | Integration test | `test_reddit_full_signal_generation()` |

---

## Test Categories

### Unit Tests (Fast)

**Purpose**: Test individual functions in isolation

**Example** (test_opening_range.py):
```python
def test_orb_calculate_range():
    """Test ORB range calculation"""
    df = pd.DataFrame({
        'high': [100, 102, 101],
        'low': [98, 99, 97],
        'close': [99, 101, 100]
    })

    orb = OpeningRangeBreakout()
    result = orb.calculate_range(df)

    assert result.range_high == 102
    assert result.range_low == 97
```

**Characteristics**:
- No external dependencies
- Deterministic results
- Fast (<100ms)

### Integration Tests (Medium)

**Purpose**: Test component interaction

**Example** (test_reddit_strategy.py):
```python
def test_reddit_full_signal_generation():
    """Test complete signal generation flow"""
    strategy = RedditStrategy()

    # Create realistic OHLCV data
    df = generate_orb_breakout_data()

    # Generate signal
    result = strategy.evaluate('AAPL', df, datetime.now(), is_crypto=False)

    # Verify complete signal dict
    assert result['direction'] == 'long'
    assert result['score'] > 30
    assert result['entry_price'] > 0
    assert result['stop_price'] < result['entry_price']
    assert result['target_price'] > result['entry_price']
```

**Characteristics**:
- Tests multiple components
- May use fixtures
- Moderate speed (100ms-1s)

### End-to-End Tests (Slow)

**Purpose**: Test complete workflows

**Example** (test_paper_trader_v3_e2e.py):
```python
def test_full_scan_cycle():
    """Test complete scan → signal → entry → exit cycle"""
    trader = PaperTraderV3()

    # Run scan cycle
    trader.run_cycle()

    # Verify signals generated
    signals = trader.load_signals()
    assert len(signals) > 0

    # Simulate entry
    # ... (complex setup)

    # Verify state updated
    state = trader.load_state()
    assert len(state['reddit']['positions']) > 0
```

**Characteristics**:
- Tests entire system
- May write to disk
- Slow (1-10s)

---

## Test Fixtures

### Common Fixtures (conftest.py)

```python
import pytest
import pandas as pd
from datetime import datetime, timedelta

@pytest.fixture
def sample_ohlcv():
    """Generate sample OHLCV data"""
    dates = pd.date_range(start='2024-01-01', periods=100, freq='5min')
    return pd.DataFrame({
        'open': np.random.randn(100).cumsum() + 100,
        'high': np.random.randn(100).cumsum() + 102,
        'low': np.random.randn(100).cumsum() + 98,
        'close': np.random.randn(100).cumsum() + 100,
        'volume': np.random.randint(1000, 10000, 100)
    }, index=dates)

@pytest.fixture
def orb_breakout_data():
    """OHLCV data with ORB breakout pattern"""
    # ... realistic breakout data
    return df

@pytest.fixture
def mock_config():
    """Mock configuration object"""
    config = MagicMock()
    config.positions.max_total = 5
    config.entry.min_score = 30
    return config
```

### Using Fixtures

```python
def test_with_fixtures(sample_ohlcv, mock_config):
    """Test using fixtures"""
    strategy = RedditStrategy(config=mock_config)
    result = strategy.evaluate('AAPL', sample_ohlcv, datetime.now(), False)
    assert result is not None
```

---

## Mocking Strategies

### Mock External Data Sources

```python
from unittest.mock import Mock, patch

@patch('src.market_data.hybrid_fetcher.HybridFetcher.fetch_data')
def test_with_mock_data(mock_fetch):
    """Test with mocked data fetcher"""
    # Setup mock
    mock_fetch.return_value = sample_ohlcv

    # Run test
    strategy = RedditStrategy()
    result = strategy.evaluate('AAPL', ...)

    # Verify mock called
    mock_fetch.assert_called_once_with('AAPL', '5m', 100)
```

### Mock File I/O

```python
@patch('src.utils.file_io.safe_read_json')
@patch('src.utils.file_io.safe_write_json')
def test_with_mock_io(mock_write, mock_read):
    """Test with mocked file operations"""
    mock_read.return_value = {'capital': 10000, 'positions': []}

    trader = PaperTraderV3()
    trader.run_cycle()

    mock_write.assert_called()
```

---

## Coverage Requirements

### Minimum Coverage by Module

| Module | Target Coverage | Current |
|--------|----------------|---------|
| **Core Trading** | 95% | ~98% |
| **Indicators** | 90% | ~95% |
| **Strategies** | 95% | 100% (Jan 20) |
| **Analytics** | 85% | 100% (Jan 20) |
| **Utilities** | 90% | ~92% |
| **CLI Tools** | 70% | ~75% |

### Measuring Coverage

```bash
# Generate coverage report
pytest --cov=src --cov-report=html

# Open in browser
open htmlcov/index.html

# Terminal report
pytest --cov=src --cov-report=term-missing
```

### Coverage Report Interpretation

```
Name                                Stmts   Miss  Cover   Missing
---------------------------------------------------------------
src/strategies/reddit_strategy.py    200      0   100%
src/indicators/opening_range.py      150      5    97%   45-49
src/utils/file_io.py                  80      2    98%   67, 89
```

**Missing lines**: Functions/branches not covered by tests

---

## Adding New Tests

### 1. Create Test File

```bash
# Create test file
touch tests/test_my_new_feature.py
```

### 2. Write Test Template

```python
"""
Tests for my new feature
"""
import pytest
import pandas as pd
from src.my_module import MyNewFeature

class TestMyNewFeature:
    """Test suite for MyNewFeature"""

    def test_basic_functionality(self):
        """Test basic feature works"""
        feature = MyNewFeature()
        result = feature.process(sample_data)
        assert result is not None

    def test_edge_case(self):
        """Test edge case handling"""
        feature = MyNewFeature()
        result = feature.process(empty_data)
        assert result == expected_default

    @pytest.mark.parametrize("input,expected", [
        (1, 2),
        (5, 10),
        (10, 20),
    ])
    def test_parametrized(self, input, expected):
        """Test with multiple inputs"""
        feature = MyNewFeature()
        assert feature.double(input) == expected
```

### 3. Follow Naming Patterns

- Test file: `test_<module_name>.py`
- Test class: `Test<ClassName>`
- Test function: `test_<what_it_tests>()`

### 4. Run New Tests

```bash
# Run only your new tests
pytest tests/test_my_new_feature.py -v

# With coverage
pytest tests/test_my_new_feature.py --cov=src.my_module
```

---

## Test-Driven Development (TDD)

### TDD Cycle

1. **Write failing test** - Define expected behavior
2. **Write minimal code** - Make test pass
3. **Refactor** - Improve code without breaking test
4. **Repeat**

### Example TDD Workflow

```python
# 1. Write failing test
def test_new_indicator_calculation():
    """Test new indicator returns correct value"""
    indicator = NewIndicator()
    result = indicator.calculate([1, 2, 3, 4, 5])
    assert result == 3.0  # Fails - not implemented

# 2. Write minimal code
class NewIndicator:
    def calculate(self, data):
        return sum(data) / len(data)  # Passes

# 3. Refactor (add edge cases)
def test_new_indicator_empty_data():
    indicator = NewIndicator()
    result = indicator.calculate([])
    assert result == 0.0  # Fails

# 4. Improve code
class NewIndicator:
    def calculate(self, data):
        if not data:
            return 0.0
        return sum(data) / len(data)  # Passes
```

---

## Continuous Integration (CI)

### Pre-Commit Checks

```bash
# Before committing, always run:
pytest

# Or use pre-commit hook
# .git/hooks/pre-commit:
#!/bin/bash
pytest
if [ $? -ne 0 ]; then
    echo "Tests failed. Commit aborted."
    exit 1
fi
```

### GitHub Actions (if using)

```yaml
# .github/workflows/test.yml
name: Tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - uses: actions/setup-python@v2
        with:
          python-version: '3.10'
      - run: pip install -r requirements.txt
      - run: pytest --cov=src
```

---

## Debugging Failed Tests

### Verbose Output

```bash
# Show full output
pytest -vvs tests/test_reddit_strategy.py::test_orb_breakout

# Show locals on failure
pytest --showlocals

# Drop into debugger on failure
pytest --pdb
```

### Using pytest.set_trace()

```python
def test_complex_logic():
    """Test with breakpoint"""
    data = generate_data()

    import pdb; pdb.set_trace()  # Breakpoint

    result = process(data)
    assert result == expected
```

### Logging in Tests

```python
import logging

def test_with_logging(caplog):
    """Test that captures logs"""
    with caplog.at_level(logging.DEBUG):
        result = function_that_logs()

    assert "Expected log message" in caplog.text
```

---

## Test Performance

### Slow Test Identification

```bash
# Show 10 slowest tests
pytest --durations=10

# Identify tests > 1s
pytest --durations=0 | grep "s call"
```

### Speeding Up Tests

1. **Use fixtures** - Avoid repeated setup
2. **Mock external calls** - Don't fetch real data
3. **Parallel execution** - `pytest -n auto`
4. **Skip slow tests** - Mark with `@pytest.mark.slow`

```python
@pytest.mark.slow
def test_full_backtest():
    """Slow test - skip by default"""
    # 30-second backtest
    pass

# Run only fast tests
pytest -m "not slow"

# Run all tests including slow
pytest -m "slow or not slow"
```

---

## Common Test Patterns

### Testing Exceptions

```python
def test_invalid_input_raises():
    """Test that invalid input raises ValueError"""
    with pytest.raises(ValueError, match="Invalid symbol"):
        strategy.evaluate('INVALID', ...)
```

### Testing Warnings

```python
def test_deprecation_warning():
    """Test that deprecated function warns"""
    with pytest.warns(DeprecationWarning):
        old_function()
```

### Parametrized Tests

```python
@pytest.mark.parametrize("symbol,expected", [
    ("AAPL", "US"),
    ("BTC-USD", "CRYPTO"),
    ("BA.L", "UK"),
])
def test_symbol_classification(symbol, expected):
    """Test symbol classification for multiple symbols"""
    assert classify_symbol(symbol) == expected
```

### Snapshot Testing

```python
def test_signal_output(snapshot):
    """Test signal output matches snapshot"""
    signal = generate_signal('AAPL')
    snapshot.assert_match(signal)
```

---

## Best Practices

### DO:
✅ **Run tests before committing** - Always `pytest` before `git commit`
✅ **Write tests for bugs** - Reproduce bug in test, then fix
✅ **Test edge cases** - Empty data, None values, extreme inputs
✅ **Use descriptive names** - `test_orb_breakout_long_ok()` vs `test1()`
✅ **Keep tests independent** - No shared state between tests
✅ **Mock external dependencies** - Don't rely on internet, IBKR, etc.

### DON'T:
❌ **Don't skip failing tests** - Fix them or remove them
❌ **Don't test implementation** - Test behavior, not internals
❌ **Don't write flaky tests** - Tests should be deterministic
❌ **Don't commit without tests** - New code = new tests
❌ **Don't ignore warnings** - Warnings become errors eventually

---

## Recent Test Additions (Jan 19-20, 2026)

### test_alpha_decay.py (60 tests)
- Sharpe ratio calculation
- Win rate degradation detection
- Profit factor comparison
- 30d vs 6m analysis
- Edge cases (0 trades, 1 trade, all wins, all losses)

### test_multi_timeframe.py (49 tests)
- Trend detection (SMA-based)
- MTF confirmation logic
- Multiplier calculation
- Edge cases (missing higher TF data)
- Fallback behavior

### test_reddit_strategy.py (53 tests)
- ORB breakout detection
- SMA10+MACD crossover
- Market structure classification
- Signal priority (ORB > SMA+MACD > Structure)
- Score calculation
- R:R ratio validation

---

## Related Documentation

- `docs/PYTHON_GUIDELINES.md` - Code style conventions
- `docs/ERROR_HANDLING.md` - Exception patterns
- `docs/STATE_MANAGEMENT.md` - File I/O testing
- `CONTRIBUTING.md` - Pull request requirements
