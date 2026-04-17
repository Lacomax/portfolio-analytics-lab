# Design: Indicator Optimizer Speedup (~750x)

**Date**: 2026-02-19
**Status**: Approved
**Target**: `backtests/indicator_optimizer.py` — pure algorithmic optimization + multiprocessing

## Problem

The NSGA-II indicator optimizer takes 12+ hours for a full 8-market run (user gave up after 3h). The bottleneck is `evaluate_params()` calling `generate_signal()` on growing DataFrame slices — recomputing all 15 indicators from scratch ~3.2 million times.

## Root Causes

1. **Redundant indicator recomputation**: Each `generate_signal(df.iloc[:i+1])` call computes all indicators on a growing window. The first 50 bars of EMA are recomputed ~25 times per symbol per evaluation.
2. **No caching across evaluations**: 14 of 22 indicator columns (ATR, ADX, ROC, OBV, Volume, KAMA, ER) don't depend on the 9 optimized parameters — yet are recomputed identically 3,200 times per symbol.
3. **Single-threaded**: No parallelism despite Ryzen 9 having 16 cores.
4. **Pandas overhead per signal**: Each scoring call goes through `df.iloc[-1]` pandas accessors instead of direct numpy array reads.

## Solution: Three-Layer Cache + Multiprocessing

### Layer 1: Fixed Indicator Cache (compute once at startup)

Indicators that don't depend on any optimized parameter:
- ATR(14), ADX(14), +DI(14), -DI(14)
- ROC(5), ROC(10), ROC(20)
- Volume SMA(21), Volume ratio
- OBV, OBV EMA(20)
- Efficiency Ratio(10), ER regime
- KAMA(2/30), KAMA slope

**14 columns computed ONCE per symbol.** Reused by all 3,200 evaluations.

### Layer 2: Pre-computed Variable Indicator Variants

Indicators that depend on ONE integer parameter (small range):
- EMA fast: period 5-15 → 11 variants per symbol
- EMA medium: period 15-35 → 21 variants per symbol
- EMA trend: period 30-80 → 51 variants per symbol
- RSI: period 7-28 → 22 variants per symbol

**105 additional arrays pre-computed per symbol at startup** (~0.5s for 20 symbols).

### Layer 3: Lazy-Cached Combo Indicators

Indicators depending on multiple parameters or continuous params:
- MACD: depends on (macd_fast, macd_slow, macd_signal) triple
- Bollinger: depends on (bollinger_period, bollinger_std) pair

Cached on first computation per (symbol, params_tuple). Within a generation of 80 individuals, ~50% cache hit rate. Grows across generations as NSGA-II revisits good regions.

### Vectorized Scoring

Instead of calling `generate_signal()` per bar (which re-runs 5 scoring methods through pandas `.iloc[-1]`):

1. Assemble all indicator columns as numpy arrays from L1+L2+L3 caches
2. Compute all 5 component scores (trend, momentum, volatility, volume, mean_reversion) as vectorized numpy operations across ALL evaluation bars simultaneously
3. Apply weighted composite, trend filter, chop multiplier — all vectorized
4. Correlate result array with forward returns in one `np.corrcoef()` call

### Multiprocessing

Replace pymoo's `ElementwiseProblem` with batch `Problem` evaluation. Distribute 80 individuals across 16 Ryzen 9 cores using `multiprocessing.Pool.starmap()`.

**Critical**: The L1/L2 caches must be shared across workers (either via `multiprocessing.Manager` or passed as fork-inherited read-only data, or simply recomputed per worker since they're fast).

## Performance Estimate

| Metric | Before | After |
|--------|--------|-------|
| Indicator compute per eval | 25 × 3ms × 20 syms = 1,500ms | ~1ms × 20 syms = 20ms |
| Scoring per eval | included above | ~0.5ms × 20 syms = 10ms |
| Evals per generation | 80 sequential | 80 / 16 cores = 5 batches |
| Per market | ~80 minutes | ~6 seconds |
| Full 8-market run | 12+ hours | **~1 minute** |

## Files Changed

### Modified: `backtests/indicator_optimizer.py`

New internal components (~220 LOC):

1. **`IndicatorCache` class** (~80 LOC)
   - `__init__(ohlcv_cache, fwd_returns)`: computes L1 + L2 caches at construction
   - `get_fixed(symbol)` → dict of numpy arrays (14 fixed indicator columns)
   - `get_variable(symbol, param_name, param_value)` → numpy array (L2 lookup)
   - `get_macd(symbol, fast, slow, signal)` → tuple of 3 numpy arrays (L3 lazy cache)
   - `get_bollinger(symbol, period, std)` → tuple of 5 numpy arrays (L3 lazy cache)

2. **`evaluate_params_fast()` function** (~50 LOC)
   - Takes `IndicatorCache` instead of raw OHLCV
   - Assembles indicator columns from cache lookups
   - Vectorized scoring across all evaluation bars
   - Returns same (neg_corr, neg_hit_rate, noise) tuple

3. **`_vectorized_score()` function** (~60 LOC)
   - Port of the 5 `score_*` methods operating on numpy arrays
   - Input: all indicator arrays + bar indices array
   - Output: score array (one score per evaluation bar)
   - Applies weighted composite + trend filter + chop multiplier

4. **`BatchIndicatorProblem(Problem)` class** (~30 LOC)
   - Replaces `IndicatorProblem(ElementwiseProblem)`
   - `_evaluate(X, out)` receives ALL 80 individuals, dispatches to pool

### Unchanged
- `backtests/indicator_optimizer_config.py` — no changes
- `src/signals/unified_scorer.py` — no changes (production code untouched)
- Results format, CLI args, Pareto selection logic — identical

## Scoring Parity Guarantee

The vectorized scorer must produce **identical scores** to the original `generate_signal()` path. Verified by:

1. **Unit test**: Run both paths on same DataFrame + params, assert scores match within float tolerance (1e-10)
2. **Integration test**: Run optimizer with `--pop-size 5 --n-gen 2` on one market, verify Pareto front is identical between old and new paths
3. The original `evaluate_params()` function is kept (renamed `evaluate_params_reference()`) for comparison

## Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Scoring parity drift | Wrong optimization results | Exhaustive unit tests comparing both paths |
| Multiprocessing on Windows | `spawn` not `fork`, no shared memory | Pass cache data via `Pool` initializer or use `concurrent.futures.ProcessPoolExecutor` |
| Memory from L3 cache growth | Could grow unbounded | Cap L3 cache at 1,000 entries per symbol, LRU eviction |
| MACD dependency chain | MACD signal depends on MACD line | Cache MACD line and signal together as a triple |

## Success Criteria

- [ ] Full 8-market optimization completes in under 5 minutes
- [ ] Parity test: vectorized scores match reference within 1e-10
- [ ] All existing tests pass (no changes to production code)
- [ ] Memory usage stays under 2GB peak
