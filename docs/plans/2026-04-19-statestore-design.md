# Design — StateStore with versioned schema (Task #6 / Sugerencia #9)

**Date**: 2026-04-19
**Status**: Design only — execution deferred to a dedicated session
**Est. effort**: ~1 week focused work (multi-commit PR)
**Risk**: HIGH — touches every daemon that reads/writes state JSON files

## Problem

19 JSON state files in `data/` without a unifying schema or versioning
layer:

| File | Purpose | Writer | Readers |
|------|---------|--------|---------|
| `paper_trading_v4.json` | V4 portfolio state | paper_trader_v4 | telegram, dashboard |
| `ib_live_v4.json` | Legacy IB state | archived | telegram (legacy), dashboard |
| `heartbeat_v4.json` | Paper trader heartbeat | paper_trader_v4 | dashboard, telegram, daemon_watchdog |
| `heartbeat_ib_live_v4.json` | IB executor heartbeat | ib_executor | telegram, daemon_watchdog |
| `heartbeat_telegram.json` | Telegram daemon heartbeat | telegram_daemon | daemon_watchdog |
| `heartbeat_dashboard.json` | Dashboard heartbeat | dashboard server | daemon_watchdog |
| `v4_signals.json` | Real-time scan results | paper_trader_v4 | dashboard, telegram |
| `v4_decisions.jsonl` | Decision log (append-only) | paper_trader_v4 | dashboard, telegram /analyze |
| `ib_close_requests.json` | Close-from-telegram IPC | telegram_daemon | paper_trader_v4 |
| `close_requests.json` | Close-from-telegram IPC (paper) | telegram_daemon | paper_trader_v4 |
| `circuit_breaker_state.json` | Portfolio-level halt state | paper_trader_v4 | telegram /status |
| `circuit_breaker_ib_carver.json` | Per-portfolio halt (IB) | ib_executor | — |
| `paused_portfolios.json` | Per-portfolio pause toggles | telegram_daemon | paper_trader_v4 |
| `drawdown_overrides.json` | Daily drawdown overrides | telegram_daemon | paper_trader_v4 |
| `sector_cache.json` | Regime cache (TTL 10 min) | paper_trader_v4 | — |
| `symbol_registry.json` | Symbol metadata (read-only) | (generated) | all |
| `symbol_names.json` | Symbol → name lookup | (generated) | telegram display |
| `validated_watchlist.json` | Active symbols (read-only) | (generated) | all |
| `telegram_notifications.json` | Outbound Telegram queue | paper_trader_v4, ib_executor | telegram_daemon |
| `unsent_notifications.json` | Failed Telegram queue | telegram_daemon | telegram_daemon |

**Problems this causes** (ordered by severity):

1. **No schema versioning**: a schema change (e.g. add a field to
   `Position`) requires coordinated edits to ~5 writers and ~8 readers.
   Missed callsites → silent data loss.
