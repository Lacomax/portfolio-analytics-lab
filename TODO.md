# Trading Bot - TODO & Backlog

**Updated**: 2026-02-19 — v3.62.0

---

## Brainstorming Reconciliation (Feb 2026)

The original 7-area brainstorming list from early in the project has been reconciled against the current state (v3.62.0, 3,172 tests, 154 symbols, IB Live operational). Items are either marked done, migrated to the backlog below, or explicitly removed with rationale.

| # | Original Area | Status | Where It Landed |
|---|---------------|--------|-----------------|
| 1 | Base de Datos Local (SQLite OHLCV + trades) | **70% done** | Parquet TTL cache = primary data store. SQLite OHLCV store is dead code (52GB WAL). Trade state still in JSON. → **V4-DB** |
| 2 | Mejoras Backtesting (walk-forward, VectorBT) | **85% done** | CPCV 5-fold + NSGA-II optimizer + TCA + ~750x optimizer speedup. Signal degradation curves deferred. → **BT-1, BT-2, BT-3** |
| 3 | Investigación Reddit (sentiment, alt data) | **N/A** | Research activity, not a code feature. Removed from roadmap. |
| 4 | Integración IB TWS (live trading) | **95% done** | IB Live V4 fully operational (3-layer stops, futures, CFDs, crypto). Missing: multi-portfolio, limit orders. → **IB-1, IB-2, IB-3** |
| 5 | Optimización Código (indicators, profiling) | **60% done** | Indicator optimizer 750x speedup done (v3.62.0). Async scanner pending. Dead SQLite code to remove. → **V4-ASYNC, CQ-1** |
| 6 | Roadmap Futuro (dashboard, CI/CD, cloud) | **60% done** | Dashboard + Telegram exist. CI/CD pending. Cloud deferred, REST API not needed. → **V4-CICD** |
| 7 | PPTX Arquitectura (architecture diagram) | **Deferred** | `docs/` folder is comprehensive (portfolios.md, configuration.md, BUG_PREVENTION.md). Not needed. |

---

## Next Sprint — v3.63 (IB Live Polish + Signals)

**Goal**: Reduce execution friction, enhance signal quality, fix edge cases before data collection.

| ID | Priority | Description |
|----|----------|-------------|
| IB-1 | HIGH | **Limit Orders with 60s Timeout + MKT Fallback** — Zero-slippage entry attempt. Modify `src/ib_live/entry_executor.py` to place LMT at mid-price, wait 60s, cancel + replace with MKT if unfilled. Reddit data confirms 4x slippage reduction ($0.15→$0.04 avg). ~150 LOC. |
| IB-2 | HIGH | **Skip Reconciliation Import if Market Closed** — `src/ib_live/reconciliation.py` imports positions after EOD (e.g. TIT.MI at 17:40, .MI closes 17:30). Position enters CLOSING but can't fill until next open. Fix: check `is_market_open()` before importing. ~20 LOC. |
| SIG-1 | MEDIUM | **IBS Mean Reversion Indicator** — Add `IBS = (Close - Low) / (High - Low)` as signal component. Reddit research: Sharpe 2.11 over 25yr combined with Bollinger Bands. When IBS < 0.2, next day strongly bullish; IBS > 0.8, bearish. Add to `src/signals/unified_scorer.py` as ±10 modifier. ~50 LOC. |
| SIG-2 | MEDIUM | **VIX > 25 Soft Score Penalty** — Currently VIX > 35 = hard halt (circuit breaker). Add graduated penalty: VIX 25-30 → score -10, VIX 30-35 → score -20. Reddit data: 9,000+ trades show entries during VIX > 25 less profitable. Add to `src/core/entry_filters.py`. ~10 LOC. |
| SIG-3 | MEDIUM | **Credit Spreads HYG/LQD in Macro Scorer** — HYG-LQD spread is a leading risk-off indicator (detects credit stress 1-3 days before VIX reacts). Add to `src/signals/macro_scorer.py` as z-score component alongside existing BHP+copper+VIX. ~30 LOC. |
| FX-1 | LOW | **Forex JPY Detection Fix** — `calculate_forex_size()` uses `endswith("JPY")` which fails for `"USDJPY-FX"`. Fix in `src/core/position_sizer.py`. Also investigate forex signal scorer R:R (0.28-0.40, below 1.2 minimum) — may need separate scoring params. |

