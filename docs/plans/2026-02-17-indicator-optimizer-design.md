# Signal Indicator Optimizer — Design Document

**Date**: 2026-02-17
**Goal**: Optimize upstream indicator parameters (MACD, RSI, BB, EMA) per market using NSGA-II genetic algorithm, validated via CPCV staged engine.

## Problem Statement

The current CPCV optimizer tunes downstream parameters (entry thresholds, trailing stops, R:R ratios) but takes upstream signal quality as given. The indicator parameters feeding the signal scorer use textbook defaults from the 1970s-90s (MACD 12/26/9, RSI 14, BB 20/2.0) — designed for daily US equity charts. Our system trades 8 instrument types across 1h/4h timeframes with fundamentally different microstructures.

**Current 2-layer architecture:**
```
Layer 1 (FIXED — textbook defaults):
  Indicators (EMA/MACD/RSI/BB/ROC/KAMA/ADX/OBV) → Signal score [-100, +100]

Layer 2 (CPCV optimizes):
  Signal → Entry/Exit decisions (min_score, R:R, trailing, breakeven, ER...)
```

**Proposed: Optimize Layer 1 per market, then Layer 2 adapts via existing CPCV.**

## Architecture

### Optimization Algorithm: NSGA-II (pymoo)

**Why NSGA-II:**
- 72 mixed-integer params (9 per market × 8 markets) — genetic algorithms' sweet spot
- Multi-objective: Sharpe vs hit rate vs noise (no need to collapse into single scalar)
- Handles integer params (periods) natively via `MixedVariableGA`
- Pareto front gives 20-50 candidate solutions, not just 1
- Natural parallelism: evaluate population in parallel

**Why NOT alternatives:**
- **Optuna TPE**: Designed for 5-30 params, struggles at 72
- **CMA-ES**: Continuous only, our params are integer periods
- **OR-Tools**: Constraint programming, not noisy black-box optimization
- **Grid search**: 3^72 = impossible

### Market Groups (8 independent optimizations)

Each market gets its own 9 indicator parameters:

| Market | Symbols | Timeframe | Characteristics |
|--------|---------|-----------|-----------------|
| `crypto` | BTC, ETH, SOL, ... (22) | 4h | High vol, 24/7, momentum-driven |
| `us_stock` | AAPL, MSFT, ... (15) | 1h | Lower vol, mean-reverting intraday |
| `european` | AZN.L, IBE.MC, ... (22) | 4h | Mixed vol, FX overlay |
| `asian` | 9984.T, 005930.KS, ... (14) | 1h | Thin liquidity, gap-prone |
| `emerging` | BTI.JO, BBCA.JK, ... (6) | 1h | High spread, trend-following |
| `futures` | MES, MNQ, MGC, ... (9) | 4h | Margin-based, overnight sessions |
| `forex` | EURUSD-FX, ... (4) | 4h | Mean-reverting, low vol |
| `cfd` | IBUS500-CFD, ... (10) | 4h | Index-tracking, correlated |

### 9 Core Parameters Per Market

| # | Parameter | Type | Range | Default | Component |
|---|-----------|------|-------|---------|-----------|
| 1 | `ema_fast` | int | [5, 15] | 9 | Trend (35%) |
| 2 | `ema_medium` | int | [15, 35] | 21 | Trend |
| 3 | `ema_trend` | int | [30, 80] | 50 | Trend |
| 4 | `macd_fast` | int | [6, 18] | 12 | Momentum (30%) |
| 5 | `macd_slow` | int | [18, 40] | 26 | Momentum |
| 6 | `macd_signal` | int | [5, 15] | 9 | Momentum |
| 7 | `rsi_period` | int | [7, 28] | 14 | Momentum |
| 8 | `bollinger_period` | int | [10, 30] | 20 | Volatility (15%) |
| 9 | `bollinger_std` | float | [1.5, 3.0] | 2.0 | Volatility + Reversion |

**Constraints:**
- `ema_fast < ema_medium < ema_trend`
- `macd_fast < macd_slow`
- `macd_fast >= 2 * macd_signal` (standard MACD constraint)

### Objective Functions (3 per market)

For each market, the NSGA-II minimizes:

