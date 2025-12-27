#!/usr/bin/env python3
"""
Scalping Scanner - Real-Time Trading Signals
=============================================
Ultra-fast scanner for scalping using IBKR real-time data.

Features:
- Real-time price streaming
- 1-second to 1-minute bars
- Momentum detection
- Spread analysis
- Volume surge alerts

Requirements:
- IBKR TWS or Gateway running
- Market data subscription ($3-10/month for US stocks)

Usage:
    python scalp_scanner.py              # Default watchlist
    python scalp_scanner.py AAPL TSLA   # Specific symbols
    python scalp_scanner.py --interval 1m  # 1-minute bars
    python scalp_scanner.py --yahoo     # Use Yahoo (delayed)
"""

import argparse
import asyncio
from datetime import datetime
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum
import time

# Check dependencies
IBKR_AVAILABLE = False
YAHOO_AVAILABLE = False

try:
    from ibkr.connector import IBKRConnector
    from ibkr.data_feed import DataFeed
    IBKR_AVAILABLE = True
except ImportError:
    pass

try:
    import yfinance as yf
    YAHOO_AVAILABLE = True
except ImportError:
    pass

try:
    import pandas as pd
    import numpy as np
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False


class ScalpSignal(Enum):
    STRONG_LONG = "STRONG_LONG"
    LONG = "LONG"
    NEUTRAL = "NEUTRAL"
    SHORT = "SHORT"
    STRONG_SHORT = "STRONG_SHORT"


@dataclass
class ScalpOpportunity:
    """Scalping opportunity detected."""
    symbol: str
    signal: ScalpSignal
    score: float  # -100 to +100
    price: float
    bid: Optional[float]
    ask: Optional[float]
    spread_pct: float
    volume_ratio: float
    momentum: float
    entry: float
    stop: float
    target: float
    risk_reward: float
    timestamp: datetime

    def __str__(self):
        arrow = "↑" if self.score > 0 else "↓" if self.score < 0 else "→"
        return (f"{arrow} {self.symbol}: {self.signal.value} "
                f"Score={self.score:+.0f} "
                f"Price=${self.price:.2f} "
                f"Spread={self.spread_pct:.3f}% "
                f"Vol={self.volume_ratio:.1f}x")


