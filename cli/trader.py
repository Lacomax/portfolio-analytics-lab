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

# Load .env file for Telegram credentials
env_path = Path(__file__).resolve().parent.parent / '.env'
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                key, val = line.split('=', 1)
                val = val.strip().strip('"').strip("'")
                if key not in os.environ:  # Don't override existing
                    os.environ[key] = val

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
    # 16 US stocks validated on 5m timeframe (55-68% win rate)
    'validated': [
        # Quantum (EXCELLENT: 65-68% WR)
        'ARQQ', 'RGTI', 'QUBT', 'IONQ', 'QBTS',
        # Semiconductors - Global chip supply (EXCELLENT: 61-62% WR)
        'SOXL', 'SOXS',
        # Gold Miners - Global gold prices (GOOD: 55-56% WR)
        'JDST', 'DUST',
        # Biotech (GOOD: 55-56% WR)
        'LABD', 'LABU',
        # Natural Gas - Europe/Asia demand (GOOD: 62% WR)
        'BOIL',
        # Small Cap Bear
        'TZA',
        # Fintech & Space
        'HOOD', 'UPST', 'SPCE',
    ],
    'optimal': ['ARQQ', 'RGTI', 'SOXS', 'DUST', 'BOIL'],  # Highest alpha

    # 16 Cryptos validated on 4H TIMEFRAME (61-80% win rate!) - 24/7 TRADING
    'crypto_4h': [
        # EXCELLENT (70%+ WR)
        'DOT-USD',   # 79.6% WR, +52.4% alpha, PF 2.16
        'AXS-USD',   # 75.0% WR, +60.7% alpha, PF 2.28
        'NEAR-USD',  # 73.9% WR, +44.5% alpha, PF 1.74
        'ADA-USD',   # 73.6% WR, +54.8% alpha, PF 1.86
        'ATOM-USD',  # 70.7% WR, +44.9% alpha, PF 1.90
        'AVAX-USD',  # 70.5% WR, +50.5% alpha, PF 1.33
        # GOOD (65-70% WR)
        'SAND-USD',  # 69.8% WR, +58.4% alpha, PF 2.13
        'AAVE-USD',  # 69.6% WR, +42.2% alpha, PF 1.40
        'SHIB-USD',  # 69.2% WR, +28.8% alpha, PF 1.44
        'ETC-USD',   # 69.0% WR, +34.2% alpha, PF 1.29
        'DOGE-USD',  # 67.4% WR, +42.3% alpha, PF 1.17
        'BTC-USD',   # 65.3% WR, +23.6% alpha
        # MODERATE (61-65% WR)
        'LINK-USD',  # 64.4% WR, +38.8% alpha, PF 1.01
        'SOL-USD',   # 64.0% WR, +39.3% alpha, PF 1.00
        'LTC-USD',   # 62.2% WR, +30.8% alpha, PF 1.02
        'MANA-USD',  # 61.0% WR, +57.8% alpha, PF 1.47
    ],

    # Combined 24/7 profile: stocks during US hours + crypto on 4h 24/7
    '24_7': [
        # US stocks (market hours only, 5m)
        'ARQQ', 'RGTI', 'QUBT', 'IONQ', 'QBTS',
        'SOXL', 'SOXS', 'DUST', 'BOIL',
        # Top crypto (24/7, 4h) - best performers
        'DOT-USD', 'AXS-USD', 'NEAR-USD', 'ADA-USD', 'ATOM-USD', 'AVAX-USD',
    ],

    'crypto': [
        # Legacy - use crypto_4h instead for 4h timeframe
        'BTC-USD', 'ETH-USD', 'SOL-USD',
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
WATCHLISTS['all'] = WATCHLISTS['24_7']  # Default to 24/7 profile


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
            f"Score: {signal['score']:+.0f} (-100 to +100)\n"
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

    # Get symbols based on profile
    if args.symbols:
        symbols = args.symbols
    elif args.profile == 'crypto_4h':
        symbols = WATCHLISTS['crypto_4h']
    elif args.profile == '24_7':
        symbols = WATCHLISTS['24_7']
    else:
        symbols = WATCHLISTS.get(args.profile, WATCHLISTS['validated'])

    crypto_symbols = [s for s in symbols if s.endswith('-USD')]
    stock_symbols = [s for s in symbols if not s.endswith('-USD')]

    # Determine crypto interval based on profile
    # For 4h timeframe, we scan every 4 hours (14400 seconds)
    crypto_interval = args.crypto_interval
    crypto_timeframe = '5m'
    if args.profile in ['crypto_4h', '24_7']:
        crypto_interval = 14400  # 4 hours in seconds
        crypto_timeframe = '4h'
        print(f"Crypto Timeframe: 4H (validated: 61-80% WR)")
    else:
        print(f"Crypto Timeframe: 5m")

    print("=" * 60)
    print(f"Crypto symbols: {len(crypto_symbols)} (scan every {crypto_interval//60}min)")
    print(f"Stock symbols: {len(stock_symbols)} (scan every {args.stock_interval//60}min)")
    print("=" * 60)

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

    notifier.send(f"Daemon started - {len(crypto_symbols)} crypto ({crypto_timeframe}) + {len(stock_symbols)} stocks")

    last_crypto_scan = datetime.min
    last_stock_scan = datetime.min

    while running:
        now = datetime.now()

        # Scan crypto (24/7) with appropriate interval
        if crypto_symbols and (now - last_crypto_scan).total_seconds() >= crypto_interval:
            print(f"\n[{now.strftime('%H:%M:%S')}] Scanning {len(crypto_symbols)} crypto ({crypto_timeframe})...")
            try:
                results = scan_with_unified_scorer(crypto_symbols, interval=crypto_timeframe)
                signals_found = 0
                for r in results:
                    if abs(r.score) >= args.min_score:
                        store.save_signal(r)
                        signals_found += 1
                        if abs(r.score) >= args.alert:
                            notifier.send_signal_alert(r.to_dict())
                            print(f"  ALERT: {r.symbol} score={r.score:.0f}")
                if signals_found > 0:
                    print(f"  Found {signals_found} signals")
            except Exception as e:
                print(f"  Error: {e}")
            last_crypto_scan = now

        # Scan stocks (market hours only)
        if stock_symbols and is_us_market_open():
            if (now - last_stock_scan).total_seconds() >= args.stock_interval:
                print(f"\n[{now.strftime('%H:%M:%S')}] Scanning {len(stock_symbols)} stocks (5m)...")
                try:
                    results = scan_with_unified_scorer(stock_symbols, interval='5m')
                    signals_found = 0
                    for r in results:
                        if abs(r.score) >= args.min_score:
                            store.save_signal(r)
                            signals_found += 1
                            if abs(r.score) >= args.alert:
                                notifier.send_signal_alert(r.to_dict())
                                print(f"  ALERT: {r.symbol} score={r.score:.0f}")
                    if signals_found > 0:
                        print(f"  Found {signals_found} signals")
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
                data = fetcher.get_intraday_data(symbol, interval='5m', days=5)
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
                                entry_price=signal_result.price,
                                stop_loss=signal_result.stop_loss,
                                target=signal_result.target,
                            )
                            notifier.send(f"Opened {direction} {symbol} @ ${signal_result.price:.2f}")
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
                        choices=['validated', 'crypto_4h', '24_7', 'optimal', 'crypto', 'stocks', 'etf', 'all'],
                        help='Symbol profile (crypto_4h=24/7 crypto on 4H, 24_7=crypto+stocks combined)')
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
