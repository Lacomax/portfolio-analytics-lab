# Critical Bugs Fixed - 2026-01-19

This document summarizes the 8 critical bugs identified in the code review and their fixes.

## Summary

| Bug | File | Line | Severity | Status |
|-----|------|------|----------|--------|
| 1. `_evaluate_signal` undefined | paper_trader_v3.py | 2488 | CRITICAL | FIXED |
| 2. `_generate_fresh_signal` undefined | paper_trader_v3.py | 2665 | CRITICAL | FIXED |
| 3. DataFrame Index crash | reddit_strategy.py | 266 | CRITICAL | FIXED |
| 4. R:R ratio uncapped | reddit_strategy.py | 384-391 | HIGH | FIXED |
| 5. Enum string comparison | reddit_strategy.py | 355-362 | HIGH | FIXED |
| 6. REDDIT missing from close_requests | paper_trader_v3.py | 3705 | HIGH | FIXED |
| 7. Main loop no circuit breaker | paper_trader_v3.py | 4120 | CRITICAL | FIXED |
| 8. REDDIT button callback missing | telegram_daemon.py | 1905 | MEDIUM | FIXED |

---

## Bug 1: `_evaluate_signal` Method Undefined

**File:** `paper_trader_v3.py`
**Location:** Line 2488 (in `_check_signal_still_valid`)
**Severity:** CRITICAL - Would cause `AttributeError` crash during signal-aware trailing stop evaluation

**Problem:**
```python
signal = self._evaluate_signal(symbol, df)  # Method did not exist!
```

**Fix:**
Added new method `_evaluate_signal(symbol, df)` that:
- Calls `self.strategy.generate_signal(df, symbol)` (UnifiedScorer)
- Converts the TradingSignal dataclass to a dict for compatibility
- Returns signal data including score, direction, entry_quality, etc.

**Location of fix:** Lines 1500-1532

---

## Bug 2: `_generate_fresh_signal` Method Undefined

**File:** `paper_trader_v3.py`
**Location:** Line 2665 (in `_try_signal_aware_hold_v2`)
**Severity:** CRITICAL - Would cause `AttributeError` crash during V2 trailing stop evaluation

**Problem:**
```python
signal = self._generate_fresh_signal(symbol)  # Method did not exist!
```

**Fix:**
Added new method `_generate_fresh_signal(symbol)` that:
- Fetches fresh OHLCV data using `_fetch_data(symbol)`
- Calls `_evaluate_signal(symbol, df)` to generate signal
- Returns signal dict or None if unable to generate

**Location of fix:** Lines 1534-1559

---

## Bug 3: DataFrame Index Type Check Missing

**File:** `src/strategies/reddit_strategy.py`
**Location:** Line 266
**Severity:** CRITICAL - Would crash with TypeError if DataFrame had non-datetime index

**Problem:**
```python
timestamps = df.index  # Assumed DatetimeIndex without checking
```
When `calculate_opening_range()` is called with a non-DatetimeIndex, it would crash with cryptic errors.

**Fix:**
Added explicit check before using the index:
```python
if not isinstance(df.index, pd.DatetimeIndex):
    return self._invalid_signal("DataFrame index must be DatetimeIndex")
timestamps = df.index
```

**Location of fix:** Lines 267-270

---

## Bug 4: R:R Ratio Uncapped

**File:** `src/strategies/reddit_strategy.py`
**Location:** Lines 384-391
**Severity:** HIGH - Extreme R:R ratios (e.g., 100:1) could cause position sizing issues

**Problem:**
```python
rr_ratio = reward / risk if risk > 0 else 0
# No cap! Could return astronomical values on data errors
```

**Fix:**
Added cap at 10:1 which is a realistic maximum for day trading:
```python
rr_ratio = reward / risk if risk > 0 else 0
rr_ratio = min(rr_ratio, 10.0)  # Cap at 10:1
```

**Location of fix:** Lines 400-402

---

## Bug 5: Enum String Comparison

