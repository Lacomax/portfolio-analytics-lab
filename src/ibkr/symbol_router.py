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
from datetime import UTC, datetime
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

    Args:
        symbol: Yahoo Finance symbol (e.g. "AAPL", "BA.L", "BTC-USD", "MET-FUT", "IBUS500-CFD")

    Returns:
        Dict with keys: symbol, sec_type, exchange, currency
        For futures, also includes: last_trade_date (from get_front_month)
    """
    # CFD indices (IBUS500-CFD, IBDE40-CFD, etc. → CFD/exchange from registry)
    if symbol.endswith("-CFD"):
        from src.core.symbol_registry import get_cfd_spec

        spec = get_cfd_spec(symbol)
        if spec:
            return {
                "symbol": spec.ib_symbol,
                "sec_type": "CFD",
                "exchange": spec.ib_exchange,
                "currency": spec.currency,
            }
        # Fallback for unregistered CFDs
        base = symbol.replace("-CFD", "")
        return {
            "symbol": base,
            "sec_type": "CFD",
            "exchange": "SMART",
            "currency": "USD",
        }

    # Futures (all: MET-FUT, MES-FUT, etc. -> FUT/exchange from registry)
    if symbol.endswith("-FUT"):
        from src.core.futures_roll import get_front_month
        from src.core.symbol_registry import get_contract_spec

        futures_spec = get_contract_spec(symbol)
        if futures_spec:
            front_month = get_front_month(
                datetime.now(tz=UTC).date(),
                roll_days=futures_spec.roll_days,
                cycle=futures_spec.cycle or "quarterly",
                expiry_rule=futures_spec.expiry_rule or "third_friday",
            )
            result = {
                "symbol": futures_spec.ib_symbol,
                "sec_type": "FUT",
                "exchange": futures_spec.ib_exchange,
                "currency": futures_spec.currency,
                "last_trade_date": front_month,
            }
            if futures_spec.trading_class:
                result["trading_class"] = futures_spec.trading_class
            return result
        # Fallback for unregistered futures
        base = symbol.replace("-FUT", "")
        front_month = get_front_month(datetime.now(tz=UTC).date())
        return {
            "symbol": base,
            "sec_type": "FUT",
            "exchange": "CME",
            "currency": "USD",
            "last_trade_date": front_month,
        }

    # Forex (EURUSD-FX -> CASH/IDEALPRO)
    if symbol.endswith("-FX"):
        from src.core.symbol_registry import get_forex_spec

        pair = symbol.replace("-FX", "")
        forex_spec = get_forex_spec(symbol)
        if forex_spec:
            return {
                "symbol": forex_spec.ib_base or pair[:3],
                "sec_type": "CASH",
                "exchange": "IDEALPRO",
                "currency": forex_spec.ib_quote or pair[3:],
            }
        # Fallback: parse from symbol name
        return {
            "symbol": pair[:3],
            "sec_type": "CASH",
            "exchange": "IDEALPRO",
            "currency": pair[3:],
        }

    if "." in symbol:
        suffix = symbol.split(".")[-1]
        base_symbol = symbol.split(".")[0]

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

        # Check registry for symbol/exchange/currency overrides (e.g. UCITS ETFs on LSEETF)
        from src.core.symbol_registry import get

        entry = get(symbol)
        if entry and entry.ib_symbol:
            base_symbol = entry.ib_symbol
        if entry and entry.ib_exchange:
            exchange = entry.ib_exchange
        if entry and entry.currency:
            currency = entry.currency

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
            # Not available on IB — still return params so caller can try
            # (qualifyContracts will fail and block the entry)
            logger.warning(
                "%s not in known IB crypto exchanges — may fail qualification",
                symbol,
            )
            exchange = "PAXOS"  # default attempt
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
