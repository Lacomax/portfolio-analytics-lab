# Trading Bot - TODO & Backlog

**Updated**: 2026-02-08 - v3.37.0, test expansion + backtest audit
**Last Major Work**: 123 new tests (1,632 total), backtest V2 parity audit, legacy IB archived

---

## Completed Since Last Update

### ✅ IB Live as 6th Portfolio (v3.36.0, 2026-02-07)
- `/status`, `/metrics`, `/daily` show IB as full 6th column
- Removed `/ib` command, deleted `commands_ib.py`
- `_build_ib_portfolio_data()` adapter for `_calc_portfolio_stats()` reuse

### ✅ HYBRID Dynamic R:R (v3.35.2, 2026-02-07)
- Crypto path = MAX strategy (R:R 2.0/1.5/1.2)
- Stocks path = VIX-based dynamic R:R (2.0/1.7/1.4)
- `HybridStockConfig` dataclass added

### ✅ God File Decomposition (v3.34.2, 2026-02-06)
- `paper_trader_v4.py`: 4,100 → 961 LOC (6 modules in `src/paper_trading/`)
- `telegram_daemon.py`: 5,100 → 2,098 LOC (7 modules in `src/telegram/`)

### ✅ IB Live V4 (v3.30-v3.32, 2026-02-06)
- 3-layer stop protection (L1/L2/L3), OrderMonitor, IBPositionBridge
- Full signal scanning, Telegram notifications, kill switch
- `--close-all` and `--reset` commands
- Supersedes legacy `paper_trader_ib_live.py`

### ✅ Dashboard Phase 1-4 (v3.33+)
- 6 tabs: Overview, Positions, Trades, Signals, Risk, Analytics
- Trade filtering by portfolio/region/outcome, CSV export
- Win rate heatmaps, portfolio heat, Sharpe/MaxDD visualization

### ✅ Config Dataclasses - All Complete (v3.35.2)
- `SmartConfig`, `CarverConfig`, `CooldownConfig`, `CryptoConfig`, `HybridStockConfig`
- Plus: `PositionConfig`, `TimingConfig`, `ConstantsConfig`, `RiskConfig`, `VixThresholdsConfig`

### ✅ CLI Exit Codes (v3.28+)
- All CLI scripts (`stats.py`, `status.py`, `scan.py`, `symbols.py`, `trade.py`) have proper exit codes

### ✅ Test Expansion (v3.37.0, 2026-02-08)
- **1,632 tests** (+123 new), 0 failures
- `test_entry_filters_dynamic_rr.py` (41 tests) — HYBRID/MAX dynamic R:R, VIX boundaries
- `test_hybrid_fetcher.py` (28 tests) — RateLimiter, _period_to_days, _clean_bad_ticks, fetch routing
- `test_ibkr_connector.py` (33 tests) — AccountInfo, events, reconnect, contracts, heartbeat
- `test_cli_tools.py` (21 tests) — classify_symbol, calc_stats, TOOLS structure

### ✅ Legacy IB Archived (v3.37.0, 2026-02-08)
- `paper_trader_ib_live.py` → `archive/ib_live_legacy_2026-02-07/`
- Tests and config moved to archive too

### ✅ Backtest V2 Parity Audit (v3.37.0, 2026-02-08)
- Full parity report: `findings/BACKTEST_V2_PARITY_REPORT.md`
- 6/14 features match, 4 CRITICAL gaps identified (dynamic R:R, signal-aware trailing, circuit breakers)

### ✅ Test Coverage (v3.35.0)
- **1,593 tests**, 0 failures, 0 skipped
- Circuit breaker (842 LOC), market hours (632 LOC), notification queue (920 LOC), config parity (604 LOC)

### ✅ RiskMonitor Tests (v3.29+)
- 38 active tests in `test_risk_analytics.py`, 0 skipped

### ✅ Previous completions
- MAX Portfolio (v3.29.0) — CPCV-optimized 5th portfolio
- CPCV Optimizer (v3.25.0) — 864-combo sweep in ~10 min
- V3 Archived (v3.28.13) — V4 primary, V3 in archive/
- IB Live Unit Tests (v3.28.12) — 84 tests
- Division Guards (v3.28.11) — 7 fixes across 6 files
- Bare Except Cleanup (v3.26.2) — 11 E722 fixes
- Silent Exception Handlers (v3.28.0) — 34+ handlers now log
- Correlation Flags (v3.29.12) — parallel pre-fetch
- /metrics Enhancement (v3.29.13) — Sortino, MaxDD, Recovery Factor

---

## HIGH Priority (Next Sprint)

### 1. Backtest V2 - Implement Parity Fixes
- **File**: `backtests/backtest_production_v2.py`
- **Status**: Parity audit completed (see `findings/BACKTEST_V2_PARITY_REPORT.md`)
- **4 CRITICAL gaps**:
  - Add dynamic R:R for HYBRID (VIX-based 2.0/1.5/1.2 crypto, 2.0/1.7/1.4 stocks)
  - Add dynamic R:R for MAX (VIX-based per asset class)
  - Fix signal-aware trailing (bar-based → time-based, add V2 hold logic)
  - Add circuit breakers (VIX halt, portfolio heat, daily loss)
- **4 DIFFERENT items**: Tiered trailing (hardcoded), EOD close (approximate), breakeven (static), MAX time exit (missing profit condition)

---

## LOW Priority (Backlog)

### 6. Remaining Linting
- Errors reduced from 865 to ~700
- Focus: line length, unused imports

### 7. SQLite Cache WAL Growth
- **Issue**: WAL file grew to 52GB before being disabled
- **Action**: Investigate WAL checkpoint strategy, consider periodic cleanup
- **Note**: `src/persistence/market_data_store.py` is active, used selectively by V4

### 8. CPCV Re-run (Quarterly)
- **Last run**: 2026-01-27 (22 symbols, 10,368 combos)
- **Next due**: ~2026-04-27
- **Note**: IS/OOS ratio 3.81 (overfitting risk) but 89% consistency

---

## Quick Reference - Severity

| Severity | Definition | SLA |
|----------|------------|-----|
| CRITICAL | System crash, data loss | Immediate |
| HIGH | Incorrect behavior, money loss | This sprint |
| MEDIUM | Degraded functionality | This month |
| LOW | Style, optimization | Backlog |

---

## Architecture Notes (2026-02-08)

- **V4 is Primary**: All trading uses `paper_trader_v4.py`
- **5 Paper Portfolios**: CON, HYB, SMART, CARVER, MAX
- **IB Live V4**: Visible as 6th portfolio in Telegram commands
- **79 Symbols**: US, EU, Asia, Emerging, Crypto
- **1,632 Tests**: 0 failures, 0 skipped
- **Single Source of Truth**: `src/core/types.py` for Position/Trade
- **No sys.path.insert**: Use `pip install -e .`
- **Legacy IB Archived**: `paper_trader_ib_live.py` in `archive/ib_live_legacy_2026-02-07/`