class ScalpScanner:
    """Real-time scalping scanner."""

    def __init__(
        self,
        use_ibkr: bool = True,
        ibkr_host: str = '127.0.0.1',
        ibkr_port: int = 7497,
        ibkr_client_id: int = 1
    ):
        self.use_ibkr = use_ibkr and IBKR_AVAILABLE
        self.ibkr_config = {
            'host': ibkr_host,
            'port': ibkr_port,
            'client_id': ibkr_client_id
        }
        self.connector = None
        self.data_feed = None

        if self.use_ibkr:
            print("Using IBKR real-time data")
        else:
            print("Using Yahoo delayed data (15-min delay)")

    def connect(self) -> bool:
        """Connect to IBKR if using real-time."""
        if not self.use_ibkr:
            return True

        try:
            self.connector = IBKRConnector(**self.ibkr_config)

            if not self.connector.connect():
                print("❌ IBKR connection failed. Falling back to Yahoo.")
                self.use_ibkr = False
                return True

            self.data_feed = DataFeed(self.connector.ib)
            print("✅ Connected to IBKR")
            return True

        except Exception as e:
            print(f"❌ IBKR error: {e}. Falling back to Yahoo.")
            self.use_ibkr = False
            return True

    def disconnect(self):
        """Disconnect from IBKR."""
        if self.connector:
            self.connector.disconnect()
            print("Disconnected from IBKR")

    def get_realtime_quote(self, symbol: str) -> Optional[Dict]:
        """Get real-time quote from IBKR."""
        if not self.use_ibkr or not self.connector:
            return None

        try:
            data = self.connector.get_market_data(symbol)
            return data
        except Exception as e:
            print(f"Error getting IBKR quote: {e}")
            return None

    def get_yahoo_quote(self, symbol: str) -> Optional[Dict]:
        """Get delayed quote from Yahoo."""
        if not YAHOO_AVAILABLE:
            return None

        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info

            # Get intraday data
            data = ticker.history(period='1d', interval='1m')

            if data.empty:
                return None

            last_bar = data.iloc[-1]

            return {
                'symbol': symbol,
                'bid': info.get('bid', last_bar['Close']),
                'ask': info.get('ask', last_bar['Close']),
                'last': last_bar['Close'],
                'volume': last_bar['Volume'],
                'high': data['High'].max(),
                'low': data['Low'].min(),
                'close': data['Close'].iloc[0],  # Previous close
                'timestamp': datetime.now()
            }

        except Exception as e:
            print(f"Error getting Yahoo quote: {e}")
            return None

    def get_intraday_bars(
        self,
        symbol: str,
        interval: str = '1m',
        bars: int = 60
    ) -> Optional[pd.DataFrame]:
        """Get intraday bars for analysis."""
        if self.use_ibkr and self.connector:
            try:
                # Convert interval
                interval_map = {
                    '1m': '1 min',
                    '5m': '5 mins',
                    '15m': '15 mins'
                }
                ib_interval = interval_map.get(interval, '1 min')

                data = self.connector.get_historical_data(
                    symbol=symbol,
                    duration='1 D',
                    bar_size=ib_interval
                )

                if data:
                    df = pd.DataFrame(data)
                    return df.tail(bars)

            except Exception as e:
                print(f"IBKR bars error: {e}")

        # Fallback to Yahoo
        if YAHOO_AVAILABLE:
            try:
                ticker = yf.Ticker(symbol)
                df = ticker.history(period='1d', interval=interval)
                df.columns = [c.lower() for c in df.columns]
                return df.tail(bars)
            except Exception:
                pass

        return None

    def calculate_scalp_signal(
        self,
        symbol: str,
        interval: str = '1m'
    ) -> Optional[ScalpOpportunity]:
        """Calculate scalping signal for a symbol."""
        # Get quote
        if self.use_ibkr:
            quote = self.get_realtime_quote(symbol)
        else:
            quote = self.get_yahoo_quote(symbol)

        if not quote:
            return None

        # Get bars for analysis
        df = self.get_intraday_bars(symbol, interval, bars=60)

        if df is None or df.empty:
            return None

        # Extract quote data
        bid = quote.get('bid') or quote.get('last', 0)
        ask = quote.get('ask') or quote.get('last', 0)
        last = quote.get('last', 0)
        volume = quote.get('volume', 0)

        if last <= 0:
            return None

        # Calculate spread
        if bid and ask and bid > 0:
            spread_pct = ((ask - bid) / bid) * 100
        else:
            spread_pct = 0

        # Calculate momentum (rate of change)
        if len(df) >= 10:
            close_10 = df['close'].iloc[-10]
            momentum = ((last - close_10) / close_10) * 100
        else:
            momentum = 0

        # Calculate volume ratio
        if 'volume' in df.columns:
            avg_volume = df['volume'].mean()
            current_volume = df['volume'].iloc[-1]
            volume_ratio = current_volume / avg_volume if avg_volume > 0 else 1
        else:
            volume_ratio = 1

        # Calculate signal components
        score = 0

        # Momentum component (40%)
        if momentum > 0.5:
            score += 40
        elif momentum > 0.2:
            score += 20
        elif momentum < -0.5:
            score -= 40
        elif momentum < -0.2:
            score -= 20

        # Volume component (30%)
        if volume_ratio > 2:
            score += 30 if momentum > 0 else -30
        elif volume_ratio > 1.5:
            score += 15 if momentum > 0 else -15

        # Short-term trend (RSI-like) (30%)
        if len(df) >= 14:
            gains = df['close'].diff().clip(lower=0)
            losses = -df['close'].diff().clip(upper=0)
            avg_gain = gains.tail(14).mean()
            avg_loss = losses.tail(14).mean()

            if avg_loss > 0:
                rs = avg_gain / avg_loss
                rsi = 100 - (100 / (1 + rs))
            else:
                rsi = 100

            if rsi > 70:
                score -= 15  # Overbought - bearish for new longs
            elif rsi < 30:
                score += 15  # Oversold - bullish for new longs
            elif rsi > 50:
                score += 10
            else:
                score -= 10

        # Classify signal
        if score >= 50:
            signal = ScalpSignal.STRONG_LONG
        elif score >= 20:
            signal = ScalpSignal.LONG
        elif score <= -50:
            signal = ScalpSignal.STRONG_SHORT
        elif score <= -20:
            signal = ScalpSignal.SHORT
        else:
            signal = ScalpSignal.NEUTRAL

        # Calculate entry, stop, target
        atr = 0
        if len(df) >= 14:
            tr = pd.DataFrame({
                'hl': df['high'] - df['low'],
                'hc': abs(df['high'] - df['close'].shift(1)),
                'lc': abs(df['low'] - df['close'].shift(1))
            }).max(axis=1)
            atr = tr.tail(14).mean()

        if atr <= 0:
            atr = last * 0.005  # Default 0.5%

        if signal in [ScalpSignal.LONG, ScalpSignal.STRONG_LONG]:
            entry = last
            stop = last - (atr * 1.5)
            target = last + (atr * 2)
        elif signal in [ScalpSignal.SHORT, ScalpSignal.STRONG_SHORT]:
            entry = last
            stop = last + (atr * 1.5)
            target = last - (atr * 2)
        else:
            entry = last
            stop = last
            target = last

        # Risk/reward
        risk = abs(entry - stop)
        reward = abs(target - entry)
        rr = reward / risk if risk > 0 else 0

        return ScalpOpportunity(
            symbol=symbol,
            signal=signal,
            score=score,
            price=last,
            bid=bid,
            ask=ask,
            spread_pct=spread_pct,
            volume_ratio=volume_ratio,
            momentum=momentum,
            entry=entry,
            stop=stop,
            target=target,
            risk_reward=rr,
            timestamp=datetime.now()
        )

    def scan(
        self,
        symbols: List[str],
        interval: str = '1m',
        min_score: float = 20
    ) -> List[ScalpOpportunity]:
        """Scan symbols for scalping opportunities."""
        opportunities = []

        for symbol in symbols:
            try:
                opp = self.calculate_scalp_signal(symbol, interval)
                if opp and abs(opp.score) >= min_score:
                    opportunities.append(opp)
            except Exception as e:
                print(f"Error scanning {symbol}: {e}")

        # Sort by absolute score
        opportunities.sort(key=lambda x: abs(x.score), reverse=True)

        return opportunities

    def print_opportunities(self, opportunities: List[ScalpOpportunity]):
        """Print opportunities in readable format."""
        print("\n" + "=" * 80)
        mode = "REAL-TIME (IBKR)" if self.use_ibkr else "DELAYED (Yahoo)"
        print(f"  SCALP SCANNER - {mode}")
        print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 80)

        if not opportunities:
            print("\n  No opportunities found with minimum score threshold")
            return

        # Longs
        longs = [o for o in opportunities if o.score > 0]
        if longs:
            print("\n  📈 LONG OPPORTUNITIES")
            print("-" * 80)
            print(f"  {'Symbol':<8} {'Score':>6} {'Price':>10} {'Spread':>8} "
                  f"{'Volume':>8} {'Entry':>10} {'Stop':>10} {'Target':>10} {'R:R':>6}")
            print("-" * 80)

            for o in longs:
                print(f"  {o.symbol:<8} {o.score:>+5.0f} ${o.price:>9.2f} "
                      f"{o.spread_pct:>7.3f}% {o.volume_ratio:>7.1f}x "
                      f"${o.entry:>9.2f} ${o.stop:>9.2f} ${o.target:>9.2f} "
                      f"{o.risk_reward:>5.1f}")

        # Shorts
        shorts = [o for o in opportunities if o.score < 0]
        if shorts:
            print("\n  📉 SHORT OPPORTUNITIES")
            print("-" * 80)
            print(f"  {'Symbol':<8} {'Score':>6} {'Price':>10} {'Spread':>8} "
                  f"{'Volume':>8} {'Entry':>10} {'Stop':>10} {'Target':>10} {'R:R':>6}")
            print("-" * 80)

            for o in shorts:
                print(f"  {o.symbol:<8} {o.score:>+5.0f} ${o.price:>9.2f} "
                      f"{o.spread_pct:>7.3f}% {o.volume_ratio:>7.1f}x "
                      f"${o.entry:>9.2f} ${o.stop:>9.2f} ${o.target:>9.2f} "
                      f"{o.risk_reward:>5.1f}")

        # Warnings
        high_spread = [o for o in opportunities if o.spread_pct > 0.1]
        if high_spread:
            print("\n  ⚠️  High spread warning:", ", ".join(o.symbol for o in high_spread))

        print("\n" + "=" * 80)
        print("\n  Hints:")
        print("  • Spread > 0.1% hurts scalping profits")
        print("  • Volume > 2x confirms momentum")
        print("  • For scalping, aim for R:R >= 1.5")
        if not self.use_ibkr:
            print("  • ⚠️  Using DELAYED data - connect IBKR for real-time!")
        print("=" * 80)


