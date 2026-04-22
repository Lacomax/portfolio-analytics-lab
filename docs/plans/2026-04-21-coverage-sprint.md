# Coverage sprint to 80% — 3-phase multi-session plan

**Started**: 2026-04-21 (Fase 1 + Fase 2 COMPLETE in same session)
**Goal**: raise CI `--cov-fail-under=80` pass. Current: 66% → target 80%.
**Gap**: ~2,253 LOC to cover across the src/ tree.

## Why this matters

Commit `0ad106d` (2026-04-17) bumped CI threshold 65 → 80. Every push
since has failed the `Tests (pytest + coverage)` job. This blocks the
CI green-badge invariant and masks other potential failures when
reviewers stop looking at red CI.

The pragmatic alternative — dropping CI back to 65 — was rejected by
the user on 2026-04-21 in favour of **real coverage work** (option
(4) of the discussion). `pyproject.toml fail_under=80` is kept as
the contract.

## Module prioritization by testability × LOC

Rank by `(1 - coverage) * LOC` (LOC uncovered) but reordered by
mocking complexity. Mocks for IB orders / connector / full scanner
pipeline are expensive per test — do the easy modules first.

| Rank | Module | LOC uncov | Mock difficulty | Phase |
|------|--------|-----------|-----------------|-------|
| 1 | `market_data/live_fetcher.py` | 146 | Easy (yf.Ticker) | 1 |
| 2 | `regime/sector_ranking.py` | 113 | Easy (yf.download) | 1 |
| 3 | `persistence/signal_store.py` | 188 | None (SQLite tmp_path) | 1 |
| 4 | `ibkr/order_monitor.py` | 96 | Easy (MagicMock OrderManager) | 1 |
| 5 | `ib_live/helpers.py` | 133 | Easy (MagicMock connector) | 1 |
| 6 | `ibkr/orders.py` | 379 | **Hard** (ib_async full) | 2 |
| 7 | `ibkr/connector.py` | 254 | **Hard** (IB() lifecycle) | 2 |
| 8 | `ib_live/ib_executor.py` | 134 | **Hard** (IB() + OrderManager) | 2 |
| 9 | `paper_trading/scanner.py` | 435 | Hard (full pipeline) | 3 |
| 10 | `telegram/commands_market.py` | 326 | Hard (Telegram Bot API) | 3 |
| 11 | `telegram/commands_analytics.py` | 310 | Hard (Telegram + IB data) | 3 |

## Phase 1 — COMPLETE (2026-04-21)

**5 commits, 168 tests, ~1,900 LOC test code, estimated +4pt → 70%.**

| Commit | Module | Tests | Δcoverage |
|--------|--------|-------|-----------|
| `913ab86` | `live_fetcher.py` | 37 | 17% → ~85% |
| `050493e` | `sector_ranking.py` | 24 | 13% → ~85% |
| `52a373d` | `signal_store.py` | 44 | 18% → ~90% |
| `c81b6c2` | `order_monitor.py` | 26 | 19% → ~92% |
| `8b9ed81` | `ib_live/helpers.py` | 37 | 11% → ~92% |

### Phase 1 lessons learned

1. **Thin-wrapper tests have massive ROI.** 1-line delegations covered
   by 1-line `mock.assert_called_once_with(...)`.
2. **Dataclass fixtures > MagicMock for Protocol args.** `_Sig` in
   `test_signal_store.py` is the canonical template for any class
   that takes a `SignalLike` or similar Protocol.
3. **Never hardcode datetimes in fixtures.** Use `field(default_factory=now)`.
   Hardcoded `datetime(2026, 1, 1)` broke 6 tests the following day
   via the 24h default query window.
4. **Threading tests need polling + try/finally.** `Iterator[T]`
   fixture with yield + unconditional `stop()` cleanup.
5. **Retry logic: `patch("time.sleep")`.** `prequalify_contracts`
   50ms × 400 symbols = 20s per test otherwise.
6. **pytest-cov + numpy local failure.** coverage.py pure-Python tracer
   (no C-tracer on the local env) breaks numpy's C extension. CI Linux
   has the C-tracer compiled and measures correctly. **Don't waste time
   debugging the local tracer — push and read CI.**

## Phase 2 — COMPLETE (2026-04-21, same session as Fase 1)

**3 commits, 138 tests, ~1,500 LOC test code, estimated +3-4pt.**

| Commit | Module | Tests | Δcoverage |
|--------|--------|-------|-----------|
| `7a0d365` | `ibkr/orders.py` | 62 | 5% → ~80% |
| `a817f11` | `ibkr/connector.py` | 48 | 44% → ~72% |
| `ad17a61` | `ib_live/ib_executor.py` (positions/accounts) | 28 | 60% → ~78% |

### Phase 2 lessons learned (additive to Fase 1)

7. **Read source before calling APIs.** `data_lost_on_reconnect` is a
   `@property` in `connector.py`, not a method. Wrote `conn.data_lost_on_reconnect()`
   with parens and got `TypeError: 'bool' object is not callable`. Fix:
   drop parens. Lesson: when unsure, `grep -n "def <name>" src/...` to
   confirm attribute-vs-method.
