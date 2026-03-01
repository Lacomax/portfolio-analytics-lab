# Signal Indicator Optimizer — Implementation Plan

> **Status:** COMPLETED and expanded in v3.101.0 (9 -> 20 params, Spearman correlation, fully vectorized scoring, optional GPU/CuPy acceleration).

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Optimize upstream indicator parameters (MACD, RSI, BB, EMA) per market using pymoo NSGA-II, validated via CPCV staged engine.

**Architecture:** 8 independent NSGA-II runs (1 per market, 3 objectives each), using forward-returns correlation as fast proxy. Top candidates validated via CPCV staged. Per-market params stored in config.yaml.

**Tech Stack:** pymoo (NSGA-II), scipy (pearsonr), numpy, existing UnifiedSignalScorer + CPCV infrastructure.

---

## Task 1: Move Module-Level Indicator Constants to Instance Variables

**Why:** MACD_FAST/SLOW/SIGNAL, ROC_SHORT/MEDIUM/LONG, OBV_EMA_PERIOD, KAMA params, and scoring multipliers are module-level constants in `unified_scorer.py`. The optimizer needs to override them per-instance. EMA/RSI/ATR/BB already work as instance vars.

**Files:**
- Modify: `src/signals/unified_scorer.py` (lines 48-134 constants, lines 217-241 __init__, lines 340-450 calculate_indicators)
- Test: `tests/test_unified_scorer_params.py` (new)

**Step 1: Write the failing test**

```python
# tests/test_unified_scorer_params.py
"""Test that UnifiedSignalScorer accepts custom indicator params."""
import pandas as pd
import numpy as np
from src.signals.unified_scorer import UnifiedSignalScorer

def _make_df(n=100):
    """Generate synthetic OHLCV DataFrame."""
    np.random.seed(42)
    close = 100 + np.cumsum(np.random.randn(n) * 0.5)
    return pd.DataFrame({
        "open": close - 0.2,
        "high": close + 0.5,
        "low": close - 0.5,
        "close": close,
        "volume": np.random.randint(1000, 10000, n),
    })

class TestCustomIndicatorParams:
    def test_custom_macd_params(self):
        """MACD params should be overridable via __init__."""
        scorer = UnifiedSignalScorer(macd_fast=8, macd_slow=20, macd_signal=6)
        assert scorer.macd_fast == 8
        assert scorer.macd_slow == 20
        assert scorer.macd_signal == 6

    def test_custom_roc_params(self):
        scorer = UnifiedSignalScorer(roc_short=3, roc_medium=8, roc_long=15)
        assert scorer.roc_short == 3
        assert scorer.roc_medium == 8
        assert scorer.roc_long == 15

    def test_custom_kama_params(self):
        scorer = UnifiedSignalScorer(kama_fast=3, kama_slow=25, kama_slope_bars=3)
        assert scorer.kama_fast == 3
        assert scorer.kama_slow == 25
        assert scorer.kama_slope_bars == 3

    def test_custom_obv_params(self):
        scorer = UnifiedSignalScorer(obv_ema_period=15, volume_avg_bars=14)
        assert scorer.obv_ema_period == 15
        assert scorer.volume_avg_bars == 14

    def test_default_params_unchanged(self):
        """Default scorer should use config.yaml values (backward compat)."""
        scorer = UnifiedSignalScorer()
        # These should match config.yaml defaults
        assert scorer.macd_fast == 12
        assert scorer.macd_slow == 26
        assert scorer.macd_signal == 9
        assert scorer.roc_short == 5

    def test_custom_params_affect_signal(self):
        """Different params should produce different signals."""
        df = _make_df(100)
        s1 = UnifiedSignalScorer()
        s2 = UnifiedSignalScorer(macd_fast=6, macd_slow=18, rsi_period=7)
        sig1 = s1.generate_signal(df, "TEST")
        sig2 = s2.generate_signal(df, "TEST")
        # Scores should differ (not identical)
        assert sig1.score != sig2.score

    def test_from_dict_constructor(self):
        """Accept a dict of params for easy optimizer integration."""
        params = {"ema_fast": 7, "macd_fast": 8, "rsi_period": 10, "bollinger_std": 2.5}
        scorer = UnifiedSignalScorer.from_params(params)
        assert scorer.ema_fast == 7
        assert scorer.macd_fast == 8
        assert scorer.rsi_period == 10
        assert scorer.bb_std == 2.5
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_unified_scorer_params.py -v`
Expected: FAIL — `__init__` doesn't accept `macd_fast`, `roc_short`, etc.

