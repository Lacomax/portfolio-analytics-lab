# New Modules Safety Review - 2026-01-19

**Reviewed by:** Claude Code Reviewer
**Date:** 2026-01-19
**Modules Reviewed:**
1. `src/analytics/alpha_decay.py`
2. `src/indicators/multi_timeframe.py`
3. `src/indicators/opening_range.py`
4. `src/indicators/market_structure.py`
5. `src/strategies/reddit_strategy.py`

---

## Executive Summary

| Module | Risk Level | Issues Found | Test Coverage |
|--------|------------|--------------|---------------|
| `alpha_decay.py` | **MEDIUM** | 4 issues | NO TESTS |
| `multi_timeframe.py` | **LOW** | 2 issues | NO TESTS |
| `opening_range.py` | **LOW** | 1 issue | 15 tests (GOOD) |
| `market_structure.py` | **LOW** | 2 issues | 20 tests (GOOD) |
| `reddit_strategy.py` | **MEDIUM** | 5 issues | NO TESTS |

**Overall Verdict:** NEEDS WORK - Several issues require attention before production use.

---

## Automated Checks Results

### Ruff Linting
**Result:** 32 errors found (24 auto-fixable)

Key issues:
- Import sorting issues (I001) - 4 files
- Unused imports (F401) - 5 instances
- Ambiguous variable names `l` (E741) - 2 instances in `market_structure.py`
- Unused local variable `hist_negative` (F841) - 1 instance in `reddit_strategy.py`
- f-strings without placeholders (F541) - 12 instances

### Pytest
**Result:** PASS - All 3316 tests passed (24 skipped)

### Hardcoded Credentials Search
**Result:** PASS - No hardcoded credentials found

### Bare Except Search
**Result:** PASS - No bare `except:` statements found

---

## Module-by-Module Analysis

### 1. src/analytics/alpha_decay.py

**Purpose:** Monitors strategy performance degradation over time.

#### Issues Found

**Issue 1: Division by Zero Risk (Line 193)**
```python
sharpe_ratio = sharpe_30d / sharpe_6m if sharpe_6m != 0 else 1.0
```
- **Severity:** LOW
- **Problem:** When `sharpe_6m` is exactly 0, returns 1.0 which may be misleading.
- **Recommendation:** Return `float('nan')` or a sentinel value, or document the behavior.

**Issue 2: NaN Propagation in Sharpe Calculation (Lines 66-74)**
```python
mean_return = np.mean(returns)
std_return = np.std(returns, ddof=1)
```
- **Severity:** LOW
- **Problem:** If all trades have `pnl_pct` of 0 or NaN, `std_return` could be 0 or NaN.
- **Current Handling:** Line 69 checks `if std_return == 0: return 0.0` - GOOD
- **Missing:** No check for NaN values in input data.

**Issue 3: Empty/None pnl_pct Values (Line 61)**
```python
returns = [t.get('pnl_pct', 0) / 100 for t in trades]
```
- **Severity:** LOW
- **Problem:** If `pnl_pct` is `None`, this will raise `TypeError`.
- **Fix:** Use `t.get('pnl_pct') or 0` or explicit None check.

**Issue 4: Timezone Handling (Lines 116-122)**
```python
if hasattr(exit_dt, 'tzinfo') and exit_dt.tzinfo:
    exit_dt = exit_dt.replace(tzinfo=None)
```
- **Severity:** LOW
- **Problem:** Naive vs aware datetime comparison can cause issues if `cutoff` is timezone-aware.
- **Recommendation:** Be explicit about timezone handling.

#### Test Coverage
- **Status:** NO TESTS
- **Recommendation:** Create `tests/test_alpha_decay.py`

---

### 2. src/indicators/multi_timeframe.py

**Purpose:** Validates signals across multiple timeframes.

#### Issues Found

**Issue 1: Potential NaN from SMA Calculation (Lines 47-50)**
```python
current_close = close[-1]
current_sma = sma_values[-1]

if np.isnan(current_sma):
    return 'neutral'
```
- **Severity:** LOW
- **Current Handling:** GOOD - NaN is explicitly checked.

**Issue 2: Unused df_lower Parameter (Lines 62-68)**
```python
def check_mtf_confirmation(
    signal_direction: str,
    df_lower: pd.DataFrame,  # This is never used!
    df_higher: Optional[pd.DataFrame] = None,
```
- **Severity:** LOW
- **Problem:** `df_lower` parameter is passed but never used.
- **Recommendation:** Remove unused parameter or document why it's there.

#### Test Coverage
- **Status:** NO TESTS
- **Recommendation:** Create `tests/test_multi_timeframe.py`

---

### 3. src/indicators/opening_range.py