1. **Negative mean correlation** (maximize): `pearsonr(signal_score, forward_3bar_return)` averaged across all symbols in market
2. **Negative hit rate** (maximize): `% of signals where sign(score) == sign(forward_return)` — directional accuracy
3. **Correlation noise** (minimize): `std(per_symbol_correlations)` — consistency across symbols

Total: 24 objectives (3 × 8 markets). pymoo handles this via reference-point NSGA-III if >3 objectives per sub-problem, or 8 independent NSGA-II runs (1 per market, 3 objectives each).

**Decision: 8 independent runs** — markets are independent, and 3-objective NSGA-II is well-studied. This also enables full parallelism (8 markets simultaneously).

### Evaluation Function (Proxy)

```python
def evaluate_market(params: dict, market: str, ohlcv_cache, fwd_returns) -> tuple[float, float, float]:
    """Evaluate indicator params for one market. ~10-20 sec per market."""
    scorer = UnifiedSignalScorer(custom_indicator_params=params)
    correlations = []
    hit_rates = []

    for symbol in MARKET_SYMBOLS[market]:
        df = ohlcv_cache[symbol]
        scores = []
        for i in range(50, len(df), 6):  # Every 6th bar (matches production SIGNAL_EVERY_N)
            signal = scorer.generate_signal(df.iloc[:i+1], symbol=symbol)
            scores.append(signal.score)

        fwd = fwd_returns[symbol]  # Pre-computed 3-bar forward returns
        # Align lengths
        n = min(len(scores), len(fwd))
        corr, _ = pearsonr(scores[:n], fwd[:n])
        hit = np.mean(np.sign(scores[:n]) == np.sign(fwd[:n]))

        correlations.append(corr)
        hit_rates.append(hit)

    return (
        -np.mean(correlations),    # minimize (= maximize correlation)
        -np.mean(hit_rates),       # minimize (= maximize hit rate)
        np.std(correlations),      # minimize noise
    )
```

**Runtime estimate**: 102 symbols × ~0.1s per signal generation × ~300 bars / 6 = ~500 signal evals per symbol. Total ~5,100 evals per population member. With numpy vectorization: ~10-20 sec per market, ~2 min for all 8 markets.

## Pipeline

### Phase 0: Precompute Cache (~5 min)

1. Download/load OHLCV for all 102 symbols (reuse existing CPCV cache if available)
2. Pre-compute 3-bar forward returns for each symbol:
   ```python
   fwd_returns[symbol] = df['close'].pct_change(3).shift(-3).dropna()
   ```
3. Group symbols into 8 markets
4. Save cache to `data/indicator_opt/cache_phase0.pkl`

### Phase 1: NSGA-II Per-Market (~3h total, parallelizable)

For each of 8 markets (can run in parallel):
- Population size: 80
- Generations: 40
- Total evaluations: 3,200 per market
- At ~15 sec/eval: ~800 sec (~13 min) per market
- With 8 workers in parallel: **~15 min total**
- But serial (1 market at a time): ~100 min

**Output**: 8 Pareto fronts, each with ~20-50 non-dominated solutions.

### Phase 2: Pareto Selection (~instant)

For each market's Pareto front:
1. Filter solutions where hit_rate > 52% (better than random)
2. Rank by mean correlation (primary) with noise < 0.15 (stability)
3. Select top 3 per market
4. Combine into full configs: 3^8 = 6,561 combinations (too many)
5. **Simplification**: Take best-1 per market → 1 global config. Take best-3 → 3 global configs.

### Phase 3: CPCV Validation (~2h)

For each of the top 3 global configs:
1. Override `UnifiedSignalScorer` indicator params with optimized values
2. Run full CPCV staged for all 5 portfolios (reuse OHLCV cache)
3. Compare OOS Sharpe, MaxDD, #Trades vs baseline (current textbook defaults)
4. Select config with best OOS Sharpe that is NOT overfit (IS/OOS < adaptive threshold)

### Phase 4: Deploy

1. Write winning per-market params to `config.yaml` under `indicators.per_market:`
2. Re-run production CPCV with new indicator params → get updated entry/exit params
3. Both Layer 1 + Layer 2 now optimized

## File Structure

