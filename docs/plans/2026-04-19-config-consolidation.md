# Plan — Consolidate config trinity into one frozen model

**Date**: 2026-04-19
**Status**: **Phase 1a executed (5 DTOs consolidated)**. Phase 1b pending dedicated session.
**Est. effort remaining**: 2-3 days focused work for Phase 1b+1c (merger of colliding DTOs)
**Risk**: HIGH — touches every module that reads config (≈80 files import `Config` or `TradingConfig`)
**Owner**: the owner

## Execution log

### 2026-04-19 — Phase 1a executed (surgical, reversible)

Consolidated the **5 DTOs that were structurally identical** between
`src/config/dataclasses.py` and `src/core/trading_config.py`:

1. `AutoBlacklistConfig` — identical fields + defaults
2. `SectorLimitsConfig` — added missing defaults from `trading_config` side
3. `VixThresholdsConfig` — identical
4. `MarketExitOverrides` — identical (3 × `float | None`)
5. `PortfolioExitOverrides` — identical (10 fields incl. nested `market_overrides`)

**Actions**:
- All 5 classes now defined as `@dataclass(frozen=True)` in
  `src/config/dataclasses.py` (single source of truth).
- `src/core/trading_config.py` re-imports them from there (no redefinition).
- Runtime verified: `AutoBlacklistConfig is src.config.dataclasses.AutoBlacklistConfig`
  (same object reference).
- Checks clean: `mypy --strict` 0 errors, `ruff check` all passed,
  `pyright` 0 errors, `pytest tests/test_config_parity.py tests/test_config_loader.py
  tests/test_core_trading_config.py` 365 passed.

**LOC impact**: −72 LOC (definitions deleted in `trading_config.py` replaced
by 5-line import block). Parity tests for these 5 classes still pass but
now trivially — they compare the class to itself.

### 2026-04-19 — Phase 1b executed (6 name-collision pairs)

Consolidated the 6 DTO pairs with identical structure but divergent names.
All renamed to the canonical name in `src/config/dataclasses.py` as
`@dataclass(frozen=True)`, with one-line module-level aliases preserving
the deprecated name for backward compat:

| Canonical (new) | Deprecated alias | Rename pattern |
|-----------------|------------------|----------------|
| `EntryThresholds` | `EntryPortfolioConfig` | Also: dead `EntryThresholds` (required-all-args) deleted |
| `USStocksConfig` | `USStocksEntryConfig` | |
| `MetFuturesLimits` | `MetFuturesConfig` | `max_hold_hours` carried up from parent `FuturesConfig` |
| `ForexLimits` | `ForexConfig` | |
| `CfdLimits` | `CfdConfig` | |
| `MaxEntryConfig` | `MaxEntryAssetConfig` | |

`src/core/trading_config.py` now re-imports all 6 (plus the 5 from Phase
1a = 11 total) via a single import block + explicit `__all__` to satisfy
mypy strict `implicit_reexport = False` without triggering ruff
PLC0414 on `X as X` aliases.

`src/config/__init__.py` exports both canonical and alias names for one
release. Phase 1c cleanup will delete the aliases.

**Actions**:
- `src/config/dataclasses.py`: 6 classes renamed + frozen + alias each.
- `src/core/trading_config.py`: 6 definitions deleted, replaced by single
  import block from `dataclasses` + `__all__` re-export.
- `src/config/__init__.py`: 5 canonical names added to imports + `__all__`.
- Checks clean: `mypy --strict` 0 errors (97 source files), `ruff check`
  all passed, `pytest -q` 3,410 passed.

**LOC impact** (this commit): +98 / -92 = **+6 LOC net**. Slight positive
because 6 aliases (1 line each) + frozen docstrings. When the aliases
drop (Phase 1c cleanup) the delta will become strongly negative.

### Phase 1b — DONE ✓

### 2026-04-19 — Phase 1c partial: 3 structural-collision DTOs consolidated

