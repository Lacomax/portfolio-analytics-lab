# Design — God-class decomposition (Task #7 / Sugerencia #8)

**Date**: 2026-04-19
**Status**: Design only — execution deferred to a dedicated session
**Est. effort**: ~1-2 weeks focused work per target (2 targets → ~3 weeks total)
**Risk**: MEDIUM-HIGH — large surface area but tests are green after each sub-split
**Dependencies**: Task #5 (AssetClass) mostly migrated helps a lot

## Problem

Two god-classes carrying most of the system's complexity:

### Target 1 — `PaperTraderV4` (`paper_trader_v4.py:196` — ~1,484 LOC in one class)

Despite the claim that `paper_trader_v4.py` was "decomposed from 4,100 →
961 LOC" in previous refactors (CLAUDE.md notes the split to
`src/paper_trading/`), the main class itself is still ~1,500 LOC. The
package `src/paper_trading/` now contains 10,449 LOC with 4 files above
1,000 LOC each (`exit_pipeline.py` 1,426, `entry_pipeline.py` 1,197,
`scanner.py` 1,068, `state_manager.py` 775). The "decomposition" moved
code, not complexity.

### Target 2 — `UnifiedSignalScorer` (`src/signals/unified_scorer.py:236` — ~1,060 LOC in one class)

Single class with 20+ methods. Contains FIVE hidden classes based on
the scoring dimensions already structured as separate methods:
- `score_trend(df) -> (score, details)`
- `score_momentum(df) -> (score, details)`
- `score_volatility(df) -> (score, details)`
- `score_volume(df) -> (score, details)`
- `score_mean_reversion(df) -> (score, details)`

Plus `calculate_indicators` (the monolithic indicator pipeline), a
`_get_cache_key` / `_apply_post_composition` / `_select_weights`
orchestration layer, and a massive `generate_signal` (~270 LOC) that
assembles everything into a `TradingSignal` DTO.

## Target design

### UnifiedSignalScorer split (do this first — lower risk)

**New module structure**:

```
src/signals/
    scorers/
        __init__.py
        base.py               # BaseScorer abstract + ScorerResult dataclass
        trend.py              # TrendScorer (extracted from score_trend)
        momentum.py           # MomentumScorer
        volatility.py         # VolatilityScorer
        volume.py             # VolumeScorer
        mean_reversion.py     # MeanReversionScorer
    composer.py               # SignalComposer: orchestrates the 5 scorers into TradingSignal
    indicator_pipeline.py     # IndicatorPipeline (extracted from calculate_indicators)
    unified_scorer.py         # Back-compat thin wrapper (delegates to SignalComposer)
```

Each `*Scorer` is ~150-200 LOC; `SignalComposer` ~250 LOC;
`IndicatorPipeline` ~200 LOC; `unified_scorer.py` shrinks to ~150 LOC
(pure back-compat API).

**Migration commit per scorer** (6 commits total):

1. Extract `BaseScorer` + `ScorerResult` (~100 LOC, no behavior change)
2. Extract `TrendScorer` (~150 LOC, tests move with it)
3. Extract `MomentumScorer` (~150 LOC)
4. Extract `VolatilityScorer`
5. Extract `VolumeScorer`
6. Extract `MeanReversionScorer`
7. Extract `IndicatorPipeline` (~200 LOC, biggest risk — many call sites)
8. Extract `SignalComposer` (orchestration)
9. Shrink `unified_scorer.py` to back-compat shim

### PaperTraderV4 split (do this after Scorer split)

**New module structure**:

```
src/paper_trading/
    trader.py                 # PaperTraderV4: thin orchestrator (~400 LOC)
    lifecycle.py              # Start/stop/reload/health methods
    loop.py                   # Main scan-decide-act loop
    reconciler.py             # Startup reconciliation with IB
    telemetry.py              # Heartbeat writer, decision logger
    # existing files stay:
    entry_pipeline.py         # already split
    exit_pipeline.py          # already split
    scanner.py                # already split
    state_manager.py          # already split
    portfolio.py              # already split
    paper_executor.py         # already split
    constants.py              # already split
```

