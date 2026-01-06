#!/usr/bin/env python3
"""
Unified Auto-Trader with Telegram Notifications
Scans markets, executes trades, and sends updates via Telegram.
"""

import os
import sys
import time
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))

load_dotenv()

import requests
import yfinance as yf
from src.paper_trading.portfolio import PaperPortfolio
from src.signals.unified_scorer import UnifiedSignalScorer
from src.market_data.live_fetcher import LiveMarketFetcher

# Telegram config
TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip('"')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '').strip('"')

# Trading config
MIN_SCORE = 40
SCAN_INTERVAL_CRYPTO = 120  # 2 minutes
SCAN_INTERVAL_STOCKS = 300  # 5 minutes

# Symbols to scan
CRYPTO_SYMBOLS = [
    'BTC-USD', 'ETH-USD', 'SOL-USD', 'AVAX-USD', 'LINK-USD',
    'DOGE-USD', 'XRP-USD', 'ADA-USD', 'DOT-USD', 'AAVE-USD',
    'ATOM-USD', 'LTC-USD', 'SHIB-USD'
]

STOCK_SYMBOLS = [
    # Validated high-alpha symbols
    'ARQQ', 'QUBT', 'RGTI', 'IONQ', 'QBTS',  # Quantum
    'LAZR', 'WKHS', 'LCID', 'OPEN', 'FCEL',  # EV/Tech
    'RIOT', 'BITF', 'MARA', 'CLSK', 'MSTR',  # BTC miners
    # Major stocks
    'NVDA', 'TSLA', 'MSFT', 'AAPL', 'GOOGL', 'META', 'AMD', 'AMZN',
    # ETFs
    'SPY', 'QQQ', 'TQQQ', 'SQQQ', 'SOXL'
]


def send_telegram(message: str, silent: bool = False):
    """Send message to Telegram."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return False

    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = {
            'chat_id': TELEGRAM_CHAT_ID,
            'text': message,
            'parse_mode': 'HTML',
            'disable_notification': silent
        }
        response = requests.post(url, data=data, timeout=10)
        return response.status_code == 200
    except Exception as e:
        print(f"Telegram error: {e}")
        return False


def is_market_open():
    """Check if US stock market is open."""
    from src.utils.market_hours import MarketHours, MarketType
    hours = MarketHours()
    status = hours.get_market_status(MarketType.US_EQUITY)
    return status.is_open


def scan_symbols(symbols: list, fetcher: LiveMarketFetcher, scorer: UnifiedSignalScorer):
    """Scan symbols and return signals."""
    signals = []

    for symbol in symbols:
        try:
            df = fetcher.fetch(symbol, interval='5m', period='5d')
            if df is None or df.empty:
                continue

            result = scorer.score(df)
            if result and abs(result.get('score', 0)) >= MIN_SCORE:
                result['symbol'] = symbol
                signals.append(result)
        except Exception as e:
            pass  # Skip failed symbols

    return signals


def execute_signal(portfolio: PaperPortfolio, signal: dict):
    """Execute a trade based on signal."""
    symbol = signal['symbol']
    score = signal['score']
    entry = signal.get('entry_price', signal.get('price', 0))
    stop = signal.get('stop_loss', entry * 0.98)
    target = signal.get('target', entry * 1.02)

    direction = 'long' if score > 0 else 'short'

    # Check if we can open position
    if not portfolio.can_open_position(symbol):
        return None

    # Calculate position size (2% risk, max 20% position)
    cash = portfolio.get_cash()
    risk_per_share = abs(entry - stop)
    max_risk = cash * 0.02
    shares = max_risk / risk_per_share if risk_per_share > 0 else 0
    max_shares = (cash * 0.20) / entry if entry > 0 else 0
    shares = min(shares, max_shares)

    if shares < 0.0001:
        return None

    # Open position
    success = portfolio.open_position(
        symbol=symbol,
        shares=shares,
        entry_price=entry,
        stop_loss=stop,
        target=target,
        direction=direction
    )

    if success:
        return {
            'symbol': symbol,
            'direction': direction,
            'shares': shares,
            'entry': entry,
            'stop': stop,
            'target': target,
            'value': shares * entry
        }

    return None


def main():
    print("=" * 60)
    print("AUTO-TRADER CON TELEGRAM")
    print("=" * 60)

    # Initialize
    portfolio = PaperPortfolio()
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    # Send startup message
    startup_msg = f"""<b>TRADEBOT INICIADO</b>

