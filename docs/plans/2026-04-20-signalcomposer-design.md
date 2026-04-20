# SignalComposer extraction — design doc

**Date**: 2026-04-20
**Status**: Design only — execution deferred to a dedicated session
**Est. effort**: 2-3 focused sessions (~5-7 commits)
**Risk**: MED-HIGH — touches the scoring hot path + 2 subclasses
**Prereq**: 4 pure helpers already extracted (commit e2f2b56)

## Scope

Extract the orchestration logic of `UnifiedSignalScorer.generate_signal`
(~200 LOC) into a dedicated `SignalComposer` class. `UnifiedSignalScorer`
becomes a thin facade that holds config + delegates to the composer.

## Why (not just "because it's big")

1. **Testing surface**: `generate_signal` currently mixes indicator
   calculation, component scoring, weight selection, post-composition
   adjustments, stop/target math, and DTO assembly. You can't
   property-test weight dispatch without also feeding valid OHLCV.
2. **Hook cohesion**: the 5 overridable hooks
   (`_neutralize_volume`, `_select_weights`, `_apply_post_composition`,
   `_classify_quality`, `_calculate_volatility_regime`) all live on the
   scorer class, but they're orchestration concerns, not scoring
   concerns. ForexScorer and CfdIndexScorer already override them via
   Template Method — that seam is where the composer belongs.
3. **God-class step 8**: Task #7 sequence (steps 2-7 extracted
   TrendScorer, MomentumScorer, VolatilityScorer, VolumeScorer,
   MeanReversionScorer, IndicatorPipeline). Step 8 is the last
   extraction before UnifiedSignalScorer becomes a pure facade
   (step 9).

## Non-goals

- Do NOT change the scoring math. Every helper function already exists
  in some form — we're relocating, not rewriting.
- Do NOT change the `TradingSignal` DTO shape.
- Do NOT migrate `ForexScorer` / `CfdIndexScorer` to a new hook
  mechanism in the same PR. They continue to subclass
  `UnifiedSignalScorer` until step 9.

## Open questions (need decision before execution)

### Q1: Hook dispatch — Protocol, inheritance, or config-driven?

**Option A — keep inheritance**: `SignalComposer` receives a
`UnifiedSignalScorer` instance and calls `scorer._neutralize_volume()`
etc. The composer is dumb; the scorer is the policy owner.

- Pros: zero change to ForexScorer/CfdIndexScorer. Template Method
  still works.
- Cons: `SignalComposer` has an implicit dependency on `_private`
  methods of the scorer, which is a leaky abstraction.

**Option B — hooks as callables injected**: `SignalComposer(hooks:
CompositionHooks)` where `CompositionHooks` is a Protocol exposing 5
methods. ForexScorer/CfdIndexScorer get adapters.

- Pros: composer is truly independent; easy to unit test with fake
  hooks.
- Cons: forces a Protocol definition + adapter objects. Minor ceremony
  for 2 subclasses.

**Option C — config-driven dispatch**: store forex/CFD behaviors in
config.yaml (`per_market.forex.volume_neutralize: true`, etc.) and
drop subclasses entirely.

- Pros: eliminates the two subclass files (~520 LOC). Pure data
  dispatch.
- Cons: large migration, loses Python-level type safety on overrides,
  and some overrides (CfdIndexScorer VIX logic, ForexScorer carry
  overlay) are code, not data.

