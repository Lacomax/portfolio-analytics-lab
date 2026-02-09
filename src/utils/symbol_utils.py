#!/usr/bin/env python3
"""
Symbol Classification Utilities
===============================
HIGH-6 FIX (2026-01-20): Centralized symbol classification functions.

This module provides the SINGLE SOURCE OF TRUTH for symbol classification:
- is_crypto(): Check if symbol is cryptocurrency
- is_leveraged_etf(): Check if symbol is leveraged ETF
- is_european(): Check if symbol is European
- is_asian(): Check if symbol is Asian

Usage:
    from src.utils.symbol_utils import is_crypto, is_leveraged_etf

    if is_crypto('BTC-USD'):
        print('This is crypto')
"""

import logging

logger = logging.getLogger(__name__)

# =============================================================================
# CRYPTO FUTURES DETECTION
# =============================================================================

# CME Micro crypto futures — EU-available regulated derivatives
# Internal symbol format: "MET-FUT" (avoids collision with stock ticker "MET")
CRYPTO_FUTURES_SYMBOLS: set[str] = {"MET-FUT"}

# Hardcoded correlation pairs: futures <-> spot (always blocked together)
# Also covers equity index cluster and precious metals cluster
CORRELATED_PAIRS: dict[str, set[str]] = {
    # Crypto futures <-> spot
    "MET-FUT": {"ETH-USD"},
    "ETH-USD": {"MET-FUT"},
    # Equity index cluster (highly correlated micro futures)
    "MES-FUT": {"MNQ-FUT", "IBUS500-CFD"},
    "MNQ-FUT": {"MES-FUT", "IBUST100-CFD"},
    # Precious metals cluster
    "MGC-FUT": {"SIL-FUT"},
    "SIL-FUT": {"MGC-FUT"},
    # CFD ↔ Futures (same underlying index)
    "IBUS500-CFD": {"MES-FUT"},
    "IBUST100-CFD": {"MNQ-FUT"},
    "IBDE40-CFD": {"FESX-FUT"},
    "FESX-FUT": {"IBDE40-CFD"},
}


def is_crypto_futures(symbol: str) -> bool:
    """Check if symbol is a crypto futures contract.

    Args:
        symbol: Trading symbol (e.g., 'MET-FUT')

    Returns:
        True if symbol is a crypto futures contract
    """
    return symbol.upper() in CRYPTO_FUTURES_SYMBOLS


def is_futures(symbol: str) -> bool:
    """Check if symbol is ANY futures contract (crypto or non-crypto).

    Args:
        symbol: Trading symbol (e.g., 'MES-FUT', 'MET-FUT')

    Returns:
        True if symbol ends with '-FUT'
    """
    return symbol.upper().endswith("-FUT")


def is_forex(symbol: str) -> bool:
    """Check if symbol is a forex pair.

    Args:
        symbol: Trading symbol (e.g., 'EURUSD-FX')

    Returns:
        True if symbol ends with '-FX'
    """
    return symbol.upper().endswith("-FX")


def is_cfd_index(symbol: str) -> bool:
    """Check if symbol is a CFD index contract.

    Args:
        symbol: Trading symbol (e.g., 'IBUS500-CFD', 'IBDE40-CFD')

    Returns:
        True if symbol ends with '-CFD'
    """
    return symbol.upper().endswith("-CFD")


# =============================================================================
# CRYPTO DETECTION
# =============================================================================

