# High Priority Fixes - 2026-01-20

## Summary

This document details the 8 HIGH severity issues identified in the `findings/AUDIT_2026-01-20.md` audit and their fixes.

**Status**: All 8 issues fixed and verified
**Tests**: 3454 passed, 24 skipped, 0 failed

---

## Issue Fixes

### HIGH-1: v3_signals.json no file lock

**File**: `paper_trader_v3.py:1357`
**Issue**: Race condition - telegram_daemon reads while paper_trader_v3 writes without lock
**Risk**: Corrupted/partial JSON in `/signals` command

**Fix**: Added `filelock.FileLock` around the JSON write operation, similar to state file handling.

```python
# HIGH-1 FIX: Add file lock to v3_signals.json (2026-01-20)
from contextlib import nullcontext
lock_file = str(signals_file) + '.lock'
lock = filelock.FileLock(lock_file, timeout=FILE_LOCK_TIMEOUT) if FILE_LOCK_AVAILABLE else nullcontext()
with lock:
    with open(signals_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, default=str)
```

---

### HIGH-2: yfinance no timeout

**Files**: `src/market_data/hybrid_fetcher.py`, `src/utils/price_fetcher.py`
**Issue**: yfinance network calls can hang indefinitely, blocking the trading loop
**Risk**: Trading could freeze on network issues

**Fix**: Added `ThreadPoolExecutor` with 30-second timeout to all yfinance calls.

```python
# HIGH-2 FIX (2026-01-20): Add timeout using ThreadPoolExecutor
YAHOO_FETCH_TIMEOUT = 30  # seconds

def fetch_with_timeout():
    ticker = yf.Ticker(symbol)
    return ticker.history(period=period, interval=interval)

with ThreadPoolExecutor(max_workers=1) as executor:
    future = executor.submit(fetch_with_timeout)
    try:
        df = future.result(timeout=YAHOO_FETCH_TIMEOUT)
    except FuturesTimeoutError:
        logger.warning(f"Yahoo fetch timeout ({YAHOO_FETCH_TIMEOUT}s) for {symbol}")
        return None
```

---

### HIGH-3: Config load silent failure

**File**: `paper_trader_v3.py:104`
**Issue**: Config load failures were silently ignored with `pass`
**Risk**: Trading with wrong parameters (position sizes, thresholds, commissions)

**Fix**: Added warning logging when config fails to load.

```python
except Exception as e:
    # HIGH-3 FIX (2026-01-20): Log warning when config fails to load
    print(f"WARNING: Config load failed, using defaults: {e}")
    logging.warning(f"Config load failed, using defaults: {e}")
```

---

### HIGH-4: Sector error allows trade

**File**: `paper_trader_v3.py:1248`
**Issue**: Sector regime check defaulted to `True` (allow trade) on error
**Risk**: Trades could enter during unfavorable sector conditions

**Fix**: Changed default to `False` (block trade) on error with warning log.

```python
except Exception as e:
    # HIGH-4 FIX (2026-01-20): Block trade on error (conservative)
    logger.warning(f"Sector regime check failed for {symbol}: {e}")
    sector_regime_ok = False  # On error, block trade (conservative)
```

---

### HIGH-5: Leveraged ETF lists consolidate

**Files**: `paper_trader_v3.py`, `paper_trader_ib_live.py`, `backtests/backtest_parametric.py`
**Issue**: Hardcoded leveraged ETF lists in multiple files with different members
**Risk**: Inconsistent behavior across modules

**Fix**: All files now load from `config.yaml` as single source of truth.

```python
# paper_trader_v3.py
LEVERAGED_ETFS = set(_cfg.leveraged_etfs)

# paper_trader_ib_live.py
def _is_leveraged_etf(self, symbol: str) -> bool:
    leveraged_etfs = set(_cfg.leveraged_etfs)
    return symbol in leveraged_etfs

# backtest_parametric.py
def _is_leveraged(self, symbol: str) -> bool:
    leveraged = set(_cfg.leveraged_etfs)
    return symbol in leveraged
```

---

### HIGH-6: Symbol classification consolidate

**Files**: Multiple (4+ locations)
**Issue**: `_is_crypto()` implemented differently in 4 files
**Risk**: Maintenance burden, potential inconsistency

**Fix**: Created centralized `src/utils/symbol_utils.py` module.

