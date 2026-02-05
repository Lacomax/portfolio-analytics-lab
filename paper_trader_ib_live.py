#!/usr/bin/env python3
"""
IBKR Independent Live Trader V2 - CARVER Clone
================================================
Clone of V3 CARVER portfolio with real IB execution.
Generates signals using Yahoo Finance (free), executes via IB Gateway.

Architecture:
    ┌─────────────────────────────────────────────────────────────┐
    │                  IBKR LIVE TRADER V2 (CARVER)                │
    ├─────────────────────────────────────────────────────────────┤
    │                                                              │
    │  Yahoo Finance ──▶ UnifiedScorer ──▶ CARVER Entry ──▶ IB   │
    │  (HybridFetcher)   (signals)         Filters       Order   │
    │                                                              │
    │  IB Portfolio ◀── Position Sync ◀── CARVER Exit ◀── Trail  │
    │  (real $$$)        (reconcile)       Engine        Stop    │
    │                                                              │
    └─────────────────────────────────────────────────────────────┘

Features:
- CARVER portfolio only (simplicity, no multi-portfolio conflicts)
- Yahoo Finance for signals (free, no IB subscriptions needed)
- IB Gateway for order execution (bracket orders: market + SL + TP)
- ATR trailing stops (modified via IB modify_order)
- Signal-aware trailing V2 (hold on reversal check)
- Protective close rules (loss + volatility, flat positions)
- Virtual equity tracking ($10K for comparison with V3)

Changes from V1:
- Data source: IB historical → Yahoo Finance (HybridFetcher)
- Portfolio: HYBRID → CARVER only
- Entry logic: Simplified → Full CARVER filters from V3
- Exit logic: Basic trailing → Full CARVER (protective close, signal-aware)

Usage:
    python paper_trader_ib_live.py              # Run live daemon
    python paper_trader_ib_live.py --status     # Show positions and stats
    python paper_trader_ib_live.py --dry-run    # Log actions without orders
    python paper_trader_ib_live.py --scan-only  # Only scan signals, no trades
"""

import argparse
import asyncio
import json
import logging
import math
import os
import shutil
import time
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import pandas as pd

# Try to import filelock for atomic state writes
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False
    import logging as _log

    _log.critical(
        "filelock not installed - state writes will NOT be atomic! Run: pip install filelock"
    )

# FIX (2026-01-23): Import file I/O utilities for proper locking
from src.utils.file_io import append_jsonl, atomic_write_json, safe_read_json

# Load .env
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                key, val = line.split("=", 1)
                val = val.strip().strip('"').strip("'")
                if key not in os.environ:
                    os.environ[key] = val

from ibkr.connector import IB_ASYNC_AVAILABLE, IBKRConnector
from ibkr.orders import OrderManager, OrderRequest, OrderType, TimeInForce
from src.calendar.trading_calendar import TradingCalendar
from src.config import get_config
from src.market_data.hybrid_fetcher import HybridFetcher
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
from src.signals.unified_scorer import UnifiedSignalScorer

# Load configuration from config.yaml
_cfg = get_config()
_ibkr_cfg = _cfg._raw.get("ibkr_live", {})

# IBKR Live settings from config (ibkr_live section)
# V2 FIX: Use random client ID (100-999) to avoid conflicts with zombie connections
# When daemon crashes, IB Gateway keeps old connection alive for ~2 minutes
# Random ID prevents "client ID already in use" errors on restart
import random as _random

_configured_client_id = _ibkr_cfg.get("client_id", None)
IBKR_CLIENT_ID = (
    _configured_client_id if _configured_client_id else _random.randint(100, 999)
)
IBKR_SCAN_INTERVAL = _ibkr_cfg.get("scan_interval", 300)  # 5 min between scans
IBKR_TRAILING_INTERVAL = _ibkr_cfg.get(
    "trailing_update_interval", 60
)  # 1 min for trailing
IBKR_MAX_POSITIONS = _ibkr_cfg.get("max_positions", 5)
IBKR_DAILY_LOSS_LIMIT = _ibkr_cfg.get("daily_loss_limit_pct", -3.0)
IBKR_COMPARE_WITH_V3 = _ibkr_cfg.get("compare_with_v3", True)
IBKR_INITIAL_EQUITY = _ibkr_cfg.get(
    "initial_equity", 10000
)  # Virtual equity for sizing (matches V3)

# Connection settings (from data_source.ibkr)
_ds_cfg = _cfg._raw.get("data_source", {}).get("ibkr", {})
IBKR_DEFAULT_HOST = _ds_cfg.get("host", "127.0.0.1")
IBKR_DEFAULT_PORT = _ds_cfg.get("port", 4002)

# Order settings (from ibkr_live or defaults)
IBKR_CONNECT_TIMEOUT = _ibkr_cfg.get("connect_timeout", 15)
IBKR_ORDER_FILL_TIMEOUT = _ibkr_cfg.get("order_fill_timeout", 30)
IBKR_ERROR_SLEEP = _ibkr_cfg.get("error_sleep_seconds", 30)
IBKR_FILE_LOCK_TIMEOUT = _ibkr_cfg.get("file_lock_timeout", 10)
IBKR_ORDER_MAX_RETRIES = _ibkr_cfg.get("order_max_retries", 3)
IBKR_ORDER_BACKOFF_BASE = _ibkr_cfg.get("order_backoff_base", 2)

# Position sizing (from entry config)
_entry_cfg = _cfg._raw.get("entry", {})
MIN_RISK_REWARD = _entry_cfg.get("min_risk_reward", 1.2)
MIN_EFFICIENCY_RATIO = _entry_cfg.get("min_efficiency_ratio", 0.15)

# Trailing stops (from exit config)
_exit_cfg = _cfg._raw.get("exit", {})
_trailing_cfg = _exit_cfg.get("trailing_stop", {})
TRAILING_ATR_STOCK = _trailing_cfg.get("stock", 1.5)
TRAILING_ATR_CRYPTO = _trailing_cfg.get("crypto", 2.0)
TRAILING_ATR_LEVERAGED = _trailing_cfg.get("leveraged", 2.5)
BREAKEVEN_PCT = _exit_cfg.get("breakeven_pct", 0.75) / 100  # Convert to decimal

# SMART partial exit (A1)
_smart_cfg = _cfg._raw.get("smart", {})
PARTIAL_EXIT_PCT = _smart_cfg.get("partial_exit_pct", 0.015)  # 1.5%

# Crypto-specific filter overrides (C5-C6 FIX: load from config instead of hardcoding)
_crypto_filters = _cfg._raw.get("crypto", {}).get("filters", {})
CRYPTO_MIN_SCORE = _crypto_filters.get("min_score", 55)
CRYPTO_MIN_RR = _crypto_filters.get("min_rr_ratio", 1.1)
CRYPTO_MIN_ER = _crypto_filters.get("min_efficiency_ratio", 0.30)

# CARVER portfolio configuration (V2: CARVER-only strategy)
_carver_cfg = _cfg._raw.get("carver", {})
CARVER_ATR_RISK_PCT = _carver_cfg.get("atr_risk_pct", 1.0)
CARVER_ATR_MULTIPLIER = _carver_cfg.get("atr_multiplier", 1.5)
CARVER_MAX_POSITION_PCT = _carver_cfg.get("max_position_pct", 0.20)
CARVER_KELLY_MIN_TRADES = _carver_cfg.get("kelly_min_trades", 20)
CARVER_KELLY_DEFAULT = _carver_cfg.get("kelly_default_fraction", 0.02)
CARVER_KELLY_MAX = _carver_cfg.get("kelly_max_fraction", 0.10)

# CARVER score threshold
_carver_entry = _cfg._raw.get("entry", {}).get("carver", {})
CARVER_MIN_SCORE = _carver_entry.get("min_score", 45)

# Sector limits (CARVER uses same as CONSERVATIVE)
_sector_cfg = _cfg._raw.get("sector_limits", {})
MAX_PER_SECTOR = _sector_cfg.get("max_per_sector", 2)
MAX_LEVERAGED_ETFS = _sector_cfg.get("max_leveraged", 1)
MAX_QUANTUM = _sector_cfg.get("max_quantum", 0)

# Minimum bars for signal generation (from indicators config)
_indicators_cfg = _cfg._raw.get("indicators", {})
MIN_BARS_REQUIRED = _indicators_cfg.get("min_trend_bars", 50)
MIN_TREND_BARS = MIN_BARS_REQUIRED

# Signal-aware trailing V2 settings
_sa_v2_cfg = _cfg._raw.get("signal_aware_trailing_v2", {})
SIGNAL_AWARE_V2_ENABLED = _sa_v2_cfg.get("enabled", True)
SIGNAL_AWARE_V2_MAX_HOLDS = _sa_v2_cfg.get("max_holds_per_position", 3)
SIGNAL_AWARE_V2_COOLDOWN = _sa_v2_cfg.get("cooldown_minutes", 30)
SIGNAL_AWARE_V2_MIN_OPPOSING = _sa_v2_cfg.get("min_opposing_score", 25)

# Overnight holding / protective close settings
_oh_cfg = _cfg._raw.get("overnight_holding", {})
PROTECTIVE_CLOSE_ENABLED = _oh_cfg.get("protective_close", {}).get("enabled", True)

# Leveraged ETFs and inverse ETFs (for regime filters)
LEVERAGED_ETFS = set(_cfg.leveraged_etfs)
INVERSE_ETFS = {"SOXS", "LABD", "TZA", "SQQQ", "JDST", "DUST"}
BULL_ETFS = {"SOXL", "LABU", "TQQQ", "BOIL"}

# IB-supported cryptos (only these can be executed via IB Gateway)
# PAXOS: BTC, ETH, LTC, BCH, ATOM, DOT, UNI
# ZEROHASH: SOL, AVAX, LINK, DOGE, ADA, XRP, SUI
IB_SUPPORTED_CRYPTOS = {
    # PAXOS exchange
    "BTC-USD",
    "ETH-USD",
    "LTC-USD",
    "BCH-USD",
    "ATOM-USD",
    "DOT-USD",
    "UNI-USD",
    # ZEROHASH exchange
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "DOGE-USD",
    "ADA-USD",
    "XRP-USD",
    "SUI-USD",
}

# Quantum symbols (excluded from CARVER)
QUANTUM_SYMBOLS = set(_cfg._raw.get("excluded_symbols", {}).get("quantum", []))

# Sector mapping for concentration limits
SECTOR_MAP = {
    "IONQ": "quantum",
    "RGTI": "quantum",
    "QBTS": "quantum",
    "ARQQ": "quantum",
    "QUBT": "quantum",
    "JDST": "gold_miners",
    "DUST": "gold_miners",
    "LABD": "biotech",
    "LABU": "biotech",
    "SOXS": "semiconductors",
    "SOXL": "semiconductors",
}

# European symbols (high win rate, prioritized)
EUROPEAN_SYMBOLS = {
    "HSBA.L",
    "BA.L",
    "RIO.L",
    "BARC.L",
    "RR.L",
    "LLOY.L",  # UK
    "RWE.DE",  # Germany
    "SAN.MC",
    "TEF.MC",
    "BBVA.MC",
    "IBE.MC",  # Spain
    "BNP.PA",  # France
    "ENEL.MI",
    "UCG.MI",  # Italy
}

# Ensure logs directory exists before setting up FileHandler
Path("logs").mkdir(exist_ok=True)

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    handlers=[
        logging.StreamHandler(),
        RotatingFileHandler(
            "logs/paper_trader_ib_live.log", maxBytes=10 * 1024 * 1024, backupCount=5
        ),
    ],
)
logger = logging.getLogger(__name__)

# File paths (new files, not sharing with mirror)
IB_LIVE_STATE_FILE = Path(__file__).parent / "data" / "paper_trading_ib_live.json"
IB_LIVE_DECISIONS_FILE = Path(__file__).parent / "data" / "ib_live_decisions.jsonl"
HEARTBEAT_FILE = Path(__file__).parent / "data" / "heartbeat_ib_live.json"
STOP_TRADING_FILE = Path(__file__).parent / "STOP_TRADING"

# Watchlist for signal scanning
WATCHLIST_FILE = Path(__file__).parent / "data" / "validated_watchlist.json"

# V3 files for comparison (optional - only read if compare_with_v3=true)
V3_SIGNALS_FILE = Path(__file__).parent / "data" / "v3_signals.json"
V3_STATE_FILE = Path(__file__).parent / "data" / "paper_trading_v3.json"


class PositionState(Enum):
    """State machine for position lifecycle."""

    PENDING = "PENDING"  # Order submitted, waiting for fill
    OPEN = "OPEN"  # Position open, SL/TP active
    PARTIAL = "PARTIAL"  # Partial exit done (A1)
    CLOSED = "CLOSED"  # Position closed


@dataclass
class IBPosition:
    """
    Position tracked in IB with full order ID management.

    This is the core data structure for the independent trader.
    Unlike the mirror, we track all IB order IDs for bracket management.
    """

    # Basic position info
    symbol: str
    direction: str  # 'long' / 'short'
    entry_price: float
    shares: float
    atr: float

    # IB Order IDs (critical for bracket management)
    parent_order_id: int = 0  # Entry order
    sl_order_id: int | None = None  # Stop loss child order
    tp_order_id: int | None = None  # Take profit child order

    # Position state machine
    state: str = "PENDING"  # PENDING, OPEN, PARTIAL, CLOSED
    entry_time: str = ""

    # Stop/Target prices
    initial_stop: float = 0.0
    current_stop: float = 0.0
    target: float = 0.0

    # Trailing stop tracking
    highest_price: float = 0.0  # For long positions
    lowest_price: float = 0.0  # For short positions
    at_breakeven: bool = False

    # Partial exit tracking (A1)
    partial_exit_done: bool = False
    remaining_shares: float = 0.0
    partial_exit_price: float = 0.0
    partial_exit_time: str = ""

    # Signal metadata (for tracking/comparison)
    signal_quality: str = ""
    signal_score: float = 0.0
    price_source: str = ""  # 'IB_REALTIME', 'IB_DELAYED'

    # V3 comparison (record V3 prices at entry time)
    v3_entry_price: float | None = None
    v3_signal_score: float | None = None

    # Commission tracking
    entry_commission: float = 0.0
    exit_commission: float = 0.0


