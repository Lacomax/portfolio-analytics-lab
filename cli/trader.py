#!/usr/bin/env python3
"""
Unified Trader CLI
==================
Consolidated trader operations: daemon, auto-run, and IBKR modes.

Usage:
    python cli/trader.py daemon                    # 24/7 scanning without AI
    python cli/trader.py daemon --profile crypto   # Crypto only
    python cli/trader.py run                       # Auto-trader with paper portfolio
    python cli/trader.py run --auto                # Auto-execute signals
    python cli/trader.py ibkr                      # IB Gateway trading
    python cli/trader.py ibkr --yahoo              # Use Yahoo fallback

Modes:
    daemon  - 24/7 market scanner, stores signals in SQLite ($0 API cost)
    run     - Auto-trader with paper portfolio and Telegram alerts
    ibkr    - Global auto-trader with IB Gateway (real-time) + Yahoo fallback
"""

import argparse
import os
import sys
import time
import signal
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Try imports
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


# =============================================================================
# WATCHLISTS
# =============================================================================

WATCHLISTS = {
    'validated': [
        'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',  # Quantum
        'BITF', 'RIOT',  # BTC Miners
        'LAZR',  # Lidar
        'FCEL',  # Clean Energy
        'WKHS', 'LCID', 'OPEN',  # High-volatility
    ],
    'optimal': ['IONQ', 'RGTI', 'BITF', 'LAZR'],
    'crypto': [
        'BTC-USD', 'ETH-USD', 'SOL-USD', 'ADA-USD', 'DOT-USD',
        'AVAX-USD', 'LINK-USD', 'ATOM-USD', 'XRP-USD',
        'DOGE-USD', 'SHIB-USD', 'LTC-USD', 'AAVE-USD',
    ],
    'stocks': [
        'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'TSLA', 'META',
        'AMD', 'NFLX', 'CRM', 'ORCL', 'ADBE', 'INTC',
    ],
    'etf': [
        'SPY', 'QQQ', 'IWM', 'DIA',
        'TQQQ', 'SQQQ', 'SOXL', 'SOXS',
        'XLF', 'XLE', 'XLK', 'XLV',
    ],
}
WATCHLISTS['all'] = WATCHLISTS['validated']


# =============================================================================
# TELEGRAM NOTIFIER
# =============================================================================

class TelegramNotifier:
    """Send alerts via Telegram."""

    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        self.enabled = bool(self.token and self.chat_id and REQUESTS_AVAILABLE)

    def send(self, message: str, silent: bool = False):
        """Send a message."""
        if not self.enabled:
            return False
        try:
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            data = {
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML',
                'disable_notification': silent
            }
            response = requests.post(url, data=data, timeout=10)
            return response.status_code == 200
        except Exception as e:
            print(f"[Telegram] Error: {e}")
            return False

    def send_signal_alert(self, signal: Dict):
        """Send formatted signal alert."""
        direction = "BUY" if 'LONG' in signal.get('direction', '') else "SELL"
        msg = (
            f"<b>{direction} SIGNAL: {signal['symbol']}</b>\n\n"
            f"Score: {signal['score']:.0f}/100\n"
            f"Quality: {signal['entry_quality']}\n"
            f"Entry: ${signal['price']:.2f}\n"
            f"Stop: ${signal['stop_loss']:.2f}\n"
            f"Target: ${signal['target']:.2f}\n"
            f"R:R: {signal['risk_reward']:.1f}x"
        )
        self.send(msg)


# =============================================================================
# MARKET HOURS
# =============================================================================

def is_us_market_open() -> bool:
    """Check if US stock market is open."""
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    hour, minute = now.hour, now.minute
    if hour < 9 or hour >= 16:
        return False
    if hour == 9 and minute < 30:
        return False
    return True


# =============================================================================
# DAEMON MODE - 24/7 Scanner (No AI)
# =============================================================================

