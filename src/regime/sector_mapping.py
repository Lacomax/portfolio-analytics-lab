#!/usr/bin/env python3
"""
Sector Mapping - Maps symbols to their sector proxies for regime detection.

Problem: IONQ, RGTI follow SOXX, not SPY. Using SPY regime for all symbols
causes incorrect entries when sector diverges from market.

Solution: Map each symbol to its sector proxy and check BOTH global (SPY)
and sector regime before entering trades.
"""

# Canonical symbol classification functions from the single source of truth.
# sector_mapping enhances these with sector-config lookups (SECTOR_CONFIG)
# before falling back to the canonical suffix/set-based checks.
from src.utils.symbol_utils import is_asian as _base_is_asian
from src.utils.symbol_utils import is_crypto as _base_is_crypto
from src.utils.symbol_utils import is_european as _base_is_european

# Sector definitions with proxy ETFs/indices
SECTOR_CONFIG = {
    # US STOCKS
    "quantum": {
        "proxy": "SOXX",  # Semiconductor ETF (quantum tracks semis)
        "symbols": ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"],
        "description": "Quantum computing (follows semiconductors)",
    },
    "semiconductors": {
        "proxy": "SOXX",
        "symbols": ["SOXL", "SOXS", "NVDA", "AMD", "SMCI"],
        "description": "Semiconductor stocks and leveraged ETFs",
    },
    "gold_miners": {
        "proxy": "GDX",  # Gold Miners ETF
        "symbols": ["JDST", "DUST", "GLD"],
        "description": "Gold miners (inverse relationship with USD)",
    },
    "biotech": {
        "proxy": "XBI",  # Biotech ETF
        "symbols": ["LABD", "LABU"],
        "description": "Biotech leveraged ETFs",
    },
    "small_cap": {
        "proxy": "IWM",  # Russell 2000 ETF
        "symbols": ["TZA"],
        "description": "Small cap (more volatile than SPY)",
    },
    "natural_gas": {
        "proxy": "UNG",  # Natural Gas ETF
        "symbols": ["BOIL"],
        "description": "Natural gas leveraged",
    },
    "fintech": {
        "proxy": "XLF",  # Financial Select ETF
        "symbols": ["HOOD", "UPST", "SOFI", "AFRM"],
        "description": "Fintech (loosely follows financials)",
    },
    "space": {
        "proxy": "IWM",  # Small cap proxy (no specific space ETF)
        "symbols": ["SPCE"],
        "description": "Space (speculative, follows risk-on)",
    },
    "crypto_stocks": {
        "proxy": "BTC-USD",  # Bitcoin as proxy
        "symbols": ["MSTR", "COIN", "MARA", "RIOT", "CLSK"],
        "description": "Crypto-related stocks (follow BTC)",
    },
    # CRYPTO (all follow BTC to some degree)
    "crypto_layer1": {
        "proxy": "BTC-USD",
        "symbols": [
            "BTC-USD",
            "ETH-USD",
            "SOL-USD",
            "ADA-USD",
            "AVAX-USD",
            "DOT-USD",
            "ATOM-USD",
            "NEAR-USD",
            "BNB-USD",
            "XRP-USD",
            "BCH-USD",
            "MATIC-USD",
        ],
        "description": "Layer 1 blockchains",
    },
    "crypto_gaming": {
        "proxy": "BTC-USD",
        "symbols": ["AXS-USD", "SAND-USD", "MANA-USD", "RENDER-USD"],
        "description": "Gaming/metaverse tokens",
    },
    "crypto_defi": {
        "proxy": "BTC-USD",
        "symbols": ["AAVE-USD", "LINK-USD", "FET-USD", "UNI-USD"],
        "description": "DeFi/AI tokens",
    },
    "crypto_meme": {
        "proxy": "BTC-USD",
        "symbols": ["DOGE-USD", "SHIB-USD"],
        "description": "Meme coins (high correlation with BTC sentiment)",
    },
    "crypto_legacy": {
        "proxy": "BTC-USD",
        "symbols": ["LTC-USD", "ETC-USD"],
        "description": "Legacy altcoins",
    },
    # EUROPEAN STOCKS
    "eu_banking": {
        "proxy": "EUFN",  # iShares MSCI Europe Financials
        "symbols": [
            "HSBA.L",
            "BARC.L",
            "LLOY.L",
            "SAN.MC",
            "BBVA.MC",
            "BNP.PA",
            "UCG.MI",
        ],
        "description": "European banks",
    },
    "eu_defense_aerospace": {
        "proxy": "ITA",  # iShares US Aerospace & Defense (proxy)
        "symbols": ["BA.L", "RR.L"],
        "description": "European defense/aerospace",
    },
    "eu_mining": {
        "proxy": "XME",  # Metals & Mining ETF
        "symbols": ["RIO.L"],
        "description": "European mining",
    },
    "eu_telecom": {
        "proxy": "IXP",  # Global Telecom ETF
        "symbols": ["TEF.MC"],
        "description": "European telecom",
    },
    "eu_energy": {
        "proxy": "XLE",  # Energy Select ETF (proxy)
        "symbols": ["RWE.DE", "IBE.MC", "ENEL.MI"],
        "description": "European utilities/energy",
    },
    # ASIAN STOCKS
    "asia_banking": {
        "proxy": "EWS",  # Singapore ETF (proxy for Asian banks)
        "symbols": ["D05.SI", "U11.SI", "O39.SI", "8306.T"],
        "description": "Asian banks",
    },
    "asia_tech": {
        "proxy": "KWEB",  # China Internet ETF
        "symbols": ["TCS.NS", "1810.HK"],
        "description": "Asian tech",
    },
    "asia_conglomerate": {
        "proxy": "EWJ",  # Japan ETF
        "symbols": ["9984.T"],
        "description": "Japanese conglomerates",
    },
    "asia_telecom": {
        "proxy": "EWJ",
        "symbols": ["9432.T"],
        "description": "Japanese telecom",
    },
    "asia_auto_ev": {
        "proxy": "CARZ",  # Global Auto ETF
        "symbols": ["1211.HK"],
        "description": "Asian auto/EV",
    },
    "asia_industrial": {
        "proxy": "EWJ",
        "symbols": ["6861.T"],
        "description": "Japanese industrials",
    },
    "asia_delivery": {
        "proxy": "KWEB",
        "symbols": ["3690.HK"],
        "description": "Asian delivery/tech",
    },
    # EMERGING
    "emerging_mining": {
        "proxy": "EEM",  # Emerging Markets ETF
        "symbols": ["VALE"],
        "description": "Emerging market mining",
    },
}

