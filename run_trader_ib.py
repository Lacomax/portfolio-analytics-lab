#!/usr/bin/env python3
"""
Global Auto-Trader with IB Gateway (Primary) + Yahoo (Fallback)
24/7 trading across all markets with Telegram notifications.
"""

import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
load_dotenv()

import requests
from src.paper_trading.portfolio import PaperPortfolio
from src.signals.unified_scorer import UnifiedSignalScorer
from analysis.trade_analyzer_log import log_closed_trade
from symbol_params import get_params, DEFAULT_PARAMS

# Telegram config
TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip('"')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '').strip('"')

# Trading config
MIN_SCORE = 40  # Balanced: not too loose, not too strict
SCAN_INTERVAL = 120  # 2 minutes
LONG_ONLY = False  # Trade both directions

# =============================================================================
# DYNAMIC WATCHLIST - Load from validated_watchlist.json if available
# =============================================================================
WATCHLIST_PATH = Path(__file__).parent / "data" / "validated_watchlist.json"

def load_dynamic_watchlist() -> dict:
    """Load symbols from validated_watchlist.json (updated by discover_symbols.py)"""
    default_symbols = {
        # Fallback if no watchlist exists
        'crypto': ['BTC-USD', 'ETH-USD', 'SOL-USD'],
        'us_stocks': ['NVDA', 'TSLA', 'AMD'],
        'us_etfs': ['SPY', 'QQQ', 'TQQQ'],
        'europe_stocks': [],
        'asia_stocks': [],
        'forex': []
    }

    if WATCHLIST_PATH.exists():
        try:
            with open(WATCHLIST_PATH, 'r') as f:
                watchlist = json.load(f)
                # Use discovered symbols from all markets
                symbols = {
                    'crypto': watchlist.get('crypto', []),
                    'us_stocks': watchlist.get('us_stocks', []),
                    'us_etfs': watchlist.get('us_etfs', []),
                    'europe_stocks': watchlist.get('europe_stocks', []),
                    'asia_stocks': watchlist.get('asia_stocks', []),
                    'forex': watchlist.get('forex', [])
                }
                # Remove empty categories
                symbols = {k: v for k, v in symbols.items() if v}
                if symbols:
                    total = sum(len(v) for v in symbols.values())
                    markets = [k for k, v in symbols.items() if v]
                    print(f"Loaded {total} symbols from validated_watchlist.json ({', '.join(markets)})")
                    return symbols
        except Exception as e:
            print(f"Error loading watchlist: {e}")

    print("Using default symbols (run discover_symbols.py --full to update)")
    return default_symbols

# Load symbols dynamically
SYMBOLS = load_dynamic_watchlist()

# IB Gateway connection
IB_HOST = '127.0.0.1'
IB_PORT = 4002  # Paper trading


