# V4-DB Phase 2 Design Spec

**Status**: Approved design, pending implementation plan
**Date**: 2026-04-23
**Author**: Claude (brainstorming session with the owner)
**Target**: v3.135.0 — builds on v3.134.0 (Phase 1 landed 2026-04-23 to `main`)
**Phase 1 reference**: `docs/superpowers/specs/2026-04-22-v4-db-design.md` (overall V4-DB architecture)
**Phase 1 plan**: `docs/superpowers/plans/2026-04-22-v4-db-phase1.md` (executed; landed to main)

---

## 1. Context & Motivation

Phase 1 shipped `src/persistence/trading_db/` — 8 repos, `TradingDB` facade, transactional context manager, reconciliation invariants, 99 tests. Zero production wiring: paper_trader_v4 and daemons still use legacy JSON.

Phase 2 wires production to V4-DB through a single cutover event. After Phase 2 lands, V4-DB is the sole state store for mutable portfolio data (positions, cash, snapshots, decisions, signals, breaker events). StateStore remains for ephemeral state (heartbeat, pause, cache, ipc_queue — unchanged from Phase 1).

Bug #194 (silent cash clip) receives its structural fix in Phase 2 via fail-closed reconciliation on startup + every 12 scan cycles.

---

## 2. Decisions Summary

Resolved during brainstorming session 2026-04-23:

| # | Decision | Choice | Rationale |
|---|---|---|---|
| P2-1 | PR decomposition | **Single PR** (spec §6.2 literal) | User preference; cutover is atomic by design |
| P2-2 | Scope | **Spec literal + R4 defer** | `/dbhealth` deferred to follow-up PR (cosmetic, 5-min add) |
| P2-3 | paper_trader_v4 refactor depth | **A: minimal swap internals** | Keep `PortfolioSnapshot` dict shape; swap load/save internals to V4-DB. Low blast radius. Phase 3 removes the shim |
| P2-4 | Test strategy | **A+Z hybrid** | Parity-first: modify `test_v4_parity.py` to use `trading_db` fixture. Add new suites for DB-specific invariants (reconcile, atomic rollback) |
| P2-5 | Cutover strategy | **Greenfield + archive, 1-shot** (Phase 1 spec §6.1 literal) | No dual-write in production. Sunday evening window |

**Inherited from Phase 1 spec (V4-DB overall design) §1-§11:**

- Schema: 8 tables + triggers + `schema_migrations`
- Connection pattern: factory-per-call; `_TxConnection` proxy inside transactions
- Reconciliation: fail-closed on drift > 0.01
- Backup: hot `Connection.backup()` at 02:00 daily, retention 7d+4w+1 pre-cutover
- Out of scope: multi-writer, PostgreSQL, ORM, event sourcing, backfill

---

## 3. Scope

### 3.1 In scope (Phase 2 single PR)

| # | Component | Surface |
|---|---|---|
| 1 | `scripts/cutover_v4db.py` | `--dry-run` / `--apply` / `--verify` / `--migrate-breakers` |
| 2 | `paper_trader_v4.py` wiring | load/save via V4-DB; reconcile on startup + every 12 cycles; fail-closed |
| 3 | Telegram wiring | `/status`, `/positions`, `/trades`, `/metrics`, `/signals`, `/daily`, `/slippage`, `/regime`, `/pause`, `/resume`, `/close`, `/analyze` |
| 4 | Dashboard wiring | `scripts/serve_dashboard.py` + `app.js` API endpoints |
| 5 | CLI wiring | `cli/status.py`, `cli/stats.py` |
| 6 | Breakers migration | StateStore `data/state/breakers/*.json` → V4-DB `breaker_events` |
| 7 | Signals migration | `signal_store.py` save callsites → `db.signals.save()` |
| 8 | Backup integration | `daemon_watchdog.py` scheduled hot backup + retention |
| 9 | Archive legacy | `v4_decisions.jsonl`, `paper_trading_v4.*.backup`, `signals.db`, `paper_trading_v4.json.bak` → `archive/data_v4_pre_db/` |
| 10 | CHANGELOG v3.135.0 | Single entry after all commits land |

