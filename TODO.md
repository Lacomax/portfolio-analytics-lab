# Trading Bot - TODO & Backlog

**Updated**: 2026-05-19 — v3.140.9

---

## Brainstorming Reconciliation (Feb 2026)

The original 7-area brainstorming list from early in the project has been reconciled against the current state (v3.140.9, 4,100+ tests, 424 symbols, IB Live operational with cold-start retry + Option B equity curve, V4-DB cutover complete). Items are either marked done, migrated to the backlog below, or explicitly removed with rationale.

| # | Original Area | Status | Where It Landed |
|---|---------------|--------|-----------------|
| 1 | Base de Datos Local (SQLite OHLCV + trades) | **99% done** | Parquet TTL cache = primary. Dead SQLite OHLCV store deleted (v3.64). `data/trading.db` DB-authoritative (v3.135.0 cutover 2026-04-27). Phase 3 (legacy JSON removal) gated on 7-day stabilization. → **V4-DB-P3A** |
| 2 | Mejoras Backtesting (walk-forward, VectorBT) | **90% done** | CPCV 5-fold + NSGA-II optimizer (20 params, Spearman+hit rate, vectorized, GPU) + TCA + ~750x optimizer speedup. Signal degradation curves deferred. → **BT-1, BT-2, BT-3** |
| 3 | Investigación Reddit (sentiment, alt data) | **N/A** | Research activity, not a code feature. Removed from roadmap. |
| 4 | Integración IB TWS (live trading) | **99% done** | Unified Executor (v3.103.0): paper_trader_v4 is sole decision engine, IB execution via `executor: paper | ib | both` per portfolio. `ib_live_v4.py` archived (v3.108.0). IB display parity across all Telegram commands (v3.115.0): multiplier, cash, entry price, /daily+/metrics IB column. Remaining: production validation + regime-based rotation. → **IB-3** |
| 5 | Optimización Código (indicators, profiling) | **85% done** | Indicator optimizer 750x speedup (v3.62.0) + vectorized scoring + L3 lazy cache + GPU support (v3.101.0). Dead SQLite code removed (v3.64). Test suite 3.6x faster (v3.73.0). Full strict linting (v3.79.0). Async scanner pending. → **V4-ASYNC** |
| 6 | Roadmap Futuro (dashboard, CI/CD, cloud) | **97% done** | Dashboard v2 (v3.76.0), CI/CD pipeline + strict linting (v3.78+v3.79), security audit (v3.81.0: 96 fixes). Cloud deferred. **V4-CICD DONE.** |
| 7 | PPTX Arquitectura (architecture diagram) | **Deferred** | `docs/` folder is comprehensive (portfolios.md, configuration.md, BUG_PREVENTION.md). Not needed. |

---

## Next Sprint — Unified Executor Validation (March-April 2026)

Validate unified executor in production. Focus on IB parity and data accumulation. IB display parity achieved (v3.115.0). Per-portfolio kill switches (v3.116.0). Forex quality + entry thresholds scaled (v3.116.1-v3.116.2). Futures expiry validator (v3.117.2). Mid-cycle heartbeat (v3.117.4). IB always visible when stale (v3.117.5). IB FAILED trades excluded from P&L/trades/metrics (v3.118.6). max_risk_at_stop_pct entry filter + CARVER futures stop_atr_minimum 2.5 + /positions IB fill_price (v3.119.0).

| Task | Frequency | Description |
|------|-----------|-------------|
| Unified executor validation | Daily | Run paper_trader_v4 with `executor: both` for CARVER, verify IB fills match paper |
| Paper vs IB parity | Weekly | Compare dual-tracked paper vs IB fill prices, commissions, and P&L |
| Slippage monitoring | Weekly | Compare actual slippage vs TCA model predictions (target: < 0.2%) |
| CPCV re-run | ~May 15 | Quarterly re-optimization with 3 months of new data |
| ~~Remove ib_live_v4.py fallback~~ | ~~v3.104.0~~ | **DONE** (v3.108.0): Archived to `archive/ib_live_v4.py` |

---

