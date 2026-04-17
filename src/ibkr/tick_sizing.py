"""Exchange-specific tick size tables and rounding helpers.

Extracted from src/ibkr/orders.py (LOC_AUDIT_2026-04-17) to isolate the
tick-sizing concern from order management logic. OrderManager still uses
these via re-export from orders.py — existing imports continue to work.
"""

from __future__ import annotations

import logging
import math

logger = logging.getLogger(__name__)


# =============================================================================
# TICK SIZE TABLES — Exchange-specific minimum price increments
# =============================================================================

# LSE (London Stock Exchange) — MiFID II RTS 11 Table 2 (prices in GBp / pence)
# This is a conservative fallback for liquid stocks (ADNT >= 2,000).
# The IB tick cache (_ib_tick_cache) takes priority when populated and
# accounts for the exact ADNT-dependent tick regime per contract.
# v3.70.3 fix: Old 9-band SETS table had tick=1.0 for all prices >= 1000 GBp,
# causing Error 110 for BA.L at 2054 GBp (correct tick = 5.0).
_LSE_TICK_BANDS: list[tuple[float, float]] = [
    (0.1, 0.0001),
    (0.2, 0.0002),
    (0.5, 0.0005),
    (1.0, 0.001),
    (2.0, 0.002),
    (5.0, 0.005),
    (10.0, 0.01),
    (20.0, 0.02),
    (50.0, 0.05),
    (100.0, 0.1),
    (200.0, 0.2),
    (500.0, 0.5),
    (1000.0, 1.0),
    (2000.0, 2.0),
    (5000.0, 5.0),
    (10000.0, 10.0),
    (20000.0, 20.0),
    (50000.0, 50.0),
    (100000.0, 100.0),
    (10000.0, 10.0),
    (20000.0, 20.0),
    (50000.0, 50.0),
    (float("inf"), 100.0),
]

# TSE (Tokyo Stock Exchange) — prices in JPY
_TSE_TICK_BANDS: list[tuple[float, float]] = [
    (1000.0, 0.1),
    (3000.0, 0.5),
    (5000.0, 1.0),
    (10000.0, 1.0),
    (30000.0, 5.0),
    (50000.0, 10.0),
    (100000.0, 50.0),
    (float("inf"), 100.0),
]

# HKEX (Hong Kong Exchange) — prices in HKD
_HK_TICK_BANDS: list[tuple[float, float]] = [
    (0.25, 0.001),
    (0.50, 0.005),
    (10.0, 0.01),
    (20.0, 0.02),
    (100.0, 0.05),
    (200.0, 0.10),
    (500.0, 0.20),
    (1000.0, 0.50),
    (2000.0, 1.00),
    (5000.0, 2.00),
    (float("inf"), 5.00),
]

