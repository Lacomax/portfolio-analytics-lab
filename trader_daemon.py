#!/usr/bin/env python3
"""
Trader Daemon - 24/7 Market Scanner WITHOUT AI
===============================================
Runs continuously scanning for trading opportunities.
Stores signals in SQLite for later review with Claude Code.
Sends Telegram alerts for strong signals.

NO API COSTS - Pure Python, Yahoo Finance data only.

Usage:
    python trader_daemon.py                    # Run with defaults
    python trader_daemon.py --profile crypto   # Crypto 24/7
    python trader_daemon.py --profile stocks   # US stocks only
    python trader_daemon.py --profile all      # Everything
    python trader_daemon.py --symbols SPY BTC-USD  # Custom symbols

Profiles:
    stocks  - US stocks during market hours (9:30-16:00 ET)
    crypto  - Crypto 24/7 (BTC, ETH, SOL, etc.)
    etf     - Major ETFs (SPY, QQQ, leveraged)
    all     - All of the above with smart scheduling
"""

import argparse
import signal
import sys
import time
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Optional
import json

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not installed, use system env vars

sys.path.insert(0, str(Path(__file__).parent))

from src.signals.unified_scorer import scan_with_unified_scorer
from src.persistence.signal_store import SignalStore

# Try to import telegram, but don't fail if not available
try:
    import requests
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False


# ============================================================================
# WATCHLISTS - Customize these based on your preferences
# ============================================================================
# UPDATED 2026-01-03: Only validated symbols profitable after 0.12% costs

WATCHLISTS = {
    # VALIDATED SYMBOLS - profitable after transaction costs (12 total)
    'validated': [
        # Quantum Computing (5 symbols - best alpha)
        'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',
        # BTC Miners (2 symbols)
        'BITF', 'RIOT',
        # Lidar (1 symbol - exceptional alpha)
        'LAZR',
        # Clean Energy (1 symbol)
        'FCEL',
        # High-Volatility Crashers (3 symbols - NEW!)
        'WKHS', 'LCID', 'OPEN',
    ],
    # OPTIMAL PORTFOLIO - 3-4 low-correlation symbols
    'optimal': [
        'IONQ', 'RGTI', 'BITF', 'LAZR',  # High PF, diverse sectors
    ],
    # RESEARCH ONLY - these are unprofitable after costs!
    'stocks': [
        'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'TSLA', 'META',
        'AMD', 'NFLX', 'CRM', 'ORCL', 'ADBE', 'INTC',
    ],
    'crypto': [
        'BTC-USD', 'ETH-USD', 'SOL-USD', 'ADA-USD', 'DOT-USD',
        'AVAX-USD', 'LINK-USD', 'ATOM-USD', 'XRP-USD',
        'DOGE-USD', 'SHIB-USD', 'LTC-USD', 'AAVE-USD',
    ],
    'etf': [
        'SPY', 'QQQ', 'IWM', 'DIA',  # Index ETFs
        'TQQQ', 'SQQQ', 'SOXL', 'SOXS',  # Leveraged
        'XLF', 'XLE', 'XLK', 'XLV',  # Sectors
    ],
}

# Load validated symbols from JSON (includes 4H crypto, EU, Asia, Emerging)
def _load_validated_from_json():
    """Load validated symbols from watchlist JSON file."""
    watchlist_path = Path(__file__).parent / "data" / "validated_watchlist.json"
    try:
        with open(watchlist_path, 'r') as f:
            data = json.load(f)
            # US stocks validated on 5m
            symbols = list(data.get('validated', []))
            # Crypto validated on 4H (61-80% WR)
            symbols.extend(data.get('validated_4h', []))
            # European stocks validated on 4H
            symbols.extend(data.get('validated_europe_4h', []))
            # Asian stocks validated on 1H
            symbols.extend(data.get('validated_asia_1h', []))
            # Emerging market ADRs validated on 1H
            symbols.extend(data.get('validated_emerging_1h', []))
            return symbols
    except (FileNotFoundError, json.JSONDecodeError):
        return WATCHLISTS['validated']