class DataFetcher:
    """Fetch data from IB Gateway (primary) or Yahoo (fallback)."""

    def __init__(self):
        self.ib = None
        self.ib_connected = False
        self.client_id = 50
        self.account_id = None
        self.reconnect_attempts = 0
        self.max_reconnect_attempts = 10
        self.last_health_check = time.time()
        self.health_check_interval = 60  # Check every 60 seconds
        self.status_file = Path(__file__).parent / 'data' / 'ib_status.json'
        self._connect_ib()

    def _write_status_file(self):
        """Write IB connection status to file for Telegram bot to read."""
        import json
        status = {
            'connected': self.ib_connected,
            'account': self.account_id,
            'client_id': self.client_id,
            'last_update': time.time(),
            'error': None if self.ib_connected else 'Disconnected'
        }
        try:
            self.status_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.status_file, 'w') as f:
                json.dump(status, f)
        except Exception as e:
            print(f"Warning: Could not write status file: {e}")

    def _connect_ib(self):
        """Try to connect to IB Gateway."""
        try:
            # Disconnect first if already connected
            if self.ib:
                try:
                    self.ib.disconnect()
                except Exception:
                    pass
                self.ib = None

            from ibkr.connector import IBKRConnector

            # Use incrementing client_id to avoid conflicts
            self.client_id = 50 + (self.reconnect_attempts % 50)

            self.ib = IBKRConnector(host=IB_HOST, port=IB_PORT, client_id=self.client_id, timeout=10)
            if self.ib.connect():
                self.ib_connected = True
                self.account_id = self.ib.account_id
                self.ib.ib.reqMarketDataType(3)  # Delayed data
                self.reconnect_attempts = 0  # Reset on success
                print(f"IB Gateway: CONNECTED (Account: {self.account_id}, ClientID: {self.client_id})")
                self._write_status_file()  # Write status for Telegram bot
                return True
            else:
                print("IB Gateway: NOT AVAILABLE - using Yahoo")
                self.ib_connected = False
                self._write_status_file()
                return False
        except Exception as e:
            print(f"IB Gateway: ERROR ({e}) - using Yahoo")
            self.ib_connected = False
            self._write_status_file()
            return False

    def _check_connection(self):
        """Check if IB connection is still alive and reconnect if needed."""
        current_time = time.time()

        # Only check periodically
        if current_time - self.last_health_check < self.health_check_interval:
            return self.ib_connected

        self.last_health_check = current_time

        if not self.ib_connected:
            return self._try_reconnect()

        # Check if IB is actually connected
        try:
            if self.ib and self.ib.ib and self.ib.ib.isConnected():
                self._write_status_file()  # Update status file during health check
                return True
            else:
                print("IB Gateway: Connection lost, attempting reconnect...")
                return self._try_reconnect()
        except Exception as e:
            print(f"IB Gateway: Health check failed ({e}), attempting reconnect...")
            return self._try_reconnect()

    def _try_reconnect(self):
        """Attempt to reconnect to IB Gateway."""
        if self.reconnect_attempts >= self.max_reconnect_attempts:
            print(f"IB Gateway: Max reconnection attempts ({self.max_reconnect_attempts}) reached, using Yahoo only")
            self.ib_connected = False
            # Reset after a while to try again
            if self.reconnect_attempts > self.max_reconnect_attempts + 10:
                self.reconnect_attempts = 0
            return False

        self.reconnect_attempts += 1
        print(f"IB Gateway: Reconnection attempt {self.reconnect_attempts}/{self.max_reconnect_attempts}...")

        # Wait before reconnecting
        time.sleep(2)

        return self._connect_ib()

    def _is_international(self, symbol: str) -> bool:
        """Check if symbol is from international exchange."""
        intl_suffixes = ['.AS', '.PA', '.DE', '.L', '.CO', '.SW', '.T', '.HK', '.KS', '.NS',
                         '.TO', '.AX', '.SA', '.SI', '.OL', '.HE', '.ST', '.MC', '.MI', '.TW']
        return any(symbol.endswith(suffix) for suffix in intl_suffixes)

    def fetch(self, symbol: str, interval: str = '5m', period: str = '5d'):
        """Fetch data from IB (US stocks) or Yahoo (crypto/international)."""
        is_crypto = '-USD' in symbol
        is_international = self._is_international(symbol)

        # Crypto and international stocks use Yahoo (IB requires subscriptions)
        if is_crypto or is_international:
            try:
                import yfinance as yf
                ticker = yf.Ticker(symbol)
                df = ticker.history(period=period, interval=interval)
                if not df.empty:
                    df.columns = df.columns.str.lower()
                    return df
            except Exception:
                pass
            return None

        # US Stocks: Try IB first
        if self.ib_connected and self.ib:
            try:
                bars = self.ib.get_historical_data(
                    symbol,
                    duration='1 D',
                    bar_size='5 mins' if interval == '5m' else '1 hour'
                )
                if bars and len(bars) > 0:
                    import pandas as pd
                    df = pd.DataFrame(bars)
                    df['open'] = df['open'].astype(float)
                    df['high'] = df['high'].astype(float)
                    df['low'] = df['low'].astype(float)
                    df['close'] = df['close'].astype(float)
                    df['volume'] = df['volume'].astype(float)
                    return df
            except Exception:
                pass

        # Fallback to Yahoo for stocks
        try:
            import yfinance as yf
            ticker = yf.Ticker(symbol)
            df = ticker.history(period=period, interval=interval)
            if not df.empty:
                df.columns = df.columns.str.lower()
                return df
        except Exception:
            pass

        return None

    def get_current_price(self, symbol: str):
        """Get current price from IB (US stocks) or Yahoo (crypto/international)."""
        is_crypto = '-USD' in symbol
        is_international = self._is_international(symbol)

        # Crypto and international stocks use Yahoo
        if is_crypto or is_international:
            try:
                import yfinance as yf
                ticker = yf.Ticker(symbol)
                return ticker.info.get('regularMarketPrice') or ticker.info.get('previousClose')
            except Exception:
                pass
            return None

        # US Stocks: Try IB first
        if self.ib_connected and self.ib:
            try:
                data = self.ib.get_market_data(symbol)
                if data and data.get('last'):
                    return data['last']
            except Exception:
                pass

        # Fallback to Yahoo
        try:
            import yfinance as yf
            ticker = yf.Ticker(symbol)
            return ticker.info.get('regularMarketPrice') or ticker.info.get('previousClose')
        except Exception:
            pass

        return None


