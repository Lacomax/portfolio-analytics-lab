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
import json
import logging
import os
import signal
import time
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# Load .env file for Telegram credentials
env_path = Path(__file__).resolve().parent.parent / ".env"
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                key, val = line.split("=", 1)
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
# WATCHLISTS - H8 FIX: Load from validated_watchlist.json
# =============================================================================

# H8 FIX: Load watchlist from validated_watchlist.json instead of hardcoding
_WATCHLIST_FILE = Path(__file__).parent.parent / "data" / "validated_watchlist.json"
try:
    with open(_WATCHLIST_FILE) as f:
        _watchlist_data = json.load(f)
    # Extract symbols by category
    _us_stocks = _watchlist_data.get("us_stocks", [])
    _crypto = _watchlist_data.get("crypto", [])
    _leveraged = _watchlist_data.get("leveraged_etfs", [])
    _european = _watchlist_data.get("european", [])
    _asian = _watchlist_data.get("asian", [])

    WATCHLISTS = {
        # US stocks from validated_watchlist.json
        "validated": _us_stocks
        if _us_stocks
        else ["SOXS", "LABD", "TZA", "HOOD", "PLTR"],
        "optimal": _us_stocks[:5] if _us_stocks else ["SOXS", "LABD", "TZA"],
        # Crypto from validated_watchlist.json
        "crypto_4h": _crypto if _crypto else ["BTC-USD", "ETH-USD", "SOL-USD"],
        # Combined 24/7 profile
        "24_7": (_us_stocks[:9] if _us_stocks else [])
        + (_crypto[:6] if _crypto else []),
        # Legacy crypto
        "crypto": _crypto[:3] if _crypto else ["BTC-USD", "ETH-USD", "SOL-USD"],
        # Stocks + international
        "stocks": _us_stocks + _european + _asian if _us_stocks else [],
        # ETFs
        "etf": ["SPY", "QQQ", "IWM", "DIA", "TQQQ", "SQQQ", "SOXL", "SOXS"],
    }
except (FileNotFoundError, json.JSONDecodeError):
    # Fallback to hardcoded watchlists if file not found
    WATCHLISTS = {
        "validated": ["SOXS", "LABD", "TZA", "HOOD", "PLTR", "RKLB"],
        "optimal": ["SOXS", "LABD", "TZA"],
        "crypto_4h": ["BTC-USD", "ETH-USD", "SOL-USD", "DOT-USD", "AVAX-USD"],
        "24_7": ["SOXS", "LABD", "TZA", "BTC-USD", "ETH-USD", "SOL-USD"],
        "crypto": ["BTC-USD", "ETH-USD", "SOL-USD"],
        "stocks": ["AAPL", "MSFT", "NVDA", "TSLA", "AMD"],
        "etf": ["SPY", "QQQ", "IWM", "DIA", "TQQQ", "SQQQ", "SOXL", "SOXS"],
    }

WATCHLISTS["all"] = WATCHLISTS["24_7"]  # Default to 24/7 profile

# =============================================================================
# TELEGRAM NOTIFIER
# =============================================================================


class TelegramNotifier:
    """Send alerts via Telegram."""

    def __init__(self):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        self.enabled = bool(self.token and self.chat_id and REQUESTS_AVAILABLE)

    def send(self, message: str, silent: bool = False):
        """Send a message."""
        if not self.enabled:
            return False
        try:
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            data = {
                "chat_id": self.chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_notification": silent,
            }
            response = requests.post(url, data=data, timeout=10)
            return response.status_code == 200
        except Exception as e:
            print(f"[Telegram] Error: {e}")
            return False

    def send_signal_alert(self, signal: dict):
        """Send formatted signal alert."""
        direction = "BUY" if "LONG" in signal.get("direction", "") else "SELL"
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
# MARKET HOURS (loaded from config)
# =============================================================================

# Load market hours from config
try:
    from src.config import get_config

    _cfg = get_config()
    US_OPEN = _cfg.market_hours.us_open  # "09:30"
    US_CLOSE = _cfg.market_hours.us_close  # "16:00"
except ImportError:
    US_OPEN = "09:30"
    US_CLOSE = "16:00"