# Futures tick sizes — per contract (IB-specific)
# Sources: CME Group contract specs, ICE Futures contract specs
_FUTURES_TICK_SIZES: dict[str, float] = {
    # --- Crypto futures ---
    "MET-FUT": 0.05,  # Micro Ether (CME)
    # --- Equity index micro futures ---
    "MES-FUT": 0.25,  # Micro E-mini S&P 500
    "MNQ-FUT": 0.25,  # Micro E-mini Nasdaq-100
    "M2K-FUT": 0.10,  # Micro E-mini Russell 2000
    # --- Equity index full-size futures ---
    "ES-FUT": 0.25,  # E-mini S&P 500
    "NQ-FUT": 0.25,  # E-mini Nasdaq-100
    "YM-FUT": 1.0,  # E-mini Dow ($5)
    "MYM-FUT": 1.0,  # Micro E-mini Dow ($0.50)
    "RTY-FUT": 0.10,  # E-mini Russell 2000
    "NKD-FUT": 5.0,  # Nikkei/USD (CME)
    # --- Commodity micro futures ---
    "MGC-FUT": 0.10,  # Micro Gold (COMEX)
    "MCL-FUT": 0.01,  # Micro WTI Crude Oil (NYMEX)
    "SIL-FUT": 0.005,  # Micro Silver (COMEX)
    # --- Energy futures ---
    "CL-FUT": 0.01,  # WTI Crude Oil (NYMEX)
    "BZ-FUT": 0.01,  # Brent Crude Oil (NYMEX)
    "RB-FUT": 0.0001,  # RBOB Gasoline (NYMEX)
    "HO-FUT": 0.0001,  # Heating Oil (NYMEX)
    "NG-FUT": 0.001,  # Natural Gas (NYMEX)
    # --- Precious metals futures ---
    "GC-FUT": 0.10,  # Gold (COMEX)
    "SI-FUT": 0.005,  # Silver (COMEX)
    "PL-FUT": 0.10,  # Platinum (NYMEX)
    "HG-FUT": 0.0005,  # Copper (COMEX)
    # --- Agricultural / Grains (CBOT) — 1/4 cent = 0.25 ---
    "ZC-FUT": 0.25,  # Corn
    "ZS-FUT": 0.25,  # Soybeans
    "ZW-FUT": 0.25,  # Wheat (Chicago SRW)
    # --- Softs (ICE US / NYBOT) ---
    "SB-FUT": 0.01,  # Sugar No. 11
    "KC-FUT": 0.05,  # Coffee C
    "CT-FUT": 0.01,  # Cotton No. 2
    "CC-FUT": 1.0,  # Cocoa
    # --- Livestock (CME) ---
    "LE-FUT": 0.025,  # Live Cattle
    "HE-FUT": 0.025,  # Lean Hogs
    # --- Treasury futures (CBOT) — 1/32 of a point ---
    "ZN-FUT": 0.015625,  # 10-Year T-Note (1/64)
    "10Y-FUT": 0.015625,  # 10-Year T-Note alias (1/64)
    "ZB-FUT": 0.03125,  # 30-Year T-Bond (1/32)
    "ZF-FUT": 0.0078125,  # 5-Year T-Note (1/128)
    "ZT-FUT": 0.0078125,  # 2-Year T-Note (1/128)
    # --- Volatility ---
    "VX-FUT": 0.05,  # VIX Futures (CFE)
    # --- Euro index ---
    "FESX-FUT": 1.0,  # Euro Stoxx 50 (EUREX)
    # --- FX futures (CME) ---
    "6E-FUT": 0.00005,  # Euro FX
    "6J-FUT": 0.0000005,  # Japanese Yen (1e-7 per JPY)
    "6B-FUT": 0.0001,  # British Pound
    "6S-FUT": 0.0001,  # Swiss Franc
    "6A-FUT": 0.0001,  # Australian Dollar
    "6C-FUT": 0.00005,  # Canadian Dollar
    "M6E-FUT": 0.0001,  # Micro Euro FX
}

# KRX (Korea Exchange) — prices in KRW
_KRX_TICK_BANDS: list[tuple[float, float]] = [
    (2000.0, 1.0),
    (5000.0, 5.0),
    (20000.0, 10.0),
    (50000.0, 50.0),
    (200000.0, 100.0),
    (500000.0, 500.0),
    (float("inf"), 1000.0),
]


# IB-sourced tick tables: per-contract, queried via reqMarketRule().
# These take priority over the hardcoded tables above because they
# account for MiFID II RTS 11 liquidity-dependent tick regimes.
# Format: symbol -> list of (lowEdge, increment) sorted ascending by lowEdge.
_ib_tick_cache: dict[str, list[tuple[float, float]]] = {}