### 3.2 Deferred (out of Phase 2)

- `/dbhealth` Telegram command — PR follow-up independiente
- `signal_store.py` archival to `archive/` — Phase 3 cleanup
- Deep refactor eliminating `PortfolioSnapshot` dict — Phase 3 cleanup
- Delete legacy JSON write paths in `state_manager.py` (StateStore shadow) — Phase 3 cleanup

### 3.3 Explicitly untouched

- `backtests/*` — no V4-DB integration (uses pandas DataFrames)
- `src/config/` — no config dataclasses changed
- StateStore namespaces: `heartbeat/`, `pause/`, `cache/`, `ipc_queue/`, `signals/` — remain
- `archive/ib_live_v4.py` — already archived pre-Phase-1

---

## 4. Architecture

### 4.1 Topology after Phase 2 cutover

```
                        ┌──────────────────────────────┐
                        │      paper_trader_v4         │ ← ÚNICO writer of V4-DB
                        │  (wired via state_manager    │
                        │   swap internals)            │
                        └──────────────────────────────┘
                                      │
                          ┌───────────┴───────────┐
                          ▼                       ▼
                ┌──────────────────┐    ┌──────────────────┐
                │  data/trading.db │    │  data/state/     │
                │   (V4-DB SQLite) │    │  (StateStore)    │
                │   WRITER via     │    │  unchanged —     │
                │   TradingDB.txn  │    │  heartbeat,      │
                │                  │    │  pause, cache,   │
                │   8 tables +     │    │  ipc_queue       │
                │   triggers       │    │                  │
                └──────────────────┘    └──────────────────┘
                          ▲                       ▲
                          │                       │
                 ┌────────┴──────────────┬────────┘
                 │                       │
         ┌───────────────┐       ┌─────────────┐
         │ telegram      │       │ dashboard   │ ← readers (per-request conn)
         │ daemon        │       │ server      │
         └───────────────┘       └─────────────┘
```

**Key invariant:** Writer uniqueness — only `paper_trader_v4` opens `db.transaction()`. All other daemons are readers (per-request factory connection, no transaction scope).

### 4.2 state_manager.py shim pattern

```python
# src/paper_trading/state_manager.py (simplified)

def _load_portfolio(name: str, db: TradingDB) -> PortfolioSnapshot:
    """Build PortfolioSnapshot dict from V4-DB reads.

    Shim: consumers (scanner, entry_pipeline, etc.) still receive the
    legacy dict shape. This keeps Phase 2 blast radius small. Phase 3
    will eliminate the dict and pass (db, portfolio_name) to consumers
    directly.
    """
    positions = db.positions.for_portfolio(name)
    latest_snap = db.snapshots.latest(name)
    cash_sum = db.cash_events.sum_by_portfolio().get(name, 0.0)
    return PortfolioSnapshot(
        name=name,
        cash=cash_sum,
        equity=latest_snap.equity if latest_snap else cash_sum,
        positions={p.symbol: to_legacy_dict(p) for p in positions},
        total_trades=latest_snap.total_trades if latest_snap else 0,
        ...
    )


def _save_portfolio(db: TradingDB, snap: PortfolioSnapshot) -> None:
    """Persist end-of-scan state atomically.

    One transaction per scan cycle per portfolio. Writes:
    - Updated positions (upsert by PK)
    - New cash_events for any scan-cycle deltas
    - New position_events for entry/exit/trail
    - New snapshot row (time series)
    """
    with db.transaction() as txn:
        for pos in snap.positions.values():
            txn.positions.upsert(from_legacy_dict(pos))
        txn.snapshots.insert(build_snapshot_row(snap))
        # cash_events and position_events written inline during scan,
        # NOT here, so we don't double-count.
```

### 4.3 decisions.log() callsite migration