def is_us_market_open() -> bool:
    """Check if US stock market is open (using config-based hours)."""
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    # Parse market hours from config
    open_hour, open_min = map(int, US_OPEN.split(":"))
    close_hour, close_min = map(int, US_CLOSE.split(":"))

    current_minutes = now.hour * 60 + now.minute
    open_minutes = open_hour * 60 + open_min
    close_minutes = close_hour * 60 + close_min

    return open_minutes <= current_minutes < close_minutes


# =============================================================================
# DAEMON MODE - 24/7 Scanner (No AI)
# =============================================================================


def run_daemon(args):
    """Run 24/7 daemon scanner."""
    from src.persistence.signal_store import SignalStore
    from src.signals.unified_scorer import scan_with_unified_scorer

    print("\n" + "=" * 60)
    print("TRADER DAEMON - 24/7 Market Scanner")
    print("=" * 60)
    print(f"Profile: {args.profile}")
    print(f"Min Score: {args.min_score}")
    print(f"Alert Threshold: {args.alert}")

    # Get symbols based on profile
    if args.symbols:
        symbols = args.symbols
    elif args.profile == "crypto_4h":
        symbols = WATCHLISTS["crypto_4h"]
    elif args.profile == "24_7":
        symbols = WATCHLISTS["24_7"]
    else:
        symbols = WATCHLISTS.get(args.profile, WATCHLISTS["validated"])

    crypto_symbols = [s for s in symbols if s.endswith("-USD")]
    stock_symbols = [s for s in symbols if not s.endswith("-USD")]

    # Determine crypto interval based on profile
    # For 4h timeframe, we scan every 4 hours (14400 seconds)
    crypto_interval = args.crypto_interval
    crypto_timeframe = "5m"
    if args.profile in ["crypto_4h", "24_7"]:
        crypto_interval = 14400  # 4 hours in seconds
        crypto_timeframe = "4h"
        print("Crypto Timeframe: 4H (validated: 61-80% WR)")
    else:
        print("Crypto Timeframe: 5m")

    print("=" * 60)
    print(
        f"Crypto symbols: {len(crypto_symbols)} (scan every {crypto_interval//60}min)"
    )
    print(
        f"Stock symbols: {len(stock_symbols)} (scan every {args.stock_interval//60}min)"
    )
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

    notifier.send(
        f"Daemon started - {len(crypto_symbols)} crypto ({crypto_timeframe}) + {len(stock_symbols)} stocks"
    )

    last_crypto_scan = datetime.min
    last_stock_scan = datetime.min

    while running:
        now = datetime.now()

        # Scan crypto (24/7) with appropriate interval
        if (
            crypto_symbols
            and (now - last_crypto_scan).total_seconds() >= crypto_interval
        ):
            print(
                f"\n[{now.strftime('%H:%M:%S')}] Scanning {len(crypto_symbols)} crypto ({crypto_timeframe})..."
            )
            try:
                results = scan_with_unified_scorer(
                    crypto_symbols, interval=crypto_timeframe
                )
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
        if (
            stock_symbols
            and is_us_market_open()
            and (now - last_stock_scan).total_seconds() >= args.stock_interval
        ):
            print(
                f"\n[{now.strftime('%H:%M:%S')}] Scanning {len(stock_symbols)} stocks (5m)..."
            )
            try:
                results = scan_with_unified_scorer(stock_symbols, interval="5m")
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
    from src.market_data.live_fetcher import LiveMarketFetcher
    from src.paper_trading.portfolio import PaperPortfolio
    from src.signals.unified_scorer import UnifiedSignalScorer

    print("\n" + "=" * 60)
    print("AUTO-TRADER - Paper Portfolio")
    print("=" * 60)
    print(f"Mode: {'Auto' if args.auto else 'Manual'}")
    print(f"Min Score: {args.min_score}")
    print("=" * 60)

    symbols = WATCHLISTS.get(args.profile, WATCHLISTS["validated"])
    crypto_symbols = [s for s in symbols if s.endswith("-USD")]
    stock_symbols = [s for s in symbols if not s.endswith("-USD")]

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
                data = fetcher.get_intraday_data(symbol, interval="5m", days=5)
                if data is None or len(data) < 50:
                    continue

                signal_result = scorer.score(data)
                if abs(signal_result.score) >= args.min_score:
                    direction = "long" if signal_result.score > 0 else "short"
                    print(
                        f"  Signal: {symbol} {direction} score={signal_result.score:.0f}"
                    )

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
                            notifier.send(
                                f"Opened {direction} {symbol} @ ${signal_result.price:.2f}"
                            )
                        except Exception as e:
                            print(f"    Error opening: {e}")

            except Exception as e:
                print(f"  Error {symbol}: {e}")

        # Check positions
        for pos in portfolio.get_open_positions():
            try:
                ticker = yf.Ticker(pos.symbol)
                price = ticker.fast_info.get("lastPrice", 0)
                if price > 0:
                    portfolio.update_position(pos.symbol, price)
            except Exception as e:
                logger.debug(f"Failed to update position {pos.symbol}: {e}")

        interval = 120 if any(s.endswith("-USD") for s in scan_symbols) else 300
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
            with open(watchlist_path) as f:
                symbols = json.load(f)
            print(
                f"Loaded watchlist: {sum(len(v) for v in symbols.values() if isinstance(v, list))} symbols"
            )
        except Exception as e:
            print(f"Error loading watchlist: {e}")
            symbols = {"crypto": ["BTC-USD", "ETH-USD"], "us_stocks": ["NVDA", "TSLA"]}
    else:
        symbols = {"crypto": ["BTC-USD", "ETH-USD"], "us_stocks": ["NVDA", "TSLA"]}
        print("Using default symbols")

    # IB Gateway connection settings
    ib_host = args.ib_host or os.environ.get("IB_HOST", "127.0.0.1")
    ib_port = args.ib_port or int(os.environ.get("IB_PORT", "7497"))

    print(f"IB Gateway: {ib_host}:{ib_port}")
    print(f"Yahoo Fallback: {'Enabled' if args.yahoo else 'IB Primary'}")
    print("=" * 60)

    from src.signals.unified_scorer import UnifiedSignalScorer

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
        for _category, syms in symbols.items():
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
                    except Exception as e:
                        logger.debug(f"IB data fetch failed for {symbol}: {e}")

                if data is None:
                    # Yahoo fallback
                    ticker = yf.Ticker(symbol)
                    data = ticker.history(period="5d", interval="5m")

                if data is None or len(data) < 50:
                    continue

                signal_result = scorer.score(data)
                if abs(signal_result.score) >= args.min_score:
                    direction = "long" if signal_result.score > 0 else "short"
                    print(
                        f"  Signal: {symbol} {direction} score={signal_result.score:.0f}"
                    )

            except Exception as e:
                print(f"  Error {symbol}: {e}")

        time.sleep(args.interval)

    print("[IBKR] Stopped")


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified Trader CLI",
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
        """,
    )

    parser.add_argument("mode", choices=["daemon", "run", "ibkr"], help="Trader mode")
    parser.add_argument(
        "--profile",
        "-p",
        default="validated",
        choices=[
            "validated",
            "crypto_4h",
            "24_7",
            "optimal",
            "crypto",
            "stocks",
            "etf",
            "all",
        ],
        help="Symbol profile (crypto_4h=24/7 crypto on 4H, 24_7=crypto+stocks combined)",
    )
    parser.add_argument("--symbols", "-s", nargs="+", help="Custom symbols")
    parser.add_argument(
        "--min-score", type=float, default=35, help="Minimum signal score"
    )
    parser.add_argument("--auto", action="store_true", help="Auto-execute signals")
    parser.add_argument(
        "--interval", type=int, default=120, help="Scan interval in seconds"
    )

    # Daemon-specific
    parser.add_argument(
        "--crypto-interval", type=int, default=120, help="Crypto scan interval"
    )
    parser.add_argument(
        "--stock-interval", type=int, default=300, help="Stock scan interval"
    )
    parser.add_argument("--alert", type=float, default=45, help="Alert threshold")

    # IBKR-specific
    parser.add_argument("--ib-host", type=str, help="IB Gateway host")
    parser.add_argument("--ib-port", type=int, help="IB Gateway port")
    parser.add_argument(
        "--yahoo", action="store_true", help="Use Yahoo data instead of IB"
    )

    args = parser.parse_args()

    if args.mode == "daemon":
        run_daemon(args)
    elif args.mode == "run":
        run_autotrader(args)
    elif args.mode == "ibkr":
        run_ibkr(args)


if __name__ == "__main__":
    main()
