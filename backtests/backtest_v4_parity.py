#!/usr/bin/env python3
"""
V4 Parity Backtest
==================
Backtest using src/core/ modules to verify parity with paper_trader_v4.py.

This backtest uses the SAME trading logic as v4 production:
- src.core.types.Position, Trade
- src.core.exit_engine.evaluate_exit()
- src.core.entry_filters.can_enter_*()
- src.core.position_sizer.calculate_*_size()
- src.core.commission.calculate_commission()
- src.core.trading_config.TradingConfig

TIMEFRAME NOTE (P2-13 Audit 2026-01-31):
----------------------------------------
This backtest intentionally uses different timeframes than production:
  - Production: Crypto=4h, US stocks=5m, European=4h, Asian=1h
  - Backtest:   Crypto=4h, All stocks=1d

The 1d interval for stocks (vs 5m/4h/1h production) is deliberate because:
1. yfinance limits intraday history; daily data extends to 2+ years
2. Long-term backtests (6-24 months) require consistent historical depth
3. Focus is on validating src/core module parity, not exact timeframe matching
4. Daily signals still exercise the same entry/exit logic

Run with:
    python backtests/backtest_v4_parity.py                    # Default 6 months
    python backtests/backtest_v4_parity.py --months 12        # 12 months
    python backtests/backtest_v4_parity.py --workers 16       # 16 parallel workers
    python backtests/backtest_v4_parity.py --gpu              # Enable GPU acceleration

Created: 2026-01-28
"""

import argparse
import json
import logging
import time
import warnings
from concurrent.futures import as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

warnings.filterwarnings("ignore")

# Setup path
ROOT = Path(__file__).resolve().parent.parent
import numpy as np
import pandas as pd
import yfinance as yf

# GPU acceleration
try:
    import cupy as cp

    GPU_AVAILABLE = True
except ImportError:
    cp = np
    GPU_AVAILABLE = False