**Current (Phase 1 state):**
```python
# paper_trader_v4.py and src/paper_trading/*.py
with open("data/v4_decisions.jsonl", "a") as f:
    f.write(json.dumps({"type": "SKIP", "subtype": "COOLDOWN", ...}) + "\n")
```

**Phase 2:**
```python
db.decisions.log(
    type="SKIP", subtype="COOLDOWN",
    portfolio=portfolio, symbol=symbol,
    reason="3 losses within 30min",
    threshold_value=3, actual_value=current_losses,
)
```

Callsite inventory: `grep -rn 'v4_decisions' src/paper_trading/ paper_trader_v4.py` (~10 locations). After Phase 2: 0 matches.

### 4.4 Breakers migration

**Current (StateStore):**
```
data/state/breakers/
  HYBRID.json        {"tripped_at": "2026-04-22T10:00:00Z", "reason": "DAILY_LOSS", "reset_at": null}
  CONSERVATIVE.json  {...}
```

**Phase 2:**
- Cutover script reads each `breakers/*.json`. For any `tripped_at` set with `reset_at=None`, writes a `TRIPPED` event to `breaker_events`.
- `pause_manager.py::trip()` + `reset()` paths write to `db.breaker_events` instead of StateStore JSON.
- StateStore `breakers/` namespace frozen (read-only for rollback). Deleted in Phase 3.

### 4.5 Signals migration

**Current (`signal_store.py`):**
- paper_trader calls `signal_store.save_signal(signal, components)` → writes to `data/signals.db::signals` table.

**Phase 2:**
- paper_trader calls `db.signals.save(signal, components)` (same public API shape; validation ported identically in Phase 1).
- Legacy `signals.db` archived. `signal_store.py` retained only for 8-10 read callsites to be migrated in Phase 3.

---

## 5. Commit Sequence

Ordered commit sequence within the single PR. Each block has internal dependencies; blocks themselves must stay in order.

### Block A — Infrastructure (4 commits)

| # | Commit | Target |
|---|---|---|
| 1 | `feat(cutover): dry-run mode + tempfile DB + reconcile` | `scripts/cutover_v4db.py` |
| 2 | `feat(cutover): --apply writes data/trading.db` | Same script; new subcommand |
| 3 | `feat(cutover): --verify runs reconcile on live DB` | Same script |
| 4 | `test(cutover): end-to-end fixture + rollback rehearsal` | `tests/test_cutover_v4db.py` |

### Block B — Paper trader wiring (7 commits)

