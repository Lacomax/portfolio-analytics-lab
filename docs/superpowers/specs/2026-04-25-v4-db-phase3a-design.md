# V4-DB Phase 3a — Post-Cutover Legacy Path Removal

**Status:** Draft design (gated on operator cutover + stabilization)
**Date:** 2026-04-25
**Predecessors:** Phase 2 (PR #31), Phase 3b (PR #33), `_SignalAdapter` fix (PR #34)
**Execution gate:** Operator cutover complete + 7-day stabilization window per sub-phase
**Successor:** None planned (Phase 3 closes the V4-DB migration arc)

---

## Goal

Eliminate dual-write/shadow paths created during the V4-DB migration once the operator confirms cutover stability. Reduce maintenance surface, remove dead code, and establish `data/trading.db` as the single source of truth.

## Scope

5 cleanup vectors, sequenced into 3 stacked PRs:

| # | Vector | Touches | Risk |
|---|---|---|---|
| 1 | Migrate `cli/status.py:get_signals_status` from `SignalStore` to `db.signals.get_recent` | 1 callsite | Low |
| 2 | Migrate Telegram JSON-direct readers (`cmd_status`, `cmd_positions`, paper path of `cmd_close`) to `state_manager.load_state` + Portfolio→dict adapter | 3 handlers | Medium |
| 3 | Migrate `cli/stats.py` from `safe_read_json(STATE_FILE)` to `state_manager.load_state` | 1 callsite | Medium |
| 4 | Migrate Dashboard `collect_data()` from `load_json(STATE_FILE)` to `state_manager.load_state` | 1 module | Medium |
| 5 | Remove `state_manager.save_state` JSON dual-write + `state_manager.save_signals` StateStore shadow + `state_manager.log_decision` JSONL shadow + `pause_manager` StateStore writes | 4 functions across 2 modules | High (irreversible) |

## PR Decomposition

```
[Operator Cutover]                        T+0
        |
        v
  PR-A1: Caller migrations (#1-#4)        T+7 days  (after stabilization)
                                          - Bundled: all callers move to DB-mediated reads
                                          - Dual-write paths still active (rollback safety net)
        |
        v
  PR-A2: Dual-write + shadow removal (#5) T+14 days (after PR-A1 stable for 7 days)
                                          - JSON dual-write removed from save_state
                                          - StateStore shadow removed from save_signals
                                          - State_manager becomes DB-exclusive writer
                                          - Adds --rollback CLI flag for emergency restore
        |
        v
  PR-A3: Dead-code archival               T+21 days (after PR-A2 stable for 7 days)
                                          - Archive signal_store.py, store.py (StateStore)
                                          - Remove one-shot legacy migration code paths
                                          - Update archive/data_v4_pre_db/README.md
```

## PR-A1: Caller Migrations

**Files modified (5):**
- `cli/status.py:128-146` — `get_signals_status` calls `db.signals.get_recent(hours=24)` instead of `SignalStore`
- `cli/stats.py:143-149` — `load_trades` reads via `state_manager.load_state(portfolios)` + `_portfolio_to_legacy_dict()` adapter (returns dict matching the existing JSON shape)
- `src/telegram/commands_basic.py` — `cmd_status` uses `state_manager` (via a new `bot.state_manager` attribute or DI), `cmd_positions` ditto
- `src/telegram/commands_actions.py` — `cmd_close` paper path: position validation via `state_manager.load_state`, not `async_read_json(STATE_FILE)`
- `scripts/serve_dashboard.py::collect_data` — replace `load_json(STATE_FILE)` with `state_manager.load_state(portfolios)` + adapter

**New files (1):**
- `src/paper_trading/_legacy_adapters.py` — single shared `portfolio_to_legacy_dict(p: Portfolio) -> dict[str, Any]` helper. Mirrors the `_trade_row_to_dict` / `_signal_row_to_dict` pattern from Phase 3b. Used by all 5 migrated callers.

**Why bundled?** All 5 callers undergo the same migration: read JSON or StateStore → read state_manager → adapt to legacy dict shape. Sharing the adapter requires bundling. Splitting would force the adapter to land in a separate PR before all callers can use it.

**Tests added (~10):**
- `tests/test_cli_status_db_signals.py` — verify `get_signals_status` reads from DB
- `tests/test_cli_stats_db_state.py` — verify `load_trades` reads from state_manager
- `tests/test_telegram_commands_db.py` — extend with 3 new tests covering the migrated cmd_status/cmd_positions/cmd_close paths
- `tests/test_dashboard_api_db.py` — extend with 1 test verifying `collect_data` reads from state_manager
- `tests/test_legacy_adapters.py` — unit tests for `portfolio_to_legacy_dict` (1 test per portfolio attribute mapping)

**Commit shape:** Single PR. Multiple file changes are coupled via the shared adapter.

**Rollback:** Trivial. Revert PR; callers go back to JSON/StateStore reads. Dual-write is still active so JSON files exist.

**Gate to merge:** Operator confirms 7 days of stable cutover with no `ReconciliationError` / `TradingDBError` / `AppendOnlyViolation` in `logs/paper_trader_v4.log`. Roughly **T+7 days post-cutover**.

## PR-A2: Dual-Write + Shadow Removal

**Files modified (3):**
- `src/paper_trading/state_manager.py::save_state` — delete the `_save_state_internal` (JSON write) call. Keep only `_save_state_to_db`. Net: ~30 LOC deleted.
- `src/paper_trading/state_manager.py::save_signals` — delete `StateStore().write("signals", "v4", ...)`. Keep only `db.signals.save(...)`. Net: ~10 LOC deleted.
- `src/paper_trading/state_manager.py::log_decision` — delete JSONL legacy shadow write. Keep only `db.decisions.log(...)`. Net: ~5 LOC deleted.
- `src/utils/pause_manager.py` — delete StateStore writes. Keep only `db.breaker_events.record(...)`. Net: ~10 LOC deleted.

**New CLI flag:**
- `scripts/cutover_v4db.py --rollback` — restore JSON state from latest backup at `backups/trading_db_*.db.gz`. Runs before reverting PR-A2 in emergency. Implementation: read most recent backup, deserialize via `db.snapshots.latest(p)` + `db.positions.for_portfolio(p)`, write JSON in legacy format.

**Tests added (~5):**
- `tests/test_state_manager_db_only.py::test_save_state_no_json_file` — assert `paper_trading_v4.json` does NOT appear after `save_state`
- Same file: `test_save_signals_no_statestore_write` — assert `data/state/signals/` is unchanged
- Same file: `test_log_decision_no_jsonl_shadow` — assert `data/v4_decisions.jsonl` not touched
- `tests/test_cutover_rollback.py::test_rollback_restores_json_from_backup` — happy path
- Same: `test_rollback_aborts_on_missing_backup` — failure mode

**Commit shape:** Single PR. The 3 functions all transition together to DB-exclusive writes.

**Rollback (irreversible without preparation):** Once PR-A2 is merged, JSON shadow stops being written. Restore process:
1. Run `python scripts/cutover_v4db.py --rollback` to re-create `data/paper_trading_v4.json` from latest backup
2. Revert PR-A2 commit on `main`
3. Restart daemons via `python daemon_watchdog.py --restart-all`
4. Daemons resume dual-write; legacy callers see fresh data

**RTO:** ~10 min (backup-based restore + daemon restart). **RPO:** ~24 hours (last daily backup at 02:00 local).

**Gate to merge:** PR-A1 merged + 7 days stable + operator signs off. Roughly **T+14 days post-cutover**.

## PR-A3: Dead-Code Archival

**Files removed (2):**
- `src/persistence/signal_store.py` — no production callers post PR-A1
- `src/persistence/store.py` (StateStore) — usage audit needed; if any non-migrated callers remain, address them OR keep StateStore. Most likely candidates: scanner state cache, breaker state legacy fallback. Audit via `grep -r "from src.persistence.store" src/ cli/ scripts/`.

**Files moved (2):**
- `archive/data_v4_pre_db/signal_store.py` — preservation copy
- `archive/data_v4_pre_db/store.py` — preservation copy

**Files modified:**
- `archive/data_v4_pre_db/README.md` — add archive entries with rationale ("retained for emergency rollback reference; not maintained")
- `tests/test_signal_store.py` — DELETE (testing dead code)

**Code paths removed in `state_manager.py`:**
- One-shot legacy migration code: `if self.signals_file.exists(): try: self.signals_file.unlink() except OSError: pass` (~5 LOC) — no longer needed; the file should never exist post-A2

**Tests:**
- No new tests; existing suite must pass with archived modules absent
- `grep -r "from src.persistence.signal_store\|from src.persistence.store" src/ cli/ scripts/` returns no production code (only docstring comments are acceptable)

**Commit shape:** Single PR. Pure deletion + move.

**Rollback:** Easy in principle (revert PR), BUT the archived modules may be stale relative to any post-archival commits. Practical rollback: cherry-pick archived modules from `archive/data_v4_pre_db/` back into `src/persistence/`, restore tests, revert PR-A3.

**Gate to merge:** PR-A2 stable for 7 days, no operational issues. Roughly **T+21 days post-cutover**.

## Architectural Outcome

```
[Scanner] ──> [state_manager] ──> [TradingDB]
                                         |
                          ┌──────────────┼──────────────┐
                          v              v              v
                    [Telegram]      [Dashboard]      [CLI]
                       /status       /api/data      stats.py
                       /positions                   status.py
                       /trades       (collect_data) signals_status
                       /metrics
                       /signals
                       /close
                       /pause
                       /resume
```

No JSON state files. No StateStore. Single source of truth: `data/trading.db`.

## Data Flow

Pre-Phase-3a (current):
```
Scanner → state_manager.save_state ──┬─> trading.db (DB)
                                      └─> paper_trading_v4.json (shadow)
Reader  ← async_read_json(STATE_FILE) ← paper_trading_v4.json
```

Post-Phase-3a:
```
Scanner → state_manager.save_state ──> trading.db (DB)
Reader  ← state_manager.load_state(portfolios) ← trading.db
Reader  ← portfolio_to_legacy_dict(p)        (adapter for legacy formatters)
```

## Error Handling

Each migrated caller wraps the DB read in explicit `try/except` with `self._logger.error(..., exc_info=True)` — surfaces failures rather than silent fallback. If `state_manager.load_state` raises, the handler reports an error to the user (e.g., Telegram replies "Error reading state from DB; check logs"). Better than degraded silent stale reads.

The bug #194 lesson applies: never silently clip / fall back. Surface every error.

## Testing Strategy

**Per sub-phase:**
- PR-A1: ~10 new tests + existing handler tests pass
- PR-A2: ~5 new tests asserting single-source-of-truth invariants (no JSON file post-save, no StateStore write)
- PR-A3: cumulative test suite must pass; no test references archived modules

**End-to-end:** the existing V4-DB suite (~135 tests) plus `test_v4_parity.py` continue passing across all 3 PRs.

## Success Criteria

| Metric | Target |
|---|---|
| PRs merged in order | 3 (A1, A2, A3) |
| Time per gate | ≥7 days stabilization between PRs |
| Net LOC | ~-300 (caller migration tests +150, modules deleted -450) |
| Single source of truth | DB only — no JSON file produced post-PR-A2 |
| Dead code removed | `signal_store.py`, `store.py`, `_save_state_internal` JSON writer |
| Operational regressions | 0 |

## Out of Scope

- Schema changes to `trading.db`
- Performance optimizations (DB indexes, query batching)
- New features (e.g., DB-driven scenario replay)
- Migration of `data/v4_decisions.jsonl` (audit-trail file kept indefinitely)
- Backup/restore tooling enhancements beyond the `--rollback` flag
- Phase 2 PR (#31), Phase 3b PR (#33), bug-fix PR (#34) — those land independently before Phase 3a starts

## Risk Register

| Risk | Mitigation |
|---|---|
| Caller migration in PR-A1 introduces a regression | 7-day stabilization window before PR-A2 detects issues at the JSON-shadow level (JSON still being written) |
| PR-A2 ships before all callers are migrated | PR-A1 must be merged before A2; blocked at review level |
| Backup-based rollback fails (corrupt backup, missing fields) | Test `--rollback` mode in `tests/test_cutover_rollback.py` before A2 ships |
| Archived module silently re-enters via dynamic import | `grep -r "importlib.*signal_store\|signal_store"` audit before A3 ships |
| StateStore has hidden non-migrated callers | A3 audit step explicitly enumerates callers before delete |

## References

- Spec: this file
- Phase 2 spec: `docs/superpowers/specs/2026-04-23-v4-db-phase2-design.md`
- Phase 3b spec: `docs/superpowers/specs/2026-04-24-v4-db-phase3b-telegram-helpers-design.md`
- Cutover playbook: `docs/plays/v4-db-phase2-cutover-playbook.md`
- Phase 2 PR: #31
- Phase 3b PR: #33
- `_SignalAdapter` fix PR: #34
- VaR fix PR: #32