# 'all' now includes both validated stocks AND validated 4H crypto
WATCHLISTS['all'] = _load_validated_from_json()

# For research, use 'research' profile
WATCHLISTS['research'] = (
    WATCHLISTS['validated'] +
    WATCHLISTS['stocks'] +
    WATCHLISTS['crypto'] +
    WATCHLISTS['etf']
)


# ============================================================================
# MARKET HOURS
# ============================================================================

def is_us_market_open() -> bool:
    """Check if US stock market is open."""
    now = datetime.now()
    weekday = now.weekday()

    # Closed on weekends
    if weekday >= 5:
        return False

    # Market hours: 9:30 AM - 4:00 PM ET
    # Adjust for your timezone if needed
    hour = now.hour
    minute = now.minute

    # Assuming system is in ET timezone
    if hour < 9 or hour >= 16:
        return False
    if hour == 9 and minute < 30:
        return False

    return True


def get_next_market_open() -> datetime:
    """Get next market open time."""
    now = datetime.now()
    next_open = now.replace(hour=9, minute=30, second=0, microsecond=0)

    if now >= next_open:
        next_open += timedelta(days=1)

    # Skip weekends
    while next_open.weekday() >= 5:
        next_open += timedelta(days=1)

    return next_open


# ============================================================================
# TELEGRAM NOTIFICATIONS
# ============================================================================

class TelegramNotifier:
    """Send alerts via Telegram."""

    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        self.enabled = bool(self.token and self.chat_id and TELEGRAM_AVAILABLE)

        if self.enabled:
            print(f"[Telegram] Notifications enabled")
        else:
            print(f"[Telegram] Disabled (set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)")

    def send(self, message: str, silent: bool = False):
        """Send a message."""
        if not self.enabled:
            return

        try:
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            data = {
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML',
                'disable_notification': silent
            }
            requests.post(url, data=data, timeout=10)
        except Exception as e:
            print(f"[Telegram] Error: {e}")

    def send_signal_alert(self, signal: Dict):
        """Send formatted signal alert."""
        direction_emoji = "BUY" if 'LONG' in signal.get('direction', '') else "SELL"

        msg = (
            f"<b>{direction_emoji} SIGNAL: {signal['symbol']}</b>\n\n"
            f"Score: {signal['score']:.0f}/100\n"
            f"Quality: {signal['entry_quality']}\n"
            f"Confidence: {signal['confidence']*100:.0f}%\n\n"
            f"Entry: ${signal['price']:.2f}\n"
            f"Stop: ${signal['stop_loss']:.2f}\n"
            f"Target: ${signal['target']:.2f}\n"
            f"R:R: {signal['risk_reward']:.1f}x\n\n"
            f"<i>{signal.get('recommendation', '')}</i>"
        )
        self.send(msg)


# ============================================================================
# DAEMON CORE
# ============================================================================

