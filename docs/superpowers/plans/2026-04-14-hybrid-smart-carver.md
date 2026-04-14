# HYBRID Redesign: SMART Entries + CARVER Sizing

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the underperforming HYBRID portfolio strategy (PF 0.40, Sharpe -3.13) with a SMART+CARVER combination: SMART's entry quality filters + CARVER's ATR/Kelly/Regime sizing.

**Architecture:** The portfolio NAME stays "hybrid" everywhere (state file, config, UI). Only the strategy changes. Entry logic mirrors `can_enter_smart()` (A3 volume, R:R, ER, stock filters). Sizing uses CARVER's `calculate_carver_size()` (ATR targeting + Half-Kelly + Regime multiplier). Exits use SMART's config values (wider trailing 2.5x ATR, breakeven 0.75%). The dual crypto/stock split (`HybridCryptoConfig`/`HybridStockConfig`, `get_hybrid_dynamic_rr()`) is fully removed — crypto is disabled (max_crypto: 0) so the crypto path was dead code.

**Tech Stack:** Python, config.yaml, 4-file config sync pattern

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `config.yaml` | Modify | Remove `hybrid_crypto`/`hybrid_stock` entry blocks, copy SMART exit overrides |
| `src/config/__init__.py` | Modify | Remove `HybridCryptoConfig`/`HybridStockConfig` re-exports |
| `src/config/dataclasses.py` | Modify | Remove `HybridCryptoConfig`/`HybridStockConfig` dataclasses + `EntryConfig` fields |
| `src/config/loader.py` | Modify | Remove `hybrid_crypto()`/`hybrid_stock()` properties + imports |
| `src/core/trading_config.py` | Modify | Remove `HybridCryptoConfig`/`HybridStockConfig` + `_from_raw_dict()` fields |
| `src/core/entry_filters.py` | Modify | Rewrite `can_enter_hybrid()` to mirror `can_enter_smart()`, remove `get_hybrid_dynamic_rr()` |
| `paper_trader_v4.py` | Modify | Update `_PORTFOLIO_ENTRY_CONFIG` dispatch: `"carver": True` for HYBRID |
| `src/paper_trading/entry_pipeline.py` | Modify | Update `can_enter_hybrid()` wrapper |
| `src/paper_trading/exit_pipeline.py` | Modify | Route HYBRID exits to `check_smart_exits()` for all instruments |
| `src/paper_trading/scanner.py` | Modify | Remove HYBRID-specific pre-filter block using HybridCryptoConfig/HybridStockConfig |
| `src/ib_live/scanner.py` | Modify | Route HYBRID sizing to `calculate_carver_size()` |
| `src/telegram/commands_market.py` | Modify | Remove `_get_current_rr()` HYBRID dynamic R:R branch |
| `backtests/market_params.py` | Modify | Remove HYBRID-specific `hybrid_crypto`/`hybrid_stock` param building |
| `tests/test_core_entry_filters.py` | Modify | Remove/rewrite `get_hybrid_dynamic_rr` tests + HYBRID integration tests |
| `tests/test_config_loader.py` | Modify | Remove `test_hybrid_crypto_override`/`test_hybrid_stock_override` |
| `tests/test_config_parity.py` | Modify | Remove `test_entry_hybrid_crypto`/`test_entry_hybrid_stock` |

**Note:** `ScoreThresholdsConfig.hybrid_quality`/`hybrid_score` fields in `dataclasses.py` are the standard per-portfolio threshold mechanism (parallel to `conservative_quality`, etc.) — they STAY. Only `HybridCryptoConfig` and `HybridStockConfig` are removed.

---

### Task 1: Config cleanup — remove dual-path, copy SMART exits

**Files:**
- Modify: `config.yaml` (entry lines 59-72, exit lines 197-217)

- [ ] **Step 1: Remove `hybrid_crypto` and `hybrid_stock` entry blocks**

Delete the `hybrid_crypto:` block (6 lines) and `hybrid_stock:` block (6 lines). Keep `hybrid:` entry block with `min_score: 45, min_quality: GOOD`.

- [ ] **Step 2: Replace HYBRID exit overrides with SMART's actual values**

Copy SMART's exit block (lines 218-232) as HYBRID's exit overrides. Add CARVER's `breakeven_pct: 0.5` as the global default (SMART uses 0.75 globally but CARVER's faster breakeven adds protection):

