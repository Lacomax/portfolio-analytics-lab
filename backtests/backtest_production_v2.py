#!/usr/bin/env python3
"""
Production Backtest V2 - Combined Crypto + Stocks + International + Futures/Forex/CFD
=====================================================================================
Runs ALL 101+ validated symbols across 8 instrument types so HYBRID properly delegates:
- Crypto symbols -> SMART logic (including A1-A5)
- Stock symbols -> CARVER logic (including Kelly)
- Futures/Forex/CFD -> margin-based sizing with instrument-specific commissions

This is the correct way to test all 5 portfolios (CON/HYBRID/SMART/CARVER/MAX).

REGIONS & TIMEFRAMES:
- US stocks (15): 1h (yfinance 5m limited to 60 days)
- Crypto (22): 4h (includes MET-FUT crypto futures)
- Europe (22): 4h
- Asia (14): 1h
- Emerging (6): 1h
- CME Futures (9): 4h (margin-based sizing)
- Forex (4): 4h (lot-based sizing)
- CFD Indices (10): 4h (dual-cap margin+notional sizing)

LIVE TRADING PARITY (2026-02-08):
- Entry filters: Uses src/core/entry_filters (can_enter_*) for all 5 portfolios
- Exit engine: Uses src/core/exit_engine (evaluate_exit + check_smart_partial_exit)
- Position sizing: Uses src/core/position_sizer (standard + CARVER ATR/Kelly)
  - Futures: margin-based sizing (Bug #23)
  - Forex: ATR-risk lot sizing
  - CFDs: dual-cap margin+notional (Bug #33)
- Smart cooldown: 3 consecutive losses > $3 -> skip entries for 6 bars
- Circuit breakers: Daily loss -2%, portfolio heat >6%, drawdown -10%
- min_position_value: Skip entries where position value < $200
- Dynamic R:R for HYBRID: VIX-level based R:R from entry_filters
- Signal-aware trailing: Resets trailing stop if signal still supports (max 2 resets)
- TIME_EXIT: Crypto 24h (6 bars @ 4h), SMART/MAX 48h
- EOD_CLOSE: Market-aware exit before close
- MAX portfolio: CPCV-optimized parameters
- Margin-aware exit cash: margin_cost * shares + PnL (Bug #32)

FLAGS:
    --months N          Lookback period (default: 3)
    --quick             Use 1 month only
    --analyze           Print detailed analysis
    --skip-download     Reuse cached OHLCV data (checks production cache first,
                        then CPCV cache at data/cpcv_results/cache_phase0.pkl)
"""

import argparse
import json
import logging
import pickle
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

warnings.filterwarnings("ignore")

logger = logging.getLogger(__name__)

import numpy as np
import pandas as pd
import yfinance as yf

from src.core import (
    PortfolioSnapshot,
    TradingConfig,
    calculate_carver_size,
)
from src.core import (
    is_crypto as is_crypto_symbol,
)
from src.core.commission import calculate_commission, calculate_roundtrip_commission
from src.core.entry_filters import (
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_max,
    can_enter_smart,
)
from src.core.exit_engine import check_smart_partial_exit, evaluate_exit
from src.core.futures_registry import (
    CfdIndexSpec,
    ForexPairSpec,
    FuturesContractSpec,
    get_cfd_spec,
    get_contract_spec,
    get_forex_spec,
)
from src.core.position_sizer import (
    calculate_cfd_size,
    calculate_forex_size,
    calculate_futures_size,
)
from src.core.symbol_classifier import (
    is_asian,
    is_cfd_index,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_leveraged_etf,
    is_us_stock,
)
from src.core.types import Position, Trade
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# CACHE PATHS
# =============================================================================

_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "backtest_cache"
_CACHE_FILE = _CACHE_DIR / "production_v2_ohlcv.pkl"
_CPCV_CACHE = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "cpcv_results"
    / "cache_phase0.pkl"
)

# =============================================================================
# SYMBOL LOADING FROM VALIDATED WATCHLIST
# =============================================================================


def _load_validated_watchlist() -> dict[str, list[str]]:
    """
    Load all 101+ validated symbols from data/validated_watchlist.json.

    Returns dict with keys:
        - us_stocks: 15 US stocks (1h interval)
        - crypto: 22 crypto symbols incl MET-FUT (4h interval)
        - europe: 22 European stocks (4h interval)
        - asia: 14 Asian stocks (1h interval)
        - emerging: 6 Emerging market stocks (1h interval)
        - futures: 9 CME futures (4h interval)
        - forex: 4 forex pairs (4h interval)
        - cfds: 10 CFD indices (4h interval)
    """
    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"

    if not watchlist_path.exists():
        logger.warning(f"Watchlist not found at {watchlist_path}, using defaults")
        return {
            "us_stocks": ["NVDA", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN"],
            "crypto": ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD"],
            "europe": [],
            "asia": [],
            "emerging": [],
            "futures": [],
            "forex": [],
            "cfds": [],
        }

    with open(watchlist_path) as f:
        data = json.load(f)

    return {
        "us_stocks": data.get("validated", []),  # 15 US stocks
        "crypto": data.get("validated_4h", []),  # 22 crypto (incl MET-FUT)
        "europe": data.get("validated_europe_4h", []),  # 22 European
        "asia": data.get("validated_asia_1h", []),  # 14 Asian
        "emerging": data.get("validated_emerging_1h", []),  # 6 Emerging
        "futures": data.get("validated_futures_4h", []),  # 9 CME futures
        "forex": data.get("validated_forex_4h", []),  # 4 forex pairs
        "cfds": data.get("validated_cfds_4h", []),  # 10 CFD indices
    }


def _get_region_for_symbol(symbol: str) -> str:
    """Determine region based on symbol suffix / instrument type."""
    if is_futures(symbol):
        return "futures"
    if is_forex(symbol):
        return "forex"
    if is_cfd_index(symbol):
        return "cfd_index"
    if "-USD" in symbol:
        return "crypto"
    elif symbol.endswith((".L", ".DE", ".PA", ".AS", ".MC", ".MI", ".SW")):
        return "europe"
    elif symbol.endswith((".T", ".HK", ".SI", ".NS", ".AX", ".KS")):
        return "asia"
    elif symbol.endswith((".BA", ".JO", ".SN")):
        return "emerging"
    else:
        return "us"


def _get_market_for_symbol(symbol: str) -> str:
    """
    Get market identifier for EOD close timing.

    Returns market code with approximate close times (in hours from midnight UTC):
    - LSE: 16:30 GMT
    - XETRA/EPA/BME/MIL: 17:30 CET (16:30 UTC winter, 15:30 UTC summer)
    - TSE: 15:00 JST (06:00 UTC)
    - HKEX: 16:00 HKT (08:00 UTC)
    - SGX: 17:00 SGT (09:00 UTC)
    - NSE: 15:30 IST (10:00 UTC)
    - NYSE/NASDAQ: 16:00 ET (21:00 UTC winter, 20:00 UTC summer)
    - Crypto: 24/7 (no EOD)
    - CME Globex: Sun 18:00 - Fri 17:00 ET (overnight)
    - Forex: Sun 17:00 - Fri 17:00 ET (24/5)
    - CFD: depends on underlying market
    """
    if is_futures(symbol):
        spec = get_contract_spec(symbol)
        if spec and spec.ib_exchange == "EUREX":
            return "EUREX"
        return "CME"  # Nearly 24h, daily break 17:00-18:00 ET
    if is_forex(symbol):
        return "FOREX"  # 24/5, Sun 17:00 - Fri 17:00 ET
    if is_cfd_index(symbol):
        cfd_spec = get_cfd_spec(symbol)
        if cfd_spec:
            # Map CFD market to exchange code
            market_map = {
                "US": "NYSE",
                "EU": "XETRA",
                "UK": "LSE",
                "JP": "TSE",
                "HK": "HKEX",
                "AU": "ASX",
            }
            return market_map.get(cfd_spec.market, "NYSE")
        return "NYSE"
    if "-USD" in symbol:
        return "CRYPTO"  # No EOD for crypto
    elif symbol.endswith(".L"):
        return "LSE"
    elif symbol.endswith(".DE"):
        return "XETRA"
    elif symbol.endswith(".PA"):
        return "EPA"
    elif symbol.endswith(".AS"):
        return "AMS"
    elif symbol.endswith(".MC"):
        return "BME"
    elif symbol.endswith(".MI"):
        return "MIL"
    elif symbol.endswith(".SW"):
        return "SWX"
    elif symbol.endswith(".T"):
        return "TSE"
    elif symbol.endswith(".HK"):
        return "HKEX"
    elif symbol.endswith(".SI"):
        return "SGX"
    elif symbol.endswith(".NS"):
        return "NSE"
    elif symbol.endswith(".AX"):
        return "ASX"
    elif symbol.endswith(".KS"):
        return "KRX"
    elif symbol.endswith((".BA", ".JO", ".SN")):
        return "EMERGING"
    else:
        return "NYSE"  # Default US


# Fallback symbol lists (used if watchlist not found)
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",
    "DOT-USD",
    "ADA-USD",
]
STOCK_SYMBOLS = ["NVDA", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "COIN"]

