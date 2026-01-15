#!/usr/bin/env python3
"""
IBKR HYBRID Mirror Trader
==========================
Mirrors the HYBRID portfolio from paper_trader_v3.py to Interactive Brokers.
Runs in parallel with V3 to compare simulated vs real execution.

Features:
- Reads V3 HYBRID portfolio state (stocks only, no crypto)
- Mirrors entries/exits with market orders on IBKR
- Tracks slippage, commissions, and latency for comparison
- Proportional position sizing based on IBKR account equity

Usage:
    python paper_trader_ib.py              # Run mirror daemon
    python paper_trader_ib.py --status     # Show IBKR status
    python paper_trader_ib.py --comparison # Show V3 vs IBKR comparison
    python paper_trader_ib.py --dry-run    # Log actions without executing
"""

import json
import logging
import math
import os
import shutil
import sys
import time
import argparse
from contextlib import nullcontext
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field, asdict

# Try to import filelock for atomic state writes
try:
    import filelock
    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False

# Load .env
env_path = Path(__file__).parent / '.env'
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                key, val = line.split('=', 1)
                val = val.strip().strip('"').strip("'")
                if key not in os.environ:
                    os.environ[key] = val

sys.path.insert(0, str(Path(__file__).parent))

from ibkr.connector import IBKRConnector, IB_ASYNC_AVAILABLE
from ibkr.orders import OrderManager, OrderRequest, OrderType
from src.config import get_config

# Load configuration from config.yaml
_cfg = get_config()
_ibkr_cfg = _cfg._raw.get('ibkr_mirror', {})

# IBKR Mirror settings from config
IBKR_CLIENT_ID = _ibkr_cfg.get('client_id', 10)
IBKR_SYNC_INTERVAL = _ibkr_cfg.get('sync_interval', 10)
IBKR_V3_EQUITY_BASE = _ibkr_cfg.get('v3_equity_base', 10000)
IBKR_MAX_POSITIONS = _ibkr_cfg.get('max_positions', 5)
IBKR_CONNECT_TIMEOUT = _ibkr_cfg.get('connect_timeout', 15)
IBKR_ORDER_FILL_TIMEOUT = _ibkr_cfg.get('order_fill_timeout', 30)
IBKR_ERROR_SLEEP = _ibkr_cfg.get('error_sleep_seconds', 30)
IBKR_FILE_LOCK_TIMEOUT = _ibkr_cfg.get('file_lock_timeout', 10)
IBKR_ORDER_MAX_RETRIES = _ibkr_cfg.get('order_max_retries', 3)
IBKR_ORDER_BACKOFF_BASE = _ibkr_cfg.get('order_backoff_base', 2)

# IBKR connection settings (from data_source section)
_ds_cfg = _cfg._raw.get('data_source', {}).get('ibkr', {})
IBKR_DEFAULT_HOST = _ds_cfg.get('host', '127.0.0.1')
IBKR_DEFAULT_PORT = _ds_cfg.get('port', 4002)

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('logs/paper_trader_ib.log')
    ]
)
logger = logging.getLogger(__name__)

# File paths
V3_STATE_FILE = Path(__file__).parent / 'data' / 'paper_trading_v3.json'
IBKR_STATE_FILE = Path(__file__).parent / 'data' / 'paper_trading_ibkr.json'
HEARTBEAT_FILE = Path(__file__).parent / 'data' / 'heartbeat_ibkr.json'
STOP_TRADING_FILE = Path(__file__).parent / 'STOP_TRADING'

# Alias for backwards compatibility (now uses IBKR_V3_EQUITY_BASE from config)
V3_EQUITY = IBKR_V3_EQUITY_BASE


@dataclass
class PositionMapping:
    """Maps a V3 position to its IBKR counterpart."""
    symbol: str
    direction: str
    v3_shares: float
    ib_shares: int
    v3_entry_price: float
    ib_entry_price: float
    entry_slippage_pct: float
    v3_entry_time: str
    ib_entry_time: str
    ib_order_id: int
    v3_stop_loss: float = 0.0
    v3_target: float = 0.0
    price_source: str = ""  # 'IB_REALTIME', 'IB_DELAYED', or 'V3_ENTRY'
    entry_latency_ms: float = 0.0  # Time from order submit to fill


@dataclass
class TradeComparison:
    """Records comparison data for a completed trade."""
    symbol: str
    direction: str
    # Entry
    v3_entry_price: float
    ib_entry_price: float
    entry_slippage_pct: float
    entry_latency_ms: float
    # Exit
    v3_exit_price: float
    ib_exit_price: float
    exit_slippage_pct: float
    exit_latency_ms: float
    # Fees
    v3_commission: float
    ib_commission: float
    # P&L
    v3_pnl: float
    ib_pnl: float
    # Metadata
    entry_time: str
    exit_time: str
    exit_reason: str = ""


@dataclass
class IBKRMirrorState:
    """Persistent state for the IBKR mirror trader."""
    account_id: str = ""
    positions: Dict[str, dict] = field(default_factory=dict)
    trades: List[dict] = field(default_factory=list)
    comparison_stats: Dict[str, float] = field(default_factory=dict)
    last_sync: str = ""
    # FIX: Persist prev_v3_positions to survive restarts
    prev_v3_positions: Dict[str, dict] = field(default_factory=dict)


