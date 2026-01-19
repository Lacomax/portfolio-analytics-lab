# Reddit Strategy Code Review - 2026-01-19

**Module:** `src/strategies/reddit_strategy.py`
**Related Modules:** `src/indicators/opening_range.py`, `src/indicators/market_structure.py`
**Reviewer:** Claude Code (Automated Review)
**Status:** NEEDS WORK

---

## Executive Summary

The Reddit Strategy module implements three trading techniques from r/Daytrading:
1. Opening Range Breakout (ORB) - First 15-30 minutes
2. SMA10 + MACD crossover - The "$300K Strategy"
3. Market Structure (HH/HL/LH/LL) - Most mentioned concept

The code is generally well-structured with good documentation, but several bugs and edge cases require attention before production use.

---

## Verdict

**NEEDS WORK** - 5 issues must be addressed before approval

---

## Issues Found

### CRITICAL (2)

#### C1. DataFrame Index Type Bug - ORB Crashes on Non-DatetimeIndex

**File:** `src/strategies/reddit_strategy.py`
**Line:** 266, 298-303
**Problem:** The code passes `df.index` directly to `calculate_opening_range()` as timestamps, but assumes it's a DatetimeIndex. When the DataFrame uses a RangeIndex (integers), the ORB calculation crashes:

```python
timestamps = df.index  # Line 266 - assumes DatetimeIndex

# Later in opening_range.py:
bar_time = _get_bar_time(ts)  # Crashes if ts is int
# AttributeError: 'int' object has no attribute 'time'
```

**Reproduction:**
```python
df = pd.DataFrame({'high': [...], 'low': [...], 'close': [...]})
# df.index is RangeIndex(0, 100)
rs.evaluate('AAPL', df, current_time=datetime.now(), is_crypto=False)
# CRASH
```

**Suggested Fix:**
```python
# In reddit_strategy.py, line 266:
if isinstance(df.index, pd.DatetimeIndex):
    timestamps = df.index
elif 'timestamp' in df.columns or 'datetime' in df.columns:
    col = 'timestamp' if 'timestamp' in df.columns else 'datetime'
    timestamps = pd.to_datetime(df[col])
else:
    # Cannot evaluate ORB without timestamps
    orb_result = None
    orb_signal = 0
```

---

#### C2. Risk:Reward Ratio Can Be Extremely Large

**File:** `src/strategies/reddit_strategy.py`
**Lines:** 384-391
**Problem:** When the stop loss is very close to the entry price (small risk), the R:R ratio can become astronomically large (e.g., 20,000:1), which:
- Makes the `min_rr_ratio` check useless
- Could cause downstream issues with position sizing
- Is mathematically correct but practically meaningless

**Example:**
```python
entry = 100.0
stop_loss = 99.9999  # Risk = 0.0001
target = 102.0       # Reward = 2.0
rr_ratio = 2.0 / 0.0001 = 20000  # Extreme!
```

**Suggested Fix:**
```python
# Add R:R capping and minimum risk check
MIN_RISK_PCT = 0.001  # 0.1% minimum risk
MAX_RR_RATIO = 10.0   # Cap at 10:1

# In lines 384-391:
if direction == 'long':
    risk = current_price - stop_loss
    reward = target - current_price
else:
    risk = stop_loss - current_price
    reward = current_price - target

# Validate minimum risk
min_risk = current_price * MIN_RISK_PCT
if risk < min_risk:
    risk = min_risk  # Use minimum risk

rr_ratio = min(reward / risk if risk > 0 else 0, MAX_RR_RATIO)
```

---

### HIGH (2)

#### H1. Fallback Source Incorrectly Labeled as SMA_MACD

**File:** `src/strategies/reddit_strategy.py`
**Lines:** 353-365
**Problem:** When the fallback logic uses Market Structure to determine direction (because neither ORB nor SMA+MACD generated a signal), the source is incorrectly set to `SMA_MACD`:

```python
# Fallback: Use Market Structure if no clear signal
if direction is None:
    if structure_result.bias == 'BULLISH':
        direction = 'long'
        best_signal = 25
        source = SignalSource.SMA_MACD  # WRONG - should be STRUCTURE
```

**Impact:** This misrepresents the signal source in logs and analysis, making it impossible to distinguish true SMA+MACD signals from structure-based fallbacks.

