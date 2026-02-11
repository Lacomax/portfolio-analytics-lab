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
