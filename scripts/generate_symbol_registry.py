#!/usr/bin/env python3
"""One-time script: Generate data/symbol_registry.json from existing modules.

Reads all existing source-of-truth modules and assembles a complete
JSON registry for every symbol in validated_watchlist.json.

Usage:
    python scripts/generate_symbol_registry.py
"""

from __future__ import annotations

import json
from pathlib import Path

# Project root
ROOT = Path(__file__).parent.parent

# =============================================================================
# IMPORT ALL EXISTING SOURCES
# =============================================================================
from src.core.futures_registry import (
    CFD_REGISTRY,
    FOREX_REGISTRY,
    FUTURES_REGISTRY,
)
from src.core.symbol_classifier import (
    CORRELATED_PAIRS,
    DEFAULT_LEVERAGED_ETFS,
    get_market_group,
    get_region,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_forex,
    is_futures,
)
from src.ibkr.symbol_router import (
    _CURRENCY_MAP,
    _EXCHANGE_MAP,
    _LSE_PERIOD_SYMBOLS,
    _PAXOS_CRYPTOS,
    _ZEROHASH_CRYPTOS,
    parse_symbol,
)
from src.utils.currency import (
    get_fx_rate,
)

# =============================================================================
# LOAD SYMBOL LISTS
# =============================================================================

with open(ROOT / "data" / "validated_watchlist.json", encoding="utf-8") as f:
    watchlist = json.load(f)

with open(ROOT / "data" / "symbol_names.json", encoding="utf-8") as f:
    names = json.load(f)

# Fill in any missing names not in symbol_names.json
_EXTRA_NAMES: dict[str, str] = {
    "AMD": "Advanced Micro Devices",
    "ASML": "ASML Holding",
    "IBM": "International Business Machines",
    "RTX": "RTX Corporation",
}
for sym, name in _EXTRA_NAMES.items():
    if names.get(sym) == sym:  # Name is just the ticker — replace with human name
        names[sym] = name

# Build symbol -> timeframe mapping from watchlist categories
TIMEFRAME_MAP: dict[str, str] = {}
CATEGORY_TIMEFRAME = {
    "validated": "5m",  # US stocks
    "validated_4h": "4h",  # Crypto
    "validated_futures_4h": "4h",
    "validated_forex_4h": "4h",
    "validated_cfds_4h": "4h",
    "validated_europe_4h": "4h",
    "validated_asia_1h": "1h",
    "validated_emerging_1h": "1h",
}

all_symbols: list[str] = []
for category, timeframe in CATEGORY_TIMEFRAME.items():
    syms = watchlist.get(category, [])
    for sym in syms:
        TIMEFRAME_MAP[sym] = timeframe
        all_symbols.append(sym)

print(f"Total symbols from watchlist: {len(all_symbols)}")

# =============================================================================
# MARKET HOURS MAPPING
# =============================================================================

SUFFIX_TO_MARKET_HOURS: dict[str, str] = {
    "L": "UK",
    "MC": "EU",
    "PA": "EU",
    "MI": "EU",
    "DE": "EU",
    "AS": "EU",
    "SW": "EU",
    "OL": "NO",  # Oslo closes 16:20, not 17:30
    "AT": "EU",
    "LS": "EU",
    "HE": "EU",
    "CO": "EU",
    "ST": "EU",
    "T": "JP",
    "HK": "HK",
    "SI": "SG",
    "NS": "IN",
    "AX": "AU",
    "KS": "KR",
    "TW": "TW",
    "JO": "ZA",
    "BA": "AR",
}


def get_market_hours_key(sym: str) -> str:
    """Determine market hours key for a symbol."""
    if is_crypto(sym) and not is_crypto_futures(sym):
        return "Crypto"
    if is_forex(sym):
        return "Forex"
    if is_cfd_index(sym):
        spec = CFD_REGISTRY.get(sym.upper())
        return spec.market if spec else "US"
    if is_futures(sym):
        return "CME"
    # Stock: check suffix
    if "." in sym:
        suffix = sym.rsplit(".", 1)[-1]
        return SUFFIX_TO_MARKET_HOURS.get(suffix, "US")
    return "US"


