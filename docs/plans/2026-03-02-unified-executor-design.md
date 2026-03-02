# Unified Executor Design — IB Execution via Paper Trader

**Date**: 2026-03-02
**Version target**: v3.103.0
**Status**: Approved

## Problem

Paper Trader V4 and IB Live V4 run completely independent signal pipelines:
- Both scan ~400 symbols (8-9 min each) using the same `UnifiedSignalScorer`
- Both apply the same entry filters (`can_enter_carver()`, etc.)
- Both use the same position sizing (`calculate_carver_size()`, etc.)
- The only difference: paper writes to JSON, IB calls broker API

This is ~16-18 min of duplicated compute per cycle. Worse, signals can diverge
due to timing differences, creating inconsistency between paper and live results.

## Solution

Unify into a single pipeline: the paper trader becomes the **sole decision engine**.
Each portfolio gets a configurable `executor` that handles the "how" of execution.

## Architecture

```
paper_trader_v4.py (single brain)
  |
  +-- scan_for_signals()              <-- once, ~8 min
  +-- entry_pipeline (5 portfolios)
  |     |
  |     +-- CARVER [executor: both]
  |     |     +-- PaperExecutor.enter()   -> JSON (sync, always)
  |     |     +-- IBExecutor.enter()      -> bracket order (async thread)
  |     |
  |     +-- SMART [executor: paper]       -> JSON only
  |     +-- CON/HYBRID/MAX [executor: paper]
  |
  +-- exit_pipeline (polling ~60s)
  |     +-- Paper positions -> software stops (unchanged)
  |     +-- IB positions -> modify bracket stops (trailing/breakeven)
  |
  +-- ib_connector (optional, None if no IB)
```

## Key Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Scope | Any portfolio | `executor` field per portfolio in config.yaml |
| Execution model | Executor per portfolio | Strategy pattern: paper/ib/both |
| Dual tracking | Always | Paper position + IB execution data side-by-side |
| Exit model | Hybrid | IB bracket at entry + software trailing modifies bracket |
| Migration | Incremental (4 phases) | ib_live_v4.py archived at the end |

## Component Design

### 1. Executor Interface

```python
# src/core/executor.py (NEW - pure interface, no I/O)
@dataclass
class ExecutorResult:
    success: bool
    fill_price: float | None      # None for paper (uses signal price)
    fill_shares: float | None     # None for paper (uses calculated)
    commission: float
    order_ids: dict | None        # IB order IDs, None for paper
    error: str | None

class BaseExecutor(Protocol):
    def enter(self, symbol, direction, shares, entry_price,
              stop_loss, target, **ctx) -> ExecutorResult
    def exit(self, symbol, shares, reason, **ctx) -> ExecutorResult
    def modify_stop(self, symbol, new_stop_price, **ctx) -> bool
    def get_positions(self) -> dict[str, Any]
```

### 2. PaperExecutor

`src/paper_trading/paper_executor.py` — extracts entry/exit logic from current
`entry_pipeline.py`. Synchronous, writes to portfolio state JSON.

### 3. IBExecutor

`src/ib_live/ib_executor.py` — adapts existing `entry_executor.py` to
BaseExecutor interface. Runs blocking IB operations in thread pool.

Reuses existing modules:
- `entry_executor.py` -> core of `IBExecutor.enter()`
- `exit_executor.py` -> core of `IBExecutor.exit()` + `modify_stop()`
- `order_manager.py` -> bracket/modify/cancel (unchanged)
- `order_monitor.py` -> fill callbacks (unchanged)
- `connector.py` -> IB connection (unchanged)
- `whatif.py` -> margin validation (unchanged)
- `contract_cache.py` -> qualifyContracts (unchanged)

Does NOT reuse:
- `scanner.py` -> replaced by paper_trading/scanner.py (the whole point)
- `heartbeat.py` -> paper trader has its own

### 4. Portfolio Configuration

```yaml
# config.yaml
portfolios:
  CONSERVATIVE:
    executor: paper
  HYBRID:
    executor: paper
  SMART:
    executor: paper           # change to 'both' when ready
  CARVER:
    executor: both            # paper tracking + IB execution
  MAX:
    executor: paper

ib_executor:
  enabled: true
  host: "127.0.0.1"
  port: 7497
  client_id: 10
  bracket_order_timeout: 30
  contract_cache_ttl: 86400   # 24h
  use_native_trailing: false
  dry_run: false              # log decisions, no orders
```

If `ib_executor.enabled: false` or section missing, paper trader works exactly
as today. Zero impact on current flow.

## State & Dual Tracking

### Position structure (extended)

```json
{
  "CARVER": {
    "positions": {
      "HSBA.L": {
        "entry_price": 1393.6,
        "shares": 86,
        "stop_loss": 1334.89,
        "target": 1492.24,
        "direction": "long",

        "ib_execution": {
          "fill_price": 1393.8,
          "fill_shares": 86,
          "fill_time": "2026-03-02T12:00:03Z",
          "commission": 2.41,
          "parent_order_id": 142,
          "stop_order_id": 143,
          "target_order_id": 144,
          "current_stop": 1334.89,
          "status": "OPEN"
        }
      }
    }
  }
}
```

