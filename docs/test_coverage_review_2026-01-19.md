# Test Coverage Review - 2026-01-19

**Modules Added Today:** Analysis of test coverage for new Reddit-based trading modules.

---

## Executive Summary

| Module | Test File | Status | Coverage | Priority |
|--------|-----------|--------|----------|----------|
| `src/indicators/opening_range.py` | ✅ `tests/test_opening_range.py` | **COMPLETE** | 15 tests, 100% pass | ✅ Done |
| `src/indicators/market_structure.py` | ✅ `tests/test_market_structure.py` | **COMPLETE** | 20 tests, 100% pass | ✅ Done |
| `src/analytics/alpha_decay.py` | ❌ **MISSING** | **NO TESTS** | 0% | 🔴 CRITICAL |
| `src/indicators/multi_timeframe.py` | ❌ **MISSING** | **NO TESTS** | 0% | 🔴 CRITICAL |
| `src/strategies/reddit_strategy.py` | ❌ **MISSING** | **NO TESTS** | 0% | 🔴 CRITICAL |

**Overall Test Coverage:** 40% (2/5 modules)

**Test Quality:** High (existing tests cover edge cases comprehensively)

**Recommendation:** **Create 3 new test files immediately** before production use.

---

## 1. Modules WITH Tests ✅

### 1.1 `opening_range.py` - EXCELLENT Coverage

**Test File:** `tests/test_opening_range.py`
**Status:** ✅ 15/15 tests passing
**Coverage:** Comprehensive

**Test Classes:**
- `TestOpeningRangeBreakout` (6 tests)
  - ✅ Opening range calculation
  - ✅ Bullish breakout detection
  - ✅ Bearish breakout detection
  - ✅ No breakout within range
  - ✅ Stop loss levels
  - ✅ Target levels

- `TestORBWindow` (4 tests)
  - ✅ Within ORB window (1st hour)
  - ✅ Within ORB window (2nd hour)
  - ✅ Outside ORB window
  - ✅ Before market open

- `TestORBRiskReward` (3 tests)
  - ✅ Bullish R:R calculation
  - ✅ Bearish R:R calculation
  - ✅ Invalid result returns zero

- `TestORBEdgeCases` (2 tests)
  - ✅ Insufficient data
  - ✅ Zero range (flat market)

**Edge Cases Covered:**
- ✅ Insufficient data
- ✅ Zero range (flat opening)
- ✅ Bullish/bearish breakouts
- ✅ No breakout scenarios
- ✅ Time window boundaries
- ✅ Risk/reward edge cases

**Quality Score:** 9/10 (excellent edge case coverage)

---

### 1.2 `market_structure.py` - EXCELLENT Coverage

**Test File:** `tests/test_market_structure.py`
**Status:** ✅ 20/20 tests passing
**Coverage:** Comprehensive

**Test Classes:**
- `TestSwingPointDetection` (3 tests)
  - ✅ Swing high detection
  - ✅ Swing low detection
  - ✅ Points sorted by index

- `TestStructureClassification` (4 tests)
  - ✅ Higher High (HH)
  - ✅ Higher Low (HL)
  - ✅ Lower High (LH)
  - ✅ Lower Low (LL)

- `TestMarketBias` (3 tests)
  - ✅ Bullish bias (HH+HL)
  - ✅ Bearish bias (LH+LL)
  - ✅ Neutral bias (mixed)

- `TestTradeConfirmation` (3 tests)
  - ✅ Bullish structure confirms long
  - ✅ Bearish structure confirms short
  - ✅ Neutral doesn't block

- `TestStructureMultiplier` (3 tests)
  - ✅ Confirming structure boost (1.2x)
  - ✅ Contradicting penalty (0.7x)
  - ✅ Neutral no adjustment (1.0x)

- `TestADXFilter` (2 tests)
  - ✅ Low ADX disables structure
  - ✅ High ADX enables structure

- `TestEdgeCases` (2 tests)
  - ✅ Insufficient data
  - ✅ Flat market