User decision on 4 pairs of structural collisions; 3 executed this session
(SignalAwareConfig deferred — 20+ production callsites make it a dedicated
session). Remaining 2 (MaxConfig, RiskConfig) stay UNDECIDED pending
design call.

| DTO | Decision | Executed |
|-----|----------|----------|
| `CooldownConfig` | pair (low/high) over list | ✓ |
| `CryptoConfig` | flat (filter fields inlined) | ✓ |
| `ExitConfig` | flat trailing (atr_trail_*) over nested | ✓ |
| `SignalAwareConfig` | separate (V1/V2 sub-configs via compound wrapper) | ✓ |
| `MaxConfig` | flat (18 fields, dead sub-configs deprecated) | ✓ |
| `RiskConfig` | flat (min_risk_reward + min_efficiency_ratio from entry.*) | ✓ |

**Executed canonical structures** (all `@dataclass(frozen=True)` in
`src/config/dataclasses.py`):

- `CooldownConfig`: `breakeven_range_low/high: float` (was `breakeven_range: list[float]`).
  YAML key unchanged (`breakeven_range: [low, high]`); loader splits.
- `CryptoConfig`: 9 fields flat (correlation_threshold, max_hold_hours,
  min_score, min_rr_ratio, momentum_bars, volume_multiplier,
  use_regime_filter, min_efficiency_ratio, priority). No more nested
  `filters: CryptoFiltersConfig`. YAML key unchanged (filters nested);
  loader flattens.
- `ExitConfig`: flat `atr_trail_stock/crypto/leveraged` (was nested
  `trailing_stop: TrailingStopConfig`) + tiered fields added +
  `adaptive_atr: AdaptiveAtrConfig` kept as sub-config (cohesive 7-param
  feature). YAML key unchanged; loader flattens trailing_stop.

**LOC impact**: combined with the parity-test cleanup —
`test_breakeven_range_mapping` deleted (obsolete divergence test),
`test_crypto_filters_min_score` updated to flat access,
`test_exit_trailing_stop_*` updated to `atr_trail_*`.

Dead classes: `CryptoFiltersConfig` kept for one release (Backward
compat; loader no longer uses it). `TrailingStopConfig` kept likewise.

### 2026-04-19 — Phase 1c: SignalAwareConfig compound wrapper

4th structural-collision DTO consolidated. User decision: **separate**
(V1 and V2 as independent features). Implementation: compound wrapper
pattern — `SignalAwareConfig` stays on `TradingConfig.signal_aware`
but now holds two sub-configs instead of flat `v1_*`/`v2_*` fields:

```python
@dataclass(frozen=True)
class SignalAwareConfig:
    v1: SignalAwareTrailingConfig  # from src/config/dataclasses
    v2: SignalAwareTrailingV2Config  # from src/config/dataclasses
```

Each sub-config carries its own `portfolios` list (YAML has two
independent sections: `signal_aware_trailing.portfolios` and
`signal_aware_trailing_v2.portfolios`).

**Callsite migration** (~10 sites):

| Before | After |
|--------|-------|
| `sa.v1_enabled` | `sa.v1.enabled` |
| `sa.v1_max_resets` | `sa.v1.max_resets_per_position` |
| `sa.v1_cooldown_minutes` | `sa.v1.cooldown_minutes` |
| `sa.v1_min_score` | `sa.v1.min_score_for_reset` |
| `sa.v2_enabled` | `sa.v2.enabled` |
| `sa.v2_max_holds` | `sa.v2.max_holds_per_position` |
| `sa.v2_cooldown_minutes` | `sa.v2.cooldown_minutes` |
| `sa.v2_min_opposing_score` | `sa.v2.min_opposing_score` |
| `sa.portfolios` (V1) | `sa.v1.portfolios` |
| `sa.portfolios` (V2) | `sa.v2.portfolios` |

Files updated: `src/paper_trading/exit_pipeline.py` (reset + hold_v2),
`backtests/unified_engine.py`, `tests/test_exit_pipeline.py` (7 test
constructors).

### 2026-04-19 — Phase 1c complete: MaxConfig + RiskConfig flat

