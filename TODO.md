# Trading Bot - TODO & Backlog

**Updated**: 2026-02-16 - v3.56.2
**Last Major Work**: Layer A complete (10/12), CPCV 2026-02-15 optimal params, IB 3-tier data, static HTML dashboard
**Source**: Pre-deployment audit v3.46.0 + Deep Audit v4/v5 + Backlog Resolution Sprint + CPCV sessions

---

## Completed Recently

### v3.56.2 — Project Improvements (2026-02-16)
- **Block A**: IB 3-tier data fallback (`ib_data_fetcher.py` + `contract_mapper.py`) — fixes: `ib_insync`→`ib_async`, missing `fetch()`, 9 emerging market exchanges
- **Block B**: MET-FUT reclassified from crypto pool to futures pool (entry_filters, scanner, unified_engine)
- **Block C**: Portfolio mismatch warning at IB startup + max_crypto_weekend=0 (EU parity)
- **Block D**: Dashboard AJAX refresh, persistent filters, candlestick z-order, PnL on portfolio buttons
- **Block E**: Streamlit dashboard deleted (dead code)
- **IB holiday detection**: Parity with paper trader calendar checks
- **CPCV 2026-02-15 params**: Applied across config.yaml + trading_config.py + tests

### v3.56.1 — Per-Market Exit Overrides (2026-02-15)
- CPCV-driven per-market overrides (HYBRID futures: tighter trail, earlier partials, tighter stop floor)
- Staged CPCV 2026-02-15 optimal parameters applied

### v3.55.3 — Backtest Sequential Processing Fixes (2026-02-14)
- 4 critical sequential-processing bugs (cooldown contamination, R:R hardcoded, stop/target hardcoded, drawdown saturation)
- Result: 0 stock/futures/CFD trades → 1,970-3,024 multi-asset trades

### v3.55.0-v3.55.2 — A++ Push + IB Currency (2026-02-14)
- +165 tests (IB executors 97, telegram commands 52, hybrid fetcher 15)
- Docs expanded (portfolios.md, configuration.md +711 LOC)
- CFD EOD close fix, IB currency consistency (CLOSING double-conversion, `get_usd_to_native()`)
- Dashboard: 7 UX improvements (chart scaling, entry date, R:R, signals sorting)

### Earlier (v3.48.0-v3.54.x)
- God file decompositions: config.py, ib_live_v4.py, paper_trader_v4.py, telegram_daemon.py
- CPCV multi-portfolio optimizer (5 portfolios, 80K+ combos, staged cross-symbol engine)
- Unified backtest engine (`unified_engine.py`) — production-accurate simulation
- Per-strategy config overrides (ER, partial_exit_pct, tier1_profit_pct)
- Futures/forex/CFD registries, auto-roll, margin-based sizing
- TCA, VaR/CVaR, intra-cycle correlation

---

## Remaining Backlog

### Backtest/CPCV Improvements (from Layer A analysis)

| ID | Priority | Description |
|----|----------|-------------|
| LAYER-A1 | LOW | **Dynamic Pearson Correlation in Unified Engine** — Compute actual pairwise correlation from OHLCV instead of hardcoded `CORRELATED_PAIRS`. ~50 LOC + numpy. High effort, low marginal impact over static pairs. |
| LAYER-A2 | LOW | **Market Hours Enforcement in Backtest** — Port calendar logic to `unified_engine.py` (currently only `calendar_blocked` flag). Large effort, low impact since Yahoo data is mostly during market hours. |

### LOW Priority (from v3.50.0 Deep Audit)

| ID | Status | Description |
|----|--------|-------------|
| ~~LOW-B1~~ | WON'T-FIX | HYBRID crypto duplicates MAX — intentional for clarity, shared extraction adds coupling |
| ~~LOW-B2~~ | DONE | Breakeven docs — expanded in `docs/configuration.md` (v3.55.0) |
| ~~LOW-B3~~ | DONE | Backtest sizing parity — unified_engine.py uses production margin-based sizing |
| LOW-B4 | OPEN | `daemon_watchdog.py` uses direct `json.load` in 5+ places — migrate to `safe_read_json` |
| ~~LOW-B5~~ | DONE | entry_pipeline.py tests — 84 tests (v3.51.0) |
| ~~LOW-B6~~ | DONE | exit_pipeline.py tests — 52 tests (v3.51.0) |
| LOW-B7 | OPEN | `src/utils/watchlist.py:53` uses direct `json.load` — migrate to `safe_read_json` |
| LOW-B8 | OPEN | Multiple cli/ files use direct `json.load` for watchlist reading |
| LOW-B9 | WON'T-FIX | Backtest files use direct `json.dump` — non-production, low risk |
| LOW-B10 | WON'T-FIX | notification_queue.py / state_manager.py — already use FileLock |

### Won't Fix / Acceptable (from v3.48.9)

| ID | Reason |
|----|--------|
| LOW-04 | Two RateLimiters serve different strategies (token-bucket vs per-minute) |
| LOW-05 | IBKR exception hierarchy pre-defined for completeness |
| LOW-06/07 | Defensive fallback values in commission.py (low risk) |
| LOW-10/11 | Theoretical edge cases, never occur in practice |
| LOW-13 | Intentional migration placeholder in state_manager.py |
| LOW-15 | Scanner `min(equity)` is intentionally conservative |
| LOW-16 | Signal dict mutation is intentional (noted in comments) |
| LOW-17 | Config threshold prevents zero partial exit |

---

## Feature Backlog

### IB Live Enhancements
- **Async Scanner**: Concurrent symbol fetching via `asyncio.gather` (~200 LOC)
- **Limit Orders with Timeout**: Zero-slippage entry, 60s timeout, MKT fallback (~1 day)

### Test Coverage
- `hybrid_fetcher.py` (32%): mock-based tests (~300 LOC)

### CPCV Re-run (Quarterly)
- **Last run**: 2026-02-15 (102 symbols, 5-fold, staged cross-symbol engine)
- **Next due**: ~2026-05-15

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
| LOW | 38 | 27 | 11 (4 won't-fix + 5 open + 2 Layer-A deferred) |
| **Total** | **73** | **60** | **13** |

---

## Architecture Notes (2026-02-16)

- **Version**: v3.56.2
- **V4 is Primary**: All trading uses `paper_trader_v4.py`
- **5 Paper Portfolios**: CON, HYB, SMART, CARVER, MAX
- **IB Live V4**: 6th portfolio, full instrument parity, 3-tier data fallback (IB→Delayed→Yahoo)
- **102 Symbols**: US, EU, Asia, Emerging, Crypto, 11 Futures, 4 Forex, 10 CFD Indices
- **2,961 Tests**: 0 failures, 0 skipped
- **Type Checking**: ruff 0, mypy 0, pyright 0
- **CPCV**: Multi-portfolio (5), staged cross-symbol engine, bootstrap CIs, adaptive overfit
- **Backtest**: Unified engine (`unified_engine.py`) — production-accurate simulation
- **Dashboard**: Static HTML with AJAX refresh (`scripts/serve_dashboard.py`)
- **God Files Remaining**: None
