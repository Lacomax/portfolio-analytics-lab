#!/usr/bin/env python3
"""
Sector Mapping - Maps symbols to their sector proxies for regime detection.

Problem: IONQ, RGTI follow SOXX, not SPY. Using SPY regime for all symbols
causes incorrect entries when sector diverges from market.

Solution: Map each symbol to its sector proxy and check BOTH global (SPY)
and sector regime before entering trades.
"""

from typing import Dict, Optional

# Sector definitions with proxy ETFs/indices
SECTOR_CONFIG = {
    # US STOCKS
    "quantum": {
        "proxy": "SOXX",  # Semiconductor ETF (quantum tracks semis)
        "symbols": ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"],
        "description": "Quantum computing (follows semiconductors)"
    },
    "semiconductors": {
        "proxy": "SOXX",
        "symbols": ["SOXL", "SOXS", "NVDA", "AMD", "SMCI"],
        "description": "Semiconductor stocks and leveraged ETFs"
    },
    "gold_miners": {
        "proxy": "GDX",  # Gold Miners ETF
        "symbols": ["JDST", "DUST", "GLD"],
        "description": "Gold miners (inverse relationship with USD)"
    },
    "biotech": {
        "proxy": "XBI",  # Biotech ETF
        "symbols": ["LABD", "LABU"],
        "description": "Biotech leveraged ETFs"
    },
    "small_cap": {
        "proxy": "IWM",  # Russell 2000 ETF
        "symbols": ["TZA"],
        "description": "Small cap (more volatile than SPY)"
    },
    "natural_gas": {
        "proxy": "UNG",  # Natural Gas ETF
        "symbols": ["BOIL"],
        "description": "Natural gas leveraged"
    },
    "fintech": {
        "proxy": "XLF",  # Financial Select ETF
        "symbols": ["HOOD", "UPST", "SOFI", "AFRM"],
        "description": "Fintech (loosely follows financials)"
    },
    "space": {
        "proxy": "IWM",  # Small cap proxy (no specific space ETF)
        "symbols": ["SPCE"],
        "description": "Space (speculative, follows risk-on)"
    },
    "crypto_stocks": {
        "proxy": "BTC-USD",  # Bitcoin as proxy
        "symbols": ["MSTR", "COIN", "MARA", "RIOT", "CLSK"],
        "description": "Crypto-related stocks (follow BTC)"
    },

    # CRYPTO (all follow BTC to some degree)
    "crypto_layer1": {
        "proxy": "BTC-USD",
        "symbols": ["BTC-USD", "ETH-USD", "SOL-USD", "ADA-USD", "AVAX-USD",
                   "DOT-USD", "ATOM-USD", "NEAR-USD", "BNB-USD", "XRP-USD",
                   "BCH-USD", "MATIC-USD"],
        "description": "Layer 1 blockchains"
    },
    "crypto_gaming": {
        "proxy": "BTC-USD",
        "symbols": ["AXS-USD", "SAND-USD", "MANA-USD", "RENDER-USD"],
        "description": "Gaming/metaverse tokens"
    },
    "crypto_defi": {
        "proxy": "BTC-USD",
        "symbols": ["AAVE-USD", "LINK-USD", "FET-USD", "UNI-USD"],
        "description": "DeFi/AI tokens"
    },
    "crypto_meme": {
        "proxy": "BTC-USD",
        "symbols": ["DOGE-USD", "SHIB-USD"],
        "description": "Meme coins (high correlation with BTC sentiment)"
    },
    "crypto_legacy": {
        "proxy": "BTC-USD",
        "symbols": ["LTC-USD", "ETC-USD"],
        "description": "Legacy altcoins"
    },

    # EUROPEAN STOCKS
    "eu_banking": {
        "proxy": "EUFN",  # iShares MSCI Europe Financials
        "symbols": ["HSBA.L", "BARC.L", "LLOY.L", "SAN.MC", "BBVA.MC",
                   "BNP.PA", "UCG.MI"],
        "description": "European banks"
    },
    "eu_defense_aerospace": {
        "proxy": "ITA",  # iShares US Aerospace & Defense (proxy)
        "symbols": ["BA.L", "RR.L"],
        "description": "European defense/aerospace"
    },
    "eu_mining": {
        "proxy": "XME",  # Metals & Mining ETF
        "symbols": ["RIO.L"],
        "description": "European mining"
    },
    "eu_telecom": {
        "proxy": "IXP",  # Global Telecom ETF
        "symbols": ["TEF.MC"],
        "description": "European telecom"
    },
    "eu_energy": {
        "proxy": "XLE",  # Energy Select ETF (proxy)
        "symbols": ["RWE.DE", "IBE.MC", "ENEL.MI"],
        "description": "European utilities/energy"
    },

    # ASIAN STOCKS
    "asia_banking": {
        "proxy": "EWS",  # Singapore ETF (proxy for Asian banks)
        "symbols": ["D05.SI", "U11.SI", "O39.SI", "8306.T"],
        "description": "Asian banks"
    },
    "asia_tech": {
        "proxy": "KWEB",  # China Internet ETF
        "symbols": ["TCS.NS", "1810.HK"],
        "description": "Asian tech"
    },
    "asia_conglomerate": {
        "proxy": "EWJ",  # Japan ETF
        "symbols": ["9984.T"],
        "description": "Japanese conglomerates"
    },
    "asia_telecom": {
        "proxy": "EWJ",
        "symbols": ["9432.T"],
        "description": "Japanese telecom"
    },
    "asia_auto_ev": {
        "proxy": "CARZ",  # Global Auto ETF
        "symbols": ["1211.HK"],
        "description": "Asian auto/EV"
    },
    "asia_industrial": {
        "proxy": "EWJ",
        "symbols": ["6861.T"],
        "description": "Japanese industrials"
    },
    "asia_delivery": {
        "proxy": "KWEB",
        "symbols": ["3690.HK"],
        "description": "Asian delivery/tech"
    },

    # EMERGING
    "emerging_mining": {
        "proxy": "EEM",  # Emerging Markets ETF
        "symbols": ["VALE"],
        "description": "Emerging market mining"
    }
}