def cache_ib_tick_table(symbol: str, contract: object, ib: object) -> bool:
    """Fetch and cache the real tick table from IB for a qualified contract.

    Uses ``reqContractDetails()`` → ``marketRuleIds`` → ``reqMarketRule()``
    to get the exchange-specific tick size bands.  This correctly handles
    MiFID II RTS 11 liquidity-dependent tick regimes (e.g. LSE stocks where
    tick size depends on both price AND Average Daily Number of Transactions).

    Args:
        symbol: Internal trading symbol (e.g., ``"AZN.L"``).
        contract: A qualified IB ``Contract`` (must have ``conId``).
        ib: Connected ``IB`` instance with ``reqContractDetails`` and
            ``reqMarketRule`` methods.

    Returns:
        True if the tick table was cached successfully.
    """
    try:
        details_list = ib.reqContractDetails(contract)  # type: ignore[attr-defined]
        if not details_list:
            logger.debug("No contract details for %s", symbol)
            return False

        rule_ids_str = getattr(details_list[0], "marketRuleIds", "")
        if not rule_ids_str:
            logger.debug("No marketRuleIds for %s", symbol)
            return False

        # Take the first rule ID (primary exchange)
        rule_id = int(rule_ids_str.split(",")[0])
        rules = ib.reqMarketRule(rule_id)  # type: ignore[attr-defined]
        if not rules:
            logger.debug("Empty market rule %d for %s", rule_id, symbol)
            return False

        # Convert to sorted (lowEdge, increment) bands
        bands = sorted(
            [(float(r.lowEdge), float(r.increment)) for r in rules],
            key=lambda x: x[0],
        )
        _ib_tick_cache[symbol.upper()] = bands
        logger.info(
            "Cached IB tick table for %s: %d bands (rule %d)",
            symbol,
            len(bands),
            rule_id,
        )
        return True
    except Exception as e:
        logger.debug("Failed to cache IB tick table for %s: %s", symbol, e)
        return False


def _tick_decimals(tick_size: float) -> int:
    """Get number of decimal places needed for a tick size.

    Examples: 0.01 → 2, 0.001 → 3, 0.25 → 2, 0.015625 → 6, 1.0 → 0
    """
    if tick_size >= 1.0:
        return 0
    s = f"{tick_size:.10f}".rstrip("0")
    return len(s.split(".")[1]) if "." in s else 2


def get_tick_size(symbol: str, price: float = 0.0) -> float:
    """Determine the minimum tick size for a symbol.

    Uses exchange-specific tick size tables for correct IB order submission.
    Prevents Error 110 ("Price does not conform to minimum price variation").

    Priority:
        1. Hardcoded per-contract tables (futures, LSE, TSE, HK, KRX) —
           manually verified, always correct. IB's reqMarketRule() returns
           generic exchange-level rules that may be too fine (e.g., CBOT
           rule 151 returns 0.01 for ZC-FUT but actual tick is 0.25).
        2. IB-sourced cache (from ``cache_ib_tick_table()``) — for symbols
           NOT in hardcoded tables (e.g., EU MiFID II stocks).
        3. Defaults (forex, US stocks).

    Args:
        symbol: Internal trading symbol (e.g., "MKS.L", "AAPL", "MES-FUT")
        price: Current price (needed for banded tick sizes like LSE)

    Returns:
        Minimum tick size for the exchange/instrument
    """
    sym_upper = symbol.upper()

    # Futures — specific tick per contract (hardcoded, always correct)
    # Must be checked BEFORE IB cache: IB's reqMarketRule() returns
    # exchange-level rules (e.g. CBOT rule 151 = 0.01) that don't reflect
    # contract-specific ticks (ZC/ZW = 0.25, YM = 1.0, etc.)
    if sym_upper in _FUTURES_TICK_SIZES:
        return _FUTURES_TICK_SIZES[sym_upper]

    # LSE — banded tick sizes (prices in GBp)
    # Checked before IB cache: IB's LSE rules can be too fine for
    # high-priced stocks (e.g. BA.L at 2054 GBp needs tick=5.0)
    if sym_upper.endswith(".L"):
        for threshold, tick in _LSE_TICK_BANDS:
            if price < threshold:
                return tick
        return 1.0

    # TSE — banded tick sizes (prices in JPY)
    if sym_upper.endswith(".T"):
        for threshold, tick in _TSE_TICK_BANDS:
            if price < threshold:
                return tick
        return 100.0

    # HKEX — banded tick sizes (prices in HKD)
    if sym_upper.endswith(".HK"):
        for threshold, tick in _HK_TICK_BANDS:
            if price < threshold:
                return tick
        return 5.0

    # KRX — banded tick sizes (prices in KRW)
    if sym_upper.endswith(".KS"):
        for threshold, tick in _KRX_TICK_BANDS:
            if price < threshold:
                return tick
        return 1000.0

    # Forex — 4 decimal places for most pairs, 2 for JPY
    if sym_upper.endswith("-FX"):
        return 0.01 if "JPY" in sym_upper else 0.0001

    # IB-sourced cache — for symbols NOT in hardcoded tables above.
    # Useful for EU MiFID II stocks (.MI, .MC, .PA, .DE) where
    # tick sizes depend on liquidity and change frequently.
    if sym_upper in _ib_tick_cache:
        bands = _ib_tick_cache[sym_upper]
        tick = bands[0][1]  # default: first band
        for low_edge, increment in bands:
            if price >= low_edge:
                tick = increment
            else:
                break
        return tick

    # Default (US stocks, .MI, .MC, .PA, .DE, .SI, .NS, .OL, .HE, .CO, .ST, CFDs)
    # MiFID II exchanges use IB tick cache when populated; this 0.01 fallback is
    # conservative (may be too fine for high-priced EU stocks, but never too coarse).
    return 0.01