def send_telegram(message: str):
    """Send message to Telegram (only on events)."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return False

    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = {
            'chat_id': TELEGRAM_CHAT_ID,
            'text': message,
            'parse_mode': 'HTML'
        }
        requests.post(url, data=data, timeout=10)
        return True
    except Exception:
        return False


def main():
    global SYMBOLS  # Allow dynamic watchlist updates

    print("=" * 60)
    print("GLOBAL AUTO-TRADER (IB + Yahoo)")
    print("=" * 60)

    # Initialize
    portfolio = PaperPortfolio(max_positions=10)
    fetcher = DataFetcher()
    scorer = UnifiedSignalScorer()

    initial_equity = portfolio.get_equity()
    print(f"Capital: ${initial_equity:,.2f}")
    print(f"Data Source: {'IB Gateway' if fetcher.ib_connected else 'Yahoo Finance'}")
    print()

    # Send startup notification (only once)
    send_telegram(f"<b>TRADEBOT 24/7 INICIADO</b>\n\nCapital: ${initial_equity:,.2f}\nData: {'IB Gateway' if fetcher.ib_connected else 'Yahoo'}\nSymbolos: {sum(len(v) for v in SYMBOLS.values())}")

    last_positions = set()
    last_pnl = initial_equity - portfolio.initial_capital
    scan_count = 0
    last_watchlist_check = time.time()
    WATCHLIST_REFRESH_INTERVAL = 1800  # Check for watchlist updates every 30 minutes

    try:
        while True:
            now = datetime.now()
            scan_count += 1
            print(f"\n[{now.strftime('%H:%M:%S')}] Scanning all markets...")

            # Check IB connection health and reconnect if needed
            fetcher._check_connection()

            # Reload watchlist if updated by discovery daemon
            if time.time() - last_watchlist_check > WATCHLIST_REFRESH_INTERVAL:
                new_symbols = load_dynamic_watchlist()
                if new_symbols != SYMBOLS:
                    old_count = sum(len(v) for v in SYMBOLS.values())
                    new_count = sum(len(v) for v in new_symbols.values())
                    print(f"  🔄 Watchlist updated: {old_count} → {new_count} symbols")
                    SYMBOLS = new_symbols
                    send_telegram(f"🔄 Watchlist recargado: {new_count} símbolos")
                last_watchlist_check = time.time()

            # Scan all symbols
            all_symbols = []
            for category, syms in SYMBOLS.items():
                all_symbols.extend(syms)

            signals_found = 0
            trades_executed = 0

            for symbol in all_symbols:
                try:
                    # Get symbol-specific parameters
                    sym_params = get_params(symbol)

                    # Skip if symbol is disabled
                    if not sym_params.get('enabled', True):
                        continue

                    df = fetcher.fetch(symbol)
                    if df is None or df.empty or len(df) < 20:
                        continue

                    # Need at least 100 bars for generate_signal
                    if len(df) < 100:
                        continue

                    signal = scorer.generate_signal(df, symbol)
                    if not signal or signal.direction == "NEUTRAL":
                        continue

                    score = signal.score

                    # Use symbol-specific min_score
                    min_score_required = sym_params.get('min_score', MIN_SCORE)
                    if abs(score) < min_score_required:
                        continue

                    signals_found += 1
                    entry = signal.price

                    # Use symbol-specific stop loss and target percentages
                    stop_pct = sym_params.get('stop_loss_pct', 2.0) / 100
                    target_pct = sym_params.get('target_pct', 2.0) / 100

                    if score > 0:  # LONG
                        stop = entry * (1 - stop_pct)
                        target = entry * (1 + target_pct)
                    else:  # SHORT
                        stop = entry * (1 + stop_pct)
                        target = entry * (1 - target_pct)

                    direction = 'long' if score > 0 else 'short'

                    # Skip shorts if LONG_ONLY mode
                    if LONG_ONLY and direction == 'short':
                        continue

                    # Check if we can trade
                    if not portfolio.can_open_position(symbol):
                        continue

                    # Position sizing
                    cash = portfolio.get_cash()
                    risk_per_share = abs(entry - stop)
                    if risk_per_share <= 0:
                        continue

                    max_risk = cash * 0.02
                    shares = max_risk / risk_per_share
                    max_position_pct = sym_params.get('max_position_pct', 20) / 100
                    max_shares = (cash * max_position_pct) / entry if entry > 0 else 0
                    shares = min(shares, max_shares)

                    if shares < 0.001:
                        continue

                    # Execute trade
                    success = portfolio.open_position(
                        symbol=symbol,
                        shares=shares,
                        entry_price=entry,
                        stop_loss=stop,
                        target=target,
                        direction=direction
                    )

                    if success:
                        trades_executed += 1
                        msg = f"<b>TRADE {direction.upper()}</b>\n\n{symbol}\nShares: {shares:.4f}\nEntry: ${entry:.2f}\nStop: ${stop:.2f}\nTarget: ${target:.2f}\nScore: {score:.1f}"
                        send_telegram(msg)
                        print(f"  TRADE: {direction.upper()} {symbol} @ ${entry:.2f}")

                except Exception as e:
                    continue

            # Update prices for open positions
            positions = portfolio.get_open_positions()
            current_symbols = {p.symbol for p in positions}

            for pos in positions:
                try:
                    price = fetcher.get_current_price(pos.symbol)
                    if price:
                        portfolio.update_position_prices({pos.symbol: price})
                except Exception:
                    pass

            # Check for closed positions (stopped out or target hit)
            if current_symbols != last_positions:
                closed = last_positions - current_symbols
                if closed:
                    # Get trade history to find the P&L of closed trades
                    stats = portfolio.get_stats()
                    total_pnl = portfolio.get_equity() - portfolio.initial_capital

                    # Build open positions status with unrealized P&L
                    open_positions = portfolio.get_open_positions()
                    positions_msg = ""
                    total_unrealized = 0

                    for p in open_positions:
                        try:
                            current_price = fetcher.get_current_price(p.symbol)
                            if current_price:
                                if p.direction == 'long':
                                    unrealized = (current_price - p.entry_price) * p.shares
                                else:
                                    unrealized = (p.entry_price - current_price) * p.shares
                                total_unrealized += unrealized
                                direction = "LONG" if p.direction == 'long' else "SHORT"
                                status = "+" if unrealized >= 0 else ""
                                positions_msg += f"{direction} {p.symbol}: ${unrealized:+.2f}\n"
                        except Exception:
                            pass

                    # Find recent closed trades from history
                    trades = portfolio.get_trade_history(limit=20)
                    print(f"  DEBUG: Found {len(trades)} trades in history")

                    for sym in closed:
                        print(f"  DEBUG: Looking for closed symbol: {sym}")
                        # Find the most recent trade for this symbol
                        sym_trades = [t for t in trades if t['symbol'] == sym]
                        print(f"  DEBUG: Found {len(sym_trades)} trades for {sym}")

                        if sym_trades:
                            trade = sym_trades[0]  # Most recent (sorted by exit_time DESC)
                            trade_pnl = trade.get('pnl', 0) or 0
                            trade_status = trade.get('status', 'closed')
                            trade_direction = trade.get('direction', 'long')
                            entry = trade.get('entry_price', 0)
                            exit_price = trade.get('exit_price', 0)
                            print(f"  DEBUG: Trade PNL={trade_pnl:.2f}, status={trade_status}")

                            result = "TARGET ✅" if trade_status == 'target_hit' else "STOP ❌"
                            msg = f"<b>POSICION CERRADA - {result}</b>\n\n"
                            msg += f"{trade_direction.upper()} {sym}\n"
                            msg += f"Entry: ${entry:.4f} → Exit: ${exit_price:.4f}\n"
                            msg += f"<b>P&L Trade: ${trade_pnl:+,.2f}</b>\n\n"
                            msg += f"<b>TOTAL P&L: ${total_pnl:+,.2f}</b>\n"
                            msg += f"Win Rate: {stats.win_rate:.1f}%\n\n"
                            if positions_msg:
                                msg += f"<b>Posiciones Abiertas:</b>\n{positions_msg}"
                                msg += f"Unrealized: ${total_unrealized:+,.2f}"
                        else:
                            msg = f"<b>POSICION CERRADA</b>\n\n{sym}\n\n<b>TOTAL P&L: ${total_pnl:+,.2f}</b>"
                            if positions_msg:
                                msg += f"\n\n<b>Posiciones Abiertas:</b>\n{positions_msg}"
                                msg += f"Unrealized: ${total_unrealized:+,.2f}"

                        send_telegram(msg)
                        print(f"  DEBUG: Telegram sent for {sym}")

                        # Log trade for deep analysis
                        if sym_trades:
                            try:
                                log_closed_trade(trade)
                            except Exception as e:
                                print(f"  DEBUG: Failed to log trade: {e}")

                last_positions = current_symbols

            # Check P&L changes
            current_equity = portfolio.get_equity()
            current_pnl = current_equity - portfolio.initial_capital

            # Only notify on significant P&L change (> $10 or new trade)
            if trades_executed > 0 or abs(current_pnl - last_pnl) > 10:
                pnl_pct = (current_pnl / portfolio.initial_capital) * 100
                print(f"  Signals: {signals_found} | Trades: {trades_executed} | P&L: ${current_pnl:+,.2f} ({pnl_pct:+.2f}%)")

                if trades_executed > 0:
                    # Build positions summary
                    pos_msg = ""
                    for p in positions:
                        dir_icon = "LONG" if p.direction == 'long' else "SHORT"
                        pos_msg += f"\n{dir_icon} {p.symbol} @ ${p.entry_price:.2f}"

                    send_telegram(f"<b>UPDATE</b>\n\nEquity: ${current_equity:,.2f}\nP&L: ${current_pnl:+,.2f} ({pnl_pct:+.2f}%)\n\n<b>Posiciones:</b>{pos_msg if pos_msg else ' Ninguna'}")

                last_pnl = current_pnl
            else:
                print(f"  Signals: {signals_found} | No trades | P&L: ${current_pnl:+,.2f}")

            time.sleep(SCAN_INTERVAL)

    except KeyboardInterrupt:
        print("\nStopping...")
        stats = portfolio.get_stats()
        final_pnl = portfolio.get_equity() - portfolio.initial_capital
        send_telegram(f"<b>TRADEBOT DETENIDO</b>\n\nP&L Final: ${final_pnl:+,.2f}\nTrades: {stats.total_trades}\nWin Rate: {stats.win_rate:.1f}%")


if __name__ == "__main__":
    main()
