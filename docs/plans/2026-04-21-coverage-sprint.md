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

## Phase 3 — Scanner + Telegram (future session)

**Target**: +5pt → 80%+.

- `paper_trading/scanner.py` (435 LOC uncov) — full signal pipeline
  with 5 portfolio branches. The hardest module in the codebase to
  test; full pipeline mock needed.
- `telegram/commands_market.py` + `commands_analytics.py` (636 LOC
  combined) — Telegram Bot framework mocks + IB data mocks + state
  dicts. Use `python-telegram-bot` test utilities or fixture-based
  `update/context` MagicMock.

**Estimated effort**: 1-2 sessions.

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

## Acceptance

- [ ] `Tests (pytest + coverage)` CI job green.
- [ ] `pyproject.toml fail_under=80` unchanged (still 80).
- [ ] No new `@pytest.mark.skip` added to existing tests.
- [ ] No module regression (every file's coverage ≥ pre-sprint value).