**Step 3: Implement — move constants to instance variables**

In `unified_scorer.py`:

1. Keep module-level constants as DEFAULT values (backward compat)
2. Add new params to `__init__` with defaults from module constants:
   ```python
   def __init__(
       self,
       ema_fast=DEFAULT_EMA_FAST, ema_slow=DEFAULT_EMA_SLOW, ema_trend=DEFAULT_EMA_TREND,
       rsi_period=DEFAULT_RSI_PERIOD, atr_period=DEFAULT_ATR_PERIOD, adx_period=DEFAULT_ADX_PERIOD,
       bb_period=DEFAULT_BB_PERIOD, bb_std=DEFAULT_BB_STD,
       # NEW: previously module-level only
       macd_fast=MACD_FAST, macd_slow=MACD_SLOW, macd_signal=MACD_SIGNAL,
       roc_short=ROC_SHORT, roc_medium=ROC_MEDIUM, roc_long=ROC_LONG,
       obv_ema_period=OBV_EMA_PERIOD, volume_avg_bars=VOLUME_SMA_PERIOD,
       kama_fast=KAMA_FAST, kama_slow=KAMA_SLOW, kama_slope_bars=KAMA_SLOPE_BARS,
       er_period=ER_PERIOD,
       weights_trending=None, weights_ranging=None,
   ):
   ```
3. Store all as `self.X` and replace module constant references in `calculate_indicators()` and scoring methods with `self.X`
4. Add `@classmethod from_params(cls, params: dict)` factory that maps dict keys to constructor args

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_unified_scorer_params.py -v`
Expected: PASS

**Step 5: Run full test suite**

Run: `pytest tests/ -x -q`
Expected: All 2,961+ tests pass (backward compat preserved via defaults)

**Step 6: Commit**

```bash
git add src/signals/unified_scorer.py tests/test_unified_scorer_params.py
git commit -m "refactor: move indicator constants to instance vars in UnifiedSignalScorer"
```

---

## Task 2: Add Per-Market Indicator Config to config.yaml + Dataclasses

**Why:** The optimizer will write per-market params. Production code needs to load and route them.

**Files:**
- Modify: `config.yaml` (add `indicators.per_market` section)
- Modify: `src/config/dataclasses.py` (add `PerMarketIndicatorParams` dataclass)
- Modify: `src/config/loader.py` (load per_market overrides)
- Modify: `src/core/trading_config.py` (expose `get_indicator_params(market)`)
- Test: `tests/test_per_market_indicators.py` (new)

**Step 1: Write failing tests**

```python
# tests/test_per_market_indicators.py
"""Test per-market indicator parameter loading."""
from src.config.dataclasses import PerMarketIndicatorParams
from src.core.trading_config import TradingConfig

