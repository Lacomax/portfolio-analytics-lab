"""
Symbol Classification - Single Source of Truth.

Pure functions for classifying trading symbols by asset type and region.
Contains all symbol sets and classification functions with NO I/O dependencies.

No I/O, no config loading, no logging at module level. Leveraged ETF set can
be passed in or loaded lazily from config via src.utils.symbol_utils.
"""

from collections.abc import Set as AbstractSet
from enum import Enum

# =============================================================================
# CRYPTO FUTURES DETECTION
# =============================================================================

# CME Micro crypto futures — EU-available regulated derivatives
# Internal symbol format: "MET-FUT" (avoids collision with stock ticker "MET")
CRYPTO_FUTURES_SYMBOLS: set[str] = {"MET-FUT"}

# Hardcoded correlation pairs: futures <-> spot (always blocked together)
# Also covers equity index cluster and precious metals cluster.
# MUST be symmetric: if A lists B, then B must list A. Use
# validate_correlated_pairs() to verify symmetry at startup.
CORRELATED_PAIRS: dict[str, set[str]] = {
    # Crypto futures <-> spot
    "MET-FUT": {"ETH-USD"},
    "ETH-USD": {"MET-FUT"},
    # Equity index cluster (highly correlated micro futures + Russell 2000)
    "MES-FUT": {"MNQ-FUT", "M2K-FUT", "IBUS500-CFD"},
    "MNQ-FUT": {"MES-FUT", "M2K-FUT", "IBUST100-CFD"},
    "M2K-FUT": {"MES-FUT", "MNQ-FUT", "IBUS500-CFD"},
    # Precious metals cluster
    "MGC-FUT": {"SIL-FUT"},
    "SIL-FUT": {"MGC-FUT"},
    # CFD <-> Futures (same underlying index)
    "IBUS500-CFD": {"MES-FUT", "M2K-FUT"},
    "IBUST100-CFD": {"MNQ-FUT"},
    "IBDE40-CFD": {"FESX-FUT"},
    "FESX-FUT": {"IBDE40-CFD"},
}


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
                    f"{sym} <-> {partner} asymmetry: "
                    f"{sym} lists {partner} but not vice versa"
                )
    return issues


def is_crypto_futures(symbol: str) -> bool:
    """Check if symbol is a crypto futures contract."""
    return symbol.upper() in CRYPTO_FUTURES_SYMBOLS


def is_futures(symbol: str) -> bool:
    """Check if symbol is ANY futures contract (crypto or non-crypto)."""
    return symbol.upper().endswith("-FUT")


def is_forex(symbol: str) -> bool:
    """Check if symbol is a forex pair."""
    return symbol.upper().endswith("-FX")


def is_cfd_index(symbol: str) -> bool:
    """Check if symbol is a CFD index contract."""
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
    """Check if symbol is a cryptocurrency."""
    upper = symbol.upper()
    if upper.endswith("-USD"):
        return True
    return upper in CRYPTO_BASE_SYMBOLS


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
    "LLOY.L",
    "RR.L",
    "VOD.L",
    "NWG.L",
    "GLEN.L",
    "TSCO.L",
    "IAG.L",
    "HLN.L",
    "AV.L",
    "REL.L",
    "MRO.L",
    "PRU.L",
    "LGEN.L",
    "SDR.L",
    "BEZ.L",
    "MKS.L",
    "BT-A.L",
    "NG.L",
    # Spain (Madrid)
    "TEF.MC",
    "SAN.MC",
    "ITX.MC",
    "IBE.MC",
    "BBVA.MC",
    "SAB.MC",
    "CABK.MC",
    # France (Paris)
    "BNP.PA",
    "OR.PA",
    "SAN.PA",
    "TTE.PA",
    "AIR.PA",
    # Italy (Milan)
    "ENEL.MI",
    "ENI.MI",
    "UCG.MI",
    "ISP.MI",
    "TIT.MI",
    "SPM.MI",
    "STLAM.MI",
    "BMPS.MI",
    "BPE.MI",
    "A2A.MI",
    "BAMI.MI",
    "SRG.MI",
    "NEXI.MI",
    "INW.MI",
    # Germany (Frankfurt)
    "SAP.DE",
    "SIE.DE",
    "VOW3.DE",
    "BMW.DE",
    "RWE.DE",
    "EXS1.DE",
    "DTE.DE",
    "CBK.DE",
    # Netherlands (Amsterdam)
    "INGA.AS",
    "PRX.AS",
    "KPN.AS",
    "AGN.AS",
    # Switzerland
    "UBSG.SW",
    # Portugal (Lisbon)
    "BCP.LS",
    "EDP.LS",
    # Norway (Oslo)
    "NHY.OL",
    "NAS.OL",
    "ELK.OL",
    "VAR.OL",
    "AUTO.OL",
    # Greece (Athens)
    "EUROB.AT",
    "ALPHA.AT",
    # Finland (Helsinki)
    "NOKIA.HE",
}

