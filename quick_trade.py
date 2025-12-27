#!/usr/bin/env python3
"""
Quick Trade Planner
===================
Fast trade planning tool that shows everything you need to make
a trading decision in seconds.

Shows:
- Current price and signal
- Position size for your risk tolerance
- Entry, stop-loss, and target prices
- Risk/reward ratio
- Optionally execute in paper trading

Usage:
    python quick_trade.py AAPL              # Quick analysis
    python quick_trade.py AAPL --execute    # Execute in paper trader
    python quick_trade.py AAPL --risk 1.5   # Custom risk % per trade
    python quick_trade.py AAPL --capital 50000  # Custom capital
"""

import argparse
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

# Try to import dependencies
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

# Import local modules
import sys
sys.path.insert(0, str(Path(__file__).parent))

try:
    from src.signals.unified_scorer import UnifiedSignalScorer
    from src.market_data.live_fetcher import LiveMarketFetcher
    SCORER_AVAILABLE = True
except ImportError:
    SCORER_AVAILABLE = False


class QuickTradePlanner:
    """Fast trade planning with position sizing."""

    def __init__(
        self,
        capital: float = 10000,
        risk_per_trade: float = 2.0,
        max_position_pct: float = 20.0
    ):
        self.capital = capital
        self.risk_per_trade = risk_per_trade  # % of capital to risk
        self.max_position_pct = max_position_pct  # Max % in single position

        self.paper_db = Path(__file__).parent / "data" / "paper_trading.db"

        if SCORER_AVAILABLE:
            self.fetcher = LiveMarketFetcher()
            self.scorer = UnifiedSignalScorer()

    def get_portfolio_capital(self) -> Optional[float]:
        """Get capital from paper trading portfolio if available."""
        if not self.paper_db.exists():
            return None

        try:
            with sqlite3.connect(self.paper_db) as conn:
                row = conn.execute(
                    "SELECT cash, equity FROM portfolio_state WHERE id = 1"
                ).fetchone()
                if row:
                    return row[0]  # Return available cash
        except Exception:
            pass
        return None

    def get_current_price(self, symbol: str) -> Optional[float]:
        """Get current price for symbol."""
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="1d")
            if not data.empty:
                return data['Close'].iloc[-1]
        except Exception:
            pass
        return None

    def get_signal(self, symbol: str) -> Optional[Dict]:
        """Get trading signal for symbol."""
        if not SCORER_AVAILABLE:
            return None

        try:
            df = self.fetcher.fetch(symbol, period="60d", interval="1h")
            if df is None or df.empty:
                return None

            signal = self.scorer.score(df)
            return signal
        except Exception:
            return None

    def calculate_position(
        self,
        price: float,
        stop_loss: float,
        direction: str
    ) -> Dict[str, Any]:
        """Calculate position size based on risk."""
        # Risk amount in dollars
        risk_amount = self.capital * (self.risk_per_trade / 100)

        # Risk per share
        if direction == 'long':
            risk_per_share = price - stop_loss
        else:
            risk_per_share = stop_loss - price

        if risk_per_share <= 0:
            return {'shares': 0, 'error': 'Invalid stop loss'}

        # Calculate shares
        shares = int(risk_amount / risk_per_share)

        # Check max position limit
        max_position_value = self.capital * (self.max_position_pct / 100)
        max_shares_by_limit = int(max_position_value / price)

        if shares > max_shares_by_limit:
            shares = max_shares_by_limit

        # Calculate values
        position_value = shares * price
        actual_risk = shares * risk_per_share
        position_pct = (position_value / self.capital) * 100

        return {
            'shares': shares,
            'position_value': position_value,
            'position_pct': position_pct,
            'risk_amount': actual_risk,
            'risk_per_share': risk_per_share,
            'limited_by': 'position_size' if shares == max_shares_by_limit else 'risk'
        }

    def plan_trade(self, symbol: str) -> Dict[str, Any]:
        """Generate complete trade plan for symbol."""
        result = {
            'symbol': symbol.upper(),
            'timestamp': datetime.now().isoformat(),
            'success': False
        }

        # Get current price
        price = self.get_current_price(symbol)
        if price is None:
            result['error'] = 'Could not fetch price'
            return result

        result['price'] = price

        # Get signal
        signal = self.get_signal(symbol)
        if signal is None:
            result['error'] = 'Could not generate signal'
            return result

        result['signal'] = signal
        result['score'] = signal.get('score', 0)
        result['direction'] = signal.get('direction', 'NEUTRAL')
        result['entry_quality'] = signal.get('entry_quality', 'N/A')

        # Get trade parameters
        if signal.get('direction') in ['LONG', 'STRONG_LONG']:
            direction = 'long'
            entry = signal.get('entry', price)
            stop = signal.get('stop_loss', entry * 0.97)
            target = signal.get('target', entry * 1.06)
        elif signal.get('direction') in ['SHORT', 'STRONG_SHORT']:
            direction = 'short'
            entry = signal.get('entry', price)
            stop = signal.get('stop_loss', entry * 1.03)
            target = signal.get('target', entry * 0.94)
        else:
            result['recommendation'] = 'NO_TRADE'
            result['reason'] = 'Neutral signal - no clear direction'
            result['success'] = True
            return result

        # Calculate position size
        position = self.calculate_position(entry, stop, direction)

        result['direction_str'] = direction.upper()
        result['entry'] = entry
        result['stop_loss'] = stop
        result['target'] = target
        result['position'] = position

        # Calculate risk/reward
        if direction == 'long':
            reward = target - entry
            risk = entry - stop
        else:
            reward = entry - target
            risk = stop - entry

        result['risk_reward'] = reward / risk if risk > 0 else 0

        # Generate recommendation
        score = abs(signal.get('score', 0))
        quality = signal.get('entry_quality', 'POOR')

        if score >= 40 and quality in ['EXCELLENT', 'GOOD']:
            result['recommendation'] = 'TRADE'
            result['confidence'] = 'HIGH'
        elif score >= 25 and quality in ['EXCELLENT', 'GOOD', 'FAIR']:
            result['recommendation'] = 'TRADE'
            result['confidence'] = 'MEDIUM'
        elif score >= 15:
            result['recommendation'] = 'WATCH'
            result['confidence'] = 'LOW'
        else:
            result['recommendation'] = 'SKIP'
            result['confidence'] = 'NONE'

        result['success'] = True
        return result

    def execute_paper_trade(self, plan: Dict) -> bool:
        """Execute trade in paper trading system."""
        if not plan.get('success') or plan.get('recommendation') != 'TRADE':
            return False

        if not self.paper_db.exists():
            print("  Paper trading database not found. Run paper_trader.py first.")
            return False

        try:
            # Import paper trading module
            from src.paper_trading.portfolio import PaperPortfolio

            portfolio = PaperPortfolio()

            # Execute the trade
            success = portfolio.enter_position(
                symbol=plan['symbol'],
                direction=plan['direction_str'].lower(),
                entry_price=plan['entry'],
                shares=plan['position']['shares'],
                stop_loss=plan['stop_loss'],
                target=plan['target'],
                signal_score=plan['score']
            )

            return success
        except Exception as e:
            print(f"  Error executing trade: {e}")
            return False

    def print_plan(self, plan: Dict, show_execute_hint: bool = True):
        """Print trade plan in readable format."""
        print("\n" + "=" * 60)
        print(f"  QUICK TRADE PLAN: {plan['symbol']}")
        print("=" * 60)

        if not plan.get('success'):
            print(f"\n  ERROR: {plan.get('error', 'Unknown error')}")
            return

        # Price and Signal
        print(f"\n  Price:    ${plan['price']:.2f}")
        print(f"  Score:    {plan['score']:+.0f}")
        print(f"  Signal:   {plan['direction']}")
        print(f"  Quality:  {plan['entry_quality']}")

        if plan.get('recommendation') == 'NO_TRADE':
            print(f"\n  RECOMMENDATION: NO TRADE")
            print(f"  Reason: {plan.get('reason', 'Neutral signal')}")
            print("=" * 60)
            return

        # Trade Details
        print("\n" + "-" * 60)
        direction = plan['direction_str']
        arrow = "↑" if direction == "LONG" else "↓"

        print(f"  Direction: {arrow} {direction}")
        print(f"  Entry:     ${plan['entry']:.2f}")
        print(f"  Stop:      ${plan['stop_loss']:.2f}")
        print(f"  Target:    ${plan['target']:.2f}")
        print(f"  R:R:       1:{plan['risk_reward']:.1f}")

        # Position Size
        pos = plan['position']
        print("\n" + "-" * 60)
        print(f"  POSITION SIZING (${self.capital:,.0f} capital, {self.risk_per_trade}% risk)")
        print("-" * 60)
        print(f"  Shares:    {pos['shares']}")
        print(f"  Value:     ${pos['position_value']:,.2f} ({pos['position_pct']:.1f}% of capital)")
        print(f"  Risk:      ${pos['risk_amount']:.2f} ({pos['risk_amount']/self.capital*100:.1f}% of capital)")
        print(f"  Limited:   {pos['limited_by'].replace('_', ' ').title()}")

        # Recommendation
        print("\n" + "-" * 60)
        rec = plan['recommendation']
        conf = plan['confidence']

        if rec == 'TRADE':
            print(f"  ✓ RECOMMENDATION: TRADE ({conf} confidence)")
        elif rec == 'WATCH':
            print(f"  ◐ RECOMMENDATION: WATCH ({conf} confidence)")
        else:
            print(f"  ✗ RECOMMENDATION: SKIP")

        print("=" * 60)

        if show_execute_hint and rec == 'TRADE':
            print(f"\n  To execute: python quick_trade.py {plan['symbol']} --execute")


