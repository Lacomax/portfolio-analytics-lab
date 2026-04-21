"""
Centralized Symbol Registry — Single Source of Truth.

Loads symbol metadata from data/symbol_registry.json at import time.
Provides drop-in replacements for all functions previously scattered across:
  - src/core/symbol_classifier.py (is_*, get_region, classify_asset)
  - src/utils/currency.py (get_fx_rate, get_price_in_usd, get_usd_to_native)
  - src/core/futures_registry.py (get_contract_spec, FUTURES_REGISTRY, etc.)
  - src/ib_live/contract_mapper.py (to_yahoo_ticker)

Pure module: NO logging, NO config loading, NO network I/O.
Only reads the JSON file once at import time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Set as AbstractSet

# =============================================================================
# PROJECT ROOT (same pattern as src/config/loader.py)
# =============================================================================
_PROJECT_ROOT = Path(__file__).parent.parent.parent


# =============================================================================
# SYMBOL ENTRY DATACLASS
# =============================================================================


@dataclass(frozen=True, slots=True)
class SymbolEntry:
    """Complete metadata for any tradeable symbol."""

    symbol: str
    name: str
    type: str  # "stock" / "future" / "forex" / "cfd" / "crypto"
    region: str  # "us" / "european" / "asian" / "emerging" / "global"
    market_group: str
    yahoo_ticker: str  # Yahoo Finance ticker (kept as yahoo_ticker for backwards compat)
    ib_symbol: str
    ib_exchange: str
    ib_sec_type: str  # "STK" / "FUT" / "CASH" / "CRYPTO" / "CFD"
    currency: str  # ISO currency code (IB trading currency)
    market_hours: str  # Key into trading_calendar.MARKET_HOURS
    timeframe: str  # "5m" / "4h" / "1h"
    fallback_fx_rate: float = 1.0
    # Stock-specific
    exchange_suffix: str | None = None
    leveraged_etf: bool = False
    lot_size: int = 1  # Min share multiple (TSE Japan=100, most exchanges=1)
    # Derivative-specific (futures / forex / CFD)
    multiplier: float | None = None
    margin_per_contract: float | None = None  # USD per contract (futures)
    margin_pct: float | None = None  # Percentage margin (CFDs)
    commission_per_side: float | None = None
    spread_bps: float | None = None  # Bid-ask spread in bps (CFDs)
    cycle: str | None = None  # "quarterly" / "monthly" / etc.
    expiry_rule: str | None = None
    roll_days: int = 5
    trading_class: str | None = None
    asset_subclass: str | None = None
    # Forex-specific
    ib_base: str | None = None
    ib_quote: str | None = None
    pip_size: float | None = None
    min_lot: int | None = None
    commission_bps: float | None = None
    commission_min: float | None = None
    # Correlation
    correlated_with: tuple[str, ...] = ()


# Legacy type aliases (backwards compat for callers that reference the old names)
FuturesContractSpec = SymbolEntry
ForexPairSpec = SymbolEntry
CfdIndexSpec = SymbolEntry


# =============================================================================
# ASSET TYPE ENUM
# =============================================================================


class AssetType(str, Enum):  # noqa: UP042
    """Structured asset type classification."""

    CRYPTO_FUTURES = "crypto_futures"
    FUTURES = "futures"
    FOREX = "forex"
    CFD_INDEX = "cfd_index"
    CRYPTO = "crypto"
    LEVERAGED_ETF = "leveraged_etf"
    EUROPEAN = "european"
    ASIAN = "asian"
    EMERGING = "emerging"
    US_STOCK = "us_stock"


# =============================================================================
# REGISTRY LOADING
# =============================================================================

_REGISTRY_PATH = _PROJECT_ROOT / "data" / "symbol_registry.json"


def _load_registry() -> dict[str, SymbolEntry]:
    """Load symbol_registry.json and build SymbolEntry instances."""
    if not _REGISTRY_PATH.exists():
        raise FileNotFoundError(
            f"Symbol registry not found: {_REGISTRY_PATH}. "
            f"Run: python scripts/generate_symbol_registry.py"
        )
    try:
        with _REGISTRY_PATH.open(encoding="utf-8") as f:
            raw: dict[str, dict[str, Any]] = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Malformed symbol_registry.json: {e}. "
            f"Regenerate with: python scripts/generate_symbol_registry.py"
        ) from e

    registry: dict[str, SymbolEntry] = {}
    for sym, data in raw.items():
        corr = data.get("correlated_with", [])
        registry[sym] = SymbolEntry(
            symbol=sym,
            name=data.get("name", sym),
            type=data["type"],
            region=data["region"],
            market_group=data["market_group"],
            yahoo_ticker=data["yahoo"],  # JSON "yahoo" → field "yahoo_ticker"
            ib_symbol=data["ib_symbol"],
            ib_exchange=data["ib_exchange"],
            ib_sec_type=data["ib_sec_type"],
            currency=data["currency"],
            market_hours=data["market_hours"],
            timeframe=data["timeframe"],
            fallback_fx_rate=data.get("fallback_fx_rate", 1.0),
            exchange_suffix=data.get("exchange_suffix"),
            leveraged_etf=data.get("leveraged_etf", False),
            lot_size=data.get("lot_size", 1),
            multiplier=data.get("multiplier"),
            margin_per_contract=data.get("margin"),  # JSON "margin" → field "margin_per_contract"
            margin_pct=data.get("margin_pct"),
            commission_per_side=data.get(
                "commission"
            ),  # JSON "commission" → field "commission_per_side"
            spread_bps=data.get("spread_bps"),
            cycle=data.get("expiry_cycle"),  # JSON "expiry_cycle" → field "cycle"
            expiry_rule=data.get("expiry_rule"),
            roll_days=data.get("roll_days", 5),
            trading_class=data.get("trading_class"),
            asset_subclass=data.get("asset_subclass"),
            ib_base=data.get("ib_base"),
            ib_quote=data.get("ib_quote"),
            pip_size=data.get("pip_size"),
            min_lot=data.get("min_lot"),
            commission_bps=data.get("commission_bps"),
            commission_min=data.get("commission_min"),
            correlated_with=tuple(corr) if corr else (),
        )
    return registry


# F034: Lazy singleton cache. `REGISTRY` remains accessible as a module
# attribute via the PEP 562 `__getattr__` hook below, so existing callers
# `from src.core.symbol_registry import REGISTRY` keep working. The first
# access triggers `_load_registry()` on demand; subsequent accesses hit
# the cache. Tests can inject a mock via `set_registry_for_test()`.
#
# NOTE: The derived module-level constants below (FUTURES_REGISTRY,
# FOREX_REGISTRY, CFD_REGISTRY, EUROPEAN_STOCKS, ASIAN_STOCKS,
# EMERGING_STOCKS, CORRELATED_PAIRS) still force a load at import because
# they compute from REGISTRY at module top. Converting them to lazy too is
# a larger follow-up; for now the testability win applies only to callers
# that import REGISTRY directly. See findings/backlog_2026-04-16.json F034.
_REGISTRY_CACHE: dict[str, SymbolEntry] | None = None


def get_registry() -> dict[str, SymbolEntry]:
    """Lazy accessor for the symbol registry singleton.

    Loads `data/symbol_registry.json` on first call; subsequent calls return
    the cached dict. Prefer this over the module-level `REGISTRY` attribute
    for new code — explicit call sites read more clearly than relying on the
    PEP 562 import hook.
    """
    global _REGISTRY_CACHE
    if _REGISTRY_CACHE is None:
        _REGISTRY_CACHE = _load_registry()
    return _REGISTRY_CACHE


def set_registry_for_test(registry: dict[str, SymbolEntry] | None) -> None:
    """Test-only singleton injection / reset.

    Pass a custom dict to override the registry for the current process;
    pass `None` to clear the cache so the next `get_registry()` re-loads
    from disk. Production code must NOT call this.
    """
    global _REGISTRY_CACHE
    _REGISTRY_CACHE = registry


def __getattr__(name: str) -> Any:
    """PEP 562 module-level lazy attribute hook.

    Backward-compat shim so `from src.core.symbol_registry import REGISTRY`
    continues to work without forcing the load at import time. Any other
    attribute lookup falls through to AttributeError.
    """
    if name == "REGISTRY":
        return get_registry()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# =============================================================================
# CORRELATED PAIRS (built from correlated_with fields)
# =============================================================================


def _build_correlated_pairs() -> dict[str, set[str]]:
    """Build CORRELATED_PAIRS dict from registry correlated_with fields.

    Ensures symmetry: if A lists B, then B also lists A — even if B
    is not in the registry (e.g. ETH-USD not in watchlist but correlated
    with MET-FUT which IS in the watchlist).
    """
    pairs: dict[str, set[str]] = {}
    for sym, entry in get_registry().items():
        if entry.correlated_with:
            pairs.setdefault(sym, set()).update(entry.correlated_with)
            # Ensure reverse mapping for symmetry
            for partner in entry.correlated_with:
                pairs.setdefault(partner, set()).add(sym)
    return pairs


CORRELATED_PAIRS: dict[str, set[str]] = _build_correlated_pairs()


def validate_correlated_pairs() -> list[str]:
    """Check that CORRELATED_PAIRS is symmetric.

    Pure function (no I/O). Returns a list of asymmetry warnings.
    If the list is empty, all pairs are correctly symmetric.
    """
    issues: list[str] = []
    for sym, correlated in CORRELATED_PAIRS.items():
        for partner in correlated:
            if partner not in CORRELATED_PAIRS:
                issues.append(f"{partner} in {sym}'s correlated set but has no entry")
            elif sym not in CORRELATED_PAIRS[partner]:
                issues.append(
                    f"{sym} <-> {partner} asymmetry: {sym} lists {partner} but not vice versa"
                )
    return issues


def get_correlated_symbols(symbol: str) -> set[str]:
    """Get symbols that are correlated with the given symbol."""
    return CORRELATED_PAIRS.get(symbol.upper(), set())


# =============================================================================
# CRYPTO DETECTION SETS (for suffix-based fallback)
# =============================================================================

_CRYPTO_BASE_SYMBOLS: frozenset[str] = frozenset(
    {
        "BTC",
        "ETH",
        "SOL",
        "DOGE",
        "AVAX",
        "LINK",
        "DOT",
        "ATOM",
        "XRP",
        "ADA",
        "LTC",
        "BCH",
        "SHIB",
        "AAVE",
        "UNI",
        "NEAR",
        "FET",
        "RENDER",
        "AXS",
        "MANA",
        "SAND",
        "ETC",
        "BNB",
        "MATIC",
    }
)

# Default leveraged ETFs (fallback if config not passed)
DEFAULT_LEVERAGED_ETFS: frozenset[str] = frozenset(
    {
        "SOXL",
        "SOXS",
        "LABD",
        "LABU",
        "TZA",
        "TQQQ",
        "SQQQ",
        "UVXY",
        "BOIL",
        "JDST",
        "DUST",
    }
)

# Crypto futures symbols
CRYPTO_FUTURES_SYMBOLS: set[str] = {"MET-FUT"}


# =============================================================================
# REGISTRY ACCESS
# =============================================================================


def get(symbol: str) -> SymbolEntry | None:
    """Look up a symbol in the registry."""
    reg = get_registry()
    return reg.get(symbol) or reg.get(symbol.upper())


# =============================================================================
# CLASSIFICATION FUNCTIONS (drop-in replacements for symbol_classifier.py)
# =============================================================================


def is_crypto_futures(symbol: str) -> bool:
    """Check if symbol is a crypto futures contract."""
    entry = get(symbol)
    if entry:
        return entry.type == "future" and entry.asset_subclass == "crypto"
    return symbol.upper() in CRYPTO_FUTURES_SYMBOLS


def is_futures(symbol: str) -> bool:
    """Check if symbol is ANY futures contract (crypto or non-crypto)."""
    entry = get(symbol)
    if entry:
        return entry.type == "future"
    return symbol.upper().endswith("-FUT")


def is_forex(symbol: str) -> bool:
    """Check if symbol is a forex pair."""
    entry = get(symbol)
    if entry:
        return entry.type == "forex"
    return symbol.upper().endswith("-FX")


def is_cfd_index(symbol: str) -> bool:
    """Check if symbol is a CFD index contract."""
    entry = get(symbol)
    if entry:
        return entry.type == "cfd"
    return symbol.upper().endswith("-CFD")


def is_crypto(symbol: str) -> bool:
    """Check if symbol is a cryptocurrency (spot, not futures)."""
    entry = get(symbol)
    if entry:
        return entry.type == "crypto"
    # Suffix-based fallback for unknown symbols
    upper = symbol.upper()
    if upper.endswith("-USD"):
        return True
    return upper in _CRYPTO_BASE_SYMBOLS


def is_european(symbol: str) -> bool:
    """Check if symbol is a European stock."""
    entry = get(symbol)
    if entry:
        return entry.region == "european" and entry.type == "stock"
    return False


def is_asian(symbol: str) -> bool:
    """Check if symbol is an Asian stock."""
    entry = get(symbol)
    if entry:
        return entry.region == "asian" and entry.type == "stock"
    return False


def is_emerging(symbol: str) -> bool:
    """Check if symbol is from an emerging market."""
    entry = get(symbol)
    if entry:
        return entry.region == "emerging" and entry.type == "stock"
    # Suffix-based fallback
    upper = symbol.upper()
    emerging_suffixes = (".SA", ".MX", ".JO", ".JK", ".BK", ".SN", ".BA")
    return any(upper.endswith(s) for s in emerging_suffixes)


def is_us_stock(symbol: str) -> bool:
    """Check if symbol is a US stock (excludes crypto, futures, forex, CFD, international)."""
    entry = get(symbol)
    if entry:
        return entry.region == "us" and entry.type == "stock"
    # Fallback: exclude known non-US types
    if is_futures(symbol) or is_forex(symbol) or is_cfd_index(symbol):
        return False
    if is_crypto(symbol) or is_european(symbol) or is_asian(symbol):
        return False
    return not is_emerging(symbol)


def is_leveraged_etf(symbol: str, leveraged_set: AbstractSet[str] | None = None) -> bool:
    """Check if symbol is a leveraged ETF."""
    entry = get(symbol)
    if entry and entry.leveraged_etf:
        return True
    etf_set: AbstractSet[str] = (
        leveraged_set if leveraged_set is not None else DEFAULT_LEVERAGED_ETFS
    )
    return symbol.upper() in etf_set


def is_international(symbol: str) -> bool:
    """Check if symbol is international (European, Asian, or Emerging)."""
    return is_european(symbol) or is_asian(symbol) or is_emerging(symbol)


def get_region(symbol: str) -> str:
    """Get the region for a symbol.

    Returns:
        Region string: 'crypto_futures', 'crypto', 'futures', 'forex',
        'cfd_index', 'european', 'asian', 'emerging', or 'us'
    """
    # Check registry first
    entry = get(symbol)
    if entry:
        # Map registry region/type to the format callers expect
        if entry.type == "future" and entry.asset_subclass == "crypto":
            return "crypto_futures"
        if entry.type == "future":
            return "futures"
        if entry.type == "forex":
            return "forex"
        if entry.type == "cfd":
            return "cfd_index"
        if entry.type == "crypto":
            return "crypto"
        return entry.region  # "european", "asian", "emerging", "us"

    # Fallback for unknown symbols
    if is_crypto_futures(symbol):
        return "crypto_futures"
    if is_futures(symbol):
        return "futures"
    if is_forex(symbol):
        return "forex"
    if is_cfd_index(symbol):
        return "cfd_index"
    if is_crypto(symbol):
        return "crypto"
    return "us"


# Suffix sets for market group fallback
_EUROPEAN_SUFFIXES: frozenset[str] = frozenset(
    {"L", "MC", "PA", "MI", "DE", "AS", "SW", "OL", "AT", "LS", "HE", "CO", "ST"}
)
_ASIAN_SUFFIXES: frozenset[str] = frozenset({"T", "SI", "HK", "NS", "AX", "TW", "KS"})
_EMERGING_SUFFIXES: frozenset[str] = frozenset({"BA", "JO", "SA", "MX", "JK", "BK", "SN"})


def get_market_group(symbol: str, leveraged_set: AbstractSet[str] | None = None) -> str:
    """Classify symbol into market group for per-market indicator routing.

    Returns one of: crypto, us_stock, european, asian, emerging,
    futures, forex, cfd, leveraged.
    """
    entry = get(symbol)
    if entry:
        return entry.market_group

    # Fallback for unknown symbols (same logic as old symbol_classifier)
    if is_futures(symbol) or is_crypto_futures(symbol):
        return "futures"
    if is_forex(symbol):
        return "forex"
    if is_cfd_index(symbol):
        return "cfd"
    if is_crypto(symbol):
        return "crypto"
    if is_leveraged_etf(symbol, leveraged_set):
        return "leveraged"
    suffix = symbol.rsplit(".", 1)[-1] if "." in symbol else ""
    if suffix in _EUROPEAN_SUFFIXES:
        return "european"
    if suffix in _ASIAN_SUFFIXES:
        return "asian"
    if suffix in _EMERGING_SUFFIXES:
        return "emerging"
    return "us_stock"


def classify_asset(symbol: str, leveraged_set: AbstractSet[str] | None = None) -> AssetType:
    """Classify a symbol into its asset type.

    Priority order matches production scanning order.
    """
    if is_crypto_futures(symbol):
        return AssetType.CRYPTO_FUTURES
    if is_futures(symbol):
        return AssetType.FUTURES
    if is_forex(symbol):
        return AssetType.FOREX
    if is_cfd_index(symbol):
        return AssetType.CFD_INDEX
    if is_crypto(symbol):
        return AssetType.CRYPTO
    if is_leveraged_etf(symbol, leveraged_set):
        return AssetType.LEVERAGED_ETF
    if is_european(symbol):
        return AssetType.EUROPEAN
    if is_asian(symbol):
        return AssetType.ASIAN
    if is_emerging(symbol):
        return AssetType.EMERGING
    return AssetType.US_STOCK


# =============================================================================
# CURRENCY FUNCTIONS (drop-in replacements for currency.py)
# =============================================================================

# Fallback FX rates by exchange suffix (for symbols not in registry)
_SUFFIX_FX_RATES: dict[str, float] = {
    ".T": 0.0067,
    ".HK": 0.128,
    ".L": 0.0127,  # GBP pence
    ".PA": 1.08,
    ".DE": 1.08,
    ".MI": 1.08,
    ".MC": 1.08,
    ".AS": 1.08,
    ".SW": 1.12,
    ".SI": 0.74,
    ".NS": 0.012,
    ".KS": 0.00077,
    ".AX": 0.65,
    ".JO": 0.055,
    ".SN": 0.0011,
    ".BA": 0.001,
}

_SUFFIX_TO_CURRENCY: dict[str, str] = {
    ".T": "JPY",
    ".HK": "HKD",
    ".L": "GBP_PENCE",
    ".PA": "EUR",
    ".DE": "EUR",
    ".MI": "EUR",
    ".MC": "EUR",
    ".AS": "EUR",
    ".SW": "CHF",
    ".SI": "SGD",
    ".NS": "INR",
    ".KS": "KRW",
    ".AX": "AUD",
    ".JO": "ZAR",
    ".SN": "CLP",
    ".BA": "ARS",
    ".SA": "BRL",
    ".MX": "MXN",
}


def get_fx_rate(symbol: str) -> float:
    """Get the USD conversion rate for a symbol.

    The rate represents: 1 local currency unit = X USD.
    Returns 1.0 for USD-denominated symbols.
    """
    entry = get(symbol)
    if entry:
        return entry.fallback_fx_rate

    # Suffix-based fallback for unknown symbols
    for suffix, rate in _SUFFIX_FX_RATES.items():
        if symbol.endswith(suffix):
            return rate
    return 1.0


def get_price_in_usd(price: float, symbol: str) -> float:
    """Convert a local currency price to USD."""
    return price * get_fx_rate(symbol)


def get_usd_to_native(usd_price: float, symbol: str) -> float:
    """Convert a USD price to the instrument's native currency.

    Inverse of get_price_in_usd(). Used for IB API price interfaces.
    """
    fx_rate = get_fx_rate(symbol)
    if fx_rate <= 0 or fx_rate == 1.0:
        return usd_price
    return usd_price / fx_rate


def get_currency_for_symbol(symbol: str) -> str:
    """Get ISO currency code for the *price data* of a symbol.

    This returns what currency Yahoo/data prices come in, which may differ
    from the IB trading currency for some stocks (e.g. .BA stocks trade in
    USD on IB but Yahoo returns ARS prices).

    Returns 'USD' for US stocks, crypto, derivatives, and ADRs.

    Note: This matches the old currency.py behavior exactly — suffix-based
    lookup for international stocks, "USD" default for everything else
    (including derivatives where IB currency may differ).
    """
    # CFD indices: look up currency from registry (matches old currency.py)
    if symbol.upper().endswith("-CFD"):
        entry = get(symbol)
        if entry:
            return entry.currency
        return "USD"

    # Suffix-based lookup for international stocks (matches old currency.py)
    for suffix, currency in _SUFFIX_TO_CURRENCY.items():
        if symbol.endswith(suffix):
            return currency
    return "USD"


# Keep FALLBACK_RATES as module-level alias for backwards compat in tests
FALLBACK_RATES = _SUFFIX_FX_RATES
SUFFIX_TO_CURRENCY = _SUFFIX_TO_CURRENCY


# =============================================================================
# CONTRACT SPEC FUNCTIONS (drop-in replacements for futures_registry.py)
# =============================================================================


def get_contract_spec(symbol: str) -> SymbolEntry | None:
    """Look up a futures contract spec by symbol."""
    entry = get(symbol)
    if entry and entry.type == "future":
        return entry
    return None


def get_forex_spec(symbol: str) -> SymbolEntry | None:
    """Look up a forex pair spec by symbol."""
    entry = get(symbol)
    if entry and entry.type == "forex":
        return entry
    return None


def get_cfd_spec(symbol: str) -> SymbolEntry | None:
    """Look up a CFD index spec by symbol."""
    entry = get(symbol)
    if entry and entry.type == "cfd":
        return entry
    return None


def get_all_futures_symbols() -> list[str]:
    """Get all registered futures symbols."""
    return [sym for sym, e in get_registry().items() if e.type == "future"]


def get_all_forex_symbols() -> list[str]:
    """Get all registered forex symbols."""
    return [sym for sym, e in get_registry().items() if e.type == "forex"]


def get_all_cfd_symbols() -> list[str]:
    """Get all registered CFD index symbols."""
    return [sym for sym, e in get_registry().items() if e.type == "cfd"]


# Legacy dict-style access (for callers that iterate FUTURES_get_registry().items())
FUTURES_REGISTRY: dict[str, SymbolEntry] = {
    sym: e for sym, e in get_registry().items() if e.type == "future"
}
FOREX_REGISTRY: dict[str, SymbolEntry] = {
    sym: e for sym, e in get_registry().items() if e.type == "forex"
}
CFD_REGISTRY: dict[str, SymbolEntry] = {
    sym: e for sym, e in get_registry().items() if e.type == "cfd"
}


# =============================================================================
# YAHOO TICKER + IB ROUTING
# =============================================================================


def to_yahoo_ticker(symbol: str) -> str:
    """Convert internal symbol to Yahoo Finance ticker."""
    entry = get(symbol)
    if entry:
        return entry.yahoo_ticker
    return symbol  # Fallback: return as-is


def parse_symbol(symbol: str) -> dict[str, str]:
    """Parse symbol to IBKR contract parameters.

    Returns dict with keys: symbol, sec_type, exchange, currency.
    For futures, also includes: last_trade_date.
    """
    entry = get(symbol)
    if entry:
        result: dict[str, str] = {
            "symbol": entry.ib_symbol,
            "sec_type": entry.ib_sec_type,
            "exchange": entry.ib_exchange,
            "currency": entry.currency,
        }
        if entry.type == "future":
            from datetime import UTC, datetime

            from src.core.futures_roll import get_front_month

            front_month = get_front_month(
                datetime.now(tz=UTC).date(),
                roll_days=entry.roll_days,
                cycle=entry.cycle or "quarterly",
                expiry_rule=entry.expiry_rule or "third_friday",
            )
            result["last_trade_date"] = front_month
            if entry.trading_class:
                result["trading_class"] = entry.trading_class
        elif entry.type == "forex":
            # For forex, symbol is base currency, currency is quote
            if entry.ib_base:
                result["symbol"] = entry.ib_base
            if entry.ib_quote:
                result["currency"] = entry.ib_quote
        return result

    # Fallback for unknown symbols — basic heuristic
    if symbol.upper().endswith("-FUT"):
        base = symbol.replace("-FUT", "")
        return {"symbol": base, "sec_type": "FUT", "exchange": "CME", "currency": "USD"}
    if symbol.upper().endswith("-FX"):
        pair = symbol.replace("-FX", "")
        return {
            "symbol": pair[:3],
            "sec_type": "CASH",
            "exchange": "IDEALPRO",
            "currency": pair[3:],
        }
    if symbol.upper().endswith("-CFD"):
        base = symbol.replace("-CFD", "")
        return {
            "symbol": base,
            "sec_type": "CFD",
            "exchange": "SMART",
            "currency": "USD",
        }
    if symbol.upper().endswith("-USD"):
        base = symbol.replace("-USD", "").upper()
        # ZEROHASH-only cryptos (not on PAXOS)
        zerohash_only = {"ADA", "AVAX", "DOGE", "SUI", "XRP"}
        exchange = "ZEROHASH" if base in zerohash_only else "PAXOS"
        return {
            "symbol": base,
            "sec_type": "CRYPTO",
            "exchange": exchange,
            "currency": "USD",
        }
    # Default: US stock
    return {"symbol": symbol, "sec_type": "STK", "exchange": "SMART", "currency": "USD"}


# =============================================================================
# BULK QUERIES
# =============================================================================


def get_all_symbols() -> list[str]:
    """Get all registered symbol keys."""
    return list(get_registry().keys())


def get_symbols_by_type(sym_type: str) -> list[str]:
    """Get symbols filtered by type (stock/future/forex/cfd/crypto)."""
    return [sym for sym, e in get_registry().items() if e.type == sym_type]


def get_symbols_by_region(region: str) -> list[str]:
    """Get symbols filtered by region."""
    return [sym for sym, e in get_registry().items() if e.region == region]


def get_symbols_by_timeframe(tf: str) -> list[str]:
    """Get symbols filtered by default timeframe."""
    return [sym for sym, e in get_registry().items() if e.timeframe == tf]


# =============================================================================
# LEGACY SYMBOL SETS (backward compat for portfolio.py, symbol_utils.py)
# =============================================================================

# These sets contain UPPER-CASED symbols matching the old symbol_classifier.py format.
# The old sets had 164/73/6 entries; ours are computed from the registry.
EUROPEAN_SYMBOLS: set[str] = {
    sym.upper() for sym, e in get_registry().items() if e.region == "european" and e.type == "stock"
}
ASIAN_SYMBOLS: set[str] = {
    sym.upper() for sym, e in get_registry().items() if e.region == "asian" and e.type == "stock"
}
EMERGING_SYMBOLS: set[str] = {
    sym.upper() for sym, e in get_registry().items() if e.region == "emerging" and e.type == "stock"
}

# Alias used in symbol_utils.py
CRYPTO_BASE_SYMBOLS = _CRYPTO_BASE_SYMBOLS