class TestPerMarketIndicatorParams:
    def test_dataclass_creation(self):
        p = PerMarketIndicatorParams(ema_fast=7, rsi_period=10)
        assert p.ema_fast == 7
        assert p.rsi_period == 10
        assert p.macd_fast is None  # Not overridden

    def test_get_indicator_params_global_fallback(self):
        """When no per-market override, return global defaults."""
        config = TradingConfig()
        params = config.get_indicator_params("unknown_market")
        assert params["ema_fast"] == 9  # global default

    def test_get_indicator_params_with_override(self):
        """Per-market override should merge with global defaults."""
        config = TradingConfig()
        # Simulate per_market override for crypto
        config._per_market_indicators = {"crypto": PerMarketIndicatorParams(ema_fast=7, rsi_period=10)}
        params = config.get_indicator_params("crypto")
        assert params["ema_fast"] == 7   # overridden
        assert params["rsi_period"] == 10  # overridden
        assert params["macd_fast"] == 12   # global fallback

    def test_config_parity_per_market(self):
        """config.yaml per_market section loads correctly."""
        from src.config.loader import Config
        cfg = Config()
        # Should not crash even if per_market is empty
        params = cfg.get_indicator_params_for_market("crypto")
        assert isinstance(params, dict)
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_per_market_indicators.py -v`
Expected: FAIL — `PerMarketIndicatorParams` and `get_indicator_params` don't exist

**Step 3: Implement**

1. **`src/config/dataclasses.py`**: Add `PerMarketIndicatorParams` (all fields Optional, None = use global):
   ```python
   @dataclass
   class PerMarketIndicatorParams:
       ema_fast: int | None = None
       ema_medium: int | None = None
       ema_trend: int | None = None
       macd_fast: int | None = None
       macd_slow: int | None = None
       macd_signal: int | None = None
       rsi_period: int | None = None
       bollinger_period: int | None = None
       bollinger_std: float | None = None
   ```

2. **`config.yaml`**: Add empty per_market section under indicators:
   ```yaml
   indicators:
     # ... existing global params ...
     per_market: {}  # Populated by indicator_optimizer.py
   ```

3. **`src/config/loader.py`**: Load per_market dict:
   ```python
   def get_indicator_params_for_market(self, market: str) -> dict:
       global_params = {field: getattr(self.indicators, field) for field in ...}
       per_market = self._raw.get("indicators", {}).get("per_market", {}).get(market, {})
       return {**global_params, **{k: v for k, v in per_market.items() if v is not None}}
   ```

4. **`src/core/trading_config.py`**: Add `get_indicator_params(market)` method

**Step 4-6: Test, verify, commit**

```bash
git commit -m "feat: add per-market indicator config support"
```

---

## Task 3: Add Market Classification Helper

**Why:** The optimizer and production code need `symbol → market` mapping. Currently scattered across multiple files.

**Files:**
- Modify: `src/core/symbol_classifier.py` (add `get_market_group()`)
- Test: `tests/test_symbol_classifier.py` (add tests)

**Step 1: Write failing test**

```python
def test_get_market_group():
    from src.core.symbol_classifier import get_market_group
    assert get_market_group("BTC-USD") == "crypto"
    assert get_market_group("AAPL") == "us_stock"
    assert get_market_group("AZN.L") == "european"
    assert get_market_group("9984.T") == "asian"
    assert get_market_group("BTI.JO") == "emerging"
    assert get_market_group("MES-FUT") == "futures"
    assert get_market_group("EURUSD-FX") == "forex"
    assert get_market_group("IBUS500-CFD") == "cfd"
    assert get_market_group("MET-FUT") == "futures"  # crypto futures → futures pool
    assert get_market_group("SOXL") == "leveraged"
```

**Step 2-6: Implement, test, commit**

Simple function using existing `is_*` helpers. ~15 LOC.

```bash
git commit -m "feat: add get_market_group() to symbol_classifier"
```

---

## Task 4: Install pymoo + Create Optimizer Config

**Why:** Define parameter ranges, constraints, and market groups for NSGA-II.

**Files:**
- Create: `backtests/indicator_optimizer_config.py` (~80 LOC)
- Modify: `pyproject.toml` (add pymoo to backtesting deps)

**Step 1: Install pymoo**

```bash
pip install pymoo>=0.6.0
```

Add to `pyproject.toml` under `[project.optional-dependencies]` backtesting group.

**Step 2: Create config file**

```python
# backtests/indicator_optimizer_config.py
"""Parameter ranges, constraints, and market groups for indicator optimization."""
from dataclasses import dataclass

@dataclass(frozen=True)
class ParamRange:
    name: str
    type: str  # "int" or "float"
    low: int | float
    high: int | float
    default: int | float

INDICATOR_PARAMS: list[ParamRange] = [
    ParamRange("ema_fast", "int", 5, 15, 9),
    ParamRange("ema_medium", "int", 15, 35, 21),
    ParamRange("ema_trend", "int", 30, 80, 50),
    ParamRange("macd_fast", "int", 6, 18, 12),
    ParamRange("macd_slow", "int", 18, 40, 26),
    ParamRange("macd_signal", "int", 5, 15, 9),
    ParamRange("rsi_period", "int", 7, 28, 14),
    ParamRange("bollinger_period", "int", 10, 30, 20),
    ParamRange("bollinger_std", "float", 1.5, 3.0, 2.0),
]

