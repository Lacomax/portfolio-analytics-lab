# Centralized Symbol Registry — Design Document

**Date**: 2026-02-20
**Status**: Approved
**Goal**: Replace 7 scattered symbol metadata modules with a single JSON registry + loader, eliminating duplication of currency (3 places), exchange (3 places), and regional classification data.

---

## Problem Statement

Symbol metadata is scattered across 7 files totaling ~5,093 LOC:

| File | LOC | Importers | What it stores |
|------|-----|-----------|---------------|
| `src/core/symbol_classifier.py` | 682 | 35 | is_crypto/futures/forex/cfd, region, market_group, CORRELATED_PAIRS |
| `src/utils/currency.py` | 261 | 19 | FX rates, FALLBACK_RATES, SUFFIX_TO_CURRENCY |
| `src/core/futures_registry.py` | 1,355 | 20 | FuturesContractSpec, ForexPairSpec, CfdIndexSpec (frozen dataclasses) |
| `src/ibkr/symbol_router.py` | 274 | 8 | _EXCHANGE_MAP, _CURRENCY_MAP, parse_symbol() |
| `src/ibkr/orders.py` | 1,187 | 13 | Tick size tables (stays — exchange-level, not per-symbol) |
| `src/ib_live/contract_mapper.py` | 118 | 1 | make_historical_contract() (thin wrapper) |
| `src/market_data/hybrid_fetcher.py` | 1,216 | 6 | _to_yahoo_ticker() (internal method) |

**Concrete bugs caused by this scatter**:
- v3.45.5: CFD currency used wrong source (3 currency lookups disagree)
- v3.70.3: LSE tick table wrong for 2 years (nobody cross-validated)
- v3.69.0: Adding .CO/.ST/.KS required updating 4+ files manually
- v3.34.1: min_position_value added to one dataclass but not another (silent crash for days)

---

## Architecture

### Source of Truth: `data/symbol_registry.json`

One flat JSON file. Each key is a symbol, value is its complete metadata:

```json
{
  "AAPL": {
    "name": "Apple",
    "type": "stock",
    "region": "us",
    "market_group": "us_stock",
    "yahoo": "AAPL",
    "ib_symbol": "AAPL",
    "ib_exchange": "SMART",
    "ib_sec_type": "STK",
    "currency": "USD",
    "market_hours": "US",
    "timeframe": "5m",
    "fallback_fx_rate": 1.0
  },
  "MES-FUT": {
    "name": "Micro S&P 500",
    "type": "future",
    "region": "us",
    "market_group": "futures",
    "yahoo": "ES=F",
    "ib_symbol": "MES",
    "ib_exchange": "CME",
    "ib_sec_type": "FUT",
    "currency": "USD",
    "market_hours": "CME",
    "timeframe": "4h",
    "fallback_fx_rate": 1.0,
    "multiplier": 5.0,
    "margin": 1500.0,
    "commission": 0.62,
    "expiry_cycle": "quarterly",
    "expiry_rule": "third_friday",
    "roll_days": 5,
    "asset_subclass": "equity_index",
    "correlated_with": ["ES-FUT", "MNQ-FUT", "M2K-FUT", "IBUS500-CFD"]
  },
  "EURUSD-FX": {
    "name": "Euro/Dollar",
    "type": "forex",
    "region": "global",
    "market_group": "forex",
    "yahoo": "EURUSD=X",
    "ib_symbol": "EUR",
    "ib_exchange": "IDEALPRO",
    "ib_sec_type": "CASH",
    "currency": "USD",
    "market_hours": "Forex",
    "timeframe": "4h",
    "fallback_fx_rate": 1.0,
    "ib_base": "EUR",
    "ib_quote": "USD",
    "pip_size": 0.0001,
    "commission": 2.0
  },
  "BA.L": {
    "name": "BAE Systems",
    "type": "stock",
    "region": "european",
    "market_group": "eu_stock",
    "yahoo": "BA.L",
    "ib_symbol": "BA.",
    "ib_exchange": "SMART",
    "ib_sec_type": "STK",
    "currency": "GBP",
    "market_hours": "UK",
    "timeframe": "4h",
    "fallback_fx_rate": 0.0127,
    "exchange_suffix": ".L"
  }
}
```

### JSON Schema — Field Reference

