#!/usr/bin/env python3
"""
Unified Backtest Engine
=======================
Production-parity backtest with Parquet data cache for efficient backtesting.

Uses src/core/ modules for EXACT parity with paper_trader_v4.py:
- src.core.types.Position, Trade, PortfolioSnapshot
- src.core.exit_engine.evaluate_exit()
- src.core.entry_filters.can_enter_*() including can_enter_max()
- src.core.position_sizer.calculate_*_size()
- src.core.commission.calculate_commission()
- src.core.trading_config.TradingConfig

Features:
- Parquet-based caching (~10x smaller than SQLite, no corruption)
- Incremental data updates (fetch only new bars)
- All 5 portfolios: CONSERVATIVE, HYBRID, SMART, CARVER, MAX
- VIX-based regime detection
- Correlation filtering
- Sector concentration limits

Run with:
    python backtests/unified_backtest_engine.py                  # Default 6 months
    python backtests/unified_backtest_engine.py --months 12      # 12 months
    python backtests/unified_backtest_engine.py --portfolios max # Single portfolio
    python backtests/unified_backtest_engine.py --refresh-cache  # Force refresh

Created: 2026-02-01
"""

import argparse
import json
import logging
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

# ============================================================================
# src/core/ imports (SAME AS paper_trader_v4.py)
# ============================================================================
from src.core.commission import CommissionSchedule, calculate_commission
from src.core.entry_filters import (
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_max,
    can_enter_smart,
)
from src.core.exit_engine import check_smart_partial_exit, evaluate_exit
from src.core.position_sizer import (
    calculate_carver_size,
    calculate_smart_size,
    calculate_standard_size,
)
from src.core.symbol_classifier import (
    is_crypto,
    is_international,
    is_leveraged_etf,
    is_us_stock,
)
from src.core.trading_config import TradingConfig
from src.core.types import PortfolioSnapshot, Position, Trade
from src.indicators.core import atr as calculate_atr_indicator
from src.persistence import ParquetCache
from src.signals.unified_scorer import UnifiedSignalScorer

# ============================================================================
# LOGGING
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("unified_backtest")

# ============================================================================
# CONSTANTS
# ============================================================================
ROOT = Path(__file__).resolve().parent.parent

SECTOR_MAP = {
    "NVDA": "semiconductor",
    "AMD": "semiconductor",
    "INTC": "semiconductor",
    "AAPL": "tech",
    "MSFT": "tech",
    "GOOGL": "tech",
    "META": "tech",
    "AMZN": "retail",
    "TSLA": "auto",
    "COIN": "crypto_stock",
}

INVERSE_ETFS = frozenset({"TZA", "SOXS", "LABD"})
BULL_ETFS = frozenset({"TQQQ", "SOXL", "LABU"})
LEVERAGED_ETFS = INVERSE_ETFS | BULL_ETFS

# Default symbols (from validated_watchlist.json)
DEFAULT_CRYPTO = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",
    "DOT-USD",
    "NEAR-USD",
    "ADA-USD",
    "MATIC-USD",
]
DEFAULT_US_STOCKS = [
    "NVDA",
    "AMD",
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "META",
    "TSLA",
    "COIN",
    "PLTR",
    "HOOD",
    "RKLB",
]
DEFAULT_EURO = ["SAP.DE", "BA.L", "TEF.MC", "SAN.MC", "BNP.PA", "ENEL.MI"]
DEFAULT_ASIAN = ["9432.T", "9984.T", "D05.SI", "U11.SI"]
DEFAULT_LEVERAGED = ["SOXL", "SOXS", "LABU", "LABD", "TZA"]


