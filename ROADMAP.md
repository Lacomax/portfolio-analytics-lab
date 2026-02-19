# Trading Bot Roadmap

**Last Updated:** 2026-02-19

---

## Current State (v3.62.0)

| Metric | Value |
|--------|-------|
| **Version** | v3.62.0 |
| **Tests** | 3,172 passing (ruff 0, mypy 0, pyright 0) |
| **Symbols** | 154 across 8 instrument types |
| **Portfolios** | 5 paper (CON/HYBRID/SMART/CARVER/MAX) + 1 IB Live |
| **IB Live** | CARVER portfolio active (configurable via `--portfolio`) |
| **CPCV** | Last run 2026-02-15, all 5 portfolios ROBUST, OOS Sharpe positive |
| **Dashboard** | `scripts/serve_dashboard.py` (port 8050, AJAX refresh) |
| **Telegram** | 16 commands, file-based IPC, per-strategy overrides |
| **Architecture** | God files decomposed, 22 typed config dataclasses, registry pattern |

### Origin: 7-Area Brainstorming → Today

The project began with a 7-area brainstorming list. Here's how far each area has come:

| Area | Progress | Notes |
|------|----------|-------|
| Local Database | 70% | Parquet TTL cache (primary), signal_store.py (SQLite). JSON state files remain → v4.0.0 |
| Backtesting | 85% | CPCV 5-fold + NSGA-II + TCA + ~750x optimizer speedup. Missing: signal degradation curves |
| Reddit Research | N/A | Research activity, removed from roadmap |
| IB TWS Integration | 95% | IB Live V4 fully operational. Missing: multi-portfolio, limit orders |
| Code Optimization | 60% | Indicator optimizer 750x speedup done. Async scanner + dead code cleanup pending |
| Future Roadmap | 60% | Dashboard + Telegram done. CI/CD pending. Cloud deferred. |
| Architecture PPTX | Deferred | `docs/` folder is comprehensive |

---

## Phase 1: v3.63 — IB Live Polish + Signal Enhancements (2-3 days)

**Goal**: Reduce execution friction, enhance signal quality (Reddit research findings), fix edge cases before data collection.

| ID | Item | Description | Files |
|----|------|-------------|-------|
| IB-1 | Limit orders | LMT at mid-price, 60s timeout, MKT fallback. Reddit: 4x slippage reduction. | `src/ib_live/entry_executor.py` |
| IB-2 | Reconciliation guard | Skip import if market closed for symbol (prevents CLOSING→next-open wait) | `src/ib_live/reconciliation.py` |
| SIG-1 | IBS indicator | `(Close-Low)/(High-Low)` mean reversion. Sharpe 2.11 + Bollinger. ±10 modifier. | `src/signals/unified_scorer.py` |
| SIG-2 | VIX > 25 penalty | Graduated: 25-30 → -10, 30-35 → -20. Currently only hard halt at 35. | `src/core/entry_filters.py` |
| SIG-3 | Credit spreads | HYG-LQD spread z-score in macro scorer. Leads VIX by 1-3 days. | `src/signals/macro_scorer.py` |
| FX-1 | Forex JPY fix | `endswith("JPY")` fails for `"USDJPY-FX"`. Also: investigate R:R 0.28-0.40. | `src/core/position_sizer.py` |

---

## Phase 2: v3.64 — Cleanup Sprint (1 day)

**Goal**: Remove dead code and improve robustness before long data-collection period.

| ID | Item | Description |
|----|------|-------------|
| CQ-1 | Delete `src/persistence/market_data_store.py` | ~600 LOC dead SQLite code (WAL grew to 52GB). Parquet replaced it. |
| CQ-2 | Migrate `json.load` → `safe_read_json` | daemon_watchdog.py, cli/, watchlist.py — atomic reads + error handling |
| CQ-3 | hybrid_fetcher tests | Coverage 32% → 80%+. Mock-based, ~300 LOC. |

---

## Phase 3: Data Collection (March — April 2026)

**Goal**: Accumulate 3 months of IB Live trading data for validation.

