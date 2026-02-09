"""
Symbol Classification - Single Source of Truth.

Pure functions for classifying trading symbols by asset type and region.
Delegates to src.utils.symbol_utils for the canonical symbol sets, and
adds the AssetType enum + classify_asset() for structured classification.

No I/O, no config loading at module level. Leveraged ETF set can be
passed in or loaded lazily from config.
"""

from collections.abc import Set as AbstractSet
from enum import Enum

# Re-export canonical sets and functions from existing symbol_utils
# noqa: F401 - these are intentional re-exports
from src.utils.symbol_utils import (  # noqa: F401
    ASIAN_SYMBOLS,
    CORRELATED_PAIRS,
    CRYPTO_BASE_SYMBOLS,
    CRYPTO_FUTURES_SYMBOLS,
    EMERGING_SYMBOLS,
    EUROPEAN_SYMBOLS,
    get_region,
    is_asian,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_us_stock,
)


class AssetType(str, Enum):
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


def is_leveraged_etf(
    symbol: str, leveraged_set: AbstractSet[str] | None = None
) -> bool:
    """Check if symbol is a leveraged ETF.

    Args:
        symbol: Trading symbol (e.g., 'SOXL', 'AAPL')
        leveraged_set: Set of leveraged ETF symbols. If None, uses default set.
                       In production, pass the set from config.yaml.
                       Accepts both Set and FrozenSet.

    Returns:
        True if symbol is a leveraged ETF
    """
    etf_set: AbstractSet[str] = (
        leveraged_set if leveraged_set is not None else DEFAULT_LEVERAGED_ETFS
    )
    return symbol.upper() in etf_set


def is_international(symbol: str) -> bool:
    """Check if symbol is international (European, Asian, or Emerging)."""
    return is_european(symbol) or is_asian(symbol) or is_emerging(symbol)


def classify_asset(
    symbol: str, leveraged_set: AbstractSet[str] | None = None
) -> AssetType:
    """Classify a symbol into its asset type.

    Priority order matches production scanning order:
    1. Crypto (checked first - '-USD' suffix is unambiguous)
    2. Leveraged ETF
    3. European
    4. Asian
    5. Emerging
    6. US Stock (default)

    Args:
        symbol: Trading symbol
        leveraged_set: Optional set of leveraged ETF symbols from config

    Returns:
        AssetType enum value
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