# ============================================================================
# src/core/ imports (SAME AS paper_trader_v4.py)
# ============================================================================
from src.core.commission import CommissionSchedule, calculate_commission
from src.core.entry_filters import (
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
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
from src.signals.unified_scorer import UnifiedSignalScorer

# ============================================================================
# LOGGING
# ============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("v4_parity_bt")

# ============================================================================
# CONSTANTS
# ============================================================================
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
INVERSE_ETFS = {"TZA", "SOXS", "LABD"}
BULL_ETFS = {"TQQQ", "SOXL", "LABU"}
LEVERAGED_ETFS = INVERSE_ETFS | BULL_ETFS


# Symbol lists - loaded from validated_watchlist.json (same as production)
def _load_validated_symbols() -> dict[str, list[str]]:
    """Load symbols from validated_watchlist.json to match production."""
    import json

    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"
    symbols = {
        "crypto": [],
        "us_stocks": [],
        "european": [],
        "asian": [],
        "emerging": [],
        "leveraged": [],
    }

    try:
        with open(watchlist_path, encoding="utf-8") as f:
            data = json.load(f)

        # Map watchlist categories to backtest categories
        symbols["us_stocks"] = data.get("validated", [])  # US 5m stocks
        symbols["crypto"] = data.get("validated_4h", [])  # Crypto 4h
        symbols["european"] = data.get("validated_europe_4h", [])  # European 4h
        symbols["asian"] = data.get("validated_asia_1h", [])  # Asian 1h
        symbols["emerging"] = data.get("validated_emerging_1h", [])  # Emerging 1h

        # Add excellent/good symbols
        for quality in ["excellent", "good"]:
            symbols["us_stocks"].extend(data.get(quality, []))
            symbols["crypto"].extend(data.get(f"{quality}_4h", []))
            symbols["european"].extend(data.get(f"{quality}_europe_4h", []))
            symbols["asian"].extend(data.get(f"{quality}_asia_1h", []))
            symbols["emerging"].extend(data.get(f"{quality}_emerging_1h", []))

        # Deduplicate
        for k in symbols:
            symbols[k] = list(set(symbols[k]))

        log.info(
            f"Loaded validated symbols: {sum(len(v) for v in symbols.values())} total"
        )
        for k, v in symbols.items():
            if v:
                log.info(f"  {k}: {len(v)} symbols")

    except Exception as e:
        log.warning(f"Could not load validated_watchlist.json: {e}")
        # Fallback to minimal symbols for testing
        symbols["crypto"] = ["BTC-USD", "ETH-USD", "SOL-USD"]
        symbols["us_stocks"] = ["NVDA", "AMD", "TSLA"]

    return symbols


_VALIDATED = _load_validated_symbols()
CRYPTO_SYMBOLS = _VALIDATED["crypto"]
US_STOCK_SYMBOLS = _VALIDATED["us_stocks"]
EURO_SYMBOLS = _VALIDATED["european"]
ASIAN_SYMBOLS = _VALIDATED["asian"]
EMERGING_SYMBOLS = _VALIDATED["emerging"]
LEVERAGED_SYMBOLS = ["SOXL", "SOXS", "LABU", "LABD", "TZA"]

ALL_SYMBOLS = (
    CRYPTO_SYMBOLS
    + US_STOCK_SYMBOLS
    + EURO_SYMBOLS
    + ASIAN_SYMBOLS
    + EMERGING_SYMBOLS
    + LEVERAGED_SYMBOLS
)


# ============================================================================
# PORTFOLIO CLASS (simplified for backtest)
# ============================================================================
@dataclass
class BacktestPortfolio:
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
        unrealized = sum(p.get_pnl(p.current_price) for p in self.positions.values())
        return self.cash + unrealized

    def get_drawdown(self) -> float:
        equity = self.get_equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        if self.peak_equity > 0:
            return ((self.peak_equity - equity) / self.peak_equity) * 100
        return 0.0

    def count_by_type(self, config: TradingConfig) -> dict[str, int]:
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
# DATA FETCHING
# ============================================================================
def fetch_data(
    symbol: str, period: str = "2y", interval: str = "1d"
) -> pd.DataFrame | None:
    """Fetch historical data using yfinance."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval)
        if df is None or len(df) < 50:
            return None
        df = df.reset_index()
        df.columns = [c.lower() for c in df.columns]
        return df
    except Exception as e:
        log.debug(f"Error fetching {symbol}: {e}")
        return None


def fetch_vix_data(period: str = "2y") -> pd.DataFrame | None:
    """Fetch VIX historical data for regime detection."""
    try:
        ticker = yf.Ticker("^VIX")
        df = ticker.history(period=period, interval="1d")
        if df is None or len(df) < 50:
            log.warning("Could not fetch VIX data for regime detection")
            return None
        df = df.reset_index()
        df.columns = [c.lower() for c in df.columns]
        log.info(f"Fetched VIX data: {len(df)} bars for regime detection")
        return df
    except Exception as e:
        log.warning(f"Error fetching VIX: {e}")
        return None


def calculate_regime_series(vix_df: pd.DataFrame, config: TradingConfig) -> pd.Series:
    """Calculate market regime for each date based on VIX thresholds.

    Returns a Series with index=date, value='BULL'/'BEAR'/'NEUTRAL'
    VIX thresholds (standard values):
      - VIX < 15 (complacent): BULL
      - VIX > 25 (elevated): BEAR
      - VIX > 35 (panic): EXTREME_BEAR (no entries)
      - Otherwise: NEUTRAL
    """
    if vix_df is None or vix_df.empty:
        return pd.Series(dtype=str)

    # Standard VIX thresholds
    VIX_COMPLACENT = 15.0
    VIX_ELEVATED = 25.0
    VIX_PANIC = 35.0

    # P2-9 FIX: Vectorized regime classification (replaces slow .apply())
    vix_close = vix_df["close"]
    conditions = [
        vix_close >= VIX_PANIC,  # Highest priority
        vix_close >= VIX_ELEVATED,
        vix_close <= VIX_COMPLACENT,
    ]
    choices = ["EXTREME_BEAR", "BEAR", "BULL"]
    regime_series = pd.Series(
        np.select(conditions, choices, default="NEUTRAL"),
        index=vix_df.index,
    )
    dates = pd.to_datetime(vix_df["date"])
    # Convert to tz-naive if tz-aware
    if dates.dt.tz is not None:
        dates = dates.dt.tz_convert(None)
    regime_series.index = dates.dt.normalize()

    return regime_series


def fetch_all_data(symbols: list[str], period: str = "2y") -> dict[str, pd.DataFrame]:
    """Fetch data for all symbols in parallel."""
    data = {}

    def fetch_one(sym):
        interval = "4h" if is_crypto(sym) else "1d"
        df = fetch_data(sym, period=period, interval=interval)
        return sym, df

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(fetch_one, s): s for s in symbols}
        for future in as_completed(futures):
            sym, df = future.result()
            if df is not None and len(df) >= 50:
                data[sym] = df
                log.debug(f"Fetched {sym}: {len(df)} bars")

    return data


# ============================================================================
# BACKTEST ENGINE (using src/core/)
# ============================================================================
class V4ParityBacktest:
    """Backtest engine using src/core/ modules (same as v4 production)."""

    def __init__(self, config: TradingConfig, use_gpu: bool = False):
        self.config = config
        self.use_gpu = use_gpu and GPU_AVAILABLE
        self.scorer = UnifiedSignalScorer()
        self.commission_schedule = CommissionSchedule.from_production()

        # Portfolios (same as v4)
        self.portfolios = {
            "conservative": BacktestPortfolio("conservative", config.initial_capital),
            "hybrid": BacktestPortfolio("hybrid", config.initial_capital),
            "smart": BacktestPortfolio("smart", config.initial_capital),
            "carver": BacktestPortfolio("carver", config.initial_capital),
        }

        # Regime detection (fetch VIX for realistic filtering)
        self.vix_df = fetch_vix_data(period="2y")
        self.regime_series = calculate_regime_series(self.vix_df, config)
        log.info(
            f"Regime detection initialized with {len(self.regime_series)} days of VIX data"
        )

        # Data storage for correlation calculation
        self.data: dict[str, pd.DataFrame] = {}

        # Correlation thresholds (from config)
        self.corr_threshold_stock = 0.70
        self.corr_threshold_crypto = 0.90
        self.corr_lookback = 20  # Days for correlation calculation

    def get_regime_for_date(self, date: datetime) -> str:
        """Get market regime for a specific date."""
        if self.regime_series is None or self.regime_series.empty:
            return "NEUTRAL"  # Fallback if no VIX data

        # Normalize date to midnight, tz-naive for comparison
        date_key = pd.Timestamp(date)
        if date_key.tz is not None:
            date_key = date_key.tz_convert(None)
        date_key = date_key.normalize()

        # Try exact match first
        if date_key in self.regime_series.index:
            return self.regime_series[date_key]

        # Find closest prior date (for weekends/holidays)
        prior_dates = self.regime_series.index[self.regime_series.index <= date_key]
        if len(prior_dates) > 0:
            return self.regime_series[prior_dates[-1]]

        return "NEUTRAL"

    def check_correlation(
        self, symbol: str, portfolio: "BacktestPortfolio", bar_date: datetime
    ) -> tuple[bool, str]:
        """Check if symbol is too correlated with existing positions.

        Uses the same date slicing logic as the main backtest loop.

        Returns:
            (can_enter, reason): True if correlation OK, False if blocked
        """
        if not portfolio.positions:
            return True, "No existing positions"

        if not self.data:
            return True, "No data stored"

        # Get threshold based on asset type
        new_is_crypto = is_crypto(symbol)
        threshold = (
            self.corr_threshold_crypto if new_is_crypto else self.corr_threshold_stock
        )

        # Get returns for new symbol up to bar_date
        if symbol not in self.data:
            return True, "No data for symbol"

        df_new = self.data[symbol]
        returns_new = self._get_returns_up_to_date(df_new, bar_date, self.corr_lookback)
        if returns_new is None or len(returns_new) < 10:
            return True, "Insufficient data for new symbol"

        # Check correlation with each existing position
        for existing_symbol in portfolio.positions:
            if existing_symbol not in self.data:
                continue

            df_exist = self.data[existing_symbol]
            returns_exist = self._get_returns_up_to_date(
                df_exist, bar_date, self.corr_lookback
            )
            if returns_exist is None or len(returns_exist) < 10:
                continue

            # Align returns by index position (last N bars)
            min_len = min(len(returns_new), len(returns_exist))
            if min_len < 10:
                continue

            r1 = returns_new.iloc[-min_len:].values
            r2 = returns_exist.iloc[-min_len:].values

            # Calculate correlation
            if len(r1) != len(r2) or len(r1) < 10:
                continue

            corr = np.corrcoef(r1, r2)[0, 1]
            if not np.isnan(corr) and abs(corr) > threshold:
                return (
                    False,
                    f"CORRELATION_BLOCK ({symbol}/{existing_symbol}={corr:.2f}>{threshold})",
                )

        return True, "Correlation OK"

    def _get_returns_up_to_date(
        self, df: pd.DataFrame, bar_date: datetime, lookback: int
    ) -> pd.Series | None:
        """Get returns for a symbol up to bar_date, using same logic as main loop."""
        try:
            # Handle 'date' column vs DatetimeIndex (same as main loop)
            if "date" in df.columns:
                df_dates = pd.to_datetime(df["date"])
                if hasattr(df_dates, "dt") and df_dates.dt.tz is not None:
                    df_dates = df_dates.dt.tz_convert(None)
            else:
                df_dates = pd.to_datetime(df.index)
                if hasattr(df_dates, "tz") and df_dates.tz is not None:
                    df_dates = df_dates.tz_convert(None)

            # Normalize bar_date
            bar_date_normalized = pd.Timestamp(bar_date)
            if bar_date_normalized.tz is not None:
                bar_date_normalized = bar_date_normalized.tz_convert(None)

            # Slice data up to bar_date
            mask = df_dates <= bar_date_normalized
            df_slice = df[mask].tail(lookback + 5)  # Extra buffer for pct_change

            if len(df_slice) < lookback:
                return None

            # Calculate returns
            returns = df_slice["close"].pct_change().dropna()
            return returns.tail(lookback)

        except Exception:
            return None

    def calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate ATR."""
        if len(df) < period + 1:
            return 0.0
        high = df["high"].values
        low = df["low"].values
        close = df["close"].values
        atr_values = calculate_atr_indicator(high, low, close, period=period)
        return (
            float(atr_values[-1])
            if len(atr_values) > 0 and not np.isnan(atr_values[-1])
            else 0.0
        )

    def generate_signal(
        self, symbol: str, df: pd.DataFrame, bar_idx: int
    ) -> dict | None:
        """Generate signal for a specific bar."""
        if bar_idx < 50:
            return None

        # Get data up to current bar (no lookahead)
        df_slice = df.iloc[: bar_idx + 1].copy()

        # Score signal using UnifiedSignalScorer
        trading_signal = self.scorer.generate_signal(df_slice, symbol)
        if not trading_signal or trading_signal.score == 0:
            return None

        # Add ATR and price
        atr = self.calculate_atr(df_slice)
        if atr <= 0:
            return None

        price = float(df_slice["close"].iloc[-1])

        # Convert TradingSignal to dict for compatibility
        direction = "long" if "LONG" in trading_signal.direction else "short"
        (
            self.config.exit.atr_trail_crypto
            if is_crypto(symbol)
            else self.config.exit.atr_trail_stock
        )

        if direction == "long":
            stop_loss = price - (atr * 2.0)
            target = price + (atr * 3.0)
        else:
            stop_loss = price + (atr * 2.0)
            target = price - (atr * 3.0)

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
            "_df": df_slice,
        }

        # Calculate efficiency ratio
        if len(df_slice) >= 10:
            price_change = abs(df_slice["close"].iloc[-1] - df_slice["close"].iloc[-10])
            total_movement = df_slice["close"].diff().abs().iloc[-10:].sum()
            signal["efficiency_ratio"] = (
                price_change / total_movement if total_movement > 0 else 0
            )
        else:
            signal["efficiency_ratio"] = 0.15

        return signal

    def can_enter(
        self,
        portfolio_name: str,
        signal: dict,
        portfolio: BacktestPortfolio,
        bar_date: datetime = None,
    ) -> tuple[bool, str]:
        """Check entry using src/core/ entry filters with REAL regime detection."""
        snapshot = portfolio.to_snapshot(self.config)
        sector_counts = {SECTOR_MAP.get(s, "other"): 1 for s in portfolio.positions}
        lev_count = sum(
            1
            for s in portfolio.positions
            if is_leveraged_etf(s, self.config.leveraged_etfs)
        )

        # Get REAL regime from VIX data (not hardcoded!)
        current_regime = self.get_regime_for_date(bar_date) if bar_date else "NEUTRAL"

        # Block entries during extreme bear (VIX > panic threshold)
        if current_regime == "EXTREME_BEAR":
            return False, f"REGIME_BLOCK (VIX panic, regime={current_regime})"

        # Calendar filter: stocks only on weekdays, crypto 24/7
        symbol = signal.get("symbol", "")
        if bar_date and not is_crypto(symbol):
            weekday = bar_date.weekday()  # 0=Monday, 6=Sunday
            if weekday >= 5:  # Saturday or Sunday
                return False, f"CALENDAR_BLOCK (weekend, day={weekday})"

        # Correlation filter: block if too correlated with existing positions
        if bar_date:
            corr_ok, corr_reason = self.check_correlation(symbol, portfolio, bar_date)
            if not corr_ok:
                return False, corr_reason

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
        else:
            return False, "Unknown portfolio"

        return decision.can_enter, decision.reason

    def enter_position(
        self, portfolio: BacktestPortfolio, signal: dict, bar_time: datetime
    ) -> Position | None:
        """Enter a position using src/core/ sizing and commission."""
        symbol = signal["symbol"]
        price = signal["entry_price"]
        atr = signal.get("atr", 0)
        direction = signal.get("direction", "long")

        # Calculate position size (using core)
        equity = portfolio.get_equity()
        base_shares = calculate_standard_size(
            equity, price, self.config.positions.max_position_pct
        )

        # Apply SMART sizing if applicable
        if portfolio.name == "smart" and self.config.smart.dynamic_sizing_enabled:
            base_shares = calculate_smart_size(
                base_shares, signal.get("score", 0), self.config
            )
        elif portfolio.name == "carver":
            pnl_list = [t.pnl for t in portfolio.trades[-50:]]
            base_shares = calculate_carver_size(
                equity,
                price,
                atr,
                pnl_list,
                self.config,
                transition_multiplier=1.0,
            )

        shares = max(1, int(base_shares)) if not is_crypto(symbol) else base_shares
        if shares <= 0:
            return None

        # Calculate commission (using core)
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
            signal_quality=signal.get("quality", ""),
            signal_score=signal.get("score", 0),
        )

        # Update portfolio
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
        """Update position using src/core/ evaluate_exit."""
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
        if portfolio.name in ["smart", "hybrid"] and not position.partial_exit_done:
            partial_decision = check_smart_partial_exit(position, price, self.config)
            if partial_decision.should_exit and partial_decision.is_partial:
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

        # Create partial trade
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

        # Update position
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
        # Store data reference for correlation calculation
        self.data = data

        # Get common date range (normalize to tz-naive)
        all_dates = set()
        for df in data.values():
            dates = pd.to_datetime(df["date"] if "date" in df.columns else df.index)
            # Convert to tz-naive if tz-aware
            for d in dates:
                if hasattr(d, "tz") and d.tz is not None:
                    # Use replace(tzinfo=None) for tz-aware timestamps
                    all_dates.add(d.replace(tzinfo=None))
                else:
                    all_dates.add(d)
        dates_sorted = sorted(all_dates)

        log.info(f"Backtesting {len(data)} symbols over {len(dates_sorted)} bars")

        # Progress tracking
        total_bars = len(dates_sorted)
        progress_interval = max(1, total_bars // 20)

        for i, bar_date in enumerate(dates_sorted):
            if i > 0 and i % progress_interval == 0:
                pct = (i / total_bars) * 100
                log.info(f"Progress: {pct:.0f}% ({i}/{total_bars} bars)")

            bar_time = bar_date if isinstance(bar_date, datetime) else datetime.now()

            # Process each symbol
            for symbol, df in data.items():
                date_col = "date" if "date" in df.columns else df.index.name
                if date_col == "date":
                    df_dates = pd.to_datetime(df["date"])
                    # Normalize to tz-naive (Series uses .dt accessor)
                    if hasattr(df_dates, "dt") and df_dates.dt.tz is not None:
                        df_dates = df_dates.dt.tz_convert(None)
                else:
                    df_dates = pd.to_datetime(df.index)
                    # Normalize to tz-naive (DatetimeIndex uses .tz directly)
                    if df_dates.tz is not None:
                        df_dates = df_dates.tz_convert(None)
                mask = df_dates <= bar_date

                df_slice = df[mask]
                if len(df_slice) < 50:
                    continue

                bar_idx = len(df_slice) - 1
                price = float(df_slice["close"].iloc[-1])

                # Update existing positions
                for _pname, portfolio in self.portfolios.items():
                    exit_reason = self.update_position(
                        portfolio, symbol, price, bar_time
                    )
                    if exit_reason:
                        self.exit_position(
                            portfolio, symbol, exit_reason, price, bar_time
                        )

                # Generate signal
                signal = self.generate_signal(symbol, df, bar_idx)
                if not signal:
                    continue

                # Try to enter each portfolio
                for pname, portfolio in self.portfolios.items():
                    if symbol in portfolio.positions:
                        continue
                    can, reason = self.can_enter(
                        pname, signal, portfolio, bar_date=bar_time
                    )
                    if can:
                        self.enter_position(portfolio, signal, bar_time)

        # Generate results
        results = {}
        for pname, portfolio in self.portfolios.items():
            equity = portfolio.get_equity()
            total_pnl = equity - portfolio.initial_capital
            trades = portfolio.trades
            wins = [t for t in trades if t.pnl > 0]
            losses = [t for t in trades if t.pnl <= 0]

            results[pname] = {
                "equity": equity,
                "total_pnl": total_pnl,
                "pnl_pct": (total_pnl / portfolio.initial_capital) * 100,
                "total_trades": len(trades),
                "wins": len(wins),
                "losses": len(losses),
                "win_rate": len(wins) / len(trades) * 100 if trades else 0,
                "avg_win": np.mean([t.pnl for t in wins]) if wins else 0,
                "avg_loss": np.mean([t.pnl for t in losses]) if losses else 0,
                "max_drawdown": portfolio.get_drawdown(),
                "commissions": portfolio.total_commissions,
                "sharpe": self._calculate_sharpe(trades),
            }

        return results

    def _calculate_sharpe(
        self, trades: list[Trade], risk_free_rate: float = 0.05
    ) -> float:
        """Calculate Sharpe ratio from trades."""
        if len(trades) < 10:
            return 0.0
        pnl_list = [t.pnl_pct for t in trades]
        mean_ret = np.mean(pnl_list)
        std_ret = np.std(pnl_list)
        if std_ret == 0:
            return 0.0
        # Annualize (assume 252 trading days)
        annual_ret = mean_ret * 252
        annual_std = std_ret * np.sqrt(252)
        return (annual_ret - risk_free_rate * 100) / annual_std


# ============================================================================
# MAIN
# ============================================================================
def main():
    parser = argparse.ArgumentParser(description="V4 Parity Backtest")
    parser.add_argument("--months", type=int, default=6, help="Months of history")
    parser.add_argument("--workers", type=int, default=8, help="Parallel workers")
    parser.add_argument("--gpu", action="store_true", help="Enable GPU acceleration")
    args = parser.parse_args()

    period = f"{args.months}mo" if args.months <= 24 else "2y"

    log.info("=" * 60)
    log.info("V4 PARITY BACKTEST")
    log.info("=" * 60)
    log.info(f"Period: {args.months} months")
    log.info(f"Workers: {args.workers}")
    log.info(f"GPU: {'Yes' if args.gpu and GPU_AVAILABLE else 'No'}")
    log.info("=" * 60)

    # Load config
    config = TradingConfig.from_config_yaml()
    log.info(f"Config loaded: {config.positions.max_total} max positions")

    # Fetch data
    log.info("Fetching historical data...")
    data = fetch_all_data(ALL_SYMBOLS, period=period)
    log.info(f"Fetched {len(data)} symbols")

    if not data:
        log.error("No data fetched!")
        return

    # Run backtest
    log.info("Running backtest with src/core/ modules...")
    start_time = time.time()

    backtest = V4ParityBacktest(config, use_gpu=args.gpu)
    results = backtest.run(data)

    elapsed = time.time() - start_time
    log.info(f"Backtest completed in {elapsed:.1f}s")

    # Print results
    print("\n" + "=" * 70)
    print("  V4 PARITY BACKTEST RESULTS")
    print("=" * 70)

    for pname, res in results.items():
        print(f"\n  [{pname.upper()}]")
        print(f"    Equity:     ${res['equity']:,.2f} ({res['pnl_pct']:+.1f}%)")
        print(
            f"    Trades:     {res['total_trades']} (W: {res['wins']}, L: {res['losses']})"
        )
        print(f"    Win Rate:   {res['win_rate']:.1f}%")
        print(f"    Avg Win:    ${res['avg_win']:.2f}")
        print(f"    Avg Loss:   ${res['avg_loss']:.2f}")
        print(f"    Max DD:     {res['max_drawdown']:.1f}%")
        print(f"    Sharpe:     {res['sharpe']:.2f}")
        print(f"    Fees:       ${res['commissions']:.2f}")

    print("\n" + "=" * 70)

    # Save results
    output_file = ROOT / "data" / "v4_parity_backtest_results.json"
    with open(output_file, "w") as f:
        json.dump(results, f, indent=2, default=str)
    log.info(f"Results saved to {output_file}")


if __name__ == "__main__":
    main()
