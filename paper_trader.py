#!/usr/bin/env python3
"""
Paper Trader - Automatic Signal Execution Simulator
====================================================
Automatically executes signals from the daemon in a virtual portfolio.
Tracks performance without risking real money.

Usage:
    python paper_trader.py                    # Run with daemon signals
    python paper_trader.py --capital 25000    # Start with $25k
    python paper_trader.py --auto             # Auto-execute all signals
    python paper_trader.py --status           # Show portfolio status
    python paper_trader.py --history          # Show trade history
    python paper_trader.py --reset            # Reset portfolio

Modes:
    manual  - Review each signal before executing (default)
    auto    - Automatically execute all qualifying signals
    monitor - Just monitor positions, don't open new ones
"""

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not installed, use system env vars

sys.path.insert(0, str(Path(__file__).parent))

from src.paper_trading.portfolio import PaperPortfolio, Position, PortfolioStats
from src.persistence.signal_store import SignalStore
import json

# Try to import yfinance for price updates
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

# Try to import requests for Telegram
try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

# European symbols (use 4H timeframe)
EUROPEAN_SYMBOLS = {
    'HSBA.L', 'BA.L', 'RIO.L', 'BARC.L', 'RR.L', 'LLOY.L',  # UK
    'RWE.DE',  # Germany
    'SAN.MC', 'TEF.MC', 'BBVA.MC', 'IBE.MC',  # Spain
    'BNP.PA',  # France
    'ENEL.MI', 'UCG.MI',  # Italy
}


class TelegramNotifier:
    """Send notifications via Telegram."""

    def __init__(self):
        self.token = os.environ.get('TELEGRAM_BOT_TOKEN')
        self.chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        self.enabled = bool(self.token and self.chat_id and REQUESTS_AVAILABLE)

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
        except Exception:
            pass  # Silent fail for notifications

    def notify_entry(self, symbol: str, direction: str, entry: float, stop: float, target: float, shares: float):
        """Notify of position entry."""
        msg = (
            f"<b>[V1] PAPER TRADE OPENED</b>\n\n"
            f"Symbol: {symbol}\n"
            f"Direction: {direction.upper()}\n"
            f"Entry: ${entry:.2f}\n"
            f"Shares: {shares:.4f}\n"
            f"Stop: ${stop:.2f}\n"
            f"Target: ${target:.2f}"
        )
        self.send(msg)

    def notify_exit(self, symbol: str, reason: str, pnl: float, pnl_pct: float):
        """Notify of position exit."""
        emoji = "WIN" if pnl > 0 else "LOSS"
        msg = (
            f"<b>[V1] PAPER TRADE CLOSED - {emoji}</b>\n\n"
            f"Symbol: {symbol}\n"
            f"Reason: {reason}\n"
            f"P&L: ${pnl:+.2f} ({pnl_pct:+.1f}%)"
        )
        self.send(msg)

    def notify_breakeven(self, symbol: str):
        """Notify when stop moves to breakeven."""
        self.send(f"<b>[V1] BREAKEVEN</b>: {symbol} - Risk eliminated!", silent=True)

    def notify_trailing(self, symbol: str, stop: float):
        """Notify when trailing stop activates."""
        self.send(f"<b>[V1] TRAILING</b>: {symbol} - Stop at ${stop:.2f}", silent=True)

    def notify_daily_summary(self, stats: Dict):
        """Send end-of-day performance summary."""
        # Determine emoji based on daily P&L
        if stats['daily_pnl'] > 100:
            header = "GREAT DAY"
        elif stats['daily_pnl'] > 0:
            header = "GREEN DAY"
        elif stats['daily_pnl'] > -100:
            header = "RED DAY"
        else:
            header = "TOUGH DAY"

        msg = (
            f"<b>DAILY SUMMARY - {header}</b>\n\n"
            f"Equity: ${stats['equity']:,.2f}\n"
            f"Today's P&L: ${stats['daily_pnl']:+,.2f} ({stats['daily_pnl_pct']:+.2f}%)\n"
            f"Total P&L: ${stats['total_pnl']:+,.2f} ({stats['total_pnl_pct']:+.2f}%)\n\n"
            f"Trades Today: {stats['trades_today']}\n"
            f"Wins: {stats['wins_today']} | Losses: {stats['losses_today']}\n\n"
            f"Open Positions: {stats['open_positions']}\n"
            f"Win Rate: {stats['win_rate']:.1f}%\n"
            f"Max Drawdown: {stats['max_drawdown']:.2f}%"
        )

        if stats.get('best_trade'):
            msg += f"\n\nBest Trade: {stats['best_trade']['symbol']} ${stats['best_trade']['pnl']:+.2f}"
        if stats.get('worst_trade'):
            msg += f"\nWorst Trade: {stats['worst_trade']['symbol']} ${stats['worst_trade']['pnl']:+.2f}"

        self.send(msg)