## v4.0.0 Backlog — 4 Architectural Pillars

v4.0.0 is NOT a rewrite. It's 4 targeted upgrades that remove the biggest technical debt. Target: May-August 2026 (after 3 months of IB Live data collection).

| ID | Pillar | Description | Effort | Depends On |
|----|--------|-------------|--------|------------|
| ~~V4-DB~~ | ~~**SQLite Trade Database**~~ | **DONE** (v3.134.0 Phase 1 + v3.135.0 Phase 2 + v3.135.1 stabilization). `data/trading.db` authoritative since cutover 2026-04-27 (drift=0). 5 latent bugs fixed 2026-04-28 (PRs #39/#41/#42/#43/#44). Legacy JSON dual-write shadow pending removal in Phase 3a (gated on 7-day stabilization + operator confirm). | — | — |
| V4-DB-P3A | **V4-DB Phase 3a (3-PR stack)** | **PR-A1 IN FLIGHT** as PR #62 (2026-05-05) — caller migrations: 5 JSON readers (cli/status, cli/stats, Telegram /status /positions /close paper, Dashboard /api/data) routed through `state_manager.load_state` + new `src/paper_trading/_legacy_adapters.py`. JSON dual-write still active — fully reversible. **PR-A2 (dual-write removal, ~-50 LOC)** gated on 7-day stable post-A1-merge. **PR-A3 (signal_store + legacy migration archival, ~-450 LOC)** gated on 7-day stable post-A2. Spec: `docs/superpowers/plans/2026-04-25-v4-db-phase3a.md`. | 7-14 days (gated) | V4-DB cutover stable |
| ~~Bug #4~~ | ~~**Auto-roll futures wiring restoration**~~ | **DONE** (v3.135.2, PR #46): `roll_days` 15→25 for cbot_grain (ZC/ZW) and cbot_soybean (ZS). Physical-deliverable contracts liquidated by IB ~5-7 days before first notice day; 15-day buffer was too short. New `roll_date` for ZC May 2026 = 2026-04-19 (was 2026-04-29, after TWS warning). Bug #203 captures the pattern. | — | — |
| V4-ASYNC | **Async Scanner** | 154 symbols x synchronous Yahoo = 5-8 min cycles. Refactor `HybridFetcher.fetch_batch` to use `asyncio.gather`. Cuts scan time to ~1 min. ~200 LOC + 30 tests. | 2 days | — |
| V4-MULTI | **Multi-Portfolio IB Live** | **Phase 1 DONE** (v3.103.0): Unified executor, `ib_live_v4.py` archived (v3.108.0), IB display parity (v3.115.0). Phase 2 remaining: concurrent IB execution across 2-3 portfolios with shared connection + cross-portfolio position tracking (requires V4-DB). | 1-2 days | V4-DB |
| ~~V4-CICD~~ | ~~**CI/CD Pipeline**~~ | **DONE** (v3.78.0 + v3.79.0): GitHub Actions 4 jobs (ruff, mypy --strict, pyright strict, pytest+coverage>=75%). Pre-commit 12 hooks. Ruff 28 rule groups. | — | — |

### Execution Order
1. ~~**V4-CICD**~~ DONE (v3.78.0 + v3.79.0)
2. ~~**V4-DB**~~ DONE (v3.134.0 + v3.135.0; Phase 3a cleanup pending)
3. **V4-ASYNC** (week 3-4)
4. **V4-MULTI** (week 5-6, depends on V4-DB)

---

## Low Priority / Future

| ID | Description |
|----|-------------|
| LAYER-A1 | **Dynamic Pearson Correlation in Backtest** — Compute actual pairwise correlation from OHLCV instead of hardcoded `CORRELATED_PAIRS`. ~50 LOC + numpy. High effort, low marginal impact over static pairs. |
| LAYER-A2 | **Market Hours Enforcement in Backtest** — Port calendar logic to `unified_engine.py` (currently only `calendar_blocked` flag). Large effort, low impact since Yahoo data is mostly during market hours. |
| BT-1 | **Signal Degradation Curves** — Track how signal quality decays over time. Plot score vs time-to-entry for CPCV backtests. Useful for optimizing scan frequency. |
| BT-2 | **Enhanced ORB + Fair Value Gap** — Add FVG detection to signal scoring + volume profile confirmation. Impact: +3-5% win rate. |
| BT-3 | **Multi-Timeframe Restoration** — Implementation was archived 2026-02-11 (zero production callers). Config block removed 2026-04-17. To activate, must: resurrect `archive/src_unused_2026-02-11/indicators/multi_timeframe.py`, wire into `unified_scorer.py`, add higher-TF OHLCV fetch path, 4-file config sync, CPCV validate. Effort: ~3-5 days, **NOT a quick win** (earlier TODO claim was stale). |
| IB-3 | **Regime-Based Portfolio Rotation** — Auto-select IB portfolio based on market regime (CARVER in bear, MAX in bull). Requires V4-MULTI. |
| ~~SEC-1~~ | ~~**Min Trail Distance Floor**~~ — **CLOSED 2026-04-17** (commit `804e0c6`): trail distance now floored at 5 bps of entry in `exit_engine._update_trailing_stop`. |
| ~~SEC-2~~ | ~~**OHLCV Cache Auto-Cleanup**~~ — **CLOSED 2026-04-17** (commit `bfaa94b`): `cleanup_lru()` auto-triggered every 100 `put()` calls. |
| ~~COV-1~~ | ~~**src/market_data/ coverage 48% → 75%**~~ — **CLOSED 2026-04-17**: measurement artifact (scope-limited). Actual package coverage is 75% via full test scope (hybrid_fetcher 94%, ohlcv_cache 80%, live_fetcher 17%). |
| ~~COV-2~~ | ~~**src/market_data/live_fetcher.py 17% → 70%**~~ — **CLOSED 2026-04-21** (commit `913ab86`): 37 tests added, module now ~85% covered. Part of coverage sprint Fase 1. |
| ~~COV-3~~ | ~~**Coverage sprint Fase 3**~~ — **CLOSED 2026-04-22**: 4 commits added (`c414772` commands_market helpers, `1700bc2` scanner helpers, `56e35e1` commands_analytics branches, `52e71e8` trading_calendar branches). Coverage 66% → 75.12% (+9.12pt). Did not reach 80% target; gap diffused across scanner full-pipeline + telegram async bodies + indicators/core. Gate recalibrated to `fail_under = 75` — see COV-4. |
| COV-4 | **Coverage 75 → 80%** — diffuse gap across `paper_trading/scanner.py` (412 LOC uncov, 29% — needs full-pipeline integration tests), `telegram/commands_market.py` (290 LOC, 63% — async command bodies), `indicators/core.py` (192 LOC, 26% — pure math, easy ROI), `paper_trading/exit_pipeline.py` (182 LOC, 66%), `ibkr/connector.py` (166 LOC, 64%), `regime/market_regime.py` (148 LOC, 65%). Estimated 1-2 sessions. Bump `fail_under` in `pyproject.toml` only after CI demonstrates new floor. |
| ~~DASH-1~~ | ~~**Chart X-axis CET Timestamps**~~ — **DONE** (v3.74.0): Dashboard client-side rendering rewrite includes CET timestamp handling. |

---

## Maintenance Tasks (Recurring)

| Task | Frequency | Next Due |
|------|-----------|----------|
| CPCV Re-run | Quarterly | ~2026-05-15 (skip `--market forex` — 12h for noise, OOS=+0.002, see v3.117.3) |
| Symbol Validation | Monthly | `python scripts/weekly_symbol_validator.py` |
| Config Parameter Review | Monthly | If alpha decaying per /metrics |
| Docs/CHANGELOG Update | Per release | — |

---

## Done (Recent)

| ID | Description | Version |
|----|-------------|---------|
| — | v3.140.0–9: IB observability + display coherence cluster. v3.140.0 ships `src/utils/system_probe.py`, `src/utils/tws_log_reader.py`, cold-start retry (`PaperTraderV4._maybe_retry_ib_init` — closes feedback_ibc_supervisor_startup_gap), and heartbeat enrichment (`disconnects_24h`, `downtime_today_s`, `tws_process_alive`, `tws_pid`, `port_open`, `disabled_since`, `last_disconnect_at`, `last_reconnect_at`). v3.140.1 ships `src/utils/ib_baseline.py` (StateStore `ib/baseline` first-observed NLV) + FX-correct unrealized sums in 3 `/status` sites (Bug #218). v3.140.2 wires baseline into dashboard. v3.140.3 fixes `fmtMoney` sign-on-negatives. v3.140.4–7 settle IB equity curve on Option B (CARVER snapshot shape + cumulative fee-delta + missed-trade-pnl offsets). v3.140.8 brings `/status` IB column under the same Option B formula. v3.140.9 fixes `"total_pnl"` → `"total"` key typo. New Bug patterns #217 (cold-start retry) and #218 (multi-currency sums + phantom baselines). | v3.140.9 |
| — | v3.138.0–1: Dashboard closed-equity overlay + real IB snapshots; reconcile fix (#216) excluding `IB_LIVE` from `check_cash_invariant()`. Drill-down view in dashboard equity chart shows dashed "closed" series alongside total + green/red floating fill. `IB_LIVE` rows now persisted to shared `snapshots` table every save cycle. | v3.138.1 |
| — | v3.137.0–18: IBC supervisor recovery (PR #57 — `src/utils/ibc_command.py` over loopback 7462), Error 1102 cooldown + state-tracker (PR #58), tech-debt cleanup (pyproject reconciled, scanner unsizeable drop). Bug patterns #209–#215. | v3.137.18 |
| — | v3.136.0: Post-cutover stabilization cluster (4 PRs). PR #53 (`fix(exit)`): three sub-bugs unified — calendar `t >= close_time` fallback removed, trail-stops gate equity-likes when market shut, IB close queue normalises Yahoo→IB before dedup; root-causes the SPM/VAR orphan incident; 17 new tests. PR #54 (`feat(risk)`): per-portfolio `daily_loss_limit_overrides` (HYBRID/CARVER/MAX → -5.0%, others -3.0%) so CARVER-sized swings stop tripping the SMART-calibrated cap; 5 new tests. PR #55 (`feat(trade-record)`): real IB commissions on Trade record when `ib_execution` carries them; estimator runs for decision time, accumulator stays paper for cash-management consistency; 4 new tests + 1 updated. PR #56 (`feat(calendar)`): `MARKET_HOLIDAYS_2026` table covering 12 markets — wired into `is_market_open` AND `should_close_for_eod`; URGENT for Friday 2026-05-01 Labour Day; 3 new tests. New Bug patterns #205-#208. | v3.136.0 |
| Bug #4 | v3.135.2: cbot_grain auto-roll fix (PR #46) — `roll_days` 15→25 for ZC-FUT/ZW-FUT/ZS-FUT to cover IB's first-notice-day liquidation window. IB nightly pause (04-07 CET API disconnect) DISABLED in `paper_trader_v4.py` (operator request) — connector-side cooldowns handle TWS reset window. 6 new tests. New Bug pattern #203. | v3.135.2 |
| — | v3.135.1: V4-DB stabilization day — 5 latent bugs fixed (PRs #39/#41/#42/#43/#44): IB cold-start backoff, PositionRow nullable coercion, main() DB wiring gap, event-source aggregate-only write, JSON shadow trades wipe from cutover gap. 3 operational recoveries (2 from auto-backup). Phase 3a T+7 reset to 2026-04-28. ~21 new tests. | v3.135.1 |
| — | v3.135.0: V4-DB Phase 2 — `data/trading.db` wired into paper_trader_v4, Telegram, dashboard, CLI. `scripts/cutover_v4db.py` + `scripts/backup_trading_db.py` + watchdog daily backup hook at ≥02:00. Bug #194 structurally fixed (raises `ValueError` instead of silent clip). `src/telegram/_db_helpers.py` extracted (PR #36). VaR monotonicity fix (PR #32). `_SignalAdapter` save-path fix (PR #37). ~130 new tests. DB cutover 2026-04-27: drift=0. | v3.135.0 |
| — | v3.134.0: V4-DB Phase 1 — `src/persistence/trading_db/` subpackage (8 repos + TradingDB facade + ReconcileService + migration runner + Hypothesis property tests). 99 new tests. No daemon wiring yet. | v3.134.0 |
| — | v3.133.2: Coverage sprint Fase 3 CLOSED (+110 tests, commands_market/scanner helpers + commands_analytics branches + trading_calendar branches). CI gate recalibrated 80 → 75 (pyproject.toml single source; landed 75.12%). COV-3 CLOSED, COV-4 OPEN. Bug #194 diagnostic: silent cash clip drains paper equity (HYB/MAX ~620€ gap observed, clip now logs full snapshot). Operational: HYB/MAX manually reset post-audit. | v3.133.2 |
| — | v3.133.1: Bug #193 TSE `lot_size=100` (IB error 461 on live 7267.T). Coverage sprint Fase 1+2 (+306 tests, 66% → ~73-74%). Bug #192 post-mortem (StateStore test pollution). StateStore atomic-write 3-retry (Windows WinError 5). | v3.133.1 |
| — | v3.133.0: StateStore migrations 6/7 namespaces (pause/breakers/cache/heartbeat/ipc_queue/signals) + portfolio C1 dual-write. Signal-scorer decomposition (IndicatorPipeline + pure helpers). +26 Hypothesis property tests. | v3.133.0 |
| — | v3.130.0: Audit cleanup complete (64 of 64 findings). IB executor hot-path (F016-F018, F037). market_regime cast(pd.Series) + signal_store _coerce_finite polish. | v3.130.0 |
| — | v3.129.0: Audit cleanup Phases 1–3b (37 of 64 findings). CRIT NaN-price bypass + 12 HIGH + 24 MED/LOW fixes. -9,209 LOC (archived 7 ib_live legacy modules + ParquetCache). | v3.129.0 |
| — | v3.125.0-v3.128.0: Auto-retry IB close requests + orphan auto-close, robust IB orphan lifecycle (retry-all + periodic reconciliation), TSE 100-share board lot, TWS reset main loop hang fix (5-min cooldown after Error 1100). | v3.128.0 |
| — | v3.120.0-v3.124.1: CBOT grain delivery cycles, forex trading disabled (IDEALPRO $25K min), 9 Monkey chaos test fixes (IB timeout, CFD sync, NaN guards), IB price/ADR unification, IB partial exit sync, calendar lunch display, 4-phase IB fill detection, HYBRID redesign (SMART entries + CARVER sizing). | v3.124.x |
| — | v3.119.0: max_risk_at_stop_pct: 5.0 entry filter (blocks trades risking >5% equity at stop, futures-multiplier aware). CARVER futures stop_atr_minimum: 2.5 market override. /positions IB shows fill_price instead of avg_cost/multiplier. Bug pattern #164. | v3.119.0 |
| — | v3.118.0-v3.118.6: Drawdown uses initial_capital reference (not peak equity ratchet). IB heartbeat preserves last-known data on disconnect. /status IB column key fix. IB FAILED trades excluded from P&L, trade counts, /daily, /metrics, /slippage, dashboard. | v3.118.6 |
| — | v3.117.0-v3.117.5: Drawdown override system (+15 tests), CBOT grain expiry fix + IB failure alerts (+5), futures expiry validator (+18), NSGA-II forex CPCV documented, mid-cycle heartbeat, IB always visible when stale. | v3.117.5 |
| — | v3.116.0-v3.116.2: Per-portfolio kill switches (emergency halt isolates one portfolio), forex quality thresholds (_classify_quality hook), forex min_score scaling (FOREX_MIN_SCORE_SCALE=0.5). +29 tests. | v3.116.2 |
| — | v3.115.0: 6 IB display bugs fixed — Trade multiplier persisted, /status IB cash+entry_price normalized, /positions IB enriched, /daily+/metrics IB column, /slippage display-time multiplier correction. | v3.115.0 |
| — | v3.114.6-v3.114.9: IB heartbeat when configured but disconnected, MAX stock thresholds relaxed (min_score 45->40, rr_high_vol 2.5->2.0), Telegram alerts on IB disconnect/reconnect/entry failure, IB heat+Sharpe in /status (was hardcoded to 0). | v3.114.9 |
| — | v3.114.0-v3.114.5: Deep Audit v8 (118 findings, 4 CRITs), IB direction inversion fix, flatten_position Yahoo->IB symbol mapping, _sync_ib_exit inside exit_position (all exit paths), Trade.ib_execution copied on exit, IB TCA slippage tracking. +26 tests. | v3.114.5 |
| — | v3.108.0-v3.113.1: Archive ib_live_v4.py, IB equity=gross_position_value, shared IB heartbeat module, IB cash includes realized P&L, IB connection re-verify before entry dispatch, NaN Position guards, VIX penalty direction fix, ensure_connected race fix. | v3.113.1 |
| — | v3.103.0: Unified Executor Architecture — paper_trader_v4 is sole decision engine, IB execution via `executor: paper | ib | both` per portfolio. BaseExecutor protocol + PaperExecutor + IBExecutor adapters. Dual tracking (paper + IB fills), startup reconciliation, hybrid exits. `ib_live_v4.py` deprecated. +70 tests. | v3.103.0 |
| — | v3.102.0: CfdIndexScorer (Template Method, 3 hooks over UnifiedSignalScorer). NSGA-II convergence restart (RestartOnStagnation, patience=5, max 3). +33 tests. | v3.102.0 |
| — | v3.101.0: NSGA-II optimizer expanded 9→20 params, Pearson→Spearman + thresholded hit rate objectives, vectorized scoring, L3 lazy cache, GPU support (--gpu flag). | v3.101.0 |
| — | v3.100.2-v3.100.7: Overnight financing estimates, /trades date/symbol filtering, /slippage IB-only mode, COOLING timezone fix, dashboard improvements. | v3.100.7 |
| — | v3.100.1 STLAM.MI exchange fix: Dutch company → AEB (not BVME). Bug #109 follow-up. | v3.100.1 |
| — | v3.100.0 qualifyContracts infinite hang fix: scoped RequestTimeout=10, early abort after 10 consecutive failures, secdefil recovery detection. Bug #113. | v3.100.0 |
| — | v3.99.0 IB reconnect event loop crash fix: deferred `_needs_requalify` flag avoids `run_until_complete()` inside callback. Bug #111. | v3.99.0 |
| — | v3.98.0 Phase 4B: Conditional orders with PriceCondition. ConditionalTracker (~190 LOC), dormant LMT with trigger price, TTL expiry, scanner routing. | v3.98.0 |
| — | v3.97.0 Phase 4A: IB Scanner complementary candidate source. `query_scanner()` for TOP_PERC_GAIN/MOST_ACTIVE, merge into existing pipeline. | v3.97.0 |
| — | v3.96.0 Phase 3: Real IB commissions (`get_real_commission()` from fills), PnL streaming (`reqPnL`), reconnect data-loss awareness (1101 vs 1102). | v3.96.0 |
| — | v3.95.0 Phase 2: Native IB trailing stops. TRAIL bracket orders, tiered trail modification, breakeven fallback, failure resilience. | v3.95.0 |
| — | v3.94.0 Phase 1: Adaptive algo entries (`algoStrategy='Adaptive'`), `reqGlobalCancel()` atomic kill switch. | v3.94.0 |
| — | v3.93.0 buying power rejection cache: `IBKRInsufficientFundsError` propagates + 24h TTL cache. Bug #110. | v3.93.0 |
| — | v3.92.0 Forex pair= fix, STLAM.MI BVME, remove 11 .NS/6861.T, add 4 India ADRs. Bug #109. | v3.92.0 |
| — | v3.91.0 stop direction validation + OrderMonitor CLOSING on fill + IB heartbeat fixes. Bugs #106-108. | v3.91.0 |
| — | v3.90.0 min profit/fee ratio filter + physical delivery roll_days 15 + Telegram /analyze futures. | v3.90.0 |
| — | v3.81.0 security audit: 7-agent parallel, 10 HIGH + 42 MED + 44 LOW fixes across 39 files. NaN/price guards, TOCTOU FileLock, fail-close filters, Telegram auth+HTML escape, CSP+SRI, path traversal, pickle safety. | v3.81.0 |
| — | v3.80.0 optimization pipeline parity: MAX partial exit delegates to core `check_smart_partial_exit()`. CPCV uses per-market optimized indicator params. Crypto removed from STAGED_MARKETS. 9 CPCV config updates. | v3.80.0 |
| V4-CICD | v3.79.0 full strict linting: ruff 8->28 rule groups (line-length 100, target py3.11). Mypy strict=true full project. Pyright strict. Pre-commit 12 hooks. CI/CD 4 jobs updated. 574 fixes across 104 files. 3,411 tests. | v3.79.0 |
| — | v3.78.0 improvement day: 6 performance fixes (trailing stops relaxed, UK exclusions, commission filter, auto-blacklist, daily entry limit, EOD overnight hold). CI/CD (pyright + coverage>=75%). +52 tests. | v3.78.0 |
| — | v3.77.0 deep audit v6: 5 CRITs + 22 HIGHs + 29 MEDs + 22 LOWs fixed across 48 files. NEW `src/utils/timeout.py`. Scorer cache in IB exit_executor. .CO/.ST contract mapper. 63 doc fixes. 13 obsolete files deleted (3,759 LOC). | v3.77.0 |
| DASH-1 | v3.75.0 dashboard client-side rendering rewrite: server sends raw JSON, browser renders all HTML via JS. Fixes: HTML payload size (90%+ reduction), DOM node explosion, pagination for trades/positions, accessibility (ARIA labels, keyboard nav, screen reader), CSP headers (nonce-based), structured error handling, chart CET timestamps. Replaces server-side Jinja-style string concatenation. | v3.75.0 |
| — | v3.70 watchdog stability: WMI memory spike fix (async subprocess monitoring), daemon load balancing improvement, HYBRID/MAX R:R tuning refinement | v3.70.0 |
| — | v3.69 forex scoring + IB derivative data: Forex volume filtering (min 500M daily avg), signal stability via IB real-time ticks vs stale quote snapshots, improved HYBRID R:R tuning | v3.69.0 |
| — | v3.68 log audit: 18 production fixes (3 CRIT, 5 HIGH, 5 MED, 5 LOW). Software-stop fallback for Error 201, equity sanity check, entry rejection cache, TSE/HKEX board lots, bimonthly_even futures roll | v3.68.0 |
| — | v3.67 deep audit: 39 fixes (9 CRIT, 12 HIGH, 18 MED). Wilder's ATR, CORRELATED_PAIRS symmetric, IB tick-size/int-shares, parquet tz_convert, sector_move /100 | v3.67.0 |
| — | v3.66 IB Live V4 hygiene: TraderState migration (dict→dataclass), typed IBDataSourceConfig, _try_init helper, reconciliation cleanup | v3.66.0 |
| — | v3.64 cleanup: deleted dead SQLite store (-2,508 LOC), json.load→safe_read_json (7 sites), hybrid_fetcher coverage 53%→91% (+78 tests) | v3.64.0 |
| — | v3.63 sprint: IB limit orders (LMT→60s→MKT fallback), IBS indicator (±10), VIX graduated penalty (-10/-20), HYG-LQD credit spreads in macro scorer, reconciliation market-hours guard, forex JPY coverage | v3.63.0 |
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
| — | Test suite optimization: 8,021→3,321 tests/186s→51s dev loop (4,741 parity tests collapsed to 49 bulk-loop, pytest-xdist, @slow markers) | v3.73.0 |
| — | 3,817 tests passing, ruff 0 (28 rules), mypy --strict 0, pyright strict 0 (full project, 100+ files) | v3.62.0–v3.117.5 |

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