# =============================================================================
# IB SYMBOL LOGIC (mirrors symbol_router.py)
# =============================================================================


def get_ib_params(sym: str) -> dict[str, str]:
    """Get IB routing parameters for a symbol."""
    # For futures/forex/CFDs, use parse_symbol which reads from registries
    if is_futures(sym) or is_forex(sym) or is_cfd_index(sym):
        params = parse_symbol(sym)
        # Map sec_type to ib_sec_type
        return {
            "ib_symbol": params["symbol"],
            "ib_exchange": params["exchange"],
            "ib_sec_type": params["sec_type"],
            "currency": params["currency"],
        }

    if is_crypto(sym):
        base = sym.replace("-USD", "")
        # Mirror PAXOS/ZEROHASH routing from symbol_router.py
        if base in _PAXOS_CRYPTOS:
            exchange = "PAXOS"
        elif base in _ZEROHASH_CRYPTOS:
            exchange = "ZEROHASH"
        else:
            exchange = "PAXOS"  # default
        return {
            "ib_symbol": base,
            "ib_exchange": exchange,
            "ib_sec_type": "CRYPTO",
            "currency": "USD",
        }

    # Stock
    if "." in sym:
        suffix = sym.split(".")[-1]
        base_symbol = sym.split(".")[0]

        if suffix == "L":
            base_symbol = base_symbol.replace("-", ".")
            if base_symbol in _LSE_PERIOD_SYMBOLS:
                base_symbol = base_symbol + "."

        exchange = _EXCHANGE_MAP.get(suffix, "SMART")
        currency = _CURRENCY_MAP.get(suffix, "USD")
        return {
            "ib_symbol": base_symbol,
            "ib_exchange": exchange,
            "ib_sec_type": "STK",
            "currency": currency,
        }

    # US stock
    ib_sym = sym.replace("-", " ") if "-" in sym else sym
    return {
        "ib_symbol": ib_sym,
        "ib_exchange": "SMART",
        "ib_sec_type": "STK",
        "currency": "USD",
    }


# =============================================================================
# BUILD REGISTRY
# =============================================================================

registry: dict[str, dict] = {}