class PaperTrader:
    """
    Paper trading engine that executes signals from the daemon.

    Simulates real trading to validate strategy performance.
    """

    def __init__(
        self,
        initial_capital: float = 10000.0,
        min_score: float = 45,
        min_quality: List[str] = None,
        auto_execute: bool = False,
        max_positions: int = 6,  # Total max (fallback)
        max_crypto_positions: int = 3,  # Max 3 crypto positions
        max_stock_positions: int = 3,  # Max 3 US stock positions
        max_european_positions: int = 3,  # Max 3 European stock positions
        max_drawdown: float = 20.0,  # Circuit breaker at 20% drawdown (realistic for crypto)
        use_validated_only: bool = True  # Only trade validated symbols
    ):
        self.min_score = min_score
        self.min_quality = min_quality or ['EXCELLENT', 'GOOD']
        self.auto_execute = auto_execute
        self.max_drawdown = max_drawdown
        self.max_crypto_positions = max_crypto_positions
        self.max_stock_positions = max_stock_positions
        self.max_european_positions = max_european_positions
        self.use_validated_only = use_validated_only
        self.trading_halted = False
        self.halt_reason = ""

        self.portfolio = PaperPortfolio(
            initial_capital=initial_capital,
            max_positions=max_positions  # Total cap
        )
        self.signal_store = SignalStore()
        self.telegram = TelegramNotifier()

        # Track which signals we've processed
        self.processed_signals: set = set()

        # Load validated symbols
        self.validated_symbols = self._load_validated_symbols()

        if self.telegram.enabled:
            print("[Telegram] Notifications enabled")

        if self.use_validated_only:
            print(f"[Filter] Only trading {len(self.validated_symbols)} validated symbols")

    def _load_validated_symbols(self) -> set:
        """Load the list of validated symbols from watchlist file.

        Includes:
        - US stocks (5m): 55-68% win rate
        - Crypto (4H): 61-80% win rate (NOT 5m which was 31%!)
        - European stocks (4H): 53-79% win rate
        - Asian stocks (1H): 63-94% win rate
        - Emerging ADRs (1H): 78% win rate
        """
        watchlist_path = Path(__file__).parent / "data" / "validated_watchlist.json"
        try:
            with open(watchlist_path, 'r') as f:
                data = json.load(f)
                # US stocks validated on 5m
                symbols = set(data.get('validated', []))
                # Crypto validated on 4H (61-80% WR)
                symbols.update(data.get('validated_4h', []))
                # European stocks validated on 4H (53-79% WR)
                symbols.update(data.get('validated_europe_4h', []))
                # Asian stocks validated on 1H (63-94% WR)
                symbols.update(data.get('validated_asia_1h', []))
                # Emerging market ADRs validated on 1H
                symbols.update(data.get('validated_emerging_1h', []))
                return symbols
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"[Warning] Could not load validated watchlist: {e}")
            return set()

    def _is_crypto(self, symbol: str) -> bool:
        """Check if symbol is a cryptocurrency (ends with -USD)."""
        return symbol.endswith('-USD')

    def _is_european(self, symbol: str) -> bool:
        """Check if symbol is a European stock."""
        return symbol in EUROPEAN_SYMBOLS

    def _count_positions_by_type(self) -> tuple[int, int, int]:
        """Count open crypto, European, and US stock positions.

        Returns:
            (crypto_count, european_count, us_stock_count)
        """
        positions = self.portfolio.get_open_positions()
        crypto_count = sum(1 for p in positions if self._is_crypto(p.symbol))
        european_count = sum(1 for p in positions if self._is_european(p.symbol))
        us_stock_count = len(positions) - crypto_count - european_count
        return crypto_count, european_count, us_stock_count

    def _can_open_position(self, symbol: str) -> tuple[bool, str]:
        """Check if we can open a new position for this symbol.

        Enforces separate limits for crypto (3), European (3), and US stocks (3).

        Returns:
            (can_open, reason)
        """
        crypto_count, european_count, us_stock_count = self._count_positions_by_type()

        if self._is_crypto(symbol):
            if crypto_count >= self.max_crypto_positions:
                return False, f"Max crypto positions ({self.max_crypto_positions}) reached"
        elif self._is_european(symbol):
            if european_count >= self.max_european_positions:
                return False, f"Max European positions ({self.max_european_positions}) reached"
        else:
            if us_stock_count >= self.max_stock_positions:
                return False, f"Max US stock positions ({self.max_stock_positions}) reached"

        return True, ""

    def _check_circuit_breaker(self) -> bool:
        """Check if trading should be halted due to drawdown."""
        state = self.portfolio.get_state()
        current_drawdown = state.get('max_drawdown', 0)

        if current_drawdown >= self.max_drawdown:
            if not self.trading_halted:
                self.trading_halted = True
                self.halt_reason = f"Max drawdown exceeded ({current_drawdown:.1f}% >= {self.max_drawdown}%)"
                msg = f"CIRCUIT BREAKER TRIGGERED: {self.halt_reason}"
                print(f"\n[HALT] {msg}")
                self.telegram.send(f"<b>TRADING HALTED</b>\n\n{self.halt_reason}")
            return True
        return False

    def get_current_prices(self, symbols: List[str]) -> Dict[str, float]:
        """Get current prices for symbols."""
        if not YFINANCE_AVAILABLE:
            return {}

        prices = {}
        try:
            for symbol in symbols:
                ticker = yf.Ticker(symbol)
                data = ticker.history(period="1d")
                if not data.empty:
                    prices[symbol] = data['Close'].iloc[-1]
        except Exception as e:
            print(f"Error fetching prices: {e}")

        return prices

    def get_pending_signals(self) -> List[Dict]:
        """Get signals that haven't been processed yet."""
        # Check circuit breaker first
        if self._check_circuit_breaker():
            return []  # No new signals if trading halted

        signals = self.signal_store.get_actionable_signals(self.min_score)

        # Filter by quality
        signals = [s for s in signals if s['entry_quality'] in self.min_quality]

        # Filter by validated symbols (CRITICAL: only trade backtested symbols)
        if self.use_validated_only and self.validated_symbols:
            original_count = len(signals)
            signals = [s for s in signals if s['symbol'] in self.validated_symbols]
            filtered_count = original_count - len(signals)
            if filtered_count > 0:
                print(f"  [Filter] Skipped {filtered_count} signals from unvalidated symbols")

        # Filter already processed
        signals = [s for s in signals if s['id'] not in self.processed_signals]

        return signals

    def execute_signal(self, signal: Dict) -> Optional[Position]:
        """Execute a signal as a paper trade."""
        symbol = signal['symbol']

        # Check position limits by type (crypto vs stocks)
        can_open, reason = self._can_open_position(symbol)
        if not can_open:
            print(f"  [SKIP] {symbol}: {reason}")
            self.processed_signals.add(signal['id'])
            self.signal_store.update_status(signal['id'], 'skipped', reason)
            return None

        direction = 'long' if 'LONG' in signal['direction'] else 'short'

        position = self.portfolio.open_position(
            symbol=symbol,
            direction=direction,
            entry_price=signal['price'],
            stop_loss=signal['stop_loss'],
            target=signal['target'],
            signal_id=signal['id'],
            notes=f"Score: {signal['score']:.1f}, Quality: {signal['entry_quality']}"
        )

        if position:
            self.processed_signals.add(signal['id'])
            # Mark signal as traded in signal store
            self.signal_store.update_status(signal['id'], 'traded', 'Paper trade executed')
            # Send Telegram notification
            self.telegram.notify_entry(
                symbol=symbol,
                direction=direction,
                entry=position.entry_price,
                stop=position.stop_loss,
                target=position.target,
                shares=position.shares
            )

        return position

    def update_positions(self, pending_signals: List[Dict] = None) -> tuple[List[tuple], List[Dict]]:
        """Update position prices and check stops/targets.

        Args:
            pending_signals: List of pending signals to check before closing.
                            If there's a signal to reopen in same direction,
                            skip closing to avoid double commissions.
        """
        positions = self.portfolio.get_open_positions()
        if not positions:
            return [], []

        symbols = [p.symbol for p in positions]
        prices = self.get_current_prices(symbols)

        if not prices:
            return [], []

        return self.portfolio.update_position_prices(prices, pending_signals=pending_signals or [])

    def run_interactive(self):
        """Run in interactive mode - prompt for each signal."""
        print("\n" + "=" * 70)
        print("PAPER TRADER - Interactive Mode")
        print("=" * 70)

        # Show current state
        self.show_status()

        # Get pending signals
        signals = self.get_pending_signals()

        if not signals:
            print("\nNo pending signals to review.")
            return

        print(f"\n{len(signals)} pending signals:\n")

        for signal in signals:
            self.show_signal(signal)

            response = input("\nExecute this trade? [y/n/q]: ").lower().strip()

            if response == 'q':
                break
            elif response == 'y':
                position = self.execute_signal(signal)
                if position:
                    print(f"  EXECUTED: {position.shares:.2f} shares @ ${position.entry_price:.2f}")
                else:
                    print("  FAILED: Could not execute trade")
            else:
                self.processed_signals.add(signal['id'])
                self.signal_store.update_status(signal['id'], 'skipped', 'Paper trade skipped')
                print("  SKIPPED")

        # Update positions
        print("\nUpdating position prices...")
        closed, alerts = self.update_positions()

        # Show alerts and send Telegram notifications
        for alert in alerts:
            alert_type = alert['type']
            if alert_type == 'BREAKEVEN':
                print(f"  [BREAKEVEN] {alert['symbol']}: {alert['message']}")
                self.telegram.notify_breakeven(alert['symbol'])
            elif alert_type == 'TRAILING_ACTIVATED':
                print(f"  [TRAILING] {alert['symbol']}: {alert['message']}")
                self.telegram.notify_trailing(alert['symbol'], 0)
            elif alert_type == 'STOP_WARNING':
                print(f"  [WARNING] {alert['symbol']}: {alert['message']}")

        # Show closed positions and send notifications
        for pos, reason, pnl in closed:
            pnl_str = f"+${pnl:.2f}" if pnl > 0 else f"-${abs(pnl):.2f}"
            print(f"  {pos.symbol} {reason}: {pnl_str}")
            pnl_pct = (pnl / (pos.entry_price * pos.shares)) * 100 if pos.shares > 0 else 0
            self.telegram.notify_exit(pos.symbol, reason, pnl, pnl_pct)

        self.show_status()

    def run_auto(self, interval: int = 60, daily_summary_hour: int = 16):
        """Run in automatic mode - execute all qualifying signals."""
        print("\n" + "=" * 70)
        print("PAPER TRADER - Automatic Mode")
        print("=" * 70)
        print(f"Min Score: {self.min_score}")
        print(f"Min Quality: {', '.join(self.min_quality)}")
        print(f"Position Limits: Crypto {self.max_crypto_positions}, Stocks {self.max_stock_positions}")
        print(f"Check Interval: {interval}s")
        print(f"Daily Summary: {daily_summary_hour}:00")
        print(f"Max Drawdown: {self.max_drawdown}%")
        if self.use_validated_only:
            print(f"Validated Symbols: {len(self.validated_symbols)} ({', '.join(sorted(list(self.validated_symbols)[:5]))}...)")
        print("=" * 70)
        print("\nPress Ctrl+C to stop\n")

        self.show_status()
        last_summary_date = None

        consecutive_errors = 0
        max_consecutive_errors = 5

        while True:
            try:
                now = datetime.now()
                timestamp = now.strftime("%H:%M:%S")

                # Check if it's time for daily summary (once per day at specified hour)
                if (now.hour == daily_summary_hour and
                    now.minute < 5 and
                    last_summary_date != now.date()):
                    print(f"\n[{timestamp}] Sending daily summary...")
                    self.send_daily_summary()
                    last_summary_date = now.date()

                # Check for new signals
                signals = self.get_pending_signals()

                if signals:
                    print(f"\n[{timestamp}] Found {len(signals)} new signals")
                    for signal in signals:
                        position = self.execute_signal(signal)
                        if position:
                            direction = "LONG" if position.direction == 'long' else "SHORT"
                            print(f"  EXECUTED: {direction} {position.symbol} - "
                                  f"{position.shares:.2f} shares @ ${position.entry_price:.2f}")

                # Update positions - pass pending signals to avoid closing if same direction signal exists
                closed, alerts = self.update_positions(pending_signals=signals)

                # Show important alerts and send Telegram
                for alert in alerts:
                    alert_type = alert['type']
                    if alert_type == 'BREAKEVEN':
                        print(f"  [BREAKEVEN] {alert['symbol']}: Risk eliminated!")
                        self.telegram.notify_breakeven(alert['symbol'])
                    elif alert_type == 'TRAILING_ACTIVATED':
                        print(f"  [TRAILING] {alert['symbol']}: Locking profits...")
                        self.telegram.notify_trailing(alert['symbol'], 0)
                    elif alert_type == 'STOP_WARNING':
                        print(f"  [WARNING] {alert['symbol']}: Approaching stop!")
                    elif alert_type == 'SKIP_CLOSE_SAME_SIGNAL':
                        print(f"  [HOLD] {alert['symbol']}: Kept open - same direction signal pending")

                # Show closed positions and send Telegram
                for pos, reason, pnl in closed:
                    pnl_str = f"+${pnl:.2f}" if pnl > 0 else f"-${abs(pnl):.2f}"
                    print(f"  CLOSED: {pos.symbol} {reason} - {pnl_str}")
                    pnl_pct = (pnl / (pos.entry_price * pos.shares)) * 100 if pos.shares > 0 else 0
                    self.telegram.notify_exit(pos.symbol, reason, pnl, pnl_pct)

                if closed or alerts:
                    self.show_quick_status()

                # Reset error counter on success
                consecutive_errors = 0
                time.sleep(interval)

            except KeyboardInterrupt:
                print("\n\nStopping...")
                self.show_status()
                break

            except Exception as e:
                consecutive_errors += 1
                print(f"\n[ERROR] {timestamp} - {type(e).__name__}: {e}")

                if consecutive_errors >= max_consecutive_errors:
                    print(f"[FATAL] {consecutive_errors} consecutive errors - stopping")
                    self.telegram.send(f"PAPER TRADER STOPPED\n{consecutive_errors} consecutive errors\nLast: {e}")
                    break

                # Exponential backoff: 30s, 60s, 120s, 240s, 480s
                wait_time = min(30 * (2 ** (consecutive_errors - 1)), 600)
                print(f"[RETRY] Waiting {wait_time}s before retry ({consecutive_errors}/{max_consecutive_errors})...")
                time.sleep(wait_time)

    def show_signal(self, signal: Dict):
        """Display a signal for review."""
        direction = "LONG" if 'LONG' in signal['direction'] else "SHORT"
        print(f"\n  Signal #{signal['id']}: {signal['symbol']}")
        print(f"  Direction:  {direction}")
        print(f"  Score:      {signal['score']:.1f}/100")
        print(f"  Quality:    {signal['entry_quality']}")
        print(f"  Entry:      ${signal['price']:.2f}")
        print(f"  Stop:       ${signal['stop_loss']:.2f}")
        print(f"  Target:     ${signal['target']:.2f}")
        print(f"  R:R:        {signal['risk_reward']:.1f}x")

    def show_status(self):
        """Show full portfolio status with live prices."""
        state = self.portfolio.get_state()
        positions = self.portfolio.get_open_positions()
        stats = self.portfolio.get_stats()

        # Fetch live prices for open positions
        live_prices = {}
        if positions:
            symbols = [p.symbol for p in positions]
            live_prices = self.get_current_prices(symbols)

        print("\n" + "-" * 70)
        print("PORTFOLIO STATUS")
        print("-" * 70)

        # Capital summary with live prices
        equity = self.portfolio.get_equity(live_prices)
        pnl = equity - state['initial_capital']
        pnl_pct = (pnl / state['initial_capital']) * 100

        # Update drawdown with live prices
        self.portfolio.update_drawdown(live_prices)
        state = self.portfolio.get_state()  # Refresh state after drawdown update

        print(f"\n  Initial Capital:  ${state['initial_capital']:,.2f}")
        print(f"  Current Equity:   ${equity:,.2f}")
        print(f"  Cash Available:   ${state['cash']:,.2f}")
        print(f"  Total P&L:        ${pnl:+,.2f} ({pnl_pct:+.2f}%)")
        print(f"  Max Drawdown:     {state['max_drawdown']:.2f}%")

        # Open positions with live prices and P&L
        if positions:
            crypto_count, eu_count, us_count = self._count_positions_by_type()
            print(f"\n  Open Positions ({len(positions)}) - Crypto: {crypto_count}/{self.max_crypto_positions}, EU: {eu_count}/{self.max_european_positions}, US: {us_count}/{self.max_stock_positions}:")
            for pos in positions:
                direction = "LONG" if pos.direction == 'long' else "SHORT"
                current_price = live_prices.get(pos.symbol, pos.entry_price)
                value = pos.shares * current_price
                if pos.direction == 'long':
                    pos_pnl = (current_price - pos.entry_price) * pos.shares
                else:
                    pos_pnl = (pos.entry_price - current_price) * pos.shares
                pnl_sign = "+" if pos_pnl >= 0 else ""
                print(f"    {pos.symbol:10} {direction:5} | "
                      f"{pos.shares:.2f} @ ${pos.entry_price:.2f} | "
                      f"Value: ${value:.2f} | P&L: {pnl_sign}${pos_pnl:.2f}")
        else:
            print("\n  No open positions")

        # Performance stats
        if stats.total_trades > 0:
            print(f"\n  Performance:")
            print(f"    Total Trades:   {stats.total_trades}")
            print(f"    Win Rate:       {stats.win_rate:.1f}%")
            print(f"    Profit Factor:  {stats.profit_factor:.2f}")
            print(f"    Avg Win:        ${stats.avg_win:.2f}")
            print(f"    Avg Loss:       ${stats.avg_loss:.2f}")
            print(f"    Largest Win:    ${stats.largest_win:.2f}")
            print(f"    Largest Loss:   ${stats.largest_loss:.2f}")

        print("-" * 70)

    def get_daily_stats(self) -> Dict:
        """Get statistics for the current day."""
        state = self.portfolio.get_state()
        equity = self.portfolio.get_equity()
        positions = self.portfolio.get_open_positions()
        stats = self.portfolio.get_stats()

        total_pnl = equity - state['initial_capital']
        total_pnl_pct = (total_pnl / state['initial_capital']) * 100

        # Get today's trades
        today = datetime.now().date()
        trades = self.portfolio.get_trade_history(100)  # Get recent trades
        todays_trades = [t for t in trades if t.get('exit_time') and
                        datetime.fromisoformat(t['exit_time']).date() == today]

        wins_today = len([t for t in todays_trades if (t.get('pnl') or 0) > 0])
        losses_today = len([t for t in todays_trades if (t.get('pnl') or 0) <= 0])
        daily_pnl = sum(t.get('pnl', 0) or 0 for t in todays_trades)
        daily_pnl_pct = (daily_pnl / state['initial_capital']) * 100 if state['initial_capital'] else 0

        # Best and worst trade today
        best_trade = None
        worst_trade = None
        if todays_trades:
            valid_trades = [t for t in todays_trades if t.get('pnl') is not None]
            if valid_trades:
                best = max(valid_trades, key=lambda t: t['pnl'])
                worst = min(valid_trades, key=lambda t: t['pnl'])
                if best['pnl'] > 0:
                    best_trade = {'symbol': best['symbol'], 'pnl': best['pnl']}
                if worst['pnl'] < 0:
                    worst_trade = {'symbol': worst['symbol'], 'pnl': worst['pnl']}

        return {
            'equity': equity,
            'daily_pnl': daily_pnl,
            'daily_pnl_pct': daily_pnl_pct,
            'total_pnl': total_pnl,
            'total_pnl_pct': total_pnl_pct,
            'trades_today': len(todays_trades),
            'wins_today': wins_today,
            'losses_today': losses_today,
            'open_positions': len(positions),
            'win_rate': stats.win_rate,
            'max_drawdown': state['max_drawdown'],
            'best_trade': best_trade,
            'worst_trade': worst_trade
        }

    def send_daily_summary(self):
        """Generate and send daily summary via Telegram."""
        stats = self.get_daily_stats()
        self.telegram.notify_daily_summary(stats)
        print(f"\n[Daily Summary] Sent via Telegram")
        print(f"  Equity: ${stats['equity']:,.2f}")
        print(f"  Today's P&L: ${stats['daily_pnl']:+,.2f}")
        print(f"  Trades: {stats['trades_today']} (W:{stats['wins_today']} L:{stats['losses_today']})")

    def show_quick_status(self):
        """Show brief status update."""
        state = self.portfolio.get_state()
        equity = self.portfolio.get_equity()
        pnl = equity - state['initial_capital']
        pnl_pct = (pnl / state['initial_capital']) * 100
        print(f"  Portfolio: ${equity:,.2f} ({pnl_pct:+.2f}%) | "
              f"Trades: {state['trade_count']} | "
              f"Wins: {state['win_count']}")

    def show_history(self, limit: int = 20):
        """Show trade history."""
        trades = self.portfolio.get_trade_history(limit)

        print("\n" + "-" * 70)
        print("TRADE HISTORY")
        print("-" * 70)

        if not trades:
            print("\n  No trades yet.")
            return

        print(f"\n  {'Symbol':<10} {'Dir':<6} {'Entry':>10} {'Exit':>10} {'P&L':>12} {'Status':<12}")
        print("  " + "-" * 62)

        for t in trades:
            direction = "LONG" if t['direction'] == 'long' else "SHORT"
            pnl_str = f"${t['pnl']:+.2f}" if t['pnl'] else "N/A"
            exit_price = f"${t['exit_price']:.2f}" if t['exit_price'] else "Open"
            print(f"  {t['symbol']:<10} {direction:<6} ${t['entry_price']:>9.2f} {exit_price:>10} "
                  f"{pnl_str:>12} {t['status']:<12}")

        print("-" * 70)

    def run_monitor(self, interval: int = 30):
        """Monitor positions in real-time without executing new trades."""
        print("\n" + "=" * 70)
        print("PAPER TRADER - Monitor Mode")
        print("=" * 70)
        print("Watching positions only - no new trades will be executed")
        print(f"Refresh interval: {interval}s")
        print("=" * 70)
        print("\nPress Ctrl+C to stop\n")

        try:
            while True:
                timestamp = datetime.now().strftime("%H:%M:%S")
                positions = self.portfolio.get_open_positions()

                # Clear screen effect
                print(f"\n[{timestamp}] " + "=" * 60)

                if not positions:
                    print("  No open positions")
                    time.sleep(interval)
                    continue

                # Get current prices
                symbols = [p.symbol for p in positions]
                prices = self.get_current_prices(symbols)

                # Update and check positions
                closed, alerts = self.update_positions()

                # Show alerts first
                if alerts:
                    print("  ALERTS:")
                    for alert in alerts:
                        print(f"    [{alert['type']}] {alert['symbol']}: {alert['message']}")
                    print()

                # Show closed positions
                if closed:
                    print("  CLOSED POSITIONS:")
                    for pos, reason, pnl in closed:
                        pnl_str = f"+${pnl:.2f}" if pnl > 0 else f"-${abs(pnl):.2f}"
                        print(f"    {pos.symbol} {reason}: {pnl_str}")
                    print()

                # Show open positions with P&L
                positions = self.portfolio.get_open_positions()  # Refresh after closes
                if positions:
                    print("  OPEN POSITIONS:")
                    print(f"    {'Symbol':<10} {'Dir':<6} {'Entry':>10} {'Current':>10} {'P&L':>12} {'Stop':>10}")
                    print("    " + "-" * 60)

                    total_unrealized = 0
                    for pos in positions:
                        current = prices.get(pos.symbol, pos.entry_price)
                        if pos.direction == 'long':
                            unrealized = (current - pos.entry_price) * pos.shares
                            unrealized_pct = ((current - pos.entry_price) / pos.entry_price) * 100
                        else:
                            unrealized = (pos.entry_price - current) * pos.shares
                            unrealized_pct = ((pos.entry_price - current) / pos.entry_price) * 100

                        total_unrealized += unrealized
                        pnl_str = f"${unrealized:+.2f}" if unrealized else "$0.00"
                        direction = "LONG" if pos.direction == 'long' else "SHORT"

                        # Color indicator
                        indicator = "+" if unrealized > 0 else ("-" if unrealized < 0 else " ")

                        print(f"  {indicator} {pos.symbol:<10} {direction:<6} ${pos.entry_price:>9.2f} "
                              f"${current:>9.2f} {pnl_str:>12} ${pos.trailing_stop:>9.2f}")

                    print("    " + "-" * 60)
                    total_str = f"${total_unrealized:+.2f}"
                    print(f"    {'TOTAL':<10} {'':<6} {'':<10} {'':<10} {total_str:>12}")

                # Portfolio summary
                self.show_quick_status()

                time.sleep(interval)

        except KeyboardInterrupt:
            print("\n\nMonitor stopped.")
            self.show_status()