def round_to_tick_size(price: float | None, tick_size: float = 0.01) -> float | None:
    """
    Round price to valid tick size for the exchange.

    Ensures prices conform to exchange minimum price variation (Error 110).
    Decimal places are derived from tick_size (not hardcoded to 2).

    Args:
        price: The price to round
        tick_size: Minimum price increment (default 0.01)

    Returns:
        Price rounded to tick size, or None if input is None
    """
    if price is None:
        return None
    # Convert to Python float first to avoid numpy precision issues
    price = float(price)
    # Round to tick size, then round to correct decimal places
    decimals = _tick_decimals(tick_size)
    return round(round(price / tick_size) * tick_size, decimals)


def round_to_tick_protective(
    price: float,
    tick_size: float,
    direction: str,
    price_type: str,
) -> float:
    """Round price to valid tick, biased for protective/conservative direction.

    For bracket orders, rounding to NEAREST tick can make the stop less
    protective or the target overshoot.  This function rounds in the
    direction that is always safe:

    ========== ============ ============================================
    direction  price_type   rounding
    ========== ============ ============================================
    long       stop_loss    floor (lower stop = more protective)
    long       target       floor (conservative target, easier to fill)
    short      stop_loss    ceil  (higher stop = more protective)
    short      target       ceil  (conservative target, easier to fill)
    ========== ============ ============================================

    Falls back to nearest-rounding if the inputs are invalid.

    Args:
        price:      Raw price to round.
        tick_size:  Minimum price increment for the contract.
        direction:  ``"long"`` or ``"short"``.
        price_type: ``"stop_loss"`` or ``"target"``.

    Returns:
        Price rounded to the nearest valid tick in the protective direction.
    """
    if tick_size <= 0 or math.isnan(price):
        return price

    price = float(price)
    decimals = _tick_decimals(tick_size)

    # Determine rounding direction:
    # Long SL/TP -> floor (lower), Short SL/TP -> ceil (higher)
    if direction == "long":
        rounded = math.floor(price / tick_size) * tick_size
    elif direction == "short":
        rounded = math.ceil(price / tick_size) * tick_size
    else:
        # Unknown direction — fall back to nearest
        rounded = round(price / tick_size) * tick_size

    result = round(rounded, decimals)

    if result != round(round(price / tick_size) * tick_size, decimals):
        logger.debug(
            "Protective tick rounding (%s %s): %.6f -> %.6f (tick=%.6f)",
            direction,
            price_type,
            price,
            result,
            tick_size,
        )

    return result