# Build reverse lookup: symbol -> sector
_SYMBOL_TO_SECTOR: dict[str, str] = {}
for sector, config in SECTOR_CONFIG.items():
    for symbol in config["symbols"]:
        _SYMBOL_TO_SECTOR[symbol] = sector


def get_sector(symbol: str) -> str | None:
    """Get the sector name for a symbol."""
    return _SYMBOL_TO_SECTOR.get(symbol)


def get_sector_proxy(symbol: str) -> str:
    """
    Get the proxy ETF/index for a symbol's sector.

    Enhanced 3-Tier Lookup System (2026-01-21):
    1. config.yaml override (manual special cases)
    2. Built-in SECTOR_CONFIG mapping (87 symbols)
    3. Auto-mapping via yfinance (NEW - for unmapped symbols)
    4. Regional fallback (SPY/STOXX/N225/BTC)

    Args:
        symbol: Stock/crypto symbol (e.g., "NVDA", "ABBV")

    Returns:
        Sector proxy ETF symbol (e.g., "SOXX", "XLV", "SPY")

    Examples:
        >>> get_sector_proxy("IONQ")  # Built-in mapping
        'SOXX'

        >>> get_sector_proxy("NVDA")  # Auto-mapped (semiconductor)
        'SOXX'

        >>> get_sector_proxy("ABBV")  # Auto-mapped (healthcare)
        'XLV'

        >>> get_sector_proxy("MSTR")  # Config override
        'BTC-USD'
    """
    # Tier 1: config.yaml override (manual special cases)
    try:
        from src.config import get_config

        cfg = get_config()

        # Check if sector_regime is enabled
        sector_regime_cfg = cfg._raw.get("sector_regime", {})
        if not sector_regime_cfg.get("enabled", True):
            # Sector regime disabled, skip to regional fallback
            region = get_region(symbol)
            return get_global_proxy_for_region(region)

        # Check manual overrides
        overrides = sector_regime_cfg.get("overrides", {})
        if symbol in overrides:
            return overrides[symbol]  # type: ignore[no-any-return]

    except Exception as e:
        import logging

        logging.getLogger(__name__).debug(f"Config unavailable for sector_proxy: {e}")
        pass  # Config not available, continue with other tiers

    # Tier 2: Built-in SECTOR_CONFIG mapping (87 symbols)
    sector = get_sector(symbol)
    if sector and sector in SECTOR_CONFIG:
        proxy: str = SECTOR_CONFIG[sector]["proxy"]  # type: ignore[assignment]
        return proxy

    # Tier 3: Auto-map via yfinance (NEW - for unmapped symbols)
    try:
        from src.config import get_config

        cfg = get_config()
        sector_regime_cfg = cfg._raw.get("sector_regime", {})

        # Check if auto-mapping is enabled
        if sector_regime_cfg.get("auto_mapping_enabled", True):
            from src.regime.auto_sector_mapper import auto_map_sector

            auto_proxy = auto_map_sector(symbol)
            if auto_proxy:
                return auto_proxy

    except Exception as e:
        import logging

        logger = logging.getLogger(__name__)
        logger.debug(f"Auto-mapping unavailable for {symbol}: {e}")

    # Tier 4: Regional fallback (always safe)
    region = get_region(symbol)
    return get_global_proxy_for_region(region)


