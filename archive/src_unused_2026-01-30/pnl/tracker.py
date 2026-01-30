#!/usr/bin/env python3
"""
Real-Time P&L Tracker
=====================
Tracks portfolio P&L in real-time with detailed breakdowns.
"""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class Position:
    """Represents an open position."""

    symbol: str
    shares: int
    entry_price: float
    entry_time: datetime
    current_price: float
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    direction: str = "long"  # "long" or "short"
    notes: str = ""

    @property
    def market_value(self) -> float:
        """Current market value of position."""
        return self.shares * self.current_price

    @property
    def cost_basis(self) -> float:
        """Original cost of position."""
        return self.shares * self.entry_price

    @property
    def unrealized_pnl(self) -> float:
        """Unrealized P&L."""
        if self.direction == "long":
            return (self.current_price - self.entry_price) * self.shares
        else:
            return (self.entry_price - self.current_price) * self.shares

    @property
    def unrealized_pnl_pct(self) -> float:
        """Unrealized P&L as percentage."""
        if self.cost_basis == 0:
            return 0.0
        return (self.unrealized_pnl / self.cost_basis) * 100

    @property
    def days_held(self) -> int:
        """Number of days position has been held."""
        return (datetime.now() - self.entry_time).days


@dataclass
class ClosedTrade:
    """Represents a closed trade."""

    symbol: str
    shares: int
    entry_price: float
    exit_price: float
    entry_time: datetime
    exit_time: datetime
    direction: str = "long"
    commission: float = 0.0
    slippage: float = 0.0
    notes: str = ""

    @property
    def gross_pnl(self) -> float:
        """Gross P&L before costs."""
        if self.direction == "long":
            return (self.exit_price - self.entry_price) * self.shares
        else:
            return (self.entry_price - self.exit_price) * self.shares

    @property
    def net_pnl(self) -> float:
        """Net P&L after costs."""
        return self.gross_pnl - self.commission - (self.slippage * self.shares)

    @property
    def pnl_pct(self) -> float:
        """P&L as percentage."""
        cost = self.shares * self.entry_price
        return (self.net_pnl / cost * 100) if cost > 0 else 0.0

    @property
    def hold_time(self) -> timedelta:
        """Time position was held."""
        return self.exit_time - self.entry_time

    @property
    def is_winner(self) -> bool:
        """Whether trade was profitable."""
        return self.net_pnl > 0


@dataclass
class DailyPnL:
    """Daily P&L summary."""

    date: date
    starting_value: float
    ending_value: float
    realized_pnl: float
    unrealized_pnl: float
    trades_opened: int = 0
    trades_closed: int = 0
    winners: int = 0
    losers: int = 0
    commissions: float = 0.0

    @property
    def total_pnl(self) -> float:
        return self.realized_pnl + self.unrealized_pnl

    @property
    def pnl_pct(self) -> float:
        if self.starting_value == 0:
            return 0.0
        return (self.total_pnl / self.starting_value) * 100