class TraderDaemon:
    """
    24/7 Market Scanner Daemon.

    Scans markets continuously without using AI.
    Stores signals for later review with Claude Code.
    """

    def __init__(
        self,
        profile: str = 'validated',  # Default to validated symbols
        symbols: List[str] = None,
        min_score: float = 35,  # OPTIMIZED: 35 beats 40 (see OPTIMIZATION_REPORT.md)
        interval_stocks: int = 300,  # 5 min
        interval_crypto: int = 120,  # 2 min
        alert_threshold: float = 45,  # OPTIMIZED: lower threshold for alerts
    ):
        self.profile = profile
        self.min_score = min_score
        self.interval_stocks = interval_stocks
        self.interval_crypto = interval_crypto
        self.alert_threshold = alert_threshold

        # Determine symbols
        if symbols:
            self.symbols = symbols
        else:
            self.symbols = WATCHLISTS.get(profile, WATCHLISTS['all'])

        # Separate crypto and stocks for different scan intervals
        self.crypto_symbols = [s for s in self.symbols if s.endswith('-USD')]
        self.stock_symbols = [s for s in self.symbols if not s.endswith('-USD')]

        # Initialize components
        self.store = SignalStore()
        self.telegram = TelegramNotifier()

        # State
        self.running = False
        self.scan_count = 0
        self.signal_count = 0
        self.last_signals: Dict[str, float] = {}  # Track last signal per symbol

        # Signal handling
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

    def _handle_shutdown(self, signum, frame):
        """Handle shutdown gracefully."""
        print("\n[Daemon] Shutdown requested...")
        self.running = False

    def _should_scan_stocks(self) -> bool:
        """Check if we should scan stocks now."""
        if self.profile == 'crypto':
            return False
        return is_us_market_open()

    def _format_signal_console(self, sig: Dict) -> str:
        """Format signal for console output."""
        direction = "LONG" if 'LONG' in sig['direction'] else "SHORT"
        return (
            f"  [{sig['symbol']:8}] {direction:5} | "
            f"Score: {sig['score']:+6.1f} | "
            f"Quality: {sig['entry_quality']:9} | "
            f"Entry: ${sig['price']:8.2f} | "
            f"R:R: {sig['risk_reward']:.1f}x"
        )

    def _scan_symbols(self, symbols: List[str], label: str, interval: str = '5m') -> List[Dict]:
        """Scan a set of symbols and store signals.

        Args:
            symbols: List of symbols to scan
            label: Label for logging (e.g., 'crypto', 'stocks')
            interval: Timeframe interval ('5m' for stocks, '4h' for crypto)
        """
        if not symbols:
            return []

        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] Scanning {len(symbols)} {label} ({interval})...", end=" ", flush=True)

        try:
            results = scan_with_unified_scorer(symbols, min_score=self.min_score, interval=interval)

            new_signals = []
            for sig in results:
                # Check if signal changed significantly
                last_score = self.last_signals.get(sig.symbol, 0)
                score_changed = (
                    abs(sig.score - last_score) > 15 or
                    (sig.score > 0) != (last_score > 0)
                )

                if score_changed and sig.entry_quality in ['EXCELLENT', 'GOOD']:
                    # Store in database
                    signal_dict = {
                        'symbol': sig.symbol,
                        'timestamp': sig.timestamp,
                        'score': sig.score,
                        'direction': sig.direction,
                        'confidence': sig.confidence,
                        'entry_quality': sig.entry_quality,
                        'price': sig.price,
                        'stop_loss': sig.stop_loss,
                        'target': sig.target,
                        'risk_reward': sig.risk_reward,
                        'recommendation': sig.recommendation,
                    }

                    self.store.save_signal(sig)
                    new_signals.append(signal_dict)
                    self.signal_count += 1

                    # Send telegram for strong signals
                    if abs(sig.score) >= self.alert_threshold:
                        self.telegram.send_signal_alert(signal_dict)

                self.last_signals[sig.symbol] = sig.score

            print(f"{len(new_signals)} new signals")

            # Print new signals
            for sig in new_signals:
                print(self._format_signal_console(sig))

            return new_signals

        except Exception as e:
            print(f"Error: {e}")
            self.store.update_daemon_status(
                is_running=True,
                scan_count=self.scan_count,
                signal_count=self.signal_count,
                error=True
            )
            return []

    def run(self):
        """Main daemon loop."""
        self.running = True

        print("\n" + "=" * 70)
        print("TRADER DAEMON - 24/7 Market Scanner (NO AI)")
        print("=" * 70)
        print(f"Profile:        {self.profile}")
        print(f"Stock symbols:  {len(self.stock_symbols)}")
        print(f"Crypto symbols: {len(self.crypto_symbols)}")
        print(f"Min score:      {self.min_score}")
        print(f"Alert threshold: {self.alert_threshold}")
        print(f"Stock interval: {self.interval_stocks}s")
        print(f"Crypto interval: {self.interval_crypto}s")
        print(f"Database:       {self.store.db_path}")
        print("=" * 70)
        print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("Press Ctrl+C to stop\n")

        # Update daemon status
        self.store.update_daemon_status(
            is_running=True,
            symbols=self.symbols,
            config={
                'profile': self.profile,
                'min_score': self.min_score,
                'alert_threshold': self.alert_threshold,
                'interval_stocks': self.interval_stocks,
                'interval_crypto': self.interval_crypto,
            }
        )

        # Startup notification
        self.telegram.send(
            f"Trader Daemon started\n"
            f"Profile: {self.profile}\n"
            f"Symbols: {len(self.symbols)}",
            silent=True
        )

        last_crypto_scan = 0
        last_stock_scan = 0

        try:
            while self.running:
                now = time.time()

                # Scan crypto (24/7)
                if self.crypto_symbols and (now - last_crypto_scan) >= self.interval_crypto:
                    self.scan_count += 1
                    self._scan_symbols(self.crypto_symbols, "crypto", interval="4h")
                    last_crypto_scan = now

                    self.store.update_daemon_status(
                        is_running=True,
                        scan_count=self.scan_count,
                        signal_count=self.signal_count
                    )

                # Scan stocks (market hours only)
                if self.stock_symbols and (now - last_stock_scan) >= self.interval_stocks:
                    if self._should_scan_stocks():
                        self.scan_count += 1
                        self._scan_symbols(self.stock_symbols, "stocks", interval="5m")
                        last_stock_scan = now
                    else:
                        # Log that market is closed
                        if int(now) % 3600 < 60:  # Every hour
                            next_open = get_next_market_open()
                            print(f"[Market] Closed. Next open: {next_open.strftime('%Y-%m-%d %H:%M')}")

                # Cleanup old signals periodically
                if self.scan_count % 100 == 0:
                    self.store.expire_old_signals(hours=48)

                # Sleep a bit
                time.sleep(10)

        except Exception as e:
            print(f"\n[Daemon] Error: {e}")
            self.telegram.send(f"Daemon error: {e}")

        finally:
            # Shutdown
            self.store.update_daemon_status(is_running=False)
            self.telegram.send(
                f"Trader Daemon stopped\n"
                f"Scans: {self.scan_count}\n"
                f"Signals: {self.signal_count}",
                silent=True
            )
            print(f"\n[Daemon] Stopped. Total scans: {self.scan_count}, Total signals: {self.signal_count}")