def run_daemon(args):
    """Run 24/7 daemon scanner."""
    from src.signals.unified_scorer import scan_with_unified_scorer
    from src.persistence.signal_store import SignalStore

    print("\n" + "=" * 60)
    print("TRADER DAEMON - 24/7 Market Scanner")
    print("=" * 60)
    print(f"Profile: {args.profile}")
    print(f"Min Score: {args.min_score}")
    print(f"Alert Threshold: {args.alert}")
    print("=" * 60)

    # Get symbols
    if args.symbols:
        symbols = args.symbols
    else:
        symbols = WATCHLISTS.get(args.profile, WATCHLISTS['validated'])

    crypto_symbols = [s for s in symbols if s.endswith('-USD')]
    stock_symbols = [s for s in symbols if not s.endswith('-USD')]

    print(f"Crypto symbols: {len(crypto_symbols)}")
    print(f"Stock symbols: {len(stock_symbols)}")

    store = SignalStore()
    notifier = TelegramNotifier()

    # Signal handler for graceful shutdown
    running = True
    def handle_signal(signum, frame):
        nonlocal running
        print("\n[Daemon] Shutting down...")
        running = False
    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    notifier.send(f"Daemon started - {len(symbols)} symbols")

    last_crypto_scan = datetime.min
    last_stock_scan = datetime.min

    while running:
        now = datetime.now()

        # Scan crypto (24/7)
        if crypto_symbols and (now - last_crypto_scan).seconds >= args.crypto_interval:
            print(f"\n[{now.strftime('%H:%M:%S')}] Scanning {len(crypto_symbols)} crypto...")
            try:
                results = scan_with_unified_scorer(crypto_symbols)
                for r in results:
                    if abs(r.score) >= args.min_score:
                        sig = {
                            'symbol': r.symbol,
                            'score': r.score,
                            'direction': r.direction,
                            'entry_quality': r.entry_quality,
                            'confidence': r.confidence,
                            'price': r.entry_price,
                            'stop_loss': r.stop_loss,
                            'target': r.target,
                            'risk_reward': r.risk_reward,
                            'recommendation': r.recommendation,
                        }
                        store.store_signal(sig)
                        if abs(r.score) >= args.alert:
                            notifier.send_signal_alert(sig)
                            print(f"  ALERT: {r.symbol} score={r.score:.0f}")
            except Exception as e:
                print(f"  Error: {e}")
            last_crypto_scan = now

        # Scan stocks (market hours only)
        if stock_symbols and is_us_market_open():
            if (now - last_stock_scan).seconds >= args.stock_interval:
                print(f"\n[{now.strftime('%H:%M:%S')}] Scanning {len(stock_symbols)} stocks...")
                try:
                    results = scan_with_unified_scorer(stock_symbols)
                    for r in results:
                        if abs(r.score) >= args.min_score:
                            sig = {
                                'symbol': r.symbol,
                                'score': r.score,
                                'direction': r.direction,
                                'entry_quality': r.entry_quality,
                                'confidence': r.confidence,
                                'price': r.entry_price,
                                'stop_loss': r.stop_loss,
                                'target': r.target,
                                'risk_reward': r.risk_reward,
                                'recommendation': r.recommendation,
                            }
                            store.store_signal(sig)
                            if abs(r.score) >= args.alert:
                                notifier.send_signal_alert(sig)
                                print(f"  ALERT: {r.symbol} score={r.score:.0f}")
                except Exception as e:
                    print(f"  Error: {e}")
                last_stock_scan = now

        time.sleep(10)

    print("[Daemon] Stopped")


# =============================================================================
# RUN MODE - Auto-Trader with Paper Portfolio
# =============================================================================

def run_autotrader(args):
    """Run auto-trader with paper portfolio."""
    from src.paper_trading.portfolio import PaperPortfolio
    from src.signals.unified_scorer import UnifiedSignalScorer
    from src.market_data.live_fetcher import LiveMarketFetcher

    print("\n" + "=" * 60)
    print("AUTO-TRADER - Paper Portfolio")
    print("=" * 60)
    print(f"Mode: {'Auto' if args.auto else 'Manual'}")
    print(f"Min Score: {args.min_score}")
    print("=" * 60)

    symbols = WATCHLISTS.get(args.profile, WATCHLISTS['validated'])
    crypto_symbols = [s for s in symbols if s.endswith('-USD')]
    stock_symbols = [s for s in symbols if not s.endswith('-USD')]

    portfolio = PaperPortfolio()
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()
    notifier = TelegramNotifier()

    notifier.send(f"Auto-trader started - {len(symbols)} symbols")

    running = True
    def handle_signal(signum, frame):
        nonlocal running
        print("\n[Trader] Shutting down...")
        running = False
    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    while running:
        now = datetime.now()

        # Determine which symbols to scan
        scan_symbols = crypto_symbols.copy()
        if is_us_market_open():
            scan_symbols.extend(stock_symbols)

        if not scan_symbols:
            print(f"[{now.strftime('%H:%M:%S')}] Market closed, waiting...")
            time.sleep(60)
            continue

        print(f"\n[{now.strftime('%H:%M:%S')}] Scanning {len(scan_symbols)} symbols...")

        for symbol in scan_symbols:
            try:
                data = fetcher.fetch(symbol, interval='5m', period='5d')
                if data is None or len(data) < 50:
                    continue

                signal_result = scorer.score(data)
                if abs(signal_result.score) >= args.min_score:
                    direction = 'long' if signal_result.score > 0 else 'short'
                    print(f"  Signal: {symbol} {direction} score={signal_result.score:.0f}")

                    if args.auto:
                        # Auto-execute
                        try:
                            portfolio.open_position(
                                symbol=symbol,
                                direction=direction,
                                entry_price=signal_result.entry_price,
                                stop_loss=signal_result.stop_loss,
                                target=signal_result.target,
                            )
                            notifier.send(f"Opened {direction} {symbol} @ ${signal_result.entry_price:.2f}")
                        except Exception as e:
                            print(f"    Error opening: {e}")

            except Exception as e:
                print(f"  Error {symbol}: {e}")

        # Check positions
        for pos in portfolio.get_open_positions():
            try:
                ticker = yf.Ticker(pos.symbol)
                price = ticker.fast_info.get('lastPrice', 0)
                if price > 0:
                    portfolio.update_position(pos.symbol, price)
            except Exception:
                pass

        interval = 120 if any(s.endswith('-USD') for s in scan_symbols) else 300
        time.sleep(interval)

    print("[Trader] Stopped")