User decision: **flat** for both. Phase 1c closed.

**MaxConfig** (18 fields in trading_config → canonical flat in dataclasses.py):
All callsites read `config.max_portfolio.X` flat (zero reads of the
nested sub-configs `max.trailing`, `max.breakeven`, `max.tiered`,
`max.sizing`, `max.time_exits`). The 7 old sub-configs
(`MaxTrailingConfig`, `MaxBreakevenConfig`, `MaxPartialExitConfig`,
`MaxTieredConfig`, `MaxTieredAssetConfig`, `MaxSizingConfig`,
`MaxTimeExitsConfig`) stay in `src/config/dataclasses.py` as
deprecated/unreferenced DTOs; loader no longer constructs them.

YAML surface unchanged. `max.tiered.*` and `max.sizing.kelly_*` sections
are silenced (their values duplicate CarverConfig/ExitConfig defaults;
no code consumed them anyway — verified via zero-match grep).

**RiskConfig**: flat with `min_risk_reward` + `min_efficiency_ratio`
inlined from YAML `entry.*` section (cross-cutting filters used by
risk, entry, and scanner logic). Removed dead fields:
`cooling_consecutive_losses` and `cooling_period_seconds` — those were
not read anywhere (only constructed by loader and asserted in a test);
CooldownConfig has been the canonical source since 2026-02.

Test `test_risk_defaults[cooling_period_seconds]` replaced by
`min_risk_reward` / `min_efficiency_ratio` default-value tests.
`test_max_portfolio_override` callsite migrated from nested
(`cfg.max_portfolio.trailing.crypto`) to flat
(`cfg.max_portfolio.trailing_crypto`).

### Phase 1c — COMPLETE ✓ (17/17 DTOs consolidated)

### Phase 1c — pending: DTOs with colliding structure (design decisions required)

These share a name but differ internally. Each needs a design call before
consolidation:

| DTO | Structural difference | Design call |
|-----|----------------------|-------------|
| `ExitConfig` | `trading_config` is flat (`atr_trail_stock`); `dataclasses` is nested (`trailing_stop: TrailingStopConfig`) | Prefer flat — nested adds a wrapper with no benefit |
| `CryptoConfig` | `trading_config` flattens `filters.*`; `dataclasses` keeps `filters: CryptoFiltersConfig` nested | Prefer flat |
| `CooldownConfig` | `trading_config` uses `breakeven_range_low/high: float`; `dataclasses` uses `breakeven_range: list[float]` | Prefer float pair — list-of-two is anti-pattern |
| `MaxConfig` | `trading_config` is flat (`trailing_crypto`, `breakeven_stock_pct`); `dataclasses` uses nested sub-configs (7 × `Max*Config`) | Undecided — nested is more extensible, flat is simpler |
| `SignalAwareConfig` | `trading_config` combines V1+V2 (`v1_enabled`, `v2_enabled`); `dataclasses` keeps separate (`SignalAwareTrailingConfig`, `SignalAwareTrailingV2Config`) | Prefer separate — they are independent features |
| `RiskConfig` | `trading_config` adds `min_risk_reward`, `min_efficiency_ratio` flattened from `entry.*` | Undecided — flattening mixes risk and entry semantics |

## Why

Today the project has **three paralel representations** of the same data:

1. `config.yaml` (1,353 lines) — values
2. `src/config/dataclasses.py` (73 classes, 1,168 LOC) — mutable DTOs with defaults
3. `src/core/trading_config.py` (21 classes, 1,282 LOC) — frozen DTOs with defaults (redefine ~17 of the 73)

Plus `src/config/loader.py` (1,270 LOC) applies `.get("key", default)` even when both dataclasses already have defaults — **quadruple source of truth** in edge paths.

`tests/test_config_parity.py` exists (87 tests) **only** to catch the divergence this architecture creates. That test file is a symptom, not a solution.

CLAUDE.md Golden Rule #3 documents "4-file config sync" as if it were a
permanent rule. It is technical debt, not a contract.

