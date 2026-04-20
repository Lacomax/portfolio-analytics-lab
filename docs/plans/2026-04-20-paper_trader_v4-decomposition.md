# PaperTraderV4 decomposition — design doc

**Date**: 2026-04-20
**Status**: Design only — execution deferred to dedicated sessions
**Est. effort**: 3-4 focused sessions (~8-10 commits across 3 extractions)
**Risk**: MED-HIGH — production daemon, 5-portfolio state, IB integration
**Prereq**: IndicatorPipeline + scorer modules extracted; BaseExecutor
Protocol landed (v3.103.0); StateManager already extracted

## Current state

`paper_trader_v4.py` is **1,705 LOC** with the `PaperTraderV4` class spanning
~1,410 of those. Method distribution (after prior extractions of
`StateManager`, `Scanner`, `EntryPipeline`, `ExitPipeline`):

| Method | LOC | Concern |
|---|---|---|
| `__init__` | 178 | DI wiring + IB bootstrap |
| `_init_ib_connection` | 169 | IB executor setup + handshake |
| `_periodic_ib_reconciliation` | 120 | IB ↔ paper state diff |
| `_process_ib_close_requests` | 183 | IPC queue drain + IB flatten |
| `run_cycle` | 322 | Main orchestration |
| `run` | 204 | Main loop + exception handling |
| `_on_circuit_breaker_trip` | 35 | Telegram + state on halt |
| `_on_ib_orphan` / `_on_ib_error` | 23 | IB callback handlers |
| other | ~120 | VIX, heartbeat, decision log |

Two thirds of the class (**~775 LOC**) is IB-integration concern. The
remaining third is orchestration (`run`, `run_cycle`) plus a thin shell
of callbacks, metadata updates, and state wiring.

## Why this class is different from UnifiedSignalScorer

`UnifiedSignalScorer` was a god-scorer — pure-logic math with a
composition problem. Extraction produced `IndicatorPipeline` + 5
component scorers + 4 helpers, and a `SignalComposer` design (deferred).

`PaperTraderV4` is a god-*daemon*: it owns a long-running event loop,
external I/O, and cross-process IPC. Extraction targets are not pure
functions but **components with lifecycles** (IB connection, close-
request queue, reconciliation loop). The composition problem is
different: the daemon must orchestrate the components' lifecycles,
handle their failures, and sequence their side effects.

## Proposed extraction clusters

### Cluster A — IBIntegration component (~470 LOC → new module)

Group: `_init_ib_connection`, `_periodic_ib_reconciliation`,
`_process_ib_close_requests`, `_on_ib_orphan`, `_on_ib_error`, the IB
nightly-reset window logic (lines ~1060-1108 of `run_cycle`), and the
fields `self._ib_executor`, `self._ib_reconciler`, `self._ib_error_cd`.

**Target module**: `src/paper_trading/ib_integration.py`

**Target API**:

```python
class IBIntegration:
    def __init__(
        self,
        *,
        config: IBExecutorConfig,
        logger: logging.Logger,
        notifier: TelegramNotifier,
        portfolios: dict[str, Portfolio],
    ) -> None: ...

    @property
    def executor(self) -> IBExecutor | None: ...

    def bootstrap(self) -> None: ...   # was _init_ib_connection
    def tick(self) -> None: ...         # per-cycle maintenance (reset window, reconnect, reconcile, process queue)
    def shutdown(self) -> None: ...     # clean disconnect
```

`PaperTraderV4.run_cycle` becomes one call: `self.ib.tick()`. The
`__init__` loses ~150 LOC of IB bootstrap. `run_cycle` drops ~100 LOC
of the nightly-reset + reconnect + reconcile block.

**Open questions**:
- Circuit-breaker trip handler (`_on_circuit_breaker_trip`) touches IB
  for the flatten-on-halt case. Should the circuit breaker own the
  flatten call, or should `PaperTraderV4.run_cycle` check and dispatch?
  → **Recommendation**: keep the callback in `PaperTraderV4` (it owns
  the portfolio map); it delegates to `self.ib.flatten_all()` for
  execution. The callback is policy; IB is mechanism.
- Reconciliation cadence (currently every N cycles) is hardcoded. Move
  to `IBExecutorConfig.reconciliation_interval_cycles`? → **yes**,
  config-driven is cleaner than magic constant.

