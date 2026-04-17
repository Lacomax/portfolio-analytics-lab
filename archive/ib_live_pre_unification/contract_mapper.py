"""Yahoo symbol -> IB contract mapping for historical data requests.

Unlike order placement (which needs qualifyContracts), historical data
requests work with unqualified contracts. This module builds minimal
Contract objects that IB can resolve for reqHistoricalData.
"""

from __future__ import annotations

import logging

from src.core.symbol_registry import (
    CFD_REGISTRY,
    FOREX_REGISTRY,
    FUTURES_REGISTRY,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_forex,
    is_futures,
)

logger = logging.getLogger(__name__)


def make_historical_contract(symbol: str) -> object | None:
    """Create an unqualified IB contract for reqHistoricalData.

    Returns None if ib_insync is not installed or symbol type unrecognized.
    """
    try:
        from ib_async import CFD, Crypto, Forex, Future, Stock
    except ImportError:
        return None

    sym_upper = symbol.upper()

    # Forex: EURUSD-FX -> Forex with base/quote pair
    if is_forex(symbol):
        spec = FOREX_REGISTRY.get(sym_upper)
        if spec:
            # Forex constructor: Forex(pair="EURUSD") or separate base/quote
            # IB expects pair string like "EURUSD"
            pair = f"{spec.ib_base}{spec.ib_quote}"
            return Forex(pair=pair)
        return None

    # Spot crypto: BTC-USD -> Crypto("BTC", "PAXOS", "USD")
    if is_crypto(symbol) and not is_crypto_futures(symbol):
        ticker = sym_upper.split("-")[0]
        return Crypto(ticker, "PAXOS", "USD")

    # Crypto futures + regular futures: lookup registry
    if is_futures(symbol) or is_crypto_futures(symbol):
        base = sym_upper.replace("-FUT", "")
        spec = FUTURES_REGISTRY.get(f"{base}-FUT")  # Registry keys include -FUT suffix
        if spec:
            return Future(
                symbol=spec.ib_symbol,
                exchange=spec.ib_exchange,
                currency=spec.currency,
            )
        return None

    # CFD indices: IBUS500-CFD -> CFD("IBUS500", "SMART", "USD")
    if is_cfd_index(symbol):
        spec = CFD_REGISTRY.get(sym_upper)  # Registry keys include -CFD suffix
        if spec:
            return CFD(spec.ib_symbol, spec.ib_exchange, spec.currency)
        return None

    # International stocks with exchange suffix
    if "." in symbol:
        parts = symbol.split(".")
        ticker = parts[0].upper()
        suffix = parts[1].upper()
        exchange_map = {
            "L": ("LSE", "GBP"),
            "DE": ("IBIS", "EUR"),
            "PA": ("SBF", "EUR"),
            "MI": ("BVME", "EUR"),
            "MC": ("BM", "EUR"),
            "AS": ("AEB", "EUR"),
            "T": ("TSE", "JPY"),
            "HK": ("SEHK", "HKD"),
            "SI": ("SGX", "SGD"),
            "NS": ("NSE", "INR"),
            "SW": ("EBS", "CHF"),
            "LS": ("BVL", "EUR"),
            "OL": ("OSE", "NOK"),
            "CO": ("CSE", "DKK"),
            "ST": ("SFB", "SEK"),
            "HE": ("HEX", "EUR"),
            "AT": ("ATH", "EUR"),
            "AX": ("ASX", "AUD"),
            "KS": ("KSE", "KRW"),
            "TW": ("SMART", "TWD"),
            "JO": ("SMART", "ZAR"),
            "JK": ("SMART", "IDR"),
            "BK": ("SMART", "THB"),
            "BA": ("SMART", "ARS"),
            "SN": ("SMART", "CLP"),
            "SS": ("SMART", "CNH"),
            "SZ": ("SMART", "CNH"),
        }
        if suffix in exchange_map:
            exchange, currency = exchange_map[suffix]
            return Stock(ticker, exchange, currency)

    # US stock (default)
    return Stock(symbol.upper(), "SMART", "USD")


def what_to_show(symbol: str) -> str:
    """Return the appropriate 'whatToShow' parameter for reqHistoricalData."""
    if is_forex(symbol):
        return "MIDPOINT"
    return "TRADES"
