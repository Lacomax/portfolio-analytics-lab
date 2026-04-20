# Portfolio StateStore migration — execution plan

**Date**: 2026-04-20
**Status**: **C1 landed (commit 3795842). C2-C5 pending, dedicated sessions required.**
**Est. effort**: 1-2 focused sessions (~3-5 commits)
**Risk**: HIGH — main paper-trading state file, 15+ consumer files, live daemon impact
**Prereq**: 6/7 StateStore namespaces already migrated

## Execution log

- **2026-04-20 — C1 landed (3795842)**: Dual-write only. No one-shot
  migration, no reader flips. `StateManager._save_state_internal` now
  writes legacy + StateStore shadow in parallel. Legacy file remains
  authoritative; all 15+ readers unchanged. Safe indefinite pause
  state. User explicitly skipped C2 (live-daemon risk) this session.
- **Next session**: start C2 cold. First action should be
  `python paper_trader_v4.py --status && python telegram_daemon.py
  --status` to confirm StateStore is populated (not empty), then add
  the one-shot legacy → StateStore copy in `load_state` before
  touching any reader.

## Scope

Migrate `data/paper_trading_v4.json` (the main 5-portfolio state) from direct
file I/O in `StateManager` to StateStore namespace `portfolio/v4`.

Unlike the 6 completed namespaces, `portfolio` carries four complications:

1. **Backup rotation** — `_save_state_internal` creates daily + timestamped
   backups (`paper_trading_v4.<date>.daily`, `paper_trading_v4.<ts>.backup`).
   The rotation pruning logic (keep last N dailies, last 20 timestamped)
   needs to survive the migration.
2. **Schema migration on read** — `load_state` runs `_migrate_state` for
   `schema_version < CURRENT_SCHEMA_VERSION`. Each migration step
   (`_migrate_v1_to_v2` etc.) operates on a raw dict. StateStore already
   tags `_schema_version` on write, so we need to reconcile StateStore's
   schema-versioning with the existing `schema_version` key.
3. **15+ readers** — paper_trader_v4, telegram_daemon, 4 command modules
   (analytics/basic/market/actions), scheduler, 3 analysis scripts
   (analyze_crypto_vs_stocks, analyze_portfolio_performance,
   analyze_trade_patterns), monitor_loop, generate_workflow_pptx,
   serve_dashboard. Each currently reads via `safe_read_json(STATE_FILE)`
   or `async_read_json(STATE_FILE)`.
4. **File size** — ~1.5 MB (5 portfolios × positions + trades history +
   recently_closed). Every scan cycle writes; `StateStore.transact()`
   serialises a fresh JSON per transaction. Writes are already hot.

## Non-goals

- Do NOT change the payload shape. The dict written is identical to today's.
- Do NOT reorganise backups into StateStore. Backups remain disk files in
  `data/` (rotation logic unchanged).
- Do NOT deprecate `STATE_FILE` as a module constant — it's imported by
  dozens of callsites and used by test fixtures; it becomes a back-compat
  alias that points at the StateStore-backed path.

## Target design

### StateStore layout

| Key | Payload | Writer | Readers |
|-----|---------|--------|---------|
| `portfolio/v4` | Full 5-portfolio state dict | `StateManager._save_state_internal` | all 15 consumers |

### Schema versioning split

Keep the existing `schema_version: <int>` inside the payload (consumed by
`_migrate_state`). StateStore's own `_schema_version` is a separate envelope
key — they coexist without conflict:

```json
{
  "_schema_version": 1,          // StateStore envelope (fixed)
  "schema_version": 2,           // payload-internal (migrated)
  "version": "v4",
  "timestamp": "...",
  "portfolios": { ... },
  "metadata": { ... }
}
```

When `StateStore.read` returns the payload, the envelope key is stripped;
`_migrate_state` continues to read `payload["schema_version"]`.

### Backup rotation

`_save_state_internal` still:

1. Copies the **live** StateStore file to
   `data/paper_trading_v4.<date>.daily` (first write of the day).
2. Copies to `data/paper_trading_v4.<ts>.backup` on every write.
3. Prunes: keep 7 dailies, 20 timestamped.

The backup source changes from `self.state_file` to the StateStore-backed
path (`StateStore().root / "portfolio" / "v4.json"`). Because backups are
just `shutil.copy2` of a finished file, the switch is transparent: the
StateStore path IS the live file after `write` returns.

One subtle difference: with the legacy filesystem layout, a backup captured
the raw payload without any wrapper; with StateStore, backups now include
the `_schema_version` envelope key. That's harmless — restoring a backup
means reading it via StateStore, which strips the key on read.

### Migration strategy

**Atomic big-bang per-reader, sequenced:**

1. **Writer first, single commit:** `StateManager.save_state` ->
   `_save_state_internal` switches to StateStore. Backup rotation continues
   to work because `STATE_FILE` becomes a back-compat alias that resolves
   to `StateStore.root / "portfolio" / "v4.json"`.