for sym in all_symbols:
    entry: dict = {}

    # Name
    entry["name"] = names.get(sym, sym)

    # Type
    if is_crypto_futures(sym):
        entry["type"] = "future"
    elif is_futures(sym):
        entry["type"] = "future"
    elif is_forex(sym):
        entry["type"] = "forex"
    elif is_cfd_index(sym):
        entry["type"] = "cfd"
    elif is_crypto(sym):
        entry["type"] = "crypto"
    else:
        entry["type"] = "stock"

    # Region
    # For CFDs, normalize old CfdIndexSpec regions to match stock naming
    if is_cfd_index(sym):
        cfd_spec = CFD_REGISTRY.get(sym.upper())
        cfd_region = cfd_spec.region if cfd_spec else "global"
        cfd_region_map = {"eu": "european", "asia": "asian"}
        entry["region"] = cfd_region_map.get(cfd_region, cfd_region)
    else:
        region = get_region(sym)
        region_map = {
            "crypto_futures": "global",
            "futures": "global",
            "forex": "global",
            "crypto": "global",
            "european": "european",
            "asian": "asian",
            "emerging": "emerging",
            "us": "us",
        }
        entry["region"] = region_map.get(region, region)

    # Market group
    entry["market_group"] = get_market_group(sym)

    # Yahoo ticker
    if sym.upper() in FUTURES_REGISTRY:
        entry["yahoo"] = FUTURES_REGISTRY[sym.upper()].yahoo_ticker
    elif sym.upper() in FOREX_REGISTRY:
        entry["yahoo"] = FOREX_REGISTRY[sym.upper()].yahoo_ticker
    elif sym.upper() in CFD_REGISTRY:
        entry["yahoo"] = CFD_REGISTRY[sym.upper()].yahoo_ticker
    else:
        entry["yahoo"] = sym

    # IB routing
    ib_params = get_ib_params(sym)
    entry["ib_symbol"] = ib_params["ib_symbol"]
    entry["ib_exchange"] = ib_params["ib_exchange"]
    entry["ib_sec_type"] = ib_params["ib_sec_type"]
    entry["currency"] = ib_params["currency"]

    # Market hours
    entry["market_hours"] = get_market_hours_key(sym)

    # Timeframe
    entry["timeframe"] = TIMEFRAME_MAP.get(sym, "5m")

    # FX rate
    entry["fallback_fx_rate"] = get_fx_rate(sym)

    # Exchange suffix for international stocks
    if "." in sym and entry["type"] == "stock":
        entry["exchange_suffix"] = "." + sym.rsplit(".", 1)[-1]

    # Leveraged ETF flag
    if sym.upper() in DEFAULT_LEVERAGED_ETFS:
        entry["leveraged_etf"] = True

    # Futures-specific fields
    if sym.upper() in FUTURES_REGISTRY:
        spec = FUTURES_REGISTRY[sym.upper()]
        entry["multiplier"] = spec.multiplier
        entry["margin"] = spec.margin_per_contract
        entry["commission"] = spec.commission_per_side
        entry["expiry_cycle"] = spec.cycle
        entry["expiry_rule"] = spec.expiry_rule
        entry["roll_days"] = spec.roll_days
        if spec.asset_subclass:
            entry["asset_subclass"] = spec.asset_subclass
        if spec.trading_class:
            entry["trading_class"] = spec.trading_class

    # Forex-specific fields
    if sym.upper() in FOREX_REGISTRY:
        spec = FOREX_REGISTRY[sym.upper()]
        entry["ib_base"] = spec.ib_base
        entry["ib_quote"] = spec.ib_quote
        entry["pip_size"] = spec.pip_size
        entry["min_lot"] = spec.min_lot
        entry["commission_bps"] = spec.commission_bps
        entry["commission_min"] = spec.commission_min
        entry["commission"] = spec.commission_min  # Primary commission field
        entry["multiplier"] = spec.multiplier

    # CFD-specific fields
    if sym.upper() in CFD_REGISTRY:
        spec = CFD_REGISTRY[sym.upper()]
        entry["multiplier"] = spec.multiplier
        entry["margin_pct"] = spec.margin_pct
        entry["spread_bps"] = spec.spread_bps

    # Correlation
    if sym.upper() in CORRELATED_PAIRS:
        entry["correlated_with"] = sorted(CORRELATED_PAIRS[sym.upper()])

    registry[sym] = entry

# Sort alphabetically
sorted_registry = dict(sorted(registry.items()))

# =============================================================================
# WRITE JSON
# =============================================================================

output_path = ROOT / "data" / "symbol_registry.json"
with open(output_path, "w", encoding="utf-8") as f:
    json.dump(sorted_registry, f, indent=2, ensure_ascii=False)

print(f"\nWritten {len(sorted_registry)} symbols to {output_path}")

# Summary by type
from collections import Counter

type_counts = Counter(e["type"] for e in sorted_registry.values())
print(f"\nBy type: {dict(type_counts)}")

region_counts = Counter(e["region"] for e in sorted_registry.values())
print(f"By region: {dict(region_counts)}")

# Check for missing names
missing_names = [sym for sym, e in sorted_registry.items() if e["name"] == sym]
if missing_names:
    print(f"\nWARNING: {len(missing_names)} symbols missing human-readable names:")
    for sym in missing_names[:10]:
        print(f"  {sym}")

# Validate correlation symmetry
for sym, e in sorted_registry.items():
    if "correlated_with" in e:
        for partner in e["correlated_with"]:
            partner_entry = sorted_registry.get(partner)
            if not partner_entry:
                print(
                    f"WARNING: {sym} lists {partner} as correlated but {partner} not in registry"
                )
            elif (
                "correlated_with" not in partner_entry
                or sym not in partner_entry["correlated_with"]
            ):
                print(
                    f"WARNING: Asymmetric correlation: {sym} -> {partner} but not reverse"
                )

print("\nDone!")
