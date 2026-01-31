#!/usr/bin/env python3
"""
IBKR Independent Live Trader
============================
Independent trading system using IBKR Gateway for HYBRID portfolio strategy.
NOT a mirror - generates its own signals using IB historical data.

Architecture:
    ┌─────────────────────────────────────────────────────────────┐
    │                  paper_trader_ib_live.py                     │
    ├─────────────────────────────────────────────────────────────┤
    │  1. Signal Generation (IB historical data + UnifiedScorer)  │
    │  2. Entry: Bracket Order (MARKET + SL + TP)                  │
    │  3. Trailing: Modify SL order cada 60s                       │
    │  4. Partial Exit A1: Close 50% crypto at +1.5%               │
    │  5. State Machine: PENDING → OPEN → PARTIAL → CLOSED         │
    └─────────────────────────────────────────────────────────────┘

Features:
- HYBRID portfolio strategy (CARVER for stocks, SMART for crypto)
- IB market data only (no Yahoo fallback during trading)
- Bracket orders with SL + TP managed in IB Gateway
- ATR-based trailing stops (modified via modify_order)
- Partial exits for crypto (A1: 50% at +1.5%)
- Comparison tracking: records V3 prices for post-analysis

Usage:
    python paper_trader_ib_live.py              # Run live daemon
    python paper_trader_ib_live.py --status     # Show positions and stats
    python paper_trader_ib_live.py --dry-run    # Log actions without orders
    python paper_trader_ib_live.py --scan-only  # Only scan signals, no trades
"""

import argparse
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
from src.config import get_config
from src.signals.unified_scorer import UnifiedSignalScorer

# Load configuration from config.yaml
_cfg = get_config()
_ibkr_cfg = _cfg._raw.get("ibkr_live", {})

# IBKR Live settings from config (ibkr_live section)
IBKR_CLIENT_ID = _ibkr_cfg.get("client_id", 11)  # Unique client ID for IB live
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

# HYBRID portfolio score threshold (for stocks in HYBRID strategy)
_hybrid_entry = _cfg._raw.get("entry", {}).get("hybrid", {})
HYBRID_MIN_SCORE = _hybrid_entry.get("min_score", 40)

