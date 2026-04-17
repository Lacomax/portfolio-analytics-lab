# Centralized Symbol Registry — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace 7 scattered symbol metadata modules with a single JSON registry + loader, eliminating all duplication.

**Architecture:** Flat JSON file (`data/symbol_registry.json`) as source of truth, loaded once at startup into frozen `SymbolEntry` dataclasses by `src/core/symbol_registry.py`. All 46 importing files get their imports redirected. Old modules deleted.

**Tech Stack:** Python dataclasses (frozen), JSON, no new dependencies.

**Design Doc:** `docs/plans/archive/2026-02-20-symbol-registry-design.md`

---

## Task 1: Generate `data/symbol_registry.json`

**Files:**
- Create: `data/symbol_registry.json`
- Create: `scripts/generate_symbol_registry.py` (one-time script, delete after)
- Read: `data/validated_watchlist.json`, `data/symbol_names.json`
- Read: `src/core/symbol_classifier.py`, `src/utils/currency.py`, `src/core/futures_registry.py`
- Read: `src/ibkr/symbol_router.py`, `src/ib_live/contract_mapper.py`

**Step 1: Write the generation script**

Create `scripts/generate_symbol_registry.py` that:
1. Loads `data/validated_watchlist.json` to get all 452 symbols
2. Loads `data/symbol_names.json` for human-readable names
3. For each symbol, assembles the complete metadata from existing sources:
   - **Type detection**: `is_crypto()`, `is_futures()`, `is_forex()`, `is_cfd_index()`, or stock
   - **Region**: `get_region()` from symbol_classifier
   - **Market group**: `get_market_group()` from symbol_classifier
   - **Yahoo ticker**: From futures_registry (futures/forex/CFDs) or symbol itself (stocks)
   - **IB routing**: `parse_symbol()` from symbol_router → `ib_symbol`, `ib_exchange`, `ib_sec_type`, `currency`
   - **Timeframe**: From watchlist key (e.g., `validated_4h` → `"4h"`, `validated` → `"5m"`)
   - **FX rate**: `get_fx_rate()` from currency.py → `fallback_fx_rate`
   - **Derivative fields**: From FUTURES_REGISTRY, FOREX_REGISTRY, CFD_REGISTRY
   - **Correlation**: From CORRELATED_PAIRS in symbol_classifier
   - **Leveraged ETF**: From DEFAULT_LEVERAGED_ETFS
4. Writes `data/symbol_registry.json` sorted alphabetically by key
5. Prints summary: count by type, any symbols with missing fields

**Step 2: Run the script**

Run: `python scripts/generate_symbol_registry.py`
Expected: `data/symbol_registry.json` with 452+ entries, ~2,500 lines

**Step 3: Validate the JSON manually**

Spot-check ~10 entries:
- `AAPL` → type: stock, region: us, currency: USD, ib_exchange: SMART
- `MES-FUT` → type: future, multiplier: 5.0, margin: 1800.0, correlated_with: [...]
- `EURUSD-FX` → type: forex, ib_base: EUR, ib_quote: USD, pip_size: 0.0001
- `IBUS500-CFD` → type: cfd, margin_pct: 5.0, spread_bps: 0.5
- `BA.L` → type: stock, region: european, currency: GBP, ib_symbol: BA.
- `BTC-USD` → type: crypto, currency: USD
- `9984.T` → type: stock, region: asian, currency: JPY, fallback_fx_rate: 0.0067
- `SOXL` → type: stock, leveraged_etf: true
- `MET-FUT` → type: future, asset_subclass: crypto
- `GGAL.BA` → type: stock, region: emerging, currency: ARS

**Step 4: Commit**

```bash
git add data/symbol_registry.json scripts/generate_symbol_registry.py
git commit -m "feat: generate symbol_registry.json from existing sources (452 symbols)"
```

---

## Task 2: Create `src/core/symbol_registry.py` — Core loader + classification

**Files:**
- Create: `src/core/symbol_registry.py`
- Create: `tests/test_symbol_registry.py`

**Step 1: Write the parity test for classification functions**