def main():
    parser = argparse.ArgumentParser(
        description='Quick trade planning with position sizing'
    )
    parser.add_argument('symbol', type=str, help='Stock symbol to analyze')
    parser.add_argument('--execute', '-x', action='store_true',
                        help='Execute trade in paper trading')
    parser.add_argument('--risk', '-r', type=float, default=2.0,
                        help='Risk per trade as %% of capital (default: 2.0)')
    parser.add_argument('--capital', '-c', type=float, default=None,
                        help='Trading capital (default: from paper trader or 10000)')
    parser.add_argument('--max-position', '-m', type=float, default=20.0,
                        help='Max position size as %% of capital (default: 20)')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    if not YFINANCE_AVAILABLE:
        print("Error: yfinance required. Install with: pip install yfinance")
        return

    # Create planner
    planner = QuickTradePlanner(
        capital=args.capital or 10000,
        risk_per_trade=args.risk,
        max_position_pct=args.max_position
    )

    # Try to get capital from paper portfolio
    if args.capital is None:
        portfolio_capital = planner.get_portfolio_capital()
        if portfolio_capital:
            planner.capital = portfolio_capital
            print(f"Using paper trading capital: ${portfolio_capital:,.2f}")

    # Generate plan
    plan = planner.plan_trade(args.symbol)

    if args.json:
        import json
        print(json.dumps(plan, indent=2, default=str))
        return

    # Print plan
    planner.print_plan(plan, show_execute_hint=not args.execute)

    # Execute if requested
    if args.execute:
        if plan.get('recommendation') != 'TRADE':
            print("\n  Cannot execute: recommendation is not TRADE")
            return

        print("\n  Executing trade in paper portfolio...")
        success = planner.execute_paper_trade(plan)

        if success:
            print("  ✓ Trade executed successfully!")
            print(f"  Run 'python paper_trader.py --status' to see position")
        else:
            print("  ✗ Trade execution failed")


if __name__ == '__main__':
    main()
