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

sys.path.insert(0, str(Path(__file__).parent))

from src.paper_trading.portfolio import PaperPortfolio, Position, PortfolioStats
from src.persistence.signal_store import SignalStore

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
            f"<b>PAPER TRADE OPENED</b>\n\n"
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
            f"<b>PAPER TRADE CLOSED - {emoji}</b>\n\n"
            f"Symbol: {symbol}\n"
            f"Reason: {reason}\n"
            f"P&L: ${pnl:+.2f} ({pnl_pct:+.1f}%)"
        )
        self.send(msg)

    def notify_breakeven(self, symbol: str):
        """Notify when stop moves to breakeven."""
        self.send(f"<b>BREAKEVEN</b>: {symbol} - Risk eliminated!", silent=True)

    def notify_trailing(self, symbol: str, stop: float):
        """Notify when trailing stop activates."""
        self.send(f"<b>TRAILING</b>: {symbol} - Stop at ${stop:.2f}", silent=True)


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
        max_positions: int = 5
    ):
        self.min_score = min_score
        self.min_quality = min_quality or ['EXCELLENT', 'GOOD']
        self.auto_execute = auto_execute

        self.portfolio = PaperPortfolio(
            initial_capital=initial_capital,
            max_positions=max_positions
        )
        self.signal_store = SignalStore()
        self.telegram = TelegramNotifier()

        # Track which signals we've processed
        self.processed_signals: set = set()

        if self.telegram.enabled:
            print("[Telegram] Notifications enabled")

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
        signals = self.signal_store.get_actionable_signals(self.min_score)

        # Filter by quality
        signals = [s for s in signals if s['entry_quality'] in self.min_quality]

        # Filter already processed
        signals = [s for s in signals if s['id'] not in self.processed_signals]

        return signals

    def execute_signal(self, signal: Dict) -> Optional[Position]:
        """Execute a signal as a paper trade."""
        symbol = signal['symbol']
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

    def update_positions(self) -> tuple[List[tuple], List[Dict]]:
        """Update position prices and check stops/targets."""
        positions = self.portfolio.get_open_positions()
        if not positions:
            return [], []

        symbols = [p.symbol for p in positions]
        prices = self.get_current_prices(symbols)

        if not prices:
            return [], []

        return self.portfolio.update_position_prices(prices)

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

    def run_auto(self, interval: int = 60):
        """Run in automatic mode - execute all qualifying signals."""
        print("\n" + "=" * 70)
        print("PAPER TRADER - Automatic Mode")
        print("=" * 70)
        print(f"Min Score: {self.min_score}")
        print(f"Min Quality: {', '.join(self.min_quality)}")
        print(f"Check Interval: {interval}s")
        print("=" * 70)
        print("\nPress Ctrl+C to stop\n")

        self.show_status()

        try:
            while True:
                timestamp = datetime.now().strftime("%H:%M:%S")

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

                # Update positions
                closed, alerts = self.update_positions()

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

                # Show closed positions and send Telegram
                for pos, reason, pnl in closed:
                    pnl_str = f"+${pnl:.2f}" if pnl > 0 else f"-${abs(pnl):.2f}"
                    print(f"  CLOSED: {pos.symbol} {reason} - {pnl_str}")
                    pnl_pct = (pnl / (pos.entry_price * pos.shares)) * 100 if pos.shares > 0 else 0
                    self.telegram.notify_exit(pos.symbol, reason, pnl, pnl_pct)

                if closed or alerts:
                    self.show_quick_status()

                time.sleep(interval)

        except KeyboardInterrupt:
            print("\n\nStopping...")
            self.show_status()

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
        """Show full portfolio status."""
        state = self.portfolio.get_state()
        positions = self.portfolio.get_open_positions()
        stats = self.portfolio.get_stats()

        print("\n" + "-" * 70)
        print("PORTFOLIO STATUS")
        print("-" * 70)

        # Capital summary
        equity = self.portfolio.get_equity()
        pnl = equity - state['initial_capital']
        pnl_pct = (pnl / state['initial_capital']) * 100

        print(f"\n  Initial Capital:  ${state['initial_capital']:,.2f}")
        print(f"  Current Equity:   ${equity:,.2f}")
        print(f"  Cash Available:   ${state['cash']:,.2f}")
        print(f"  Total P&L:        ${pnl:+,.2f} ({pnl_pct:+.2f}%)")
        print(f"  Max Drawdown:     {state['max_drawdown']:.2f}%")

        # Open positions
        if positions:
            print(f"\n  Open Positions ({len(positions)}):")
            for pos in positions:
                direction = "LONG" if pos.direction == 'long' else "SHORT"
                value = pos.shares * pos.entry_price
                print(f"    {pos.symbol:10} {direction:5} | "
                      f"{pos.shares:.2f} @ ${pos.entry_price:.2f} | "
                      f"Value: ${value:.2f}")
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
    parser.add_argument('--max-positions', type=int, default=5,
                        help='Maximum concurrent positions (default: 5)')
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

    args = parser.parse_args()

    trader = PaperTrader(
        initial_capital=args.capital,
        min_score=args.min_score,
        auto_execute=args.auto,
        max_positions=args.max_positions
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

    if args.auto:
        trader.run_auto(interval=args.interval)
    elif args.monitor:
        trader.run_monitor(interval=args.interval)
    else:
        trader.run_interactive()


if __name__ == "__main__":
    main()