**Common fields (ALL symbols):**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | yes | Human-readable name |
| `type` | string | yes | "stock" / "future" / "forex" / "cfd" / "crypto" |
| `region` | string | yes | "us" / "european" / "asian" / "emerging" / "global" |
| `market_group` | string | yes | Per-market indicator group key |
| `yahoo` | string | yes | Yahoo Finance ticker |
| `ib_symbol` | string | yes | IB contract symbol |
| `ib_exchange` | string | yes | IB exchange |
| `ib_sec_type` | string | yes | IB security type (STK/FUT/CASH/CRYPTO/CFD) |
| `currency` | string | yes | ISO currency code |
| `market_hours` | string | yes | Key into trading_calendar.MARKET_HOURS |
| `timeframe` | string | yes | Default candle timeframe ("5m"/"4h"/"1h") |
| `fallback_fx_rate` | float | yes | USD conversion rate for this currency |

**Stock-specific (optional):**

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `exchange_suffix` | string | null | ".L", ".DE", ".T", etc. |
| `leveraged_etf` | bool | false | True for SOXL, TQQQ, etc. |

**Derivative-specific (futures/forex/CFD, optional):**

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `multiplier` | float | null | Contract multiplier |
| `margin` | float | null | USD per contract (futures) |
| `margin_pct` | float | null | Percentage margin (CFDs) |
| `commission` | float | null | Per-side commission |
| `spread_bps` | float | null | Bid-ask spread in bps (CFDs) |
| `expiry_cycle` | string | null | "quarterly" / "monthly" |
| `expiry_rule` | string | null | "third_friday" / "last_business_day" / etc. |
| `roll_days` | int | 5 | Days before expiry to roll |
| `trading_class` | string | null | IB trading_class disambiguation |
| `asset_subclass` | string | null | "equity_index" / "commodity" / "rates" / etc. |

**Forex-specific (optional):**

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `ib_base` | string | null | Base currency for CASH contract |
| `ib_quote` | string | null | Quote currency |
| `pip_size` | float | null | Minimum price increment |

**Correlation (optional):**

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `correlated_with` | list[str] | [] | Symbols that block simultaneous entry |

---

### Loader Module: `src/core/symbol_registry.py`

```python
@dataclass(frozen=True, slots=True)
class SymbolEntry:
    """Complete metadata for any tradeable symbol."""
    symbol: str
    name: str
    type: str
    region: str
    market_group: str
    yahoo: str
    ib_symbol: str
    ib_exchange: str
    ib_sec_type: str
    currency: str
    market_hours: str
    timeframe: str
    fallback_fx_rate: float = 1.0
    exchange_suffix: str | None = None
    leveraged_etf: bool = False
    multiplier: float | None = None
    margin: float | None = None
    margin_pct: float | None = None
    commission: float | None = None
    spread_bps: float | None = None
    expiry_cycle: str | None = None
    expiry_rule: str | None = None
    roll_days: int = 5
    trading_class: str | None = None
    asset_subclass: str | None = None
    ib_base: str | None = None
    ib_quote: str | None = None
    pip_size: float | None = None
    correlated_with: tuple[str, ...] = ()
```

**Public API** (drop-in replacements — same signatures as existing modules):

```python
# Registry access
def get(symbol: str) -> SymbolEntry | None
REGISTRY: dict[str, SymbolEntry]  # All symbols

# Classification (replaces symbol_classifier.py)
def is_crypto(symbol: str) -> bool
def is_futures(symbol: str) -> bool
def is_forex(symbol: str) -> bool
def is_cfd_index(symbol: str) -> bool
def is_crypto_futures(symbol: str) -> bool
def is_european(symbol: str) -> bool
def is_asian(symbol: str) -> bool
def is_emerging(symbol: str) -> bool
def is_us_stock(symbol: str) -> bool
def is_leveraged_etf(symbol: str) -> bool
def is_international(symbol: str) -> bool
def get_region(symbol: str) -> str
def get_market_group(symbol: str) -> str
def classify_asset(symbol: str) -> AssetType
AssetType  # Enum

# Currency (replaces currency.py)
def get_fx_rate(symbol: str) -> float
def get_price_in_usd(price: float, symbol: str) -> float
def get_usd_to_native(usd_price: float, symbol: str) -> float
def get_currency_for_symbol(symbol: str) -> str

# Contract specs (replaces futures_registry.py)
def get_contract_spec(symbol: str) -> SymbolEntry | None
def get_forex_spec(symbol: str) -> SymbolEntry | None
def get_cfd_spec(symbol: str) -> SymbolEntry | None
def get_all_futures_symbols() -> list[str]
def get_all_forex_symbols() -> list[str]
def get_all_cfd_symbols() -> list[str]
# Legacy aliases for backwards compat in tests
FuturesContractSpec = SymbolEntry
ForexPairSpec = SymbolEntry
CfdIndexSpec = SymbolEntry

# IB routing (replaces symbol_router.py)
def parse_symbol(symbol: str) -> dict
def create_ib_contract(symbol: str) -> Contract

# Data routing (replaces _to_yahoo_ticker)
def to_yahoo_ticker(symbol: str) -> str

# Correlation (replaces CORRELATED_PAIRS dict)
def get_correlated_symbols(symbol: str) -> set[str]
CORRELATED_PAIRS: dict[str, set[str]]

# Bulk queries
def get_all_symbols() -> list[str]
def get_symbols_by_type(sym_type: str) -> list[str]
def get_symbols_by_region(region: str) -> list[str]
def get_symbols_by_timeframe(tf: str) -> list[str]
```