| # | Commit | Target |
|---|---|---|
| 5 | `refactor(state_manager): _load_portfolio via V4-DB + shim` | `src/paper_trading/state_manager.py` |
| 6 | `refactor(state_manager): _save_portfolio as atomic transaction` | Same |
| 7 | `feat(paper_trader): reconcile-on-startup fail-closed` | `paper_trader_v4.py` |
| 8 | `fix(paper_trader): replace silent cash clip with reconcile drift` (bug #194 structural fix) | `paper_trader_v4.py` |
| 9 | `refactor(decisions): v4_decisions.jsonl → db.decisions.log (scanner)` | `src/paper_trading/scanner.py` |
| 10 | `refactor(decisions): same for entry_pipeline.py` | `src/paper_trading/entry_pipeline.py` |
| 11 | `refactor(decisions): same for exit_pipeline.py` | `src/paper_trading/exit_pipeline.py` |

### Block C — Cross-subsystem migration (2 commits)

| # | Commit | Target |
|---|---|---|
| 12 | `feat(breakers): StateStore migration + trip/reset to db.breaker_events` | `src/utils/pause_manager.py`, cutover script extension |
| 13 | `refactor(signals): save callsites → db.signals.save` | `paper_trader_v4.py` callsites to `signal_store.save_signal` |

### Block D — Test suites (3 commits)

| # | Commit | Target |
|---|---|---|
| 14 | `test(v4_parity): refactor to trading_db fixture` | `tests/test_v4_parity.py` |
| 15 | `test(paper_trader_db_wiring): 40+ DB-specific invariants` | `tests/test_paper_trader_db_wiring.py` (new) |
| 16 | `test(decisions/breakers/signals): migration tests` | 3 new files |

### Block E — Reader daemon wiring (9 commits)

| # | Commit | Target |
|---|---|---|
| 17 | `refactor(telegram): commands_basic.py uses db` | `/status`, `/positions`, `/pause`, `/resume` |
| 18 | `refactor(telegram): commands_analytics.py uses db` | `/trades`, `/metrics`, `/daily`, `/slippage` |
| 19 | `refactor(telegram): commands_market.py uses db` | `/signals`, `/regime`, `/analyze` |
| 20 | `refactor(telegram): commands_actions.py uses db` | `/close` |
| 21 | `test(telegram): 30 tests + parity snapshots` | `tests/test_telegram_commands_db.py` |
| 22 | `refactor(dashboard): /api/data endpoint uses db` | `scripts/serve_dashboard.py` |
| 23 | `refactor(dashboard): app.js consumes new shape` | `scripts/dashboard_static/app.js` (if shape diverges; ideally unchanged) |
| 24 | `test(dashboard): /api/data shape parity` | `tests/test_dashboard_api_db.py` |
| 25 | `refactor(cli): status.py + stats.py use db` | `cli/status.py`, `cli/stats.py` |

### Block F — Operational (3 commits)

| # | Commit | Target |
|---|---|---|
| 26 | `feat(backup): daemon_watchdog hot backup at 02:00 + retention` | `daemon_watchdog.py`, `scripts/backup_trading_db.py` |
| 27 | `chore(archive): move legacy state files to archive/data_v4_pre_db/` | `.gitignore` update + migration doc |
| 28 | `docs(changelog): v3.135.0 V4-DB Phase 2 cutover` | `docs/CHANGELOG.md` |

**Total:** 28 commits. Dev time estimate: 1-2 weeks.

**Critical order invariant:** A → B → C → D → E → F. Cutover activation (Sunday evening) occurs **at end of Block F**, after all code + tests are on main. The cutover window itself executes the scripts; it does not land code.

---

## 6. Test Strategy (detailed)

### 6.1 Suites modified

| Suite | Current | Phase 2 change |
|---|---|---|
| `tests/test_v4_parity.py` | 59 tests, legacy JSON mocks | Refactor to `trading_db` fixture; all 59 green |
| `tests/test_state_manager.py` | I/O mocks | `trading_db` fixture; load/save transactional |
| `tests/test_paper_trader_v4.py` | Scan loop end-to-end | `trading_db` fixture; scan writes to DB |
| `tests/test_scanner.py` | Pipeline tests | Fixture compat; no semantic change |
| `tests/test_entry_pipeline.py` | Pipeline tests | Same |
| `tests/test_exit_pipeline.py` | Pipeline tests | Same |
| `tests/test_portfolio.py` | Portfolio class | Same |

### 6.2 Suites new

| Suite new | Tests | Coverage |
|---|---|---|
| `tests/test_cutover_v4db.py` | ~15 | dry-run + apply + verify + idempotent re-apply + rollback rehearsal |
| `tests/test_paper_trader_db_wiring.py` | ~40 | Reconcile-on-startup, transactional rollback on crash, 12-cycle periodic reconcile, atomic 4-table write per scan, trail update throttling |
| `tests/test_paper_trader_decisions_logging.py` | ~10 | Each SCAN/SKIP/ENTRY/EXIT writes correct row with all fields populated |
| `tests/test_breakers_db_migration.py` | ~8 | Cutover seed + trip/reset path to DB |
| `tests/test_signal_store_db_migration.py` | ~10 | save callsites to DB; legacy signals.db read-only; per_symbol_stats JOIN |
| `tests/test_telegram_commands_db.py` | ~30 | 10+ commands + parity snapshots |
| `tests/test_dashboard_api_db.py` | ~15 | /api/data shape compat with app.js |
| `tests/test_backup_daemon.py` | ~5 | hot backup, retention, restore |

**Total new/modified:** ~133 tests. Post-Phase-2 V4-DB suite: ~230 tests. Total project suite: 3,682 + ~100 ≈ 3,782.

### 6.3 Parity snapshot approach (Telegram)

Before Phase 2 lands, run each Telegram command against legacy state and save output:

```
tests/fixtures/telegram_cmd_parity/
  status.txt
  positions.txt
  trades.txt
  metrics.txt
  daily.txt
  signals.txt
  regime.txt
  slippage.txt
  pause.txt
  resume.txt
  analyze_AAPL.txt
  close_SPY.txt
```

Each test: DB fixture seeded with equivalent state → runs command → diffs against snapshot with float tolerance. Passes if outputs match within formatting tolerance.

### 6.4 Runtime budget

Dev loop (`pytest`, skips slow): ~98s currently. Phase 2 adds ≈4-8s max (mostly in-memory DB fixtures). Acceptable.

Full suite (`pytest -m ""`): ~60s → ~70s. Acceptable.

---

## 7. Cutover Procedure (from Phase 1 spec §6.3, extended)

### 7.1 Timing

- **Day**: Sunday evening (markets closed; IBC cold-restart already aligns at 22:00)
- **Hour**: 18:00-20:00 local (post US close, pre Asia open)
- **Duration**: 30-45 min (20 min script + 15-25 min validation)
- **Standby buffer**: 2 h (rollback window if issues appear)

### 7.2 Pre-flight (T-30 min)

```bash
python daemon_watchdog.py --kill-zombies             # paper_trader_v4 + telegram_daemon off
cp -r data/ data_pre_v4db_backup_$(date +%Y%m%dT%H%M%S)/
cat data/state/ipc_queue/*.json                      # must be empty
pytest -m "" -n auto                                 # all green
git log -1 --format=%H                               # record PR2 merge SHA for rollback
```

### 7.3 Cutover (T-0)

```bash
# 1. Archive historical files (≈14 MB)
mkdir -p archive/data_v4_pre_db/{backups,daily}
mv data/v4_decisions.jsonl archive/data_v4_pre_db/
mv data/paper_trading_v4.*.backup archive/data_v4_pre_db/backups/
mv data/paper_trading_v4.*.daily archive/data_v4_pre_db/daily/
mv data/signals.db archive/data_v4_pre_db/
mv data/paper_trading_v4.json.bak archive/data_v4_pre_db/

# 2. Dry-run en tempfile DB + reconcile
python scripts/cutover_v4db.py --source data/paper_trading_v4.json --dry-run
# Output: "✓ Dry-run OK. 5 portfolios reconcile. Drift: 0.00"

# 3. Apply to prod DB
python scripts/cutover_v4db.py --source data/paper_trading_v4.json --apply

# 4. Migrate breakers
python scripts/cutover_v4db.py --migrate-breakers

# 5. Verify
python scripts/cutover_v4db.py --verify
# Output: "All 5 portfolios reconciled. Drift: 0.00 across cash + positions + trade-linkage."

# 6. Activate daemons
python daemon_watchdog.py --restart-all
```

### 7.4 Post-cutover monitoring (T+0 to T+24h)

```bash
tail -f logs/paper_trader_v4.log | grep -E 'ReconciliationError|TradingDBError|AppendOnlyViolation'
python cli/status.py --full
# Telegram: /status, /positions, /trades, /metrics
```

---

## 8. Rollback

### 8.1 Triggers

- ReconciliationError in any scan cycle
- `paper_trader_v4` crash on first DB write
- Telegram `/status` cannot read V4-DB
- Dashboard API 500s
- Commands Telegram individuals failing intermittently

### 8.2 Procedure

```bash
python daemon_watchdog.py --kill-zombies
mv data/trading.db data/trading.db.failed_cutover_$(date +%s)
rm -rf data/
mv data_pre_v4db_backup_<ts>/ data/
git revert <PR2-merge-sha> && git push origin main
python daemon_watchdog.py --restart-all
```

**RTO**: ~5 min. **RPO**: 0 (complete pre-cutover backup).

### 8.3 Post-rollback

- Scrub rama, escribir post-mortem en `docs/templates/post_mortem.md`
- Decidir si re-intentar Phase 2 (fix + retry) o reconsiderar diseño

---

## 9. Risks & Mitigations

| # | Risk | Mitigation |
|---|---|---|
| R1 | Transactional write across paper_trader + executor holding txn during IB wait_for_fill | Fill completes outside txn; open short transaction only after fill result returns |
| R2 | Paper trader crash mid-scan → partial DB writes | Wrap each scan iteration in `db.transaction()`. `check_cash_invariant()` on startup catches orphans, fails-closed |
| R3 | `_TxConnection` proxy + busy_timeout contention during long IB fills | Short per-request txns in readers. `BEGIN IMMEDIATE` for writer (Phase 1). Retry with exponential backoff (50/100/200ms) |
| R4 | `decisions.jsonl` callsite migration incomplete → silent data loss | Grep inventory pre-PR. Post-Phase-2 assertion: `grep -rn 'v4_decisions' src/` returns 0 matches |
| R5 | Telegram command regression visible to operator | Parity snapshots: capture outputs pre-Phase-2, diff test post-wiring |
| R6 | Cutover off-by-one inheriting bug #194 drift | Dry-run runs `check_cash_invariant()`. Bootstrap event absorbs drift with metadata audit trail |
| R7 | Breakers migration losing active breaker state | Cutover script reads each `breakers/*.json`, writes TRIPPED event if `tripped_at` set and `reset_at` null |
| R8 | Rollback not exercised until needed | `tests/test_cutover_rollback.py` integration test; dry-run day includes rollback rehearsal on tempfile copy of data/ |

---

## 10. Out of Scope

Explicitly deferred to keep Phase 2 focused:

- `/dbhealth` Telegram command — 5-min follow-up PR
- `signal_store.py` archival — Phase 3
- Deep refactor eliminating `PortfolioSnapshot` dict shim — Phase 3
- Delete StateStore shadow writes in state_manager.py — Phase 3
- Performance benchmarking — only address if scan cycle > 5s post-wiring
- Multi-writer support — still not needed (single paper_trader_v4 process)
- PostgreSQL / ORM / event sourcing — deferred indefinitely (from Phase 1 §8)

---

## 11. References

- Phase 1 spec: `docs/superpowers/specs/2026-04-22-v4-db-design.md`
- Phase 1 plan: `docs/superpowers/plans/2026-04-22-v4-db-phase1.md`
- Phase 1 landed: commit `06e5108` on `main`
- Bug #194: `docs/BUG_PREVENTION.md` — silent cash clip; Phase 2 structural fix
- CLAUDE.md: project conventions
- `paper_trader_v4.py`: current writer to be wired
- `src/paper_trading/state_manager.py`: swap internals target
- `src/telegram/commands_*.py`: reader wiring targets
- `scripts/serve_dashboard.py`, `scripts/dashboard_static/app.js`: dashboard targets
- `src/utils/pause_manager.py`: breakers trip/reset path
- `src/persistence/signal_store.py`: save callsites migrate to `db.signals.save()`

---

## 12. Decisions Log

| Date | Decision | Outcome |
|---|---|---|
| 2026-04-23 | Q1 — PR decomposition | Single PR (A) |
| 2026-04-23 | Q2 — Scope | Spec literal + R4 defer `/dbhealth` |
| 2026-04-23 | Q3 — paper_trader refactor depth | Minimal swap (A); shim kept for Phase 3 |
| 2026-04-23 | Q4 — Test strategy | A+Z hybrid (parity-first + new DB-specific suites) |
| 2026-04-22 | (Phase 1 inherited) — Cutover strategy | Greenfield + archive, 1-shot Sunday |
| 2026-04-22 | (Phase 1 inherited) — Fail-closed on reconcile drift | Halt daemon, block new entries |