**Edge Cases Covered:**
- ✅ Insufficient data
- ✅ Flat market (no swings)
- ✅ All structure types (HH/HL/LH/LL)
- ✅ ADX filtering
- ✅ Neutral bias scenarios
- ✅ Confirming/contradicting trades

**Quality Score:** 9/10 (excellent coverage)

---

## 2. Modules WITHOUT Tests ❌

### 2.1 `alpha_decay.py` - 🔴 CRITICAL PRIORITY

**Status:** ❌ NO TESTS
**Lines of Code:** 279
**Complexity:** MEDIUM
**Impact:** HIGH (affects portfolio health monitoring)

**Critical Functions to Test:**

| Function | Complexity | Priority | Edge Cases |
|----------|------------|----------|------------|
| `detect_alpha_decay()` | HIGH | 🔴 CRITICAL | Insufficient data, degradation detection, thresholds |
| `calculate_sharpe()` | MEDIUM | 🔴 CRITICAL | Empty trades, zero std dev, annualization |
| `calculate_win_rate()` | LOW | 🟡 MEDIUM | Empty trades, 100% win, 0% win |
| `calculate_profit_factor()` | MEDIUM | 🔴 CRITICAL | Zero loss, zero profit, division by zero |
| `filter_trades_by_days()` | MEDIUM | 🟡 MEDIUM | Timezone handling, parsing errors, empty list |
| `check_all_portfolios()` | LOW | 🟢 LOW | Wrapper function |
| `format_decay_alert()` | LOW | 🟢 LOW | Formatting only |

**Edge Cases to Cover:**
1. **Insufficient Data:**
   - < 10 trades in 30 days
   - < 30 trades in 6 months
   - Should return `INSUFFICIENT_DATA` alert

2. **Sharpe Ratio Edge Cases:**
   - Zero returns (std dev = 0) → return 0.0
   - Single trade → return 0.0
   - Empty trades → return 0.0
   - Negative Sharpe ratio (losses)

3. **Degradation Detection:**
   - Sharpe 30d/6m < 0.7 → WARNING
   - Sharpe ratio < 0.5 → CRITICAL
   - Win rate drop > 15% → WARNING
   - Profit factor < 1.0 → CRITICAL

4. **Time Filtering:**
   - Timezone-aware timestamps
   - ISO format strings
   - Mixed timezone data

5. **Profit Factor Edge Cases:**
   - All wins (gross_loss = 0) → return `inf`
   - All losses (gross_profit = 0) → return 0.0
   - Mixed wins/losses → correct ratio

**Recommended Test Structure:**

```python
# tests/test_alpha_decay.py

class TestCalculateSharpe:
    """Tests for Sharpe ratio calculation."""
    def test_normal_returns()
    def test_empty_trades()
    def test_single_trade()
    def test_zero_std_dev()
    def test_negative_sharpe()
    def test_annualization_factor()

class TestCalculateWinRate:
    """Tests for win rate calculation."""
    def test_all_wins()
    def test_all_losses()
    def test_mixed_results()
    def test_empty_trades()

class TestCalculateProfitFactor:
    """Tests for profit factor calculation."""
    def test_all_wins()         # → inf
    def test_all_losses()        # → 0.0
    def test_mixed_results()     # → correct ratio
    def test_empty_trades()      # → 0.0
    def test_zero_division()

class TestFilterTradesByDays:
    """Tests for time-based filtering."""
    def test_normal_filtering()
    def test_timezone_handling()
    def test_iso_string_parsing()
    def test_empty_list()
    def test_all_trades_outside_window()
    def test_mixed_timezones()

class TestDetectAlphaDecay:
    """Tests for degradation detection."""
    def test_insufficient_data_30d()
    def test_insufficient_data_6m()
    def test_sharpe_degradation_warning()
    def test_sharpe_degradation_critical()
    def test_win_rate_drop()
    def test_profit_factor_below_1()
    def test_normal_performance()
    def test_multiple_degradation_signals()

class TestCheckAllPortfolios:
    """Tests for portfolio checking."""
    def test_all_portfolios()
    def test_empty_state()
    def test_missing_portfolio()

class TestFormatDecayAlert:
    """Tests for alert formatting."""
    def test_ok_status()
    def test_warning_status()
    def test_critical_status()
    def test_insufficient_data()
```