- IB Live runs daily (CARVER portfolio, market hours)
- Compare IB Live P&L vs paper trader P&L (parity validation)
- Monitor slippage vs TCA model predictions (target: < 0.2% per trade)
- CPCV quarterly re-run (~May 15, 2026)
- Decision point: capital scaling based on live performance

**No major code changes during this phase** — stability is the priority.

---

## Phase 4: v4.0.0 — Four Architectural Pillars (May — August 2026)

v4.0.0 is NOT a rewrite. It's 4 targeted upgrades that remove the biggest remaining technical debt while preserving the battle-tested v3.x core.

### Pillar 1: SQLite Trade Database (V4-DB)

**Problem**: JSON state files are fragile, un-queryable, cause backup file spam.
**Solution**: SQLite database for positions, trades, snapshots, decisions. Follow `signal_store.py` pattern.
**Effort**: 2-3 days
**Schema sketch**:
- `positions` — open positions (replaces `paper_trading_v4.json` portfolio entries)
- `trades` — closed trades (replaces inline trade lists)
- `snapshots` — daily equity snapshots (replaces snapshot arrays)
- `decisions` — entry/exit decisions (replaces `v4_decisions.jsonl`)
- Migration script for existing JSON data

### Pillar 2: Async Scanner (V4-ASYNC)

**Problem**: 154 symbols × synchronous Yahoo = 5-8 min scan cycles.
**Solution**: Refactor `HybridFetcher.fetch_batch` to use `asyncio.gather` with semaphore.
**Effort**: 2 days (~200 LOC + 30 tests)
**Target**: Scan time < 1 minute for full watchlist.

### Pillar 3: Multi-Portfolio IB Live (V4-MULTI)

**Problem**: Running 1 of 5 portfolios wastes 80% of validated signals.
**Solution**: Run 2-3 portfolios concurrently with shared IB connection. Cross-portfolio position tracking via trade database.
**Effort**: 3-4 days
**Depends on**: V4-DB (cross-portfolio queries)
**Approach**: Single `ib_api_next` connection, multiple portfolio state machines, shared order router with portfolio tagging.

### Pillar 4: CI/CD Pipeline (V4-CICD)

**Problem**: 3,172 tests with no automated gate. Bugs can be committed freely.
**Solution**: GitHub Actions workflow: `pytest` + `ruff` + `pyright` on push/PR. Badge in README.
**Effort**: 1 day
**Can run in parallel with V4-DB**.

### Execution Timeline

```
May 2026    V4-DB ████████████████  V4-CICD ████
June 2026   V4-ASYNC ████████████
July 2026   V4-MULTI ████████████████████
August 2026 Integration testing + stabilization
```

---

## Post-v4.0.0 (September 2026+)

These items are NOT committed. They depend on v4.0.0 results and IB Live performance data.

| ID | Item | Description | Prerequisite |
|----|------|-------------|--------------|
| — | **Scale Capital** | $10K → $25K-50K if IB Live profitable | 3+ months profitable IB Live data |
| IB-3 | **Regime-Based Rotation** | Auto-select portfolio based on market regime (CARVER in bear, MAX in bull) | V4-MULTI |
| BT-2 | **Enhanced ORB + FVG** | Fair value gap detection + volume profile in signal scoring (+3-5% win rate) | Stable v4.0.0 |
| BT-3 | **Multi-Timeframe** | Currently disabled in config.yaml. Validate reduces false entries -15-20%. | Stable v4.0.0 |
| LAYER-A1 | **Dynamic Correlation** | Compute pairwise correlation from OHLCV instead of hardcoded `CORRELATED_PAIRS` | Low priority |
| BT-1 | **Signal Degradation Curves** | Track score vs time-to-entry for optimizing scan frequency | V4-ASYNC |

---

## Removed from Roadmap