**Purpose:** Opening Range Breakout detection for day trading.

#### Issues Found

**Issue 1: Division by Zero Protection (Line 128)**
```python
if range_size < 0.001:  # Avoid division by zero
```
- **Severity:** LOW
- **Current Handling:** GOOD - Uses threshold check (0.001) instead of exact zero.

**Issue 2: Potential Empty Array Access (Line 170)**
```python
avg_volume = np.mean(v[:-1]) if len(v) > 1 else v[-1]
```
- **Severity:** LOW
- **Current Handling:** GOOD - Checks `len(v) > 1` before slicing.

#### Test Coverage
- **Status:** 15 tests in `tests/test_opening_range.py`
- **Coverage:** Good - covers calculation, breakouts, edge cases

---

### 4. src/indicators/market_structure.py

**Purpose:** HH/HL/LH/LL market structure analysis.

#### Issues Found

**Issue 1: Ambiguous Variable Name (Lines 99, 232)**
```python
l = _to_numpy(low)  # Ambiguous: looks like 1 or I
```
- **Severity:** LOW (Style)
- **Recommendation:** Rename to `low_arr` or `lows`.

**Issue 2: Score Calculation Division (Line 290)**
```python
structure_score = int(((bullish_count - bearish_count) / max(bullish_count + bearish_count, 1)) * 50)
```
- **Severity:** LOW
- **Current Handling:** GOOD - Uses `max(..., 1)` to prevent division by zero.

#### Performance Analysis
```python
for i in range(lookback, n - lookback):  # O(n)
    for j in range(i - lookback, i + lookback + 1):  # O(lookback)
```
- **Complexity:** O(n * lookback) - Acceptable for typical lookback values (5-10).

#### Test Coverage
- **Status:** 20 tests in `tests/test_market_structure.py`
- **Coverage:** Good - covers detection, classification, bias, multipliers, ADX filter, edge cases

---

### 5. src/strategies/reddit_strategy.py

**Purpose:** Trading strategy based on r/Daytrading techniques.

#### Issues Found

**Issue 1: Unused Import and Variable (Lines 41, 45, 151)**
```python
get_orb_risk_reward  # Imported but never used
MarketBias           # Imported but never used
hist_negative = current_hist < 0  # Assigned but never used
```
- **Severity:** LOW
- **Action:** Remove unused imports/variables.

**Issue 2: Enum Comparison Bug (Lines 355-362)**
```python
if structure_result.bias == 'BULLISH':  # BUG: Comparing Enum to string!
    direction = 'long'
```
- **Severity:** **HIGH**
- **Problem:** `structure_result.bias` is a `MarketBias` enum, not a string. This comparison will ALWAYS be False.
- **Fix:** Should be `structure_result.bias == MarketBias.BULLISH` or `structure_result.bias.value == 'BULLISH'`
- **Impact:** Fallback logic in Section 5 will never trigger properly.

**Issue 3: Division by Zero in R:R Calculation (Line 391)**
```python
rr_ratio = reward / risk if risk > 0 else 0
```
- **Severity:** LOW
- **Current Handling:** GOOD - Checks `risk > 0`.

**Issue 4: ATR NaN Handling (Lines 272-273)**
```python
atr_values = atr(high, low, close, period=14)
current_atr = atr_values[-1] if not np.isnan(atr_values[-1]) else (high[-1] - low[-1])
```
- **Severity:** LOW
- **Current Handling:** GOOD - Falls back to high-low range if ATR is NaN.

**Issue 5: ADX Tuple Unpacking (Lines 276-277)**
```python
adx_values, _, _ = adx(high, low, close, period=14)
current_adx = adx_values[-1] if not np.isnan(adx_values[-1]) else None
```
- **Severity:** LOW
- **Current Handling:** GOOD - Handles NaN by setting to None.

#### Test Coverage
- **Status:** NO TESTS
- **Recommendation:** Create `tests/test_reddit_strategy.py`

---

## Performance Analysis

### Algorithmic Complexity

| Module | Function | Complexity | Notes |
|--------|----------|------------|-------|
| `alpha_decay.py` | `filter_trades_by_days` | O(n) | Linear scan of trades |
| `multi_timeframe.py` | `detect_trend` | O(n) | SMA calculation |
| `opening_range.py` | `calculate_opening_range` | O(n) | Single pass through bars |
| `market_structure.py` | `detect_swing_points` | O(n * k) | k = lookback (typically 5) |
| `reddit_strategy.py` | `evaluate` | O(n) | Calls other O(n) functions |

**No O(n^2) or worse algorithms detected.**

### Memory Considerations

- All modules use numpy arrays appropriately
- No unbounded list growth detected
- No obvious memory leaks (no global state accumulation)