class IBKRHybridMirror:
    """
    Mirrors V3 HYBRID portfolio (stocks only) to IBKR.
    Uses market orders for measuring real slippage.
    """

    def __init__(
        self,
        host: str = None,
        port: int = None,
        client_id: int = None,
        sync_interval: int = None,
        dry_run: bool = False
    ):
        """
        Initialize the IBKR HYBRID mirror.

        Args:
            host: IBKR Gateway host (from config.yaml)
            port: IBKR Gateway port (from config.yaml)
            client_id: IB client ID (from config.yaml)
            sync_interval: Seconds between V3 state checks (from config.yaml)
            dry_run: If True, log actions without executing orders
        """
        self.host = host or os.environ.get('IB_HOST', IBKR_DEFAULT_HOST)
        self.port = port or int(os.environ.get('IB_PORT', str(IBKR_DEFAULT_PORT)))
        self.client_id = client_id if client_id is not None else IBKR_CLIENT_ID
        self.sync_interval = sync_interval if sync_interval is not None else IBKR_SYNC_INTERVAL
        self.dry_run = dry_run

        self.connector: Optional[IBKRConnector] = None
        self.order_manager: Optional[OrderManager] = None

        # State
        self.state = IBKRMirrorState()
        self.positions: Dict[str, PositionMapping] = {}
        self.trades: List[TradeComparison] = []

        # Previous V3 snapshot for change detection
        self.prev_v3_positions: Dict[str, dict] = {}

        logger.info(f"IBKRHybridMirror initialized")
        logger.info(f"  Host: {self.host}:{self.port}")
        logger.info(f"  Client ID: {self.client_id}")
        logger.info(f"  Sync interval: {self.sync_interval}s")
        logger.info(f"  Dry run: {self.dry_run}")

    # =========================================================================
    # CONNECTION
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
                timeout=IBKR_CONNECT_TIMEOUT
            )

            if not self.connector.connect():
                logger.error("Could not connect to IB Gateway")
                return False

            # Initialize order manager
            self.order_manager = OrderManager(
                self.connector.ib,
                self.connector.account_id
            )

            self.state.account_id = self.connector.account_id
            logger.info(f"Connected to IB Gateway")
            logger.info(f"  Account: {self.connector.account_id}")
            logger.info(f"  Type: {self.connector.account_type}")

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
    # V3 STATE READING
    # =========================================================================

    def _read_v3_state(self) -> Optional[dict]:
        """Read V3 paper trading state file."""
        try:
            if not V3_STATE_FILE.exists():
                logger.warning(f"V3 state file not found: {V3_STATE_FILE}")
                return None

            with open(V3_STATE_FILE, 'r') as f:
                return json.load(f)

        except Exception as e:
            logger.error(f"Error reading V3 state: {e}")
            return None

    def _get_hybrid_stock_positions(self, v3_state: dict) -> Dict[str, dict]:
        """
        Extract HYBRID portfolio positions (stocks only).

        Returns:
            Dict mapping symbol -> position data
        """
        result = {}

        if not v3_state:
            return result

        # Get HYBRID portfolio (V3 stores at top level, NOT under 'portfolios')
        hybrid = v3_state.get('hybrid', {})
        # V3 stores positions as 'position_details' list, not 'positions' dict
        position_list = hybrid.get('position_details', [])

        for pos in position_list:
            symbol = pos.get('symbol', '')
            # Skip crypto (ends with -USD)
            if symbol.endswith('-USD'):
                continue

            result[symbol] = {
                'symbol': symbol,
                'direction': pos.get('direction', 'long'),
                'shares': pos.get('shares', 0),
                'entry_price': pos.get('entry_price', 0),
                'entry_time': pos.get('entry_time', ''),
                'stop_loss': pos.get('stop_loss', 0),
                'target': pos.get('target', 0),
                'trailing_stop': pos.get('trailing_stop', 0),
                'atr': pos.get('atr', 0)
            }

        return result

    def _get_v3_recent_trades(self, v3_state: dict) -> List[dict]:
        """Get recent trades from V3 HYBRID portfolio."""
        if not v3_state:
            return []

        hybrid = v3_state.get('hybrid', {})
        return hybrid.get('trades_history', [])

    # =========================================================================
    # CHANGE DETECTION
    # =========================================================================

    def _detect_changes(
        self,
        prev: Dict[str, dict],
        curr: Dict[str, dict]
    ) -> Tuple[List[str], List[str]]:
        """
        Detect entries and exits by comparing V3 state snapshots.

        Also detects direction changes (long→short reversals) as exit+entry.

        Returns:
            (new_entries, new_exits): Lists of symbols
        """
        prev_symbols = set(prev.keys())
        curr_symbols = set(curr.keys())

        # Basic additions/removals
        new_entries = list(curr_symbols - prev_symbols)
        new_exits = list(prev_symbols - curr_symbols)

        # Check for direction reversals (symbol exists in both but direction changed)
        common_symbols = prev_symbols & curr_symbols
        for symbol in common_symbols:
            prev_dir = prev[symbol].get('direction', 'long')
            curr_dir = curr[symbol].get('direction', 'long')
            if prev_dir != curr_dir:
                # Direction changed - treat as exit + entry
                logger.info(f"Direction reversal detected: {symbol} {prev_dir}→{curr_dir}")
                new_exits.append(symbol)
                new_entries.append(symbol)

        return new_entries, new_exits

    # =========================================================================
    # SYMBOL PARSING (European/Asian stock support)
    # =========================================================================

    def _parse_symbol(self, symbol: str) -> dict:
        """
        Parse Yahoo-style symbol to IBKR contract parameters.

        Handles:
        - US stocks (AAPL -> STK/SMART/USD)
        - European stocks (BA.L -> BA./LSE/GBP, TEF.MC -> TEF/SMART/EUR)
        - Asian stocks (9984.T -> 9984/TSEJ/JPY)

        Returns:
            dict with keys: symbol, sec_type, exchange, currency
        """
        if '.' in symbol:
            # European/Asian stock
            suffix = symbol.split('.')[-1]
            base_symbol = symbol.split('.')[0]

            # LSE symbols that need period suffix in IBKR
            # (BP, BA need "BP.", "BA." but HSBA, RIO, BARC work without)
            lse_period_symbols = {'BP', 'BA', 'RR', 'NG', 'VOD', 'BT'}
            if suffix == 'L' and base_symbol in lse_period_symbols:
                base_symbol = base_symbol + '.'

            # Exchange mapping (SMART routing for all European exchanges)
            exchange_map = {
                'L': 'SMART',    # London -> SMART routing (avoids Error 10311)
                'MC': 'SMART',   # Madrid -> SMART routing
                'PA': 'SMART',   # Paris -> SMART routing
                'MI': 'SMART',   # Milan -> SMART routing
                'DE': 'SMART',   # Germany -> SMART routing
                'AS': 'SMART',   # Amsterdam -> SMART routing
                'SW': 'SMART',   # Swiss -> SMART routing
                'HK': 'SEHK',    # Hong Kong
                'T': 'TSEJ',     # Tokyo
                'SI': 'SGX',     # Singapore
                'NS': 'NSE',     # India NSE
                'AX': 'ASX',     # Australia
                'KS': 'KSE',     # Korea
            }
            exchange = exchange_map.get(suffix, 'SMART')

            # Currency mapping
            currency_map = {
                'L': 'GBP', 'MC': 'EUR', 'PA': 'EUR', 'MI': 'EUR',
                'DE': 'EUR', 'AS': 'EUR', 'SW': 'CHF',
                'HK': 'HKD', 'T': 'JPY', 'SI': 'SGD', 'NS': 'INR',
                'AX': 'AUD', 'KS': 'KRW'
            }
            currency = currency_map.get(suffix, 'USD')

            return {
                'symbol': base_symbol,
                'sec_type': 'STK',
                'exchange': exchange,
                'currency': currency
            }
        else:
            # US stock
            return {
                'symbol': symbol,
                'sec_type': 'STK',
                'exchange': 'SMART',
                'currency': 'USD'
            }

    # =========================================================================
    # POSITION SIZING
    # =========================================================================

    def _calculate_ib_shares(self, v3_position: dict, current_price: float) -> int:
        """
        Calculate IBKR shares proportional to account equity.

        V3 uses $10,000 equity. We scale proportionally to IBKR equity.
        """
        if not self.connector:
            return 0

        # Get IBKR account equity
        account_info = self.connector.get_account_summary()
        if not account_info:
            logger.error("Could not get IBKR account info")
            return 0

        ib_equity = account_info.net_liquidation

        # Calculate V3 position value as % of V3 equity
        v3_value = v3_position['shares'] * v3_position['entry_price']
        v3_pct = v3_value / V3_EQUITY

        # Apply same percentage to IBKR equity
        ib_value = ib_equity * v3_pct
        ib_shares = int(ib_value / current_price)

        logger.info(f"Position sizing: V3={v3_position['shares']:.2f} shares "
                   f"(${v3_value:.0f}, {v3_pct*100:.1f}%), "
                   f"IBKR={ib_shares} shares (${ib_value:.0f})")

        return max(1, ib_shares)  # Minimum 1 share

    # =========================================================================
    # MARKET DATA WITH FALLBACK
    # =========================================================================

    def _get_price_with_fallback(
        self,
        symbol: str,
        ib_symbol: str,
        sec_type: str,
        exchange: str,
        currency: str,
        v3_entry_price: float
    ) -> Tuple[float, str]:
        """
        Get current price with fallback chain: IB Real-time → IB Delayed → V3 entry_price.

        This is the key differentiator vs V3 - we test actual IB platform communication,
        delays, and data quality.

        Args:
            symbol: Yahoo-style symbol (for logging)
            ib_symbol: IBKR symbol
            sec_type: Security type (STK, CRYPTO, etc.)
            exchange: Exchange (SMART, LSE, etc.)
            currency: Currency (USD, EUR, GBP, etc.)
            v3_entry_price: Fallback price from V3 position

        Returns:
            Tuple of (price, source) where source is 'IB_REALTIME', 'IB_DELAYED', or 'V3_ENTRY'
        """
        if not self.connector or not self.connector.ib:
            logger.warning(f"No IB connection for {symbol}, using V3 entry price")
            return v3_entry_price, 'V3_ENTRY'

        ib = self.connector.ib

        try:
            # Create contract
            contract = self.connector.create_contract(ib_symbol, sec_type, exchange, currency)

            # Helper to check if value is valid (not nan, not None, > 0)
            def is_valid_price(val):
                return val is not None and not math.isnan(val) and val > 0

            # ─────────────────────────────────────────────────────────────
            # STEP 1: Try real-time market data (Type 1)
            # ─────────────────────────────────────────────────────────────
            ib.reqMarketDataType(1)  # 1 = real-time
            ticker = ib.reqMktData(contract, '', False, False)
            ib.sleep(3)  # Wait for data

            # Check if we got valid data (handle nan values from IB)
            price = None
            if is_valid_price(ticker.last):
                price = ticker.last
            elif is_valid_price(ticker.close):
                price = ticker.close
            elif is_valid_price(ticker.bid) and is_valid_price(ticker.ask):
                price = (ticker.bid + ticker.ask) / 2  # Mid price

            ib.cancelMktData(contract)

            if price and price > 0:
                logger.info(f"  IB REAL-TIME: {symbol} @ ${price:.2f}")
                return price, 'IB_REALTIME'

            # ─────────────────────────────────────────────────────────────
            # STEP 2: Try delayed market data (Type 3)
            # ─────────────────────────────────────────────────────────────
            logger.info(f"  Real-time unavailable for {symbol}, trying delayed...")
            ib.reqMarketDataType(3)  # 3 = delayed
            ticker = ib.reqMktData(contract, '', False, False)
            ib.sleep(5)  # Delayed data may take longer

            price = None
            if is_valid_price(ticker.last):
                price = ticker.last
            elif is_valid_price(ticker.close):
                price = ticker.close
            elif is_valid_price(ticker.bid) and is_valid_price(ticker.ask):
                price = (ticker.bid + ticker.ask) / 2

            ib.cancelMktData(contract)

            if price and price > 0:
                logger.info(f"  IB DELAYED: {symbol} @ ${price:.2f}")
                return price, 'IB_DELAYED'

            # ─────────────────────────────────────────────────────────────
            # STEP 3: Fall back to V3 entry price
            # ─────────────────────────────────────────────────────────────
            logger.warning(f"  No IB data for {symbol}, using V3 entry price ${v3_entry_price:.2f}")
            return v3_entry_price, 'V3_ENTRY'

        except Exception as e:
            logger.error(f"  Error getting IB price for {symbol}: {e}")
            logger.warning(f"  Using V3 entry price ${v3_entry_price:.2f}")
            return v3_entry_price, 'V3_ENTRY'

    def _execute_order_with_retry(
        self,
        order_request: 'OrderRequest',
        symbol: str,
        max_retries: int = None,
        backoff_base: int = None
    ) -> Tuple[Optional[int], Optional[float], float, float]:
        """
        Execute order with exponential backoff retry.

        Args:
            order_request: The order request to execute
            symbol: Symbol for logging
            max_retries: Max retry attempts (from config if None)
            backoff_base: Backoff base in seconds (from config if None)

        Returns:
            Tuple of (order_id, fill_price, latency_ms, commission)
            Returns (None, None, 0, 0) if all retries exhausted
        """
        max_retries = max_retries or IBKR_ORDER_MAX_RETRIES
        backoff_base = backoff_base or IBKR_ORDER_BACKOFF_BASE

        for attempt in range(max_retries + 1):
            if attempt > 0:
                wait_time = backoff_base ** attempt
                logger.info(f"  Retry {attempt}/{max_retries} for {symbol} after {wait_time}s...")
                time.sleep(wait_time)

            try:
                start_time = time.time()
                order_id = self.order_manager.create_order(order_request)

                if not order_id:
                    logger.warning(f"  Order creation failed for {symbol}, attempt {attempt + 1}")
                    continue

                # Wait for fill
                fill_price = None
                ib_commission = 0.0
                for _ in range(IBKR_ORDER_FILL_TIMEOUT):
                    time.sleep(1)
                    status = self.order_manager.get_order_status(order_id)
                    if status and status.status == 'Filled':
                        fill_price = status.avg_fill_price
                        ib_commission = status.commission or 0.0
                        break

                latency_ms = (time.time() - start_time) * 1000

                if fill_price:
                    return order_id, fill_price, latency_ms, ib_commission

                # Order not filled, cancel and retry
                logger.warning(f"  Order {order_id} not filled in {IBKR_ORDER_FILL_TIMEOUT}s, cancelling...")
                self.order_manager.cancel_order(order_id)

            except Exception as e:
                logger.error(f"  Order execution error for {symbol}: {e}")

        logger.error(f"  All {max_retries + 1} attempts exhausted for {symbol}")
        return None, None, 0, 0

    # =========================================================================
    # ENTRY LOGIC
    # =========================================================================

    def _enter_position(self, v3_position: dict) -> bool:
        """
        Execute market order on IBKR to mirror V3 entry.

        Returns:
            True if successful
        """
        symbol = v3_position['symbol']
        direction = v3_position['direction']

        logger.info(f"ENTRY: {symbol} {direction.upper()}")

        if self.dry_run:
            logger.info(f"  [DRY RUN] Would enter {symbol}")
            return True

        if not self.connector or not self.order_manager:
            logger.error("Not connected to IBKR")
            return False

        try:
            # Parse symbol for proper exchange/currency (European/Asian support)
            parsed = self._parse_symbol(symbol)
            ib_symbol = parsed['symbol']
            sec_type = parsed['sec_type']
            exchange = parsed['exchange']
            currency = parsed['currency']

            logger.debug(f"  Parsed: {symbol} -> {ib_symbol} ({sec_type}/{exchange}/{currency})")

            # Get V3 entry price as fallback
            v3_entry_price = v3_position.get('entry_price')
            if not v3_entry_price:
                logger.error(f"No entry_price in V3 position for {symbol}")
                return False

            # Get current IB price (with fallback chain: real-time → delayed → V3)
            # This is the key purpose of the IB mirror: test actual IB platform communication,
            # compare fees, delays, and connection errors
            current_price, price_source = self._get_price_with_fallback(
                symbol=symbol,
                ib_symbol=ib_symbol,
                sec_type=sec_type,
                exchange=exchange,
                currency=currency,
                v3_entry_price=v3_entry_price
            )

            logger.info(f"  Price source: {price_source} @ ${current_price:.2f} (V3: ${v3_entry_price:.2f})")

            # Calculate shares using current IB price (more accurate sizing)
            ib_shares = self._calculate_ib_shares(v3_position, current_price)
            if ib_shares < 1:
                logger.error(f"Position size too small for {symbol}")
                return False

            # Create contract
            contract = self.connector.create_contract(ib_symbol, sec_type, exchange, currency)

            # Create market order
            action = 'BUY' if direction == 'long' else 'SELL'
            order_request = OrderRequest(
                contract=contract,
                action=action,
                quantity=ib_shares,
                order_type=OrderType.MARKET
            )

            # Execute order with retry
            order_id, fill_price, latency_ms, ib_commission = self._execute_order_with_retry(
                order_request, symbol
            )

            if not fill_price:
                logger.error(f"Order failed for {symbol} after all retries")
                return False

            # Calculate slippage (vs V3 entry price)
            slippage_pct = (fill_price - v3_entry_price) / v3_entry_price * 100

            # Create position mapping
            mapping = PositionMapping(
                symbol=symbol,
                direction=direction,
                v3_shares=v3_position['shares'],
                ib_shares=ib_shares,
                v3_entry_price=v3_entry_price,
                ib_entry_price=fill_price,
                entry_slippage_pct=slippage_pct,
                v3_entry_time=v3_position['entry_time'],
                ib_entry_time=datetime.now().isoformat(),
                ib_order_id=order_id,
                v3_stop_loss=v3_position.get('stop_loss', 0),
                v3_target=v3_position.get('target', 0),
                price_source=price_source,
                entry_latency_ms=latency_ms
            )

            self.positions[symbol] = mapping
            self._save_state()

            logger.info(f"  FILLED: {action} {ib_shares} {symbol} @ ${fill_price:.2f}")
            logger.info(f"  V3 price: ${v3_entry_price:.2f}, Slippage: {slippage_pct:+.3f}%")
            logger.info(f"  Price source: {price_source}, Latency: {latency_ms:.0f}ms, Commission: ${ib_commission:.2f}")

            return True

        except Exception as e:
            logger.error(f"Error entering {symbol}: {e}")
            return False

    # =========================================================================
    # EXIT LOGIC
    # =========================================================================

    def _find_v3_exit_trade(self, symbol: str, v3_state: dict) -> Optional[dict]:
        """Find the V3 exit trade for a symbol."""
        trades = self._get_v3_recent_trades(v3_state)

        # Find most recent exit for this symbol
        for trade in reversed(trades):
            if trade.get('symbol') == symbol and 'exit_price' in trade:
                return trade

        return None

    def _exit_position(self, symbol: str, v3_state: dict) -> bool:
        """
        Execute market order to close IBKR position.

        Returns:
            True if successful
        """
        if symbol not in self.positions:
            logger.warning(f"No IBKR position found for {symbol}")
            return False

        mapping = self.positions[symbol]
        direction = mapping.direction

        logger.info(f"EXIT: {symbol} {direction.upper()}")

        # Find V3 exit details
        v3_trade = self._find_v3_exit_trade(symbol, v3_state)
        v3_exit_price = v3_trade.get('exit_price', 0) if v3_trade else 0
        v3_exit_reason = v3_trade.get('exit_reason', 'unknown') if v3_trade else 'unknown'
        v3_commission = v3_trade.get('commission', 0) if v3_trade else 0

        if self.dry_run:
            logger.info(f"  [DRY RUN] Would exit {symbol}")
            del self.positions[symbol]
            return True

        if not self.connector or not self.order_manager:
            logger.error("Not connected to IBKR")
            return False

        try:
            # Parse symbol for proper exchange/currency (European/Asian support)
            parsed = self._parse_symbol(symbol)
            ib_symbol = parsed['symbol']
            sec_type = parsed['sec_type']
            exchange = parsed['exchange']
            currency = parsed['currency']

            # Create contract
            contract = self.connector.create_contract(ib_symbol, sec_type, exchange, currency)

            # Create market order (opposite action)
            action = 'SELL' if direction == 'long' else 'BUY'
            order_request = OrderRequest(
                contract=contract,
                action=action,
                quantity=mapping.ib_shares,
                order_type=OrderType.MARKET
            )

            # Execute order with retry
            order_id, fill_price, latency_ms, ib_commission = self._execute_order_with_retry(
                order_request, symbol
            )

            if not fill_price:
                logger.error(f"Exit order failed for {symbol} after all retries")
                return False

            # Calculate slippage and P&L
            exit_slippage_pct = (fill_price - v3_exit_price) / v3_exit_price * 100 if v3_exit_price > 0 else 0

            # Calculate P&L
            if direction == 'long':
                v3_pnl = (v3_exit_price - mapping.v3_entry_price) * mapping.v3_shares
                ib_pnl = (fill_price - mapping.ib_entry_price) * mapping.ib_shares
            else:
                v3_pnl = (mapping.v3_entry_price - v3_exit_price) * mapping.v3_shares
                ib_pnl = (mapping.ib_entry_price - fill_price) * mapping.ib_shares

            # Create trade comparison record
            comparison = TradeComparison(
                symbol=symbol,
                direction=direction,
                v3_entry_price=mapping.v3_entry_price,
                ib_entry_price=mapping.ib_entry_price,
                entry_slippage_pct=mapping.entry_slippage_pct,
                entry_latency_ms=mapping.entry_latency_ms,
                v3_exit_price=v3_exit_price,
                ib_exit_price=fill_price,
                exit_slippage_pct=exit_slippage_pct,
                exit_latency_ms=latency_ms,
                v3_commission=v3_commission,
                ib_commission=ib_commission,
                v3_pnl=v3_pnl,
                ib_pnl=ib_pnl,
                entry_time=mapping.ib_entry_time,
                exit_time=datetime.now().isoformat(),
                exit_reason=v3_exit_reason
            )

            self.trades.append(comparison)

            # Remove position
            del self.positions[symbol]
            self._save_state()

            logger.info(f"  FILLED: {action} {mapping.ib_shares} {symbol} @ ${fill_price:.2f}")
            logger.info(f"  V3 exit: ${v3_exit_price:.2f}, Slippage: {exit_slippage_pct:+.3f}%")
            logger.info(f"  V3 P&L: ${v3_pnl:+.2f}, IB P&L: ${ib_pnl:+.2f}")
            logger.info(f"  Reason: {v3_exit_reason}")

            return True

        except Exception as e:
            logger.error(f"Error exiting {symbol}: {e}")
            return False

    # =========================================================================
    # STATE PERSISTENCE
    # =========================================================================

    def _load_state(self):
        """Load IBKR state from file."""
        try:
            if IBKR_STATE_FILE.exists():
                with open(IBKR_STATE_FILE, 'r') as f:
                    data = json.load(f)

                    # Handle backwards compatibility - remove unknown fields
                    known_fields = {f.name for f in IBKRMirrorState.__dataclass_fields__.values()}
                    filtered_data = {k: v for k, v in data.items() if k in known_fields}
                    self.state = IBKRMirrorState(**filtered_data)

                    # Reconstruct positions
                    for symbol, pos_data in self.state.positions.items():
                        self.positions[symbol] = PositionMapping(**pos_data)

                    # Reconstruct trades
                    self.trades = [TradeComparison(**t) for t in self.state.trades]

                    # FIX: Restore prev_v3_positions from state
                    self.prev_v3_positions = self.state.prev_v3_positions.copy()

                    logger.info(f"Loaded state: {len(self.positions)} positions, {len(self.trades)} trades")
                    logger.info(f"Restored prev_v3_positions: {list(self.prev_v3_positions.keys())}")

        except Exception as e:
            logger.warning(f"Could not load state: {e}")

    def _save_state(self):
        """Save IBKR state to file with atomic writes and file locking."""
        try:
            self.state.positions = {s: asdict(p) for s, p in self.positions.items()}
            self.state.trades = [asdict(t) for t in self.trades]
            self.state.last_sync = datetime.now().isoformat()
            self.state.comparison_stats = self._calculate_comparison_stats()
            # FIX: Persist prev_v3_positions for restart recovery
            self.state.prev_v3_positions = self.prev_v3_positions.copy()

            IBKR_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

            # Use file locking if available
            lock_file = IBKR_STATE_FILE.with_suffix('.json.lock')
            lock = filelock.FileLock(lock_file, timeout=IBKR_FILE_LOCK_TIMEOUT) if FILE_LOCK_AVAILABLE else nullcontext()

            with lock:
                # Create backup before writing
                if IBKR_STATE_FILE.exists():
                    backup_file = IBKR_STATE_FILE.with_suffix('.json.backup')
                    shutil.copy2(IBKR_STATE_FILE, backup_file)

                # Write to temp file first (atomic write)
                temp_file = IBKR_STATE_FILE.with_suffix('.json.tmp')
                with open(temp_file, 'w', encoding='utf-8') as f:
                    json.dump(asdict(self.state), f, indent=2)

                # Atomic rename
                temp_file.replace(IBKR_STATE_FILE)

        except Exception as e:
            if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
                logger.error("Could not acquire file lock for IBKR state file")
            else:
                logger.error(f"Error saving state: {e}")

    def _write_heartbeat(self):
        """Write heartbeat file."""
        try:
            heartbeat = {
                'daemon': 'paper_trader_ib',
                'status': 'running',
                'timestamp': datetime.now().isoformat(),
                'connected': self.is_connected(),
                'positions': len(self.positions),
                'trades': len(self.trades),
                'dry_run': self.dry_run
            }

            HEARTBEAT_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(HEARTBEAT_FILE, 'w') as f:
                json.dump(heartbeat, f, indent=2)

        except Exception as e:
            logger.error(f"Error writing heartbeat: {e}")

    # =========================================================================
    # COMPARISON METRICS
    # =========================================================================

    def _calculate_comparison_stats(self) -> dict:
        """Calculate aggregate comparison statistics."""
        if not self.trades:
            return {}

        entry_slippages = [t.entry_slippage_pct for t in self.trades]
        exit_slippages = [t.exit_slippage_pct for t in self.trades if t.exit_slippage_pct != 0]
        v3_commissions = [t.v3_commission for t in self.trades]
        ib_commissions = [t.ib_commission for t in self.trades]
        v3_pnls = [t.v3_pnl for t in self.trades]
        ib_pnls = [t.ib_pnl for t in self.trades]

        def safe_mean(lst):
            return sum(lst) / len(lst) if lst else 0

        return {
            'total_trades': len(self.trades),
            'avg_entry_slippage_pct': safe_mean(entry_slippages),
            'avg_exit_slippage_pct': safe_mean(exit_slippages),
            'total_v3_commission': sum(v3_commissions),
            'total_ib_commission': sum(ib_commissions),
            'total_v3_pnl': sum(v3_pnls),
            'total_ib_pnl': sum(ib_pnls),
            'pnl_difference': sum(ib_pnls) - sum(v3_pnls)
        }

    # =========================================================================
    # MAIN LOOP
    # =========================================================================

    def sync_with_v3(self):
        """Main sync cycle: detect changes and execute orders."""
        # Read V3 state
        v3_state = self._read_v3_state()
        if not v3_state:
            return

        # Get HYBRID stock positions
        curr_positions = self._get_hybrid_stock_positions(v3_state)

        # Detect changes
        new_entries, new_exits = self._detect_changes(
            self.prev_v3_positions,
            curr_positions
        )

        # Process exits FIRST (free up capital)
        for symbol in new_exits:
            if symbol in self.positions:
                logger.info(f"Detected V3 exit: {symbol}")
                self._exit_position(symbol, v3_state)

        # Process entries
        for symbol in new_entries:
            if symbol not in self.positions:
                logger.info(f"Detected V3 entry: {symbol}")
                self._enter_position(curr_positions[symbol])

        # Update previous snapshot
        self.prev_v3_positions = curr_positions.copy()

        # FIX: Save state after every sync to persist prev_v3_positions
        # This ensures we don't lose track of changes if the process dies
        self._save_state()

    def run(self):
        """Main daemon loop."""
        logger.info("=" * 60)
        logger.info("IBKR HYBRID MIRROR - Starting")
        logger.info("=" * 60)
        logger.info(f"Sync interval: {self.sync_interval}s")
        logger.info(f"V3 state file: {V3_STATE_FILE}")
        logger.info(f"Dry run: {self.dry_run}")
        logger.info("Press Ctrl+C to stop")
        logger.info("=" * 60)

        # Connect to IBKR
        if not self.dry_run:
            if not self.connect():
                logger.error("Could not connect to IBKR, exiting")
                return

        # Load state (includes prev_v3_positions if persisted)
        self._load_state()

        # Read current V3 state
        v3_state = self._read_v3_state()
        v3_positions = self._get_hybrid_stock_positions(v3_state) if v3_state else {}

        # FIX: Only initialize prev_v3_positions if not restored from state
        # This is the key fix - if we have persisted state, use it!
        if not self.prev_v3_positions:
            # Cold start (no persisted state) - initialize from current V3
            self.prev_v3_positions = v3_positions.copy()
            logger.info(f"Cold start - initialized prev_v3_positions: {list(self.prev_v3_positions.keys())}")
        else:
            # Warm restart - we have persisted state
            logger.info(f"Warm restart - using persisted prev_v3_positions: {list(self.prev_v3_positions.keys())}")
            logger.info(f"Current V3 positions: {list(v3_positions.keys())}")

        # Reconcile state with actual IBKR positions
        if not self.dry_run:
            self._reconcile_positions()
            # NEW: Active reconciliation - open positions missed during downtime
            self._reconcile_on_startup()
            # Save state after reconciliation
            self._save_state()

        try:
            while True:
                # Write heartbeat
                self._write_heartbeat()

                # Check kill switch
                if STOP_TRADING_FILE.exists():
                    logger.info("Kill switch active, pausing...")
                    time.sleep(IBKR_ERROR_SLEEP)
                    continue

                # Ensure connected
                if not self.dry_run and not self.is_connected():
                    logger.warning("Disconnected, attempting reconnect...")
                    if not self.connect():
                        time.sleep(IBKR_ERROR_SLEEP)
                        continue

                # Sync with V3
                try:
                    self.sync_with_v3()
                except Exception as e:
                    logger.error(f"Sync error: {e}")

                # Wait for next cycle
                time.sleep(self.sync_interval)

        except KeyboardInterrupt:
            logger.info("\nShutting down...")
        finally:
            self._save_state()
            if not self.dry_run:
                self.disconnect()

    def _reconcile_positions(self):
        """Reconcile saved state with actual IBKR positions (bidirectional)."""
        if not self.connector:
            return

        ib_positions = self.connector.get_positions()
        ib_symbols = {p['symbol'] for p in ib_positions}
        state_symbols = set(self.positions.keys())

        # Direction 1: Positions in state but not in IBKR (closed externally)
        for symbol in list(state_symbols - ib_symbols):
            logger.warning(f"Position {symbol} in state but not in IBKR - removing from state")
            del self.positions[symbol]

        # Direction 2: Positions in IBKR but not in state (opened externally or missed sync)
        # FIX: Read V3 state once and use correct method name
        v3_state = self._read_v3_state()
        v3_positions = self._get_hybrid_stock_positions(v3_state) if v3_state else {}
        for symbol in (ib_symbols - state_symbols):
            # Only warn about IBKR positions that match V3 HYBRID symbols
            if symbol in v3_positions:
                logger.warning(
                    f"Position {symbol} in IBKR but not in state - "
                    "may have been created externally or bot crashed mid-entry"
                )
            # Don't auto-add to state - require manual investigation

        logger.info(
            f"Reconciled: {len(self.positions)} mirrored positions, "
            f"{len(ib_symbols)} IBKR positions total"
        )

    def _reconcile_on_startup(self):
        """
        Active reconciliation: compare V3 HYBRID positions vs IB positions.

        This fixes the "cold start" problem where positions opened during downtime
        are never mirrored because they already exist when the mirror restarts.

        - V3 has position, IB doesn't → OPEN in IB (mirror the position)
        - IB has position, V3 doesn't → LOG WARNING (manual review needed)
        """
        logger.info("=" * 50)
        logger.info("STARTUP RECONCILIATION")
        logger.info("=" * 50)

        # Get current V3 HYBRID positions (stocks only)
        v3_state = self._read_v3_state()
        if not v3_state:
            logger.warning("No V3 state available for reconciliation")
            return

        v3_positions = self._get_hybrid_stock_positions(v3_state)
        logger.info(f"V3 HYBRID positions: {list(v3_positions.keys())}")

        # Get current IBKR positions
        ib_positions_raw = self.connector.get_positions() if self.connector else []
        ib_symbols = set()
        for pos in ib_positions_raw:
            # Convert IBKR symbol back to Yahoo format for comparison
            yahoo_sym = self._ibkr_to_yahoo_symbol(pos.get('symbol', ''), pos.get('exchange', ''))
            if yahoo_sym:
                ib_symbols.add(yahoo_sym)

        logger.info(f"IBKR positions (converted): {ib_symbols}")

        v3_symbols = set(v3_positions.keys())

        # Positions in V3 but not in IB → need to OPEN
        to_open = v3_symbols - ib_symbols
        if to_open:
            logger.warning(f"RECONCILE: {len(to_open)} positions in V3 but not in IB")
            for symbol in to_open:
                pos = v3_positions[symbol]
                logger.warning(f"  OPENING: {symbol} {pos['direction'].upper()} - was missed during downtime")
                if not self.dry_run:
                    self._enter_position(pos)

        # Positions in IB but not in V3 → warning only (don't auto-close)
        to_check = ib_symbols - v3_symbols
        if to_check:
            logger.warning(f"RECONCILE: {len(to_check)} positions in IB but not in V3")
            for symbol in to_check:
                logger.warning(f"  {symbol} - may be external position or V3 exited during downtime")

        if not to_open and not to_check:
            logger.info("RECONCILE: V3 and IB positions are in sync")

        logger.info("=" * 50)

    def _yahoo_to_ibkr_symbol(self, yahoo_symbol: str) -> str:
        """
        Convert Yahoo symbol format to IBKR symbol format.

        Examples:
        - BP.L → BP.   (LSE needs trailing period)
        - BA.L → BA.   (BAE Systems)
        - HSBA.L → HSBA (most LSE work directly)
        - TEF.MC → TEF  (Madrid via SMART)
        - ENEL.MI → ENEL (Milan via SMART)
        - AAPL → AAPL  (US unchanged)
        """
        lse_period_symbols = {'BP', 'BA', 'RR', 'NG', 'VOD', 'BT'}

        if yahoo_symbol.endswith('.L'):
            base = yahoo_symbol[:-2]
            if base in lse_period_symbols:
                return f"{base}."
            return base

        if yahoo_symbol.endswith('.MC'):
            return yahoo_symbol[:-3]

        if yahoo_symbol.endswith('.MI'):
            return yahoo_symbol[:-3]

        if yahoo_symbol.endswith('.PA'):
            return yahoo_symbol[:-3]

        return yahoo_symbol

    def _ibkr_to_yahoo_symbol(self, ibkr_symbol: str, exchange: str) -> str:
        """
        Convert IBKR symbol format to Yahoo symbol format.

        Examples:
        - BP. (LSE) → BP.L
        - BA. (LSE) → BA.L
        - HSBA (LSE) → HSBA.L
        - TEF (SMART) → TEF.MC (if Spanish)
        - ENEL (SMART) → ENEL.MI (if Italian)
        - AAPL (SMART) → AAPL
        """
        # Handle LSE symbols
        if exchange == 'LSE':
            base = ibkr_symbol.rstrip('.')
            return f"{base}.L"

        # For SMART-routed European stocks, we need additional context
        # This is a simplified mapping - in practice, we'd need currency info
        if exchange == 'SMART':
            # These are known Spanish stocks
            spanish_stocks = {'TEF', 'SAN', 'IBE', 'REP', 'ITX'}
            # These are known Italian stocks
            italian_stocks = {'ENEL', 'ENI', 'ISP', 'UCG'}
            # These are known French stocks
            french_stocks = {'BNP', 'ACA', 'OR', 'SAN'}

            if ibkr_symbol in spanish_stocks:
                return f"{ibkr_symbol}.MC"
            if ibkr_symbol in italian_stocks:
                return f"{ibkr_symbol}.MI"
            if ibkr_symbol in french_stocks:
                return f"{ibkr_symbol}.PA"

        return ibkr_symbol

    # =========================================================================
    # CLI COMMANDS
    # =========================================================================

    def show_status(self):
        """Show current IBKR mirror status."""
        print("\n" + "=" * 60)
        print("IBKR HYBRID MIRROR - Status")
        print("=" * 60)

        # Connection
        connected = self.is_connected()
        print(f"\nConnection: {'Connected' if connected else 'Disconnected'}")

        if connected:
            account = self.connector.get_account_summary()
            if account:
                print(f"\nAccount: {account.account_id}")
                print(f"  Net Liquidation: ${account.net_liquidation:,.2f}")
                print(f"  Buying Power: ${account.buying_power:,.2f}")

        # Mirrored positions
        print(f"\nMirrored Positions: {len(self.positions)}")
        for symbol, pos in self.positions.items():
            print(f"  {symbol}: {pos.ib_shares} shares @ ${pos.ib_entry_price:.2f}")
            print(f"    V3: {pos.v3_shares:.2f} @ ${pos.v3_entry_price:.2f}")
            print(f"    Entry slippage: {pos.entry_slippage_pct:+.3f}%")
            if pos.price_source:
                print(f"    Price source: {pos.price_source}")

        # Completed trades
        print(f"\nCompleted Trades: {len(self.trades)}")

        print("=" * 60)

    def show_comparison(self):
        """Show V3 vs IBKR comparison statistics."""
        print("\n" + "=" * 60)
        print("IBKR HYBRID MIRROR - Comparison")
        print("=" * 60)

        if not self.trades:
            print("\nNo completed trades yet.")
            print("=" * 60)
            return

        stats = self._calculate_comparison_stats()

        print(f"\nTotal Trades: {stats['total_trades']}")
        print(f"\nSlippage:")
        print(f"  Avg Entry: {stats['avg_entry_slippage_pct']:+.3f}%")
        print(f"  Avg Exit:  {stats['avg_exit_slippage_pct']:+.3f}%")

        print(f"\nCommissions:")
        print(f"  V3 Total:  ${stats['total_v3_commission']:.2f}")
        print(f"  IB Total:  ${stats['total_ib_commission']:.2f}")
        comm_diff = stats['total_ib_commission'] - stats['total_v3_commission']
        print(f"  Difference: ${comm_diff:+.2f}")

        print(f"\nP&L:")
        print(f"  V3 Total:  ${stats['total_v3_pnl']:+.2f}")
        print(f"  IB Total:  ${stats['total_ib_pnl']:+.2f}")
        print(f"  Difference: ${stats['pnl_difference']:+.2f}")

        print("\n" + "-" * 60)
        print("Recent Trades:")
        print("-" * 60)

        for trade in self.trades[-5:]:
            print(f"\n{trade.symbol} ({trade.direction.upper()})")
            print(f"  Entry: V3=${trade.v3_entry_price:.2f}, IB=${trade.ib_entry_price:.2f} "
                  f"(slip: {trade.entry_slippage_pct:+.3f}%)")
            print(f"  Exit:  V3=${trade.v3_exit_price:.2f}, IB=${trade.ib_exit_price:.2f} "
                  f"(slip: {trade.exit_slippage_pct:+.3f}%)")
            print(f"  P&L:   V3=${trade.v3_pnl:+.2f}, IB=${trade.ib_pnl:+.2f}")
            print(f"  Reason: {trade.exit_reason}")

        print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description='IBKR HYBRID Mirror Trader')
    parser.add_argument('--status', action='store_true', help='Show IBKR status')
    parser.add_argument('--comparison', action='store_true', help='Show V3 vs IBKR comparison')
    parser.add_argument('--dry-run', action='store_true', help='Log actions without executing')
    parser.add_argument('--sync-interval', type=int, default=None, help=f'Sync interval (default: {IBKR_SYNC_INTERVAL}s from config)')
    parser.add_argument('--host', type=str, default=None, help=f'IBKR host (default: {IBKR_DEFAULT_HOST} from config)')
    parser.add_argument('--port', type=int, default=None, help=f'IBKR port (default: {IBKR_DEFAULT_PORT} from config)')
    parser.add_argument('--client-id', type=int, default=None, help=f'IB client ID (default: {IBKR_CLIENT_ID} from config)')

    args = parser.parse_args()

    # Create logs directory
    Path('logs').mkdir(exist_ok=True)

    mirror = IBKRHybridMirror(
        host=args.host,
        port=args.port,
        client_id=args.client_id,
        sync_interval=args.sync_interval,
        dry_run=args.dry_run
    )

    if args.status:
        mirror._load_state()
        if not args.dry_run:
            mirror.connect()
        mirror.show_status()
        if not args.dry_run:
            mirror.disconnect()

    elif args.comparison:
        mirror._load_state()
        mirror.show_comparison()

    else:
        mirror.run()


if __name__ == "__main__":
    main()
