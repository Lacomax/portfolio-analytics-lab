# Trading Bot - TODO & Backlog

**Updated**: 2026-02-11 - v3.46.0
**Last Major Work**: Pre-deployment validation (4-agent audit), 29 fixes (5 CRITICAL, 10 HIGH, 14 MEDIUM)
**Source**: Pre-deployment audit v3.46.0 + Deep Audit v4 findings

---

## Completed Recently

### v3.45.2 — Deep Audit v4 (2026-02-10)
- IB partial exit: `wait_for_fill()` before state mutation (Bug Prevention #27)
- IB position limits: count all 8 instrument types (futures/forex/CFDs)
- IB cash checks + exit cash: margin-aware for CFDs and futures
- CORRELATED_PAIRS hardcoded check before statistical correlation
- Portfolio serialization: `contract_month` + `margin_cost` fields roundtrip
- Futures `max_hold_hours` config-driven (was hardcoded 48)
- IB `/status` GROSS P&L consistent with paper portfolios
- IB watchlist loads `validated_cfds_4h`, EOD/sector/calendar exempt derivatives
- Dead ibkr modules archived (`data_feed.py`, `positions.py`)
- Dead `TradeAnalytics` references removed (scheduler + daemon)
- OrderMonitor death + kill switch: one-time Telegram notification
- ~15 silent `except: pass` replaced with logging
- `/calendar` operator precedence fix, `/slippage` includes IB trades
- 7 test assertions updated for config/type changes
- **2,322 tests passing, 0 failures**

### v3.45.0-v3.45.1 — CFD Index Trading + Margin Cash (2026-02-09)
- `CfdIndexSpec` in futures_registry.py (10 global index CFDs)
- `calculate_cfd_size()`, spread-based commission
- CFD/futures margin-based cash accounting (entry + exit + caps)
- 22 typed config dataclasses, 101 validated symbols

### v3.44.0-v3.44.7 — Futures/Forex + IB Fixes (2026-02-09)
- `src/core/futures_registry.py` (11 futures + 4 forex contract specs)
- `src/core/futures_roll.py` (generalized auto-roll, 4 expiry rules)
- Futures margin-based sizing, IB repriced orders retry
- Scanner loads futures/forex, `/signals` CME+FOREX sections

### Earlier Completions
- v3.42.0: TCA, VaR/CVaR, intra-cycle correlation, OHLCV validation
- v3.36.0: IB Live as 6th portfolio in Telegram
- v3.35.2: HYBRID dynamic R:R, config dataclasses complete
- v3.34.2: God file decomposition (paper_trader 4100->961, telegram 5100->2098)
- v3.30-v3.32: IB Live V4 (3-layer stops, OrderMonitor, IBPositionBridge)
- v3.33+: Dashboard Phase 1-4 (6 tabs)
- v3.29.0: MAX Portfolio (CPCV-optimized)
- v3.25.0: CPCV Optimizer (864 combos in 10 min)

---

## CRITICAL — Architectural Refactors

### CRIT-1: Decompose `ib_live_v4.py` God File [Agent 04]
- **File**: `ib_live_v4.py` — 3,440 LOC, 1 class, 50 methods
- **Problem**: Contains scanning, entry, exit, IB order management, stop protection, state management, and main loop all in one class. NOT decomposed like `paper_trader_v4.py` (4,100 -> 961 LOC) or `telegram_daemon.py` (5,100 -> 2,098 LOC).
- **Fix**: Extract into `src/ib_trading/` package: `scanner.py`, `entry_pipeline.py`, `exit_pipeline.py`, `state_manager.py`, `stop_protection.py`. Share code with `src/paper_trading/` where possible.
- **Bonus**: Eliminates DUP-1 through DUP-4 in the process.
- **Effort**: Large (2-3 sprints)

### CRIT-2: Split `src/config.py` Monolith [Agent 04]
- **File**: `src/config.py` — 2,786 LOC, 69 dataclasses
- **Problem**: Single largest src/ file. Every config edit requires navigating a monolith.
- **Fix**: Split into sub-package: `src/config/position.py`, `src/config/risk.py`, `src/config/portfolio.py`, `src/config/backtest.py`, unified `Config` class in `src/config/__init__.py`.
- **Effort**: Large (1 sprint)

### CRIT-3: Duplicate `get_price_in_usd()` — Different Implementations [Agent 04]
- **Location 1**: `src/core/constants.py:168` — hardcoded `CURRENCY_TO_USD` dict
- **Location 2**: `src/utils/currency.py:149` — config-driven rates via `get_fx_rate()`
- **Problem**: Both actively exported. Same function name, different return values. Production uses `currency.py` but `constants.py` also exports it via `src/core/__init__.py`.
- **Fix**: Remove from `src/core/constants.py`, keep only `src/utils/currency.py` version. Update any callers.
- **Effort**: Small (30 min)

---

## HIGH — Duplication & Dead Code

### HIGH-1: `_calculate_atr()` Duplicated in 6+ Locations [Agent 04]
- `ib_live_v4.py:845`, `scanner.py:287`, `src/indicators/core.py`, 3 backtests
- **Fix**: Import from `src/indicators/core.atr()` everywhere. Need wrapper: `atr(df, period).iloc[-1]` for scalar return.
- **Effort**: Medium

### HIGH-2: `_calculate_efficiency_ratio()` Duplicated in 5+ Locations [Agent 04]
- `ib_live_v4.py:859`, `scanner.py:313`, 3 backtests
- **Fix**: Consolidate into `src/indicators/core.efficiency_ratio()`.
- **Effort**: Medium

### HIGH-3: `_get_timeframe()` Duplicated [Agent 04]
- `ib_live_v4.py:826` and `src/paper_trading/scanner.py:338` — identical logic
- **Fix**: Extract to `src/utils/timeframe.py` or `src/core/symbol_classifier.py`.
- **Effort**: Small

### HIGH-4: `_load_validated_symbols()` Duplicated [Agent 04]
- `ib_live_v4.py:728`, `paper_trader_v4.py:349`, `backtest_v4_parity.py:108`
- **Fix**: Extract to shared utility in `src/utils/watchlist.py`.
- **Effort**: Small

### HIGH-5: `v3_state_file` Variable Naming in Telegram [Agent 04]
- 10 occurrences in `telegram_daemon.py`, 5 in `src/telegram/`
- **Problem**: Variable named `v3_state_file` reads V4 data (`paper_trading_v4.json`). Misleading.
- **Fix**: Rename to `state_file` or `v4_state_file`.
- **Effort**: Small

### HIGH-6: 15+ Hardcoded State File Paths in Telegram [Agent 04]
- `paper_trading_v4.json` path constructed 6x in `telegram_daemon.py` + 9x in `src/telegram/`
- **Fix**: Use constant from `src/paper_trading/constants.py` (already defines `STATE_FILE`).
- **Effort**: Small

### HIGH-7: `src/risk/analytics.py` Dead in Production (706 LOC) [Agent 04]
- Contains `PositionSizer`, `RiskAnalyzer`, `RiskMetrics`, `RiskMonitor`, `TradeRecord`
- Only imported by `tests/test_risk_analytics.py`. `PositionSizer` duplicates `src/core/position_sizer.py`.
- **Fix**: Archive to `archive/` or integrate useful parts.
- **Effort**: Small

### HIGH-8: 3 Unused Indicator Modules (886 LOC) [Agent 04]
- `src/indicators/market_structure.py` (381 LOC)
- `src/indicators/opening_range.py` (317 LOC)
- `src/indicators/multi_timeframe.py` (188 LOC)
- All re-exported in `src/indicators/__init__.py` but only used by archived tests.
- **Fix**: Archive and remove from `__init__.py`.
- **Effort**: Small

---

## MEDIUM — Hardcoded Values, Dead Code, Validation

### MED-01: Case-Sensitive `data['Close']` in automation.py [Agent 03 MV-01]
- **File**: `src/utils/automation.py:49`
- **Problem**: Uses `data['Close']` without case normalization. If yfinance changes casing, adaptive ATR silently disabled (Bug Prevention #3).
- **Fix**: `close_col = "close" if "close" in data.columns else "Close"`
- **Effort**: Tiny

### MED-02: 6 Magic Numbers in Adaptive ATR [Agent 03 HC-02]
- **File**: `src/utils/automation.py:53-67`
- 5-day/20-day windows, vol_ratio thresholds (1.5/0.7), multiplier adjustments (1.3/0.85)
- **Fix**: Move to `config.yaml` adaptive ATR section.
- **Effort**: Small

### MED-03: VIX Thresholds Hardcoded in 2 Functions [Agent 03 HC-05]
- **File**: `src/core/entry_filters.py:606-611,888-893`
- `vix_level > 25` and `vix_level < 15` in both `_get_hybrid_dynamic_rr()` and `_get_dynamic_rr()`
- **Fix**: Move to config (VIX regime boundaries).
- **Effort**: Small

### MED-04: Forex pip_value Heuristic [Agent 03 MV-05]
- **File**: `src/core/position_sizer.py:264`
- Uses `pip_size >= 0.01` to detect JPY pairs. Could break with exotic pairs.
- **Fix**: Explicitly check for JPY suffix instead of pip_size as proxy.
- **Effort**: Tiny

### MED-05: `check_long_only()` Dead Code [Agent 03 DC-01]
- **File**: `src/core/entry_filters.py:114-124`
- Defined but never called anywhere. Docstring says "Currently NOT used".
- **Fix**: Remove or mark explicitly as utility for future use.
- **Effort**: Tiny

### MED-06: `create_config_watcher()` Factory Never Called [Agent 03 DC-02]
- **File**: `src/utils/automation.py:150-152`
- All callers construct `ConfigWatcher()` directly.
- **Fix**: Remove dead factory function.
- **Effort**: Tiny

### MED-07: `opening_range.py` Unused in Production [Agent 03 DC-05]
- **File**: `src/indicators/opening_range.py` (318 LOC)
- Only used by archived tests.
- **Fix**: Archive (covered by HIGH-8 above).

### MED-08: `market_structure.py` Unused in Production [Agent 03 DC-06]
- **File**: `src/indicators/market_structure.py` (381 LOC)
- Only used by archived tests.
- **Fix**: Archive (covered by HIGH-8 above).

### MED-09: No Schema for Shared JSON State Files [Agent 04 COUP-2]
- `paper_trading_v4.json`, `ib_live_v4.json`, `v4_signals.json`, `close_requests.json`
- If one daemon changes structure, the other breaks silently.
- **Fix**: Define schema or document expected structure.
- **Effort**: Medium

### MED-10: `pyproject.toml` Stale Ruff Rules [Agent 04 COUP-3]
- `"strategies/*" = ["SIM"]` — directory no longer exists
- `"paper_trader_ib_live.py" = ["E402"]` — file archived
- **Fix**: Remove stale entries.
- **Effort**: Tiny

### MED-11: `position_sizer.py` No Negative base_shares Guard [Agent 03 MV-03]
- **File**: `src/core/position_sizer.py:41-77`
- `calculate_smart_size` doesn't validate negative base_shares.
- **Fix**: Add `if base_shares <= 0: return 0.0` guard.
- **Effort**: Tiny

---

## LOW — Style, Minor Cleanup, Edge Cases

### LOW-01: `multi_timeframe.py` Unused in Production [Agent 03 DC-07]
- **File**: `src/indicators/multi_timeframe.py` (188 LOC)
- Covered by HIGH-8 archive task.

### LOW-02: Dead Expressions in `opening_range.py` [Agent 03 DC-08]
- **File**: `src/indicators/opening_range.py:189-190`
- `h[-1]` and `lo[-1]` standalone expressions, values discarded.

### LOW-03: `PositionValidator`/`ConfigValidator` Unused [Agent 03 DC-10]
- **File**: `src/utils/validation.py:250-433`
- Has tests but not imported by any production code.

### LOW-04: Duplicate `RateLimiter` Classes [Agent 03 DC-11]
- `src/utils/retry.py:198` (token-bucket) vs `src/market_data/hybrid_fetcher.py:66` (per-minute)
- Both active but could be consolidated.

### LOW-05: IBKR Exception Classes Partially Unused [Agent 03 DC-12]
- `ibkr/exceptions.py` — 6 exception classes defined but never raised/caught.
- Acceptable: exception hierarchies commonly pre-defined for completeness.

### LOW-06: Commission Fallback Values Hardcoded [Agent 03 HC-03]
- `src/core/commission.py:191,200` — forex/CFD fallbacks when registry fails.
- Low risk: registry should always have specs.

### LOW-07: Dynamic Breakeven Default Hardcoded [Agent 03 HC-04]
- `src/core/commission.py:293` — `return 0.75` fallback.
- Only triggers with invalid inputs (entry_price <= 0).

### LOW-08: Trailing Stop 2% Fallback [Agent 03 HC-06]
- `src/core/exit_engine.py:377` — `position.entry_price * 0.02` when ATR unavailable.
- May not be appropriate for all instruments.

### LOW-09: Partial Exit Fraction Hardcoded 0.5 [Agent 03 HC-07]
- `src/core/exit_engine.py:239` — SMART/CARVER/HYBRID use 50%, only MAX reads from config.
- **Fix**: Make configurable for all portfolios.

### LOW-10: Extreme Price Move Threshold Hardcoded [Agent 03 HC-09]
- `src/utils/validation.py:156` — `returns > 0.5` (50% threshold).
- Used only in OHLCVValidator, not trading decisions.

### LOW-11: Negative Shares/Price in Commission [Agent 03 MV-04]
- `src/core/commission.py:159-161` — Negative * negative = positive passes guard.
- Theoretical only, never occurs in practice.

### LOW-12: Transitive `logging` Import in src/core [Agent 04 PURITY-1]
- `src/core/symbol_classifier.py` imports from `src.utils.symbol_utils` which has `import logging`.
- No actual I/O occurs in re-exported functions.
- **Fix**: Move pure symbol sets directly into `symbol_classifier.py`.

### LOW-13: Commented-Out Migration Template [Agent 03 DC-13]
- `src/paper_trading/state_manager.py:222-225` — intentional placeholder.

### LOW-14: ATR=0 Trailing Stop Uses 2% Fallback [Pre-Deploy Audit v3.46.0]
- **File**: `src/core/exit_engine.py:376-377`
- For a $5000 MES entry with 5x multiplier, 2% fallback = $100 trail → $500 P&L swing.
- Reasonable but wider than intended for leveraged instruments.
- **Fix**: Consider multiplier-aware fallback: `entry_price * 0.02 / multiplier`.

### LOW-15: Scanner Uses min(equity) Across All Portfolios [Pre-Deploy Audit v3.46.0]
- **File**: `src/paper_trading/scanner.py:678-679`
- `min(p.get_equity() for p in self.portfolios.values())` — if one portfolio is down, ALL portfolios' sizing uses worst equity.
- Conservative (safer) but may cause missed entries in healthy portfolios.
- **Fix**: Use per-portfolio equity for sizing decisions.

### LOW-16: Signal Dict Mutation Across Portfolio Filters [Pre-Deploy Audit v3.46.0]
- **File**: `src/core/entry_filters.py` — `can_enter_smart()`, `can_enter_max()`, `can_enter_hybrid()` mutate signal dict (add `volume_ratio`)
- Same signal dict processed by multiple portfolios sequentially — mutation from first persists.
- Cosmetic, noted as "intentional" in comments.

### LOW-17: Partial Exit `partial_shares` Could Round to 0 for Tiny Crypto [Pre-Deploy Audit v3.46.0]
- **File**: `src/core/exit_engine.py:243`
- If `min_partial_exit_shares=0`, economically meaningless partial exits attempted.
- Current config has reasonable threshold, low risk.

### LOW-18: Forex pip_value Formula Threshold Fragile [Pre-Deploy Audit v3.46.0]
- **File**: `src/core/position_sizer.py:271`
- `pip_size >= 0.01` threshold identifies JPY pairs but could fail for exotic pairs with non-standard pip sizes.
- **Fix**: Explicitly check for JPY suffix instead of pip_size heuristic.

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
- `hybrid_fetcher.py` (32%): mock-based tests for fetch_data(), fallback, cache, batch, rate limiting (~300 LOC)
- `entry_filters.py` (68%): sector concentration, market hours, excluded symbols, edge cases (~200 LOC)

### CPCV Re-run (Quarterly)
- **Last run**: 2026-01-27 (22 symbols, 10,368 combos)
- **Next due**: ~2026-04-27
- IS/OOS ratio 3.81 (overfitting risk) but 89% consistency

### SQLite Cache WAL Growth
- WAL file grew to 52GB before being disabled
- Investigate WAL checkpoint strategy, periodic cleanup

---

## Quick Reference

| Severity | Count | Definition |
|----------|-------|------------|
| CRITICAL | 3 | Architectural debt, divergence risk |
| HIGH | 8 | Duplication, dead code (>100 LOC) |
| MEDIUM | 11 | Hardcoded values, missing validation, minor dead code |
| LOW | 13 | Style, edge cases, theoretical issues |
| **Total** | **35** | |

---

## Architecture Notes (2026-02-10)

- **Version**: v3.45.2 (Deep Audit v4 grade: A++)
- **V4 is Primary**: All trading uses `paper_trader_v4.py`
- **5 Paper Portfolios**: CON, HYB, SMART, CARVER, MAX
- **IB Live V4**: Visible as 6th portfolio, full instrument parity
- **101 Symbols**: US, EU, Asia, Emerging, Crypto, 11 Futures, 4 Forex, 10 CFD Indices
- **2,322 Tests**: 0 failures, 0 skipped
- **Single Source of Truth**: `src/core/types.py` for Position/Trade
- **God Files Remaining**: `ib_live_v4.py` (3,440 LOC), `src/config.py` (2,786 LOC)
- **Dead Code Remaining**: ~1,600 LOC (analytics.py + 3 indicator modules)