2. **Legacy one-shot migration:** on first `load_state`, if
   `data/paper_trading_v4.json` exists and StateStore is empty, copy it
   into StateStore then delete the legacy file. Backup files in
   `data/paper_trading_v4.*.backup` / `*.daily` are left alone (they
   retain their original location).
3. **Reader migration, single commit per cluster:**
   - Cluster A: `paper_trader_v4` + `telegram_daemon` (main daemons).
   - Cluster B: 4 telegram command modules (analytics/basic/market/
     actions) + scheduler.
   - Cluster C: analysis scripts + monitor_loop + serve_dashboard.
   - Each cluster commit: change `safe_read_json(STATE_FILE)` ->
     `StateStore().read("portfolio", "v4", schema_version=1)`. Handle the
     `None` return case (previously a missing file returned `{}`).
4. **Test fixture cleanup commit:** update any test fixture that writes
   raw JSON to `tmp_path / "paper_trading_v4.json"` to instead seed via
   `StateStore.write`.

### Per-commit size/risk

| Commit | Files | LOC delta | Tests touched | Risk |
|--------|-------|-----------|---------------|------|
| C1: Writer + one-shot migration | `state_manager.py` + tests | +~50 / -~30 | ~10 | MED |
| C2: Cluster A readers | `paper_trader_v4.py`, `telegram_daemon.py` | +~10 / -~15 | ~5 | HIGH (live daemons) |
| C3: Cluster B readers | 4 telegram modules + scheduler | +~15 / -~20 | ~10 | MED |
| C4: Cluster C readers | 3 analysis scripts + dashboard + monitor | +~10 / -~15 | ~3 | LOW (read-only) |
| C5: Test fixtures + cleanup | test_state_manager + misc | +~20 / -~30 | ~15 | LOW |

Total: ~5 commits, net ~-55 LOC, ~43 tests affected.

## Risks + mitigations

- **R1: Live daemon breakage between commits.** If C1 lands but C2 is
  still pending, paper_trader writes to StateStore but readers still read
  the legacy file. Mitigation: C1's legacy one-shot migration + keep the
  legacy file in sync for one release (write to BOTH), then flip readers
  atomically in C2. Alternative: land C1 + C2 same day, same PR, behind
  a feature flag.
- **R2: Backup rotation misses the new path.** Mitigation: unit tests that
  assert backup files are created under `data/` after a write, and that
  daily rotation still prunes correctly.
- **R3: `transact()` serialises 1.5 MB on every write — perf regression.**
  Current `safe_write_json` also serialises the whole file, so net parity.
  But `transact()` also re-reads under lock. Benchmark before/after and
  only proceed if scan-cycle p95 write latency stays within 10%.
- **R4: Schema migration conflicts with StateStore envelope.** Mitigation:
  unit test that loads a v1 payload (pre-migration) through StateStore and
  confirms `_migrate_v1_to_v2` fires correctly.
- **R5: Test state leakage into production `data/state/`.** The existing
  `tmp_path` isolation pattern via `monkeypatch.setattr(store_mod,
  "_DEFAULT_ROOT", tmp_path / "state")` works; make it an autouse fixture
  in `conftest.py` for `tests/test_state_manager.py` and `tests/
  test_paper_trader_v4*.py`.

## Acceptance criteria

- [ ] `data/paper_trading_v4.json` no longer exists after first
      `save_state` (moved to `data/state/portfolio/v4.json`).
- [ ] Backup rotation continues: `data/paper_trading_v4.2026-04-20.daily`
      and `data/paper_trading_v4.<ts>.backup` created under `data/` as before.
- [ ] Every reader in the 15-file list uses `StateStore().read("portfolio",
      "v4")` — no direct `safe_read_json(STATE_FILE)` in production code
      (tests + generator scripts exempt).
- [ ] `safe_write_json` no longer imported in `state_manager.py`.
- [ ] Full test suite green; `pytest -q -m "not slow"` = 3358+ passes.
- [ ] Live smoke test: start `paper_trader_v4 --status`, verify it reads
      StateStore. Start `telegram_daemon --status`, verify same.
- [ ] Dashboard (`scripts/serve_dashboard`) renders equity chart identical
      pre/post migration.

## Out-of-scope (follow-ups)

- Replacing `STATE_FILE` Path constant with a function call — renaming 15+
  imports is churn unrelated to the migration's correctness.
- Consolidating backup rotation into StateStore itself — it's orthogonal
  to the persistence layer and already works.
- Optimising `transact()` for large payloads (streaming / delta writes).
  Current hot-path performance is acceptable; revisit only if R3
  benchmarks show > 10% regression.

## How to resume

1. Open a dedicated branch `statestore/portfolio-migration`.
2. Implement C1 (writer + one-shot migration) — test + smoke.
3. Implement C2 (Cluster A readers) — smoke on a dev paper_trader instance.
4. Implement C3-C4 (Clusters B+C) — run full suite.
5. Implement C5 (test fixtures) — close out.
6. PR review: run paper_trader + telegram_daemon + dashboard concurrently
   for at least one scan cycle to confirm no cross-daemon state drift.