# Minimum bars for signal generation (from indicators config)
_indicators_cfg = _cfg._raw.get("indicators", {})
MIN_BARS_REQUIRED = _indicators_cfg.get("min_trend_bars", 50)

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
    Independent IBKR trader using HYBRID portfolio strategy.

    Key differences from IBKRHybridMirror:
    - Generates own signals (no V3 state reading)
    - Uses bracket orders (entry + SL + TP)
    - Manages trailing stops via modify_order
    - Implements partial exits (A1)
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
        Initialize the IB Live trader.

        Args:
            host: IBKR Gateway host
            port: IBKR Gateway port
            client_id: IB client ID (default 11, different from mirror)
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

        self.connector: IBKRConnector | None = None
        self.order_manager: OrderManager | None = None
        self.scorer = UnifiedSignalScorer()

        # State
        self.state = IBLiveState()
        self.positions: dict[str, IBPosition] = {}
        self.trades: list[CompletedTrade] = []

        # Watchlist
        self.watchlist: list[str] = []
        self._watchlist_mtime: float = (
            0  # File modification time for cache invalidation
        )

        # Caches for performance
        self._contract_cache: dict[str, Any] = {}  # symbol -> qualified contract
        self._ib_contract_cache: dict[
            str, dict
        ] = {}  # symbol -> IB contract params (from reconciliation)
        self._historical_cache: dict[
            str, tuple[datetime, pd.DataFrame]
        ] = {}  # symbol -> (timestamp, df)
        self._historical_cache_ttl: int = 300  # 5 min cache TTL

        # Timing
        self.last_scan_time: datetime | None = None
        self.last_trailing_time: datetime | None = None

        logger.info("IBKRLiveTrader initialized")
        logger.info(f"  Host: {self.host}:{self.port}")
        logger.info(f"  Client ID: {self.client_id}")
        logger.info(f"  Scan interval: {self.scan_interval}s")
        logger.info(f"  Trailing interval: {self.trailing_interval}s")
        logger.info(f"  Dry run: {self.dry_run}")
        logger.info(f"  Scan only: {self.scan_only}")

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
        """Disconnect from IB Gateway."""
        if self.connector:
            self.connector.disconnect()
            logger.info("Disconnected from IB Gateway")

    def is_connected(self) -> bool:
        """Check if connected to IB."""
        return self.connector and self.connector.is_connected()

    # =========================================================================
    # WATCHLIST LOADING
    # =========================================================================

    def _load_watchlist(self) -> list[str]:
        """
        Load validated watchlist for signal scanning.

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

            # Get validated symbols suitable for HYBRID
            symbols = []
            for sym_data in data.get("symbols", []):
                symbol = sym_data.get("symbol", "")
                # Check per_portfolio for HYBRID (supports both bool and dict formats)
                per_portfolio = sym_data.get("per_portfolio", {})
                hybrid_flag = per_portfolio.get("HYBRID", False)
                # Support boolean format: {"HYBRID": true}
                # And dict format: {"HYBRID": {"valid": true}}
                if isinstance(hybrid_flag, bool):
                    is_hybrid_valid = hybrid_flag
                elif isinstance(hybrid_flag, dict):
                    is_hybrid_valid = hybrid_flag.get("valid", False)
                else:
                    is_hybrid_valid = False
                if is_hybrid_valid:
                    symbols.append(symbol)

            # Update cache
            self._watchlist_mtime = current_mtime
            self.watchlist = symbols

            logger.info(f"Loaded {len(symbols)} HYBRID-validated symbols")
            return symbols

        except Exception as e:
            logger.error(f"Error loading watchlist: {e}")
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
        """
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

    def _get_historical_data(
        self, symbol: str, duration: str = "60 D", bar_size: str = "1 day"
    ) -> Any | None:
        """
        Get historical data from IB for signal generation.

        Uses TTL-based caching to avoid redundant API calls within same scan cycle.

        Args:
            symbol: Yahoo-style symbol
            duration: IB duration string (e.g., '60 D', '1 Y')
            bar_size: IB bar size (e.g., '1 day', '1 hour', '5 mins')

        Returns:
            DataFrame with OHLCV data (columns: Open, High, Low, Close, Volume, DatetimeIndex)
            Returns None on error
        """
        if not self.connector:
            return None

        # Check cache first
        cache_key = f"{symbol}_{duration}_{bar_size}"
        if cache_key in self._historical_cache:
            cached_time, cached_df = self._historical_cache[cache_key]
            age_seconds = (datetime.now() - cached_time).total_seconds()
            if age_seconds < self._historical_cache_ttl:
                logger.debug(
                    f"Using cached historical data for {symbol} ({age_seconds:.0f}s old)"
                )
                return cached_df

        parsed = self._ib_contract_cache.get(symbol) or self._parse_symbol(symbol)

        # Crypto needs use_rth=False for 24/7 trading
        use_rth = not self._is_crypto(symbol)

        try:
            # Call connector with correct parameter names
            bars = self.connector.get_historical_data(
                symbol=parsed["symbol"],
                duration=duration,
                bar_size=bar_size,
                security_type=parsed["sec_type"],
                exchange=parsed["exchange"],
                currency=parsed["currency"],
                use_rth=use_rth,
            )

            if not bars:
                # Silent skip if no IBKR data (likely no subscription)
                # This is expected for symbols without market data subscriptions
                logger.info(
                    f"{symbol}: No IBKR data available (skipping - check subscriptions if needed)"
                )
                return None

            # Convert List[Dict] to DataFrame for UnifiedScorer
            # NOTE: UnifiedScorer expects lowercase columns (open, high, low, close, volume)
            df = pd.DataFrame(bars)

            # Convert time column to DatetimeIndex
            df["time"] = pd.to_datetime(df["time"])
            df = df.set_index("time")
            df.index.name = None

            # Ensure required columns exist (lowercase for UnifiedScorer)
            required_cols = ["open", "high", "low", "close", "volume"]
            if not all(col in df.columns for col in required_cols):
                logger.error(
                    f"Missing required columns for {symbol}: {df.columns.tolist()}"
                )
                return None

            logger.debug(f"Historical data for {symbol}: {len(df)} bars")

            # Update cache
            self._historical_cache[cache_key] = (datetime.now(), df)

            return df

        except Exception as e:
            # Differentiate between subscription errors (info) vs real errors (error)
            error_str = str(e).lower()
            if (
                "no market data" in error_str
                or "no security definition" in error_str
                or "162" in error_str
                or "200" in error_str
            ):
                # Subscription error - expected without market data subscriptions
                logger.info(
                    f"{symbol}: IBKR data not available (no subscription) - skipping"
                )
            else:
                # Real error - unexpected
                logger.error(f"Error getting historical data for {symbol}: {e}")
            return None

    # =========================================================================
    # SIGNAL GENERATION
    # =========================================================================

    def _generate_signal(self, symbol: str) -> dict | None:
        """
        Generate trading signal using IB historical data.

        Returns signal dict with: score, quality, direction, atr, entry_price
        Returns None if no valid signal
        """
        try:
            # Get historical data (use 4H for crypto, daily for stocks)
            if self._is_crypto(symbol):
                df = self._get_historical_data(symbol, "30 D", "4 hours")
            else:
                df = self._get_historical_data(symbol, "60 D", "1 day")

            if df is None or len(df) < MIN_BARS_REQUIRED:
                logger.debug(
                    f"Insufficient data for {symbol}: {len(df) if df is not None else 0} < {MIN_BARS_REQUIRED}"
                )
                return None

            # Generate signal using UnifiedScorer
            signal = self.scorer.generate_signal(df, symbol)

            if not signal:
                return None

            # Apply HYBRID filters based on asset type (C6 FIX: use config thresholds)
            if self._is_crypto(symbol):
                # SMART rules for crypto (use crypto-specific threshold from config)
                if abs(signal.score) < CRYPTO_MIN_SCORE:
                    logger.debug(
                        f"{symbol}: score {signal.score} < {CRYPTO_MIN_SCORE} (crypto threshold)"
                    )
                    return None
                if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                    return None
            else:
                # CARVER rules for stocks (use HYBRID threshold from config)
                if abs(signal.score) < HYBRID_MIN_SCORE:
                    logger.debug(
                        f"{symbol}: score {signal.score} < {HYBRID_MIN_SCORE} (stock threshold)"
                    )
                    return None
                if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                    return None

            # Check efficiency ratio (C6 FIX: use crypto-specific ER from config)
            if hasattr(signal, "efficiency_ratio"):
                min_er = (
                    CRYPTO_MIN_ER if self._is_crypto(symbol) else MIN_EFFICIENCY_RATIO
                )
                if signal.efficiency_ratio < min_er:
                    logger.debug(
                        f"{symbol}: ER {signal.efficiency_ratio:.2f} < {min_er}"
                    )
                    return None

            # Get current price (with historical fallback)
            current_price, price_source = self._get_current_price(symbol)
            if current_price is None:
                # Fallback: use last close from historical data
                if df is not None and len(df) > 0 and "close" in df.columns:
                    current_price = float(df["close"].iloc[-1])
                    price_source = "HIST_CLOSE"
                    logger.info(
                        f"{symbol}: Using historical close {current_price:.2f} (no real-time data)"
                    )
                else:
                    logger.warning(f"No price available for {symbol}")
                    return None

            # Calculate ATR-based stops
            atr = (
                signal.atr
                if hasattr(signal, "atr")
                else (df["high"] - df["low"]).rolling(14).mean().iloc[-1]
            )
            # Design Note: Initial stop uses fixed 2.0x ATR (same as paper_trader_v3.py)
            # while trailing uses _get_atr_multiplier() which varies by asset type.
            # This ensures consistent R:R ratio (1:1.5) across all trades.
            # The trailing multiplier (1.5/2.0/2.5 for stock/crypto/leveraged) only
            # applies after breakeven to protect profits, not for initial risk.

            direction = "long" if signal.score > 0 else "short"

            if direction == "long":
                stop = current_price - (2.0 * atr)  # Initial stop at 2x ATR
                target = current_price + (3.0 * atr)  # Target at 3x ATR (R:R = 1.5:1)
            else:
                stop = current_price + (2.0 * atr)
                target = current_price - (3.0 * atr)

            # Round prices to minimum tick (0.01 for US stocks)
            stop = round(stop, 2)
            target = round(target, 2)

            # Check R:R ratio
            risk = abs(current_price - stop)
            reward = abs(target - current_price)
            rr = reward / risk if risk > 0 else 0

            # C6 FIX: Use crypto-specific R:R threshold from config
            min_rr = CRYPTO_MIN_RR if self._is_crypto(symbol) else MIN_RISK_REWARD
            if rr < min_rr:
                logger.debug(f"{symbol}: R:R {rr:.2f} < {min_rr}")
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
            }

        except Exception as e:
            logger.error(f"Error generating signal for {symbol}: {e}")
            return None

    def _scan_signals(self) -> list[dict]:
        """
        Scan watchlist for trading signals.

        Returns list of valid signals sorted by score.
        Only trades symbols with IBKR data available (no Yahoo fallback).
        """
        logger.info("=" * 60)
        logger.info("SCANNING FOR SIGNALS (IBKR data only)")
        logger.info("=" * 60)

        signals = []
        symbols_with_data = 0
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
                symbols_with_data += 1
                logger.info(
                    f"  ✅ {symbol}: {signal['direction'].upper()} "
                    f"score={signal['score']:.1f} Q={signal['quality']}"
                )
            else:
                symbols_skipped += 1
                # No data or no signal - already logged in _generate_signal

        # Sort by absolute score
        signals.sort(key=lambda x: abs(x["score"]), reverse=True)

        # Summary
        logger.info("=" * 60)
        logger.info("SCAN SUMMARY:")
        logger.info(f"  Total watchlist: {len(self.watchlist)} symbols")
        logger.info(f"  Already in position: {symbols_in_position}")
        logger.info(f"  IBKR data available: {symbols_with_data}")
        logger.info(f"  No data/skipped: {symbols_skipped}")
        logger.info(f"  Valid signals: {len(signals)}")
        logger.info("=" * 60)

        return signals

    # =========================================================================
    # POSITION SIZING
    # =========================================================================

    def _calculate_position_size(self, signal: dict) -> int:
        """
        Calculate position size based on VIRTUAL equity ($10,000 like V3).

        Uses CARVER volatility targeting for stocks, SMART sizing for crypto.
        Position sizes match V3 HYBRID for fair comparison.
        """
        # Use virtual equity (matches V3's $10,000)
        # This ensures we don't use the full IB paper account ($1M)
        equity = IBKR_INITIAL_EQUITY

        entry_price = signal["entry_price"]
        atr = signal["atr"]
        symbol = signal["symbol"]

        # CARVER: Risk 1% of equity per trade
        # Position size = (equity * risk_pct) / (ATR * multiplier)
        risk_pct = 0.01  # 1% risk
        atr_mult = self._get_atr_multiplier(symbol)

        # Calculate position value
        risk_per_share = atr * atr_mult
        if risk_per_share <= 0:
            return 0

        position_value = (equity * risk_pct) / risk_per_share * entry_price

        # Cap at 20% of equity (like V3)
        max_position_value = equity * 0.20
        position_value = min(position_value, max_position_value)

        shares = int(position_value / entry_price)

        logger.info(
            f"Position size for {symbol}: {shares} shares "
            f"(${position_value:.0f}, {position_value/equity*100:.1f}% of ${equity:,.0f} virtual equity)"
        )

        return max(1, shares)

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
            order_request = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.MARKET,
                stop_loss=signal["stop_loss"],
                take_profit=signal["target"],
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

        Called every trailing_interval seconds.
        """
        if not self.positions:
            return

        logger.debug(f"Updating trailing stops for {len(self.positions)} positions...")

        for symbol, position in list(self.positions.items()):
            if position.state != PositionState.OPEN.value:
                continue

            current_price, _ = self._get_current_price(symbol)
            if current_price is None:
                continue

            atr_mult = self._get_atr_multiplier(symbol)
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

                # C2 FIX: Guard against division by zero (already checked above for long)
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

    def _log_decision(
        self, decision_type: str, symbol: str, signal: dict, extra: Any = None
    ):
        """Log trading decision to JSONL file."""
        try:
            IB_LIVE_DECISIONS_FILE.parent.mkdir(parents=True, exist_ok=True)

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

    def _write_heartbeat(self):
        """Write heartbeat file."""
        try:
            heartbeat = {
                "daemon": "paper_trader_ib_live",
                "status": "running",
                "timestamp": datetime.now().isoformat(),
                "connected": self.is_connected(),
                "positions": len(self.positions),
                "trades": len(self.trades),
                "dry_run": self.dry_run,
                "scan_only": self.scan_only,
            }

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
        """Main daemon loop."""
        logger.info("=" * 60)
        logger.info("IBKR LIVE TRADER - Starting")
        logger.info("=" * 60)
        logger.info("Data source: IBKR ONLY (no Yahoo fallback)")
        logger.info(f"Scan interval: {self.scan_interval}s")
        logger.info(f"Trailing interval: {self.trailing_interval}s")
        logger.info(f"Max positions: {IBKR_MAX_POSITIONS}")
        logger.info(f"Dry run: {self.dry_run}")
        logger.info(f"Scan only: {self.scan_only}")
        logger.info("Note: Symbols without IBKR data subscriptions will be skipped")
        logger.info("Press Ctrl+C to stop")
        logger.info("=" * 60)

        # Connect to IB (H2-IB FIX: Add max retry limit to prevent infinite loop)
        MAX_INITIAL_CONNECT_RETRIES = 20  # Give up after ~10 minutes of retrying
        if not self.dry_run:
            import random

            retry_count = 0
            base_client_id = self.client_id

            while not self.connect():
                retry_count += 1

                # H2-IB FIX: Fail after max retries instead of infinite loop
                if retry_count >= MAX_INITIAL_CONNECT_RETRIES:
                    logger.error(
                        f"Failed to connect after {MAX_INITIAL_CONNECT_RETRIES} attempts. Exiting."
                    )
                    logger.error(
                        "Check that IB Gateway/TWS is running and accepting connections."
                    )
                    raise RuntimeError(
                        f"Could not connect to IB after {MAX_INITIAL_CONNECT_RETRIES} attempts"
                    )

                # Write heartbeat even during retry (so watchdog knows we're alive)
                self._write_heartbeat()

                # After 3 failed attempts, try random client_id to avoid conflicts
                if retry_count >= 3:
                    # Use random client_id between 20-100 (avoid low numbers that might be in use)
                    self.client_id = random.randint(20, 100)
                    logger.warning(
                        f"Persistent connection issues, trying random client_id={self.client_id}"
                    )

                wait_time = min(
                    60, 15 + (retry_count % 4) * 10
                )  # 15s, 25s, 35s, 45s cycle
                logger.warning(
                    f"Could not connect to IB (attempt {retry_count}/{MAX_INITIAL_CONNECT_RETRIES}), retrying in {wait_time}s..."
                )
                if retry_count <= 3:
                    logger.warning(
                        "Tip: Check if IB Gateway is running, or restart Gateway to clear zombie connections"
                    )
                time.sleep(wait_time)

            logger.info(
                f"✅ Successfully connected to IB (client_id={self.client_id}) after {retry_count + 1} attempt(s)"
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

        try:
            while True:
                self._write_heartbeat()

                # Check circuit breakers
                if not self._check_circuit_breakers():
                    time.sleep(IBKR_ERROR_SLEEP)
                    continue

                # Ensure connected (with retry if needed)
                if not self.dry_run and not self.is_connected():
                    logger.warning("Disconnected during execution, reconnecting...")
                    reconnect_attempts = 0
                    while not self.connect() and reconnect_attempts < 10:
                        reconnect_attempts += 1
                        # Write heartbeat during reconnect attempts
                        self._write_heartbeat()
                        wait = min(30, reconnect_attempts * 5)
                        logger.warning(
                            f"Reconnect attempt {reconnect_attempts}/10 failed, waiting {wait}s..."
                        )
                        time.sleep(wait)

                    if not self.is_connected():
                        logger.error(
                            "Failed to reconnect after 10 attempts, skipping this cycle"
                        )
                        # Still write heartbeat to show we're alive even if not connected
                        self._write_heartbeat()
                        time.sleep(IBKR_ERROR_SLEEP)
                        continue

                    logger.info("✅ Reconnected successfully")

                now = datetime.now()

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
                    or (now - self.last_scan_time).total_seconds() >= self.scan_interval
                ):
                    signals = self._scan_signals()
                    self.last_scan_time = now
                    self.state.last_scan_time = now.isoformat()

                    # Enter new positions if capacity
                    if not self.scan_only:
                        available_slots = IBKR_MAX_POSITIONS - len(self.positions)
                        for signal in signals[:available_slots]:
                            self._enter_position(signal)

                # Sleep for trailing interval (smaller loop)
                time.sleep(self.trailing_interval)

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
