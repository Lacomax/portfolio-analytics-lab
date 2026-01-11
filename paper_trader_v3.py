#!/usr/bin/env python3
"""
Paper Trader V3 - Dual Portfolio Comparison

Runs TWO portfolios simultaneously with different entry strategies:
- AGGRESSIVE: EXCELLENT signals only, score > 35, minimal filters
- CONSERVATIVE: EXCELLENT/GOOD, score > 40, regime + calendar + sector filters

Both portfolios use identical:
- Fee calculations (commission + spread + slippage)
- Trailing stop logic (ATR-based)
- Market close handling
- Position management

This allows fair comparison of entry strategies.
"""

import argparse
import atexit
import json
import logging
import os
import shutil
import signal
import sys
import time
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

# File locking for state file
try:
    import filelock
    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False

# Local imports
from src.signals.unified_scorer import UnifiedSignalScorer
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
from src.calendar.trading_calendar import TradingCalendar
from src.config import get_config
from src.utils.price_fetcher import get_price_fetcher, PriceFetcher

# Ensure logs directory exists
Path('logs').mkdir(exist_ok=True)

# Configure logging with rotation (max 5MB per file, keep 3 backups)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Rotating file handler (5MB max, 3 backups)
file_handler = RotatingFileHandler(
    'logs/paper_trader_v3.log',
    maxBytes=5*1024*1024,  # 5MB
    backupCount=3,
    encoding='utf-8'
)
file_handler.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(message)s'))
logger.addHandler(file_handler)

# =============================================================================
# CONFIGURATION (loaded from config.yaml)
# =============================================================================

# Load config
_cfg = get_config()

# Position limits (same for both portfolios)
MAX_POSITIONS = _cfg.positions.max_total
MAX_STOCK_POSITIONS = _cfg.positions.max_stocks
MAX_CRYPTO_POSITIONS = _cfg.positions.max_crypto
MAX_POSITION_PCT = _cfg.positions.max_position_pct * 100  # Convert from 0.20 to 20

# Entry thresholds
_, AGGRESSIVE_MIN_SCORE = _cfg.get_entry_threshold('aggressive')
_, CONSERVATIVE_MIN_SCORE = _cfg.get_entry_threshold('conservative')
_, CRAZY_MIN_SCORE = _cfg.get_entry_threshold('crazy')

# Exit settings
BREAKEVEN_PCT = _cfg.exit.breakeven_pct
ATR_TRAIL_STOCK = _cfg.exit.trailing_stop.stock
ATR_TRAIL_CRYPTO = _cfg.exit.trailing_stop.crypto
ATR_TRAIL_LEVERAGED = _cfg.exit.trailing_stop.leveraged

# Sector limits (conservative only)
MAX_PER_SECTOR = _cfg.sector_limits.max_per_sector
MAX_QUANTUM = _cfg.sector_limits.max_quantum
MAX_LEVERAGED_ETFS = _cfg.sector_limits.max_leveraged

# Cooldown
REOPEN_COOLDOWN_MINUTES = _cfg.timing.cooldown_minutes

# Paths from config
HEARTBEAT_INTERVAL = _cfg.timing.scan_interval_seconds
HEARTBEAT_FILE = _cfg.paths.heartbeat_file
STATE_FILE = _cfg.paths.state_file
KILL_SWITCH_FILE = _cfg.paths.kill_switch_file
DECISIONS_FILE = _cfg.paths.decisions_file
PRICE_CACHE_TTL = _cfg.timing.price_cache_seconds

# =============================================================================
# SYMBOL CLASSIFICATIONS
# =============================================================================

INVERSE_ETFS = {'TZA', 'SOXS', 'LABD', 'SPXS', 'SDOW', 'TECS', 'FAZ', 'ERY', 'YANG'}
BULL_ETFS = {'LABU', 'SOXL', 'TQQQ', 'SPXL', 'UDOW', 'TECL', 'FAS', 'YINN'}
LEVERAGED_ETFS = INVERSE_ETFS | BULL_ETFS

# Quantum symbols - excluded from CONSERVATIVE (backtest: 49% WR with vs 64% without)
QUANTUM_SYMBOLS = {'IONQ', 'RGTI', 'QBTS', 'ARQQ', 'QUBT'}

SECTOR_MAP = {
    'IONQ': 'quantum', 'RGTI': 'quantum', 'QBTS': 'quantum', 'ARQQ': 'quantum', 'QUBT': 'quantum',
    'JDST': 'gold_miners', 'DUST': 'gold_miners',
    'LABD': 'biotech', 'LABU': 'biotech',
    'SOXS': 'semiconductors', 'SOXL': 'semiconductors',
}

# European symbols - validated, high win rate (prioritized for extra position slot)
EUROPEAN_SYMBOLS = {
    'HSBA.L', 'BA.L', 'RIO.L', 'BARC.L', 'RR.L', 'LLOY.L',  # UK
    'RWE.DE',                                                 # Germany
    'SAN.MC', 'TEF.MC', 'BBVA.MC', 'IBE.MC',                  # Spain
    'BNP.PA',                                                 # France
    'ENEL.MI', 'UCG.MI'                                       # Italy
}
ASIAN_SYMBOLS = {'9988.HK', '0700.HK', 'BABA', 'JD', 'PDD', 'BIDU'}
EMERGING_SYMBOLS = {'VALE'}

# Sector correlation for early exit
SECTOR_CORRELATIONS = {
    'JDST': {'underlying': 'GLD', 'correlation': -1, 'sector': 'gold_miners'},
    'DUST': {'underlying': 'GLD', 'correlation': -1, 'sector': 'gold_miners'},
    'LABD': {'underlying': 'XBI', 'correlation': -1, 'sector': 'biotech'},
    'LABU': {'underlying': 'XBI', 'correlation': 1, 'sector': 'biotech'},
    'SOXS': {'underlying': 'SMH', 'correlation': -1, 'sector': 'semiconductors'},
    'SOXL': {'underlying': 'SMH', 'correlation': 1, 'sector': 'semiconductors'},
}
SECTOR_MOVE_THRESHOLD = 1.5

# Epsilon for floating point comparisons
FLOAT_EPSILON = 0.0001

# =============================================================================
# ENUMS
# =============================================================================

class SignalQuality(Enum):
    """Signal quality levels for type-safe comparisons."""
    EXCELLENT = "EXCELLENT"
    GOOD = "GOOD"
    FAIR = "FAIR"
    POOR = "POOR"
    UNKNOWN = ""

    @classmethod
    def from_string(cls, value: str) -> 'SignalQuality':
        """Convert string to SignalQuality, defaulting to UNKNOWN."""
        try:
            return cls(value.upper() if value else "")
        except ValueError:
            return cls.UNKNOWN


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class Position:
    """Open position."""
    symbol: str
    direction: str  # 'long' or 'short'
    entry_price: float
    shares: float
    stop_loss: float
    target: float
    entry_time: datetime
    entry_commission: float
    atr: float = 0.0
    current_price: float = 0.0
    highest_price: float = 0.0
    lowest_price: float = 0.0  # Will be set in __post_init__
    trailing_stop: Optional[float] = None
    at_breakeven: bool = False
    signal_quality: str = ""
    signal_score: float = 0.0

    def __post_init__(self) -> None:
        """Initialize derived fields after dataclass creation."""
        # Set lowest_price to entry_price if not set (avoids float('inf') issues)
        if self.lowest_price <= 0:
            self.lowest_price = self.entry_price
        # Set highest_price to entry_price if not set
        if self.highest_price <= 0:
            self.highest_price = self.entry_price
        # Set current_price to entry_price if not set
        if self.current_price <= 0:
            self.current_price = self.entry_price

    def get_pnl(self, price: float) -> float:
        """Calculate P&L for given price."""
        if self.direction == 'long':
            return (price - self.entry_price) * self.shares
        return (self.entry_price - price) * self.shares

    def get_pnl_pct(self, price: float) -> float:
        """Calculate P&L percentage for given price."""
        if self.entry_price <= 0:
            return 0.0  # Avoid division by zero
        if self.direction == 'long':
            return ((price - self.entry_price) / self.entry_price) * 100
        return ((self.entry_price - price) / self.entry_price) * 100


