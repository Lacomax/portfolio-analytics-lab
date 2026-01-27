# Trading Bot - TODO & Backlog

**Generated**: 2026-01-24 after 3rd Exhaustive Audit (v3.14.3)
**Last Audit**: 10 parallel Opus 4.5 agents

---

## HIGH Priority (Next Sprint)

### 0a. MAX Portfolio - Evaluate for Production
- **Spec**: `docs/MAX_PORTFOLIO_SPECIFICATION.md`
- **Backtests**: `backtests/backtest_max_improved.py`, `backtests/backtest_max_portfolio.py`, `backtests/backtest_max_extended.py`
- **Status**: Backtested (3m + 6m). Best Sharpe (9.22), lowest MaxDD (0.4%), near-breakeven P&L
- **Results**: MAX dominated all 4 portfolios on risk-adjusted metrics
- **Next Steps**:
  - Decide: Replace one of 4 portfolios with MAX, or add as 5th?
  - If adding: Implement MAX portfolio class in `paper_trader_v3.py`
  - Validate with CPCV optimizer (#0b) before deploying

### 0b. CPCV Parameter Optimizer - Run & Apply Results
- **File**: `backtests/cpcv_parameter_optimizer.py`
- **Related**: `backtests/cpcv_us_stock_selector.py` (US stock CPCV selection)
- **Status**: Script created, pending execution and analysis
- **Purpose**: Find overfitting-resistant optimal parameters using Lopez de Prado's CPCV method
- **Parameters**: R:R ratio, min score, trailing ATR (stocks/crypto), partial exit %
- **Next Steps**:
  - Run full CPCV sweep: `python backtests/cpcv_parameter_optimizer.py`
  - Analyze OOS vs IS Sharpe ratio (flag overfitting if IS/OOS > 2.0)
  - Apply validated parameters to production config.yaml
  - Re-backtest MAX portfolio with CPCV-optimized params

### 1. IB Live Trader - Unit Tests
- **File**: `paper_trader_ib_live.py`
- **Issue**: No dedicated unit tests for IBKRLiveTrader class
- **Risk**: Regression bugs could be introduced without detection
- **Action**: Create `tests/test_paper_trader_ib_live.py` covering:
  - Order creation and bracket order management
  - Trailing stop updates
  - Partial exit logic
  - State persistence and reconciliation
  - VIX fail-close mechanism

### 2. IB Live Trader - Bracket Order Validation
- **File**: `paper_trader_ib_live.py`, lines 1088-1097
- **Issue**: If SL/TP order IDs are null, only warning is logged but position is created
- **Risk**: Position may be entered without stop loss protection
- **Action**: Consider making null bracket IDs a blocking error, or implement retry logic

### 3. Risk Monitor - Division Guards
- **File**: `src/risk/monitor.py`, lines 76-93
- **Issue**: `distance_to_stop` and `distance_to_target` properties divide by `current_price` without zero check
- **Risk**: ZeroDivisionError if price data is corrupted
- **Action**: Add guard similar to `pnl_pct` property:
  ```python
  if self.current_price <= 0:
      return 0.0
  ```

### 4. Risk Analytics - Division Guards
- **File**: `src/risk/analytics.py`, lines 610, 623, 636, 653-654
- **Issue**: RiskMonitor.update() divides by `daily_start_value`, `high_water_mark` without zero checks
- **Action**: Add `if value > 0:` guards before division operations

---

## MEDIUM Priority (This Month)

### 5. Config Dataclasses - Complete Sync
- **File**: `src/config.py`
- **Issue**: Several dataclasses missing fields from config.yaml
- **Action**: Add missing fields to:
  - `RiskConfig`: `min_correlation_data_points`, `min_correlation_combined`
  - `VixThresholdsConfig`: `elevated_position_mult`, `high_position_mult`
  - `MarketHoursConfig`: `avoid_lunch_start`, `avoid_lunch_end`, `friday_early_close`
  - `TelegramConfig`: 7 missing fields

### 6. Config Dataclasses - New Classes
- **File**: `src/config.py`
- **Issue**: Major config sections have no dataclass
- **Action**: Create dataclasses for:
  - `SmartConfig` (smart portfolio settings)
  - `CarverConfig` (carver portfolio settings)
  - `CooldownConfig` (smart cooldown system)
  - `CryptoConfig` (crypto-specific settings)

### 7. CLI Exit Codes
- **Files**: `cli/stats.py`, `cli/portfolio.py`, `cli/trader.py`, `cli/report.py`, `cli/whatif.py`
- **Issue**: Missing proper sys.exit() calls for scripting compatibility
- **Action**: Add try/except wrapper with sys.exit(0) on success, sys.exit(1) on error

### 8. CLI Stats - Bare Except
- **File**: `cli/stats.py`, line 125
- **Issue**: Bare `except:` statement
- **Action**: Change to `except (ValueError, KeyError):` or appropriate exception types

### 9. Signal Tests - Threshold Mismatch
- **File**: `tests/test_unified_scorer.py`, lines 81-90
- **Issue**: Test assertions use thresholds (50, 25) that differ from implementation (40, 15)
- **Action**: Update test thresholds to match actual implementation:
  - `signal.score > 50` → `signal.score >= 40`
  - `signal.score > 25` → `signal.score >= 15`

### 10. Signal Tests - Remove AVOID Quality
- **File**: `tests/test_unified_scorer.py`, line 102
- **Issue**: Test expects 'AVOID' as valid quality but implementation doesn't produce it
- **Action**: Remove 'AVOID' from valid_qualities list

### 11. Test Coverage - Target 80%
- **Current**: 67.28%
- **Target**: 80%
- **Priority modules needing tests**:
  - `src/risk/circuit_breaker.py` (17% → 80%)
  - `src/risk/drawdown_protector.py` (0% → 80%)
  - `src/risk/position_validator.py` (0% → 80%)
  - `src/stops/trailing_manager.py` (0% → 80%)
  - `src/pnl/tracker.py` (0% → 80%)

### 12. CLI Tests
- **Issue**: No tests/cli/ directory exists
- **Action**: Create unit tests for critical CLI functions

---

## LOW Priority (Backlog)

### 13. Linting Cleanup
- Run `ruff check --fix .` to auto-fix ~246 issues
- Manual fixes for remaining ~500 style issues
- Focus areas: line length, unused imports, f-strings without placeholders

### 14. Unused Variables Cleanup
- `telegram_daemon.py`: lines 2196, 3442, 3461
- `cli/status.py`: lines 350, 399-402
- `cli/symbols.py`: lines 432, 657
- `daemon_watchdog.py`: line 883

### 15. RiskMonitor Tests Update
- **File**: `tests/test_risk.py`
- **Issue**: 24 tests skipped due to "RiskMonitor API has changed"
- **Action**: Update tests to match new RiskMonitor API or remove if deprecated

### 16. SQLite Cache Investigation
- **File**: `config.yaml`, line 710
- **Issue**: Cache disabled due to WAL file growth (52GB, caused hangs)
- **Action**: Investigate WAL checkpoint configuration, consider Redis alternative

### 17. IBKR Connector Tests
- **Issue**: No unit tests for `ibkr/connector.py` or `ibkr/data_feed.py`
- **Challenge**: Requires mock TWS/Gateway connection
- **Action**: Create mock-based tests for error handling paths

### 18. Documentation - Quality Levels
- **Issue**: CLAUDE.md documents quality based on score only (>=60, >=40, >=20)
- **Reality**: Implementation uses confidence AND score together
- **Action**: Update documentation to reflect actual behavior

---

## Completed (v3.14.3)

- [x] PositionConfig: Added 3 missing fields (max_us_stocks, max_international, max_crypto_weekend)
- [x] TimingConfig: Added 3 missing fields (file_lock_timeout, thread_timeout, correlation_cache_seconds)
- [x] ConstantsConfig: Added 5 missing fields (min_shares, tick_sizes, timeouts)
- [x] Verified all 8 previous fixes (C1-C6, cache key, alert cleanup)
- [x] Daemons restarted with new config
- [x] 3,472 tests passing
- [x] CHANGELOG.md updated
- [x] CLAUDE.md updated

---

## Quick Reference - Severity Definitions

| Severity | Definition | SLA |
|----------|------------|-----|
| CRITICAL | System crash, data loss, security | Immediate |
| HIGH | Incorrect behavior, potential money loss | This sprint |
| MEDIUM | Degraded functionality, maintenance risk | This month |
| LOW | Style, optimization, nice-to-have | Backlog |

---

## Sprint Planning Notes

**Recommended Next Sprint Focus**:
1. Items #0a-0b (HIGH priority) - MAX portfolio evaluation + CPCV optimizer run
2. Items #1-4 (HIGH priority) - IB Live tests and division guards
3. Item #11 (Test coverage) - Critical risk modules
4. Item #7-8 (CLI cleanup) - Quick wins

**Estimated Effort**:
- HIGH items: ~4-6 hours
- MEDIUM items: ~8-12 hours
- LOW items: ~4-6 hours

**Dependencies**:
- Item #0b (CPCV) should run before #0a (MAX) to use validated params
- Item #0a (MAX) decision needed before adding a 5th portfolio to V3
- Item #1 (IB tests) blocks confident IB live trading deployment
- Item #11 (coverage) blocks production release certification
