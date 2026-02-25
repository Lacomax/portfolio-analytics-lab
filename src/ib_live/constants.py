"""IB Live V4 constants."""

from pathlib import Path

# Project root for file paths
PROJECT_ROOT = Path(__file__).parent.parent.parent

# Position limit constants (from src.core.constants)
MAX_PER_SECTOR = 2
MAX_LEVERAGED_ETFS = 1
MIN_TREND_BARS = 50
BATCH_TIMEOUT = 180
REOPEN_COOLDOWN_MINUTES = 30

# Kill switch file - same as paper_trader_v4.py
KILL_SWITCH_FILE = Path("STOP_TRADING")

# Symbols permanently excluded from IB Live qualification.
# These fail IB qualifyContracts on EVERY restart (paper account limitations).
# Adding here saves IB pacing budget and avoids noisy startup logs.
IB_EXCLUDE_SYMBOLS: frozenset[str] = frozenset(
    {
        "STLAM.MI",  # Stellantis Milan -- IB paper can't qualify
        "6861.T",  # Keyence -- 61K JPY/share x 100 lot = ~$40K, unaffordable on $10K
        # Forex pairs -- IB CASH/IDEALPRO needs different qualification flow
        "EURUSD-FX",
        "GBPUSD-FX",
        "USDJPY-FX",
        "AUDUSD-FX",
        # UCITS ETFs -- Error 200 (no security definition on IB paper)
        "IGLN.L",
        "CSPX.L",
        "IWDA.L",
        "EIMI.L",
        # Hong Kong (SEHK) -- EU IB paper account Error 200 on all HK stocks
        "0005.HK",
        "0020.HK",
        "0388.HK",
        "0700.HK",
        "0883.HK",
        "0941.HK",
        "1060.HK",
        "1211.HK",
        "1299.HK",
        "1810.HK",
        "2007.HK",
        "2015.HK",
        "2318.HK",
        "3690.HK",
        "3800.HK",
        "9618.HK",
        "9888.HK",
        "9988.HK",
        "9999.HK",
        # Taiwan (TWSE) -- Error 200 on IB paper
        "2337.TW",
        "2409.TW",
        "3481.TW",
        # India (NSE) -- Error 200 on IB paper
        "ADANIENT.NS",
        "HDFCBANK.NS",
        "ICICIBANK.NS",
        "IDEA.NS",
        "INFY.NS",
        "ITC.NS",
        "RELIANCE.NS",
        "TCS.NS",
        "TMPV.NS",
        "WIPRO.NS",
        # Singapore (SGX) -- Error 200 on IB paper
        "D05.SI",
        "O39.SI",
        "U11.SI",
    }
)