# =============================================================================
# DATA CLASSES (Position and Trade imported from src/core/types.py)
# =============================================================================


@dataclass
class PortfolioResult:
    name: str
    trades: list[Trade] = field(default_factory=list)
    equity: float = 10000.0
    partial_exits: int = 0
    trailing_resets: int = 0

    @property
    def crypto_trades(self) -> list[Trade]:
        return [t for t in self.trades if t.is_crypto]

    @property
    def stock_trades(self) -> list[Trade]:
        return [t for t in self.trades if not t.is_crypto]

    def trades_by_region(self, region: str) -> list[Trade]:
        return [t for t in self.trades if t.region == region]

    @property
    def us_trades(self) -> list[Trade]:
        return self.trades_by_region("us")

    @property
    def europe_trades(self) -> list[Trade]:
        return self.trades_by_region("europe")

    @property
    def asia_trades(self) -> list[Trade]:
        return self.trades_by_region("asia")

    @property
    def emerging_trades(self) -> list[Trade]:
        return self.trades_by_region("emerging")

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def crypto_pnl(self) -> float:
        return sum(t.pnl for t in self.crypto_trades)

    @property
    def stock_pnl(self) -> float:
        return sum(t.pnl for t in self.stock_trades)

    def pnl_by_region(self, region: str) -> float:
        return sum(t.pnl for t in self.trades_by_region(region))

    def win_rate(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        return sum(1 for x in t if x.pnl > 0) / len(t) * 100

    def profit_factor(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        wins = sum(x.pnl for x in t if x.pnl > 0)
        losses = abs(sum(x.pnl for x in t if x.pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    def max_drawdown(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        initial = self.equity - self.total_pnl if not trades else 10000.0
        curve = [initial]
        for trade in t:
            curve.append(curve[-1] + trade.pnl)
        peak = curve[0]
        max_dd = 0.0
        for eq in curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd

    def exit_reason_counts(self) -> dict[str, int]:
        """Count trades by exit reason."""
        counts: dict[str, int] = {}
        for t in self.trades:
            counts[t.exit_reason] = counts.get(t.exit_reason, 0) + 1
        return counts


def detect_regime(closes: np.ndarray) -> str:
    if len(closes) < 50:
        return "NEUTRAL"
    sma20 = sma(closes, 20)
    sma50 = sma(closes, 50)
    if np.isnan(sma20[-1]) or np.isnan(sma50[-1]):
        return "NEUTRAL"
    if sma20[-1] > sma50[-1] and closes[-1] > sma20[-1]:
        return "BULL"
    elif sma20[-1] < sma50[-1] and closes[-1] < sma20[-1]:
        return "BEAR"
    return "NEUTRAL"


def _signal_to_dict(
    signal, symbol: str, atr_val: float, price: float, direction: str
) -> dict:
    """Convert UnifiedSignalScorer signal object to dict for entry_filters.

    The entry_filters module expects a dict with keys:
        symbol, score, entry_quality, risk_reward, efficiency_ratio
    """
    if signal is None:
        return {}

    # Use signal's own R:R (volatility-adaptive stop/target multipliers)
    # instead of hardcoded 3/2 = 1.50 which blocks HYBRID (needs 1.70)
    # and MAX (needs 1.70) at normal VIX.  Bug fix v3.55.3.
    risk_reward = getattr(signal, "risk_reward", 0)
    if not risk_reward or risk_reward <= 0:
        # Fallback to ATR-based calculation
        stop_distance = 2 * atr_val
        target_distance = 3 * atr_val
        risk_reward = target_distance / stop_distance if stop_distance > 0 else 0

    # Efficiency ratio from signal if available
    er = getattr(signal, "efficiency_ratio", 0.5)

    return {
        "symbol": symbol,
        "score": signal.score,
        "entry_quality": signal.entry_quality,
        "risk_reward": risk_reward,
        "efficiency_ratio": er,
        "direction": direction,
    }


def _build_snapshot(
    pf_name: str,
    positions: dict[str, Position],
    equity: float,
    config: TradingConfig,
) -> PortfolioSnapshot:
    """Build a PortfolioSnapshot from current backtest state.

    Counts positions by type for entry_filters.check_position_limits().
    """
    open_syms = list(positions.keys())
    num_crypto = sum(1 for s in open_syms if is_crypto_symbol(s))
    num_stocks = sum(
        1
        for s in open_syms
        if not is_crypto_symbol(s)
        and not is_leveraged_etf(s, config.leveraged_etfs)
        and not is_futures(s)
        and not is_forex(s)
        and not is_cfd_index(s)
    )
    num_us = sum(1 for s in open_syms if is_us_stock(s))
    num_intl = sum(
        1 for s in open_syms if is_european(s) or is_asian(s) or is_emerging(s)
    )
    num_lev = sum(1 for s in open_syms if is_leveraged_etf(s, config.leveraged_etfs))
    num_futures = sum(1 for s in open_syms if is_futures(s))
    num_forex = sum(1 for s in open_syms if is_forex(s))
    num_cfds = sum(1 for s in open_syms if is_cfd_index(s))

    return PortfolioSnapshot(
        name=pf_name,
        equity=equity,
        cash=equity,  # Simplified: backtest doesn't track cash separately
        num_positions=len(open_syms),
        num_crypto=num_crypto,
        num_stocks=num_stocks,
        num_us_stocks=num_us,
        num_international=num_intl,
        num_leveraged=num_lev,
        num_futures=num_futures,
        num_forex=num_forex,
        num_cfds=num_cfds,
        open_symbols=open_syms,
    )


# =============================================================================
# BACKTEST ENGINE
# =============================================================================


class ProductionBacktesterV2:
    # Portfolio names (5 portfolios - MAX added 2026-01-27)
    PORTFOLIOS = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]

    # Portfolios that support A1 partial exit
    PARTIAL_EXIT_PORTFOLIOS = {"SMART", "MAX", "CARVER", "HYBRID"}

    # Portfolios that support signal-aware trailing stop resets
    SIGNAL_AWARE_PORTFOLIOS = {"HYBRID", "SMART", "CARVER", "MAX"}

    # Cooldown parameters (bars, not minutes, for backtest)
    COOLDOWN_CONSECUTIVE_LOSSES = 3
    COOLDOWN_MIN_LOSS_DOLLARS = -3.0
    COOLDOWN_BARS = 6  # ~30 min at 5m interval

    def __init__(self, months: int = 3, skip_download: bool = False):
        self.months = months
        self.skip_download = skip_download

        # OHLCV data cache: (symbol, interval) -> DataFrame
        self._data_cache: dict[tuple[str, str], pd.DataFrame] = {}

        # Load TradingConfig from config.yaml (single source of truth)
        self.config = TradingConfig.from_config_yaml()

        # Load validated symbols from watchlist
        self.symbols = _load_validated_watchlist()

        # All 5 portfolios use unified scorer
        self.unified = UnifiedSignalScorer()

        initial_capital = self.config.initial_capital
        self.results = {
            name: PortfolioResult(name=name, equity=initial_capital)
            for name in self.PORTFOLIOS
        }

        self.positions: dict[str, dict[str, Position]] = {
            name: {} for name in self.results
        }

        self.equity = dict.fromkeys(self.results.keys(), initial_capital)
        self.peak_equity = dict.fromkeys(self.results.keys(), initial_capital)

        # Kelly tracking: store P&L list per portfolio for calculate_carver_size
        self.portfolio_pnl: dict[str, list[float]] = {
            name: [] for name in self.PORTFOLIOS
        }

        # Smart cooldown state
        self.cooling_until = dict.fromkeys(self.results.keys(), 0)
        self.consecutive_losses = dict.fromkeys(self.results.keys(), 0)

        # Daily P&L tracking for circuit breakers (reset per symbol)
        self.daily_pnl: dict[str, float] = dict.fromkeys(self.results.keys(), 0.0)

        # Track interval per symbol for time calculations
        self.symbol_interval_hours: dict[str, float] = {}

    @staticmethod
    def _get_yahoo_ticker(symbol: str) -> str:
        """Translate internal symbol to Yahoo Finance ticker.

        Futures, forex, and CFD symbols use internal naming (e.g. MES-FUT,
        EURUSD-FX, IBUS500-CFD) that don't match Yahoo. The registry holds
        the correct Yahoo ticker for each.
        """
        if is_futures(symbol):
            spec = get_contract_spec(symbol)
            return spec.yahoo_ticker if spec else symbol
        if is_forex(symbol):
            spec = get_forex_spec(symbol)
            return spec.yahoo_ticker if spec else symbol
        if is_cfd_index(symbol):
            spec = get_cfd_spec(symbol)
            return spec.yahoo_ticker if spec else symbol
        return symbol

    def _fetch_data(self, symbol: str, interval: str) -> pd.DataFrame | None:
        # Check in-memory cache first (populated by _load_or_download_all)
        cache_key = (symbol, interval)
        if cache_key in self._data_cache:
            df = self._data_cache[cache_key]
            if df is not None and len(df) >= 60:
                return df
            return None

        yahoo_ticker = self._get_yahoo_ticker(symbol)
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(yahoo_ticker).history(
                start=start, end=end, interval=interval
            )
            if df.empty or len(df) < 60:
                self._data_cache[cache_key] = None
                return None
            # Normalize to lowercase (yfinance returns Open/High/Low/Close)
            df.columns = df.columns.str.lower()
            self._data_cache[cache_key] = df
            return df
        except Exception as e:
            logger.debug(f"Error fetching data for {symbol} ({yahoo_ticker}): {e}")
            self._data_cache[cache_key] = None
            return None

    # =========================================================================
    # DATA DOWNLOAD / CACHE
    # =========================================================================

    def _load_or_download_all(self) -> None:
        """Download all OHLCV data and cache, or load from cache if --skip-download.

        Also checks for CPCV cache (``data/cpcv_results/cache_phase0.pkl``) as a
        fallback data source when the production backtest's own cache is missing.
        """
        # Build list of (symbol, interval) pairs
        interval_map = {
            "us_stocks": "1h",
            "crypto": "4h",
            "europe": "4h",
            "asia": "1h",
            "emerging": "1h",
            "futures": "4h",
            "forex": "4h",
            "cfds": "4h",
        }
        all_pairs = []
        for region, interval in interval_map.items():
            for sym in self.symbols.get(region, []):
                all_pairs.append((sym, interval))

        if self.skip_download:
            # Try production cache first
            if _CACHE_FILE.exists():
                age_h = (
                    datetime.now() - datetime.fromtimestamp(_CACHE_FILE.stat().st_mtime)
                ).total_seconds() / 3600
                print(f"  Loading production cache ({age_h:.1f}h old)...")
                with open(_CACHE_FILE, "rb") as f:
                    self._data_cache = pickle.load(f)
                print(f"  Loaded {len(self._data_cache)} symbol/interval pairs")
                return
            # Try CPCV cache as fallback
            if _CPCV_CACHE.exists():
                age_h = (
                    datetime.now() - datetime.fromtimestamp(_CPCV_CACHE.stat().st_mtime)
                ).total_seconds() / 3600
                print(f"  CPCV cache found ({age_h:.1f}h old), converting...")
                with open(_CPCV_CACHE, "rb") as f:
                    cpcv_data, _, _ = pickle.load(f)
                # CPCV stores symbol -> (DataFrame, is_crypto) tuples
                loaded = 0
                for sym, interval in all_pairs:
                    if sym in cpcv_data and cpcv_data[sym] is not None:
                        val = cpcv_data[sym]
                        # Extract DataFrame from (df, is_crypto) tuple
                        df = val[0] if isinstance(val, tuple) else val
                        # Normalize columns: yfinance returns Open/High/Low/Close
                        # but UnifiedSignalScorer expects lowercase
                        df.columns = df.columns.str.lower()
                        self._data_cache[(sym, interval)] = df
                        loaded += 1
                print(f"  Loaded {loaded}/{len(all_pairs)} symbols from CPCV cache")
                del cpcv_data
                return
            print("  No cache found, downloading fresh data...")

        # Download all data
        total = len(all_pairs)
        for i, (sym, interval) in enumerate(all_pairs):
            self._fetch_data(sym, interval)
            if (i + 1) % 20 == 0:
                print(f"  Downloaded {i + 1}/{total} symbols...")

        # Save cache for --skip-download
        cached = {k: v for k, v in self._data_cache.items() if v is not None}
        if cached:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            with open(_CACHE_FILE, "wb") as f:
                pickle.dump(self._data_cache, f, protocol=pickle.HIGHEST_PROTOCOL)
            size_mb = _CACHE_FILE.stat().st_size / 1024 / 1024
            print(f"  Cache saved: {len(cached)} symbols ({size_mb:.1f} MB)")

    # =========================================================================
    # ENTRY CHECKS - Delegated to src/core/entry_filters
    # =========================================================================

    def _check_entry(
        self,
        pf_name: str,
        signal,
        symbol: str,
        df: pd.DataFrame,
        regime: str,
        atr_val: float,
        is_crypto: bool,
        bar: int,
    ) -> tuple[bool, str | None, float]:
        """
        Unified entry check using src/core/entry_filters.

        Returns (can_enter, direction, size_mult).
        """
        if signal is None:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"
        signal_dict = _signal_to_dict(
            signal=signal,
            symbol=symbol,
            atr_val=atr_val,
            price=df["close"].iloc[-1],
            direction=direction,
        )

        if not signal_dict:
            return False, None, 1.0

        # Build PortfolioSnapshot for position limit checks
        snapshot = _build_snapshot(
            pf_name=pf_name,
            positions=self.positions[pf_name],
            equity=self.equity[pf_name],
            config=self.config,
        )

        # Smart cooldown check
        if bar < self.cooling_until[pf_name]:
            return False, None, 1.0

        # Circuit breaker: daily loss limit (-2%)
        daily_loss_pct = (
            self.daily_pnl[pf_name] / self.equity[pf_name]
            if self.equity[pf_name] > 0
            else 0
        )
        if daily_loss_pct <= -0.02:
            return False, None, 1.0

        # Circuit breaker: max drawdown (-10%)
        if self.peak_equity[pf_name] > 0:
            drawdown_pct = (
                self.peak_equity[pf_name] - self.equity[pf_name]
            ) / self.peak_equity[pf_name]
            if drawdown_pct >= 0.10:
                return False, None, 1.0

        # Circuit breaker: portfolio heat (>6%) — multiplier-aware for futures/CFDs
        total_risk = 0.0
        for pos in self.positions[pf_name].values():
            if pos.direction == "long":
                risk = (pos.entry_price - pos.stop_loss) * pos.shares * pos.multiplier
            else:
                risk = (pos.stop_loss - pos.entry_price) * pos.shares * pos.multiplier
            total_risk += max(0, risk)
        heat = total_risk / self.equity[pf_name] if self.equity[pf_name] > 0 else 0
        if heat > 0.06:
            return False, None, 1.0

        # Normalize column names for entry_filters (expects lowercase)
        df_lower = df.copy()
        col_map = {}
        for col in df_lower.columns:
            col_map[col] = col.lower()
        df_lower = df_lower.rename(columns=col_map)

        # Map regime: entry_filters expect "BULLISH"/"BEARISH"/"SIDEWAYS"
        # but our detect_regime returns "BULL"/"BEAR"/"NEUTRAL"
        regime_map = {"BULL": "BULLISH", "BEAR": "BEARISH", "NEUTRAL": "SIDEWAYS"}
        mapped_regime = regime_map.get(regime, "SIDEWAYS")

        # Call portfolio-specific entry filter
        pf_lower = pf_name.lower()
        if pf_lower == "conservative":
            decision = can_enter_conservative(
                signal=signal_dict,
                snapshot=snapshot,
                config=self.config,
                current_regime=mapped_regime,
            )
        elif pf_lower == "smart":
            decision = can_enter_smart(
                signal=signal_dict,
                snapshot=snapshot,
                config=self.config,
                df=df_lower,
                current_regime=mapped_regime,
            )
        elif pf_lower == "carver":
            decision = can_enter_carver(
                signal=signal_dict,
                snapshot=snapshot,
                config=self.config,
                current_regime=mapped_regime,
            )
        elif pf_lower == "hybrid":
            decision = can_enter_hybrid(
                signal=signal_dict,
                snapshot=snapshot,
                config=self.config,
                df=df_lower,
                current_regime=mapped_regime,
                vix_level=20.0,  # Default VIX for backtest (no live VIX data)
            )
        elif pf_lower == "max":
            decision = can_enter_max(
                signal=signal_dict,
                snapshot=snapshot,
                config=self.config,
                df=df_lower,
                current_regime=mapped_regime,
                vix_level=20.0,
            )
        else:
            return False, None, 1.0

        if not decision.can_enter:
            return False, None, 1.0

        # Calculate position size using src/core/position_sizer
        size_mult = self._calculate_size_multiplier(
            pf_name=pf_name,
            signal=signal,
            atr_val=atr_val,
            price=df["close"].iloc[-1],
            regime=regime,
        )

        return True, decision.direction, size_mult

    def _calculate_size_multiplier(
        self,
        pf_name: str,
        signal,
        atr_val: float,
        price: float,
        regime: str,
    ) -> float:
        """Calculate position size multiplier using src/core/position_sizer.

        Returns multiplier (0.0-1.0) to be applied to max_position_pct.
        """
        equity = self.equity[pf_name]

        if pf_name in ("CARVER", "MAX"):
            # Use CARVER sizing (ATR + Half-Kelly)
            pnl_list = self.portfolio_pnl.get(pf_name, [])
            transition_mult = 0.7 if regime == "NEUTRAL" else 1.0

            carver_shares = calculate_carver_size(
                equity=equity,
                entry_price=price,
                atr=atr_val,
                trades_pnl=pnl_list,
                config=self.config,
                transition_multiplier=transition_mult,
            )

            # Convert to size_mult relative to max position
            max_pct = self.config.carver.max_position_pct / 100
            max_shares = (equity * max_pct) / price if price > 0 else 0
            if max_shares > 0:
                size_mult = carver_shares / max_shares
            else:
                size_mult = 0.5

            return max(0.3, min(size_mult, 1.0))

        elif pf_name in ("SMART", "HYBRID"):
            # A5: Dynamic sizing based on signal score
            abs_score = abs(signal.score)
            excellent = self.config.smart.score_size_excellent
            good = self.config.smart.score_size_good

            if abs_score >= excellent:
                size_mult = 1.0
            elif abs_score >= good:
                size_mult = 0.75
            else:
                size_mult = 0.5

            if regime == "NEUTRAL":
                size_mult *= 0.7

            return size_mult

        else:
            # CONSERVATIVE: standard sizing with regime adjustment
            return 0.7 if regime == "NEUTRAL" else 1.0

    # =========================================================================
    # EXIT LOGIC - Delegated to src/core/exit_engine + signal-aware wrapper
    # =========================================================================

    def _should_do_partial_exit(self, pos: Position) -> bool:
        """Check if position should do A1 partial exit."""
        if pos.portfolio in self.PARTIAL_EXIT_PORTFOLIOS:
            if pos.portfolio == "HYBRID":
                return pos.is_crypto  # HYBRID only does partial for crypto
            return True
        return False

    def _check_exit_with_signal_aware(
        self,
        pos: Position,
        price: float,
        bar: int,
        atr_val: float,
        signal=None,
        total_bars: int = 0,
    ) -> tuple[bool, str, float, float]:
        """Exit check: uses evaluate_exit() + signal-aware trailing + partial exits.

        Returns (should_exit, reason, exit_price, partial_shares).
        """
        partial_shares = 0.0
        interval_hours = self.symbol_interval_hours.get(pos.symbol, 1.0)

        # --- A1: Partial exit (SMART, MAX, CARVER, HYBRID-crypto) ---
        if self._should_do_partial_exit(pos) and not pos.partial_exit_done:
            partial_decision = check_smart_partial_exit(
                position=pos,
                current_price=price,
                config=self.config,
                portfolio_name=pos.portfolio,
            )
            if partial_decision.should_exit and partial_decision.is_partial:
                partial_shares = partial_decision.partial_shares
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.results[pos.portfolio].partial_exits += 1

        # --- Core exit evaluation (stop, trailing, breakeven, tiered, time, target) ---
        exit_decision = evaluate_exit(
            position=pos,
            current_price=price,
            config=self.config,
            current_bar=bar,
            portfolio_name=pos.portfolio,
            bar_size_hours=interval_hours,
        )

        if exit_decision.should_exit:
            reason = exit_decision.exit_reason or "unknown"
            exit_price = exit_decision.exit_price or price

            # --- Signal-aware trailing stop override ---
            # If exit is a TRAILING_STOP and signal still supports, reset instead
            if (
                reason == "TRAILING_STOP"
                and pos.portfolio in self.SIGNAL_AWARE_PORTFOLIOS
                and pos.trailing_resets < self.config.signal_aware.v1_max_resets
                and bar - pos.last_reset_bar >= 6
                and signal is not None
            ):
                # Check if signal supports keeping the position
                score = signal.score
                if (
                    pos.direction == "long"
                    and score >= self.config.signal_aware.v1_min_score
                ) or (
                    pos.direction == "short"
                    and score <= -self.config.signal_aware.v1_min_score
                ):
                    # Reset trailing stop instead of exiting
                    trail_mult = self.config.get_atr_trail_multiplier(pos.symbol)
                    if pos.direction == "long":
                        pos.trailing_stop = price - (atr_val * trail_mult)
                    else:
                        pos.trailing_stop = price + (atr_val * trail_mult)
                    pos.trailing_resets += 1
                    pos.last_reset_bar = bar
                    self.results[pos.portfolio].trailing_resets += 1
                    return False, "", 0.0, partial_shares

            return True, reason, exit_price, partial_shares

        # --- EOD_CLOSE (not in exit_engine - backtest-specific approximation) ---
        if total_bars > 0 and not pos.is_crypto:
            should_eod, eod_reason = self._should_close_for_eod(
                pos=pos, bar=bar, total_bars=total_bars
            )
            if should_eod:
                return True, eod_reason, price, partial_shares

        return False, "", 0.0, partial_shares

    def _should_close_for_eod(
        self, pos: Position, bar: int, total_bars: int
    ) -> tuple[bool, str]:
        """
        Simulate EOD_CLOSE for non-crypto positions.

        In backtest, we approximate EOD as the last ~2% of bars in a day.
        Since we don't have exact timestamps, this is a simplification.

        Futures (CME Globex) and forex trade nearly 24h and do not have
        a traditional EOD close, so we skip EOD logic for them.
        CFD indices follow their underlying market hours (handled via market code).
        """
        if pos.is_crypto:
            return False, ""

        market = _get_market_for_symbol(pos.symbol)

        # Futures and forex trade nearly 24h — no EOD close
        if market in ("CME", "EUREX", "FOREX"):
            return False, ""

        bars_from_end = total_bars - bar
        interval_hours = self.symbol_interval_hours.get(pos.symbol, 1.0)

        if interval_hours >= 4:
            eod_threshold = 1
        else:
            eod_threshold = 2

        hours_held = (bar - pos.entry_bar) * interval_hours
        if hours_held >= 4 and bars_from_end <= eod_threshold:
            return True, f"EOD_CLOSE ({market})"

        return False, ""

    def _close_position(
        self,
        pos: Position,
        exit_price: float,
        bar: int,
        reason: str,
        partial_shares: float = 0.0,
    ):
        """Close a position and record the trade.

        For margin instruments (futures/forex/CFDs), P&L accounts for the
        contract multiplier and cash returned is margin_cost * shares + PnL
        (Bug #32), not shares * exit_price (which would be full notional).
        """
        shares = partial_shares if partial_shares > 0 else pos.shares

        # Use src/core/commission for realistic fee calculation
        fees = calculate_roundtrip_commission(
            shares=shares,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            symbol=pos.symbol,
            schedule=self.config.commissions,
            leveraged_set=self.config.leveraged_etfs,
        )

        # Multiplier-aware P&L (futures/CFDs have multiplier != 1.0)
        if pos.direction == "long":
            gross = (exit_price - pos.entry_price) * shares * pos.multiplier
        else:
            gross = (pos.entry_price - exit_price) * shares * pos.multiplier

        net_pnl = gross - fees

        # P&L percentage: for margin instruments use ROI on margin deposited
        if pos.margin_cost > 0 and shares > 0:
            total_margin = pos.margin_cost * shares
            pnl_pct = (net_pnl / total_margin) * 100 if total_margin > 0 else 0.0
        else:
            pnl_pct = (
                net_pnl / (pos.entry_price * shares) * 100
                if pos.entry_price * shares > 0
                else 0.0
            )

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=shares,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            portfolio=pos.portfolio,
            is_crypto=pos.is_crypto,
            region=pos.region,
            multiplier=pos.multiplier,
        )

        self.equity[pos.portfolio] += net_pnl
        self.peak_equity[pos.portfolio] = max(
            self.peak_equity[pos.portfolio], self.equity[pos.portfolio]
        )
        self.daily_pnl[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)

        # Track P&L for Kelly calculation
        self.portfolio_pnl[pos.portfolio].append(net_pnl)

        # Smart cooldown: track consecutive losses
        if net_pnl < self.COOLDOWN_MIN_LOSS_DOLLARS:
            self.consecutive_losses[pos.portfolio] += 1
            if (
                self.consecutive_losses[pos.portfolio]
                >= self.COOLDOWN_CONSECUTIVE_LOSSES
            ):
                self.cooling_until[pos.portfolio] = bar + self.COOLDOWN_BARS
                self.consecutive_losses[pos.portfolio] = 0
        elif net_pnl > 0:
            self.consecutive_losses[pos.portfolio] = 0

    def _run_symbol(self, symbol: str, interval: str):
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = is_crypto_symbol(symbol)
        sym_is_futures = is_futures(symbol)
        sym_is_forex = is_forex(symbol)
        sym_is_cfd = is_cfd_index(symbol)
        region = _get_region_for_symbol(symbol)
        print(f"  {symbol} ({region.upper()}): {len(df)} bars")

        # Reset per-symbol state — the backtest processes symbols sequentially
        # (all bars of BTC, then all bars of SOL, etc.) unlike production
        # which scans all symbols simultaneously each cycle.  Without reset:
        # 1. cooling_until bar numbers from crypto (2185 bars) block stocks
        #    (1771 bars) since stock bar 1770 < crypto cooldown bar 1826.
        # 2. peak_equity from crypto's high-water mark causes permanent 10%+
        #    drawdown that blocks ALL subsequent non-crypto entries.
        # 3. daily_pnl accumulated from crypto prevents entries for stocks.
        # Bug fix v3.55.3.
        for pf in self.PORTFOLIOS:
            self.cooling_until[pf] = 0
            self.consecutive_losses[pf] = 0
            self.peak_equity[pf] = self.equity[pf]
            self.daily_pnl[pf] = 0.0

        # Look up registry specs for margin instruments (once per symbol)
        futures_spec: FuturesContractSpec | None = (
            get_contract_spec(symbol) if sym_is_futures else None
        )
        forex_spec: ForexPairSpec | None = (
            get_forex_spec(symbol) if sym_is_forex else None
        )
        cfd_spec: CfdIndexSpec | None = get_cfd_spec(symbol) if sym_is_cfd else None

        # Store interval hours for time calculations
        interval_hours = {"1h": 1.0, "4h": 4.0, "1d": 24.0, "5m": 5 / 60}.get(
            interval, 1.0
        )
        self.symbol_interval_hours[symbol] = interval_hours

        atr_values = calculate_atr(
            df["high"].values, df["low"].values, df["close"].values, 14
        )

        total_bars = len(df)

        # Reset daily P&L per symbol (approximation since we lack date boundaries)
        for pf in self.PORTFOLIOS:
            self.daily_pnl[pf] = 0.0

        for i in range(50, len(df)):
            price = df["close"].iloc[i]
            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else (df["high"].iloc[i] - df["low"].iloc[i])
            )
            df_slice = df.iloc[: i + 1].copy()
            regime = detect_regime(df_slice["close"].values)

            # Generate signal (all 5 portfolios use unified scorer)
            unified_signal = None
            try:
                unified_signal = self.unified.generate_signal(df_slice, symbol)
            except Exception as e:
                logger.debug(f"Error generating signal for {symbol} at bar {i}: {e}")

            # Check exits
            for _pf_name, pf_positions in self.positions.items():
                if symbol in pf_positions:
                    pos = pf_positions[symbol]
                    should_exit, reason, exit_price, partial = (
                        self._check_exit_with_signal_aware(
                            pos=pos,
                            price=price,
                            bar=i,
                            atr_val=atr_val,
                            signal=unified_signal,
                            total_bars=total_bars,
                        )
                    )

                    if partial > 0:
                        self._close_position(pos, price, i, "PARTIAL_PROFIT", partial)

                    if should_exit:
                        self._close_position(pos, exit_price, i, reason)
                        del pf_positions[symbol]

            # Check entries
            for pf_name in self.results:
                if symbol in self.positions[pf_name]:
                    continue

                can_enter, direction, size_mult = self._check_entry(
                    pf_name=pf_name,
                    signal=unified_signal,
                    symbol=symbol,
                    df=df_slice,
                    regime=regime,
                    atr_val=atr_val,
                    is_crypto=is_crypto,
                    bar=i,
                )

                if can_enter and direction:
                    # --- Position sizing dispatch by instrument type ---
                    equity_now = self.equity[pf_name]
                    max_pct = self.config.positions.max_position_pct  # 20.0
                    pos_multiplier = 1.0
                    pos_margin_cost = 0.0

                    if sym_is_futures and futures_spec:
                        # Futures: margin-based sizing (Bug #23)
                        contracts = calculate_futures_size(
                            equity=equity_now,
                            price=price,
                            max_position_pct=max_pct * size_mult,
                            multiplier=futures_spec.multiplier,
                            margin_per_contract=futures_spec.margin_per_contract,
                        )
                        shares = float(contracts)
                        pos_multiplier = futures_spec.multiplier
                        pos_margin_cost = futures_spec.margin_per_contract
                        position_value = contracts * futures_spec.margin_per_contract

                    elif sym_is_forex and forex_spec:
                        # Forex: ATR-risk lot-based sizing
                        units = calculate_forex_size(
                            equity=equity_now,
                            price=price,
                            atr=atr_val,
                            risk_pct=1.0,
                            pip_size=forex_spec.pip_size,
                            min_lot=forex_spec.min_lot,
                            symbol=forex_spec.symbol,
                        )
                        shares = float(units)
                        pos_multiplier = forex_spec.multiplier  # 1.0
                        # Forex margin is notional-like; approximate as
                        # 2% margin on full notional (standard retail leverage)
                        pos_margin_cost = price * 0.02 if price > 0 else 0.0
                        position_value = units * price * 0.02  # margin allocated

                    elif sym_is_cfd and cfd_spec:
                        # CFD: dual-cap margin + notional sizing (Bug #33)
                        contracts = calculate_cfd_size(
                            equity=equity_now,
                            price=price,
                            max_position_pct=max_pct * size_mult,
                            margin_pct=cfd_spec.margin_pct,
                            max_notional_pct=100.0,
                        )
                        shares = float(contracts)
                        pos_multiplier = cfd_spec.multiplier  # 1.0
                        pos_margin_cost = price * (cfd_spec.margin_pct / 100)
                        position_value = contracts * pos_margin_cost

                    else:
                        # Standard stocks/crypto/ETFs: equity % sizing
                        max_pct_frac = max_pct / 100  # Convert 20.0 -> 0.20
                        position_value = equity_now * max_pct_frac * size_mult
                        shares = position_value / price if price > 0 else 0

                    # min_position_value check
                    if position_value < self.config.positions.min_position_value:
                        continue

                    # Skip if sizing returned zero contracts/shares
                    if shares <= 0:
                        continue

                    # Integer shares for non-crypto non-forex instruments
                    if sym_is_futures or sym_is_cfd:
                        shares = float(int(shares))
                        if shares <= 0:
                            continue

                    # Use signal's volatility-adaptive stop/target when
                    # available, falling back to simple 2x/3x ATR.
                    # This matches production (UnifiedSignalScorer calculates
                    # stop_multiplier based on ATR percentile).  Bug fix v3.55.3.
                    sig_stop = getattr(unified_signal, "stop_loss", 0)
                    sig_target = getattr(unified_signal, "target", 0)
                    if sig_stop and sig_stop > 0 and sig_target and sig_target > 0:
                        stop = sig_stop
                        target = sig_target
                    else:
                        stop = (
                            price - (2 * atr_val)
                            if direction == "long"
                            else price + (2 * atr_val)
                        )
                        target = (
                            price + (3 * atr_val)
                            if direction == "long"
                            else price - (3 * atr_val)
                        )

                    # Calculate entry commission
                    entry_comm = calculate_commission(
                        shares=shares,
                        price=price,
                        symbol=symbol,
                        schedule=self.config.commissions,
                        leveraged_set=self.config.leveraged_etfs,
                    )

                    self.positions[pf_name][symbol] = Position(
                        symbol=symbol,
                        direction=direction,
                        entry_price=price,
                        entry_bar=i,
                        shares=shares,
                        initial_shares=shares,
                        stop_loss=stop,
                        target=target,
                        portfolio=pf_name,
                        is_crypto=is_crypto,
                        trailing_stop=stop,
                        atr=atr_val,
                        region=region,
                        entry_commission=entry_comm,
                        multiplier=pos_multiplier,
                        margin_cost=pos_margin_cost,
                    )

        # Close remaining
        last_price = df["close"].iloc[-1]
        last_bar = len(df) - 1
        for _pf_name, pf_positions in self.positions.items():
            if symbol in pf_positions:
                self._close_position(pf_positions[symbol], last_price, last_bar, "end")
                del pf_positions[symbol]

    def run(self):
        # Calculate total symbols
        total_symbols = sum(len(v) for v in self.symbols.values())

        print(f"\n{'=' * 90}")
        print(f"PRODUCTION BACKTEST V2 - ALL REGIONS ({total_symbols} SYMBOLS)")
        print(f"{'=' * 90}")
        print(f"Symbols: {total_symbols} total across 8 instrument types")
        print(
            f"  Crypto: {len(self.symbols['crypto'])} (4h) | "
            f"US: {len(self.symbols['us_stocks'])} (1h) | "
            f"EU: {len(self.symbols['europe'])} (4h)"
        )
        print(
            f"  Asia: {len(self.symbols['asia'])} (1h) | "
            f"Emerging: {len(self.symbols['emerging'])} (1h)"
        )
        print(
            f"  Futures: {len(self.symbols['futures'])} (4h) | "
            f"Forex: {len(self.symbols['forex'])} (4h) | "
            f"CFDs: {len(self.symbols['cfds'])} (4h)"
        )
        print(f"Period: {self.months} months | 5 portfolios (CON/HYB/SMART/CARVER/MAX)")
        print(
            f"Config: {self.config.initial_capital:.0f} capital | "
            f"min_position: ${self.config.positions.min_position_value:.0f} | "
            f"cooldown: {self.COOLDOWN_BARS} bars after {self.COOLDOWN_CONSECUTIVE_LOSSES} losses"
        )
        skip_tag = " [--skip-download]" if self.skip_download else ""
        print(f"{'=' * 90}\n")

        # Phase 0: Download/load data
        print(f"--- Phase 0: Loading OHLCV data{skip_tag} ---")
        self._load_or_download_all()
        print()

        # Run crypto (4h)
        if self.symbols["crypto"]:
            print("CRYPTO (4h interval):")
            for symbol in self.symbols["crypto"]:
                self._run_symbol(symbol, "4h")

        # Run US stocks (1h - yfinance 5m limited to 60 days)
        if self.symbols["us_stocks"]:
            print("\nUS STOCKS (1h interval):")
            for symbol in self.symbols["us_stocks"]:
                self._run_symbol(symbol, "1h")

        # Run European stocks (4h)
        if self.symbols["europe"]:
            print("\nEUROPE (4h interval):")
            for symbol in self.symbols["europe"]:
                self._run_symbol(symbol, "4h")

        # Run Asian stocks (1h)
        if self.symbols["asia"]:
            print("\nASIA (1h interval):")
            for symbol in self.symbols["asia"]:
                self._run_symbol(symbol, "1h")

        # Run Emerging markets (1h)
        if self.symbols["emerging"]:
            print("\nEMERGING MARKETS (1h interval):")
            for symbol in self.symbols["emerging"]:
                self._run_symbol(symbol, "1h")

        # Run CME Futures (4h)
        if self.symbols["futures"]:
            print("\nCME FUTURES (4h interval):")
            for symbol in self.symbols["futures"]:
                self._run_symbol(symbol, "4h")

        # Run Forex (4h)
        if self.symbols["forex"]:
            print("\nFOREX (4h interval):")
            for symbol in self.symbols["forex"]:
                self._run_symbol(symbol, "4h")

        # Run CFD Indices (4h)
        if self.symbols["cfds"]:
            print("\nCFD INDICES (4h interval):")
            for symbol in self.symbols["cfds"]:
                self._run_symbol(symbol, "4h")

        for name, result in self.results.items():
            result.equity = self.equity[name]

    def print_results(self):
        total_symbols = sum(len(v) for v in self.symbols.values())
        print(f"\n{'=' * 130}")
        print(
            f"COMBINED RESULTS - ALL 5 PORTFOLIOS ({total_symbols} Symbols, 8 Instrument Types)"
        )
        print(f"{'=' * 130}\n")

        header = (
            f"{'Portfolio':<12} {'Total':>6} {'Crypt':>5} {'US':>4} {'EU':>4} "
            f"{'Asia':>4} {'Emrg':>4} {'Fut':>4} {'FX':>4} {'CFD':>4} "
            f"{'WR%':>6} {'P&L':>10} {'MaxDD':>6}"
        )
        print(header)
        print("-" * 130)

        sorted_results = sorted(
            self.results.values(), key=lambda x: x.total_pnl, reverse=True
        )

        for r in sorted_results:
            ct = len(r.crypto_trades)
            us = len(r.us_trades)
            eu = len(r.europe_trades)
            asia = len(r.asia_trades)
            emrg = len(r.emerging_trades)
            fut = len(r.trades_by_region("futures"))
            fx = len(r.trades_by_region("forex"))
            cfd = len(r.trades_by_region("cfd_index"))
            print(
                f"{r.name:<12} {len(r.trades):>6} {ct:>5} {us:>4} {eu:>4} "
                f"{asia:>4} {emrg:>4} {fut:>4} {fx:>4} {cfd:>4} "
                f"{r.win_rate():>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown():>5.1f}%"
            )

        # Regional P&L breakdown
        print(f"\n{'=' * 130}")
        print("P&L BY REGION / INSTRUMENT TYPE")
        print(f"{'=' * 130}")
        header = (
            f"{'Portfolio':<12} {'Crypto':>10} {'US':>10} {'Europe':>10} "
            f"{'Asia':>10} {'Emerging':>10} {'Futures':>10} {'Forex':>10} {'CFDs':>10}"
        )
        print(header)
        print("-" * 105)
        for r in sorted_results:
            print(
                f"{r.name:<12} ${r.crypto_pnl:>9,.0f} ${r.pnl_by_region('us'):>9,.0f} "
                f"${r.pnl_by_region('europe'):>9,.0f} ${r.pnl_by_region('asia'):>9,.0f} "
                f"${r.pnl_by_region('emerging'):>9,.0f} ${r.pnl_by_region('futures'):>9,.0f} "
                f"${r.pnl_by_region('forex'):>9,.0f} ${r.pnl_by_region('cfd_index'):>9,.0f}"
            )

        # Exit reason analysis
        print(f"\n{'=' * 110}")
        print("EXIT REASONS (Live Trading Parity)")
        print(f"{'=' * 110}")

        all_exit_counts: dict[str, int] = {}
        for r in self.results.values():
            for reason, count in r.exit_reason_counts().items():
                all_exit_counts[reason] = all_exit_counts.get(reason, 0) + count

        for reason, count in sorted(
            all_exit_counts.items(), key=lambda x: x[1], reverse=True
        ):
            print(f"  {reason:<25} {count:>6} trades")

        # Verification: HYBRID crypto should match SMART crypto
        print(f"\n{'=' * 110}")
        print("VERIFICATION: HYBRID Delegation")
        print(f"{'=' * 110}")

        hybrid = self.results["HYBRID"]
        smart = self.results["SMART"]
        carver = self.results["CARVER"]
        max_pf = self.results["MAX"]

        print("\nCRYPTO comparison (HYBRID should use SMART logic):")
        print(
            f"  HYBRID crypto: {len(hybrid.crypto_trades)} trades, ${hybrid.crypto_pnl:,.0f} P&L"
        )
        print(
            f"  SMART crypto:  {len(smart.crypto_trades)} trades, ${smart.crypto_pnl:,.0f} P&L"
        )
        print(
            f"  MAX crypto:    {len(max_pf.crypto_trades)} trades, ${max_pf.crypto_pnl:,.0f} P&L"
        )

        print("\nSTOCKS comparison (HYBRID should use CARVER logic):")
        print(
            f"  HYBRID stocks: {len(hybrid.stock_trades)} trades, ${hybrid.stock_pnl:,.0f} P&L"
        )
        print(
            f"  CARVER stocks: {len(carver.stock_trades)} trades, ${carver.stock_pnl:,.0f} P&L"
        )
        print(
            f"  MAX stocks:    {len(max_pf.stock_trades)} trades, ${max_pf.stock_pnl:,.0f} P&L"
        )

        print(f"\n{'=' * 110}")
        winner = sorted_results[0]
        print(f"WINNER: {winner.name} with ${winner.total_pnl:,.2f} total P&L")
        print(f"{'=' * 110}\n")

    def print_detailed_analysis(self):
        """Print detailed per-symbol analysis for optimization."""
        print(f"\n{'=' * 110}")
        print("DETAILED SYMBOL ANALYSIS (Best Portfolio: SMART)")
        print(f"{'=' * 110}\n")

        # Focus on best portfolio for optimization
        best_pf = self.results["SMART"]

        # Aggregate by symbol
        symbol_stats: dict[str, dict] = {}
        for trade in best_pf.trades:
            if trade.symbol not in symbol_stats:
                symbol_stats[trade.symbol] = {
                    "trades": 0,
                    "wins": 0,
                    "pnl": 0.0,
                    "gross_wins": 0.0,
                    "gross_losses": 0.0,
                    "region": trade.region,
                    "is_crypto": trade.is_crypto,
                    "exit_reasons": {},
                }
            stats = symbol_stats[trade.symbol]
            stats["trades"] += 1
            stats["pnl"] += trade.pnl
            if trade.pnl > 0:
                stats["wins"] += 1
                stats["gross_wins"] += trade.pnl
            else:
                stats["gross_losses"] += abs(trade.pnl)
            stats["exit_reasons"][trade.exit_reason] = (
                stats["exit_reasons"].get(trade.exit_reason, 0) + 1
            )

        # Sort by P&L
        sorted_symbols = sorted(
            symbol_stats.items(), key=lambda x: x[1]["pnl"], reverse=True
        )

        # Top performers
        print("TOP 15 SYMBOLS (by P&L):")
        print(
            f"{'Symbol':<12} {'Region':<8} {'Trades':>6} {'WR%':>6} {'PF':>6} {'P&L':>10}"
        )
        print("-" * 60)
        for symbol, stats in sorted_symbols[:15]:
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            pf = (
                stats["gross_wins"] / stats["gross_losses"]
                if stats["gross_losses"] > 0
                else float("inf")
            )
            inf_char = "inf"
            pf_str = f"{pf:.2f}" if pf < 100 else inf_char
            print(
                f"{symbol:<12} {stats['region']:<8} {stats['trades']:>6} {wr:>5.1f}% {pf_str:>6} ${stats['pnl']:>9,.0f}"
            )

        # Bottom performers
        print("\nBOTTOM 15 SYMBOLS (by P&L):")
        print(
            f"{'Symbol':<12} {'Region':<8} {'Trades':>6} {'WR%':>6} {'PF':>6} {'P&L':>10}"
        )
        print("-" * 60)
        for symbol, stats in sorted_symbols[-15:]:
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            pf = (
                stats["gross_wins"] / stats["gross_losses"]
                if stats["gross_losses"] > 0
                else float("inf")
            )
            inf_char = "inf"
            pf_str = f"{pf:.2f}" if pf < 100 else inf_char
            print(
                f"{symbol:<12} {stats['region']:<8} {stats['trades']:>6} {wr:>5.1f}% {pf_str:>6} ${stats['pnl']:>9,.0f}"
            )

        # Exit reason effectiveness
        print(f"\n{'=' * 110}")
        print("EXIT REASON EFFECTIVENESS (SMART portfolio)")
        print(f"{'=' * 110}\n")

        exit_stats: dict[str, dict] = {}
        for trade in best_pf.trades:
            reason = trade.exit_reason
            if reason not in exit_stats:
                exit_stats[reason] = {"trades": 0, "pnl": 0.0, "wins": 0}
            exit_stats[reason]["trades"] += 1
            exit_stats[reason]["pnl"] += trade.pnl
            if trade.pnl > 0:
                exit_stats[reason]["wins"] += 1

        print(
            f"{'Exit Reason':<25} {'Trades':>7} {'WR%':>7} {'Avg P&L':>10} {'Total P&L':>12}"
        )
        print("-" * 70)
        for reason, stats in sorted(
            exit_stats.items(), key=lambda x: x[1]["pnl"], reverse=True
        ):
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            avg = stats["pnl"] / stats["trades"] if stats["trades"] > 0 else 0
            print(
                f"{reason:<25} {stats['trades']:>7} {wr:>6.1f}% ${avg:>9,.2f} ${stats['pnl']:>11,.0f}"
            )

        # Portfolio comparison with more detail
        print(f"\n{'=' * 110}")
        print("PORTFOLIO STRATEGY COMPARISON")
        print(f"{'=' * 110}\n")

        print(
            f"{'Portfolio':<12} {'Trades':>7} {'WR%':>7} {'PF':>7} {'AvgWin':>9} {'AvgLoss':>9} {'Expectancy':>10}"
        )
        print("-" * 80)

        for pf in sorted(
            self.results.values(), key=lambda x: x.total_pnl, reverse=True
        ):
            trades = pf.trades
            if not trades:
                continue
            wins = [t for t in trades if t.pnl > 0]
            losses = [t for t in trades if t.pnl <= 0]
            wr = len(wins) / len(trades) * 100 if trades else 0
            avg_win = sum(t.pnl for t in wins) / len(wins) if wins else 0
            avg_loss = sum(t.pnl for t in losses) / len(losses) if losses else 0
            gross_wins = sum(t.pnl for t in wins)
            gross_losses = abs(sum(t.pnl for t in losses))
            pf_ratio = gross_wins / gross_losses if gross_losses > 0 else float("inf")
            expectancy = (wr / 100 * avg_win) + ((1 - wr / 100) * avg_loss)

            inf_char = "inf"
            pf_str = f"{pf_ratio:.2f}" if pf_ratio < 100 else inf_char
            print(
                f"{pf.name:<12} {len(trades):>7} {wr:>6.1f}% {pf_str:>7} ${avg_win:>8,.0f} ${avg_loss:>8,.0f} ${expectancy:>9,.2f}"
            )

        # Regional analysis across all portfolios
        print(f"\n{'=' * 110}")
        print("REGIONAL PERFORMANCE (All Portfolios Combined)")
        print(f"{'=' * 110}\n")

        region_stats: dict[str, dict] = {}
        for pf in self.results.values():
            for trade in pf.trades:
                region = trade.region
                if region not in region_stats:
                    region_stats[region] = {"trades": 0, "pnl": 0.0, "wins": 0}
                region_stats[region]["trades"] += 1
                region_stats[region]["pnl"] += trade.pnl
                if trade.pnl > 0:
                    region_stats[region]["wins"] += 1

        print(f"{'Region':<12} {'Trades':>8} {'WR%':>8} {'P&L':>12} {'Avg P&L':>10}")
        print("-" * 55)
        for region, stats in sorted(
            region_stats.items(), key=lambda x: x[1]["pnl"], reverse=True
        ):
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            avg = stats["pnl"] / stats["trades"] if stats["trades"] > 0 else 0
            print(
                f"{region:<12} {stats['trades']:>8} {wr:>7.1f}% ${stats['pnl']:>11,.0f} ${avg:>9,.2f}"
            )

        # Recommendations
        print(f"\n{'=' * 110}")
        print("OPTIMIZATION RECOMMENDATIONS")
        print(f"{'=' * 110}\n")

        # Find symbols to potentially remove (consistent losers)
        losers = [
            s for s, st in sorted_symbols if st["pnl"] < -100 and st["trades"] >= 3
        ]
        if losers:
            print(f"[!] Consider REMOVING ({len(losers)} symbols with P&L < -$100):")
            for sym in losers[:10]:
                stats = symbol_stats[sym]
                print(f"    {sym}: ${stats['pnl']:.0f} ({stats['trades']} trades)")

        # Find top performers to potentially increase allocation
        winners = [
            s for s, st in sorted_symbols if st["pnl"] > 100 and st["trades"] >= 3
        ]
        if winners:
            print(
                f"\n[+] Consider INCREASING allocation ({len(winners)} symbols with P&L > +$100):"
            )
            for sym in winners[:10]:
                stats = symbol_stats[sym]
                wr = stats["wins"] / stats["trades"] * 100
                print(
                    f"    {sym}: ${stats['pnl']:.0f} ({stats['trades']} trades, {wr:.0f}% WR)"
                )

        # Exit strategy recommendations
        print("\n[*] Exit Strategy Analysis:")
        target_trades = exit_stats.get("TARGET", {})
        stop_trades = exit_stats.get("STOP_LOSS", {})
        if target_trades and stop_trades:
            print(
                f"    Target exits: {target_trades.get('trades', 0)} trades, ${target_trades.get('pnl', 0):,.0f}"
            )
            print(
                f"    Stop loss exits: {stop_trades.get('trades', 0)} trades, ${stop_trades.get('pnl', 0):,.0f}"
            )

            if target_trades.get("pnl", 0) > 0 and stop_trades.get("pnl", 0) < -1000:
                print("    --> Consider tightening stops or widening targets")

        time_exit_key = None
        for key in exit_stats:
            if "TIME_EXIT" in key and "crypto" in key:
                time_exit_key = key
                break
        if time_exit_key:
            time_exit = exit_stats[time_exit_key]
            if time_exit.get("trades", 0) > 50:
                avg_time = time_exit.get("pnl", 0) / time_exit.get("trades", 1)
                print(
                    f"\n    {time_exit_key}: {time_exit.get('trades', 0)} trades, avg ${avg_time:.2f}"
                )
                if avg_time < -5:
                    print(
                        "    --> TIME_EXIT hurting crypto, consider extending to 36h or 48h"
                    )

        print(f"\n{'=' * 110}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument(
        "--analyze", action="store_true", help="Include detailed analysis"
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Reuse cached OHLCV data (own cache or CPCV cache)",
    )
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    bt = ProductionBacktesterV2(months=months, skip_download=args.skip_download)
    bt.run()
    bt.print_results()

    if args.analyze:
        bt.print_detailed_analysis()


if __name__ == "__main__":
    main()