| Item | Reason |
|------|--------|
| QuantConnect Migration | IB Live V4 is the live trading platform (direct IB API, no intermediary needed) |
| Walk-Forward Validation | CPCV with staged cross-symbol engine provides equivalent validation |
| CSCV Validation | CPCV already implements combinatorial purged cross-validation |
| Streamlit Dashboard | Deleted — replaced by static HTML dashboard with AJAX |
| VWAP/TWAP Execution | Overkill for $10K portfolio with micro positions |
| Sentiment / Reddit Analysis | Research activity, not a code feature. Edge eroded by HFT. |
| Funding Rate Arbitrage | Requires separate exchange accounts (Binance/Bybit), not IB-compatible |
| Order Book Depth Checks (Crypto) | IB crypto API does not expose order book depth. IB crypto volume is sufficient for $10K positions. |
| Pairs Trading / Cointegration | Requires co-integrated pair universe and separate execution logic. Too complex for current scale ($10K). |
| REST API | Not needed on localhost. Dashboard + Telegram cover all monitoring needs. |
| VectorBT Migration | 40-min CPCV runtime is acceptable. Adds complexity for marginal speedup. |
| TA-Lib Custom Indicators | No evidence current indicators are a bottleneck. Profile first. |
| Cloud/VPS Deployment | IB TWS requires local GUI. Laptop works. Revisit if 24/7 needed. |
| Event-Driven Architecture | Over-engineering for swing trading with 5-min scan cycles. |
| PPTX Architecture Diagram | `docs/` folder is comprehensive. Not worth maintaining separately. |

---

## Success Metrics

| Metric | Goal | Current | Status |
|--------|------|---------|--------|
| **Portfolios** | 5 paper + 1 IB Live | 5 + 1 | Done |
| **Tests Passing** | 100% | 100% (3,172) | Done |
| **Known Bugs** | 0 CRIT | 0 | Done |
| **Test Coverage** | 80%+ | ~78% | Close |
| **Type Checking** | 0 errors | ruff 0, mypy 0, pyright 0 | Done |
| **CPCV Validation** | All robust | 5/5 robust | Done |
| **OOS Sharpe** | > 0 | MAX 0.30, SMART 0.25, HYBRID 0.24 | Done |
| **IB Live Running** | Yes | CARVER active | Done |
| **Bug Patterns** | 30+ | 71 in `docs/BUG_PREVENTION.md` | Done |
| **v4.0.0: Trade DB** | SQLite replaces JSON | Not started | Planned (May 2026) |
| **v4.0.0: Scan Time** | < 1 min | 5-8 min | Planned (June 2026) |
| **v4.0.0: Multi-IB** | 2-3 portfolios | 1 portfolio | Planned (July 2026) |
| **v4.0.0: CI/CD** | Automated gate | Manual only | Planned (May 2026) |

---

## Strategic Goals

### 3-Month Goal (May 2026) — Data Collection
- Collect 3 months of IB Live trading data (CARVER)
- Compare IB Live P&L vs paper trader P&L (parity validation)
- Monitor slippage vs TCA model predictions
- Ship v3.63 (limit orders + IBS/VIX/credit spread signals) and v3.64 (cleanup)
- Run CPCV quarterly re-optimization
- Decide on capital scaling based on live performance

### 6-Month Goal (August 2026) — v4.0.0
- Ship all 4 architectural pillars (DB, async, multi-IB, CI/CD)
- Run 2-3 IB portfolios concurrently
- Scale to $25K if IB Live profitable
- Scan time < 1 minute
- All PRs gated by CI/CD

### 12-Month Goal (February 2027) — Scale
- Scale to $50K+ across 2-3 IB portfolios
- Automated regime-based portfolio rotation
- Institutional-grade metrics (Sharpe > 1.5)
- Full automation (no manual intervention)
- Consider enhanced signals (FVG, multi-timeframe)

---

## Maintenance Schedule

### Daily
- Check Telegram `/status` (portfolio health)
- Review logs for errors/warnings
- Verify daemon heartbeat

### Weekly
- Run `/metrics` (portfolio comparison, alpha decay)
- Check `data/telegram_sent.log` for anomalies

### Monthly
- Full backtest with updated data
- Config parameter review if alpha decaying
- Review and prune underperforming symbols
- Update this ROADMAP

### Quarterly
- CPCV re-run with latest data (next: ~May 15, 2026)
- Performance review vs benchmarks (SPY)
- Strategy refresh based on alpha decay

---

**Next Review:** End of Month (Feb 28, 2026)
