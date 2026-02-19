# Error Handling - Exception Patterns & Logging

## Overview

The trading bot uses **structured error handling** with custom exceptions, retry policies, and comprehensive logging.

---

## Exception Hierarchy

### Custom IBKR Exceptions (ibkr/exceptions.py)

```python
class IBKRException(Exception):
    """Base exception for IBKR-related errors"""
    pass

class IBKRConnectionError(IBKRException):
    """Connection to IB Gateway failed"""
    # Use when: Socket errors, connection refused
    # Retry: YES (exponential backoff)

class IBKRDataError(IBKRException):
    """Data retrieval failed"""
    # Use when: No data returned, invalid data
    # Retry: YES (up to 3 attempts)

class IBKROrderError(IBKRException):
    """Order placement/modification failed"""
    # Use when: Order rejected, insufficient margin
    # Retry: NO (user intervention needed)

class IBKRAuthError(IBKRException):
    """Authentication failed"""
    # Use when: Invalid client_id, session expired
    # Retry: NO (fix credentials)
```

### Standard Exceptions Used

| Exception | When to Use | Example |
|-----------|-------------|---------|
| `ValueError` | Invalid parameter values | `if score < -100: raise ValueError("Score out of range")` |
| `KeyError` | Missing required dict key | `if 'entry_price' not in signal: raise KeyError(...)` |
| `FileNotFoundError` | State file missing | `if not path.exists(): raise FileNotFoundError(...)` |
| `JSONDecodeError` | Corrupted JSON | `except json.JSONDecodeError: restore_backup()` |
| `TimeoutError` | File lock timeout | `except TimeoutError: log and retry` |

---

## Error Handling Patterns

### Pattern 1: Try-Except with Logging

**When**: Non-critical errors that shouldn't stop execution

```python
try:
    result = fetch_data(symbol)
except Exception as e:
    logger.error(f"Failed to fetch {symbol}: {e}", exc_info=True)
    return None  # Graceful degradation
```

**Key Points**:
- `exc_info=True` logs full traceback
- Return `None` or default value
- Continue execution

---

### Pattern 2: Retry with Exponential Backoff

**When**: Transient errors (network, IBKR socket errors)

```python
from src.utils.retry import retry_with_backoff

@retry_with_backoff(max_retries=4, base_delay=1.0, exponential_base=2.0)
def fetch_from_ibkr(symbol):
    """
    Retries: 1s, 2s, 4s, 8s delays
    Total time: Up to 15 seconds
    """
    return ibkr.get_data(symbol)
```

**Retry Schedule**:
- Attempt 1: Immediate
- Attempt 2: After 1 second
- Attempt 3: After 2 seconds (total: 3s)
- Attempt 4: After 4 seconds (total: 7s)
- Attempt 5: After 8 seconds (total: 15s)

**Success Rate**: 90% of IBKR socket errors resolve within 8 seconds (Reddit research).

---

### Pattern 3: Circuit Breaker

**When**: Repeated failures indicate systemic issue

```python
from src.utils.retry import CircuitBreaker

breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=300)

def risky_operation():
    if breaker.is_open():
        raise Exception("Circuit breaker OPEN - too many failures")

    try:
        result = dangerous_call()
        breaker.record_success()
        return result
    except Exception as e:
        breaker.record_failure()
        raise
```

**States**:
- **CLOSED**: Normal operation
- **OPEN**: Too many failures (5), block calls for 5 minutes
- **HALF_OPEN**: After timeout, allow one test call

---

### Pattern 4: Rate Limiting

**When**: API has rate limits (Yahoo Finance, Telegram)

```python
from src.utils.retry import RateLimiter

limiter = RateLimiter(max_requests=30, window_seconds=60)

async def fetch_data(symbol):
    async with limiter:
        # This blocks if rate limit exceeded
        data = await api.get(symbol)
    return data
```

**Used in**:
- `telegram_daemon.py`: 2-second cooldown between commands
- `hybrid_fetcher.py`: 30 requests/minute to Yahoo Finance
- `ibkr/connector.py`: 50 requests/second to IBKR

---

## Logging Strategy

### Log Levels

