#!/usr/bin/env python3
"""
Tradebot 2.0 - Paper Trader v2
===============================
Complete overhaul with professional-grade components.

Improvements over v1:
- Market regime detection (only trade in favorable conditions)
- Trend pullback strategy (simplified, proven entries)
- Portfolio correlation management
- Event calendar integration
- Alternative data (sentiment, on-chain)
- Strategy health monitoring with auto-pause
- Smart execution (scaled entries, partial profits)

Usage:
    python paper_trader_v2.py                    # Run auto mode
    python paper_trader_v2.py --status           # Show status
    python paper_trader_v2.py --health           # Show strategy health
    python paper_trader_v2.py --backtest AAPL    # Quick backtest
"""

import argparse
import os
import sys
import time
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field

# =============================================================================
# Logging Setup
# =============================================================================
LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.FileHandler(LOG_DIR / "paper_trader_v2.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# =============================================================================
# Operational Robustness Constants
# =============================================================================
# Kill switch: Create this file to stop all trading immediately
KILL_SWITCH_FILE = Path(__file__).parent / "STOP_TRADING"

# Heartbeat: Updated every cycle to show daemon is alive
HEARTBEAT_FILE = Path(__file__).parent / "data" / "heartbeat_v2.json"
HEARTBEAT_INTERVAL = 60  # seconds

# Max time without heartbeat before considered dead (for watchdog)
HEARTBEAT_TIMEOUT = 300  # 5 minutes

# Load environment variables
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

sys.path.insert(0, str(Path(__file__).parent))

# Core imports
import time
import yfinance as yf
import pandas as pd
import numpy as np

# V2 Components
from src.regime.market_regime import MarketRegimeDetector, TrendRegime, VolatilityRegime
from src.signals.unified_scorer import UnifiedSignalScorer  # Proven 58.9% WR
from src.portfolio.portfolio_manager import PortfolioManager, CorrelationManager, DynamicPositionSizer
from src.calendar.trading_calendar import TradingCalendar
from src.data.alternative_data import AlternativeData, SentimentLevel
from src.monitoring.strategy_monitor import StrategyMonitor, PerformanceTracker, HealthStatus
from src.execution.smart_execution import SmartExecution, OrderManager

# Memory system for learning from trades
try:
    from src.memory import TradeMemoryManager, MarketConditions, TradeDecision, TradeOutcome
    MEMORY_AVAILABLE = True
except ImportError:
    MEMORY_AVAILABLE = False

# Telegram notifications
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


@dataclass
class TradeRecord:
    """Record of a completed trade with tracking metadata"""
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    entry_time: datetime
    exit_time: datetime
    exit_reason: str
    commission: float = 0.0  # Total commission (entry + exit)
    entry_commission: float = 0.0  # Commission paid at entry
    exit_commission: float = 0.0  # Commission paid at exit
    # Tracking fields for metrics
    signal_quality: str = "UNKNOWN"  # EXCELLENT, GOOD, FAIR, POOR
    signal_score: float = 0.0  # -100 to +100
    asset_type: str = "stock"  # stock, crypto, etf, leveraged_etf
    sector: str = "unknown"  # quantum, semiconductor, biotech, etc.
    holding_hours: float = 0.0  # Duration of trade
    max_favorable: float = 0.0  # Max profit during trade (%)
    max_adverse: float = 0.0  # Max drawdown during trade (%)


# Commission structure (IBKR Tiered pricing approximation)
# Stocks: $0.005/share, min $1, max 0.5% of trade value
COMMISSION_PER_SHARE = 0.005
COMMISSION_MIN = 1.0
COMMISSION_MAX_PCT = 0.005  # 0.5% of trade value
# Crypto: 0.15% of trade value (IB charges 0.12-0.18%)
CRYPTO_COMMISSION_PCT = 0.0015  # 0.15%
# Additional transaction costs
# Breakeven needs to cover round-trip costs:
# - Stocks: ~0.35% round trip (2x commission + slippage + spread)
# - Crypto: ~0.40% round trip (2x 0.15% + slippage + spread)
# Conservative: 1.85% covers costs + small buffer
BREAKEVEN_PCT = 1.85  # Move stop to breakeven at this profit %
TRAILING_ACTIVATION_PCT = 2.5  # Activate trailing stop at this profit %

# Base slippage and spread (overridden by dynamic calculation)
BASE_SLIPPAGE_PCT = 0.0005  # 0.05% base slippage
BASE_SPREAD_PCT = 0.0002    # 0.02% base spread

# Risk limits
MAX_LEVERAGED_ETFS = 1  # Max 1 leveraged ETF position at a time (high risk)
MAX_CORRELATED_CRYPTO = 3  # Max 3 crypto positions
MAX_QUANTUM_STOCKS = 2  # Max 2 quantum computing stocks (highly correlated)
MAX_PER_SECTOR = 2  # Max 2 positions per sector

# Quantum computing stocks - highly correlated, speculative
QUANTUM_STOCKS = {
    'IONQ',   # IonQ
    'RGTI',   # Rigetti Computing
    'QBTS',   # D-Wave Quantum
    'ARQQ',   # Arqit Quantum
    'QUBT',   # Quantum Computing Inc
}

# Sector classification for concentration limits
SECTOR_MAP = {
    # Quantum Computing
    'IONQ': 'quantum', 'RGTI': 'quantum', 'QBTS': 'quantum',
    'ARQQ': 'quantum', 'QUBT': 'quantum',
    # Semiconductors
    'SOXS': 'semiconductor', 'SOXL': 'semiconductor',
    'NVDA': 'semiconductor', 'AMD': 'semiconductor', 'INTC': 'semiconductor',
    # Biotech
    'LABD': 'biotech', 'LABU': 'biotech',
    'MRNA': 'biotech', 'BNTX': 'biotech',
    # Fintech / Trading platforms
    'HOOD': 'fintech', 'COIN': 'fintech', 'SQ': 'fintech',
    # EV / Autonomous
    'TSLA': 'ev', 'RIVN': 'ev', 'LCID': 'ev', 'LAZR': 'ev',
    # Broad Market ETFs
    'SPY': 'market', 'QQQ': 'market', 'IWM': 'market',
    'TZA': 'market', 'SPXS': 'market', 'TQQQ': 'market',
    # China
    'YANG': 'china', 'YINN': 'china', 'FXI': 'china',
    # Energy
    'ERY': 'energy', 'USO': 'energy', 'XLE': 'energy',
    # Crypto (all grouped)
    'BTC-USD': 'crypto', 'ETH-USD': 'crypto', 'SOL-USD': 'crypto',
    'AVAX-USD': 'crypto', 'ATOM-USD': 'crypto', 'NEAR-USD': 'crypto',
    'LINK-USD': 'crypto', 'DOT-USD': 'crypto', 'SAND-USD': 'crypto',
    'AAVE-USD': 'crypto', 'UNI-USD': 'crypto', 'MATIC-USD': 'crypto',
    'ADA-USD': 'crypto', 'XRP-USD': 'crypto', 'DOGE-USD': 'crypto',
    # European Banking
    'HSBA.L': 'eu_banking', 'BARC.L': 'eu_banking', 'LLOY.L': 'eu_banking',
    'SAN.MC': 'eu_banking', 'BBVA.MC': 'eu_banking', 'BNP.PA': 'eu_banking',
    'UCG.MI': 'eu_banking',
    # European Defense/Aerospace
    'BA.L': 'eu_defense', 'RR.L': 'eu_defense',
    # European Mining
    'RIO.L': 'eu_mining',
    # European Telecom
    'TEF.MC': 'eu_telecom',
    # European Energy/Utilities
    'RWE.DE': 'eu_energy', 'IBE.MC': 'eu_energy', 'ENEL.MI': 'eu_energy',
    # Emerging Markets Mining
    'VALE': 'emerging_mining',
}

# European symbols (use 4H timeframe)
EUROPEAN_SYMBOLS = {
    'HSBA.L', 'BA.L', 'RIO.L', 'BARC.L', 'RR.L', 'LLOY.L',  # UK
    'RWE.DE',  # Germany
    'SAN.MC', 'TEF.MC', 'BBVA.MC', 'IBE.MC',  # Spain
    'BNP.PA',  # France
    'ENEL.MI', 'UCG.MI',  # Italy
}

# Max European positions (separate limit)
MAX_EUROPEAN_POSITIONS = 3

# Asian symbols (use 1H timeframe) - Trade during US night
ASIAN_SYMBOLS = {
    # Singapore (SGX) - 3 symbols
    'D05.SI',   # DBS Bank
    'U11.SI',   # UOB
    'O39.SI',   # OCBC Bank
    # India (NSE) - 1 symbol
    'TCS.NS',   # TCS
    # Japan (TSE) - 4 symbols
    '9984.T',   # SoftBank
    '9432.T',   # NTT (best performer: 94.1% WR, 4.89 PF)
    '6861.T',   # Keyence
    '8306.T',   # Mitsubishi UFJ
    # Hong Kong (HKEX) - 3 symbols
    '1810.HK',  # Xiaomi
    '1211.HK',  # BYD
    '3690.HK',  # Meituan
}

# Asian market hours in ET (decimal format, handles overnight trading)
# Note: These markets trade during US night, crossing midnight
ASIAN_MARKET_HOURS = {
    # Singapore: 20:00-04:00 ET (safe window 20:30-03:30)
    'D05.SI': {'open': 20.0, 'close': 4.0, 'safe_open': 20.5, 'safe_close': 3.5, 'market': 'SGX'},
    'U11.SI': {'open': 20.0, 'close': 4.0, 'safe_open': 20.5, 'safe_close': 3.5, 'market': 'SGX'},
    'O39.SI': {'open': 20.0, 'close': 4.0, 'safe_open': 20.5, 'safe_close': 3.5, 'market': 'SGX'},
    # India: 22:45-05:00 ET (safe window 23:15-04:30)
    'TCS.NS': {'open': 22.75, 'close': 5.0, 'safe_open': 23.25, 'safe_close': 4.5, 'market': 'NSE'},
    # Japan: 19:00-01:00 ET (safe window 19:30-00:30, lunch 21:30-22:30)
    '9984.T': {'open': 19.0, 'close': 1.0, 'safe_open': 19.5, 'safe_close': 0.5, 'market': 'TSE', 'lunch_start': 21.5, 'lunch_end': 22.5},
    '9432.T': {'open': 19.0, 'close': 1.0, 'safe_open': 19.5, 'safe_close': 0.5, 'market': 'TSE', 'lunch_start': 21.5, 'lunch_end': 22.5},
    '6861.T': {'open': 19.0, 'close': 1.0, 'safe_open': 19.5, 'safe_close': 0.5, 'market': 'TSE', 'lunch_start': 21.5, 'lunch_end': 22.5},
    '8306.T': {'open': 19.0, 'close': 1.0, 'safe_open': 19.5, 'safe_close': 0.5, 'market': 'TSE', 'lunch_start': 21.5, 'lunch_end': 22.5},
    # Hong Kong: 21:30-04:00 ET (safe window 22:00-03:30, lunch 00:00-01:00)
    '1810.HK': {'open': 21.5, 'close': 4.0, 'safe_open': 22.0, 'safe_close': 3.5, 'market': 'HKEX', 'lunch_start': 0.0, 'lunch_end': 1.0},
    '1211.HK': {'open': 21.5, 'close': 4.0, 'safe_open': 22.0, 'safe_close': 3.5, 'market': 'HKEX', 'lunch_start': 0.0, 'lunch_end': 1.0},
    '3690.HK': {'open': 21.5, 'close': 4.0, 'safe_open': 22.0, 'safe_close': 3.5, 'market': 'HKEX', 'lunch_start': 0.0, 'lunch_end': 1.0},
}

# Max Asian positions (separate limit)
MAX_ASIAN_POSITIONS = 3

# Emerging market ADRs (use 1H timeframe) - Trade during US hours
EMERGING_SYMBOLS = {
    'VALE',  # Vale (Brazil iron ore) - 78.1% WR, 1.52 PF
}

# Max Emerging positions (separate limit)
MAX_EMERGING_POSITIONS = 1

# Inverse/Bear ETFs - only allow LONG in BEAR/SIDEWAYS regimes
# These ETFs go UP when market goes DOWN
INVERSE_ETFS = {
    'TZA',   # Small Cap Bear 3x
    'SOXS',  # Semiconductor Bear 3x
    'LABD',  # Biotech Bear 3x
    'SPXS',  # S&P 500 Bear 3x
    'SDOW',  # Dow Bear 3x
    'TECS',  # Tech Bear 3x
    'FAZ',   # Financial Bear 3x
    'ERY',   # Energy Bear 2x
    'YANG',  # China Bear 3x
}

# Bull ETFs - only allow LONG in BULL regimes
BULL_ETFS = {
    'LABU',  # Biotech Bull 3x
    'SOXL',  # Semiconductor Bull 3x
    'TQQQ',  # Nasdaq Bull 3x
    'SPXL',  # S&P 500 Bull 3x
    'UDOW',  # Dow Bull 3x
    'TECL',  # Tech Bull 3x
    'FAS',   # Financial Bull 3x
    'YINN',  # China Bull 3x
}

# All leveraged ETFs (inverse + bull)
LEVERAGED_ETFS = INVERSE_ETFS | BULL_ETFS


# =============================================================================
# Helper Functions
# =============================================================================

def validate_dataframe(df: pd.DataFrame, symbol: str) -> Optional[pd.DataFrame]:
    """
    Validate yfinance DataFrame for data quality issues.
    Returns cleaned DataFrame or None if data is unusable.
    """
    if df is None or df.empty:
        return None

    # Check for required columns
    required_cols = ['Open', 'High', 'Low', 'Close', 'Volume']
    if not all(col in df.columns for col in required_cols):
        print(f"[Warning] {symbol}: Missing required columns")
        return None

    # Remove rows with NaN in critical columns
    original_len = len(df)
    df = df.dropna(subset=['Open', 'High', 'Low', 'Close'])
    if len(df) < original_len * 0.9:  # More than 10% dropped
        print(f"[Warning] {symbol}: Too many NaN values ({original_len - len(df)}/{original_len})")

    if df.empty:
        return None

    # Check for outliers (price <= 0 or extreme jumps)
    if (df['Close'] <= 0).any():
        print(f"[Warning] {symbol}: Invalid prices <= 0")
        df = df[df['Close'] > 0]

    # Check for extreme price jumps (>50% in one bar)
    if len(df) > 1:
        returns = df['Close'].pct_change().abs()
        extreme_jumps = (returns > 0.5).sum()
        if extreme_jumps > 0:
            print(f"[Warning] {symbol}: {extreme_jumps} extreme price jumps detected")

    return df if not df.empty else None


def retry_on_failure(max_attempts: int = 3, delay: float = 1.0):
    """Decorator to retry function on failure."""
    def decorator(func):
        def wrapper(*args, **kwargs):
            last_error = None
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_error = e
                    if attempt < max_attempts - 1:
                        time.sleep(delay)
            print(f"[Warning] {func.__name__} failed after {max_attempts} attempts: {last_error}")
            return None
        return wrapper
    return decorator


def fetch_prices_batch(symbols: List[str], period: str = "1d") -> Dict[str, float]:
    """
    Fetch prices for multiple symbols in a single API call.
    Much more efficient than individual calls.
    """
    if not symbols:
        return {}

    try:
        # yfinance supports multiple symbols in one download
        data = yf.download(symbols, period=period, progress=False, threads=True)

        prices = {}
        if len(symbols) == 1:
            # Single symbol returns different structure
            if not data.empty and 'Close' in data.columns:
                close_val = data['Close'].iloc[-1]
                # Handle both scalar and Series cases
                if hasattr(close_val, 'iloc'):
                    close_val = close_val.iloc[0]
                prices[symbols[0]] = float(close_val)
        else:
            # Multiple symbols
            if not data.empty and 'Close' in data.columns:
                for symbol in symbols:
                    try:
                        if symbol in data['Close'].columns:
                            price = data['Close'][symbol].iloc[-1]
                            if pd.notna(price) and price > 0:
                                prices[symbol] = float(price)
                    except (KeyError, IndexError):
                        pass

        return prices
    except Exception as e:
        print(f"[Warning] Batch price fetch failed: {e}")
        return {}


def calculate_atr(df: pd.DataFrame, period: int = 14) -> Optional[float]:
    """Calculate Average True Range for volatility-based stops."""
    if df is None or len(df) < period + 1:
        return None

    try:
        high = df['High']
        low = df['Low']
        close = df['Close']

        # True Range = max(high-low, abs(high-prev_close), abs(low-prev_close))
        tr1 = high - low
        tr2 = abs(high - close.shift(1))
        tr3 = abs(low - close.shift(1))
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

        atr = tr.rolling(window=period).mean().iloc[-1]
        return float(atr) if pd.notna(atr) else None
    except Exception:
        return None


def calculate_dynamic_spread(symbol: str, avg_volume: float = None, is_crypto: bool = False) -> float:
    """
    Calculate dynamic spread based on symbol characteristics.

    Spread varies by:
    - Asset type (crypto typically higher)
    - Volume (higher volume = tighter spread)
    - Symbol type (leveraged ETFs have wider spreads)

    Returns spread as decimal (e.g., 0.001 = 0.1%)
    """
    # Base spreads by asset type
    if is_crypto:
        base_spread = 0.0010  # 0.10% for crypto (typically higher)
    elif symbol in LEVERAGED_ETFS:
        base_spread = 0.0005  # 0.05% for leveraged ETFs (more volatile)
    else:
        base_spread = 0.0002  # 0.02% for regular stocks

    # Adjust by volume if available
    if avg_volume:
        if avg_volume > 10_000_000:  # Very liquid
            volume_mult = 0.5
        elif avg_volume > 1_000_000:  # Liquid
            volume_mult = 0.75
        elif avg_volume > 100_000:    # Normal
            volume_mult = 1.0
        else:                          # Illiquid
            volume_mult = 2.0

        base_spread *= volume_mult

    # Minimum and maximum spreads
    min_spread = 0.0001  # 0.01% minimum
    max_spread = 0.0050  # 0.50% maximum

    return max(min_spread, min(max_spread, base_spread))


class MetricsTracker:
    """
    Tracks and calculates trading metrics by various dimensions.

    Metrics tracked:
    - By signal quality (EXCELLENT, GOOD, FAIR, POOR)
    - By asset type (stock, crypto, leveraged_etf)
    - By sector (quantum, semiconductor, biotech, etc.)
    - By exit reason (TARGET, STOP_LOSS, TRAILING, TIME)
    - By direction (long, short)
    """

    def __init__(self, trades: List[TradeRecord] = None):
        self.trades = trades or []

    def add_trade(self, trade: TradeRecord):
        """Add a trade to the tracker."""
        self.trades.append(trade)

    def calculate_metrics(self, trades: List[TradeRecord] = None) -> Dict:
        """Calculate comprehensive metrics from trades."""
        trades = trades or self.trades
        if not trades:
            return {"error": "No trades to analyze"}

        metrics = {
            "total_trades": len(trades),
            "total_pnl": sum(t.pnl for t in trades),
            "win_rate": self._win_rate(trades),
            "profit_factor": self._profit_factor(trades),
            "avg_winner": self._avg_winner(trades),
            "avg_loser": self._avg_loser(trades),
            "avg_holding_hours": np.mean([t.holding_hours for t in trades]) if trades else 0,
            "by_quality": self._metrics_by_field(trades, "signal_quality"),
            "by_asset_type": self._metrics_by_field(trades, "asset_type"),
            "by_sector": self._metrics_by_field(trades, "sector"),
            "by_exit_reason": self._metrics_by_field(trades, "exit_reason"),
            "by_direction": self._metrics_by_field(trades, "direction"),
            "excursion_analysis": self._excursion_analysis(trades),
        }
        return metrics

    def _win_rate(self, trades: List[TradeRecord]) -> float:
        if not trades:
            return 0.0
        winners = sum(1 for t in trades if t.pnl > 0)
        return (winners / len(trades)) * 100

    def _profit_factor(self, trades: List[TradeRecord]) -> float:
        gross_profit = sum(t.pnl for t in trades if t.pnl > 0)
        gross_loss = abs(sum(t.pnl for t in trades if t.pnl <= 0))
        return gross_profit / gross_loss if gross_loss > 0 else float('inf')

    def _avg_winner(self, trades: List[TradeRecord]) -> float:
        winners = [t for t in trades if t.pnl > 0]
        return np.mean([t.pnl for t in winners]) if winners else 0.0

    def _avg_loser(self, trades: List[TradeRecord]) -> float:
        losers = [t for t in trades if t.pnl <= 0]
        return np.mean([t.pnl for t in losers]) if losers else 0.0

    def _metrics_by_field(self, trades: List[TradeRecord], field: str) -> Dict:
        """Calculate metrics grouped by a specific field."""
        from collections import defaultdict
        groups = defaultdict(list)

        for trade in trades:
            key = getattr(trade, field, "unknown")
            groups[key].append(trade)

        result = {}
        for key, group_trades in groups.items():
            if not group_trades:
                continue
            winners = sum(1 for t in group_trades if t.pnl > 0)
            result[key] = {
                "trades": len(group_trades),
                "wins": winners,
                "losses": len(group_trades) - winners,
                "win_rate": (winners / len(group_trades)) * 100,
                "total_pnl": sum(t.pnl for t in group_trades),
                "avg_pnl": np.mean([t.pnl for t in group_trades]),
                "profit_factor": self._profit_factor(group_trades),
            }
        return result

    def _excursion_analysis(self, trades: List[TradeRecord]) -> Dict:
        """Analyze max favorable and adverse excursion."""
        if not trades:
            return {}

        winners = [t for t in trades if t.pnl > 0]
        losers = [t for t in trades if t.pnl <= 0]

        return {
            "avg_max_favorable": np.mean([t.max_favorable for t in trades]) if trades else 0,
            "avg_max_adverse": np.mean([t.max_adverse for t in trades]) if trades else 0,
            "winners_avg_mfe": np.mean([t.max_favorable for t in winners]) if winners else 0,
            "losers_avg_mae": np.mean([t.max_adverse for t in losers]) if losers else 0,
        }

    def get_summary_table(self) -> str:
        """Generate a formatted summary table."""
        metrics = self.calculate_metrics()
        if "error" in metrics:
            return metrics["error"]

        lines = [
            "=" * 60,
            "TRADING METRICS SUMMARY",
            "=" * 60,
            f"\n[OVERALL]",
            f"  Total Trades: {metrics['total_trades']}",
            f"  Win Rate: {metrics['win_rate']:.1f}%",
            f"  Profit Factor: {metrics['profit_factor']:.2f}",
            f"  Total P&L: ${metrics['total_pnl']:.2f}",
            f"  Avg Winner: ${metrics['avg_winner']:.2f}",
            f"  Avg Loser: ${metrics['avg_loser']:.2f}",
            f"  Avg Holding: {metrics['avg_holding_hours']:.1f} hours",
        ]

        # By Quality
        if metrics['by_quality']:
            lines.append(f"\n[BY SIGNAL QUALITY]")
            for quality, data in sorted(metrics['by_quality'].items()):
                lines.append(f"  {quality}: {data['trades']} trades, {data['win_rate']:.1f}% WR, ${data['total_pnl']:.2f}")

        # By Asset Type
        if metrics['by_asset_type']:
            lines.append(f"\n[BY ASSET TYPE]")
            for asset, data in sorted(metrics['by_asset_type'].items()):
                lines.append(f"  {asset}: {data['trades']} trades, {data['win_rate']:.1f}% WR, ${data['total_pnl']:.2f}")

        # By Exit Reason
        if metrics['by_exit_reason']:
            lines.append(f"\n[BY EXIT REASON]")
            for reason, data in sorted(metrics['by_exit_reason'].items()):
                lines.append(f"  {reason}: {data['trades']} trades, {data['win_rate']:.1f}% WR")

        lines.append("=" * 60)
        return "\n".join(lines)

    def save_to_json(self, filepath: Path):
        """Save metrics to JSON file."""
        metrics = self.calculate_metrics()
        metrics['timestamp'] = datetime.now().isoformat()
        metrics['trades_data'] = [
            {
                'symbol': t.symbol,
                'direction': t.direction,
                'pnl': t.pnl,
                'pnl_pct': t.pnl_pct,
                'exit_reason': t.exit_reason,
                'signal_quality': t.signal_quality,
                'asset_type': t.asset_type,
                'sector': t.sector,
                'holding_hours': t.holding_hours,
                'entry_time': t.entry_time.isoformat() if isinstance(t.entry_time, datetime) else str(t.entry_time),
                'exit_time': t.exit_time.isoformat() if isinstance(t.exit_time, datetime) else str(t.exit_time),
            }
            for t in self.trades
        ]

        with open(filepath, 'w') as f:
            json.dump(metrics, f, indent=2, default=str)


def check_kill_switch() -> bool:
    """
    Check if kill switch is active.
    Create a file named STOP_TRADING in the project root to stop all trading.

    Returns True if trading should STOP.
    """
    if KILL_SWITCH_FILE.exists():
        try:
            # Read reason if file has content
            content = KILL_SWITCH_FILE.read_text().strip()
            reason = content if content else "Manual kill switch activated"
            logger.warning(f"KILL SWITCH ACTIVE: {reason}")
        except Exception:
            logger.warning("KILL SWITCH ACTIVE: Manual stop requested")
        return True
    return False


def write_heartbeat(status: str = "running", positions: int = 0, equity: float = 0.0):
    """
    Write heartbeat file to indicate daemon is alive.
    Watchdog monitors this to detect hung processes.
    """
    try:
        heartbeat_data = {
            "daemon": "paper_trader_v2",
            "status": status,
            "timestamp": datetime.now().isoformat(),
            "positions": positions,
            "equity": equity,
            "pid": os.getpid(),
        }
        with open(HEARTBEAT_FILE, 'w') as f:
            json.dump(heartbeat_data, f, indent=2)
    except Exception as e:
        logger.warning(f"Failed to write heartbeat: {e}")


def check_heartbeat(daemon_name: str = "paper_trader_v2") -> Optional[Dict]:
    """
    Check if a daemon's heartbeat is recent.
    Returns heartbeat data if alive, None if dead/stale.
    """
    heartbeat_file = Path(__file__).parent / "data" / f"heartbeat_{daemon_name.replace('paper_trader_', '')}.json"

    if not heartbeat_file.exists():
        return None

    try:
        with open(heartbeat_file, 'r') as f:
            data = json.load(f)

        last_beat = datetime.fromisoformat(data['timestamp'])
        age_seconds = (datetime.now() - last_beat).total_seconds()

        if age_seconds > HEARTBEAT_TIMEOUT:
            return None  # Stale heartbeat

        data['age_seconds'] = age_seconds
        return data
    except Exception:
        return None


def calculate_dynamic_slippage(symbol: str, avg_volume: float = None, atr_pct: float = None, is_crypto: bool = False) -> float:
    """
    Calculate dynamic slippage based on volume and volatility.

    Slippage varies by:
    - Volume (lower volume = higher slippage)
    - Volatility/ATR (higher volatility = higher slippage)
    - Asset type

    Returns slippage as decimal (e.g., 0.001 = 0.1%)
    """
    # Base slippage by asset type
    if is_crypto:
        base_slippage = 0.0008  # 0.08% for crypto
    elif symbol in LEVERAGED_ETFS:
        base_slippage = 0.0006  # 0.06% for leveraged ETFs
    else:
        base_slippage = 0.0003  # 0.03% for regular stocks

    # Adjust by volume
    if avg_volume:
        if avg_volume > 10_000_000:
            volume_mult = 0.5
        elif avg_volume > 1_000_000:
            volume_mult = 0.75
        elif avg_volume > 100_000:
            volume_mult = 1.0
        else:
            volume_mult = 2.5  # Illiquid = much higher slippage

        base_slippage *= volume_mult

    # Adjust by volatility (ATR as % of price)
    if atr_pct:
        if atr_pct > 0.05:      # >5% daily ATR = very volatile
            vol_mult = 2.0
        elif atr_pct > 0.03:    # 3-5% = volatile
            vol_mult = 1.5
        elif atr_pct > 0.01:    # 1-3% = normal
            vol_mult = 1.0
        else:                    # <1% = low volatility
            vol_mult = 0.75

        base_slippage *= vol_mult

    # Minimum and maximum slippage
    min_slippage = 0.0001  # 0.01% minimum
    max_slippage = 0.0100  # 1.00% maximum

    return max(min_slippage, min(max_slippage, base_slippage))


@dataclass
class OpenPosition:
    """Currently open position"""
    symbol: str
    direction: str
    entry_price: float
    shares: float
    stop_loss: float
    target: float
    entry_time: datetime
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    highest_price: float = 0.0  # For longs: track peak for trailing stop (set to entry_price on creation)
    lowest_price: float = 0.0   # For shorts: track trough for trailing stop (set to entry_price on creation)
    trailing_stop: float = None
    at_breakeven: bool = False
    memory_trade_id: int = None  # For linking to memory system
    atr: float = 0.0  # ATR at entry for dynamic trailing stop
    atr_multiplier: float = 1.5  # Trailing distance = ATR * multiplier
    entry_commission: float = 0.0  # Commission paid at entry (for real breakeven calc)
    # Tracking fields
    signal_quality: str = "UNKNOWN"  # EXCELLENT, GOOD, FAIR, POOR
    signal_score: float = 0.0  # Original signal score
    max_pnl_pct: float = 0.0  # Max favorable excursion (%)
    min_pnl_pct: float = 0.0  # Max adverse excursion (%)


@dataclass
class PortfolioStateV2:
    """Complete portfolio state"""
    cash: float
    equity: float
    positions: List[OpenPosition]
    trades: List[TradeRecord]
    initial_capital: float
    peak_equity: float
    max_drawdown: float


class TelegramNotifierV2:
    """Telegram notifications for V2 - same format as V1."""

    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        self.enabled = bool(self.token and self.chat_id and REQUESTS_AVAILABLE)

    def send(self, message: str, silent: bool = False):
        if not self.enabled:
            return
        try:
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            data = {
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML',
                'disable_notification': silent
            }
            requests.post(url, data=data, timeout=10)
        except Exception:
            pass

    def notify_entry(self, symbol: str, direction: str, entry: float, stop: float, target: float, shares: float):
        """Notify of position entry - same format as V1."""
        msg = (
            f"<b>[V2] PAPER TRADE OPENED</b>\n\n"
            f"Symbol: {symbol}\n"
            f"Direction: {direction.upper()}\n"
            f"Entry: ${entry:.2f}\n"
            f"Shares: {shares:.4f}\n"
            f"Stop: ${stop:.2f}\n"
            f"Target: ${target:.2f}"
        )
        self.send(msg)

    def notify_exit(self, symbol: str, reason: str, pnl: float, pnl_pct: float):
        """Notify of position exit - same format as V1."""
        emoji = "WIN" if pnl > 0 else "LOSS"
        msg = (
            f"<b>[V2] PAPER TRADE CLOSED - {emoji}</b>\n\n"
            f"Symbol: {symbol}\n"
            f"Reason: {reason}\n"
            f"P&L: ${pnl:+.2f} ({pnl_pct:+.1f}%)"
        )
        self.send(msg)

    def notify_breakeven(self, symbol: str):
        """Notify when stop moves to breakeven."""
        self.send(f"<b>[V2] BREAKEVEN</b>: {symbol} - Risk eliminated!", silent=True)

    def notify_trailing(self, symbol: str, stop: float):
        """Notify when trailing stop activates."""
        self.send(f"<b>[V2] TRAILING</b>: {symbol} - Stop at ${stop:.2f}", silent=True)

    def notify_v2_status(self, status: Dict):
        """Send v2 status update."""
        msg = (
            f"<b>[V2] STATUS</b>\n\n"
            f"Equity: ${status['equity']:,.2f}\n"
            f"P&L: ${status['total_pnl']:+,.2f} ({status['pnl_pct']:+.2f}%)\n"
            f"Positions: {status['open_count']}\n"
            f"Win Rate: {status['win_rate']:.1f}%\n"
            f"Regime: {status['regime']}\n"
            f"Health: {status['health']}"
        )
        self.send(msg)


class PaperTraderV2:
    """
    Tradebot 2.0 - Professional Paper Trader

    Integrates all v2 components for a complete trading system.
    """

    def __init__(
        self,
        initial_capital: float = 10000.0,
        max_positions: int = 5,
        max_risk_per_trade: float = 2.0,
        max_drawdown: float = 15.0,
    ):
        self.initial_capital = initial_capital
        self.max_positions = max_positions
        self.max_risk_per_trade = max_risk_per_trade
        self.max_drawdown_limit = max_drawdown

        # Initialize state
        self.cash = initial_capital
        self.positions: Dict[str, OpenPosition] = {}
        self.trades: List[TradeRecord] = []
        self.peak_equity = initial_capital
        self.total_commissions = 0.0

        # Initialize metrics tracker
        self.metrics_tracker = MetricsTracker()

        # Initialize V2 components
        self.regime_detector = MarketRegimeDetector()
        self.strategy = UnifiedSignalScorer()  # Proven 58.9% WR, PF 1.78
        self.portfolio_manager = PortfolioManager()
        self.calendar = TradingCalendar()
        self.alt_data = AlternativeData()
        self.strategy_monitor = StrategyMonitor()
        self.performance_tracker = PerformanceTracker()
        self.executor = SmartExecution()
        self.order_manager = OrderManager()
        self.telegram = TelegramNotifierV2()
        self.position_sizer = DynamicPositionSizer()

        # Initialize memory system for learning from trades
        self.memory = None
        if MEMORY_AVAILABLE:
            try:
                self.memory = TradeMemoryManager(db_path="data/trade_memory_v2.db")
                print(f"[V2] Memory system initialized")
            except Exception as e:
                print(f"[V2] Memory system not available: {e}")

        # Load validated symbols
        self.validated_symbols = self._load_validated_symbols()

        # Trading state
        self.is_paused = False
        self.pause_reason = ""
        self.last_scan_time = None
        self.scan_interval = 300  # 5 minutes for stocks, 14400 for 4H crypto

        # Try to load previous state
        self._load_state()

        print(f"[V2] Tradebot 2.0 initialized with ${self.cash + sum(p.shares * p.current_price for p in self.positions.values()):,.2f}")
        print(f"[V2] Loaded {len(self.validated_symbols)} validated symbols")
        if self.positions:
            print(f"[V2] Restored {len(self.positions)} open positions")

    def _load_validated_symbols(self) -> Dict[str, str]:
        """Load validated symbols with their timeframes."""
        watchlist_path = Path(__file__).parent / "data" / "validated_watchlist.json"
        symbols = {}
        try:
            with open(watchlist_path, 'r') as f:
                data = json.load(f)
                # 5m stocks
                for s in data.get('validated', []):
                    symbols[s] = '5m'
                # 4H crypto
                for s in data.get('validated_4h', []):
                    symbols[s] = '4h'
                # 4H European stocks
                for s in data.get('validated_europe_4h', []):
                    symbols[s] = '4h'
                # 1H Asian stocks
                for s in data.get('validated_asia_1h', []):
                    symbols[s] = '1h'
                # 1H Emerging market ADRs
                for s in data.get('validated_emerging_1h', []):
                    symbols[s] = '1h'
                # Also check 'all' profile which includes crypto
                for s in data.get('all', []):
                    if s.endswith('-USD') and s not in symbols:
                        symbols[s] = '4h'
        except Exception as e:
            print(f"[Warning] Could not load watchlist: {e}")
        return symbols

    def _load_state(self):
        """Load saved state from JSON file."""
        state_file = Path(__file__).parent / "data" / "paper_trading_v2.json"
        if not state_file.exists():
            return

        try:
            with open(state_file, 'r') as f:
                state = json.load(f)

            # Restore basic state
            self.cash = state.get('cash', self.initial_capital)
            self.total_commissions = state.get('total_commissions', 0.0)
            self.peak_equity = state.get('equity', self.initial_capital)

            # Restore positions
            for pos_data in state.get('position_details', []):
                entry_time = None
                if pos_data.get('entry_time'):
                    entry_time = datetime.fromisoformat(pos_data['entry_time'])

                position = OpenPosition(
                    symbol=pos_data['symbol'],
                    direction=pos_data['direction'],
                    entry_price=pos_data['entry_price'],
                    shares=pos_data['shares'],
                    stop_loss=pos_data['stop_loss'],
                    target=pos_data['target'],
                    entry_time=entry_time or datetime.now(),
                    current_price=pos_data.get('current_price', pos_data['entry_price']),
                    highest_price=pos_data.get('current_price', pos_data['entry_price']),
                    lowest_price=pos_data.get('current_price', pos_data['entry_price']),
                    entry_commission=pos_data.get('entry_commission', 0.0),
                    at_breakeven=pos_data.get('at_breakeven', False),
                )
                self.positions[pos_data['symbol']] = position

            # Restore trade history
            for trade_data in state.get('trades_history', []):
                entry_time = datetime.fromisoformat(trade_data['entry_time']) if trade_data.get('entry_time') else datetime.now()
                exit_time = datetime.fromisoformat(trade_data['exit_time']) if trade_data.get('exit_time') else datetime.now()

                trade = TradeRecord(
                    symbol=trade_data['symbol'],
                    direction=trade_data['direction'],
                    entry_price=trade_data['entry_price'],
                    exit_price=trade_data['exit_price'],
                    shares=trade_data['shares'],
                    pnl=trade_data['pnl'],
                    pnl_pct=trade_data['pnl_pct'],
                    entry_time=entry_time,
                    exit_time=exit_time,
                    exit_reason=trade_data.get('exit_reason', 'unknown'),
                )
                self.trades.append(trade)

            print(f"[V2] Loaded state: ${self.cash:.2f} cash, {len(self.positions)} positions, {len(self.trades)} trades")

        except Exception as e:
            print(f"[V2] Warning: Could not load state: {e}")

    def _is_crypto(self, symbol: str) -> bool:
        """Check if symbol is cryptocurrency."""
        return symbol.endswith('-USD')

    def _is_european(self, symbol: str) -> bool:
        """Check if symbol is a European stock."""
        return symbol in EUROPEAN_SYMBOLS

    def _get_timeframe(self, symbol: str) -> str:
        """Get appropriate timeframe for symbol."""
        # European stocks use 4H timeframe
        if self._is_european(symbol):
            return '4h'
        # Asian stocks use 1H timeframe
        if self._is_asian(symbol):
            return '1h'
        return self.validated_symbols.get(symbol, '4h' if self._is_crypto(symbol) else '5m')

    def _is_european_market_open(self) -> bool:
        """
        Check if European markets are open.
        European trading hours: 8:00-16:30 local = 3:00-11:30 ET (winter) / 2:00-10:30 ET (summer)
        Using conservative window: 3:00-11:30 ET
        """
        try:
            from datetime import timezone
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            hour = now_et.hour
            minute = now_et.minute
            time_decimal = hour + minute / 60

            # European hours in ET: 3:00 to 11:30
            # Avoid first 30 min (opening volatility) and last 30 min (closing)
            return 3.5 <= time_decimal <= 11.0
        except Exception:
            # If timezone check fails, allow trading (conservative)
            hour = datetime.now().hour
            # Assume local time is close to ET, be permissive
            return 3 <= hour <= 12

    def _should_close_european_positions(self) -> bool:
        """
        Check if it's time to close European positions before market close.
        Returns True if time is between 10:50 and 11:00 ET (10 min window before close).
        """
        try:
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            time_decimal = now_et.hour + now_et.minute / 60
            # Close EU positions between 10:50 and 11:00 ET
            return 10.833 <= time_decimal <= 11.0  # 10:50 to 11:00
        except Exception:
            return False

    def _can_open_european_position(self) -> Tuple[bool, str]:
        """
        Check if we can open new European positions.
        Don't open after 10:30 ET (30 min before close).
        """
        try:
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            time_decimal = now_et.hour + now_et.minute / 60

            # EU market hours: 3:30 to 11:00 ET
            if time_decimal < 3.5:
                return False, "EU market not open yet (opens 3:30 ET)"
            elif time_decimal > 10.5:  # After 10:30 ET
                return False, "EU market closing soon (no new entries after 10:30 ET)"
            elif time_decimal > 11.0:
                return False, "EU market closed"
            return True, "OK"
        except Exception:
            return True, "OK"

    def close_european_positions_before_close(self) -> int:
        """
        Close all European positions before market close (called at ~10:50 ET).
        Returns number of positions closed.
        """
        if not self._should_close_european_positions():
            return 0

        closed = 0
        eu_positions = [s for s in self.positions.keys() if self._is_european(s)]

        for symbol in eu_positions:
            logger.info(f"Closing {symbol} before EU market close")
            trade = self.exit_position(symbol, "EU_MARKET_CLOSE")
            if trade:
                closed += 1
                logger.info(f"Closed {symbol}: P&L ${trade.pnl:+.2f}")

        if closed > 0:
            logger.info(f"Closed {closed} EU positions before market close")

        return closed

    # ===================== ASIAN MARKET METHODS =====================

    def _is_asian(self, symbol: str) -> bool:
        """Check if symbol is an Asian stock."""
        return symbol in ASIAN_SYMBOLS

    def _is_emerging(self, symbol: str) -> bool:
        """Check if symbol is an emerging market ADR."""
        return symbol in EMERGING_SYMBOLS

    def _is_in_time_range_overnight(self, time_decimal: float, open_time: float, close_time: float) -> bool:
        """
        Check if time is within range, handling overnight sessions (crossing midnight).
        For example: open=20.0, close=4.0 means 20:00 to 04:00 next day.
        """
        if open_time < close_time:
            # Normal range (e.g., 9:30 to 16:00)
            return open_time <= time_decimal <= close_time
        else:
            # Overnight range (e.g., 20:00 to 04:00)
            return time_decimal >= open_time or time_decimal <= close_time

    def _is_asian_market_open(self, symbol: str) -> bool:
        """
        Check if the specific Asian market is open for this symbol.
        Handles overnight trading hours.
        """
        if symbol not in ASIAN_MARKET_HOURS:
            return False

        try:
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            time_decimal = now_et.hour + now_et.minute / 60

            hours = ASIAN_MARKET_HOURS[symbol]
            safe_open = hours['safe_open']
            safe_close = hours['safe_close']

            # Check if in safe trading window
            in_window = self._is_in_time_range_overnight(time_decimal, safe_open, safe_close)

            # Check lunch break for Japan (21:30-22:30 ET) and Hong Kong (00:00-01:00 ET)
            if 'lunch_start' in hours:
                lunch_start = hours['lunch_start']
                lunch_end = hours['lunch_end']
                # Handle Hong Kong lunch (00:00-01:00) which is after midnight
                if lunch_start == 0.0:  # Hong Kong lunch starts at midnight
                    if time_decimal <= lunch_end:  # 00:00-01:00
                        return False  # During lunch break
                elif lunch_start <= time_decimal <= lunch_end:
                    return False  # During lunch break (Japan)

            return in_window
        except Exception:
            return False

    def _should_close_asian_position(self, symbol: str) -> bool:
        """
        Check if it's time to close a specific Asian position before market close.
        Returns True if within 10 minutes of safe close time.
        """
        if symbol not in ASIAN_MARKET_HOURS:
            return False

        try:
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            time_decimal = now_et.hour + now_et.minute / 60

            hours = ASIAN_MARKET_HOURS[symbol]
            safe_close = hours['safe_close']

            # Close window: 10 minutes before safe_close
            close_window_start = safe_close - (10 / 60)  # 10 minutes before

            # Handle overnight: if safe_close is small (e.g., 0.5 = 00:30)
            if safe_close < 6:  # Market closes early morning
                # After midnight
                if time_decimal < 6:
                    return close_window_start <= time_decimal <= safe_close
                # Before midnight - not close time yet
                return False
            else:
                return close_window_start <= time_decimal <= safe_close
        except Exception:
            return False

    def _can_open_asian_position(self, symbol: str) -> Tuple[bool, str]:
        """
        Check if we can open a new position for this Asian symbol.
        Don't open in last 30 min before market close.
        """
        if symbol not in ASIAN_MARKET_HOURS:
            return False, f"{symbol} not in Asian markets"

        try:
            import pytz
            et = pytz.timezone('US/Eastern')
            now_et = datetime.now(et)
            time_decimal = now_et.hour + now_et.minute / 60

            hours = ASIAN_MARKET_HOURS[symbol]
            market = hours['market']
            safe_open = hours['safe_open']
            safe_close = hours['safe_close']

            # No entry in last 30 minutes
            no_entry_time = safe_close - 0.5  # 30 min before close
            if no_entry_time < 0:
                no_entry_time += 24

            # Check if market is open
            if not self._is_asian_market_open(symbol):
                # Determine if before or after market
                open_time = hours['open']
                close_time = hours['close']

                # Check lunch break for Japan and Hong Kong
                if 'lunch_start' in hours:
                    lunch_start = hours['lunch_start']
                    lunch_end = hours['lunch_end']
                    # Handle Hong Kong lunch (00:00-01:00)
                    if lunch_start == 0.0 and time_decimal <= lunch_end:
                        return False, f"{market} lunch break (00:00-01:00 ET)"
                    elif lunch_start > 0 and lunch_start <= time_decimal <= lunch_end:
                        return False, f"{market} lunch break ({int(lunch_start)}:{int((lunch_start%1)*60):02d}-{int(lunch_end)}:{int((lunch_end%1)*60):02d} ET)"

                return False, f"{market} market not open"

            # Check if too close to market close (last 30 min)
            # Handle overnight markets
            if safe_close < 6:  # Closes early morning
                if time_decimal < 6 and time_decimal >= no_entry_time:
                    return False, f"{market} closing soon (no entries last 30 min)"
            else:
                if time_decimal >= no_entry_time:
                    return False, f"{market} closing soon (no entries last 30 min)"

            return True, "OK"
        except Exception as e:
            return False, f"Error checking {symbol}: {e}"

    def close_asian_positions_before_close(self) -> int:
        """
        Close Asian positions before their respective markets close.
        Each market has different close times.
        Returns number of positions closed.
        """
        closed = 0
        asian_positions = [s for s in self.positions.keys() if self._is_asian(s)]

        for symbol in asian_positions:
            if self._should_close_asian_position(symbol):
                market = ASIAN_MARKET_HOURS.get(symbol, {}).get('market', 'ASIA')
                logger.info(f"Closing {symbol} before {market} market close")
                trade = self.exit_position(symbol, f"{market}_MARKET_CLOSE")
                if trade:
                    closed += 1
                    logger.info(f"Closed {symbol}: P&L ${trade.pnl:+.2f}")

        if closed > 0:
            logger.info(f"Closed {closed} Asian positions before market close")

        return closed

    # ===================== END ASIAN MARKET METHODS =====================

    def _calculate_commission(self, shares: float, price: float, symbol: str = None,
                               avg_volume: float = None, atr_pct: float = None) -> float:
        """
        Calculate total transaction cost for a trade.
        Includes: commission + dynamic slippage + dynamic spread
        - Crypto: 0.15% commission + higher spread/slippage
        - Stocks: $0.005/share, min $1, max 0.5%
        - Slippage/spread adjust based on volume and volatility
        """
        trade_value = shares * price
        is_crypto = symbol and self._is_crypto(symbol)

        # Commission (different for crypto vs stocks)
        if is_crypto:
            commission = trade_value * CRYPTO_COMMISSION_PCT
        else:
            # Stocks use per-share commission
            commission = shares * COMMISSION_PER_SHARE
            commission = max(commission, COMMISSION_MIN)
            commission = min(commission, trade_value * COMMISSION_MAX_PCT)

        # Dynamic slippage and spread based on symbol characteristics
        spread_pct = calculate_dynamic_spread(symbol or '', avg_volume, is_crypto)
        slippage_pct = calculate_dynamic_slippage(symbol or '', avg_volume, atr_pct, is_crypto)

        slippage = trade_value * slippage_pct
        spread = trade_value * spread_pct

        return commission + slippage + spread

    def get_equity(self) -> float:
        """Calculate current equity."""
        position_value = 0.0
        for p in self.positions.values():
            if p.direction == 'long':
                # Long: position value = shares × current_price
                position_value += p.shares * p.current_price
            else:
                # Short: position value = entry_value + unrealized_pnl
                # = entry_value + (entry_price - current_price) × shares
                entry_value = p.shares * p.entry_price
                unrealized = (p.entry_price - p.current_price) * p.shares
                position_value += entry_value + unrealized
        return self.cash + position_value

    def get_drawdown(self) -> float:
        """Calculate current drawdown percentage."""
        equity = self.get_equity()
        if self.peak_equity > 0:
            return ((self.peak_equity - equity) / self.peak_equity) * 100
        return 0.0

    def update_peak_equity(self):
        """Update peak equity for drawdown calculation."""
        equity = self.get_equity()
        if equity > self.peak_equity:
            self.peak_equity = equity

    def _fetch_data(self, symbol: str, period: str = "5d", interval: str = "5m") -> Optional[pd.DataFrame]:
        """Fetch OHLCV data for symbol with validation."""
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period=period, interval=interval)
            # Validate data quality
            df = validate_dataframe(df, symbol)
            return df
        except Exception as e:
            print(f"[Error] Fetching {symbol}: {e}")
            return None

    def _get_current_price(self, symbol: str, max_retries: int = 3) -> Optional[float]:
        """Get current price for symbol with retry logic."""
        last_error = None
        for attempt in range(max_retries):
            try:
                ticker = yf.Ticker(symbol)
                data = ticker.history(period="1d")
                if not data.empty:
                    price = data['Close'].iloc[-1]
                    if pd.notna(price) and price > 0:
                        return float(price)
            except Exception as e:
                last_error = e
                if attempt < max_retries - 1:
                    time.sleep(0.5)
        if last_error:
            print(f"[Warning] Price fetch failed for {symbol}: {last_error}")
        return None

    def refresh_prices(self):
        """
        Refresh current prices for all open positions using batch API call.
        Call this before get_status/get_equity/get_drawdown to avoid stale prices.
        """
        if not self.positions:
            return

        # Use batch fetching for efficiency (1 API call instead of N)
        symbols = list(self.positions.keys())
        prices = fetch_prices_batch(symbols)

        for symbol, position in self.positions.items():
            price = prices.get(symbol)
            if price:
                position.current_price = price
                # Update unrealized P&L
                if position.direction == 'long':
                    position.unrealized_pnl = (price - position.entry_price) * position.shares
                else:
                    position.unrealized_pnl = (position.entry_price - price) * position.shares

    def check_entry_conditions(self, symbol: str) -> Tuple[bool, str, Optional[Dict]]:
        """
        Check all entry conditions for a symbol.

        Returns:
            (can_enter, reason, signal_data)
        """
        asset_type = 'crypto' if self._is_crypto(symbol) else 'stocks'
        timeframe = self._get_timeframe(symbol)

        # 1. Get current regime
        regime = self.regime_detector.get_full_regime()
        trend = regime.trend_regime.value  # BULL, BEAR, SIDEWAYS

        # 2. Check leveraged ETF regime alignment
        if symbol in INVERSE_ETFS:
            # Inverse ETFs (TZA, SOXS, LABD) - only allow in BEAR/SIDEWAYS
            if trend == 'BULL':
                return False, f"Inverse ETF {symbol} blocked in BULL regime", None
        elif symbol in BULL_ETFS:
            # Bull ETFs (LABU, SOXL) - only allow in BULL
            if trend != 'BULL':
                return False, f"Bull ETF {symbol} blocked in {trend} regime", None

        # 2b. Check leveraged ETF count limit (max 1 at a time - high risk)
        if symbol in LEVERAGED_ETFS:
            leveraged_count = sum(1 for s in self.positions if s in LEVERAGED_ETFS)
            if leveraged_count >= MAX_LEVERAGED_ETFS:
                return False, f"Max leveraged ETFs ({MAX_LEVERAGED_ETFS}) reached", None

        # 2c. Check crypto correlation (avoid too many correlated positions)
        if asset_type == 'crypto':
            crypto_positions = [s for s in self.positions if self._is_crypto(s)]
            if len(crypto_positions) >= MAX_CORRELATED_CRYPTO:
                # All major cryptos are highly correlated (~0.8)
                return False, f"Max correlated crypto ({MAX_CORRELATED_CRYPTO}) reached", None

        # 2c2. Check European position limit (separate from US stocks)
        if self._is_european(symbol):
            eu_positions = [s for s in self.positions if self._is_european(s)]
            if len(eu_positions) >= MAX_EUROPEAN_POSITIONS:
                return False, f"Max European positions ({MAX_EUROPEAN_POSITIONS}) reached", None
            # Check European market hours - don't enter after 10:30 ET (30 min before close)
            can_open_eu, eu_reason = self._can_open_european_position()
            if not can_open_eu:
                return False, eu_reason, None

        # 2c3. Check Asian position limit (separate from US stocks)
        if self._is_asian(symbol):
            asia_positions = [s for s in self.positions if self._is_asian(s)]
            if len(asia_positions) >= MAX_ASIAN_POSITIONS:
                return False, f"Max Asian positions ({MAX_ASIAN_POSITIONS}) reached", None
            # Check Asian market hours
            can_open_asia, asia_reason = self._can_open_asian_position(symbol)
            if not can_open_asia:
                return False, asia_reason, None

        # 2c4. Check Emerging market position limit
        if self._is_emerging(symbol):
            emerging_positions = [s for s in self.positions if self._is_emerging(s)]
            if len(emerging_positions) >= MAX_EMERGING_POSITIONS:
                return False, f"Max Emerging positions ({MAX_EMERGING_POSITIONS}) reached", None
            # Emerging ADRs trade during US market hours - same as US stocks

        # 2d. Check quantum stocks limit (highly correlated, speculative)
        if symbol in QUANTUM_STOCKS:
            quantum_count = sum(1 for s in self.positions if s in QUANTUM_STOCKS)
            if quantum_count >= MAX_QUANTUM_STOCKS:
                return False, f"Max quantum stocks ({MAX_QUANTUM_STOCKS}) reached", None

        # 2e. Check sector concentration limit
        symbol_sector = SECTOR_MAP.get(symbol)
        if symbol_sector and symbol_sector != 'crypto':  # Crypto handled above
            sector_count = sum(1 for s in self.positions if SECTOR_MAP.get(s) == symbol_sector)
            if sector_count >= MAX_PER_SECTOR:
                return False, f"Max {symbol_sector} sector ({MAX_PER_SECTOR}) reached", None

        # 3. Check calendar
        window = self.calendar.is_safe_to_trade(symbol, asset_type)
        if not window.can_trade:
            return False, f"Calendar: {window.reason}", None

        # 3. Check sentiment/alternative data (asset-specific)
        if asset_type == 'crypto':
            # For crypto, only check crypto-specific sentiment
            crypto_fg, crypto_level = self.alt_data.get_crypto_fear_greed()
            if crypto_level.value == 'EXTREME_GREED':
                return False, f"Sentiment: Crypto extreme greed ({crypto_fg})", None
            if crypto_level.value == 'EXTREME_FEAR':
                return False, f"Sentiment: Crypto extreme fear ({crypto_fg})", None
        else:
            # For stocks, check full sentiment
            cautious, caution_reason = self.alt_data.should_be_cautious()
            if cautious:
                return False, f"Sentiment: {caution_reason}", None

        # 4. Check strategy health
        trade_history = [{'pnl': t.pnl, 'exit_time': t.exit_time} for t in self.trades[-20:]]
        should_trade, health_reason, size_mult = self.strategy_monitor.should_trade_now(
            trade_history, self.get_drawdown()
        )
        if not should_trade:
            return False, f"Health: {health_reason}", None

        # 5. Check portfolio limits
        current_positions = [{'symbol': s, 'value': p.shares * p.current_price}
                            for s, p in self.positions.items()]
        can_open, portfolio_reason = self.portfolio_manager.can_open_position(
            symbol, current_positions, self.get_equity(), self.cash
        )
        if not can_open:
            return False, f"Portfolio: {portfolio_reason}", None

        # 6. Get strategy signal
        # 4H needs 60d to get 100+ bars for signal generation (30d only gives ~87)
        period = "60d" if timeframe == '4h' else "5d"
        df = self._fetch_data(symbol, period=period, interval=timeframe)
        # UnifiedSignalScorer requires 100+ bars for proper signals
        min_bars = 100 if timeframe == '4h' else 50
        if df is None or len(df) < min_bars:
            return False, f"Insufficient data ({len(df) if df is not None else 0} bars, need {min_bars})", None

        # Convert columns to lowercase for unified_scorer
        df.columns = df.columns.str.lower()
        signal = self.strategy.generate_signal(df, symbol)
        if signal is None:
            return False, "No signal", None

        # UnifiedSignalScorer: check quality and score
        if signal.entry_quality not in ['EXCELLENT', 'GOOD']:
            return False, f"Quality {signal.entry_quality}", None

        if abs(signal.score) < 40:  # Need strong signal
            return False, f"Weak score {signal.score:.1f}", None

        # 7. Calculate position size
        equity = self.get_equity()
        current_price = df['close'].iloc[-1]

        # Prepare recent trades for position sizer
        recent_trades = [{'pnl': t.pnl} for t in self.trades[-10:]]

        size_result = self.position_sizer.calculate_position_size(
            equity=equity,
            cash=self.cash,
            entry_price=current_price,
            stop_loss=signal.stop_loss,
            recent_trades=recent_trades,
            current_drawdown=self.get_drawdown(),
            volatility_multiplier=1.0
        )

        # Apply health multiplier
        position_value = size_result.position_value * size_mult

        # Calculate shares
        shares = position_value / current_price

        # Determine direction from signal
        if 'LONG' in signal.direction:
            direction = 'long'
        elif 'SHORT' in signal.direction:
            direction = 'short'
        else:
            return False, f"Neutral signal ({signal.direction})", None

        # 8. Check signal direction against regime
        can_trade_direction, direction_reason = self.regime_detector.should_trade_now(direction, asset_type)
        if not can_trade_direction:
            return False, f"Regime blocks {direction}: {direction_reason}", None

        # 9. Calculate ATR-based stop (adaptive to volatility)
        # Restore column names for ATR calculation
        df_for_atr = df.copy()
        df_for_atr.columns = df_for_atr.columns.str.capitalize()
        atr = calculate_atr(df_for_atr, period=14)

        # Use ATR-based stop if available, otherwise fall back to signal's stop
        # ATR stop = 2x ATR from entry (adapts to current volatility)
        if atr and atr > 0:
            if direction == 'long':
                atr_stop = current_price - (atr * 2.0)
                # Use the tighter of signal stop or ATR stop, but not too tight
                min_stop = current_price * 0.92  # At least 8% stop for protection
                stop_loss = max(min(signal.stop_loss, atr_stop), min_stop)
            else:
                atr_stop = current_price + (atr * 2.0)
                max_stop = current_price * 1.08  # At least 8% stop for protection
                stop_loss = min(max(signal.stop_loss, atr_stop), max_stop)
        else:
            stop_loss = signal.stop_loss

        # Calculate ATR multiplier based on asset type
        # Crypto is more volatile, use larger multiplier
        is_crypto = self._is_crypto(symbol)
        if is_crypto:
            atr_trail_mult = 2.0  # 2x ATR for crypto (more volatile)
        elif symbol in LEVERAGED_ETFS:
            atr_trail_mult = 2.5  # 2.5x ATR for leveraged ETFs (very volatile)
        else:
            atr_trail_mult = 1.5  # 1.5x ATR for regular stocks

        signal_data = {
            'symbol': symbol,
            'direction': direction,
            'entry_price': current_price,
            'stop_loss': stop_loss,
            'target': signal.target,
            'shares': shares,
            'position_value': position_value,
            'quality': signal.entry_quality,
            'score': signal.score,
            'atr': atr if atr else current_price * 0.02,  # Default to 2% if no ATR
            'atr_multiplier': atr_trail_mult,
        }

        return True, "OK", signal_data

    def enter_position(self, signal: Dict) -> Optional[OpenPosition]:
        """Enter a new position based on signal."""
        symbol = signal['symbol']

        if symbol in self.positions:
            return None  # Already have position

        # Calculate position cost + commission
        cost = signal['shares'] * signal['entry_price']
        entry_commission = self._calculate_commission(signal['shares'], signal['entry_price'], symbol)
        total_cost = cost + entry_commission

        if total_cost > self.cash:
            print(f"[SKIP] {symbol}: Insufficient cash (need ${total_cost:.2f}, have ${self.cash:.2f})")
            return None

        # Create position with ATR for dynamic trailing and tracking fields
        position = OpenPosition(
            symbol=symbol,
            direction=signal['direction'],
            entry_price=signal['entry_price'],
            shares=signal['shares'],
            stop_loss=signal['stop_loss'],
            target=signal['target'],
            entry_time=datetime.now(),
            current_price=signal['entry_price'],
            highest_price=signal['entry_price'],  # For longs: start tracking from entry
            lowest_price=signal['entry_price'],   # For shorts: start tracking from entry
            atr=signal.get('atr', signal['entry_price'] * 0.02),  # Store ATR for trailing
            atr_multiplier=signal.get('atr_multiplier', 1.5),  # Multiplier based on asset type
            entry_commission=entry_commission,  # Store for real breakeven calculation
            signal_quality=signal.get('quality', 'UNKNOWN'),  # Track signal quality
            signal_score=signal.get('score', 0.0),  # Track signal score
        )

        # Deduct cash + commission
        self.cash -= total_cost
        self.total_commissions += entry_commission
        self.positions[symbol] = position

        print(f"[ENTRY] {symbol} {signal['direction'].upper()}")
        print(f"        {signal['shares']:.4f} shares @ ${signal['entry_price']:.2f}")
        print(f"        Stop: ${signal['stop_loss']:.2f} | Target: ${signal['target']:.2f}")
        print(f"        Commission: ${entry_commission:.2f}")

        # Telegram notification (same format as V1)
        self.telegram.notify_entry(
            symbol=symbol,
            direction=signal['direction'],
            entry=signal['entry_price'],
            stop=signal['stop_loss'],
            target=signal['target'],
            shares=signal['shares']
        )

        # Save decision to memory system for learning
        if self.memory:
            try:
                action = "BUY" if signal['direction'] == 'long' else "SHORT"
                conditions = MarketConditions(
                    symbol=symbol,
                    price=signal['entry_price'],
                    rsi=signal.get('rsi', 50.0),
                    volume_ratio=signal.get('volume_ratio', 1.0),
                    market_sentiment=signal.get('sentiment', 'NEUTRAL')
                )
                decision = TradeDecision(
                    symbol=symbol,
                    action=action,
                    reasoning=f"Score: {signal.get('score', 0)}, Quality: {signal.get('entry_quality', 'N/A')}",
                    conditions=conditions,
                    quantity=int(signal['shares']),
                    price=signal['entry_price'],
                    confidence_score=min(abs(signal.get('score', 0)) / 100, 1.0),
                    strategy_used="UnifiedScorer_V2",
                    portfolio_value=self.get_equity(),
                    position_size_pct=(total_cost / self.initial_capital) * 100
                )
                trade_id = self.memory.store_trade_decision(decision)
                position.memory_trade_id = trade_id  # Store for outcome tracking
            except Exception as e:
                print(f"[Memory] Could not save decision: {e}")

        # Save state immediately after entry to prevent data loss
        self.save_state()

        return position

    def update_position(self, symbol: str, current_price: float) -> Optional[str]:
        """
        Update a position with current price.

        Returns exit reason if position should be closed, None otherwise.
        """
        if symbol not in self.positions:
            return None

        position = self.positions[symbol]
        position.current_price = current_price

        # Update price extremes for trailing stop
        if position.direction == 'long':
            # For longs: track highest price (profit when price rises)
            if current_price > position.highest_price:
                position.highest_price = current_price
        else:
            # For shorts: track lowest price (profit when price falls)
            # Handle case where lowest_price wasn't initialized properly
            if position.lowest_price == 0.0 or current_price < position.lowest_price:
                position.lowest_price = current_price

        # Calculate unrealized P&L
        if position.direction == 'long':
            position.unrealized_pnl = (current_price - position.entry_price) * position.shares
            pnl_pct = ((current_price - position.entry_price) / position.entry_price) * 100
        else:
            position.unrealized_pnl = (position.entry_price - current_price) * position.shares
            pnl_pct = ((position.entry_price - current_price) / position.entry_price) * 100

        # Track max favorable and adverse excursion for metrics
        if pnl_pct > position.max_pnl_pct:
            position.max_pnl_pct = pnl_pct
        if pnl_pct < position.min_pnl_pct:
            position.min_pnl_pct = pnl_pct

        # Check stop loss
        if position.direction == 'long':
            if current_price <= position.stop_loss:
                return "STOP_LOSS"
        else:
            if current_price >= position.stop_loss:
                return "STOP_LOSS"

        # Check target
        if position.direction == 'long':
            if current_price >= position.target:
                return "TARGET"
        else:
            if current_price <= position.target:
                return "TARGET"

        # REAL BREAKEVEN: Move stop to entry when net P&L (after commissions) >= 0
        # This ensures we don't lose money even if stopped out at entry price
        if not position.at_breakeven:
            # Calculate estimated exit commission (same as entry)
            estimated_exit_commission = self._calculate_commission(
                position.shares, current_price, symbol
            )
            # Total cost = entry commission + exit commission
            total_commission = position.entry_commission + estimated_exit_commission
            # Real P&L = gross P&L - total commissions
            trade_value = position.shares * position.entry_price
            real_pnl = position.unrealized_pnl - estimated_exit_commission
            real_pnl_pct = (real_pnl / trade_value) * 100 if trade_value > 0 else 0

            # Move to breakeven when real P&L >= 0 (true breakeven)
            if real_pnl >= 0:
                position.stop_loss = position.entry_price
                position.at_breakeven = True
                print(f"[BREAKEVEN] {symbol} - Stop moved to ${position.entry_price:.2f}")
                print(f"            Real P&L: ${real_pnl:+.2f} ({real_pnl_pct:+.2f}%) after ${total_commission:.2f} commissions")
                self.telegram.notify_breakeven(symbol)

        # Trailing stop at TRAILING_ACTIVATION_PCT profit
        # Trail distance is ATR-based (adapts to symbol volatility)
        if pnl_pct >= TRAILING_ACTIVATION_PCT:
            was_trailing = position.trailing_stop is not None

            # Calculate ATR-based trail distance
            # atr_multiplier varies by asset type (1.5 stocks, 2.0 crypto, 2.5 leveraged)
            if position.atr > 0:
                trail_distance = position.atr * position.atr_multiplier
            else:
                # Fallback to percentage if no ATR
                trail_distance = position.entry_price * 0.015

            # Ensure minimum trail distance (at least 1% from peak)
            min_trail = position.highest_price * 0.01 if position.direction == 'long' else position.lowest_price * 0.01
            trail_distance = max(trail_distance, min_trail)

            if position.direction == 'long':
                # For longs: trail below highest price reached
                new_stop = position.highest_price - trail_distance
                # Ensure stop is above entry (in profit)
                new_stop = max(new_stop, position.entry_price * 1.001)
                if new_stop > position.stop_loss:
                    old_stop = position.stop_loss
                    position.stop_loss = new_stop
                    position.trailing_stop = new_stop
                    if not was_trailing:
                        logger.info(f"[TRAIL] {symbol}: ATR-based trailing activated @ ${new_stop:.2f} (ATR={position.atr:.4f}, mult={position.atr_multiplier})")
                        self.telegram.notify_trailing(symbol, new_stop)
            else:
                # For shorts: trail above lowest price reached
                new_stop = position.lowest_price + trail_distance
                # Ensure stop is below entry (in profit)
                new_stop = min(new_stop, position.entry_price * 0.999)
                if new_stop < position.stop_loss:
                    old_stop = position.stop_loss
                    position.stop_loss = new_stop
                    position.trailing_stop = new_stop
                    if not was_trailing:
                        logger.info(f"[TRAIL] {symbol}: ATR-based trailing activated @ ${new_stop:.2f} (ATR={position.atr:.4f}, mult={position.atr_multiplier})")
                        self.telegram.notify_trailing(symbol, new_stop)

        return None

    def exit_position(self, symbol: str, reason: str) -> Optional[TradeRecord]:
        """Exit a position and record the trade."""
        if symbol not in self.positions:
            return None

        position = self.positions[symbol]
        exit_price = position.current_price
        exit_time = datetime.now()

        # Calculate exit commission
        exit_commission = self._calculate_commission(position.shares, exit_price, symbol)
        # Use stored entry commission if available, otherwise recalculate
        entry_commission = position.entry_commission if position.entry_commission > 0 else \
            self._calculate_commission(position.shares, position.entry_price, symbol)
        total_commission = entry_commission + exit_commission

        # Calculate gross P&L
        if position.direction == 'long':
            gross_pnl = (exit_price - position.entry_price) * position.shares
            pnl_pct = ((exit_price - position.entry_price) / position.entry_price) * 100
        else:
            gross_pnl = (position.entry_price - exit_price) * position.shares
            pnl_pct = ((position.entry_price - exit_price) / position.entry_price) * 100

        # Net P&L (subtract only exit commission - entry was already deducted from cash)
        pnl = gross_pnl - exit_commission

        # Determine asset type and sector for tracking
        if self._is_crypto(symbol):
            asset_type = "crypto"
        elif symbol in LEVERAGED_ETFS:
            asset_type = "leveraged_etf"
        else:
            asset_type = "stock"
        sector = SECTOR_MAP.get(symbol, "unknown")

        # Calculate holding time
        holding_hours = (exit_time - position.entry_time).total_seconds() / 3600

        # Create trade record with full tracking data
        trade = TradeRecord(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=position.shares,
            pnl=pnl,
            pnl_pct=pnl_pct,
            entry_time=position.entry_time,
            exit_time=exit_time,
            exit_reason=reason,
            commission=total_commission,
            entry_commission=entry_commission,
            exit_commission=exit_commission,
            # Tracking fields
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            asset_type=asset_type,
            sector=sector,
            holding_hours=holding_hours,
            max_favorable=position.max_pnl_pct,
            max_adverse=position.min_pnl_pct,
        )

        # Return cash based on position type
        if position.direction == 'long':
            # Long: sell shares, receive exit price minus commission
            self.cash += (position.shares * exit_price) - exit_commission
        else:
            # Short: return margin (entry value) plus profit/loss minus commission
            # Entry deducted entry_value, now return that plus/minus P&L
            self.cash += (position.shares * position.entry_price) + gross_pnl - exit_commission
        self.total_commissions += exit_commission

        # Remove position
        del self.positions[symbol]

        # Record trade
        self.trades.append(trade)
        self.metrics_tracker.add_trade(trade)  # Add to metrics tracker
        self.performance_tracker.add_trade({
            'pnl': pnl,
            'exit_time': exit_time
        })

        # Update peak equity
        self.update_peak_equity()

        # Print and notify (same format as V1)
        emoji = "WIN" if pnl > 0 else "LOSS"
        print(f"[EXIT] {symbol} - {reason}")
        print(f"       P&L: ${pnl:+.2f} ({pnl_pct:+.1f}%) - {emoji}")

        self.telegram.notify_exit(symbol, reason, pnl, pnl_pct)

        # Record outcome to memory system for learning
        if self.memory and position.memory_trade_id:
            try:
                outcome = TradeOutcome(
                    trade_id=position.memory_trade_id,
                    exit_price=exit_price,
                    actual_pnl=pnl,
                    actual_return_pct=pnl_pct,
                    exit_reason=reason,
                    success=pnl > 0
                )
                self.memory.update_trade_outcome(position.memory_trade_id, outcome)
            except Exception as e:
                print(f"[Memory] Could not record outcome: {e}")

        # Save state immediately after exit to prevent data loss
        self.save_state()

        return trade

    def scan_for_entries(self) -> List[Dict]:
        """Scan validated symbols for entry opportunities."""
        opportunities = []

        # Check overall conditions first
        regime = self.regime_detector.get_full_regime()
        if not regime.should_trade:
            print(f"[SCAN] Market regime unfavorable: {regime.trend_regime.value}")
            return []

        # Check positions limit
        if len(self.positions) >= self.max_positions:
            print(f"[SCAN] Max positions ({self.max_positions}) reached")
            return []

        # Separate crypto, European, Asian, Emerging, and US stocks
        crypto_symbols = [s for s in self.validated_symbols if self._is_crypto(s)]
        european_symbols = [s for s in self.validated_symbols if self._is_european(s)]
        asian_symbols = [s for s in self.validated_symbols if self._is_asian(s)]
        emerging_symbols = [s for s in self.validated_symbols if self._is_emerging(s)]
        us_stock_symbols = [s for s in self.validated_symbols
                           if not self._is_crypto(s) and not self._is_european(s)
                           and not self._is_asian(s) and not self._is_emerging(s)]

        # Count current positions by type
        crypto_count = sum(1 for s in self.positions if self._is_crypto(s))
        european_count = sum(1 for s in self.positions if self._is_european(s))
        asian_count = sum(1 for s in self.positions if self._is_asian(s))
        emerging_count = sum(1 for s in self.positions if self._is_emerging(s))
        us_stock_count = len(self.positions) - crypto_count - european_count - asian_count - emerging_count

        # Scan Asian stocks (if their market open and slots available)
        if asian_count < MAX_ASIAN_POSITIONS:
            for symbol in asian_symbols:
                if symbol in self.positions:
                    continue
                # Check if this specific Asian market is open
                if not self._is_asian_market_open(symbol):
                    continue
                can_enter, reason, signal = self.check_entry_conditions(symbol)
                if can_enter and signal:
                    opportunities.append(signal)
                    if len(opportunities) >= 2:
                        break

        # Scan European stocks (if EU market open and slots available)
        if european_count < MAX_EUROPEAN_POSITIONS and self._is_european_market_open():
            for symbol in european_symbols[:10]:  # Limit scan
                if symbol in self.positions:
                    continue
                can_enter, reason, signal = self.check_entry_conditions(symbol)
                if can_enter and signal:
                    opportunities.append(signal)
                    if len(opportunities) >= 2:
                        break

        # Scan US stocks (if US market open and slots available)
        if us_stock_count < 3 and self.calendar.is_market_open():
            for symbol in us_stock_symbols[:10]:  # Limit scan
                if symbol in self.positions:
                    continue
                can_enter, reason, signal = self.check_entry_conditions(symbol)
                if can_enter and signal:
                    opportunities.append(signal)
                    if len(opportunities) >= 2:
                        break

        # Scan Emerging ADRs (if US market open and slots available)
        if emerging_count < MAX_EMERGING_POSITIONS and self.calendar.is_market_open():
            for symbol in emerging_symbols:
                if symbol in self.positions:
                    continue
                can_enter, reason, signal = self.check_entry_conditions(symbol)
                if can_enter and signal:
                    opportunities.append(signal)
                    break

        # Scan crypto (24/7, if slots available)
        if crypto_count < 3:
            for symbol in crypto_symbols[:8]:  # Limit scan
                if symbol in self.positions:
                    continue
                can_enter, reason, signal = self.check_entry_conditions(symbol)
                if can_enter and signal:
                    opportunities.append(signal)
                    if len(opportunities) >= 2:
                        break

        # Sort by score (higher is better)
        opportunities.sort(key=lambda x: x.get('score', 0), reverse=True)

        return opportunities

    def update_all_positions(self):
        """Update all open positions."""
        for symbol in list(self.positions.keys()):
            price = self._get_current_price(symbol)
            if price is None:
                continue

            exit_reason = self.update_position(symbol, price)
            if exit_reason:
                # Before closing, check if there's a fresh signal for same symbol/direction
                # This avoids paying double commissions for close+reopen
                if self._should_keep_position(symbol, exit_reason):
                    continue  # Skip close, keep position
                self.exit_position(symbol, exit_reason)

    def _should_keep_position(self, symbol: str, exit_reason: str) -> bool:
        """
        Check if we should keep a position open instead of closing it.

        If there's a fresh signal for the same symbol in the same direction,
        we keep the position to avoid double commission fees.

        Returns True if position should be kept, False if it should close.
        """
        # Only apply this logic for stop-loss or target exits, not regime changes
        if "REGIME" in exit_reason:
            return False

        position = self.positions.get(symbol)
        if not position:
            return False

        try:
            # Get fresh signal for this symbol
            timeframe = self._get_timeframe(symbol)
            period = "60d" if timeframe == '4h' else "5d"
            df = self._fetch_data(symbol, period=period, interval=timeframe)

            if df is None or len(df) < 50:
                return False

            df.columns = df.columns.str.lower()
            signal = self.strategy.generate_signal(df, symbol)

            if signal is None:
                return False

            # Check if signal is good quality and same direction
            if signal.entry_quality not in ['EXCELLENT', 'GOOD']:
                return False
            if abs(signal.score) < 40:
                return False

            # Determine signal direction
            if 'LONG' in signal.direction:
                signal_dir = 'long'
            elif 'SHORT' in signal.direction:
                signal_dir = 'short'
            else:
                return False

            # If same direction, keep position and update stop/target
            if signal_dir == position.direction:
                old_stop = position.stop_loss
                old_target = position.target

                # Update to new signal's stop/target (but don't make stop worse)
                if position.direction == 'long':
                    # For longs: new stop should be higher (tighter) to keep
                    if signal.stop_loss > position.stop_loss:
                        position.stop_loss = signal.stop_loss
                    position.target = signal.target
                else:
                    # For shorts: new stop should be lower (tighter) to keep
                    if signal.stop_loss < position.stop_loss:
                        position.stop_loss = signal.stop_loss
                    position.target = signal.target

                print(f"[KEEP] {symbol}: Fresh {signal.entry_quality} signal detected, keeping position")
                print(f"       Stop: ${old_stop:.2f} -> ${position.stop_loss:.2f}, Target: ${old_target:.2f} -> ${position.target:.2f}")
                logger.info(f"Kept position {symbol} due to fresh signal (saved commission)")
                return True

        except Exception as e:
            logger.warning(f"Error checking fresh signal for {symbol}: {e}")

        return False

    def check_regime_alignment(self):
        """
        Check and close positions that are misaligned with current regime.

        - In BULL: close shorts (except inverse ETF longs)
        - In BEAR: close longs (except bull ETF shorts)
        - Close inverse ETF longs in BULL
        - Close bull ETF longs in BEAR
        """
        regime = self.regime_detector.get_full_regime()
        trend = regime.trend_regime.value  # BULL, BEAR, SIDEWAYS

        for symbol in list(self.positions.keys()):
            position = self.positions[symbol]
            should_close = False
            close_reason = ""

            # Check inverse ETF longs in BULL
            if symbol in INVERSE_ETFS and position.direction == 'long' and trend == 'BULL':
                should_close = True
                close_reason = f"REGIME_CHANGE: Inverse ETF {symbol} long closed - BULL regime"

            # Check bull ETF longs in BEAR
            elif symbol in BULL_ETFS and position.direction == 'long' and trend == 'BEAR':
                should_close = True
                close_reason = f"REGIME_CHANGE: Bull ETF {symbol} long closed - BEAR regime"

            # Check regular shorts in BULL (non-ETF)
            elif position.direction == 'short' and trend == 'BULL' and symbol not in INVERSE_ETFS:
                should_close = True
                close_reason = f"REGIME_CHANGE: {symbol} short closed - BULL regime"

            # Check regular longs in BEAR (non-ETF)
            elif position.direction == 'long' and trend == 'BEAR' and symbol not in BULL_ETFS:
                # Only close if we're in strong BEAR - give some slack
                if self.get_drawdown() > 3:  # More than 3% drawdown
                    should_close = True
                    close_reason = f"REGIME_CHANGE: {symbol} long closed - BEAR regime + high drawdown"

            if should_close:
                # Update price before closing
                price = self._get_current_price(symbol)
                if price:
                    self.update_position(symbol, price)
                print(f"[REGIME] {close_reason}")
                self.exit_position(symbol, close_reason)

    def run_cycle(self):
        """Run one trading cycle."""
        now = datetime.now()

        # Close European positions before market close (10:50-11:00 ET)
        self.close_european_positions_before_close()

        # Close Asian positions before their respective market closes
        self.close_asian_positions_before_close()

        # Update positions
        self.update_all_positions()

        # Check regime alignment - close misaligned positions
        self.check_regime_alignment()

        # Check for new entries
        opportunities = self.scan_for_entries()

        for signal in opportunities:
            self.enter_position(signal)

        self.last_scan_time = now

    def get_status(self) -> Dict:
        """Get current status."""
        # Refresh prices before calculating equity to avoid stale values
        self.refresh_prices()
        equity = self.get_equity()
        total_pnl = equity - self.initial_capital
        pnl_pct = (total_pnl / self.initial_capital) * 100

        wins = sum(1 for t in self.trades if t.pnl > 0)
        losses = len(self.trades) - wins
        win_rate = (wins / len(self.trades) * 100) if self.trades else 0

        regime = self.regime_detector.get_full_regime()
        trade_history = [{'pnl': t.pnl, 'exit_time': t.exit_time} for t in self.trades[-20:]]
        health = self.strategy_monitor.check_health(trade_history, self.get_drawdown())

        return {
            'equity': equity,
            'cash': self.cash,
            'total_pnl': total_pnl,
            'pnl_pct': pnl_pct,
            'open_count': len(self.positions),
            'total_trades': len(self.trades),
            'wins': wins,
            'losses': losses,
            'win_rate': win_rate,
            'max_drawdown': self.get_drawdown(),
            'total_commissions': self.total_commissions,
            'regime': regime.trend_regime.value,
            'volatility': regime.volatility_regime.value,
            'health': health.status.value,
            'positions': list(self.positions.keys())
        }

    def print_status(self):
        """Print formatted status."""
        status = self.get_status()

        print("\n" + "=" * 60)
        print("TRADEBOT 2.0 STATUS")
        print("=" * 60)

        print(f"\n[PORTFOLIO]")
        print(f"  Equity: ${status['equity']:,.2f}")
        print(f"  Cash: ${status['cash']:,.2f}")
        print(f"  P&L: ${status['total_pnl']:+,.2f} ({status['pnl_pct']:+.2f}%)")
        print(f"  Commissions: -${status['total_commissions']:.2f}")
        print(f"  Max Drawdown: {status['max_drawdown']:.2f}%")

        print(f"\n[PERFORMANCE]")
        print(f"  Total Trades: {status['total_trades']}")
        print(f"  Wins: {status['wins']} | Losses: {status['losses']}")
        print(f"  Win Rate: {status['win_rate']:.1f}%")

        print(f"\n[MARKET]")
        print(f"  Regime: {status['regime']}")
        print(f"  Volatility: {status['volatility']}")
        print(f"  Health: {status['health']}")

        print(f"\n[POSITIONS] ({status['open_count']})")
        for symbol, pos in self.positions.items():
            pnl_str = f"${pos.unrealized_pnl:+.2f}"
            print(f"  {symbol}: {pos.shares:.4f} @ ${pos.entry_price:.2f} -> ${pos.current_price:.2f} ({pnl_str})")

        print("=" * 60)

    def print_metrics(self):
        """Print detailed trading metrics."""
        if not self.trades:
            print("\nNo trades to analyze yet.")
            return

        # Update metrics tracker with all trades
        self.metrics_tracker.trades = self.trades
        print(self.metrics_tracker.get_summary_table())

    def save_metrics(self, filepath: Path = None):
        """Save metrics to JSON file."""
        if filepath is None:
            filepath = Path(__file__).parent / "data" / "trading_metrics_v2.json"

        self.metrics_tracker.trades = self.trades
        self.metrics_tracker.save_to_json(filepath)
        print(f"[Metrics] Saved to {filepath}")

    def save_state(self):
        """Save state to JSON file for Telegram to read."""
        state_file = Path(__file__).parent / "data" / "paper_trading_v2.json"
        status = self.get_status()

        # Build detailed position info
        position_details = []
        for symbol, pos in self.positions.items():
            if pos.direction == 'long':
                pos_pnl = (pos.current_price - pos.entry_price) * pos.shares
            else:
                pos_pnl = (pos.entry_price - pos.current_price) * pos.shares
            position_details.append({
                'symbol': symbol,
                'direction': pos.direction,
                'entry_price': pos.entry_price,
                'current_price': pos.current_price,
                'shares': pos.shares,
                'pnl': pos_pnl,
                'stop_loss': pos.stop_loss,
                'target': pos.target,
                'entry_time': pos.entry_time.isoformat() if pos.entry_time else None,
                'entry_commission': pos.entry_commission,
                'at_breakeven': pos.at_breakeven
            })

        # Build trades history with timestamps
        trades_history = []
        for trade in self.trades[-20:]:  # Last 20 trades
            duration = trade.exit_time - trade.entry_time if trade.entry_time and trade.exit_time else None
            duration_str = None
            if duration:
                hours = int(duration.total_seconds() // 3600)
                minutes = int((duration.total_seconds() % 3600) // 60)
                duration_str = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"
            trades_history.append({
                'symbol': trade.symbol,
                'direction': trade.direction,
                'entry_price': trade.entry_price,
                'exit_price': trade.exit_price,
                'shares': trade.shares,
                'pnl': trade.pnl,
                'pnl_pct': trade.pnl_pct,
                'entry_time': trade.entry_time.isoformat() if trade.entry_time else None,
                'exit_time': trade.exit_time.isoformat() if trade.exit_time else None,
                'duration': duration_str,
                'exit_reason': trade.exit_reason,
                'commission': trade.commission,
                'entry_commission': trade.entry_commission,
                'exit_commission': trade.exit_commission
            })

        state_data = {
            'equity': status['equity'],
            'cash': status['cash'],
            'total_pnl': status['total_pnl'],
            'pnl_pct': status['pnl_pct'],
            'positions': status['open_count'],
            'total_trades': status['total_trades'],
            'wins': status['wins'],
            'losses': status['losses'],
            'win_rate': status['win_rate'],
            'max_drawdown': status['max_drawdown'],
            'total_commissions': status['total_commissions'],
            'regime': status['regime'],
            'volatility': status['volatility'],
            'health': status['health'],
            'open_positions': status['positions'],
            'position_details': position_details,
            'trades_history': trades_history,
            'last_update': datetime.now().isoformat()
        }

        try:
            # Write to temp file first, then atomic rename to prevent corruption
            temp_file = state_file.with_suffix('.tmp')
            with open(temp_file, 'w') as f:
                json.dump(state_data, f, indent=2)
            # Atomic rename (on Windows, need to remove target first)
            if state_file.exists():
                state_file.unlink()
            temp_file.rename(state_file)
        except Exception as e:
            print(f"[Warning] Could not save state: {e}")

    def run(self, interval: int = 300):
        """Run the paper trader continuously with operational robustness."""
        logger.info("=" * 50)
        logger.info("TRADEBOT 2.0 STARTING")
        logger.info("=" * 50)
        logger.info(f"Scan interval: {interval}s")
        logger.info(f"Kill switch file: {KILL_SWITCH_FILE}")
        logger.info(f"Heartbeat file: {HEARTBEAT_FILE}")
        logger.info("Press Ctrl+C to stop")
        logger.info("=" * 50)

        self.telegram.send("<b>TRADEBOT 2.0 STARTED</b>\n\nMonitoring markets...")

        # Initial heartbeat
        write_heartbeat("starting", len(self.positions), self.get_equity())

        cycle_count = 0
        last_heartbeat = time.time()

        try:
            while True:
                cycle_count += 1

                # === KILL SWITCH CHECK ===
                if check_kill_switch():
                    logger.warning("KILL SWITCH ACTIVATED - Stopping trading")
                    self.telegram.send("<b>KILL SWITCH ACTIVATED</b>\n\nTrading stopped. Remove STOP_TRADING file to resume.")
                    write_heartbeat("killed", len(self.positions), self.get_equity())

                    # Wait for kill switch to be removed
                    while check_kill_switch():
                        time.sleep(30)
                        write_heartbeat("paused", len(self.positions), self.get_equity())

                    logger.info("Kill switch removed - Resuming trading")
                    self.telegram.send("<b>TRADING RESUMED</b>\n\nKill switch removed.")

                # === MAIN TRADING CYCLE ===
                try:
                    self.run_cycle()
                    self.print_status()
                    self.save_state()

                    # Log cycle completion
                    if cycle_count % 12 == 0:  # Every hour (at 5min intervals)
                        status = self.get_status()
                        logger.info(f"Hourly: Equity=${status['equity']:,.2f}, Positions={status['open_count']}, WR={status['win_rate']:.1f}%")

                except Exception as e:
                    logger.error(f"Cycle error: {e}", exc_info=True)
                    self.telegram.send(f"<b>[V2] ERROR</b>\n\n{str(e)[:200]}")

                # === HEARTBEAT ===
                current_time = time.time()
                if current_time - last_heartbeat >= HEARTBEAT_INTERVAL:
                    equity = self.get_equity()
                    write_heartbeat("running", len(self.positions), equity)
                    last_heartbeat = current_time

                time.sleep(interval)

        except KeyboardInterrupt:
            logger.info("Shutdown requested (Ctrl+C)")

        finally:
            logger.info("Shutting down gracefully...")
            self.save_state()
            write_heartbeat("stopped", len(self.positions), self.get_equity())
            self.telegram.send("<b>TRADEBOT 2.0 STOPPED</b>")
            logger.info("Shutdown complete")


def main():
    parser = argparse.ArgumentParser(description="Tradebot 2.0 - Paper Trading")
    parser.add_argument('--capital', type=float, default=10000, help='Initial capital')
    parser.add_argument('--status', action='store_true', help='Show status')
    parser.add_argument('--health', action='store_true', help='Show strategy health')
    parser.add_argument('--metrics', action='store_true', help='Show detailed trading metrics')
    parser.add_argument('--save-metrics', action='store_true', help='Save metrics to JSON')
    parser.add_argument('--interval', type=int, default=300, help='Scan interval (seconds)')

    args = parser.parse_args()

    trader = PaperTraderV2(initial_capital=args.capital)

    if args.metrics:
        trader.print_metrics()
    elif args.save_metrics:
        trader.print_metrics()
        trader.save_metrics()
    elif args.status or args.health:
        trader.print_status()
    else:
        trader.run(interval=args.interval)


if __name__ == "__main__":
    main()