---

## v3.64 — Cleanup Sprint

| ID | Priority | Description |
|----|----------|-------------|
| CQ-1 | MEDIUM | **Delete Dead SQLite Code** — `src/persistence/market_data_store.py` (~600 LOC) is dead code. WAL grew to 52GB before being disabled. Parquet TTL cache replaced it. Delete module + any imports + test file. |
| CQ-2 | LOW | **Migrate `json.load` → `safe_read_json`** — `daemon_watchdog.py` (5+ places), `src/utils/watchlist.py:53`, multiple `cli/` files. Ensures atomic reads + error handling. |
| CQ-3 | LOW | **hybrid_fetcher.py Test Coverage → 80%+** — Currently 32%. Mock-based tests for fetch paths, error handling, caching. ~300 LOC test file. |

---

## v4.0.0 Backlog — 4 Architectural Pillars

v4.0.0 is NOT a rewrite. It's 4 targeted upgrades that remove the biggest technical debt. Target: May-August 2026 (after 3 months of IB Live data collection).

| ID | Pillar | Description | Effort | Depends On |
|----|--------|-------------|--------|------------|
| V4-DB | **SQLite Trade Database** | Replace JSON state files with SQLite. JSON is fragile, un-queryable, causes backup file spam. Follow `signal_store.py` pattern (already uses SQLite). Schema: positions, trades, snapshots, decisions. Migration script for existing JSON data. | 2-3 days | — |
| V4-ASYNC | **Async Scanner** | 154 symbols x synchronous Yahoo = 5-8 min cycles. Refactor `HybridFetcher.fetch_batch` to use `asyncio.gather`. Cuts scan time to ~1 min. ~200 LOC + 30 tests. | 2 days | — |
| V4-MULTI | **Multi-Portfolio IB Live** | Currently runs 1 of 5 portfolios, wasting 80% of validated signals. Run 2-3 portfolios concurrently with shared IB connection. Requires trade database (V4-DB) for cross-portfolio position tracking. | 3-4 days | V4-DB |
| V4-CICD | **CI/CD Pipeline** | 3,172 tests with no automated gate. GitHub Actions: run `pytest` + `ruff` + `pyright` on push/PR. Badge in README. Can run in parallel with V4-DB. | 1 day | — |

### Execution Order
1. **V4-DB** + **V4-CICD** (parallel, week 1-2)
2. **V4-ASYNC** (week 3-4)
3. **V4-MULTI** (week 5-6, depends on V4-DB)

---

## Low Priority / Future

| ID | Description |
|----|-------------|
| LAYER-A1 | **Dynamic Pearson Correlation in Backtest** — Compute actual pairwise correlation from OHLCV instead of hardcoded `CORRELATED_PAIRS`. ~50 LOC + numpy. High effort, low marginal impact over static pairs. |
| LAYER-A2 | **Market Hours Enforcement in Backtest** — Port calendar logic to `unified_engine.py` (currently only `calendar_blocked` flag). Large effort, low impact since Yahoo data is mostly during market hours. |
| BT-1 | **Signal Degradation Curves** — Track how signal quality decays over time. Plot score vs time-to-entry for CPCV backtests. Useful for optimizing scan frequency. |
| BT-2 | **Enhanced ORB + Fair Value Gap** — Add FVG detection to signal scoring + volume profile confirmation. Impact: +3-5% win rate. |
| BT-3 | **Multi-Timeframe Activation** — Currently disabled in config.yaml. Validate reduces false entries (-15-20%). |
| IB-3 | **Regime-Based Portfolio Rotation** — Auto-select IB portfolio based on market regime (CARVER in bear, MAX in bull). Requires V4-MULTI. |
| DASH-1 | **Chart X-axis CET Timestamps** — Dashboard charts show UTC. Convert to CET for European user. |

