#!/usr/bin/env python3
"""
Position Risk Calculator
========================
Calculate exact risk for any trade before entering.
Proper position sizing is the #1 factor in long-term survival.

Calculates:
- Dollar risk per trade
- Shares to buy based on risk
- Portfolio impact
- Risk/reward ratio
- Break-even probability needed

Usage:
    python risk_calculator.py AAPL 150 145 160    # symbol entry stop target
    python risk_calculator.py AAPL --auto         # Auto-calculate from signal
    python risk_calculator.py --portfolio         # Portfolio risk summary
    python risk_calculator.py --max-loss 500      # Size for max $500 loss
"""

import argparse
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


@dataclass
class TradeRisk:
    """Risk analysis for a single trade."""
    symbol: str
    direction: str
    entry_price: float
    stop_price: float
    target_price: float

    # Calculated values
    risk_per_share: float
    reward_per_share: float
    risk_reward_ratio: float

    # Position sizing
    shares: int
    position_value: float
    dollar_risk: float
    dollar_reward: float

    # Portfolio context
    portfolio_risk_pct: float
    portfolio_exposure_pct: float

    # Probabilities
    breakeven_winrate: float  # Win rate needed to break even


@dataclass
class PortfolioRisk:
    """Risk analysis for entire portfolio."""
    total_equity: float
    total_exposure: float
    exposure_pct: float
    cash: float

    # Risk metrics
    total_risk_at_stops: float
    risk_pct_at_stops: float
    max_daily_loss: float

    # Position breakdown
    positions: List[Dict]

    # Health indicators
    is_overexposed: bool
    is_concentrated: bool
    warning_messages: List[str]