| Level | When to Use | Example |
|-------|-------------|---------|
| `DEBUG` | Detailed execution flow | `logger.debug(f"Calculated score: {score}")` |
| `INFO` | Normal operations | `logger.info(f"ENTER: {symbol} @ ${price}")` |
| `WARNING` | Recoverable issues | `logger.warning(f"IBKR failed, using Yahoo")` |
| `ERROR` | Failures that don't stop trading | `logger.error(f"Failed to fetch {symbol}", exc_info=True)` |
| `CRITICAL` | Severe failures requiring halt | `logger.critical(f"State corruption detected")` |

### Logging Configuration

```yaml
# config.yaml
logging:
  level: "INFO"                  # DEBUG, INFO, WARNING, ERROR, CRITICAL
  file_path: "logs/paper_trader_v3.log"
  max_bytes: 10485760            # 10 MB per file
  backup_count: 5                # Keep 5 rotated files
  format: "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
```

### Log Rotation

Automatic when file reaches `max_bytes`:
- `paper_trader_v3.log` (current)
- `paper_trader_v3.log.1` (previous)
- `paper_trader_v3.log.2` (older)
- ... up to `paper_trader_v3.log.5`

---

### Important Log Patterns

**Monitor These**:

1. **SIGNAL_CACHE_HIT** - Signal caching working
```
INFO - SIGNAL_CACHE_HIT: BTC-USD (age: 45s < 60s TTL)
```

2. **TRAILING_RESET** - Signal-aware trailing activated
```
INFO - TRAILING_RESET: ETH-USD stop $2,200 → $2,250 (score 38, reset 1/2)
```

3. **Bad tick detected** - Data cleaning working
```
WARNING - Bad tick detected: AAPL price $1,250 (>10% from median $150)
```

4. **Exponential backoff** - IBKR retry working
```
WARNING - IBKR attempt 1 failed, retrying in 1.0s...
INFO - IBKR attempt 2 succeeded for BTC-USD
```

5. **Circuit breaker triggered** - Risk management working
```
WARNING - Circuit breaker: Daily loss -2.1% (threshold -2.0%)
INFO - No new entries until: 2026-01-21 00:00:00
```

**Red Flags** (investigate immediately):

```
ERROR - KeyError: 'entry_price' (position entry crashed)
ERROR - json.decoder.JSONDecodeError (state file corrupted)
CRITICAL - Too many consecutive errors (5), halting daemon
```

---

## Exception Handling Examples

### Example 1: File I/O with Lock Timeout

```python
from filelock import FileLock, Timeout

def save_state(state):
    lock_path = Path('data/paper_trading_v3.lock')

    try:
        with FileLock(lock_path, timeout=10):
            with open('data/paper_trading_v3.json', 'w') as f:
                json.dump(state, f, indent=2)
            logger.info("State saved")

    except Timeout:
        logger.error("Timeout acquiring lock (10s)", exc_info=True)
        # Try again next cycle
        return False

    except Exception as e:
        logger.error(f"Failed to save state: {e}", exc_info=True)
        return False

    return True
```

---

### Example 2: Data Fetching with Fallback

```python
def fetch_data(symbol):
    try:
        # Try IBKR first
        df = ibkr.get_historical_data(symbol)
        logger.info(f"Fetched {symbol} from IBKR")
        return df

    except IBKRConnectionError as e:
        logger.warning(f"IBKR connection failed: {e}")
        # Fall back to Yahoo
        try:
            df = yahoo.get_data(symbol)
            logger.info(f"Fetched {symbol} from Yahoo (fallback)")
            return df

        except Exception as e2:
            logger.error(f"Both sources failed for {symbol}: {e2}", exc_info=True)
            return None

    except Exception as e:
        logger.error(f"Unexpected error fetching {symbol}: {e}", exc_info=True)
        return None
```

---

### Example 3: Entry with Validation