## Target state

**One model, one module, no duplication.**

```
src/config/models.py        # 73 frozen dataclasses (merged from both sides)
src/config/loader.py        # from_yaml(path) -> TradingConfig (no defaults)
src/config/validation.py    # unchanged (post-construction checks)
```

**Removed:**

```
src/core/trading_config.py                # merged into src/config/models.py
src/config/dataclasses.py                 # merged into src/config/models.py
tests/test_config_parity.py               # replaced by property tests (#10)
```

`src/core/__init__.py` re-exports `TradingConfig` from `src.config` for one
release as a deprecation shim, then is deleted.

## Field-by-field mapping (from audit)

### 17 duplicates to deduplicate

| In `dataclasses.py`         | In `trading_config.py`   | Action |
|-----------------------------|--------------------------|--------|
| `PositionConfig`            | `PositionLimits`         | Merge → `PositionLimits` (trading_config name) |
| `AutoBlacklistConfig`       | `AutoBlacklistConfig`    | Merge (same name, compare defaults) |
| `EntryThresholds`           | `EntryThresholds`        | Merge (same name) |
| `SectorLimitsConfig`        | `SectorLimitsConfig`     | Merge |
| `ExitConfig`                | `ExitConfig`             | Merge (check field naming: `_mult` vs `_multiplier`) |
| `RiskConfig`                | `RiskConfig`             | Merge |
| `VixThresholdsConfig`       | `VixThresholdsConfig`    | Merge |
| `CooldownConfig`            | `CooldownConfig`         | Merge |
| `SmartConfig`               | `SmartConfig`            | Merge |
| `CarverConfig`              | `CarverConfig`           | Merge (16 fields — field-name diff risk) |
| `CryptoConfig`              | `CryptoConfig`           | Merge |
| `MaxConfig`                 | `MaxConfig`              | Merge (MaxConfig has 7 sub-configs in dataclasses.py only) |
| `MarketExitOverrides`       | `MarketExitOverrides`    | Merge |
| `PortfolioExitOverrides`    | `PortfolioExitOverrides` | Merge |
| `USStocksEntryConfig`       | `USStocksConfig`         | Merge → unify name as `USStocksConfig` |
| `MetFuturesConfig`          | `MetFuturesLimits`       | Merge → `MetFuturesLimits` |
| `ForexConfig`/`CfdConfig`   | `ForexLimits`/`CfdLimits`| Merge → `*Limits` names |

### 56 classes moved as-is from `dataclasses.py`

Everything not in the table above — `TrailingStopConfig`, `AdaptiveAtrConfig`,
`CircuitBreakerConfig`, 7×`Overnight*Config`, 7×`Max*SubConfig`, 5×`Backtest*Config`,
`TelegramConfig`, `TimingConfig`, `LoggingConfig`, `DaemonConfig`, `ApiConfig`,
`IndicatorsConfig`, `ScoringConfig`, `SignalAwareTrailing*`, `IBExecutorConfig`,
`IBKRConfig`, `DataSourceConfig`, `MarketHoursConfig`, `CurrencyConfig`,
`RegimeConfig`, `EntryPortfolioConfig`, `EntryConfig`, `MarketPriorityConfig`,
`ExcludedSymbolsConfig`, `PathsConfig`, `DefaultsConfig`, `ScanMarkets`,
`CommissionRates`, `IBDataSourceConfig`, `RateLimitConfig`,
`ConstantsConfig`, `PerMarketIndicatorParams`, `ScoringWeightsConfig`,
`ScoreThresholdsConfig`, `CryptoFiltersConfig`, `SignalThresholdsConfig`,
`MaxEntryAssetConfig`, `OvernightStockConfig`, `OvernightCryptoConfig`,
`OvernightLossVolatilityConfig`, `OvernightFlatPositionConfig`,
`OvernightProtectiveConfig`, `OvernightFinancingConfig`, `OvernightHoldingConfig`,
`FuturesConfig`, `MaxEntryConfig`, `SignalAwareConfig`.