@dataclass
class CompletedTrade:
    """Record of a completed trade with full comparison data."""

    symbol: str
    direction: str

    # Entry
    entry_price: float
    entry_time: str
    shares: float

    # Exit
    exit_price: float
    exit_time: str
    exit_reason: str

    # P&L
    gross_pnl: float
    commission: float
    net_pnl: float
    pnl_pct: float

    # Signal metadata
    signal_quality: str = ""
    signal_score: float = 0.0

    # V3 comparison (optional)
    v3_entry_price: float | None = None
    v3_exit_price: float | None = None
    v3_pnl: float | None = None


# Schema versioning for state file migrations (P3-6)
# Increment when state file structure changes
CURRENT_SCHEMA_VERSION = 2


@dataclass
class IBLiveState:
    """Persistent state for the IB Live trader."""

    # P3-6: Schema version for migration compatibility
    schema_version: int = CURRENT_SCHEMA_VERSION

    account_id: str = ""
    equity: float = 0.0
    positions: dict[str, dict] = field(default_factory=dict)
    trades: list[dict] = field(default_factory=list)
    daily_pnl: float = 0.0
    last_scan_time: str = ""
    last_trailing_update: str = ""
    total_trades: int = 0
    winning_trades: int = 0
    last_trading_day: str = ""  # For daily P&L reset

    # Circuit breaker state
    consecutive_losses: int = 0
    cooling_until: str = ""  # ISO timestamp
    daily_loss_triggered: bool = False


