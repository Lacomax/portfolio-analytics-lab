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

Usage:
    from ibkr.symbol_router import parse_symbol, create_ib_contract

    params = parse_symbol("BA.L")
    # {"symbol": "BA.", "sec_type": "STK", "exchange": "SMART", "currency": "GBP"}

    contract = create_ib_contract("BTC-USD", connector)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ibkr.connector import IBKRConnector

logger = logging.getLogger(__name__)

# LSE symbols that need a trailing period (IB convention)
_LSE_PERIOD_SYMBOLS = {"BP", "BA", "RR", "NG", "VOD", "BT"}

# Yahoo suffix → IB exchange
_EXCHANGE_MAP = {
    "L": "SMART",
    "MC": "SMART",
    "PA": "SMART",
    "MI": "SMART",
    "DE": "SMART",
    "AS": "SMART",
    "SW": "SMART",
    "HK": "SEHK",
    "T": "TSEJ",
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
    "HK": "HKD",
    "T": "JPY",
    "SI": "SGD",
    "NS": "INR",
    "AX": "AUD",
    "KS": "KRW",
}

# Cryptos routed to ZEROHASH exchange (rest go to PAXOS)
_ZEROHASH_CRYPTOS = {"DOGE", "SOL", "ADA", "XRP", "AVAX", "LINK", "SUI"}


def parse_symbol(symbol: str) -> dict[str, str]:
    """Parse Yahoo-style symbol to IBKR contract parameters.

    Args:
        symbol: Yahoo Finance symbol (e.g. "AAPL", "BA.L", "BTC-USD")

    Returns:
        Dict with keys: symbol, sec_type, exchange, currency
    """
    if "." in symbol:
        suffix = symbol.split(".")[-1]
        base_symbol = symbol.split(".")[0]

        # LSE symbols needing period suffix
        if suffix == "L" and base_symbol in _LSE_PERIOD_SYMBOLS:
            base_symbol = base_symbol + "."

        exchange = _EXCHANGE_MAP.get(suffix, "SMART")
        currency = _CURRENCY_MAP.get(suffix, "USD")

        return {
            "symbol": base_symbol,
            "sec_type": "STK",
            "exchange": exchange,
            "currency": currency,
        }

    elif symbol.endswith("-USD"):
        # Crypto
        base = symbol.replace("-USD", "")
        exchange = "ZEROHASH" if base in _ZEROHASH_CRYPTOS else "PAXOS"
        return {
            "symbol": base,
            "sec_type": "CRYPTO",
            "exchange": exchange,
            "currency": "USD",
        }

    else:
        # US stock
        return {
            "symbol": symbol,
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "USD",
        }


def create_ib_contract(symbol: str, connector: IBKRConnector) -> object | None:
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
        )
        return contract
    except Exception as e:
        logger.error(f"Failed to create IB contract for {symbol}: {e}")
        return None
