#!/usr/bin/env python3
"""
Hybrid Market Data Fetcher
==========================
Fetches market data from multiple sources:
- IBKR: Real-time data (requires TWS/Gateway)
- Yahoo: Free delayed data (15-min delay for stocks)

For scalping, use IBKR. For swing trading, Yahoo is fine.

Usage:
    # Auto-select best source
    fetcher = HybridFetcher()

    # Force IBKR
    fetcher = HybridFetcher(source='ibkr')

    # Get data
    df = fetcher.fetch('AAPL', interval='1m', period='1d')
"""

from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
from dataclasses import dataclass
from enum import Enum
import pandas as pd
import logging

logger = logging.getLogger(__name__)


class DataSource(Enum):
    YAHOO = "yahoo"      # Free, 15-min delay
    IBKR = "ibkr"        # Paid, real-time
    AUTO = "auto"        # Auto-select best available


@dataclass
class DataSourceInfo:
    """Information about a data source"""
    name: str
    delay: str
    cost: str
    intervals: List[str]
    realtime: bool
    available: bool


class HybridFetcher:
    """
    Hybrid market data fetcher supporting multiple sources.

    Sources:
        YAHOO: Free, 15-minute delay for stocks, real-time for crypto
        IBKR: Requires subscription, real-time data
    """

    def __init__(
        self,
        source: str = 'auto',
        ibkr_host: str = '127.0.0.1',
        ibkr_port: int = 7497,
        ibkr_client_id: int = 1
    ):
        self.source = DataSource(source)
        self.ibkr_config = {
            'host': ibkr_host,
            'port': ibkr_port,
            'client_id': ibkr_client_id
        }

        # Check available sources
        self._check_sources()

    def _check_sources(self):
        """Check which data sources are available."""
        self.sources_available = {}

        # Check Yahoo
        try:
            import yfinance
            self.sources_available['yahoo'] = True
        except ImportError:
            self.sources_available['yahoo'] = False

        # Check IBKR
        try:
            from ibkr.connector import IBKRConnector
            self.sources_available['ibkr'] = True
        except ImportError:
            self.sources_available['ibkr'] = False

        logger.info(f"Available sources: {self.sources_available}")

    def get_source_info(self) -> Dict[str, DataSourceInfo]:
        """Get information about available data sources."""
        return {
            'yahoo': DataSourceInfo(
                name="Yahoo Finance",
                delay="15 minutes (stocks), real-time (crypto)",
                cost="FREE",
                intervals=["1m", "2m", "5m", "15m", "30m", "1h", "1d"],
                realtime=False,
                available=self.sources_available.get('yahoo', False)
            ),
            'ibkr': DataSourceInfo(
                name="Interactive Brokers",
                delay="Real-time (streaming)",
                cost="See IBKR pricing below",
                intervals=["1 sec", "5 secs", "1 min", "5 mins", "15 mins", "1 hour", "1 day"],
                realtime=True,
                available=self.sources_available.get('ibkr', False)
            )
        }

    def fetch(
        self,
        symbol: str,
        interval: str = '5m',
        period: str = '1d',
        source: Optional[str] = None
    ) -> Optional[pd.DataFrame]:
        """
        Fetch market data.

        Args:
            symbol: Stock/crypto symbol
            interval: Bar interval (1m, 5m, 15m, 1h, 1d)
            period: Lookback period (1d, 5d, 1mo, etc.)
            source: Override default source ('yahoo', 'ibkr')

        Returns:
            DataFrame with OHLCV data
        """
        # Determine source
        use_source = source or self.source.value

        if use_source == 'auto':
            # Use IBKR if available for real-time, else Yahoo
            if self.sources_available.get('ibkr'):
                use_source = 'ibkr'
            else:
                use_source = 'yahoo'

        # Fetch from selected source
        if use_source == 'ibkr':
            return self._fetch_ibkr(symbol, interval, period)
        else:
            return self._fetch_yahoo(symbol, interval, period)

    def _fetch_yahoo(
        self,
        symbol: str,
        interval: str,
        period: str
    ) -> Optional[pd.DataFrame]:
        """Fetch from Yahoo Finance."""
        try:
            import yfinance as yf

            ticker = yf.Ticker(symbol)
            df = ticker.history(period=period, interval=interval)

            if df.empty:
                logger.warning(f"No data from Yahoo for {symbol}")
                return None

            # Standardize columns
            df.columns = [c.lower() for c in df.columns]
            df = df[['open', 'high', 'low', 'close', 'volume']]

            logger.info(f"Yahoo: {len(df)} bars for {symbol} ({interval})")
            return df

        except Exception as e:
            logger.error(f"Yahoo fetch error: {e}")
            return None

    def _fetch_ibkr(
        self,
        symbol: str,
        interval: str,
        period: str
    ) -> Optional[pd.DataFrame]:
        """Fetch from Interactive Brokers."""
        try:
            from ibkr.connector import IBKRConnector

            # Convert interval to IBKR format
            interval_map = {
                '1m': '1 min',
                '5m': '5 mins',
                '15m': '15 mins',
                '30m': '30 mins',
                '1h': '1 hour',
                '1d': '1 day'
            }
            ib_interval = interval_map.get(interval, '5 mins')

            # Convert period to IBKR format
            period_map = {
                '1d': '1 D',
                '5d': '5 D',
                '1mo': '1 M',
                '3mo': '3 M',
                '6mo': '6 M',
                '1y': '1 Y'
            }
            ib_period = period_map.get(period, '1 D')

            # Connect and fetch
            connector = IBKRConnector(**self.ibkr_config)

            if not connector.connect():
                logger.warning("IBKR not available, falling back to Yahoo")
                return self._fetch_yahoo(symbol, interval, period)

            try:
                bars = connector.get_historical_data(
                    symbol=symbol,
                    duration=ib_period,
                    bar_size=ib_interval
                )

                if not bars:
                    logger.warning(f"No data from IBKR for {symbol}")
                    connector.disconnect()
                    return None

                # Convert to DataFrame
                df = pd.DataFrame(bars)
                df = df.rename(columns={'time': 'datetime'})
                df.set_index('datetime', inplace=True)
                df = df[['open', 'high', 'low', 'close', 'volume']]

                logger.info(f"IBKR: {len(df)} bars for {symbol} ({interval})")
                return df

            finally:
                connector.disconnect()

        except ImportError:
            logger.warning("IBKR not available, falling back to Yahoo")
            return self._fetch_yahoo(symbol, interval, period)
        except Exception as e:
            logger.error(f"IBKR fetch error: {e}")
            return self._fetch_yahoo(symbol, interval, period)

    def stream_realtime(
        self,
        symbol: str,
        callback: callable
    ) -> bool:
        """
        Stream real-time data (IBKR only).

        Args:
            symbol: Symbol to stream
            callback: Function called on each tick
                      callback(data: dict) where data = {bid, ask, last, volume}

        Returns:
            True if streaming started
        """
        if not self.sources_available.get('ibkr'):
            logger.error("IBKR required for real-time streaming")
            return False

        try:
            from ibkr.connector import IBKRConnector
            from ibkr.data_feed import DataFeed

            connector = IBKRConnector(**self.ibkr_config)

            if not connector.connect():
                logger.error("Failed to connect to IBKR")
                return False

            feed = DataFeed(connector.ib)
            contract = connector.create_contract(symbol)

            return feed.subscribe(contract, callback)

        except Exception as e:
            logger.error(f"Streaming error: {e}")
            return False


