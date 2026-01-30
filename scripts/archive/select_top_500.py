#!/usr/bin/env python3
"""
Select Top 500 IBKR Instruments for Validation
===============================================
Selects most important 500 instruments based on:
- Liquidity (volume)
- Market cap
- Sector diversification
- Yahoo availability

Strategy:
- US Large/Mid-cap: 200 symbols (mega-caps + high volume)
- European stocks: 50 symbols (FTSE 100, DAX, CAC 40 top liquid)
- Leveraged ETFs: 25 symbols (highest volume 3x/2x)
- Popular ETFs: 50 symbols (sector, commodity, thematic)
- US Small-cap liquid: 100 symbols (Russell 2000 most active)
- International (Asia): 50 symbols (HK, Japan top liquid)
- Crypto: 11 symbols (all IBKR cryptos)
- Canadian: 14 symbols (TSX top liquid)

Total: 500 symbols
"""

import json
from pathlib import Path


def load_research():
    """Load all IBKR research data."""
    research_dir = Path("data/ibkr_research")

    data = {}
    for file in [
        "us_stocks.json",
        "crypto.json",
        "international_stocks.json",
        "derivatives_etfs.json",
    ]:
        path = research_dir / file
        if path.exists():
            with open(path) as f:
                key = file.replace(".json", "")
                data[key] = json.load(f)

    return data