MARKET_GROUPS: dict[str, list[str]] = {
    "crypto": [...],      # from validated_watchlist.json
    "us_stock": [...],
    "european": [...],
    "asian": [...],
    "emerging": [...],
    "futures": [...],
    "forex": [...],
    "cfd": [...],
}
# Load dynamically from validated_watchlist.json + get_market_group()
```

**Step 3: Commit**

```bash
git commit -m "feat: add indicator optimizer config — param ranges and market groups"
```

---

## Task 5: Implement NSGA-II Optimizer Core

**Why:** The main optimizer that runs 8 independent NSGA-II optimizations.

**Files:**
- Create: `backtests/indicator_optimizer.py` (~400 LOC)
- Test: `tests/test_indicator_optimizer.py` (new, ~150 LOC)

**Step 1: Write failing test**

```python
class TestIndicatorProblem:
    def test_problem_dimensions(self):
        """Problem should have 9 variables and 3 objectives."""
        problem = IndicatorProblem(market="crypto", ohlcv_cache={}, fwd_returns={})
        assert problem.n_var == 9
        assert problem.n_obj == 3

    def test_constraint_ema_ordering(self):
        """ema_fast < ema_medium < ema_trend must be enforced."""
        problem = IndicatorProblem(market="crypto", ohlcv_cache={}, fwd_returns={})
        # Invalid: ema_fast=20 > ema_medium=15
        params = {"ema_fast": 20, "ema_medium": 15, "ema_trend": 50, ...}
        assert problem._check_constraints(params) is False

    def test_evaluate_returns_3_objectives(self):
        """Evaluation should return (neg_corr, neg_hitrate, noise)."""
        # Uses mock OHLCV data
        ...

class TestOptimizerPipeline:
    def test_phase0_precompute(self):
        """Phase 0 should produce OHLCV cache and forward returns."""
        ...

    def test_full_run_smoke(self):
        """Smoke test: 2 generations, population 4, 1 market."""
        result = run_market_optimization(
            market="crypto",
            symbols=["BTC-USD"],
            pop_size=4,
            n_gen=2,
            ohlcv_cache=mock_cache,
            fwd_returns=mock_fwd,
        )
        assert len(result.pareto_front) > 0
```

**Step 2: Implement**

Core structure:
```python
class IndicatorProblem(ElementwiseProblem):
    """pymoo problem definition for one market."""
    def __init__(self, market, ohlcv_cache, fwd_returns, symbols):
        # 9 mixed variables (8 int + 1 float)
        vars = {f"x{i}": Integer(bounds=(p.low, p.high)) for i, p in enumerate(INT_PARAMS)}
        vars["x8"] = Real(bounds=(1.5, 3.0))  # bollinger_std
        super().__init__(vars=vars, n_obj=3, n_ieq_constr=2)

    def _evaluate(self, X, out, *args, **kwargs):
        params = self._decode(X)
        if not self._check_constraints(params):
            out["F"] = [1e6, 1e6, 1e6]  # penalty
            out["G"] = [1.0, 1.0]
            return
        scorer = UnifiedSignalScorer.from_params(params)
        correlations, hit_rates = [], []
        for symbol in self.symbols:
            # generate signals, compute correlation with forward returns
            ...
        out["F"] = [-np.mean(correlations), -np.mean(hit_rates), np.std(correlations)]
        out["G"] = [params["ema_fast"] - params["ema_medium"] + 1,
                     params["macd_fast"] - params["macd_slow"] + 1]

def run_market_optimization(market, symbols, pop_size=80, n_gen=40, ...):
    problem = IndicatorProblem(market, ...)
    algorithm = MixedVariableGA(pop_size=pop_size)
    res = minimize(problem, algorithm, ("n_gen", n_gen), seed=42, verbose=True)
    return res

def main():
    # Phase 0: precompute
    # Phase 1: 8 parallel NSGA-II runs
    # Phase 2: select Pareto front
    # Phase 3: (optional) CPCV validation