@dataclass
class Trade:
    """Closed trade record."""
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    entry_time: datetime
    exit_time: datetime
    pnl: float
    pnl_pct: float
    exit_reason: str
    entry_commission: float
    exit_commission: float
    signal_quality: str = ""
    signal_score: float = 0.0


# =============================================================================
# PORTFOLIO CLASS
# =============================================================================

class Portfolio:
    """Manages a single portfolio with positions and trades."""

    def __init__(self, name: str, initial_capital: float = 10000.0):
        self.name = name
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.peak_equity = initial_capital
        self.total_commissions = 0.0
        self.recently_closed: Dict[str, datetime] = {}

    def get_equity(self) -> float:
        """Calculate total equity including position P&L."""
        positions_value = 0.0
        for p in self.positions.values():
            if p.direction == 'long':
                # Long: we own shares worth current_price
                positions_value += p.shares * p.current_price
            else:
                # Short: we owe shares, but received entry_price proceeds
                # Value = entry_proceeds - current_liability = (entry - current) * shares
                # Since cash already had entry_price*shares deducted wrongly on entry,
                # we need to add back the entry value and subtract current liability
                positions_value += p.shares * (2 * p.entry_price - p.current_price)
        return self.cash + positions_value

    def get_drawdown(self) -> float:
        equity = self.get_equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        if self.peak_equity > 0:
            return ((self.peak_equity - equity) / self.peak_equity) * 100
        return 0.0

    def count_by_type(self) -> Dict[str, int]:
        counts = {'stock': 0, 'crypto': 0, 'leveraged': 0}
        for symbol in self.positions:
            if symbol.endswith('-USD'):
                counts['crypto'] += 1
            elif symbol in LEVERAGED_ETFS:
                counts['leveraged'] += 1
            else:
                counts['stock'] += 1
        return counts

    def get_sector_counts(self) -> Dict[str, int]:
        counts = {}
        for symbol in self.positions:
            sector = SECTOR_MAP.get(symbol, 'other')
            counts[sector] = counts.get(sector, 0) + 1
        return counts

    def to_dict(self) -> Dict:
        equity = self.get_equity()
        total_pnl = equity - self.initial_capital
        wins = sum(1 for t in self.trades if t.pnl >= 0)  # Breakeven counts as win

        return {
            'name': self.name,
            'equity': equity,
            'cash': self.cash,
            'total_pnl': total_pnl,
            'pnl_pct': (total_pnl / self.initial_capital) * 100 if self.initial_capital else 0,
            'total_trades': len(self.trades),
            'wins': wins,
            'losses': len(self.trades) - wins,
            'win_rate': (wins / len(self.trades) * 100) if self.trades else 0,
            'max_drawdown': self.get_drawdown(),
            'total_commissions': self.total_commissions,
            'open_positions': len(self.positions),
            'position_details': [
                {
                    'symbol': p.symbol,
                    'direction': p.direction,
                    'entry_price': p.entry_price,
                    'current_price': p.current_price,
                    'shares': p.shares,
                    'pnl': p.get_pnl(p.current_price) - p.entry_commission,
                    'pnl_pct': p.get_pnl_pct(p.current_price),
                    'stop_loss': p.stop_loss,
                    'trailing_stop': p.trailing_stop,
                    'target': p.target,
                    'entry_time': p.entry_time.isoformat(),
                    'entry_commission': p.entry_commission,
                    'at_breakeven': p.at_breakeven,
                    'signal_quality': p.signal_quality,
                    'signal_score': p.signal_score,
                }
                for p in self.positions.values()
            ],
            'trades_history': [
                {
                    'symbol': t.symbol,
                    'direction': t.direction,
                    'entry_price': t.entry_price,
                    'exit_price': t.exit_price,
                    'shares': t.shares,
                    'pnl': t.pnl,
                    'pnl_pct': t.pnl_pct,
                    'exit_reason': t.exit_reason,
                    'entry_time': t.entry_time.isoformat(),
                    'exit_time': t.exit_time.isoformat(),
                    'signal_quality': t.signal_quality,
                    'signal_score': t.signal_score,
                    'entry_commission': t.entry_commission,
                    'exit_commission': t.exit_commission,
                }
                for t in self.trades[-50:]  # Last 50 trades
            ]
        }


# =============================================================================
# PAPER TRADER V3
# =============================================================================