# Base crypto symbols (without -USD suffix)
CRYPTO_BASE_SYMBOLS: set[str] = {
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


def is_crypto(symbol: str) -> bool:
    """
    Check if symbol is a cryptocurrency.

    Args:
        symbol: Trading symbol (e.g., 'BTC-USD', 'AAPL', 'BTC')

    Returns:
        True if symbol is a cryptocurrency, False otherwise

    Examples:
        >>> is_crypto('BTC-USD')
        True
        >>> is_crypto('BTC')
        True
        >>> is_crypto('AAPL')
        False
    """
    upper = symbol.upper()
    # Standard crypto format: ends with -USD
    if upper.endswith("-USD"):
        return True
    # Base symbol (used by IBKR)
    return upper in CRYPTO_BASE_SYMBOLS


# =============================================================================
# LEVERAGED ETF DETECTION
# =============================================================================


def is_leveraged_etf(symbol: str) -> bool:
    """
    Check if symbol is a leveraged ETF.

    Loads the list from config.yaml as single source of truth.
    Falls back to hardcoded list if config unavailable.

    Args:
        symbol: Trading symbol (e.g., 'SOXL', 'AAPL')

    Returns:
        True if symbol is a leveraged ETF, False otherwise

    Examples:
        >>> is_leveraged_etf('SOXL')
        True
        >>> is_leveraged_etf('AAPL')
        False
    """
    try:
        from src.config import get_config

        _cfg = get_config()
        leveraged_etfs = set(_cfg.leveraged_etfs)
    except Exception as e:
        logger.warning(
            "Config load failed for leveraged ETFs, using hardcoded fallback: %s", e
        )
        # Fallback to hardcoded list if config fails
        leveraged_etfs = {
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
            "TNA",
            "SPXL",
            "SPXS",
            "UPRO",
            "SPXU",
            "SVXY",
        }
    return symbol.upper() in leveraged_etfs


# =============================================================================
# REGIONAL DETECTION
# =============================================================================

# European symbols (London, Madrid, Paris, Milan, Frankfurt)
EUROPEAN_SYMBOLS: set[str] = {
    # UK (London Stock Exchange)
    "BA.L",
    "RIO.L",
    "BARC.L",
    "HSBA.L",
    "BP.L",
    "SHEL.L",
    "GSK.L",
    "AZN.L",
    # Spain (Madrid)
    "TEF.MC",
    "SAN.MC",
    "ITX.MC",
    "IBE.MC",
    # France (Paris)
    "BNP.PA",
    "OR.PA",
    "SAN.PA",
    "TTE.PA",
    # Italy (Milan)
    "ENEL.MI",
    "ENI.MI",
    "UCG.MI",
    "ISP.MI",
    # Germany (Frankfurt)
    "SAP.DE",
    "SIE.DE",
    "VOW3.DE",
    "BMW.DE",
}

# Asian symbols (Tokyo, Singapore, Hong Kong, India)
ASIAN_SYMBOLS: set[str] = {
    # Japan (Tokyo)
    "9432.T",
    "9984.T",
    "6758.T",
    "7203.T",
    "8306.T",
    # Singapore
    "D05.SI",
    "U11.SI",
    "O39.SI",
    "Z74.SI",
    # Hong Kong
    "1810.HK",
    "9988.HK",
    "0700.HK",
    "0005.HK",
    # India
    "TCS.NS",
    "RELIANCE.NS",
    "INFY.NS",
    "HDFCBANK.NS",
}

# Emerging market symbols (Brazil, Mexico, South Africa, Argentina)
# Note: India (.NS) is classified as Asian, not Emerging
# Includes both local tickers and US-traded ADRs
EMERGING_SYMBOLS: set[str] = {
    # Brazil - Local tickers (São Paulo - B3)
    "VALE3.SA",
    "PETR4.SA",
    "ITUB4.SA",
    "BBDC4.SA",
    # Brazil - US-traded ADRs
    "VALE",
    "PBR",
    "ITUB",
    "BBD",
    "NU",
    "PAGS",
    "STNE",
    # Mexico - Local tickers (BMV)
    "AMXL.MX",
    "WALMEX.MX",
    "FEMSAUBD.MX",
    # Mexico - US-traded ADRs
    "FMX",
    "AMX",
    "CEMEX",
    "BSMX",
    # South Africa - Local tickers (JSE)
    "NPN.JO",
    "SOL.JO",
    "BTI.JO",
    # South Africa - US-traded ADRs
    "GOLD",
    "GFI",
    "HMY",
    "SBSW",
    "SIBANYE",
    "AU",
    # Argentina - US-traded ADRs (no local exchange access)
    "GGAL",
    "YPF",
    "BMA",
    "PAM",
    "SUPV",
    "TEO",
    "LOMA",
}


def is_european(symbol: str) -> bool:
    """
    Check if symbol is a European stock.

    Args:
        symbol: Trading symbol (e.g., 'BA.L', 'TEF.MC')

    Returns:
        True if symbol is European, False otherwise
    """
    return symbol.upper() in EUROPEAN_SYMBOLS


def is_asian(symbol: str) -> bool:
    """
    Check if symbol is an Asian stock.

    Args:
        symbol: Trading symbol (e.g., '9984.T', 'D05.SI')

    Returns:
        True if symbol is Asian, False otherwise
    """
    return symbol.upper() in ASIAN_SYMBOLS


def is_emerging(symbol: str) -> bool:
    """
    Check if symbol is from an emerging market (Brazil, Mexico, South Africa).

    Note: India (.NS) is classified as Asian, not Emerging.

    Args:
        symbol: Trading symbol (e.g., 'VALE3.SA', 'AMXL.MX')

    Returns:
        True if symbol is from emerging market, False otherwise
    """
    upper = symbol.upper()
    if upper in EMERGING_SYMBOLS:
        return True
    # Also check by suffix for unlisted symbols
    emerging_suffixes = (".SA", ".MX", ".JO")
    return any(upper.endswith(s) for s in emerging_suffixes)


def is_us_stock(symbol: str) -> bool:
    """
    Check if symbol is a US stock (not crypto, not futures, not forex, not CFD, not European, not Asian, not Emerging).

    Args:
        symbol: Trading symbol

    Returns:
        True if symbol is a US stock, False otherwise
    """
    if is_futures(symbol):
        return False
    if is_forex(symbol):
        return False
    if is_cfd_index(symbol):
        return False
    if is_crypto(symbol):
        return False
    if is_european(symbol):
        return False
    if is_asian(symbol):
        return False
    return not is_emerging(symbol)


def get_region(symbol: str) -> str:
    """
    Get the region for a symbol.

    Args:
        symbol: Trading symbol

    Returns:
        Region string: 'crypto_futures', 'crypto', 'futures', 'forex',
        'cfd_index', 'european', 'asian', 'emerging', or 'us'
    """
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
    if is_european(symbol):
        return "european"
    if is_asian(symbol):
        return "asian"
    if is_emerging(symbol):
        return "emerging"
    return "us"