# ============================================================================
# PORTFOLIO CLASS
# ============================================================================
@dataclass
class BacktestPortfolio:
    """Portfolio state for backtest."""

    name: str
    initial_capital: float = 10000.0
    cash: float = field(default=0.0)
    positions: dict[str, Position] = field(default_factory=dict)
    trades: list[Trade] = field(default_factory=list)
    total_commissions: float = 0.0
    peak_equity: float = field(default=0.0)

    def __post_init__(self):
        if self.cash == 0.0:
            self.cash = self.initial_capital
        if self.peak_equity == 0.0:
            self.peak_equity = self.initial_capital

    def get_equity(self) -> float:
        """Calculate current equity (cash + unrealized P&L)."""
        unrealized = sum(p.get_pnl(p.current_price) for p in self.positions.values())
        return self.cash + unrealized

    def get_drawdown(self) -> float:
        """Calculate current drawdown percentage."""
        equity = self.get_equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        if self.peak_equity > 0:
            return ((self.peak_equity - equity) / self.peak_equity) * 100
        return 0.0

    def count_by_type(self, config: TradingConfig) -> dict[str, int]:
        """Count positions by asset type."""
        counts = {
            "crypto": 0,
            "stock": 0,
            "us_stock": 0,
            "international": 0,
            "leveraged": 0,
        }
        for sym in self.positions:
            if is_crypto(sym):
                counts["crypto"] += 1
            elif is_leveraged_etf(sym, config.leveraged_etfs):
                counts["leveraged"] += 1
                counts["stock"] += 1
            elif is_international(sym):
                counts["international"] += 1
                counts["stock"] += 1
            elif is_us_stock(sym):
                counts["us_stock"] += 1
                counts["stock"] += 1
        return counts

    def to_snapshot(self, config: TradingConfig) -> PortfolioSnapshot:
        """Convert to PortfolioSnapshot for entry filters."""
        counts = self.count_by_type(config)
        return PortfolioSnapshot(
            name=self.name,
            equity=self.get_equity(),
            cash=self.cash,
            num_positions=len(self.positions),
            num_crypto=counts.get("crypto", 0),
            num_stocks=counts.get("stock", 0),
            num_us_stocks=counts.get("us_stock", 0),
            num_international=counts.get("international", 0),
            num_leveraged=counts.get("leveraged", 0),
            open_symbols=list(self.positions.keys()),
            recent_trades=list(self.trades[-50:]),
            peak_equity=self.peak_equity,
        )