def get_sector_info(symbol: str) -> dict:
    """Get full sector info for a symbol."""
    sector = get_sector(symbol)
    if sector and sector in SECTOR_CONFIG:
        config = SECTOR_CONFIG[sector]
        return {
            "sector": sector,
            "proxy": config["proxy"],
            "description": config["description"],
            "peer_symbols": [s for s in config["symbols"] if s != symbol],
        }
    return {
        "sector": "general",
        "proxy": "SPY",
        "description": "General market",
        "peer_symbols": [],
    }


def is_crypto(symbol: str) -> bool:
    """Check if symbol is a cryptocurrency.

    Enhanced with sector-config lookup: if the symbol is mapped in SECTOR_CONFIG
    to a crypto sector, returns True immediately. Otherwise delegates to the
    canonical is_crypto() from src.utils.symbol_utils.
    """
    sector = get_sector(symbol)
    if sector is not None:
        return sector.startswith("crypto")
    # Fallback: canonical suffix/set check from symbol_utils
    return _base_is_crypto(symbol)


def is_european(symbol: str) -> bool:
    """Check if symbol is a European stock.

    Enhanced with sector-config lookup: if the symbol is mapped in SECTOR_CONFIG
    to a eu_ sector, returns True immediately. Otherwise delegates to the
    canonical is_european() from src.utils.symbol_utils.
    """
    sector = get_sector(symbol)
    if sector is not None:
        return sector.startswith("eu_")
    # Fallback: canonical set/suffix check from symbol_utils
    return _base_is_european(symbol)


def is_asian(symbol: str) -> bool:
    """Check if symbol is an Asian stock.

    Enhanced with sector-config lookup: if the symbol is mapped in SECTOR_CONFIG
    to an asia_ sector, returns True immediately. Otherwise delegates to the
    canonical is_asian() from src.utils.symbol_utils.
    """
    sector = get_sector(symbol)
    if sector is not None:
        return sector.startswith("asia_")
    # Fallback: canonical set/suffix check from symbol_utils
    return _base_is_asian(symbol)


def get_region(symbol: str) -> str:
    """
    Get the trading region for a symbol.

    Returns: 'US', 'EU', 'ASIA', or 'CRYPTO'
    """
    if is_crypto(symbol):
        return "CRYPTO"
    elif is_european(symbol):
        return "EU"
    elif is_asian(symbol):
        return "ASIA"
    else:
        return "US"


# Regional global indices for regime detection
REGIONAL_GLOBAL_PROXIES = {
    "US": "SPY",  # S&P 500 ETF
    "EU": "^STOXX50E",  # Euro Stoxx 50
    "ASIA": "^N225",  # Nikkei 225 (most liquid Asian index)
    "CRYPTO": "BTC-USD",  # Bitcoin as crypto global
}


def get_global_proxy_for_region(region: str) -> str:
    """Get the global market proxy for a region."""
    return REGIONAL_GLOBAL_PROXIES.get(region, "SPY")


def get_all_proxies() -> dict[str, str]:
    """Get all unique sector proxies for batch fetching."""
    proxies: dict[str, str] = {}
    for sector, config in SECTOR_CONFIG.items():
        proxy_val: str = config["proxy"]  # type: ignore[assignment]
        if proxy_val not in proxies:
            proxies[proxy_val] = sector
    return proxies


def print_sector_mapping():
    """Print the full sector mapping for debugging."""
    print("\n" + "=" * 70)
    print("SECTOR MAPPING")
    print("=" * 70)

    for sector, config in SECTOR_CONFIG.items():
        print(f"\n[{sector.upper()}]")
        print(f"  Proxy: {config['proxy']}")
        print(f"  Description: {config['description']}")
        print(f"  Symbols: {', '.join(config['symbols'])}")

    print("\n" + "=" * 70)
    print(f"Total sectors: {len(SECTOR_CONFIG)}")
    print(f"Total symbols mapped: {len(_SYMBOL_TO_SECTOR)}")
    print("=" * 70)


if __name__ == "__main__":
    print_sector_mapping()

    # Test lookups
    test_symbols = [
        "IONQ",
        "BTC-USD",
        "BA.L",
        "VALE",
        "9984.T",
        "D05.SI",
        "1810.HK",
        "UNKNOWN",
    ]
    print("\nTest lookups:")
    for symbol in test_symbols:
        info = get_sector_info(symbol)
        region = get_region(symbol)
        global_proxy = get_global_proxy_for_region(region)
        print(
            f"  {symbol}: region={region}, global={global_proxy}, sector_proxy={info['proxy']}, sector={info['sector']}"
        )