Capital: ${portfolio.get_equity():,.2f}
Crypto: {len(CRYPTO_SYMBOLS)} simbolos (24/7)
Stocks: {len(STOCK_SYMBOLS)} simbolos (cuando abra mercado)
Score minimo: {MIN_SCORE}

Escaneando mercados..."""

    send_telegram(startup_msg)
    print(f"Capital: ${portfolio.get_equity():,.2f}")
    print(f"Telegram: {'OK' if TELEGRAM_TOKEN else 'DISABLED'}")
    print()

    last_crypto_scan = 0
    last_stock_scan = 0
    last_pnl_update = 0

    try:
        while True:
            now = time.time()

            # Scan crypto (24/7)
            if now - last_crypto_scan >= SCAN_INTERVAL_CRYPTO:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Scanning crypto...")
                signals = scan_symbols(CRYPTO_SYMBOLS, fetcher, scorer)

                for signal in signals:
                    result = execute_signal(portfolio, signal)
                    if result:
                        msg = f"""<b>TRADE EJECUTADO</b>

{result['direction'].upper()} {result['symbol']}
Shares: {result['shares']:.4f}
Entry: ${result['entry']:.2f}
Stop: ${result['stop']:.2f}
Target: ${result['target']:.2f}
Valor: ${result['value']:,.2f}"""
                        send_telegram(msg)
                        print(f"  EXECUTED: {result['direction'].upper()} {result['symbol']}")

                if not signals:
                    print(f"  No signals >= {MIN_SCORE}")

                last_crypto_scan = now

            # Scan stocks (when market open)
            if is_market_open() and now - last_stock_scan >= SCAN_INTERVAL_STOCKS:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Scanning stocks...")
                signals = scan_symbols(STOCK_SYMBOLS, fetcher, scorer)

                for signal in signals:
                    result = execute_signal(portfolio, signal)
                    if result:
                        msg = f"""<b>TRADE EJECUTADO</b>

{result['direction'].upper()} {result['symbol']}
Shares: {result['shares']:.4f}
Entry: ${result['entry']:.2f}
Stop: ${result['stop']:.2f}
Target: ${result['target']:.2f}
Valor: ${result['value']:,.2f}"""
                        send_telegram(msg)
                        print(f"  EXECUTED: {result['direction'].upper()} {result['symbol']}")

                last_stock_scan = now

            # Update P&L every 5 minutes
            if now - last_pnl_update >= 300:
                positions = portfolio.get_open_positions()
                if positions:
                    # Update prices
                    for pos in positions:
                        try:
                            ticker = yf.Ticker(pos.symbol)
                            price = ticker.info.get('regularMarketPrice') or ticker.info.get('previousClose')
                            if price:
                                portfolio.update_position_prices({pos.symbol: price})
                        except Exception:
                            pass

                    # Check for stopped positions
                    stats = portfolio.get_stats()
                    equity = portfolio.get_equity()
                    pnl = equity - portfolio.initial_capital

                    print(f"[{datetime.now().strftime('%H:%M:%S')}] P&L: ${pnl:+,.2f} ({pnl/portfolio.initial_capital*100:+.2f}%)")

                last_pnl_update = now

            time.sleep(30)  # Check every 30 seconds

    except KeyboardInterrupt:
        print("\nStopping trader...")

        # Final summary
        stats = portfolio.get_stats()
        equity = portfolio.get_equity()
        pnl = equity - portfolio.initial_capital

        final_msg = f"""<b>TRADEBOT DETENIDO</b>

Equity: ${equity:,.2f}
P&L: ${pnl:+,.2f} ({pnl/portfolio.initial_capital*100:+.2f}%)
Trades: {stats.total_trades}
Win Rate: {stats.win_rate:.1f}%"""

        send_telegram(final_msg)
        print(final_msg.replace('<b>', '').replace('</b>', ''))


if __name__ == "__main__":
    main()