```
backtests/
  indicator_optimizer.py        # Main NSGA-II optimizer (~400 LOC)
  indicator_optimizer_config.py # Per-market param ranges & constraints (~80 LOC)

src/signals/
  unified_scorer.py             # MODIFY: accept custom_indicator_params dict
                                # Falls back to config.yaml if not provided

config.yaml                     # NEW SECTION: indicators.per_market
src/config/dataclasses.py       # NEW: PerMarketIndicatorConfig dataclass
src/config/loader.py            # Load per_market overrides
src/core/trading_config.py      # Expose per_market indicator params
```

## Changes to Existing Code

### unified_scorer.py

Current: Reads indicator params from config.yaml at `__init__`.
Change: Accept optional `custom_indicator_params: dict` override.

```python
class UnifiedSignalScorer:
    def __init__(self, config=None, custom_indicator_params: dict | None = None):
        # If custom params provided, use them (for optimizer)
        # Otherwise, load from config as usual
        if custom_indicator_params:
            self._ema_fast = custom_indicator_params.get('ema_fast', 9)
            ...
        else:
            self._ema_fast = config.indicators.ema_fast  # existing behavior
```

### Per-market indicator resolution

The scanner (paper_trader, IB live, backtest) needs to pass market-specific params:

```python
# In scanner or signal generation:
market = classify_market(symbol)  # "crypto", "us_stock", etc.
indicator_params = config.get_indicator_params(market)  # per-market or global fallback
scorer = UnifiedSignalScorer(custom_indicator_params=indicator_params)
signal = scorer.generate_signal(df, symbol=symbol)
```

### config.yaml new section

```yaml
indicators:
  # Global defaults (used when per_market not specified)
  ema_fast: 9
  ema_medium: 21
  ema_trend: 50
  macd_fast: 12
  macd_slow: 26
  macd_signal: 9
  rsi_period: 14
  bollinger_period: 20
  bollinger_std: 2.0
  ...

  # Per-market overrides (populated by indicator_optimizer.py)
  per_market:
    crypto:
      ema_fast: 7        # Faster for volatile 4h crypto
      rsi_period: 10     # Shorter lookback captures momentum faster
      bollinger_std: 2.5  # Wider bands for higher volatility
    us_stock:
      ema_fast: 12       # Slower for less volatile 1h stocks
      rsi_period: 21     # Longer lookback for mean-reversion signals
    # ... (8 markets total, only overridden params listed)
```

## Dependencies

- `pymoo>=0.6.0` — NSGA-II implementation with mixed-variable support
- `scipy` — already installed (pearsonr)
- No other new dependencies

## Risk Assessment

| Risk | Mitigation |
|------|-----------|
| Overfitting indicator params to training data | CPCV Phase 3 validation on OOS data |
| Forward returns proxy doesn't correlate with P&L | Phase 3 catches this — if CPCV OOS Sharpe doesn't improve, reject |
| Per-market splits too small (forex = 4 symbols) | Forex/emerging may stay at global defaults if not enough data |
| NSGA-II converges to local optimum | 80 population size + mutation rate 0.2 ensures exploration |
| Config complexity explosion (72 new params) | Only override params that differ significantly from defaults (>15% change) |

## Success Criteria

1. At least 3 of 8 markets show statistically significant improvement in forward correlation (>0.05 increase)
2. CPCV OOS Sharpe improves for at least 3 of 5 portfolios
3. No portfolio shows OOS Sharpe degradation > 10%
4. Runtime < 4h total (Phase 0+1+2+3)

## Estimated LOC

| File | LOC | Description |
|------|-----|-------------|
| `indicator_optimizer.py` | ~400 | Main optimizer (pymoo problem, runner, reporting) |
| `indicator_optimizer_config.py` | ~80 | Param ranges, constraints, market groups |
| `unified_scorer.py` (modify) | ~30 | Add `custom_indicator_params` support |
| `config.yaml` (modify) | ~50 | New `per_market` section |
| `src/config/dataclasses.py` (modify) | ~30 | `PerMarketIndicatorConfig` dataclass |
| `src/config/loader.py` (modify) | ~20 | Load per_market overrides |
| `src/core/trading_config.py` (modify) | ~15 | `get_indicator_params(market)` method |
| Tests | ~200 | Optimizer tests + config parity |
| **Total** | **~825** | |