class PnLTracker:
    """
    Real-time P&L tracking with comprehensive analytics.

    Features:
    - Real-time unrealized P&L
    - Daily/weekly/monthly summaries
    - Position-level breakdown
    - Win/loss statistics
    - Drawdown tracking
    """

    def __init__(self, initial_capital: float = 100000.0):
        """
        Initialize the tracker.

        Args:
            initial_capital: Starting capital
        """
        self.initial_capital = initial_capital
        self.current_cash = initial_capital

        # Positions
        self.positions: Dict[str, Position] = {}
        self.closed_trades: List[ClosedTrade] = []

        # Daily tracking
        self.daily_pnl: Dict[date, DailyPnL] = {}

        # High water mark for drawdown
        self.high_water_mark = initial_capital
        self.max_drawdown = 0.0
        self.max_drawdown_date: Optional[date] = None

    @property
    def portfolio_value(self) -> float:
        """Total portfolio value (cash + positions)."""
        positions_value = sum(p.market_value for p in self.positions.values())
        return self.current_cash + positions_value

    @property
    def total_unrealized_pnl(self) -> float:
        """Total unrealized P&L across all positions."""
        return sum(p.unrealized_pnl for p in self.positions.values())

    @property
    def total_realized_pnl(self) -> float:
        """Total realized P&L from closed trades."""
        return sum(t.net_pnl for t in self.closed_trades)

    @property
    def total_pnl(self) -> float:
        """Total P&L (realized + unrealized)."""
        return self.total_realized_pnl + self.total_unrealized_pnl

    @property
    def total_return_pct(self) -> float:
        """Total return as percentage of initial capital."""
        return (
            (self.portfolio_value - self.initial_capital) / self.initial_capital
        ) * 100

    @property
    def current_drawdown(self) -> float:
        """Current drawdown from high water mark."""
        if self.high_water_mark == 0:
            return 0.0
        return (
            (self.high_water_mark - self.portfolio_value) / self.high_water_mark
        ) * 100

    def update_price(self, symbol: str, price: float) -> Optional[Dict[str, Any]]:
        """
        Update position price and recalculate P&L.

        Args:
            symbol: Trading symbol
            price: Current price

        Returns:
            Updated position info or None if no position
        """
        if symbol not in self.positions:
            return None

        position = self.positions[symbol]
        old_pnl = position.unrealized_pnl
        position.current_price = price
        new_pnl = position.unrealized_pnl

        # Update high water mark
        if self.portfolio_value > self.high_water_mark:
            self.high_water_mark = self.portfolio_value

        # Track max drawdown
        current_dd = self.current_drawdown
        if current_dd > self.max_drawdown:
            self.max_drawdown = current_dd
            self.max_drawdown_date = datetime.now().date()

        return {
            "symbol": symbol,
            "shares": position.shares,
            "entry_price": position.entry_price,
            "current_price": price,
            "unrealized_pnl": new_pnl,
            "unrealized_pnl_pct": position.unrealized_pnl_pct,
            "pnl_change": new_pnl - old_pnl,
        }

    def open_position(
        self,
        symbol: str,
        shares: int,
        price: float,
        direction: str = "long",
        stop_loss: Optional[float] = None,
        target: Optional[float] = None,
        notes: str = "",
    ) -> Dict[str, Any]:
        """
        Open a new position.

        Args:
            symbol: Trading symbol
            shares: Number of shares
            price: Entry price
            direction: 'long' or 'short'
            stop_loss: Stop loss price
            target: Target price
            notes: Trade notes

        Returns:
            Position info
        """
        cost = shares * price

        if symbol in self.positions:
            # Add to existing position
            existing = self.positions[symbol]
            total_shares = existing.shares + shares
            avg_price = (existing.cost_basis + cost) / total_shares
            existing.shares = total_shares
            existing.entry_price = avg_price
            position = existing
        else:
            # New position
            position = Position(
                symbol=symbol,
                shares=shares,
                entry_price=price,
                entry_time=datetime.now(),
                current_price=price,
                stop_loss=stop_loss,
                target=target,
                direction=direction,
                notes=notes,
            )
            self.positions[symbol] = position

        # Adjust cash
        self.current_cash -= cost

        # Update daily tracking
        self._update_daily_stats(trades_opened=1)

        logger.info(f"Opened {direction} position: {shares} {symbol} @ ${price:.2f}")

        return {
            "symbol": symbol,
            "shares": position.shares,
            "entry_price": position.entry_price,
            "cost": cost,
            "remaining_cash": self.current_cash,
        }

    def close_position(
        self,
        symbol: str,
        price: float,
        shares: Optional[int] = None,
        commission: float = 0.0,
        slippage: float = 0.0,
        notes: str = "",
    ) -> Optional[Dict[str, Any]]:
        """
        Close a position (fully or partially).

        Args:
            symbol: Trading symbol
            price: Exit price
            shares: Shares to close (None = close all)
            commission: Commission cost
            slippage: Slippage cost per share
            notes: Trade notes

        Returns:
            Trade result or None if no position
        """
        if symbol not in self.positions:
            logger.warning(f"No position in {symbol} to close")
            return None

        position = self.positions[symbol]
        close_shares = shares or position.shares

        if close_shares > position.shares:
            logger.warning(
                f"Cannot close {close_shares} shares, only have {position.shares}"
            )
            close_shares = position.shares

        # Create closed trade record
        trade = ClosedTrade(
            symbol=symbol,
            shares=close_shares,
            entry_price=position.entry_price,
            exit_price=price,
            entry_time=position.entry_time,
            exit_time=datetime.now(),
            direction=position.direction,
            commission=commission,
            slippage=slippage,
            notes=notes,
        )
        self.closed_trades.append(trade)

        # Adjust position
        if close_shares == position.shares:
            del self.positions[symbol]
        else:
            position.shares -= close_shares

        # Adjust cash (different handling for LONG vs SHORT)
        if position.direction == "long":
            # LONG close: sell shares at exit price
            proceeds = close_shares * price - commission
        else:
            # SHORT close: return margin (entry value) + gross P&L - commission
            gross_pnl = (position.entry_price - price) * close_shares
            proceeds = close_shares * position.entry_price + gross_pnl - commission
        self.current_cash += proceeds

        # Update daily tracking
        self._update_daily_stats(
            trades_closed=1,
            realized_pnl=trade.net_pnl,
            commissions=commission,
            is_winner=trade.is_winner,
        )

        logger.info(
            f"Closed {position.direction} position: {close_shares} {symbol} @ ${price:.2f}, "
            f"P&L: ${trade.net_pnl:.2f} ({trade.pnl_pct:.2f}%)"
        )

        return {
            "symbol": symbol,
            "shares": close_shares,
            "entry_price": position.entry_price,
            "exit_price": price,
            "gross_pnl": trade.gross_pnl,
            "net_pnl": trade.net_pnl,
            "pnl_pct": trade.pnl_pct,
            "hold_time": str(trade.hold_time),
            "is_winner": trade.is_winner,
        }

    def _update_daily_stats(
        self,
        trades_opened: int = 0,
        trades_closed: int = 0,
        realized_pnl: float = 0.0,
        commissions: float = 0.0,
        is_winner: Optional[bool] = None,
    ) -> None:
        """Update daily P&L statistics."""
        today = datetime.now().date()

        if today not in self.daily_pnl:
            self.daily_pnl[today] = DailyPnL(
                date=today,
                starting_value=self.portfolio_value,
                ending_value=self.portfolio_value,
                realized_pnl=0.0,
                unrealized_pnl=0.0,
            )

        daily = self.daily_pnl[today]
        daily.trades_opened += trades_opened
        daily.trades_closed += trades_closed
        daily.realized_pnl += realized_pnl
        daily.commissions += commissions
        daily.ending_value = self.portfolio_value
        daily.unrealized_pnl = self.total_unrealized_pnl

        if is_winner is not None:
            if is_winner:
                daily.winners += 1
            else:
                daily.losers += 1

    def get_position_summary(self) -> List[Dict[str, Any]]:
        """Get summary of all open positions."""
        return [
            {
                "symbol": p.symbol,
                "shares": p.shares,
                "direction": p.direction,
                "entry_price": p.entry_price,
                "current_price": p.current_price,
                "market_value": p.market_value,
                "unrealized_pnl": p.unrealized_pnl,
                "unrealized_pnl_pct": p.unrealized_pnl_pct,
                "days_held": p.days_held,
                "stop_loss": p.stop_loss,
                "target": p.target,
            }
            for p in self.positions.values()
        ]

    def get_portfolio_summary(self) -> Dict[str, Any]:
        """Get comprehensive portfolio summary."""
        positions = self.get_position_summary()

        # Calculate win rate
        winners = sum(1 for t in self.closed_trades if t.is_winner)
        total_trades = len(self.closed_trades)
        win_rate = (winners / total_trades * 100) if total_trades > 0 else 0

        # Calculate average win/loss
        winning_trades = [t.net_pnl for t in self.closed_trades if t.is_winner]
        losing_trades = [t.net_pnl for t in self.closed_trades if not t.is_winner]
        avg_win = sum(winning_trades) / len(winning_trades) if winning_trades else 0
        avg_loss = sum(losing_trades) / len(losing_trades) if losing_trades else 0

        # Calculate profit factor
        gross_profit = sum(winning_trades) if winning_trades else 0
        gross_loss = abs(sum(losing_trades)) if losing_trades else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        return {
            "initial_capital": self.initial_capital,
            "current_cash": self.current_cash,
            "positions_value": sum(p.market_value for p in self.positions.values()),
            "portfolio_value": self.portfolio_value,
            "total_realized_pnl": self.total_realized_pnl,
            "total_unrealized_pnl": self.total_unrealized_pnl,
            "total_pnl": self.total_pnl,
            "total_return_pct": self.total_return_pct,
            "high_water_mark": self.high_water_mark,
            "current_drawdown": self.current_drawdown,
            "max_drawdown": self.max_drawdown,
            "max_drawdown_date": str(self.max_drawdown_date)
            if self.max_drawdown_date
            else None,
            "total_trades": total_trades,
            "winners": winners,
            "losers": total_trades - winners,
            "win_rate": win_rate,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "profit_factor": profit_factor,
            "open_positions": len(self.positions),
            "positions": positions,
        }

    def get_daily_summary(self, days: int = 7) -> List[Dict[str, Any]]:
        """Get daily P&L for last N days."""
        sorted_dates = sorted(self.daily_pnl.keys(), reverse=True)[:days]
        return [
            {
                "date": str(d),
                "starting_value": self.daily_pnl[d].starting_value,
                "ending_value": self.daily_pnl[d].ending_value,
                "realized_pnl": self.daily_pnl[d].realized_pnl,
                "unrealized_pnl": self.daily_pnl[d].unrealized_pnl,
                "total_pnl": self.daily_pnl[d].total_pnl,
                "pnl_pct": self.daily_pnl[d].pnl_pct,
                "trades": self.daily_pnl[d].trades_closed,
                "win_rate": (
                    self.daily_pnl[d].winners
                    / (self.daily_pnl[d].winners + self.daily_pnl[d].losers)
                    * 100
                )
                if (self.daily_pnl[d].winners + self.daily_pnl[d].losers) > 0
                else 0,
            }
            for d in sorted_dates
        ]

    def to_json(self) -> str:
        """Export tracker state to JSON."""
        return json.dumps(
            {
                "initial_capital": self.initial_capital,
                "current_cash": self.current_cash,
                "high_water_mark": self.high_water_mark,
                "max_drawdown": self.max_drawdown,
                "positions": [
                    {
                        "symbol": p.symbol,
                        "shares": p.shares,
                        "entry_price": p.entry_price,
                        "entry_time": p.entry_time.isoformat(),
                        "current_price": p.current_price,
                        "direction": p.direction,
                        "stop_loss": p.stop_loss,
                        "target": p.target,
                    }
                    for p in self.positions.values()
                ],
                "closed_trades_count": len(self.closed_trades),
            },
            indent=2,
        )