```yaml
  hybrid:
    trailing_stock: 2.5             # SMART (CPCV confirmed)
    trailing_crypto: 1.0            # SMART (CPCV confirmed)
    breakeven_pct: 0.5              # CARVER (faster protection)
    stop_atr_minimum: 3.0           # SMART (CPCV confirmed)
    max_entries_per_day: 20
    market_overrides:
      futures:
        stop_atr_minimum: 6.0       # SMART (CPCV confirmed)
      us_stock:
        stop_atr_minimum: 0.0       # SMART (CPCV confirmed)
        partial_exit_pct: 1.0       # SMART (CPCV confirmed)
      european:
        stop_atr_minimum: 4.5       # SMART (CPCV confirmed)
        partial_exit_pct: 2.0       # SMART (CPCV confirmed)
      cfd:
        partial_exit_pct: 2.0
        stop_atr_minimum: 6.0
```

- [ ] **Step 3: Verify cleanup**

Run: `grep -n "hybrid_crypto\|hybrid_stock\|rr_high_vol\|rr_normal_vol\|rr_low_vol" config.yaml`
Expected: 0 matches (MAX has its own dynamic R:R but those are under `max_crypto`/`max_stock`).

- [ ] **Step 4: Commit**

```bash
git add config.yaml
git commit -m "config: replace HYBRID dual-path with SMART exits + CARVER breakeven"
```

---

### Task 2: Remove HybridCryptoConfig/HybridStockConfig (4-file sync)

**Files:**
- Modify: `src/config/__init__.py` (remove re-exports)
- Modify: `src/config/dataclasses.py` (remove dataclasses + EntryConfig fields)
- Modify: `src/config/loader.py` (remove properties + imports)
- Modify: `src/core/trading_config.py` (remove frozen copies + _from_raw_dict fields)

- [ ] **Step 1: Remove from `src/config/dataclasses.py`**

Delete `HybridCryptoConfig` class (~line 476) and `HybridStockConfig` class (~line 487). In `EntryConfig`, remove `hybrid_crypto` and `hybrid_stock` fields. Keep `hybrid: EntryPortfolioConfig`.

- [ ] **Step 2: Remove from `src/config/loader.py`**

Delete `hybrid_crypto` property (~line 1036), `hybrid_stock` property (~line 1048). Remove `HybridCryptoConfig`/`HybridStockConfig` imports. Remove `hybrid_crypto`/`hybrid_stock` from `_build_entry_config()`.

- [ ] **Step 3: Remove from `src/core/trading_config.py`**

Delete frozen `HybridCryptoConfig` (~line 192) and `HybridStockConfig` (~line 206) classes. Remove `hybrid_crypto`/`hybrid_stock` from `TradingConfig` fields and `_from_raw_dict()`.

- [ ] **Step 4: Remove from `src/config/__init__.py`**

Remove `HybridCryptoConfig`/`HybridStockConfig` from imports and `__all__`.

- [ ] **Step 5: Verify no broken references**

Run: `grep -rn "HybridCryptoConfig\|HybridStockConfig" src/ --include="*.py"`
Expected: 0 matches.

Run: `ruff check src/ && mypy src/ --strict`

- [ ] **Step 6: Commit**

```bash
git add src/config/ src/core/trading_config.py
git commit -m "config: remove HybridCryptoConfig/HybridStockConfig from 4-file sync"
```

---

### Task 3: Rewrite can_enter_hybrid() — mirror SMART logic

**Files:**
- Modify: `src/core/entry_filters.py`

- [ ] **Step 1: Delete `get_hybrid_dynamic_rr()` (lines 726-738)**

- [ ] **Step 2: Rewrite `can_enter_hybrid()` (lines 965-1065)**

Mirror `can_enter_smart()` signature and body exactly, but use "hybrid" for config lookups:

```python
def can_enter_hybrid(
    signal: dict[str, Any],
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
    *,
    df: pd.DataFrame | None = None,
    current_regime: str = "SIDEWAYS",
    inverse_etfs: frozenset[str] = frozenset(),
    bull_etfs: frozenset[str] = frozenset(),
    sector_map: dict[str, str] | None = None,
    sector_counts: dict[str, int] | None = None,
    max_per_sector: int = 2,
    max_leveraged: int = 1,
    leveraged_count: int = 0,
    volume_avg_bars: int = 21,
    vix_level: float = 0.0,
) -> EntryDecision:
    """HYBRID v2: SMART entry filters + CARVER sizing (applied in pipeline).

    Same quality filters as SMART (A3 volume, R:R, ER, stock filters).
    Sizing is CARVER's ATR+Kelly+Regime — configured in entry_pipeline.
    """
    thresholds = config.get_entry_thresholds("hybrid")

    reject = _common_entry_checks(
        signal, snapshot, config, "",
        min_quality=thresholds.min_quality,
        min_score=thresholds.min_score,
        vix_level=vix_level,
    )
    if reject:
        return reject

    symbol = signal.get("symbol", "")
    direction = get_direction(signal)
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)

    ok, reason = check_risk_reward(
        signal, config.risk.min_risk_reward, is_c, config.crypto.min_rr_ratio
    )
    if not ok:
        return EntryDecision(False, reason)
    ok, reason = check_efficiency_ratio(
        signal,
        config.get_er("hybrid", False),
        is_c,
        config.get_er("hybrid", True),
        is_forex_symbol=is_forex(symbol),
    )
    if not ok:
        return EntryDecision(False, reason)

    reject = _stock_filters(
        symbol, direction, config, "",
        current_regime=current_regime,
        inverse_etfs=inverse_etfs, bull_etfs=bull_etfs,
        sector_map=sector_map, sector_counts=sector_counts,
        max_per_sector=max_per_sector,
        max_leveraged=max_leveraged, leveraged_count=leveraged_count,
    )
    if reject:
        return reject

    a2a3_reject, volume_ratio = _check_a2_a3(
        df, direction, is_c, config, "", volume_avg_bars
    )
    if a2a3_reject:
        return a2a3_reject

    return EntryDecision(True, "OK", direction, volume_ratio)
```

- [ ] **Step 3: Verify**

Run: `mypy src/core/entry_filters.py --strict`

- [ ] **Step 4: Commit**

```bash
git add src/core/entry_filters.py
git commit -m "feat: rewrite can_enter_hybrid — SMART filters (A3 volume, R:R, ER, stock)"
```

---

### Task 4: Update sizing dispatch — CARVER sizing for HYBRID

**Files:**
- Modify: `paper_trader_v4.py` (~line 158, `_PORTFOLIO_ENTRY_CONFIG`)
- Modify: `src/paper_trading/entry_pipeline.py` (wrapper + sizing)
- Modify: `src/ib_live/scanner.py` (sizing dispatch)

- [ ] **Step 1: Update `_PORTFOLIO_ENTRY_CONFIG` in `paper_trader_v4.py`**

Change HYBRID from conditional sizing to always-CARVER:

```python
"hybrid": {
    "method": "can_enter_hybrid",
    "use_df": True,
    "smart": False,      # was: "crypto"
    "carver": True,      # was: "stock"
},
```

- [ ] **Step 2: Simplify `can_enter_hybrid()` wrapper in `entry_pipeline.py`**

Remove the dual crypto/stock dispatch. Keep I/O checks, delegate to core filter:

```python
def can_enter_hybrid(self, signal, portfolio, df=None, cycle_entries=None):
    """HYBRID v2: SMART filters + CARVER sizing."""
    # I/O checks (circuit breaker, cooling, EOD) same as before
    ...
    decision = can_enter_hybrid_core(
        signal, snapshot, self.config,
        current_regime=self._current_regime,
        df=df, vix_level=self._current_vix,
        # pass same kwargs as SMART
    )
    return decision
```

- [ ] **Step 3: Route HYBRID to `calculate_carver_size()` in `src/ib_live/scanner.py`**

```python
if portfolio_name in ("CARVER", "HYBRID"):
    shares = calculate_carver_size(...)
```

Keep HYBRID in `df` and `vix_level` kwargs (needed for A3 volume + VIX penalty).

- [ ] **Step 4: Run tests**

Run: `pytest tests/ -k "hybrid or entry_pipeline or scanner" -v`

- [ ] **Step 5: Commit**

```bash
git add paper_trader_v4.py src/paper_trading/entry_pipeline.py src/ib_live/scanner.py
git commit -m "feat: route HYBRID sizing to calculate_carver_size (ATR+Kelly+Regime)"
```

---

### Task 5: Update exits + scanner pre-filter + Telegram

**Files:**
- Modify: `src/paper_trading/exit_pipeline.py` (check_hybrid_exits)
- Modify: `src/paper_trading/scanner.py` (pre-filter HYBRID block)
- Modify: `src/telegram/commands_market.py` (_get_current_rr HYBRID branch)

- [ ] **Step 1: Route HYBRID exits to SMART logic in `exit_pipeline.py`**

```python
def check_hybrid_exits(self, portfolio, symbol, position, current_price):
    """HYBRID v2: SMART partial exits for all instruments."""
    self.check_smart_exits(portfolio, symbol, position, current_price)
```

