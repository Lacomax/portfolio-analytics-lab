#!/usr/bin/env python3
"""
Telegram Bot Daemon - V4 Portfolio Commands (CON, HYB, SMT, CVR, MAX)
Updated 2026-02-03: Migrated from V3 to V4 (V4 uses src/core modules)
"""

import asyncio
import json
import logging
import os
import random
import re
import signal
import socket
import sys
from datetime import datetime, time, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

try:
    import pytz

    MUNICH_TZ = pytz.timezone("Europe/Berlin")
    ET_TZ = pytz.timezone("US/Eastern")
    PYTZ_AVAILABLE = True
except ImportError:
    MUNICH_TZ = ET_TZ = None
    PYTZ_AVAILABLE = False

# File locking for safe concurrent access
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False
    import logging as _log

    _log.critical(
        "filelock not installed - state file access will NOT be atomic! Run: pip install filelock"
    )

# Load .env using python-dotenv if available, fallback to manual parsing
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    # Fallback: manual .env parsing with better error handling
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        try:
            with open(env_path, encoding="utf-8") as f:
                for _line_num, line in enumerate(f, 1):
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" not in line:
                        continue
                    key, _, val = line.partition("=")
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    # Validate key format (alphanumeric and underscore only)
                    if key and key.replace("_", "").isalnum() and key not in os.environ:
                        os.environ[key] = val
        except (OSError, UnicodeDecodeError) as e:
            print(f"Warning: Could not read .env file: {e}")

try:
    from telegram import Update
    from telegram.error import BadRequest, Forbidden, NetworkError, TimedOut
    from telegram.ext import (
        Application,
        CallbackQueryHandler,
        CommandHandler,
        ContextTypes,
        MessageHandler,
        filters,
    )

    TELEGRAM_ERRORS_AVAILABLE = True
except ImportError:
    print("ERROR: pip install python-telegram-bot")
    sys.exit(1)

# Load configuration from config.yaml
from src.config import get_config
from src.utils.file_io import safe_read_json
from src.utils.trade_stats import calc_closed_trades_stats

_cfg = get_config()

# A2 FIX: Validate config loaded successfully
if _cfg is None:
    print("FATAL: Could not load config.yaml")
    sys.exit(1)

# Entry thresholds from config
MIN_RISK_REWARD = _cfg.min_risk_reward  # Load R:R threshold from config
MIN_VOLUME_MULT = _cfg._raw.get("smart", {}).get(
    "volume_multiplier", 1.3
)  # A3 volume filter
MIN_EFFICIENCY_RATIO = _cfg._raw.get("entry", {}).get(
    "min_efficiency_ratio", 0.15
)  # Perry Kaufman ER

# Telegram settings from config.yaml
_tg_cfg = _cfg._raw.get("telegram", {})
TG_MAX_SIGNALS_DISPLAY = _tg_cfg.get("max_signals_display", 10)
TG_MAX_SIGNALS_NAV = _tg_cfg.get("max_signals_nav", 10)
TG_MAX_SIGNALS_PER_MARKET = _tg_cfg.get("max_signals_per_market", 5)
TG_MAX_SECTORS_DISPLAY = _tg_cfg.get("max_sectors_display", 10)
TG_MAX_TRADES_DISPLAY = _tg_cfg.get("max_trades_display", 8)
TG_FILE_TIMEOUT = _tg_cfg.get("file_timeout_seconds", 10)
TG_DAILY_SUMMARY_HOUR = _tg_cfg.get("daily_summary_hour", 18)
TG_DRAWDOWN_CHECK_INTERVAL = _tg_cfg.get("drawdown_check_interval_seconds", 900)
TG_DRAWDOWN_FIRST_CHECK = _tg_cfg.get("drawdown_first_check_seconds", 60)
TG_NOTIFICATION_INTERVAL = _tg_cfg.get("notification_check_interval_seconds", 30)
TG_NOTIFICATION_FIRST_CHECK = _tg_cfg.get("notification_first_check_seconds", 10)
TG_ANALYSIS_DAYS = _tg_cfg.get("analysis_days", 45)
TG_MIN_BARS_ANALYSIS = _tg_cfg.get("min_bars_analysis", 100)
TG_MAX_POSITIONS_PER_PORTFOLIO = _tg_cfg.get("max_positions_per_portfolio", 5)
TG_MAX_POSITIONS_SUMMARY = _tg_cfg.get("max_positions_summary", 3)
TG_STATE_CACHE_TTL = _tg_cfg.get("state_cache_ttl_seconds", 5)
TG_RATE_LIMIT_CLEANUP = _tg_cfg.get("rate_limit_cleanup_seconds", 3600)
TG_BUTTON_CALLBACK_TIMEOUT = _tg_cfg.get("button_callback_timeout_seconds", 30)

# Pre-compiled regex patterns for performance
# Used to strip HTML tags when sending plain text fallback messages
_RE_HTML_TAGS = re.compile(r"<[^>]+>")

# Configure logging with file handler
LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "telegram_daemon.log"

# Clear default handlers and add both file and console
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Remove existing handlers to avoid duplicates
for handler in logger.handlers[:]:
    logger.removeHandler(handler)

# D4 FIX: File handler with actual rotation (10MB, keep 5 backups)
file_handler = RotatingFileHandler(
    LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
)
file_handler.setLevel(logging.INFO)
file_handler.setFormatter(
    logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
)
logger.addHandler(file_handler)

# Console handler (for debugging when run directly)
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
logger.addHandler(console_handler)

# Shared utilities
from src.calendar.trading_calendar import FOMC_DATES, MARKET_HOURS, TradingCalendar
from src.utils.notification_queue import (
    format_daily_summary,
    format_notification_message,
    get_daily_summary_data,
    get_pending_notifications,
)
from src.utils.price_fetcher import fetch_live_prices

# Optional regime detector
try:
    from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector

    REGIME_AVAILABLE = True
except ImportError:
    REGIME_AVAILABLE = False
    logger.warning("Regime detector not available")

# Trade analytics
try:
    from src.analytics.trade_analytics import TradeAnalytics

    ANALYTICS_AVAILABLE = True
except ImportError:
    ANALYTICS_AVAILABLE = False
    logger.warning("Trade analytics not available")

# Signal scorer for /analyze command (C5)
try:
    from src.market_data.live_fetcher import LiveMarketFetcher
    from src.signals.unified_scorer import UnifiedSignalScorer

    SCORER_AVAILABLE = True
except ImportError:
    SCORER_AVAILABLE = False
    logger.warning("Signal scorer not available")

# Persistent alert state file (survives restarts)
ALERT_STATE_FILE = Path(__file__).parent / "data" / "telegram_alerts.json"


def _load_alert_state() -> dict:
    """Load persisted alert state from file with locking (M1)."""
    if ALERT_STATE_FILE.exists():
        data = safe_read_json(ALERT_STATE_FILE)
        if data is not None:
            return data
        logger.warning("Could not load alert state (file lock or parse error)")
    return {}


def _save_alert_state(state: dict):
    """Save alert state to file using atomic write (D1).

    LOW FIX: Also cleans up entries older than 30 days to prevent memory leak.
    """
    try:
        ALERT_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

        # LOW FIX: Cleanup old entries (older than 30 days)
        today = datetime.now().date()
        cleaned_state = {}
        for key, date_str in state.items():
            try:
                if isinstance(date_str, str):
                    entry_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                    if (today - entry_date).days <= 30:
                        cleaned_state[key] = date_str
            except (ValueError, TypeError):
                # Keep entries we can't parse (shouldn't happen)
                cleaned_state[key] = date_str

        # D1 FIX: Use atomic write to prevent corruption
        atomic_write_json(ALERT_STATE_FILE, cleaned_state)
    except Exception as e:
        logger.warning(f"Could not save alert state: {e}")


def _extract_portfolios(state: dict) -> dict:
    """
    Extract portfolios dict from V4 state (V4 has nested 'portfolios' key).

    V4 structure: {"portfolios": {"conservative": {...}, ...}, "metadata": {...}}
    V3 structure: {"con": {...}, "hybrid": {...}, ...}

    Returns the portfolios dict directly accessible by portfolio name.
    """
    return state.get("portfolios", state)


# Paper trading ports constant (IB Gateway: 4002 paper, 4001 live)
PAPER_TRADING_PORTS = [7497, 4002]


def check_ib_gateway() -> dict[str, Any]:
    """Check IB Gateway connection status using simple socket test."""
    host = os.environ.get("IB_HOST", _cfg.data_source.ibkr.host)
    port = int(os.environ.get("IB_PORT", str(_cfg.data_source.ibkr.port)))

    try:
        # F4 FIX: Use context manager for socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            result = sock.connect_ex((host, port))

            if result == 0:
                return {
                    "status": "connected",
                    "host": host,
                    "port": port,
                    "type": "PAPER" if port in PAPER_TRADING_PORTS else "LIVE",
                }
            else:
                return {"status": "disconnected", "host": host, "port": port}
    except Exception as e:
        return {"status": "error", "reason": str(e)[:30]}


async def async_read_json(file_path: Path) -> dict | None:
    """Read JSON file asynchronously with file locking to prevent race conditions."""

    def _read():
        if not file_path.exists():
            return None

        # Use same lock file as paper_trader_v4.py
        lock_file = file_path.with_suffix(".json.lock")

        try:
            if FILE_LOCK_AVAILABLE:
                lock = filelock.FileLock(lock_file, timeout=5)
                with lock, open(file_path, encoding="utf-8") as f:
                    return json.load(f)
            else:
                # Fallback without locking
                with open(file_path, encoding="utf-8") as f:
                    return json.load(f)
        except Exception as lock_err:
            # A1 FIX: Don't read without lock - could get corrupted data
            if FILE_LOCK_AVAILABLE and isinstance(lock_err, filelock.Timeout):
                logger.warning(
                    f"Could not acquire lock for {file_path}, returning None"
                )
                return None
            # For non-timeout errors, log and return None
            logger.error(f"Lock error for {file_path}: {lock_err}")
            return None

    try:
        return await asyncio.to_thread(_read)
    except (OSError, json.JSONDecodeError) as e:
        logger.error(f"Error reading {file_path}: {e}")
        return None


def atomic_write_json(file_path: Path, data: dict) -> bool:
    """Write JSON file atomically with file locking (D1).

    Uses write-to-temp + rename pattern to prevent corruption if process
    dies mid-write. Atomic on POSIX systems (rename is atomic).

    Returns True if successful, False otherwise.
    """
    temp_file = file_path.with_suffix(".json.tmp")
    lock_file = file_path.with_suffix(".json.lock")

    try:
        if FILE_LOCK_AVAILABLE:
            lock = filelock.FileLock(lock_file, timeout=5)
            with lock:
                # Write to temp file first
                temp_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
                # Atomic rename (on POSIX) / replace (on Windows)
                temp_file.replace(file_path)
        else:
            # Fallback without locking
            temp_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temp_file.replace(file_path)
        return True
    except Exception as e:
        logger.error(f"Error writing {file_path}: {e}")
        # Clean up temp file if it exists
        if temp_file.exists():
            try:
                temp_file.unlink()
            except Exception:
                pass
        return False


