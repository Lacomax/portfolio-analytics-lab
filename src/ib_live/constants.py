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
        "0020.HK",  # SenseTime -- HK listing issue on IB paper
        "2007.HK",  # Country Garden -- distressed penny (HKD 0.42), unreliable data
        "D05.SI",  # DBS Group -- paper account lacks SGX permissions (Error 200)
        "O39.SI",  # OCBC Bank -- paper account lacks SGX permissions (Error 200)
        "6861.T",  # Keyence -- 61K JPY/share x 100 lot = ~$40K, unaffordable on $10K
        "EURUSD-FX",  # Forex pairs -- IB CASH/IDEALPRO needs different
        "GBPUSD-FX",  #   qualification flow; paper account rejects them
        "USDJPY-FX",  #   during startup batch qualification
        "AUDUSD-FX",
        "IGLN.L",  # iShares Physical Gold ETC -- Error 200 (no security definition)
        "CSPX.L",  # iShares Core S&P 500 UCITS -- Error 200 on IB paper
        "IWDA.L",  # iShares Core MSCI World UCITS -- Error 200 on IB paper
        "EIMI.L",  # iShares Core MSCI EM IMI UCITS -- Error 200 on IB paper
    }
)