def create_pnl_tracker(initial_capital: float = 100000.0) -> PnLTracker:
    """Create a new P&L tracker."""
    return PnLTracker(initial_capital)


if __name__ == "__main__":
    print("P&L Tracker Test")
    print("=" * 50)

    tracker = PnLTracker(initial_capital=100000.0)

    # Open some positions
    tracker.open_position(
        "AAPL", 100, 150.0, direction="long", stop_loss=145.0, target=165.0
    )
    tracker.open_position("MSFT", 50, 300.0, direction="long")
    tracker.open_position("TSLA", 25, 200.0, direction="short")

    print("\nPositions opened:")
    for p in tracker.get_position_summary():
        print(f"  {p['symbol']}: {p['shares']} shares @ ${p['entry_price']:.2f}")

    # Update prices
    tracker.update_price("AAPL", 155.0)  # Profit
    tracker.update_price("MSFT", 295.0)  # Loss
    tracker.update_price("TSLA", 190.0)  # Profit (short)

    print("\nAfter price updates:")
    for p in tracker.get_position_summary():
        print(
            f"  {p['symbol']}: P&L ${p['unrealized_pnl']:.2f} ({p['unrealized_pnl_pct']:.1f}%)"
        )

    # Close a position
    result = tracker.close_position("AAPL", 158.0, commission=2.0)
    print(f"\nClosed AAPL: Net P&L ${result['net_pnl']:.2f}")

    # Get summary
    summary = tracker.get_portfolio_summary()
    print("\nPortfolio Summary:")
    print(f"  Portfolio Value: ${summary['portfolio_value']:.2f}")
    print(f"  Total P&L: ${summary['total_pnl']:.2f}")
    print(f"  Return: {summary['total_return_pct']:.2f}%")
    print(f"  Win Rate: {summary['win_rate']:.1f}%")
