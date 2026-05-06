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
    --workers N         Number of parallel workers (default: cpu_count)
    --sequential        Force sequential execution (for debugging/comparison)
"""

import argparse
import json
import logging
import os
import pickle
import time
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

# M6 FIX: Filter only relevant warning categories instead of suppressing all
warnings.filterwarnings("ignore", category=FutureWarning, module="yfinance")
warnings.filterwarnings("ignore", category=UserWarning, module="pandas")
warnings.filterwarnings("ignore", category=DeprecationWarning, module="yfinance")

logger = logging.getLogger(__name__)

import numpy as np
import pandas as pd
import yfinance as yf

from backtests.market_params import SimConfig
from backtests.unified_engine import SymbolData, UnifiedSimulator
from src.core import (
    PortfolioSnapshot,
    TradingConfig,
)
from src.core.asset_class import AssetClass


def is_crypto_symbol(symbol: str) -> bool:
    """AssetClass-based crypto check (legacy ``is_crypto`` is banned via TID251)."""
    return AssetClass.for_symbol(symbol) is AssetClass.CRYPTO


from src.core.symbol_registry import (
    get_cfd_spec,
    get_contract_spec,
    get_forex_spec,
    get_market_group,
    get_region,
)
from src.core.types import Position, Trade
from src.indicators.core import atr as calculate_atr
from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# CACHE PATHS
# =============================================================================

_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "backtest_cache"
_CACHE_FILE = _CACHE_DIR / "production_v2_ohlcv.pkl"
_CPCV_CACHE = Path(__file__).resolve().parent.parent / "data" / "cpcv_results" / "cache_phase0.pkl"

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
    """Determine region based on symbol suffix / instrument type.

    Delegates to src.core.symbol_classifier.get_region() with name mapping
    to preserve backtest-specific region strings used in PortfolioResult.
    """
    _REGION_MAP: dict[str, str] = {"european": "europe", "asian": "asia"}
    region = get_region(symbol)
    return _REGION_MAP[region] if region in _REGION_MAP else region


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
    _eod_ac = AssetClass.for_symbol(symbol)
    if _eod_ac in (AssetClass.FUTURES, AssetClass.CRYPTO_FUTURES):
        spec = get_contract_spec(symbol)
        if spec and spec.ib_exchange == "EUREX":
            return "EUREX"
        return "CME"  # Nearly 24h, daily break 17:00-18:00 ET
    if _eod_ac == AssetClass.FOREX:
        return "FOREX"  # 24/5, Sun 17:00 - Fri 17:00 ET
    if _eod_ac == AssetClass.CFD_INDEX:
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
            return market_map.get(cfd_spec.market_hours, "NYSE")
        return "NYSE"
    if "-USD" in symbol:
        return "CRYPTO"  # No EOD for crypto
    if symbol.endswith(".L"):
        return "LSE"
    if symbol.endswith(".DE"):
        return "XETRA"
    if symbol.endswith(".PA"):
        return "EPA"
    if symbol.endswith(".AS"):
        return "AMS"
    if symbol.endswith(".MC"):
        return "BME"
    if symbol.endswith(".MI"):
        return "MIL"
    if symbol.endswith(".SW"):
        return "SWX"
    if symbol.endswith(".T"):
        return "TSE"
    if symbol.endswith(".HK"):
        return "HKEX"
    if symbol.endswith(".SI"):
        return "SGX"
    if symbol.endswith(".NS"):
        return "NSE"
    if symbol.endswith(".AX"):
        return "ASX"
    if symbol.endswith(".KS"):
        return "KRX"
    if symbol.endswith((".BA", ".JO", ".SN")):
        return "EMERGING"
    return "NYSE"  # Default US


# Fallback symbol lists (used if watchlist not found)
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "ADA-USD",
    "DOGE-USD",
    "SUI-USD",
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
        if AssetClass.for_symbol(s).is_equity_like
        and AssetClass.for_symbol(s) != AssetClass.LEVERAGED_ETF
    )
    num_us = sum(1 for s in open_syms if AssetClass.for_symbol(s) == AssetClass.US_STOCK)
    num_intl = sum(1 for s in open_syms if AssetClass.for_symbol(s).is_international)
    num_lev = sum(1 for s in open_syms if AssetClass.for_symbol(s) == AssetClass.LEVERAGED_ETF)
    num_futures = sum(
        1
        for s in open_syms
        if AssetClass.for_symbol(s) in (AssetClass.FUTURES, AssetClass.CRYPTO_FUTURES)
    )
    num_forex = sum(1 for s in open_syms if AssetClass.for_symbol(s) == AssetClass.FOREX)
    num_cfds = sum(1 for s in open_syms if AssetClass.for_symbol(s) == AssetClass.CFD_INDEX)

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
# UNIFIED ENGINE: SIGNAL PRECOMPUTATION (top-level for Windows spawn pickling)
# =============================================================================


def _precompute_symbol_data(
    symbol: str,
    interval: str,
    df: pd.DataFrame,
    signal_every_n: int = 6,
    vix_daily: dict[str, float] | None = None,
) -> SymbolData | None:
    """Precompute signals for one symbol, returning a SymbolData object.

    Top-level function (not a method) for Windows ``spawn`` multiprocessing.
    Creates a fresh UnifiedSignalScorer per worker (indicator cache is
    NOT process-safe).

    Args:
        signal_every_n: Only generate signals every Nth bar (default 6,
            matching CPCV's SIGNAL_EVERY_N). Set to 1 for every bar.
        vix_daily: Optional VIX lookup dict {date_str -> VIX close}.
            If None, defaults to 20.0 for all bars.

    Returns None if insufficient data.
    """
    if df is None or len(df) < 60:
        return None

    is_crypto = is_crypto_symbol(symbol)
    region = _get_region_for_symbol(symbol)

    # Compute ATR for all bars
    atr_values = calculate_atr(df["high"].values, df["low"].values, df["close"].values, 14)

    # Normalize timestamps to naive UTC for cross-symbol timeline comparison
    if hasattr(df.index, "tz") and df.index.tz is not None:
        idx = df.index.tz_convert("UTC").tz_localize(None)
    else:
        idx = df.index
    timestamps = [ts.to_pydatetime() for ts in idx]

    # Generate signals every Nth bar >= 50 (matching CPCV's SIGNAL_EVERY_N)
    # Use per-market indicator params when available
    market = get_market_group(symbol)
    try:
        config = TradingConfig.from_config_yaml()
        indicator_params = config.get_indicator_params(market)
    except Exception:
        indicator_params = {}
    scorer = (
        UnifiedSignalScorer.from_params(indicator_params)
        if indicator_params
        else UnifiedSignalScorer()
    )
    signals: dict[int, dict] = {}

    for i in range(50, len(df)):
        # Skip bars that don't align with signal spacing
        if signal_every_n > 1 and (i - 50) % signal_every_n != 0:
            continue
        df_slice = df.iloc[: i + 1]
        try:
            unified_signal = scorer.generate_signal(df_slice, symbol)
        except Exception:
            continue

        if unified_signal is None or unified_signal.score == 0:
            continue

        price = float(df["close"].iloc[i])
        atr_val = (
            float(atr_values[i])
            if i < len(atr_values) and not np.isnan(atr_values[i])
            else float(df["high"].iloc[i] - df["low"].iloc[i])
        )

        if price <= 0 or atr_val <= 0:
            continue

        # Compute stop ATR multiplier from signal
        sig_stop = getattr(unified_signal, "stop_loss", 0)
        if sig_stop and sig_stop > 0 and atr_val > 0:
            stop_atr_mult = abs(sig_stop - price) / atr_val
        else:
            stop_atr_mult = 2.0

        # Direction
        direction = "long" if unified_signal.score > 0 else "short"

        # Risk/reward from signal (fallback to ATR-based)
        risk_reward = getattr(unified_signal, "risk_reward", 0)
        if not risk_reward or risk_reward <= 0:
            risk_reward = 3.0 / 2.0  # Default 3*ATR target / 2*ATR stop

        # Get VIX level for this bar's date (default 20.0 if not available)
        bar_date = timestamps[i].strftime("%Y-%m-%d") if i < len(timestamps) else ""
        vix_level = vix_daily.get(bar_date, 20.0) if vix_daily else 20.0

        signals[i] = {
            "score": unified_signal.score,
            "entry_quality": unified_signal.entry_quality,
            "direction": direction,
            "efficiency_ratio": getattr(unified_signal, "efficiency_ratio", 0.5),
            "risk_reward": risk_reward,
            "vix_level": vix_level,
            "stop_atr_mult": stop_atr_mult,
            "calendar_blocked": False,
        }

    volumes = df["volume"].values if "volume" in df.columns else np.zeros(len(df))

    # FX rate: international stocks return local currency from Yahoo
    fx_rate = 1.0
    if not is_crypto:
        try:
            from src.core.symbol_registry import get_fx_rate

            fx_rate = get_fx_rate(symbol)
        except Exception:
            fx_rate = 1.0

    return SymbolData(
        symbol=symbol,
        interval=interval,
        category=region,
        timestamps=timestamps,
        closes=df["close"].values.copy(),
        highs=df["high"].values.copy(),
        lows=df["low"].values.copy(),
        atr_values=atr_values.copy(),
        volumes=volumes.copy(),
        fx_rate=fx_rate,
        signals=signals,
        is_crypto=is_crypto,
    )


# =============================================================================
# VIX DATA (for dynamic R:R in signal precomputation)
# =============================================================================


def _download_vix_daily(months: int = 3) -> dict[str, float]:
    """Download VIX daily close values for dynamic R:R thresholds.

    Returns dict[date_str -> VIX close]. Falls back to empty dict (VIX=20.0)
    if download fails.
    """
    try:
        end = datetime.now(tz=UTC)
        start = end - timedelta(days=months * 30 + 10)
        ticker = yf.Ticker("^VIX")
        df = ticker.history(start=start, end=end, interval="1d")
        if df is None or len(df) < 10:
            return {}
        close_col = "Close" if "Close" in df.columns else "close"
        dates = df.index.strftime("%Y-%m-%d")
        return dict(zip(dates, df[close_col].astype(float).values))
    except Exception:
        return {}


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

    def __init__(
        self,
        months: int = 3,
        skip_download: bool = False,
        workers: int | None = None,
        sequential: bool = False,
        skip_crypto: bool = False,
    ):
        self.months = months
        self.skip_download = skip_download
        self.workers = workers or os.cpu_count() or 4
        self.sequential = sequential

        # OHLCV data cache: (symbol, interval) -> DataFrame
        self._data_cache: dict[tuple[str, str], pd.DataFrame] = {}

        # Load TradingConfig from config.yaml (single source of truth)
        self.config = TradingConfig.from_config_yaml()

        # Load validated symbols from watchlist
        self.symbols = _load_validated_watchlist()

        # Optional: remove crypto symbols to save time when max_crypto=0
        if skip_crypto:
            removed = len(self.symbols.get("crypto", []))
            self.symbols["crypto"] = []
            logger.info(f"--skip-crypto: removed {removed} crypto symbols")

        initial_capital = self.config.initial_capital
        self.results = {
            name: PortfolioResult(name=name, equity=initial_capital) for name in self.PORTFOLIOS
        }

    @staticmethod
    def _get_yahoo_ticker(symbol: str) -> str:
        """Translate internal symbol to Yahoo Finance ticker.

        Futures, forex, and CFD symbols use internal naming (e.g. MES-FUT,
        EURUSD-FX, IBUS500-CFD) that don't match Yahoo. The registry holds
        the correct Yahoo ticker for each.
        """
        _yhoo_ac = AssetClass.for_symbol(symbol)
        if _yhoo_ac in (AssetClass.FUTURES, AssetClass.CRYPTO_FUTURES):
            spec = get_contract_spec(symbol)
            return spec.yahoo_ticker if spec else symbol
        if _yhoo_ac == AssetClass.FOREX:
            spec = get_forex_spec(symbol)
            return spec.yahoo_ticker if spec else symbol
        if _yhoo_ac == AssetClass.CFD_INDEX:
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
            end = datetime.now(tz=UTC)
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(yahoo_ticker).history(start=start, end=end, interval=interval)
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
                    datetime.now(tz=UTC)
                    - datetime.fromtimestamp(_CACHE_FILE.stat().st_mtime, tz=UTC)
                ).total_seconds() / 3600
                print(f"  Loading production cache ({age_h:.1f}h old)...")
                try:
                    with open(_CACHE_FILE, "rb") as f:
                        self._data_cache = pickle.load(f)
                    print(f"  Loaded {len(self._data_cache)} symbol/interval pairs")
                    return
                except (pickle.UnpicklingError, EOFError, Exception) as e:
                    logger.error("Cache file corrupt: %s: %s", _CACHE_FILE, e)
                    _CACHE_FILE.unlink(missing_ok=True)
            # Try CPCV cache as fallback
            if _CPCV_CACHE.exists():
                age_h = (
                    datetime.now(tz=UTC)
                    - datetime.fromtimestamp(_CPCV_CACHE.stat().st_mtime, tz=UTC)
                ).total_seconds() / 3600
                print(f"  CPCV cache found ({age_h:.1f}h old), converting...")
                try:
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
                except (pickle.UnpicklingError, EOFError, Exception) as e:
                    logger.error("Cache file corrupt: %s: %s", _CPCV_CACHE, e)
                    _CPCV_CACHE.unlink(missing_ok=True)
            print("  No cache found, downloading fresh data...")

        # Download all data (batch per interval group, ~10-20x faster)
        from collections import defaultdict

        groups_by_interval: dict[str, list[str]] = defaultdict(list)
        for sym, interval in all_pairs:
            groups_by_interval[interval].append(sym)

        for interval, syms in groups_by_interval.items():
            yahoo_map = {s: self._get_yahoo_ticker(s) for s in syms}
            yahoo_tickers = list(yahoo_map.values())
            yahoo_to_internal = {v: k for k, v in yahoo_map.items()}
            print(f"  Batch downloading {len(syms)} symbols at {interval}...")
            try:
                end = datetime.now(tz=UTC)
                start = end - timedelta(days=self.months * 30 + 10)
                df_batch = yf.download(
                    tickers=yahoo_tickers,
                    start=start,
                    end=end,
                    interval=interval,
                    group_by="ticker",
                    threads=False,
                    progress=False,
                )
            except Exception as e:
                logger.warning("Batch download failed for %s: %s", interval, e)
                continue

            if df_batch is None or df_batch.empty:
                continue

            for yahoo_sym in yahoo_tickers:
                sym = yahoo_to_internal[yahoo_sym]
                cache_key = (sym, interval)
                try:
                    if len(yahoo_tickers) == 1:
                        df = df_batch.copy()
                        if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                            df.columns = df.columns.get_level_values(1)
                    else:
                        if hasattr(df_batch.columns, "get_level_values"):
                            if yahoo_sym not in df_batch.columns.get_level_values(0):
                                self._data_cache[cache_key] = None
                                continue
                            df = df_batch[yahoo_sym].copy()
                        else:
                            self._data_cache[cache_key] = None
                            continue
                    df = df.dropna(how="all")
                    if not df.empty and len(df) >= 60:
                        df.columns = df.columns.str.lower()
                        self._data_cache[cache_key] = df
                    else:
                        self._data_cache[cache_key] = None
                except Exception as e:
                    logger.debug("Error parsing %s: %s", sym, e)
                    self._data_cache[cache_key] = None

        # Save cache for --skip-download
        cached = {k: v for k, v in self._data_cache.items() if v is not None}
        if cached:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            with open(_CACHE_FILE, "wb") as f:
                pickle.dump(self._data_cache, f, protocol=pickle.HIGHEST_PROTOCOL)
            size_mb = _CACHE_FILE.stat().st_size / 1024 / 1024
            print(f"  Cache saved: {len(cached)} symbols ({size_mb:.1f} MB)")

    def _build_work_items(self) -> list[tuple[str, str, pd.DataFrame]]:
        """Build (symbol, interval, df) tuples from cached data."""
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
        items = []
        for region, interval in interval_map.items():
            for sym in self.symbols.get(region, []):
                cache_key = (sym, interval)
                df = self._data_cache.get(cache_key)
                if df is not None and len(df) >= 60:
                    items.append((sym, interval, df))
        return items

    def run_unified(self):
        """Run backtest using the unified cross-symbol timeline engine.

        Replicates production's paper_trader_v4.py exactly:
        - All symbols merged into one chronological timeline
        - Cross-symbol circuit breakers, cooldown, correlation blocking
        - Per-market entry/exit parameters via SimConfig

        Flow:
            Phase 0: Download/load OHLCV data (same as legacy)
            Phase 1: Precompute signals per symbol (parallel)
            Phase 2: Simulate per portfolio (sequential, cross-symbol)
        """
        total_symbols = sum(len(v) for v in self.symbols.values())
        mode = "SEQUENTIAL" if self.sequential else f"PARALLEL ({self.workers} workers)"

        print(f"\n{'=' * 90}")
        print(f"UNIFIED BACKTEST - ALL REGIONS ({total_symbols} SYMBOLS)")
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
        print(f"Signal precompute: {mode} | Simulation: SEQUENTIAL (cross-symbol)")
        skip_tag = " [--skip-download]" if self.skip_download else ""
        print(f"{'=' * 90}\n")

        # Phase 0: Download/load data
        print(f"--- Phase 0: Loading OHLCV data{skip_tag} ---")
        self._load_or_download_all()
        print()

        # Build work items from cached data
        work_items = self._build_work_items()

        # Download VIX data for dynamic R:R thresholds
        print("  Downloading VIX data for dynamic R:R...", end=" ")
        vix_daily = _download_vix_daily(self.months)
        print(f"{len(vix_daily)} daily values" if vix_daily else "FALLBACK (20.0)")

        # Phase 1: Precompute signals for all symbols
        print(f"--- Phase 1: Precomputing signals for {len(work_items)} symbols ({mode}) ---")
        t0 = time.time()

        symbol_data_list: list[SymbolData] = []

        if self.sequential:
            for sym, interval, df in work_items:
                sd = _precompute_symbol_data(sym, interval, df, vix_daily=vix_daily)
                if sd is not None:
                    symbol_data_list.append(sd)
                    if len(symbol_data_list) % 10 == 0:
                        print(f"  [{len(symbol_data_list)}/{len(work_items)}] precomputed")
        else:
            completed = 0
            with ProcessPoolExecutor(max_workers=self.workers) as pool:
                futures = {
                    pool.submit(
                        _precompute_symbol_data,
                        sym,
                        interval,
                        df,
                        6,
                        vix_daily,
                    ): sym
                    for sym, interval, df in work_items
                }
                for future in as_completed(futures):
                    sym = futures[future]
                    try:
                        sd = future.result()
                        if sd is not None:
                            symbol_data_list.append(sd)
                        completed += 1
                        if completed % 10 == 0 or completed == len(futures):
                            elapsed = time.time() - t0
                            print(f"  [{completed}/{len(futures)}] {elapsed:.0f}s elapsed")
                    except Exception as e:
                        print(f"  ERROR precomputing {sym}: {e}")

        elapsed1 = time.time() - t0
        total_signals = sum(len(sd.signals) for sd in symbol_data_list)
        print(
            f"\n--- Phase 1 complete: {len(symbol_data_list)} symbols, "
            f"{total_signals} signals ({elapsed1:.1f}s) ---\n"
        )

        # Phase 2: Run unified simulation per portfolio
        print("--- Phase 2: Running unified simulation (5 portfolios) ---")
        t1 = time.time()
        initial = self.config.initial_capital

        simulator = UnifiedSimulator()
        for pf_name in self.PORTFOLIOS:
            t_pf = time.time()
            sim_config = SimConfig.from_production(pf_name, self.config)
            trades = simulator.simulate(symbol_data_list, sim_config, pf_name)

            # Populate PortfolioResult
            self.results[pf_name].trades = trades
            total_pnl = sum(t.pnl for t in trades)
            self.results[pf_name].equity = initial + total_pnl
            self.results[pf_name].partial_exits = sum(
                1 for t in trades if t.exit_reason == "PARTIAL_PROFIT"
            )

            pf_elapsed = time.time() - t_pf
            print(
                f"  {pf_name:<12}: {len(trades):>4} trades, "
                f"${total_pnl:>+9,.0f} P&L ({pf_elapsed:.1f}s)"
            )

        elapsed2 = time.time() - t1
        total_elapsed = time.time() - t0
        print(f"\n--- Phase 2 complete: {elapsed2:.1f}s ---\n--- Total: {total_elapsed:.1f}s ---\n")

    def print_results(self):
        total_symbols = sum(len(v) for v in self.symbols.values())
        print(f"\n{'=' * 130}")
        print(f"COMBINED RESULTS - ALL 5 PORTFOLIOS ({total_symbols} Symbols, 8 Instrument Types)")
        print(f"{'=' * 130}\n")

        header = (
            f"{'Portfolio':<12} {'Total':>6} {'Crypt':>5} {'US':>4} {'EU':>4} "
            f"{'Asia':>4} {'Emrg':>4} {'Fut':>4} {'FX':>4} {'CFD':>4} "
            f"{'WR%':>6} {'P&L':>10} {'MaxDD':>6}"
        )
        print(header)
        print("-" * 130)

        sorted_results = sorted(self.results.values(), key=lambda x: x.total_pnl, reverse=True)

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

        for reason, count in sorted(all_exit_counts.items(), key=lambda x: x[1], reverse=True):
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
        print(f"  HYBRID crypto: {len(hybrid.crypto_trades)} trades, ${hybrid.crypto_pnl:,.0f} P&L")
        print(f"  SMART crypto:  {len(smart.crypto_trades)} trades, ${smart.crypto_pnl:,.0f} P&L")
        print(f"  MAX crypto:    {len(max_pf.crypto_trades)} trades, ${max_pf.crypto_pnl:,.0f} P&L")

        print("\nSTOCKS comparison (HYBRID should use CARVER logic):")
        print(f"  HYBRID stocks: {len(hybrid.stock_trades)} trades, ${hybrid.stock_pnl:,.0f} P&L")
        print(f"  CARVER stocks: {len(carver.stock_trades)} trades, ${carver.stock_pnl:,.0f} P&L")
        print(f"  MAX stocks:    {len(max_pf.stock_trades)} trades, ${max_pf.stock_pnl:,.0f} P&L")

        print(f"\n{'=' * 110}")
        winner = sorted_results[0]
        print(f"WINNER: {winner.name} with ${winner.total_pnl:,.2f} total P&L")
        print(f"{'=' * 110}\n")

    def print_detailed_analysis(self):
        """Print detailed per-symbol analysis for the best-performing portfolio."""
        # Dynamically select best portfolio by total P&L
        best_pf = max(self.results.values(), key=lambda r: r.total_pnl)

        print(f"\n{'=' * 110}")
        print(f"DETAILED SYMBOL ANALYSIS (Best Portfolio: {best_pf.name})")
        print(f"{'=' * 110}\n")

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
        sorted_symbols = sorted(symbol_stats.items(), key=lambda x: x[1]["pnl"], reverse=True)

        # Top performers
        print("TOP 15 SYMBOLS (by P&L):")
        print(f"{'Symbol':<12} {'Region':<8} {'Trades':>6} {'WR%':>6} {'PF':>6} {'P&L':>10}")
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
        print(f"{'Symbol':<12} {'Region':<8} {'Trades':>6} {'WR%':>6} {'PF':>6} {'P&L':>10}")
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
        print(f"EXIT REASON EFFECTIVENESS ({best_pf.name} portfolio)")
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

        print(f"{'Exit Reason':<25} {'Trades':>7} {'WR%':>7} {'Avg P&L':>10} {'Total P&L':>12}")
        print("-" * 70)
        for reason, stats in sorted(exit_stats.items(), key=lambda x: x[1]["pnl"], reverse=True):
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

        for pf in sorted(self.results.values(), key=lambda x: x.total_pnl, reverse=True):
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
        for region, stats in sorted(region_stats.items(), key=lambda x: x[1]["pnl"], reverse=True):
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
        losers = [s for s, st in sorted_symbols if st["pnl"] < -100 and st["trades"] >= 3]
        if losers:
            print(f"[!] Consider REMOVING ({len(losers)} symbols with P&L < -$100):")
            for sym in losers[:10]:
                stats = symbol_stats[sym]
                print(f"    {sym}: ${stats['pnl']:.0f} ({stats['trades']} trades)")

        # Find top performers to potentially increase allocation
        winners = [s for s, st in sorted_symbols if st["pnl"] > 100 and st["trades"] >= 3]
        if winners:
            print(
                f"\n[+] Consider INCREASING allocation ({len(winners)} symbols with P&L > +$100):"
            )
            for sym in winners[:10]:
                stats = symbol_stats[sym]
                wr = stats["wins"] / stats["trades"] * 100
                print(f"    {sym}: ${stats['pnl']:.0f} ({stats['trades']} trades, {wr:.0f}% WR)")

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
                    print("    --> TIME_EXIT hurting crypto, consider extending to 36h or 48h")

        print(f"\n{'=' * 110}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--analyze", action="store_true", help="Include detailed analysis")
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Reuse cached OHLCV data (own cache or CPCV cache)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Number of parallel workers (default: cpu_count)",
    )
    parser.add_argument(
        "--sequential",
        action="store_true",
        help="Force sequential execution (for debugging/comparison)",
    )
    parser.add_argument(
        "--skip-crypto",
        action="store_true",
        help="Exclude crypto symbols from backtest (saves time when max_crypto=0)",
    )
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    bt = ProductionBacktesterV2(
        months=months,
        skip_download=args.skip_download,
        workers=args.workers,
        sequential=args.sequential,
        skip_crypto=args.skip_crypto,
    )

    bt.run_unified()

    bt.print_results()

    if args.analyze:
        bt.print_detailed_analysis()


if __name__ == "__main__":
    main()