class PaperTraderV3:
    """Dual portfolio paper trader for strategy comparison."""

    def __init__(
        self,
        initial_capital: float = 10000.0,
        strategy: Optional['UnifiedSignalScorer'] = None,
        notifier: Optional['TelegramNotifier'] = None
    ):
        # Three portfolios
        self.aggressive = Portfolio("aggressive", initial_capital)
        self.conservative = Portfolio("conservative", initial_capital)
        self.crazy = Portfolio("crazy", initial_capital)  # Testing mode

        # Shared components (dependency injection for testability)
        self.strategy = strategy or UnifiedSignalScorer()
        self.regime_detector = MarketRegimeDetector()
        self.sector_regime = SectorRegimeDetector()
        self.calendar = TradingCalendar()

        # Load validated symbols
        self.validated_symbols = self._load_validated_symbols()

        # Telegram notifier (injectable for testing)
        self.telegram = notifier or TelegramNotifier()

        # State
        self.last_scan_time = None
        self.current_regime = "UNKNOWN"

        # Use shared thread-safe price fetcher
        self._price_fetcher: PriceFetcher = get_price_fetcher(PRICE_CACHE_TTL)

        # Load previous state
        self._load_state()

        logger.info(f"PaperTraderV3 initialized with ${initial_capital:,.2f} per portfolio")
        logger.info(f"Loaded {len(self.validated_symbols)} validated symbols")

    def _load_validated_symbols(self) -> Dict[str, str]:
        """Load validated symbols with their timeframes."""
        symbols = {}
        watchlist_path = Path(__file__).parent / "data" / "validated_watchlist.json"
        try:
            with open(watchlist_path) as f:
                data = json.load(f)
                for sym in data.get('validated', []):
                    symbols[sym] = '5m'
                for sym in data.get('validated_4h', []):
                    symbols[sym] = '4h'
                for sym in data.get('validated_europe_4h', []):
                    symbols[sym] = '4h'
                for sym in data.get('validated_asia_1h', []):
                    symbols[sym] = '1h'
                for sym in data.get('validated_emerging_1h', []):
                    symbols[sym] = '1h'
        except Exception as e:
            logger.error(f"Error loading watchlist: {e}")
        return symbols

    def _load_state(self):
        """Load state from JSON file with validation."""
        if not STATE_FILE.exists():
            return

        try:
            with open(STATE_FILE) as f:
                data = json.load(f)

            # Validate top-level structure
            if not isinstance(data, dict):
                logger.error("Invalid state file: not a dict")
                return

            # Load aggressive portfolio
            agg_data = data.get('aggressive', {})
            if isinstance(agg_data, dict):
                self.aggressive.cash = float(agg_data.get('cash', self.aggressive.initial_capital))
                self.aggressive.total_commissions = float(agg_data.get('total_commissions', 0))
                self._load_positions(self.aggressive, agg_data.get('position_details', []))
                self._load_trades(self.aggressive, agg_data.get('trades_history', []))

            # Load conservative portfolio
            con_data = data.get('conservative', {})
            if isinstance(con_data, dict):
                self.conservative.cash = float(con_data.get('cash', self.conservative.initial_capital))
                self.conservative.total_commissions = float(con_data.get('total_commissions', 0))
                self._load_positions(self.conservative, con_data.get('position_details', []))
                self._load_trades(self.conservative, con_data.get('trades_history', []))

            # Load crazy portfolio
            crazy_data = data.get('crazy', {})
            if isinstance(crazy_data, dict):
                self.crazy.cash = float(crazy_data.get('cash', self.crazy.initial_capital))
                self.crazy.total_commissions = float(crazy_data.get('total_commissions', 0))
                self._load_positions(self.crazy, crazy_data.get('position_details', []))
                self._load_trades(self.crazy, crazy_data.get('trades_history', []))

            logger.info(f"Loaded state: AGG {len(self.aggressive.positions)} pos, CON {len(self.conservative.positions)} pos, CRAZY {len(self.crazy.positions)} pos")

        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in state file: {e}")
        except (ValueError, TypeError) as e:
            logger.error(f"Invalid data types in state file: {e}")
        except Exception as e:
            logger.error(f"Error loading state: {type(e).__name__}: {e}")

    def _load_positions(self, portfolio: Portfolio, positions_data: List[Dict]):
        """Load positions into portfolio with validation."""
        if not isinstance(positions_data, list):
            logger.warning(f"Invalid positions data for {portfolio.name}: not a list")
            return

        for p in positions_data:
            try:
                # Validate required fields
                if not isinstance(p, dict):
                    logger.warning(f"Skipping invalid position: not a dict")
                    continue

                required = ['symbol', 'direction', 'entry_price', 'shares', 'entry_time']
                missing = [k for k in required if k not in p]
                if missing:
                    logger.warning(f"Skipping position missing fields: {missing}")
                    continue

                # Validate values
                if p['entry_price'] <= 0 or p['shares'] <= 0:
                    logger.warning(f"Skipping position with invalid price/shares: {p['symbol']}")
                    continue

                if p['direction'] not in ['long', 'short']:
                    logger.warning(f"Skipping position with invalid direction: {p['direction']}")
                    continue

                # Safe datetime parsing
                entry_time = self._parse_datetime(p['entry_time'])
                if entry_time is None:
                    logger.warning(f"Skipping position with invalid entry_time: {p['symbol']}")
                    continue

                pos = Position(
                    symbol=str(p['symbol']),
                    direction=p['direction'],
                    entry_price=float(p['entry_price']),
                    shares=float(p['shares']),
                    stop_loss=float(p.get('stop_loss', 0)),
                    target=float(p.get('target', 0)),
                    entry_time=entry_time,
                    entry_commission=float(p.get('entry_commission', 0)),
                    current_price=float(p.get('current_price', p['entry_price'])),
                    signal_quality=str(p.get('signal_quality', '')),
                    signal_score=float(p.get('signal_score', 0)),
                )
                pos.trailing_stop = float(p.get('trailing_stop') or pos.stop_loss)
                pos.at_breakeven = bool(p.get('at_breakeven', False))
                portfolio.positions[pos.symbol] = pos

            except (ValueError, TypeError, KeyError) as e:
                logger.warning(f"Error loading position: {e}")

    def _parse_datetime(self, value: str) -> Optional[datetime]:
        """Safely parse ISO datetime string, returning None on failure."""
        if not value:
            return None
        try:
            # Handle various ISO formats
            return datetime.fromisoformat(value.replace('Z', '+00:00'))
        except (ValueError, AttributeError) as e:
            logger.warning(f"Invalid datetime format '{value}': {e}")
            return None

    def _load_trades(self, portfolio: Portfolio, trades_data: List[Dict]) -> None:
        """Load trades into portfolio with validation."""
        if not isinstance(trades_data, list):
            return

        for t in trades_data:
            try:
                # Validate required fields
                if not isinstance(t, dict):
                    continue

                # Safe datetime parsing
                entry_time = self._parse_datetime(t.get('entry_time', ''))
                exit_time = self._parse_datetime(t.get('exit_time', ''))
                if entry_time is None or exit_time is None:
                    logger.warning(f"Skipping trade with invalid datetime: {t.get('symbol', 'unknown')}")
                    continue

                trade = Trade(
                    symbol=t['symbol'],
                    direction=t['direction'],
                    entry_price=float(t['entry_price']),
                    exit_price=float(t['exit_price']),
                    shares=float(t['shares']),
                    entry_time=entry_time,
                    exit_time=exit_time,
                    pnl=float(t['pnl']),
                    pnl_pct=float(t.get('pnl_pct', 0)),
                    exit_reason=str(t.get('exit_reason', '')),
                    entry_commission=float(t.get('entry_commission', 0)),
                    exit_commission=float(t.get('exit_commission', 0)),
                    signal_quality=str(t.get('signal_quality', '')),
                    signal_score=float(t.get('signal_score', 0)),
                )
                portfolio.trades.append(trade)
            except (ValueError, TypeError, KeyError) as e:
                logger.warning(f"Error loading trade: {e}")

    def save_state(self) -> bool:
        """Save state to JSON file with backup and file locking."""
        state = {
            'aggressive': self.aggressive.to_dict(),
            'conservative': self.conservative.to_dict(),
            'crazy': self.crazy.to_dict(),
            'shared': {
                'regime': self.current_regime,
                'last_scan': datetime.now().isoformat(),
            }
        }

        def json_serializer(obj):
            """Custom JSON serializer for numpy types and datetime."""
            if isinstance(obj, (np.integer, np.int64, np.int32)):
                return int(obj)
            elif isinstance(obj, (np.floating, np.float64, np.float32)):
                return float(obj)
            elif isinstance(obj, np.ndarray):
                return obj.tolist()
            elif isinstance(obj, datetime):
                return obj.isoformat()
            return str(obj)

        try:
            # Use file locking if available
            lock_file = STATE_FILE.with_suffix('.json.lock')

            # Use contextlib.nullcontext as fallback when filelock unavailable
            from contextlib import nullcontext
            lock = filelock.FileLock(lock_file, timeout=10) if FILE_LOCK_AVAILABLE else nullcontext()

            with lock:
                # Create timestamped backup of existing state (keep last 3)
                if STATE_FILE.exists():
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    backup_file = STATE_FILE.parent / f"paper_trading_v3.{timestamp}.backup"
                    shutil.copy2(STATE_FILE, backup_file)

                    # Clean old backups (keep last 3)
                    backups = sorted(STATE_FILE.parent.glob("paper_trading_v3.*.backup"))
                    for old_backup in backups[:-3]:
                        try:
                            old_backup.unlink()
                        except OSError:
                            pass

                # Write to temp file first, then rename (atomic on most systems)
                temp_file = STATE_FILE.with_suffix('.json.tmp')
                with open(temp_file, 'w') as f:
                    json.dump(state, f, indent=2, default=json_serializer)

                # Atomic rename
                temp_file.replace(STATE_FILE)
            return True
        except PermissionError as e:
            logger.error(f"Permission denied saving state: {e}")
        except IOError as e:
            logger.error(f"IO error saving state: {e}")
        except Exception as e:
            # Handle filelock.Timeout specifically if available
            if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
                logger.error("Could not acquire file lock for state file")
            else:
                logger.error(f"Error saving state: {type(e).__name__}: {e}")
        return False

    def _save_signals(self, signals: List[Dict]):
        """Save scanned signals for Telegram display."""
        signals_file = Path(__file__).parent / "data" / "v3_signals.json"
        try:
            # Determine which portfolios would accept each signal
            enriched = []
            for s in signals:
                score = s.get('score', 0)
                quality = s.get('entry_quality', '')

                # Check entry criteria (explicit bool() to avoid numpy bool issues)
                agg_ok = bool(quality == 'EXCELLENT' and abs(score) > AGGRESSIVE_MIN_SCORE)
                con_ok = bool(quality in ['EXCELLENT', 'GOOD'] and abs(score) > CONSERVATIVE_MIN_SCORE)
                crazy_ok = bool(quality != 'POOR' and abs(score) >= CRAZY_MIN_SCORE)

                enriched.append({
                    'symbol': s['symbol'],
                    'score': float(score),
                    'direction': s.get('direction', 'long' if score > 0 else 'short'),
                    'entry_quality': quality,
                    'entry_price': float(s.get('entry_price', 0)),
                    'agg_ok': agg_ok,
                    'con_ok': con_ok,
                    'crazy_ok': crazy_ok,
                })

            data = {
                'signals': enriched,
                'timestamp': datetime.now().isoformat(),
                'regime': self.current_regime,
            }
            with open(signals_file, 'w') as f:
                json.dump(data, f, indent=2, default=str)
        except Exception as e:
            logger.warning(f"Error saving signals: {e}")

    def _rotate_decisions_file(self):
        """Rotate decisions file if it exceeds size limit (from config)."""
        try:
            decisions_path = Path(DECISIONS_FILE)
            if not decisions_path.exists():
                return

            # Check file size (from config, default 10MB)
            max_size_mb = _cfg.logging_decisions_max_size_mb
            max_size = max_size_mb * 1024 * 1024
            if decisions_path.stat().st_size < max_size:
                return

            # Rotate: keep last N backups (from config)
            num_backups = _cfg.logging_decisions_backups
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            backup_path = decisions_path.with_suffix(f'.{timestamp}.backup')
            decisions_path.rename(backup_path)
            logger.info(f"Rotated decisions file to {backup_path}")

            # Clean old backups (keep last N)
            backups = sorted(decisions_path.parent.glob("v3_decisions.*.backup"))
            for old_backup in backups[:-num_backups]:
                try:
                    old_backup.unlink()
                    logger.debug(f"Removed old backup: {old_backup}")
                except OSError:
                    pass
        except Exception as e:
            logger.warning(f"Error rotating decisions file: {e}")

    def _log_decision(self, decision_type: str, portfolio: str, symbol: str, **kwargs):
        """Log a trading decision to JSONL file for analysis."""
        try:
            # Rotate if needed (check every write - file check is fast)
            self._rotate_decisions_file()

            entry = {
                'timestamp': datetime.now().isoformat(),
                'type': decision_type,  # SIGNAL, SKIP, ENTER, EXIT
                'portfolio': portfolio,  # AGG, CON, or BOTH
                'symbol': symbol,
                'regime': self.current_regime,
            }
            entry.update(kwargs)

            with open(DECISIONS_FILE, 'a') as f:
                f.write(json.dumps(entry) + '\n')
        except Exception as e:
            logger.warning(f"Error logging decision: {e}")

    # =========================================================================
    # PRICE AND DATA FETCHING
    # =========================================================================

    def _get_current_price(self, symbol: str) -> Optional[float]:
        """Get current price for a symbol using shared thread-safe fetcher."""
        return self._price_fetcher.get_price(symbol)

    def _fetch_data(self, symbol: str, period: str = '5d', interval: str = '5m') -> Optional[pd.DataFrame]:
        """Fetch OHLCV data for a symbol."""
        try:
            df = yf.download(symbol, period=period, interval=interval, progress=False)
            if df.empty:
                return None
            # Handle MultiIndex columns
            if hasattr(df.columns, 'nlevels') and df.columns.nlevels > 1:
                df.columns = df.columns.droplevel(1)
            df.columns = [c.lower() for c in df.columns]
            return df
        except ConnectionError as e:
            logger.warning(f"Network error fetching {symbol}: {e}")
        except ValueError as e:
            logger.warning(f"Invalid data for {symbol}: {e}")
        except Exception as e:
            logger.debug(f"Error fetching {symbol}: {type(e).__name__}: {e}")
        return None

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate ATR."""
        if len(df) < period:
            return 0.0
        high = df['high']
        low = df['low']
        close = df['close']
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return float(tr.rolling(period).mean().iloc[-1])

    # =========================================================================
    # COMMISSION CALCULATION
    # =========================================================================

    def _calculate_commission(self, shares: float, price: float, symbol: str) -> float:
        """Calculate realistic commission including spread and slippage."""
        value = shares * price

        if symbol.endswith('-USD'):
            # Crypto: flat percentage (like Binance/IBKR crypto)
            # 0.10% base + 0.02% spread + 0.02% slippage = 0.14% total
            return max(0.50, value * 0.0014)  # min $0.50
        elif symbol in LEVERAGED_ETFS:
            # Leveraged ETFs: IBKR rate + wider spread
            base = max(1.0, min(shares * 0.005, value * 0.01))
            spread = value * 0.0004  # 0.04%
            slippage = value * 0.0003  # 0.03%
            return base + spread + slippage
        else:
            # Stocks: IBKR rate ($0.005/share, min $1, max 1%)
            base = max(1.0, min(shares * 0.005, value * 0.01))
            spread = value * 0.0002  # 0.02%
            slippage = value * 0.0002  # 0.02%
            return base + spread + slippage

    # =========================================================================
    # SYMBOL CLASSIFICATION
    # =========================================================================

    def _is_crypto(self, symbol: str) -> bool:
        return symbol.endswith('-USD')

    def _is_european(self, symbol: str) -> bool:
        return symbol in EUROPEAN_SYMBOLS

    def _is_asian(self, symbol: str) -> bool:
        return symbol in ASIAN_SYMBOLS

    def _is_us_stock(self, symbol: str) -> bool:
        if self._is_crypto(symbol):
            return False
        if self._is_european(symbol):
            return False
        if self._is_asian(symbol):
            return False
        return True

    def _get_timeframe(self, symbol: str) -> str:
        return self.validated_symbols.get(symbol, '4h' if self._is_crypto(symbol) else '5m')

    # =========================================================================
    # MARKET HOURS
    # =========================================================================

    def _is_us_market_open(self) -> bool:
        """
        Check if US market is open.

        Returns False (fail-close) on error to avoid trading when unsure.
        """
        try:
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            # weekday(): 0=Mon, 1=Tue, ..., 5=Sat, 6=Sun
            if now_et.weekday() >= 5:  # Saturday or Sunday
                return False
            time_decimal = now_et.hour + now_et.minute / 60
            return 9.5 <= time_decimal <= 16.0
        except ImportError:
            logger.warning("pytz not installed - cannot check market hours")
            return False  # Fail-close: don't trade if we can't verify
        except Exception as e:
            logger.error(f"Error checking market hours: {e}")
            return False  # Fail-close: don't trade if we can't verify

    def _should_close_us_positions(self) -> bool:
        """
        Check if we're in the closing period (3:50 PM - 4:00 PM ET).

        Returns False on error (safe default - don't force close).
        """
        try:
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            time_decimal = now_et.hour + now_et.minute / 60
            return 15.833 <= time_decimal <= 16.0
        except ImportError:
            logger.warning("pytz not installed - cannot check closing time")
            return False
        except Exception as e:
            logger.error(f"Error checking closing time: {e}")
            return False

    # =========================================================================
    # ENTRY CRITERIA
    # =========================================================================

    def _check_base_entry_criteria(self, signal: Dict, portfolio: Portfolio) -> Tuple[bool, str]:
        """
        Common entry checks for ALL portfolios:
        - No existing position
        - Cooldown check
        - Position limits (total, crypto, stock)
        - EOD check (no entries near market close)
        """
        symbol = signal['symbol']

        # EOD check - don't enter if market is about to close (avoid overnight positions)
        should_close_eod, eod_reason = self.calendar.should_close_for_eod(symbol, minutes_before_close=30)
        if should_close_eod:
            return False, f"EOD: {eod_reason}"

        # Already have position
        if symbol in portfolio.positions:
            return False, "Already have position"

        # Cooldown check
        if symbol in portfolio.recently_closed:
            cooldown_end = portfolio.recently_closed[symbol] + timedelta(minutes=REOPEN_COOLDOWN_MINUTES)
            if datetime.now() < cooldown_end:
                return False, "Cooldown active"

        # Position limits (European symbols get +1 slot as priority)
        max_pos = MAX_POSITIONS + 1 if self._is_european(symbol) else MAX_POSITIONS
        if len(portfolio.positions) >= max_pos:
            return False, "Max positions reached"

        counts = portfolio.count_by_type()
        if self._is_crypto(symbol) and counts['crypto'] >= MAX_CRYPTO_POSITIONS:
            return False, "Max crypto positions"
        if self._is_us_stock(symbol) and counts['stock'] >= MAX_STOCK_POSITIONS:
            return False, "Max stock positions"

        return True, "OK"

    def _can_enter_aggressive(self, signal: Dict, portfolio: Portfolio) -> Tuple[bool, str]:
        """AGGRESSIVE: EXCELLENT only, score > 35, no filters."""
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        # Quality: EXCELLENT only
        if signal.get('entry_quality') != 'EXCELLENT':
            return False, "Not EXCELLENT quality"

        # Score threshold
        if abs(signal.get('score', 0)) < AGGRESSIVE_MIN_SCORE:
            return False, f"Score below {AGGRESSIVE_MIN_SCORE}"

        return True, "OK"

    def _can_enter_conservative(self, signal: Dict, portfolio: Portfolio) -> Tuple[bool, str]:
        """CONSERVATIVE: EXCELLENT/GOOD, score > 40, regime + calendar + sector filters."""
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        symbol = signal['symbol']

        # Quality: EXCELLENT or GOOD
        if signal.get('entry_quality') not in ['EXCELLENT', 'GOOD']:
            return False, "Not EXCELLENT/GOOD quality"

        # Score threshold
        if abs(signal.get('score', 0)) < CONSERVATIVE_MIN_SCORE:
            return False, f"Score below {CONSERVATIVE_MIN_SCORE}"

        # Direction (score=0 is NEUTRAL, should not trade but default to long if somehow passed)
        direction = 'long' if signal.get('score', 0) >= 0 else 'short'

        # Regime filter for leveraged ETFs
        trend = self.current_regime
        if symbol in INVERSE_ETFS:
            if trend == 'BULL' and direction == 'long':
                return False, "Inverse ETF blocked in BULL"
        elif symbol in BULL_ETFS:
            if trend != 'BULL' and direction == 'long':
                return False, f"Bull ETF blocked in {trend}"

        # Sector regime filter
        can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(symbol, direction)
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
            sector_counts = portfolio.get_sector_counts()
            if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                return False, f"Max {sector} positions"

        # Quantum stocks excluded from CONSERVATIVE (backtest shows 49% WR with quantum vs 64% without)
        if symbol in QUANTUM_SYMBOLS:
            return False, "Quantum excluded from CON"

        # Leveraged ETF limit
        if symbol in LEVERAGED_ETFS:
            lev_count = sum(1 for s in portfolio.positions if s in LEVERAGED_ETFS)
            if lev_count >= MAX_LEVERAGED_ETFS:
                return False, "Max leveraged ETF positions"

        return True, "OK"

    def _can_enter_crazy(self, signal: Dict, portfolio: Portfolio) -> Tuple[bool, str]:
        """CRAZY: Not POOR, score >= 20, basic limits only (testing mode)."""
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        # Quality: anything except POOR
        if signal.get('entry_quality') == 'POOR':
            return False, "POOR quality"

        # Score threshold
        if abs(signal.get('score', 0)) < CRAZY_MIN_SCORE:
            return False, f"Score below {CRAZY_MIN_SCORE}"

        return True, "OK"

    # =========================================================================
    # POSITION MANAGEMENT
    # =========================================================================

    def _enter_position(self, portfolio: Portfolio, signal: Dict) -> Optional[Position]:
        """Enter a position in a portfolio."""
        symbol = signal['symbol']
        entry_price = signal['entry_price']
        shares = signal['shares']
        direction = 'long' if signal['score'] >= 0 else 'short'

        # Calculate commission
        commission = self._calculate_commission(shares, entry_price, symbol)
        total_cost = (shares * entry_price) + commission

        if total_cost > portfolio.cash:
            return None

        # Create position
        position = Position(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            shares=shares,
            stop_loss=signal['stop_loss'],
            target=signal['target'],
            entry_time=datetime.now(),
            entry_commission=commission,
            atr=signal.get('atr', 0),
            current_price=entry_price,
            highest_price=entry_price,
            lowest_price=entry_price,
            signal_quality=signal.get('entry_quality', ''),
            signal_score=signal.get('score', 0),
        )

        # Deduct from cash
        portfolio.cash -= total_cost
        portfolio.total_commissions += commission
        portfolio.positions[symbol] = position

        return position

    def _exit_position(self, portfolio: Portfolio, symbol: str, reason: str,
                        exit_price_override: Optional[float] = None) -> Optional[Trade]:
        """Exit a position from a portfolio.

        Args:
            portfolio: The portfolio containing the position
            symbol: Symbol to exit
            reason: Exit reason (STOP_LOSS, TRAILING_STOP, TARGET, etc.)
            exit_price_override: If provided, use this price instead of current_price
                                (used for stop/target exits to ensure execution at limit price)
        """
        if symbol not in portfolio.positions:
            return None

        position = portfolio.positions[symbol]
        # Use override price for stop/target exits, otherwise use current market price
        exit_price = exit_price_override if exit_price_override is not None else position.current_price
        exit_time = datetime.now()

        # Calculate commission
        exit_commission = self._calculate_commission(position.shares, exit_price, symbol)

        # Calculate P&L
        if position.direction == 'long':
            gross_pnl = (exit_price - position.entry_price) * position.shares
            pnl_pct = ((exit_price - position.entry_price) / position.entry_price) * 100 if position.entry_price > 0 else 0
        else:
            gross_pnl = (position.entry_price - exit_price) * position.shares
            pnl_pct = ((position.entry_price - exit_price) / position.entry_price) * 100 if position.entry_price > 0 else 0

        pnl = gross_pnl - position.entry_commission - exit_commission

        # Create trade record
        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=position.shares,
            entry_time=position.entry_time,
            exit_time=exit_time,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_commission=position.entry_commission,
            exit_commission=exit_commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
        )

        # Return cash
        if position.direction == 'long':
            portfolio.cash += (position.shares * exit_price) - exit_commission
        else:
            portfolio.cash += (position.shares * position.entry_price) + gross_pnl - exit_commission

        portfolio.total_commissions += exit_commission
        portfolio.trades.append(trade)
        portfolio.recently_closed[symbol] = exit_time

        del portfolio.positions[symbol]

        return trade

    def _update_position(self, position: Position, price: float, use_calendar: bool = False) -> Tuple[Optional[str], Optional[float]]:
        """Update position with new price. Returns (exit_reason, exit_price) if should close."""
        position.current_price = price

        # Check for EOD close (avoid overnight positions for non-crypto) - CONSERVATIVE only
        if use_calendar:
            should_close_eod, eod_reason = self.calendar.should_close_for_eod(position.symbol, minutes_before_close=15)
            if should_close_eod:
                return (f"EOD_CLOSE ({eod_reason})", price)

        # Track high/low
        if price > position.highest_price:
            position.highest_price = price
        if price < position.lowest_price:
            position.lowest_price = price

        pnl_pct = position.get_pnl_pct(price)

        # Determine ATR multiplier for trailing
        if position.symbol in LEVERAGED_ETFS:
            atr_mult = ATR_TRAIL_LEVERAGED
        elif self._is_crypto(position.symbol):
            atr_mult = ATR_TRAIL_CRYPTO
        else:
            atr_mult = ATR_TRAIL_STOCK

        # Move to breakeven if profit > threshold (with epsilon tolerance to avoid toggling)
        # Breakeven price covers entry + estimated exit commissions
        if pnl_pct >= (BREAKEVEN_PCT - FLOAT_EPSILON) and not position.at_breakeven:
            # Calculate true breakeven price that covers round-trip commissions
            exit_commission_estimate = position.entry_commission  # Approximate
            total_commissions = position.entry_commission + exit_commission_estimate
            commission_per_share = total_commissions / position.shares if position.shares > 0 else 0

            if position.direction == 'long':
                breakeven_price = position.entry_price + commission_per_share
                position.trailing_stop = max(position.trailing_stop or 0, breakeven_price)
            else:
                breakeven_price = position.entry_price - commission_per_share
                position.trailing_stop = min(position.trailing_stop or float('inf'), breakeven_price)
            position.at_breakeven = True

        # ATR-based trailing stop
        if position.atr > 0 and position.at_breakeven:
            trail_distance = position.atr * atr_mult
            if position.direction == 'long':
                new_trail = position.highest_price - trail_distance
                if position.trailing_stop is None or new_trail > position.trailing_stop:
                    position.trailing_stop = new_trail
            else:
                new_trail = position.lowest_price + trail_distance
                if position.trailing_stop is None or new_trail < position.trailing_stop:
                    position.trailing_stop = new_trail

        # Check stop loss - use stop price as exit price for realistic execution
        stop = position.trailing_stop or position.stop_loss
        if position.direction == 'long':
            if price <= stop:
                reason = "STOP_LOSS" if not position.at_breakeven else "TRAILING_STOP"
                return (reason, stop)
        else:
            if price >= stop:
                reason = "STOP_LOSS" if not position.at_breakeven else "TRAILING_STOP"
                return (reason, stop)

        # Check target - use target price as exit price
        if position.direction == 'long':
            if price >= position.target:
                return ("TARGET", position.target)
        else:
            if price <= position.target:
                return ("TARGET", position.target)

        return (None, None)

    # =========================================================================
    # SCANNING
    # =========================================================================

    def scan_for_signals(self) -> List[Dict]:
        """Scan all validated symbols for signals."""
        signals = []

        # Group by timeframe
        by_timeframe = {}
        for symbol, tf in self.validated_symbols.items():
            by_timeframe.setdefault(tf, []).append(symbol)

        for timeframe, symbols in by_timeframe.items():
            # Check market hours for non-crypto
            if timeframe != '4h':  # Non-crypto
                if not self._is_us_market_open():
                    continue

            period = "60d" if timeframe == '4h' else "5d"

            for symbol in symbols:
                try:
                    df = self._fetch_data(symbol, period=period, interval=timeframe)
                    if df is None or len(df) < 50:
                        continue

                    signal = self.strategy.generate_signal(df, symbol)
                    if signal is None:
                        continue

                    # Validate signal fields
                    if signal.price is None or signal.price <= 0:
                        logger.warning(f"Invalid price for {symbol}: {signal.price}")
                        continue

                    if signal.stop_loss is None or signal.stop_loss <= 0:
                        logger.warning(f"Invalid stop_loss for {symbol}: {signal.stop_loss}")
                        continue

                    if signal.target is None or signal.target <= 0:
                        logger.warning(f"Invalid target for {symbol}: {signal.target}")
                        continue

                    if signal.score is None or not (-100 <= signal.score <= 100):
                        logger.warning(f"Invalid score for {symbol}: {signal.score}")
                        continue

                    # Calculate position size (guard against invalid price)
                    if signal.price <= 0:
                        logger.warning(f"Invalid price for {symbol}: {signal.price}")
                        continue
                    equity = min(self.aggressive.get_equity(), self.conservative.get_equity(), self.crazy.get_equity())
                    max_position = equity * (MAX_POSITION_PCT / 100)
                    shares = max_position / signal.price

                    # Calculate ATR
                    atr = self._calculate_atr(df)

                    signals.append({
                        'symbol': symbol,
                        'score': signal.score,
                        'direction': signal.direction,
                        'entry_quality': signal.entry_quality,
                        'entry_price': signal.price,
                        'stop_loss': signal.stop_loss,
                        'target': signal.target,
                        'shares': shares,
                        'atr': atr,
                        'timeframe': timeframe,
                    })

                except (ConnectionError, TimeoutError) as e:
                    logger.warning(f"Network error scanning {symbol}: {e}")
                except (ValueError, KeyError, IndexError) as e:
                    logger.warning(f"Data error scanning {symbol}: {e}")
                except Exception as e:
                    logger.error(f"Unexpected error scanning {symbol}: {type(e).__name__}: {e}")

        return signals

    # =========================================================================
    # MAIN CYCLE
    # =========================================================================

    def run_cycle(self):
        """Run one trading cycle."""
        # Update regime
        regime = self.regime_detector.get_full_regime()
        self.current_regime = regime.trend_regime.value  # BULL, BEAR, SIDEWAYS

        # Close US positions before market close
        if self._should_close_us_positions():
            self._close_us_positions()

        # Check sector movements
        self._check_sector_movements()

        # Update existing positions (both portfolios)
        self._update_all_positions()

        # Scan for new signals
        signals = self.scan_for_signals()

        # Save scanned signals for Telegram display
        self._save_signals(signals)

        # Process signals for both portfolios
        for signal in signals:
            symbol = signal['symbol']
            score = signal.get('score', 0)
            quality = signal.get('entry_quality', '')
            direction = signal.get('direction', 'long')

            # Log the signal
            self._log_decision('SIGNAL', 'BOTH', symbol,
                score=score, quality=quality, direction=direction,
                price=signal.get('entry_price', 0))

            # Try aggressive entry
            can_agg, reason_agg = self._can_enter_aggressive(signal, self.aggressive)
            if can_agg:
                pos = self._enter_position(self.aggressive, signal)
                if pos:
                    logger.info(f"[AGG] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f}")
                    self.telegram.send(f"[V3-AGG] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f}")
                    self._log_decision('ENTER', 'AGG', symbol,
                        score=score, quality=quality, direction=direction,
                        price=pos.entry_price, shares=pos.shares,
                        stop_loss=pos.stop_loss, target=pos.target)
            else:
                self._log_decision('SKIP', 'AGG', symbol,
                    score=score, quality=quality, reason=reason_agg)

            # Try conservative entry
            can_con, reason_con = self._can_enter_conservative(signal, self.conservative)
            if can_con:
                pos = self._enter_position(self.conservative, signal)
                if pos:
                    logger.info(f"[CON] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f}")
                    self.telegram.send(f"[V3-CON] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f}")
                    self._log_decision('ENTER', 'CON', symbol,
                        score=score, quality=quality, direction=direction,
                        price=pos.entry_price, shares=pos.shares,
                        stop_loss=pos.stop_loss, target=pos.target)
            else:
                self._log_decision('SKIP', 'CON', symbol,
                    score=score, quality=quality, reason=reason_con)

            # Try crazy entry (testing mode)
            can_crazy, reason_crazy = self._can_enter_crazy(signal, self.crazy)
            if can_crazy:
                pos = self._enter_position(self.crazy, signal)
                if pos:
                    logger.info(f"[CRAZY] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f}")
                    self.telegram.send(f"[V3-CRAZY] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f}")
                    self._log_decision('ENTER', 'CRAZY', symbol,
                        score=score, quality=quality, direction=direction,
                        price=pos.entry_price, shares=pos.shares,
                        stop_loss=pos.stop_loss, target=pos.target)
            else:
                self._log_decision('SKIP', 'CRAZY', symbol,
                    score=score, quality=quality, reason=reason_crazy)

        # Save state
        self.save_state()
        self.last_scan_time = datetime.now()

    def _get_portfolio_tag(self, portfolio: Portfolio) -> str:
        """Get short tag for portfolio name."""
        return {"aggressive": "AGG", "conservative": "CON", "crazy": "CRAZY"}.get(portfolio.name, portfolio.name.upper())

    def _update_all_positions(self):
        """Update all positions in all portfolios."""
        for portfolio in [self.aggressive, self.conservative, self.crazy]:
            # Only CONSERVATIVE uses calendar-based exits (EOD_CLOSE)
            use_calendar = (portfolio.name == "conservative")
            for symbol in list(portfolio.positions.keys()):
                price = self._get_current_price(symbol)
                if price is None:
                    continue

                position = portfolio.positions[symbol]
                exit_reason, exit_price = self._update_position(position, price, use_calendar=use_calendar)

                if exit_reason:
                    trade = self._exit_position(portfolio, symbol, exit_reason, exit_price)
                    if trade:
                        tag = self._get_portfolio_tag(portfolio)
                        emoji = "WIN" if trade.pnl > 0 else "LOSS"
                        logger.info(f"[{tag}] EXIT {symbol} - {exit_reason} - ${trade.pnl:+.2f} ({emoji})")
                        self.telegram.send(f"[V3-{tag}] EXIT {symbol} ${trade.pnl:+.2f} ({exit_reason})")
                        self._log_decision('EXIT', tag, symbol,
                            reason=exit_reason, pnl=trade.pnl, pnl_pct=trade.pnl_pct,
                            entry_price=trade.entry_price, exit_price=trade.exit_price,
                            duration_mins=int((trade.exit_time - trade.entry_time).total_seconds() / 60))

    def _close_us_positions(self):
        """Close US stock positions before market close - CONSERVATIVE only."""
        # Only CONSERVATIVE uses calendar-based exits
        portfolio = self.conservative
        for symbol in list(portfolio.positions.keys()):
            if self._is_us_stock(symbol):
                trade = self._exit_position(portfolio, symbol, "US_MARKET_CLOSE")
                if trade:
                    tag = self._get_portfolio_tag(portfolio)
                    logger.info(f"[{tag}] MARKET CLOSE {symbol} - ${trade.pnl:+.2f}")
                    self._log_decision('EXIT', tag, symbol,
                        reason="US_MARKET_CLOSE", pnl=trade.pnl, pnl_pct=trade.pnl_pct,
                        entry_price=trade.entry_price, exit_price=trade.exit_price)

    def _check_sector_movements(self):
        """Check for sector movements and exit early if needed."""
        for portfolio in [self.aggressive, self.conservative, self.crazy]:
            for symbol in list(portfolio.positions.keys()):
                if symbol not in SECTOR_CORRELATIONS:
                    continue

                position = portfolio.positions[symbol]
                sector_info = SECTOR_CORRELATIONS[symbol]
                underlying = sector_info['underlying']
                correlation = sector_info['correlation']

                try:
                    ticker = yf.Ticker(underlying)
                    hist = ticker.history(period='1d', interval='5m')
                    if hist.empty:
                        continue

                    open_price = float(hist['Open'].iloc[0])
                    current_price = float(hist['Close'].iloc[-1])

                    # Validate prices before division
                    if open_price <= 0:
                        logger.warning(f"Invalid open price for {underlying}: {open_price}")
                        continue

                    change_pct = ((current_price - open_price) / open_price) * 100

                    # Check if sector moving against us
                    is_long = position.direction == 'long'
                    move_against = (
                        (is_long and correlation == -1 and change_pct > SECTOR_MOVE_THRESHOLD) or
                        (is_long and correlation == 1 and change_pct < -SECTOR_MOVE_THRESHOLD) or
                        (not is_long and correlation == -1 and change_pct < -SECTOR_MOVE_THRESHOLD) or
                        (not is_long and correlation == 1 and change_pct > SECTOR_MOVE_THRESHOLD)
                    )

                    if move_against:
                        pnl_pct = position.get_pnl_pct(position.current_price)
                        if pnl_pct < 2.0:
                            trade = self._exit_position(portfolio, symbol, f"SECTOR_MOVE:{underlying}")
                            if trade:
                                tag = self._get_portfolio_tag(portfolio)
                                logger.warning(f"[{tag}] SECTOR EXIT {symbol} - {underlying} {change_pct:+.1f}%")
                                self._log_decision('EXIT', tag, symbol,
                                    reason=f"SECTOR_MOVE:{underlying}", sector_change_pct=change_pct,
                                    pnl=trade.pnl, pnl_pct=trade.pnl_pct)

                except (ConnectionError, TimeoutError) as e:
                    logger.warning(f"Network error checking sector {underlying}: {e}")
                except (ValueError, KeyError, IndexError) as e:
                    logger.debug(f"Data error checking sector {underlying}: {e}")
                except Exception as e:
                    logger.error(f"Unexpected error checking sector {underlying}: {type(e).__name__}: {e}")

    # =========================================================================
    # STATUS
    # =========================================================================

    def print_status(self):
        """Print status of all portfolios."""
        print("\n" + "=" * 70)
        print("PAPER TRADER V3 - TRIPLE PORTFOLIO STATUS")
        print("=" * 70)

        for portfolio in [self.aggressive, self.conservative, self.crazy]:
            data = portfolio.to_dict()
            name = {"aggressive": "AGGRESSIVE", "conservative": "CONSERVATIVE", "crazy": "CRAZY"}.get(portfolio.name, portfolio.name.upper())

            print(f"\n[{name}]")
            print(f"  Equity: ${data['equity']:,.2f}")
            print(f"  Cash: ${data['cash']:,.2f}")
            print(f"  P&L: ${data['total_pnl']:+,.2f} ({data['pnl_pct']:+.2f}%)")
            print(f"  Trades: {data['total_trades']} (W:{data['wins']} L:{data['losses']})")
            print(f"  Win Rate: {data['win_rate']:.1f}%")
            print(f"  Positions: {data['open_positions']}")
            for p in data['position_details']:
                print(f"    {p['symbol']}: {p['direction'].upper()} @ ${p['entry_price']:.4f} -> ${p['current_price']:.4f} (${p['pnl']:+.2f})")

        print(f"\nRegime: {self.current_regime}")
        print("=" * 70)

    # =========================================================================
    # MAIN LOOP
    # =========================================================================

    def run(self, interval: int = 300):
        """Main trading loop with graceful shutdown handling."""
        # Shutdown flag for graceful termination
        self._shutdown_requested = False

        def handle_shutdown(signum, frame):
            """Handle SIGTERM/SIGINT for graceful shutdown."""
            sig_name = signal.Signals(signum).name
            logger.info(f"Received {sig_name}, initiating graceful shutdown...")
            self._shutdown_requested = True

        # Register signal handlers
        signal.signal(signal.SIGTERM, handle_shutdown)
        signal.signal(signal.SIGINT, handle_shutdown)

        # Register atexit handler for extra safety
        def cleanup():
            if hasattr(self, '_cleanup_done') and self._cleanup_done:
                return
            logger.info("Atexit cleanup running...")
            self.save_state()
            write_heartbeat("stopped", self.aggressive, self.conservative, self.crazy)
        atexit.register(cleanup)

        logger.info("=" * 50)
        logger.info("PAPER TRADER V3 STARTING")
        logger.info("=" * 50)
        logger.info(f"Scan interval: {interval}s")
        logger.info(f"Kill switch: {KILL_SWITCH_FILE}")
        logger.info("=" * 50)

        self.telegram.send("<b>TRADEBOT V3 STARTED</b>\n\nTriple portfolio: AGGRESSIVE vs CONSERVATIVE vs CRAZY")

        # Initial heartbeat
        write_heartbeat("starting", self.aggressive, self.conservative, self.crazy)

        last_heartbeat = time.time()
        last_cleanup = time.time()
        cycle_count = 0

        try:
            while not self._shutdown_requested:
                cycle_count += 1

                # Kill switch check
                if KILL_SWITCH_FILE.exists():
                    logger.warning("KILL SWITCH ACTIVE")
                    write_heartbeat("paused", self.aggressive, self.conservative, self.crazy)
                    time.sleep(30)
                    continue

                # Run cycle
                try:
                    logger.info(f"Starting cycle {cycle_count}...")
                    self.run_cycle()
                    logger.info(f"Cycle {cycle_count} completed")
                except Exception as e:
                    logger.error(f"Cycle error: {e}", exc_info=True)

                # Heartbeat
                if time.time() - last_heartbeat >= HEARTBEAT_INTERVAL:
                    write_heartbeat("running", self.aggressive, self.conservative, self.crazy)
                    last_heartbeat = time.time()

                # Periodic cleanup (every hour)
                if time.time() - last_cleanup >= 3600:
                    self._cleanup_old_data()
                    last_cleanup = time.time()

                # Hourly log
                if cycle_count % 12 == 0:
                    agg_eq = self.aggressive.get_equity()
                    con_eq = self.conservative.get_equity()
                    logger.info(f"Hourly: AGG=${agg_eq:,.2f} CON=${con_eq:,.2f}")

                # Sleep in small increments to respond faster to shutdown
                for _ in range(interval):
                    if self._shutdown_requested:
                        break
                    time.sleep(1)

        except KeyboardInterrupt:
            logger.info("KeyboardInterrupt received")

        finally:
            logger.info("Performing graceful shutdown...")
            self._cleanup_done = True
            self.save_state()
            write_heartbeat("stopped", self.aggressive, self.conservative, self.crazy)
            self.telegram.send("<b>TRADEBOT V3 STOPPED</b>")
            logger.info("Shutdown complete")

    def _cleanup_old_data(self) -> None:
        """Clean up old data to prevent memory leaks."""
        now = datetime.now()
        cleanup_threshold = timedelta(hours=24)

        # Clean up recently_closed entries older than 24 hours
        for portfolio in [self.aggressive, self.conservative, self.crazy]:
            old_entries = [
                symbol for symbol, close_time in portfolio.recently_closed.items()
                if now - close_time > cleanup_threshold
            ]
            for symbol in old_entries:
                del portfolio.recently_closed[symbol]

        if old_entries:
            logger.info(f"Cleaned up {len(old_entries)} old recently_closed entries")


# =============================================================================
# HELPERS
# =============================================================================

class TelegramNotifier:
    """Simple Telegram notifier with proper error logging."""

    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        self.enabled = bool(self.token and self.chat_id)

    def send(self, message: str) -> bool:
        """Send message to Telegram. Returns True if successful."""
        if not self.enabled:
            return False
        try:
            import requests
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            response = requests.post(url, data={
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML'
            }, timeout=10)
            response.raise_for_status()
            return True
        except requests.Timeout:
            logger.warning("Telegram send timeout")
        except requests.ConnectionError as e:
            logger.warning(f"Telegram connection error: {e}")
        except requests.HTTPError as e:
            logger.error(f"Telegram HTTP error: {e.response.status_code}")
        except Exception as e:
            logger.error(f"Telegram send error: {type(e).__name__}: {e}")
        return False


def write_heartbeat(status: str, aggressive: Portfolio, conservative: Portfolio, crazy: Portfolio = None) -> bool:
    """Write heartbeat file. Returns True if successful."""
    try:
        data = {
            'daemon': 'paper_trader_v3',
            'status': status,
            'timestamp': datetime.now().isoformat(),
            'aggressive': {
                'positions': len(aggressive.positions),
                'equity': aggressive.get_equity(),
            },
            'conservative': {
                'positions': len(conservative.positions),
                'equity': conservative.get_equity(),
            }
        }
        if crazy:
            data['crazy'] = {
                'positions': len(crazy.positions),
                'equity': crazy.get_equity(),
            }
        with open(HEARTBEAT_FILE, 'w') as f:
            json.dump(data, f, indent=2)
        return True
    except PermissionError as e:
        logger.error(f"Permission denied writing heartbeat: {e}")
    except IOError as e:
        logger.error(f"IO error writing heartbeat: {e}")
    except Exception as e:
        logger.error(f"Error writing heartbeat: {type(e).__name__}: {e}")
    return False


def check_kill_switch() -> bool:
    return KILL_SWITCH_FILE.exists()


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="Paper Trader V3 - Dual Portfolio")
    parser.add_argument('--capital', type=float, default=10000, help='Initial capital per portfolio')
    parser.add_argument('--status', action='store_true', help='Show status')
    parser.add_argument('--interval', type=int, default=300, help='Scan interval (seconds)')
    parser.add_argument('--reset', action='store_true', help='Reset both portfolios')

    args = parser.parse_args()

    if args.reset:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
        print("Portfolios reset")
        return

    trader = PaperTraderV3(initial_capital=args.capital)

    if args.status:
        trader.print_status()
    else:
        trader.run(interval=args.interval)


if __name__ == '__main__':
    main()