All get `@dataclass(frozen=True)` — previously only ~15 of them were frozen.
Mutability in config was never needed; it was an accident of who wrote
which file first.

### Golden rules during merge

1. **Field names**: prefer the longer, more descriptive name (`_multiplier`
   over `_mult`). The short forms in `trading_config.py` exist because
   someone was hand-typing `_from_raw_dict()` and got tired. That is not a
   reason.
2. **Defaults**: values from `config.yaml` win. Dataclass defaults are for
   `Config()` calls in tests only. If YAML and dataclass default disagree
   today (F031/F033), the YAML is the true production value.
3. **`.get(k, default)` in loader**: replaced by `yaml[k]` with
   explicit `KeyError` if missing. No silent fallback. The strict=True
   branch of `Config.__init__` is the only production path.
4. **`TradingConfig.from_config_yaml()` and `from_overrides()`**: kept as
   factory methods on the merged `TradingConfig`. Signature unchanged, so
   call sites don't move.

## Migration steps

Steps are strictly ordered. Each ends with `pytest -q` green.

1. **Create `src/config/models.py`** with all 73 classes, frozen,
   one-time diff-review of field names against `dataclasses.py` +
   `trading_config.py`. No imports from either — new file stands alone.
2. **Rewrite `src/config/loader.py`**: `.get(k, default)` → `yaml[k]` with
   schema validation at load time. Remove fallback defaults.
3. **Re-export from `src/config/__init__.py`**: every old name is
   re-exported from `models.py`. `TradingConfig` re-exported too.
4. **Keep `src/core/trading_config.py` as a shim**: `from src.config.models
   import *  # noqa: F401, F403` — one release of deprecation.
5. **Delete `src/config/dataclasses.py`**. Imports from it already
   re-exported via step 3 → zero call-site changes.
6. **Run `pytest -q`**. Every failure is a real-world call-site that
   assumed the old duplicated types. Fix them by pointing at the new
   single name.
7. **Delete `tests/test_config_parity.py`**. The parity problem no
   longer exists. Do NOT migrate these tests — they test the absence of
   a bug that the refactor removes.
8. **Delete `src/core/trading_config.py`** (remove the shim) in the next
   release cycle after step 7 is merged.
9. **Update CLAUDE.md**: remove Golden Rule #3 (4-file sync). Add
   "Config changes touch **2 files**: `config.yaml` + `src/config/models.py`".
10. **Update CONTRIBUTING.md**: "Before opening a PR → step 5" drops the
    4-file sync instruction.

## Rollback

Branch off `main`. All changes in one PR. If anything regresses in
production paper-trading, `git revert` the PR — there is nothing
catch-up work could break because the new model preserves every public
name via re-exports until step 8.

## What this does NOT do

- Does not change any config value.
- Does not rename any YAML key.
- Does not change `TradingConfig.from_overrides()` signature.
- Does not touch `src/config/validation.py` (post-construction checks
  stay).
- Does not change how tests construct config fixtures — they use the
  same factory methods.

## Done criteria

- [ ] `src/config/models.py` exists, ~1,600 LOC (down from 1,168 + 1,282 = 2,450 combined)
- [ ] `src/config/dataclasses.py` deleted
- [ ] `src/core/trading_config.py` deleted
- [ ] `tests/test_config_parity.py` deleted
- [ ] `pytest -q` green, `mypy src/ --strict` 0 errors, `pyright src/` 0 errors
- [ ] CLAUDE.md Golden Rule #3 removed (replaced by 2-file sync)
- [ ] CHANGELOG.md has a v4.0.0 entry (breaking on import paths, but only
      for code outside the project — internal re-exports preserve compat)

## Expected LOC delta

Before: 2,450 LOC in dataclasses.py + trading_config.py + 87 parity tests × ~12 LOC ≈ 3,500 LOC total
After:  ~1,600 LOC in models.py + simplified loader (~700 from 1,270)  ≈ 2,300 LOC total
**Net**: −1,200 LOC, **−34%**.