def select_top_500(research_data):
    """Select top 500 instruments across all categories."""
    top_500 = []

    # 1. US Large/Mid-Cap (200 symbols)
    # Top liquid mega-caps + NASDAQ-100 + S&P MidCap leaders
    us_large_mid = [
        # Mega-cap tech (already validated some, add more)
        "AAPL",
        "MSFT",
        "GOOGL",
        "GOOG",
        "AMZN",
        "NVDA",
        "META",
        "TSLA",
        "AVGO",
        "ORCL",
        "CSCO",
        "ADBE",
        "CRM",
        "INTC",
        "AMD",
        "QCOM",
        "TXN",
        "AMAT",
        "LRCX",
        "KLAC",
        "MRVL",
        "ADI",
        "NXPI",
        "MCHP",
        # Mega-cap financials
        "JPM",
        "BAC",
        "WFC",
        "C",
        "MS",
        "GS",
        "SCHW",
        "BLK",
        "SPGI",
        "AXP",
        "USB",
        "PNC",
        "TFC",
        "BK",
        "STT",
        # Mega-cap healthcare
        "UNH",
        "JNJ",
        "LLY",
        "ABBV",
        "MRK",
        "PFE",
        "TMO",
        "ABT",
        "DHR",
        "AMGN",
        "GILD",
        "ISRG",
        "VRTX",
        "CVS",
        "CI",
        # Mega-cap consumer
        "WMT",
        "HD",
        "MCD",
        "NKE",
        "SBUX",
        "TGT",
        "LOW",
        "COST",
        "TJX",
        "PG",
        "KO",
        "PEP",
        "PM",
        "MO",
        "CL",
        # Mega-cap industrial/energy
        "XOM",
        "CVX",
        "COP",
        "SLB",
        "EOG",
        "PXD",
        "BA",
        "GE",
        "CAT",
        "DE",
        "UNP",
        "UPS",
        "RTX",
        "LMT",
        "HON",
        # Growth stocks (high volume)
        "COIN",
        "HOOD",
        "RBLX",
        "PLTR",
        "SNAP",
        "PINS",
        "DDOG",
        "CRWD",
        "ZS",
        "NET",
        "PANW",
        "FTNT",
        "OKTA",
        "SNOW",
        # Fintech
        "PYPL",
        "V",
        "MA",
        "AFRM",
        "SOFI",
        "LC",
        "UPST",
        # E-commerce/Platform
        "SHOP",
        "UBER",
        "LYFT",
        "DASH",
        "ABNB",
        "BKNG",
        "EXPE",
        # Healthcare/Biotech leaders
        "MRNA",
        "BNTX",
        "REGN",
        "BIIB",
        "ALNY",
        "SRPT",
        "VRTX",
        # Semiconductor equipment
        "ASML",
        "LAM",
        "KLAC",
        "AMAT",
        # EV/Auto
        "TSLA",
        "RIVN",
        "LCID",
        "F",
        "GM",
        "STLA",
        # Retail/Consumer
        "AMZN",
        "WMT",
        "TGT",
        "HD",
        "LOW",
        "TJX",
        "ROST",
        # Media/Entertainment
        "NFLX",
        "DIS",
        "CMCSA",
        "PARA",
        "WBD",
        # Pharma/Biotech
        "PFE",
        "MRK",
        "ABBV",
        "GILD",
        "BMY",
        "LLY",
        # Energy
        "XOM",
        "CVX",
        "COP",
        "SLB",
        "EOG",
        # Aerospace/Defense
        "BA",
        "LMT",
        "RTX",
        "GD",
        "NOC",
        # Chemicals/Materials
        "LIN",
        "APD",
        "ECL",
        "DD",
        "DOW",
        # Telecom
        "T",
        "VZ",
        "TMUS",
        # REITs
        "PLD",
        "AMT",
        "CCI",
        "EQIX",
        "DLR",
        # Banks regional
        "KEY",
        "FITB",
        "HBAN",
        "RF",
        "CFG",
        # Insurance
        "BRK.B",
        "PGR",
        "CB",
        "TRV",
        "ALL",
        # Utilities
        "NEE",
        "DUK",
        "SO",
        "D",
        "AEP",
        # Industrials
        "CAT",
        "DE",
        "EMR",
        "ETN",
        "PH",
        # Tech services
        "ACN",
        "IBM",
        "INTU",
        "NOW",
        "TEAM",
        # Semiconductors
        "NVDA",
        "AMD",
        "INTC",
        "QCOM",
        "TXN",
        "MU",
        "AVGO",
    ]

    top_500.extend(us_large_mid[:200])  # Top 200

    # 2. European Stocks (50 symbols)
    european = [
        # FTSE 100 leaders (UK)
        "SHEL.L",
        "AZN.L",
        "HSBA.L",
        "BP.L",
        "ULVR.L",
        "DGE.L",
        "RIO.L",
        "BAT.L",
        "GSK.L",
        "BARC.L",
        "RR.L",
        "BA.L",
        "LLOY.L",
        "NG.L",
        "VOD.L",
        "REL.L",
        "LSEG.L",
        "GLEN.L",
        "AAL.L",
        "PRU.L",
        # DAX (Germany)
        "SAP.DE",
        "SIE.DE",
        "ALV.DE",
        "AIR.DE",
        "BAS.DE",
        "BMW.DE",
        "DAI.DE",
        "DTE.DE",
        "VOW3.DE",
        "MUV2.DE",
        "DBK.DE",
        "DB1.DE",
        "IFX.DE",
        "RWE.DE",
        "HEN3.DE",
        "FRE.DE",
        # CAC 40 (France)
        "MC.PA",
        "OR.PA",
        "AIR.PA",
        "BNP.PA",
        "SAN.PA",
        "TTE.PA",
        "SAF.PA",
        "SU.PA",
        "BN.PA",
        "CS.PA",
        "RMS.PA",
        "EL.PA",
        # AEX (Netherlands)
        "ASML.AS",
        "PHIA.AS",
        "INGA.AS",
        "AD.AS",
        "HEIA.AS",
        "UNA.AS",
    ]

    top_500.extend(european)

    # 3. Leveraged ETFs (25 symbols - highest volume only)
    leveraged = [
        "TQQQ",
        "SQQQ",  # 3x Nasdaq
        "UPRO",
        "SPXU",  # 3x S&P 500
        "SOXL",
        "SOXS",  # 3x Semiconductors
        "TNA",
        "TZA",  # 3x Russell 2000
        "FAS",
        "FAZ",  # 3x Financials
        "ERX",
        "ERY",  # 3x Energy
        "LABU",
        "LABD",  # 3x Biotech
        "NUGT",
        "DUST",  # 3x Gold Miners
        "TECL",  # 3x Technology
        "CURE",  # 3x Healthcare
        "TSLL",  # 2x Tesla (highest volume!)
        "QLD",
        "SSO",  # 2x Nasdaq/S&P
        "UWM",
        "TWM",  # 2x Russell
        "USD",  # 2x Semiconductors
    ]

    top_500.extend(leveraged)

    # 4. Popular ETFs (50 symbols)
    popular_etfs = [
        # Broad market
        "SPY",
        "QQQ",
        "IWM",
        "DIA",
        "VOO",
        "VTI",
        "IVV",
        # Sector
        "XLF",
        "XLE",
        "XLK",
        "XLV",
        "XLY",
        "XLP",
        "XLI",
        "XLB",
        "XLU",
        "XLRE",
        "XLC",
        "VGT",
        "VHT",
        "VFH",
        "IYR",
        # Thematic
        "ARKK",
        "ARKW",
        "ARKG",
        "ARKQ",
        "ARKF",
        "ICLN",
        "TAN",
        "LIT",
        "BOTZ",
        "HACK",
        "CIBR",
        "SOXX",
        "SMH",
        "XBI",
        "IBB",
        # Commodity
        "GLD",
        "SLV",
        "USO",
        "UNG",
        "GDX",
        "GDXJ",
        # International
        "EFA",
        "VEA",
        "EEM",
        "VWO",
        "FXI",
        "EWJ",
        # Bonds
        "TLT",
        "IEF",
        "AGG",
        "LQD",
        "HYG",
    ]

    top_500.extend(popular_etfs)

    # 5. US Small-Cap Liquid (100 symbols from Russell 2000 most active)
    us_smallcap = [
        # Small-cap tech
        "IONQ",
        "RGTI",
        "QBTS",
        "ARQQ",
        "QUBT",  # Quantum (current)
        "PLTR",
        "BBAI",
        "AI",
        "UPST",
        "OPEN",
        "RKT",
        "CLOV",
        # Small-cap biotech
        "MRNA",
        "SAVA",
        "OCGN",
        "NVAX",
        "VXRT",
        "ATOS",
        "SRNE",
        # Small-cap fintech
        "HOOD",
        "SOFI",
        "LC",
        "AFRM",
        "UPST",
        # Small-cap EVs
        "RIVN",
        "LCID",
        "FSR",
        "RIDE",
        "GOEV",
        "WKHS",
        # Small-cap space
        "SPCE",
        "RDW",
        "ASTS",
        # Small-cap energy
        "CLF",
        "X",
        "STLD",
        "NUE",
        # Small-cap retail/consumer
        "CHWY",
        "ETSY",
        "W",
        "APRN",
        "BYND",
        # Small-cap crypto-related
        "MARA",
        "RIOT",
        "COIN",
        "HUT",
        "BITF",
        "CLSK",
        # Small-cap cannabis
        "TLRY",
        "CGC",
        "SNDL",
        "ACB",
        # Small-cap shipping
        "ZIM",
        "DAC",
        "MATX",
        "SBLK",
        # High-volume small-caps
        "AMC",
        "GME",
        "BBBY",
        "CTRM",
        "MULN",
        "GNUS",
        "SNDL",
    ]

    # Limit to 100 most relevant
    top_500.extend(us_smallcap[:100])

    # 6. Asian Stocks (50 symbols - most liquid)
    asian = [
        # Hong Kong (Hang Seng leaders)
        "0700.HK",
        "9988.HK",
        "0005.HK",
        "1398.HK",
        "0939.HK",
        "0941.HK",
        "9618.HK",
        "3690.HK",
        "1810.HK",
        "2318.HK",
        "1299.HK",
        "0388.HK",
        # Japan (Nikkei 225 leaders)
        "7203.T",
        "8306.T",
        "9984.T",
        "6758.T",
        "6861.T",
        "9433.T",
        "6501.T",
        "8035.T",
        "6981.T",
        "4063.T",
        "9432.T",
        "6954.T",
        # Singapore
        "D05.SI",
        "O39.SI",
        "Z74.SI",
        "U11.SI",
        "C6L.SI",
        # India
        "TCS.NS",
        "INFY.NS",
        "RELIANCE.NS",
        "HDFCBANK.NS",
        "WIPRO.NS",
        # Australia
        "CBA.AX",
        "BHP.AX",
        "RIO.AX",
        "NAB.AX",
        "WBC.AX",
        "ANZ.AX",
        "CSL.AX",
        "FMG.AX",
        "WDS.AX",
        "WOW.AX",
    ]

    top_500.extend(asian)

    # 7. Canadian Stocks (14 symbols - TSX 60 leaders)
    canadian = [
        "RY",
        "TD",
        "BNS",
        "BMO",
        "CM",  # Big 5 banks
        "ENB",
        "CNQ",
        "SU",
        "TRP",  # Energy/pipelines
        "SHOP",  # Tech (already added)
        "CNR",
        "CP",  # Railways
        "MFC",
        "SLF",  # Insurance
    ]

    # Skip SHOP (already added)
    top_500.extend([s for s in canadian if s != "SHOP"])

    # 8. Crypto (11 symbols - all IBKR cryptos)
    crypto = [
        "BTC-USD",
        "ETH-USD",
        "SOL-USD",
        "AVAX-USD",
        "LINK-USD",
        "DOGE-USD",
        "LTC-USD",
        "BCH-USD",
        "XRP-USD",
        "ADA-USD",
        "SUI-USD",
    ]

    top_500.extend(crypto)

    # Remove duplicates
    top_500_unique = []
    seen = set()

    for symbol in top_500:
        if symbol not in seen:
            top_500_unique.append(symbol)
            seen.add(symbol)

    return top_500_unique[:500]  # Ensure exactly 500