---

## Maintenance Tasks (Recurring)

| Task | Frequency | Next Due |
|------|-----------|----------|
| CPCV Re-run | Quarterly | ~2026-05-15 |
| Symbol Validation | Monthly | `python scripts/weekly_symbol_validator.py` |
| Config Parameter Review | Monthly | If alpha decaying per /metrics |
| Docs/CHANGELOG Update | Per release | — |

---

## Done (Recent)

| ID | Description | Version |
|----|-------------|---------|
| — | Indicator optimizer ~750x speedup: 3-layer IndicatorCache + _score_at_bar() + multiprocessing | v3.62.0 |
| — | Cross-asset macro scorer (AUDUSD-FX: BHP+copper+VIX ±20) | v3.61.0 |
| — | NSGA-II indicator optimizer (8 markets × 9 params × 3 objectives) | v3.60.0 |
| — | IB Live: EOD close+orphan race fix, Yahoo batch filter, partial exit int() | v3.59.4 |
| — | IB Live: MiFID II tick size, orphan recovery loop fix, reconnect async | v3.59.2 |
| — | Dashboard: thread-safety, chart data JSON, heatmap filter, signal multi-filters | v3.59.1 |
| — | Telegram column compaction, OHLCV parquet cache with TTL, watchlist cleanup | v3.59.0 |
| — | God-file decomposition: paper_trader (4100→961), config (2747→package), ib_live (4003→1155), telegram (5100→2098) | v3.34-v3.48 |
| — | CPCV backtest engine (5-fold, 80K combos, incremental metrics) | v3.52-v3.54 |
| — | IB Live V4: 3-layer stops, futures, CFDs, crypto software stops, fill confirmation | v3.39-v3.50 |
| — | 3,172 tests passing, ruff/mypy/pyright all zero errors | v3.62.0 |

---

## Removed from Backlog

| Item | Reason |
|------|--------|
| **Order Book Depth Checks (Crypto)** | IB crypto API does not expose order book depth. IB crypto volume is sufficient for $10K positions. |
| **Pairs Trading / Cointegration** | Requires co-integrated pair universe and separate execution logic. Too complex for current scale ($10K). |
| **VectorBT Migration** | 40-min CPCV runtime is acceptable. VectorBT adds complexity for marginal speedup. |
| **REST API** | Not needed on localhost. Dashboard + Telegram cover all monitoring needs. Revisit only if remote monitoring needed beyond Telegram. |
| **Cloud/VPS Deployment** | Laptop works. IB TWS requires local GUI. Revisit only if running 24/7 becomes necessary. |
| **TA-Lib Custom Indicators** | Profile first. No evidence current indicators are a bottleneck. |
| **Event-Driven Architecture** | Over-engineering for swing trading with 5-min scan cycles. |
| **Reddit/Sentiment Analysis** | Research activity, not a code feature. Edge eroded by HFT. |
| **PPTX Architecture Diagram** | `docs/` folder is comprehensive. Not worth maintaining a separate presentation. |
| **QuantConnect Migration** | IB Live V4 is the live trading platform (direct IB API). |
| **Walk-Forward Validation** | CPCV provides equivalent validation. |
| **CSCV Validation** | CPCV already implements combinatorial purged cross-validation. |
| **Streamlit Dashboard** | Replaced by static HTML dashboard with AJAX. |
| **VWAP/TWAP Execution** | Overkill for $10K portfolio with micro positions. |
| **Funding Rate Arbitrage** | Requires separate exchange accounts (Binance/Bybit), not IB-compatible. |