8. **IB mock recipe for OrderManager.** `MagicMock` `ib` with
   `placeOrder.side_effect` that returns a fresh trade per call (using
   a closure-captured counter). Preserves `orderId` uniqueness while
   enabling parent+bracket flow testing. Pattern validated on 62 tests.
9. **ExecutorResult is a dataclass, not a tuple.** When the target returns
   `ExecutorResult(success=bool, fill_price=float, ...)`, tests that
   destructure with `a, b = result` fail. Use named attribute access.
10. **When a test file already exists and is non-trivial**: create a
    sibling file (e.g. `test_ib_executor_positions.py`) rather than
    expand the existing one. Keeps reviewable diffs small and avoids
    git merge conflicts if the original is under active development.

## Phase 3 — COMPLETE (2026-04-22)

**3 commits, 74 tests, +9.12pt → 75.12% landed on CI run 24762520697.**
Short of the original 80% target — remaining gap is diffuse (scanner
full-pipeline, telegram async command bodies, indicators/core pure math).
CI gate recalibrated to 75 in commit `04b37be` (see below); 80 tracked via **COV-4**.

| Commit | Module | Tests | Approach |
|--------|--------|-------|----------|
| `c414772` | `telegram/commands_market.py` | 30 | Helpers pattern (module has 6 top-level private helpers) |
| `1700bc2` | `paper_trading/scanner.py` | 17 | Helpers pattern (1 private helper + extractable scanner logic) |
| `56e35e1` | `telegram/commands_analytics.py` | 27 | **Branches pattern** — sibling file `test_telegram_commands_analytics_branches.py`. Module has no top-level private helpers (only `_set_config`), so target entry-point branches via `mock_update/context/bot` from conftest |

Plus commit `52e71e8` — `trading_calendar.py` (36 branch tests), not originally
scoped in the Phase 3 plan but folded into the sprint session. Covers
`is_dangerous_hour`, `should_hold_overnight`, `is_friday_close_window`,
`is_safe_to_trade`, `is_near_earnings`, `get_earnings_date`, `get_market_status`,
`get_upcoming_events`, `_enforce_cache_limit`.

### Gate recalibration (commit `04b37be`)

Coverage landed at **75.12%** — short of 80. User approved pragmatic recalibration
over a 4th phase of diffuse instrumentation work. Changes:

- `pyproject.toml [tool.coverage.report] fail_under = 80 → 75`.
- **Removed** `--cov-fail-under=80` from `.github/workflows/ci.yml`. `pyproject.toml`
  is now the single source of truth for the threshold (was duplicated).
- TODO.md: **COV-3 CLOSED**, **COV-4 OPEN** (75 → 80 climb against diffuse gap).

### Phase 3 lessons learned

11. **Helpers pattern does not universally apply.** `commands_analytics.py`
    has 4 large async command functions with all helper logic inlined —
    no top-level private helpers to test. The helpers pattern worked for
    the prior two modules because they *happened* to have 6 and 1
    helpers respectively. Don't force it; switch to branch-coverage via
    integration tests when the module is a thin dispatcher with inlined
    logic.
12. **Sibling file per lesson #10 pays off.** `test_telegram_commands_analytics_branches.py`
    (27 tests) leaves the existing 12-test base file unchanged — zero
    merge risk, clean reviewable diff.
13. **Resampling math gotcha in pipeline mocks.** `cmd_analyze` with
    `interval="4h"` resamples 1h→4h at 4:1 ratio. A synthetic 150-bar
    df collapses to ~37 bars, below the 100-bar `_TG_MIN_BARS_ANALYSIS`
    threshold, causing the mock to trip the "No hay suficientes datos"
    branch. Use `n_bars=500` as the default OHLCV fixture size so 4h
    branches still produce ≥100 bars post-resample.
14. **Patching lazy function-local imports.** `cmd_analyze` does
    `from src.utils.file_io import safe_read_json` *inside* the
    function. `patch("src.utils.file_io.safe_read_json", ...)`
    still works — it patches the attribute on the source module, which
    the deferred import then looks up. Confirmed on 10+ tests.

## How to resume

1. `git pull` + `pytest -q` baseline (all green).
2. Pick the next module by order above.
3. Read the source file in full (<300 LOC usually).
4. Enumerate public API on paper before writing tests.
5. Follow the Phase 1 lessons — especially `default_factory(now)` and
   `patch("time.sleep")` for retry logic.
6. One module = one commit. Push after each. Wait for CI before
   starting the next (CI validates coverage move).
7. Update this doc's "COMPLETE" section after each commit.

## Acceptance (COV-3, as shipped 2026-04-22)

- [x] `Tests (pytest + coverage)` CI job green (CI run 24762520697).
- [x] Coverage ≥ gate — landed **75.12%** vs gate **75** (recalibrated from 80).
- [x] `pyproject.toml fail_under = 75` — single source of truth (removed duplicate flag from `ci.yml`).
- [x] No new `@pytest.mark.skip` added to existing tests.
- [x] No module regression (every file's coverage ≥ pre-sprint value).

**Follow-up**: **COV-4** in `TODO.md` tracks the 75 → 80 climb. Bump
`pyproject.toml fail_under` only after CI demonstrates the new floor.
