# Trading Bot - TODO & Backlog

**Updated**: 2026-02-05 - V4 is now primary, V3 archived
**Last Major Work**: Correlation flags, /metrics enhancement, 18-agent audit

---

## Completed Since Last Update

### ✅ MAX Portfolio - Now in Production (v3.29.0)
- **Status**: V4 has 5 portfolios (CON/HYB/SMART/CARVER/MAX)
- **CPCV Params Applied**: Score≥40, Trail_S=1.5, PartExit=1.5%
- **Crypto**: R:R≥1.2, 24h time exit
- **Stocks**: R:R≥1.5, 48h time exit

### ✅ CPCV Parameter Optimizer (v3.25.0, 2026-01-27)
- Full 864-combo sweep completed in ~10 min
- Results in `docs/CPCV_OPTIMIZATION_RESULTS_2026-01-27.md`

### ✅ V3 Archived - V4 Primary (v3.28.13)
- V4 uses `src/core/` modules for backtest/production parity
- Telegram reads from V4 files
- V3 code moved to archive

### ✅ IB Live Trader - Unit Tests (v3.28.12)
- 84 tests covering stability, connection retry, asyncio handling

### ✅ Division Guards (v3.28.11)
- 7 critical division by zero fixes across 6 files
- position_sizer, paper_trader_v4, unified_scorer, morning_routine, etc.

### ✅ Config Dataclasses Sync (v3.25.3, v3.14.3)
- PositionConfig, TimingConfig, ConstantsConfig completed
- RiskConfig, VixThresholdsConfig updated

### ✅ Bare Except Cleanup (v3.26.2)
- 11 E722 bare except clauses fixed with specific exceptions

### ✅ Silent Exception Handlers (v3.28.0, v3.29.7)
- 34+ silent handlers now log at DEBUG level

### ✅ Correlation Flags (v3.29.12)
- Flags now check correlation BEFORE max positions
- Parallel pre-fetch for performance (~2 min scan vs 22+ min)

### ✅ /metrics Enhancement (v3.29.13)
- Added Sortino, MaxDD, Recovery Factor, Payoff Ratio
- Risk, Quality, Consistency sections

---

## HIGH Priority (Next Sprint)

### 1. IB Live Trader - Bracket Order Validation
- **File**: `paper_trader_ib_live.py`
- **Issue**: Null SL/TP order IDs only logged as warning
- **Risk**: Position may be entered without stop loss
- **Action**: Make null bracket IDs a blocking error or add retry

### 2. Backtest V2 - Full Feature Parity
- **File**: `backtests/backtest_production_v2.py`
- **Status**: Has 79 symbols, 5 portfolios, TIME_EXIT, EOD_CLOSE
- **Missing**: Full V4 entry/exit logic parity
- **Action**: Validate against live V4 behavior

### 3. Dashboard V4 Features (Phase 2-4)
- Trade history with filters
- Signal monitoring
- Risk metrics visualization
- Alert banners

---

## MEDIUM Priority (This Month)

### 4. Config Dataclasses - New Classes
- **File**: `src/config.py`
- **Action**: Create dataclasses for:
  - `SmartConfig` (smart portfolio settings)
  - `CarverConfig` (carver portfolio settings)
  - `CooldownConfig` (smart cooldown system)
  - `CryptoConfig` (crypto-specific settings)

### 5. CLI Exit Codes
- **Files**: `cli/stats.py`, `cli/portfolio.py`, `cli/trader.py`
- **Action**: Add sys.exit(0) on success, sys.exit(1) on error

### 6. Test Coverage Target
- **Current**: ~1,100 active tests
- **Target**: Maintain 100% pass rate
- **Note**: Many modules archived, remaining tests focused on production code

### 7. CLI Tests
- **Issue**: Limited CLI test coverage
- **Action**: Add tests for critical CLI functions

---

## LOW Priority (Backlog)

### 8. Remaining Linting
- Errors reduced from 865 to ~700
- Focus: line length, unused imports

### 9. SQLite Cache Investigation
- **Issue**: Cache disabled due to WAL file growth (52GB)
- **Action**: Investigate WAL checkpoint, consider alternatives

### 10. IBKR Connector Tests
- **Issue**: No unit tests for `ibkr/connector.py`
- **Challenge**: Requires mock TWS/Gateway

### 11. RiskMonitor Tests Update
- **File**: `tests/test_risk.py`
- **Issue**: 24 tests skipped (API changed)
- **Action**: Update tests or remove if deprecated

---

## Quick Reference - Severity

| Severity | Definition | SLA |
|----------|------------|-----|
| CRITICAL | System crash, data loss | Immediate |
| HIGH | Incorrect behavior, money loss | This sprint |
| MEDIUM | Degraded functionality | This month |
| LOW | Style, optimization | Backlog |

---

## Architecture Notes (2026-02-05)

- **V4 is Primary**: All trading uses `paper_trader_v4.py`
- **5 Portfolios**: CON, HYB, SMART, CARVER, MAX
- **79 Symbols**: US, EU, Asia, Emerging, Crypto
- **Single Source of Truth**: `src/core/types.py` for Position/Trade
- **No sys.path.insert**: Use `pip install -e .`