class TradingTelegramBot:
    """
    Telegram bot for V4 Portfolio trading system (5 portfolios).

    Provides commands for monitoring portfolio status, positions, trades,
    signals, regime, and trading control.
    """

    # Telegram API hard limit - not configurable (API constraint)
    MAX_MESSAGE_LENGTH = 4096

    # Rate limiting: min seconds between same command from same user (from config)
    RATE_LIMIT_SECONDS = _cfg.telegram.rate_limit_seconds

    # File operation timeout in seconds (from config)
    FILE_TIMEOUT_SECONDS = TG_FILE_TIMEOUT

    # Standard error message format
    ERROR_PREFIX = "[ERROR]"

    # B1: State cache TTL in seconds (from config)
    STATE_CACHE_TTL = TG_STATE_CACHE_TTL

    # F1: Rate limit cache cleanup interval (from config)
    RATE_LIMIT_CLEANUP_SECONDS = TG_RATE_LIMIT_CLEANUP

    def __init__(self) -> None:
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        if not self.token or not self.chat_id:
            raise ValueError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID required")

        # Rate limiting: track last command time per user
        # HIGH-7 FIX (2026-01-20): Add async lock for thread-safe access
        self._last_command_time: dict[int, datetime] = {}
        self._rate_limit_lock: asyncio.Lock = asyncio.Lock()

        # B1: State cache for performance (with async lock for thread safety)
        self._state_cache: dict[str, Any] | None = None
        self._state_cache_time: datetime | None = None
        self._state_cache_lock: asyncio.Lock = asyncio.Lock()

        # B3: Singleton instances for expensive objects
        self._trading_calendar: TradingCalendar | None = None
        self._regime_detector: Any | None = None
        self._sector_detector: Any | None = None

        # State file path (V4 - uses src/core modules)
        self.v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
        self.signals_file = Path(__file__).parent / "data" / "v4_signals.json"

    # =========================================================================
    # B1: State Cache Methods
    # =========================================================================

    async def _get_cached_state(self) -> dict[str, Any] | None:
        """Get state from cache if fresh, otherwise read from file (thread-safe)."""
        async with self._state_cache_lock:
            now = datetime.now()
            if (
                self._state_cache is not None
                and self._state_cache_time is not None
                and (now - self._state_cache_time).total_seconds()
                < self.STATE_CACHE_TTL
            ):
                return self._state_cache

            # Cache miss - read from file
            self._state_cache = await async_read_json(self.v3_state_file)
            self._state_cache_time = now
            return self._state_cache

    async def _invalidate_state_cache(self) -> None:
        """Invalidate the state cache (call after writes) - thread-safe."""
        async with self._state_cache_lock:
            self._state_cache = None
            self._state_cache_time = None

    # =========================================================================
    # B3: Singleton Getters
    # =========================================================================

    def _get_trading_calendar(self) -> TradingCalendar:
        """Get or create TradingCalendar singleton."""
        if self._trading_calendar is None:
            self._trading_calendar = TradingCalendar()
        return self._trading_calendar

    def _get_regime_detector(self):
        """Get or create MarketRegimeDetector singleton."""
        if self._regime_detector is None and REGIME_AVAILABLE:
            self._regime_detector = MarketRegimeDetector()
        return self._regime_detector

    def _get_sector_detector(self):
        """Get or create SectorRegimeDetector singleton."""
        if self._sector_detector is None and REGIME_AVAILABLE:
            self._sector_detector = SectorRegimeDetector()
        return self._sector_detector

    async def _get_regime_from_signals(self) -> tuple[str, str]:
        """Read SPY and crypto regime from v4_signals.json.

        Returns:
            Tuple of (spy_regime, crypto_regime) - both default to "N/A" on error
        """
        spy_regime = "N/A"
        crypto_regime = "N/A"
        try:
            signals_file = Path(__file__).parent / "data" / "v4_signals.json"
            if signals_file.exists():
                # Use async_read_json for consistency
                signals_data = await async_read_json(signals_file)
                if signals_data:
                    spy_regime = signals_data.get("regime", "N/A")
                    crypto_regime = signals_data.get("crypto_regime", spy_regime)
                    if crypto_regime == "UNKNOWN":
                        crypto_regime = "N/A"
                    logger.debug(
                        f"Regime from signals: SPY={spy_regime}, Crypto={crypto_regime}"
                    )
                else:
                    logger.warning("v4_signals.json exists but could not be parsed")
            else:
                logger.warning(f"v4_signals.json not found at {signals_file}")
        except Exception as e:
            logger.error(f"Error reading regime from v4_signals.json: {e}")
        return spy_regime, crypto_regime

    # =========================================================================
    # IB Live V4 Helpers
    # =========================================================================

    async def _read_ib_live_v4_state(self) -> dict | None:
        """Read IB Live V4 state file."""
        ib_state_file = Path(__file__).parent / "data" / "ib_live_v4.json"
        return await async_read_json(ib_state_file)

    def _check_ib_v4_heartbeat(self) -> tuple[bool, dict | None]:
        """Check if IB Live V4 is running.

        Returns:
            (is_running, heartbeat_data) — is_running is True if heartbeat < 2min old
        """
        hb_path = Path(__file__).parent / "data" / "heartbeat_ib_live_v4.json"
        if not hb_path.exists():
            return False, None
        try:
            hb_data = json.loads(hb_path.read_text(encoding="utf-8"))
            last_hb = datetime.fromisoformat(
                hb_data.get("timestamp", "").replace("Z", "+00:00")
            )
            if last_hb.tzinfo:
                last_hb = last_hb.replace(tzinfo=None)
            age_secs = (datetime.now() - last_hb).total_seconds()
            return age_secs < 120, hb_data
        except Exception as e:
            logger.debug(f"Could not parse IB V4 heartbeat: {e}")
            return False, None

    def _extract_ib_positions(self, state: dict) -> list[dict]:
        """Extract positions from IB Live V4 state (IBPositionBridge format -> flat list).

        Converts the dict-of-bridges format used by ib_live_v4.py into a flat
        list of position dicts compatible with the telegram display functions.
        """
        positions = []
        for sym, bridge in state.get("positions", {}).items():
            pos = bridge.get("position", {})
            pos["symbol"] = sym
            # Add IB-specific order info
            orders = bridge.get("orders", {})
            pos["ib_state"] = orders.get("state", "UNKNOWN")
            pos["sl_order_id"] = orders.get("sl_order_id")
            pos["tp_order_id"] = orders.get("tp_order_id")
            pos["last_ib_stop"] = bridge.get("last_ib_stop_price", 0)
            positions.append(pos)
        return positions

    # =========================================================================
    # D3: External Operations with Timeouts
    # =========================================================================

    async def _fetch_prices_with_timeout(
        self, symbols: list[str], timeout: float = 15.0
    ) -> dict[str, float]:
        """Fetch live prices with explicit timeout (D3).

        Prevents hangs when external data sources are slow or unresponsive.

        Args:
            symbols: List of symbols to fetch
            timeout: Timeout in seconds (default 15)

        Returns dict of symbol -> price, empty dict on timeout/error.
        """
        if not symbols:
            return {}

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(fetch_live_prices, symbols), timeout=timeout
            )
        except asyncio.TimeoutError:
            logger.warning(
                f"Timeout fetching prices for {len(symbols)} symbols after {timeout}s"
            )
            return {}
        except Exception as e:
            logger.error(f"Error fetching prices: {e}")
            return {}

    # =========================================================================
    # E1: Extracted P&L Calculation Methods
    # =========================================================================

    def _calc_position_pnl(self, pos: dict[str, Any], live_price: float) -> float:
        """Calculate P&L for a single position (E1).

        Args:
            pos: Position dict with entry_price, shares, direction
            live_price: Current market price

        Returns: Gross P&L (price difference only, no fees)
        """
        entry = pos.get("entry_price", 0)
        shares = pos.get("shares", 0)
        direction = pos.get("direction", "long").lower()

        if direction == "long":
            return (live_price - entry) * shares
        else:
            return (entry - live_price) * shares

    def _calc_portfolio_stats(
        self, pdata: dict[str, Any], live_prices: dict[str, float]
    ) -> dict[str, Any]:
        """Calculate comprehensive portfolio statistics (E1).

        Extracts duplicated P&L calculation logic from multiple methods.

        Args:
            pdata: Portfolio data dict with position_details, trades_history
            live_prices: Dict of symbol -> current price

        Returns: Dict with equity, cash, realized, unrealized, fees, total,
                 positions, trades, wins, losses, win_rate, avg_win, avg_loss, heat
        """
        positions = pdata.get("position_details", [])
        trades = pdata.get("trades_history", [])

        # Realized P&L GROSS = price diff only (add back fees that were deducted)
        realized_gross = 0.0
        closed_fees = 0.0
        for t in trades:
            net_pnl = t.get("pnl", 0)
            entry_comm = t.get("entry_commission", 0)
            exit_comm = t.get("exit_commission", 0)
            realized_gross += net_pnl + entry_comm + exit_comm
            closed_fees += entry_comm + exit_comm

        # Unrealized P&L GROSS = price diff only
        unrealized_gross = 0.0
        open_entry_fees = 0.0
        for pos in positions:
            symbol = pos.get("symbol", "")
            price = live_prices.get(
                symbol, pos.get("current_price", pos.get("entry_price", 0))
            )
            unrealized_gross += self._calc_position_pnl(pos, price)
            open_entry_fees += pos.get("entry_commission", 0)

        # Estimated exit fees (same as entry)
        open_exit_fees = open_entry_fees

        # Total fees = closed fees + open entry fees + estimated exit fees
        total_fees = closed_fees + open_entry_fees + open_exit_fees

        # Total P&L = Realized(gross) + Unrealized(gross) - All Fees
        total_pnl = realized_gross + unrealized_gross - total_fees

        # Win/Loss stats - FIX (2026-02-05): Use calc_closed_trades_stats for partial exit handling
        # This combines trades by position_id so partial + final exits count as ONE position
        # Example: Partial +$50 then final -$100 = ONE LOSS (-$50 net), not "1 win + 1 loss"
        trade_stats = calc_closed_trades_stats(trades)
        wins = trade_stats["win_count"]
        losses = trade_stats["loss_count"]
        breakevens = trade_stats["breakeven_count"]
        avg_win = trade_stats["avg_win"]
        avg_loss = trade_stats["avg_loss"]
        # Win rate only counts decisive trades (wins + losses), excludes breakevens
        decisive_trades = wins + losses

        # Read initial_capital from state
        initial_cap = pdata.get("initial_capital", 10000)
        equity = initial_cap + total_pnl

        # Portfolio Heat = Total $ at risk if ALL stops hit / equity * 100
        total_risk = 0.0
        for pos in positions:
            entry = pos.get("entry_price", 0)
            stop = pos.get("stop_loss", entry)
            shares = pos.get("shares", 0)
            risk_per_share = abs(entry - stop)
            total_risk += risk_per_share * shares
        heat_pct = (total_risk / equity * 100) if equity > 0 else 0

        # Sharpe Ratio - FIX (2026-02-02): Use pnl_pct (%) not absolute dollars
        # Formula: (mean_return - risk_free) / std_return * sqrt(250)
        # This makes Sharpe comparable across different position sizes
        sharpe = 0.0
        if len(trades) >= 2:
            # Use percentage returns, not absolute dollars
            returns = [t.get("pnl_pct", 0) / 100 for t in trades]
            mean_return = sum(returns) / len(returns)
            variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
            std_return = variance**0.5
            if std_return > 0.0001:
                # Annualize: assume ~250 trading days, subtract risk-free rate (5% annual)
                risk_free_daily = 0.05 / 250
                sharpe = (mean_return - risk_free_daily) / std_return * (250**0.5)

        return {
            "equity": equity,
            "cash": pdata.get("cash", initial_cap),
            "realized": realized_gross,
            "unrealized": unrealized_gross,
            "fees": total_fees,
            "total": total_pnl,
            "positions": pdata.get("open_positions", len(positions)),
            "trades": len(trades),
            "wins": wins,
            "losses": losses,
            "breakevens": breakevens,
            # Win rate = wins / decisive_trades (excludes breakevens)
            "win_rate": (wins / decisive_trades * 100) if decisive_trades > 0 else 0,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "heat": heat_pct,
            "sharpe": sharpe,
        }

    # =========================================================================
    # F1: Rate Limit Cache Cleanup
    # =========================================================================

    async def _cleanup_rate_limit_cache(
        self, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Remove old entries from rate limit cache to prevent memory leak.

        Scheduled job handler - must be async with context parameter.
        """
        # FIX (2026-02-01): Use lock to prevent race condition with _is_rate_limited
        async with self._rate_limit_lock:
            now = datetime.now()
            cutoff = now - timedelta(seconds=self.RATE_LIMIT_CLEANUP_SECONDS)
            # Create list of keys to remove (can't modify dict while iterating)
            old_users = [
                uid
                for uid, last_time in self._last_command_time.items()
                if last_time < cutoff
            ]
            for uid in old_users:
                del self._last_command_time[uid]
            if old_users:
                logger.debug(f"Cleaned up {len(old_users)} old rate limit entries")

    # =========================================================================
    # Message Formatting Helpers
    # =========================================================================

    def _truncate_message(self, msg: str) -> str:
        """Truncate message to Telegram's 4096 char limit."""
        if len(msg) <= self.MAX_MESSAGE_LENGTH:
            return msg
        # Leave room for truncation notice
        truncated = msg[: self.MAX_MESSAGE_LENGTH - 30]
        # Try to break at last newline for clean cut
        last_nl = truncated.rfind("\n")
        if last_nl > self.MAX_MESSAGE_LENGTH - 200:
            truncated = truncated[:last_nl]
        return truncated + "\n\n<i>... (truncated)</i>"

    async def _is_rate_limited(self, user_id: int) -> bool:
        """Check if user is rate limited. Returns True if command should be blocked.

        HIGH-7 FIX (2026-01-20): Made async with lock for thread-safe access.
        """
        async with self._rate_limit_lock:
            now = datetime.now()
            last_time = self._last_command_time.get(user_id)
            if (
                last_time
                and (now - last_time).total_seconds() < self.RATE_LIMIT_SECONDS
            ):
                return True
            self._last_command_time[user_id] = now
            return False

    async def _check_rate_limit(self, update: Update) -> bool:
        """Check rate limit and send message if limited. Returns True if should proceed."""
        if not update.effective_user:
            return True
        if await self._is_rate_limited(update.effective_user.id):
            # A3 FIX: Check if message exists before replying
            if update.message:
                await update.message.reply_text(
                    f"Espera {self.RATE_LIMIT_SECONDS}s entre comandos."
                )
            return False
        return True

    def _format_error(self, context: str, error: Exception | None = None) -> str:
        """Format error message consistently.

        Args:
            context: What operation failed (e.g., "obtener status", "leer archivo")
            error: Optional exception for logging (not shown to user for security)
        """
        return f"{self.ERROR_PREFIX} Error al {context}. Intentalo de nuevo."

    @staticmethod
    def _format_shares(shares: float) -> str:
        """Format shares/coins in compact format.

        Examples:
            0.02 → x0.02
            0.945 → x0.95
            215 → x215
            1500 → x1.5K
            25900 → x26K
            1500000 → x1.5M
        """
        if shares < 1:
            return f"x{shares:.2f}"
        elif shares < 1000:
            return f"x{shares:.0f}"
        elif shares < 1000000:
            return f"x{shares/1000:.1f}K"
        else:
            return f"x{shares/1000000:.1f}M"

    def _has_message(self, update: Update) -> bool:
        """Check if update has a valid message object.

        Returns True if update.message exists, False otherwise.
        Logs a warning when message is None for debugging.
        """
        if update.message is None:
            logger.warning("Received update with None message")
            return False
        return True

    def _is_authorized(self, update: Update) -> bool:
        """Check if the message sender is authorized (HIGH-SEC-1 fix).

        Only allows commands from the configured TELEGRAM_CHAT_ID.
        Logs unauthorized attempts for security monitoring.
        """
        if update.effective_chat is None:
            return False

        chat_id = str(update.effective_chat.id)
        if chat_id != self.chat_id:
            user_info = ""
            if update.effective_user:
                user_info = f" (user: {update.effective_user.username or update.effective_user.id})"
            logger.warning(
                f"Unauthorized access attempt from chat_id={chat_id}{user_info}"
            )
            return False
        return True

    # =========================================================================
    # C2: Safe Telegram Reply with Error Handling
    # =========================================================================

    async def _safe_reply(
        self, update: Update, text: str, parse_mode: str = "HTML"
    ) -> bool:
        """Send reply with proper Telegram API error handling (C2).

        Handles BadRequest (invalid message format), NetworkError, and other
        Telegram API errors gracefully. Falls back to plain text if HTML fails.

        Returns True if message sent successfully, False otherwise.
        """
        if not update.message:
            return False

        try:
            await update.message.reply_text(text, parse_mode=parse_mode)
            return True
        except BadRequest as e:
            # BadRequest often means malformed HTML - try without parse_mode
            logger.warning(f"BadRequest sending message (trying plain text): {e}")
            try:
                # Strip HTML tags for fallback (use module-level compiled regex)
                plain_text = _RE_HTML_TAGS.sub("", text)
                await update.message.reply_text(plain_text[: self.MAX_MESSAGE_LENGTH])
                return True
            except Exception as inner_e:
                logger.error(f"Failed to send plain text fallback: {inner_e}")
                return False
        except Forbidden as e:
            # User blocked the bot or chat not found
            logger.warning(
                f"Forbidden sending message (user may have blocked bot): {e}"
            )
            return False
        except (NetworkError, TimedOut) as e:
            # Network issues - log but don't crash
            logger.warning(f"Network error sending message: {e}")
            return False
        except Exception as e:
            logger.exception(f"Unexpected error sending message: {e}")
            return False

    def _register_handlers(self, app) -> None:
        """Register all command and callback handlers (E2 refactor).

        Args:
            app: Telegram Application instance
        """
        # Core commands
        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("help", self.cmd_help))

        # V4 portfolio commands
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(CommandHandler("positions", self.cmd_positions))
        app.add_handler(CommandHandler("trades", self.cmd_trades))
        app.add_handler(CommandHandler("signals", self.cmd_signals))
        app.add_handler(
            CommandHandler("regime", self.cmd_regime)
        )  # includes sector momentum
        app.add_handler(CommandHandler("calendar", self.cmd_calendar))
        app.add_handler(CommandHandler("analyze", self.cmd_analyze))
        # 2026-02-03: Unified /analytics + /alpha into /metrics
        app.add_handler(CommandHandler("metrics", self.cmd_metrics))
        # 2026-02-04: Daily performance breakdown
        app.add_handler(CommandHandler("daily", self.cmd_daily))

        # IB Live V4 commands
        app.add_handler(CommandHandler("ib", self.cmd_ib))

        # Trading control commands
        # Use Regex handler for /close because symbols with dots (ENEL.MI) break CommandHandler
        app.add_handler(MessageHandler(filters.Regex(r"^/close\b"), self.cmd_close))
        app.add_handler(CommandHandler("pause", self.cmd_pause))
        app.add_handler(CommandHandler("resume", self.cmd_resume))

        # Aliases for backward compatibility
        app.add_handler(CommandHandler("statusv3", self.cmd_status))
        app.add_handler(CommandHandler("positionsv3", self.cmd_positions))
        app.add_handler(CommandHandler("tradesv3", self.cmd_trades))
        app.add_handler(CommandHandler("signalsv3", self.cmd_signals))

        # Callback handler for inline keyboards
        app.add_handler(CallbackQueryHandler(self.button_callback))

        # Handle non-command messages with /help
        app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_unknown)
        )

    def _schedule_jobs(self, app) -> None:
        """Schedule background jobs for alerts and notifications (E2 refactor).

        Args:
            app: Telegram Application instance
        """
        job_queue = app.job_queue
        if not job_queue:
            logger.warning("Job queue not available - scheduled jobs disabled")
            return

        # Drawdown alerts (every 15 min)
        job_queue.run_repeating(
            self.check_drawdown_alerts,
            interval=TG_DRAWDOWN_CHECK_INTERVAL,
            first=TG_DRAWDOWN_FIRST_CHECK,
            name="drawdown_alerts",
        )
        logger.info(
            f"Drawdown alert job scheduled (every {TG_DRAWDOWN_CHECK_INTERVAL}s)"
        )

        # Notification checker (every 30 sec)
        job_queue.run_repeating(
            self.check_notifications,
            interval=TG_NOTIFICATION_INTERVAL,
            first=TG_NOTIFICATION_FIRST_CHECK,
            name="notifications",
        )
        logger.info(
            f"Notification checker scheduled (every {TG_NOTIFICATION_INTERVAL}s)"
        )

        # Startup status (after 3 seconds)
        job_queue.run_once(self.send_startup_status, when=3, name="startup_status")
        logger.info("Startup status scheduled")

        # Daily summary at configured hour (Munich time)
        if PYTZ_AVAILABLE and MUNICH_TZ:
            import datetime as dt

            daily_time = dt.time(hour=TG_DAILY_SUMMARY_HOUR, minute=0, tzinfo=MUNICH_TZ)
            job_queue.run_daily(
                self.send_daily_summary, time=daily_time, name="daily_summary"
            )
            logger.info(
                f"Daily summary scheduled for {TG_DAILY_SUMMARY_HOUR}:00 Munich time"
            )

        # F1: Rate limit cache cleanup (hourly to prevent memory leak)
        job_queue.run_repeating(
            self._cleanup_rate_limit_cache,
            interval=3600,  # Every hour
            first=3600,
            name="rate_limit_cleanup",
        )
        logger.info("Rate limit cache cleanup scheduled (hourly)")

    async def _global_error_handler(
        self, update: object, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Global error handler for unhandled exceptions in handlers.

        This catches any exception not handled by individual handlers,
        logs it properly, and prevents silent failures.
        """
        logger.exception(f"Unhandled exception in handler: {context.error}")

        # Try to notify user if possible
        try:
            if update and hasattr(update, "effective_chat") and update.effective_chat:
                await context.bot.send_message(
                    chat_id=update.effective_chat.id,
                    text="Error interno. Por favor intenta de nuevo.",
                    parse_mode=None,
                )
        except Exception as e:
            # P2-11 FIX: Log error handler failures at DEBUG (don't crash, but record)
            logger.debug(f"Error handler failed to send error message: {e}")

    def start(self) -> None:
        """Start the Telegram bot with all handlers and scheduled jobs (E5).

        Initialization flow:
        1. Build Application with bot token
        2. Register command handlers (/status, /positions, /trades, etc.)
        3. Register callback handler for inline keyboards
        4. Schedule background jobs:
           - Drawdown alerts (every 15 min)
           - Notification checker (every 30 sec)
           - Startup status (once, after 3 sec)
           - Daily summary (at 18:00 Munich time)
        5. Start polling loop (blocking)

        This method blocks until the bot is stopped (Ctrl+C or SIGTERM).

        Raises:
            ValueError: If TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set
            Exception: If run_polling() crashes
        """
        app = Application.builder().token(self.token).build()

        # E2 FIX: Extracted into separate methods for clarity
        self._register_handlers(app)
        self._schedule_jobs(app)

        # CRITICAL-TG-3: Register global error handler
        app.add_error_handler(self._global_error_handler)

        print("Telegram bot polling...")
        try:
            app.run_polling(drop_pending_updates=True)
        except Exception as e:
            logger.exception(f"FATAL: run_polling() crashed: {e}")
            raise
        finally:
            logger.info("Telegram bot polling stopped - process exiting")

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        msg = (
            "<b>Trading Bot V4</b>\n\n"
            "<b>Status:</b>\n"
            "/status - 5 portfolios comparados\n"
            "/positions - Posiciones abiertas\n"
            "/trades - Historial de trades\n"
            "/signals - Senales real-time\n"
            "/regime - Regimen + sectores\n"
            "/calendar - Horarios y eventos\n\n"
            "<b>Analisis:</b>\n"
            "/analyze SYM - Analizar simbolo\n"
            "/metrics - Metricas unificadas\n"
            "/daily [N] - P&L diario (N dias)\n\n"
            "<b>IB Live:</b>\n"
            "/ib - IB Live V4 status\n"
            "/close SYM IB - Cerrar pos IB\n\n"
            "<b>Control:</b>\n"
            "/close SYM [PORT] - Cerrar pos\n"
            "/close ALL PORT - Cerrar portfolio\n"
            "/pause /resume - Pausar/reanudar\n\n"
            "/help full - Ver detalles\n"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show help. /help full shows detailed explanations."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return

        # Check for /help full
        msg_text = update.message.text if update.message else ""
        show_full = "full" in msg_text.lower()

        if not show_full:
            await self.cmd_start(update, context)
            return

        # Detailed help message (2026-01-29: updated for 5 portfolios)
        msg = """<b>AYUDA DETALLADA</b>

<b>/status</b>
Muestra los 5 portfolios comparados:
• CON: Conservative (filtros estrictos)
• HYB: Hybrid (CARVER stocks, SMART crypto)
• SMT: SMART (A1-A5 features activos)
• CVR: CARVER (Volatility targeting)
• MAX: Maximum (all features enabled)

<b>/positions</b>
Posiciones abiertas con:
• Qty: Shares/coins compacto
• P&L y % cambio
• Status: SEC=secured, BE=breakeven

<b>/signals</b>
Senales por mercado (US, Crypto, Europa...)
• Score, R:R, ER (Efficiency Ratio)
• Flags: C=CON H=HYB S=SMART K=CARVER
• Si >6 senales, muestra solo con flags

<b>/regime</b> o <b>/regime SYMBOL</b>
Sin simbolo: Regimen global (SPY/BTC) + sectores
Con simbolo: Info especifica del simbolo
• Region y sector proxy
• Global + sector regime
• Decision (allowed/blocked)
• Mapping tier (override/built-in/auto)

<b>/analyze SYMBOL</b>
Analisis completo de un simbolo:
• Mercado, nombre completo
• Score, R:R, componentes
• Filtros entry (ER, Vol, R:R)
• Posiciones abiertas en portfolios

<b>/metrics</b>
Tabla unificada de metricas (columnas=portfolios):
• Trades, W/L, WR%, P&L, Profit Factor
• Expectancy: $ promedio por trade
• Kelly%: Optimal position sizing
• Avg R: Risk-adjusted return
• MaxLoss: Racha maxima de perdidas
• Alpha Decay: Sharpe/WR 30d vs 6m
Muestra alerta si hay degradacion

<b>/ib</b>
IB Live V4 dashboard:
• Portfolio, equity, cash, fees
• Posiciones con P&L y estado IB
• Stats (W/L, WR%) y exits recientes

<b>/close SYMBOL [PORT]</b>
<b>/close ALL PORT</b>
Cerrar posiciones manualmente:
• /close AAPL - de todos (paper)
• /close AAPL CON - solo CON
• /close AAPL IB - posicion IB Live
• /close ALL IB - todo IB Live
• /close ALL CON - todo CON

<b>/pause /resume</b>
Kill switch - para trading
"""

        await update.message.reply_text(msg, parse_mode="HTML")

    async def handle_unknown(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle non-command messages by showing help."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        # Debug: log what messages are being caught here
        msg_text = update.message.text if update.message else "N/A"
        logger.info(f"handle_unknown caught: '{msg_text}'")
        # If this looks like a command that wasn't matched, log it
        if msg_text and msg_text.startswith("/"):
            logger.warning(f"Command not matched by handlers: {msg_text}")
            # Don't show help for unmatched commands, show error instead
            await update.message.reply_text(
                f"Comando no reconocido: {msg_text.split()[0]}"
            )
            return
        await self.cmd_start(update, context)

    async def cmd_analyze(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Analyze a symbol: /analyze AAPL (C5)"""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not context.args:
            await update.message.reply_text(
                "Uso: /analyze SYMBOL\nEjemplo: /analyze AAPL"
            )
            return

        if not SCORER_AVAILABLE:
            await update.message.reply_text(
                "El analizador de senales no esta disponible."
            )
            return

        symbol = context.args[0].upper()

        # Validate symbol (1-15 chars, alphanumeric with . - allowed)
        if (
            not symbol
            or len(symbol) > 15
            or not all(c.isalnum() or c in ".-" for c in symbol)
        ):
            await update.message.reply_text("Invalid symbol format.")
            return

        await update.message.reply_text(f"Analizando {symbol}...")

        try:
            # FIX (2026-01-23): Check watchlist first for correct timeframe
            # This fixes symbols like GFI (South African miner on NYSE) that don't have
            # a foreign suffix but are classified as emerging in the watchlist.
            watchlist_interval = None
            watchlist_market = None
            try:
                # H1-TG FIX: Use safe_read_json with file locking
                from src.utils.file_io import safe_read_json

                watchlist_path = (
                    Path(__file__).parent / "data" / "validated_watchlist.json"
                )
                wl = safe_read_json(watchlist_path, default={})
                if symbol in wl.get("validated", []):
                    watchlist_interval = "5m"
                    watchlist_market = "US"
                elif symbol in wl.get("validated_4h", []):
                    watchlist_interval = "4h"
                    watchlist_market = "CRYPTO"
                elif symbol in wl.get("validated_europe_4h", []):
                    watchlist_interval = "4h"
                    watchlist_market = "EUROPA"
                elif symbol in wl.get("validated_asia_1h", []):
                    watchlist_interval = "1h"
                    watchlist_market = "ASIA"
                elif symbol in wl.get("validated_emerging_1h", []):
                    watchlist_interval = "1h"
                    watchlist_market = "EMERGENTE"
            except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError) as e:
                logger.debug(
                    f"Watchlist lookup failed for {symbol}, using suffix detection: {e}"
                )

            if watchlist_interval:
                # Use watchlist-defined timeframe
                interval = watchlist_interval
                market = watchlist_market
                days = TG_ANALYSIS_DAYS if interval in ["4h", "1h"] else 5
            else:
                # Fall back to suffix detection for unknown symbols
                is_crypto = symbol.endswith("-USD")
                is_europe = any(
                    symbol.endswith(ext)
                    for ext in [".L", ".MC", ".PA", ".DE", ".MI", ".AS", ".SW"]
                )
                is_asia = any(
                    symbol.endswith(ext) for ext in [".T", ".HK", ".SI", ".NS", ".KS"]
                )
                is_emerging = any(
                    symbol.endswith(ext) for ext in [".JO", ".BA", ".AX", ".SN"]
                )

                if is_crypto:
                    market = "CRYPTO"
                    interval = "4h"
                    days = TG_ANALYSIS_DAYS
                elif is_europe:
                    market = "EUROPA"
                    interval = "4h"
                    days = TG_ANALYSIS_DAYS
                elif is_asia:
                    market = "ASIA"
                    interval = "1h"
                    days = TG_ANALYSIS_DAYS
                elif is_emerging:
                    market = "EMERGENTE"
                    interval = "1h"
                    days = TG_ANALYSIS_DAYS
                else:
                    market = "US"
                    interval = "5m"
                    days = 5

            # Fetch data, signal, and stock info
            def _fetch_and_score():
                fetcher = LiveMarketFetcher()
                df = fetcher.get_intraday_data(symbol, interval=interval, days=days)
                if df.empty or len(df) < TG_MIN_BARS_ANALYSIS:
                    return None, None, None

                scorer = UnifiedSignalScorer()
                signal = scorer.generate_signal(df, symbol)

                # Try to get stock name
                stock_name = symbol
                try:
                    import yfinance as yf

                    ticker = yf.Ticker(symbol)
                    info = ticker.info
                    stock_name = info.get("shortName", info.get("longName", symbol))
                    if stock_name and len(stock_name) > 40:
                        stock_name = stock_name[:37] + "..."
                except Exception:
                    pass

                return df, signal, stock_name

            df, signal, stock_name = await asyncio.to_thread(_fetch_and_score)

            if df is None or signal is None:
                await update.message.reply_text(
                    f"No hay suficientes datos para {symbol}"
                )
                return

            if signal.price == 0:
                await update.message.reply_text(f"No se pudo analizar {symbol}")
                return

            # Check if symbol has position in any portfolio
            state = await self._get_cached_state()
            positions_in = []
            if state:
                # 2026-02-03: V4 has nested 'portfolios' key
                portfolios = _extract_portfolios(state)
                for pf_name in ["conservative", "hybrid", "smart", "carver", "max"]:
                    pf_data = portfolios.get(pf_name, {})
                    for pos in pf_data.get("position_details", []):
                        if pos.get("symbol") == symbol:
                            pf_short = {
                                "conservative": "CON",
                                "hybrid": "HYB",
                                "smart": "SMT",
                                "carver": "CVR",
                                "max": "MAX",
                            }
                            positions_in.append(pf_short.get(pf_name, pf_name.upper()))

            # Calculate percentages
            target_pct = ((signal.target / signal.price) - 1) * 100
            stop_pct = ((signal.stop_loss / signal.price) - 1) * 100

            # Extract component scores
            trend_score = signal.components.get("trend", 0)
            momentum_score = signal.components.get("momentum", 0)
            volume_score = signal.components.get("volume", 0)
            volatility_score = signal.components.get("volatility", 0)

            # New indicators
            efficiency_ratio = getattr(signal, "efficiency_ratio", None)
            volume_mult = getattr(signal, "volume_multiplier", None)
            atr = getattr(signal, "atr", None)

            # Determine trend direction
            macd_bullish = momentum_score > 0
            trend_dir = (
                "Alcista"
                if trend_score > 0
                else "Bajista"
                if trend_score < 0
                else "Neutral"
            )

            # Build message
            msg = f"<b>{symbol}</b> - {stock_name}\n"
            msg += f"<code>{market} | {interval.upper()}</code>\n"
            if positions_in:
                msg += f"<b>POSICION EN:</b> {', '.join(positions_in)}\n"
            msg += "\n"

            msg += "<b>SENAL</b>\n"
            msg += f"<pre>Direccion: {signal.direction}\n"
            msg += f"Score:     {signal.score:+.0f}/100\n"
            msg += f"Calidad:   {signal.entry_quality}\n"
            msg += f"Confianza: {signal.confidence*100:.0f}%</pre>\n\n"

            msg += "<b>NIVELES</b>\n"
            if signal.price > 100:
                msg += f"<pre>Precio:  ${signal.price:.0f}\n"
                msg += f"Target:  ${signal.target:.0f} ({target_pct:+.1f}%)\n"
                msg += f"Stop:    ${signal.stop_loss:.0f} ({stop_pct:+.1f}%)\n"
            else:
                msg += f"<pre>Precio:  ${signal.price:.2f}\n"
                msg += f"Target:  ${signal.target:.2f} ({target_pct:+.1f}%)\n"
                msg += f"Stop:    ${signal.stop_loss:.2f} ({stop_pct:+.1f}%)\n"
            msg += f"R:R:     {signal.risk_reward:.2f}x</pre>\n\n"

            msg += "<b>COMPONENTES</b>\n"
            msg += f"<pre>Trend:      {trend_score:+5.0f}  {trend_dir}\n"
            msg += f"Momentum:   {momentum_score:+5.0f}  {'MACD+' if macd_bullish else 'MACD-'}\n"
            msg += f"Volume:     {volume_score:+5.0f}\n"
            msg += f"Volatility: {volatility_score:+5.0f}  {signal.volatility_regime}</pre>\n\n"

            msg += "<b>FILTROS ENTRY</b>\n<pre>"
            # Efficiency Ratio
            er_ok = (
                efficiency_ratio is not None
                and efficiency_ratio >= MIN_EFFICIENCY_RATIO
            )
            er_str = f"{efficiency_ratio:.2f}" if efficiency_ratio else "N/A"
            er_status = "OK" if er_ok else "!!"
            msg += f"ER:     {er_str:>5} {er_status} (min {MIN_EFFICIENCY_RATIO})\n"

            # Volume multiplier
            vol_ok = volume_mult is not None and volume_mult >= MIN_VOLUME_MULT
            vol_str = f"{volume_mult:.1f}x" if volume_mult else "N/A"
            vol_status = "OK" if vol_ok else "!!"
            msg += f"Vol:    {vol_str:>5} {vol_status} (min {MIN_VOLUME_MULT}x)\n"

            # R:R
            rr_ok = signal.risk_reward >= MIN_RISK_REWARD
            rr_status = "OK" if rr_ok else "!!"
            msg += f"R:R:    {signal.risk_reward:>5.2f} {rr_status} (min {MIN_RISK_REWARD})\n"

            # ATR
            if atr:
                msg += f"ATR:    {atr:>5.2f}</pre>"
            else:
                msg += "</pre>"

            await update.message.reply_text(msg, parse_mode="HTML")
        except Exception as e:
            logger.exception(f"Error in cmd_analyze: {e}")
            await update.message.reply_text(self._format_error("analizar simbolo"))

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V4 portfolio status with full stats (5 portfolios)."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
        try:
            # B1 FIX: Use cached state for performance
            state = await self._get_cached_state()

            if state is None:
                await update.message.reply_text(
                    "V4 no ha iniciado aun. Ejecuta: python paper_trader_v4.py"
                )
                return

            # Generate full status
            msg = await self._format_full_status(state)
            # FIX (2026-02-01): Truncate to 4096 chars to prevent BadRequest
            msg = self._truncate_message(msg)

            await update.message.reply_text(msg, parse_mode="HTML")
        except Exception as e:
            logger.exception(f"Error in cmd_status: {e}")
            await update.message.reply_text(self._format_error("obtener status"))

    async def _format_status_summary(self, state: dict) -> str:
        """Format a quick status summary for the main status command."""
        # 2026-01-29: Updated to 5 portfolios (added MAX)
        # 2026-02-03: V4 has nested 'portfolios' key
        portfolios = _extract_portfolios(state)
        con = portfolios.get("conservative", {})
        hybrid = portfolios.get("hybrid", {})
        smart = portfolios.get("smart", {})
        carver = portfolios.get("carver", {})
        max_portfolio = portfolios.get("max", {})

        # Fetch live prices for all positions (run in thread to avoid blocking)
        all_symbols = []
        for portfolio in [con, hybrid, smart, carver, max_portfolio]:
            for pos in portfolio.get("position_details", []):
                if pos["symbol"] not in all_symbols:
                    all_symbols.append(pos["symbol"])
        live_prices = await self._fetch_prices_with_timeout(all_symbols)

        # Calculate unrealized P&L and commissions from open positions
        def calc_open_positions(positions):
            gross_pnl = 0.0
            entry_fees = 0.0
            for pos in positions:
                current = live_prices.get(
                    pos["symbol"], pos.get("current_price", pos["entry_price"])
                )
                entry = pos["entry_price"]
                shares = pos["shares"]
                entry_fees += pos.get("entry_commission", 0)
                if pos["direction"] == "long":
                    gross_pnl += (current - entry) * shares
                else:  # short
                    gross_pnl += (entry - current) * shares
            # Expected exit fees ~ entry fees (same calculation)
            expected_exit_fees = entry_fees
            return gross_pnl, entry_fees, expected_exit_fees

        # Calculate realized P&L from closed trades
        def calc_closed_trades(trades):
            realized_pnl = 0.0  # NET (already has fees subtracted)
            for t in trades:
                pnl = t.get("pnl", 0)
                realized_pnl += pnl
            return realized_pnl

        # Calculate for each portfolio (5 portfolios)
        con_unrealized, con_open_entry, con_open_exit = calc_open_positions(
            con.get("position_details", [])
        )
        hybrid_unrealized, hybrid_open_entry, hybrid_open_exit = calc_open_positions(
            hybrid.get("position_details", [])
        )
        smart_unrealized, smart_open_entry, smart_open_exit = calc_open_positions(
            smart.get("position_details", [])
        )
        carver_unrealized, carver_open_entry, carver_open_exit = calc_open_positions(
            carver.get("position_details", [])
        )
        max_unrealized, max_open_entry, max_open_exit = calc_open_positions(
            max_portfolio.get("position_details", [])
        )

        con_realized = calc_closed_trades(con.get("trades_history", []))
        hybrid_realized = calc_closed_trades(hybrid.get("trades_history", []))
        smart_realized = calc_closed_trades(smart.get("trades_history", []))
        carver_realized = calc_closed_trades(carver.get("trades_history", []))
        max_realized = calc_closed_trades(max_portfolio.get("trades_history", []))

        # Total P&L = realized (net) + unrealized (gross) - open fees (entry + expected exit)
        con_total = con_realized + con_unrealized - con_open_entry - con_open_exit
        hybrid_total = (
            hybrid_realized + hybrid_unrealized - hybrid_open_entry - hybrid_open_exit
        )
        smart_total = (
            smart_realized + smart_unrealized - smart_open_entry - smart_open_exit
        )
        carver_total = (
            carver_realized + carver_unrealized - carver_open_entry - carver_open_exit
        )
        max_total = max_realized + max_unrealized - max_open_entry - max_open_exit

        # FIX: Read initial_capital from state instead of hardcoding 10000
        con_initial = con.get("initial_capital", 10000)
        hybrid_initial = hybrid.get("initial_capital", 10000)
        smart_initial = smart.get("initial_capital", 10000)
        carver_initial = carver.get("initial_capital", 10000)
        max_initial = max_portfolio.get("initial_capital", 10000)

        # Equity
        con_equity = con_initial + con_total
        hybrid_equity = hybrid_initial + hybrid_total
        smart_equity = smart_initial + smart_total
        carver_equity = carver_initial + carver_total
        max_equity = max_initial + max_total

        # Helper for consistent money formatting
        def fmt_money(val):
            return f"${val:>+5,.0f}"

        # Format comparison (5 portfolios)
        msg = "<b>V4 PORTFOLIO (5)</b>\n\n"
        msg += "<pre>"
        msg += f"{'':6}{'CON':>7}{'HYB':>7}{'SMT':>7}{'CVR':>7}{'MAX':>7}\n"
        msg += f"{'='*41}\n"
        msg += f"{'Eq':<6}{fmt_money(con_equity):>7}{fmt_money(hybrid_equity):>7}{fmt_money(smart_equity):>7}{fmt_money(carver_equity):>7}{fmt_money(max_equity):>7}\n"
        msg += f"{'PnL':<6}{fmt_money(con_total):>7}{fmt_money(hybrid_total):>7}{fmt_money(smart_total):>7}{fmt_money(carver_total):>7}{fmt_money(max_total):>7}\n"
        msg += f"{'Pos':<6}{con.get('open_positions', 0):>7}{hybrid.get('open_positions', 0):>7}{smart.get('open_positions', 0):>7}{carver.get('open_positions', 0):>7}{max_portfolio.get('open_positions', 0):>7}\n"
        msg += f"{'WR':<6}{con.get('win_rate', 0):>6.0f}%{hybrid.get('win_rate', 0):>6.0f}%{smart.get('win_rate', 0):>6.0f}%{carver.get('win_rate', 0):>6.0f}%{max_portfolio.get('win_rate', 0):>6.0f}%\n"
        msg += "</pre>"

        # Winner
        pnls = [
            ("CON", con_total),
            ("HYBRID", hybrid_total),
            ("SMART", smart_total),
            ("CARVER", carver_total),
            ("MAX", max_total),
        ]
        pnls.sort(key=lambda x: x[1], reverse=True)
        winner = pnls[0]
        if winner[1] > pnls[1][1]:
            msg += f"\nLider: {winner[0]}: ${winner[1]:+,.0f}"
        else:
            msg += "\nEmpate!"

        # Regime - SPY and Crypto (read from v4_signals.json)
        spy_regime, crypto_regime = await self._get_regime_from_signals()
        msg += f" | SPY: {spy_regime} | Crypto: {crypto_regime}"

        msg += "\n\n<i>Selecciona una opcion:</i>"

        return msg

    async def _format_full_status(self, state: dict) -> str:
        """Format full status with all stats and open positions table."""
        # 2026-01-29: Updated to 5 portfolios (added MAX)
        # 2026-02-03: V4 has nested 'portfolios' key
        portfolios = _extract_portfolios(state)
        con = portfolios.get("conservative", {})
        hybrid = portfolios.get("hybrid", {})
        smart = portfolios.get("smart", {})
        carver = portfolios.get("carver", {})
        max_portfolio = portfolios.get("max", {})

        # Collect all symbols from all portfolios
        all_positions = {}  # symbol -> {portfolio: position}
        for pname, pdata in [
            ("CON", con),
            ("HYB", hybrid),
            ("SMT", smart),
            ("CVR", carver),
            ("MAX", max_portfolio),
        ]:
            for pos in pdata.get("position_details", []):
                symbol = pos["symbol"]
                if symbol not in all_positions:
                    all_positions[symbol] = {}
                all_positions[symbol][pname] = pos

        # Fetch live prices with timeout (D3)
        all_symbols = list(all_positions.keys())
        live_prices = (
            await self._fetch_prices_with_timeout(all_symbols) if all_symbols else {}
        )

        # E1 FIX: Use extracted class method instead of nested function
        stats = {
            "CON": self._calc_portfolio_stats(con, live_prices),
            "HYB": self._calc_portfolio_stats(hybrid, live_prices),
            "SMT": self._calc_portfolio_stats(smart, live_prices),
            "CVR": self._calc_portfolio_stats(carver, live_prices),
            "MAX": self._calc_portfolio_stats(max_portfolio, live_prices),
        }

        # Helper for money formatting with proper spacing
        def fmt_equity(val):
            """Format equity/cash (always positive, with thousands separator)."""
            return f"${val:>7,.0f}"

        def fmt_pnl(val):
            """Format P&L values (with sign and thousands separator)."""
            return f"${val:>+7,.0f}"

        def fmt_wl(wins, losses):
            """Format win/loss as W/L."""
            return f"{wins:>3}/{losses:<3}"

        # Build message - 5 columns (7 chars each for 5 portfolios, better spacing)
        msg = "<b>📊 PORTFOLIO STATUS</b>\n\n<pre>"
        msg += f"{'':8}{'CON':>7} {'HYB':>7} {'SMT':>7} {'CVR':>7} {'MAX':>7}\n"
        msg += "═" * 44 + "\n"

        # Helper for formatting (5 portfolios) with proper spacing
        def fmt_eq5(val):
            return f"{val:>7,.0f}"

        def fmt_pnl5(val):
            return f"{val:>+7,.0f}"

        # Main stats - $ in row labels
        msg += f"{'Equity':<8}{fmt_eq5(stats['CON']['equity'])} {fmt_eq5(stats['HYB']['equity'])} {fmt_eq5(stats['SMT']['equity'])} {fmt_eq5(stats['CVR']['equity'])} {fmt_eq5(stats['MAX']['equity'])}\n"
        msg += f"{'Cash':<8}{fmt_eq5(stats['CON']['cash'])} {fmt_eq5(stats['HYB']['cash'])} {fmt_eq5(stats['SMT']['cash'])} {fmt_eq5(stats['CVR']['cash'])} {fmt_eq5(stats['MAX']['cash'])}\n"
        msg += "─" * 44 + "\n"
        msg += f"{'Real $':<8}{fmt_pnl5(stats['CON']['realized'])} {fmt_pnl5(stats['HYB']['realized'])} {fmt_pnl5(stats['SMT']['realized'])} {fmt_pnl5(stats['CVR']['realized'])} {fmt_pnl5(stats['MAX']['realized'])}\n"
        msg += f"{'Unrl $':<8}{fmt_pnl5(stats['CON']['unrealized'])} {fmt_pnl5(stats['HYB']['unrealized'])} {fmt_pnl5(stats['SMT']['unrealized'])} {fmt_pnl5(stats['CVR']['unrealized'])} {fmt_pnl5(stats['MAX']['unrealized'])}\n"

        # All broker fees (shown as negative)
        def fmt_fees(val):
            return f"{-val:>+7,.0f}"  # Show as negative

        msg += f"{'Fees $':<8}{fmt_fees(stats['CON']['fees'])} {fmt_fees(stats['HYB']['fees'])} {fmt_fees(stats['SMT']['fees'])} {fmt_fees(stats['CVR']['fees'])} {fmt_fees(stats['MAX']['fees'])}\n"
        msg += f"{'Tot $':<8}{fmt_pnl5(stats['CON']['total'])} {fmt_pnl5(stats['HYB']['total'])} {fmt_pnl5(stats['SMT']['total'])} {fmt_pnl5(stats['CVR']['total'])} {fmt_pnl5(stats['MAX']['total'])}\n"
        msg += "─" * 44 + "\n"

        # FIX (2026-02-05): Separate Positions and WR rows as requested
        msg += f"{'Pos':<8}{stats['CON']['positions']:>7} {stats['HYB']['positions']:>7} {stats['SMT']['positions']:>7} {stats['CVR']['positions']:>7} {stats['MAX']['positions']:>7}\n"
        msg += f"{'Trades':<8}{stats['CON']['trades']:>7} {stats['HYB']['trades']:>7} {stats['SMT']['trades']:>7} {stats['CVR']['trades']:>7} {stats['MAX']['trades']:>7}\n"
        # WR now on its own line (uses partial exit calculation)
        msg += f"{'WR%':<8}{stats['CON']['win_rate']:>6.0f}% {stats['HYB']['win_rate']:>6.0f}% {stats['SMT']['win_rate']:>6.0f}% {stats['CVR']['win_rate']:>6.0f}% {stats['MAX']['win_rate']:>6.0f}%\n"
        # Portfolio Heat row (risk if all stops hit)
        msg += f"{'Heat':<8}{stats['CON']['heat']:>6.1f}% {stats['HYB']['heat']:>6.1f}% {stats['SMT']['heat']:>6.1f}% {stats['CVR']['heat']:>6.1f}% {stats['MAX']['heat']:>6.1f}%\n"
        # Sharpe Ratio row (risk-adjusted returns, using % returns)
        msg += f"{'Sharpe%':<8}{stats['CON']['sharpe']:>7.1f} {stats['HYB']['sharpe']:>7.1f} {stats['SMT']['sharpe']:>7.1f} {stats['CVR']['sharpe']:>7.1f} {stats['MAX']['sharpe']:>7.1f}\n"

        # Open positions table (if any)
        if all_positions:
            msg += "\n"
            msg += f"{'':8}{'CON':>7} {'HYB':>7} {'SMT':>7} {'CVR':>7} {'MAX':>7}\n"
            msg += "═" * 44 + "\n"

            # Sort by market: Europe, US, Crypto, Asia
            def market_sort_key(sym):
                if any(sym.endswith(s) for s in [".L", ".MC", ".PA", ".MI", ".DE"]):
                    return (0, sym)  # Europe first
                elif "-USD" in sym:
                    return (2, sym)  # Crypto
                elif any(sym.endswith(s) for s in [".T", ".SI", ".HK", ".NS"]):
                    return (3, sym)  # Asia
                else:
                    return (1, sym)  # US stocks

            for symbol in sorted(all_positions.keys(), key=market_sort_key):
                pos_data = all_positions[symbol]
                sym_short = symbol[:7].ljust(8)
                row = f"{sym_short}"
                for pname in ["CON", "HYB", "SMT", "CVR", "MAX"]:
                    if pname in pos_data:
                        pos = pos_data[pname]
                        price = live_prices.get(
                            symbol, pos.get("current_price", pos.get("entry_price", 0))
                        )
                        pnl = self._calc_position_pnl(
                            pos, price
                        )  # E1: Use extracted method
                        row += f"{pnl:>+7.0f} "
                    else:
                        row += f"{'·':>7} "  # Use dot for empty positions
                msg += row.rstrip() + "\n"

        msg += "</pre>\n"

        # Leader and regime with percentage
        totals = [
            (name, stats[name]["total"]) for name in ["CON", "HYB", "SMT", "CVR", "MAX"]
        ]
        totals.sort(key=lambda x: x[1], reverse=True)
        winner = totals[0]
        initial_capital = 10000  # Base capital for percentage calc
        if winner[1] > totals[1][1]:
            pct = (winner[1] / initial_capital) * 100 if initial_capital > 0 else 0
            leader_str = f"🏆 {winner[0]}: ${winner[1]:+,.0f} ({pct:+.1f}%)"
        else:
            leader_str = "🏆 TIED"

        # Regime with semantic emojis
        # FIX (2026-02-04): Use centralized helper to read regime from v4_signals.json
        spy_regime, crypto_regime = await self._get_regime_from_signals()
        spy_emoji = (
            "🐂" if spy_regime == "BULL" else "🐻" if spy_regime == "BEAR" else "➡️"
        )
        crypto_emoji = (
            "🐂"
            if crypto_regime == "BULL"
            else "🐻"
            if crypto_regime == "BEAR"
            else "➡️"
        )
        msg += f"{leader_str}\n{spy_emoji} SPY: {spy_regime} | {crypto_emoji} Crypto: {crypto_regime}\n"

        # System status indicators
        stop_file = Path(__file__).parent / "STOP_TRADING"
        is_paused = stop_file.exists()

        # Check IB Live V4 trader status (2026-02-06: migrated to V4 heartbeat)
        ib_running, ib_hb = self._check_ib_v4_heartbeat()

        # FIX (2026-02-04): Simplified status line - removed V4 sync section (V4 is now primary)
        status_line = ""
        if is_paused:
            status_line += "⏸️ PAUSED"
        else:
            status_line += "▶️ Running"

        if ib_running and ib_hb:
            ib_portfolio = ib_hb.get("portfolio", "?")
            ib_eq = ib_hb.get("equity", 0)
            ib_dry = " DRY" if ib_hb.get("dry_run") else ""
            status_line += f" | 🟢 IB {ib_portfolio}{ib_dry} ${ib_eq:,.0f}"
        else:
            status_line += " | ⚫ IB off"

        msg += f"\n{status_line}"

        # Quote of the day
        quotes = [
            "The market doesn't owe you anything.",
            "In trading, the impossible happens about twice a year.",
            "Risk comes from not knowing what you're doing.",
            "The trend is your friend until the end.",
            "Cut your losses short, let your winners run.",
        ]
        msg += f"\n\n💡 {random.choice(quotes)}"

        return msg

    async def _format_signals_nav(self) -> str:
        """Format signals for navigation callback (reuses cmd_signals logic)."""
        signals_file = Path(__file__).parent / "data" / "v4_signals.json"
        data = await async_read_json(signals_file)

        if data is None:
            return "V4 no ha escaneado aun. Espera al proximo ciclo."

        signals = data.get("signals", [])
        regime = data.get("regime", "N/A")
        crypto_regime = data.get("crypto_regime", "N/A")

        if not signals:
            return f"<b>SIGNALS</b>\n\nNo hay señales | SPY: {regime} | BTC: {crypto_regime}"

        # Simple format for callback (shorter than full cmd_signals)
        msg = f"<b>SIGNALS</b> (SPY: {regime} | BTC: {crypto_regime})\n\n<pre>"
        for s in signals[:TG_MAX_SIGNALS_NAV]:
            symbol = s["symbol"][:8].ljust(8)
            score = s.get("score", 0)
            quality = s.get("entry_quality", "")[:3]
            msg += f"{symbol} {score:>+5.0f} {quality}\n"
        msg += "</pre>"
        return msg

    async def _format_regime_nav(self) -> str:
        """Format regime for navigation callback."""
        if not REGIME_AVAILABLE:
            return "Regime detector not available"

        try:
            # B3 FIX: Use singleton instead of creating new instance
            detector = self._get_regime_detector()
            if detector is None:
                return "Regime detector not available"
            # H2 FIX: Use to_thread for blocking regime detector call
            regime, details = await asyncio.to_thread(detector.detect_regime)

            msg = "<b>MARKET REGIME</b>\n\n"
            msg += f"Global (SPY): <b>{regime}</b>\n"
            msg += f"VIX: {details.get('vix', 'N/A')}\n"
            msg += f"Trend: {details.get('trend', 'N/A')}\n"
            msg += f"Breadth: {details.get('breadth', 'N/A')}"
            return msg
        except Exception as e:
            return f"Error: {str(e)[:50]}"

    async def _format_sectors_nav(self) -> str:
        """Format sector ranking for navigation callback."""
        try:
            # H2 FIX: Use to_thread for blocking sector ranking
            def _get_ranking():
                from src.regime.sector_ranking import get_sector_ranker

                ranker = get_sector_ranker()
                return ranker.get_sector_ranking()

            ranking = await asyncio.to_thread(_get_ranking)

            msg = "<b>SECTOR MOMENTUM</b>\n\n<pre>"
            msg += f"{'Rank':<5}{'Sector':<18}{'Score':>8}\n"
            msg += "─" * 31 + "\n"
            for i, (sector, score) in enumerate(ranking[:TG_MAX_SECTORS_DISPLAY], 1):
                trend = "↑" if score > 1 else ("↓" if score < -1 else "→")
                msg += f"{i:<5}{sector:<18}{score:>+7.1f}%{trend}\n"
            msg += "</pre>"
            return msg
        except Exception as e:
            return f"Error: {str(e)[:50]}"

    async def _format_analytics_nav(self) -> str:
        """Format trade analytics for navigation callback."""
        if not ANALYTICS_AVAILABLE:
            return "Trade analytics not available"

        try:
            # H3 FIX: Use to_thread for blocking TradeAnalytics
            def _get_analytics():
                analytics = TradeAnalytics(
                    state_file=Path(__file__).parent / "data" / "paper_trading_v4.json"
                )
                return analytics.format_analytics_report()

            return await asyncio.to_thread(_get_analytics)
        except Exception as e:
            return f"Error: {str(e)[:50]}"

    async def _format_portfolio_detail(self, portfolio_name: str) -> str:
        """Format detailed view of a single portfolio."""
        v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
        state = await async_read_json(v3_state_file)

        if state is None:
            return "V4 no ha iniciado aun"

        # 2026-02-03: V4 has nested 'portfolios' key
        portfolios = _extract_portfolios(state)
        portfolio = portfolios.get(portfolio_name.lower(), {})
        if not portfolio:
            return f"Portfolio {portfolio_name} no encontrado"

        positions = portfolio.get("position_details", [])

        # Fetch live prices (run in thread to avoid blocking)
        all_symbols = [p["symbol"] for p in positions]
        live_prices = await self._fetch_prices_with_timeout(all_symbols)

        # E1 FIX: Use extracted method for portfolio stats
        stats = self._calc_portfolio_stats(portfolio, live_prices)

        # Extract values from stats dict
        equity = stats["equity"]
        cash = stats["cash"]
        realized = stats["realized"]
        unrealized = stats["unrealized"]
        total_pnl = stats["total"]
        wins = stats["wins"]
        losses = stats["losses"]
        win_rate = stats["win_rate"]
        avg_win = stats["avg_win"]
        avg_loss = stats["avg_loss"]

        name_display = portfolio_name.upper()
        # 2026-01-29: Updated to 5 portfolios (added MAX)
        emoji_map = {
            "conservative": "C",
            "hybrid": "H",
            "smart": "S",
            "carver": "V",
            "max": "M",
        }
        emoji = emoji_map.get(portfolio_name, "X")

        msg = f"<b>{emoji} {name_display}</b>\n\n"
        msg += "<pre>"
        msg += f"Equity:     ${equity:>8,.0f}\n"
        msg += f"Cash:       ${cash:>8,.0f}\n"
        msg += f"Realized:   ${realized:>+8,.0f}\n"
        msg += f"Unrealized: ${unrealized:>+8,.0f}\n"
        msg += f"Total P&L:  ${total_pnl:>+8,.0f}\n"
        msg += "\n"
        msg += f"Positions:  {len(positions):>8}\n"
        msg += f"Trades:     {portfolio.get('total_trades', 0):>8}\n"
        msg += f"Win/Loss:   {wins}/{losses:>6}\n"
        msg += f"Win Rate:   {win_rate:>7.0f}%\n"
        msg += f"Avg Win:    ${avg_win:>+8,.0f}\n"
        msg += f"Avg Loss:   ${avg_loss:>+8,.0f}\n"
        msg += "</pre>"

        # Show positions if any
        if positions:
            msg += "\n<b>Posiciones:</b>\n<pre>"
            for pos in positions[:TG_MAX_POSITIONS_PER_PORTFOLIO]:
                symbol = pos["symbol"][:8].ljust(8)
                current = live_prices.get(
                    pos["symbol"], pos.get("current_price", pos["entry_price"])
                )
                entry = pos["entry_price"]
                direction = pos["direction"]
                shares = pos["shares"]
                if direction == "long":
                    pnl = (current - entry) * shares
                else:
                    pnl = (entry - current) * shares
                msg += f"  {symbol} ${pnl:>+6.0f}\n"
            msg += "</pre>"

        return msg

    async def _format_all_portfolios(self) -> str:
        """Format the full comparison view (original status format)."""
        v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
        state = await async_read_json(v3_state_file)

        if state is None:
            return "V4 no ha iniciado aun"

        # 2026-01-29: Updated to 5 portfolios (added MAX)
        # 2026-02-03: V4 has nested 'portfolios' key
        portfolios = _extract_portfolios(state)
        con = portfolios.get("conservative", {})
        hybrid = portfolios.get("hybrid", {})
        smart = portfolios.get("smart", {})
        carver = portfolios.get("carver", {})
        max_portfolio = portfolios.get("max", {})

        # Fetch live prices for all positions
        all_symbols = []
        for portfolio in [con, hybrid, smart, carver, max_portfolio]:
            for pos in portfolio.get("position_details", []):
                if pos["symbol"] not in all_symbols:
                    all_symbols.append(pos["symbol"])
        live_prices = await self._fetch_prices_with_timeout(all_symbols)

        # Calculate unrealized P&L and commissions from open positions
        def calc_open_positions(positions):
            gross_pnl = 0.0
            entry_fees = 0.0
            for pos in positions:
                current = live_prices.get(
                    pos["symbol"], pos.get("current_price", pos["entry_price"])
                )
                entry = pos["entry_price"]
                shares = pos["shares"]
                entry_fees += pos.get("entry_commission", 0)
                if pos["direction"] == "long":
                    gross_pnl += (current - entry) * shares
                else:  # short
                    gross_pnl += (entry - current) * shares
            # Expected exit fees ~ entry fees (same calculation)
            expected_exit_fees = entry_fees
            return gross_pnl, entry_fees, expected_exit_fees

        # Calculate realized P&L and trade stats from closed trades
        # FIX: Combine partial + final exits by position_id for accurate WR
        def calc_closed_trades(trades):
            realized_pnl = 0.0  # NET (already has fees subtracted)

            # Group trades by position_id to combine partials
            position_pnls: dict[str, float] = {}
            for t in trades:
                pnl = t.get("pnl", 0)
                realized_pnl += pnl

                # Use position_id if available, else generate one from symbol+entry_time
                pos_id = t.get("position_id", "")
                if not pos_id:
                    # Fallback for old trades without position_id
                    entry = t.get("entry_time", t.get("symbol", ""))
                    pos_id = f"{t.get('symbol', '')}_{entry}"

                position_pnls[pos_id] = position_pnls.get(pos_id, 0) + pnl

            # Count wins/losses based on combined position P&L
            wins = [p for p in position_pnls.values() if p > 0]
            losses = [p for p in position_pnls.values() if p < 0]

            avg_win = sum(wins) / len(wins) if wins else 0
            avg_loss = sum(losses) / len(losses) if losses else 0
            return realized_pnl, avg_win, avg_loss

        # Calculate for each portfolio (5 portfolios)
        con_unrealized, con_open_entry, con_open_exit = calc_open_positions(
            con.get("position_details", [])
        )
        hybrid_unrealized, hybrid_open_entry, hybrid_open_exit = calc_open_positions(
            hybrid.get("position_details", [])
        )
        smart_unrealized, smart_open_entry, smart_open_exit = calc_open_positions(
            smart.get("position_details", [])
        )
        carver_unrealized, carver_open_entry, carver_open_exit = calc_open_positions(
            carver.get("position_details", [])
        )
        max_unrealized, max_open_entry, max_open_exit = calc_open_positions(
            max_portfolio.get("position_details", [])
        )

        con_realized, con_avg_win, con_avg_loss = calc_closed_trades(
            con.get("trades_history", [])
        )
        hybrid_realized, hybrid_avg_win, hybrid_avg_loss = calc_closed_trades(
            hybrid.get("trades_history", [])
        )
        smart_realized, smart_avg_win, smart_avg_loss = calc_closed_trades(
            smart.get("trades_history", [])
        )
        carver_realized, carver_avg_win, carver_avg_loss = calc_closed_trades(
            carver.get("trades_history", [])
        )
        max_realized, max_avg_win, max_avg_loss = calc_closed_trades(
            max_portfolio.get("trades_history", [])
        )

        # Total P&L = realized (net) + unrealized (gross) - open fees (entry + expected exit)
        con_total = con_realized + con_unrealized - con_open_entry - con_open_exit
        hybrid_total = (
            hybrid_realized + hybrid_unrealized - hybrid_open_entry - hybrid_open_exit
        )
        smart_total = (
            smart_realized + smart_unrealized - smart_open_entry - smart_open_exit
        )
        carver_total = (
            carver_realized + carver_unrealized - carver_open_entry - carver_open_exit
        )
        max_total = max_realized + max_unrealized - max_open_entry - max_open_exit

        # FIX: Read initial_capital from state instead of hardcoding 10000
        con_initial = con.get("initial_capital", 10000)
        hybrid_initial = hybrid.get("initial_capital", 10000)
        smart_initial = smart.get("initial_capital", 10000)
        carver_initial = carver.get("initial_capital", 10000)
        max_initial = max_portfolio.get("initial_capital", 10000)

        # Cash from state
        con_cash = con.get("cash", con_initial)
        hybrid_cash = hybrid.get("cash", hybrid_initial)
        smart_cash = smart.get("cash", smart_initial)
        carver_cash = carver.get("cash", carver_initial)
        max_cash = max_portfolio.get("cash", max_initial)

        # Equity
        con_equity = con_initial + con_total
        hybrid_equity = hybrid_initial + hybrid_total
        smart_equity = smart_initial + smart_total
        carver_equity = carver_initial + carver_total
        max_equity = max_initial + max_total

        # Helper for consistent money formatting (5 portfolios - narrower)
        def fmt_money(val):
            return f"${val:>+5,.0f}"

        # Format comparison (5 portfolios)
        msg = "<b>V4 PORTFOLIO (5)</b>\n\n"
        msg += "<pre>"
        msg += f"{'':6}{'CON':>7}{'HYB':>7}{'SMT':>7}{'CVR':>7}{'MAX':>7}\n"
        msg += f"{'='*41}\n"
        msg += f"{'Eq':<6}{fmt_money(con_equity):>7}{fmt_money(hybrid_equity):>7}{fmt_money(smart_equity):>7}{fmt_money(carver_equity):>7}{fmt_money(max_equity):>7}\n"
        msg += f"{'Cash':<6}{fmt_money(con_cash):>7}{fmt_money(hybrid_cash):>7}{fmt_money(smart_cash):>7}{fmt_money(carver_cash):>7}{fmt_money(max_cash):>7}\n"
        msg += f"{'Real':<6}{fmt_money(con_realized):>7}{fmt_money(hybrid_realized):>7}{fmt_money(smart_realized):>7}{fmt_money(carver_realized):>7}{fmt_money(max_realized):>7}\n"
        msg += f"{'Unrl':<6}{fmt_money(con_unrealized):>7}{fmt_money(hybrid_unrealized):>7}{fmt_money(smart_unrealized):>7}{fmt_money(carver_unrealized):>7}{fmt_money(max_unrealized):>7}\n"
        msg += f"{'Tot':<6}{fmt_money(con_total):>7}{fmt_money(hybrid_total):>7}{fmt_money(smart_total):>7}{fmt_money(carver_total):>7}{fmt_money(max_total):>7}\n"
        msg += f"{'Pos':<6}{con.get('open_positions', 0):>7}{hybrid.get('open_positions', 0):>7}{smart.get('open_positions', 0):>7}{carver.get('open_positions', 0):>7}{max_portfolio.get('open_positions', 0):>7}\n"
        msg += f"{'Trd':<6}{con.get('total_trades', 0):>7}{hybrid.get('total_trades', 0):>7}{smart.get('total_trades', 0):>7}{carver.get('total_trades', 0):>7}{max_portfolio.get('total_trades', 0):>7}\n"
        msg += f"{'WR':<6}{con.get('win_rate', 0):>6.0f}%{hybrid.get('win_rate', 0):>6.0f}%{smart.get('win_rate', 0):>6.0f}%{carver.get('win_rate', 0):>6.0f}%{max_portfolio.get('win_rate', 0):>6.0f}%\n"
        msg += "</pre>"

        # Winner
        pnls = [
            ("CON", con_total),
            ("HYB", hybrid_total),
            ("SMT", smart_total),
            ("CVR", carver_total),
            ("MAX", max_total),
        ]
        pnls.sort(key=lambda x: x[1], reverse=True)
        winner = pnls[0]
        if winner[1] > pnls[1][1]:
            msg += f"Lider: {winner[0]}: ${winner[1]:+,.0f}"
        else:
            msg += "Empate!"

        # Regime - SPY and Crypto (read from v4_signals.json)
        spy_regime, crypto_regime = await self._get_regime_from_signals()
        msg += f" | SPY: {spy_regime} | Crypto: {crypto_regime}"

        return msg

    async def _format_positions_summary(self) -> str:
        """Format positions summary for callback."""
        v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
        state = await async_read_json(v3_state_file)

        if state is None:
            return "V4 no ha iniciado aun"

        # 2026-01-29: Updated to 5 portfolios (added MAX)
        # 2026-02-03: V4 has nested 'portfolios' key
        portfolios = _extract_portfolios(state)
        con = portfolios.get("conservative", {})
        hybrid = portfolios.get("hybrid", {})
        smart = portfolios.get("smart", {})
        carver = portfolios.get("carver", {})
        max_portfolio = portfolios.get("max", {})

        con_positions = con.get("position_details", [])
        hybrid_positions = hybrid.get("position_details", [])
        smart_positions = smart.get("position_details", [])
        carver_positions = carver.get("position_details", [])
        max_positions = max_portfolio.get("position_details", [])

        if (
            not con_positions
            and not hybrid_positions
            and not smart_positions
            and not carver_positions
            and not max_positions
        ):
            return "No hay posiciones abiertas"

        # Fetch live prices (run in thread to avoid blocking)
        all_symbols = [
            p["symbol"]
            for p in con_positions
            + hybrid_positions
            + smart_positions
            + carver_positions
            + max_positions
        ]
        live_prices = await self._fetch_prices_with_timeout(list(set(all_symbols)))

        def format_positions(positions: list, portfolio_name: str) -> str:
            if not positions:
                return f"<b>{portfolio_name}</b>: -\n"

            total_pnl = 0.0
            msg = ""
            for pos in positions[:TG_MAX_POSITIONS_SUMMARY]:
                symbol = pos["symbol"]
                current = live_prices.get(
                    symbol, pos.get("current_price", pos["entry_price"])
                )
                entry = pos["entry_price"]
                shares = pos["shares"]
                if pos["direction"] == "long":
                    pnl = (current - entry) * shares
                else:
                    pnl = (entry - current) * shares
                total_pnl += pnl
                msg += f"  {symbol[:8]:<8} ${pnl:>+6.0f}\n"

            return f"<b>{portfolio_name} ({len(positions)})</b> ${total_pnl:>+,.0f}\n<pre>{msg}</pre>"

        msg = "<b>POSICIONES</b>\n\n"
        msg += format_positions(con_positions, "CON")
        msg += format_positions(hybrid_positions, "HYB")
        msg += format_positions(smart_positions, "SMT")
        msg += format_positions(carver_positions, "CVR")
        msg += format_positions(max_positions, "MAX")

        return msg

    async def _format_trades_summary(self) -> str:
        """Format trades summary for callback."""
        v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
        state = await async_read_json(v3_state_file)

        if state is None:
            return "V4 no ha iniciado aun"

        # 2026-01-29: Updated to 5 portfolios (added MAX)
        # 2026-02-03: V4 has nested 'portfolios' key
        portfolios = _extract_portfolios(state)
        con = portfolios.get("conservative", {})
        hybrid = portfolios.get("hybrid", {})
        smart = portfolios.get("smart", {})
        carver = portfolios.get("carver", {})
        max_portfolio = portfolios.get("max", {})

        con_trades = con.get("trades_history", [])
        hybrid_trades = hybrid.get("trades_history", [])
        smart_trades = smart.get("trades_history", [])
        carver_trades = carver.get("trades_history", [])
        max_trades = max_portfolio.get("trades_history", [])

        if (
            not con_trades
            and not hybrid_trades
            and not smart_trades
            and not carver_trades
            and not max_trades
        ):
            return "No hay trades en historial"

        def format_summary(portfolio_data: dict, name: str, trades: list) -> str:
            total = portfolio_data.get("total_trades", 0)
            wins = portfolio_data.get("wins", 0)
            losses = portfolio_data.get("losses", 0)
            wr = portfolio_data.get("win_rate", 0)
            realized_pnl = sum(t.get("pnl", 0) for t in trades)
            return f"<b>{name}</b>: {total}T | {wins}W/{losses}L | {wr:.0f}% | ${realized_pnl:>+,.0f}\n"

        def format_trades(trades: list, max_trades: int = 3) -> str:
            if not trades:
                return "  No trades yet\n"

            msg = "<pre>"
            for trade in trades[-max_trades:]:
                pnl = trade.get("pnl", 0)
                symbol = trade["symbol"][:8].ljust(8)
                msg += f"  {symbol} ${pnl:>+5.0f}\n"
            msg += "</pre>"
            return msg

        msg = "<b>TRADES</b>\n\n"
        msg += format_summary(con, "CON", con_trades)
        msg += format_trades(con_trades)
        msg += format_summary(hybrid, "HYB", hybrid_trades)
        msg += format_trades(hybrid_trades)
        msg += format_summary(smart, "SMT", smart_trades)
        msg += format_trades(smart_trades)
        msg += format_summary(carver, "CVR", carver_trades)
        msg += format_trades(carver_trades)
        msg += format_summary(max_portfolio, "MAX", max_trades)
        msg += format_trades(max_trades)

        return msg

    async def button_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle inline keyboard button clicks (C6)."""
        query = update.callback_query
        # FIX (2026-02-03): Check for None before accessing query attributes
        if query is None:
            logger.warning("button_callback received update with no callback_query")
            return
        await query.answer()

        data = query.data
        if data is None:
            logger.warning("button_callback received callback_query with no data")
            return

        # F2 FIX: Wrap callback processing with timeout to prevent hangs
        try:
            msg = await asyncio.wait_for(
                self._process_button_action(data), timeout=TG_BUTTON_CALLBACK_TIMEOUT
            )
            await query.edit_message_text(text=msg, parse_mode="HTML")
        except asyncio.TimeoutError:
            logger.warning(f"Button callback timed out for action: {data}")
            try:
                await query.edit_message_text(text="Timeout procesando solicitud.")
            except Exception as e:
                # P2-11 FIX: Log timeout message send failures
                logger.debug(f"Failed to send timeout message: {e}")
        except Exception as e:
            logger.exception(f"Error in button_callback: {e}")
            try:
                await query.edit_message_text(text="Error al procesar la solicitud.")
            except Exception as inner_e:
                logger.error(f"Failed to send error response: {inner_e}")

    async def _process_button_action(self, data: str) -> str:
        """Process button action and return message. Separated for timeout wrapper (F2)."""
        # 2026-01-29: Updated to 5 portfolios (added MAX)
        if data == "portfolio_conservative":
            return await self._format_portfolio_detail("conservative")
        elif data == "portfolio_hybrid":
            return await self._format_portfolio_detail("hybrid")
        elif data == "portfolio_smart":
            return await self._format_portfolio_detail("smart")
        elif data == "portfolio_carver":
            return await self._format_portfolio_detail("carver")
        elif data == "portfolio_max":
            return await self._format_portfolio_detail("max")
        elif data == "portfolio_all":
            return await self._format_all_portfolios()
        elif data == "positions":
            return await self._format_positions_summary()
        elif data == "trades":
            return await self._format_trades_summary()
        # Navigation buttons from new status view
        elif data == "nav_signals":
            return await self._format_signals_nav()
        elif data == "nav_regime":
            return await self._format_regime_nav()
        elif data == "nav_sectors":
            return await self._format_sectors_nav()
        elif data == "nav_analytics":
            return await self._format_analytics_nav()
        else:
            return "Accion desconocida"

    async def cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V4 positions for all portfolios."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
        try:
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
            state = await async_read_json(v3_state_file)

            if state is None:
                await update.message.reply_text("V4 no ha iniciado aun")
                return

            # 2026-01-29: Updated to 5 portfolios (added MAX)
            # 2026-02-03: V4 has nested 'portfolios' key
            portfolios = _extract_portfolios(state)
            con = portfolios.get("conservative", {})
            hybrid = portfolios.get("hybrid", {})
            smart = portfolios.get("smart", {})
            carver = portfolios.get("carver", {})
            max_portfolio = portfolios.get("max", {})

            con_positions = con.get("position_details", [])
            hybrid_positions = hybrid.get("position_details", [])
            smart_positions = smart.get("position_details", [])
            carver_positions = carver.get("position_details", [])
            max_positions = max_portfolio.get("position_details", [])

            if (
                not con_positions
                and not hybrid_positions
                and not smart_positions
                and not carver_positions
                and not max_positions
            ):
                await update.message.reply_text("No hay posiciones abiertas")
                return

            # Fetch live prices (run in thread to avoid blocking)
            all_symbols = [
                p["symbol"]
                for p in con_positions
                + hybrid_positions
                + smart_positions
                + carver_positions
                + max_positions
            ]
            live_prices = await self._fetch_prices_with_timeout(list(set(all_symbols)))

            def get_market_prefix(sym: str) -> str:
                """Get 2-char market prefix for symbol display."""
                if sym.endswith("-USD"):
                    return "CR"
                if any(
                    sym.endswith(s)
                    for s in [".L", ".PA", ".DE", ".MI", ".MC", ".AS", ".SW"]
                ):
                    return "EU"
                if any(sym.endswith(s) for s in [".T", ".HK", ".SI"]):
                    return "AS"
                if any(
                    sym.endswith(s) for s in [".NS", ".KS", ".AX", ".JO", ".SN", ".BA"]
                ):
                    return "EM"
                return "US"

            def format_positions(positions: list, portfolio_name: str) -> str:
                if not positions:
                    return ""

                total_pnl = 0.0
                pos_rows = []

                for pos in positions:
                    symbol = pos["symbol"]
                    direction = pos["direction"].upper()
                    entry_price = float(pos.get("entry_price", 0))
                    current = float(
                        live_prices.get(symbol, pos.get("current_price", entry_price))
                    )
                    shares = float(pos.get("shares", 0))
                    at_breakeven = pos.get("at_breakeven", False)
                    trailing_stop = pos.get("trailing_stop")
                    stop_loss = pos.get("stop_loss")
                    target = pos.get("target", 0)
                    partial_exit_done = pos.get("partial_exit_done", False)
                    entry_time_str = pos.get("entry_time", "")

                    if entry_price <= 0:
                        continue

                    # Calculate P&L
                    if direction == "LONG":
                        pnl = (current - entry_price) * shares
                    else:
                        pnl = (entry_price - current) * shares
                    total_pnl += pnl

                    # Effective stop (trailing or fixed)
                    effective_stop = trailing_stop if trailing_stop else stop_loss

                    # P&L at Stop Loss
                    pnl_sl = 0
                    if effective_stop and effective_stop > 0:
                        if direction == "LONG":
                            pnl_sl = (effective_stop - entry_price) * shares
                        else:
                            pnl_sl = (entry_price - effective_stop) * shares

                    # P&L at Partial TP (1.5% gain)
                    partial_tp_pct = 0.015
                    if direction == "LONG":
                        pnl_pt = entry_price * partial_tp_pct * shares
                    else:
                        pnl_pt = entry_price * partial_tp_pct * shares

                    # P&L at Target
                    pnl_tp = 0
                    if target and target > 0:
                        if direction == "LONG":
                            pnl_tp = (target - entry_price) * shares
                        else:
                            pnl_tp = (entry_price - target) * shares

                    # Entry datetime and duration
                    entry_display = "--/-- --:--"
                    dur_str = "--"
                    if entry_time_str:
                        try:
                            entry_dt = datetime.fromisoformat(
                                entry_time_str.replace("Z", "+00:00")
                            )
                            if entry_dt.tzinfo is not None:
                                entry_dt = entry_dt.replace(tzinfo=None)
                            entry_display = entry_dt.strftime("%d/%m %H:%M")
                            dur_mins = int(
                                (datetime.now() - entry_dt).total_seconds() // 60
                            )
                            if dur_mins >= 1440:
                                dur_str = f"{dur_mins // 1440}d"
                            elif dur_mins >= 60:
                                dur_str = f"{dur_mins // 60}h"
                            else:
                                dur_str = f"{dur_mins}m"
                        except (ValueError, TypeError):
                            pass

                    # Indicator: 🛡=protected/secured, ½=partial done
                    indicator = ""
                    if at_breakeven:
                        indicator = "🛡"
                    if partial_exit_done:
                        indicator = "½"

                    # Format row
                    mkt = get_market_prefix(symbol)
                    sym_short = symbol[:6]
                    dir_s = "L" if direction == "LONG" else "S"
                    qty_s = TradingTelegramBot._format_shares(shares)
                    bracket = f"[{pnl_sl:+.0f},{pnl_pt:+.0f},{pnl_tp:+.0f}]"
                    pnl_s = f"{pnl:+.0f}"

                    pos_rows.append(
                        {
                            "entry_dt": entry_time_str,
                            "line": f"{entry_display} {dur_str:>3} {mkt} {sym_short:<6} {dir_s} {qty_s:<5} {bracket} {pnl_s}{indicator}",
                        }
                    )

                if not pos_rows:
                    return ""

                # Sort by entry time (oldest first)
                pos_rows.sort(key=lambda x: x["entry_dt"])

                msg = (
                    f"\n<b>{portfolio_name} ({len(pos_rows)})</b> ${total_pnl:+,.0f}\n"
                )
                msg += "<pre>DATE  TIME  DUR MK SYMBOL D QTY   [SL,PT,TP] PNL\n"
                msg += "─" * 48 + "\n"
                for row in pos_rows:
                    msg += row["line"] + "\n"
                msg += "</pre>"
                return msg

            msg = "<b>POSICIONES</b>"
            msg += format_positions(con_positions, "CON")
            msg += format_positions(hybrid_positions, "HYB")
            msg += format_positions(smart_positions, "SMT")
            msg += format_positions(carver_positions, "CVR")
            msg += format_positions(max_positions, "MAX")

            # IB Live V4 positions
            ib_state = await self._read_ib_live_v4_state()
            if ib_state:
                ib_positions = self._extract_ib_positions(ib_state)
                ib_label = f"IB {ib_state.get('portfolio', 'LIVE')}"
                if ib_positions:
                    # Fetch IB live prices (extend existing batch)
                    ib_symbols = [p["symbol"] for p in ib_positions]
                    ib_prices = await self._fetch_prices_with_timeout(
                        list(set(ib_symbols))
                    )
                    # Temporarily override live_prices for format_positions
                    live_prices.update(ib_prices)
                    msg += format_positions(ib_positions, ib_label)

            await update.message.reply_text(
                self._truncate_message(msg), parse_mode="HTML"
            )
        except Exception as e:
            logger.exception(f"Error in cmd_positions: {e}")
            await update.message.reply_text(self._format_error("obtener posiciones"))

    async def cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V4 trade history for all portfolios."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
        try:
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
            state = await async_read_json(v3_state_file)

            if state is None:
                await update.message.reply_text("V4 no ha iniciado aun")
                return

            # 2026-01-29: Updated to 5 portfolios (added MAX)
            # 2026-02-03: V4 has nested 'portfolios' key
            portfolios = _extract_portfolios(state)
            con = portfolios.get("conservative", {})
            hybrid = portfolios.get("hybrid", {})
            smart = portfolios.get("smart", {})
            carver = portfolios.get("carver", {})
            max_portfolio = portfolios.get("max", {})

            con_trades = con.get("trades_history", [])
            hybrid_trades = hybrid.get("trades_history", [])
            smart_trades = smart.get("trades_history", [])
            carver_trades = carver.get("trades_history", [])
            max_trades = max_portfolio.get("trades_history", [])

            if (
                not con_trades
                and not hybrid_trades
                and not smart_trades
                and not carver_trades
                and not max_trades
            ):
                await update.message.reply_text("No hay trades en historial")
                return

            def get_market_prefix(sym: str) -> str:
                """Get 2-char market prefix for symbol display."""
                if sym.endswith("-USD"):
                    return "CR"
                if any(
                    sym.endswith(s)
                    for s in [".L", ".PA", ".DE", ".MI", ".MC", ".AS", ".SW"]
                ):
                    return "EU"
                if any(sym.endswith(s) for s in [".T", ".HK", ".SI"]):
                    return "AS"
                if any(
                    sym.endswith(s) for s in [".NS", ".KS", ".AX", ".JO", ".SN", ".BA"]
                ):
                    return "EM"
                return "US"

            def format_summary(portfolio_data: dict, name: str, trades: list) -> str:
                total = portfolio_data.get("total_trades", 0)
                wins = portfolio_data.get("wins", 0)
                losses = portfolio_data.get("losses", 0)
                wr = portfolio_data.get("win_rate", 0)
                # Calculate GROSS realized P&L
                realized_gross = sum(
                    t.get("pnl", 0)
                    + t.get("entry_commission", 0)
                    + t.get("exit_commission", 0)
                    for t in trades
                )
                return f"<b>{name}</b>: {total} trades | {wins}W/{losses}L ({wr:.0f}%) | ${realized_gross:+,.0f} gross\n"

            def format_trades(trades: list, max_trades: int = 8) -> str:
                if not trades:
                    return "<pre>  Sin trades\n</pre>"

                def short_exit(reason: str) -> str:
                    reason_upper = reason.upper()
                    if "TRAILING" in reason_upper:
                        return "TRL"
                    elif "STOP_LOSS" in reason_upper:
                        return "STP"
                    elif "BREAKEVEN" in reason_upper:
                        return "BEV"
                    elif "TARGET" in reason_upper:
                        return "TGT"
                    elif "TIME_EXIT" in reason_upper or "24H" in reason_upper:
                        return "TIM"
                    elif "MANUAL" in reason_upper:
                        return "MAN"
                    elif (
                        "EOD" in reason_upper
                        or "MARKET_CLOSE" in reason_upper
                        or "US_MARKET" in reason_upper
                    ):
                        return "EOD"
                    elif "PARTIAL" in reason_upper:
                        return "50%"
                    elif "PROTECTIVE" in reason_upper:
                        return "PRO"
                    else:
                        return reason_upper[:3]

                msg = "<pre>"
                for trade in trades[-max_trades:]:
                    symbol = trade["symbol"]
                    pnl = trade.get("pnl", 0)
                    direction = "L" if trade["direction"].lower() == "long" else "S"
                    exit_reason = short_exit(trade.get("exit_reason", ""))
                    shares = trade.get("shares", 0)
                    entry_price = trade.get("entry_price", 0)
                    mae_pct = trade.get("mae", 0)  # Max Adverse Excursion (%)
                    mfe_pct = trade.get("mfe", 0)  # Max Favorable Excursion (%)

                    # Convert MAE/MFE from % to $ values
                    # MAE is worst P&L during trade, MFE is best P&L during trade
                    mae_dollars = (
                        (mae_pct / 100) * entry_price * shares if entry_price > 0 else 0
                    )
                    mfe_dollars = (
                        (mfe_pct / 100) * entry_price * shares if entry_price > 0 else 0
                    )

                    # Exit time and duration
                    exit_time_str = trade.get("exit_time", "")
                    entry_time_str = trade.get("entry_time", "")
                    time_str = ""
                    dur_str = ""
                    if exit_time_str:
                        try:
                            et = datetime.fromisoformat(
                                exit_time_str.replace("Z", "+00:00")
                            )
                            time_str = et.strftime("%d/%m %H:%M")
                            if entry_time_str:
                                entry_dt = datetime.fromisoformat(
                                    entry_time_str.replace("Z", "+00:00")
                                )
                                dur_mins = int((et - entry_dt).total_seconds() // 60)
                                if dur_mins >= 1440:
                                    dur_str = f"{dur_mins // 1440}d"
                                elif dur_mins >= 60:
                                    dur_str = f"{dur_mins // 60}h"
                                else:
                                    dur_str = f"{dur_mins}m"
                        except (ValueError, TypeError):
                            pass

                    mkt = get_market_prefix(symbol)
                    sym_short = symbol[:6]
                    qty_s = TradingTelegramBot._format_shares(shares)
                    # MAE/MFE as dollar values (worst/best P&L during trade)
                    bracket = f"[{mae_dollars:+.0f},{mfe_dollars:+.0f}]"
                    pnl_s = f"{pnl:+.0f}"

                    msg += f"{time_str} {dur_str:>3} {mkt} {sym_short:<6} {direction} {qty_s:<5} {bracket:>9} {pnl_s:>4} {exit_reason}\n"
                msg += "</pre>"
                return msg

            msg = "<b>📜 TRADES RECIENTES</b>\n\n"
            msg += format_summary(con, "CON", con_trades)
            msg += format_trades(con_trades)
            msg += "\n"
            msg += format_summary(hybrid, "HYB", hybrid_trades)
            msg += format_trades(hybrid_trades)
            msg += "\n"
            msg += format_summary(smart, "SMT", smart_trades)
            msg += format_trades(smart_trades)
            msg += "\n"
            msg += format_summary(carver, "CVR", carver_trades)
            msg += format_trades(carver_trades)
            msg += "\n"
            msg += format_summary(max_portfolio, "MAX", max_trades)
            msg += format_trades(max_trades)

            # IB Live V4 trades
            ib_state = await self._read_ib_live_v4_state()
            if ib_state:
                ib_trades_list = ib_state.get("trades", [])
                if ib_trades_list:
                    ib_label = f"IB {ib_state.get('portfolio', 'LIVE')}"
                    wins = sum(1 for t in ib_trades_list if t.get("pnl", 0) > 0)
                    losses = sum(1 for t in ib_trades_list if t.get("pnl", 0) <= 0)
                    total = len(ib_trades_list)
                    wr = (wins / total * 100) if total > 0 else 0
                    realized = sum(t.get("pnl", 0) for t in ib_trades_list)
                    msg += "\n"
                    msg += f"<b>{ib_label}</b>: {total} trades | {wins}W/{losses}L ({wr:.0f}%) | ${realized:+,.0f}\n"
                    msg += format_trades(ib_trades_list)

            # Legend for MAE/MFE bracket (now in dollars)
            msg += "\n<i>[MAE,MFE] = worst/best $ during trade</i>"

            await update.message.reply_text(
                self._truncate_message(msg), parse_mode="HTML"
            )
        except Exception as e:
            logger.exception(f"Error in cmd_trades: {e}")
            await update.message.reply_text(self._format_error("obtener trades"))

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show V4 real-time scanned signals grouped by market (filters closed markets)."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
        try:
            signals_file = Path(__file__).parent / "data" / "v4_signals.json"
            data = await async_read_json(signals_file)

            if data is None:
                await update.message.reply_text(
                    "V4 no ha escaneado aun. Espera al proximo ciclo."
                )
                return

            signals = data.get("signals", [])
            scan_time = data.get("timestamp", "")
            regime = data.get("regime", "N/A")
            crypto_regime = data.get("crypto_regime", "N/A")

            # Calculate age of scan
            # A5 FIX: Handle timezone-aware vs naive datetime comparison
            age_str = ""
            try:
                ts = datetime.fromisoformat(scan_time.replace("Z", "+00:00"))
                # Normalize to naive datetime for comparison
                if ts.tzinfo is not None:
                    ts = ts.replace(tzinfo=None)
                age_mins = (datetime.now() - ts).total_seconds() / 60
                age_str = f" (hace {age_mins:.0f}m)"
            except (ValueError, AttributeError) as e:
                # F3 FIX: Log error instead of silently passing
                logger.debug(f"Could not parse scan time '{scan_time}': {e}")

            def get_market(symbol: str) -> str:
                """Classify symbol by market for display grouping."""
                if symbol.endswith("-USD"):
                    return "crypto"
                elif any(
                    symbol.endswith(ext)
                    for ext in [".L", ".MC", ".PA", ".DE", ".MI", ".AS", ".SW"]
                ):
                    return "europe"
                elif any(
                    symbol.endswith(ext) for ext in [".T", ".HK", ".SI", ".NS", ".KS"]
                ):
                    return "asia"
                elif any(symbol.endswith(ext) for ext in [".JO", ".BA", ".AX", ".SN"]):
                    return "emerging"  # South Africa, Argentina, Australia, Chile
                elif symbol.endswith(".CA"):
                    return "us"  # Canada uses same hours as US
                else:
                    return "us"

            # B3 FIX: Use singleton instead of creating new instance
            cal = self._get_trading_calendar()
            # Keep original signals for display, but identify closed markets
            closed_markets = set()
            for s in signals:
                symbol = s["symbol"]
                market = get_market(symbol)
                if market != "crypto" and not cal.is_market_open(symbol):
                    closed_markets.add(market.upper())

            # FIX (2026-01-21): Load actual positions to override flags + direction
            # Scanned signals may be stale due to cache bypasses/recalculations
            # Show flags and direction based on REAL positions, not scan predictions
            # 2026-01-29: Updated to 5 portfolios (added MAX)
            try:
                state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
                state_data = await async_read_json(state_file)
                actual_positions = {}  # {symbol: set(['CON', 'HYB', ...])}
                actual_directions = {}  # {symbol: 'long' or 'short'}
                if state_data:
                    # 2026-02-03: V4 has nested 'portfolios' key
                    portfolios_data = _extract_portfolios(state_data)
                    for portfolio_name, portfolio_key in [
                        ("CON", "conservative"),
                        ("HYB", "hybrid"),
                        ("SMT", "smart"),
                        ("CVR", "carver"),
                        ("MAX", "max"),
                    ]:
                        if portfolio_key in portfolios_data:
                            positions = portfolios_data[portfolio_key].get(
                                "position_details", []
                            )
                            for pos in positions:
                                sym = pos.get("symbol")
                                if sym:
                                    if sym not in actual_positions:
                                        actual_positions[sym] = set()
                                        # Use first portfolio's direction (all should match)
                                        actual_directions[sym] = pos.get(
                                            "direction", "long"
                                        )
                                    actual_positions[sym].add(portfolio_name)
                logger.debug(
                    f"Loaded {len(actual_positions)} symbols with actual positions"
                )
            except Exception as e:
                logger.warning(f"Could not load actual positions for /signals: {e}")
                actual_positions = {}
                actual_directions = {}

            def format_countdown(total_mins: int) -> str:
                """Format minutes as countdown string (e.g., '1h 23m', '45m', '2d 5h')."""
                if total_mins <= 0:
                    return "now"
                if total_mins < 60:
                    return f"{total_mins}m"
                hours = total_mins // 60
                mins = total_mins % 60
                if hours >= 24:
                    days = hours // 24
                    hours = hours % 24
                    return f"{days}d{hours}h"
                return f"{hours}h{mins:02d}m"

            def get_market_state(symbol: str) -> tuple:
                """
                Get market state and next event for symbol.
                Returns: (state, next_event_desc, mins_until_next)
                States: OPEN, WAIT, CLOSED
                Example: ('OPEN', 'closes in 1h 23m', 83)
                """
                market = get_market(symbol)
                if market == "crypto":
                    return ("OPEN", "24/7", 999999)

                try:
                    mh = _get_market_hours(market, symbol)
                    if not mh:
                        return ("??", "--", 999999)

                    # FIX (2026-02-02): MarketHours is a dataclass, use attribute access not .get()
                    market_tz = mh.timezone
                    if not market_tz or not PYTZ_AVAILABLE:
                        return ("??", "--", 999999)

                    local_now = datetime.now(market_tz)
                    t = local_now.time()
                    weekday = local_now.weekday()

                    # Weekend check
                    if weekday >= 5:
                        days_until_monday = (7 - weekday) % 7
                        if days_until_monday == 0:
                            days_until_monday = 7
                        next_open = datetime.combine(
                            local_now.date() + timedelta(days=days_until_monday),
                            mh.open_time,
                        )
                        next_open = market_tz.localize(next_open)
                        mins = int((next_open - local_now).total_seconds() // 60)
                        return ("CLOSED", f"opens in {format_countdown(mins)}", mins)

                    open_t = mh.open_time
                    close_t = mh.close_time

                    # Calculate trading window boundaries
                    start_min = open_t.minute + 30
                    start_hour = open_t.hour + (start_min // 60)
                    start_min = start_min % 60
                    start_t = time(start_hour % 24, start_min)

                    if close_t.minute >= 30:
                        stop_t = time(close_t.hour, close_t.minute - 30)
                    else:
                        stop_t = time((close_t.hour - 1) % 24, close_t.minute + 30)

                    # Before market open
                    if t < open_t:
                        open_dt = datetime.combine(local_now.date(), open_t)
                        open_dt = market_tz.localize(open_dt)
                        mins = int((open_dt - local_now).total_seconds() // 60)
                        return ("CLOSED", f"opens in {format_countdown(mins)}", mins)

                    # Opening volatility (open <= t < start)
                    if open_t <= t < start_t:
                        start_dt = datetime.combine(local_now.date(), start_t)
                        start_dt = market_tz.localize(start_dt)
                        mins = int((start_dt - local_now).total_seconds() // 60)
                        return (
                            "WAIT",
                            f"starts trading in {format_countdown(mins)}",
                            mins,
                        )

                    # Check lunch break if exists
                    lunch_start = mh.lunch_start
                    lunch_end = mh.lunch_end
                    if lunch_start and lunch_end and lunch_start <= t < lunch_end:
                        lunch_end_dt = datetime.combine(local_now.date(), lunch_end)
                        lunch_end_dt = market_tz.localize(lunch_end_dt)
                        mins = int((lunch_end_dt - local_now).total_seconds() // 60)
                        return (
                            "WAIT",
                            f"resumes in {format_countdown(mins)}",
                            mins,
                        )

                    # Trading window (start <= t < stop)
                    if start_t <= t < stop_t:
                        close_dt = datetime.combine(local_now.date(), close_t)
                        close_dt = market_tz.localize(close_dt)
                        mins = int((close_dt - local_now).total_seconds() // 60)
                        return ("OPEN", f"closes in {format_countdown(mins)}", mins)

                    # Closing volatility (stop <= t < close)
                    if stop_t <= t < close_t:
                        close_dt = datetime.combine(local_now.date(), close_t)
                        close_dt = market_tz.localize(close_dt)
                        mins = int((close_dt - local_now).total_seconds() // 60)
                        return ("WAIT", f"closes in {format_countdown(mins)}", mins)

                    # After market close - next day
                    next_day = local_now.date() + timedelta(days=1)
                    while next_day.weekday() >= 5:
                        next_day += timedelta(days=1)
                    next_open = datetime.combine(next_day, open_t)
                    next_open = market_tz.localize(next_open)
                    mins = int((next_open - local_now).total_seconds() // 60)
                    return ("CLOSED", f"opens in {format_countdown(mins)}", mins)

                except Exception as e:
                    logger.warning(f"Error calculating market state for {symbol}: {e}")
                    return ("??", "--", 999999)

            def _get_market_hours(market: str, symbol: str = ""):
                """Get MarketHours object for a market code.

                For emerging markets, we need the symbol to determine the specific
                exchange (AR for .BA, ZA for .JO, AU for .AX, CL for .SN).
                For Europe, we map to UK or EU based on suffix.
                """
                from src.calendar.trading_calendar import MARKET_HOURS

                market_upper = market.upper()

                # Handle emerging markets - map suffix to specific market code
                if market_upper == "EMERGING" and symbol:
                    if symbol.endswith(".BA"):
                        market_upper = "AR"  # Argentina
                    elif symbol.endswith(".JO"):
                        market_upper = "ZA"  # South Africa
                    elif symbol.endswith(".AX"):
                        market_upper = "AU"  # Australia
                    elif symbol.endswith(".SN"):
                        market_upper = "CL"  # Chile

                # FIX (2026-02-05): Handle "europe" by mapping to UK or EU based on suffix
                # MARKET_HOURS has "UK" and "EU", not "EUROPE"
                if market_upper == "EUROPE" and symbol:
                    market_upper = "UK" if symbol.endswith(".L") else "EU"

                return MARKET_HOURS.get(market_upper)

            def format_signal_row(s: dict) -> str:
                """Format a single signal row with full entry criteria."""
                symbol = s["symbol"]
                score = s.get("score", 0)
                direction = s.get("direction", "LONG")
                rr = s.get("risk_reward", 0)

                # FIX (2026-01-21): Override direction with actual position direction if exists
                # Prevents showing SHORT when portfolio holds LONG (cache bypass issue)
                if symbol in actual_directions:
                    actual_dir = actual_directions[symbol]  # 'long' or 'short'
                    # Convert to STRONG_LONG/LONG/SHORT/STRONG_SHORT format
                    if actual_dir == "long":
                        direction = "STRONG_LONG" if abs(score) >= 40 else "LONG"
                    else:
                        direction = "STRONG_SHORT" if abs(score) >= 40 else "SHORT"

                # Entry criteria fields
                regime_ok = s.get("regime_ok", False)
                sector_regime_ok = s.get(
                    "sector_regime_ok", True
                )  # Default True for backwards compat
                # Note: portfolio_flags from signal already contains correlation/position info
                # (2026-02-04: Removed con_ok/hybrid_ok/etc - now using portfolio_flags directly)

                # FIX (2026-01-21): If symbol has actual position, regime MUST have been OK
                # Override regime flags to show reality (position exists = passed all filters)
                if symbol in actual_positions:
                    regime_ok = True  # If entered, regime was OK
                    sector_regime_ok = True  # If entered, sector regime was OK
                volume_mult = s.get("volume_mult")  # None or float
                efficiency_ratio = s.get("efficiency_ratio", 0)  # Perry Kaufman ER

                # DIR: Direction (L+, L, N, S, S+) - 2 chars fixed
                dir_map = {
                    "STRONG_LONG": "L+",
                    "LONG": "L ",
                    "NEUTRAL": "N ",
                    "SHORT": "S ",
                    "STRONG_SHORT": "S+",
                }
                dir_str = dir_map.get(direction, "L ")

                # VX: VIX/Global regime (OK or !!) - 2 chars fixed
                # 2026-02-04: Split from combined RG into separate VX and SC columns
                vx_str = "OK" if regime_ok else "!!"

                # SC: Sector regime (OK or !!) - 2 chars fixed
                sc_str = "OK" if sector_regime_ok else "!!"

                # MOM: Momentum bars count - for ALL markets (not just crypto)
                # 2026-02-05: Show momentum for all markets
                momentum_bars = s.get("momentum_bars_count", 0)
                if momentum_bars > 0:
                    mom_str = (
                        f"{momentum_bars}↑"
                        if direction in ["LONG", "STRONG_LONG"]
                        else f"{momentum_bars}↓"
                    )
                else:
                    mom_str = "--"

                # VOL: Volume multiplier (X.XX format) - 4 chars fixed
                # 2026-02-05: Added 1 more decimal, show for all markets
                vol_str = " -- " if volume_mult is None else f"{volume_mult:.2f}"[:4]

                # Q: Entry quality (E/G/F/P) - 1 char
                quality = s.get("entry_quality", "")
                quality_code = {
                    "EXCELLENT": "E",
                    "GOOD": "G",
                    "FAIR": "F",
                    "POOR": "P",
                }.get(quality, "-")

                # R:R - 3 chars fixed width
                rr_str = f"{rr:.1f}"[:3].rjust(3)

                # ER: Efficiency Ratio - 4 chars (0.XX or !0.XX if below threshold or NaN)
                # FIX (2026-01-23): Better handling of low ER values for international markets
                # Show value clearly with ! prefix only for actual problematic data (NaN, etc)
                # Handle NaN values from market data issues (especially international stocks)
                if (
                    efficiency_ratio != efficiency_ratio
                ):  # NaN check (NaN != NaN is True)
                    er_str = "nan "  # NaN marker
                elif efficiency_ratio >= MIN_EFFICIENCY_RATIO:
                    # Green: ER meets threshold
                    er_str = f"{efficiency_ratio:.2f}"[:4].rjust(4)  # e.g., "0.45"
                elif efficiency_ratio > 0:
                    # Yellow/amber: ER below threshold but valid (international markets)
                    er_str = f"{efficiency_ratio:.2f}"[:4].rjust(
                        4
                    )  # e.g., "0.12" with ! prefix coming from score
                else:
                    # Red: Invalid or missing ER
                    er_str = "!0.0"

                # Format symbol (max 7 chars to fit columns)
                sym = symbol[:7].ljust(7)

                # Format score with sign (4 chars: +XX or -XX or -100)
                scr = f"{score:+.0f}"[:4].rjust(4)

                # Portfolio flags (compact) - 5 chars (2026-02-04: enhanced with special symbols)
                # Use portfolio_flags from signal directly - contains:
                # lowercase=holding, UPPERCASE=would enter, !=correlation, €=no cash, *=max positions
                flags = s.get("portfolio_flags", "-----")

                # Fixed width: SYM(7) DIR(2) SCR(4) Q(1) R:R(3) ER(4) VX(2) SC(2) MO(2) VL(4) FLAGS(5)
                # 2026-02-04: Added Q column, split RG into VX+SC, correlation shown in FLAGS
                return f"{sym} {dir_str} {scr} {quality_code} {rr_str} {er_str} {vx_str} {sc_str} {mom_str} {vol_str} {flags}\n"

            def format_signal_detail(s: dict) -> str:
                """Format detailed signal info for expanded view."""
                symbol = s["symbol"]
                entry = s.get("entry_price", 0)
                stop = s.get("stop_loss", 0)
                target = s.get("target", 0)
                rr = s.get("risk_reward", 0)

                # Format prices based on magnitude
                if entry > 100:
                    prices = f"E:{entry:.0f} S:{stop:.0f} T:{target:.0f}"
                elif entry > 1:
                    prices = f"E:{entry:.2f} S:{stop:.2f} T:{target:.2f}"
                else:
                    prices = f"E:{entry:.4f} S:{stop:.4f} T:{target:.4f}"

                return f"  {symbol}: {prices} R:R={rr:.2f}\n"

            # FIX (2026-01-23): Show total symbols scanned (filtered by market hours), not just signals generated
            total_scanned = data.get("total_scanned", len(data.get("signals", [])))
            num_signals = len(data.get("signals", []))
            msg = "<b>SENALES REAL-TIME</b>\n\n"
            msg += f"<b>Scan:</b>{age_str} | <b>Escaneados:</b> {total_scanned} | <b>Señales:</b> {num_signals} | <b>SPY:</b> {regime} | <b>BTC:</b> {crypto_regime}\n"
            msg += f"<code>R:R>={MIN_RISK_REWARD} ER>={MIN_EFFICIENCY_RATIO} VOL>={MIN_VOLUME_MULT}x</code>\n"

            # Check for calendar events affecting trading (CPI/NFP/FOMC)
            event_warnings = []
            if cal.is_fomc_day():
                event_warnings.append("FOMC (CON bloqueado)")
            if cal.is_cpi_day():
                # Check if before 10 AM ET
                if PYTZ_AVAILABLE and ET_TZ:
                    now_et = datetime.now(ET_TZ)
                    if now_et.hour < 10:
                        event_warnings.append("CPI (CON espera 10:00 ET)")
                    else:
                        event_warnings.append("CPI (post-release)")
                else:
                    event_warnings.append("CPI dia")
            if cal.is_nfp_day():
                if PYTZ_AVAILABLE and ET_TZ:
                    now_et = datetime.now(ET_TZ)
                    if now_et.hour < 10:
                        event_warnings.append("NFP (CON espera 10:00 ET)")
                    else:
                        event_warnings.append("NFP (post-release)")
                else:
                    event_warnings.append("NFP dia")
            if event_warnings:
                msg += f"<b>EVENTOS:</b> {' | '.join(event_warnings)}\n"
            msg += "\n"

            # FIX (2026-01-23): Show ALL scanned signals with full entry details
            # not just those from open markets. More educational & useful for debugging.
            # Use original signals array (before market filtering) for comprehensive view
            if not data.get("signals", []):
                msg += "<i>V4 no ha escaneado aun</i>"
            else:
                # Group ALL scanned signals by market (including closed markets)
                all_signals = data.get("signals", [])
                markets = {
                    "us": [],
                    "crypto": [],
                    "europe": [],
                    "asia": [],
                    "emerging": [],
                }
                for s in all_signals:
                    market = get_market(s["symbol"])
                    if market in markets:
                        markets[market].append(s)
                    else:
                        markets["us"].append(s)  # Fallback

                market_headers = {
                    "us": "US/CANADA",
                    "crypto": "CRYPTO",
                    "europe": "EUROPA",
                    "asia": "ASIA",
                    "emerging": "EMERGENTES",  # Argentina, South Africa, Chile, Australia
                }

                # Column header - 2026-02-05: VL expanded to 4 chars
                header = "SYM     DR  SCR Q R:R ER   VX SC MO VL   CHSKM\n"
                header += "─" * 48 + "\n"

                for market_key in ["us", "crypto", "europe", "asia", "emerging"]:
                    market_signals = markets[market_key]
                    if market_signals:
                        # Get market state first to check if we should skip
                        sample_symbol = market_signals[0]["symbol"]
                        state, next_event, mins = get_market_state(sample_symbol)

                        # 2026-02-04: Skip closed markets (except crypto which is 24/7)
                        if state == "CLOSED" and market_key != "crypto":
                            continue

                        total_count = len(market_signals)
                        # Sort by abs(score) descending so strongest signals (long OR short) appear first
                        market_signals = sorted(
                            market_signals,
                            key=lambda x: abs(x.get("score", 0)),
                            reverse=True,
                        )

                        # Show all signals for each market (up to MAX)
                        MAX_SIGNALS_DISPLAY = 10
                        display_signals = market_signals[:MAX_SIGNALS_DISPLAY]

                        # Get market state (open/closed/wait) and next event
                        market_label = market_headers[market_key]
                        market_state_str = ""
                        # Format state with emoji and time info
                        if state == "OPEN":
                            market_state_str = f" 🟢 {next_event}"
                        elif state == "WAIT":
                            market_state_str = f" 🟡 {next_event}"
                        elif market_key == "crypto":
                            market_state_str = " 🟢 24/7"

                        msg += f"<b>{market_label}{market_state_str} ({total_count})</b>\n<pre>"
                        msg += header
                        for s in display_signals:
                            msg += format_signal_row(s)
                        msg += "</pre>\n"

            # Legend (2026-02-04: updated for new columns)
            msg += "\n<code>Q=Quality(E/G/F/P) ER=EfficiencyRatio</code>\n"
            msg += "<code>VX=VIX/Global SC=Sector regime</code>\n"
            msg += "<code>MO=momentum VL=volume</code>\n"
            msg += "<code>CHSKM: c/h/s/k/m=holding -=no entry</code>\n"
            msg += "<code>  €=no cash !=correlation *=max pos</code>"

            await update.message.reply_text(
                self._truncate_message(msg), parse_mode="HTML"
            )
        except Exception as e:
            logger.exception(f"Error in cmd_signals: {e}")
            await update.message.reply_text(self._format_error("obtener senales"))

    async def cmd_regime(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Get current market regime (global + sectors) or symbol-specific regime.

        Usage:
            /regime - Show global + sector regime overview
            /regime SYMBOL - Show regime info for specific symbol
        """
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
        try:
            # Check if regime detector is available
            if not REGIME_AVAILABLE:
                await update.message.reply_text(
                    "Regime detector not available.\n"
                    "Install required dependencies or check logs for import errors."
                )
                return

            # B3 FIX: Use singletons instead of creating new instances
            detector = self._get_regime_detector()
            sector_detector = self._get_sector_detector()

            if detector is None or sector_detector is None:
                await update.message.reply_text("Regime detector not initialized.")
                return

            # Check if symbol argument provided
            symbol = context.args[0].upper() if context.args else None

            if symbol:
                # Show symbol-specific regime
                await self._show_symbol_regime(
                    update, symbol, detector, sector_detector
                )
                return

            # H2 FIX: Wrap all blocking regime calls in to_thread
            # Extended sector proxies for better market coverage
            sector_proxies = [
                ("SOXX", "Semiconductors"),
                ("XLF", "Financials"),
                ("GDX", "Gold Miners"),
                ("XBI", "Biotech"),
                ("XLE", "Energy"),
                ("XLK", "Technology"),
            ]

            def _get_all_regimes():
                """Fetch all regime data in one blocking call."""
                global_state = detector.get_full_regime()
                global_regime = global_state.trend_regime.value
                vix_level = global_state.vix_level

                # Crypto regime
                try:
                    crypto_regime, _ = sector_detector.get_sector_regime("BTC-USD")
                    crypto_value = crypto_regime.value
                except (ValueError, KeyError, AttributeError) as e:
                    logger.warning(f"Failed to get crypto regime: {e}")
                    crypto_value = "N/A"

                # Sector regimes
                sector_results = []
                for proxy, name in sector_proxies:
                    try:
                        regime, _ = sector_detector.get_sector_regime(proxy)
                        sector_results.append((name, regime.value))
                    except (ValueError, KeyError, AttributeError) as e:
                        logger.debug(f"Failed to get regime for {proxy}: {e}")
                        sector_results.append((name, "N/A"))

                return global_regime, vix_level, crypto_value, sector_results

            (
                global_regime,
                vix_level,
                crypto_value,
                sector_results,
            ) = await asyncio.to_thread(_get_all_regimes)

            # VIX interpretation
            if vix_level < 15:
                vix_status = "COMPLACENT"
                vix_advice = "Full size"
            elif vix_level < 20:
                vix_status = "MILD"
                vix_advice = "Normal"
            elif vix_level < 25:
                vix_status = "ELEVATED"
                vix_advice = "50% size"
            elif vix_level < 30:
                vix_status = "HIGH"
                vix_advice = "25% size"
            else:
                vix_status = "PANIC"
                vix_advice = "No entry"

            # Regime trading implications
            regime_implication = {
                "BULL": ("LONG allowed", "No shorts"),
                "BEAR": ("SHORT allowed", "No longs"),
                "SIDEWAYS": ("Both allowed", "50% size"),
            }
            regime_base = (
                global_regime.split("_")[0] if "_" in global_regime else global_regime
            )
            impl = regime_implication.get(regime_base, ("Check", "Check"))

            msg = "<b>MARKET REGIME</b>\n\n"

            # Global section with more detail
            msg += "<b>GLOBAL (SPY)</b>\n"
            msg += f"<pre>Regime:   {global_regime}\n"
            msg += f"VIX:      {vix_level:.1f} ({vix_status})\n"
            msg += f"Position: {vix_advice}\n"
            msg += f"Trading:  {impl[0]}</pre>\n\n"

            # Crypto section
            msg += "<b>CRYPTO (BTC)</b>\n"
            crypto_base = (
                crypto_value.split("_")[0] if "_" in crypto_value else crypto_value
            )
            crypto_impl = regime_implication.get(crypto_base, ("Check", "Check"))
            msg += f"<pre>Regime:   {crypto_value}\n"
            msg += f"Trading:  {crypto_impl[0]}</pre>\n\n"

            # Sectors as compact table (regime)
            msg += "<b>SECTORS REGIME</b>\n<pre>"
            for name, regime_value in sector_results:
                regime_short = (
                    regime_value[:4].upper() if regime_value != "N/A" else "N/A "
                )
                indicator = (
                    "+"
                    if "BULL" in regime_value
                    else "-"
                    if "BEAR" in regime_value
                    else "~"
                )
                msg += f"{name:<13} {regime_short} {indicator}\n"
            msg += "</pre>\n"

            # Sector momentum ranking (merged from /sectors)
            try:

                def _get_sector_ranking():
                    from src.regime.sector_ranking import get_sector_ranker

                    ranker = get_sector_ranker()
                    return ranker.get_sector_ranking()

                ranking = await asyncio.to_thread(_get_sector_ranking)
                msg += "<b>SECTOR MOMENTUM</b>\n<pre>"
                for i, (sector, score) in enumerate(ranking[:8], 1):
                    trend = "↑" if score > 1 else ("↓" if score < -1 else "→")
                    msg += f"{i}. {sector:<14}{score:>+5.1f}%{trend}\n"
                msg += "</pre>\n"
            except (ImportError, ValueError, KeyError, AttributeError) as e:
                logger.debug(f"Sector momentum unavailable: {e}")

            msg += "<code>CON/HYB/SMART/CARVER: sector filter</code>"

            await update.message.reply_text(msg, parse_mode="HTML")
        except Exception as e:
            logger.exception(f"Error in cmd_regime: {e}")
            await update.message.reply_text(self._format_error("obtener regimen"))

    async def _show_symbol_regime(
        self, update: Update, symbol: str, detector, sector_detector
    ):
        """Show regime information for a specific symbol."""
        try:
            from src.regime.sector_mapping import (
                get_global_proxy_for_region,
                get_region,
                get_sector_info,
                get_sector_proxy,
            )

            def _get_symbol_regime_data():
                """Fetch regime data for symbol (blocking call)."""
                # Get symbol's region and proxies
                region = get_region(symbol)
                global_proxy = get_global_proxy_for_region(region)
                sector_proxy = get_sector_proxy(symbol)
                sector_info = get_sector_info(symbol)

                # Get regimes
                global_state = detector.get_full_regime()
                global_regime = global_state.trend_regime.value
                vix_level = global_state.vix_level

                # Get sector regime
                try:
                    sector_regime_obj, _ = sector_detector.get_sector_regime(
                        sector_proxy
                    )
                    sector_regime = sector_regime_obj.value
                except (ValueError, KeyError, AttributeError) as e:
                    logger.debug(f"Failed to get sector regime for {sector_proxy}: {e}")
                    sector_regime = "N/A"

                # Get global proxy regime (if different from sector)
                if global_proxy != sector_proxy:
                    try:
                        global_proxy_regime_obj, _ = sector_detector.get_sector_regime(
                            global_proxy
                        )
                        global_proxy_regime = global_proxy_regime_obj.value
                    except (ValueError, KeyError, AttributeError) as e:
                        logger.debug(
                            f"Failed to get global proxy regime for {global_proxy}: {e}"
                        )
                        global_proxy_regime = "N/A"
                else:
                    global_proxy_regime = sector_regime

                return {
                    "region": region,
                    "global_proxy": global_proxy,
                    "sector_proxy": sector_proxy,
                    "sector_name": sector_info["sector"],
                    "global_regime": global_regime,
                    "global_proxy_regime": global_proxy_regime,
                    "sector_regime": sector_regime,
                    "vix_level": vix_level,
                }

            data = await asyncio.to_thread(_get_symbol_regime_data)

            # Determine trading decision
            global_allowed = (
                "BULL" in data["global_regime"] or "SIDEWAYS" in data["global_regime"]
            )
            sector_allowed = (
                "BULL" in data["sector_regime"] or "SIDEWAYS" in data["sector_regime"]
            )

            if global_allowed and sector_allowed:
                decision = "✅ ALLOWED"
                decision_detail = "Both global and sector regimes support entry"
            elif not sector_allowed:
                decision = "❌ BLOCKED"
                decision_detail = (
                    f"Sector veto ({data['sector_proxy']} {data['sector_regime']})"
                )
            elif not global_allowed:
                decision = "❌ BLOCKED"
                decision_detail = (
                    f"Global veto ({data['global_proxy']} {data['global_regime']})"
                )
            else:
                decision = "⚠️ CHECK"
                decision_detail = "Verify regime conditions"

            # Format message
            msg = f"<b>REGIME INFO: {symbol}</b>\n\n"

            msg += "<b>CLASSIFICATION</b>\n"
            msg += f"<pre>Region:       {data['region']}\n"
            msg += f"Sector:       {data['sector_name']}</pre>\n\n"

            msg += "<b>GLOBAL REGIME</b>\n"
            msg += f"<pre>Proxy:        {data['global_proxy']}\n"
            msg += f"Regime:       {data['global_proxy_regime']}\n"
            msg += f"VIX:          {data['vix_level']:.1f}</pre>\n\n"

            msg += "<b>SECTOR REGIME</b>\n"
            msg += f"<pre>Proxy:        {data['sector_proxy']}\n"
            msg += f"Regime:       {data['sector_regime']}</pre>\n\n"

            msg += "<b>TRADING DECISION</b>\n"
            msg += f"<pre>{decision}\n"
            msg += f"{decision_detail}</pre>\n\n"

            # Show mapping tier
            from src.config import get_config

            cfg = get_config()
            overrides = cfg._raw.get("sector_regime", {}).get("overrides", {})

            if symbol in overrides:
                tier = "Tier 1: Config Override"
            elif data["sector_name"] != "general":
                tier = "Tier 2: Built-in Mapping"
            elif data["sector_proxy"] != data["global_proxy"]:
                tier = "Tier 3: Auto-mapped (yfinance)"
            else:
                tier = "Tier 4: Regional Fallback"

            msg += f"<code>Mapping: {tier}</code>"

            await update.message.reply_text(msg, parse_mode="HTML")

        except Exception as e:
            logger.exception(f"Error in _show_symbol_regime: {e}")
            await update.message.reply_text(
                f"❌ Error getting regime for {symbol}\n"
                f"Make sure the symbol is valid."
            )

    async def cmd_calendar(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show market calendar with clear table of all markets."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        try:
            # B3 FIX: Use singleton instead of creating new instance
            cal = self._get_trading_calendar()

            # Get current time in Munich and ET
            if PYTZ_AVAILABLE and MUNICH_TZ and ET_TZ:
                now_munich = datetime.now(MUNICH_TZ)
                now_et = datetime.now(ET_TZ)
            else:
                now_munich = datetime.now()
                now_et = datetime.now()

            # Markets to show
            markets_info = [
                ("Crypto", "BTC-USD", "CRYPTO"),
                ("US", "AAPL", "US"),
                ("Europe", "BNP.PA", "EU"),
                ("UK", "BA.L", "UK"),
                ("Japan", "9984.T", "JP"),
                ("Singapore", "D05.SI", "SG"),
                ("HongKong", "3690.HK", "HK"),
                ("India", "TCS.NS", "IN"),
            ]

            def format_countdown(total_mins: int) -> str:
                """Format minutes as countdown string."""
                if total_mins <= 0:
                    return "now"
                if total_mins < 60:
                    return f"{total_mins}m"
                hours = total_mins // 60
                mins = total_mins % 60
                if hours >= 24:
                    days = hours // 24
                    hours = hours % 24
                    return f"{days}d{hours}h"
                return f"{hours}h{mins:02d}m"

            def time_to_munich(market_code: str, t: "time") -> str:
                """Convert market local time to Munich time string."""
                if market_code == "CRYPTO":
                    return "24/7"
                mh = MARKET_HOURS.get(market_code)
                if not mh or not PYTZ_AVAILABLE or not mh.timezone:
                    return "--:--"
                # Create datetime for today with given time in market timezone
                market_tz = mh.timezone
                local_now = datetime.now(market_tz)
                dt = datetime.combine(local_now.date(), t)
                dt = market_tz.localize(dt)
                munich_dt = dt.astimezone(MUNICH_TZ)
                return munich_dt.strftime("%H:%M")

            def get_market_times(market_code: str) -> dict:
                """Get all relevant times for a market in Munich timezone."""
                if market_code == "CRYPTO":
                    return {
                        "open": "24/7",
                        "start": "24/7",
                        "stop": "24/7",
                        "close": "24/7",
                    }
                mh = MARKET_HOURS.get(market_code)
                if not mh:
                    return {"open": "--", "start": "--", "stop": "--", "close": "--"}

                open_t = mh.open_time
                close_t = mh.close_time

                # Start = open + 30 min (opening volatility)
                start_min = open_t.minute + 30
                start_hour = open_t.hour + (start_min // 60)
                start_min = start_min % 60
                start_t = time(start_hour % 24, start_min)

                # Stop = close - 30 min (closing volatility)
                if close_t.minute >= 30:
                    stop_t = time(close_t.hour, close_t.minute - 30)
                else:
                    stop_t = time((close_t.hour - 1) % 24, close_t.minute + 30)

                return {
                    "open": time_to_munich(market_code, open_t),
                    "start": time_to_munich(market_code, start_t),
                    "stop": time_to_munich(market_code, stop_t),
                    "close": time_to_munich(market_code, close_t),
                }

            def get_market_state(symbol: str, market_code: str) -> tuple:
                """
                Get market state and next event.
                Returns: (state, next_event_desc, mins_until_next)
                States: OPEN, WAIT, CLOSED
                """
                if market_code == "CRYPTO":
                    return ("OPEN", "--", 999999)

                mh = MARKET_HOURS.get(market_code)
                if not mh or not PYTZ_AVAILABLE or not mh.timezone:
                    return ("??", "--", 999999)

                market_tz = mh.timezone
                local_now = datetime.now(market_tz)
                t = local_now.time()
                weekday = local_now.weekday()

                # Weekend check
                if weekday >= 5:
                    # Calculate time until Monday open
                    days_until_monday = (7 - weekday) % 7
                    if days_until_monday == 0:
                        days_until_monday = 7
                    next_open = datetime.combine(
                        local_now.date() + timedelta(days=days_until_monday),
                        mh.open_time,
                    )
                    next_open = market_tz.localize(next_open)
                    mins = int((next_open - local_now).total_seconds() // 60)
                    return ("CLOSED", f"open {format_countdown(mins)}", mins)

                open_t = mh.open_time
                close_t = mh.close_time

                # Calculate volatility boundaries
                start_min = open_t.minute + 30
                start_hour = open_t.hour + (start_min // 60)
                start_min = start_min % 60
                start_t = time(start_hour % 24, start_min)

                if close_t.minute >= 30:
                    stop_t = time(close_t.hour, close_t.minute - 30)
                else:
                    stop_t = time((close_t.hour - 1) % 24, close_t.minute + 30)

                # Before market open
                if t < open_t:
                    open_dt = datetime.combine(local_now.date(), open_t)
                    open_dt = market_tz.localize(open_dt)
                    mins = int((open_dt - local_now).total_seconds() // 60)
                    return ("CLOSED", f"open {format_countdown(mins)}", mins)

                # Opening volatility (open <= t < start)
                if open_t <= t < start_t:
                    start_dt = datetime.combine(local_now.date(), start_t)
                    start_dt = market_tz.localize(start_dt)
                    mins = int((start_dt - local_now).total_seconds() // 60)
                    return ("WAIT", f"start {format_countdown(mins)}", mins)

                # Check lunch break if exists
                if (
                    mh.lunch_start
                    and mh.lunch_end
                    and mh.lunch_start <= t < mh.lunch_end
                ):
                    lunch_end_dt = datetime.combine(local_now.date(), mh.lunch_end)
                    lunch_end_dt = market_tz.localize(lunch_end_dt)
                    mins = int((lunch_end_dt - local_now).total_seconds() // 60)
                    return ("WAIT", f"lunch {format_countdown(mins)}", mins)

                # Trading window (start <= t < stop)
                if start_t <= t < stop_t:
                    stop_dt = datetime.combine(local_now.date(), stop_t)
                    stop_dt = market_tz.localize(stop_dt)
                    mins = int((stop_dt - local_now).total_seconds() // 60)
                    return ("OPEN", f"stop {format_countdown(mins)}", mins)

                # Closing volatility (stop <= t < close)
                if stop_t <= t < close_t:
                    close_dt = datetime.combine(local_now.date(), close_t)
                    close_dt = market_tz.localize(close_dt)
                    mins = int((close_dt - local_now).total_seconds() // 60)
                    return ("WAIT", f"close {format_countdown(mins)}", mins)

                # After market close - next day
                next_day = local_now.date() + timedelta(days=1)
                while next_day.weekday() >= 5:
                    next_day += timedelta(days=1)
                next_open = datetime.combine(next_day, open_t)
                next_open = market_tz.localize(next_open)
                mins = int((next_open - local_now).total_seconds() // 60)
                return ("CLOSED", f"open {format_countdown(mins)}", mins)

            # Build market data
            market_rows = []
            for name, symbol, market_code in markets_info:
                state, next_event, mins = get_market_state(symbol, market_code)
                times = get_market_times(market_code)
                market_rows.append(
                    {
                        "name": name,
                        "state": state,
                        "next": next_event,
                        "mins": mins,
                        "open": times["open"],
                        "start": times["start"],
                        "stop": times["stop"],
                        "close": times["close"],
                    }
                )

            # Sort by state priority (OPEN first, then WAIT, then CLOSED) and within by mins
            state_priority = {"OPEN": 0, "WAIT": 1, "CLOSED": 2, "??": 3}
            market_rows.sort(
                key=lambda x: (state_priority.get(x["state"], 3), x["mins"])
            )

            # Header
            msg = "<b>MARKET CALENDAR</b>\n"
            msg += f"<code>{now_munich.strftime('%a %b %d, %H:%M')} Munich</code>\n\n"

            # Compact table (fits Telegram width ~40 chars)
            # Only show Start/Stop times (trading window), not Open/Close
            msg += "<pre>"
            msg += "St   Market Next      Start Stop\n"
            msg += "---- ------ --------- ----- -----\n"

            # Short market names
            short_names = {
                "Crypto": "Crypto",
                "US": "US",
                "Europe": "Europe",
                "UK": "UK",
                "Japan": "Japan",
                "Singapore": "Singap",
                "HongKong": "HK",
                "India": "India",
            }

            # Table rows
            for row in market_rows:
                # State: OPEN/WAIT/CLSD (4 chars)
                st = row["state"][:4]
                if st == "CLOS":
                    st = "CLSD"
                state_str = st.ljust(4)

                # Market name (6 chars)
                name_str = short_names.get(row["name"], row["name"][:6]).ljust(6)

                # Next event (9 chars)
                next_str = row["next"][:9].ljust(9)

                msg += f"{state_str} {name_str} {next_str} {row['start']:>5} {row['stop']:>5}\n"

            msg += "</pre>\n"

            # Events section
            msg += "<b>EVENTOS</b>\n"
            events = []

            if cal.is_fomc_day():
                events.append("[FOMC] NO TRADING")

            if cal.is_cpi_day():
                if now_et.hour < 10:
                    release_et = now_et.replace(
                        hour=8, minute=30, second=0, microsecond=0
                    )
                    safe_et = now_et.replace(hour=10, minute=0, second=0, microsecond=0)
                    release_munich = release_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                    safe_munich = safe_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                    events.append(f"[CPI] {release_munich} - esperar {safe_munich}")
                else:
                    events.append("[OK] CPI publicado")

            if cal.is_nfp_day():
                if now_et.hour < 10:
                    release_et = now_et.replace(
                        hour=8, minute=30, second=0, microsecond=0
                    )
                    safe_et = now_et.replace(hour=10, minute=0, second=0, microsecond=0)
                    release_munich = release_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                    safe_munich = safe_et.astimezone(MUNICH_TZ).strftime("%H:%M")
                    events.append(f"[NFP] {release_munich} - esperar {safe_munich}")
                else:
                    events.append("[OK] NFP publicado")

            # Upcoming FOMC
            for fomc in FOMC_DATES:
                days_until = (fomc.date() - now_munich.date()).days
                if 0 < days_until <= 7:
                    events.append(
                        f"[FOMC] en {days_until} dias ({fomc.strftime('%b %d')})"
                    )
                    break

            if not events:
                events.append("[OK] Sin restricciones")

            for event in events:
                msg += f"  {event}\n"

            await update.message.reply_text(msg, parse_mode="HTML")
        except Exception as e:
            logger.exception(f"Error in cmd_calendar: {e}")
            await update.message.reply_text(self._format_error("obtener calendario"))

    async def cmd_analytics(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """DEPRECATED: Use /metrics instead. Redirects to unified metrics command."""
        # 2026-02-03: Merged into /metrics
        await self.cmd_metrics(update, context)

    async def cmd_metrics(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show unified trading metrics table: combines analytics + alpha decay.

        2026-02-03: Unified /analytics, /alpha into single /metrics command.
        Format: Table with portfolios as columns, metrics as rows.
        """
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
        try:
            from src.analytics.alpha_decay import detect_alpha_decay

            state = await self._get_cached_state()
            if state is None:
                await update.message.reply_text("V4 no ha iniciado aun")
                return

            # 2026-02-03: V4 has nested 'portfolios' key
            portfolios_data = _extract_portfolios(state)
            portfolio_keys = ["conservative", "hybrid", "smart", "carver", "max"]
            pf_names = ["CON", "HYB", "SMT", "CVR", "MAX"]

            # Calculate all metrics for each portfolio
            all_metrics = {}
            for pf_key, pf_short in zip(portfolio_keys, pf_names, strict=False):
                pdata = portfolios_data.get(pf_key, {})
                trades = pdata.get("trades_history", [])

                # FIX (2026-02-05): Use calc_closed_trades_stats for partial exit handling
                # This combines trades by position_id so partial + final exits count as ONE position
                trade_stats = calc_closed_trades_stats(trades)
                wins_count = trade_stats["win_count"]
                losses_count = trade_stats["loss_count"]
                decisive = wins_count + losses_count

                # Basic stats
                total_pnl = trade_stats["realized_pnl"]
                win_rate = (wins_count / decisive * 100) if decisive > 0 else 0
                avg_win = trade_stats["avg_win"]
                avg_loss = trade_stats["avg_loss"]
                gross_wins = avg_win * wins_count if wins_count > 0 else 0
                gross_losses = avg_loss * losses_count if losses_count > 0 else 0
                profit_factor = (
                    gross_wins / abs(gross_losses) if gross_losses < -0.01 else 0
                )

                # Expectancy: (WR × avg_win) + ((1-WR) × avg_loss)
                wr_decimal = win_rate / 100
                expectancy = (wr_decimal * avg_win) + ((1 - wr_decimal) * avg_loss)

                # Kelly: (p × b - q) / b where b = payoff ratio
                payoff_ratio = avg_win / abs(avg_loss) if avg_loss < -0.01 else 0
                if payoff_ratio > 0:
                    kelly_pct = (
                        ((wr_decimal * payoff_ratio) - (1 - wr_decimal))
                        / payoff_ratio
                        * 100
                    )
                    kelly_pct = max(0, min(kelly_pct, 100))
                else:
                    kelly_pct = 0

                # R-Multiples
                r_multiples = []
                for t in trades:
                    mae = abs(t.get("mae", 0))
                    initial_risk_pct = max(mae, 2.0) if mae > 0 else 2.0
                    pnl_pct = t.get("pnl_pct", 0)
                    if initial_risk_pct > 0:
                        r_multiples.append(pnl_pct / initial_risk_pct)
                avg_r = sum(r_multiples) / len(r_multiples) if r_multiples else 0

                # Max consecutive losses
                max_consec = 0
                current = 0
                for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                    if t.get("pnl", 0) < -1:
                        current += 1
                        max_consec = max(max_consec, current)
                    else:
                        current = 0

                # Alpha decay (30d vs 6m)
                alpha_metrics = detect_alpha_decay(trades)

                # === NEW METRICS (2026-02-05) ===
                # Sortino Ratio: like Sharpe but only downside volatility
                negative_returns = [
                    t.get("pnl", 0) for t in trades if t.get("pnl", 0) < 0
                ]
                downside_std = (
                    (sum(r**2 for r in negative_returns) / len(negative_returns)) ** 0.5
                    if negative_returns
                    else 0
                )
                sortino = expectancy / downside_std if downside_std > 0.01 else 0

                # Max Drawdown (from cumulative P&L)
                cumulative = 0
                peak = 0
                max_dd = 0
                for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                    cumulative += t.get("pnl", 0)
                    peak = max(peak, cumulative)
                    dd = peak - cumulative
                    max_dd = max(max_dd, dd)

                # Best/Worst single trade
                pnls = [t.get("pnl", 0) for t in trades]
                best_trade = max(pnls) if pnls else 0
                worst_trade = min(pnls) if pnls else 0

                # Payoff Ratio (avg_win / avg_loss)
                payoff = avg_win / abs(avg_loss) if avg_loss < -0.01 else 0

                # Average hold time (hours)
                hold_times = []
                for t in trades:
                    entry = t.get("entry_time", "")
                    exit_t = t.get("exit_time", "")
                    if entry and exit_t:
                        try:
                            from datetime import datetime

                            # Handle both ISO format and simple format
                            for fmt in ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]:
                                try:
                                    e = datetime.strptime(entry[:19], fmt)
                                    x = datetime.strptime(exit_t[:19], fmt)
                                    hold_times.append((x - e).total_seconds() / 3600)
                                    break
                                except ValueError:
                                    continue
                        except Exception:
                            pass
                avg_hold_hours = sum(hold_times) / len(hold_times) if hold_times else 0

                # Trades per week (based on first/last trade dates)
                if len(trades) >= 2:
                    sorted_trades = sorted(trades, key=lambda x: x.get("exit_time", ""))
                    first_exit = sorted_trades[0].get("exit_time", "")
                    last_exit = sorted_trades[-1].get("exit_time", "")
                    try:
                        from datetime import datetime

                        for fmt in ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"]:
                            try:
                                first_dt = datetime.strptime(first_exit[:19], fmt)
                                last_dt = datetime.strptime(last_exit[:19], fmt)
                                days_span = max(1, (last_dt - first_dt).days)
                                trades_per_week = len(trades) / days_span * 7
                                break
                            except ValueError:
                                trades_per_week = 0
                    except Exception:
                        trades_per_week = 0
                else:
                    trades_per_week = 0

                # Recovery Factor: Net Profit / Max Drawdown
                recovery_factor = total_pnl / max_dd if max_dd > 0.01 else 0

                # Max consecutive wins
                max_win_streak = 0
                current_win = 0
                for t in sorted(trades, key=lambda x: x.get("exit_time", "")):
                    if t.get("pnl", 0) > 1:
                        current_win += 1
                        max_win_streak = max(max_win_streak, current_win)
                    else:
                        current_win = 0

                all_metrics[pf_short] = {
                    "trades": trade_stats["total_positions"],
                    "wins": wins_count,
                    "losses": losses_count,
                    "win_rate": win_rate,
                    "total_pnl": total_pnl,
                    "profit_factor": profit_factor,
                    "expectancy": expectancy,
                    "kelly": kelly_pct,
                    "avg_r": avg_r,
                    "max_consec": max_consec,
                    "sharpe_30d": alpha_metrics.sharpe_30d,
                    "sharpe_6m": alpha_metrics.sharpe_6m,
                    "wr_30d": alpha_metrics.win_rate_30d,
                    "wr_6m": alpha_metrics.win_rate_6m,
                    "pf_30d": alpha_metrics.profit_factor_30d,
                    "pf_6m": alpha_metrics.profit_factor_6m,
                    "is_degrading": alpha_metrics.is_degrading,
                    "alert": alpha_metrics.alert_level,
                    # New metrics
                    "sortino": sortino,
                    "max_dd": max_dd,
                    "best_trade": best_trade,
                    "worst_trade": worst_trade,
                    "payoff": payoff,
                    "avg_hold": avg_hold_hours,
                    "trades_week": trades_per_week,
                    "recovery": recovery_factor,
                    "max_win_streak": max_win_streak,
                    "avg_win": avg_win,
                    "avg_loss": avg_loss,
                }

            # Format unified table
            msg = "<b>METRICS</b>\n\n<pre>"
            msg += f"{'':8}{'CON':>7} {'HYB':>7} {'SMT':>7} {'CVR':>7} {'MAX':>7}\n"
            msg += "═" * 44 + "\n"

            # === BASIC STATS ===
            def fmt_int(v):
                return f"{v:>7}" if v else "      -"

            def fmt_pct(v):
                return f"{v:>6.0f}%" if v else "      -"

            def fmt_pnl(v):
                return f"{v:>+7,.0f}" if v else "      -"

            def fmt_pf(v):
                return f"{v:>7.2f}" if v and v > 0 else "      -"

            def fmt_exp(v):
                return f"{v:>+7.1f}" if v else "      -"

            def fmt_r(v):
                return f"{v:>+6.2f}R" if v else "      -"

            def fmt_sharpe(v):
                return f"{v:>7.2f}" if v else "      -"

            # Row: Trades
            msg += f"{'Trades':<8}"
            for pf in pf_names:
                msg += f"{fmt_int(all_metrics[pf]['trades'])} "
            msg = msg.rstrip() + "\n"

            # Row: W/L
            msg += f"{'W/L':<8}"
            for pf in pf_names:
                wins_n, loss_n = all_metrics[pf]["wins"], all_metrics[pf]["losses"]
                msg += f"{wins_n}/{loss_n}".rjust(7) + " "
            msg = msg.rstrip() + "\n"

            # Row: WR%
            msg += f"{'WR%':<8}"
            for pf in pf_names:
                msg += f"{fmt_pct(all_metrics[pf]['win_rate'])} "
            msg = msg.rstrip() + "\n"

            # Row: P&L
            msg += f"{'P&L $':<8}"
            for pf in pf_names:
                msg += f"{fmt_pnl(all_metrics[pf]['total_pnl'])} "
            msg = msg.rstrip() + "\n"

            # Row: Profit Factor
            msg += f"{'PF':<8}"
            for pf in pf_names:
                msg += f"{fmt_pf(all_metrics[pf]['profit_factor'])} "
            msg = msg.rstrip() + "\n"

            msg += "─" * 44 + "\n"

            # === RISK METRICS ===
            # Row: Max Drawdown
            msg += f"{'MaxDD$':<8}"
            for pf in pf_names:
                v = all_metrics[pf]["max_dd"]
                msg += f"{-v:>+7,.0f} " if v > 0 else "      - "
            msg = msg.rstrip() + "\n"

            # Row: Sortino Ratio
            msg += f"{'Sortino':<8}"
            for pf in pf_names:
                msg += f"{fmt_sharpe(all_metrics[pf]['sortino'])} "
            msg = msg.rstrip() + "\n"

            # Row: Recovery Factor
            msg += f"{'Recovry':<8}"
            for pf in pf_names:
                v = all_metrics[pf]["recovery"]
                msg += f"{v:>7.1f} " if v else "      - "
            msg = msg.rstrip() + "\n"

            msg += "─" * 44 + "\n"

            # === TRADE QUALITY ===
            # Row: Expectancy
            msg += f"{'Expect$':<8}"
            for pf in pf_names:
                msg += f"{fmt_exp(all_metrics[pf]['expectancy'])} "
            msg = msg.rstrip() + "\n"

            # Row: Payoff Ratio (avg win / avg loss)
            msg += f"{'Payoff':<8}"
            for pf in pf_names:
                v = all_metrics[pf]["payoff"]
                msg += f"{v:>7.2f} " if v > 0 else "      - "
            msg = msg.rstrip() + "\n"

            # Row: Avg Win / Avg Loss
            msg += f"{'AvgW/L$':<8}"
            for pf in pf_names:
                w = all_metrics[pf]["avg_win"]
                lo = all_metrics[pf]["avg_loss"]
                if w > 0 or lo < 0:
                    msg += f"{w:+.0f}/{lo:.0f} ".rjust(8)
                else:
                    msg += "      - "
            msg = msg.rstrip() + "\n"

            # Row: Best / Worst trade
            msg += f"{'Best$':<8}"
            for pf in pf_names:
                v = all_metrics[pf]["best_trade"]
                msg += f"{v:>+7,.0f} " if v else "      - "
            msg = msg.rstrip() + "\n"

            msg += f"{'Worst$':<8}"
            for pf in pf_names:
                v = all_metrics[pf]["worst_trade"]
                msg += f"{v:>+7,.0f} " if v else "      - "
            msg = msg.rstrip() + "\n"

            msg += "─" * 44 + "\n"

            # === POSITION SIZING ===
            # Row: Kelly%
            msg += f"{'Kelly%':<8}"
            for pf in pf_names:
                msg += f"{fmt_pct(all_metrics[pf]['kelly'])} "
            msg = msg.rstrip() + "\n"

            # Row: Avg R-multiple
            msg += f"{'Avg R':<8}"
            for pf in pf_names:
                msg += f"{fmt_r(all_metrics[pf]['avg_r'])} "
            msg = msg.rstrip() + "\n"

            msg += "─" * 44 + "\n"

            # === CONSISTENCY ===
            # Row: Win/Loss Streaks
            msg += f"{'Streaks':<8}"
            for pf in pf_names:
                w = all_metrics[pf]["max_win_streak"]
                lo = all_metrics[pf]["max_consec"]
                msg += f"{w}W/{lo}L".rjust(7) + " "
            msg = msg.rstrip() + "\n"

            # Row: Avg Hold Time
            msg += f"{'AvgHold':<8}"
            for pf in pf_names:
                h = all_metrics[pf]["avg_hold"]
                if h > 24:
                    msg += f"{h / 24:>5.1f}d ".rjust(8)
                elif h > 0:
                    msg += f"{h:>5.1f}h ".rjust(8)
                else:
                    msg += "      - "
            msg = msg.rstrip() + "\n"

            # Row: Trades per week
            msg += f"{'Trd/Wk':<8}"
            for pf in pf_names:
                v = all_metrics[pf]["trades_week"]
                msg += f"{v:>7.1f} " if v > 0 else "      - "
            msg = msg.rstrip() + "\n"

            msg += "─" * 44 + "\n"

            # === ALPHA DECAY (30d vs 6m) ===
            msg += f"{'Shrp30d':<8}"
            for pf in pf_names:
                msg += f"{fmt_sharpe(all_metrics[pf]['sharpe_30d'])} "
            msg = msg.rstrip() + "\n"

            msg += f"{'Shrp6m':<8}"
            for pf in pf_names:
                msg += f"{fmt_sharpe(all_metrics[pf]['sharpe_6m'])} "
            msg = msg.rstrip() + "\n"

            msg += f"{'WR30d%':<8}"
            for pf in pf_names:
                msg += f"{fmt_pct(all_metrics[pf]['wr_30d'])} "
            msg = msg.rstrip() + "\n"

            msg += f"{'WR6m%':<8}"
            for pf in pf_names:
                msg += f"{fmt_pct(all_metrics[pf]['wr_6m'])} "
            msg = msg.rstrip() + "\n"

            msg += "</pre>\n"

            # Alpha decay alerts
            degrading = [pf for pf in pf_names if all_metrics[pf]["is_degrading"]]
            if degrading:
                msg += f"\n⚠️ <b>Alpha Decay:</b> {', '.join(degrading)}\n"
            else:
                msg += "\n✅ No alpha decay detected\n"

            # Legend (expanded)
            msg += "\n<code>MaxDD=Max Drawdown | Sortino=Risk-adj</code>\n"
            msg += "<code>Payoff=AvgWin/AvgLoss | Recovry=PnL/DD</code>\n"
            msg += "<code>Streaks=MaxWin/MaxLoss consecutive</code>"

            await update.message.reply_text(
                self._truncate_message(msg), parse_mode="HTML"
            )
        except Exception as e:
            logger.exception(f"Error in cmd_metrics: {e}")
            await update.message.reply_text(self._format_error("calcular metrics"))

    async def cmd_alpha(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """DEPRECATED: Use /metrics instead. Redirects to unified metrics command."""
        # 2026-02-03: Merged into /metrics
        await self.cmd_metrics(update, context)

    async def cmd_daily(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show daily P&L breakdown for all portfolios.

        Usage:
            /daily       - Show last 7 days
            /daily 14    - Show last 14 days (max 30)
        """
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return

        try:
            # Parse days argument (default 7, max 30)
            days = 7
            if context.args and context.args[0].isdigit():
                days = min(30, max(1, int(context.args[0])))

            # Load V4 state
            state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
            if not state_file.exists():
                await update.message.reply_text("V4 no ha iniciado aun")
                return

            state = json.loads(state_file.read_text(encoding="utf-8"))
            portfolios = _extract_portfolios(state)

            # Collect trades for all portfolios
            pf_names = ["conservative", "hybrid", "smart", "carver", "max"]

            # Build daily P&L map: {date: {portfolio: (gross_pnl, fees, trades)}}
            daily_data: dict[str, dict[str, tuple[float, float, int]]] = {}
            today = datetime.now().date()

            for pf_name in pf_names:
                pf = portfolios.get(pf_name, {})
                trades = pf.get("trades_history", [])

                for trade in trades:
                    exit_time_str = trade.get("exit_time", "")
                    if not exit_time_str:
                        continue
                    try:
                        exit_dt = datetime.fromisoformat(
                            exit_time_str.replace("Z", "+00:00")
                        )
                        trade_date = exit_dt.date()
                        days_ago = (today - trade_date).days
                        if days_ago >= days:
                            continue

                        date_key = trade_date.strftime("%d/%m")
                        if date_key not in daily_data:
                            daily_data[date_key] = {p: (0.0, 0.0, 0) for p in pf_names}

                        # Track GROSS P&L and fees separately
                        entry_fee = trade.get("entry_commission", 0)
                        exit_fee = trade.get("exit_commission", 0)
                        total_fees = entry_fee + exit_fee
                        gross_pnl = trade.get("pnl", 0) + total_fees

                        cur_pnl, cur_fees, cur_trades = daily_data[date_key][pf_name]
                        daily_data[date_key][pf_name] = (
                            cur_pnl + gross_pnl,
                            cur_fees + total_fees,
                            cur_trades + 1,
                        )
                    except (ValueError, TypeError):
                        continue

            if not daily_data:
                await update.message.reply_text(
                    f"No hay trades en los ultimos {days} dias"
                )
                return

            # Sort dates chronologically
            sorted_dates = sorted(
                daily_data.keys(), key=lambda d: datetime.strptime(d, "%d/%m")
            )

            # Build message
            msg = f"<b>📅 DAILY P&L ({days}d)</b>\n\n<pre>"
            msg += (
                f"{'DATE':<6}{'CON':>7} {'HYB':>7} {'SMT':>7} {'CVR':>7} {'MAX':>7}\n"
            )
            msg += f"{'':6}{'═' * 39}\n"

            totals_gross = {p: 0.0 for p in pf_names}
            totals_fees = {p: 0.0 for p in pf_names}

            for date_key in sorted_dates:
                row = f"{date_key:<6}"
                for pf_name in pf_names:
                    gross, fees, trades = daily_data[date_key].get(
                        pf_name, (0.0, 0.0, 0)
                    )
                    totals_gross[pf_name] += gross
                    totals_fees[pf_name] += fees
                    if trades > 0:
                        # Format: +123(5) or -45(2) - max 7 chars
                        cell = f"{gross:+.0f}({trades})"
                        row += f"{cell:>8}"
                    else:
                        row += "       ·"
                msg += row + "\n"

            msg += f"{'':6}{'─' * 39}\n"

            # TOTAL row (GROSS)
            row = f"{'TOTAL':<6}"
            for pf_name in pf_names:
                row += f"{totals_gross[pf_name]:>+8.0f}"
            msg += row + "\n"

            # FEES row (negative)
            row = f"{'FEES':<6}"
            for pf_name in pf_names:
                row += f"{-totals_fees[pf_name]:>+8.0f}"
            msg += row + "\n"

            # NETTO row (GROSS - FEES)
            row = f"{'NETTO':<6}"
            for pf_name in pf_names:
                netto = totals_gross[pf_name] - totals_fees[pf_name]
                row += f"{netto:>+8.0f}"
            msg += row + "\n"

            msg += "</pre>"

            await update.message.reply_text(msg, parse_mode="HTML")

        except Exception as e:
            logger.exception(f"Error in cmd_daily: {e}")
            await update.message.reply_text(self._format_error("obtener daily"))

    async def cmd_ib(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show IB Live V4 status dashboard."""
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
        try:
            # Check daemon status
            ib_running, ib_hb = self._check_ib_v4_heartbeat()

            # Read state
            state = await self._read_ib_live_v4_state()

            if state is None and not ib_running:
                await update.message.reply_text(
                    "IB Live V4 no ha iniciado aun.\n"
                    "<code>python ib_live_v4.py</code>",
                    parse_mode="HTML",
                )
                return

            portfolio = (state or {}).get(
                "portfolio", ib_hb.get("portfolio", "?") if ib_hb else "?"
            )
            equity = (state or {}).get("equity", 0)
            cash = (state or {}).get("cash", 0)
            total_commissions = (state or {}).get("total_commissions", 0)
            dry_run = ib_hb.get("dry_run", False) if ib_hb else False
            status_str = "Running" if ib_running else "Offline"
            dry_str = " DRY" if dry_run else ""

            # Header
            msg = f"<b>IB LIVE V4 | {portfolio}{dry_str}</b>\n"
            msg += f"Equity: ${equity:,.0f} | Cash: ${cash:,.0f}\n"
            msg += f"Status: {status_str} | Fees: ${total_commissions:,.1f}\n"

            # Positions
            if state:
                ib_positions = self._extract_ib_positions(state)
                if ib_positions:
                    # Fetch live prices
                    all_symbols = [p["symbol"] for p in ib_positions]
                    live_prices = await self._fetch_prices_with_timeout(
                        list(set(all_symbols))
                    )

                    msg += f"\n<b>Positions ({len(ib_positions)})</b>\n<pre>"
                    msg += f"{'SYM':<8} {'DIR':>3} {'ENTRY':>7} {'NOW':>7} {'P&L':>6} {'IB':>3}\n"
                    msg += "─" * 40 + "\n"
                    total_unrl = 0.0
                    for pos in ib_positions:
                        symbol = pos.get("symbol", "?")
                        direction = pos.get("direction", "long").upper()
                        entry_price = float(pos.get("entry_price", 0))
                        current = float(
                            live_prices.get(
                                symbol, pos.get("current_price", entry_price)
                            )
                        )
                        shares = float(pos.get("shares", 0))
                        ib_state = pos.get("ib_state", "?")

                        if entry_price <= 0:
                            continue

                        if direction == "LONG":
                            pnl = (current - entry_price) * shares
                        else:
                            pnl = (entry_price - current) * shares
                        total_unrl += pnl

                        dir_s = "L" if direction == "LONG" else "S"
                        # IB order state: OK if FILLED, else first 3 chars
                        ib_s = (
                            "OK" if ib_state in ("FILLED", "ACTIVE") else ib_state[:3]
                        )
                        sym_s = symbol[:8]
                        msg += f"{sym_s:<8} {dir_s:>3} {entry_price:>7.1f} {current:>7.1f} {pnl:>+6.0f} {ib_s:>3}\n"

                    msg += f"{'':─<40}\n"
                    msg += f"{'Unrealized':>30} {total_unrl:>+6.0f}\n"
                    msg += "</pre>"
                else:
                    msg += "\nNo open positions\n"

                # Trade stats
                trades = state.get("trades", [])
                if trades:
                    wins = sum(1 for t in trades if t.get("pnl", 0) > 0)
                    losses = sum(1 for t in trades if t.get("pnl", 0) <= 0)
                    total_trades = len(trades)
                    wr = (wins / total_trades * 100) if total_trades > 0 else 0
                    realized = sum(t.get("pnl", 0) for t in trades)
                    msg += f"\n<b>Stats:</b> {total_trades} trades | {wins}W/{losses}L ({wr:.0f}%) | Real ${realized:+,.0f}\n"

                # Recent exits (last 5)
                if trades:
                    recent = trades[-5:]
                    msg += "\n<b>Recent exits:</b>\n<pre>"
                    for t in reversed(recent):
                        sym = t.get("symbol", "?")[:8]
                        reason = t.get("exit_reason", "?")
                        reason_upper = reason.upper()
                        if "TRAILING" in reason_upper:
                            reason_s = "TRL"
                        elif "STOP_LOSS" in reason_upper:
                            reason_s = "STP"
                        elif "TARGET" in reason_upper:
                            reason_s = "TGT"
                        elif "TIME" in reason_upper:
                            reason_s = "TIM"
                        elif "MANUAL" in reason_upper:
                            reason_s = "MAN"
                        elif "EOD" in reason_upper:
                            reason_s = "EOD"
                        elif "PARTIAL" in reason_upper:
                            reason_s = "50%"
                        else:
                            reason_s = reason_upper[:3]
                        pnl = t.get("pnl", 0)
                        msg += f"{sym:<8} {reason_s}  {pnl:>+.2f}\n"
                    msg += "</pre>"

            await update.message.reply_text(
                self._truncate_message(msg), parse_mode="HTML"
            )
        except Exception as e:
            logger.exception(f"Error in cmd_ib: {e}")
            await update.message.reply_text(self._format_error("obtener IB status"))

    async def cmd_close(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Manual close position: /close SYMBOL [PORTFOLIO] or /close ALL PORTFOLIO

        Examples:
            /close AAPL           - Close AAPL from all portfolios
            /close AAPL CON       - Close AAPL from CONSERVATIVE only
            /close ALL CON        - Close ALL positions from CONSERVATIVE
        """
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        # Debug: confirm handler is called
        msg_text = update.message.text if update.message else "N/A"
        logger.info(f"cmd_close handler called with message: '{msg_text}'")
        try:
            # Parse args manually (MessageHandler doesn't provide context.args)
            # Format: /close SYMBOL [PORTFOLIO] or /close ALL PORTFOLIO
            parts = msg_text.split() if msg_text else []
            args = parts[1:] if len(parts) > 1 else []  # Skip the /close command itself
            logger.info(f"cmd_close parsed args: {args}")
            if not args:
                await update.message.reply_text(
                    "<b>Usage:</b>\n"
                    "<code>/close SYMBOL [PORTFOLIO]</code>\n"
                    "<code>/close ALL PORTFOLIO</code>\n\n"
                    "<b>Examples:</b>\n"
                    "<code>/close AAPL</code> - Close from all\n"
                    "<code>/close AAPL CON</code> - Close from CONSERVATIVE\n"
                    "<code>/close AAPL IB</code> - Close from IB Live\n"
                    "<code>/close ALL CON</code> - Close ALL from CONSERVATIVE\n"
                    "<code>/close ALL IB</code> - Close ALL from IB Live",
                    parse_mode="HTML",
                )
                return

            symbol = args[0].upper()
            portfolio_filter = args[1].upper() if len(args) > 1 else None

            # Map abbreviations (2026-01-29: updated to 5 portfolios)
            portfolio_map = {
                "CON": "conservative",
                "CONSERVATIVE": "conservative",
                "HYBRID": "hybrid",
                "HYB": "hybrid",
                "SMART": "smart",
                "SMT": "smart",
                "CARVER": "carver",
                "CVR": "carver",
                "V": "carver",
                "MAX": "max",
                "M": "max",
                "IB": "_ib_live_v4",
            }

            # Handle /close ALL PORTFOLIO
            if symbol == "ALL":
                if not portfolio_filter:
                    await update.message.reply_text(
                        "<b>Error:</b> Portfolio required for /close ALL\n"
                        "<code>/close ALL CON</code> - Close all from CONSERVATIVE",
                        parse_mode="HTML",
                    )
                    return

                target_portfolio = portfolio_map.get(portfolio_filter)
                if not target_portfolio:
                    await update.message.reply_text(
                        f"Unknown portfolio: {portfolio_filter}"
                    )
                    return

                # IB Live V4: close all positions via ib_close_requests.json
                if target_portfolio == "_ib_live_v4":
                    ib_state = await self._read_ib_live_v4_state()
                    if not ib_state:
                        await update.message.reply_text("IB Live V4 state not found.")
                        return
                    ib_positions = self._extract_ib_positions(ib_state)
                    if not ib_positions:
                        await update.message.reply_text("No IB positions to close.")
                        return
                    ib_close_file = (
                        Path(__file__).parent / "data" / "ib_close_requests.json"
                    )
                    ib_requests = [
                        {
                            "symbol": p["symbol"],
                            "requested_at": datetime.now().isoformat(),
                            "reason": "MANUAL_TELEGRAM_ALL",
                        }
                        for p in ib_positions
                    ]

                    def write_ib_bulk():
                        existing = []
                        if FILE_LOCK_AVAILABLE:
                            lock = filelock.FileLock(
                                str(ib_close_file) + ".lock", timeout=5
                            )
                            with lock:
                                if ib_close_file.exists():
                                    try:
                                        existing = json.loads(
                                            ib_close_file.read_text(encoding="utf-8")
                                        )
                                    except json.JSONDecodeError:
                                        existing = []
                                existing.extend(ib_requests)
                                ib_close_file.write_text(
                                    json.dumps(existing, indent=2), encoding="utf-8"
                                )
                        else:
                            if ib_close_file.exists():
                                try:
                                    existing = json.loads(
                                        ib_close_file.read_text(encoding="utf-8")
                                    )
                                except json.JSONDecodeError:
                                    existing = []
                            existing.extend(ib_requests)
                            ib_close_file.write_text(
                                json.dumps(existing, indent=2), encoding="utf-8"
                            )

                    await asyncio.to_thread(write_ib_bulk)
                    msg = f"<b>CLOSE ALL IB</b>\n\nQueued {len(ib_requests)} IB positions:\n<pre>"
                    for r in ib_requests:
                        msg += f"  {r['symbol'][:10]}\n"
                    msg += "</pre>\n<i>Will be processed in next IB scan cycle.</i>"
                    await update.message.reply_text(msg, parse_mode="HTML")
                    return

                # Load state and get all positions from that portfolio
                # FIX (2026-01-23): Use async_read_json for proper file locking
                state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
                state = await async_read_json(state_file)
                if state is None:
                    await update.message.reply_text("No state file found.")
                    return

                # 2026-02-03: V4 has nested 'portfolios' key
                portfolios = _extract_portfolios(state)
                pdata = portfolios.get(target_portfolio, {})
                positions = pdata.get("position_details", [])

                if not positions:
                    await update.message.reply_text(
                        f"No positions in {portfolio_filter}"
                    )
                    return

                # Create close requests for all positions
                closed = []
                for pos in positions:
                    closed.append(
                        {
                            "portfolio": target_portfolio.upper(),
                            "symbol": pos.get("symbol"),
                            "direction": pos.get("direction", "long"),
                            "shares": pos.get("shares", 0),
                            "entry_price": pos.get("entry_price", 0),
                        }
                    )

                # Write close requests
                close_request_file = (
                    Path(__file__).parent / "data" / "close_requests.json"
                )

                def write_bulk_close_requests():
                    requests = []
                    if FILE_LOCK_AVAILABLE:
                        lock = filelock.FileLock(
                            str(close_request_file) + ".lock", timeout=5
                        )
                        with lock:
                            if close_request_file.exists():
                                try:
                                    requests = json.loads(
                                        close_request_file.read_text(encoding="utf-8")
                                    )
                                except json.JSONDecodeError:
                                    requests = []

                            for c in closed:
                                requests.append(
                                    {
                                        "symbol": c["symbol"],
                                        "portfolio": c["portfolio"].lower(),
                                        "requested_at": datetime.now().isoformat(),
                                        "reason": "MANUAL_TELEGRAM_ALL",
                                    }
                                )

                            close_request_file.write_text(
                                json.dumps(requests, indent=2), encoding="utf-8"
                            )
                    else:
                        if close_request_file.exists():
                            try:
                                requests = json.loads(
                                    close_request_file.read_text(encoding="utf-8")
                                )
                            except json.JSONDecodeError:
                                requests = []

                        for c in closed:
                            requests.append(
                                {
                                    "symbol": c["symbol"],
                                    "portfolio": c["portfolio"].lower(),
                                    "requested_at": datetime.now().isoformat(),
                                    "reason": "MANUAL_TELEGRAM_ALL",
                                }
                            )

                        close_request_file.write_text(
                            json.dumps(requests, indent=2), encoding="utf-8"
                        )

                await asyncio.to_thread(write_bulk_close_requests)

                msg = f"<b>CLOSE ALL {portfolio_filter}</b>\n\n"
                msg += f"Queued {len(closed)} positions for close:\n<pre>"
                for c in closed:
                    msg += f"  {c['symbol'][:10]:<10} {c['direction'][:5]}\n"
                msg += "</pre>\n<i>Will be processed in next scan cycle.</i>"

                await update.message.reply_text(msg, parse_mode="HTML")
                return

            # Original single-symbol close logic
            # Validate symbol (1-15 chars, alphanumeric with . - allowed)
            if (
                not symbol
                or len(symbol) > 15
                or not all(c.isalnum() or c in ".-" for c in symbol)
            ):
                await update.message.reply_text("Invalid symbol format.")
                return

            # IB Live V4: single-symbol close via ib_close_requests.json
            if (
                portfolio_filter
                and portfolio_map.get(portfolio_filter) == "_ib_live_v4"
            ):
                ib_state = await self._read_ib_live_v4_state()
                if not ib_state:
                    await update.message.reply_text("IB Live V4 state not found.")
                    return
                ib_positions = self._extract_ib_positions(ib_state)
                found = [p for p in ib_positions if p.get("symbol") == symbol]
                if not found:
                    all_ib_syms = [p.get("symbol") for p in ib_positions]
                    await update.message.reply_text(
                        f"No IB position for {symbol}.\nIB symbols: {all_ib_syms}"
                    )
                    return
                ib_close_file = (
                    Path(__file__).parent / "data" / "ib_close_requests.json"
                )
                ib_req = {
                    "symbol": symbol,
                    "requested_at": datetime.now().isoformat(),
                    "reason": "MANUAL_TELEGRAM",
                }

                def write_ib_single():
                    existing = []
                    if FILE_LOCK_AVAILABLE:
                        lock = filelock.FileLock(
                            str(ib_close_file) + ".lock", timeout=5
                        )
                        with lock:
                            if ib_close_file.exists():
                                try:
                                    existing = json.loads(
                                        ib_close_file.read_text(encoding="utf-8")
                                    )
                                except json.JSONDecodeError:
                                    existing = []
                            existing.append(ib_req)
                            ib_close_file.write_text(
                                json.dumps(existing, indent=2), encoding="utf-8"
                            )
                    else:
                        if ib_close_file.exists():
                            try:
                                existing = json.loads(
                                    ib_close_file.read_text(encoding="utf-8")
                                )
                            except json.JSONDecodeError:
                                existing = []
                        existing.append(ib_req)
                        ib_close_file.write_text(
                            json.dumps(existing, indent=2), encoding="utf-8"
                        )

                await asyncio.to_thread(write_ib_single)
                pos = found[0]
                msg = (
                    f"<b>Close request queued (IB)</b>\n\n"
                    f"📤 IB: {symbol} {pos.get('direction', 'long').upper()}\n"
                    f"   {float(pos.get('shares', 0)):.2f} shares @ ${float(pos.get('entry_price', 0)):.2f}\n\n"
                    f"<i>Will be processed in next IB scan cycle.</i>"
                )
                await update.message.reply_text(msg, parse_mode="HTML")
                return

            # Load state (async-safe with file locking)
            # FIX (2026-01-23): Use async_read_json for proper file locking
            state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
            state = await async_read_json(state_file)
            if state is None:
                await update.message.reply_text("No state file found or read error.")
                return

            # 2026-02-03: V4 has nested 'portfolios' key
            portfolios_dict = _extract_portfolios(state)

            closed = []
            portfolios_to_check = ["conservative", "hybrid", "smart", "carver", "max"]

            if portfolio_filter:
                target_portfolio = portfolio_map.get(portfolio_filter)
                if not target_portfolio:
                    await update.message.reply_text(
                        f"Unknown portfolio: {portfolio_filter}"
                    )
                    return
                portfolios_to_check = [target_portfolio]

            for pname in portfolios_to_check:
                pdata = portfolios_dict.get(pname, {})
                # C7 fix: position_details is a list, not a dict
                positions = pdata.get("position_details", [])
                logger.info(
                    f"Checking {pname}: {len(positions)} positions, symbols: {[p.get('symbol') for p in positions]}"
                )
                for pos in positions:
                    pos_symbol = pos.get("symbol")
                    logger.info(
                        f"Comparing '{pos_symbol}' == '{symbol}' -> {pos_symbol == symbol}"
                    )
                    if pos_symbol == symbol:
                        closed.append(
                            {
                                "portfolio": pname.upper(),
                                "symbol": symbol,
                                "direction": pos.get("direction", "long"),
                                "shares": pos.get("shares", 0),
                                "entry_price": pos.get("entry_price", 0),
                            }
                        )

            if not closed:
                # Debug info to help diagnose matching issues
                all_symbols = []
                for pname in portfolios_to_check:
                    pdata = portfolios_dict.get(pname, {})
                    positions = pdata.get("position_details", [])
                    all_symbols.extend(
                        [f"{pname}: {p.get('symbol')}" for p in positions]
                    )
                debug_info = (
                    f"\nSearched: {portfolios_to_check}\nFound symbols: {all_symbols}"
                )
                await update.message.reply_text(
                    f"No position found for {symbol}.{debug_info}"
                )
                return

            # Write close request file for paper_trader to process (with file locking)
            close_request_file = Path(__file__).parent / "data" / "close_requests.json"

            def write_close_requests():
                requests = []
                # Use file lock if available with context manager for safe release
                if FILE_LOCK_AVAILABLE:
                    lock = filelock.FileLock(
                        str(close_request_file) + ".lock", timeout=5
                    )
                    with lock:
                        if close_request_file.exists():
                            try:
                                requests = json.loads(
                                    close_request_file.read_text(encoding="utf-8")
                                )
                            except json.JSONDecodeError:
                                requests = []

                        for c in closed:
                            requests.append(
                                {
                                    "symbol": c["symbol"],
                                    "portfolio": c["portfolio"].lower(),
                                    "requested_at": datetime.now().isoformat(),
                                    "reason": "MANUAL_TELEGRAM",
                                }
                            )

                        close_request_file.write_text(
                            json.dumps(requests, indent=2), encoding="utf-8"
                        )
                else:
                    # Fallback without locking
                    if close_request_file.exists():
                        try:
                            requests = json.loads(
                                close_request_file.read_text(encoding="utf-8")
                            )
                        except json.JSONDecodeError:
                            requests = []

                    for c in closed:
                        requests.append(
                            {
                                "symbol": c["symbol"],
                                "portfolio": c["portfolio"].lower(),
                                "requested_at": datetime.now().isoformat(),
                                "reason": "MANUAL_TELEGRAM",
                            }
                        )

                    close_request_file.write_text(
                        json.dumps(requests, indent=2), encoding="utf-8"
                    )

            await asyncio.to_thread(write_close_requests)

            # MEDIUM-1 FIX (2026-01-20): Invalidate state cache after close request
            # This ensures /positions shows up-to-date info immediately
            await self._invalidate_state_cache()

            msg = "<b>Close request queued</b>\n\n"
            for c in closed:
                msg += f"📤 {c['portfolio']}: {c['symbol']} {c['direction'].upper()}\n"
                msg += f"   {c['shares']:.2f} shares @ ${c['entry_price']:.2f}\n"
            msg += "\n<i>Will be processed in next scan cycle.</i>"

            await update.message.reply_text(msg, parse_mode="HTML")

        except Exception as e:
            logger.exception(f"Error in cmd_close: {e}")
            await update.message.reply_text(self._format_error("cerrar posicion"))

    async def cmd_pause(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Pause trading: /pause

        Creates STOP_TRADING file to halt all new entries.
        Existing positions will still be managed (stops, exits).
        """
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        try:
            stop_file = Path(__file__).parent / "STOP_TRADING"
            stop_file.write_text(
                f"PAUSED via Telegram\n"
                f"Time: {datetime.now().isoformat()}\n"
                f"User: Manual pause\n"
            )
            await update.message.reply_text(
                "⏸️ <b>Trading PAUSED</b>\n\n"
                "• No new entries will be taken\n"
                "• Existing positions still managed\n"
                "• Use /resume to restart\n\n"
                "<i>STOP_TRADING file created</i>",
                parse_mode="HTML",
            )
            logger.info("Trading paused via Telegram command")
        except Exception as e:
            logger.exception(f"Error in cmd_pause: {e}")
            await update.message.reply_text(self._format_error("pausar trading"))

    async def cmd_resume(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Resume trading: /resume

        Removes STOP_TRADING file to allow new entries.
        """
        if not self._has_message(update):
            return
        if not self._is_authorized(update):
            return
        try:
            stop_file = Path(__file__).parent / "STOP_TRADING"
            if stop_file.exists():
                stop_file.unlink()
                await update.message.reply_text(
                    "▶️ <b>Trading RESUMED</b>\n\n"
                    "• New entries are now allowed\n"
                    "• Normal trading operations restored\n\n"
                    "<i>STOP_TRADING file removed</i>",
                    parse_mode="HTML",
                )
                logger.info("Trading resumed via Telegram command")
            else:
                await update.message.reply_text(
                    "ℹ️ Trading was not paused.\n" "No STOP_TRADING file found.",
                    parse_mode="HTML",
                )
        except Exception as e:
            logger.exception(f"Error in cmd_resume: {e}")
            await update.message.reply_text(self._format_error("reanudar trading"))

    async def send_startup_status(self, context: ContextTypes.DEFAULT_TYPE):
        """Send full status message on bot startup (same as /status)."""
        try:
            v3_state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
            state = await async_read_json(v3_state_file)

            if not state:
                msg = "Bot started. No trading data available."
            else:
                msg = "Bot restarted.\n\n"
                msg += await self._format_full_status(state)
                # FIX (2026-02-01): Truncate to 4096 chars to prevent BadRequest
                msg = self._truncate_message(msg)

            await context.bot.send_message(
                chat_id=self.chat_id, text=msg, parse_mode="HTML"
            )
            logger.info("Startup status sent")
        except Exception as e:
            logger.error(f"Error sending startup status: {e}")

    async def check_drawdown_alerts(self, context: ContextTypes.DEFAULT_TYPE):
        """Check for drawdown and alert if exceeded thresholds (E2).

        Runs as a scheduled job every 15 minutes.
        Alerts at 2%, 5%, and 10% drawdown thresholds.
        """
        try:
            if not ANALYTICS_AVAILABLE:
                return

            # H3 FIX: Use to_thread for blocking TradeAnalytics
            def _get_drawdown():
                analytics = TradeAnalytics(
                    state_file=Path(__file__).parent / "data" / "paper_trading_v4.json"
                )
                return analytics.get_drawdown_status()

            drawdown_status = await asyncio.to_thread(_get_drawdown)

            # Get thresholds from config (default [2, 5, 10])
            thresholds = _cfg.telegram.drawdown_alert_thresholds if _cfg else [2, 5, 10]

            # Load persisted alert state (survives restarts)
            alert_state = _load_alert_state()
            state_changed = False

            for portfolio_name, status in drawdown_status.items():
                drawdown_pct = status["drawdown_pct"]

                for threshold in thresholds:
                    if drawdown_pct >= threshold:
                        # Check if already alerted for this threshold today
                        alert_key = f"drawdown_{portfolio_name}_{threshold}"
                        today = datetime.now().strftime("%Y-%m-%d")
                        last_alert = alert_state.get(alert_key)

                        if last_alert != today:
                            # Send alert
                            equity = status["equity"]
                            emoji = "WARNING" if threshold < 10 else "CRITICAL"

                            # Determine status based on threshold
                            if threshold < 5:
                                status_text = "Informativo - trading continua"
                                action_text = "Bloqueo diario: -3% | Emergency: 10%"
                            elif threshold < 10:
                                status_text = "Atencion - monitoreando"
                                action_text = "Bloqueo diario: -3% | Emergency: 10%"
                            else:
                                status_text = "BLOQUEADO - kill switch activado"
                                action_text = "Nuevas entradas detenidas"

                            # Get total drawdown from initial capital for context
                            total_dd = status.get("total_drawdown_pct", 0)

                            msg = (
                                f"<b>{emoji} DRAWDOWN ALERT</b>\n\n"
                                f"<b>{portfolio_name.upper()}</b>\n"
                                f"Drawdown HOY: -{drawdown_pct:.1f}%\n"
                                f"Drawdown Total: -{total_dd:.1f}%\n"
                                f"Equity: ${equity:,.0f}\n\n"
                                f"<i>Estado: {status_text}</i>\n"
                                f"<i>{action_text}</i>"
                            )

                            await context.bot.send_message(
                                chat_id=self.chat_id, text=msg, parse_mode="HTML"
                            )
                            alert_state[alert_key] = today
                            state_changed = True
                            logger.warning(
                                f"Drawdown alert sent: {portfolio_name} at {drawdown_pct:.1f}%"
                            )
                        break  # Only alert for highest exceeded threshold

            # Persist alert state to file (survives restarts)
            if state_changed:
                _save_alert_state(alert_state)

        except Exception as e:
            logger.exception(f"Error in check_drawdown_alerts: {e}")

    def _update_heartbeat(self, status: str = "running"):
        """Update heartbeat file so watchdog knows daemon is alive."""
        try:
            heartbeat_file = Path(__file__).parent / "data" / "heartbeat_telegram.json"
            heartbeat_file.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "timestamp": datetime.now().isoformat(),
                "status": status,
                "daemon": "telegram_daemon",
            }
            atomic_write_json(heartbeat_file, data)
        except Exception as e:
            logger.debug(f"Failed to update heartbeat: {e}")

    async def _send_with_retry(
        self,
        context: ContextTypes.DEFAULT_TYPE,
        text: str,
        parse_mode: str = "HTML",
        max_retries: int = 3,
    ) -> bool:
        """Send message with exponential backoff retry (D2).

        Retries on NetworkError and TimedOut. Falls back to plain text on BadRequest.

        Args:
            context: Telegram context
            text: Message to send
            parse_mode: HTML or None
            max_retries: Maximum retry attempts

        Returns True if sent successfully, False otherwise.
        """
        for attempt in range(max_retries):
            try:
                await context.bot.send_message(
                    chat_id=self.chat_id, text=text, parse_mode=parse_mode
                )
                return True
            except BadRequest as e:
                # BadRequest often means malformed HTML - try without parse_mode
                logger.warning(
                    f"BadRequest (attempt {attempt + 1}), trying plain text: {e}"
                )
                try:
                    # Strip HTML tags for fallback (use module-level compiled regex)
                    plain_text = _RE_HTML_TAGS.sub("", text)
                    await context.bot.send_message(
                        chat_id=self.chat_id, text=plain_text[: self.MAX_MESSAGE_LENGTH]
                    )
                    return True
                except Exception:
                    return False
            except Forbidden as e:
                # User blocked bot - don't retry
                logger.warning(f"Forbidden sending message: {e}")
                return False
            except (NetworkError, TimedOut) as e:
                # Network issues - retry with backoff
                wait_time = 2**attempt  # 1, 2, 4 seconds
                logger.warning(
                    f"Network error (attempt {attempt + 1}/{max_retries}), retrying in {wait_time}s: {e}"
                )
                if attempt < max_retries - 1:
                    await asyncio.sleep(wait_time)
                else:
                    logger.error(f"Failed to send message after {max_retries} attempts")
                    return False
            except Exception as e:
                logger.exception(f"Unexpected error sending message: {e}")
                return False
        return False

    async def check_notifications(self, context: ContextTypes.DEFAULT_TYPE):
        """Check for pending notifications and send them (C1).

        Runs as a scheduled job every 30 seconds.
        Reads from notification queue and sends formatted messages.
        Also updates heartbeat so watchdog knows daemon is alive.
        """
        try:
            # Update heartbeat first - proves the job scheduler is alive
            self._update_heartbeat()

            # H8 FIX: Use to_thread for blocking file I/O
            pending = await asyncio.to_thread(get_pending_notifications)
            if not pending:
                return

            for notif in pending:
                msg = format_notification_message(notif)
                # D2 FIX: Use retry helper for resilient sending
                success = await self._send_with_retry(context, msg)
                if success:
                    logger.info(
                        f"Sent notification: {notif.get('type')} {notif.get('symbol')}"
                    )
                else:
                    logger.warning(
                        f"Failed to send notification: {notif.get('type')} {notif.get('symbol')}"
                    )

        except Exception as e:
            logger.exception(f"Error in check_notifications: {e}")

    async def send_daily_summary(self, context: ContextTypes.DEFAULT_TYPE):
        """Send daily summary at 18:00 Munich time (C1).

        Shows today's P&L, wins/losses for each portfolio.
        """
        try:
            state_file = Path(__file__).parent / "data" / "paper_trading_v4.json"
            # H9 FIX: Use to_thread for blocking file I/O
            summary = await asyncio.to_thread(get_daily_summary_data, state_file)

            if not summary:
                logger.warning("Could not get daily summary data")
                return

            msg = format_daily_summary(summary)
            # FIX (2026-02-01): Truncate to 4096 chars to prevent BadRequest
            msg = self._truncate_message(msg)
            await context.bot.send_message(
                chat_id=self.chat_id, text=msg, parse_mode="HTML"
            )
            logger.info("Sent daily summary")

        except Exception as e:
            logger.exception(f"Error in send_daily_summary: {e}")


def main():
    print("=" * 50)
    print("TELEGRAM BOT V3")
    print("=" * 50)
    logger.info("=" * 50)
    logger.info("TELEGRAM BOT V3 STARTING")
    logger.info("=" * 50)

    # C3 FIX: Signal handlers for graceful shutdown
    shutdown_requested = False

    def signal_handler(signum, frame):
        nonlocal shutdown_requested
        sig_name = signal.Signals(signum).name
        if not shutdown_requested:
            shutdown_requested = True
            logger.info(f"Received {sig_name}, initiating graceful shutdown...")
            print(f"\n{sig_name} received, shutting down...")
        else:
            logger.warning(f"Received {sig_name} again, forcing exit...")
            sys.exit(1)

    # Register signal handlers (SIGTERM for systemd/docker, SIGINT for Ctrl+C)
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    # Windows doesn't have SIGHUP, so only add if available
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, signal_handler)

    try:
        bot = TradingTelegramBot()
        bot.start()
    except KeyboardInterrupt:
        logger.info("Telegram bot stopped by user (KeyboardInterrupt)")
    except Exception as e:
        logger.exception(f"FATAL: Telegram bot crashed unexpectedly: {e}")
        raise
    finally:
        logger.info("Telegram bot main() exited")


if __name__ == "__main__":
    main()