class IBKRLiveTrader:
    """
    IBKR Live Trader V2 - Clone of V3 CARVER with real IB execution.

    Key features:
    - CARVER portfolio only (single portfolio, no conflicts)
    - Yahoo Finance for signals via HybridFetcher (free, no subscriptions)
    - IB Gateway for order execution (bracket orders: market + SL + TP)
    - Full CARVER entry logic: quality, score, regime, sector, calendar filters
    - Full CARVER exit logic: ATR trailing, signal-aware V2, protective close
    - Virtual equity tracking ($10K for fair comparison with V3)
    """

    def __init__(
        self,
        host: str = None,
        port: int = None,
        client_id: int = None,
        scan_interval: int = None,
        trailing_interval: int = None,
        dry_run: bool = False,
        scan_only: bool = False,
    ):
        """
        Initialize the IB Live trader V2.

        Args:
            host: IBKR Gateway host
            port: IBKR Gateway port
            client_id: IB client ID (default 12)
            scan_interval: Seconds between signal scans (default 300)
            trailing_interval: Seconds between trailing updates (default 60)
            dry_run: Log actions without executing orders
            scan_only: Only scan signals, no trades
        """
        self.host = host or IBKR_DEFAULT_HOST
        self.port = port or IBKR_DEFAULT_PORT
        self.client_id = client_id if client_id is not None else IBKR_CLIENT_ID
        self.scan_interval = (
            scan_interval if scan_interval is not None else IBKR_SCAN_INTERVAL
        )
        self.trailing_interval = (
            trailing_interval
            if trailing_interval is not None
            else IBKR_TRAILING_INTERVAL
        )
        self.dry_run = dry_run
        self.scan_only = scan_only

        # IB connection
        self.connector: IBKRConnector | None = None
        self.order_manager: OrderManager | None = None

        # Signal generation (V2: Yahoo Finance via HybridFetcher)
        self.scorer = UnifiedSignalScorer()
        self.fetcher = HybridFetcher(source="yahoo")  # V2: Yahoo only, no IB data

        # Regime detection (V2: Same as V3 CARVER)
        self.regime_detector = MarketRegimeDetector()
        self.sector_regime = SectorRegimeDetector()
        self.calendar = TradingCalendar()
        self.current_regime = "SIDEWAYS"  # Updated each scan cycle

        # State
        self.state = IBLiveState()
        self.positions: dict[str, IBPosition] = {}
        self.trades: list[CompletedTrade] = []

        # Watchlist
        self.watchlist: list[str] = []
        self._watchlist_mtime: float = 0

        # Caches for performance (size limits prevent memory leaks)
        self._contract_cache: dict[str, Any] = {}
        self._ib_contract_cache: dict[str, dict] = {}
        self._historical_cache: dict[str, tuple[datetime, pd.DataFrame]] = {}
        self._historical_cache_ttl: int = 300  # 5 min cache TTL
        # Cache size limits
        self._MAX_CONTRACT_CACHE_SIZE = 100
        self._MAX_HISTORICAL_CACHE_SIZE = 100

        # Timing
        self.last_scan_time: datetime | None = None
        self.last_trailing_time: datetime | None = None

        # Signal-aware trailing V2 state (tracks holds per position)
        self._signal_aware_holds: dict[str, int] = {}  # symbol -> hold count
        self._signal_aware_cooldowns: dict[str, datetime] = {}  # symbol -> cooldown end

        logger.info("=" * 60)
        logger.info("IBKR LIVE TRADER V2 (CARVER Clone)")
        logger.info("=" * 60)
        logger.info(f"  Host: {self.host}:{self.port}")
        logger.info(f"  Client ID: {self.client_id}")
        logger.info("  Data source: Yahoo Finance (via HybridFetcher)")
        logger.info("  Portfolio: CARVER")
        logger.info(f"  Scan interval: {self.scan_interval}s")
        logger.info(f"  Trailing interval: {self.trailing_interval}s")
        logger.info(f"  Dry run: {self.dry_run}")
        logger.info(f"  Scan only: {self.scan_only}")
        logger.info("=" * 60)

    # =========================================================================
    # CACHE MANAGEMENT
    # =========================================================================

    def _enforce_historical_cache_limit(self) -> None:
        """Remove oldest historical cache entries if exceeds limit."""
        if len(self._historical_cache) > self._MAX_HISTORICAL_CACHE_SIZE:
            sorted_items = sorted(
                self._historical_cache.items(),
                key=lambda x: x[1][0],  # Sort by timestamp
            )
            entries_to_remove = (
                len(self._historical_cache) - self._MAX_HISTORICAL_CACHE_SIZE
            )
            for cache_key, _ in sorted_items[:entries_to_remove]:
                del self._historical_cache[cache_key]

    def _enforce_contract_cache_limit(self) -> None:
        """Remove oldest contract cache entries if exceeds limit."""
        if len(self._contract_cache) > self._MAX_CONTRACT_CACHE_SIZE:
            # Contract cache doesn't have timestamps, just remove oldest N entries
            keys_to_remove = list(self._contract_cache.keys())[
                : -self._MAX_CONTRACT_CACHE_SIZE
            ]
            for key in keys_to_remove:
                del self._contract_cache[key]
        if len(self._ib_contract_cache) > self._MAX_CONTRACT_CACHE_SIZE:
            keys_to_remove = list(self._ib_contract_cache.keys())[
                : -self._MAX_CONTRACT_CACHE_SIZE
            ]
            for key in keys_to_remove:
                del self._ib_contract_cache[key]

    # =========================================================================
    # CONNECTION MANAGEMENT
    # =========================================================================

    def connect(self) -> bool:
        """Connect to IB Gateway."""
        if not IB_ASYNC_AVAILABLE:
            logger.error("ib-async not installed. Run: pip install ib-async")
            return False

        logger.info(f"Connecting to IB Gateway at {self.host}:{self.port}...")

        try:
            self.connector = IBKRConnector(
                host=self.host,
                port=self.port,
                client_id=self.client_id,
                timeout=IBKR_CONNECT_TIMEOUT,
            )

            if not self.connector.connect():
                logger.error("Could not connect to IB Gateway")
                return False

            # Initialize order manager
            self.order_manager = OrderManager(
                self.connector.ib, self.connector.account_id
            )

            self.state.account_id = self.connector.account_id

            # Get account equity
            account_info = self.connector.get_account_summary()
            if account_info:
                self.state.equity = account_info.net_liquidation

            logger.info("Connected to IB Gateway")
            logger.info(f"  Account: {self.connector.account_id}")
            logger.info(f"  Equity: ${self.state.equity:,.2f}")

            return True

        except Exception as e:
            logger.error(f"Connection failed: {e}")
            return False

    def disconnect(self):
        """Disconnect from IB Gateway safely."""
        if self.connector:
            try:
                self.connector.disconnect()
                logger.info("Disconnected from IB Gateway")
            except Exception as e:
                logger.warning(f"Error during disconnect (ignored): {e}")

    def is_connected(self) -> bool:
        """Check if connected to IB."""
        return self.connector and self.connector.is_connected()

    def is_connection_healthy(self) -> bool:
        """
        Check if connection is alive and responsive.

        STABILITY FIX: Use connector's heartbeat check instead of just is_connected().
        This detects zombie connections that appear connected but are actually stale.

        Returns:
            True if connection is healthy and responsive
        """
        if not self.connector:
            return False

        try:
            # Use the connector's health check which tests with a lightweight request
            return self.connector.is_connection_alive()
        except Exception as e:
            logger.warning(f"Connection health check failed: {e}")
            return False

    # =========================================================================
    # WATCHLIST LOADING
    # =========================================================================

    def _load_watchlist(self) -> list[str]:
        """
        Load validated watchlist for signal scanning.

        V2: Loads all validated symbols across regions:
        - validated (US stocks)
        - validated_4h (crypto)
        - validated_europe_4h (European stocks)
        - validated_asia_1h (Asian stocks)
        - validated_emerging_1h (Emerging markets)

        Uses file modification time to avoid re-reading unchanged files.
        """
        try:
            if not WATCHLIST_FILE.exists():
                logger.warning(f"Watchlist not found: {WATCHLIST_FILE}")
                return []

            # Check if file has changed since last load (cache invalidation)
            current_mtime = WATCHLIST_FILE.stat().st_mtime
            if self.watchlist and current_mtime == self._watchlist_mtime:
                return self.watchlist  # Return cached version

            with open(WATCHLIST_FILE) as f:
                data = json.load(f)

            # V2: Collect all validated symbols from different regions
            symbols = []

            # US stocks (daily timeframe)
            symbols.extend(data.get("validated", []))

            # Crypto (4h timeframe)
            symbols.extend(data.get("validated_4h", []))

            # European stocks (4h timeframe)
            symbols.extend(data.get("validated_europe_4h", []))

            # Asian stocks (1h timeframe)
            symbols.extend(data.get("validated_asia_1h", []))

            # Emerging markets (1h timeframe)
            symbols.extend(data.get("validated_emerging_1h", []))

            # Remove duplicates while preserving order
            seen = set()
            unique_symbols = []
            for s in symbols:
                if s not in seen:
                    seen.add(s)
                    unique_symbols.append(s)

            # Filter out unsupported cryptos (IB only supports ~15 cryptos)
            filtered_symbols = []
            unsupported_cryptos = []
            for s in unique_symbols:
                if s.endswith("-USD"):
                    # It's a crypto - check if IB supports it
                    if s in IB_SUPPORTED_CRYPTOS:
                        filtered_symbols.append(s)
                    else:
                        unsupported_cryptos.append(s)
                else:
                    # Not crypto - keep it
                    filtered_symbols.append(s)

            if unsupported_cryptos:
                logger.warning(
                    f"Filtered {len(unsupported_cryptos)} unsupported cryptos: "
                    f"{', '.join(unsupported_cryptos[:5])}{'...' if len(unsupported_cryptos) > 5 else ''}"
                )

            # Update cache
            self._watchlist_mtime = current_mtime
            self.watchlist = filtered_symbols

            # Count by type
            crypto_count = sum(1 for s in filtered_symbols if s.endswith("-USD"))
            stock_count = len(filtered_symbols) - crypto_count

            logger.info(f"Loaded {len(filtered_symbols)} validated symbols for CARVER")
            logger.info(
                f"  Stocks: {stock_count}, Crypto: {crypto_count} (IB-supported only)"
            )

            return unique_symbols

        except Exception as e:
            logger.error(f"Error loading watchlist: {e}")
            import traceback

            logger.error(traceback.format_exc())
            return []

    # =========================================================================
    # V3 COMPARISON (optional - only if compare_with_v3=true)
    # =========================================================================

    def _get_v3_signal(self, symbol: str) -> dict | None:
        """
        Get V3 signal for comparison purposes.

        Only used if IBKR_COMPARE_WITH_V3 is enabled.
        Returns None if file not found or symbol not in signals.
        """
        if not IBKR_COMPARE_WITH_V3:
            return None

        try:
            if not V3_SIGNALS_FILE.exists():
                return None

            with open(V3_SIGNALS_FILE) as f:
                data = json.load(f)

            for signal in data.get("signals", []):
                if signal.get("symbol") == symbol:
                    return {
                        "entry_price": signal.get("entry_price"),
                        "score": signal.get("score"),
                        "quality": signal.get("entry_quality"),
                        "stop_loss": signal.get("stop_loss"),
                        "target": signal.get("target"),
                    }

            return None

        except Exception as e:
            logger.debug(f"Error reading V3 signals: {e}")
            return None

    def _calculate_v3_comparison(self) -> dict:
        """
        Calculate comparison statistics between IB and V3.

        Returns dict with slippage, commission differences, etc.
        """
        if not self.trades:
            return {}

        # Collect metrics from trades with V3 comparison data
        slippages = []
        for trade in self.trades:
            # Guard against division by zero
            if trade.v3_entry_price and trade.v3_entry_price > 0:
                # Entry slippage: (IB price - V3 price) / V3 price
                entry_slip = (
                    (trade.entry_price - trade.v3_entry_price)
                    / trade.v3_entry_price
                    * 100
                )
                slippages.append(entry_slip)

        return {
            "total_trades": len(self.trades),
            "trades_with_v3_comparison": len(slippages),
            "avg_entry_slippage_pct": sum(slippages) / len(slippages)
            if slippages
            else 0,
            "total_pnl": sum(t.net_pnl for t in self.trades),
            "win_rate": (
                self.state.winning_trades / self.state.total_trades * 100
                if self.state.total_trades > 0
                else 0
            ),
        }

    # =========================================================================
    # SYMBOL PARSING (European/Asian support)
    # =========================================================================

    def _parse_symbol(self, symbol: str) -> dict:
        """
        Parse Yahoo-style symbol to IBKR contract parameters.

        Handles: US, LSE, XETRA, Euronext, Tokyo, Hong Kong, Singapore
        """
        if "." in symbol:
            suffix = symbol.split(".")[-1]
            base_symbol = symbol.split(".")[0]

            # LSE symbols needing period suffix
            lse_period_symbols = {"BP", "BA", "RR", "NG", "VOD", "BT"}
            if suffix == "L" and base_symbol in lse_period_symbols:
                base_symbol = base_symbol + "."

            # Exchange mapping (SMART for European)
            exchange_map = {
                "L": "SMART",
                "MC": "SMART",
                "PA": "SMART",
                "MI": "SMART",
                "DE": "SMART",
                "AS": "SMART",
                "SW": "SMART",
                "HK": "SEHK",
                "T": "TSEJ",
                "SI": "SGX",
                "NS": "NSE",
                "AX": "ASX",
                "KS": "KSE",
            }
            exchange = exchange_map.get(suffix, "SMART")

            # Currency mapping
            currency_map = {
                "L": "GBP",
                "MC": "EUR",
                "PA": "EUR",
                "MI": "EUR",
                "DE": "EUR",
                "AS": "EUR",
                "SW": "CHF",
                "HK": "HKD",
                "T": "JPY",
                "SI": "SGD",
                "NS": "INR",
                "AX": "AUD",
                "KS": "KRW",
            }
            currency = currency_map.get(suffix, "USD")

            return {
                "symbol": base_symbol,
                "sec_type": "STK",
                "exchange": exchange,
                "currency": currency,
            }

        elif symbol.endswith("-USD"):
            # Crypto
            base = symbol.replace("-USD", "")
            # PAXOS vs ZEROHASH routing
            zerohash_cryptos = {"DOGE", "SOL", "ADA", "XRP", "AVAX", "LINK", "SUI"}
            exchange = "ZEROHASH" if base in zerohash_cryptos else "PAXOS"
            return {
                "symbol": base,
                "sec_type": "CRYPTO",
                "exchange": exchange,
                "currency": "USD",
            }

        else:
            # US stock
            return {
                "symbol": symbol,
                "sec_type": "STK",
                "exchange": "SMART",
                "currency": "USD",
            }

    def _is_crypto(self, symbol: str) -> bool:
        """Check if symbol is a cryptocurrency."""
        # HIGH-6 FIX (2026-01-20): Use centralized utility
        from src.utils.symbol_utils import is_crypto

        return is_crypto(symbol)

    def _is_leveraged_etf(self, symbol: str) -> bool:
        """Check if symbol is a leveraged ETF."""
        # HIGH-5 FIX (2026-01-20): Load from config.yaml as single source of truth
        leveraged_etfs = set(_cfg.leveraged_etfs)
        return symbol in leveraged_etfs

    def _get_atr_multiplier(self, symbol: str) -> float:
        """Get ATR multiplier based on asset type."""
        if self._is_crypto(symbol):
            return TRAILING_ATR_CRYPTO
        elif self._is_leveraged_etf(symbol):
            return TRAILING_ATR_LEVERAGED
        else:
            return TRAILING_ATR_STOCK

    # =========================================================================
    # MARKET DATA (IB only)
    # =========================================================================

    def _get_current_price(self, symbol: str) -> tuple[float | None, str]:
        """
        Get current price from IB (real-time or delayed).

        Returns:
            Tuple of (price, source) where source is 'IB_REALTIME' or 'IB_DELAYED'
            Returns (None, 'ERROR') if no price available

        V2 FIX: Skip IB lookup for cryptos - use Yahoo fallback instead.
        IB crypto subscriptions are expensive and generate many errors.
        """
        # V2 FIX: Skip IB price lookup for cryptos (use Yahoo fallback)
        # This avoids many Error 354/10090 "market data not subscribed" messages
        if symbol.endswith("-USD"):
            return None, "SKIP_CRYPTO"

        if not self.connector or not self.connector.ib:
            return None, "ERROR"

        ib = self.connector.ib
        parsed = self._ib_contract_cache.get(symbol) or self._parse_symbol(symbol)
        contract = None
        ticker = None

        def is_valid(val):
            return val is not None and not math.isnan(val) and val > 0

        try:
            contract = self.connector.create_contract(
                parsed["symbol"],
                parsed["sec_type"],
                parsed["exchange"],
                parsed["currency"],
            )

            # Try real-time first
            ib.reqMarketDataType(1)
            ticker = ib.reqMktData(contract, "", False, False)
            try:
                ib.sleep(2)

                price = None
                if is_valid(ticker.last):
                    price = ticker.last
                elif is_valid(ticker.close):
                    price = ticker.close
                elif is_valid(ticker.bid) and is_valid(ticker.ask):
                    price = (ticker.bid + ticker.ask) / 2

                if price is not None:
                    return price, "IB_REALTIME"
            finally:
                # Always cancel market data to prevent leaks
                if contract:
                    ib.cancelMktData(contract)

            # Try delayed
            ib.reqMarketDataType(3)
            ticker = ib.reqMktData(contract, "", False, False)
            try:
                ib.sleep(3)

                price = None
                if is_valid(ticker.last):
                    price = ticker.last
                elif is_valid(ticker.close):
                    price = ticker.close
                elif is_valid(ticker.bid) and is_valid(ticker.ask):
                    price = (ticker.bid + ticker.ask) / 2

                if price is not None:
                    return price, "IB_DELAYED"
            finally:
                # Always cancel market data to prevent leaks
                if contract:
                    ib.cancelMktData(contract)

            return None, "ERROR"

        except Exception as e:
            logger.error(f"Error getting price for {symbol}: {e}")
            # Final cleanup attempt in case of exception
            if contract:
                try:
                    ib.cancelMktData(contract)
                except Exception as cancel_err:
                    # M3 FIX (2026-01-20): Log cancel order error instead of silent pass
                    logger.debug(
                        f"Could not cancel market data for {symbol}: {cancel_err}"
                    )
            return None, "ERROR"

    def _fetch_market_data(
        self, symbol: str, interval: str = "1d", period: str = "60d"
    ) -> pd.DataFrame | None:
        """
        Fetch market data from Yahoo Finance via HybridFetcher.

        V2: Replaces IB historical data with free Yahoo Finance data.
        This enables signal generation without IB market data subscriptions.

        Args:
            symbol: Yahoo-style symbol (e.g., 'AAPL', 'BTC-USD', 'SAN.MC')
            interval: Data interval ('1h', '4h', '1d')
            period: Lookback period ('30d', '60d', '90d')

        Returns:
            DataFrame with OHLCV data (columns: open, high, low, close, volume)
            Returns None on error
        """
        # Check cache first
        cache_key = f"{symbol}_{interval}_{period}"
        if cache_key in self._historical_cache:
            cached_time, cached_df = self._historical_cache[cache_key]
            age_seconds = (datetime.now() - cached_time).total_seconds()
            if age_seconds < self._historical_cache_ttl:
                logger.debug(
                    f"Using cached Yahoo data for {symbol} ({age_seconds:.0f}s old)"
                )
                return cached_df

        try:
            # Fetch via HybridFetcher (Yahoo Finance)
            df = self.fetcher.fetch(symbol, interval=interval, period=period)

            if df is None or df.empty:
                logger.debug(f"{symbol}: No Yahoo data available")
                return None

            # Ensure required columns exist (lowercase for UnifiedScorer)
            required_cols = ["open", "high", "low", "close", "volume"]
            if not all(col in df.columns for col in required_cols):
                # Try lowercase conversion
                df.columns = df.columns.str.lower()
                if not all(col in df.columns for col in required_cols):
                    logger.error(
                        f"Missing required columns for {symbol}: {df.columns.tolist()}"
                    )
                    return None

            logger.debug(f"Yahoo data for {symbol}: {len(df)} bars ({interval})")

            # Update cache with size limit enforcement
            self._historical_cache[cache_key] = (datetime.now(), df)
            self._enforce_historical_cache_limit()

            return df

        except Exception as e:
            logger.error(f"Error fetching Yahoo data for {symbol}: {e}")
            return None

    def _get_historical_data(
        self, symbol: str, duration: str = "60 D", bar_size: str = "1 day"
    ) -> pd.DataFrame | None:
        """
        Legacy method for compatibility - delegates to _fetch_market_data.

        Converts IB-style duration/bar_size to Yahoo-style interval/period.
        """
        # Convert IB duration to Yahoo period
        duration_lower = duration.lower()
        if "d" in duration_lower:
            days = int(duration_lower.replace("d", "").strip())
            period = f"{days}d"
        elif "m" in duration_lower:
            # Months - approximate
            months = int(duration_lower.replace("m", "").strip())
            period = f"{months}mo"
        elif "y" in duration_lower:
            years = int(duration_lower.replace("y", "").strip())
            period = f"{years}y"
        else:
            period = "60d"  # Default

        # Convert IB bar_size to Yahoo interval
        bar_lower = bar_size.lower()
        if "day" in bar_lower:
            interval = "1d"
        elif "hour" in bar_lower:
            interval = "4h" if "4" in bar_lower else "1h"
        elif "min" in bar_lower:
            if "5" in bar_lower:
                interval = "5m"
            elif "15" in bar_lower:
                interval = "15m"
            elif "30" in bar_lower:
                interval = "30m"
            else:
                interval = "5m"
        else:
            interval = "1d"  # Default

        return self._fetch_market_data(symbol, interval=interval, period=period)

    # =========================================================================
    # SIGNAL GENERATION
    # =========================================================================

    def _generate_signal(self, symbol: str) -> dict | None:
        """
        Generate trading signal using Yahoo Finance data (via HybridFetcher).

        V2: Uses full CARVER entry filters from V3 for consistent logic.

        Returns signal dict with: score, quality, direction, atr, entry_price
        Returns None if no valid signal or if CARVER filters reject it
        """
        try:
            # V2: Get Yahoo data (use 4H for crypto, daily for stocks)
            if self._is_crypto(symbol):
                df = self._fetch_market_data(symbol, interval="4h", period="30d")
            else:
                df = self._fetch_market_data(symbol, interval="1d", period="60d")

            if df is None or len(df) < MIN_BARS_REQUIRED:
                logger.debug(
                    f"Insufficient data for {symbol}: {len(df) if df is not None else 0} < {MIN_BARS_REQUIRED}"
                )
                return None

            # Generate signal using UnifiedScorer
            signal = self.scorer.generate_signal(df, symbol)

            if not signal:
                return None

            # V2: Apply CARVER entry filters (same as V3)
            can_enter, reason = self._check_carver_entry_filters(symbol, signal, df)
            if not can_enter:
                logger.debug(f"{symbol}: CARVER filter blocked - {reason}")
                return None

            # Get current price (prefer Yahoo close, fallback to IB)
            current_price, price_source = self._get_current_price(symbol)
            if current_price is None:
                # Fallback: use last close from historical data
                if df is not None and len(df) > 0 and "close" in df.columns:
                    current_price = float(df["close"].iloc[-1])
                    price_source = "YAHOO_CLOSE"
                    logger.info(f"{symbol}: Using Yahoo close {current_price:.2f}")
                else:
                    logger.warning(f"No price available for {symbol}")
                    return None

            # Calculate ATR-based stops
            atr = (
                signal.atr
                if hasattr(signal, "atr")
                else (df["high"] - df["low"]).rolling(14).mean().iloc[-1]
            )

            # Guard: NEUTRAL signals (score=0) should not trade
            score = signal.score
            if score == 0:
                return None
            direction = "long" if score > 0 else "short"

            # V2: Use CARVER ATR multiplier for stop distance (1.5x)
            if direction == "long":
                stop = current_price - (CARVER_ATR_MULTIPLIER * atr)
                target = current_price + (3.0 * atr)  # Target at 3x ATR
            else:
                stop = current_price + (CARVER_ATR_MULTIPLIER * atr)
                target = current_price - (3.0 * atr)

            # Round prices to minimum tick (0.01 for US stocks)
            stop = round(stop, 2)
            target = round(target, 2)

            # Check R:R ratio
            risk = abs(current_price - stop)
            reward = abs(target - current_price)
            rr = reward / risk if risk > 0 else 0

            if rr < MIN_RISK_REWARD:
                logger.debug(f"{symbol}: R:R {rr:.2f} < {MIN_RISK_REWARD}")
                return None

            return {
                "symbol": symbol,
                "score": signal.score,
                "quality": signal.entry_quality,
                "direction": direction,
                "entry_price": round(current_price, 2),
                "stop_loss": stop,
                "target": target,
                "atr": atr,
                "rr_ratio": rr,
                "price_source": price_source,
                "timestamp": datetime.now().isoformat(),
                "df": df,  # V2: Keep df for regime transition analysis
            }

        except Exception as e:
            logger.error(f"Error generating signal for {symbol}: {e}")
            return None

    def _check_carver_entry_filters(
        self, symbol: str, signal: Any, df: pd.DataFrame
    ) -> tuple[bool, str]:
        """
        CARVER entry filters from V3.

        Entry criteria:
        - Quality: EXCELLENT or GOOD
        - Score threshold: >= CARVER_MIN_SCORE
        - Regime filter for leveraged ETFs
        - Sector regime filter
        - Calendar filter (stocks only)
        - Sector concentration limits
        - Quantum stocks excluded
        - Leveraged ETF limit
        """
        # Quality: EXCELLENT or GOOD
        if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, "Not EXCELLENT/GOOD quality"

        # Score threshold
        if abs(signal.score) < CARVER_MIN_SCORE:
            return False, f"Score {abs(signal.score):.0f} < {CARVER_MIN_SCORE}"

        # Guard: NEUTRAL signals (score=0) should not trade
        score = signal.score
        if score == 0:
            return False, "NEUTRAL signal (score=0)"
        direction = "long" if score > 0 else "short"

        # ===== CARVER/CONSERVATIVE FILTERS =====

        # Regime filter for leveraged ETFs
        trend = self.current_regime
        if symbol in INVERSE_ETFS:
            if trend == "BULL" and direction == "long":
                return False, "Inverse ETF blocked in BULL"
        elif symbol in BULL_ETFS and trend != "BULL" and direction == "long":
            return False, f"Bull ETF blocked in {trend}"

        # Sector regime filter
        can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
            symbol, direction
        )
        if not can_trade:
            return False, f"Sector: {sector_reason}"

        # Calendar filter (stocks only)
        if not self._is_crypto(symbol):
            window = self.calendar.is_safe_to_trade(symbol)
            if not window.can_trade:
                return False, f"Calendar: {window.reason}"

        # Sector concentration limits
        sector = SECTOR_MAP.get(symbol)
        if sector:
            sector_counts = self._get_sector_counts()
            if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                return False, f"Max {sector} positions"

        # Quantum stocks excluded
        if symbol in QUANTUM_SYMBOLS:
            return False, "Quantum excluded from CARVER"

        # Leveraged ETF limit
        if symbol in LEVERAGED_ETFS:
            lev_count = sum(1 for s in self.positions if s in LEVERAGED_ETFS)
            if lev_count >= MAX_LEVERAGED_ETFS:
                return False, "Max leveraged ETF positions"

        # Position limit check
        if len(self.positions) >= IBKR_MAX_POSITIONS:
            return False, f"Max positions ({IBKR_MAX_POSITIONS})"

        return True, "OK"

    def _get_sector_counts(self) -> dict[str, int]:
        """Count current positions by sector."""
        counts: dict[str, int] = {}
        for symbol in self.positions:
            sector = SECTOR_MAP.get(symbol)
            if sector:
                counts[sector] = counts.get(sector, 0) + 1
        return counts

    def _update_regime(self):
        """Update market regime for entry filters."""
        try:
            trend_regime, _ = self.regime_detector.get_trend_regime()
            # Convert TrendRegime enum to string
            self.current_regime = (
                trend_regime.value.upper()
                if hasattr(trend_regime, "value")
                else str(trend_regime)
            )
            logger.debug(f"Market regime: {self.current_regime}")
        except Exception as e:
            logger.warning(f"Regime detection failed, using SIDEWAYS: {e}")
            self.current_regime = "SIDEWAYS"

    def _scan_signals(self) -> list[dict]:
        """
        Scan watchlist for trading signals.

        V2: Uses Yahoo Finance data via HybridFetcher.
        Returns list of valid CARVER signals sorted by score.
        """
        logger.info("=" * 60)
        logger.info("SCANNING FOR SIGNALS (Yahoo Finance via HybridFetcher)")
        logger.info(f"  Regime: {self.current_regime}")
        logger.info("=" * 60)

        signals = []
        symbols_with_signal = 0
        symbols_skipped = 0
        symbols_in_position = 0

        for symbol in self.watchlist:
            # Skip symbols we already have positions in
            if symbol in self.positions:
                symbols_in_position += 1
                continue

            signal = self._generate_signal(symbol)
            if signal:
                signals.append(signal)
                symbols_with_signal += 1
                logger.info(
                    f"  ✅ {symbol}: {signal['direction'].upper()} "
                    f"score={signal['score']:.1f} Q={signal['quality']} "
                    f"R:R={signal['rr_ratio']:.2f}"
                )
            else:
                # Distinguish between no data and filtered by CARVER rules
                symbols_skipped += 1

        # Sort by absolute score (best signals first)
        signals.sort(key=lambda x: abs(x["score"]), reverse=True)

        # Summary
        logger.info("=" * 60)
        logger.info("SCAN SUMMARY (CARVER):")
        logger.info(f"  Total watchlist: {len(self.watchlist)} symbols")
        logger.info(f"  Already in position: {symbols_in_position}")
        logger.info(f"  Valid CARVER signals: {symbols_with_signal}")
        logger.info(f"  Skipped/filtered: {symbols_skipped}")
        logger.info(f"  Open slots: {IBKR_MAX_POSITIONS - len(self.positions)}")
        logger.info("=" * 60)

        return signals

    # =========================================================================
    # POSITION SIZING
    # =========================================================================

    def _calculate_position_size(self, signal: dict) -> int:
        """
        Calculate position size using CARVER volatility targeting + Kelly.

        V2: Uses full CARVER sizing from V3:
        - ATR-based volatility targeting (Carver)
        - Half-Kelly criterion based on trade history
        - Transition state multipliers (reduce size in BULL_LATE, etc.)

        Formula: shares = (risk_amount * kelly_fraction * transition_mult) / (ATR * atr_multiplier)
        """
        # Use virtual equity (matches V3's $10,000)
        equity = IBKR_INITIAL_EQUITY

        entry_price = signal["entry_price"]
        atr = signal["atr"]
        symbol = signal["symbol"]
        df = signal.get("df")  # V2: Use df for transition analysis

        # Step 1: Calculate Kelly fraction from trade history
        kelly_fraction = self._calculate_kelly_fraction()

        # Step 2: Get transition state multiplier
        transition_mult = self._get_transition_multiplier(df)

        # Step 3: ATR-based position sizing
        risk_amount = equity * (CARVER_ATR_RISK_PCT / 100)  # 1% risk per trade
        stop_distance = atr * CARVER_ATR_MULTIPLIER  # 1.5x ATR stop

        if stop_distance <= 0:
            logger.warning(f"Invalid stop distance for {symbol}: {stop_distance}")
            return 0

        # Base shares from ATR risk
        base_shares = risk_amount / stop_distance

        # Apply Kelly fraction
        adjusted_shares = base_shares * (kelly_fraction / CARVER_KELLY_DEFAULT)

        # Apply transition multiplier
        final_shares = adjusted_shares * transition_mult

        # Cap at max position size (CARVER_MAX_POSITION_PCT = 20%)
        max_value = equity * CARVER_MAX_POSITION_PCT
        max_shares = max_value / entry_price if entry_price > 0 else 0

        result_shares = min(final_shares, max_shares)
        result_value = result_shares * entry_price

        logger.debug(
            f"CARVER sizing: base={base_shares:.2f}, kelly={kelly_fraction:.3f}, "
            f"trans_mult={transition_mult:.2f}, final={result_shares:.2f}"
        )
        logger.info(
            f"Position size for {symbol}: {int(result_shares)} shares "
            f"(${result_value:.0f}, {result_value/equity*100:.1f}% of ${equity:,.0f} virtual equity)"
        )

        return max(1, int(result_shares))

    def _calculate_kelly_fraction(self) -> float:
        """
        Calculate Half-Kelly fraction from trade history.

        Kelly formula: f* = (p*b - q) / b
        where p=win_rate, q=1-p, b=avg_win/avg_loss

        Returns Half-Kelly for safety.
        """
        if len(self.trades) < CARVER_KELLY_MIN_TRADES:
            return CARVER_KELLY_DEFAULT  # Default 2% if not enough data

        wins = [t for t in self.trades if t.net_pnl > 0]
        losses = [t for t in self.trades if t.net_pnl <= 0]

        if not wins or not losses:
            return CARVER_KELLY_DEFAULT

        win_rate = len(wins) / len(self.trades)
        avg_win = sum(t.net_pnl for t in wins) / len(wins)
        avg_loss = abs(sum(t.net_pnl for t in losses) / len(losses))

        if avg_loss <= 0:
            return CARVER_KELLY_DEFAULT

        # Kelly formula: f* = (p*b - q) / b
        b = avg_win / avg_loss

        # Guard against division by zero when avg_win == 0
        if b <= 0:
            return CARVER_KELLY_DEFAULT

        # Clamp b to prevent extreme Kelly values from small losses
        b = min(b, 20.0)

        q = 1 - win_rate
        kelly = (win_rate * b - q) / b

        # Use HALF-Kelly for safety
        half_kelly = kelly / 2

        # Clamp to min/max
        result = max(CARVER_KELLY_DEFAULT, min(CARVER_KELLY_MAX, half_kelly))

        logger.debug(
            f"Kelly calc: WR={win_rate:.2f}, b={b:.2f}, full={kelly:.3f}, half={half_kelly:.3f}, used={result:.3f}"
        )

        return result

    def _get_transition_multiplier(self, df: pd.DataFrame | None = None) -> float:
        """
        Get position size multiplier based on market transition state.

        V2: Simplified version - uses current_regime.
        States: BULL, BEAR, SIDEWAYS
        """
        # Get CARVER transition multipliers from config
        _carver_cfg = _cfg._raw.get("carver", {})

        if self.current_regime == "BULL":
            return _carver_cfg.get("bull_established_multiplier", 1.0)
        elif self.current_regime == "BEAR":
            return _carver_cfg.get("bear_established_multiplier", 1.0)
        else:  # SIDEWAYS
            return _carver_cfg.get("sideways_multiplier", 0.7)

    # =========================================================================
    # ORDER EXECUTION
    # =========================================================================

    def _wait_for_fill(
        self, order_id: int, timeout: int = None
    ) -> tuple[float | None, float]:
        """
        Wait for an order to be filled.

        Uses ib.sleep to process IB events during wait (avoids race condition).

        C4 FIX: Now handles all order states including Cancelled, Rejected, and Partial fills.

        Args:
            order_id: The order ID to monitor
            timeout: Max seconds to wait (default: IBKR_ORDER_FILL_TIMEOUT)

        Returns:
            Tuple of (fill_price, commission) if filled, (None, 0.0) if timeout/failed
        """
        if timeout is None:
            timeout = IBKR_ORDER_FILL_TIMEOUT

        # C4 FIX: Check immediately in case order filled before loop starts
        status = self.order_manager.get_order_status(order_id)
        if status:
            if status.status == "Filled":
                return status.avg_fill_price, status.commission or 0.0
            elif status.status in ("Cancelled", "Rejected", "Inactive", "ApiCancelled"):
                logger.warning(
                    f"Order {order_id} already in terminal state: {status.status}"
                )
                return None, 0.0

        for _ in range(timeout):
            self.connector.ib.sleep(1)  # Process IB events while waiting
            status = self.order_manager.get_order_status(order_id)

            if not status:
                continue

            # C4 FIX: Handle all terminal states
            if status.status == "Filled":
                # Check for partial fills
                if (
                    hasattr(status, "filled")
                    and hasattr(status, "remaining")
                    and status.remaining > 0
                ):
                    logger.warning(
                        f"Order {order_id} partially filled: {status.filled} filled, {status.remaining} remaining"
                    )
                    # For partial fills, still return the fill price but log warning
                return status.avg_fill_price, status.commission or 0.0

            elif status.status in ("Cancelled", "Rejected", "Inactive", "ApiCancelled"):
                logger.warning(f"Order {order_id} failed with status: {status.status}")
                return None, 0.0

        logger.warning(f"Order {order_id} timed out after {timeout}s")
        return None, 0.0

    def _enter_position(self, signal: dict) -> IBPosition | None:
        """
        Enter position using bracket order (entry + SL + TP).

        Returns IBPosition on success, None on failure.
        """
        symbol = signal["symbol"]
        direction = signal["direction"]

        logger.info(f"ENTRY: {symbol} {direction.upper()}")
        logger.info(f"  Score: {signal['score']:.1f}, Quality: {signal['quality']}")
        logger.info(
            f"  Price: ${signal['entry_price']:.2f}, SL: ${signal['stop_loss']:.2f}, "
            f"TP: ${signal['target']:.2f}"
        )

        if self.dry_run or self.scan_only:
            logger.info(f"  [DRY RUN] Would enter {symbol}")
            return None

        if not self.order_manager:
            logger.error("Order manager not initialized")
            return None

        try:
            # Calculate position size
            shares = self._calculate_position_size(signal)
            if shares < 1:
                logger.error(f"Position size too small for {symbol}")
                return None

            logger.info(f"  Shares: {shares}")

            # Parse symbol for IB contract
            parsed = self._parse_symbol(symbol)
            contract = self.connector.create_contract(
                parsed["symbol"],
                parsed["sec_type"],
                parsed["exchange"],
                parsed["currency"],
            )

            # Create market order with bracket (SL + TP)
            # Tick size rounding is applied in orders.py to avoid Error 110
            action = "BUY" if direction == "long" else "SELL"

            # FIX: Use GTC for crypto (DAY is invalid on crypto exchanges)
            is_crypto = symbol.endswith("-USD")
            order_tif = TimeInForce.GTC if is_crypto else TimeInForce.DAY

            order_request = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.MARKET,
                stop_loss=signal["stop_loss"],
                take_profit=signal["target"],
                time_in_force=order_tif,
            )

            # Execute order with retry logic (H5-IB FIX: Use IBKR_ORDER_MAX_RETRIES)
            start_time = time.time()
            order_id = None
            for attempt in range(IBKR_ORDER_MAX_RETRIES):
                order_id = self.order_manager.create_order(order_request)
                if order_id:
                    break
                if attempt < IBKR_ORDER_MAX_RETRIES - 1:
                    logger.warning(
                        f"Order creation attempt {attempt + 1}/{IBKR_ORDER_MAX_RETRIES} failed for {symbol}, retrying..."
                    )
                    time.sleep(1)

            if not order_id:
                logger.error(
                    f"Order creation failed for {symbol} after {IBKR_ORDER_MAX_RETRIES} attempts"
                )
                return None

            # Wait for fill using helper
            fill_price, commission = self._wait_for_fill(order_id)
            latency_ms = (time.time() - start_time) * 1000

            if fill_price is None:
                logger.error(f"Order not filled for {symbol}, cancelling...")
                self.order_manager.cancel_order(order_id)
                return None

            # Get child order IDs from bracket
            # IB stores bracket orders with parentId = parent_order_id
            bracket_ids = self.order_manager.get_bracket_order_ids(order_id)
            sl_order_id = bracket_ids.get("sl_order_id")
            tp_order_id = bracket_ids.get("tp_order_id")
            logger.info(f"  Bracket IDs: SL={sl_order_id}, TP={tp_order_id}")

            # H3-IB FIX: Warn if bracket order IDs are null (order may not be protected)
            if sl_order_id is None:
                logger.warning(
                    f"  ⚠️ SL order ID is null for {symbol} - position may not have stop loss protection!"
                )
            if tp_order_id is None:
                logger.warning(
                    f"  ⚠️ TP order ID is null for {symbol} - position may not have take profit order"
                )

            # Capture V3 price for comparison (optional)
            v3_signal = self._get_v3_signal(symbol)
            v3_entry = v3_signal.get("entry_price") if v3_signal else None
            v3_score = v3_signal.get("score") if v3_signal else None
            if v3_entry:
                slippage = (fill_price - v3_entry) / v3_entry * 100
                logger.info(
                    f"  V3 comparison: ${v3_entry:.2f} -> ${fill_price:.2f} (slip: {slippage:+.2f}%)"
                )

            # Create position
            position = IBPosition(
                symbol=symbol,
                direction=direction,
                entry_price=fill_price,
                shares=shares,
                atr=signal["atr"],
                parent_order_id=order_id,
                sl_order_id=sl_order_id,
                tp_order_id=tp_order_id,
                state="OPEN",
                entry_time=datetime.now().isoformat(),
                initial_stop=signal["stop_loss"],
                current_stop=signal["stop_loss"],
                target=signal["target"],
                highest_price=fill_price if direction == "long" else 0,
                lowest_price=fill_price if direction == "short" else 999999999.0,
                signal_quality=signal["quality"],
                signal_score=signal["score"],
                price_source=signal["price_source"],
                entry_commission=commission,
                remaining_shares=shares,
                v3_entry_price=v3_entry,
                v3_signal_score=v3_score,
            )

            self.positions[symbol] = position
            self._log_decision("ENTER", symbol, signal, position)
            self._save_state()

            logger.info(f"  FILLED: {action} {shares} {symbol} @ ${fill_price:.2f}")
            logger.info(f"  Latency: {latency_ms:.0f}ms, Commission: ${commission:.2f}")

            return position

        except Exception as e:
            logger.exception(f"Error entering {symbol}: {e}")
            return None

    def _exit_position(self, symbol: str, reason: str = "MANUAL") -> bool:
        """
        Exit position by cancelling bracket orders and selling.

        Returns True on success.
        """
        if symbol not in self.positions:
            logger.warning(f"No position found for {symbol}")
            return False

        position = self.positions[symbol]

        logger.info(f"EXIT: {symbol} {position.direction.upper()} - {reason}")

        if self.dry_run:
            logger.info(f"  [DRY RUN] Would exit {symbol}")
            del self.positions[symbol]
            return True

        if not self.order_manager:
            return False

        try:
            # Cancel existing SL/TP orders if tracked
            if position.sl_order_id:
                self.order_manager.cancel_order(position.sl_order_id)
            if position.tp_order_id:
                self.order_manager.cancel_order(position.tp_order_id)

            # Get current price for exit
            current_price, _ = self._get_current_price(symbol)
            if current_price is None:
                logger.error(f"No price for exit of {symbol}")
                return False

            # Parse symbol
            parsed = self._parse_symbol(symbol)
            contract = self.connector.create_contract(
                parsed["symbol"],
                parsed["sec_type"],
                parsed["exchange"],
                parsed["currency"],
            )

            # Create market order to close
            action = "SELL" if position.direction == "long" else "BUY"
            shares_to_close = int(position.remaining_shares)

            order_request = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares_to_close,
                order_type=OrderType.MARKET,
            )

            order_id = self.order_manager.create_order(order_request)

            if not order_id:
                logger.error(f"Exit order failed for {symbol}")
                return False

            # Wait for fill using helper
            fill_price, commission = self._wait_for_fill(order_id)

            if fill_price is None:
                logger.error(f"Exit order not filled for {symbol}")
                return False

            # Calculate P&L
            if position.direction == "long":
                gross_pnl = (fill_price - position.entry_price) * shares_to_close
            else:
                gross_pnl = (position.entry_price - fill_price) * shares_to_close

            total_commission = position.entry_commission + commission
            net_pnl = gross_pnl - total_commission
            # C2 FIX: Guard against division by zero from corrupted state
            # Use shares_to_close for accurate P&L% of the portion being closed
            position_value = position.entry_price * shares_to_close
            pnl_pct = (net_pnl / position_value * 100) if position_value > 0 else 0.0

            # Create trade record
            trade = CompletedTrade(
                symbol=symbol,
                direction=position.direction,
                entry_price=position.entry_price,
                entry_time=position.entry_time,
                shares=position.shares,
                exit_price=fill_price,
                exit_time=datetime.now().isoformat(),
                exit_reason=reason,
                gross_pnl=gross_pnl,
                commission=total_commission,
                net_pnl=net_pnl,
                pnl_pct=pnl_pct,
                signal_quality=position.signal_quality,
                signal_score=position.signal_score,
            )

            self.trades.append(trade)

            # Update stats
            self.state.total_trades += 1
            if net_pnl > 0:
                self.state.winning_trades += 1
                self.state.consecutive_losses = 0
            else:
                self.state.consecutive_losses += 1

            self.state.daily_pnl += net_pnl

            # Remove position
            del self.positions[symbol]
            self._log_decision("EXIT", symbol, {"reason": reason}, trade)
            self._save_state()

            logger.info(
                f"  FILLED: {action} {shares_to_close} {symbol} @ ${fill_price:.2f}"
            )
            logger.info(f"  P&L: ${net_pnl:+.2f} ({pnl_pct:+.2f}%)")

            return True

        except Exception as e:
            logger.error(f"Error exiting {symbol}: {e}")
            return False

    # =========================================================================
    # TRAILING STOP MANAGEMENT
    # =========================================================================

    def _update_trailing_stops(self):
        """
        Update trailing stops for all open positions.

        V2: Full CARVER exit logic including:
        - Protective close (loss + volatility, flat positions)
        - Signal-aware trailing V2 (hold on reversal check)
        - Tiered trailing (tightens as profit grows)

        Called every trailing_interval seconds.
        """
        if not self.positions:
            return

        logger.debug(f"Updating trailing stops for {len(self.positions)} positions...")

        for symbol, position in list(self.positions.items()):
            if position.state not in [
                PositionState.OPEN.value,
                PositionState.PARTIAL.value,
            ]:
                continue

            current_price, _ = self._get_current_price(symbol)
            if current_price is None:
                continue

            # V2: Check protective close rules first
            if PROTECTIVE_CLOSE_ENABLED:
                exit_reason = self._check_protective_close(position, current_price)
                if exit_reason:
                    logger.info(f"{symbol}: {exit_reason}")
                    self._exit_position(symbol, exit_reason)
                    continue

            # V2: Check if trailing stop is hit
            trailing_hit = self._check_trailing_stop_hit(position, current_price)
            if trailing_hit:
                # V2: Signal-aware V2 check before exiting
                if SIGNAL_AWARE_V2_ENABLED:
                    should_hold, hold_reason = self._check_signal_aware_hold(
                        symbol, position
                    )
                    if should_hold:
                        logger.info(f"{symbol}: Signal-aware V2 HOLD - {hold_reason}")
                        # Don't exit, just continue to next position
                        continue

                # Exit on trailing stop
                self._exit_position(symbol, "TRAILING_STOP")
                continue

            # Calculate new trailing stop
            atr_mult = self._get_tiered_atr_multiplier(position, current_price)
            new_stop = None

            if position.direction == "long":
                # Update highest price
                if current_price > position.highest_price:
                    position.highest_price = current_price

                # C2 FIX: Guard against division by zero
                if position.entry_price <= 0:
                    logger.error(
                        f"{symbol}: Invalid entry_price {position.entry_price}, skipping trailing update"
                    )
                    continue

                # Check breakeven
                profit_pct = (
                    current_price - position.entry_price
                ) / position.entry_price
                if not position.at_breakeven and profit_pct >= BREAKEVEN_PCT:
                    # Move to breakeven
                    new_stop = position.entry_price
                    position.at_breakeven = True
                    logger.info(f"{symbol}: Breakeven triggered @ ${new_stop:.2f}")

                # Trailing stop (after breakeven)
                elif position.at_breakeven:
                    trailing_stop = position.highest_price - (position.atr * atr_mult)
                    if trailing_stop > position.current_stop:
                        new_stop = trailing_stop

            else:  # short
                # Update lowest price
                if current_price < position.lowest_price:
                    position.lowest_price = current_price

                # C2 FIX: Guard against division by zero
                if position.entry_price <= 0:
                    logger.error(
                        f"{symbol}: Invalid entry_price {position.entry_price}, skipping trailing update"
                    )
                    continue

                # Check breakeven
                profit_pct = (
                    position.entry_price - current_price
                ) / position.entry_price
                if not position.at_breakeven and profit_pct >= BREAKEVEN_PCT:
                    new_stop = position.entry_price
                    position.at_breakeven = True
                    logger.info(f"{symbol}: Breakeven triggered @ ${new_stop:.2f}")

                # Trailing stop
                elif position.at_breakeven:
                    trailing_stop = position.lowest_price + (position.atr * atr_mult)
                    if trailing_stop < position.current_stop:
                        new_stop = trailing_stop

            # Modify SL order if new stop calculated
            if new_stop and new_stop != position.current_stop:
                # Round to minimum tick (0.01)
                new_stop = round(new_stop, 2)
                if self._modify_stop_order(position, new_stop):
                    position.current_stop = new_stop
                    logger.info(f"{symbol}: Stop updated to ${new_stop:.2f}")

        self.last_trailing_time = datetime.now()
        self._save_state()

    def _check_trailing_stop_hit(
        self, position: IBPosition, current_price: float
    ) -> bool:
        """Check if current price has hit the trailing stop."""
        if position.direction == "long":
            return current_price <= position.current_stop
        else:  # short
            return current_price >= position.current_stop

    def _check_protective_close(
        self, position: IBPosition, current_price: float
    ) -> str | None:
        """
        Check protective close rules for overnight holding strategy.

        V2: Adapted from V3 CARVER exit logic.

        Rules:
        1. Loss + High Volatility: Close if position is losing AND VIX > 25
        2. Flat Position: Close if position hasn't moved much after 4+ hours

        Returns:
            Exit reason string if should close, None otherwise
        """
        # Skip for crypto (handled separately with 24h max hold)
        if self._is_crypto(position.symbol):
            return None

        # Get overnight holding config
        oh_cfg = _cfg._raw.get("overnight_holding", {})

        # Check if overnight holding is enabled
        if not oh_cfg.get("enabled", False):
            return None

        # Check if protective close is enabled
        prot_cfg = oh_cfg.get("protective_close", {})
        if not prot_cfg.get("enabled", True):
            return None

        # Calculate P&L percentage
        if position.entry_price <= 0:
            return None

        if position.direction == "long":
            pnl_pct = (
                (current_price - position.entry_price) / position.entry_price
            ) * 100
        else:
            pnl_pct = (
                (position.entry_price - current_price) / position.entry_price
            ) * 100

        # Rule 1: Loss + High Volatility
        loss_vol_cfg = prot_cfg.get("loss_volatility", {})
        if loss_vol_cfg.get("enabled", True):
            min_loss_pct = loss_vol_cfg.get("min_loss_pct", 0.0)
            vix_threshold = loss_vol_cfg.get("vix_threshold", 25.0)

            is_losing = pnl_pct < min_loss_pct
            current_vix = self._get_vix()
            is_high_vol = current_vix > vix_threshold

            if is_losing and is_high_vol:
                return f"PROTECTIVE_CLOSE (loss + VIX={current_vix:.1f})"

        # Rule 2: Flat Position (no progress after N hours)
        flat_cfg = prot_cfg.get("flat_position", {})
        if flat_cfg.get("enabled", True):
            min_hold_hours = flat_cfg.get("min_hold_hours", 4)
            max_movement_pct = flat_cfg.get("max_movement_pct", 0.5)

            # Calculate hold time
            try:
                entry_time = datetime.fromisoformat(position.entry_time)
                hold_hours = (datetime.now() - entry_time).total_seconds() / 3600
            except (ValueError, TypeError):
                hold_hours = 0

            if hold_hours >= min_hold_hours:
                price_movement_pct = abs(pnl_pct)
                if price_movement_pct < max_movement_pct:
                    return f"PROTECTIVE_CLOSE (flat {hold_hours:.1f}h, {pnl_pct:.2f}%)"

        return None

    def _check_signal_aware_hold(
        self, symbol: str, position: IBPosition
    ) -> tuple[bool, str]:
        """
        Signal-aware trailing V2: Hold position unless there's an OPPOSING signal.

        V2: Instead of exiting on trailing stop, check if there's a valid opposing signal.
        Only exit if the opposing signal is strong enough.

        Returns:
            (should_hold, reason) - True if should hold, False if should exit
        """
        # Check if we've exceeded max holds for this position
        current_holds = self._signal_aware_holds.get(symbol, 0)
        if current_holds >= SIGNAL_AWARE_V2_MAX_HOLDS:
            return False, f"Max holds ({SIGNAL_AWARE_V2_MAX_HOLDS}) exceeded"

        # Check cooldown
        cooldown_end = self._signal_aware_cooldowns.get(symbol)
        if cooldown_end and datetime.now() < cooldown_end:
            return False, "In cooldown period"

        # Generate fresh signal to check for opposing direction
        try:
            if self._is_crypto(symbol):
                df = self._fetch_market_data(symbol, interval="4h", period="30d")
            else:
                df = self._fetch_market_data(symbol, interval="1d", period="60d")

            if df is None or len(df) < MIN_BARS_REQUIRED:
                return False, "Insufficient data for signal check"

            signal = self.scorer.generate_signal(df, symbol)

            if not signal:
                # No signal = no opposing signal = hold
                self._signal_aware_holds[symbol] = current_holds + 1
                self._signal_aware_cooldowns[symbol] = datetime.now() + timedelta(
                    minutes=SIGNAL_AWARE_V2_COOLDOWN
                )
                return True, "No signal generated"

            # Check if signal is in opposing direction
            signal_direction = "long" if signal.score > 0 else "short"

            if signal_direction == position.direction:
                # Signal still supports our position = hold
                self._signal_aware_holds[symbol] = current_holds + 1
                self._signal_aware_cooldowns[symbol] = datetime.now() + timedelta(
                    minutes=SIGNAL_AWARE_V2_COOLDOWN
                )
                return (
                    True,
                    f"Signal still supports {position.direction} (score={signal.score:.0f})",
                )

            # Signal is opposing - check if it's strong enough
            if abs(signal.score) < SIGNAL_AWARE_V2_MIN_OPPOSING:
                # Opposing signal too weak = hold
                self._signal_aware_holds[symbol] = current_holds + 1
                self._signal_aware_cooldowns[symbol] = datetime.now() + timedelta(
                    minutes=SIGNAL_AWARE_V2_COOLDOWN
                )
                return (
                    True,
                    f"Opposing signal too weak ({abs(signal.score):.0f} < {SIGNAL_AWARE_V2_MIN_OPPOSING})",
                )

            # Strong opposing signal = exit
            return False, f"Strong opposing signal (score={signal.score:.0f})"

        except Exception as e:
            logger.warning(f"Signal-aware check failed for {symbol}: {e}")
            return False, f"Error: {e}"

    def _get_tiered_atr_multiplier(
        self, position: IBPosition, current_price: float
    ) -> float:
        """
        Get ATR multiplier for trailing stop, with tiered tightening.

        V2: As profit grows, trailing stop tightens to protect gains.
        """
        symbol = position.symbol
        base_mult = self._get_atr_multiplier(symbol)

        # Calculate profit percentage
        if position.entry_price <= 0:
            return base_mult

        if position.direction == "long":
            profit_pct = (
                (current_price - position.entry_price) / position.entry_price
            ) * 100
        else:
            profit_pct = (
                (position.entry_price - current_price) / position.entry_price
            ) * 100

        # Get tiered config
        _tiered_cfg = (
            _cfg._raw.get("exit", {}).get("trailing_stop", {}).get("tiered", {})
        )
        if not _tiered_cfg.get("enabled", False):
            return base_mult

        tier1_pct = _tiered_cfg.get("tier1_profit_pct", 1.5)
        tier1_mult = _tiered_cfg.get("tier1_multiplier", 1.0)
        tier2_pct = _tiered_cfg.get("tier2_profit_pct", 3.0)
        tier2_mult = _tiered_cfg.get("tier2_multiplier", 0.75)

        # Apply tiered multipliers
        if profit_pct >= tier2_pct:
            return tier2_mult
        elif profit_pct >= tier1_pct:
            return tier1_mult
        else:
            return base_mult

    def _modify_stop_order(self, position: IBPosition, new_stop: float) -> bool:
        """
        Modify the stop loss order in IB.

        Returns True on success.
        """
        if self.dry_run:
            logger.debug(f"  [DRY RUN] Would modify stop to ${new_stop:.2f}")
            return True

        if not position.sl_order_id:
            logger.warning(
                f"No SL order ID for {position.symbol}, placing new protective stop"
            )
            if not self.connector or not self.order_manager:
                return False
            parsed = self._ib_contract_cache.get(position.symbol) or self._parse_symbol(
                position.symbol
            )
            contract = self.connector.create_contract(
                parsed["symbol"],
                parsed["sec_type"],
                parsed["exchange"],
                parsed["currency"],
            )
            position.current_stop = new_stop
            return self._place_protective_stop(position, contract)

        if not self.order_manager:
            return False

        try:
            # Check if order is still active before modifying
            status = self.order_manager.get_order_status(position.sl_order_id)
            if not status:
                logger.warning(
                    f"SL order {position.sl_order_id} not found for {position.symbol}"
                )
                return False

            # Only modify if order is still active (not filled/cancelled)
            active_statuses = {"PreSubmitted", "Submitted", "PendingSubmit"}
            if status.status not in active_statuses:
                logger.warning(
                    f"SL order {position.sl_order_id} is {status.status}, cannot modify"
                )
                return False

            # Use modify_order to change stop price
            success = self.order_manager.modify_order(
                position.sl_order_id, new_stop_price=new_stop
            )
            return success

        except Exception as e:
            logger.error(f"Error modifying stop for {position.symbol}: {e}")
            return False

    def _place_protective_stop(self, position: IBPosition, contract) -> bool:
        """
        Place a new protective stop-loss order for a position that has no SL order.

        Used for reconciled positions (discovered in IB but not in state)
        and when an existing SL order is missing.

        Args:
            position: The IBPosition needing protection
            contract: IB Contract object for the symbol

        Returns:
            True if stop order was placed successfully
        """
        if self.dry_run:
            logger.info(
                f"  [DRY RUN] Would place protective stop for {position.symbol} @ ${position.current_stop:.2f}"
            )
            return True

        if not self.order_manager:
            logger.warning(
                f"No order manager - cannot place protective stop for {position.symbol}"
            )
            return False

        try:
            sl_action = "SELL" if position.direction == "long" else "BUY"
            sl_request = OrderRequest(
                contract=contract,
                action=sl_action,
                quantity=int(position.remaining_shares),
                order_type=OrderType.STOP,
                stop_price=round(position.current_stop, 2),
                time_in_force=TimeInForce.GTC,
            )
            new_sl_id = self.order_manager.create_order(sl_request)
            if new_sl_id:
                position.sl_order_id = new_sl_id
                logger.info(
                    f"  Protective stop placed for {position.symbol}: "
                    f"order {new_sl_id}, {sl_action} {position.remaining_shares} "
                    f"shares @ ${position.current_stop:.2f} (GTC)"
                )
                return True
            else:
                logger.error(f"  Failed to place protective stop for {position.symbol}")
                return False

        except Exception as e:
            logger.error(f"Error placing protective stop for {position.symbol}: {e}")
            return False

    # =========================================================================
    # PARTIAL EXITS (A1)
    # =========================================================================

    def _check_partial_exits(self):
        """
        Check for A1 partial exit conditions (crypto only).

        A1: Close 50% at +1.5% profit, move stop to breakeven.
        """
        for symbol, position in list(self.positions.items()):
            # Only crypto, only if not already done
            if not self._is_crypto(symbol):
                continue
            if position.partial_exit_done:
                continue
            if position.state != PositionState.OPEN.value:
                continue

            current_price, _ = self._get_current_price(symbol)
            if current_price is None:
                continue

            # C2 FIX: Guard against division by zero
            if position.entry_price <= 0:
                logger.error(
                    f"{symbol}: Invalid entry_price {position.entry_price}, skipping partial exit check"
                )
                continue

            # Calculate profit %
            if position.direction == "long":
                profit_pct = (
                    current_price - position.entry_price
                ) / position.entry_price
            else:
                profit_pct = (
                    position.entry_price - current_price
                ) / position.entry_price

            # Check A1 threshold
            if profit_pct >= PARTIAL_EXIT_PCT:
                logger.info(
                    f"A1 PARTIAL EXIT: {symbol} at {profit_pct*100:.1f}% profit"
                )
                self._execute_partial_exit(position, current_price)

    def _execute_partial_exit(self, position: IBPosition, current_price: float):
        """Execute 50% partial exit for crypto position."""
        symbol = position.symbol
        shares_to_close = int(position.remaining_shares / 2)

        if shares_to_close < 1:
            return

        if self.dry_run:
            logger.info(f"  [DRY RUN] Would close {shares_to_close} shares of {symbol}")
            position.partial_exit_done = True
            return

        try:
            parsed = self._parse_symbol(symbol)
            contract = self.connector.create_contract(
                parsed["symbol"],
                parsed["sec_type"],
                parsed["exchange"],
                parsed["currency"],
            )

            action = "SELL" if position.direction == "long" else "BUY"

            order_request = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares_to_close,
                order_type=OrderType.MARKET,
            )

            order_id = self.order_manager.create_order(order_request)

            if not order_id:
                logger.error(f"Partial exit order failed for {symbol}")
                return

            # Wait for fill using helper
            fill_price, _ = self._wait_for_fill(order_id)

            if fill_price is not None:
                position.partial_exit_done = True
                position.partial_exit_price = fill_price
                position.partial_exit_time = datetime.now().isoformat()
                position.remaining_shares -= shares_to_close
                position.state = PositionState.PARTIAL.value

                # Move stop to breakeven
                position.current_stop = position.entry_price
                position.at_breakeven = True

                # Update SL order for remaining shares (cancel and recreate)
                if position.sl_order_id:
                    # Cancel old SL
                    self.order_manager.cancel_order(position.sl_order_id)
                    logger.info(f"  Cancelled old SL order {position.sl_order_id}")

                    # Create new SL for remaining shares at breakeven
                    sl_action = "SELL" if position.direction == "long" else "BUY"
                    sl_request = OrderRequest(
                        contract=contract,
                        action=sl_action,
                        quantity=int(position.remaining_shares),
                        order_type=OrderType.STOP,
                        stop_price=position.entry_price,  # Breakeven
                    )
                    new_sl_id = self.order_manager.create_order(sl_request)
                    if new_sl_id:
                        position.sl_order_id = new_sl_id
                        logger.info(
                            f"  New SL order {new_sl_id} for {position.remaining_shares} shares @ breakeven"
                        )

                # Update TP order for remaining shares
                if position.tp_order_id:
                    # Cancel old TP
                    self.order_manager.cancel_order(position.tp_order_id)
                    logger.info(f"  Cancelled old TP order {position.tp_order_id}")

                    # Create new TP for remaining shares
                    tp_action = "SELL" if position.direction == "long" else "BUY"
                    tp_request = OrderRequest(
                        contract=contract,
                        action=tp_action,
                        quantity=int(position.remaining_shares),
                        order_type=OrderType.LIMIT,
                        limit_price=position.target,
                    )
                    new_tp_id = self.order_manager.create_order(tp_request)
                    if new_tp_id:
                        position.tp_order_id = new_tp_id
                        logger.info(
                            f"  New TP order {new_tp_id} for {position.remaining_shares} shares"
                        )

                logger.info(
                    f"  Partial exit: {shares_to_close} shares @ ${fill_price:.2f}"
                )
                logger.info(
                    f"  Remaining: {position.remaining_shares} shares, stop @ breakeven"
                )

                self._save_state()

        except Exception as e:
            logger.error(f"Error in partial exit for {symbol}: {e}")

    # =========================================================================
    # STATE PERSISTENCE
    # =========================================================================

    def _load_state(self):
        """Load state from file."""
        try:
            if IB_LIVE_STATE_FILE.exists():
                # FIX (2026-01-23): Use safe_read_json with file locking
                data = safe_read_json(IB_LIVE_STATE_FILE)
                if data is None:
                    logger.warning("Failed to load state file, starting fresh")
                    return

                # P3-6: Check schema version for migration compatibility
                schema_version = data.get("schema_version", 1)
                if schema_version < CURRENT_SCHEMA_VERSION:
                    logger.warning(
                        f"Loading old state format v{schema_version}, "
                        f"current is v{CURRENT_SCHEMA_VERSION}. "
                        "State will be upgraded on next save."
                    )

                # Load state
                known_fields = {
                    f.name for f in IBLiveState.__dataclass_fields__.values()
                }
                filtered_data = {k: v for k, v in data.items() if k in known_fields}
                self.state = IBLiveState(**filtered_data)

                # Reconstruct positions with state validation
                valid_states = {s.value for s in PositionState}
                for symbol, pos_data in self.state.positions.items():
                    # Validate position state
                    if pos_data.get("state") not in valid_states:
                        logger.warning(
                            f"Invalid state '{pos_data.get('state')}' for {symbol}, defaulting to OPEN"
                        )
                        pos_data["state"] = PositionState.OPEN.value
                    self.positions[symbol] = IBPosition(**pos_data)

                # Reconstruct trades
                self.trades = [CompletedTrade(**t) for t in self.state.trades]

                logger.info(
                    f"Loaded state: {len(self.positions)} positions, {len(self.trades)} trades"
                )

        except Exception as e:
            logger.warning(f"Could not load state: {e}")

    def _reconcile_ib_positions(self):
        """
        Reconcile state positions with actual IB positions.

        This ensures we don't enter duplicate positions after restart.
        - If state has position but IB doesn't → remove from state
        - If IB has position but state doesn't → add to state
        """
        if self.dry_run or not self.connector:
            return

        try:
            # SAFETY CHECK: Verify paper trading account (2026-01-20)
            # Paper accounts start with "DU", live accounts start with "U"
            current_account = self.connector.account_id
            if current_account and not current_account.startswith("DU"):
                logger.critical("=" * 60)
                logger.critical("🚨 LIVE ACCOUNT DETECTED!")
                logger.critical(f"  Account ID: {current_account}")
                logger.critical("  Expected: DU prefix (paper trading)")
                logger.critical("  REFUSING TO TRADE - This is a safety check")
                logger.critical("=" * 60)
                raise RuntimeError(
                    f"Live account detected ({current_account}). Refusing to trade. Use paper account only."
                )

            # Check account ID mismatch (could indicate wrong account)
            if self.state.account_id and self.state.account_id != current_account:
                logger.warning("=" * 60)
                logger.warning("ACCOUNT ID MISMATCH!")
                logger.warning(f"  State file account: {self.state.account_id}")
                logger.warning(f"  Current account:    {current_account}")
                logger.warning("  This may indicate connecting to a different account!")
                logger.warning("=" * 60)

            ib_positions = self.connector.get_positions()
            ib_symbols = {}

            for pos in ib_positions:
                symbol = pos.get("symbol", "")
                position = pos.get("position", 0)
                avg_cost = pos.get("avg_cost", 0)
                if position != 0:
                    ib_symbols[symbol] = {"position": position, "avg_cost": avg_cost}
                    # Cache IB contract info for correct currency/exchange routing
                    contract = pos.get("contract")
                    if contract:
                        self._ib_contract_cache[symbol] = {
                            "symbol": contract.symbol,
                            "sec_type": getattr(contract, "secType", "STK"),
                            "exchange": "SMART",  # Use SMART for routing
                            "currency": getattr(contract, "currency", "USD"),
                        }
                        self._enforce_contract_cache_limit()
                        logger.debug(
                            f"  Cached contract for {symbol}: currency={contract.currency}"
                        )

            logger.info(
                f"Reconciling: State has {len(self.positions)} positions, IB has {len(ib_symbols)}"
            )

            # Check state positions that don't exist in IB
            for symbol in list(self.positions.keys()):
                if symbol not in ib_symbols:
                    logger.warning(
                        f"  State has {symbol} but IB doesn't - removing from state"
                    )
                    del self.positions[symbol]

            # Check IB positions that don't exist in state
            for symbol, ib_data in ib_symbols.items():
                if symbol not in self.positions:
                    # Create a minimal position record for tracking
                    direction = "long" if ib_data["position"] > 0 else "short"
                    shares = abs(int(ib_data["position"]))
                    entry_price = ib_data["avg_cost"]

                    logger.warning(
                        f"  IB has {symbol} {direction.upper()} {shares} shares - adding to state"
                    )

                    # Create position with conservative defaults
                    from datetime import datetime

                    position = IBPosition(
                        symbol=symbol,
                        direction=direction,
                        entry_price=entry_price,
                        shares=shares,
                        atr=entry_price * 0.02,  # Estimate 2% ATR
                        parent_order_id=0,  # Use 0 instead of None for int field
                        sl_order_id=0,
                        tp_order_id=0,
                        state="OPEN",
                        entry_time=datetime.now().isoformat(),  # Use ISO string
                        initial_stop=entry_price
                        * (0.95 if direction == "long" else 1.05),
                        current_stop=entry_price
                        * (0.95 if direction == "long" else 1.05),
                        target=entry_price * (1.10 if direction == "long" else 0.90),
                        highest_price=entry_price if direction == "long" else 0,
                        lowest_price=entry_price
                        if direction == "short"
                        else 999999999.0,
                        at_breakeven=False,
                        partial_exit_done=False,
                        remaining_shares=shares,
                        signal_quality="UNKNOWN",
                        signal_score=0,
                        price_source="IB_RECONCILE",
                    )
                    self.positions[symbol] = position

                    # Place protective stop for reconciled position
                    cached = self._ib_contract_cache.get(symbol)
                    if cached and self.order_manager and self.connector:
                        try:
                            contract = self.connector.create_contract(
                                cached["symbol"],
                                cached["sec_type"],
                                cached["exchange"],
                                cached["currency"],
                            )
                            self._place_protective_stop(position, contract)
                        except Exception as e:
                            logger.error(
                                f"  Failed to place protective stop for {symbol}: {e}"
                            )

            self._save_state()
            logger.info(
                f"Reconciliation complete: {len(self.positions)} positions tracked"
            )

        except Exception as e:
            logger.exception(f"Error reconciling positions: {e}")

    def _save_state(self):
        """Save state to file with atomic writes."""
        try:
            self.state.positions = {s: asdict(p) for s, p in self.positions.items()}
            self.state.trades = [asdict(t) for t in self.trades]

            IB_LIVE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

            lock = (
                filelock.FileLock(
                    IB_LIVE_STATE_FILE.with_suffix(".json.lock"),
                    timeout=IBKR_FILE_LOCK_TIMEOUT,
                )
                if FILE_LOCK_AVAILABLE
                else nullcontext()
            )

            with lock:
                # Create timestamped backup of existing state (keep last 5)
                if IB_LIVE_STATE_FILE.exists():
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    backup_file = (
                        IB_LIVE_STATE_FILE.parent
                        / f"paper_trading_ib_live.{timestamp}.backup"
                    )
                    shutil.copy2(IB_LIVE_STATE_FILE, backup_file)

                    # Clean old backups (keep last 5)
                    backups = sorted(
                        IB_LIVE_STATE_FILE.parent.glob("paper_trading_ib_live.*.backup")
                    )
                    for old_backup in backups[:-5]:
                        try:
                            old_backup.unlink()
                        except OSError:
                            pass

                temp_file = IB_LIVE_STATE_FILE.with_suffix(".json.tmp")
                with open(temp_file, "w", encoding="utf-8") as f:
                    # Custom JSON encoder for datetime and special floats
                    def default_encoder(obj):
                        if isinstance(obj, datetime):
                            return obj.isoformat()
                        if isinstance(obj, float):
                            if obj == float("inf"):
                                return 999999999.0
                            if obj == float("-inf"):
                                return -999999999.0
                        if hasattr(obj, "__dict__"):
                            return obj.__dict__
                        return str(obj)

                    json.dump(asdict(self.state), f, indent=2, default=default_encoder)

                temp_file.replace(IB_LIVE_STATE_FILE)

        except Exception as e:
            logger.error(f"Error saving state: {e}")

    def _rotate_decisions_file(self) -> None:
        """P2-12 FIX: Rotate decisions file if too large (>10MB)."""
        try:
            if (
                IB_LIVE_DECISIONS_FILE.exists()
                and IB_LIVE_DECISIONS_FILE.stat().st_size > 10 * 1024 * 1024
            ):
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup = IB_LIVE_DECISIONS_FILE.with_suffix(f".{timestamp}.backup")
                IB_LIVE_DECISIONS_FILE.rename(backup)
                logger.info(f"Rotated decisions file to {backup}")

                # Clean old backups (keep last 3)
                backups = sorted(
                    IB_LIVE_DECISIONS_FILE.parent.glob("ib_live_decisions.*.backup")
                )
                for old_backup in backups[:-3]:
                    try:
                        old_backup.unlink()
                    except OSError:
                        pass
        except Exception as e:
            logger.error(f"Error rotating decisions file: {e}")

    def _log_decision(
        self, decision_type: str, symbol: str, signal: dict, extra: Any = None
    ):
        """Log trading decision to JSONL file."""
        try:
            IB_LIVE_DECISIONS_FILE.parent.mkdir(parents=True, exist_ok=True)

            # P2-12 FIX: Rotate before logging to prevent unbounded growth
            self._rotate_decisions_file()

            entry = {
                "timestamp": datetime.now().isoformat(),
                "type": decision_type,
                "symbol": symbol,
                "signal": signal,
                "extra": asdict(extra)
                if hasattr(extra, "__dataclass_fields__")
                else extra,
            }

            # FIX (2026-01-23): Use append_jsonl with file locking
            append_jsonl(IB_LIVE_DECISIONS_FILE, entry)

        except Exception as e:
            logger.error(f"Error logging decision: {e}")

    def _write_heartbeat(self, status: str = "running", error: str = None):
        """
        Write heartbeat file with detailed status for monitoring.

        STABILITY FIX: Include error state and connection details for better diagnostics.

        Args:
            status: Current status ('running', 'reconnecting', 'error', 'starting')
            error: Optional error message if in error state
        """
        try:
            heartbeat = {
                "daemon": "paper_trader_ib_live",
                "status": status,
                "timestamp": datetime.now().isoformat(),
                "connected": self.is_connected(),
                "positions": len(self.positions),
                "trades": len(self.trades),
                "dry_run": self.dry_run,
                "scan_only": self.scan_only,
                "client_id": self.client_id,
                "last_scan": self.state.last_scan_time
                if hasattr(self, "state")
                else None,
            }

            if error:
                heartbeat["error"] = error[:200]  # Truncate long errors

            HEARTBEAT_FILE.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(HEARTBEAT_FILE, heartbeat)

        except Exception as e:
            logger.error(f"Error writing heartbeat: {e}")

    # =========================================================================
    # CIRCUIT BREAKERS
    # =========================================================================

    # C3 FIX: VIX halt threshold from config
    VIX_HALT_THRESHOLD = _cfg._raw.get("circuit_breakers", {}).get(
        "vix_halt_level", 35.0
    )
    # C3 FIX: VIX cache to avoid repeated fetches
    _vix_cache: tuple[float, datetime] | None = None
    VIX_CACHE_TTL = 300  # 5 minutes

    def _get_vix(self) -> float:
        """
        Get current VIX level with fail-close pattern.

        C3 FIX: Returns conservative value (30.0) if fetch fails, triggering caution.
        Caches result for 5 minutes to avoid excessive API calls.

        Returns:
            VIX level (float), or 30.0 on error (fail-close)
        """
        # Check cache
        if self._vix_cache:
            cached_vix, cached_time = self._vix_cache
            if (datetime.now() - cached_time).total_seconds() < self.VIX_CACHE_TTL:
                return cached_vix

        try:
            import yfinance as yf

            vix = yf.Ticker("^VIX")
            hist = vix.history(period="1d")
            if hist.empty:
                logger.warning("VIX data empty, using fail-close value 30.0")
                return 30.0

            current_vix = float(hist["Close"].iloc[-1])
            self._vix_cache = (current_vix, datetime.now())
            return current_vix

        except Exception as e:
            logger.warning(f"VIX fetch failed ({e}), using fail-close value 30.0")
            return 30.0  # Fail-close: return elevated value to trigger caution

    def _check_new_trading_day(self):
        """
        Check if it's a new trading day and reset daily P&L.

        This prevents daily_pnl from accumulating indefinitely across days.
        """
        today = datetime.now().strftime("%Y-%m-%d")
        if self.state.last_trading_day != today:
            if self.state.last_trading_day:  # Not first run
                logger.info(f"New trading day: {today}")
                logger.info(f"  Previous day P&L: ${self.state.daily_pnl:+.2f}")
            self.state.daily_pnl = 0.0
            self.state.daily_loss_triggered = False
            self.state.last_trading_day = today
            self._save_state()

    def _check_circuit_breakers(self) -> bool:
        """
        Check if trading should be halted.

        Returns True if OK to trade, False if halted.
        """
        # Check for new trading day first
        self._check_new_trading_day()

        # Kill switch
        if STOP_TRADING_FILE.exists():
            logger.info("Kill switch active")
            return False

        # Daily loss limit
        if self.state.equity > 0:
            daily_loss_pct = (self.state.daily_pnl / self.state.equity) * 100
            if daily_loss_pct <= IBKR_DAILY_LOSS_LIMIT:
                logger.warning(f"Daily loss limit hit: {daily_loss_pct:.1f}%")
                self.state.daily_loss_triggered = True
                return False

        # Cooling period (B2)
        if self.state.consecutive_losses >= 3:
            if not self.state.cooling_until:
                cooling_end = datetime.now() + timedelta(hours=2)
                self.state.cooling_until = cooling_end.isoformat()
                logger.warning(
                    f"Cooling period: 3 consecutive losses, pausing until {cooling_end}"
                )

            if datetime.now() < datetime.fromisoformat(self.state.cooling_until):
                return False
            else:
                # Cooling period ended
                self.state.cooling_until = ""
                self.state.consecutive_losses = 0

        # C3 FIX: VIX circuit breaker with fail-close pattern
        vix = self._get_vix()
        if vix > self.VIX_HALT_THRESHOLD:
            logger.warning(f"VIX halt: {vix:.1f} > {self.VIX_HALT_THRESHOLD} threshold")
            return False

        return True

    # =========================================================================
    # MAIN LOOP
    # =========================================================================

    def run(self):
        """Main daemon loop - V2 CARVER clone with Yahoo data + IB execution."""
        logger.info("=" * 60)
        logger.info("IBKR LIVE TRADER V2 (CARVER Clone) - Starting")
        logger.info("=" * 60)
        logger.info("  Data source: Yahoo Finance (via HybridFetcher)")
        logger.info("  Execution: IB Gateway (bracket orders)")
        logger.info("  Portfolio: CARVER")
        logger.info(f"  Scan interval: {self.scan_interval}s")
        logger.info(f"  Trailing interval: {self.trailing_interval}s")
        logger.info(f"  Max positions: {IBKR_MAX_POSITIONS}")
        logger.info(f"  Signal-aware V2: {SIGNAL_AWARE_V2_ENABLED}")
        logger.info(f"  Dry run: {self.dry_run}")
        logger.info(f"  Scan only: {self.scan_only}")
        logger.info("  Press Ctrl+C to stop")
        logger.info("=" * 60)

        # Connect to IB (STABILITY FIX: Wait indefinitely with exponential backoff)
        # V3-stability: Never exit - daemon should keep trying until IB Gateway becomes available
        # This allows the daemon to survive IB Gateway restarts, network issues, etc.
        if not self.dry_run:
            import random

            retry_count = 0
            base_client_id = self.client_id
            consecutive_failures = 0

            while not self.connect():
                retry_count += 1
                consecutive_failures += 1

                # Write heartbeat even during retry (so watchdog knows we're alive)
                self._write_heartbeat()

                # After 3 failed attempts, try random client_id to avoid conflicts
                if retry_count >= 3 and consecutive_failures >= 3:
                    # Use random client_id between 20-100 (avoid low numbers that might be in use)
                    self.client_id = random.randint(20, 100)
                    logger.warning(
                        f"Persistent connection issues, trying random client_id={self.client_id}"
                    )

                # STABILITY FIX: Exponential backoff with max wait of 5 minutes
                # This prevents hammering IB Gateway while still recovering quickly when it's back
                if consecutive_failures <= 5:
                    wait_time = min(
                        60, 15 + (retry_count % 4) * 10
                    )  # 15s, 25s, 35s, 45s cycle
                elif consecutive_failures <= 20:
                    wait_time = 60  # 1 minute between attempts
                else:
                    wait_time = 300  # 5 minutes between attempts (IB Gateway likely not running)

                logger.warning(
                    f"Could not connect to IB (attempt {retry_count}), retrying in {wait_time}s..."
                )
                if retry_count <= 3:
                    logger.warning(
                        "Tip: Check if IB Gateway is running, or restart Gateway to clear zombie connections"
                    )
                elif retry_count == 20:
                    logger.warning(
                        "NOTICE: IB Gateway appears offline. Daemon will keep retrying indefinitely."
                    )
                    logger.warning(
                        "Start IB Gateway when ready - the daemon will auto-connect."
                    )

                time.sleep(wait_time)

                # Reset consecutive failures after long wait (IB Gateway may have restarted)
                if wait_time >= 300:
                    consecutive_failures = 10  # Reset to medium backoff, not full reset

            logger.info(
                f"[OK] Successfully connected to IB (client_id={self.client_id}) after {retry_count + 1} attempt(s)"
            )
            if self.client_id != base_client_id:
                logger.info(
                    f"   Using client_id {self.client_id} (changed from {base_client_id} to avoid conflicts)"
                )

        # Load state
        self._load_state()

        # Reconcile with actual IB positions
        self._reconcile_ib_positions()

        # Load watchlist
        self.watchlist = self._load_watchlist()
        if not self.watchlist:
            logger.warning("Empty watchlist, using defaults")
            self.watchlist = ["AAPL", "MSFT", "GOOGL", "BTC-USD", "ETH-USD"]

        # Robust error handling: track consecutive errors to detect persistent issues
        consecutive_errors = 0
        MAX_CONSECUTIVE_ERRORS = 10  # Pause after this many errors in a row

        try:
            while True:
                try:
                    self._write_heartbeat()

                    # Check circuit breakers
                    if not self._check_circuit_breakers():
                        time.sleep(IBKR_ERROR_SLEEP)
                        continue

                    # Ensure connected (with retry if needed)
                    # STABILITY FIX: Use ensure_connected() for better health checking
                    # and never give up on reconnection
                    if not self.dry_run and not self.is_connected():
                        logger.warning("Disconnected during execution, reconnecting...")
                        reconnect_attempts = 0
                        max_reconnect_wait = 300  # Max 5 minutes between attempts

                        while not self.connect():
                            reconnect_attempts += 1
                            # Write heartbeat during reconnect attempts (with reconnecting status)
                            self._write_heartbeat(status="reconnecting")

                            # Exponential backoff: 5s, 10s, 20s, 40s, 60s, ... max 300s
                            wait = min(
                                max_reconnect_wait,
                                5 * (2 ** min(reconnect_attempts, 6)),
                            )
                            logger.warning(
                                f"Reconnect attempt {reconnect_attempts} failed, waiting {wait}s..."
                            )

                            if reconnect_attempts == 10:
                                logger.warning(
                                    "IB Gateway appears offline. Daemon will keep retrying indefinitely."
                                )

                            time.sleep(wait)

                            # Try random client_id after many failures
                            if reconnect_attempts >= 5 and reconnect_attempts % 5 == 0:
                                import random

                                self.client_id = random.randint(20, 100)
                                logger.info(f"Trying new client_id={self.client_id}")

                        logger.info(
                            f"Reconnected successfully after {reconnect_attempts + 1} attempt(s)"
                        )
                        self._write_heartbeat(
                            status="running"
                        )  # Update status after reconnect

                    now = datetime.now()

                    # STABILITY FIX: Periodic health check before critical operations
                    # Every 5 minutes, verify the connection is actually responsive
                    if not self.dry_run and hasattr(self, "_last_health_check"):
                        if (now - self._last_health_check).total_seconds() >= 300:
                            if not self.is_connection_healthy():
                                logger.warning(
                                    "Connection health check failed, will trigger reconnect"
                                )
                                # Mark as disconnected to trigger reconnect on next iteration
                                if self.connector:
                                    try:
                                        self.connector.disconnect()
                                    except Exception as e:
                                        # P2-11 FIX: Log disconnect failures at DEBUG
                                        logger.debug(
                                            f"Disconnect during health recovery failed: {e}"
                                        )
                                continue
                            self._last_health_check = now
                    else:
                        self._last_health_check = now

                    # Update trailing stops (every trailing_interval)
                    if (
                        not self.last_trailing_time
                        or (now - self.last_trailing_time).total_seconds()
                        >= self.trailing_interval
                    ):
                        self._update_trailing_stops()
                        self._check_partial_exits()

                    # Scan for signals (every scan_interval)
                    if (
                        not self.last_scan_time
                        or (now - self.last_scan_time).total_seconds()
                        >= self.scan_interval
                    ):
                        # V2: Update market regime before scanning
                        self._update_regime()

                        signals = self._scan_signals()
                        self.last_scan_time = now
                        self.state.last_scan_time = now.isoformat()

                        # Enter new positions if capacity
                        if not self.scan_only:
                            available_slots = IBKR_MAX_POSITIONS - len(self.positions)
                            for signal in signals[:available_slots]:
                                self._enter_position(signal)

                    # Reset consecutive errors on successful cycle
                    consecutive_errors = 0

                    # Sleep for trailing interval (smaller loop)
                    time.sleep(self.trailing_interval)

                except KeyboardInterrupt:
                    raise  # Re-raise to exit cleanly

                except asyncio.CancelledError:
                    # STABILITY FIX: Handle asyncio cancellation gracefully
                    # This happens when IB Gateway closes connection or times out
                    logger.warning(
                        "Asyncio task cancelled (likely IB connection issue)"
                    )
                    consecutive_errors += 1
                    self._write_heartbeat()

                    if not self.dry_run:
                        logger.info("Attempting reconnection after CancelledError...")
                        try:
                            self.disconnect()
                        except Exception as e:
                            # P2-11 FIX: Log disconnect failures at DEBUG
                            logger.debug(f"Disconnect after CancelledError failed: {e}")
                        time.sleep(5)
                        # Connection will be retried in next loop iteration

                    time.sleep(IBKR_ERROR_SLEEP)

                except Exception as e:
                    # Catch ALL other exceptions to prevent daemon crash
                    consecutive_errors += 1
                    logger.error(f"Error in main loop (#{consecutive_errors}): {e}")

                    # Log traceback for debugging
                    import traceback

                    logger.error(traceback.format_exc())

                    # Write heartbeat to show we're still alive
                    self._write_heartbeat()

                    # Check if too many consecutive errors
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        logger.critical(
                            f"CRITICAL: {MAX_CONSECUTIVE_ERRORS} consecutive errors! "
                            f"Pausing for 5 minutes to prevent resource exhaustion."
                        )
                        # Long pause to allow IB Gateway to stabilize
                        time.sleep(300)
                        consecutive_errors = 0  # Reset after pause
                        # Try to reconnect fresh
                        if not self.dry_run:
                            try:
                                self.disconnect()
                            except Exception as e:
                                # P2-11 FIX: Log disconnect failures at DEBUG
                                logger.debug(
                                    f"Disconnect during error recovery failed: {e}"
                                )
                            time.sleep(5)
                    else:
                        # Short pause before retry
                        time.sleep(IBKR_ERROR_SLEEP)

        except KeyboardInterrupt:
            logger.info("\nShutting down...")
        finally:
            self._save_state()
            if not self.dry_run:
                self.disconnect()

    # =========================================================================
    # CLI COMMANDS
    # =========================================================================

    def show_status(self):
        """Show current status."""
        print("\n" + "=" * 60)
        print("IBKR LIVE TRADER - Status")
        print("=" * 60)

        connected = self.is_connected()
        print(f"\nConnection: {'Connected' if connected else 'Disconnected'}")

        if connected:
            account = self.connector.get_account_summary()
            if account:
                print(f"\nAccount: {account.account_id}")
                print(f"  Equity: ${account.net_liquidation:,.2f}")

        print(f"\nPositions: {len(self.positions)}")
        for symbol, pos in self.positions.items():
            current_price, _ = (
                self._get_current_price(symbol) if connected else (None, "N/A")
            )

            if current_price is not None and pos.direction == "long":
                pnl = (current_price - pos.entry_price) * pos.remaining_shares
                pnl_pct = (current_price - pos.entry_price) / pos.entry_price * 100
            elif current_price is not None:
                pnl = (pos.entry_price - current_price) * pos.remaining_shares
                pnl_pct = (pos.entry_price - current_price) / pos.entry_price * 100
            else:
                pnl = 0
                pnl_pct = 0

            print(
                f"  {symbol}: {pos.remaining_shares:.0f} shares @ ${pos.entry_price:.2f}"
            )
            print(
                f"    State: {pos.state}, Stop: ${pos.current_stop:.2f}, P&L: ${pnl:+.2f} ({pnl_pct:+.1f}%)"
            )

        print(f"\nCompleted Trades: {len(self.trades)}")
        if self.trades:
            total_pnl = sum(t.net_pnl for t in self.trades)
            win_rate = (
                self.state.winning_trades / self.state.total_trades * 100
                if self.state.total_trades > 0
                else 0
            )
            print(f"  Total P&L: ${total_pnl:+.2f}")
            print(f"  Win Rate: {win_rate:.1f}%")

        # V3 Comparison (if enabled)
        if IBKR_COMPARE_WITH_V3:
            comparison = self._calculate_v3_comparison()
            if comparison.get("trades_with_v3_comparison", 0) > 0:
                print("\nV3 Comparison:")
                print(
                    f"  Trades with comparison: {comparison['trades_with_v3_comparison']}"
                )
                print(
                    f"  Avg Entry Slippage: {comparison['avg_entry_slippage_pct']:+.3f}%"
                )

        print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="IBKR Live Trader")
    parser.add_argument("--status", action="store_true", help="Show status")
    parser.add_argument("--dry-run", action="store_true", help="Log without executing")
    parser.add_argument("--scan-only", action="store_true", help="Only scan signals")
    parser.add_argument(
        "--scan-interval", type=int, default=None, help="Scan interval seconds"
    )
    parser.add_argument(
        "--trailing-interval", type=int, default=None, help="Trailing update interval"
    )
    parser.add_argument("--host", type=str, default=None, help="IBKR host")
    parser.add_argument("--port", type=int, default=None, help="IBKR port")
    parser.add_argument("--client-id", type=int, default=None, help="IB client ID")

    args = parser.parse_args()

    # Validate CLI arguments
    if args.port is not None and not (1 <= args.port <= 65535):
        parser.error(f"Port must be between 1 and 65535, got {args.port}")
    if args.scan_interval is not None and args.scan_interval < 10:
        parser.error(
            f"Scan interval must be at least 10 seconds, got {args.scan_interval}"
        )
    if args.trailing_interval is not None and args.trailing_interval < 5:
        parser.error(
            f"Trailing interval must be at least 5 seconds, got {args.trailing_interval}"
        )
    if args.client_id is not None and not (1 <= args.client_id <= 32):
        parser.error(f"Client ID must be between 1 and 32, got {args.client_id}")

    Path("logs").mkdir(exist_ok=True)

    trader = IBKRLiveTrader(
        host=args.host,
        port=args.port,
        client_id=args.client_id,
        scan_interval=args.scan_interval,
        trailing_interval=args.trailing_interval,
        dry_run=args.dry_run,
        scan_only=args.scan_only,
    )

    if args.status:
        trader._load_state()
        if not args.dry_run:
            trader.connect()
        trader.show_status()
        if not args.dry_run:
            trader.disconnect()
    else:
        trader.run()


if __name__ == "__main__":
    main()