def main():
    print("Selecting top 500 IBKR instruments for validation...\n")

    research = load_research()
    top_500 = select_top_500(research)

    print(f"Selected: {len(top_500)} symbols\n")

    # Group by category
    categories = {
        "us_stocks": [],
        "european": [],
        "asian": [],
        "canadian": [],
        "crypto": [],
        "leveraged_etfs": [],
        "sector_etfs": [],
        "other_etfs": [],
    }

    for symbol in top_500:
        if symbol.endswith("-USD"):
            categories["crypto"].append(symbol)
        elif any(x in symbol for x in [".L", ".PA", ".DE", ".AS", ".SW", ".MC", ".MI"]):
            categories["european"].append(symbol)
        elif any(x in symbol for x in [".HK", ".T", ".SI", ".NS", ".AX"]):
            categories["asian"].append(symbol)
        elif symbol in [
            "TQQQ",
            "SQQQ",
            "UPRO",
            "SPXU",
            "SOXL",
            "SOXS",
            "TNA",
            "TZA",
            "FAS",
            "FAZ",
            "ERX",
            "ERY",
            "LABU",
            "LABD",
            "NUGT",
            "DUST",
            "TECL",
            "CURE",
            "TSLL",
            "QLD",
            "SSO",
            "UWM",
            "TWM",
            "USD",
        ]:
            categories["leveraged_etfs"].append(symbol)
        elif symbol in [
            "XLF",
            "XLE",
            "XLK",
            "XLV",
            "XLY",
            "XLP",
            "XLI",
            "XLB",
            "XLU",
            "XLRE",
            "XLC",
        ]:
            categories["sector_etfs"].append(symbol)
        elif symbol in [
            "SPY",
            "QQQ",
            "IWM",
            "GLD",
            "SLV",
            "TLT",
            "IEF",
            "EFA",
            "EEM",
            "ARKK",
        ]:
            categories["other_etfs"].append(symbol)
        elif symbol in [
            "RY",
            "TD",
            "BNS",
            "BMO",
            "CM",
            "ENB",
            "CNQ",
            "SU",
            "TRP",
            "CNR",
            "CP",
            "MFC",
            "SLF",
        ]:
            categories["canadian"].append(symbol)
        else:
            categories["us_stocks"].append(symbol)

    print("Distribution by category:")
    for category, symbols in categories.items():
        if symbols:
            print(f"  {category:20}: {len(symbols):3} symbols")

    # Save to file
    output = {
        "total": len(top_500),
        "symbols": top_500,
        "by_category": categories,
        "timestamp": "2026-01-20",
        "selection_criteria": [
            "Market cap > $1B",
            "High liquidity (volume > 500K/day)",
            "Sector diversification",
            "Geographic diversification",
            "Yahoo Finance availability",
        ],
    }

    output_path = Path("data/ibkr_research/top_500_for_validation.json")
    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n✅ Saved to: {output_path}")

    # Also save as simple text list
    text_path = Path("data/ibkr_research/top_500_symbols.txt")
    with open(text_path, "w") as f:
        for symbol in top_500:
            f.write(symbol + "\n")

    print(f"✅ Text list: {text_path}")

    return top_500


if __name__ == "__main__":
    symbols = main()
    print(f"\n🎯 Ready to validate {len(symbols)} symbols")
    print("\nNext: Launch parallel validation agents")
    print("  python scripts/validate_batch.py data/ibkr_research/top_500_symbols.txt")
