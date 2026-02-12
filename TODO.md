# Trading Bot - TODO & Backlog

**Updated**: 2026-02-12 - v3.50.0
**Last Major Work**: Deep Audit v3.50.0 — 2 CRIT + 3 HIGH + 6 MED fixed, 10 LOW saved
**Source**: Pre-deployment audit v3.46.0 + Deep Audit v4 + Backlog Resolution Sprint + v3.48.9 Audit + v3.50.0 Audit

---

## Completed Recently

### v3.48.0 — God File Decompositions (2026-02-11)
- **CRIT-2**: Split `src/config.py` (2,747 LOC, 78 dataclasses) → `src/config/` package (6 files)
- **CRIT-1**: Decomposed `ib_live_v4.py` (4,003 LOC, 53 methods) → `src/ib_live/` package (11 modules) + thin orchestrator (1,155 LOC)
- 2,268 tests passing, ruff 0, backward-compatible imports

### v3.47.0 — Backlog Resolution Sprint (2026-02-11)

#### Dead Code & Deduplication
- **CRIT-3**: Removed duplicate `get_price_in_usd()` from `src/core/constants.py` — canonical version in `src/utils/currency.py`, re-exported via `src/core/__init__.py`
- **HIGH-1/2**: Consolidated ATR/ER into shared `atr_scalar()` and `efficiency_ratio_from_df()` in `src/indicators/core.py` — scanner + IB Live delegate
- **HIGH-3**: Extracted shared `get_timeframe()` to `src/utils/timeframe.py`
- **HIGH-4**: Extracted shared `load_validated_symbols()` to `src/utils/watchlist.py`
- **HIGH-7**: Archived `src/risk/analytics.py` (706 LOC) — dead in production
- **HIGH-8**: Archived 3 unused indicator modules (886 LOC): `market_structure.py`, `opening_range.py`, `multi_timeframe.py`
- **MED-05**: Removed dead `check_long_only()` from entry_filters.py
- **MED-06**: Removed dead `create_config_watcher()` from automation.py
- **MED-10**: Removed stale pyproject.toml ruff rules

#### Naming & Path Centralization
- **HIGH-5**: Renamed `v3_state_file` → `state_file` in all telegram modules
- **HIGH-6**: Replaced 18+ hardcoded state file paths with `STATE_FILE` constant

#### Safety & Bug Fixes
- **MED-03**: VIX thresholds parameterized in `_get_hybrid_dynamic_rr()` / `_get_dynamic_rr()`
- **MED-04/LOW-18**: Forex JPY detection uses explicit `symbol.endswith("JPY")` instead of `pip_size >= 0.01` heuristic
- **MED-11**: Added `base_shares <= 0` guard in `calculate_smart_size()`
- **LOW-08/14**: Trailing stop 2% fallback now multiplier-aware: `0.02 / (multiplier or 1.0)`
- **LOW-12**: Reversed `symbol_classifier.py` → `symbol_utils.py` dependency (purity fix)
- Fixed `efficiency_ratio()` flat market behavior: returns 0.5 (neutral) instead of 1.0

#### IB Live Bug Found & Fixed During Refactor
- `calculate_forex_size()` in ib_live_v4.py: wrong kwarg `entry_price=` (should be `price=`) and nonexistent `max_position_pct=` parameter

### v3.47.1 — Final Backlog Sweep (2026-02-11)
- **Bug #34**: Circuit breaker candidate heat used local-currency prices (GBp/EUR) as USD — AZN.L inflated heat by +6.6%
- **MED-02**: Adaptive ATR magic numbers → `config.yaml` (`AdaptiveAtrConfig` dataclass), fixed broken caller in exit_pipeline
- **MED-09**: JSON state file schema documentation in `docs/state_schemas.md`
- **LOW-03**: Removed unused `PositionValidator`/`ConfigValidator` from validation.py (184 LOC)
- **LOW-09**: Partial exit fraction configurable for all portfolios (`smart.partial_exit_fraction` in config.yaml)
- **LOW-15**: Won't-fix — scanner's `min(equity)` is intentionally conservative; futures/forex/CFDs/CARVER already use per-portfolio equity
- **Type checking**: ruff 0, mypy 0, pyright 0 across all files (60+ files fixed)
- **2,268 tests passing**, 0 failures

### v3.46.0-v3.46.1 — Pre-Deployment Validation (2026-02-11)
- 29 fixes (5 CRITICAL, 10 HIGH, 14 MEDIUM) for IB Live multi-asset readiness
- Yahoo stale data 3-layer defense (PriceFetcher date validation + scanner staleness + market guard)
- **2,290 tests passing, 0 failures**

### v3.45.0-v3.45.6 — CFD + Deep Audit (2026-02-09-10)
- CFD Index Trading, margin-aware cash, dual-cap sizing
- IB partial exit fill confirmation, position limits, serialization fixes

### Earlier Completions
- v3.44.x: Futures/forex registry, auto-roll, margin-based sizing
- v3.42.0: TCA, VaR/CVaR, intra-cycle correlation
- v3.36.0: IB Live as 6th Telegram portfolio
- v3.34.2: God file decomposition (paper_trader 4100→961, telegram 5100→2098)

---

## Remaining Backlog (from v3.48.9 Pre-Deploy Audit)

### LOW Priority (Non-Blocking)

All LOW-A issues resolved in v3.49.0:

| ID | Area | Resolution |
|----|------|------------|
| ~~LOW-A1~~ | position_sizer | Removed deprecated `eth_price` param from `calculate_futures_size()`, updated 3 test files |
| ~~LOW-A2~~ | core types | Added `get_roi_pct()` method (margin-aware ROI); `get_pnl_pct()` unchanged for CPCV compat |
| ~~LOW-A3~~ | paper_trading/constants | Lazy-loaded VIX multipliers via getter functions |
| ~~LOW-A4~~ | regime/market_regime | Lazy-loaded VIX multipliers via getter functions |
| ~~LOW-A5~~ | ib_live_v4 | Added `--import-positions` CLI flag for manual position import |
| ~~LOW-A6~~ | tests | Integration test for IB reconnect flow (9 tests in `test_ib_reconnect_integration.py`) |
| ~~LOW-A7~~ | ib_live/exit | MAX 48h stock / 24h crypto time-exit added to IB Live exit executor |
| ~~LOW-A8~~ | ib_live/scanner | Explicit `is_market_open()` guard in `check_io_entry_criteria()` |
| ~~LOW-A9~~ | daemon_watchdog | Status-aware heartbeat: 3x timeout for connecting/reconnecting states |
| ~~LOW-A10~~ | ib_live_v4 | Cached all 3 closures at init: `_place_stop_fn`, `_on_orphaned_order_fn`, `_on_ib_error_fn` |

### Won't Fix / Acceptable

| ID | Reason |
|----|--------|
| LOW-04 | Two RateLimiters serve different strategies (token-bucket vs per-minute) |
| LOW-05 | IBKR exception hierarchy pre-defined for completeness (standard practice) |
| LOW-06, LOW-07 | Defensive fallback values in commission.py (low risk) |
| LOW-10, LOW-11 | Theoretical edge cases, never occur in practice |
| LOW-13 | Intentional migration placeholder in state_manager.py |
| LOW-15 | Scanner `min(equity)` is intentionally conservative; margin instruments already per-portfolio |
| LOW-16 | Signal dict mutation is intentional (noted in comments) |
| LOW-17 | Config threshold prevents zero partial exit |

---

## Remaining Backlog (from v3.50.0 Deep Audit)

### LOW Priority (Non-Blocking)

| ID | Area | Description |
|----|------|-------------|
| LOW-B1 | entry_filters | HYBRID crypto path duplicates MAX logic — extract shared function (`entry_filters.py:666-709`) |
| LOW-B2 | docs | Breakeven thresholds vary per portfolio without clear documentation (MAX 1.25% vs default 0.75%) |
| LOW-B3 | backtests | Backtest/live sizing divergence for futures/forex/CFDs — `backtest_production_v2.py` may not use margin-based sizing |
| LOW-B4 | daemon_watchdog | Uses direct `json.load` in 5+ places (lines 669, 780, 945, 1079, 1123) — migrate to `safe_read_json` |
| LOW-B5 | tests | Missing test coverage for `entry_pipeline.py` public methods (`check_base_entry_criteria()`, `enter_position()`) |
| LOW-B6 | tests | Missing test coverage for `exit_pipeline.py` portfolio-specific exits (`check_max_exits()`, `check_hybrid_exits()`) |
| LOW-B7 | watchlist | `src/utils/watchlist.py:53` uses direct `json.load` — migrate to `safe_read_json` |
| LOW-B8 | cli | Multiple cli/ files use direct `json.load` for watchlist reading |
| LOW-B9 | backtests | 11 remaining backtest files still use direct `json.dump` (non-production, low risk) |
| LOW-B10 | safety | notification_queue.py and state_manager.py (downgraded from HIGH — already use FileLock) |

---

## Feature Backlog

### Async Scanner (Deferred)
- Reduce scan latency via concurrent symbol fetching
- Convert `HybridFetcher.fetch_batch` to `asyncio.gather`
- Estimated: ~200 LOC, 30 tests

### Walk-Forward Validation (Deferred)
- Reduce overfitting risk (IS/OOS ratio 3.81 for MAX portfolio)
- Rolling window backtest, parameter stability, automated refit alerts
- Estimated: ~400 LOC, 40 tests

### Test Coverage Expansion
- `hybrid_fetcher.py` (32%): mock-based tests (~300 LOC)
- `entry_filters.py` (68%): sector concentration, market hours, edge cases (~200 LOC)

### CPCV Re-run (Quarterly)
- **Last run**: 2026-01-27 (22 symbols, 10,368 combos)
- **Next due**: ~2026-04-27

### SQLite Cache WAL Growth
- WAL file grew to 52GB before being disabled
- Investigate WAL checkpoint strategy, periodic cleanup

---

## Quick Reference

| Severity | Original | Resolved | Remaining |
|----------|----------|----------|-----------|
| CRITICAL | 5 | 5 | 0 |
| HIGH | 11 | 11 | 0 |
| MEDIUM | 19 | 17 | 2 (by-design) |
| LOW | 38 | 20 | 18 (8 won't-fix + 10 LOW-B) |
| **Total** | **73** | **53** | **20** |

---

## Architecture Notes (2026-02-12)

- **Version**: v3.50.0 (Deep Audit: 2 CRIT + 3 HIGH + 6 MED fixed)
- **V4 is Primary**: All trading uses `paper_trader_v4.py`
- **5 Paper Portfolios**: CON, HYB, SMART, CARVER, MAX
- **IB Live V4**: Visible as 6th portfolio, full instrument parity
- **101 Symbols**: US, EU, Asia, Emerging, Crypto, 11 Futures, 4 Forex, 10 CFD Indices
- **2,277 Tests**: 0 failures, 0 skipped
- **Type Checking**: ruff 0, mypy 0, pyright 0
- **Single Source of Truth**: `src/core/types.py` for Position/Trade
- **God Files Remaining**: None (CRIT-1 + CRIT-2 completed v3.48.0)
- **Dead Code**: ~1,800 LOC archived this sprint (incl. validators)
- **New shared utilities**: `src/utils/timeframe.py`, `src/utils/watchlist.py`
- **New docs**: `docs/state_schemas.md` (JSON state file schemas)