class RiskCalculator:
    """Calculate and analyze trading risk."""

    # Risk parameters
    MAX_PORTFOLIO_RISK_PCT = 2.0  # Max % to risk per trade
    MAX_POSITION_PCT = 20.0  # Max position size as % of portfolio
    MAX_TOTAL_EXPOSURE_PCT = 80.0  # Max total exposure
    MAX_DAILY_LOSS_PCT = 5.0  # Circuit breaker

    def __init__(self, portfolio_value: float = 10000.0):
        self.portfolio_value = portfolio_value
        self.project_dir = Path(__file__).parent
        self.data_dir = self.project_dir / "data"
        self.paper_db = self.data_dir / "paper_trading.db"
        self.signals_db = self.data_dir / "signals.db"

        # Try to load actual portfolio value
        self._load_portfolio_value()

    def _load_portfolio_value(self):
        """Load portfolio value from paper trading database."""
        if not self.paper_db.exists():
            return

        try:
            with sqlite3.connect(self.paper_db) as conn:
                row = conn.execute(
                    "SELECT equity FROM portfolio_state WHERE id = 1"
                ).fetchone()
                if row:
                    self.portfolio_value = row[0]
        except Exception:
            pass

    def calculate_trade_risk(
        self,
        symbol: str,
        entry_price: float,
        stop_price: float,
        target_price: float,
        direction: str = 'long',
        risk_pct: float = None
    ) -> TradeRisk:
        """Calculate complete risk analysis for a trade."""

        if risk_pct is None:
            risk_pct = self.MAX_PORTFOLIO_RISK_PCT

        # Calculate risk per share
        if direction == 'long':
            risk_per_share = entry_price - stop_price
            reward_per_share = target_price - entry_price
        else:
            risk_per_share = stop_price - entry_price
            reward_per_share = entry_price - target_price

        # Validate
        if risk_per_share <= 0:
            raise ValueError("Stop price must create positive risk (stop below entry for long)")
        if reward_per_share <= 0:
            raise ValueError("Target price must create positive reward")

        # Risk/Reward ratio
        risk_reward_ratio = reward_per_share / risk_per_share

        # Position sizing based on risk
        max_dollar_risk = self.portfolio_value * (risk_pct / 100)
        shares = int(max_dollar_risk / risk_per_share)

        # Ensure position doesn't exceed max position size
        max_position_value = self.portfolio_value * (self.MAX_POSITION_PCT / 100)
        max_shares_by_position = int(max_position_value / entry_price)
        shares = min(shares, max_shares_by_position)

        # Must have at least 1 share
        shares = max(1, shares)

        # Calculate actual values
        position_value = shares * entry_price
        dollar_risk = shares * risk_per_share
        dollar_reward = shares * reward_per_share

        # Portfolio context
        portfolio_risk_pct = (dollar_risk / self.portfolio_value) * 100
        portfolio_exposure_pct = (position_value / self.portfolio_value) * 100

        # Break-even win rate needed
        # If R:R is 2:1, you only need to win 33% of time to break even
        # Formula: breakeven = 1 / (1 + R/R)
        breakeven_winrate = (1 / (1 + risk_reward_ratio)) * 100

        return TradeRisk(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            stop_price=stop_price,
            target_price=target_price,
            risk_per_share=risk_per_share,
            reward_per_share=reward_per_share,
            risk_reward_ratio=risk_reward_ratio,
            shares=shares,
            position_value=position_value,
            dollar_risk=dollar_risk,
            dollar_reward=dollar_reward,
            portfolio_risk_pct=portfolio_risk_pct,
            portfolio_exposure_pct=portfolio_exposure_pct,
            breakeven_winrate=breakeven_winrate
        )

    def calculate_shares_for_max_loss(
        self,
        entry_price: float,
        stop_price: float,
        max_loss: float,
        direction: str = 'long'
    ) -> Tuple[int, float]:
        """Calculate shares to buy for a specific max loss."""
        if direction == 'long':
            risk_per_share = entry_price - stop_price
        else:
            risk_per_share = stop_price - entry_price

        if risk_per_share <= 0:
            return 0, 0

        shares = int(max_loss / risk_per_share)
        position_value = shares * entry_price

        return shares, position_value

    def get_auto_trade_params(self, symbol: str) -> Optional[Dict]:
        """Get trade parameters from recent signal."""
        if not self.signals_db.exists():
            return None

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute("""
                    SELECT * FROM signals
                    WHERE symbol = ?
                    ORDER BY timestamp DESC
                    LIMIT 1
                """, (symbol,)).fetchone()

                if row:
                    return dict(row)
        except Exception:
            pass

        return None

    def get_current_price(self, symbol: str) -> Optional[float]:
        """Get current price for symbol."""
        if not YFINANCE_AVAILABLE:
            return None

        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period='1d')
            if not data.empty:
                return data['Close'].iloc[-1]
        except Exception:
            pass

        return None

    def analyze_portfolio_risk(self) -> PortfolioRisk:
        """Analyze risk of current portfolio."""
        positions = []
        total_exposure = 0
        total_risk_at_stops = 0
        warnings = []

        if self.paper_db.exists():
            try:
                with sqlite3.connect(self.paper_db) as conn:
                    conn.row_factory = sqlite3.Row

                    # Get portfolio state
                    state = conn.execute(
                        "SELECT * FROM portfolio_state WHERE id = 1"
                    ).fetchone()

                    if state:
                        self.portfolio_value = state['equity']
                        cash = state['cash']
                    else:
                        cash = self.portfolio_value

                    # Get open positions
                    rows = conn.execute(
                        "SELECT * FROM positions WHERE status = 'open'"
                    ).fetchall()

                    for row in rows:
                        pos = dict(row)
                        symbol = pos['symbol']
                        shares = pos.get('shares', 0) or 0
                        entry = pos.get('entry_price', 0) or 0
                        stop = pos.get('stop_loss', 0) or 0
                        direction = pos.get('direction', 'long')

                        # Get current price
                        current = self.get_current_price(symbol) or entry
                        position_value = shares * current
                        total_exposure += position_value

                        # Calculate risk to stop
                        if direction == 'long' and stop > 0:
                            risk = (current - stop) * shares
                        elif direction == 'short' and stop > 0:
                            risk = (stop - current) * shares
                        else:
                            risk = position_value * 0.08  # Assume 8% stop

                        total_risk_at_stops += risk

                        positions.append({
                            'symbol': symbol,
                            'direction': direction,
                            'shares': shares,
                            'entry': entry,
                            'current': current,
                            'value': position_value,
                            'risk_to_stop': risk,
                            'pnl': (current - entry) * shares if direction == 'long' else (entry - current) * shares
                        })

            except Exception as e:
                warnings.append(f"Error reading portfolio: {e}")
                cash = self.portfolio_value
        else:
            cash = self.portfolio_value

        # Calculate metrics
        exposure_pct = (total_exposure / self.portfolio_value * 100) if self.portfolio_value > 0 else 0
        risk_pct_at_stops = (total_risk_at_stops / self.portfolio_value * 100) if self.portfolio_value > 0 else 0
        max_daily_loss = self.portfolio_value * (self.MAX_DAILY_LOSS_PCT / 100)

        # Check health
        is_overexposed = exposure_pct > self.MAX_TOTAL_EXPOSURE_PCT

        # Check concentration
        is_concentrated = False
        for pos in positions:
            pos_pct = (pos['value'] / self.portfolio_value * 100) if self.portfolio_value > 0 else 0
            if pos_pct > self.MAX_POSITION_PCT:
                is_concentrated = True
                warnings.append(f"{pos['symbol']} is {pos_pct:.1f}% of portfolio (max {self.MAX_POSITION_PCT}%)")

        if is_overexposed:
            warnings.append(f"Total exposure {exposure_pct:.1f}% exceeds {self.MAX_TOTAL_EXPOSURE_PCT}% limit")

        if risk_pct_at_stops > self.MAX_DAILY_LOSS_PCT:
            warnings.append(f"Risk at stops {risk_pct_at_stops:.1f}% exceeds daily loss limit {self.MAX_DAILY_LOSS_PCT}%")

        return PortfolioRisk(
            total_equity=self.portfolio_value,
            total_exposure=total_exposure,
            exposure_pct=exposure_pct,
            cash=cash,
            total_risk_at_stops=total_risk_at_stops,
            risk_pct_at_stops=risk_pct_at_stops,
            max_daily_loss=max_daily_loss,
            positions=positions,
            is_overexposed=is_overexposed,
            is_concentrated=is_concentrated,
            warning_messages=warnings
        )

    def print_trade_risk(self, risk: TradeRisk):
        """Print trade risk analysis."""
        print("\n" + "=" * 60)
        print(f"  TRADE RISK ANALYSIS: {risk.symbol}")
        print("=" * 60)

        print(f"\n  Direction:     {risk.direction.upper()}")
        print(f"  Entry Price:   ${risk.entry_price:.2f}")
        print(f"  Stop Loss:     ${risk.stop_price:.2f}")
        print(f"  Target:        ${risk.target_price:.2f}")

        print(f"\n  RISK/REWARD:")
        print("-" * 60)
        print(f"  Risk per Share:   ${risk.risk_per_share:.2f}")
        print(f"  Reward per Share: ${risk.reward_per_share:.2f}")
        print(f"  Risk/Reward:      1:{risk.risk_reward_ratio:.2f}")

        # Visual R:R
        rr = min(risk.risk_reward_ratio, 5)
        bar = "[" + "#" * int(rr * 10) + " " * (50 - int(rr * 10)) + "]"
        print(f"  {bar}")

        print(f"\n  POSITION SIZING:")
        print("-" * 60)
        print(f"  Recommended Shares: {risk.shares}")
        print(f"  Position Value:     ${risk.position_value:,.2f}")
        print(f"  Dollar at Risk:     ${risk.dollar_risk:.2f}")
        print(f"  Potential Reward:   ${risk.dollar_reward:.2f}")

        print(f"\n  PORTFOLIO IMPACT:")
        print("-" * 60)
        print(f"  Portfolio Value:    ${self.portfolio_value:,.2f}")
        print(f"  Risk % of Portfolio:{risk.portfolio_risk_pct:.2f}%")
        print(f"  Position % of Port: {risk.portfolio_exposure_pct:.1f}%")

        print(f"\n  PROBABILITY:")
        print("-" * 60)
        print(f"  Break-even Win Rate: {risk.breakeven_winrate:.1f}%")
        print(f"  (You need to win {risk.breakeven_winrate:.1f}% of time to break even)")

        # Quick assessment
        print(f"\n  ASSESSMENT:")
        print("-" * 60)

        if risk.risk_reward_ratio >= 2:
            print("  [OK] Excellent R:R ratio (2:1 or better)")
        elif risk.risk_reward_ratio >= 1.5:
            print("  [OK] Good R:R ratio (1.5:1 or better)")
        elif risk.risk_reward_ratio >= 1:
            print("  [!!] Marginal R:R ratio (aim for 1.5:1+)")
        else:
            print("  [XX] Poor R:R ratio (risk > reward)")

        if risk.portfolio_risk_pct <= 2:
            print("  [OK] Conservative position size")
        elif risk.portfolio_risk_pct <= 3:
            print("  [!!] Moderate position size")
        else:
            print("  [XX] Position size too large")

        print("\n" + "=" * 60)

    def print_portfolio_risk(self, risk: PortfolioRisk):
        """Print portfolio risk analysis."""
        print("\n" + "=" * 60)
        print("  PORTFOLIO RISK ANALYSIS")
        print("=" * 60)

        print(f"\n  Total Equity:    ${risk.total_equity:,.2f}")
        print(f"  Cash Available:  ${risk.cash:,.2f}")
        print(f"  Total Exposure:  ${risk.total_exposure:,.2f} ({risk.exposure_pct:.1f}%)")

        print(f"\n  RISK METRICS:")
        print("-" * 60)
        print(f"  Risk at All Stops:   ${risk.total_risk_at_stops:,.2f} ({risk.risk_pct_at_stops:.1f}%)")
        print(f"  Max Daily Loss:      ${risk.max_daily_loss:,.2f} ({self.MAX_DAILY_LOSS_PCT}%)")

        if risk.positions:
            print(f"\n  OPEN POSITIONS ({len(risk.positions)}):")
            print("-" * 60)
            print(f"  {'Symbol':<8} {'Dir':>5} {'Value':>10} {'Risk':>10} {'P&L':>10}")
            print("-" * 60)

            for pos in risk.positions:
                pnl_str = f"${pos['pnl']:+,.2f}"
                print(f"  {pos['symbol']:<8} {pos['direction']:>5} "
                      f"${pos['value']:>9,.2f} ${pos['risk_to_stop']:>9,.2f} {pnl_str:>10}")
        else:
            print("\n  No open positions")

        if risk.warning_messages:
            print(f"\n  WARNINGS:")
            print("-" * 60)
            for warning in risk.warning_messages:
                print(f"  [!!] {warning}")
        else:
            print(f"\n  [OK] Portfolio risk within limits")

        print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description='Position risk calculator')
    parser.add_argument('symbol', nargs='?', help='Symbol to analyze')
    parser.add_argument('entry', nargs='?', type=float, help='Entry price')
    parser.add_argument('stop', nargs='?', type=float, help='Stop price')
    parser.add_argument('target', nargs='?', type=float, help='Target price')
    parser.add_argument('--direction', '-d', choices=['long', 'short'], default='long',
                        help='Trade direction')
    parser.add_argument('--auto', '-a', action='store_true',
                        help='Auto-get parameters from recent signal')
    parser.add_argument('--portfolio', '-p', action='store_true',
                        help='Show portfolio risk summary')
    parser.add_argument('--max-loss', '-m', type=float,
                        help='Calculate shares for max dollar loss')
    parser.add_argument('--capital', '-c', type=float, default=10000,
                        help='Portfolio capital (default: from paper trading or $10000)')
    parser.add_argument('--risk-pct', '-r', type=float, default=2.0,
                        help='Risk percentage per trade (default: 2%%)')

    args = parser.parse_args()

    calc = RiskCalculator(portfolio_value=args.capital)

    if args.portfolio:
        risk = calc.analyze_portfolio_risk()
        calc.print_portfolio_risk(risk)
        return

    if not args.symbol:
        # Show portfolio risk if no symbol given
        risk = calc.analyze_portfolio_risk()
        calc.print_portfolio_risk(risk)
        return

    if args.auto:
        # Get params from signal
        signal = calc.get_auto_trade_params(args.symbol)
        if signal:
            entry = signal.get('entry_price', 0)
            stop = signal.get('stop_loss', 0)
            target = signal.get('target', 0)
            direction = 'long' if signal.get('score', 0) > 0 else 'short'

            if entry and stop and target:
                risk = calc.calculate_trade_risk(
                    args.symbol, entry, stop, target,
                    direction=direction,
                    risk_pct=args.risk_pct
                )
                calc.print_trade_risk(risk)
            else:
                print(f"Signal found but missing price data")
                print(f"Entry: {entry}, Stop: {stop}, Target: {target}")
        else:
            print(f"No recent signal found for {args.symbol}")
        return

    if args.max_loss and args.entry and args.stop:
        shares, value = calc.calculate_shares_for_max_loss(
            args.entry, args.stop, args.max_loss, args.direction
        )
        print(f"\nFor max loss of ${args.max_loss:.2f}:")
        print(f"  Buy {shares} shares at ${args.entry:.2f}")
        print(f"  Position value: ${value:,.2f}")
        print(f"  Stop at: ${args.stop:.2f}")
        return

    if args.entry and args.stop and args.target:
        try:
            risk = calc.calculate_trade_risk(
                args.symbol, args.entry, args.stop, args.target,
                direction=args.direction,
                risk_pct=args.risk_pct
            )
            calc.print_trade_risk(risk)
        except ValueError as e:
            print(f"Error: {e}")
    else:
        # Get current price and suggest
        price = calc.get_current_price(args.symbol)
        if price:
            print(f"\n{args.symbol} current price: ${price:.2f}")
            print(f"\nUsage: python risk_calculator.py {args.symbol} <entry> <stop> <target>")
            print(f"Example (long): python risk_calculator.py {args.symbol} {price:.2f} {price*0.95:.2f} {price*1.10:.2f}")
            print(f"Example (short): python risk_calculator.py {args.symbol} {price:.2f} {price*1.05:.2f} {price*0.90:.2f} --direction short")
        else:
            print(f"Usage: python risk_calculator.py {args.symbol} <entry> <stop> <target>")


if __name__ == '__main__':
    main()