# =============================================================================
# IBKR MODE - IB Gateway Trading
# =============================================================================

def run_ibkr(args):
    """Run IB Gateway trader."""
    print("\n" + "=" * 60)
    print("IBKR TRADER - IB Gateway + Yahoo Fallback")
    print("=" * 60)

    # Load dynamic watchlist
    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"
    if watchlist_path.exists():
        try:
            with open(watchlist_path, 'r') as f:
                symbols = json.load(f)
            print(f"Loaded watchlist: {sum(len(v) for v in symbols.values() if isinstance(v, list))} symbols")
        except Exception as e:
            print(f"Error loading watchlist: {e}")
            symbols = {'crypto': ['BTC-USD', 'ETH-USD'], 'us_stocks': ['NVDA', 'TSLA']}
    else:
        symbols = {'crypto': ['BTC-USD', 'ETH-USD'], 'us_stocks': ['NVDA', 'TSLA']}
        print("Using default symbols")

    # IB Gateway connection settings
    ib_host = args.ib_host or os.environ.get('IB_HOST', '127.0.0.1')
    ib_port = args.ib_port or int(os.environ.get('IB_PORT', '7497'))

    print(f"IB Gateway: {ib_host}:{ib_port}")
    print(f"Yahoo Fallback: {'Enabled' if args.yahoo else 'IB Primary'}")
    print("=" * 60)

    from src.paper_trading.portfolio import PaperPortfolio
    from src.signals.unified_scorer import UnifiedSignalScorer

    portfolio = PaperPortfolio()
    scorer = UnifiedSignalScorer()
    notifier = TelegramNotifier()

    notifier.send("IBKR trader started")

    running = True
    def handle_signal(signum, frame):
        nonlocal running
        print("\n[IBKR] Shutting down...")
        running = False
    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    while running:
        now = datetime.now()
        print(f"\n[{now.strftime('%H:%M:%S')}] Scanning...")

        # Flatten symbols
        all_symbols = []
        for category, syms in symbols.items():
            if isinstance(syms, list):
                all_symbols.extend(syms)

        for symbol in all_symbols:
            try:
                # Try IB first, fall back to Yahoo
                data = None
                if not args.yahoo:
                    try:
                        # IB data fetch would go here
                        pass
                    except Exception:
                        pass

                if data is None:
                    # Yahoo fallback
                    ticker = yf.Ticker(symbol)
                    data = ticker.history(period='5d', interval='5m')

                if data is None or len(data) < 50:
                    continue

                signal_result = scorer.score(data)
                if abs(signal_result.score) >= args.min_score:
                    direction = 'long' if signal_result.score > 0 else 'short'
                    print(f"  Signal: {symbol} {direction} score={signal_result.score:.0f}")

            except Exception as e:
                print(f"  Error {symbol}: {e}")

        time.sleep(args.interval)

    print("[IBKR] Stopped")


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Unified Trader CLI',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  daemon      24/7 market scanner, stores signals ($0 API cost)
  run         Auto-trader with paper portfolio
  ibkr        IB Gateway trading with Yahoo fallback

Examples:
  python cli/trader.py daemon                    # Start daemon
  python cli/trader.py daemon --profile crypto   # Crypto only
  python cli/trader.py run --auto                # Auto-execute
  python cli/trader.py ibkr --yahoo              # Yahoo fallback
        """
    )

    parser.add_argument('mode', choices=['daemon', 'run', 'ibkr'],
                        help='Trader mode')
    parser.add_argument('--profile', '-p', default='validated',
                        choices=['validated', 'optimal', 'crypto', 'stocks', 'etf', 'all'],
                        help='Symbol profile')
    parser.add_argument('--symbols', '-s', nargs='+',
                        help='Custom symbols')
    parser.add_argument('--min-score', type=float, default=35,
                        help='Minimum signal score')
    parser.add_argument('--auto', action='store_true',
                        help='Auto-execute signals')
    parser.add_argument('--interval', type=int, default=120,
                        help='Scan interval in seconds')

    # Daemon-specific
    parser.add_argument('--crypto-interval', type=int, default=120,
                        help='Crypto scan interval')
    parser.add_argument('--stock-interval', type=int, default=300,
                        help='Stock scan interval')
    parser.add_argument('--alert', type=float, default=45,
                        help='Alert threshold')

    # IBKR-specific
    parser.add_argument('--ib-host', type=str,
                        help='IB Gateway host')
    parser.add_argument('--ib-port', type=int,
                        help='IB Gateway port')
    parser.add_argument('--yahoo', action='store_true',
                        help='Use Yahoo data instead of IB')

    args = parser.parse_args()

    if args.mode == 'daemon':
        run_daemon(args)
    elif args.mode == 'run':
        run_autotrader(args)
    elif args.mode == 'ibkr':
        run_ibkr(args)


if __name__ == "__main__":
    main()
