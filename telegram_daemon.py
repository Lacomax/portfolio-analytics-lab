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
from datetime import UTC, datetime, time, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from src.persistence.trading_db import TradingDB

MUNICH_TZ = ZoneInfo("Europe/Berlin")
ET_TZ = ZoneInfo("US/Eastern")

# File locking for safe concurrent access
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False
    logging.critical(  # noqa: LOG015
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
            with env_path.open(encoding="utf-8") as f:
                for _line_num, raw_line in enumerate(f, 1):
                    line = raw_line.strip()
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
    from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TimedOut
    from telegram.ext import (
        Application,
        CallbackQueryHandler,
        CommandHandler,
        ContextTypes,
        MessageHandler,
        filters,
    )

    from telegram import Update

except ImportError:
    print("ERROR: pip install python-telegram-bot")
    sys.exit(1)

# Load configuration from config.yaml
from src.calendar.trading_calendar import TradingCalendar
from src.config import get_config
from src.paper_trading.constants import STATE_FILE
from src.telegram import commands_actions as _cmd_actions
from src.telegram import commands_analytics as _cmd_analytics
from src.telegram import commands_basic as _cmd_basic
from src.telegram import commands_market as _cmd_market
from src.telegram import scheduler as _scheduler
from src.telegram.formatters import (
    calc_position_pnl,
    format_shares,
    market_sort_key,
    truncate_message,
)
from src.telegram.formatters import (
    extract_portfolios as _extract_portfolios,
)
from src.telegram.formatters import (
    unpack_portfolios as _unpack_portfolios,
)
from src.utils.file_io import safe_read_json, safe_write_json
from src.utils.price_fetcher import fetch_live_prices
from src.utils.trade_stats import calc_closed_trades_stats, calc_sharpe_ratio

_cfg = get_config()

# A2 FIX: Validate config loaded successfully
if _cfg is None:
    print("FATAL: Could not load config.yaml")
    sys.exit(1)

# Entry thresholds from config
MIN_RISK_REWARD = _cfg.min_risk_reward  # Load R:R threshold from config
MIN_VOLUME_MULT = _cfg._raw.get("smart", {}).get("volume_multiplier", 1.3)  # A3 volume filter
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
TG_NOTIFICATION_INTERVAL = _tg_cfg.get("notification_check_interval_seconds", 30)
TG_NOTIFICATION_FIRST_CHECK = _tg_cfg.get("notification_first_check_seconds", 10)
TG_ANALYSIS_DAYS = _tg_cfg.get("analysis_days", 45)
TG_MIN_BARS_ANALYSIS = _tg_cfg.get("min_bars_analysis", 100)
TG_MAX_POSITIONS_PER_PORTFOLIO = _tg_cfg.get("max_positions_per_portfolio", 5)
TG_MAX_POSITIONS_SUMMARY = _tg_cfg.get("max_positions_summary", 3)
TG_STATE_CACHE_TTL = _tg_cfg.get("state_cache_ttl_seconds", 5)
TG_RATE_LIMIT_CLEANUP = _tg_cfg.get("rate_limit_cleanup_seconds", 3600)
TG_BUTTON_CALLBACK_TIMEOUT = _tg_cfg.get("button_callback_timeout_seconds", 30)

# Push config values to extracted command modules (avoids circular imports)
_cmd_basic._set_config(
    max_trades=TG_MAX_TRADES_DISPLAY,
    max_positions=TG_MAX_POSITIONS_PER_PORTFOLIO,
)
_cmd_analytics._set_config(
    min_rr=MIN_RISK_REWARD,
    min_vol=MIN_VOLUME_MULT,
    min_er=MIN_EFFICIENCY_RATIO,
    analysis_days=TG_ANALYSIS_DAYS,
    min_bars=TG_MIN_BARS_ANALYSIS,
)
_cmd_market._set_config(
    min_rr=MIN_RISK_REWARD,
    min_vol=MIN_VOLUME_MULT,
    min_er=MIN_EFFICIENCY_RATIO,
    max_signals_nav=TG_MAX_SIGNALS_NAV,
    max_sectors=TG_MAX_SECTORS_DISPLAY,
)

# L4: Trading quotes for status display (moved from inline to module constant)
_TRADING_QUOTES = [
    "The market doesn't owe you anything.",
    "In trading, the impossible happens about twice a year.",
    "Risk comes from not knowing what you're doing.",
    "The trend is your friend until the end.",
    "Cut your losses short, let your winners run.",
]

# Pre-compiled regex patterns for performance
# Used to strip HTML tags when sending plain text fallback messages
_RE_HTML_TAGS = re.compile(r"<[^>]+>")

# Configure logging with file handler
LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "telegram_daemon.log"

# Sent message log — every outgoing Telegram message logged here for debugging
SENT_LOG_FILE = Path(__file__).parent / "data" / "telegram_sent.log"
_sent_logger = logging.getLogger("telegram_sent")
_sent_logger.setLevel(logging.INFO)
_sent_logger.propagate = False
# Guard: only add handler once (module may be imported twice — as __main__
# AND as 'telegram_daemon' from scheduler.py, duplicating handlers)
if not _sent_logger.handlers:
    _sent_handler = RotatingFileHandler(
        SENT_LOG_FILE, maxBytes=512_000, backupCount=2, encoding="utf-8"
    )
    _sent_handler.setFormatter(logging.Formatter("%(message)s"))
    _sent_logger.addHandler(_sent_handler)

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
    logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
)
logger.addHandler(file_handler)

# Console handler (for debugging when run directly)
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
logger.addHandler(console_handler)

# Optional regime detector
try:
    from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector

    REGIME_AVAILABLE = True
except ImportError:
    REGIME_AVAILABLE = False
    logger.warning("Regime detector not available")

# Signal scorer for /analyze command (C5)
try:
    from src.market_data.live_fetcher import LiveMarketFetcher  # noqa: F401
    from src.signals.unified_scorer import UnifiedSignalScorer  # noqa: F401

    SCORER_AVAILABLE = True
except ImportError:
    SCORER_AVAILABLE = False
    logger.warning("Signal scorer not available")

# Persistent alert state file (survives restarts)
ALERT_STATE_FILE = Path(__file__).parent / "data" / "telegram_alerts.json"


def _load_alert_state() -> dict[str, Any]:
    """Load persisted alert state from file with locking (M1)."""
    if ALERT_STATE_FILE.exists():
        data = safe_read_json(ALERT_STATE_FILE)
        if data is not None:
            return dict(data)
        logger.warning("Could not load alert state (file lock or parse error)")
    return {}


def _save_alert_state(state: dict[str, Any]) -> None:
    """Save alert state to file using atomic write (D1).

    LOW FIX: Also cleans up entries older than 30 days to prevent memory leak.
    """
    try:
        ALERT_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

        # LOW FIX: Cleanup old entries (older than 30 days)
        today = datetime.now(tz=UTC).date()
        cleaned_state = {}
        for key, date_str in state.items():
            try:
                if isinstance(date_str, str):
                    entry_date = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=UTC).date()
                    if (today - entry_date).days <= 30:
                        cleaned_state[key] = date_str
            except (ValueError, TypeError):
                # Keep entries we can't parse (shouldn't happen)
                cleaned_state[key] = date_str

        # D1 FIX: Use atomic write to prevent corruption
        atomic_write_json(ALERT_STATE_FILE, cleaned_state)
    except Exception as e:
        logger.warning(f"Could not save alert state: {e}")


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
            return {"status": "disconnected", "host": host, "port": port}
    except Exception as e:
        return {"status": "error", "reason": str(e)[:30]}