def print_cost_comparison():
    """Print cost comparison between data sources."""
    print("\n" + "=" * 70)
    print("  DATA SOURCE COST COMPARISON")
    print("=" * 70)

    print("""
  ┌─────────────────────────────────────────────────────────────────────┐
  │                        YAHOO FINANCE (FREE)                         │
  ├─────────────────────────────────────────────────────────────────────┤
  │  Cost:        $0/month                                              │
  │  Delay:       15 minutes for US stocks                              │
  │               Real-time for crypto (BTC-USD, ETH-USD, etc.)         │
  │  Intervals:   1m, 2m, 5m, 15m, 30m, 60m, 1d                         │
  │  Best for:    Swing trading, crypto trading, backtesting            │
  │  Limitation:  Not suitable for scalping stocks                      │
  └─────────────────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────────────────┐
  │                   INTERACTIVE BROKERS (REAL-TIME)                   │
  ├─────────────────────────────────────────────────────────────────────┤
  │  Account:     $0/month (no minimum for cash accounts)               │
  │                                                                     │
  │  MARKET DATA SUBSCRIPTIONS:                                         │
  │  ─────────────────────────────────────────────────────────────────  │
  │  US Stocks (NASDAQ/NYSE):                                           │
  │    • NASDAQ TotalView:     $1.50/month (Level 1)                    │
  │    • NYSE OpenBook:        $1.50/month (Level 1)                    │
  │    • US Securities Bundle: $10/month (all US exchanges)             │
  │                                                                     │
  │  US Futures (CME, CBOT):                                            │
  │    • CME Real-time:        $5/month                                 │
  │    • CBOT Real-time:       $5/month                                 │
  │                                                                     │
  │  European Markets:                                                  │
  │    • EUREX (DAX futures):  €1.50/month                              │
  │    • Xetra (German stocks): €1/month                                │
  │                                                                     │
  │  TYPICAL SCALPING SETUP (US Stocks):                                │
  │    NASDAQ + NYSE Level 1 = ~$3-10/month                             │
  │                                                                     │
  │  API LIMITS:                                                        │
  │    • 50 concurrent streaming symbols (free)                         │
  │    • 50 historical data requests/second                             │
  │                                                                     │
  │  Best for:    Scalping, intraday trading, real-time alerts          │
  └─────────────────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────────────────┐
  │                        MONTHLY COST SUMMARY                         │
  ├─────────────────────────────────────────────────────────────────────┤
  │                                                                     │
  │  SWING TRADING / CRYPTO:                                            │
  │    Yahoo Finance only                           = $0/month          │
  │                                                                     │
  │  SCALPING US STOCKS:                                                │
  │    IBKR + US Securities Bundle                  = $10/month         │
  │                                                                     │
  │  SCALPING + FUTURES:                                                │
  │    IBKR + US + CME/CBOT                         = $20/month         │
  │                                                                     │
  │  SCALPING DAX (FDAX):                                               │
  │    IBKR + EUREX                                 = €1.50/month       │
  │                                                                     │
  └─────────────────────────────────────────────────────────────────────┘

  NOTES:
  • IBKR market data fees are waived if you generate $10+ in commissions
  • Commissions: $0.005/share (min $1, max 1% of trade value)
  • Paper trading uses FREE delayed data (15-min)
  • For testing, paper trading with delayed data is sufficient
    """)

    print("=" * 70)


if __name__ == '__main__':
    print_cost_comparison()

    print("\n\nTesting data sources...")
    print("-" * 70)

    fetcher = HybridFetcher()

    # Show available sources
    for name, info in fetcher.get_source_info().items():
        status = "✅" if info.available else "❌"
        print(f"{status} {info.name}: {info.delay} ({info.cost})")

    print("\n" + "-" * 70)
    print("Fetching sample data...")

    # Test Yahoo
    df = fetcher.fetch('AAPL', interval='5m', period='1d', source='yahoo')
    if df is not None:
        print(f"\nYahoo AAPL 5m: {len(df)} bars")
        print(df.tail(3))