---

## Critical Bug Alert

### HIGH PRIORITY: Enum Comparison in reddit_strategy.py

**Location:** `src/strategies/reddit_strategy.py`, lines 355-362

**Current Code:**
```python
if direction is None:
    if structure_result.bias == 'BULLISH':  # WRONG!
        direction = 'long'
        best_signal = 25
        source = SignalSource.SMA_MACD
    elif structure_result.bias == 'BEARISH':  # WRONG!
        direction = 'short'
        best_signal = -25
```

**Problem:** Compares `MarketBias` enum to string literal. Will always be False.

**Correct Code:**
```python
if direction is None:
    if structure_result.bias == MarketBias.BULLISH:
        direction = 'long'
        ...
    elif structure_result.bias == MarketBias.BEARISH:
        direction = 'short'
        ...
```

**Impact:** Fallback direction selection when no ORB or SMA+MACD signal exists will never work. Will always return invalid signal with "No valid signal direction" message.

---

## Test Recommendations

### Priority 1: Create tests for reddit_strategy.py
```python
# tests/test_reddit_strategy.py
class TestRedditStrategy:
    def test_orb_signal_generation(self):
        """Test ORB signal during first 2 hours."""
        pass

    def test_sma_macd_signal_after_orb_window(self):
        """Test SMA+MACD signal after ORB window."""
        pass

    def test_structure_confirmation_boost(self):
        """Test that structure confirmation boosts signal."""
        pass

    def test_invalid_signal_insufficient_data(self):
        """Test handling of insufficient data."""
        pass

    def test_crypto_disables_orb(self):
        """Test that crypto symbols skip ORB."""
        pass

    def test_enum_comparison_fix(self):
        """Test fallback direction from structure bias."""
        # This test would have caught the bug!
        pass
```

### Priority 2: Create tests for alpha_decay.py
```python
# tests/test_alpha_decay.py
class TestAlphaDecay:
    def test_sharpe_ratio_normal(self):
        """Test Sharpe calculation with normal trades."""
        pass

    def test_sharpe_ratio_zero_std(self):
        """Test Sharpe when all returns are identical."""
        pass

    def test_win_rate_empty_trades(self):
        """Test win rate with empty trade list."""
        pass

    def test_profit_factor_no_losses(self):
        """Test PF when no losing trades exist."""
        pass

    def test_filter_trades_timezone_aware(self):
        """Test date filtering with timezone-aware datetimes."""
        pass

    def test_detect_alpha_decay_insufficient_data(self):
        """Test decay detection with insufficient history."""
        pass
```

### Priority 3: Create tests for multi_timeframe.py
```python
# tests/test_multi_timeframe.py
class TestMultiTimeframe:
    def test_trend_detection_bullish(self):
        """Test bullish trend detection."""
        pass

    def test_trend_detection_neutral(self):
        """Test neutral when price near SMA."""
        pass

    def test_mtf_confirmation_long_bullish(self):
        """Test long signal confirmed by bullish higher TF."""
        pass

    def test_mtf_confirmation_long_bearish(self):
        """Test long signal rejected by bearish higher TF."""
        pass

    def test_mtf_confirmation_no_higher_tf(self):
        """Test that missing higher TF data returns True."""
        pass
```

---

## Action Items

### Immediate (Before Production Use)

1. **FIX:** Enum comparison bug in `reddit_strategy.py` (lines 355-362)
2. **FIX:** None handling in `alpha_decay.py` line 61: `t.get('pnl_pct') or 0`
3. **RUN:** `ruff check --fix` to auto-fix 24 linting issues

### Short-term (Within 1 Week)

4. **CREATE:** `tests/test_reddit_strategy.py` with at least 10 tests
5. **CREATE:** `tests/test_alpha_decay.py` with at least 6 tests
6. **CREATE:** `tests/test_multi_timeframe.py` with at least 5 tests
7. **RENAME:** Variable `l` to `low_arr` in `market_structure.py`

### Nice-to-Have

8. **REMOVE:** Unused parameter `df_lower` from `check_mtf_confirmation()`
9. **DOCUMENT:** Timezone handling strategy in `alpha_decay.py`
10. **ADD:** Type hints to all public functions

---

## Conclusion

The new modules are generally well-structured with good defensive coding practices for division by zero and NaN handling. However, there is **one critical bug** (enum comparison) and **three modules lack test coverage**.

**Verdict: NEEDS WORK**

The enum comparison bug in `reddit_strategy.py` must be fixed before the Reddit strategy portfolio can be used in production. Additionally, test coverage should be added for the three untested modules.

Once the critical bug is fixed and basic tests are added, these modules will be ready for production use.

---

*Review completed: 2026-01-19*
