#!/usr/bin/env python3
"""
Market Regime Detector v2.0
===========================
Determines the current market regime (BULL/BEAR/SIDEWAYS) and volatility regime.
This is the #1 filter - we only trade when conditions are favorable.

Key principle: 50% of success is knowing when NOT to trade.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, Tuple, Optional, List
from dataclasses import dataclass
from enum import Enum
import logging

logger = logging.getLogger(__name__)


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
    allowed_directions: List[str]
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

    def __init__(self):
        self.cache = {}
        self.cache_duration = timedelta(minutes=5)

    def _get_spy_data(self, days: int = 250) -> Optional[pd.DataFrame]:
        """Fetch SPY data for regime analysis."""
        try:
            import yfinance as yf
            spy = yf.Ticker("SPY")
            df = spy.history(period=f"{days}d")
            if df.empty:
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
            vix = yf.Ticker("^VIX")
            data = vix.history(period="5d")
            if not data.empty:
                return data['Close'].iloc[-1]
            return 20.0
        except Exception as e:
            logger.error(f"Error fetching VIX: {e}")
            return 20.0

    def _get_btc_volatility(self) -> float:
        """Get BTC volatility as percentage (ATR/Price * 100)."""
        try:
            import yfinance as yf
            btc = yf.Ticker("BTC-USD")
            df = btc.history(period="30d")
            if df.empty or len(df) < 14:
                return 3.0

            df.columns = df.columns.str.lower()
            high_low = df['high'] - df['low']
            high_close = np.abs(df['high'] - df['close'].shift())
            low_close = np.abs(df['low'] - df['close'].shift())
            tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
            atr = tr.rolling(14).mean().iloc[-1]
            return (atr / df['close'].iloc[-1]) * 100
        except Exception as e:
            logger.error(f"Error calculating BTC volatility: {e}")
            return 3.0

    def _calculate_market_breadth(self) -> float:
        """Calculate % of major stocks above their 50-day SMA."""
        try:
            import yfinance as yf
            symbols = [
                'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'META', 'TSLA',
                'JPM', 'BAC', 'WFC', 'GS', 'JNJ', 'PFE', 'UNH', 'MRK',
                'XOM', 'CVX', 'COP', 'HD', 'WMT', 'COST', 'CAT', 'DE', 'BA',
            ]
            above_sma50 = 0
            total = 0
            for symbol in symbols:
                try:
                    ticker = yf.Ticker(symbol)
                    df = ticker.history(period="60d")
                    if len(df) >= 50:
                        sma50 = df['Close'].rolling(50).mean().iloc[-1]
                        if df['Close'].iloc[-1] > sma50:
                            above_sma50 += 1
                        total += 1
                except Exception:
                    continue
            return (above_sma50 / total) * 100 if total > 0 else 50.0
        except Exception as e:
            logger.error(f"Error calculating breadth: {e}")
            return 50.0

    def get_trend_regime(self, df: pd.DataFrame = None) -> Tuple[TrendRegime, Dict]:
        """Determine trend regime from SPY data."""
        if df is None:
            df = self._get_spy_data()
        if df is None or len(df) < 200:
            return TrendRegime.SIDEWAYS, {"reason": "Insufficient data"}

        df['sma50'] = df['close'].rolling(50).mean()
        df['sma200'] = df['close'].rolling(200).mean()
        current_price = df['close'].iloc[-1]
        sma50 = df['sma50'].iloc[-1]
        sma200 = df['sma200'].iloc[-1]
        breadth = self._calculate_market_breadth()

        details = {
            "spy_price": round(current_price, 2),
            "sma50": round(sma50, 2),
            "sma200": round(sma200, 2),
            "spy_above_sma200": current_price > sma200,
            "spy_above_sma50": current_price > sma50,
            "sma50_above_sma200": sma50 > sma200,
            "breadth_pct": round(breadth, 1)
        }

        if current_price > sma200 and sma50 > sma200 and breadth > 60:
            details["reason"] = "BULL: SPY > SMA200, golden cross, strong breadth"
            return TrendRegime.BULL, details
        if current_price < sma200 and sma50 < sma200 and breadth < 40:
            details["reason"] = "BEAR: SPY < SMA200, death cross, weak breadth"
            return TrendRegime.BEAR, details
        details["reason"] = "SIDEWAYS: Mixed signals"
        return TrendRegime.SIDEWAYS, details

    def get_volatility_regime(self) -> Tuple[VolatilityRegime, Dict]:
        """Determine volatility regime from VIX."""
        vix = self._get_vix_level()
        btc_vol = self._get_btc_volatility()
        details = {"vix": round(vix, 2), "btc_volatility_pct": round(btc_vol, 2)}

        if vix > 30:
            details["reason"] = f"EXTREME volatility (VIX={vix:.1f}) - NO TRADING"
            return VolatilityRegime.EXTREME, details
        elif vix > 20:
            details["reason"] = f"HIGH volatility (VIX={vix:.1f}) - Reduce size 50%"
            return VolatilityRegime.HIGH, details
        elif vix > 15:
            details["reason"] = f"NORMAL volatility (VIX={vix:.1f})"
            return VolatilityRegime.NORMAL, details
        else:
            details["reason"] = f"LOW volatility (VIX={vix:.1f})"
            return VolatilityRegime.LOW, details

    def get_crypto_volatility_regime(self) -> Tuple[VolatilityRegime, Dict]:
        """Determine volatility regime for crypto using BTC ATR%."""
        btc_vol = self._get_btc_volatility()
        details = {"btc_volatility_pct": round(btc_vol, 2)}

        if btc_vol > 6:
            details["reason"] = f"EXTREME crypto volatility ({btc_vol:.1f}%)"
            return VolatilityRegime.EXTREME, details
        elif btc_vol > 4:
            details["reason"] = f"HIGH crypto volatility ({btc_vol:.1f}%)"
            return VolatilityRegime.HIGH, details
        elif btc_vol > 2:
            details["reason"] = f"NORMAL crypto volatility ({btc_vol:.1f}%)"
            return VolatilityRegime.NORMAL, details
        else:
            details["reason"] = f"LOW crypto volatility ({btc_vol:.1f}%)"
            return VolatilityRegime.LOW, details

    def get_full_regime(self, asset_type: str = "stocks") -> MarketRegimeState:
        """Get complete market regime state."""
        cache_key = f"regime_{asset_type}"
        if cache_key in self.cache:
            cached_time, cached_state = self.cache[cache_key]
            if datetime.now() - cached_time < self.cache_duration:
                return cached_state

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
            position_multiplier = 0.5
            reason_parts.append("HIGH volatility - 50% size")

        if should_trade:
            if trend_regime == TrendRegime.BULL:
                allowed_directions = ['long']
                reason_parts.append("BULL - only LONGs")
            elif trend_regime == TrendRegime.BEAR:
                allowed_directions = ['short']
                reason_parts.append("BEAR - only SHORTs")
            else:
                allowed_directions = ['long', 'short']
                position_multiplier *= 0.7
                reason_parts.append("SIDEWAYS - reduced size")

        state = MarketRegimeState(
            trend_regime=trend_regime,
            volatility_regime=vol_regime,
            spy_above_sma200=trend_details.get("spy_above_sma200", False),
            spy_above_sma50=trend_details.get("spy_above_sma50", False),
            sma50_above_sma200=trend_details.get("sma50_above_sma200", False),
            breadth_pct=trend_details.get("breadth_pct", 50.0),
            vix_level=vol_details.get("vix", 20.0),
            btc_volatility_pct=vol_details.get("btc_volatility_pct", 3.0),
            should_trade=should_trade,
            allowed_directions=allowed_directions,
            position_size_multiplier=position_multiplier,
            reason=" | ".join(reason_parts) if reason_parts else "Normal",
            timestamp=datetime.now()
        )
        self.cache[cache_key] = (datetime.now(), state)
        return state

    def should_trade_now(self, direction: str, asset_type: str = "stocks") -> Tuple[bool, str]:
        """Check if we should take this trade."""
        state = self.get_full_regime(asset_type)
        if not state.should_trade:
            return False, state.reason
        if direction.lower() not in state.allowed_directions:
            return False, f"'{direction}' not allowed in {state.trend_regime.value} market"
        return True, f"OK - {state.trend_regime.value}, {state.volatility_regime.value}"

    def get_position_size_multiplier(self, asset_type: str = "stocks") -> float:
        """Get position size multiplier based on regime."""
        return self.get_full_regime(asset_type).position_size_multiplier


def print_regime_status():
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