2. **No atomicity**: read-modify-write cycles in different daemons are
   not coordinated. TOCTOU bugs (#11 in BUG_PREVENTION.md) are the
   canonical example — resolved per-site with FileLock instead of by
   the architecture.
3. **Fragmented read/write conventions**: some files use `safe_write_json`
   (atomic + FileLock), some don't. Some append (`jsonl`), some
   overwrite. Some have TTL, some don't.
4. **Four heartbeats for a single "is the bot alive?" question**:
   daemon_watchdog polls four files to know if anything is running.
5. **Orphaned state**: `ib_live_v4.json` is deprecated (v3.103.0) but
   still written by legacy code paths that were archived in v3.108.0.
   Nothing cleans it up.

## Target design

### Layer 1 — `StateStore` abstraction (new module `src/persistence/store.py`)

```python
class StateStore:
    """Namespace-partitioned JSON state with schema versioning + atomic RMW.

    One directory per namespace; one file per key. Schema version stored
    alongside each payload. Readers tolerate unknown-version (return None);
    writers tag with current version.
    """

    def __init__(self, root: Path = Path("data/state")): ...

    def read(
        self,
        namespace: str,
        key: str,
        schema: type[T],
    ) -> T | None:
        """Read + schema-validate. Returns None if missing or version mismatch."""

    def write(
        self,
        namespace: str,
        key: str,
        value: T,
        *,
        schema_version: int,
    ) -> None:
        """Atomic write (tmp → rename) under per-file FileLock."""

    @contextmanager
    def transact(
        self,
        namespace: str,
        key: str,
        schema: type[T],
    ) -> Iterator[T | None]:
        """Single-acquisition read-then-write. Yields the loaded value;
        caller mutates and the updated value is written on context exit.
        Prevents TOCTOU by construction.
        """
```

### Layer 2 — Namespace organization

| Namespace | Current files |
|-----------|---------------|
| `portfolio` | paper_trading_v4.json (the v4 portfolio state) |
| `heartbeat` | 4× heartbeat files → keyed by producer: `paper_v4`, `ib_executor`, `telegram`, `dashboard` |
| `breakers` | circuit_breaker_state.json + circuit_breaker_ib_carver.json |
| `pause` | paused_portfolios.json + drawdown_overrides.json |
| `ipc_queue` | close_requests.json + ib_close_requests.json + telegram_notifications.json + unsent_notifications.json |
| `cache` | sector_cache.json (TTL-aware) |
| `signals` | v4_signals.json (live) |
| `decisions` | v4_decisions.jsonl (append-only, handled separately) |
| `registry` | symbol_registry.json + symbol_names.json + validated_watchlist.json (read-only) |

### Layer 3 — Migration

Migration is a **big-bang swap** (not incremental) because the new
layout is on-disk incompatible with the old. The approach:

1. Implement `StateStore` + schemas in one commit (no callsite changes).
2. For each of the ~25 read/write sites, migrate in a single commit per
   namespace. Each commit deletes the old `data/<file>.json` path on
   first run and writes to `data/state/<ns>/<key>.json` instead.
3. **Backup step**: `data/` is backed up to `data/migrated-from-v3.json.bak`
   before any deletion; if something goes wrong, revert the commits and
   restore from the backup directory.

## Out-of-scope

- Migrating the `jsonl` decision log — append-only stream is a different
  access pattern; StateStore handles key-value, not event streams.
- Migrating `symbol_registry.json` / `symbol_names.json` /
  `validated_watchlist.json` — these are read-only at runtime, generated
  by scripts; no consolidation benefit.

## Open design questions

1. **Schema migration on read**: when schema version bumps (e.g. Position
   gets a new field), the old-format file is read. Do we (a) apply an
   in-memory migration registry, (b) require a offline migration script,
   or (c) reject and require manual rewrite? Current proposal: (a) with
   a `migrations/` directory of `v1_to_v2(old: dict) -> dict` functions.
2. **Heartbeat consolidation — one file with 4 entries, or 4 files in
   one namespace?** Four-in-one simplifies `daemon_watchdog` (read once,
   check four timestamps). One-per-process makes writes independent and
   avoids write conflicts if two daemons heartbeat simultaneously.
   Proposal: keep separate files (one per process), but under a single
   namespace so the polling consumer iterates the namespace.
3. **Who owns the `StateStore` instance?** Per-daemon singleton? Global
   module-level singleton? Proposal: module-level singleton keyed by
   `PROJECT_ROOT / "data" / "state"`, same pattern as `get_config()`.

## Done criteria

- [ ] `src/persistence/store.py` with `StateStore` + 100% test coverage
- [ ] Schema module per namespace (`src/persistence/schemas/<ns>.py`)
- [ ] All 19 current state files migrated to `data/state/<ns>/<key>.json`
- [ ] `src/utils/file_io.py` deprecated (everyone goes through StateStore)
- [ ] Bug #11 (IB heartbeat via shared module) retired — ``StateStore.read(
      "heartbeat", "ib_executor", schema=HeartbeatV4)`` replaces the
      shared-module workaround
- [ ] `daemon_watchdog` rewritten to iterate `heartbeat` namespace
- [ ] CHANGELOG entry; BUG_PREVENTION.md item #11 marked RESOLVED

## Estimated LOC delta

- **New**: ~600 LOC (`store.py` + schemas + migrations + tests)
- **Deleted**: ~400 LOC (scattered `safe_read_json` / `safe_write_json`
  callsites, per-file lock logic, 4-way heartbeat consolidation logic,
  orphan cleanup code)
- **Net**: slightly positive (+200 LOC), but each LOC pays continuous
  dividends by preventing the TOCTOU / schema-drift / orphaned-state
  bug classes.