`ib_execution` is `null` for paper-only positions. When present, enables:
- TCA: compare paper price vs real fill price (slippage)
- Commission diff: estimated vs real
- P&L comparison: paper vs actual

### IB Fill -> Paper Sync

When IB bracket fills (stop hit or target reached):
1. `OrderMonitor` fires callback with fill price + reason
2. IBExecutor updates `ib_execution.status = "CLOSED"`
3. Paper position closed with IB fill_price (not software stop price)
4. TCA data logged: `slippage = ib_fill - paper_stop`

### Startup Reconciliation

On startup with `executor: both`:
1. Read `paper_trading_v4.json` (paper positions)
2. Connect to IB
3. Read IB positions (`ib.positions()`)
4. Reconcile:
   - Paper has HSBA.L, IB has HSBA.L -> OK, sync stop prices
   - Paper has HSBA.L, IB doesn't -> IB filled offline, close paper
   - IB has MSFT, paper doesn't -> orphan, log warning
5. Pre-qualify contracts for existing IB positions

Reuses existing `--import-positions` logic.

## Exit Management (Hybrid)

### Entry: IB bracket

IBExecutor places bracket at entry (unchanged from current ib_live_v4):
- Parent: BUY/SELL market/limit
- Child STP: stop loss
- Child LMT: target
- 3-layer protection maintained (L1/L2/L3)

### Trailing: Software -> Bracket modification

```
exit_pipeline polling (~60s):
  for position in portfolio.positions:
    if position.ib_execution is None:
      # Paper-only: software stop (unchanged)
    else:
      # IB-backed: modify bracket
      if new_stop != ib_execution.current_stop:
        IBExecutor.modify_stop(symbol, new_stop)
      if time_exit_triggered:
        IBExecutor.exit(symbol, shares, "TIME_EXIT")
      if partial_exit_triggered:
        IBExecutor.exit(symbol, partial_shares, "PARTIAL")
```

### IB Disconnect Resilience

If IB connection drops mid-cycle:
- Paper trading continues (PaperExecutor independent)
- IBExecutor marks positions `status: "DISCONNECTED"`
- Brackets remain active at IB (hardware protection)
- On reconnect: reconcile, resume trailing modifications
- Telegram alert: "IB disconnected, paper trading continues"

## Migration Plan

### Phase 1: IBExecutor module (core work)
- Create `src/core/executor.py` (Protocol + ExecutorResult)
- Create `src/paper_trading/paper_executor.py`
- Create `src/ib_live/ib_executor.py` (adapt entry_executor.py)
- Modify `paper_trader_v4.py`: optional IB connector + executor dispatch
- Config: add `executor` per portfolio + `ib_executor` section
- Config sync: dataclasses.py + loader.py + trading_config.py

### Phase 2: Exit pipeline integration
- Modify `exit_pipeline.py`: IB-backed positions call `modify_stop()`
- Add `on_bracket_filled()` callback: IB fill -> paper sync
- Maintain 3-layer protection in IBExecutor

### Phase 3: Reconciliation + startup
- Add IB <-> paper reconciliation on startup
- Reuse `--import-positions` logic
- Contract pre-qualification for existing positions

### Phase 4: Deprecate ib_live_v4.py
- Archive `ib_live_v4.py` to `archive/`
- Remove IB Live from daemon_watchdog monitoring
- Update CLAUDE.md, docs, Telegram commands

## Module reuse from src/ib_live/

| Module | Reused | How |
|--------|--------|-----|
| entry_executor.py | Yes | Core of IBExecutor.enter() |
| exit_executor.py | Yes | Core of IBExecutor.exit() + modify_stop() |
| order_manager.py | Yes | Unchanged |
| order_monitor.py | Yes | Unchanged |
| connector.py | Yes | Unchanged |
| state_manager.py | Partial | Reconciliation only, main state is paper JSON |
| whatif.py | Yes | Margin validation |
| contract_cache.py | Yes | qualifyContracts cache |
| scanner.py | No | Replaced by paper_trading/scanner.py |
| position_bridge.py | Partial | IB order IDs in ib_execution dict |
| heartbeat.py | No | Paper trader has its own |

**8 reused, 1 partial, 2 eliminated.** The IB scanner is exactly the duplicated
work being removed.

## Backwards Compatibility

- If no `ib_executor` config section: paper trader works exactly as today
- If `executor: paper` (default): no IB dependency loaded
- `src/core/` remains pure (no I/O)
- All existing tests pass without modification
- Telegram daemon reads same JSON, no changes needed
- Dashboard reads same JSON, no changes needed

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| IB connection in paper trader process | IBExecutor is optional, errors don't affect paper |
| IB operations block main loop | Thread pool for all IB calls |
| Process crash with IB positions | Brackets remain active at broker |
| State file corruption | FileLock + safe_write_json (existing) |
| Config migration | Default `executor: paper`, opt-in per portfolio |