```python
# src/utils/symbol_utils.py - New file
def is_crypto(symbol: str) -> bool:
    """Check if symbol is a cryptocurrency."""
    upper = symbol.upper()
    if upper.endswith('-USD'):
        return True
    if upper in CRYPTO_BASE_SYMBOLS:
        return True
    return False

def is_leveraged_etf(symbol: str) -> bool:
    """Check if symbol is a leveraged ETF."""
    from src.config import get_config
    _cfg = get_config()
    return symbol.upper() in set(_cfg.leveraged_etfs)
```

Updated files to use centralized utility:
- `src/market_data/hybrid_fetcher.py`
- `paper_trader_ib_live.py`
- `backtests/backtest_parametric.py`

---

### HIGH-7: Rate limit cache thread-safe

**File**: `telegram_daemon.py:332, 577-581`
**Issue**: `_last_command_time` dict accessed without lock in async context
**Risk**: Multiple concurrent commands could bypass rate limit

**Fix**: Added `asyncio.Lock` and made `_is_rate_limited` async.

```python
# In __init__:
self._last_command_time: Dict[int, datetime] = {}
self._rate_limit_lock: asyncio.Lock = asyncio.Lock()

# Method now async with lock:
async def _is_rate_limited(self, user_id: int) -> bool:
    async with self._rate_limit_lock:
        now = datetime.now()
        last_time = self._last_command_time.get(user_id)
        if last_time and (now - last_time).total_seconds() < self.RATE_LIMIT_SECONDS:
            return True
        self._last_command_time[user_id] = now
        return False
```

---

### HIGH-8: ATR=0 guard

**File**: `src/stops/trailing_manager.py:429`
**Issue**: If ATR=0, trailing stop equals highest price, causing immediate exit
**Risk**: Premature position exits when ATR data is invalid

**Fix**: Added validation to return `None` if ATR is invalid.

```python
def _atr_trail(self, position, current_high, current_low) -> Tuple[Optional[float], str]:
    # HIGH-8 FIX: Validate ATR is positive to prevent immediate exits
    if position.atr is None or position.atr <= 0:
        logger.warning(f"Invalid ATR ({position.atr}) for {position.symbol}, skipping ATR trail")
        return None, f"Invalid ATR ({position.atr}), cannot calculate trail"

    atr_distance = position.atr * position.atr_multiplier
    # ... rest of method
```

Also updated `_hybrid_trail` to handle `None` return from `_atr_trail`.

---

## Files Modified

| File | Changes |
|------|---------|
| `paper_trader_v3.py` | HIGH-1, HIGH-3, HIGH-4, HIGH-5 |
| `src/market_data/hybrid_fetcher.py` | HIGH-2, HIGH-6 |
| `src/utils/price_fetcher.py` | HIGH-2 |
| `telegram_daemon.py` | HIGH-7 |
| `src/stops/trailing_manager.py` | HIGH-8 |
| `paper_trader_ib_live.py` | HIGH-5, HIGH-6 |
| `backtests/backtest_parametric.py` | HIGH-5, HIGH-6 |
| `src/utils/symbol_utils.py` | NEW FILE (HIGH-6) |

---

## New Files

### src/utils/symbol_utils.py

Centralized symbol classification utilities providing:
- `is_crypto(symbol)` - Check if cryptocurrency
- `is_leveraged_etf(symbol)` - Check if leveraged ETF (loads from config)
- `is_european(symbol)` - Check if European stock
- `is_asian(symbol)` - Check if Asian stock
- `is_us_stock(symbol)` - Check if US stock
- `get_region(symbol)` - Get region string ('crypto', 'european', 'asian', 'us')

---

## Verification

### Compilation Tests

All modified files compile without errors:
```bash
python -m py_compile paper_trader_v3.py  # OK
python -m py_compile src/market_data/hybrid_fetcher.py  # OK
python -m py_compile src/utils/price_fetcher.py  # OK
python -m py_compile telegram_daemon.py  # OK
python -m py_compile src/stops/trailing_manager.py  # OK
python -m py_compile src/utils/symbol_utils.py  # OK
python -m py_compile paper_trader_ib_live.py  # OK
python -m py_compile backtests/backtest_parametric.py  # OK
```

### Test Suite

Full test suite passes:
```
=========== 3454 passed, 24 skipped, 8 warnings in 99.67s ===========
```

---

## Recommendations

1. **Monitor** the new timeout behavior in production - 30 seconds should be sufficient but may need adjustment for slow networks

2. **Consider** running `python -m py_compile` in CI/CD pipeline to catch syntax errors early

3. **Update** any other files using hardcoded leveraged ETF lists or `_is_crypto()` implementations to use the centralized utilities

4. **Add tests** specifically for the new `symbol_utils.py` module to ensure consistency

---

*Document created: 2026-01-20*
*Fixes applied by: Claude Code*