The existing 5 files already have the pipelines. What's missing is the
split of the **orchestrator** (`PaperTraderV4` class itself). The
orchestrator should be ~400 LOC doing:
1. Construction + DI of all collaborators
2. Main loop tick (delegates to `loop.py`)
3. Lifecycle (start, stop, health)
4. Signal dispatch (delegates to executors)

Everything else (scanning, deciding, reconciling, telemetry) moves to
dedicated modules.

**Migration commits** (5 commits):

1. Extract `reconciler.py` (startup IB reconciliation) — already similar in
   `src/ib_live/reconciler.py`; consolidate.
2. Extract `telemetry.py` (heartbeat + decision logging).
3. Extract `loop.py` (main scan-decide-act) — biggest commit.
4. Extract `lifecycle.py` (start/stop/health).
5. Shrink `PaperTraderV4` to ~400 LOC orchestrator.

## Constraints

- **Tests green after every sub-commit**. No multi-commit WIP.
- **No behavior change**. Each commit is structural only; values and
  decisions must be bit-identical to pre-split.
- **No backward-compat aliases for internal collaborators**. These are
  not public API; they can rename freely.
- **Public API preserved**: `from paper_trader_v4 import PaperTraderV4`,
  `from src.signals.unified_scorer import UnifiedSignalScorer` must
  keep working. The top-level classes become thin facades.

## Why this order

Do `UnifiedSignalScorer` first because:
- Lower callsite count (only backtests and paper_trading consume it).
- Already has 5 natural split points (the 5 `score_*` methods).
- Fully synchronous logic — no threading or async concerns.
- Regression tests are already comprehensive (property tests from Task #8 cover it).

Do `PaperTraderV4` second because:
- It uses `UnifiedSignalScorer` — cleaner split if the scorer is already modular.
- Higher coupling with daemons, telegram, dashboard — more integration
  surface to test.
- Requires the heartbeat/state abstractions from Task #6 (StateStore)
  to land cleanly.

## Expected LOC deltas

- **Scorer split**: −300 LOC net (shared utilities + tests moved; each
  scorer is tighter than its method form because of cleaner dependency
  boundaries).
- **PaperTraderV4 split**: −100 to −200 LOC net (orchestrator shrinks
  more than the sum of extracted modules grows).

## Done criteria

### For Scorer split:

- [ ] Every file in `src/signals/` is ≤ 600 LOC.
- [ ] `UnifiedSignalScorer` is a ≤ 200 LOC facade.
- [ ] Each `*Scorer` is independently unit-testable with 100%
      branch coverage.
- [ ] Hypothesis property tests pass identically pre/post split.

### For PaperTraderV4 split:

- [ ] `paper_trader_v4.py` is ≤ 300 LOC (just the CLI entry point +
      module-level `main()` function).
- [ ] `PaperTraderV4` class is ≤ 400 LOC.
- [ ] No file in `src/paper_trading/` is > 800 LOC (hard cap).
- [ ] Integration tests (test_paper_trader_v4_sanity or similar) pass
      bit-identical decision streams pre/post split.

## Open design questions

1. **Where does `SignalComposer` live?** Inside `src/signals/` (where the
   scorers are) or `src/core/` (neutral hub)? Proposal: `src/signals/`
   — it is domain-specific, not core-pure.
2. **Should scorers be stateless or carry config?** Current `UnifiedSignalScorer`
   has instance state (cache, config). Split can either make each scorer
   stateless and pass config to every method, or keep per-scorer instances.
   Proposal: per-scorer instances with injected config (matches the
   existing pattern).
3. **Back-compat for `UnifiedSignalScorer` constructor args?** Many tests
   and backtests construct it directly with `params: dict`. The facade
   must preserve `from_params(params)` factory and the `generate_signal(df)`
   method signature. Proposal: facade delegates 1:1; no kwargs rename.

## What this is NOT

- Not a feature change. Exit prices and entry decisions remain identical.
- Not a performance refactor. If it's slower, revert.
- Not a dependency reshuffle. `src/core/` stays pure, `src/signals/`
  still depends on it and not vice versa.
