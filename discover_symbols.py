#!/usr/bin/env python3
"""
Universal Symbol Discovery
==========================
Consolidated script to discover profitable symbols across ALL sectors.
Replaces 51 individual discover_*.py scripts.

Usage:
    python discover_symbols.py                    # Quick scan (50 symbols)
    python discover_symbols.py --full             # Full scan (200+ symbols)
    python discover_symbols.py --sector tech      # Specific sector
    python discover_symbols.py --top 20           # Show top 20 results
    python discover_symbols.py --daemon           # Run every hour continuously
    python discover_symbols.py --history          # Show discovery history
"""

import sys
import argparse
import sqlite3
import json
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import pandas as pd
    import numpy as np
    import yfinance as yf
except ImportError:
    print("Error: pandas, numpy, yfinance required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

# Database for tracking discovery results
DB_PATH = Path(__file__).parent / "data" / "discovery.db"
WATCHLIST_PATH = Path(__file__).parent / "data" / "validated_watchlist.json"

from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# ALL SECTORS - Consolidated from 51 discovery scripts
# =============================================================================
SECTORS = {
    # Technology
    'tech': [
        'AMD', 'INTC', 'MU', 'MRVL', 'QCOM', 'AVGO', 'TXN',  # Semiconductors
        'CRM', 'SNOW', 'DDOG', 'NET', 'ZS', 'CRWD', 'PANW',  # Cloud/Security
        'PLTR', 'PATH', 'AI', 'BBAI',  # AI
        'ROKU', 'SNAP', 'PINS', 'SPOT', 'U', 'RBLX',  # Consumer Tech
    ],

    # Crypto & Blockchain
    'crypto': [
        'COIN', 'MARA', 'RIOT', 'CLSK', 'HUT', 'BITF', 'HIVE',  # BTC Miners
        'MSTR', 'SQ', 'PYPL',  # Crypto exposure
    ],

    # Quantum Computing
    'quantum': [
        'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',
    ],

    # EV & Clean Energy
    'ev_clean': [
        'TSLA', 'RIVN', 'LCID', 'NIO', 'XPEV', 'LI',  # EVs
        'PLUG', 'FCEL', 'BE', 'BLDP', 'CHPT', 'BLNK',  # Clean Energy
        'ENPH', 'SEDG', 'RUN', 'NOVA',  # Solar
    ],

    # Biotech & Healthcare
    'biotech': [
        'MRNA', 'BNTX', 'NVAX', 'SAVA', 'SGEN', 'EXAS',
        'CRSP', 'EDIT', 'NTLA', 'BEAM',  # Gene editing
        'ARKG', 'XBI',  # ETFs
    ],

    # Financials
    'financials': [
        'SOFI', 'UPST', 'AFRM', 'HOOD', 'LC',  # Fintech
        'JPM', 'BAC', 'WFC', 'C', 'GS', 'MS',  # Banks
        'V', 'MA', 'AXP',  # Payments
    ],

    # Retail & Consumer
    'retail': [
        'AMZN', 'WMT', 'TGT', 'COST', 'HD', 'LOW',
        'NKE', 'LULU', 'GPS', 'ANF',
        'SBUX', 'MCD', 'CMG', 'DPZ',
    ],

    # Aerospace & Defense
    'aerospace': [
        'BA', 'LMT', 'RTX', 'NOC', 'GD', 'HII',
        'RKLB', 'SPCE', 'ASTR', 'RDW',  # Space
    ],

    # Leveraged ETFs (High volatility = more signals)
    'leveraged': [
        'TQQQ', 'SQQQ', 'SOXL', 'SOXS', 'LABU', 'LABD',
        'SPXL', 'SPXS', 'TNA', 'TZA', 'FNGU', 'FNGD',
        'NUGT', 'DUST', 'JNUG', 'JDST',
    ],

    # Commodities & Energy
    'commodities': [
        'XOM', 'CVX', 'OXY', 'COP', 'SLB', 'HAL',
        'GLD', 'SLV', 'GDX', 'GDXJ',
        'USO', 'UNG', 'WEAT', 'CORN',
    ],

    # High Beta / Meme Stocks
    'high_beta': [
        'GME', 'AMC', 'BBBY', 'BB', 'NOK', 'WISH',
        'CLOV', 'WKHS', 'RIDE', 'GOEV',
    ],

    # SPACs & Special Situations
    'spacs': [
        'DWAC', 'NKLA', 'QS', 'HYLN', 'LAZR', 'VLDR',
        'ASTS', 'ORGN', 'DNA',
    ],

    # International ADRs (US-listed)
    'international': [
        'BABA', 'JD', 'PDD', 'BIDU', 'TME', 'NIO', 'XPEV', 'LI',  # China
        'TSM', 'ASML', 'SAP', 'TM', 'SONY', 'SNE',  # Tech Giants
    ],

    # Crypto tokens (Yahoo format)
    'crypto_tokens': [
        'BTC-USD', 'ETH-USD', 'SOL-USD', 'XRP-USD', 'ADA-USD',
        'DOGE-USD', 'AVAX-USD', 'LINK-USD', 'DOT-USD', 'ATOM-USD',
        'LTC-USD', 'SHIB-USD', 'AAVE-USD', 'UNI-USD', 'MATIC-USD',
    ],

    # ==========================================================================
    # EUROPEAN MARKETS (Yahoo format: symbol.exchange)
    # ==========================================================================
    'europe_dax': [  # Germany DAX
        'SAP.DE', 'SIE.DE', 'ALV.DE', 'DTE.DE', 'BAS.DE',  # DAX blue chips
        'BMW.DE', 'VOW3.DE', 'MBG.DE', 'ADS.DE', 'MRK.DE',  # Autos & Pharma
        'DBK.DE', 'IFX.DE', 'RWE.DE', 'DPW.DE', 'HEN3.DE',  # Banks & Industrial
    ],
    'europe_cac': [  # France CAC40
        'MC.PA', 'OR.PA', 'SAN.PA', 'AIR.PA', 'TTE.PA',  # Luxury & Energy
        'BNP.PA', 'SU.PA', 'AI.PA', 'CS.PA', 'DG.PA',  # Banks & Industrial
        'ENGI.PA', 'VIV.PA', 'CAP.PA', 'ORA.PA', 'KER.PA',  # Utilities & Telecom
    ],
    'europe_ftse': [  # UK FTSE100
        'SHEL.L', 'AZN.L', 'HSBA.L', 'ULVR.L', 'BP.L',  # Blue chips
        'GSK.L', 'RIO.L', 'BATS.L', 'DGE.L', 'LLOY.L',  # Mining & Banks
        'VOD.L', 'BARC.L', 'NG.L', 'BT-A.L', 'TSCO.L',  # Telecom & Retail
    ],
    'europe_other': [  # Other European
        'NESN.SW', 'NOVN.SW', 'ROG.SW',  # Swiss
        'ASML.AS', 'INGA.AS', 'PHIA.AS',  # Netherlands
        'SAN.MC', 'IBE.MC', 'ITX.MC',  # Spain
        'ENEL.MI', 'ISP.MI', 'ENI.MI',  # Italy
    ],

    # ==========================================================================
    # ASIAN MARKETS
    # ==========================================================================
    'asia_japan': [  # Japan (via Yahoo .T suffix)
        '7203.T', '6758.T', '9984.T', '6861.T', '8306.T',  # Toyota, Sony, Softbank
        '7267.T', '6902.T', '6501.T', '4502.T', '7751.T',  # Honda, Denso, Hitachi
    ],
    'asia_hongkong': [  # Hong Kong (.HK)
        '0700.HK', '9988.HK', '0005.HK', '1299.HK', '2318.HK',  # Tencent, Alibaba
        '0941.HK', '0883.HK', '1398.HK', '0388.HK', '0016.HK',  # China Mobile, CNOOC
    ],
    'asia_korea': [  # Korea ETFs (direct Korean stocks harder to access)
        'EWY',  # iShares MSCI South Korea ETF
    ],
    'asia_india': [  # India ETFs
        'INDA', 'SMIN', 'EPI',  # India ETFs
    ],
    'asia_etfs': [  # Broad Asia exposure
        'EWJ', 'EWT', 'EWH', 'EWS', 'EWM',  # Japan, Taiwan, HK, Singapore, Malaysia
        'FXI', 'MCHI', 'KWEB', 'CQQQ',  # China focused
        'VWO', 'EEM', 'IEMG',  # Emerging markets
    ],

    # ==========================================================================
    # FOREX (Currency pairs via Yahoo)
    # ==========================================================================
    'forex_majors': [
        'EURUSD=X', 'GBPUSD=X', 'USDJPY=X', 'USDCHF=X',  # Major pairs
        'AUDUSD=X', 'USDCAD=X', 'NZDUSD=X',  # Commodity currencies
    ],
    'forex_crosses': [
        'EURGBP=X', 'EURJPY=X', 'GBPJPY=X', 'EURCHF=X',  # Euro crosses
        'AUDJPY=X', 'CADJPY=X', 'NZDJPY=X',  # Yen crosses
    ],
    'forex_emerging': [
        'USDMXN=X', 'USDZAR=X', 'USDTRY=X', 'USDBRL=X',  # EM currencies
        'USDCNH=X', 'USDINR=X', 'USDSGD=X',  # Asian currencies
    ],

    # ==========================================================================
    # ADDITIONAL GLOBAL ETFs
    # ==========================================================================
    'global_etfs': [
        'VEU', 'VXUS', 'VT',  # Total international
        'EFA', 'IEFA', 'VEA',  # Developed markets ex-US
        'ACWI', 'ACWX',  # All country world
        'FM', 'EMQQ',  # Frontier & EM tech
    ],

    # ==========================================================================
    # AUSTRALIA (ASX)
    # ==========================================================================
    'australia': [
        'BHP.AX', 'CBA.AX', 'CSL.AX', 'NAB.AX', 'WBC.AX',  # Big banks & miners
        'ANZ.AX', 'WES.AX', 'MQG.AX', 'WOW.AX', 'RIO.AX',  # Financials & retail
        'FMG.AX', 'TLS.AX', 'WPL.AX', 'NCM.AX', 'STO.AX',  # Mining & energy
    ],

    # ==========================================================================
    # CANADA (TSX)
    # ==========================================================================
    'canada': [
        'TD.TO', 'RY.TO', 'BNS.TO', 'BMO.TO', 'CM.TO',  # Big 5 banks
        'ENB.TO', 'CNR.TO', 'CP.TO', 'SU.TO', 'CNQ.TO',  # Energy & rail
        'SHOP.TO', 'BCE.TO', 'T.TO', 'ABX.TO', 'NTR.TO',  # Tech, telecom, mining
    ],

    # ==========================================================================
    # BRAZIL (Bovespa)
    # ==========================================================================
    'brazil': [
        'VALE3.SA', 'PETR4.SA', 'ITUB4.SA', 'BBDC4.SA', 'ABEV3.SA',  # Blue chips
        'B3SA3.SA', 'WEGE3.SA', 'RENT3.SA', 'MGLU3.SA', 'LREN3.SA',  # Growth
    ],

    # ==========================================================================
    # KOREA (KOSPI)
    # ==========================================================================
    'korea': [
        '005930.KS', '000660.KS', '035420.KS', '005380.KS', '051910.KS',  # Samsung, SK, Naver
        '006400.KS', '035720.KS', '068270.KS', '028260.KS', '003550.KS',  # Samsung SDI, Kakao
    ],

    # ==========================================================================
    # TAIWAN (TWSE)
    # ==========================================================================
    'taiwan': [
        '2330.TW', '2317.TW', '2454.TW', '2412.TW', '2882.TW',  # TSMC, Hon Hai, MediaTek
        '1303.TW', '2881.TW', '2308.TW', '3711.TW', '2303.TW',  # More tech & finance
    ],

    # ==========================================================================
    # SINGAPORE (SGX)
    # ==========================================================================
    'singapore': [
        'D05.SI', 'O39.SI', 'U11.SI', 'Z74.SI', 'C6L.SI',  # DBS, OCBC, UOB, SingTel
        'BN4.SI', 'S68.SI', 'C52.SI', 'A17U.SI', 'N2IU.SI',  # Keppel, SGX, ComfortDelGro
    ],

    # ==========================================================================
    # NORDIC (Sweden, Norway, Denmark, Finland)
    # ==========================================================================
    'nordic': [
        'VOLV-B.ST', 'ERIC-B.ST', 'ATCO-A.ST', 'SAND.ST', 'ABB.ST',  # Sweden
        'EQNR.OL', 'DNB.OL', 'TEL.OL', 'MOWI.OL', 'SALM.OL',  # Norway
        'NOVO-B.CO', 'MAERSK-B.CO', 'CARL-B.CO', 'DSV.CO', 'VWS.CO',  # Denmark
        'NOKIA.HE', 'SAMPO.HE', 'FORTUM.HE', 'UPM.HE', 'NESTE.HE',  # Finland
    ],

    # ==========================================================================
    # INDIA (NSE)
    # ==========================================================================
    'india': [
        'RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS', 'INFY.NS', 'ICICIBANK.NS',  # Big caps
        'HINDUNILVR.NS', 'ITC.NS', 'SBIN.NS', 'BHARTIARTL.NS', 'BAJFINANCE.NS',
        'WIPRO.NS', 'ASIANPAINT.NS', 'MARUTI.NS', 'AXISBANK.NS', 'LT.NS',
    ],

    # ==========================================================================
    # BONDS & FIXED INCOME
    # ==========================================================================
    'bonds': [
        'TLT', 'TLH', 'IEF', 'SHY', 'BND',  # Treasury bonds
        'LQD', 'HYG', 'JNK', 'EMB', 'BNDX',  # Corporate & EM bonds
        'TIPS', 'VTIP', 'SCHP', 'STIP',  # Inflation-protected
    ],

    # ==========================================================================
    # REITs (Real Estate)
    # ==========================================================================
    'reits': [
        'VNQ', 'IYR', 'XLRE', 'SCHH', 'RWR',  # Broad REITs
        'O', 'AMT', 'PLD', 'CCI', 'EQIX',  # Individual REITs
        'SPG', 'DLR', 'WELL', 'ARE', 'AVB',  # More REITs
    ],

    # ==========================================================================
    # MORE COMMODITIES & FUTURES ETFs
    # ==========================================================================
    'more_commodities': [
        'DBC', 'GSG', 'PDBC', 'COMT',  # Broad commodities
        'DBA', 'COW', 'SOYB', 'JO',  # Agriculture
        'URA', 'PALL', 'PPLT', 'CPER',  # Uranium, palladium, platinum, copper
    ],
}

# Quick scan - most promising sectors
QUICK_SYMBOLS = (
    SECTORS['quantum'] +
    SECTORS['leveraged'][:8] +
    SECTORS['crypto'][:5] +
    SECTORS['ev_clean'][:6] +
    SECTORS['high_beta'][:5] +
    SECTORS['crypto_tokens'][:8]
)


import time as time_module

# =============================================================================
# DATABASE FUNCTIONS - Track discovery results over time
# =============================================================================

def init_db():
    """Initialize the discovery database."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Discovery runs table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS discovery_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            symbols_scanned INTEGER,
            perfect_count INTEGER,
            excellent_count INTEGER,
            good_count INTEGER
        )
    ''')

    # Discovery results table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS discovery_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER,
            symbol TEXT NOT NULL,
            rating TEXT NOT NULL,
            win_rate REAL,
            alpha REAL,
            profit_factor REAL,
            trades INTEGER,
            buy_hold REAL,
            FOREIGN KEY (run_id) REFERENCES discovery_runs(id)
        )
    ''')

    # Validated symbols table (symbols that have been PERFECT/EXCELLENT multiple times)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS validated_symbols (
            symbol TEXT PRIMARY KEY,
            first_seen TEXT,
            last_seen TEXT,
            times_perfect INTEGER DEFAULT 0,
            times_excellent INTEGER DEFAULT 0,
            times_good INTEGER DEFAULT 0,
            times_poor INTEGER DEFAULT 0,
            avg_win_rate REAL,
            avg_alpha REAL,
            status TEXT DEFAULT 'WATCH'
        )
    ''')

    conn.commit()
    conn.close()


def save_discovery_results(results: list) -> int:
    """Save discovery results to database. Returns run_id."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Count by rating
    perfect = len([r for r in results if r.get('rating') == 'PERFECT'])
    excellent = len([r for r in results if r.get('rating') == 'EXCELLENT'])
    good = len([r for r in results if r.get('rating') == 'GOOD'])

    # Create run record
    cursor.execute('''
        INSERT INTO discovery_runs (timestamp, symbols_scanned, perfect_count, excellent_count, good_count)
        VALUES (?, ?, ?, ?, ?)
    ''', (datetime.now().isoformat(), len(results), perfect, excellent, good))

    run_id = cursor.lastrowid

    # Save individual results
    for r in results:
        cursor.execute('''
            INSERT INTO discovery_results (run_id, symbol, rating, win_rate, alpha, profit_factor, trades, buy_hold)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (run_id, r['symbol'], r['rating'], r['win_rate'], r['alpha'],
              r['profit_factor'], r['trades'], r['buy_hold']))

        # Update validated symbols
        cursor.execute('SELECT * FROM validated_symbols WHERE symbol = ?', (r['symbol'],))
        existing = cursor.fetchone()

        if existing:
            # Update existing - map ACCEPTABLE to POOR column
            rating_map = {'PERFECT': 'times_perfect', 'EXCELLENT': 'times_excellent',
                          'GOOD': 'times_good', 'ACCEPTABLE': 'times_poor', 'POOR': 'times_poor'}
            update_field = rating_map.get(r['rating'], 'times_poor')
            cursor.execute(f'''
                UPDATE validated_symbols
                SET last_seen = ?,
                    {update_field} = {update_field} + 1,
                    avg_win_rate = (avg_win_rate + ?) / 2,
                    avg_alpha = (avg_alpha + ?) / 2
                WHERE symbol = ?
            ''', (datetime.now().isoformat(), r['win_rate'], r['alpha'], r['symbol']))
        else:
            # Insert new
            cursor.execute('''
                INSERT INTO validated_symbols (symbol, first_seen, last_seen, avg_win_rate, avg_alpha,
                    times_perfect, times_excellent, times_good, times_poor)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (r['symbol'], datetime.now().isoformat(), datetime.now().isoformat(),
                  r['win_rate'], r['alpha'],
                  1 if r['rating'] == 'PERFECT' else 0,
                  1 if r['rating'] == 'EXCELLENT' else 0,
                  1 if r['rating'] == 'GOOD' else 0,
                  1 if r['rating'] in ['POOR', 'ACCEPTABLE'] else 0))

    conn.commit()
    conn.close()
    return run_id


def get_previous_results() -> dict:
    """Get results from the previous run for comparison."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Get the most recent run
        cursor.execute('SELECT id FROM discovery_runs ORDER BY id DESC LIMIT 1')
        row = cursor.fetchone()
        if not row:
            conn.close()
            return {}

        run_id = row[0]

        # Get results from that run
        cursor.execute('SELECT symbol, rating, win_rate, alpha FROM discovery_results WHERE run_id = ?', (run_id,))
        results = {row[0]: {'rating': row[1], 'win_rate': row[2], 'alpha': row[3]} for row in cursor.fetchall()}

        conn.close()
        return results
    except Exception:
        return {}


def get_validated_symbols(min_times: int = 2) -> list:
    """Get symbols that have been PERFECT or EXCELLENT multiple times."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute('''
            SELECT symbol, times_perfect, times_excellent, avg_win_rate, avg_alpha, first_seen, last_seen
            FROM validated_symbols
            WHERE times_perfect + times_excellent >= ?
            ORDER BY avg_alpha DESC
        ''', (min_times,))

        results = cursor.fetchall()
        conn.close()
        return results
    except Exception:
        return []


def update_trader_watchlist(results: list, min_rating: str = 'ACCEPTABLE') -> dict:
    """
    Update the trader's watchlist with discovered symbols.
    Returns dict with added/removed symbols.

    min_rating options:
    - 'PERFECT': Only PERFECT symbols
    - 'EXCELLENT': PERFECT + EXCELLENT
    - 'GOOD': PERFECT + EXCELLENT + GOOD
    - 'ACCEPTABLE': All except POOR (default)
    """
    # Load existing watchlist
    existing = {'crypto': [], 'us_stocks': [], 'us_etfs': [], 'validated': []}
    if WATCHLIST_PATH.exists():
        try:
            with open(WATCHLIST_PATH, 'r') as f:
                existing = json.load(f)
        except Exception:
            pass

    # Get symbols that meet criteria (exclude only POOR)
    rating_hierarchy = {
        'PERFECT': ['PERFECT'],
        'EXCELLENT': ['PERFECT', 'EXCELLENT'],
        'GOOD': ['PERFECT', 'EXCELLENT', 'GOOD'],
        'ACCEPTABLE': ['PERFECT', 'EXCELLENT', 'GOOD', 'ACCEPTABLE'],  # Exclude only POOR
    }
    acceptable_ratings = rating_hierarchy.get(min_rating, ['PERFECT', 'EXCELLENT', 'GOOD', 'ACCEPTABLE'])
    new_symbols = [r for r in results if r['rating'] in acceptable_ratings]

    # Categorize symbols by market
    crypto_symbols = []
    us_stocks = []
    us_etfs = []
    europe_stocks = []
    asia_stocks = []
    forex_pairs = []

    # ETF list for classification
    etf_list = [
        # Leveraged
        'TQQQ', 'SQQQ', 'SOXL', 'SOXS', 'LABU', 'LABD', 'SPXL', 'SPXS',
        'TNA', 'TZA', 'FNGU', 'FNGD', 'NUGT', 'DUST', 'JNUG', 'JDST',
        # US Index & Sector
        'SPY', 'QQQ', 'IWM', 'XLF', 'XLE', 'XLK', 'XLRE',
        # Commodities
        'GLD', 'SLV', 'USO', 'UNG', 'DBC', 'GSG', 'PDBC', 'COMT',
        'DBA', 'COW', 'SOYB', 'JO', 'URA', 'PALL', 'PPLT', 'CPER', 'WEAT', 'CORN',
        # Country & Region
        'EWY', 'INDA', 'SMIN', 'EPI', 'EWJ', 'EWT', 'EWH', 'EWS', 'EWM',
        'FXI', 'MCHI', 'KWEB', 'CQQQ', 'VWO', 'EEM', 'IEMG',
        'VEU', 'VXUS', 'VT', 'EFA', 'IEFA', 'VEA', 'ACWI', 'ACWX', 'FM', 'EMQQ',
        # Biotech & Healthcare
        'ARKG', 'XBI', 'GDXJ',
        # Bonds & Fixed Income
        'TLT', 'TLH', 'IEF', 'SHY', 'BND', 'LQD', 'HYG', 'JNK', 'EMB', 'BNDX',
        'TIPS', 'VTIP', 'SCHP', 'STIP',
        # REITs
        'VNQ', 'IYR', 'SCHH', 'RWR',
    ]

    for r in new_symbols:
        sym = r['symbol']
        if sym.endswith('-USD'):  # Crypto tokens
            crypto_symbols.append(sym)
        elif '=X' in sym:  # Forex pairs
            forex_pairs.append(sym)
        elif sym.endswith('.DE') or sym.endswith('.PA') or sym.endswith('.L') or \
             sym.endswith('.SW') or sym.endswith('.AS') or sym.endswith('.MC') or \
             sym.endswith('.MI') or sym.endswith('.ST') or sym.endswith('.OL') or \
             sym.endswith('.CO') or sym.endswith('.HE'):  # European stocks (incl Nordic)
            europe_stocks.append(sym)
        elif sym.endswith('.T') or sym.endswith('.HK') or sym.endswith('.KS') or \
             sym.endswith('.TW') or sym.endswith('.SI') or sym.endswith('.NS'):  # Asian stocks
            asia_stocks.append(sym)
        elif sym.endswith('.AX'):  # Australian stocks
            asia_stocks.append(sym)  # Group with Asia-Pacific
        elif sym.endswith('.TO') or sym.endswith('.SA'):  # Canada & Brazil
            us_stocks.append(sym)  # Group with Americas
        elif sym in etf_list:
            us_etfs.append(sym)
        else:
            us_stocks.append(sym)

    # Build new watchlist with all markets
    new_watchlist = {
        'crypto': sorted(list(set(crypto_symbols))),
        'us_stocks': sorted(list(set(us_stocks))),
        'us_etfs': sorted(list(set(us_etfs))),
        'europe_stocks': sorted(list(set(europe_stocks))),
        'asia_stocks': sorted(list(set(asia_stocks))),
        'forex': sorted(list(set(forex_pairs))),
        'validated': sorted([r['symbol'] for r in new_symbols]),
        'last_updated': datetime.now().isoformat(),
        'total_symbols': len(new_symbols),
        'ratings': {r['symbol']: {'rating': r['rating'], 'win_rate': r['win_rate'],
                                   'alpha': r['alpha'], 'pf': r['profit_factor']}
                    for r in new_symbols}
    }

    # Calculate changes
    old_validated = set(existing.get('validated', []))
    new_validated = set(new_watchlist['validated'])

    added = new_validated - old_validated
    removed = old_validated - new_validated

    # Save new watchlist
    WATCHLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(WATCHLIST_PATH, 'w') as f:
        json.dump(new_watchlist, f, indent=2)

    changes = {
        'added': list(added),
        'removed': list(removed),
        'total': len(new_validated)
    }

    # Print changes
    if added or removed:
        print()
        print("=" * 70)
        print("WATCHLIST UPDATED")
        print("=" * 70)
        if added:
            print(f"[+] ADDED ({len(added)}): {', '.join(sorted(added))}")
        if removed:
            print(f"[-] REMOVED ({len(removed)}): {', '.join(sorted(removed))}")
        print(f"[i] Total symbols in watchlist: {len(new_validated)}")
        print(f"[i] Saved to: {WATCHLIST_PATH}")

        # Send Telegram notification if available
        try:
            from notifications.telegram_notifier import send_telegram
            msg = f"<b>🔄 WATCHLIST ACTUALIZADO</b>\n\n"
            if added:
                msg += f"✅ Añadidos: {', '.join(sorted(added))}\n"
            if removed:
                msg += f"❌ Eliminados: {', '.join(sorted(removed))}\n"
            msg += f"\n📊 Total: {len(new_validated)} símbolos"
            send_telegram(msg)
        except Exception:
            pass  # Telegram not configured

    return changes


def show_discovery_history():
    """Show discovery history from database."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Recent runs
        print("\n" + "=" * 70)
        print("DISCOVERY HISTORY - Last 10 Runs")
        print("=" * 70)

        cursor.execute('''
            SELECT id, timestamp, symbols_scanned, perfect_count, excellent_count, good_count
            FROM discovery_runs ORDER BY id DESC LIMIT 10
        ''')

        runs = cursor.fetchall()
        if not runs:
            print("No discovery runs yet.")
            conn.close()
            return

        print(f"{'Run':<5} {'Timestamp':<20} {'Scanned':>8} {'PERFECT':>8} {'EXCELLENT':>10} {'GOOD':>6}")
        print("-" * 70)
        for run in runs:
            ts = run[1][:16] if run[1] else "N/A"
            print(f"{run[0]:<5} {ts:<20} {run[2]:>8} {run[3]:>8} {run[4]:>10} {run[5]:>6}")

        # Validated symbols (appeared multiple times as PERFECT/EXCELLENT)
        print("\n" + "=" * 70)
        print("VALIDATED SYMBOLS (PERFECT/EXCELLENT 2+ times)")
        print("=" * 70)

        validated = get_validated_symbols(2)
        if validated:
            print(f"{'Symbol':<12} {'PERFECT':>8} {'EXCELLENT':>10} {'Avg WR':>8} {'Avg Alpha':>10}")
            print("-" * 70)
            for v in validated[:20]:
                print(f"{v[0]:<12} {v[1]:>8} {v[2]:>10} {v[3]:>7.1f}% {v[4]:>+9.1f}%")
        else:
            print("No validated symbols yet. Run discovery multiple times to validate.")

        conn.close()
    except Exception as e:
        print(f"Error reading history: {e}")

def get_data(symbol: str, days: int = 150) -> pd.DataFrame:
    """Fetch OHLCV data from Yahoo Finance with rate limiting."""
    try:
        time_module.sleep(0.3)  # Rate limiting
        ticker = yf.Ticker(symbol)
        # Use daily data for reliability - need 100+ bars for scorer
        df = ticker.history(period=f"{days}d", interval='1d')
        if df.empty or len(df) < 100:  # Scorer needs 100+ bars
            return None
        df = df.rename(columns={
            'Open': 'open', 'High': 'high', 'Low': 'low',
            'Close': 'close', 'Volume': 'volume'
        })
        return df[['open', 'high', 'low', 'close', 'volume']].copy()
    except Exception as e:
        return None


def backtest_symbol(symbol: str, days: int = 150) -> dict:
    """Run backtest on a single symbol."""
    try:
        df = get_data(symbol, days)
        if df is None or len(df) < 100:
            return None

        scorer = UnifiedSignalScorer()

        # Simulate trading
        trades = []
        position = None
        entry_price = 0
        entry_idx = 0

        # Need 100 bars for scorer, start at bar 100
        for i in range(100, len(df) - 5):
            current_data = df.iloc[:i+1].copy()
            price = df.iloc[i]['close']

            try:
                result = scorer.generate_signal(current_data)
                score = result.score if result else 0
            except Exception:
                continue

            # Entry logic
            if position is None and abs(score) >= 40:
                position = 'long' if score > 0 else 'short'
                entry_price = price
                entry_idx = i

            # Exit logic
            elif position is not None:
                bars_held = i - entry_idx

                if position == 'long':
                    pnl_pct = (price - entry_price) / entry_price * 100
                else:
                    pnl_pct = (entry_price - price) / entry_price * 100

                # Exit conditions
                exit_trade = False
                if pnl_pct >= 3.0:  # Target
                    exit_trade = True
                elif pnl_pct <= -3.0:  # Stop
                    exit_trade = True
                elif bars_held >= 10:  # Time stop (10 days)
                    exit_trade = True

                if exit_trade:
                    trades.append({
                        'pnl_pct': pnl_pct,
                        'direction': position,
                        'bars': bars_held,
                    })
                    position = None

        if len(trades) < 3:
            return None

        # Calculate statistics
        wins = [t for t in trades if t['pnl_pct'] > 0]
        losses = [t for t in trades if t['pnl_pct'] <= 0]

        win_rate = len(wins) / len(trades) * 100
        total_pnl = sum(t['pnl_pct'] for t in trades)
        avg_win = np.mean([t['pnl_pct'] for t in wins]) if wins else 0
        avg_loss = abs(np.mean([t['pnl_pct'] for t in losses])) if losses else 1
        profit_factor = (avg_win * len(wins)) / (avg_loss * len(losses)) if losses else 999

        # Buy and hold comparison
        bh_return = (df.iloc[-1]['close'] - df.iloc[100]['close']) / df.iloc[100]['close'] * 100
        alpha = total_pnl - bh_return

        return {
            'symbol': symbol,
            'trades': len(trades),
            'win_rate': win_rate,
            'total_pnl': total_pnl,
            'profit_factor': profit_factor,
            'alpha': alpha,
            'buy_hold': bh_return,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
        }

    except Exception as e:
        return None


def rate_symbol(result: dict) -> str:
    """Rate symbol based on performance."""
    if result is None:
        return 'SKIP'

    wr = result['win_rate']
    pf = result['profit_factor']
    alpha = result['alpha']

    if wr >= 65 and pf >= 1.5 and alpha >= 20:
        return 'PERFECT'
    elif wr >= 60 and pf >= 1.3 and alpha >= 10:
        return 'EXCELLENT'
    elif wr >= 55 and pf >= 1.2 and alpha >= 5:
        return 'GOOD'
    elif wr >= 50 and alpha >= 0:
        return 'ACCEPTABLE'
    else:
        return 'POOR'


def run_discovery(symbols: list, days: int, top: int, previous_results: dict = None) -> list:
    """Run discovery scan and return results."""
    results = []
    perfect = []
    excellent = []

    print("Scanning symbols (this may take a few minutes)...")
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(backtest_symbol, sym, days): sym for sym in symbols}

        for i, future in enumerate(as_completed(futures)):
            symbol = futures[future]
            try:
                result = future.result()
                if result:
                    rating = rate_symbol(result)
                    result['rating'] = rating
                    results.append(result)

                    # Check for changes from previous run
                    change_indicator = ""
                    if previous_results and symbol in previous_results:
                        prev = previous_results[symbol]
                        if prev['rating'] != rating:
                            if rating in ['PERFECT', 'EXCELLENT'] and prev['rating'] in ['POOR', 'ACCEPTABLE']:
                                change_indicator = " [UP]"
                            elif rating in ['POOR', 'ACCEPTABLE'] and prev['rating'] in ['PERFECT', 'EXCELLENT']:
                                change_indicator = " [DOWN]"
                    elif previous_results:
                        change_indicator = " [NEW]"

                    if rating == 'PERFECT':
                        perfect.append(result)
                        print(f"  [{i+1}/{len(symbols)}] {symbol}: PERFECT! WR={result['win_rate']:.1f}%, Alpha={result['alpha']:.1f}%{change_indicator}")
                    elif rating == 'EXCELLENT':
                        excellent.append(result)
                        print(f"  [{i+1}/{len(symbols)}] {symbol}: EXCELLENT WR={result['win_rate']:.1f}%, Alpha={result['alpha']:.1f}%{change_indicator}")
                    else:
                        print(f"  [{i+1}/{len(symbols)}] {symbol}: {rating}{change_indicator}")
                else:
                    print(f"  [{i+1}/{len(symbols)}] {symbol}: No data")
            except Exception as e:
                print(f"  [{i+1}/{len(symbols)}] {symbol}: Error - {e}")

    # Sort by alpha
    results.sort(key=lambda x: x['alpha'], reverse=True)

    # Show results
    print()
    print("=" * 70)
    print(f"TOP {top} SYMBOLS BY ALPHA")
    print("=" * 70)
    print(f"{'Symbol':<12} {'Rating':<10} {'WinRate':>8} {'PF':>6} {'Alpha':>8} {'B&H':>8} {'Trades':>6}")
    print("-" * 70)

    for r in results[:top]:
        print(f"{r['symbol']:<12} {r['rating']:<10} {r['win_rate']:>7.1f}% {r['profit_factor']:>6.2f} {r['alpha']:>+7.1f}% {r['buy_hold']:>+7.1f}% {r['trades']:>6}")

    # Summary
    print()
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Total scanned: {len(symbols)}")
    print(f"Valid results: {len(results)}")
    print(f"PERFECT: {len(perfect)}")
    print(f"EXCELLENT: {len(excellent)}")

    if perfect:
        print()
        print("PERFECT SYMBOLS (add to watchlist):")
        for r in perfect:
            print(f"  {r['symbol']}: WR={r['win_rate']:.1f}%, Alpha={r['alpha']:.1f}%, PF={r['profit_factor']:.2f}")

    if excellent:
        print()
        print("EXCELLENT SYMBOLS (consider adding):")
        for r in excellent:
            print(f"  {r['symbol']}: WR={r['win_rate']:.1f}%, Alpha={r['alpha']:.1f}%, PF={r['profit_factor']:.2f}")

    # Show changes from previous run
    if previous_results:
        print()
        print("=" * 70)
        print("CHANGES FROM PREVIOUS RUN")
        print("=" * 70)

        current_symbols = {r['symbol']: r for r in results}

        # New PERFECT/EXCELLENT symbols
        new_top = [s for s in current_symbols if s not in previous_results
                   and current_symbols[s]['rating'] in ['PERFECT', 'EXCELLENT']]
        if new_top:
            print(f"[NEW] Top symbols: {', '.join(new_top)}")

        # Upgraded symbols
        upgraded = [s for s in current_symbols if s in previous_results
                    and current_symbols[s]['rating'] in ['PERFECT', 'EXCELLENT']
                    and previous_results[s]['rating'] in ['POOR', 'ACCEPTABLE', 'GOOD']]
        if upgraded:
            print(f"[UP] Upgraded: {', '.join(upgraded)}")

        # Downgraded symbols
        downgraded = [s for s in current_symbols if s in previous_results
                      and current_symbols[s]['rating'] in ['POOR', 'ACCEPTABLE']
                      and previous_results[s]['rating'] in ['PERFECT', 'EXCELLENT']]
        if downgraded:
            print(f"[DOWN] Downgraded: {', '.join(downgraded)}")

        if not new_top and not upgraded and not downgraded:
            print("No significant changes from previous run.")

    return results


def main():
    parser = argparse.ArgumentParser(description='Discover profitable symbols')
    parser.add_argument('--full', action='store_true', help='Full scan (all sectors)')
    parser.add_argument('--sector', type=str, help='Specific sector to scan')
    parser.add_argument('--top', type=int, default=10, help='Show top N results')
    parser.add_argument('--days', type=int, default=150, help='Days of history (min 100)')
    parser.add_argument('--daemon', action='store_true', help='Run continuously every hour')
    parser.add_argument('--history', action='store_true', help='Show discovery history')
    parser.add_argument('--interval', type=int, default=60, help='Daemon interval in minutes (default: 60)')
    args = parser.parse_args()

    # Initialize database
    init_db()

    # Show history and exit
    if args.history:
        show_discovery_history()
        return

    # Select symbols to scan
    if args.sector:
        if args.sector in SECTORS:
            symbols = SECTORS[args.sector]
            scan_type = f"sector:{args.sector}"
        else:
            print(f"Unknown sector: {args.sector}")
            print(f"Available: {', '.join(SECTORS.keys())}")
            return
    elif args.full:
        symbols = []
        for sector_symbols in SECTORS.values():
            symbols.extend(sector_symbols)
        symbols = list(set(symbols))  # Remove duplicates
        scan_type = "full"
    else:
        symbols = list(QUICK_SYMBOLS)
        scan_type = "quick"

    # Run once or daemon mode
    if args.daemon:
        print("=" * 70)
        print("DISCOVERY DAEMON MODE")
        print("=" * 70)
        print(f"Running {scan_type} scan every {args.interval} minutes")
        print(f"Symbols: {len(symbols)}")
        print("Press Ctrl+C to stop")
        print()

        run_count = 0
        while True:
            try:
                run_count += 1
                print()
                print("=" * 70)
                print(f"DISCOVERY RUN #{run_count}")
                print("=" * 70)
                print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
                print(f"Scan type: {scan_type} ({len(symbols)} symbols)")
                print()

                # Get previous results for comparison
                previous_results = get_previous_results()

                # Run discovery
                results = run_discovery(symbols, args.days, args.top, previous_results)

                # Save to database
                if results:
                    run_id = save_discovery_results(results)
                    print()
                    print(f"Results saved to database (run_id: {run_id})")

                    # Update trader watchlist automatically
                    update_trader_watchlist(results, min_rating='EXCELLENT')

                # Show validated symbols
                validated = get_validated_symbols(2)
                if validated:
                    print()
                    print("=" * 70)
                    print("VALIDATED SYMBOLS (PERFECT/EXCELLENT 2+ times)")
                    print("=" * 70)
                    for v in validated[:10]:
                        print(f"  {v[0]}: {v[1]}x PERFECT, {v[2]}x EXCELLENT, Avg Alpha={v[4]:+.1f}%")

                # Wait for next run
                print()
                next_run = datetime.now().strftime('%H:%M')
                print(f"[{next_run}] Sleeping for {args.interval} minutes...")
                time_module.sleep(args.interval * 60)

            except KeyboardInterrupt:
                print("\nDaemon stopped by user.")
                break
            except Exception as e:
                print(f"Error in daemon loop: {e}")
                print("Retrying in 5 minutes...")
                time_module.sleep(300)
    else:
        # Single run
        print("=" * 70)
        print("UNIVERSAL SYMBOL DISCOVERY")
        print("=" * 70)
        print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print(f"Scan type: {scan_type} ({len(symbols)} symbols)")
        print()

        # Get previous results for comparison
        previous_results = get_previous_results()

        # Run discovery
        results = run_discovery(symbols, args.days, args.top, previous_results)

        # Save to database
        if results:
            run_id = save_discovery_results(results)
            print()
            print(f"Results saved to database (run_id: {run_id})")

            # Update trader watchlist automatically
            update_trader_watchlist(results, min_rating='EXCELLENT')

            print()
            print("Use --history to see discovery history")


if __name__ == "__main__":
    main()