async def async_read_json(file_path: Path) -> dict[str, Any] | None:
    """Read JSON file asynchronously with file locking to prevent race conditions."""

    def _read() -> dict[str, Any] | None:
        if not file_path.exists():
            return None

        # Use same lock file as paper_trader_v4.py
        lock_file = file_path.with_suffix(".json.lock")

        try:
            if FILE_LOCK_AVAILABLE:
                lock = filelock.FileLock(lock_file, timeout=5)  # pyright: ignore[reportPossiblyUnboundVariable]
                with lock, file_path.open(encoding="utf-8") as f:
                    result: dict[str, Any] = json.load(f)
                    return result
            else:
                # Fallback without locking
                with file_path.open(encoding="utf-8") as f:
                    result_fallback: dict[str, Any] = json.load(f)
                    return result_fallback
        except Exception as lock_err:
            # A1 FIX: Don't read without lock - could get corrupted data
            if FILE_LOCK_AVAILABLE and isinstance(lock_err, filelock.Timeout):  # pyright: ignore[reportPossiblyUnboundVariable]
                logger.warning(f"Could not acquire lock for {file_path}, returning None")
                return None
            # For non-timeout errors, log and return None
            logger.error(f"Lock error for {file_path}: {lock_err}")
            return None

    try:
        return await asyncio.to_thread(_read)
    except (OSError, json.JSONDecodeError) as e:
        logger.error(f"Error reading {file_path}: {e}")
        return None