**Suggested Fix:**
```python
# Add new SignalSource enum value:
class SignalSource(Enum):
    ORB = "ORB"
    SMA_MACD = "SMA_MACD"
    STRUCTURE = "STRUCTURE"  # NEW
    NONE = "NONE"

# Then in fallback logic:
if direction is None:
    if structure_result.bias == 'BULLISH':
        direction = 'long'
        best_signal = 25
        source = SignalSource.STRUCTURE  # Correct
```

---

#### H2. MarketBias Comparison Uses String Instead of Enum

**File:** `src/strategies/reddit_strategy.py`
**Lines:** 355, 359
**Problem:** The fallback logic compares `structure_result.bias` to strings `'BULLISH'` and `'BEARISH'`, but `bias` is a `MarketBias` enum:

```python
if structure_result.bias == 'BULLISH':  # Wrong - comparing enum to string
    direction = 'long'
elif structure_result.bias == 'BEARISH':  # Wrong
    direction = 'short'
```

**Why This Doesn't Crash:** Python allows the comparison (returns False), so the fallback never triggers, causing signals to fall through to "No valid signal direction".

**Suggested Fix:**
```python
from src.indicators.market_structure import MarketBias

if structure_result.bias == MarketBias.BULLISH:
    direction = 'long'
    best_signal = 25
    source = SignalSource.STRUCTURE
elif structure_result.bias == MarketBias.BEARISH:
    direction = 'short'
    best_signal = -25
    source = SignalSource.STRUCTURE
```

---

### MEDIUM (3)

#### M1. Unused Imports

**File:** `src/strategies/reddit_strategy.py`
**Lines:** 27, 41, 45
**Problem:** Ruff detected unused imports:
- `time` from datetime (line 27)
- `get_orb_risk_reward` (line 41)
- `MarketBias` (line 45)

**Suggested Fix:** Remove unused imports or use them:
```python
from datetime import datetime  # Remove 'time'
from src.indicators.opening_range import (
    OpeningRangeResult,
    calculate_opening_range,
    is_within_orb_window,
    # Remove get_orb_risk_reward
)
# Keep MarketBias if fixing H2
```

---

#### M2. Unused Variable `hist_negative`

**File:** `src/strategies/reddit_strategy.py`
**Line:** 151
**Problem:** `hist_negative` is assigned but never used:
```python
hist_negative = current_hist < 0  # Unused
```

**Suggested Fix:** Either use it or remove it:
```python
# Option A: Remove
# hist_negative = current_hist < 0

# Option B: Use for symmetry with hist_positive checks
elif hist_negative:  # Line 179+
    score -= 15
```

---

#### M3. Empty f-strings in Explanation Method

**File:** `src/strategies/reddit_strategy.py`
**Lines:** 479, 483, 489, 494, 498, 503, 508, 513, 515
**Problem:** Multiple `f""` strings that could be plain strings:
```python
f"=== Reddit Strategy Signal ==="  # No placeholders - should be plain string
f""  # Empty f-string
```

**Suggested Fix:** Remove `f` prefix from strings without placeholders:
```python
"=== Reddit Strategy Signal ===",
"",  # Plain empty string
```

---

### LOW (3)

#### L1. Missing Test Coverage for Reddit Strategy

**Location:** `tests/`
**Problem:** No dedicated test file for `reddit_strategy.py`. While `market_structure.py` has good tests (20 passing), the main strategy file has no unit tests.

**Missing Test Coverage:**
- `_calculate_sma_macd_signal()` edge cases
- `RedditStrategy.evaluate()` integration tests
- Crypto vs stock behavior differences
- ORB + Structure combination logic
- Quality determination logic
- Invalid data handling

**Suggested:** Create `tests/test_reddit_strategy.py` with at minimum:
```python
class TestSMAMACDSignal:
    def test_bullish_crossover(self): ...
    def test_bearish_crossover(self): ...
    def test_insufficient_data(self): ...
    def test_nan_handling(self): ...

class TestRedditStrategy:
    def test_crypto_disables_orb(self): ...
    def test_stock_uses_orb_in_window(self): ...
    def test_fallback_to_structure(self): ...
    def test_quality_thresholds(self): ...
```

---

#### L2. Magic Numbers in Score Calculation