**Estimated Tests:** 25-30 tests

---

### 2.2 `multi_timeframe.py` - 🔴 CRITICAL PRIORITY

**Status:** ❌ NO TESTS
**Lines of Code:** 194
**Complexity:** MEDIUM
**Impact:** HIGH (filters 15-20% of false entries)

**Critical Functions to Test:**

| Function | Complexity | Priority | Edge Cases |
|----------|------------|----------|------------|
| `detect_trend()` | MEDIUM | 🔴 CRITICAL | Insufficient data, neutral zone, NaN values |
| `check_mtf_confirmation()` | HIGH | 🔴 CRITICAL | All direction combinations, neutral handling |
| `get_mtf_multiplier()` | MEDIUM | 🟡 MEDIUM | Confirmation/contradiction/neutral |

**Edge Cases to Cover:**
1. **Insufficient Data:**
   - `len(df) < sma_period + 5` → return 'neutral'
   - Missing 'close' column
   - NaN values in SMA

2. **Trend Detection:**
   - Price > SMA * 1.01 → 'bullish'
   - Price < SMA * 0.99 → 'bearish'
   - In between → 'neutral'
   - NaN SMA → 'neutral'

3. **MTF Confirmation:**
   - Long + Bullish higher TF → True
   - Long + Neutral higher TF (allow_neutral=True) → True
   - Long + Bearish higher TF → False
   - Short + Bearish higher TF → True
   - Short + Neutral higher TF (allow_neutral=True) → True
   - Short + Bullish higher TF → False
   - Unknown direction → True (don't block)
   - No higher TF data → True (don't block)

4. **MTF Multiplier:**
   - Long + Bullish → 1.3 (confirmation)
   - Long + Neutral → 1.0 (no contradiction)
   - Long + Bearish → 0.7 (contradiction)
   - Short + Bearish → 1.3 (confirmation)
   - Short + Neutral → 1.0 (no contradiction)
   - Short + Bullish → 0.7 (contradiction)
   - No higher TF → 1.0 (neutral)

**Recommended Test Structure:**

```python
# tests/test_multi_timeframe.py

class TestDetectTrend:
    """Tests for trend detection."""
    def test_bullish_trend()
    def test_bearish_trend()
    def test_neutral_trend()
    def test_insufficient_data()
    def test_nan_sma()
    def test_missing_column()
    def test_edge_of_bullish_threshold()
    def test_edge_of_bearish_threshold()

class TestMTFConfirmation:
    """Tests for multi-timeframe confirmation."""
    def test_long_bullish_higher_tf()
    def test_long_neutral_higher_tf_allowed()
    def test_long_neutral_higher_tf_disallowed()
    def test_long_bearish_higher_tf()
    def test_short_bearish_higher_tf()
    def test_short_neutral_higher_tf_allowed()
    def test_short_bullish_higher_tf()
    def test_unknown_direction()
    def test_no_higher_tf_data()
    def test_case_insensitive_direction()

class TestMTFMultiplier:
    """Tests for confidence multiplier."""
    def test_long_bullish_confirmation()
    def test_long_neutral_no_adjustment()
    def test_long_bearish_contradiction()
    def test_short_bearish_confirmation()
    def test_short_neutral_no_adjustment()
    def test_short_bullish_contradiction()
    def test_no_higher_tf()
    def test_unknown_direction()

class TestEdgeCases:
    """Tests for edge cases."""
    def test_empty_dataframe()
    def test_single_row()
    def test_all_nan_values()
    def test_mixed_case_direction()
```

**Estimated Tests:** 25-30 tests

---

### 2.3 `reddit_strategy.py` - 🔴 CRITICAL PRIORITY

**Status:** ❌ NO TESTS
**Lines of Code:** 522
**Complexity:** HIGH (integrates 3 sub-modules)
**Impact:** CRITICAL (entire 6th portfolio depends on this)

**Critical Functions to Test:**

| Function | Complexity | Priority | Edge Cases |
|----------|------------|----------|------------|
| `RedditStrategy.evaluate()` | VERY HIGH | 🔴 CRITICAL | Integration of ORB, SMA+MACD, Structure |
| `_calculate_sma_macd_signal()` | HIGH | 🔴 CRITICAL | Crossovers, insufficient data, NaN values |
| `_to_numpy()` | LOW | 🟢 LOW | Type conversion |

**Edge Cases to Cover:**

1. **Insufficient Data:**
   - `len(df) < 50` → invalid signal
   - Missing columns (high, low, close) → invalid signal
   - NaN values in indicators

2. **ORB Signal (Stocks Only):**
   - Within ORB window (first 2 hours) → check ORB
   - Outside ORB window → skip ORB, use SMA+MACD
   - Crypto (is_crypto=True) → skip ORB always
   - ORB + Structure confirmation → 1.3x boost
   - ORB + Structure contradiction → 0.6x penalty

3. **SMA+MACD Signal:**
   - Price > SMA & MACD hist+ → bullish score
   - Price < SMA & MACD hist- → bearish score
   - Fresh crossover → extra points
   - MACD histogram turning → extra points
   - Insufficient data → 0 score

4. **Signal Selection Priority:**
   - ORB signal > SMA+MACD (during first 2 hours)
   - SMA+MACD after ORB window
   - Fallback to market structure if both fail

5. **Entry/Stop/Target Levels:**
   - ORB source → use ORB levels
   - SMA+MACD source → use ATR levels
   - Risk/reward validation (>= 1.5)

6. **Quality Classification:**
   - Score >= 60 → EXCELLENT
   - Score >= 40 → GOOD
   - Score >= 20 → FAIR
   - Score < 20 → POOR

7. **Validation Rules:**
   - `abs(score) >= min_score` (default 30)
   - `rr_ratio >= min_rr_ratio` (default 1.5)
   - `quality in ['EXCELLENT', 'GOOD', 'FAIR']`

**Recommended Test Structure:**

```python
# tests/test_reddit_strategy.py

class TestCalculateSMAMACDSignal:
    """Tests for SMA+MACD combined signal."""
    def test_bullish_signal()
    def test_bearish_signal()
    def test_fresh_crossover_above()
    def test_fresh_crossover_below()
    def test_macd_histogram_turning_positive()
    def test_macd_histogram_turning_negative()
    def test_insufficient_data()
    def test_nan_values()

class TestRedditStrategyORB:
    """Tests for ORB signal generation (stocks)."""
    def test_orb_within_window()
    def test_orb_outside_window()
    def test_orb_crypto_disabled()
    def test_orb_structure_confirmation()
    def test_orb_structure_contradiction()
    def test_orb_no_breakout()

class TestRedditStrategySMAMACD:
    """Tests for SMA+MACD signal generation."""
    def test_sma_macd_bullish()
    def test_sma_macd_bearish()
    def test_sma_macd_structure_confirmation()
    def test_sma_macd_structure_contradiction()
    def test_sma_macd_crossover()

class TestRedditStrategySignalSelection:
    """Tests for best signal selection logic."""
    def test_orb_priority_within_window()
    def test_sma_macd_after_orb_window()
    def test_fallback_to_structure_bullish()
    def test_fallback_to_structure_bearish()
    def test_no_valid_signal()

class TestRedditStrategyEntryLevels:
    """Tests for entry/stop/target calculation."""
    def test_orb_levels_used_when_orb_source()
    def test_atr_levels_used_when_sma_macd()
    def test_long_entry_levels()
    def test_short_entry_levels()
    def test_risk_reward_calculation()

class TestRedditStrategyQuality:
    """Tests for quality classification."""
    def test_excellent_quality()
    def test_good_quality()
    def test_fair_quality()
    def test_poor_quality()

class TestRedditStrategyValidation:
    """Tests for entry validation."""
    def test_valid_entry()
    def test_invalid_score_too_low()
    def test_invalid_rr_too_low()
    def test_invalid_quality_poor()
    def test_insufficient_data()

class TestRedditStrategyIntegration:
    """Integration tests combining all components."""
    def test_full_workflow_stock_orb()
    def test_full_workflow_stock_sma_macd()
    def test_full_workflow_crypto()
    def test_structure_always_applied()
    def test_size_multiplier_from_structure()

class TestRedditStrategyEdgeCases:
    """Tests for edge cases."""
    def test_missing_columns()
    def test_insufficient_data()
    def test_nan_in_indicators()
    def test_zero_atr()
    def test_no_volume_data()
    def test_invalid_current_time()

class TestRedditStrategyExplanation:
    """Tests for signal explanation."""
    def test_get_signal_explanation()
    def test_explanation_with_orb()
    def test_explanation_with_structure()
    def test_explanation_invalid_signal()
```

**Estimated Tests:** 40-50 tests

---

## 3. Test Quality Assessment

### 3.1 Existing Tests (opening_range, market_structure)

**Strengths:**
- ✅ Comprehensive edge case coverage
- ✅ Clear test organization (classes per feature)
- ✅ Good use of fixtures (`@pytest.fixture`)
- ✅ Realistic test data (uptrend, downtrend, choppy)
- ✅ Boundary testing (time windows, thresholds)
- ✅ Error handling tested

**Areas for Improvement:**
- ⚠️ No integration tests (both modules used together)
- ⚠️ No performance tests (large datasets)
- ⚠️ No property-based tests (hypothesis library)

**Overall Grade:** A- (9/10)

---

## 4. Priority Recommendations

### 🔴 CRITICAL - Create Immediately (Before Production)

1. **`tests/test_alpha_decay.py`**
   - **Risk:** Portfolio health monitoring may fail silently
   - **Impact:** HIGH - Could miss strategy degradation
   - **Effort:** 4-6 hours
   - **Priority:** Create before enabling `/decay` Telegram command

2. **`tests/test_multi_timeframe.py`**
   - **Risk:** False entry filtering may not work
   - **Impact:** HIGH - 15-20% more losing trades
   - **Effort:** 3-4 hours
   - **Priority:** Create before using MTF confirmation in production

3. **`tests/test_reddit_strategy.py`**
   - **Risk:** Entire Reddit portfolio may malfunction
   - **Impact:** CRITICAL - 6th portfolio unusable
   - **Effort:** 6-8 hours
   - **Priority:** Create before enabling Reddit portfolio in paper_trader_v3

### 🟡 MEDIUM - Create Soon

4. **Integration tests for Reddit strategy components**
   - Test ORB + Structure together
   - Test SMA+MACD + Structure together
   - Test all three components in sequence

5. **Performance tests**
   - Test with 500+ bars (full trading day)
   - Test with crypto 24/7 data
   - Measure execution time

### 🟢 LOW - Nice to Have

6. **Property-based tests (hypothesis library)**
   - Generate random OHLCV data
   - Test invariants (e.g., stop always below entry for longs)

7. **Backtesting integration tests**
   - Run Reddit strategy on historical data
   - Compare results with expected benchmarks

---

## 5. Test File Templates

### Template 1: `tests/test_alpha_decay.py`

```python
"""
Unit tests for Alpha Decay Detection module.

Tests Sharpe ratio degradation, win rate drops, and profit factor monitoring.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from src.analytics.alpha_decay import (
    calculate_sharpe,
    calculate_win_rate,
    calculate_profit_factor,
    filter_trades_by_days,
    detect_alpha_decay,
    check_all_portfolios,
    format_decay_alert,
    AlphaDecayMetrics
)


class TestCalculateSharpe:
    """Tests for Sharpe ratio calculation."""

    def test_normal_returns(self):
        """Test Sharpe with normal returns."""
        trades = [
            {'pnl_pct': 1.0},
            {'pnl_pct': 2.0},
            {'pnl_pct': -0.5},
            {'pnl_pct': 1.5},
        ]
        sharpe = calculate_sharpe(trades)
        assert sharpe > 0  # Positive returns → positive Sharpe

    def test_empty_trades(self):
        """Test Sharpe with empty list."""
        assert calculate_sharpe([]) == 0.0

    def test_single_trade(self):
        """Test Sharpe with single trade (can't calculate std)."""
        trades = [{'pnl_pct': 1.0}]
        assert calculate_sharpe(trades) == 0.0

    def test_zero_std_dev(self):
        """Test Sharpe when all returns are identical."""
        trades = [{'pnl_pct': 1.0}] * 10
        sharpe = calculate_sharpe(trades)
        assert sharpe == 0.0  # Zero std → Sharpe = 0

    def test_negative_sharpe(self):
        """Test Sharpe with losing strategy."""
        trades = [
            {'pnl_pct': -1.0},
            {'pnl_pct': -2.0},
            {'pnl_pct': -1.5},
        ]
        sharpe = calculate_sharpe(trades)
        assert sharpe < 0  # Negative returns → negative Sharpe


# ... (25-30 total test methods)
```

### Template 2: `tests/test_multi_timeframe.py`

```python
"""
Unit tests for Multi-Timeframe Confirmation.

Tests trend detection, MTF confirmation, and confidence multipliers.
"""

import pytest
import pandas as pd
import numpy as np
from src.indicators.multi_timeframe import (
    detect_trend,
    check_mtf_confirmation,
    get_mtf_multiplier
)


class TestDetectTrend:
    """Tests for trend detection."""

    @pytest.fixture
    def bullish_df(self):
        """DataFrame with bullish trend (price > SMA)."""
        close = np.array([100, 102, 104, 106, 108, 110])
        df = pd.DataFrame({'close': close})
        return df

    @pytest.fixture
    def bearish_df(self):
        """DataFrame with bearish trend (price < SMA)."""
        close = np.array([110, 108, 106, 104, 102, 100])
        df = pd.DataFrame({'close': close})
        return df

    def test_bullish_trend(self, bullish_df):
        """Test bullish trend detection."""
        trend = detect_trend(bullish_df, sma_period=5)
        assert trend == 'bullish'

    def test_bearish_trend(self, bearish_df):
        """Test bearish trend detection."""
        trend = detect_trend(bearish_df, sma_period=5)
        assert trend == 'bearish'

    # ... (20-25 total test methods)
```

### Template 3: `tests/test_reddit_strategy.py`

```python
"""
Unit tests for Reddit Strategy.

Tests ORB, SMA+MACD, Market Structure integration.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, time
from src.strategies.reddit_strategy import (
    RedditStrategy,
    RedditSignal,
    SignalSource,
    _calculate_sma_macd_signal
)


class TestCalculateSMAMACDSignal:
    """Tests for SMA+MACD combined signal."""

    def test_bullish_signal(self):
        """Test bullish signal (price > SMA, MACD hist+)."""
        # Create uptrending data
        close = np.array([100, 101, 102, 103, 104, 105, 106])

        score, msg = _calculate_sma_macd_signal(close, sma_period=5)

        assert score > 0  # Bullish
        assert "SMA10" in msg or "Price > SMA" in msg

    # ... (40-50 total test methods)
```

---

## 6. Execution Plan

### Phase 1: Alpha Decay Tests (Day 1, 4-6 hours)
1. ✅ Create `tests/test_alpha_decay.py`
2. ✅ Implement 25-30 test cases
3. ✅ Run tests: `pytest tests/test_alpha_decay.py -v`
4. ✅ Fix any bugs discovered
5. ✅ Achieve 100% line coverage

### Phase 2: Multi-Timeframe Tests (Day 2, 3-4 hours)
1. ✅ Create `tests/test_multi_timeframe.py`
2. ✅ Implement 25-30 test cases
3. ✅ Run tests: `pytest tests/test_multi_timeframe.py -v`
4. ✅ Fix any bugs discovered
5. ✅ Achieve 100% line coverage

### Phase 3: Reddit Strategy Tests (Day 3-4, 6-8 hours)
1. ✅ Create `tests/test_reddit_strategy.py`
2. ✅ Implement 40-50 test cases
3. ✅ Run tests: `pytest tests/test_reddit_strategy.py -v`
4. ✅ Fix any bugs discovered
5. ✅ Achieve 90%+ line coverage

### Phase 4: Integration Tests (Day 5, 2-3 hours)
1. ✅ Create `tests/test_reddit_integration.py`
2. ✅ Test full workflow with real-like data
3. ✅ Test with historical OHLCV data
4. ✅ Benchmark against expected results

### Phase 5: CI/CD Integration (Day 5, 1 hour)
1. ✅ Update GitHub Actions workflow
2. ✅ Add coverage reporting
3. ✅ Ensure all tests pass on commit

---

## 7. Code Quality Checklist

Before merging Reddit strategy to production:

### Functionality
- [ ] All test files created (alpha_decay, multi_timeframe, reddit_strategy)
- [ ] 100% of critical functions tested
- [ ] All edge cases covered
- [ ] Integration tests passing

### Coverage
- [ ] Line coverage >= 90% per file
- [ ] Branch coverage >= 85%
- [ ] All critical paths tested

### Robustness
- [ ] Error handling tested (invalid inputs)
- [ ] Boundary conditions tested
- [ ] NaN/infinity handling tested
- [ ] Type conversion tested

### Performance
- [ ] No performance regressions
- [ ] Large dataset tests passing
- [ ] Memory usage acceptable

### Documentation
- [ ] All test docstrings present
- [ ] Edge cases documented
- [ ] Expected behavior clear

---

## 8. Critical Functions Summary

### Must Test (25 functions)

| Module | Function | Complexity | Tests Needed | Priority |
|--------|----------|------------|--------------|----------|
| alpha_decay | `detect_alpha_decay()` | HIGH | 8 | 🔴 |
| alpha_decay | `calculate_sharpe()` | MED | 6 | 🔴 |
| alpha_decay | `calculate_profit_factor()` | MED | 5 | 🔴 |
| alpha_decay | `filter_trades_by_days()` | MED | 6 | 🔴 |
| multi_timeframe | `detect_trend()` | MED | 8 | 🔴 |
| multi_timeframe | `check_mtf_confirmation()` | HIGH | 10 | 🔴 |
| multi_timeframe | `get_mtf_multiplier()` | MED | 8 | 🟡 |
| reddit_strategy | `RedditStrategy.evaluate()` | V.HIGH | 15 | 🔴 |
| reddit_strategy | `_calculate_sma_macd_signal()` | HIGH | 8 | 🔴 |

**Total Estimated Tests:** 90-110 tests

---

## 9. Risk Assessment

### Without Tests:
- ❌ Alpha decay may report false positives (unnecessary rebalancing)
- ❌ Alpha decay may miss real degradation (continue losing trades)
- ❌ MTF confirmation may block valid entries
- ❌ MTF confirmation may allow contradictory entries
- ❌ Reddit strategy may enter at wrong levels
- ❌ Reddit strategy may miscalculate stop/target
- ❌ Silent failures in production (no error raised)

### With Complete Tests:
- ✅ Confidence in alpha decay detection
- ✅ Confidence in MTF filtering accuracy
- ✅ Confidence in Reddit strategy integration
- ✅ Early bug detection in CI/CD
- ✅ Safe refactoring enabled
- ✅ Regression prevention

---

## 10. Conclusion

**Current Status:** 40% test coverage (2/5 modules)

**Risk Level:** 🔴 HIGH - 3 critical modules untested

**Recommendation:** **DO NOT deploy to production** until all 3 test files created.

**Timeline:**
- Tests creation: 13-18 hours
- Bug fixes: 2-4 hours (estimated based on test failures)
- **Total: ~20 hours** (2.5 days full-time)

**Next Steps:**
1. Create `tests/test_alpha_decay.py` (highest impact)
2. Create `tests/test_multi_timeframe.py`
3. Create `tests/test_reddit_strategy.py`
4. Run full test suite: `pytest tests/ -v --cov=src`
5. Fix bugs discovered
6. Achieve 90%+ coverage before production deployment

---

**Report Generated:** 2026-01-19
**Author:** Claude Code
**Review Status:** CRITICAL - Action Required