- [ ] **Step 2: Remove HYBRID pre-filter block in `src/paper_trading/scanner.py`**

Remove the block (~lines 920-939) that uses `HybridCryptoConfig`/`HybridStockConfig`/`get_hybrid_dynamic_rr`. Replace with standard `config.get_entry_thresholds("hybrid")` path (same as CON/SMART/CARVER).

- [ ] **Step 3: Fix `_get_current_rr()` in `src/telegram/commands_market.py`**

Remove the HYBRID-specific branch (~lines 342-356) that uses `cfg.hybrid_stock`/`cfg.hybrid_crypto`/`get_hybrid_dynamic_rr()`. HYBRID now uses static `min_risk_reward` (1.2) like SMART/CARVER.

- [ ] **Step 4: Run tests**

Run: `pytest tests/ -k "exit or scanner or telegram" -v`

- [ ] **Step 5: Commit**

```bash
git add src/paper_trading/exit_pipeline.py src/paper_trading/scanner.py src/telegram/commands_market.py
git commit -m "feat: HYBRID exits → SMART, remove dynamic R:R from scanner + Telegram"
```

---

### Task 6: Update tests

**Files:**
- Modify: `tests/test_core_entry_filters.py`
- Modify: `tests/test_config_loader.py`
- Modify: `tests/test_config_parity.py`

- [ ] **Step 1: Remove `get_hybrid_dynamic_rr` tests in `test_core_entry_filters.py`**

Delete all tests for `get_hybrid_dynamic_rr()` (~lines 821-873, 1170-1205). Rewrite HYBRID integration tests (~lines 1081-1102) to verify A3 volume filter behavior.

- [ ] **Step 2: Remove hybrid crypto/stock config tests in `test_config_loader.py`**

Delete `test_hybrid_crypto_override` and `test_hybrid_stock_override` (~lines 548-556). Remove `HybridCryptoConfig`/`HybridStockConfig` imports.

- [ ] **Step 3: Remove hybrid crypto/stock parity tests in `test_config_parity.py`**

Delete `test_entry_hybrid_crypto`, `test_entry_hybrid_stock` (~lines 704-712), `test_entry_backward_compat_hybrid_crypto` (~lines 738-741).

- [ ] **Step 4: Add new HYBRID A3 volume test**

```python
def test_hybrid_v2_rejects_low_volume(make_signal, make_snapshot, make_config):
    """HYBRID v2 uses SMART's A3 volume filter — rejects low volume."""
    ...
```

- [ ] **Step 5: Run full test suite**

Run: `pytest tests/ -x -v`
Expected: All tests pass.

- [ ] **Step 6: Commit**

```bash
git add tests/
git commit -m "test: update HYBRID tests for SMART+CARVER redesign"
```

---

### Task 7: Update backtests + docs

**Files:**
- Modify: `backtests/market_params.py` (remove HYBRID dual-path params)
- Modify: `docs/portfolios.md`, `docs/CHANGELOG.md`, `CLAUDE.md`, `docs/Trading_Bot_Workflow_Reference.md`

- [ ] **Step 1: Fix `backtests/market_params.py`**

Remove HYBRID-specific block (~lines 296-388) that builds params from `config.hybrid_crypto`/`config.hybrid_stock`. Replace with standard threshold lookup (same as CON/SMART/CARVER).

- [ ] **Step 2: Update docs**

- `docs/portfolios.md`: HYBRID section → "SMART entries (A3 volume) + CARVER sizing (ATR+Kelly+Regime)"
- `CLAUDE.md`: Portfolio table → update HYBRID key feature
- `docs/CHANGELOG.md`: Add v3.127.0 entry
- `docs/Trading_Bot_Workflow_Reference.md`: Update HYBRID description

- [ ] **Step 3: Run full checks**

Run: `pytest tests/ -x && mypy src/ --strict && pyright src/`

- [ ] **Step 4: Final commit + push**

```bash
git add -A
git commit -m "docs: v3.127.0 HYBRID redesign — SMART entries + CARVER sizing"
git push
```

---

### Task 8: Reset HYBRID portfolio + restart

- [ ] **Step 1: Reset HYBRID portfolio to $10K**

Old HYBRID has -$1,364 P&L with a negative-edge strategy. New strategy is fundamentally different.

- [ ] **Step 2: Restart daemons**

Run: `python daemon_watchdog.py --restart-all`

- [ ] **Step 3: Verify**

```bash
grep "HYBRID" logs/paper_trader_v4.log | tail -10
```
Expected: HYBRID entries show A3 volume checks + CARVER sizing.