# Build reverse lookup: symbol -> sector
_SYMBOL_TO_SECTOR: Dict[str, str] = {}
for sector, config in SECTOR_CONFIG.items():
    for symbol in config["symbols"]:
        _SYMBOL_TO_SECTOR[symbol] = sector


def get_sector(symbol: str) -> Optional[str]:
    """Get the sector name for a symbol."""
    return _SYMBOL_TO_SECTOR.get(symbol)


def get_sector_proxy(symbol: str) -> str:
    """
    Get the proxy ETF/index for a symbol's sector.

    Priority:
    1. config.yaml sector_regime_proxy (user overrides)
    2. SECTOR_CONFIG (built-in Python mapping)
    3. SPY (default fallback)
    """
    # First check config.yaml for user overrides
    try:
        from src.config import get_config
        cfg = get_config()
        proxy = cfg.get_sector_proxy(symbol)
        if proxy and proxy != "SPY":  # If config has specific mapping (not just default)
            return proxy
    except Exception:
        pass  # Config not available, use built-in mapping

    # Fall back to built-in Python mapping
    sector = get_sector(symbol)
    if sector and sector in SECTOR_CONFIG:
        return SECTOR_CONFIG[sector]["proxy"]
    return "SPY"  # Default fallback


def get_sector_info(symbol: str) -> Dict:
    """Get full sector info for a symbol."""
    sector = get_sector(symbol)
    if sector and sector in SECTOR_CONFIG:
        config = SECTOR_CONFIG[sector]
        return {
            "sector": sector,
            "proxy": config["proxy"],
            "description": config["description"],
            "peer_symbols": [s for s in config["symbols"] if s != symbol]
        }
    return {
        "sector": "general",
        "proxy": "SPY",
        "description": "General market",
        "peer_symbols": []
    }


def is_crypto(symbol: str) -> bool:
    """Check if symbol is a cryptocurrency."""
    sector = get_sector(symbol)
    if sector is not None:
        return sector.startswith("crypto")
    # Fallback: check suffix for unmapped crypto symbols
    return symbol.endswith("-USD") or symbol.endswith("-USDT")


def is_european(symbol: str) -> bool:
    """Check if symbol is a European stock."""
    sector = get_sector(symbol)
    if sector is not None:
        return sector.startswith("eu_")
    # Fallback: check suffix for unmapped European symbols
    return any(symbol.endswith(suffix) for suffix in [".L", ".MC", ".PA", ".MI", ".DE"])


def is_asian(symbol: str) -> bool:
    """Check if symbol is an Asian stock."""
    sector = get_sector(symbol)
    if sector is not None:
        return sector.startswith("asia_")
    # Fallback: check suffix for unmapped Asian symbols
    return any(symbol.endswith(suffix) for suffix in [".T", ".HK", ".SI", ".NS"])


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
    "US": "SPY",           # S&P 500 ETF
    "EU": "^STOXX50E",     # Euro Stoxx 50
    "ASIA": "^N225",       # Nikkei 225 (most liquid Asian index)
    "CRYPTO": "BTC-USD",   # Bitcoin as crypto global
}


def get_global_proxy_for_region(region: str) -> str:
    """Get the global market proxy for a region."""
    return REGIONAL_GLOBAL_PROXIES.get(region, "SPY")


def get_all_proxies() -> Dict[str, str]:
    """Get all unique sector proxies for batch fetching."""
    proxies = {}
    for sector, config in SECTOR_CONFIG.items():
        proxy = config["proxy"]
        if proxy not in proxies:
            proxies[proxy] = sector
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
    test_symbols = ["IONQ", "BTC-USD", "BA.L", "VALE", "9984.T", "D05.SI", "1810.HK", "UNKNOWN"]
    print("\nTest lookups:")
    for symbol in test_symbols:
        info = get_sector_info(symbol)
        region = get_region(symbol)
        global_proxy = get_global_proxy_for_region(region)
        print(f"  {symbol}: region={region}, global={global_proxy}, sector_proxy={info['proxy']}, sector={info['sector']}")