def main():
    parser = argparse.ArgumentParser(
        description="Paper Trading Simulator - Execute signals in virtual portfolio",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python paper_trader.py                    # Interactive mode
  python paper_trader.py --auto             # Auto-execute signals
  python paper_trader.py --monitor          # Watch positions only
  python paper_trader.py --status           # Show portfolio
  python paper_trader.py --history          # Show trades
  python paper_trader.py --capital 25000    # Start with $25k
  python paper_trader.py --reset            # Reset portfolio

Workflow:
  1. Start daemon:        ./scripts/start_daemon.sh background
  2. Run paper trader:    python paper_trader.py --auto
  3. Monitor positions:   python paper_trader.py --monitor
  4. Check performance:   python paper_trader.py --status
        """
    )

    parser.add_argument('--capital', '-c', type=float, default=10000,
                        help='Initial capital (default: $10,000)')
    parser.add_argument('--min-score', '-m', type=float, default=45,
                        help='Minimum signal score (default: 45)')
    parser.add_argument('--max-positions', type=int, default=6,
                        help='Maximum total concurrent positions (default: 6)')
    parser.add_argument('--max-crypto', type=int, default=3,
                        help='Maximum crypto positions (default: 3)')
    parser.add_argument('--max-stocks', type=int, default=3,
                        help='Maximum stock positions (default: 3)')
    parser.add_argument('--auto', '-a', action='store_true',
                        help='Auto-execute all qualifying signals')
    parser.add_argument('--monitor', action='store_true',
                        help='Monitor positions only (no new trades)')
    parser.add_argument('--interval', '-i', type=int, default=60,
                        help='Check interval in seconds for auto/monitor mode (default: 60)')
    parser.add_argument('--status', '-s', action='store_true',
                        help='Show portfolio status and exit')
    parser.add_argument('--history', action='store_true',
                        help='Show trade history and exit')
    parser.add_argument('--reset', action='store_true',
                        help='Reset portfolio to initial state')
    parser.add_argument('--summary', action='store_true',
                        help='Send daily summary via Telegram and exit')
    parser.add_argument('--analyze', action='store_true',
                        help='Run performance analysis and show recommendations')
    parser.add_argument('--max-drawdown', type=float, default=20.0,
                        help='Max drawdown %% to halt trading (default: 20.0)')
    parser.add_argument('--no-filter', action='store_true',
                        help='Disable validated symbol filter (not recommended)')

    args = parser.parse_args()

    trader = PaperTrader(
        initial_capital=args.capital,
        min_score=args.min_score,
        auto_execute=args.auto,
        max_positions=args.max_positions,
        max_crypto_positions=args.max_crypto,
        max_stock_positions=args.max_stocks,
        max_drawdown=args.max_drawdown,
        use_validated_only=not args.no_filter
    )

    if args.reset:
        trader.portfolio.reset()
        print("Portfolio reset to initial state.")
        trader.show_status()
        return

    if args.status:
        trader.show_status()
        return

    if args.history:
        trader.show_history()
        return

    if args.summary:
        trader.send_daily_summary()
        return

    if args.analyze:
        try:
            from analyze_performance import PerformanceAnalyzer
            analyzer = PerformanceAnalyzer()
            analyzer.print_analysis()
        except FileNotFoundError:
            print("No paper trading data found. Run some trades first.")
        except Exception as e:
            print(f"Error running analysis: {e}")
        return

    if args.auto:
        trader.run_auto(interval=args.interval)
    elif args.monitor:
        trader.run_monitor(interval=args.interval)
    else:
        trader.run_interactive()


if __name__ == "__main__":
    main()