```python
# tests/test_symbol_registry.py
"""Parity tests: symbol_registry must match symbol_classifier for all 452 symbols."""
import pytest
from src.core.symbol_registry import (
    SymbolEntry, REGISTRY, get, is_crypto, is_futures, is_forex,
    is_cfd_index, is_crypto_futures, is_european, is_asian, is_emerging,
    is_us_stock, is_leveraged_etf, is_international, get_region,
    get_market_group, classify_asset, AssetType,
    get_all_symbols, get_symbols_by_type, get_symbols_by_region,
    CORRELATED_PAIRS, get_correlated_symbols, validate_correlated_pairs,
)
from src.core import symbol_classifier as old


class TestRegistryParity:
    """Every is_*() / get_*() must match the old module for all symbols."""

    @pytest.fixture
    def all_symbols(self):
        return list(REGISTRY.keys())

    def test_registry_loaded(self, all_symbols):
        assert len(all_symbols) >= 452

    def test_is_crypto_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_crypto(sym) == old.is_crypto(sym), f"is_crypto mismatch: {sym}"

    def test_is_futures_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_futures(sym) == old.is_futures(sym), f"is_futures mismatch: {sym}"

    def test_is_forex_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_forex(sym) == old.is_forex(sym), f"is_forex mismatch: {sym}"

    def test_is_cfd_index_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_cfd_index(sym) == old.is_cfd_index(sym), f"is_cfd_index mismatch: {sym}"

    def test_is_european_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_european(sym) == old.is_european(sym), f"is_european mismatch: {sym}"

    def test_is_asian_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_asian(sym) == old.is_asian(sym), f"is_asian mismatch: {sym}"

    def test_is_emerging_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_emerging(sym) == old.is_emerging(sym), f"is_emerging mismatch: {sym}"

    def test_is_us_stock_parity(self, all_symbols):
        for sym in all_symbols:
            assert is_us_stock(sym) == old.is_us_stock(sym), f"is_us_stock mismatch: {sym}"

    def test_get_region_parity(self, all_symbols):
        for sym in all_symbols:
            assert get_region(sym) == old.get_region(sym), f"get_region mismatch: {sym}"

    def test_get_market_group_parity(self, all_symbols):
        for sym in all_symbols:
            assert get_market_group(sym) == old.get_market_group(sym), f"get_market_group mismatch: {sym}"

    def test_classify_asset_parity(self, all_symbols):
        for sym in all_symbols:
            assert classify_asset(sym) == old.classify_asset(sym), f"classify_asset mismatch: {sym}"

    def test_correlated_pairs_symmetric(self):
        issues = validate_correlated_pairs()
        assert issues == [], f"Asymmetric pairs: {issues}"

    def test_correlated_pairs_parity(self):
        for sym, partners in old.CORRELATED_PAIRS.items():
            assert sym in CORRELATED_PAIRS, f"Missing {sym} from CORRELATED_PAIRS"
            assert CORRELATED_PAIRS[sym] == partners, f"CORRELATED_PAIRS mismatch for {sym}"

    def test_unknown_symbol_fallback(self):
        """Unknown symbols should use suffix-based heuristic fallback."""
        assert is_futures("UNKNOWN-FUT") is True
        assert is_forex("UNKNOWN-FX") is True
        assert is_cfd_index("UNKNOWN-CFD") is True
        assert is_crypto("UNKNOWN-USD") is True
        assert get_region("UNKNOWN") == "us"
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_symbol_registry.py -x -q`
Expected: ImportError (module doesn't exist yet)

**Step 3: Write the registry module — classification section**

Create `src/core/symbol_registry.py` with:
- `SymbolEntry` frozen dataclass (all fields from design doc)
- `_load_registry()` that reads `data/symbol_registry.json` and builds `REGISTRY`
- Module-level `REGISTRY: dict[str, SymbolEntry]` loaded at import time
- `get(symbol) -> SymbolEntry | None`
- All `is_*()` functions: registry lookup first, suffix-based fallback for unknown symbols
- `get_region()`, `get_market_group()`, `classify_asset()`, `AssetType` enum
- `CORRELATED_PAIRS` dict built from `correlated_with` fields
- `validate_correlated_pairs()` symmetry check
- `get_correlated_symbols()` lookup
- Bulk queries: `get_all_symbols()`, `get_symbols_by_type()`, `get_symbols_by_region()`, `get_symbols_by_timeframe()`

Key implementation notes:
- `is_*()` must work for symbols NOT in registry (suffix fallback: `-FUT`, `-FX`, `-CFD`, `-USD`)
- `get_market_group()` accepts optional `leveraged_set` param for backwards compat
- `CORRELATED_PAIRS` must be `dict[str, set[str]]` (set-valued for clusters)
- Module stays PURE (no logging, no config loading — just reads JSON file)
- Use `PROJECT_ROOT` from `src.config.loader` for JSON path (or compute from `__file__`)

**Step 4: Run parity tests**

Run: `python -m pytest tests/test_symbol_registry.py -x -q`
Expected: ALL PASS

**Step 5: Commit**

```bash
git add src/core/symbol_registry.py tests/test_symbol_registry.py
git commit -m "feat: symbol_registry.py with classification functions + parity tests"
```

---

## Task 3: Add currency functions to registry module

**Files:**
- Modify: `src/core/symbol_registry.py`
- Modify: `tests/test_symbol_registry.py`

**Step 1: Add currency parity tests**

Add to `tests/test_symbol_registry.py`:
```python
from src.core.symbol_registry import (
    get_fx_rate, get_price_in_usd, get_usd_to_native, get_currency_for_symbol,
)
from src.utils import currency as old_currency


class TestCurrencyParity:
    """Currency functions must match old currency.py."""

    SAMPLE_SYMBOLS = [
        "AAPL", "BA.L", "9984.T", "TEF.MC", "IBUS500-CFD", "IBJP225-CFD",
        "BTC-USD", "MES-FUT", "EURUSD-FX", "GGAL.BA", "005930.KS",
    ]

    def test_get_fx_rate_parity(self):
        for sym in self.SAMPLE_SYMBOLS:
            new = get_fx_rate(sym)
            old = old_currency.get_fx_rate(sym)
            assert abs(new - old) < 0.001, f"get_fx_rate mismatch: {sym} new={new} old={old}"

    def test_get_price_in_usd_parity(self):
        for sym in self.SAMPLE_SYMBOLS:
            new = get_price_in_usd(100.0, sym)
            old = old_currency.get_price_in_usd(100.0, sym)
            assert abs(new - old) < 0.01, f"get_price_in_usd mismatch: {sym}"

    def test_get_usd_to_native_parity(self):
        for sym in self.SAMPLE_SYMBOLS:
            new = get_usd_to_native(100.0, sym)
            old = old_currency.get_usd_to_native(100.0, sym)
            assert abs(new - old) < 0.01, f"get_usd_to_native mismatch: {sym}"

    def test_get_currency_for_symbol_parity(self):
        for sym in self.SAMPLE_SYMBOLS:
            new = get_currency_for_symbol(sym)
            old = old_currency.get_currency_for_symbol(sym)
            assert new == old, f"get_currency_for_symbol mismatch: {sym} new={new} old={old}"
```

**Step 2: Implement currency functions**

Add to `src/core/symbol_registry.py`:
- `get_fx_rate(symbol)` → looks up `fallback_fx_rate` from registry entry
- `get_price_in_usd(price, symbol)` → `price * get_fx_rate(symbol)`
- `get_usd_to_native(usd_price, symbol)` → `usd_price / get_fx_rate(symbol)`
- `get_currency_for_symbol(symbol)` → `entry.currency` from registry
- For unknown symbols: suffix-based fallback using `_SUFFIX_FX_RATES` dict (copied from old module)

Important: The old `currency.py` has special logic:
- `.L` stocks = GBP pence (rate 0.0127, not 1.27)
- CFD indices look up currency from futures_registry → now directly from `fallback_fx_rate` in JSON
- `get_usd_to_native()` returns unchanged for rate=1.0 or rate<=0

**Step 3: Run parity tests**

Run: `python -m pytest tests/test_symbol_registry.py -x -q`
Expected: ALL PASS

**Step 4: Commit**

```bash
git add src/core/symbol_registry.py tests/test_symbol_registry.py
git commit -m "feat: add currency functions to symbol_registry"
```

---

## Task 4: Add contract spec + IB routing + Yahoo ticker functions

**Files:**
- Modify: `src/core/symbol_registry.py`
- Modify: `tests/test_symbol_registry.py`

**Step 1: Add parity tests for contract specs**

```python
from src.core.symbol_registry import (
    get_contract_spec, get_forex_spec, get_cfd_spec,
    get_all_futures_symbols, get_all_forex_symbols, get_all_cfd_symbols,
    to_yahoo_ticker, parse_symbol,
    FuturesContractSpec, ForexPairSpec, CfdIndexSpec,
)
from src.core import futures_registry as old_reg


class TestContractSpecParity:

    def test_futures_count(self):
        new = get_all_futures_symbols()
        old = old_reg.get_all_futures_symbols()
        assert set(new) == old

    def test_forex_count(self):
        new = get_all_forex_symbols()
        old = old_reg.get_all_forex_symbols()
        assert set(new) == old

    def test_cfd_count(self):
        new = get_all_cfd_symbols()
        old = old_reg.get_all_cfd_symbols()
        assert set(new) == old

    def test_futures_spec_fields(self):
        for sym in old_reg.FUTURES_REGISTRY:
            old_spec = old_reg.get_contract_spec(sym)
            new_spec = get_contract_spec(sym)
            assert new_spec is not None, f"Missing futures spec: {sym}"
            assert new_spec.multiplier == old_spec.multiplier
            assert new_spec.margin == old_spec.margin_per_contract
            assert new_spec.commission == old_spec.commission_per_side
            assert new_spec.ib_symbol == old_spec.ib_symbol
            assert new_spec.ib_exchange == old_spec.ib_exchange

    def test_forex_spec_fields(self):
        for sym in old_reg.FOREX_REGISTRY:
            old_spec = old_reg.get_forex_spec(sym)
            new_spec = get_forex_spec(sym)
            assert new_spec is not None, f"Missing forex spec: {sym}"
            assert new_spec.ib_base == old_spec.ib_base
            assert new_spec.ib_quote == old_spec.ib_quote
            assert new_spec.pip_size == old_spec.pip_size

    def test_cfd_spec_fields(self):
        for sym in old_reg.CFD_REGISTRY:
            old_spec = old_reg.get_cfd_spec(sym)
            new_spec = get_cfd_spec(sym)
            assert new_spec is not None, f"Missing CFD spec: {sym}"
            assert new_spec.margin_pct == old_spec.margin_pct
            assert new_spec.spread_bps == old_spec.spread_bps

    def test_legacy_type_aliases(self):
        """FuturesContractSpec / ForexPairSpec / CfdIndexSpec = SymbolEntry."""
        assert FuturesContractSpec is SymbolEntry
        assert ForexPairSpec is SymbolEntry
        assert CfdIndexSpec is SymbolEntry


class TestYahooTickerParity:

    SAMPLES = {
        "AAPL": "AAPL",
        "MES-FUT": "ES=F",
        "EURUSD-FX": "EURUSD=X",
        "IBUS500-CFD": "^GSPC",
        "BTC-USD": "BTC-USD",
        "BA.L": "BA.L",
    }

    def test_to_yahoo_ticker(self):
        for sym, expected in self.SAMPLES.items():
            assert to_yahoo_ticker(sym) == expected, f"Yahoo mismatch: {sym}"
```

**Step 2: Implement contract spec + Yahoo ticker functions**

Add to `src/core/symbol_registry.py`:
- `get_contract_spec(symbol)` → returns entry if `type == "future"`, else None
- `get_forex_spec(symbol)` → returns entry if `type == "forex"`, else None
- `get_cfd_spec(symbol)` → returns entry if `type == "cfd"`, else None
- `get_all_futures_symbols()` → list of keys where `type == "future"`
- `get_all_forex_symbols()` → list of keys where `type == "forex"`
- `get_all_cfd_symbols()` → list of keys where `type == "cfd"`
- `to_yahoo_ticker(symbol)` → `entry.yahoo` or symbol itself as fallback
- `parse_symbol(symbol)` → dict with ib_symbol, sec_type, exchange, currency (mirrors symbol_router)
- Legacy aliases: `FuturesContractSpec = SymbolEntry`, `ForexPairSpec = SymbolEntry`, `CfdIndexSpec = SymbolEntry`

Note on `get_contract_spec()` field mapping:
- Old `FuturesContractSpec.margin_per_contract` → New `SymbolEntry.margin`
- Old `FuturesContractSpec.commission_per_side` → New `SymbolEntry.commission`
- Old `FuturesContractSpec.yahoo_ticker` → New `SymbolEntry.yahoo`
- Old `FuturesContractSpec.cycle` → New `SymbolEntry.expiry_cycle`
- Callers use `spec.margin_per_contract` → need property alias OR update callers

**Decision: Update callers** (big-bang approach). The JSON uses `margin` and `commission` (shorter). All callers of `.margin_per_contract` get changed to `.margin`, all `.commission_per_side` to `.commission`, all `.yahoo_ticker` to `.yahoo`, all `.cycle` to `.expiry_cycle`.

**Step 3: Run parity tests**

Run: `python -m pytest tests/test_symbol_registry.py -x -q`
Expected: ALL PASS

**Step 4: Commit**

```bash
git add src/core/symbol_registry.py tests/test_symbol_registry.py
git commit -m "feat: add contract specs, Yahoo ticker, IB routing to symbol_registry"
```

---

## Task 5: Migrate imports — src/core/ (5 files)

**Files to modify:**
- `src/core/__init__.py` — Change `from src.core.symbol_classifier` and `from src.utils.currency` to `from src.core.symbol_registry`
- `src/core/commission.py` — Change `from src.core.futures_registry` and `from src.core.symbol_classifier` to `from src.core.symbol_registry`
- `src/core/entry_filters.py` — Change `from src.core.symbol_classifier` to `from src.core.symbol_registry`
- `src/core/exit_engine.py` — Change `from src.core.symbol_classifier` to `from src.core.symbol_registry`
- `src/core/trading_config.py` — Change deferred `from src.core.symbol_classifier` imports to `from src.core.symbol_registry`

**Field name changes in commission.py:**
- `spec.margin_per_contract` → `spec.margin`
- `spec.commission_per_side` → `spec.commission`
- `spec.commission_bps` → check if ForexPairSpec field was mapped to SymbolEntry

**After each file**: Run `python -m pytest tests/test_core_commission.py tests/test_core_entry_filters.py tests/test_core_exit_engine.py tests/test_core_trading_config.py -x -q` to verify.

**Commit:**
```bash
git commit -m "refactor: migrate src/core/ imports to symbol_registry"
```

---

## Task 6: Migrate imports — src/paper_trading/ (4 files)

**Files:**
- `src/paper_trading/scanner.py` — symbol_classifier + currency → symbol_registry
- `src/paper_trading/entry_pipeline.py` — futures_registry + symbol_classifier + currency → symbol_registry
- `src/paper_trading/exit_pipeline.py` — symbol_classifier + futures_registry + currency → symbol_registry
- `src/paper_trading/portfolio.py` — symbol_classifier → symbol_registry

**Field name changes in entry_pipeline.py:**
- `spec.margin_per_contract` → `spec.margin`
- `spec.commission_per_side` → `spec.commission`
- `spec.yahoo_ticker` → `spec.yahoo`

**After each file**: Run `python -m pytest tests/test_scanner.py tests/test_entry_pipeline.py tests/test_exit_pipeline.py -x -q`

**Commit:**
```bash
git commit -m "refactor: migrate src/paper_trading/ imports to symbol_registry"
```

---

## Task 7: Migrate imports — src/ib_live/ (9 files)

**Files:**
- `src/ib_live/scanner.py` — symbol_classifier + currency + futures_registry → symbol_registry
- `src/ib_live/entry_executor.py` — futures_registry + symbol_classifier + currency → symbol_registry
- `src/ib_live/exit_executor.py` — symbol_classifier + futures_registry + currency → symbol_registry
- `src/ib_live/state_manager.py` — symbol_classifier + currency → symbol_registry
- `src/ib_live/reconciliation.py` — symbol_classifier + currency + futures_registry → symbol_registry
- `src/ib_live/helpers.py` — currency + symbol_classifier → symbol_registry
- `src/ib_live/connection_manager.py` — currency → symbol_registry
- `src/ib_live/ib_data_fetcher.py` — contract_mapper → inline (or new import)
- `src/ib_live/contract_mapper.py` — DELETE (replace with registry-based inline in ib_data_fetcher)

**Special: contract_mapper.py deletion**

`ib_data_fetcher.py` imports `make_historical_contract()` and `what_to_show()` from contract_mapper.
These functions need `ib_async` which is an optional dependency.

Options:
1. Move `make_historical_contract()` into `ib_data_fetcher.py` (inline, it's the only importer)
2. Keep contract_mapper but rewrite to use registry

**Decision: Option 1 (inline)**. Only ib_data_fetcher uses it, and the function is only 90 lines. Move it there and delete contract_mapper.py.

**After all**: Run `python -m pytest tests/test_ib_entry_executor.py tests/test_ib_exit_executor.py tests/test_ib_live_helpers.py -x -q`

**Commit:**
```bash
git commit -m "refactor: migrate src/ib_live/ imports to symbol_registry, delete contract_mapper"
```

---

## Task 8: Migrate imports — remaining src/ (7 files)

**Files:**
- `src/market_data/hybrid_fetcher.py` — symbol_classifier + futures_registry → symbol_registry
- `src/signals/unified_scorer.py` — symbol_classifier (is_forex) → symbol_registry
- `src/utils/symbol_utils.py` — symbol_classifier → symbol_registry
- `src/utils/timeframe.py` — symbol_classifier → symbol_registry
- `src/utils/price_fetcher.py` — futures_registry → symbol_registry
- `src/calendar/trading_calendar.py` — futures_registry → symbol_registry
- `src/config/validation.py` — symbol_classifier → symbol_registry

**hybrid_fetcher.py changes:**
- `_to_yahoo_ticker()` method → call `from src.core.symbol_registry import to_yahoo_ticker`
- Remove internal `_to_yahoo_ticker()` method or delegate to registry

**Commit:**
```bash
git commit -m "refactor: migrate remaining src/ imports to symbol_registry"
```

---

## Task 9: Migrate imports — src/ibkr/symbol_router.py

**File:** `src/ibkr/symbol_router.py`

**Current state:** 275 LOC, imports from `futures_registry` for FUT/FX/CFD routing.

**After migration:** ~80 LOC. The `parse_symbol()` function will use `from src.core.symbol_registry import get as get_entry` to look up IB routing parameters. The existing `create_ib_contract()` stays (it needs `IBKRConnector`).

**Key changes:**
- Remove `_EXCHANGE_MAP`, `_CURRENCY_MAP` dicts (data now in registry)
- `parse_symbol()` → look up registry entry, fall back to suffix-based logic for unknown symbols
- Keep `_LSE_PERIOD_SYMBOLS`, `_PAXOS_CRYPTOS`, `_ZEROHASH_CRYPTOS` (IB-specific routing rules)
- Keep `create_ib_contract()` (needs `ib_async` import)

**Commit:**
```bash
git commit -m "refactor: simplify symbol_router.py using symbol_registry"
```

---

## Task 10: Migrate imports — backtests/ (8 files)

**Files:**
- `backtests/backtest_production_v2.py` — futures_registry + symbol_classifier + currency
- `backtests/cpcv_entry_precompute.py` — symbol_classifier
- `backtests/cpcv_multi_portfolio.py` — futures_registry + symbol_classifier
- `backtests/cpcv_parameter_optimizer.py` — symbol_classifier + currency + futures_registry
- `backtests/indicator_optimizer.py` — symbol_classifier (is_forex)
- `backtests/indicator_optimizer_config.py` — symbol_classifier (get_market_group)
- `backtests/market_params.py` — symbol_classifier
- `backtests/unified_engine.py` — futures_registry + symbol_classifier

All are straightforward import path changes. Field name changes for `spec.margin_per_contract` → `spec.margin` etc.

**Commit:**
```bash
git commit -m "refactor: migrate backtests/ imports to symbol_registry"
```

---

## Task 11: Migrate imports — tests/ (8 files)

**Files:**
- `tests/test_cfd.py` — futures_registry + symbol_classifier
- `tests/test_core_symbol_classifier.py` — symbol_classifier (keep as-is until old module deleted, then rename to test_symbol_registry)
- `tests/test_crypto_futures.py` — symbol_classifier
- `tests/test_currency.py` — currency
- `tests/test_currency_consistency.py` — currency
- `tests/test_futures_forex.py` — futures_registry + symbol_classifier
- `tests/test_scanner_per_market.py` — symbol_classifier
- `tests/test_symbol_classifier_market_group.py` — symbol_classifier

**Decision:** Rename test files AFTER old modules are deleted (Task 14). For now, just change import paths.

**Commit:**
```bash
git commit -m "refactor: migrate tests/ imports to symbol_registry"
```

---

## Task 12: Migrate imports — root files + scripts (4 files)

**Files:**
- `ib_live_v4.py` — currency (deferred import)
- `telegram_daemon.py` — currency (deferred import)
- `scripts/serve_dashboard.py` — futures_registry + currency
- `docs/configuration.md` — Update code examples (3 references)

**Commit:**
```bash
git commit -m "refactor: migrate root files and scripts imports to symbol_registry"
```

---

## Task 13: Delete old modules + update .gitignore

**Files to DELETE:**
- `src/core/symbol_classifier.py` (682 LOC)
- `src/utils/currency.py` (261 LOC)
- `src/core/futures_registry.py` (1,355 LOC)
- `src/ib_live/contract_mapper.py` (118 LOC) — already deleted in Task 7
- `data/symbol_names.json` (483 LOC) — data now in symbol_registry.json
- `scripts/generate_symbol_registry.py` — one-time script, no longer needed

**Update .gitignore:**
Add `!data/symbol_registry.json` to the data negation list.

**Rename test files:**
- `tests/test_core_symbol_classifier.py` → merge into `tests/test_symbol_registry.py`
- `tests/test_currency.py` → merge relevant tests into `tests/test_symbol_registry.py`

**Step 1: Delete files**

```bash
git rm src/core/symbol_classifier.py
git rm src/utils/currency.py
git rm src/core/futures_registry.py
git rm src/ib_live/contract_mapper.py
git rm data/symbol_names.json
git rm scripts/generate_symbol_registry.py
```

**Step 2: Update .gitignore**

Add `!data/symbol_registry.json` after `!data/validated_watchlist.json`

**Step 3: Run full test suite**

Run: `python -m pytest tests/ -x -q`
Expected: ALL 3,270+ tests pass with 0 failures.

If any test imports from deleted modules, fix the import.

**Step 4: Commit**

```bash
git commit -m "refactor: delete 5 old modules replaced by symbol_registry (-2,899 LOC)"
```

---

## Task 14: Update documentation + version bump

**Files:**
- `docs/CHANGELOG.md` — Add v3.71.0 entry
- `CLAUDE.md` — Update key files table, add symbol_registry
- `docs/configuration.md` — Update import examples
- `pyproject.toml` — Version bump to 3.71.0

**Changelog entry:**
```markdown
### v3.71.0 — Centralized Symbol Registry (2026-02-20)
- **New**: `data/symbol_registry.json` — Single source of truth for all 452 symbol metadata
- **New**: `src/core/symbol_registry.py` — Unified loader replacing 5 scattered modules
- **Deleted**: `src/core/symbol_classifier.py` (682 LOC), `src/utils/currency.py` (261 LOC),
  `src/core/futures_registry.py` (1,355 LOC), `src/ib_live/contract_mapper.py` (118 LOC),
  `data/symbol_names.json` (483 LOC) — Total: -2,899 LOC
- **Simplified**: `src/ibkr/symbol_router.py` (274 → ~80 LOC)
- **Migrated**: 46 files updated to import from `src.core.symbol_registry`
- Adding a new symbol = edit one JSON entry (was: update 4+ files)
```

**Commit:**
```bash
git commit -m "docs: update documentation for v3.71.0 symbol registry"
```

---

## Execution Strategy

**Tasks 1-4** are sequential (each depends on previous).

**Tasks 5-12** (migration waves) can run in parallel via subagents — they touch different files:
- Agent A: Task 5 (src/core/) + Task 8 (remaining src/)
- Agent B: Task 6 (paper_trading/) + Task 9 (symbol_router)
- Agent C: Task 7 (ib_live/)
- Agent D: Task 10 (backtests/) + Task 11 (tests/) + Task 12 (root)

**Tasks 13-14** are sequential (delete → verify → docs).

**Total estimated effort:** ~500 LOC new (registry module) + ~2,500 lines JSON + 46 file import changes - 2,899 LOC deleted = net reduction of ~400 LOC.