# ============================================================================
# CLI
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="24/7 Market Scanner Daemon - NO AI REQUIRED",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Profiles:
  stocks  - US stocks during market hours only
  crypto  - Cryptocurrencies 24/7
  etf     - Major ETFs and leveraged ETFs
  inverse - Inverse ETFs for hedging
  all     - All of the above (smart scheduling)

Examples:
  python trader_daemon.py                       # Default (all)
  python trader_daemon.py --profile crypto      # Crypto only
  python trader_daemon.py --symbols SPY BTC-USD # Custom symbols
  python trader_daemon.py --min-score 50        # Higher threshold

Environment variables for Telegram:
  TELEGRAM_BOT_TOKEN - Your bot token
  TELEGRAM_CHAT_ID   - Your chat ID

Review signals later with:
  python review_signals.py              # See pending signals
  python review_signals.py --stats      # Performance stats
        """
    )

    parser.add_argument(
        '--profile', '-p',
        choices=['stocks', 'crypto', 'etf', 'inverse', 'all'],
        default='all',
        help='Watchlist profile (default: all)'
    )

    parser.add_argument(
        '--symbols', '-s',
        nargs='+',
        help='Custom symbols to scan'
    )

    parser.add_argument(
        '--min-score', '-m',
        type=float,
        default=40,
        help='Minimum score to store (default: 40)'
    )

    parser.add_argument(
        '--alert-threshold', '-a',
        type=float,
        default=50,
        help='Minimum score for Telegram alert (default: 50)'
    )

    parser.add_argument(
        '--interval-stocks',
        type=int,
        default=300,
        help='Scan interval for stocks in seconds (default: 300)'
    )

    parser.add_argument(
        '--interval-crypto',
        type=int,
        default=120,
        help='Scan interval for crypto in seconds (default: 120)'
    )

    args = parser.parse_args()

    daemon = TraderDaemon(
        profile=args.profile,
        symbols=args.symbols,
        min_score=args.min_score,
        alert_threshold=args.alert_threshold,
        interval_stocks=args.interval_stocks,
        interval_crypto=args.interval_crypto,
    )

    daemon.run()


if __name__ == "__main__":
    main()