```

**Step 3: CLI interface**

```bash
python backtests/indicator_optimizer.py                    # Full run (8 markets)
python backtests/indicator_optimizer.py --market crypto     # Single market
python backtests/indicator_optimizer.py --pop-size 20 --n-gen 5  # Quick smoke test
python backtests/indicator_optimizer.py --skip-download     # Reuse cached OHLCV
python backtests/indicator_optimizer.py --validate-cpcv     # Run Phase 3 CPCV validation
```

**Step 4-6: Test, verify, commit**

```bash
git commit -m "feat: add NSGA-II indicator optimizer — per-market signal param optimization"
```

---

## Task 6: Integrate Per-Market Params into Production Pipeline

**Why:** Paper trader, IB Live, and backtest scanners need to use per-market indicator params.

**Files:**
- Modify: `src/paper_trading/scanner.py` (pass market-specific params to scorer)
- Modify: `src/ib_live/scanner.py` (same)
- Modify: `backtests/backtest_production_v2.py` (same)
- Modify: `backtests/unified_engine.py` (same)
- Test: Integration test in existing test files

**Step 1: Write failing test**

```python
def test_scanner_uses_per_market_params(mock_config):
    """Scanner should instantiate scorer with per-market params."""
    mock_config.indicators.per_market = {"crypto": {"rsi_period": 10}}
    # Verify scorer created with rsi_period=10 for BTC-USD
    ...
```

**Step 2: Implement**

At each site where `UnifiedSignalScorer()` is instantiated, add:
```python
from src.core.symbol_classifier import get_market_group

market = get_market_group(symbol)
indicator_params = config.get_indicator_params(market)
scorer = UnifiedSignalScorer.from_params(indicator_params)
```

**Important:** The scorer should be cached per-market (not per-symbol) to avoid redundant instantiation. Create `_scorer_cache: dict[str, UnifiedSignalScorer]`.

**Step 3-6: Test, verify, commit**

```bash
git commit -m "feat: integrate per-market indicator params into all scanners"
```

---

## Task 7: End-to-End Validation

**Why:** Verify the full pipeline works: optimize → deploy → backtest.

**Files:**
- No new files, uses existing infrastructure

**Step 1: Run smoke test optimization**

```bash
python backtests/indicator_optimizer.py --market crypto --pop-size 10 --n-gen 3 --skip-download
```

Expected: Completes in ~5 min, produces Pareto front with 3-10 solutions.

**Step 2: Apply best params to config.yaml**

The optimizer writes results to `data/indicator_opt/results_YYYY-MM-DD.json`. Manually or automatically copy best to config.yaml.

**Step 3: Run backtest comparison**

```bash
# Baseline (current defaults)
python backtests/backtest_production_v2.py --months 3 --analyze > /tmp/baseline.txt

# With optimized indicator params
python backtests/backtest_production_v2.py --months 3 --analyze > /tmp/optimized.txt

# Compare
diff /tmp/baseline.txt /tmp/optimized.txt
```

**Step 4: Run CPCV with new params**

```bash
python backtests/cpcv_multi_portfolio.py --skip-download --portfolio HYBRID
```

Compare OOS Sharpe vs 0.275 baseline.

**Step 5: Commit final**

```bash
git commit -m "feat: indicator optimizer validated — per-market params deployed"
```

---

## Implementation Order

```
Task 1: Move constants to instance vars  [M, ~60 LOC change + 7 tests]  ── prerequisite for all
Task 2: Per-market config support         [S, ~80 LOC + 4 tests]         ── after Task 1
Task 3: get_market_group() helper         [S, ~15 LOC + 10 tests]        ── standalone
Task 4: pymoo install + optimizer config  [S, ~80 LOC]                   ── standalone
Task 5: NSGA-II optimizer core            [L, ~400 LOC + 150 LOC tests]  ── after Tasks 1-4
Task 6: Production integration            [M, ~50 LOC changes]           ── after Tasks 1-3
Task 7: E2E validation                    [S, manual + comparison]       ── after all
```

Tasks 2, 3, 4 can run in parallel after Task 1.

## Verification

1. After Task 1: `pytest tests/ -x -q` — all 2,961+ tests pass
2. After Task 5: Smoke test `--pop-size 10 --n-gen 3` completes
3. After Task 6: Paper trader and backtest produce signals with per-market params
4. After Task 7: OOS Sharpe comparison shows improvement (or no degradation)