**Recommendation**: **Option B**. Explicit hook Protocol. Keeps
subclasses but makes the boundary crisp. Option C is a separate
refactor (would belong in Task #7 step 10+).

### Q2: Does SignalComposer own the 5 scorers, or receive them?

**Option B1 — composer owns**: `SignalComposer(indicator_pipeline,
hooks, config)`. Scorers are internal.

- Pros: single construction site, composer is self-sufficient.
- Cons: constructor grows. `UnifiedSignalScorer` still needs the same
  config, so we have duplication unless we also move constants.

**Option B2 — composer receives**: `SignalComposer.compose(df, symbol,
scorer_results)`. Scorers run outside; composer just orchestrates.

- Pros: composer stays pure. Scorers can be swapped per-call.
- Cons: caller (UnifiedSignalScorer) has to know 5 scorers exist and
  orchestrate the calls.

**Recommendation**: **B1**. The composer's job IS to coordinate
scorers — pushing that back to the facade defeats the extraction.

### Q3: ForexScorer / CfdIndexScorer migration path

Both subclasses today override `_neutralize_volume`, `_select_weights`,
`_apply_post_composition`, `_classify_quality`.

- In Option B (hook Protocol), they become hook implementers: keep the
  subclass structure but have the subclass expose `get_hooks()
  -> CompositionHooks` and `SignalComposer` picks those up at
  construction.
- Alternatively, the `UnifiedSignalScorer.__init__` builds a
  `CompositionHooks` instance from `self._neutralize_volume` etc. —
  then the subclasses don't need any code change at all.

**Recommendation**: the second. Subclasses stay oblivious. The facade
binds the Protocol.

## Target design (Option B, recommended)

```python
# src/signals/composition.py

class CompositionHooks(Protocol):
    def neutralize_volume(
        self, symbol: str, volume_score: float, details: dict[str, object]
    ) -> float: ...
    def select_weights(self, symbol: str, adx: float) -> dict[str, float]: ...
    def apply_post_composition(
        self,
        symbol: str,
        composite: float,
        major_trend_up: bool,
        major_trend_strength: float,
        trendiness: float,
    ) -> tuple[float, float]: ...
    def classify_quality(self, confidence: float, abs_score: float) -> str: ...
    def calculate_volatility_regime(
        self, atr_percentile: float, atr_pct: float
    ) -> tuple[str, float]: ...


class SignalComposer:
    def __init__(
        self,
        *,
        indicator_pipeline: IndicatorPipeline,
        hooks: CompositionHooks,
        # scorers:
        trend_scorer: TrendScorer,
        momentum_scorer: MomentumScorer,
        volatility_scorer: VolatilityScorer,
        volume_scorer: VolumeScorer,
        reversion_scorer: MeanReversionScorer,
        macro_scorer: MacroScorer,
    ) -> None: ...

    def compose(self, df: pd.DataFrame, symbol: str) -> TradingSignal: ...
```

`UnifiedSignalScorer.generate_signal` becomes:

```python
def generate_signal(self, df: pd.DataFrame, symbol: str = "") -> TradingSignal:
    return self._composer.compose(df, symbol)
```

The composer holds the `~200 LOC` orchestration; the facade holds
config + subclass hooks.

## Migration plan draft (6 commits)

| # | Step | LOC | Risk |
|---|------|-----|------|
| 1 | Define `CompositionHooks` Protocol + `SignalComposer` skeleton (empty `compose` that delegates back to old code path) | +80 / -0 | LOW |
| 2 | Move `_compose` body from `generate_signal` into `SignalComposer.compose`, bind hooks from `self` | +200 / -195 | MED |
| 3 | Delete now-dead code from `UnifiedSignalScorer.generate_signal` — thin wrapper only | +10 / -50 | MED (scope) |
| 4 | Move the 3 remaining private helpers (`_generate_recommendation`, `_calculate_volatility_regime` if needed) into composer | +30 / -40 | LOW |
| 5 | Property tests with Hypothesis: `confidence in [0,1]`, `direction monotonic in score`, `r:r > 0 iff risk > 0` | +120 / -0 | LOW |
| 6 | Docs + CHANGELOG + BUG_PREVENTION updates | +20 / -0 | LOW |

Total: ~7 commits, net ≈ +175 LOC (composer is new). The test additions
in step 5 offset part of this. For the net-negative rule: bundle with
facade cleanup in step 3 to hit negative.

## Risks + mitigations

- **R1: Subclass behavior drift.** ForexScorer/CfdIndexScorer hooks
  rely on `self` access (e.g. `self.roc_short`). Mitigation: pass the
  scorer instance as a hook adapter in step 1, not bare functions.
- **R2: Volatility regime hook signature mismatch.**
  `_calculate_volatility_regime` today takes `(atr_percentile,
  atr_pct)` but subclasses don't override it — confirm before
  promoting to Protocol. May not belong in hooks at all.
- **R3: Macro scorer coupling.** Only used for AUDUSD-FX. Keep it as
  an injected scorer, not a hook — it's data, not policy.
- **R4: Test import graph.** `tests/test_cfd_scorer.py` and
  `tests/test_forex_scorer.py` instantiate via
  `CfdIndexScorer()` / `ForexScorer()` (i.e. through
  `UnifiedSignalScorer.__init__`). Confirm the facade still builds a
  correctly-wired composer. No test changes should be needed.
- **R5: Hot path performance.** `generate_signal` is called ~400x per
  scan cycle (one per symbol). The composer adds one indirection but
  no new I/O or allocation. Bench the scan cycle before/after.
- **R6: Net-negative rule.** Step 1-2 are inherently additive. Plan
  step 3 to bundle facade cleanup. If still net-positive, find
  deletable comments/docstrings elsewhere in unified_scorer.py (there
  are still archaeological notes from the v3.x migration).

## Acceptance criteria

- [ ] `UnifiedSignalScorer.generate_signal` is ≤ 20 LOC (facade shim).
- [ ] `SignalComposer.compose` is ≤ 150 LOC.
- [ ] 3+ Hypothesis property tests for composer invariants.
- [ ] ForexScorer + CfdIndexScorer require no code changes (verified
      by git diff = 0 on those files).
- [ ] Full test suite green (3358+ passes).
- [ ] Scan cycle p95 latency within 5% of pre-migration baseline.

## Out-of-scope (follow-ups)

- **Option C (config-driven dispatch)**: revisit only if a 3rd scorer
  subclass appears. Today's 2 subclasses don't justify the migration.
- **Move `_generate_recommendation` out of the scorer**: it's
  presentation logic (string building). Natural home is
  `src/signals/formatters.py`, but deferred — low ROI.
- **Facade cleanup in UnifiedSignalScorer (step 9)**: remove private
  methods that the composer no longer needs. Separate commit.

## How to resume

1. Open branch `signals/signalcomposer-extraction`.
2. Read `src/signals/unified_scorer.py::generate_signal` (lines
   ~540-880 as of 2026-04-20).
3. Skim `ForexScorer` and `CfdIndexScorer` overrides — note the hook
   surface they actually touch.
4. Implement commits 1-2 from the migration plan.
5. Benchmark scan cycle (`python cli/scan.py simple --portfolio MAX`)
   pre and post.
6. PR review: run backtest_production_v2 to confirm signal parity
   (identical entries/exits pre/post).