def atomic_write_json(file_path: Path, data: dict[str, Any]) -> bool:
    """Write JSON file atomically. Delegates to safe_write_json from file_io."""
    return safe_write_json(str(file_path), data)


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
        self.chat_id: str = os.environ.get("TELEGRAM_CHAT_ID", "")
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
        self.state_file = STATE_FILE
        self.signals_file = Path(__file__).parent / "data" / "v4_signals.json"

        # V4-DB: optional DB handle — set by caller when DB is wired
        self.trading_db: "TradingDB | None" = None  # noqa: UP037

    # =========================================================================
    # B1: State Cache Methods
    # =========================================================================

    async def _get_cached_state(self) -> dict[str, Any] | None:
        """Get state from cache if fresh, else read from V4-DB or JSON fallback.

        V4-DB Phase 3a-1: prefers ``self.trading_db`` (set in ``main()``)
        over the legacy paper_trading_v4.json read. Tests with a MagicMock
        bot fall through to the JSON path automatically — see
        ``_db_helpers.get_trading_db`` for the runtime isinstance check.
        """
        async with self._state_cache_lock:
            now = datetime.now(tz=UTC)
            if (
                self._state_cache is not None
                and self._state_cache_time is not None
                and (now - self._state_cache_time).total_seconds() < self.STATE_CACHE_TTL
            ):
                return self._state_cache

            from src.telegram._db_helpers import load_state_dict_db_or_json

            self._state_cache = await load_state_dict_db_or_json(self)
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

    def _get_regime_detector(self) -> Any:
        """Get or create MarketRegimeDetector singleton."""
        if self._regime_detector is None and REGIME_AVAILABLE:
            self._regime_detector = MarketRegimeDetector()  # pyright: ignore[reportPossiblyUnboundVariable]
        return self._regime_detector

    def _get_sector_detector(self) -> Any:
        """Get or create SectorRegimeDetector singleton."""
        if self._sector_detector is None and REGIME_AVAILABLE:
            self._sector_detector = SectorRegimeDetector()  # pyright: ignore[reportPossiblyUnboundVariable]
        return self._sector_detector

    async def _get_regime_from_signals(self) -> tuple[str, str]:
        """Read SPY and crypto regime from v4_signals.json.

        Returns:
            Tuple of (spy_regime, crypto_regime) - both default to "N/A" on error
        """
        spy_regime = "N/A"
        crypto_regime = "N/A"
        try:
            # M1 FIX: Use self.signals_file instead of duplicating path
            signals_file = self.signals_file
            if signals_file.exists():
                # Use async_read_json for consistency
                signals_data = await async_read_json(signals_file)
                if signals_data:
                    spy_regime = signals_data.get("regime", "N/A")
                    crypto_regime = signals_data.get("crypto_regime", spy_regime)
                    if crypto_regime == "UNKNOWN":
                        crypto_regime = "N/A"
                    logger.debug(f"Regime from signals: SPY={spy_regime}, Crypto={crypto_regime}")
                else:
                    logger.warning("v4_signals.json exists but could not be parsed")
            else:
                logger.warning(f"v4_signals.json not found at {signals_file}")
        except Exception as e:
            logger.error(f"Error reading regime from v4_signals.json: {e}")
        return spy_regime, crypto_regime

    # =========================================================================
    # IB Execution Helpers (unified executor, v3.103.0+)
    # =========================================================================

    async def _read_ib_live_v4_state(self) -> dict[str, Any] | None:
        """Read IB execution data from unified paper_trading_v4 state.

        Since v3.103.0, IB execution is unified into paper_trader_v4.
        Extracts positions/trades with ib_execution across all portfolios.
        Returns data in legacy bridge format for compatibility with
        _extract_ib_positions() and _build_ib_portfolio_data().
        """
        state = await self._get_cached_state()
        if state is None:
            return None

        portfolios = state.get("portfolios", state)
        ib_positions: dict[str, Any] = {}
        ib_trades: list[dict[str, Any]] = []
        total_commissions = 0.0

        for pname in ("conservative", "hybrid", "smart", "carver", "max"):
            pdata = portfolios.get(pname, {})
            # Config-based detection: include ALL positions from IB-backed portfolios
            # even if ib_execution was lost due to serialization bug (v3.103.1)
            # Read executor from raw YAML (Config doesn't have get_executor, TradingConfig does)
            if pname == "max":
                executor = _cfg._raw.get("max", {}).get("executor", "paper")
            else:
                entry_raw = _cfg._raw.get("entry", {})
                executor = entry_raw.get(pname, {}).get("executor", "paper")
            is_ib_portfolio = executor in ("ib", "both")

            # Scan position_details list for IB-tagged positions
            for pos in pdata.get("position_details", []):
                ib_exec = pos.get("ib_execution")
                # Include if has ib_execution OR is in IB-backed portfolio
                if not ib_exec and not is_ib_portfolio:
                    continue
                sym = pos.get("symbol", "")
                if not sym:
                    continue
                # Wrap in bridge format for _extract_ib_positions() compatibility
                order_ids = ib_exec.get("order_ids", {}) if ib_exec else {}
                ib_positions[sym] = {
                    "position": pos,
                    "orders": {
                        "state": ib_exec.get("status", "OPEN") if ib_exec else "OPEN",
                        "sl_order_id": order_ids.get("sl") if isinstance(order_ids, dict) else None,
                        "tp_order_id": order_ids.get("tp") if isinstance(order_ids, dict) else None,
                    },
                    "last_ib_stop_price": ib_exec.get("current_stop", 0) if ib_exec else 0,
                    "_portfolio": pname,  # track source portfolio for /close
                }

            # Scan trades_history for IB-tagged trades
            for trade in pdata.get("trades_history", []):
                if trade.get("ib_execution") or is_ib_portfolio:
                    ib_trades.append(trade)
                    total_commissions += trade.get("entry_commission", 0) + trade.get(
                        "exit_commission", 0
                    )

        if not ib_positions and not ib_trades:
            return None

        return {
            "portfolio": "UNIFIED",
            "positions": ib_positions,
            "trades": ib_trades,
            "cash": 0,
            "equity": 0,
            "initial_capital": 10000,
            "total_commissions": total_commissions,
        }

    def _check_ib_v4_heartbeat(self) -> tuple[bool, dict[str, Any] | None]:
        """Check if IB executor is connected via paper_trader_v4 heartbeat.

        Returns:
            (is_connected, heartbeat_data) — delegates to shared
            ``src.utils.ib_status.check_ib_heartbeat()``.

            ``heartbeat_data`` is returned whenever IB is *configured* (not just
            connected), so consumers can display last-known positions/equity
            even when the heartbeat is stale.  The ``"stale"`` key indicates
            whether the data is fresh or not.
        """
        from src.utils.ib_status import check_ib_heartbeat

        ib = check_ib_heartbeat()
        if not ib.configured:
            return False, None
        # Map status to legacy "running" string for backward compat
        legacy_status = "running" if ib.connected else ib.status
        return ib.connected, {
            "status": legacy_status,
            "dry_run": ib.dry_run,
            "positions": ib.positions,
            "account": ib.account,
            "stale": ib.stale,
        }

    def _extract_ib_positions(self, state: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract positions from unified IB state (IBPositionBridge format -> flat list).

        Converts the dict-of-bridges format into a flat list of position dicts
        compatible with the telegram display functions.

        Includes CLOSING positions (close order submitted but not filled —
        position is still real, cash not returned). Matches dashboard behavior.
        Skips CLOSED/CANCELLED (already finalized).
        """
        positions = []
        for sym, bridge in state.get("positions", {}).items():
            orders = bridge.get("orders", {})
            order_state = orders.get("state", "UNKNOWN")
            if order_state in ("CLOSED", "CANCELLED"):
                continue
            pos = bridge.get("position", {})
            pos["symbol"] = sym
            # Add IB-specific order info
            pos["ib_state"] = order_state
            pos["sl_order_id"] = orders.get("sl_order_id")
            pos["tp_order_id"] = orders.get("tp_order_id")
            pos["last_ib_stop"] = bridge.get("last_ib_stop_price", 0)
            positions.append(pos)
        return positions

    def _build_ib_portfolio_data(self, ib_state: dict[str, Any]) -> dict[str, Any]:
        """Convert IB Live V4 state to paper-portfolio-compatible pdata dict.

        This adapter allows reusing _calc_portfolio_stats() for IB data.
        """
        positions = self._extract_ib_positions(ib_state)
        return {
            "position_details": positions,
            "trades_history": ib_state.get("trades", []),
            "cash": ib_state.get("cash", 0),
            "equity": ib_state.get("equity", 10000),
            "initial_capital": ib_state.get("initial_capital", 10000),
            "total_commissions": ib_state.get("total_commissions", 0),
            "open_positions": len(positions),
        }

    # =========================================================================
    # D3: External Operations with Timeouts
    # =========================================================================

    async def _fetch_prices_with_timeout(
        self, symbols: list[str], timeout: float = 15.0
    ) -> dict[str, float]:
        """Fetch live prices with explicit timeout (D3).

        Prevents hangs when external data sources are slow or unresponsive.
        International stock prices are converted from local currency to USD
        (e.g., MTN.JO ZAR→USD, 9984.T JPY→USD) before returning.

        Args:
            symbols: List of symbols to fetch
            timeout: Timeout in seconds (default 15)

        Returns dict of symbol -> price in USD, empty dict on timeout/error.
        """
        if not symbols:
            return {}

        try:
            raw_prices = await asyncio.wait_for(
                asyncio.to_thread(fetch_live_prices, symbols), timeout=timeout
            )
            # Convert international stock prices to USD
            from src.core.symbol_registry import get_price_in_usd

            return {sym: get_price_in_usd(price, sym) for sym, price in raw_prices.items()}
        except TimeoutError:
            logger.warning(f"Timeout fetching prices for {len(symbols)} symbols after {timeout}s")
            return {}
        except Exception as e:
            logger.error(f"Error fetching prices: {e}")
            return {}

    # =========================================================================
    # E1: Extracted P&L Calculation Methods
    # =========================================================================

    def _calc_position_pnl(self, pos: dict[str, Any], live_price: float) -> float:
        """Calculate P&L for a single position (E1). Delegates to formatters."""
        return calc_position_pnl(pos, live_price)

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
        initial_cap = pdata.get("initial_capital", 10000)
        cash = pdata.get("cash", initial_cap)
        committed_fees = pdata.get("total_commissions", 0)

        # Equity = cash + position_value(live) — same formula as dashboard
        # and portfolio.get_equity(). This is the single source of truth.
        position_value = 0.0
        unrealized_gross = 0.0
        open_entry_fees = 0.0
        for pos in positions:
            symbol = pos.get("symbol", "")
            live_price = live_prices.get(
                symbol, pos.get("current_price", pos.get("entry_price", 0))
            )
            live_price = float(live_price or 0.0)
            margin = float(pos.get("margin_cost", 0) or 0)
            entry = float(pos.get("entry_price", 0) or 0)
            shares = float(pos.get("shares", 0) or 0)
            mult = float(pos.get("multiplier", 1) or 1)
            direction = pos.get("direction", "long")
            # Position value (margin-aware) — mirrors _calc_position_value
            if margin > 0:
                d_sign = 1 if direction == "long" else -1
                pnl = shares * (live_price - entry) * mult * d_sign
                position_value += margin * shares + pnl
            elif direction == "long":
                position_value += shares * live_price * mult
            else:
                position_value += shares * (2 * entry - live_price) * mult
            # Unrealized P&L GROSS = price diff only
            unrealized_gross += self._calc_position_pnl(pos, live_price)
            open_entry_fees += pos.get("entry_commission", 0)

        equity = cash + position_value

        # Fees: committed (entry+exit of closed) + estimated exit for open
        estimated_exit_fees = open_entry_fees  # estimate: exit comm ≈ entry comm
        total_fees = committed_fees + estimated_exit_fees

        # Total P&L NET = equity - initial (always consistent)
        total_pnl = equity - initial_cap

        # Realized = total_pnl + fees - unrealized (derived, avoids double-counting)
        realized_gross = total_pnl + total_fees - unrealized_gross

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

        # Portfolio Heat = Total $ at risk if ALL stops hit / equity * 100
        # Use trailing_stop (current effective stop) when available
        total_risk = 0.0
        for pos in positions:
            entry = pos.get("entry_price", 0)
            stop = pos.get("trailing_stop") or pos.get("stop_loss", entry)
            shares = pos.get("shares", 0)
            multiplier = pos.get("multiplier", 1.0)
            risk_per_share = abs(entry - stop)
            total_risk += risk_per_share * shares * multiplier
        heat_pct = (total_risk / equity * 100) if equity > 0 else 0

        # Sharpe Ratio - FIX (2026-02-08): Delegated to shared calc_sharpe_ratio()
        # Uses pnl_pct (%), sample variance (ddof=1), 5% risk-free, annualized sqrt(250)
        sharpe = calc_sharpe_ratio(trades)

        # Overnight financing estimates (display-only, not deducted from equity)
        from src.core.commission import calculate_overnight_fee, count_overnights

        overnight_total = 0.0
        for pos in positions:
            entry_t = pos.get("entry_time", "")
            notional = (
                float(pos.get("shares", 0))
                * float(pos.get("entry_price", 0))
                * float(pos.get("multiplier", 1.0))
            )
            nights = count_overnights(entry_t)
            overnight_total += calculate_overnight_fee(pos.get("symbol", ""), notional, nights)
        for trade in trades:
            notional = (
                float(trade.get("shares", 0))
                * float(trade.get("entry_price", 0))
                * float(trade.get("multiplier", 1.0))
            )
            nights = count_overnights(trade.get("entry_time", ""), trade.get("exit_time", ""))
            overnight_total += calculate_overnight_fee(trade.get("symbol", ""), notional, nights)

        return {
            "equity": equity,
            "cash": cash,
            "realized": realized_gross,
            "unrealized": unrealized_gross,
            "fees": total_fees,
            "overnight": overnight_total,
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

    async def _heartbeat_job(
        self,
        context: ContextTypes.DEFAULT_TYPE,
    ) -> None:
        """Periodic heartbeat so watchdog can monitor telegram daemon."""
        self._update_heartbeat("running")

    async def _cleanup_rate_limit_cache(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Remove old entries from rate limit cache to prevent memory leak.

        Scheduled job handler - must be async with context parameter.
        """
        # FIX (2026-02-01): Use lock to prevent race condition with _is_rate_limited
        async with self._rate_limit_lock:
            now = datetime.now(tz=UTC)
            cutoff = now - timedelta(seconds=self.RATE_LIMIT_CLEANUP_SECONDS)
            # Create list of keys to remove (can't modify dict while iterating)
            old_users = [
                uid for uid, last_time in self._last_command_time.items() if last_time < cutoff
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
        return truncate_message(msg, self.MAX_MESSAGE_LENGTH)

    async def _is_rate_limited(self, user_id: int) -> bool:
        """Check if user is rate limited. Returns True if command should be blocked.

        HIGH-7 FIX (2026-01-20): Made async with lock for thread-safe access.
        """
        async with self._rate_limit_lock:
            now = datetime.now(tz=UTC)
            last_time = self._last_command_time.get(user_id)
            if last_time and (now - last_time).total_seconds() < self.RATE_LIMIT_SECONDS:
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
        """Format shares/coins in compact format. Delegates to formatters."""
        return format_shares(shares)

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
            logger.warning(f"Unauthorized access attempt from chat_id={chat_id}{user_info}")
            return False
        return True

    # =========================================================================
    # Message Sent Log — every outgoing message written to data/telegram_sent.log
    # =========================================================================

    @staticmethod
    def _log_sent_message(text: str, source: str = "reply") -> None:
        """Log every outgoing Telegram message for debugging.

        Args:
            text: The raw message text (HTML or plain)
            source: Origin tag — 'reply' (command response) or 'send' (scheduled/proactive)
        """
        now = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
        separator = "=" * 60
        # Strip HTML for readability in the log
        plain = _RE_HTML_TAGS.sub("", text)
        _sent_logger.info(f"{separator}\n[{now}] ({source})\n{plain}\n")

    # =========================================================================
    # C2: Safe Telegram Reply with Error Handling
    # =========================================================================

    async def _safe_reply(self, update: Update, text: str, parse_mode: str = "HTML") -> bool:
        """Send reply with proper Telegram API error handling (C2).

        Handles BadRequest (invalid message format), NetworkError, and other
        Telegram API errors gracefully. Falls back to plain text if HTML fails.

        Always re-sends the persistent reply keyboard so it survives bot restarts.

        Returns True if message sent successfully, False otherwise.
        """
        if not update.message:
            return False

        keyboard = _cmd_basic.MAIN_KEYBOARD

        try:
            await update.message.reply_text(text, parse_mode=parse_mode, reply_markup=keyboard)
            self._log_sent_message(text, source="reply")
            return True
        except BadRequest as e:
            # BadRequest often means malformed HTML - try without parse_mode
            logger.warning(f"BadRequest sending message (trying plain text): {e}")
            try:
                # Strip HTML tags for fallback (use module-level compiled regex)
                plain_text = _RE_HTML_TAGS.sub("", text)
                await update.message.reply_text(
                    plain_text[: self.MAX_MESSAGE_LENGTH], reply_markup=keyboard
                )
                self._log_sent_message(text, source="reply-plain")
                return True
            except Exception as inner_e:
                logger.error(f"Failed to send plain text fallback: {inner_e}")
                return False
        except Forbidden as e:
            # User blocked the bot or chat not found
            logger.warning(f"Forbidden sending message (user may have blocked bot): {e}")
            return False
        except (NetworkError, TimedOut) as e:
            # Network issues - log but don't crash
            logger.warning(f"Network error sending message: {e}")
            return False
        except Exception as e:
            logger.exception(f"Unexpected error sending message: {e}")
            return False

    def _register_handlers(self, app: Application) -> None:  # type: ignore[type-arg]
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
        app.add_handler(CommandHandler("regime", self.cmd_regime))  # includes sector momentum
        app.add_handler(CommandHandler("calendar", self.cmd_calendar))
        app.add_handler(CommandHandler("analyze", self.cmd_analyze))
        # 2026-02-03: Unified /analytics + /alpha into /metrics
        app.add_handler(CommandHandler("metrics", self.cmd_metrics))
        # 2026-02-04: Daily performance breakdown
        app.add_handler(CommandHandler("daily", self.cmd_daily))
        # 2026-02-08: Transaction Cost Analysis (slippage)
        app.add_handler(CommandHandler("slippage", self.cmd_slippage))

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
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_unknown))

    def _schedule_jobs(self, app: Application) -> None:  # type: ignore[type-arg]
        """Schedule background jobs for alerts and notifications (E2 refactor).

        Args:
            app: Telegram Application instance
        """
        job_queue = app.job_queue
        if not job_queue:
            logger.warning("Job queue not available - scheduled jobs disabled")
            return

        # Notification checker (every 30 sec)
        job_queue.run_repeating(
            self.check_notifications,
            interval=TG_NOTIFICATION_INTERVAL,
            first=TG_NOTIFICATION_FIRST_CHECK,
            name="notifications",
        )
        logger.info(f"Notification checker scheduled (every {TG_NOTIFICATION_INTERVAL}s)")

        # Startup status (after 3 seconds)
        job_queue.run_once(self.send_startup_status, when=3, name="startup_status")
        logger.info("Startup status scheduled")

        # Daily summary at configured hour (Munich time)
        daily_time = time(hour=TG_DAILY_SUMMARY_HOUR, minute=0, tzinfo=MUNICH_TZ)
        job_queue.run_daily(self.send_daily_summary, time=daily_time, name="daily_summary")
        logger.info(f"Daily summary scheduled for {TG_DAILY_SUMMARY_HOUR}:00 Munich time")

        # Heartbeat (every 60 seconds so watchdog can monitor)
        job_queue.run_repeating(
            self._heartbeat_job,
            interval=60,
            first=10,
            name="heartbeat",
        )
        logger.info("Heartbeat scheduled (every 60s)")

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
        logger.error(f"Unhandled exception in handler: {context.error}", exc_info=context.error)

        # Try to notify user if possible
        try:
            if update and hasattr(update, "effective_chat") and update.effective_chat:  # pyright: ignore[reportAttributeAccessIssue]
                await context.bot.send_message(
                    chat_id=update.effective_chat.id,  # pyright: ignore[reportAttributeAccessIssue]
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
        app = Application.builder().token(self.token).build()  # type: ignore[arg-type]

        # E2 FIX: Extracted into separate methods for clarity
        self._register_handlers(app)
        self._schedule_jobs(app)

        # CRITICAL-TG-3: Register global error handler
        app.add_error_handler(self._global_error_handler)

        print("Telegram bot polling...")
        try:
            # bootstrap_retries=5: retry initial bot.get_me() on network timeout.
            # Default is 0 (no retries), which causes instant crash if Telegram API
            # is slow or the previous instance's long-poll is still active server-side.
            app.run_polling(drop_pending_updates=True, bootstrap_retries=5)
        except Exception as e:
            logger.exception(f"FATAL: run_polling() crashed: {e}")
            raise
        finally:
            logger.info("Telegram bot polling stopped - process exiting")

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show quick-start menu. Delegates to commands_basic."""
        await _cmd_basic.cmd_start(update, context, self)

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show help. Delegates to commands_basic."""
        await _cmd_basic.cmd_help(update, context, self)

    async def handle_unknown(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle non-command messages. Delegates to commands_basic."""
        await _cmd_basic.handle_unknown(update, context, self)

    async def cmd_analyze(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Analyze a symbol. Delegates to commands_analytics."""
        await _cmd_analytics.cmd_analyze(update, context, self)

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show V4 portfolio status. Delegates to commands_basic."""
        await _cmd_basic.cmd_status(update, context, self)

    async def _format_status_summary(self, state: dict[str, Any]) -> str:
        """Format a quick status summary for the main status command."""
        con, hybrid, smart, carver, max_portfolio = _unpack_portfolios(state)

        # Fetch live prices for all positions (run in thread to avoid blocking)
        all_symbols = []
        for portfolio in [con, hybrid, smart, carver, max_portfolio]:
            for pos in portfolio.get("position_details", []):
                if pos["symbol"] not in all_symbols:
                    all_symbols.append(pos["symbol"])
        live_prices = await self._fetch_prices_with_timeout(all_symbols)

        # C1 FIX: Use _calc_portfolio_stats() for consistent P&L across all views
        stats = {
            "CON": self._calc_portfolio_stats(con, live_prices),
            "HYB": self._calc_portfolio_stats(hybrid, live_prices),
            "SMT": self._calc_portfolio_stats(smart, live_prices),
            "CVR": self._calc_portfolio_stats(carver, live_prices),
            "MAX": self._calc_portfolio_stats(max_portfolio, live_prices),
        }

        # Helper for consistent money formatting
        def fmt_money(val: float) -> str:
            return f"${val:>+5,.0f}"

        # Format comparison (5 portfolios)
        msg = "<b>V4 PORTFOLIO (5)</b>\n\n"
        msg += "<pre>"
        msg += f"{'':6}{'CON':>7}{'HYB':>7}{'SMT':>7}{'CVR':>7}{'MAX':>7}\n"
        msg += f"{'=' * 41}\n"
        msg += f"{'Eq':<6}{fmt_money(stats['CON']['equity']):>7}{fmt_money(stats['HYB']['equity']):>7}{fmt_money(stats['SMT']['equity']):>7}{fmt_money(stats['CVR']['equity']):>7}{fmt_money(stats['MAX']['equity']):>7}\n"
        msg += f"{'PnL':<6}{fmt_money(stats['CON']['total']):>7}{fmt_money(stats['HYB']['total']):>7}{fmt_money(stats['SMT']['total']):>7}{fmt_money(stats['CVR']['total']):>7}{fmt_money(stats['MAX']['total']):>7}\n"
        msg += f"{'Pos':<6}{stats['CON']['positions']:>7}{stats['HYB']['positions']:>7}{stats['SMT']['positions']:>7}{stats['CVR']['positions']:>7}{stats['MAX']['positions']:>7}\n"
        msg += f"{'WR':<6}{stats['CON']['win_rate']:>6.0f}%{stats['HYB']['win_rate']:>6.0f}%{stats['SMT']['win_rate']:>6.0f}%{stats['CVR']['win_rate']:>6.0f}%{stats['MAX']['win_rate']:>6.0f}%\n"
        msg += "</pre>"

        # Winner
        pnls = [(name, stats[name]["total"]) for name in ["CON", "HYB", "SMT", "CVR", "MAX"]]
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

    async def _format_full_status(self, state: dict[str, Any]) -> str:
        """Format full status with all stats and open positions table."""
        con, hybrid, smart, carver, max_portfolio = _unpack_portfolios(state)

        # Collect all symbols from all portfolios
        all_positions: dict[str, dict[str, Any]] = {}  # symbol -> {portfolio: position}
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
        live_prices = await self._fetch_prices_with_timeout(all_symbols) if all_symbols else {}

        # E1 FIX: Use extracted class method instead of nested function
        stats = {
            "CON": self._calc_portfolio_stats(con, live_prices),
            "HYB": self._calc_portfolio_stats(hybrid, live_prices),
            "SMT": self._calc_portfolio_stats(smart, live_prices),
            "CVR": self._calc_portfolio_stats(carver, live_prices),
            "MAX": self._calc_portfolio_stats(max_portfolio, live_prices),
        }

        # Build message - 5 columns (7 chars each for 5 portfolios, better spacing)
        msg = "<b>📊 PORTFOLIO STATUS</b>\n\n<pre>"
        msg += f"{'':8}{'CON':>7} {'HYB':>7} {'SMT':>7} {'CVR':>7} {'MAX':>7}\n"
        msg += "═" * 44 + "\n"

        # Helper for formatting (5 portfolios) with proper spacing
        def fmt_eq5(val: float) -> str:
            return f"{val:>7,.0f}"

        def fmt_pnl5(val: float) -> str:
            return f"{val:>+7,.0f}"

        # Main stats - $ in row labels
        msg += f"{'Equity':<8}{fmt_eq5(stats['CON']['equity'])} {fmt_eq5(stats['HYB']['equity'])} {fmt_eq5(stats['SMT']['equity'])} {fmt_eq5(stats['CVR']['equity'])} {fmt_eq5(stats['MAX']['equity'])}\n"
        msg += f"{'Cash':<8}{fmt_eq5(stats['CON']['cash'])} {fmt_eq5(stats['HYB']['cash'])} {fmt_eq5(stats['SMT']['cash'])} {fmt_eq5(stats['CVR']['cash'])} {fmt_eq5(stats['MAX']['cash'])}\n"
        msg += "─" * 44 + "\n"
        msg += f"{'Real $':<8}{fmt_pnl5(stats['CON']['realized'])} {fmt_pnl5(stats['HYB']['realized'])} {fmt_pnl5(stats['SMT']['realized'])} {fmt_pnl5(stats['CVR']['realized'])} {fmt_pnl5(stats['MAX']['realized'])}\n"
        msg += f"{'Unrl $':<8}{fmt_pnl5(stats['CON']['unrealized'])} {fmt_pnl5(stats['HYB']['unrealized'])} {fmt_pnl5(stats['SMT']['unrealized'])} {fmt_pnl5(stats['CVR']['unrealized'])} {fmt_pnl5(stats['MAX']['unrealized'])}\n"

        # All broker fees (shown as negative)
        def fmt_fees(val: float) -> str:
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

            # market_sort_key imported from src.telegram.formatters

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
                            pos, float(price or 0.0)
                        )  # E1: Use extracted method
                        row += f"{pnl:>+7.0f} "
                    else:
                        row += f"{'·':>7} "  # Use dot for empty positions
                msg += row.rstrip() + "\n"

        msg += "</pre>\n"

        # Leader and regime with percentage
        totals = [(name, stats[name]["total"]) for name in ["CON", "HYB", "SMT", "CVR", "MAX"]]
        totals.sort(key=lambda x: x[1], reverse=True)
        winner = totals[0]
        # C2 FIX: Read initial_capital from stats instead of hardcoding
        winner_name = winner[0]
        winner_initial = (
            state.get("portfolios", state)
            .get(
                {
                    "CON": "conservative",
                    "HYB": "hybrid",
                    "SMT": "smart",
                    "CVR": "carver",
                    "MAX": "max",
                }[winner_name],
                {},
            )
            .get("initial_capital", 10000)
        )
        if winner[1] > totals[1][1]:
            pct = (winner[1] / winner_initial) * 100 if winner_initial > 0 else 0
            leader_str = f"🏆 {winner[0]}: ${winner[1]:+,.0f} ({pct:+.1f}%)"
        else:
            leader_str = "🏆 TIED"

        # Regime with semantic emojis
        # FIX (2026-02-04): Use centralized helper to read regime from v4_signals.json
        spy_regime, crypto_regime = await self._get_regime_from_signals()
        spy_emoji = "🐂" if spy_regime == "BULL" else "🐻" if spy_regime == "BEAR" else "➡️"
        crypto_emoji = "🐂" if crypto_regime == "BULL" else "🐻" if crypto_regime == "BEAR" else "➡️"
        msg += f"{leader_str}\n{spy_emoji} SPY: {spy_regime} | {crypto_emoji} Crypto: {crypto_regime}\n"

        # System status indicators
        stop_file = Path(__file__).parent / "STOP_TRADING"
        is_global_paused = stop_file.exists()

        # Per-portfolio pause state
        from src.utils.pause_manager import get_paused_portfolios

        paused_portfolios = get_paused_portfolios()

        # Check IB Live V4 trader status (2026-02-06: migrated to V4 heartbeat)
        ib_running, ib_hb = self._check_ib_v4_heartbeat()

        # FIX (2026-02-04): Simplified status line - removed V4 sync section (V4 is now primary)
        status_line = ""
        if is_global_paused:
            status_line += "⏸️ ALL PAUSED"
        elif paused_portfolios:
            paused_short = [k[:3].upper() for k in paused_portfolios if k != "_ib"]
            status_line += f"⏸️ Paused: {' '.join(paused_short)}"
        else:
            status_line += "▶️ Running"

        if ib_hb is not None:
            ib_portfolio = ib_hb.get("portfolio", "?")
            ib_eq = ib_hb.get("equity", 0)
            ib_dry = " DRY" if ib_hb.get("dry_run") else ""
            if ib_running:
                status_line += f" | 🟢 IB {ib_portfolio}{ib_dry} ${ib_eq:,.0f}"
            elif ib_hb.get("stale"):
                status_line += f" | 🟡 IB (stale){ib_dry} ${ib_eq:,.0f}"
            else:
                status_line += f" | 🔴 IB disc{ib_dry} ${ib_eq:,.0f}"
        else:
            status_line += " | ⚫ IB off"

        msg += f"\n{status_line}"

        # Quote of the day
        msg += f"\n\n💡 {random.choice(_TRADING_QUOTES)}"  # noqa: S311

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
            def _get_ranking() -> list[tuple[str, float]]:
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
        # TradeAnalytics module removed — use /metrics and /slippage commands
        return (
            "Trade analytics moved to dedicated commands:\n"
            "- /metrics — Full metrics table (WR, PF, Sortino, Kelly, VaR)\n"
            "- /slippage — Execution quality (TCA)\n"
            "- /daily — Daily P&L breakdown"
        )

    async def _format_portfolio_detail(self, portfolio_name: str) -> str:
        """Format detailed view of a single portfolio."""
        state = await async_read_json(STATE_FILE)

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
                # C3 FIX: Use extracted method that handles multiplier + direction
                pnl = self._calc_position_pnl(pos, float(current or 0.0))
                msg += f"  {symbol} ${pnl:>+6.0f}\n"
            msg += "</pre>"

        return msg

    async def _format_all_portfolios(self) -> str:
        """Format the full comparison view (original status format)."""
        state = await async_read_json(STATE_FILE)

        if state is None:
            return "V4 no ha iniciado aun"

        con, hybrid, smart, carver, max_portfolio = _unpack_portfolios(state)

        # Fetch live prices for all positions
        all_symbols = []
        for portfolio in [con, hybrid, smart, carver, max_portfolio]:
            for pos in portfolio.get("position_details", []):
                if pos["symbol"] not in all_symbols:
                    all_symbols.append(pos["symbol"])
        live_prices = await self._fetch_prices_with_timeout(all_symbols)

        # C1 FIX: Use _calc_portfolio_stats() for consistent P&L across all views
        stats = {
            "CON": self._calc_portfolio_stats(con, live_prices),
            "HYB": self._calc_portfolio_stats(hybrid, live_prices),
            "SMT": self._calc_portfolio_stats(smart, live_prices),
            "CVR": self._calc_portfolio_stats(carver, live_prices),
            "MAX": self._calc_portfolio_stats(max_portfolio, live_prices),
        }

        # Helper for consistent money formatting (5 portfolios - narrower)
        def fmt_money(val: float) -> str:
            return f"${val:>+5,.0f}"

        # Format comparison (5 portfolios)
        msg = "<b>V4 PORTFOLIO (5)</b>\n\n"
        msg += "<pre>"
        msg += f"{'':6}{'CON':>7}{'HYB':>7}{'SMT':>7}{'CVR':>7}{'MAX':>7}\n"
        msg += f"{'=' * 41}\n"
        msg += f"{'Eq':<6}{fmt_money(stats['CON']['equity']):>7}{fmt_money(stats['HYB']['equity']):>7}{fmt_money(stats['SMT']['equity']):>7}{fmt_money(stats['CVR']['equity']):>7}{fmt_money(stats['MAX']['equity']):>7}\n"
        msg += f"{'Cash':<6}{fmt_money(stats['CON']['cash']):>7}{fmt_money(stats['HYB']['cash']):>7}{fmt_money(stats['SMT']['cash']):>7}{fmt_money(stats['CVR']['cash']):>7}{fmt_money(stats['MAX']['cash']):>7}\n"
        msg += f"{'Real':<6}{fmt_money(stats['CON']['realized']):>7}{fmt_money(stats['HYB']['realized']):>7}{fmt_money(stats['SMT']['realized']):>7}{fmt_money(stats['CVR']['realized']):>7}{fmt_money(stats['MAX']['realized']):>7}\n"
        msg += f"{'Unrl':<6}{fmt_money(stats['CON']['unrealized']):>7}{fmt_money(stats['HYB']['unrealized']):>7}{fmt_money(stats['SMT']['unrealized']):>7}{fmt_money(stats['CVR']['unrealized']):>7}{fmt_money(stats['MAX']['unrealized']):>7}\n"
        msg += f"{'Tot':<6}{fmt_money(stats['CON']['total']):>7}{fmt_money(stats['HYB']['total']):>7}{fmt_money(stats['SMT']['total']):>7}{fmt_money(stats['CVR']['total']):>7}{fmt_money(stats['MAX']['total']):>7}\n"
        msg += f"{'Pos':<6}{stats['CON']['positions']:>7}{stats['HYB']['positions']:>7}{stats['SMT']['positions']:>7}{stats['CVR']['positions']:>7}{stats['MAX']['positions']:>7}\n"
        msg += f"{'Trd':<6}{stats['CON']['trades']:>7}{stats['HYB']['trades']:>7}{stats['SMT']['trades']:>7}{stats['CVR']['trades']:>7}{stats['MAX']['trades']:>7}\n"
        msg += f"{'WR':<6}{stats['CON']['win_rate']:>6.0f}%{stats['HYB']['win_rate']:>6.0f}%{stats['SMT']['win_rate']:>6.0f}%{stats['CVR']['win_rate']:>6.0f}%{stats['MAX']['win_rate']:>6.0f}%\n"
        msg += "</pre>"

        # Winner
        pnls = [(name, stats[name]["total"]) for name in ["CON", "HYB", "SMT", "CVR", "MAX"]]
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
        state = await async_read_json(STATE_FILE)

        if state is None:
            return "V4 no ha iniciado aun"

        con, hybrid, smart, carver, max_portfolio = _unpack_portfolios(state)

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

        def format_positions(positions: list[dict[str, Any]], portfolio_name: str) -> str:
            if not positions:
                return f"<b>{portfolio_name}</b>: -\n"

            total_pnl = 0.0
            msg = ""
            for pos in positions[:TG_MAX_POSITIONS_SUMMARY]:
                symbol = pos["symbol"]
                current = live_prices.get(symbol)
                if current is None:
                    current = pos.get("current_price") or pos["entry_price"]
                pnl = self._calc_position_pnl(pos, current)
                total_pnl += pnl
                msg += f"  {symbol[:8]:<8} ${pnl:>+6.0f}\n"

            return (
                f"<b>{portfolio_name} ({len(positions)})</b> ${total_pnl:>+,.0f}\n<pre>{msg}</pre>"
            )

        msg = "<b>POSICIONES</b>\n\n"
        msg += format_positions(con_positions, "CON")
        msg += format_positions(hybrid_positions, "HYB")
        msg += format_positions(smart_positions, "SMT")
        msg += format_positions(carver_positions, "CVR")
        msg += format_positions(max_positions, "MAX")

        return msg

    async def _format_trades_summary(self) -> str:
        """Format trades summary for callback."""
        state = await async_read_json(STATE_FILE)

        if state is None:
            return "V4 no ha iniciado aun"

        con, hybrid, smart, carver, max_portfolio = _unpack_portfolios(state)

        con_trades = con.get("trades_history", [])
        hybrid_trades = hybrid.get("trades_history", [])
        smart_trades = smart.get("trades_history", [])
        carver_trades = carver.get("trades_history", [])
        max_trade_history = max_portfolio.get("trades_history", [])

        if (
            not con_trades
            and not hybrid_trades
            and not smart_trades
            and not carver_trades
            and not max_trade_history
        ):
            return "No hay trades en historial"

        def format_summary(
            portfolio_data: dict[str, Any], name: str, trades: list[dict[str, Any]]
        ) -> str:
            total = portfolio_data.get("total_trades", 0)
            wins = portfolio_data.get("wins", 0)
            losses = portfolio_data.get("losses", 0)
            wr = portfolio_data.get("win_rate", 0)
            realized_pnl = sum(t.get("pnl", 0) for t in trades)
            return f"<b>{name}</b>: {total}T | {wins}W/{losses}L | {wr:.0f}% | ${realized_pnl:>+,.0f}\n"

        def format_trades(trades: list[dict[str, Any]], max_trades: int = 3) -> str:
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
        msg += format_summary(max_portfolio, "MAX", max_trade_history)
        msg += format_trades(max_trade_history)

        return msg

    async def button_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle inline keyboard button clicks (C6)."""
        if not self._is_authorized(update):
            return
        if not await self._check_rate_limit(update):
            return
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
        except TimeoutError:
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
        portfolio_map = {
            "portfolio_conservative": "conservative",
            "portfolio_hybrid": "hybrid",
            "portfolio_smart": "smart",
            "portfolio_carver": "carver",
            "portfolio_max": "max",
        }
        if data in portfolio_map:
            return await self._format_portfolio_detail(portfolio_map[data])

        nav_handlers = {
            "portfolio_all": self._format_all_portfolios,
            "positions": self._format_positions_summary,
            "trades": self._format_trades_summary,
            "nav_signals": self._format_signals_nav,
            "nav_regime": self._format_regime_nav,
            "nav_sectors": self._format_sectors_nav,
            "nav_analytics": self._format_analytics_nav,
        }
        handler = nav_handlers.get(data)
        if handler:
            return await handler()
        return "Accion desconocida"

    async def cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show V4 positions. Delegates to commands_basic."""
        await _cmd_basic.cmd_positions(update, context, self)

    async def cmd_trades(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show V4 trade history. Delegates to commands_basic."""
        await _cmd_basic.cmd_trades(update, context, self)

    async def cmd_signals(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show real-time signals. Delegates to commands_market."""
        await _cmd_market.cmd_signals(update, context, self)

    async def cmd_regime(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show market regime. Delegates to commands_market."""
        await _cmd_market.cmd_regime(update, context, self)

    async def cmd_calendar(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show market calendar. Delegates to commands_market."""
        await _cmd_market.cmd_calendar(update, context, self)

    async def cmd_metrics(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show unified trading metrics. Delegates to commands_analytics."""
        await _cmd_analytics.cmd_metrics(update, context, self)

    async def cmd_daily(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show daily P&L breakdown. Delegates to commands_analytics."""
        await _cmd_analytics.cmd_daily(update, context, self)

    async def cmd_slippage(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Show execution quality (TCA). Delegates to commands_analytics."""
        await _cmd_analytics.cmd_slippage(update, context, self)

    async def cmd_close(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Close positions. Delegates to commands_actions."""
        await _cmd_actions.cmd_close(update, context, self)

    async def cmd_pause(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Pause trading. Delegates to commands_actions."""
        await _cmd_actions.cmd_pause(update, context, self)

    async def cmd_resume(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Resume trading. Delegates to commands_actions."""
        await _cmd_actions.cmd_resume(update, context, self)

    async def send_startup_status(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Send startup status. Delegates to scheduler."""
        await _scheduler.send_startup_status(context, self)

    def _update_heartbeat(self, status: str = "running") -> None:
        """Update heartbeat entry so watchdog knows daemon is alive."""
        try:
            from src.utils.heartbeats import write_heartbeat

            write_heartbeat(
                "telegram",
                {
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                    "status": status,
                    "daemon": "telegram_daemon",
                    "pid": os.getpid(),
                },
            )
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
                    chat_id=self.chat_id,
                    text=text,
                    parse_mode=parse_mode,
                )
                self._log_sent_message(text, source="send")
                return True
            except BadRequest as e:
                # BadRequest often means malformed HTML - try without parse_mode
                logger.warning(f"BadRequest (attempt {attempt + 1}), trying plain text: {e}")
                try:
                    # Strip HTML tags for fallback (use module-level compiled regex)
                    plain_text = _RE_HTML_TAGS.sub("", text)
                    await context.bot.send_message(
                        chat_id=self.chat_id,
                        text=plain_text[: self.MAX_MESSAGE_LENGTH],
                    )
                    self._log_sent_message(text, source="send-plain")
                    return True
                except Exception:
                    return False
            except Forbidden as e:
                # User blocked bot - don't retry
                logger.warning(f"Forbidden sending message: {e}")
                return False
            except RetryAfter as e:
                # F030: Telegram flood control — honor the server-requested
                # cooldown rather than dropping the message. Without this,
                # burst traffic (daily summary + multiple ENTRY events firing
                # together) hit the generic Exception handler and each message
                # was lost.
                wait_time = float(getattr(e, "retry_after", 5))
                logger.warning(
                    "Telegram RetryAfter (attempt %d/%d): sleeping %.1fs",
                    attempt + 1,
                    max_retries,
                    wait_time,
                )
                if attempt < max_retries - 1:
                    await asyncio.sleep(wait_time)
                else:
                    logger.error("RetryAfter exhausted after %d attempts", max_retries)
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

    async def check_notifications(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Check pending notifications. Delegates to scheduler."""
        await _scheduler.check_notifications(context, self)

    async def send_daily_summary(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Send daily summary. Delegates to scheduler."""
        await _scheduler.send_daily_summary(context, self)


def _print_status() -> None:
    """Show Telegram daemon status and exit (no polling started)."""
    from src.utils.heartbeats import read_heartbeat

    base_dir = Path(__file__).parent / "data"

    print("=" * 50)
    print("TELEGRAM DAEMON V4 — STATUS")
    print("=" * 50)

    # Token configured?
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    print(f"  Token configured:  {'Yes' if token else 'NO (missing TELEGRAM_BOT_TOKEN)'}")
    print(f"  Chat ID configured: {'Yes' if chat_id else 'NO (missing TELEGRAM_CHAT_ID)'}")

    # Heartbeat
    hb = read_heartbeat("telegram")
    if hb is not None:
        try:
            ts = hb.get("timestamp", "")
            pid = hb.get("pid", "?")
            status = hb.get("status", "?")
            # Calculate age
            if ts:
                hb_time = datetime.fromisoformat(ts)
                age = datetime.now(tz=UTC) - hb_time
                age_min = age.total_seconds() / 60
                age_str = f"{age_min:.1f} min ago"
                fresh = age_min < 3
            else:
                age_str = "unknown"
                fresh = False
            print(f"  Heartbeat:         {age_str} ({'OK' if fresh else 'STALE'})")
            print(f"  Status:            {status}")
            print(f"  PID:               {pid}")
            # Check if process is actually running (same method as daemon_watchdog)
            _pid = int(pid)
            _alive = False
            try:
                import psutil  # type: ignore[import-untyped]

                _alive = psutil.pid_exists(_pid)
            except ImportError:
                import platform
                import subprocess

                if platform.system() == "Windows":
                    try:
                        result = subprocess.run(  # noqa: S603
                            ["tasklist", "/FI", f"PID eq {_pid}", "/NH"],  # noqa: S607
                            capture_output=True,
                            text=True,
                            timeout=5,
                            check=False,
                        )
                        _alive = str(_pid) in result.stdout
                    except Exception:
                        _alive = True  # Assume alive if we can't check
                else:
                    try:
                        os.kill(_pid, 0)
                        _alive = True
                    except OSError:
                        pass
            print(f"  Process:           {'Running' if _alive else 'NOT running'}")
        except (json.JSONDecodeError, KeyError) as e:
            print(f"  Heartbeat:         Error reading ({e})")
    else:
        print("  Heartbeat:         No heartbeat file (never started?)")

    # Log file size
    log_file = Path(__file__).parent / "logs" / "telegram_daemon.log"
    if log_file.exists():
        size_mb = log_file.stat().st_size / (1024 * 1024)
        print(f"  Log size:          {size_mb:.1f} MB")

    # Sent message log
    sent_log = base_dir / "telegram_sent.log"
    if sent_log.exists():
        size_kb = sent_log.stat().st_size / 1024
        print(f"  Sent log:          {size_kb:.1f} KB")

    print("=" * 50)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Telegram Bot V4 — Portfolio commands daemon")
    parser.add_argument("--status", action="store_true", help="Show daemon status and exit")
    args = parser.parse_args()

    if args.status:
        _print_status()
        return

    print("=" * 50)
    print("TELEGRAM BOT V4")
    print("=" * 50)
    logger.info("=" * 50)
    logger.info("TELEGRAM BOT V4 STARTING")
    logger.info("=" * 50)

    # C3 FIX: Signal handlers for graceful shutdown
    shutdown_requested = False

    def signal_handler(signum: int, _frame: Any) -> None:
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
        signal.signal(signal.SIGHUP, signal_handler)  # pyright: ignore[reportAttributeAccessIssue]
    # Windows SIGBREAK for daemon_watchdog.py terminate()
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal_handler)

    try:
        bot = TradingTelegramBot()
        # V4-DB Phase 3a-1: wire trading_db so all DB-aware command paths
        # (cmd_trades, cmd_metrics, cmd_status via _get_cached_state, etc.)
        # read from data/trading.db instead of paper_trading_v4.json.
        db_path = Path(__file__).parent / "data" / "trading.db"
        if db_path.exists():
            from src.persistence.trading_db import TradingDB

            bot.trading_db = TradingDB(path=db_path)
            logger.info(f"Telegram bot wired to V4-DB at {db_path}")
        else:
            logger.info(f"V4-DB not found at {db_path}; using JSON fallback")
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
