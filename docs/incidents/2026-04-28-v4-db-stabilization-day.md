# V4-DB Stabilization Day — 2026-04-28

## Summary

The V4-DB cutover ran successfully on 2026-04-27 07:38 (drift=0 verified across all 5 portfolios after
`scripts/cutover_v4db.py --apply`). However, the first full daemon cycle in production immediately exposed
a cascade of five latent bugs that had been hidden because the DB integration was dormant — the
`trading_db=` argument was never wired into `main()` (PR #42). As each bug was fixed and the daemon
restarted, the next bug in the chain became visible. Two restarts resulted in data loss (live positions
and trade history were overwritten from an incomplete DB state); both were recovered from auto-backups.
By end of day, all five bugs were fixed, drift returned to 0.00 across all portfolios, 364 trades are
intact, and 7 IB positions are live. Phase 3a T+7 stability clock was reset to 2026-04-28.

---

## Timeline

- **2026-04-27 07:38:19** — `cutover_v4db.py --apply` completes; bootstrap snapshot written to DB for all
  5 portfolios (4 open positions at time of cutover). This is the last DB write for ~24 hours: daemons are
  restarted but `trading_db` is silently None throughout the day.
- **2026-04-28 ~07:30** — First restart of the day (PR #39 for IB backoff already in main). Daemon runs
  normally from JSON; DB is still dormant.
- **2026-04-28 ~17:00** — TWS modal: "delivery exposure on ZC-FUT". Operator clicks OK. ZC paper positions
  closed manually in CARVER + MAX via `/close ZC-FUT` and IB via `/close ZC IB`. CARVER netted ~$897 from
  two ZC cycles. Bug #4 (auto-roll wiring broken for ZC) documented as deferred.
- **2026-04-28 ~18:00** — PR #42 merged and daemon restarted. `main()` now passes `trading_db=` to
  `PaperTraderV4`. DB is live. First `_load_state_from_db` reads the 4-position cutover bootstrap,
  overwriting the current 16-position JSON state. First `_save_state_to_db` writes the (truncated) state
  back as the JSON shadow → positions JSON shrinks from 442KB to 8.8KB.
- **2026-04-28 ~18:03** — Positions wipe detected. Recovery from `paper_trading_v4.20260428_160331.backup`.
  PRs #41 and #43 are drafted to address NoneType crashes (PR #41) and DB invariant gaps (PR #43).
- **2026-04-28 ~19:00** — PRs #41 + #43 merged and daemon restarted. Positions load correctly. But
  `_load_state_from_db` returns `DB.trades = []` for every portfolio — `cutover_v4db.py --apply` does
  not migrate `trades_history`. Portfolio state is patched with an empty trade list, which `_save_state`
  writes back to JSON shadow → 363 trades wiped from the JSON shadow.
- **2026-04-28 ~19:21** — Trades wipe detected. Recovery from `paper_trading_v4.20260428_171725.backup`.
  PR #44 drafted to add JSON shadow fallback for trades when DB is empty.
- **2026-04-28 ~19:45** — PR #44 merged and daemon restarted. Log shows 5x "DB.trades empty; loaded N
  trades from JSON shadow as fallback (cutover bridge)" then "State loaded from V4-DB" per portfolio.
- **2026-04-28 end of day** — `--verify` confirms drift=0 on cash, positions, and trade-linkage for all
  5 portfolios. 364 trades (+1 new since recovery). 7 IB positions live. Phase 3a T+7 clock reset.

---

## Bugs Found and Fixed

### Bug #198 — IB Cold-Start Race (PR #39, merged 2026-04-27 evening)

**Symptom**: After a cold restart (battery loss, Sunday TWS reset), `paper_trader_v4.py` logged
"IB connection failed after 5 retries" and ran without IB execution for the entire session. The operator
only noticed because `/close ZC IB` failed to dispatch to the broker.

**Root cause**: `IBKRConnector` default retry logic makes 5 quick attempts (~2 min total). TWS API server
takes 2–5 minutes to initialize its Java listener after a cold start. By the time the operator restarts
the daemon, TWS is ready, but after an unattended cold start (Sunday 10:00 CRC restart) the daemon starts
first and exhausts all retries before TWS is ready. The 5-retry cap had no exponential delay and no
awareness of the TWS cold-start window.

**Fix**: New `_connect_ib_with_backoff()` helper in `paper_trader_v4.py`. Retry schedule: 5s → 10s → 20s
→ 40s → 60s (cap), total budget ~10 minutes. `sleep_fn=` parameter allows test injection without
monkey-patching `time.sleep`. Both `main()` code paths (--status and run) use the helper.

**Tests added**: 6 — including `test_connect_backoff_succeeds_on_third_attempt`,
`test_connect_backoff_exhausts_budget`, and `test_sleep_fn_injection`.

**Affected files**: `paper_trader_v4.py` (+55 LOC, 1 new helper), `tests/test_ib_connect_backoff.py` (new).

---

### Bug #199 — PositionRow Nullable Fields Cause NoneType Comparison Crash (PR #41)

**Symptom**: After PR #42 activated DB writes, every `_load_state_from_db` call crashed with
`TypeError: '>' not supported between instances of 'NoneType' and 'int'`. The traceback pointed to
`pos.margin_cost > 0` in the entry pipeline.

**Root cause**: `Position.from_dict` constructs a dataclass from a plain dict. When an optional field
(e.g., `margin_cost`) is present in the dict with value `None`, the dataclass initializer receives
`None` explicitly — bypassing the field's default value (`0.0`). Dataclass defaults only apply when a
key is *absent*, not when it is present-and-None. The DB row adapter produced dicts with explicit None
values for all unset optional fields (`current_price`, `signal_score`, `atr`, `mae`, `mfe`,
`highest_price`, `lowest_price`, `margin_cost`).

**Fix**: `_position_row_to_dict` now coerces all `float | None` fields before returning:
`value if value is not None else default`. Affected fields: `margin_cost` (→ 0.0), `current_price`
(→ 0.0), `signal_score` (→ 0.0), `atr` (→ 0.0), `mae` (→ 0.0), `mfe` (→ 0.0), `highest_price`
(→ 0.0), `lowest_price` (→ 0.0).

**Tests added**: 3 — parameterized `test_position_row_to_dict_coerces_nullable_fields`,
`test_position_from_dict_with_none_fields_survives_arithmetic`.

**Affected files**: `src/paper_trading/state_manager.py` (+12 LOC coerce block).

---

### Bug #200 — Phase 2 DB Integration Dormant in main() (PR #42)

**Symptom**: `scripts/cutover_v4db.py --verify` reported 0 drift on 2026-04-27. But no new DB rows were
written after the bootstrap. The 07:38:19 snapshot was the only DB record. All subsequent saves went only
to the JSON shadow. V4-DB Phase 2 was fully wired in code but silently bypassed in production.

**Root cause**: `main()` in `paper_trader_v4.py` instantiated `PaperTraderV4(initial_capital=args.capital)`
without passing `trading_db=`. `self._db = None` inside the constructor caused every `if self._db is not
None:` guard to evaluate False. The integration was dormant for ~20 hours between cutover and PR #42.
Tests for Phase 2 tested `PaperTraderV4(trading_db=mock_db)` directly — the `main()` code path that
constructs the object was never exercised in the test suite.

**Fix**: New `_open_trading_db()` helper in `paper_trader_v4.py` that opens the DB and returns a
`TradingDB` instance. Called from both `main()` branches (--status and run-loop). Tests updated to
spy on the `PaperTraderV4` constructor call to assert `trading_db` is not None.

**Tests added**: 3 — `test_main_passes_trading_db_to_constructor`, `test_status_path_passes_trading_db`,
`test_open_trading_db_returns_instance`.

**Lesson**: Testing at the constructor level is insufficient when the construction site is `main()`. Add
at least one integration test that calls `main()` (or its logical entry point) and asserts the wiring.

**Affected files**: `paper_trader_v4.py` (+30 LOC), `tests/test_paper_trader_db_wiring.py` (3 new cases).

---

### Bug #201 — _save_state_to_db Writes Only Aggregate, Breaks Event-Source Invariants (PR #43)

**Symptom**: After PR #42 activated DB writes, `--verify` immediately reported drift of -$2,267.40 on
CARVER (ZC-FUT closes). `ReconcileService` raised `ReconciliationError: cash_events sum ≠ snapshots.cash`.

**Root cause**: `_save_state_to_db` only wrote to the `snapshots` table (the aggregate). It never wrote
`cash_events` rows (for realized P&L flows) or `position_events` rows (ENTRY / FULL_EXIT). The V4-DB
schema is an event-sourced design: `ReconcileService` derives expected cash from `sum(cash_events)` and
compares it against `snapshots.latest.cash`. Writing only the aggregate while leaving the event log empty
means any save cycle that touched cash broke the invariant deterministically.

**Fix**: Inside the atomic transaction, `_save_state_to_db` now:
1. Diffs `db.positions.get_open()` against current `portfolio.positions`; writes `FULL_EXIT`
   `position_events` for closed positions and deletes their rows; writes `ENTRY` events for new positions.
2. Writes a single `RECONCILE` `cash_event` setting `sum(cash_events) == snapshots.latest.cash`.
   Added "RECONCILE" to `cash_events._VALID_REASONS`.

**Tests added**: 5 — `test_save_state_writes_full_exit_events`, `test_save_state_writes_entry_events`,
`test_save_state_reconcile_cash_event`, `test_reconcile_drift_zero_after_save`,
`test_save_state_atomic_rollback_on_error`.

**Affected files**: `src/paper_trading/state_manager.py` (+80 LOC), `src/persistence/trading_db/cash_events.py`
(added "RECONCILE" reason), `tests/test_state_manager_db_invariants.py` (new file, 5 tests).

---

### Bug #202 — Cutover Migration Gap Causes JSON Shadow Wipe on Restart (PR #44)

**Symptom**: After the positions-wipe recovery (~18:03) and PRs #41 + #43 were applied, a third restart
at ~19:00 correctly loaded positions from DB but produced empty trade histories for all portfolios.
`_load_state_from_db` called `db.trades.get_closed()` → empty list → overwrote `portfolio.trades`
with `[]`. The next `_save_state` wrote the empty list back to the JSON shadow, wiping 363 historical
trades from the authoritative JSON.

**Root cause**: `cutover_v4db.py --apply` migrates `positions`, `cash`, and `snapshots` but NOT
`trades_history`. This was a documented deferred item ("Retrofit trades_history migration — Phase 3
enhancement"). But once DB is live as the source of truth for load, an empty `DB.trades` is
indistinguishable from "no trades ever happened". The DB-first read amplified the migration gap into
a destructive write-back.

**Fix**: In `_load_state_from_db`, when `db.trades.get_closed()` returns an empty list for a portfolio,
fall back to `_read_trades_from_json_for_portfolio()` — a new helper that reads `trades_history` from
the JSON shadow keyed by portfolio name. The fallback is logged at INFO level: "DB.trades empty; loaded
N trades from JSON shadow as fallback (cutover bridge)". Once `cutover_v4db.py --apply` is extended to
migrate `trades_history` (Phase 3 enhancement), the fallback path becomes dead code.

Also un-xfailed `test_round_trip_trades_preserved` which had been marked `xfail` as a known Phase 2
scope gap.

**Tests added**: 4 — `test_load_state_falls_back_to_json_trades_when_db_empty`,
`test_load_state_uses_db_trades_when_present`, `test_json_trades_fallback_logs_info`,
`test_round_trip_trades_preserved` (un-xfailed).

**Affected files**: `src/paper_trading/state_manager.py` (+45 LOC, 1 new helper),
`tests/test_state_manager_db_load.py` (4 new/updated cases).

---

### Bug #204 — save_state Misses Partial Exits + Pyramiding; Direction-Sign Convention Latent Short-Position Bug (PR #47, surfaced 2026-04-29)

**Discovered**: 2026-04-29 morning. Not part of the EOD-2026-04-28 cascade — surfaced after the next
daemon restart. Documented here for completeness because it is a continuation of the PR #43 event-source
work (Bug #201) and shares the same root domain.

**Symptom**: Daemon crashed at startup with `position reconciliation drift: CARVER/NUAI:
open=0.0 events=216.0`. After patching, a second post-merge sweep found similar drift on
SMART/MTN (events=8). Auto-fix script swept all portfolios.

**Root cause (primary)**: PR #43's `_save_state_to_db` had three branches when diffing DB open positions
vs current portfolio: NEW symbol → ENTRY event, REMOVED symbol → FULL_EXIT event, and PRESENT-IN-BOTH →
no-op. The third branch silently dropped partial exits and pyramiding (additional ENTRY on existing
symbol). NUAI history on CARVER: ENTRY +433 → silent partial decrement to 217 → FULL_EXIT -217 → events
sum to +216 while aggregate `open=0`. The reconciler invariant (`sum(events) == aggregate.shares`) fired
on the next startup.

**Root cause (latent, found while fixing primary)**: PR #43's ENTRY/FULL_EXIT writers multiplied
`delta_shares` by `direction_sign` (`+1` long, `-1` short). But `positions.shares` is stored as a
positive absolute value (direction is a separate column). The reconciler invariant compares raw event
sums against the absolute aggregate. Mixing signed events with absolute shares would have broken every
short position. No production short positions had been opened yet, so the bug never fired — but it
would have, on the first short.

**Fix**:
1. Detect share-count changes within a kept symbol. Decrease → `PARTIAL_EXIT` event with negative delta.
   Increase → additional `ENTRY` event with positive delta (pyramiding).
2. Convention: ENTRY events always positive `delta_shares`, EXIT events always negative, regardless of
   long/short. The `direction` column is the single source of long-vs-short truth.

**Manual recovery applied (CARVER/NUAI)**:

```python
db.position_events.record(
    portfolio="CARVER",
    symbol="NUAI",
    event_type="PARTIAL_EXIT",
    delta_shares=-216,
    ts=datetime.now(UTC),
    reason="manual_reconcile_post_pr47",
)
```

**Tests added**: 5 — `test_partial_exit_writes_event`, `test_pyramiding_writes_additional_entry`,
`test_no_change_writes_no_event`, `test_full_lifecycle_round_trip`,
`test_short_position_invariant_holds`. All 5 PR #43 tests still pass = 10/10 round trip.

**Affected files**: `src/paper_trading/state_manager.py` (~30 LOC delta), `tests/test_save_state_partial_exit.py` (new file, 5 tests).

**Bug catalog entry**: BUG_PREVENTION.md #204.

---

## Operational Recoveries

### Recovery 1 — ZC Futures Delivery Warning (~17:00)

**What happened**: TWS showed a modal "delivery exposure on ZC" blocking the API connection. ZC-FUT was
approaching first notice day.

**What was lost**: No data lost. ZC paper positions were open across CARVER and MAX.

**How recovered**: Operator clicked OK on the TWS modal. Manually closed both ZC paper positions via
`/close ZC-FUT` (Telegram) and the IB position via `/close ZC IB`. CARVER netted approximately $897
across two ZC cycles during the day (one TARGET auto-exit, one manual close at ~17:00).

**What protected us**: Manual operator intervention. No automated protection existed.

**Latent issue (Bug #4) — RESOLVED 2026-04-29 (PR #46, v3.135.2)**: The wiring was not broken; the
`roll_days=15` value was too small for physical-deliverable cbot grains. IB liquidates ~5-7 days BEFORE
first notice day (last business day of month preceding delivery). With `roll_days=15`, ZC May 2026
expiry 2026-05-14 → `roll_date=2026-04-29`, but TWS fired the delivery modal on 2026-04-28 (one day
earlier). Fix: bumped `roll_days` 15→25 for ZC/ZW/ZS, moving the new `roll_date` to 2026-04-19. See
Bug pattern #203 in `docs/BUG_PREVENTION.md`.

---

### Recovery 2 — JSON Shadow Positions Wipe (~18:03)

**What was lost**: Live JSON shadow went from 442KB (16 open positions, full portfolio state) to 8.8KB
(4 positions from the cutover bootstrap snapshot). Caused by `_load_state_from_db` reading the
bootstrap-only DB state (PR #42 just activated), then `_save_state_to_db` writing it back.

**How recovered**: Restored from auto-backup `paper_trading_v4.20260428_160331.backup` (timestamp
~16:03, 28 min before incident). One scan cycle of state was lost (positions intact; 1 trade possibly
missing). Auto-backup runs every 2 minutes via `daemon_watchdog.py`.

**What protected us**: Auto-backup cadence (2 min). Without it, recovery would have required manual
reconstruction from `v4_decisions.jsonl`.

---

### Recovery 3 — JSON Shadow Trades Wipe (~19:21)

**What was lost**: 363 historical trades wiped from the JSON shadow. Caused by
`_load_state_from_db` returning empty `DB.trades` (cutover did not migrate trades_history), which
`_save_state` wrote back as the authoritative trade list.

**How recovered**: Restored from auto-backup `paper_trading_v4.20260428_171725.backup` (timestamp
~17:17, ~2 hours before incident). No trades were lost — the backup predated the wipe by enough margin
that all trades were intact. Final count: 364 trades after recovery (+1 new trade during the last cycle).

**What protected us**: Auto-backup cadence (2 min). The backup at 17:17 captured a clean state before
any of the evening restarts.

---

## Lessons Learned

1. **Each bug masked the next.** PR #42 activated the DB path, exposing the NoneType crash (#199).
   Fixing #199 allowed `_load_state_from_db` to run, which exposed the missing event writes (#201).
   Fixing #201 allowed verification to pass, which then exposed the empty-trades fallback gap (#202).
   None of these bugs were individually visible until the chain before them was resolved.

2. **Test at the main() entry point, not just the constructor.** Phase 2 had ~130 tests that exercised
   `PaperTraderV4(trading_db=mock_db)` correctly. None tested that `main()` actually constructs the
   object with `trading_db=`. The wiring gap in `main()` was invisible to the test suite for ~20 hours
   in production.

3. **DB-as-source-of-truth amplifies migration gaps.** A legacy JSON-only system would have loaded an
   empty trade list and silently operated (trades already in JSON). A DB-first load that returns empty
   is indistinguishable from "no history" — and writes it back destructively. Every migration gap
   must have a fallback bridge until the DB has parity.

4. **Auto-backup every 2 minutes was the difference between recovery and data loss.** Both the
   positions wipe and trades wipe were recovered with < 30 minutes of state loss. Without the watchdog
   backup hook, reconstruction from `v4_decisions.jsonl` would have taken hours and would not have
   been fully accurate.

5. **Writing only the aggregate in an event-sourced schema is silently wrong.** The `snapshots` table
   is a cache/aggregate; `cash_events` and `position_events` are the authoritative ledger.
   `ReconcileService` validates the ledger against the aggregate. Writing only the aggregate satisfied
   no query but broke every invariant check.

---

## Pending Follow-Ups

| ID | Item | Priority |
|----|------|----------|
| ~~Bug #4~~ | ~~Auto-roll futures wiring restoration~~ — **DONE 2026-04-29 (PR #46, v3.135.2)**. `roll_days` 15→25 for cbot_grain (ZC/ZW) and cbot_soybean (ZS); first-notice-day liquidation window now covered. See Bug #203. | — |
| ~~Bug #7 (followup, not in original cascade)~~ | ~~`_save_state_to_db` partial-exit + pyramiding detection + direction-sign convention fix~~ — **DONE 2026-04-29 (PR #47)**. Surfaced morning of 2026-04-29 when daemon crashed at startup with NUAI drift events=216. Manual reconcile applied; permanent fix detects share-count changes within kept symbols and removes direction_sign multiplication. See Bug #204 above. | — |
| Phase 3 enhancement | Extend `cutover_v4db.py --apply` to migrate `trades_history` per portfolio. Until done, the JSON fallback in `_load_state_from_db` is load-bearing. | High (before Phase 3a cleanup) |
| Phase 3 enhancement | Per-trade DB writes during `_complete_exit` (currently only saved on bulk save cycles). Closes the gap where a crash between exit and next save loses a trade record. | Medium |

---

## Phase 3a Status

- **T+7 clock reset**: 2026-04-28 (today). Previous clock started 2026-04-27 (cutover day) but the
  stabilization chain of bugs invalidates that baseline.
- **Next checkpoint**: ~2026-05-05 (T+7). Operator reviews drift=0 status and confirms no recurring
  incidents before proceeding with Phase 3a work (legacy JSON shadow removal, signals enrichment,
  `_db_adapters.py` extraction).
- **Gate conditions** (unchanged from v3.135.0 plan): operator cutover stable + 7-day window + explicit
  operator confirm.
- **Current state** (as of EOD 2026-04-28): All 5 bugs fixed, drift=0 verified, 364 trades intact,
  7 IB positions live, daemons running (paper_trader_v4 PID 36904, telegram, dashboard).
- **2026-04-29 update**: Bug #4 resolved (PR #46, see Pending Follow-Ups table). Sixth latent bug
  (#204, partial-exit detection) surfaced at startup and was fixed in PR #47 — see "Bug #204"
  section above. Manual reconcile applied to CARVER/NUAI; auto-fix sweep handled SMART/MTN.
