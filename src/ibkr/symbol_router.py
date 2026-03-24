#!/usr/bin/env python3
"""
IB SYMBOL ROUTER - Yahoo symbol → IB contract translation
============================================================

Extracted from paper_trader_ib_live.py lines 801-880.
Maps Yahoo Finance symbol conventions to IBKR contract parameters.

Handles:
    - US stocks (AAPL → STK/SMART/USD)
    - International stocks (.L, .MC, .PA, .DE, .T, .HK, .SI, etc.)
    - Crypto (BTC-USD → CRYPTO/PAXOS or ZEROHASH/USD)
    - LSE symbols needing period suffix (BP.L → BP./SMART/GBP)
    - LSE hyphen-to-dot conversion (BT-A.L → BT.A/SMART/GBP)
    - Taiwan stocks (2337.TW → STK/TWSE/TWD)

Usage:
    from src.ibkr.symbol_router import parse_symbol, create_ib_contract

    params = parse_symbol("BA.L")
    # {"symbol": "BA.", "sec_type": "STK", "exchange": "SMART", "currency": "GBP"}

    contract = create_ib_contract("BTC-USD", connector)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.ibkr.connector import IBKRConnector

logger = logging.getLogger(__name__)

# LSE symbols that need a trailing period (IB convention for SMART routing)
# These clash with US tickers: BP=BP, BA=Boeing, RR=NYSE, NG=futures
# VOD does NOT need period (IB finds it via SMART/GBP without dot)
# AV (Aviva) needs period to distinguish from US "AV"
_LSE_PERIOD_SYMBOLS = {"BP", "BA", "RR", "NG", "AV"}

# Yahoo suffix → IB exchange
_EXCHANGE_MAP = {
    "L": "SMART",
    "MC": "SMART",
    "PA": "SMART",
    "MI": "SMART",
    "DE": "SMART",
    "AS": "SMART",
    "SW": "SMART",
    "HE": "SMART",  # Helsinki (NOKIA.HE)
    "OL": "SMART",  # Oslo (EQNR.OL)
    "AT": "SMART",  # Athens (OTE.AT)
    "LS": "SMART",  # Lisbon (EDP.LS)
    "CO": "CSE",  # Copenhagen
    "ST": "SFB",  # Stockholm / Nasdaq Nordic
    "HK": "SEHK",
    "T": "TSEJ",
    "TW": "TWSE",  # Taiwan (MediaTek, Innolux, etc.)
    "SI": "SGX",
    "NS": "NSE",
    "AX": "ASX",
    "KS": "KSE",
}

# Yahoo suffix → currency
_CURRENCY_MAP = {
    "L": "GBP",
    "MC": "EUR",
    "PA": "EUR",
    "MI": "EUR",
    "DE": "EUR",
    "AS": "EUR",
    "SW": "CHF",
    "HE": "EUR",  # Helsinki
    "OL": "NOK",  # Oslo
    "AT": "EUR",  # Athens
    "LS": "EUR",  # Lisbon
    "CO": "DKK",  # Copenhagen
    "ST": "SEK",  # Stockholm
    "HK": "HKD",
    "T": "JPY",
    "TW": "TWD",  # Taiwan
    "SI": "SGD",
    "NS": "INR",
    "AX": "AUD",
    "KS": "KRW",
}

# Cryptos available on IB by exchange (verified 2026-02-08)
# Verified tradeable: AAVE, ADA, AVAX, BCH, BTC, DOGE, LINK, LTC, SOL, SUI, XRP
# BCH/BTC/LINK/LTC/SOL exist on both PAXOS and ZEROHASH
_PAXOS_CRYPTOS = {"AAVE", "BCH", "BTC", "LINK", "LTC", "SOL"}
_ZEROHASH_CRYPTOS = {
    "ADA",
    "AVAX",
    "BCH",
    "BTC",
    "DOGE",
    "LINK",
    "LTC",
    "SOL",
    "SUI",
    "XRP",
}


def parse_symbol(symbol: str) -> dict[str, str]:
    """Parse Yahoo-style symbol to IBKR contract parameters.

    Delegates to ``src.core.symbol_registry.parse_symbol()`` for registered
    symbols (424+).  Falls back to local heuristics only for unregistered
    symbols that have LSE-specific quirks (period suffixes, hyphen-to-dot).

    Args:
        symbol: Yahoo Finance symbol (e.g. "AAPL", "BA.L", "BTC-USD", "MET-FUT", "IBUS500-CFD")

    Returns:
        Dict with keys: symbol, sec_type, exchange, currency
        For futures, also includes: last_trade_date (from get_front_month)
    """
    from src.core.symbol_registry import get as registry_get
    from src.core.symbol_registry import parse_symbol as registry_parse

    # Registry-first: covers all 424+ registered symbols with correct IB params
    entry = registry_get(symbol)
    if entry:
        return registry_parse(symbol)

    # --- Fallback for unregistered symbols (LSE-specific quirks) ---

    if "." in symbol:
        suffix = symbol.rsplit(".", maxsplit=1)[-1]
        base_symbol = symbol.split(".", maxsplit=1)[0]

        if suffix == "L":
            # LSE: Yahoo uses hyphens but IB uses periods (BT-A.L → BT.A)
            base_symbol = base_symbol.replace("-", ".")
            # Some LSE symbols need trailing period to disambiguate from US tickers
            if base_symbol in _LSE_PERIOD_SYMBOLS:
                base_symbol = base_symbol + "."

        # HK stocks: IB uses numeric symbols without leading zeros (0700→700)
        if suffix == "HK":
            base_symbol = base_symbol.lstrip("0") or "0"

        exchange = _EXCHANGE_MAP.get(suffix, "SMART")
        currency = _CURRENCY_MAP.get(suffix, "USD")

        return {
            "symbol": base_symbol,
            "sec_type": "STK",
            "exchange": exchange,
            "currency": currency,
        }

    if symbol.endswith("-USD"):
        # Crypto — route to correct exchange
        base = symbol.replace("-USD", "")
        if base in _PAXOS_CRYPTOS:
            exchange = "PAXOS"
        elif base in _ZEROHASH_CRYPTOS:
            exchange = "ZEROHASH"
        else:
            logger.warning(
                "%s not in known IB crypto exchanges — may fail qualification",
                symbol,
            )
            exchange = "PAXOS"
        return {
            "symbol": base,
            "sec_type": "CRYPTO",
            "exchange": exchange,
            "currency": "USD",
        }

    # US stock — BRK-B → "BRK B" (IBKR uses space, Yahoo uses dash)
    ib_symbol = symbol.replace("-", " ") if "-" in symbol else symbol
    return {
        "symbol": ib_symbol,
        "sec_type": "STK",
        "exchange": "SMART",
        "currency": "USD",
    }


def create_ib_contract(symbol: str, connector: IBKRConnector) -> Any:
    """Create and qualify an IB contract from a Yahoo-style symbol.

    Args:
        symbol: Yahoo Finance symbol
        connector: Connected IBKRConnector instance

    Returns:
        Qualified IB contract object, or None on failure
    """
    params = parse_symbol(symbol)

    try:
        contract = connector.create_contract(
            symbol=params["symbol"],
            security_type=params["sec_type"],
            exchange=params["exchange"],
            currency=params["currency"],
            last_trade_date=params.get("last_trade_date", ""),
            trading_class=params.get("trading_class", ""),
        )
        return contract
    except Exception as e:
        logger.error(f"Failed to create IB contract for {symbol}: {e}")
        return None
