#!/usr/bin/env python3
"""
Live Market Data Fetcher
========================
Fetches real-time market data from Yahoo Finance for trading analysis.

Features:
- Intraday data (5m, 15m, 1h intervals)
- Daily historical data
- Multiple symbols batch fetching
- Caching to reduce API calls
- Data normalization for strategy compatibility
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import yfinance as yf

from src.utils.timeout import run_with_timeout

logger = logging.getLogger(__name__)


@dataclass
class MarketQuote:
    """Current market quote for a symbol"""

    symbol: str
    price: float
    change: float
    change_pct: float
    volume: int
    avg_volume: int
    high: float
    low: float
    open: float
    prev_close: float
    timestamp: datetime
    bid: float = 0.0
    ask: float = 0.0
    spread_pct: float = 0.0


class LiveMarketFetcher:
    """
    Fetches live market data from Yahoo Finance.

    Provides clean OHLCV data suitable for trading strategies.
    """

    # Intervals supported by yfinance
    VALID_INTERVALS: ClassVar[list[str]] = [
        "1m",
        "2m",
        "5m",
        "15m",
        "30m",
        "60m",
        "1h",
        "1d",
        "5d",
        "1wk",
        "1mo",
    ]

    # Cache size limits (prevents memory leaks)
    MAX_QUOTE_CACHE_SIZE = 500  # Max quote entries
    MAX_DATA_CACHE_SIZE = 200  # Max OHLCV data entries

    def __init__(self, cache_seconds: int = 60):
        """
        Initialize the fetcher.

        Args:
            cache_seconds: How long to cache quotes (default 60 seconds)
        """
        self.cache_seconds = cache_seconds
        self._quote_cache: dict[str, tuple[datetime, MarketQuote]] = {}
        self._data_cache: dict[str, tuple[datetime, pd.DataFrame]] = {}

    def _enforce_quote_cache_limit(self) -> None:
        """Remove oldest quote cache entries if exceeds limit."""
        if len(self._quote_cache) > self.MAX_QUOTE_CACHE_SIZE:
            sorted_items = sorted(
                self._quote_cache.items(),
                key=lambda x: x[1][0],  # Sort by timestamp
            )
            entries_to_remove = len(self._quote_cache) - self.MAX_QUOTE_CACHE_SIZE
            for symbol, _ in sorted_items[:entries_to_remove]:
                del self._quote_cache[symbol]

    def _enforce_data_cache_limit(self) -> None:
        """Remove oldest data cache entries if exceeds limit."""
        if len(self._data_cache) > self.MAX_DATA_CACHE_SIZE:
            sorted_items = sorted(
                self._data_cache.items(),
                key=lambda x: x[1][0],  # Sort by timestamp
            )
            entries_to_remove = len(self._data_cache) - self.MAX_DATA_CACHE_SIZE
            for cache_key, _ in sorted_items[:entries_to_remove]:
                del self._data_cache[cache_key]

    def get_intraday_data(self, symbol: str, interval: str = "5m", days: int = 5) -> pd.DataFrame:
        """
        Get intraday OHLCV data for a symbol.

        Args:
            symbol: Stock symbol (e.g., 'AAPL', 'SPY')
            interval: Bar interval ('1m', '5m', '15m', '30m', '1h')
            days: Number of days of data (max 60 for 1m, 730 for 5m+)

        Returns:
            DataFrame with columns: open, high, low, close, volume
        """
        cache_key = f"{symbol}_{interval}_{days}"

        # Check cache
        if cache_key in self._data_cache:
            cached_time, cached_data = self._data_cache[cache_key]
            if (datetime.now(tz=UTC) - cached_time).total_seconds() < self.cache_seconds:
                return cached_data.copy()

        try:
            ticker = yf.Ticker(symbol)

            # Determine period based on interval
            if interval in ["1m", "2m"]:
                period = f"{min(days, 7)}d"  # Max 7 days for 1m/2m
            elif interval in ["5m", "15m", "30m"]:
                period = f"{min(days, 60)}d"  # Max 60 days for 5m-30m
            else:
                period = f"{days}d"

            df = run_with_timeout(
                lambda: ticker.history(period=period, interval=interval),
                timeout=30.0,
                label=f"{symbol} intraday",
            )

            if df is None or df.empty:
                logger.warning(f"No data returned for {symbol}")
                return pd.DataFrame()

            # Normalize column names
            df = df.rename(
                columns={
                    "Open": "open",
                    "High": "high",
                    "Low": "low",
                    "Close": "close",
                    "Volume": "volume",
                }
            )

            # Keep only OHLCV columns
            df = df[["open", "high", "low", "close", "volume"]].copy()

            # M20 fix: Drop rows with NaN/zero/negative close prices
            df = df.dropna(subset=["close"])  # pyright: ignore[reportCallIssue]
            df = df[df["close"] > 0]

            # Reset index to integer for strategy compatibility
            df = df.reset_index(drop=True)

            # Cache the result
            self._data_cache[cache_key] = (datetime.now(tz=UTC), df.copy())  # pyright: ignore[reportArgumentType]
            self._enforce_data_cache_limit()

            logger.info(f"Fetched {len(df)} bars for {symbol} ({interval})")
            return df  # pyright: ignore[reportReturnType]

        except Exception as e:
            logger.error(f"Error fetching data for {symbol}: {e}")
            return pd.DataFrame()

    def get_daily_data(self, symbol: str, days: int = 252) -> pd.DataFrame:
        """
        Get daily OHLCV data for a symbol.

        Args:
            symbol: Stock symbol
            days: Number of trading days of history

        Returns:
            DataFrame with OHLCV data
        """
        return self.get_intraday_data(symbol, interval="1d", days=days)

    def get_quote(self, symbol: str) -> MarketQuote | None:
        """
        Get current market quote for a symbol.

        Args:
            symbol: Stock symbol

        Returns:
            MarketQuote with current price and stats
        """
        # Check cache
        if symbol in self._quote_cache:
            cached_time, cached_quote = self._quote_cache[symbol]
            if (datetime.now(tz=UTC) - cached_time).total_seconds() < self.cache_seconds:
                return cached_quote

        try:
            ticker = yf.Ticker(symbol)
            info = ticker.fast_info

            # Get intraday data for more details
            hist = run_with_timeout(
                lambda: ticker.history(period="2d", interval="1d"),
                timeout=30.0,
                label=f"{symbol} quote",
            )

            if hist is None or hist.empty:
                return None

            # F022: yfinance may return either PascalCase ("Close") or lowercase
            # ("close") columns depending on version / path. Normalize once.
            hist.columns = [str(c).lower() for c in hist.columns]

            current_price = (
                info.last_price if hasattr(info, "last_price") else hist["close"].iloc[-1]
            )
            prev_close = hist["close"].iloc[-2] if len(hist) > 1 else hist["close"].iloc[-1]

            # F023: `if prev_close` is a Python falsy trap — returns False for
            # both 0.0 and NaN. Guard explicitly so a NaN upstream value does
            # not produce `change=NaN` alongside `change_pct=0` (inconsistent
            # state downstream consumers would misinterpret).
            if prev_close is None or pd.isna(prev_close) or prev_close <= 0:
                return None

            quote = MarketQuote(
                symbol=symbol,
                price=float(current_price),  # pyright: ignore[reportArgumentType]
                change=float(current_price - prev_close),
                change_pct=float((current_price - prev_close) / prev_close * 100),
                volume=int(hist["volume"].iloc[-1]),
                avg_volume=int(info.average_volume)  # pyright: ignore[reportAttributeAccessIssue]
                if hasattr(info, "average_volume")
                else 0,
                high=float(hist["high"].iloc[-1]),
                low=float(hist["low"].iloc[-1]),
                open=float(hist["open"].iloc[-1]),
                prev_close=float(prev_close),
                timestamp=datetime.now(tz=UTC),
                bid=float(info.bid)  # pyright: ignore[reportAttributeAccessIssue, reportArgumentType]
                if hasattr(info, "bid") and info.bid  # pyright: ignore[reportAttributeAccessIssue]
                else current_price,
                ask=float(info.ask)  # pyright: ignore[reportAttributeAccessIssue, reportArgumentType]
                if hasattr(info, "ask") and info.ask  # pyright: ignore[reportAttributeAccessIssue]
                else current_price,
            )

            # Calculate spread (guard against zero price)
            if quote.bid > 0 and quote.ask > 0 and quote.price > 0:
                quote.spread_pct = (quote.ask - quote.bid) / quote.price * 100

            # Cache
            self._quote_cache[symbol] = (datetime.now(tz=UTC), quote)
            self._enforce_quote_cache_limit()

            return quote

        except Exception as e:
            logger.error(f"Error getting quote for {symbol}: {e}")
            return None

    def get_batch_quotes(self, symbols: list[str]) -> dict[str, MarketQuote]:
        """
        Get quotes for multiple symbols efficiently.

        Args:
            symbols: List of stock symbols

        Returns:
            Dict mapping symbol to MarketQuote
        """
        results = {}
        for symbol in symbols:
            quote = self.get_quote(symbol)
            if quote:
                results[symbol] = quote
        return results

    def get_market_momentum(self, symbol: str, lookback: int = 20) -> dict[str, Any]:
        """
        Calculate quick market momentum metrics.

        Args:
            symbol: Stock symbol
            lookback: Number of bars for momentum calculation

        Returns:
            Dict with momentum metrics
        """
        df = self.get_intraday_data(symbol, interval="5m", days=5)

        if df.empty or len(df) < lookback:
            return {"error": "Insufficient data"}

        close = df["close"].values

        # Calculate metrics (guard against zero prices)
        close_shifted = close[:-1]
        close_shifted = np.where(close_shifted == 0, np.nan, close_shifted)  # pyright: ignore[reportCallIssue, reportArgumentType]
        returns = np.diff(close) / close_shifted  # pyright: ignore[reportCallIssue, reportArgumentType]
        returns = np.nan_to_num(returns, nan=0.0)  # Replace NaN with 0
        recent_returns = returns[-lookback:]

        # Momentum score (-100 to +100)
        momentum_score = np.mean(recent_returns) * 1000  # Scale up
        momentum_score = np.clip(momentum_score, -100, 100)

        # Trend strength (0-100)
        positive_returns = np.sum(recent_returns > 0)
        trend_consistency = positive_returns / len(recent_returns) * 100

        # Volatility
        volatility = np.std(recent_returns) * 100

        # RSI-like calculation
        gains = np.where(recent_returns > 0, recent_returns, 0)
        losses = np.where(recent_returns < 0, -recent_returns, 0)
        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)
        # RSI = 100 when avg_loss=0 (all gains = overbought), 50 when avg_gain=0
        rsi: float
        if avg_loss > 0:
            rsi = float(100 - (100 / (1 + avg_gain / avg_loss)))
        elif avg_gain > 0:
            rsi = 100.0  # All gains, no losses = overbought
        else:
            rsi = 50.0  # No movement

        # Volume trend
        volume = df["volume"].values[-lookback:]
        volume_avg = np.mean(volume)  # pyright: ignore[reportCallIssue, reportArgumentType]
        volume_latest = volume[-1]
        volume_ratio = volume_latest / volume_avg if volume_avg > 0 else 1.0

        return {
            "symbol": symbol,
            "momentum_score": round(momentum_score, 2),
            "trend_consistency": round(trend_consistency, 1),
            "volatility": round(volatility, 3),
            "rsi": round(rsi, 1),
            "volume_ratio": round(volume_ratio, 2),
            "price": close[-1],
            "change_pct": round((close[-1] / close[-lookback] - 1) * 100, 2),
            "direction": "BULLISH"
            if momentum_score > 10
            else ("BEARISH" if momentum_score < -10 else "NEUTRAL"),
            "strength": "STRONG"
            if abs(momentum_score) > 30
            else ("MODERATE" if abs(momentum_score) > 10 else "WEAK"),
        }

    def scan_momentum(self, symbols: list[str], min_momentum: float = 10.0) -> list[dict[str, Any]]:
        """
        Scan multiple symbols for momentum signals.

        Args:
            symbols: List of symbols to scan
            min_momentum: Minimum absolute momentum score to include

        Returns:
            List of momentum data sorted by absolute momentum
        """
        results = []

        for symbol in symbols:
            try:
                momentum = self.get_market_momentum(symbol)
                if "error" not in momentum and abs(momentum["momentum_score"]) >= min_momentum:
                    results.append(momentum)
            except Exception as e:
                logger.warning(f"Error scanning {symbol}: {e}")

        # Sort by absolute momentum
        results.sort(key=lambda x: abs(x["momentum_score"]), reverse=True)

        return results


def scan_live_market(
    symbols: list[str] | None = None, min_momentum: float = 5.0
) -> list[dict[str, Any]] | None:
    """
    Quick utility to scan the market for momentum.

    Args:
        symbols: List of symbols (defaults to major ETFs and stocks)
        min_momentum: Minimum momentum score to display
    """
    if symbols is None:
        symbols = [
            "SPY",
            "QQQ",
            "IWM",
            "DIA",
            "AAPL",
            "MSFT",
            "GOOGL",
            "AMZN",
            "META",
            "NVDA",
            "TSLA",
            "AMD",
            "NFLX",
            "COIN",
        ]

    fetcher = LiveMarketFetcher()

    print("\n" + "=" * 70)
    print(f"LIVE MARKET SCAN - {datetime.now(tz=UTC).strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)

    results = fetcher.scan_momentum(symbols, min_momentum=min_momentum)

    if not results:
        print("\nNo symbols meet the momentum threshold.")
        print("Try reducing min_momentum parameter.")
        return None

    print(f"\nFound {len(results)} symbols with momentum >= {min_momentum}:")
    print("-" * 70)
    print(
        f"{'Symbol':<8} {'Price':>10} {'Change%':>8} {'Momentum':>10} {'Direction':<10} {'RSI':>6}"
    )
    print("-" * 70)

    for r in results:
        direction = r["direction"]
        print(
            f"{r['symbol']:<8} ${r['price']:>9.2f} {r['change_pct']:>7.2f}% "
            f"{r['momentum_score']:>9.1f}  {direction:<10} {r['rsi']:>5.1f}"
        )

    print("-" * 70)

    # Top opportunities
    bullish = [r for r in results if r["direction"] == "BULLISH" and r["strength"] == "STRONG"]
    bearish = [r for r in results if r["direction"] == "BEARISH" and r["strength"] == "STRONG"]

    if bullish:
        print(f"\nSTRONG BULLISH: {', '.join([r['symbol'] for r in bullish[:3]])}")
    if bearish:
        print(f"STRONG BEARISH: {', '.join([r['symbol'] for r in bearish[:3]])}")

    print("=" * 70 + "\n")

    return results


if __name__ == "__main__":
    # Run a quick market scan
    scan_live_market()
