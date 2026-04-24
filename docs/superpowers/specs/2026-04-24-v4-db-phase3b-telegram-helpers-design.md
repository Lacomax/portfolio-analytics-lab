# V4-DB Phase 3b — Telegram ↔ DB helpers consolidation

**Status:** Draft design
**Date:** 2026-04-24
**Predecessor:** Phase 2 (PR #31, merged/pending), v3.135.0
**Parallel:** Task #44 standalone bug-fix PR (`_SignalAdapter` field rename + missing keys)
**Successor (gated on operator cutover):** Phase 3a — StateStore shadow + JSON dual-write + `signal_store.py` removal

---

## Goal

Extract three Telegram-side DB-interaction helpers into a single shared module, eliminating three copies of a guard pattern and two cross-module adapter imports. Pure refactor, no behavior change.

## Scope (locked)

**In scope (Phase 3b):**
1. **Consolidate adapters**: move `_trade_row_to_dict` (from `commands_basic.py`) and `_signal_row_to_dict` (from `commands_market.py`) into a new shared module.
2. **Unify guard helper**: replace three inline `getattr + isinstance(bot.trading_db, TradingDB)` sites with a shared `get_trading_db(bot)` accessor.

**Out of scope (explicit):**
- StateStore shadow write removal → Phase 3a
- `signal_store.py` archival → Phase 3a
- JSON dual-write elimination in `state_manager.py` → Phase 3a
- `_SignalAdapter` broken save path (field rename, missing keys, silent except) → Task #44 standalone PR

## Architecture

One new module `src/telegram/_db_helpers.py` holds:

```python
def get_trading_db(bot) -> TradingDB | None: ...
def trade_row_to_dict(row: TradeRow) -> dict[str, Any]: ...
def signal_row_to_dict(row: SignalRow) -> dict[str, Any]: ...
```

Three existing call sites simplify:
- `src/telegram/commands_basic.py` — guard (1 site) + `_trade_row_to_dict` definition deleted
- `src/telegram/commands_analytics.py` — guard (1 site) + import from commands_basic swapped
- `src/telegram/commands_market.py` — guard (1 site) + `_signal_row_to_dict` definition deleted

### Naming convention

Module is `_db_helpers.py` (underscore prefix = private module, import restricted to package).
Exports drop the underscore: `get_trading_db`, `trade_row_to_dict`, `signal_row_to_dict`.

Rationale: the module-level privacy signal already communicates "internal to src/telegram"; double-marking symbols with leading underscore adds noise without semantic gain. Current underscore-prefixed names imported across modules (`_trade_row_to_dict` consumed from `commands_analytics.py`) already violate the "leading underscore = private" convention; this refactor resolves that tension.

## Module Design

```python
# src/telegram/_db_helpers.py
"""Bot ↔ V4-DB interaction helpers: row adapters + trading_db guard.

Private module scoped to src/telegram. Co-locates bot-side DB bridges so that
call sites across commands_basic, commands_analytics, commands_market have
a single import surface rather than three duplicated guard patterns.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.persistence.trading_db import TradingDB
    from src.persistence.trading_db.dtos import SignalRow, TradeRow
    from telegram_daemon import TradingTelegramBot


def get_trading_db(bot: "TradingTelegramBot") -> "TradingDB | None":
    """Return `bot.trading_db` if it is a real `TradingDB`, else `None`.

    Runtime isinstance check handles two cases:
    - Production: `bot.trading_db` is a real `TradingDB` → returned.
    - Tests: `bot` is a `MagicMock` without a real `trading_db` attribute,
      OR `bot.trading_db` is itself a mock → returns None so the legacy
      JSON path activates (see state_manager.save_state dual-write).

    Callers use walrus assignment:

        if db := get_trading_db(bot):
            trades = db.trades.get_closed(portfolio="HYBRID", limit=10_000)
    """
    from src.persistence.trading_db import TradingDB as _TradingDB
    db = getattr(bot, "trading_db", None)
    return db if isinstance(db, _TradingDB) else None


def trade_row_to_dict(row: "TradeRow") -> dict[str, Any]:
    """Translate `TradeRow` → legacy dict shape consumed by /trades and /metrics.

    **Preserves the `pnl == pnl_gross` contract** (feedback_trade_pnl_contract.md).
    Fees live in the `fees` key; entry/exit commissions default to 0 because the
    DB TradeRow has a single `fees` field (no split). Downstream formatters
    reconstruct gross as `pnl + entry_commission + exit_commission` → still
    equals `pnl_gross` after this mapping.

    Existing field-level body is moved verbatim from commands_basic.py.
    """
    # See src/telegram/commands_basic.py::_trade_row_to_dict for body.


def signal_row_to_dict(row: "SignalRow") -> dict[str, Any]:
    """Translate `SignalRow` → legacy dict shape consumed by /signals.

    Six enrichment fields (`portfolio_flags`, `regime_ok`, `sector_regime_ok`,
    `volume_mult`, `efficiency_ratio`, `momentum_bars_count`) are sourced from
    `row.components` with safe defaults when absent. Task #44 retrofits the
    save path to persist those fields as components; until then, defaults apply
    and the /signals header shows `num_signals=0` for DB-sourced reads.

    Existing field-level body is moved verbatim from commands_market.py.
    """
    # See src/telegram/commands_market.py::_signal_row_to_dict for body.
```

**Import discipline:**
- `TradingDB` / `SignalRow` / `TradeRow` / `TradingTelegramBot` are `TYPE_CHECKING`-only for annotations to avoid circular imports.
- `TradingDB` is imported **inside** `get_trading_db` body for the runtime `isinstance` check — same lazy pattern as the current inline code (preserves the no-circular-import guarantee).

## Call-Site Refactors

### Guard pattern (3 files)

**Before** — duplicated 3×:
```python
_raw_db = getattr(bot, "trading_db", None)
from src.persistence.trading_db import TradingDB as _TradingDB
if isinstance(_raw_db, _TradingDB):
    # DB branch using _raw_db
```

**After**:
```python
from src.telegram._db_helpers import get_trading_db
# ...
if db := get_trading_db(bot):
    # DB branch using db
```

Net effect per call site: -3 LOC (3 lines of defensive access + isinstance → 1 walrus expression).

### Adapter imports

- `commands_basic.py`: replace local `def _trade_row_to_dict(row): ...` definition with `from src.telegram._db_helpers import trade_row_to_dict`. Remove the local definition.
- `commands_analytics.py`: replace `from src.telegram.commands_basic import _trade_row_to_dict` with `from src.telegram._db_helpers import trade_row_to_dict`. Call-site rename (`_trade_row_to_dict` → `trade_row_to_dict`).
- `commands_market.py`: replace local `def _signal_row_to_dict(row): ...` definition with `from src.telegram._db_helpers import signal_row_to_dict`. Remove the local definition.

## Data Flow

Unchanged. Helpers are a pure extraction:
- `get_trading_db(bot)` returns the same `TradingDB | None` value the inline guard produced.
- `trade_row_to_dict(row)` / `signal_row_to_dict(row)` return the same dicts the inline adapters produced.

## Error Handling

`get_trading_db` is defensive by construction:
- `getattr(bot, "trading_db", None)` handles `bot` without the attribute (default to None).
- `isinstance(db, TradingDB)` rejects `MagicMock` and other non-DB values.
- No exceptions are raised by the helper itself.

Adapters have no error paths beyond what they inherit from their moved bodies (both already handle `row.components is None` safely for the signal adapter).

## Testing Strategy

**No new tests.** The existing 8 tests in `tests/test_telegram_commands_db.py` cover every behavior:

| Test | Exercises |
|------|-----------|
| `test_cmd_trades_queries_db` | `trade_row_to_dict` + `get_trading_db` DB branch. Asserts `+50` gross P&L witness value (pnl_gross contract). |
| `test_cmd_metrics_aggregates_from_db` | `trade_row_to_dict` via cmd_metrics. Asserts `$+5` net P&L witness (distinguishes pnl_gross from pnl_net under non-zero fees). |
| `test_cmd_signals_reads_from_db` | `signal_row_to_dict` + `get_trading_db` DB branch. Asserts `EURUSD` + `+65` score witness. |
| `test_cmd_status_reads_from_db` | `get_trading_db` None branch (MagicMock bot → JSON fallback). |
| `test_cmd_positions_reads_from_db` | Same None-branch coverage. |
| `test_cmd_close_validates_against_db` | JSON-path execution (no DB coupling in /close). |

If the 8 tests pass after the move, behavior is preserved.

**Enforced quality gates:**
- `ruff check src/telegram/ tests/test_telegram_commands_db.py` — 0 errors
- `mypy src/telegram/ --strict` — 0 errors
- `pyright src/telegram/` — 0 errors
- Pre-commit hooks pass

## Success Criteria

| Criterion | Measurement |
|-----------|-------------|
| New module created | `src/telegram/_db_helpers.py` exists, ~55 LOC |
| 3 files refactored | `commands_basic.py`, `commands_analytics.py`, `commands_market.py` import from new module |
| Net LOC reduction | ~-40 (remove 3× 5-line guards + 2 adapter definitions; add ~55 LOC module) |
| Existing tests pass | 8/8 in `tests/test_telegram_commands_db.py` (no changes to test file) |
| Type checkers clean | mypy --strict + pyright strict + ruff — 0 errors |
| Single commit | Atomic PR |

## Commit Plan

One commit: `refactor(telegram): consolidate trade/signal adapters + trading_db guard into _db_helpers`

Body notes: "Pure extraction, no behavior change. Preserves pnl_gross contract and `.components` enrichment handling. Private module with package-internal exports (no underscore on symbol names). 3 call sites simplified via walrus."

## References

- Phase 2 PR: #31
- Phase 2 CHANGELOG: v3.135.0
- Parallel bug PR: Task #44 (`_SignalAdapter` field rename)
- Predecessor design: `docs/superpowers/specs/2026-04-23-v4-db-phase2-design.md`
- Memory entry: `feedback_trade_pnl_contract.md` (pnl_gross invariant)
