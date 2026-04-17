#!/usr/bin/env python3
"""
Market Regime Detector v2.0
===========================
Determines the current market regime (BULL/BEAR/SIDEWAYS) and volatility regime.
This is the #1 filter - we only trade when conditions are favorable.

Key principle: 50% of success is knowing when NOT to trade.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any, cast

import numpy as np
import pandas as pd

from src.config import get_config
from src.paper_trading.constants import (
    get_vix_elevated_position_mult as _get_vix_elevated_mult,
)
from src.utils.timeout import run_with_timeout

logger = logging.getLogger(__name__)

# Load config values
_cfg = get_config()
_regime_cfg = _cfg._raw.get("regime", {})
_vix_cfg = _cfg._raw.get("vix_thresholds", {})

# Regime detection settings from config.yaml
GLOBAL_CACHE_MINUTES = _regime_cfg.get("global_cache_minutes", 5)
SPY_DATA_DAYS = _regime_cfg.get("spy_data_days", 250)
VIX_FETCH_PERIOD = _regime_cfg.get("vix_fetch_period", "5d")
BTC_VOLATILITY_PERIOD = _regime_cfg.get("btc_volatility_period", "30d")
DEFAULT_VIX_LEVEL = _regime_cfg.get("default_vix_level", 20.0)
DEFAULT_BTC_VOLATILITY = _regime_cfg.get("default_btc_volatility", 3.0)
BREADTH_BULL_THRESHOLD = _regime_cfg.get("breadth_bull_threshold", 60)
BREADTH_BEAR_THRESHOLD = _regime_cfg.get("breadth_bear_threshold", 40)
MIN_BTC_DATA_ROWS = _regime_cfg.get("min_btc_data_rows", 100)
MIN_STOCK_DATA_ROWS = _regime_cfg.get("min_stock_data_rows", 200)

# BTC volatility thresholds from config.yaml
BTC_VOL_EXTREME = _regime_cfg.get("btc_volatility_extreme", 6)
BTC_VOL_HIGH = _regime_cfg.get("btc_volatility_high", 4)
BTC_VOL_NORMAL = _regime_cfg.get("btc_volatility_normal", 2)

# VIX thresholds from config.yaml
VIX_LOW = _vix_cfg.get("low", 15)
VIX_MODERATE = _vix_cfg.get("moderate", 20)
VIX_ELEVATED = _vix_cfg.get("elevated", 25)
VIX_HIGH = _vix_cfg.get("high", 30)

# Major US stocks used for market breadth calculation (% above 50-day SMA).
# Covers Tech, Financials, Healthcare, Energy, Consumer, Industrials.
_BREADTH_SYMBOLS: list[str] = [
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "NVDA",
    "META",  # Tech
    "TSLA",  # Consumer Disc
    "JPM",
    "BAC",
    "WFC",
    "GS",  # Financials
    "JNJ",
    "PFE",
    "UNH",
    "MRK",  # Healthcare
    "XOM",
    "CVX",
    "COP",  # Energy
    "HD",
    "WMT",
    "COST",  # Consumer
    "CAT",
    "DE",
    "BA",  # Industrials
]


class TrendRegime(Enum):
    BULL = "BULL"
    BEAR = "BEAR"
    SIDEWAYS = "SIDEWAYS"


class VolatilityRegime(Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    EXTREME = "EXTREME"


@dataclass
class MarketRegimeState:
    """Complete market regime state"""

    trend_regime: TrendRegime
    volatility_regime: VolatilityRegime
    spy_above_sma200: bool
    spy_above_sma50: bool
    sma50_above_sma200: bool
    breadth_pct: float
    vix_level: float
    btc_volatility_pct: float
    should_trade: bool
    allowed_directions: list[str]
    position_size_multiplier: float
    reason: str
    timestamp: datetime


class MarketRegimeDetector:
    """
    Detects market regime using SPY/VIX for stocks, BTC volatility for crypto.

    BULL: SPY > SMA200, SMA50 > SMA200, breadth > 60% → Only LONGs
    BEAR: SPY < SMA200, SMA50 < SMA200, breadth < 40% → Only SHORTs
    SIDEWAYS: Everything else → Selective trades

    VIX > 30 → NO TRADING
    VIX 20-30 → Reduce size 50%
    """

    def __init__(self) -> None:
        self.cache: dict[str, Any] = {}
        self.cache_duration = timedelta(minutes=GLOBAL_CACHE_MINUTES)

    def _get_spy_data(self, days: int | None = None) -> pd.DataFrame | None:
        """Fetch SPY data for regime analysis."""
        if days is None:
            days = SPY_DATA_DAYS
        try:
            import yfinance as yf

            period = f"{days}d"
            df = run_with_timeout(
                lambda: yf.Ticker("SPY").history(period=period),
                timeout=30.0,
                label="SPY history",
            )
            if df is None or df.empty:
                return None
            df.columns = df.columns.str.lower()
            return df
        except Exception as e:
            logger.error(f"Error fetching SPY data: {e}")
            return None

    def _get_vix_level(self) -> float:
        """Get current VIX level."""
        try:
            import yfinance as yf

            data = run_with_timeout(
                lambda: yf.Ticker("^VIX").history(period=VIX_FETCH_PERIOD),
                timeout=30.0,
                label="VIX history",
            )
            if data is not None and not data.empty and len(data) >= 1:
                last_close = data["Close"].iloc[-1]
                # F007: NaN VIX would poison downstream comparisons
                # (`vix >= VIX_HIGH` returns False for NaN under IEEE 754),
                # silently bypassing EXTREME regime AND the VIX halt circuit
                # breaker. Fall back to DEFAULT_VIX_LEVEL on NaN.
                if pd.isna(last_close):
                    return float(DEFAULT_VIX_LEVEL)
                return float(last_close)
            return float(DEFAULT_VIX_LEVEL)
        except Exception as e:
            logger.error(f"Error fetching VIX: {e}")
            return float(DEFAULT_VIX_LEVEL)

    def _get_btc_volatility(self) -> float:
        """Get BTC volatility as percentage (ATR/Price * 100)."""
        try:
            import yfinance as yf

            df = run_with_timeout(
                lambda: yf.Ticker("BTC-USD").history(period=BTC_VOLATILITY_PERIOD),
                timeout=30.0,
                label="BTC-USD history",
            )
            # Need at least 15 rows for rolling(14) to produce a valid last value
            if df is None or df.empty or len(df) < 15:
                return float(DEFAULT_BTC_VOLATILITY)

            df.columns = df.columns.str.lower()
            high_low = df["high"] - df["low"]
            high_close = np.abs(df["high"] - df["close"].shift())
            low_close = np.abs(df["low"] - df["close"].shift())
            tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
            atr_series = tr.rolling(14).mean()

            # Safe access: check that we have valid data at the end
            if len(atr_series) < 1 or pd.isna(atr_series.iloc[-1]):  # pyright: ignore[reportAttributeAccessIssue]
                return float(DEFAULT_BTC_VOLATILITY)

            atr = atr_series.iloc[-1]  # pyright: ignore[reportAttributeAccessIssue]
            close_price = df["close"].iloc[-1]

            if pd.isna(close_price) or abs(close_price) < 1e-9:
                return float(DEFAULT_BTC_VOLATILITY)

            return float((atr / close_price) * 100)
        except Exception as e:
            logger.error(f"Error calculating BTC volatility: {e}")
            return float(DEFAULT_BTC_VOLATILITY)

    def _calculate_market_breadth(self) -> float:
        """Calculate % of major stocks above their 50-day SMA."""
        try:
            import yfinance as yf

            symbols = _BREADTH_SYMBOLS

            # PERF FIX: Batch download all symbols at once instead of sequential calls
            # This reduces ~24 API calls to 1 batch call (~10x faster)
            try:
                data = run_with_timeout(
                    lambda: yf.download(symbols, period="60d", progress=False, group_by="ticker"),
                    timeout=45.0,
                    label="breadth batch download",
                )
                if data is None:
                    raise ValueError("yf.download returned None")
                above_sma50 = 0
                total = 0

                for symbol in symbols:
                    try:
                        # Access the symbol's Close prices from multi-index DataFrame
                        if symbol in data.columns.get_level_values(0):
                            close = data[symbol]["Close"].dropna()  # pyright: ignore[reportAttributeAccessIssue]
                            # Need at least 51 rows for rolling(50) to have valid last value
                            if len(close) >= 51:
                                sma50_series = close.rolling(50).mean()
                                sma50 = sma50_series.iloc[-1]  # pyright: ignore[reportAttributeAccessIssue]
                                # Check for valid SMA value
                                if not pd.isna(sma50) and close.iloc[-1] > sma50:
                                    above_sma50 += 1
                                total += 1
                    except Exception as e:
                        logger.debug(f"Breadth calc error for {symbol}: {e}")
                        continue

                return (above_sma50 / total) * 100 if total > 0 else 50.0
            except Exception as e:
                logger.warning(f"Batch download failed, falling back to sequential: {e}")
                # Fallback to sequential (slow but reliable).
                # F012: Cap total wall-clock time to avoid stalling the main
                # loop for up to ~12 min (24 symbols * 30s) when Yahoo is
                # rate-limited. Heartbeat writers will stale in the meantime
                # (bug #22 pattern).
                import time as _time_mod

                budget_seconds = 90.0
                above_sma50 = 0
                total = 0
                start = _time_mod.monotonic()
                for symbol in symbols:
                    if _time_mod.monotonic() - start > budget_seconds:
                        logger.warning(
                            "Breadth fallback budget (%.0fs) exhausted after %d/%d symbols",
                            budget_seconds,
                            total,
                            len(symbols),
                        )
                        break
                    try:
                        df = run_with_timeout(
                            lambda s=symbol: yf.Ticker(s).history(period="60d"),
                            timeout=30.0,
                            label=f"breadth {symbol}",
                        )
                        # Need at least 51 rows for rolling(50) to have valid last value
                        if df is not None and len(df) >= 51:
                            sma50_series = df["Close"].rolling(50).mean()
                            sma50 = sma50_series.iloc[-1]  # pyright: ignore[reportAttributeAccessIssue]
                            # Check for valid SMA value
                            if not pd.isna(sma50) and df["Close"].iloc[-1] > sma50:
                                above_sma50 += 1
                            total += 1
                    except Exception as e:
                        logger.debug(f"Breadth calc error for {symbol}: {e}")
                        continue
                return (above_sma50 / total) * 100 if total > 0 else 50.0
        except Exception as e:
            logger.error(f"Error calculating breadth: {e}")
            return 50.0

    def get_trend_regime(
        self, df: pd.DataFrame | None = None
    ) -> tuple[TrendRegime, dict[str, Any]]:
        """Determine trend regime from SPY data."""
        if df is None:
            df = self._get_spy_data()
        if df is None or len(df) < 200:
            return TrendRegime.SIDEWAYS, {"reason": "Insufficient data"}

        # F019: don't mutate the caller's DataFrame. Compute SMAs as local
        # series rather than assigning new columns on df. `cast(pd.Series, ...)`
        # narrows `.rolling(N).mean()` — whose return type the pandas stubs
        # declare as `Series | DataFrame | ndarray | Any` — to the concrete
        # Series pandas returns at runtime. Lets pyright track `.iloc[-1]`
        # without an ignore comment.
        close = df["close"]
        current_price = close.iloc[-1]
        sma50 = cast("pd.Series", close.rolling(50).mean()).iloc[-1]
        sma200 = cast("pd.Series", close.rolling(200).mean()).iloc[-1]

        # Guard against NaN values (insufficient data for rolling calculation)
        if pd.isna(sma50) or pd.isna(sma200):
            return TrendRegime.SIDEWAYS, {"reason": "SMAs not available (insufficient data)"}

        breadth = self._calculate_market_breadth()

        details = {
            "spy_price": round(current_price, 2),
            "sma50": round(sma50, 2),
            "sma200": round(sma200, 2),
            "spy_above_sma200": current_price > sma200,
            "spy_above_sma50": current_price > sma50,
            "sma50_above_sma200": sma50 > sma200,
            "breadth_pct": round(breadth, 1),
        }

        if current_price > sma200 and sma50 > sma200 and breadth > BREADTH_BULL_THRESHOLD:
            details["reason"] = "BULL: SPY > SMA200, golden cross, strong breadth"
            return TrendRegime.BULL, details
        if current_price < sma200 and sma50 < sma200 and breadth < BREADTH_BEAR_THRESHOLD:
            details["reason"] = "BEAR: SPY < SMA200, death cross, weak breadth"
            return TrendRegime.BEAR, details
        details["reason"] = "SIDEWAYS: Mixed signals"
        return TrendRegime.SIDEWAYS, details

    def get_volatility_regime(self) -> tuple[VolatilityRegime, dict[str, object]]:
        """Determine volatility regime from VIX."""
        vix = self._get_vix_level()
        btc_vol = self._get_btc_volatility()
        details: dict[str, object] = {
            "vix": round(vix, 2),
            "btc_volatility_pct": round(btc_vol, 2),
        }

        if vix > VIX_HIGH:
            details["reason"] = f"EXTREME volatility (VIX={vix:.1f}) - NO TRADING"
            return VolatilityRegime.EXTREME, details
        if vix > VIX_MODERATE:
            details["reason"] = f"HIGH volatility (VIX={vix:.1f}) - Reduce size 50%"
            return VolatilityRegime.HIGH, details
        if vix > VIX_LOW:
            details["reason"] = f"NORMAL volatility (VIX={vix:.1f})"
            return VolatilityRegime.NORMAL, details
        details["reason"] = f"LOW volatility (VIX={vix:.1f})"
        return VolatilityRegime.LOW, details

    def get_crypto_volatility_regime(
        self,
    ) -> tuple[VolatilityRegime, dict[str, object]]:
        """Determine volatility regime for crypto using BTC ATR%."""
        btc_vol = self._get_btc_volatility()
        details: dict[str, object] = {"btc_volatility_pct": round(btc_vol, 2)}

        if btc_vol > BTC_VOL_EXTREME:
            details["reason"] = f"EXTREME crypto volatility ({btc_vol:.1f}%)"
            return VolatilityRegime.EXTREME, details
        if btc_vol > BTC_VOL_HIGH:
            details["reason"] = f"HIGH crypto volatility ({btc_vol:.1f}%)"
            return VolatilityRegime.HIGH, details
        if btc_vol > BTC_VOL_NORMAL:
            details["reason"] = f"NORMAL crypto volatility ({btc_vol:.1f}%)"
            return VolatilityRegime.NORMAL, details
        details["reason"] = f"LOW crypto volatility ({btc_vol:.1f}%)"
        return VolatilityRegime.LOW, details

    def get_full_regime(self, asset_type: str = "stocks") -> MarketRegimeState:
        """Get complete market regime state."""
        cache_key = f"regime_{asset_type}"
        cached = self.cache.get(cache_key)
        if cached:
            cached_time, cached_state = cached
            if datetime.now(tz=UTC) - cached_time < self.cache_duration:
                return cached_state  # type: ignore[no-any-return]

        trend_regime, trend_details = self.get_trend_regime()
        if asset_type == "crypto":
            vol_regime, vol_details = self.get_crypto_volatility_regime()
        else:
            vol_regime, vol_details = self.get_volatility_regime()

        should_trade = True
        allowed_directions = []
        position_multiplier = 1.0
        reason_parts = []

        if vol_regime == VolatilityRegime.EXTREME:
            should_trade = False
            position_multiplier = 0.0
            reason_parts.append("EXTREME volatility - NO TRADING")
        elif vol_regime == VolatilityRegime.HIGH:
            vix_elev_mult = _get_vix_elevated_mult()
            position_multiplier = vix_elev_mult
            reason_parts.append(f"HIGH volatility - {int(vix_elev_mult * 100)}% size")

        if should_trade:
            if trend_regime == TrendRegime.BULL:
                allowed_directions = ["long"]
                reason_parts.append("BULL - only LONGs")
            elif trend_regime == TrendRegime.BEAR:
                allowed_directions = ["short"]
                reason_parts.append("BEAR - only SHORTs")
            else:
                allowed_directions = ["long", "short"]
                position_multiplier *= 0.7
                reason_parts.append("SIDEWAYS - reduced size")

        state = MarketRegimeState(
            trend_regime=trend_regime,
            volatility_regime=vol_regime,
            spy_above_sma200=trend_details.get("spy_above_sma200", False),
            spy_above_sma50=trend_details.get("spy_above_sma50", False),
            sma50_above_sma200=trend_details.get("sma50_above_sma200", False),
            breadth_pct=trend_details.get("breadth_pct", 50.0),
            vix_level=float(vol_details.get("vix", 20.0)),  # type: ignore[arg-type]
            btc_volatility_pct=float(vol_details.get("btc_volatility_pct", 3.0)),  # type: ignore[arg-type]
            should_trade=should_trade,
            allowed_directions=allowed_directions,
            position_size_multiplier=position_multiplier,
            reason=" | ".join(reason_parts) if reason_parts else "Normal",
            timestamp=datetime.now(tz=UTC),
        )
        self.cache[cache_key] = (datetime.now(tz=UTC), state)
        return state

    def should_trade_now(self, direction: str, asset_type: str = "stocks") -> tuple[bool, str]:
        """Check if we should take this trade."""
        state = self.get_full_regime(asset_type)
        if not state.should_trade:
            return False, state.reason
        if direction.lower() not in state.allowed_directions:
            return (
                False,
                f"'{direction}' not allowed in {state.trend_regime.value} market",
            )
        return True, f"OK - {state.trend_regime.value}, {state.volatility_regime.value}"

    def get_position_size_multiplier(self, asset_type: str = "stocks") -> float:
        """Get position size multiplier based on regime."""
        return self.get_full_regime(asset_type).position_size_multiplier


@dataclass
class CombinedRegimeState:
    """Combined global + sector regime state for a symbol."""

    symbol: str
    global_regime: TrendRegime
    sector_regime: TrendRegime
    sector_proxy: str
    can_long: bool
    can_short: bool
    size_multiplier: float
    reason: str


class SectorRegimeDetector:
    """
    Detects regime per sector using sector-specific proxy ETFs.

    Key insight: IONQ follows SOXX, not SPY. MSTR follows BTC, not SPY.
    Using SPY regime for all symbols causes incorrect entries when
    sector diverges from market.
    """

    def __init__(self) -> None:
        self.cache: dict[str, Any] = {}
        self.cache_duration = timedelta(minutes=10)
        self._global_detector: MarketRegimeDetector | None = None

    def _get_proxy_data(self, proxy: str, days: int = 250) -> pd.DataFrame | None:
        """Fetch data for a sector proxy."""
        try:
            import yfinance as yf

            period = f"{days}d"
            df = run_with_timeout(
                lambda: yf.Ticker(proxy).history(period=period),
                timeout=30.0,
                label=f"{proxy} history",
            )
            if df is None or df.empty:
                return None
            df.columns = df.columns.str.lower()
            return df
        except Exception as e:
            logger.error(f"Error fetching {proxy} data: {e}")
            return None

    def get_sector_regime(self, proxy: str) -> tuple[TrendRegime, dict[str, Any]]:
        """
        Calculate regime for a sector proxy.
        Uses same SMA logic as SPY but applied to the sector ETF.
        """
        # Check cache (use .get() to avoid race condition)
        cache_key = f"sector_{proxy}"
        cached = self.cache.get(cache_key)
        if cached:
            cached_time, cached_result = cached
            if datetime.now(tz=UTC) - cached_time < self.cache_duration:
                return cached_result  # type: ignore[no-any-return]

        df = self._get_proxy_data(proxy)

        # For crypto (BTC-USD), use shorter SMAs since crypto is faster
        if proxy == "BTC-USD":
            # Need at least 101 rows for rolling(100) to have valid last value
            if df is None or len(df) < 101:
                result = (TrendRegime.SIDEWAYS, {"reason": "Insufficient BTC data"})
                self.cache[cache_key] = (datetime.now(tz=UTC), result)
                return result

            # F019: compute as locals rather than mutating caller's df.
            # See get_trend_regime above for the cast() rationale.
            close = df["close"]
            current_price = close.iloc[-1]
            sma50 = cast("pd.Series", close.rolling(50).mean()).iloc[-1]
            sma100 = cast("pd.Series", close.rolling(100).mean()).iloc[-1]

            # Guard against NaN values
            if pd.isna(current_price) or pd.isna(sma50) or pd.isna(sma100):
                result = (
                    TrendRegime.SIDEWAYS,
                    {"reason": "BTC SMAs not available (NaN values)"},
                )
                self.cache[cache_key] = (datetime.now(tz=UTC), result)
                return result

            details = {
                "proxy": proxy,
                "price": round(current_price, 2),
                "sma50": round(sma50, 2),
                "sma100": round(sma100, 2),
            }

            if current_price > sma100 and sma50 > sma100:
                details["reason"] = f"{proxy} BULL: price > SMA100, SMA50 > SMA100"
                result = (TrendRegime.BULL, details)
            elif current_price < sma100 and sma50 < sma100:
                details["reason"] = f"{proxy} BEAR: price < SMA100, SMA50 < SMA100"
                result = (TrendRegime.BEAR, details)
            else:
                details["reason"] = f"{proxy} SIDEWAYS: mixed signals"
                result = (TrendRegime.SIDEWAYS, details)

        else:
            # Standard stocks/ETFs: use SMA50/SMA200
            # Need at least 201 rows for rolling(200) to have valid last value
            if df is None or len(df) < 201:
                result = (
                    TrendRegime.SIDEWAYS,
                    {"reason": f"Insufficient {proxy} data"},
                )
                self.cache[cache_key] = (datetime.now(tz=UTC), result)
                return result

            # F019: compute as locals rather than mutating caller's df.
            # See get_trend_regime above for the cast() rationale.
            close = df["close"]
            current_price = close.iloc[-1]
            sma50 = cast("pd.Series", close.rolling(50).mean()).iloc[-1]
            sma200 = cast("pd.Series", close.rolling(200).mean()).iloc[-1]

            # Guard against NaN values
            if pd.isna(current_price) or pd.isna(sma50) or pd.isna(sma200):
                result = (
                    TrendRegime.SIDEWAYS,
                    {"reason": f"{proxy} SMAs not available (NaN values)"},
                )
                self.cache[cache_key] = (datetime.now(tz=UTC), result)
                return result

            details = {
                "proxy": proxy,
                "price": round(current_price, 2),
                "sma50": round(sma50, 2),
                "sma200": round(sma200, 2),
            }

            if current_price > sma200 and sma50 > sma200:
                details["reason"] = f"{proxy} BULL: price > SMA200, golden cross"
                result = (TrendRegime.BULL, details)
            elif current_price < sma200 and sma50 < sma200:
                details["reason"] = f"{proxy} BEAR: price < SMA200, death cross"
                result = (TrendRegime.BEAR, details)
            else:
                details["reason"] = f"{proxy} SIDEWAYS: mixed signals"
                result = (TrendRegime.SIDEWAYS, details)

        self.cache[cache_key] = (datetime.now(tz=UTC), result)
        return result

    def get_combined_regime(self, symbol: str) -> CombinedRegimeState:
        """
        Get combined global + sector regime for a symbol.

        Regional Global Proxies:
        - US stocks: SPY (S&P 500)
        - EU stocks: ^STOXX50E (Euro Stoxx 50)
        - Asia stocks: ^N225 (Nikkei 225)
        - Crypto: BTC-USD

        Decision table (sector has VETO power):
        ┌────────┬────────┬──────────┬───────────┬────────────┐
        │ Global │ Sector │ Can LONG │ Can SHORT │ Size Mult  │
        ├────────┼────────┼──────────┼───────────┼────────────┤
        │ BULL   │ BULL   │ YES      │ NO        │ 100%       │
        │ BULL   │ BEAR   │ NO       │ NO        │ 0% (skip)  │
        │ BULL   │ SIDE   │ YES      │ NO        │ 50%        │
        │ BEAR   │ BEAR   │ NO       │ YES       │ 100%       │
        │ BEAR   │ BULL   │ YES      │ NO        │ 50%        │
        │ BEAR   │ SIDE   │ NO       │ YES       │ 50%        │
        │ SIDE   │ BULL   │ YES      │ NO        │ 70%        │
        │ SIDE   │ BEAR   │ NO       │ YES       │ 70%        │
        │ SIDE   │ SIDE   │ YES      │ YES       │ 50%        │
        └────────┴────────┴──────────┴───────────┴────────────┘
        """
        # Import here to avoid circular import: sector_mapping may import from this module
        from src.regime.sector_mapping import (
            get_global_proxy_for_region,
            get_region,
            get_sector_proxy,
        )

        # Determine region and get appropriate global proxy
        region = get_region(symbol)
        global_proxy = get_global_proxy_for_region(region)

        # For crypto: use BTC as both global and sector
        if region == "CRYPTO":
            proxy = "BTC-USD"
            global_regime, _ = self.get_sector_regime("BTC-USD")
            sector_regime = global_regime  # Same as global for crypto
        else:
            # Use regional index as global (SPY for US, STOXX50E for EU, N225 for Asia)
            if global_proxy == "SPY":
                # For US, use MarketRegimeDetector which has extra breadth calculation
                # Cache the detector instance to avoid re-fetching SPY/VIX for each symbol
                if self._global_detector is None:
                    self._global_detector = MarketRegimeDetector()
                global_regime, _ = self._global_detector.get_trend_regime()
            else:
                # For EU/Asia, use sector regime detector with regional index
                global_regime, _ = self.get_sector_regime(global_proxy)
                logger.debug(f"  Region {region}: using {global_proxy} as global proxy")

            # Get sector-specific proxy
            proxy = get_sector_proxy(symbol)
            sector_regime, _ = self.get_sector_regime(proxy)

            logger.debug(
                f"[REGIME] {symbol}: region={region}, global={global_proxy}({global_regime.value}), sector={proxy}({sector_regime.value})"
            )

        # Decision logic
        g = global_regime
        s = sector_regime

        # Default: no trading
        can_long = False
        can_short = False
        size_mult = 0.0
        reason_parts = []

        # Apply decision table
        if g == TrendRegime.BULL and s == TrendRegime.BULL:
            can_long = True
            size_mult = 1.0
            reason_parts.append("BULL+BULL: full LONG")
        elif g == TrendRegime.BULL and s == TrendRegime.BEAR:
            size_mult = 0.0
            reason_parts.append("BULL+BEAR: SKIP (sector diverges)")
        elif g == TrendRegime.BULL and s == TrendRegime.SIDEWAYS:
            can_long = True
            size_mult = 0.5
            reason_parts.append("BULL+SIDE: LONG 50%")
        elif g == TrendRegime.BEAR and s == TrendRegime.BEAR:
            can_short = True
            size_mult = 1.0
            reason_parts.append("BEAR+BEAR: full SHORT")
        elif g == TrendRegime.BEAR and s == TrendRegime.BULL:
            can_long = True
            size_mult = 0.5
            reason_parts.append("BEAR+BULL: sector strength, LONG 50%")
        elif g == TrendRegime.BEAR and s == TrendRegime.SIDEWAYS:
            can_short = True
            size_mult = 0.5
            reason_parts.append("BEAR+SIDE: SHORT 50%")
        elif g == TrendRegime.SIDEWAYS and s == TrendRegime.BULL:
            can_long = True
            size_mult = 0.7
            reason_parts.append("SIDE+BULL: LONG 70%")
        elif g == TrendRegime.SIDEWAYS and s == TrendRegime.BEAR:
            can_short = True
            size_mult = 0.7
            reason_parts.append("SIDE+BEAR: SHORT 70%")
        elif g == TrendRegime.SIDEWAYS and s == TrendRegime.SIDEWAYS:
            can_long = True
            can_short = True
            size_mult = 0.5
            reason_parts.append("SIDE+SIDE: both directions 50%")

        reason = (
            f"[{region}] Global({global_proxy})={g.value}, Sector({proxy})={s.value} | "
            + ", ".join(reason_parts)
        )

        # Log decision outcome (especially important for veto/blocked cases)
        if abs(size_mult) < 1e-9:
            logger.debug(f"[REGIME VETO] {symbol}: {reason} -> BLOCKED")
        elif can_long or can_short:
            action = "LONG" if can_long else "SHORT"
            logger.debug(
                f"[REGIME OK] {symbol}: {reason} -> {action} allowed at {size_mult:.0%} size"
            )
        else:
            logger.debug(f"[REGIME UNKNOWN] {symbol}: {reason} -> No action allowed")

        return CombinedRegimeState(
            symbol=symbol,
            global_regime=global_regime,
            sector_regime=sector_regime,
            sector_proxy=proxy,
            can_long=can_long,
            can_short=can_short,
            size_multiplier=size_mult,
            reason=reason,
        )

    def should_trade_with_sector(self, symbol: str, direction: str) -> tuple[bool, float, str]:
        """
        Check if trade is allowed considering sector regime.

        Returns: (can_trade, size_multiplier, reason)
        """
        combined = self.get_combined_regime(symbol)

        if direction.lower() == "long" and not combined.can_long:
            return False, 0.0, f"LONG blocked: {combined.reason}"
        if direction.lower() == "short" and not combined.can_short:
            return False, 0.0, f"SHORT blocked: {combined.reason}"

        return True, combined.size_multiplier, combined.reason


def print_regime_status() -> None:
    """Print current market regime."""
    detector = MarketRegimeDetector()
    print("\n" + "=" * 60)
    print("MARKET REGIME STATUS")
    print("=" * 60)

    for asset_type in ["stocks", "crypto"]:
        state = detector.get_full_regime(asset_type)
        print(f"\n[{asset_type.upper()}]")
        print(f"  Trend:       {state.trend_regime.value}")
        print(f"  Volatility:  {state.volatility_regime.value}")
        print(f"  VIX:         {state.vix_level:.1f}")
        print(f"  BTC Vol:     {state.btc_volatility_pct:.2f}%")
        print(f"  Breadth:     {state.breadth_pct:.1f}%")
        print(f"  Trade:       {state.should_trade}")
        print(f"  Directions:  {state.allowed_directions}")
        print(f"  Size Mult:   {state.position_size_multiplier:.0%}")
        print(f"  Reason:      {state.reason}")
    print("=" * 60)


if __name__ == "__main__":
    print_regime_status()