# Asian symbols (Tokyo, Singapore, Hong Kong, India, Korea, Taiwan, China, Australia)
ASIAN_SYMBOLS: set[str] = {
    # Japan (Tokyo)
    "9432.T",
    "9984.T",
    "6758.T",
    "7203.T",
    "8306.T",
    "6861.T",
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
    "1211.HK",
    "3690.HK",
    "0020.HK",
    "2007.HK",
    "3800.HK",
    "1060.HK",
    # India
    "TCS.NS",
    "RELIANCE.NS",
    "INFY.NS",
    "HDFCBANK.NS",
    "IDEA.NS",
    # Taiwan (TWSE available on IB)
    "2409.TW",
    "2337.TW",
    "3481.TW",
    # Australia
    "FMG.AX",
}

# Emerging market symbols (Brazil, Mexico, South Africa, Argentina, Indonesia, etc.)
EMERGING_SYMBOLS: set[str] = {
    # Brazil - Local tickers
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
    "GGB",
    # Mexico - Local tickers
    "AMXL.MX",
    "WALMEX.MX",
    "FEMSAUBD.MX",
    # Mexico - US-traded ADRs
    "FMX",
    "AMX",
    "CEMEX",
    "BSMX",
    # South Africa - Local tickers
    "NPN.JO",
    "SOL.JO",
    "BTI.JO",
    "MTN.JO",
    # South Africa - US-traded ADRs
    "GOLD",
    "GFI",
    "HMY",
    "SBSW",
    "SIBANYE",
    "AU",
    # Argentina - US-traded ADRs / Local
    "GGAL",
    "YPF",
    "BMA",
    "PAM",
    "SUPV",
    "TEO",
    "LOMA",
    # Argentina - Local (.BA) — GGAL/BMA have US ADRs above
    "GGAL.BA",
    "BMA.BA",
}


def is_european(symbol: str) -> bool:
    """Check if symbol is a European stock."""
    return symbol.upper() in EUROPEAN_SYMBOLS


def is_asian(symbol: str) -> bool:
    """Check if symbol is an Asian stock."""
    return symbol.upper() in ASIAN_SYMBOLS


def is_emerging(symbol: str) -> bool:
    """Check if symbol is from an emerging market."""
    upper = symbol.upper()
    if upper in EMERGING_SYMBOLS:
        return True
    emerging_suffixes = (".SA", ".MX", ".JO", ".JK", ".BK", ".SN", ".BA")
    return any(upper.endswith(s) for s in emerging_suffixes)


def is_us_stock(symbol: str) -> bool:
    """Check if symbol is a US stock (excludes crypto, futures, forex, CFD, international)."""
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
    """Get the region for a symbol.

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


# =============================================================================
# MARKET GROUP (for per-market indicator routing)
# =============================================================================

_EUROPEAN_SUFFIXES: frozenset[str] = frozenset(
    {"L", "MC", "PA", "MI", "DE", "AS", "SW", "OL", "AT", "LS", "HE"}
)
_ASIAN_SUFFIXES: frozenset[str] = frozenset({"T", "SI", "HK", "NS", "AX", "TW"})
_EMERGING_SUFFIXES: frozenset[str] = frozenset(
    {"BA", "JO", "SA", "MX", "JK", "BK", "SN"}
)


def get_market_group(symbol: str, leveraged_set: AbstractSet[str] | None = None) -> str:
    """Classify symbol into market group for per-market indicator routing.

    Args:
        symbol: Trading symbol.
        leveraged_set: Set of leveraged ETF symbols. If None, uses default set.

    Returns one of: crypto, us_stock, european, asian, emerging,
    futures, forex, cfd, leveraged.
    """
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

    # Geographic classification by suffix
    suffix = symbol.rsplit(".", 1)[-1] if "." in symbol else ""
    if suffix in _EUROPEAN_SUFFIXES:
        return "european"
    if suffix in _ASIAN_SUFFIXES:
        return "asian"
    if suffix in _EMERGING_SUFFIXES:
        return "emerging"

    return "us_stock"


# =============================================================================
# ASSET TYPE ENUM + CLASSIFICATION
# =============================================================================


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

    Priority order matches production scanning order.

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