```python
def _enter_position(self, portfolio, symbol, signal):
    try:
        # Validate signal has required fields
        required = ['entry_price', 'stop_price', 'target_price', 'shares']
        for field in required:
            if field not in signal or signal[field] is None:
                raise ValueError(f"Signal missing required field: {field}")

        # Validate numerical values
        if signal['shares'] <= 0:
            raise ValueError(f"Invalid shares: {signal['shares']}")

        if signal['entry_price'] <= 0:
            raise ValueError(f"Invalid entry_price: {signal['entry_price']}")

        # Calculate cost
        cost = signal['entry_price'] * signal['shares']

        # Check cash available
        if cost > portfolio_state['equity'] * 0.95:
            logger.warning(f"Insufficient cash for {symbol}: need ${cost:.2f}, have ${portfolio_state['equity']:.2f}")
            return None

        # Execute entry
        position = {
            'symbol': symbol,
            'entry_price': signal['entry_price'],
            'shares': signal['shares'],
            # ... other fields
        }

        portfolio_state['positions'].append(position)
        logger.info(f"ENTER: {symbol} ({portfolio}) {signal['direction']} {signal['shares']} @ ${signal['entry_price']}")

        return position

    except ValueError as e:
        logger.error(f"Validation error for {symbol}: {e}")
        return None

    except Exception as e:
        logger.error(f"Unexpected error entering {symbol}: {e}", exc_info=True)
        return None
```

---

## Best Practices

### DO:

✅ **Always use exc_info=True for ERROR level**:
```python
logger.error(f"Failed: {e}", exc_info=True)  # Includes traceback
```

✅ **Log before raising critical exceptions**:
```python
logger.critical(f"State corruption: {e}")
raise SystemExit(1)
```

✅ **Use specific exceptions**:
```python
raise IBKRConnectionError("Gateway not running")  # Not generic Exception
```

✅ **Catch specific exceptions first**:
```python
try:
    ...
except ValueError:
    # Handle validation errors
except KeyError:
    # Handle missing keys
except Exception:
    # Catch-all last
```

✅ **Provide context in error messages**:
```python
raise ValueError(f"Invalid score {score} for {symbol} (must be -100 to +100)")
# Not just: raise ValueError("Invalid score")
```

---

### DON'T:

❌ **Don't use bare except**:
```python
# Bad
try:
    ...
except:  # Catches KeyboardInterrupt, SystemExit!
    ...

# Good
try:
    ...
except Exception as e:  # Only catches Exception subclasses
    ...
```

❌ **Don't swallow exceptions silently**:
```python
# Bad
try:
    critical_operation()
except Exception:
    pass  # Silent failure!

# Good
try:
    critical_operation()
except Exception as e:
    logger.error(f"Critical operation failed: {e}", exc_info=True)
    # Take corrective action or raise
```

❌ **Don't log and raise**:
```python
# Bad (double logging)
try:
    ...
except Exception as e:
    logger.error(f"Error: {e}")
    raise  # Caller will log again

# Good (let caller log)
try:
    ...
except Exception:
    raise  # Caller handles logging
```

❌ **Don't use generic error messages**:
```python
# Bad
logger.error("Error occurred")

# Good
logger.error(f"Failed to fetch {symbol} from IBKR: {e}", exc_info=True)
```

---

## Monitoring Error Rates

### Daily Error Check

```bash
# Count errors by level
tail -500 logs/paper_trader_v3.log | grep -c "ERROR"
tail -500 logs/paper_trader_v3.log | grep -c "WARNING"
tail -500 logs/paper_trader_v3.log | grep -c "CRITICAL"

# Expected:
# ERROR: 0-5 (occasional data fetch failures OK)
# WARNING: 5-20 (fallbacks, retries normal)
# CRITICAL: 0 (any CRITICAL needs investigation)
```

### Error Pattern Analysis

```bash
# Most common errors
grep "ERROR" logs/paper_trader_v3.log | grep -o "ERROR - [^:]*" | sort | uniq -c | sort -rn | head -10

# Example output:
#   15 ERROR - Failed to fetch data
#    8 ERROR - Timeout acquiring lock
#    3 ERROR - JSON decode error
```

---

## Related Documentation

- `docs/TROUBLESHOOTING.md` - Common errors and solutions
- `docs/STATE_MANAGEMENT.md` - File I/O error handling
- `src/utils/retry.py` - Retry utilities source code
