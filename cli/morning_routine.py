#!/usr/bin/env python3
"""
Morning Trading Routine
=======================
Automated pre-market analysis that prepares you for the trading day.
Runs all morning checks and sends a summary to Telegram.

Checks:
1. Market conditions (VIX, futures, sentiment)
2. Open positions status
3. Overnight gaps
4. Top signals from watchlist
5. Your edge (signal quality stats)

Usage:
    python morning_routine.py              # Run full routine
    python morning_routine.py --telegram   # Send to Telegram
    python morning_routine.py --quick      # Quick version
"""

import argparse
import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# H7 FIX: Load VIX thresholds from config instead of hardcoding
try:
    from src.config import get_config

    _cfg = get_config()
    VIX_HIGH = _cfg.vix_thresholds.high  # 30 (was hardcoded)
    VIX_MODERATE = _cfg.vix_thresholds.moderate  # 20 (was hardcoded)
except ImportError:
    # Fallback defaults matching config.yaml
    VIX_HIGH = 30
    VIX_MODERATE = 20

# Check dependencies
try:
    import yfinance as yf

    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

try:
    import requests

    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


class MorningRoutine:
    """Automated morning trading preparation."""

    def __init__(self):
        self.project_dir = Path(
            __file__
        ).parent.parent  # Go up from cli/ to project root
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.signals_db = self.project_dir / "data" / "signals.db"

        # C10 FIX: Load from validated_watchlist.json (excludes quantum symbols)
        watchlist_path = self.project_dir / "data" / "validated_watchlist.json"
        try:
            import json

            with open(watchlist_path) as f:
                watchlist_data = json.load(f)
            # Extract all symbols from regions
            self.watchlist = []
            for _region, symbols in watchlist_data.items():
                if isinstance(symbols, list):
                    self.watchlist.extend(symbols)
            # Add market reference symbols
            self.watchlist.extend(["SPY", "QQQ"])
        except (FileNotFoundError, json.JSONDecodeError):
            # Fallback to minimal safe watchlist (no excluded quantum)
            self.watchlist = ["SPY", "QQQ", "AAPL", "MSFT", "BTC-USD", "ETH-USD"]

        self.report = []

    def add_section(self, title: str, content: list[str]):
        """Add a section to the report."""
        self.report.append(f"\n{'='*60}")
        self.report.append(f"  {title}")
        self.report.append("=" * 60)
        self.report.extend(content)

    def check_market_conditions(self) -> dict:
        """Check overall market conditions."""
        result = {"status": "UNKNOWN", "details": []}

        if not YFINANCE_AVAILABLE:
            result["details"].append("yfinance not available")
            return result

        try:
            # VIX
            vix = yf.Ticker("^VIX")
            vix_data = vix.history(period="5d")
            if not vix_data.empty:
                current_vix = vix_data["Close"].iloc[-1]
                prev_vix = vix_data["Close"].iloc[-2]
                # Guard against division by zero
                vix_change = (
                    ((current_vix - prev_vix) / prev_vix) * 100 if prev_vix != 0 else 0
                )

                # H7 FIX: Use config VIX thresholds instead of hardcoded values
                if current_vix > VIX_HIGH:
                    result["vix_status"] = "HIGH FEAR"
                    result["status"] = "CAUTIOUS"
                elif current_vix > VIX_MODERATE:
                    result["vix_status"] = "ELEVATED"
                    result["status"] = "NORMAL"
                else:
                    result["vix_status"] = "LOW"
                    result["status"] = "FAVORABLE"

                result["vix"] = current_vix
                result["vix_change"] = vix_change
                result["details"].append(
                    f"VIX: {current_vix:.1f} ({vix_change:+.1f}%) - {result['vix_status']}"
                )

            # Futures (SPY pre-market)
            spy = yf.Ticker("SPY")
            spy_data = spy.history(period="2d")
            if len(spy_data) >= 2:
                current = spy_data["Close"].iloc[-1]
                prev = spy_data["Close"].iloc[-2]
                # Guard against division by zero
                change = ((current - prev) / prev) * 100 if prev != 0 else 0

                result["spy"] = current
                result["spy_change"] = change
                result["details"].append(f"SPY: ${current:.2f} ({change:+.2f}%)")

                if change > 0.5:
                    result["bias"] = "BULLISH"
                elif change < -0.5:
                    result["bias"] = "BEARISH"
                else:
                    result["bias"] = "NEUTRAL"

                result["details"].append(f"Bias: {result['bias']}")

        except Exception as e:
            result["details"].append(f"Error: {e}")

        return result

    def check_open_positions(self) -> dict:
        """Check status of open positions."""
        result = {"count": 0, "total_pnl": 0, "positions": [], "details": []}

        if not self.paper_db.exists():
            result["details"].append("No paper trading database")
            return result

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row

                # Portfolio state
                portfolio = conn.execute(
                    "SELECT * FROM portfolio_state WHERE id = 1"
                ).fetchone()

                if portfolio:
                    portfolio = dict(portfolio)
                    equity = portfolio.get("equity", 0)
                    initial = portfolio.get("initial_capital", 10000)
                    total_return = ((equity - initial) / initial) * 100

                    result["equity"] = equity
                    result["total_return"] = total_return
                    result["details"].append(
                        f"Portfolio: ${equity:,.2f} ({total_return:+.1f}%)"
                    )

                # Open positions
                positions = conn.execute(
                    "SELECT * FROM positions WHERE status = 'open'"
                ).fetchall()

                result["count"] = len(positions)

                if positions:
                    result["details"].append(f"Open positions: {len(positions)}")

                    for pos in positions:
                        p = dict(pos)
                        symbol = p.get("symbol", "")
                        direction = "L" if p.get("direction") == "long" else "S"
                        entry = p.get("entry_price", 0)
                        shares = p.get("shares", 0)

                        # Get current price
                        current = self.get_price(symbol) or entry
                        if p.get("direction") == "long":
                            pnl = (current - entry) * shares
                        else:
                            pnl = (entry - current) * shares

                        result["total_pnl"] += pnl
                        result["positions"].append(
                            {
                                "symbol": symbol,
                                "direction": direction,
                                "entry": entry,
                                "current": current,
                                "pnl": pnl,
                            }
                        )

                        pnl_str = f"${pnl:+.2f}"
                        result["details"].append(f"  {direction} {symbol}: {pnl_str}")
                else:
                    result["details"].append("No open positions")

        except Exception as e:
            result["details"].append(f"Error: {e}")

        return result

    def check_gaps(self) -> dict:
        """Check for overnight gaps."""
        result = {"gaps": [], "details": []}

        if not YFINANCE_AVAILABLE:
            return result

        try:
            for symbol in self.watchlist[:8]:
                ticker = yf.Ticker(symbol)
                data = ticker.history(period="5d")

                if len(data) >= 2:
                    today_open = data["Open"].iloc[-1]
                    prev_close = data["Close"].iloc[-2]
                    # Guard against division by zero
                    gap_pct = (
                        ((today_open - prev_close) / prev_close) * 100
                        if prev_close != 0
                        else 0
                    )

                    if abs(gap_pct) >= 0.5:
                        direction = "UP" if gap_pct > 0 else "DOWN"
                        result["gaps"].append(
                            {
                                "symbol": symbol,
                                "gap_pct": gap_pct,
                                "direction": direction,
                            }
                        )

            if result["gaps"]:
                result["gaps"].sort(key=lambda x: abs(x["gap_pct"]), reverse=True)
                result["details"].append(f"Found {len(result['gaps'])} gaps:")
                for g in result["gaps"][:5]:
                    result["details"].append(
                        f"  {g['symbol']}: {g['gap_pct']:+.2f}% {g['direction']}"
                    )
            else:
                result["details"].append("No significant gaps")

        except Exception as e:
            result["details"].append(f"Error: {e}")

        return result

    def check_top_signals(self) -> dict:
        """Get top signals from recent scans."""
        result = {"signals": [], "details": []}

        if not self.signals_db.exists():
            result["details"].append("No signals database - run daemon first")
            return result

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row

                # Get recent strong signals
                signals = conn.execute("""
                    SELECT * FROM signals
                    WHERE timestamp > datetime('now', '-4 hours')
                      AND abs(score) >= 40
                    ORDER BY abs(score) DESC
                    LIMIT 5
                """).fetchall()

                if signals:
                    result["details"].append("Top signals (last 4h):")
                    for s in signals:
                        signal = dict(s)
                        symbol = signal.get("symbol", "")
                        score = signal.get("score", 0)
                        direction = "LONG" if score > 0 else "SHORT"

                        result["signals"].append(
                            {"symbol": symbol, "score": score, "direction": direction}
                        )

                        result["details"].append(
                            f"  {symbol}: {score:+.0f} ({direction})"
                        )
                else:
                    result["details"].append("No strong signals in last 4 hours")

        except Exception as e:
            result["details"].append(f"Error: {e}")

        return result

    def check_your_edge(self) -> dict:
        """Check your historical performance."""
        result = {"win_rate": 0, "details": []}

        if not self.paper_db.exists():
            result["details"].append("No trade history")
            return result

        try:
            with sqlite3.connect(self.paper_db) as conn:
                # Overall stats
                row = conn.execute("""
                    SELECT
                        COUNT(*) as total,
                        SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
                        AVG(pnl) as avg_pnl
                    FROM positions
                    WHERE status != 'open'
                """).fetchone()

                if row and row[0] > 0:
                    total = row[0]
                    wins = row[1] or 0
                    avg_pnl = row[2] or 0
                    win_rate = (wins / total) * 100

                    result["total_trades"] = total
                    result["wins"] = wins
                    result["win_rate"] = win_rate
                    result["avg_pnl"] = avg_pnl

                    result["details"].append(f"Total trades: {total}")
                    result["details"].append(f"Win rate: {win_rate:.1f}%")
                    result["details"].append(f"Avg P&L: ${avg_pnl:.2f}")

                    # Edge assessment
                    if win_rate >= 55 and avg_pnl > 0:
                        result["edge"] = "POSITIVE"
                        result["details"].append("Edge: POSITIVE - Keep trading!")
                    elif win_rate >= 50:
                        result["edge"] = "NEUTRAL"
                        result["details"].append("Edge: NEUTRAL - Room for improvement")
                    else:
                        result["edge"] = "NEGATIVE"
                        result["details"].append("Edge: NEGATIVE - Review strategy")
                else:
                    result["details"].append("No closed trades yet")

        except Exception as e:
            result["details"].append(f"Error: {e}")

        return result

    def get_price(self, symbol: str) -> float | None:
        """Get current price."""
        if not YFINANCE_AVAILABLE:
            return None

        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="1d")
            if not data.empty:
                return data["Close"].iloc[-1]
        except Exception as e:
            logger.debug(f"Failed to get price for {symbol}: {e}")
        return None

    def generate_report(self, quick: bool = False) -> str:
        """Generate the morning report."""
        self.report = []

        # Header
        self.report.append("\n" + "=" * 60)
        self.report.append("  MORNING TRADING ROUTINE")
        self.report.append(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        self.report.append("=" * 60)

        # Market conditions
        market = self.check_market_conditions()
        self.add_section("MARKET CONDITIONS", market["details"])

        # Open positions
        positions = self.check_open_positions()
        self.add_section("OPEN POSITIONS", positions["details"])

        if not quick:
            # Gaps
            gaps = self.check_gaps()
            self.add_section("OVERNIGHT GAPS", gaps["details"])

            # Top signals
            signals = self.check_top_signals()
            self.add_section("TOP SIGNALS", signals["details"])

            # Your edge
            edge = self.check_your_edge()
            self.add_section("YOUR EDGE", edge["details"])

        # Summary and recommendations
        recommendations = self.generate_recommendations(
            market, positions, gaps if not quick else {}
        )
        self.add_section("TODAY'S PLAN", recommendations)

        self.report.append("\n" + "=" * 60)

        return "\n".join(self.report)

    def generate_recommendations(
        self, market: dict, positions: dict, gaps: dict
    ) -> list[str]:
        """Generate actionable recommendations."""
        recs = []

        # Market-based recommendations
        status = market.get("status", "UNKNOWN")
        if status == "CAUTIOUS":
            recs.append("High VIX - reduce position sizes by 50%")
        elif status == "FAVORABLE":
            recs.append("Market conditions favorable for trading")

        bias = market.get("bias", "NEUTRAL")
        if bias == "BULLISH":
            recs.append("Bullish bias - favor long setups")
        elif bias == "BEARISH":
            recs.append("Bearish bias - favor short setups or wait")

        # Position-based recommendations
        if positions.get("count", 0) > 0:
            total_pnl = positions.get("total_pnl", 0)
            if total_pnl > 0:
                recs.append(f"Open P&L: ${total_pnl:+.2f} - consider taking profits")
            elif total_pnl < -100:
                recs.append(f"Open P&L: ${total_pnl:.2f} - review stop losses")

        if positions.get("count", 0) >= 3:
            recs.append("At max positions - close one before opening new")

        # Gap-based recommendations
        if gaps.get("gaps"):
            for gap in gaps["gaps"][:2]:
                if abs(gap["gap_pct"]) >= 2:
                    if gap["gap_pct"] > 0:
                        recs.append(f"{gap['symbol']}: Large gap up - watch for fade")
                    else:
                        recs.append(
                            f"{gap['symbol']}: Large gap down - watch for bounce"
                        )

        if not recs:
            recs.append("Standard trading day - follow your signals")

        return recs

    def send_to_telegram(self, report: str) -> bool:
        """Send report to Telegram."""
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")

        if not token or not chat_id or not REQUESTS_AVAILABLE:
            print("Telegram not configured")
            return False

        try:
            # Split if too long
            max_len = 4000
            if len(report) > max_len:
                report = report[:max_len] + "\n..."

            url = f"https://api.telegram.org/bot{token}/sendMessage"
            response = requests.post(
                url, json={"chat_id": chat_id, "text": report}, timeout=10
            )

            return response.status_code == 200

        except Exception as e:
            print(f"Telegram error: {e}")
            return False


def main():
    parser = argparse.ArgumentParser(description="Morning trading routine")
    parser.add_argument(
        "--telegram", "-t", action="store_true", help="Send report to Telegram"
    )
    parser.add_argument(
        "--quick",
        "-q",
        action="store_true",
        help="Quick version (skip detailed analysis)",
    )

    args = parser.parse_args()

    if not YFINANCE_AVAILABLE:
        print("Warning: yfinance not available, some features disabled")

    routine = MorningRoutine()
    report = routine.generate_report(quick=args.quick)

    print(report)

    if args.telegram:
        print("\nSending to Telegram...")
        if routine.send_to_telegram(report):
            print("Sent successfully!")
        else:
            print("Failed to send")


if __name__ == "__main__":
    main()