def main():
    parser = argparse.ArgumentParser(description='Scalping scanner')
    parser.add_argument('symbols', nargs='*', default=['SPY', 'QQQ', 'AAPL', 'TSLA', 'NVDA', 'AMD'])
    parser.add_argument('--interval', '-i', default='1m', choices=['1m', '5m', '15m'])
    parser.add_argument('--min-score', '-m', type=float, default=20)
    parser.add_argument('--yahoo', action='store_true', help='Force Yahoo (delayed)')
    parser.add_argument('--continuous', '-c', action='store_true', help='Continuous scanning')
    parser.add_argument('--refresh', '-r', type=int, default=30, help='Refresh interval (seconds)')
    parser.add_argument('--costs', action='store_true', help='Show cost comparison')

    args = parser.parse_args()

    # Show costs
    if args.costs:
        from src.market_data.hybrid_fetcher import print_cost_comparison
        print_cost_comparison()
        return

    # Create scanner
    scanner = ScalpScanner(use_ibkr=not args.yahoo)

    if not scanner.connect():
        print("Failed to initialize scanner")
        return

    try:
        if args.continuous:
            print(f"\n🔄 Continuous scanning every {args.refresh}s")
            print("   Press Ctrl+C to stop\n")

            while True:
                opportunities = scanner.scan(args.symbols, args.interval, args.min_score)
                scanner.print_opportunities(opportunities)
                time.sleep(args.refresh)
        else:
            opportunities = scanner.scan(args.symbols, args.interval, args.min_score)
            scanner.print_opportunities(opportunities)

    except KeyboardInterrupt:
        print("\n\nStopped by user")

    finally:
        scanner.disconnect()


if __name__ == '__main__':
    main()