### Cluster B — CycleRunner (main loop) (~500 LOC → new module)

Group: `run_cycle` body (minus the IB block now in `IBIntegration.tick`),
`run` main loop, VIX update, heartbeat write, decision log.

**Target module**: `src/paper_trading/cycle_runner.py`

**Target API**:

```python
class CycleRunner:
    def __init__(
        self,
        *,
        portfolios: dict[str, Portfolio],
        scanner: Scanner,
        entry_pipeline: EntryPipeline,
        exit_pipeline: ExitPipeline,
        state_manager: StateManager,
        ib_integration: IBIntegration | None,
        circuit_breaker: CircuitBreakerManager,
        regime_detector: MarketRegimeDetector,
        notifier: TelegramNotifier,
        logger: logging.Logger,
    ) -> None: ...

    def run_cycle(self) -> None: ...
    def run_loop(self, interval: int = 300) -> None: ...
```

`PaperTraderV4` now becomes a thin wrapper that wires dependencies and
delegates `run_cycle`/`run` to the runner. The class shrinks to
~200-300 LOC of DI wiring + facade.

**Open questions**:
- Where does VIX + regime live? They're per-cycle reads that influence
  both scan + entry + circuit breaker. → **Recommendation**: keep as
  state on `CycleRunner` itself (updated inside `run_cycle`). Not
  worth a `RegimeContext` DTO yet — only 3 fields (vix, regime,
  crypto_regime) and one writer.
- Error handling in `run` (keyboard interrupt, broad `except Exception`).
  Currently 3 layers deep. → **Recommendation**: keep the broad catch
  in `CycleRunner.run_loop` but extract the shutdown sequence
  (`_save_state`, `ib.shutdown`, telegram send) to a `_graceful_shutdown`
  method.

### Cluster C — Callbacks + facade cleanup (~100 LOC)

Group: `_on_circuit_breaker_trip`, `_log_decision`, `_write_heartbeat`,
`_get_vix_adjustment`, `_get_transition_state`.

**Recommendation**: don't extract into a separate module. These are
glue — bindings between components that know about cross-cutting
concerns (portfolios × notifier × state). A flat class with 5 small
methods is fine. The alternative (a `Callbacks` module that still
needs `self.portfolios`, `self.telegram`, etc.) adds ceremony without
a real coupling win.

`PaperTraderV4` post-extraction shape:

```python
class PaperTraderV4:
    def __init__(self, ...): ...  # DI wiring only (~50 LOC, down from 178)

    # 3 thin facades
    def run_cycle(self) -> None:
        return self._runner.run_cycle()

    def run(self, interval: int = 300) -> None:
        return self._runner.run_loop(interval)

    def print_status(self) -> None: ...  # unchanged, pure presentation

    # 5 small callbacks (~80 LOC total)
    def _on_circuit_breaker_trip(...): ...
    def _on_ib_orphan(...): ...
    def _on_ib_error(...): ...
    def _log_decision(...): ...
    def _write_heartbeat(...): ...
```

Target LOC: **~350-400**, down from 1,410.

## Migration plan (3 sessions)

### Session 1 — Cluster A (IBIntegration)

| # | Commit | LOC delta | Risk |
|---|---|---|---|
| 1 | Skeleton `IBIntegration` in new module, no behavior yet | +200 | LOW |
| 2 | Move `_init_ib_connection` + `_ib_error_cd` + nightly-reset block | +0 / −250 | MED (live daemon) |
| 3 | Move `_periodic_ib_reconciliation` + `_process_ib_close_requests` | +0 / −300 | MED-HIGH (close queue is hot) |
| 4 | Unit tests for `IBIntegration.tick()` with mocked IBExecutor | +150 | LOW |

Net after session 1: **~−200 LOC** on `paper_trader_v4.py`, new
module ~450 LOC, tests ~150 LOC.

### Session 2 — Cluster B (CycleRunner)

| # | Commit | LOC delta | Risk |
|---|---|---|---|
| 5 | Skeleton `CycleRunner` with `run_cycle` stub delegating back | +80 | LOW |
| 6 | Move `run_cycle` body (orchestration minus IB block) | +350 / −320 | HIGH (main loop) |
| 7 | Move `run` main loop + shutdown sequence | +200 / −200 | HIGH (daemon) |
| 8 | Integration tests for `CycleRunner` against fake portfolios | +200 | LOW |