---

## Migration Plan (Big-Bang)

### Files DELETED (replaced by registry):

| File | LOC | Replacement |
|------|-----|------------|
| `src/core/symbol_classifier.py` | 682 | `symbol_registry.is_*()`, `get_region()`, etc. |
| `src/utils/currency.py` | 261 | `symbol_registry.get_fx_rate()`, etc. |
| `src/core/futures_registry.py` | 1,355 | `symbol_registry.get_contract_spec()`, etc. |
| `src/ib_live/contract_mapper.py` | 118 | Inlined into hybrid_fetcher |
| `data/symbol_names.json` | 483 | Names are in registry JSON |

**Total deleted**: ~2,899 LOC

### Files GUTTED (logic extracted):

| File | Before | After | What remains |
|------|--------|-------|-------------|
| `src/ibkr/symbol_router.py` | 274 | ~80 | `create_ib_contract()` wrapper using registry data |
| `src/market_data/hybrid_fetcher.py` | 1,216 | ~1,150 | `_to_yahoo_ticker()` replaced by `registry.to_yahoo_ticker()` |

### Files CREATED:

| File | Est. LOC | Purpose |
|------|----------|---------|
| `src/core/symbol_registry.py` | ~500 | Loader + all public functions |
| `data/symbol_registry.json` | ~2,500 | Complete metadata for 456 symbols |

### Files UNCHANGED:

| File | Reason |
|------|--------|
| `src/ibkr/orders.py` | Tick sizes are exchange-level (banded tables stay) |
| `src/calendar/trading_calendar.py` | Market hours are per-market, not per-symbol |
| `src/core/futures_roll.py` | Uses contract spec — just changes import source |

### Import Migration (35+ files):

All files that import from the deleted modules need their imports updated:

```python
# OLD
from src.core.symbol_classifier import is_crypto, is_futures, get_region
from src.utils.currency import get_price_in_usd, get_fx_rate
from src.core.futures_registry import get_contract_spec, FUTURES_REGISTRY

# NEW
from src.core.symbol_registry import is_crypto, is_futures, get_region
from src.core.symbol_registry import get_price_in_usd, get_fx_rate
from src.core.symbol_registry import get_contract_spec, REGISTRY
```

### Validation Strategy

1. **Startup validation** in `_load_registry()`: Check required fields, validate types, build CORRELATED_PAIRS from `correlated_with` lists, verify symmetry.
2. **Test parity**: Existing 3,283 tests must all pass with new imports. The registry must produce identical results for every `is_*()`, `get_fx_rate()`, `get_contract_spec()` call.
3. **Cross-validation script**: A one-time script that loads both old and new modules, iterates all 456 symbols, and asserts every field matches.

---

## JSON Size Estimate

- 456 symbols x ~10 fields average x ~40 chars per field = ~180,000 chars (~180 KB)
- With indentation: ~2,500 lines
- Tracked in git (already unignored in .gitignore)

---

## What This Enables (Future)

1. **Add a symbol = edit one JSON entry** — no more syncing 4+ files
2. **Symbol validation CLI** — `python cli/symbols.py validate` checks all fields
3. **Auto-population script** — fetch names/currency/exchange from Yahoo API
4. **Dashboard symbol browser** — rich metadata for every symbol
5. **Config.yaml simplification** — position limits can reference registry types instead of hardcoded lists
