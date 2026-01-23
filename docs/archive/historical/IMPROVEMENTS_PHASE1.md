# Phase 1 Improvements - Signal-Aware Trailing Stops

## Status: IN PROGRESS

### Phase 1.1: Backtest Signal-Aware Trailing ✅ COMPLETE

**Files Modified:**
- `backtests/backtest_parametric.py`

**Changes Made:**

1. **Extended TestConfig dataclass** with signal-aware trailing settings:
   - `signal_aware_trailing: bool = False`
   - `signal_aware_max_resets: int = 2`
   - `signal_aware_cooldown_bars: int = 6`
   - `signal_aware_min_score: int = 20`

2. **Added Test E configurations:**
   - `TEST_E_WITHOUT_SIGNAL_AWARE` - Baseline (standard trailing stops)
   - `TEST_E_WITH_SIGNAL_AWARE` - Signal-aware trailing stops enabled

3. **Extended Position dataclass:**
   - `trailing_resets: int = 0` - Track reset count
   - `last_reset_bar: int = -999` - Track last reset for cooldown

4. **Added new methods to ParametricBacktester:**
   - `_should_reset_trailing_stop()` - Check if signal still valid
   - `_reset_trailing_stop()` - Reset trailing stop to initial level

5. **Modified run loop:**
   - When TRAILING_STOP exit triggered, check if should reset
   - If signal still valid (score >= 20, direction matches), reset instead of exit

**How It Works:**
```
Position in profit → Trailing stop hit
    ↓
Is signal_aware_trailing enabled?
    ├─ NO → Exit position
    └─ YES → Re-evaluate signal
              ├─ Score >= 20 AND direction matches → RESET stop
              │   (max 2 resets, 6 bar cooldown)
              └─ Otherwise → Exit position
```

**Usage:**
```bash
python backtests/backtest_parametric.py --test E
```

---

### Phase 1.2: Unit Tests for Signal-Aware Trailing ✅ COMPLETE

**File created:**
- `tests/test_signal_aware_trailing.py`

**Test Results: 21 tests, 21 passed ✅**

**Test Classes:**
1. `TestSignalAwareTrailingConfig` - Config validation (2 tests)
2. `TestSignalAwareTrailingReset` - Reset mechanics (3 tests)
3. `TestSignalValidation` - Signal direction/score validation (5 tests)
4. `TestBacktestParametricSignalAware` - Backtest config tests (3 tests)
5. `TestTrailingResetIntegration` - Integration tests (4 tests)
6. `TestEdgeCases` - Edge cases (4 tests)

**Coverage:**
- Config defaults from config.yaml
- Max resets limit (2)
- Cooldown period (6 bars)
- Long position + bullish signal = RESET
- Long position + bearish signal = NO RESET
- Short position + bearish signal = RESET
- Short position + bullish signal = NO RESET
- Weak signal (score < 20) = NO RESET
- Neutral signal (score = 0) = NO RESET
- Exact boundary conditions (min_score, cooldown)

---

## Phase 1 Summary

| Task | Status | Files | Tests |
|------|--------|-------|-------|
| 1.1 Backtest Engine | ✅ Complete | `backtests/backtest_parametric.py` | - |
| 1.2 Unit Tests | ✅ Complete | `tests/test_signal_aware_trailing.py` | 21 passed |

---

*Last updated: 2026-01-16*