# ============================================================================
# UNIFIED BACKTEST ENGINE
# ============================================================================
class UnifiedBacktestEngine:
    """
    Unified backtest engine using src/core modules and Parquet cache.

    All 5 portfolios use the SAME logic as paper_trader_v4.py production.
    """

    def __init__(
        self,
        config: TradingConfig,
        cache: ParquetCache | None = None,
        portfolios: list[str] | None = None,
    ):
        self.config = config
        self.cache = cache or ParquetCache()
        self.scorer = UnifiedSignalScorer()
        self.commission_schedule = CommissionSchedule.from_production()

        # Initialize selected portfolios
        portfolio_names = portfolios or [
            "conservative",
            "hybrid",
            "smart",
            "carver",
            "max",
        ]
        self.portfolios = {
            name: BacktestPortfolio(name, config.initial_capital)
            for name in portfolio_names
        }

        # Regime detection
        self.vix_df: pd.DataFrame | None = None
        self.regime_series: pd.Series | None = None

        # Data storage for correlation
        self.data: dict[str, pd.DataFrame] = {}

        # Correlation thresholds
        self.corr_threshold_stock = 0.70
        self.corr_threshold_crypto = 0.90
        self.corr_lookback = 20

    def load_vix_data(self, months: int = 24) -> None:
        """Load VIX data for regime detection."""
        log.info("Loading VIX data for regime detection...")
        try:
            # Try cache first
            vix_df = self.cache.get_ohlcv("^VIX", "1d")
            if vix_df is not None and len(vix_df) >= 50:
                log.info(f"Loaded VIX from cache: {len(vix_df)} bars")
            else:
                # Fetch from Yahoo
                ticker = yf.Ticker("^VIX")
                vix_df = ticker.history(period=f"{months}mo", interval="1d")
                if vix_df is not None and len(vix_df) >= 50:
                    vix_df = vix_df.reset_index()
                    vix_df.columns = [c.lower() for c in vix_df.columns]
                    self.cache.store_ohlcv("^VIX", "1d", vix_df)
                    log.info(f"Fetched VIX from Yahoo: {len(vix_df)} bars")

            if vix_df is not None and len(vix_df) >= 50:
                self.vix_df = vix_df
                self.regime_series = self._calculate_regime_series(vix_df)
                log.info(f"Regime detection ready: {len(self.regime_series)} days")
            else:
                log.warning("VIX data unavailable - using NEUTRAL regime")
        except Exception as e:
            log.warning(f"VIX load error: {e} - using NEUTRAL regime")

    def _calculate_regime_series(self, vix_df: pd.DataFrame) -> pd.Series:
        """Calculate market regime from VIX data."""
        VIX_COMPLACENT = 15.0
        VIX_ELEVATED = 25.0
        VIX_PANIC = 35.0

        def get_regime(vix_val):
            if vix_val >= VIX_PANIC:
                return "EXTREME_BEAR"
            elif vix_val >= VIX_ELEVATED:
                return "BEAR"
            elif vix_val <= VIX_COMPLACENT:
                return "BULL"
            else:
                return "NEUTRAL"

        regime_series = vix_df["close"].apply(get_regime)
        dates = pd.to_datetime(
            vix_df["date"] if "date" in vix_df.columns else vix_df.index
        )
        if dates.dt.tz is not None:
            dates = dates.dt.tz_convert(None)
        regime_series.index = dates.dt.normalize()
        return regime_series

    def get_regime_for_date(self, date: datetime) -> str:
        """Get market regime for a specific date."""
        if self.regime_series is None or self.regime_series.empty:
            return "NEUTRAL"

        date_key = pd.Timestamp(date)
        if date_key.tz is not None:
            date_key = date_key.tz_convert(None)
        date_key = date_key.normalize()

        if date_key in self.regime_series.index:
            return self.regime_series[date_key]

        prior_dates = self.regime_series.index[self.regime_series.index <= date_key]
        if len(prior_dates) > 0:
            return self.regime_series[prior_dates[-1]]

        return "NEUTRAL"

    def get_vix_for_date(self, date: datetime) -> float:
        """Get VIX level for a specific date (for MAX dynamic R:R)."""
        if self.vix_df is None or self.vix_df.empty:
            return 20.0  # Default moderate VIX

        dates = pd.to_datetime(
            self.vix_df["date"] if "date" in self.vix_df.columns else self.vix_df.index
        )
        if dates.dt.tz is not None:
            dates = dates.dt.tz_convert(None)

        date_key = pd.Timestamp(date)
        if date_key.tz is not None:
            date_key = date_key.tz_convert(None)
        date_key = date_key.normalize()

        mask = dates.dt.normalize() <= date_key
        if mask.any():
            return float(self.vix_df.loc[mask, "close"].iloc[-1])
        return 20.0

    def load_data(
        self,
        symbols: list[str],
        months: int = 6,
        refresh: bool = False,
    ) -> dict[str, pd.DataFrame]:
        """Load historical data using Parquet cache."""
        log.info(f"Loading data for {len(symbols)} symbols ({months} months)...")
        data = {}

        def fetch_symbol(sym: str) -> tuple[str, pd.DataFrame | None]:
            interval = "4h" if is_crypto(sym) else "1d"

            # Check cache first (unless refresh requested)
            if not refresh:
                cached_df = self.cache.get_ohlcv(sym, interval)
                if cached_df is not None and len(cached_df) >= 50:
                    return sym, cached_df

            # Fetch from Yahoo
            try:
                ticker = yf.Ticker(sym)
                df = ticker.history(period=f"{months}mo", interval=interval)
                if df is not None and len(df) >= 50:
                    df = df.reset_index()
                    df.columns = [c.lower() for c in df.columns]
                    self.cache.store_ohlcv(sym, interval, df)
                    return sym, df
            except Exception as e:
                log.debug(f"Error fetching {sym}: {e}")
            return sym, None

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {executor.submit(fetch_symbol, s): s for s in symbols}
            for future in as_completed(futures):
                sym, df = future.result()
                if df is not None and len(df) >= 50:
                    data[sym] = df
                    log.debug(f"Loaded {sym}: {len(df)} bars")

        log.info(f"Loaded {len(data)}/{len(symbols)} symbols")
        self.data = data
        return data

    def calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate ATR for position sizing."""
        if len(df) < period + 1:
            return 0.0
        high = df["high"].values
        low = df["low"].values
        close = df["close"].values
        atr_values = calculate_atr_indicator(high, low, close, period=period)
        if len(atr_values) > 0 and not np.isnan(atr_values[-1]):
            return float(atr_values[-1])
        return 0.0

    def generate_signal(
        self, symbol: str, df: pd.DataFrame, bar_idx: int
    ) -> dict | None:
        """Generate trading signal for a specific bar."""
        if bar_idx < 50:
            return None

        df_slice = df.iloc[: bar_idx + 1].copy()
        trading_signal = self.scorer.generate_signal(df_slice, symbol)
        if not trading_signal or trading_signal.score == 0:
            return None

        atr = self.calculate_atr(df_slice)
        if atr <= 0:
            return None

        price = float(df_slice["close"].iloc[-1])
        direction = "long" if "LONG" in trading_signal.direction else "short"

        if direction == "long":
            stop_loss = price - (atr * 2.0)
            target = price + (atr * 3.0)
        else:
            stop_loss = price + (atr * 2.0)
            target = price - (atr * 3.0)

        # Calculate R:R
        risk = abs(price - stop_loss)
        reward = abs(target - price)
        rr_ratio = reward / risk if risk > 0 else 0

        signal = {
            "symbol": symbol,
            "score": trading_signal.score,
            "direction": direction,
            "entry_quality": trading_signal.entry_quality,
            "confidence": trading_signal.confidence,
            "atr": atr,
            "entry_price": price,
            "stop_loss": stop_loss,
            "target": target,
            "risk_reward": rr_ratio,
            "_df": df_slice,
        }

        # Efficiency ratio
        if len(df_slice) >= 10:
            price_change = abs(df_slice["close"].iloc[-1] - df_slice["close"].iloc[-10])
            total_movement = df_slice["close"].diff().abs().iloc[-10:].sum()
            signal["efficiency_ratio"] = (
                price_change / total_movement if total_movement > 0 else 0
            )
        else:
            signal["efficiency_ratio"] = 0.15

        return signal

    def check_correlation(
        self, symbol: str, portfolio: BacktestPortfolio, bar_date: datetime
    ) -> tuple[bool, str]:
        """Check if symbol is too correlated with existing positions."""
        if not portfolio.positions or not self.data:
            return True, "OK"

        new_is_crypto = is_crypto(symbol)
        threshold = (
            self.corr_threshold_crypto if new_is_crypto else self.corr_threshold_stock
        )

        if symbol not in self.data:
            return True, "No data"

        df_new = self.data[symbol]
        returns_new = self._get_returns_up_to_date(df_new, bar_date, self.corr_lookback)
        if returns_new is None or len(returns_new) < 10:
            return True, "Insufficient data"

        for existing_symbol in portfolio.positions:
            if existing_symbol not in self.data:
                continue

            df_exist = self.data[existing_symbol]
            returns_exist = self._get_returns_up_to_date(
                df_exist, bar_date, self.corr_lookback
            )
            if returns_exist is None or len(returns_exist) < 10:
                continue

            min_len = min(len(returns_new), len(returns_exist))
            if min_len < 10:
                continue

            r1 = returns_new.iloc[-min_len:].values
            r2 = returns_exist.iloc[-min_len:].values

            corr = np.corrcoef(r1, r2)[0, 1]
            if not np.isnan(corr) and abs(corr) > threshold:
                return False, f"CORRELATION ({symbol}/{existing_symbol}={corr:.2f})"

        return True, "OK"

    def _get_returns_up_to_date(
        self, df: pd.DataFrame, bar_date: datetime, lookback: int
    ) -> pd.Series | None:
        """Get returns up to a specific date."""
        try:
            if "date" in df.columns:
                df_dates = pd.to_datetime(df["date"])
                if df_dates.dt.tz is not None:
                    df_dates = df_dates.dt.tz_convert(None)
            else:
                df_dates = pd.to_datetime(df.index)
                if df_dates.tz is not None:
                    df_dates = df_dates.tz_convert(None)

            bar_date_norm = pd.Timestamp(bar_date)
            if bar_date_norm.tz is not None:
                bar_date_norm = bar_date_norm.tz_convert(None)

            mask = df_dates <= bar_date_norm
            df_slice = df[mask].tail(lookback + 5)

            if len(df_slice) < lookback:
                return None

            returns = df_slice["close"].pct_change().dropna()
            return returns.tail(lookback)
        except Exception:
            return None

    def can_enter(
        self,
        portfolio_name: str,
        signal: dict,
        portfolio: BacktestPortfolio,
        bar_date: datetime,
    ) -> tuple[bool, str]:
        """Check entry using src/core entry filters."""
        snapshot = portfolio.to_snapshot(self.config)
        sector_counts = {SECTOR_MAP.get(s, "other"): 1 for s in portfolio.positions}
        lev_count = sum(
            1
            for s in portfolio.positions
            if is_leveraged_etf(s, self.config.leveraged_etfs)
        )

        current_regime = self.get_regime_for_date(bar_date)
        vix_level = self.get_vix_for_date(bar_date)

        # Block during extreme bear (VIX panic)
        if current_regime == "EXTREME_BEAR":
            return False, "REGIME_BLOCK (VIX panic)"

        # Calendar filter (weekday only for stocks)
        symbol = signal.get("symbol", "")
        if not is_crypto(symbol):
            if bar_date.weekday() >= 5:
                return False, "CALENDAR_BLOCK (weekend)"

        # Correlation filter
        corr_ok, corr_reason = self.check_correlation(symbol, portfolio, bar_date)
        if not corr_ok:
            return False, corr_reason

        # Get DataFrame for momentum/volume checks
        df = signal.get("_df")

        # Portfolio-specific entry filter
        if portfolio_name == "conservative":
            decision = can_enter_conservative(
                signal=signal,
                snapshot=snapshot,
                config=self.config,
                current_regime=current_regime,
                inverse_etfs=INVERSE_ETFS,
                bull_etfs=BULL_ETFS,
                sector_map=SECTOR_MAP,
                sector_counts=sector_counts,
                max_per_sector=2,
                max_leveraged=2,
                leveraged_count=lev_count,
            )
        elif portfolio_name == "hybrid":
            decision = can_enter_hybrid(
                signal=signal,
                snapshot=snapshot,
                config=self.config,
                df=df,
                current_regime=current_regime,
                inverse_etfs=INVERSE_ETFS,
                bull_etfs=BULL_ETFS,
                sector_map=SECTOR_MAP,
                sector_counts=sector_counts,
                max_per_sector=2,
                max_leveraged=2,
                leveraged_count=lev_count,
            )
        elif portfolio_name == "smart":
            decision = can_enter_smart(
                signal=signal,
                snapshot=snapshot,
                config=self.config,
                df=df,
                current_regime=current_regime,
                inverse_etfs=INVERSE_ETFS,
                bull_etfs=BULL_ETFS,
                sector_map=SECTOR_MAP,
                sector_counts=sector_counts,
                max_per_sector=2,
                max_leveraged=2,
                leveraged_count=lev_count,
            )
        elif portfolio_name == "carver":
            decision = can_enter_carver(
                signal=signal,
                snapshot=snapshot,
                config=self.config,
                current_regime=current_regime,
                inverse_etfs=INVERSE_ETFS,
                bull_etfs=BULL_ETFS,
                sector_map=SECTOR_MAP,
                sector_counts=sector_counts,
                max_per_sector=2,
                max_leveraged=2,
                leveraged_count=lev_count,
            )
        elif portfolio_name == "max":
            decision = can_enter_max(
                signal=signal,
                snapshot=snapshot,
                config=self.config,
                df=df,
                current_regime=current_regime,
                inverse_etfs=INVERSE_ETFS,
                bull_etfs=BULL_ETFS,
                sector_map=SECTOR_MAP,
                sector_counts=sector_counts,
                max_per_sector=2,
                max_leveraged=2,
                leveraged_count=lev_count,
                vix_level=vix_level,
            )
        else:
            return False, "Unknown portfolio"

        return decision.can_enter, decision.reason

    def enter_position(
        self, portfolio: BacktestPortfolio, signal: dict, bar_time: datetime
    ) -> Position | None:
        """Enter a position with proper sizing and commission."""
        symbol = signal["symbol"]
        price = signal["entry_price"]
        atr = signal.get("atr", 0)
        direction = signal.get("direction", "long")

        # Calculate position size
        equity = portfolio.get_equity()
        base_shares = calculate_standard_size(
            equity, price, self.config.positions.max_position_pct
        )

        # Apply portfolio-specific sizing
        if portfolio.name == "smart" and self.config.smart.dynamic_sizing_enabled:
            base_shares = calculate_smart_size(
                base_shares, signal.get("score", 0), self.config
            )
        elif portfolio.name == "carver":
            pnl_list = [t.pnl for t in portfolio.trades[-50:]]
            base_shares = calculate_carver_size(
                equity, price, atr, pnl_list, self.config, transition_multiplier=1.0
            )
        elif portfolio.name == "max":
            # MAX uses SMART-style sizing
            if self.config.smart.dynamic_sizing_enabled:
                base_shares = calculate_smart_size(
                    base_shares, signal.get("score", 0), self.config
                )

        shares = max(1, int(base_shares)) if not is_crypto(symbol) else base_shares
        if shares <= 0:
            return None

        # Commission
        commission = calculate_commission(
            shares,
            price,
            symbol,
            schedule=self.commission_schedule,
            leveraged_set=self.config.leveraged_etfs,
        )

        # Check cash
        cost = shares * price + commission
        if cost > portfolio.cash:
            shares = int((portfolio.cash - commission) / price)
            if shares <= 0:
                return None
            cost = shares * price + commission

        # Create position
        position = Position(
            symbol=symbol,
            direction=direction,
            entry_price=price,
            shares=shares,
            stop_loss=signal["stop_loss"],
            target=signal["target"],
            entry_time=bar_time,
            entry_commission=commission,
            atr=atr,
            current_price=price,
            highest_price=price,
            lowest_price=price,
            signal_quality=signal.get("entry_quality", ""),
            signal_score=signal.get("score", 0),
        )

        portfolio.positions[symbol] = position
        portfolio.cash -= cost
        portfolio.total_commissions += commission

        return position

    def update_position(
        self,
        portfolio: BacktestPortfolio,
        symbol: str,
        price: float,
        bar_time: datetime,
    ) -> str | None:
        """Update position and check for exit."""
        if symbol not in portfolio.positions:
            return None

        position = portfolio.positions[symbol]
        position.update_price_tracking(price)

        # Check exit using core
        decision = evaluate_exit(
            position=position,
            current_price=price,
            config=self.config,
            now=bar_time,
            adaptive_atr_multiplier=1.0,
            portfolio_name=portfolio.name,
        )

        if decision.should_exit:
            return decision.exit_reason

        # Check SMART partial exit
        if (
            portfolio.name in ["smart", "hybrid", "max"]
            and not position.partial_exit_done
        ):
            partial = check_smart_partial_exit(position, price, self.config)
            if partial.should_exit and partial.is_partial:
                self._execute_partial_exit(portfolio, position, price, bar_time)

        return None

    def _execute_partial_exit(
        self,
        portfolio: BacktestPortfolio,
        position: Position,
        price: float,
        bar_time: datetime,
    ):
        """Execute partial exit (A1: 50% at +1.5%)."""
        shares_to_close = position.shares * 0.5
        commission = calculate_commission(
            shares_to_close,
            price,
            position.symbol,
            schedule=self.commission_schedule,
            leveraged_set=self.config.leveraged_etfs,
        )

        pnl = position.get_pnl(price) * 0.5 - commission
        pnl_pct = position.get_pnl_pct(price)

        trade = Trade(
            symbol=position.symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=price,
            shares=shares_to_close,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason="PARTIAL_PROFIT",
            entry_time=position.entry_time,
            exit_time=bar_time,
            entry_commission=position.entry_commission * 0.5,
            exit_commission=commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            mae=position.mae,
            mfe=position.mfe,
        )

        portfolio.trades.append(trade)
        portfolio.cash += shares_to_close * price - commission
        portfolio.total_commissions += commission

        position.shares -= shares_to_close
        position.partial_exit_done = True
        position.entry_commission *= 0.5

    def exit_position(
        self,
        portfolio: BacktestPortfolio,
        symbol: str,
        reason: str,
        price: float,
        bar_time: datetime,
    ):
        """Exit position completely."""
        if symbol not in portfolio.positions:
            return

        position = portfolio.positions[symbol]
        commission = calculate_commission(
            position.shares,
            price,
            symbol,
            schedule=self.commission_schedule,
            leveraged_set=self.config.leveraged_etfs,
        )

        pnl = position.get_pnl(price) - position.entry_commission - commission
        pnl_pct = position.get_pnl_pct(price)

        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=price,
            shares=position.shares,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_time=position.entry_time,
            exit_time=bar_time,
            entry_commission=position.entry_commission,
            exit_commission=commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            mae=position.mae,
            mfe=position.mfe,
        )

        portfolio.trades.append(trade)
        portfolio.cash += position.shares * price - commission
        portfolio.total_commissions += commission
        del portfolio.positions[symbol]

    def run(self, data: dict[str, pd.DataFrame]) -> dict[str, dict]:
        """Run backtest on all portfolios."""
        self.data = data

        # Get common date range
        all_dates = set()
        for df in data.values():
            dates = pd.to_datetime(df["date"] if "date" in df.columns else df.index)
            for d in dates:
                if hasattr(d, "tz") and d.tz is not None:
                    all_dates.add(d.replace(tzinfo=None))
                else:
                    all_dates.add(d)
        dates_sorted = sorted(all_dates)

        log.info(f"Backtesting {len(data)} symbols over {len(dates_sorted)} bars")

        total_bars = len(dates_sorted)
        progress_interval = max(1, total_bars // 20)

        for i, bar_date in enumerate(dates_sorted):
            if i > 0 and i % progress_interval == 0:
                pct = (i / total_bars) * 100
                log.info(f"Progress: {pct:.0f}% ({i}/{total_bars})")

            bar_time = bar_date if isinstance(bar_date, datetime) else datetime.now()

            # Process each symbol
            for symbol, df in data.items():
                date_col = "date" if "date" in df.columns else df.index.name
                if date_col == "date":
                    df_dates = pd.to_datetime(df["date"])
                    if df_dates.dt.tz is not None:
                        df_dates = df_dates.dt.tz_convert(None)
                else:
                    df_dates = pd.to_datetime(df.index)
                    if df_dates.tz is not None:
                        df_dates = df_dates.tz_convert(None)

                mask = df_dates <= bar_date
                if not mask.any():
                    continue

                bar_idx = mask.sum() - 1
                if bar_idx < 50:
                    continue

                price = float(df.iloc[bar_idx]["close"])

                # Update existing positions
                for _pf_name, portfolio in self.portfolios.items():
                    if symbol in portfolio.positions:
                        exit_reason = self.update_position(
                            portfolio, symbol, price, bar_time
                        )
                        if exit_reason:
                            self.exit_position(
                                portfolio, symbol, exit_reason, price, bar_time
                            )

                # Try entries (generate signal once, test all portfolios)
                signal = self.generate_signal(symbol, df, bar_idx)
                if signal:
                    for pf_name, portfolio in self.portfolios.items():
                        if symbol not in portfolio.positions:
                            can_enter, reason = self.can_enter(
                                pf_name, signal, portfolio, bar_date
                            )
                            if can_enter:
                                self.enter_position(portfolio, signal, bar_time)

        # Final results
        results = {}
        for pf_name, portfolio in self.portfolios.items():
            # Close remaining positions at last price
            for symbol in list(portfolio.positions.keys()):
                if symbol in data:
                    last_price = float(data[symbol]["close"].iloc[-1])
                    self.exit_position(
                        portfolio, symbol, "BACKTEST_END", last_price, dates_sorted[-1]
                    )

            equity = portfolio.get_equity()
            total_pnl = equity - portfolio.initial_capital
            total_return = (total_pnl / portfolio.initial_capital) * 100

            wins = [t for t in portfolio.trades if t.pnl > 0]
            losses = [t for t in portfolio.trades if t.pnl <= 0]
            win_rate = (
                len(wins) / len(portfolio.trades) * 100 if portfolio.trades else 0
            )

            results[pf_name] = {
                "final_equity": equity,
                "total_pnl": total_pnl,
                "total_return_pct": total_return,
                "total_trades": len(portfolio.trades),
                "wins": len(wins),
                "losses": len(losses),
                "win_rate": win_rate,
                "max_drawdown": portfolio.get_drawdown(),
                "total_commissions": portfolio.total_commissions,
            }

            log.info(
                f"{pf_name.upper():12} | "
                f"Equity: ${equity:,.2f} | "
                f"Return: {total_return:+.1f}% | "
                f"Trades: {len(portfolio.trades)} | "
                f"Win: {win_rate:.0f}%"
            )

        return results


# ============================================================================
# CLI
# ============================================================================
def main():
    parser = argparse.ArgumentParser(description="Unified Backtest Engine")
    parser.add_argument(
        "--months", type=int, default=6, help="Months of history (default: 6)"
    )
    parser.add_argument(
        "--portfolios",
        type=str,
        default="all",
        help="Portfolios to test: all, con, hybrid, smart, carver, max (comma-separated)",
    )
    parser.add_argument(
        "--refresh-cache", action="store_true", help="Force refresh data cache"
    )
    parser.add_argument(
        "--cache-stats", action="store_true", help="Show cache statistics and exit"
    )
    parser.add_argument(
        "--symbols",
        type=str,
        default="default",
        help="Symbol list: default, crypto, all, or comma-separated list",
    )
    args = parser.parse_args()

    # Initialize cache
    cache = ParquetCache()

    # Cache stats mode
    if args.cache_stats:
        stats = cache.get_cache_stats()
        print(f"\n{'='*60}")
        print("PARQUET CACHE STATISTICS")
        print(f"{'='*60}")
        print(f"Total symbols: {stats['total_symbols']}")
        print(f"Total size:    {stats['total_size_mb']:.1f} MB")
        print("\nBy interval:")
        for interval, count in stats.get("by_interval", {}).items():
            print(f"  {interval}: {count} symbols")
        return

    # Load config
    config = TradingConfig.from_yaml(ROOT / "config.yaml")

    # Parse portfolios
    if args.portfolios == "all":
        portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    else:
        pf_map = {
            "con": "conservative",
            "hybrid": "hybrid",
            "smart": "smart",
            "carver": "carver",
            "max": "max",
        }
        portfolios = [
            pf_map.get(p.strip().lower(), p.strip().lower())
            for p in args.portfolios.split(",")
        ]

    # Parse symbols
    if args.symbols == "default":
        symbols = (
            DEFAULT_CRYPTO[:7]
            + DEFAULT_US_STOCKS[:8]
            + DEFAULT_EURO[:4]
            + DEFAULT_LEVERAGED[:3]
        )
    elif args.symbols == "crypto":
        symbols = DEFAULT_CRYPTO
    elif args.symbols == "all":
        symbols = (
            DEFAULT_CRYPTO
            + DEFAULT_US_STOCKS
            + DEFAULT_EURO
            + DEFAULT_ASIAN
            + DEFAULT_LEVERAGED
        )
    else:
        symbols = [s.strip().upper() for s in args.symbols.split(",")]

    log.info(f"Starting unified backtest: {args.months} months, {len(symbols)} symbols")
    log.info(f"Portfolios: {', '.join(portfolios)}")

    # Initialize engine
    engine = UnifiedBacktestEngine(config, cache, portfolios)
    engine.load_vix_data(args.months + 6)

    # Load data
    start_time = time.time()
    data = engine.load_data(symbols, args.months, refresh=args.refresh_cache)

    if not data:
        log.error("No data loaded - exiting")
        return

    # Run backtest
    results = engine.run(data)

    elapsed = time.time() - start_time
    log.info(f"\nBacktest completed in {elapsed:.1f}s")

    # Save results
    results_file = ROOT / "data" / "unified_backtest_results.json"
    with open(results_file, "w") as f:
        json.dump(results, f, indent=2)
    log.info(f"Results saved to {results_file}")


if __name__ == "__main__":
    main()