**File:** `src/strategies/reddit_strategy.py`
**Location:** Lines 355-362
**Severity:** HIGH - Comparisons would always fail, causing fallback to "No valid signal direction"

**Problem:**
```python
if structure_result.bias == 'BULLISH':  # WRONG: comparing Enum to string
```
`structure_result.bias` is a `MarketBias` enum, not a string.

**Fix:**
Changed to proper enum comparison:
```python
if structure_result.bias == MarketBias.BULLISH:  # Correct enum comparison
```

**Location of fix:** Lines 360-366

---

## Bug 6: REDDIT Portfolio Missing from close_requests

**File:** `paper_trader_v3.py`
**Location:** Line 3705 (in `_process_close_requests`)
**Severity:** HIGH - Telegram `/close SYMBOL REDDIT` would fail silently

**Problem:**
```python
portfolio_map = {
    'aggressive': self.aggressive,
    'conservative': self.conservative,
    'hybrid': self.hybrid,
    'smart': self.smart,
    'carver': self.carver,
    # 'reddit' was missing!
}
```

**Fix:**
Added 'reddit' to the portfolio_map:
```python
portfolio_map = {
    'aggressive': self.aggressive,
    'conservative': self.conservative,
    'hybrid': self.hybrid,
    'smart': self.smart,
    'carver': self.carver,
    'reddit': self.reddit,  # Added
}
```

**Location of fix:** Lines 3770-3779

---

## Bug 7: Main Loop No Circuit Breaker

**File:** `paper_trader_v3.py`
**Location:** Line 4120 (in `run()` method)
**Severity:** CRITICAL - Infinite error loops could go undetected

**Problem:**
```python
except Exception as e:
    logger.error(f"Cycle error: {e}", exc_info=True)
    # No tracking of consecutive errors!
    # Bot would continue indefinitely even if every cycle fails
```

**Fix:**
Added consecutive error counter and circuit breaker:
```python
consecutive_errors = 0
MAX_CONSECUTIVE_ERRORS = 5

# In cycle loop:
try:
    self.run_cycle()
    consecutive_errors = 0  # Reset on success
except Exception as e:
    consecutive_errors += 1
    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
        # Send Telegram alert
        # Create kill switch file
        # Exit main loop
        break
```

**Location of fix:** Lines 4121-4124 (counter init) and 4193-4211 (circuit breaker logic)

---

## Bug 8: REDDIT Button Callback Missing

**File:** `telegram_daemon.py`
**Location:** Line 1905 (in `_process_button_action`)
**Severity:** MEDIUM - Clicking REDDIT button would show "Accion desconocida"

**Problem:**
```python
elif data == "portfolio_carver":
    return await self._format_portfolio_detail("carver")
elif data == "portfolio_all":  # portfolio_reddit case missing!
```

**Fix:**
Added the missing elif case:
```python
elif data == "portfolio_carver":
    return await self._format_portfolio_detail("carver")
elif data == "portfolio_reddit":  # Added
    return await self._format_portfolio_detail("reddit")
elif data == "portfolio_all":
```

**Location of fix:** Lines 1907-1910

---

## Verification

All files pass Python syntax check:
```bash
python -m py_compile paper_trader_v3.py      # OK
python -m py_compile src/strategies/reddit_strategy.py  # OK
python -m py_compile telegram_daemon.py      # OK
```

## Files Modified

1. `paper_trader_v3.py` - 4 bugs fixed (lines 1500-1559, 3770-3779, 4121-4124, 4193-4211)
2. `src/strategies/reddit_strategy.py` - 3 bugs fixed (lines 267-270, 360-366, 400-402)
3. `telegram_daemon.py` - 1 bug fixed (lines 1907-1910)

## Recommendations

1. **Add unit tests** for the new `_evaluate_signal` and `_generate_fresh_signal` methods
2. **Monitor** the circuit breaker in production - consider adjusting MAX_CONSECUTIVE_ERRORS based on observed error patterns
3. **Review** other portfolio_map usages in the codebase to ensure 'reddit' is included where needed