Net after session 2: `paper_trader_v4.py` drops to ~400 LOC; cycle_runner
~550 LOC; tests +200.

### Session 3 — polish + dashboard/CLI updates

| # | Commit | LOC delta | Risk |
|---|---|---|---|
| 9 | Slim `PaperTraderV4` to facade: delete dead fields, consolidate DI | +0 / −100 | LOW |
| 10 | Update `scripts/serve_dashboard.py`, `cli/status.py`, telegram cmds to query `runner` / `ib` directly where useful | ±50 | LOW |

## Risks + mitigations

- **R1: Live daemon breakage during session 1 commit 2.** Moving
  `_init_ib_connection` with its 169 LOC of handshake + error handling
  is the riskiest single step. Mitigation: move with **zero logic
  change** — pure relocation. PR body lists exact line-by-line origin.
  Run a `--dry-run` smoke test (new flag that exercises bootstrap
  without entering the main loop) before merging.
- **R2: IPC close-request queue under race.** `_process_ib_close_requests`
  drains `data/ib_close_requests.json` which telegram writes to. During
  migration, ensure atomic JSON-file semantics are preserved (the
  StateStore `ipc_queue` namespace handles this).
- **R3: Circuit-breaker callback loses access to `self.ib`.** The
  flatten-on-halt path calls `self._ib_executor.flatten_position()`. In
  the new shape it becomes `self.ib.executor.flatten_position()`.
  Mitigation: expose `IBIntegration.flatten_all()` as a higher-level
  method that handles the connection check + iteration, and have the
  callback call THAT.
- **R4: Tests fixture blast radius.** `tests/test_paper_trader_v4_*`
  (12 files) instantiate `PaperTraderV4` directly. Most use DI so they
  won't break, but any that touch `.run_cycle` internals will. Audit
  pre-session-2.
- **R5: Reconciliation timing drift.** If `IBIntegration.tick()` runs
  reconciliation on a different cadence than the current
  `scan_count % N == 0` check, the first few days of live trading
  post-migration could run reconciliation too often or too rarely.
  Mitigation: preserve `self._last_reconcile_scan` as a
  `CycleRunner`-owned counter and pass scan count explicitly.

## Acceptance criteria

- [ ] `paper_trader_v4.py` LOC ≤ 450 (from 1,705).
- [ ] `src/paper_trading/ib_integration.py` exists, ≤ 500 LOC.
- [ ] `src/paper_trading/cycle_runner.py` exists, ≤ 600 LOC.
- [ ] Full test suite green (3358+ passes).
- [ ] **Live smoke test**: start `paper_trader_v4 --status`, confirm
      IB reconciliation still runs on the correct cadence, heartbeat
      updates every cycle, telegram `/status` returns correct state.
- [ ] Dashboard renders equity chart identical pre/post.
- [ ] One full scan cycle post-migration with IB connected — no new
      ORPHAN, PROTECT, or SYNC warnings that weren't in the baseline.

## Out-of-scope (follow-ups)

- **`_init_ib_connection` simplification**: the 169-LOC handshake has
  layers of try/except for TWS quirks. Moving it preserves the
  behavior; simplification is a separate refactor that needs careful
  IB-side testing.
- **Decision log + heartbeat migration to StateStore**: both are
  already written through `StateManager`. No change needed.
- **Replacing `TelegramNotifier` shim with the real telegram module**:
  orthogonal to this decomposition.
- **SignalComposer extraction (Task #7 step 8)**: independent. Can
  land before or after this.

## How to resume

1. Open branch `paper_trader/ib-integration` (or sequential branches
   per session).
2. Read this doc + `docs/plans/2026-03-02-unified-executor-plan.md`
   (BaseExecutor context) + CLAUDE.md (IB + circuit breaker rules).
3. **Start session 1 cold** — fresh context, call advisor on the
   extraction seam before committing any code.
4. Live smoke test between every commit that touches the daemon.
5. PR review: 24h paper-trading burn-in on a dev branch before merging
   to main.