**File:** `src/strategies/reddit_strategy.py`
**Lines:** 160-184
**Problem:** Score increments (15, 15, 15, etc.) are hardcoded without explanation:
```python
score += 15  # Why 15?
if crossed_above_sma:
    score += 15  # Why another 15?
```

**Suggested Fix:** Define constants or document rationale:
```python
# Score weights (total possible: 60 for full alignment)
SMA_POSITION_WEIGHT = 15   # Price above/below SMA
SMA_CROSSOVER_BONUS = 15   # Fresh crossover
MACD_HIST_WEIGHT = 15      # Histogram direction
MACD_TURN_BONUS = 15       # Histogram turn
```

---

#### L3. Pre-market Time Check May Fail

**File:** `src/indicators/opening_range.py`
**Lines:** 110, 258
**Problem:** The ORB window calculation uses simple hour/minute subtraction which can produce negative values for pre-market times:
```python
# If bar_time is 8:30 and market_open is 9:30:
minutes_from_open = (8 - 9) * 60 + (30 - 30) = -60
# This returns False for is_within_orb_window (correct behavior)
# But for calculate_opening_range, it incorrectly includes pre-market bars
```

The `is_within_orb_window` function correctly handles this with `0 <=` check, but `calculate_opening_range` uses `0 <= minutes_from_open < opening_minutes` which also works. However, the calculation could be clearer.

**Suggested Fix:** Add explicit pre-market handling:
```python
# Check if bar is within opening_minutes of market open
# Negative minutes_from_open means pre-market (excluded)
minutes_from_open = (bar_time.hour - market_open_time.hour) * 60 + \
                    (bar_time.minute - market_open_time.minute)
if minutes_from_open < 0:
    continue  # Pre-market bar, skip
if minutes_from_open < opening_minutes:
    opening_bars_idx.append(i)
```

---

## Automated Check Results

| Check | Result |
|-------|--------|
| Ruff linting | FAIL - 14 errors (13 fixable) |
| pytest tests/test_market_structure.py | PASS - 20 tests |
| Bare `except:` statements | PASS - None found |
| Hardcoded credentials | PASS - None found |
| NaN handling | PARTIAL - Some checks present |

---

## Risk Parameter Audit

| Parameter | Expected | Actual | Status |
|-----------|----------|--------|--------|
| min_score | 30 | 30 (config.yaml) | OK |
| min_rr_ratio | 1.5 | 1.5 (config.yaml) | OK |
| opening_minutes | 15 | 15 (config.yaml) | OK |
| max_hours_active | 2.0 | 2.0 (config.yaml) | OK |
| swing_lookback | 5 | 5 (config.yaml) | OK |

All risk parameters are correctly loaded from `config.yaml`.

---

## Positive Observations

1. **Good Configuration Pattern**: All configurable values load from `config.yaml` via `get_config()`
2. **Proper NaN Handling**: ATR and ADX NaN values are handled (lines 273, 277)
3. **Score Clamping**: Scores are properly clamped to [-100, +100] range (line 187)
4. **Crypto Differentiation**: ORB correctly disabled for crypto (line 297)
5. **Comprehensive Dataclass**: `RedditSignal` contains all necessary fields
6. **Detailed Explanation Method**: `get_signal_explanation()` provides good debugging output
7. **ADX Filter**: Low ADX correctly disables structure analysis

---

## Summary of Required Changes

| Priority | Issue | Effort |
|----------|-------|--------|
| CRITICAL | C1: Fix DataFrame index type handling | 30 min |
| CRITICAL | C2: Cap R:R ratio, add minimum risk | 15 min |
| HIGH | H1: Add STRUCTURE signal source | 10 min |
| HIGH | H2: Fix MarketBias enum comparison | 5 min |
| MEDIUM | M1-M3: Fix linting issues | 10 min |
| LOW | L1: Add test coverage | 2-4 hours |

**Estimated Total:** 1-2 hours for critical/high/medium, additional 2-4 hours for tests.

---

## Recommendation

Address C1, C2, H1, and H2 before using this strategy in production. The critical bugs (C1, C2) can cause crashes or incorrect behavior. Run `ruff check --fix src/strategies/reddit_strategy.py` to auto-fix most linting issues.

After fixes, run:
```bash
ruff check src/strategies/reddit_strategy.py
pytest tests/test_market_structure.py -v
```

---

*Review generated by Claude Code on 2026-01-19*
