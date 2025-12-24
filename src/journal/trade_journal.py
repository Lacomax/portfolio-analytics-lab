"""
Trade Journal
=============
Comprehensive trade logging, analysis, and performance tracking.

Features:
- Full trade lifecycle recording
- Performance metrics calculation
- Equity curve tracking
- Filtering and querying
- Export to multiple formats
"""

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, date, timedelta
from enum import Enum
from typing import Dict, List, Optional, Callable, Any, Tuple
import numpy as np


class TradeSide(Enum):
    """Trade direction"""
    LONG = "LONG"
    SHORT = "SHORT"


class TradeStatus(Enum):
    """Trade status"""
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


@dataclass
class TradeRecord:
    """Complete trade record with all details"""
    trade_id: str
    symbol: str
    side: TradeSide
    entry_price: float
    quantity: int
    entry_time: datetime

    # Exit details (filled when closed)
    exit_price: Optional[float] = None
    exit_time: Optional[datetime] = None
    exit_reason: Optional[str] = None

    # Stop/target levels
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None

    # Trade context
    strategy: str = "unknown"
    setup_type: str = ""
    thesis: str = ""
    notes: str = ""
    tags: List[str] = field(default_factory=list)

    # Market context at entry
    market_regime: str = ""
    volatility: Optional[float] = None

    # Execution details
    commission: float = 0.0
    slippage: float = 0.0

    # Status
    status: TradeStatus = TradeStatus.OPEN

    @property
    def is_open(self) -> bool:
        return self.status == TradeStatus.OPEN

    @property
    def is_closed(self) -> bool:
        return self.status == TradeStatus.CLOSED

    @property
    def pnl(self) -> float:
        """Calculate P&L (gross)"""
        if self.exit_price is None:
            return 0.0

        if self.side == TradeSide.LONG:
            return (self.exit_price - self.entry_price) * self.quantity
        else:
            return (self.entry_price - self.exit_price) * self.quantity

    @property
    def net_pnl(self) -> float:
        """P&L after costs"""
        return self.pnl - self.commission - abs(self.slippage)

    @property
    def pnl_percent(self) -> float:
        """P&L as percentage of entry value"""
        entry_value = self.entry_price * self.quantity
        if entry_value == 0:
            return 0.0
        return (self.pnl / entry_value) * 100

    @property
    def r_multiple(self) -> Optional[float]:
        """R-multiple (profit/initial risk)"""
        if self.stop_loss is None or self.exit_price is None:
            return None

        if self.side == TradeSide.LONG:
            risk = self.entry_price - self.stop_loss
        else:
            risk = self.stop_loss - self.entry_price

        if risk <= 0:
            return None

        return self.pnl / (risk * self.quantity)

    @property
    def is_winner(self) -> bool:
        return self.pnl > 0

    @property
    def is_loser(self) -> bool:
        return self.pnl < 0

    @property
    def duration_minutes(self) -> Optional[int]:
        """Trade duration in minutes"""
        if self.exit_time is None:
            return None
        return int((self.exit_time - self.entry_time).total_seconds() / 60)

    @property
    def mfe(self) -> Optional[float]:
        """Maximum Favorable Excursion (placeholder)"""
        # Would need price history to calculate
        return None

    @property
    def mae(self) -> Optional[float]:
        """Maximum Adverse Excursion (placeholder)"""
        # Would need price history to calculate
        return None

    def close(
        self,
        exit_price: float,
        exit_time: Optional[datetime] = None,
        exit_reason: str = "manual",
        commission: float = 0.0,
        slippage: float = 0.0
    ):
        """Close the trade"""
        self.exit_price = exit_price
        self.exit_time = exit_time or datetime.now()
        self.exit_reason = exit_reason
        self.commission += commission
        self.slippage += slippage
        self.status = TradeStatus.CLOSED

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        return {
            "trade_id": self.trade_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "quantity": self.quantity,
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat() if self.exit_time else None,
            "exit_reason": self.exit_reason,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "strategy": self.strategy,
            "setup_type": self.setup_type,
            "thesis": self.thesis,
            "notes": self.notes,
            "tags": self.tags,
            "market_regime": self.market_regime,
            "volatility": self.volatility,
            "commission": self.commission,
            "slippage": self.slippage,
            "status": self.status.value,
            "pnl": round(self.pnl, 2),
            "net_pnl": round(self.net_pnl, 2),
            "pnl_percent": round(self.pnl_percent, 2),
            "r_multiple": round(self.r_multiple, 2) if self.r_multiple else None,
            "duration_minutes": self.duration_minutes
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "TradeRecord":
        """Create from dictionary"""
        return cls(
            trade_id=data["trade_id"],
            symbol=data["symbol"],
            side=TradeSide(data["side"]),
            entry_price=data["entry_price"],
            quantity=data["quantity"],
            entry_time=datetime.fromisoformat(data["entry_time"]),
            exit_price=data.get("exit_price"),
            exit_time=datetime.fromisoformat(data["exit_time"]) if data.get("exit_time") else None,
            exit_reason=data.get("exit_reason"),
            stop_loss=data.get("stop_loss"),
            take_profit=data.get("take_profit"),
            strategy=data.get("strategy", "unknown"),
            setup_type=data.get("setup_type", ""),
            thesis=data.get("thesis", ""),
            notes=data.get("notes", ""),
            tags=data.get("tags", []),
            market_regime=data.get("market_regime", ""),
            volatility=data.get("volatility"),
            commission=data.get("commission", 0.0),
            slippage=data.get("slippage", 0.0),
            status=TradeStatus(data.get("status", "open"))
        )


@dataclass
class TradeStats:
    """Trade performance statistics"""
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    breakeven_trades: int = 0

    gross_profit: float = 0.0
    gross_loss: float = 0.0
    net_profit: float = 0.0
    total_commission: float = 0.0

    win_rate: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    avg_trade: float = 0.0

    largest_win: float = 0.0
    largest_loss: float = 0.0

    avg_win_duration: float = 0.0  # minutes
    avg_loss_duration: float = 0.0

    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0
    current_streak: int = 0  # positive = wins, negative = losses

    avg_r_multiple: Optional[float] = None

    # Equity metrics
    max_drawdown: float = 0.0
    max_drawdown_pct: float = 0.0
    recovery_factor: float = 0.0

    # Time-based
    trades_per_day: float = 0.0
    best_day_pnl: float = 0.0
    worst_day_pnl: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "breakeven_trades": self.breakeven_trades,
            "gross_profit": round(self.gross_profit, 2),
            "gross_loss": round(self.gross_loss, 2),
            "net_profit": round(self.net_profit, 2),
            "total_commission": round(self.total_commission, 2),
            "win_rate": round(self.win_rate, 2),
            "profit_factor": round(self.profit_factor, 2),
            "avg_win": round(self.avg_win, 2),
            "avg_loss": round(self.avg_loss, 2),
            "avg_trade": round(self.avg_trade, 2),
            "largest_win": round(self.largest_win, 2),
            "largest_loss": round(self.largest_loss, 2),
            "avg_win_duration_min": round(self.avg_win_duration, 1),
            "avg_loss_duration_min": round(self.avg_loss_duration, 1),
            "max_consecutive_wins": self.max_consecutive_wins,
            "max_consecutive_losses": self.max_consecutive_losses,
            "current_streak": self.current_streak,
            "avg_r_multiple": round(self.avg_r_multiple, 2) if self.avg_r_multiple else None,
            "max_drawdown": round(self.max_drawdown, 2),
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "recovery_factor": round(self.recovery_factor, 2)
        }


@dataclass
class TradeFilter:
    """Filter criteria for querying trades"""
    symbols: Optional[List[str]] = None
    sides: Optional[List[TradeSide]] = None
    strategies: Optional[List[str]] = None
    statuses: Optional[List[TradeStatus]] = None
    tags: Optional[List[str]] = None
    exit_reasons: Optional[List[str]] = None
    min_pnl: Optional[float] = None
    max_pnl: Optional[float] = None
    winners_only: bool = False
    losers_only: bool = False
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    min_duration: Optional[int] = None  # minutes
    max_duration: Optional[int] = None

    def matches(self, trade: TradeRecord) -> bool:
        """Check if trade matches filter"""
        if self.symbols and trade.symbol not in self.symbols:
            return False

        if self.sides and trade.side not in self.sides:
            return False

        if self.strategies and trade.strategy not in self.strategies:
            return False

        if self.statuses and trade.status not in self.statuses:
            return False

        if self.tags:
            if not any(tag in trade.tags for tag in self.tags):
                return False

        if self.exit_reasons and trade.exit_reason not in self.exit_reasons:
            return False

        if self.min_pnl is not None and trade.pnl < self.min_pnl:
            return False

        if self.max_pnl is not None and trade.pnl > self.max_pnl:
            return False

        if self.winners_only and not trade.is_winner:
            return False

        if self.losers_only and not trade.is_loser:
            return False

        if self.start_date and trade.entry_time < self.start_date:
            return False

        if self.end_date and trade.entry_time > self.end_date:
            return False

        duration = trade.duration_minutes
        if duration is not None:
            if self.min_duration is not None and duration < self.min_duration:
                return False
            if self.max_duration is not None and duration > self.max_duration:
                return False

        return True


class TradeJournal:
    """
    Trade journal for logging and analyzing trades.

    Features:
    - Add, update, close trades
    - Calculate performance statistics
    - Filter and query trades
    - Track equity curve
    - Export to various formats
    """

    def __init__(self, initial_capital: float = 100000.0):
        self.initial_capital = initial_capital
        self.trades: Dict[str, TradeRecord] = {}
        self.equity_curve: List[Tuple[datetime, float]] = []
        self._next_id = 1

    def generate_id(self) -> str:
        """Generate unique trade ID"""
        trade_id = f"T{self._next_id:06d}"
        self._next_id += 1
        return trade_id

    def open_trade(
        self,
        symbol: str,
        side: str,
        entry_price: float,
        quantity: int,
        entry_time: Optional[datetime] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        strategy: str = "unknown",
        setup_type: str = "",
        thesis: str = "",
        notes: str = "",
        tags: Optional[List[str]] = None,
        market_regime: str = "",
        volatility: Optional[float] = None,
        commission: float = 0.0,
        trade_id: Optional[str] = None
    ) -> TradeRecord:
        """
        Open a new trade.

        Args:
            symbol: Trading symbol
            side: LONG or SHORT
            entry_price: Entry price
            quantity: Number of shares/contracts
            entry_time: Entry timestamp (default: now)
            stop_loss: Stop loss price
            take_profit: Take profit price
            strategy: Strategy name
            setup_type: Setup type (e.g., "breakout", "pullback")
            thesis: Trade thesis/reasoning
            notes: Additional notes
            tags: List of tags
            market_regime: Market regime at entry
            volatility: Market volatility at entry
            commission: Commission paid
            trade_id: Custom trade ID (optional)

        Returns:
            TradeRecord
        """
        trade_id = trade_id or self.generate_id()

        trade = TradeRecord(
            trade_id=trade_id,
            symbol=symbol,
            side=TradeSide(side),
            entry_price=entry_price,
            quantity=quantity,
            entry_time=entry_time or datetime.now(),
            stop_loss=stop_loss,
            take_profit=take_profit,
            strategy=strategy,
            setup_type=setup_type,
            thesis=thesis,
            notes=notes,
            tags=tags or [],
            market_regime=market_regime,
            volatility=volatility,
            commission=commission
        )

        self.trades[trade_id] = trade
        return trade

    def close_trade(
        self,
        trade_id: str,
        exit_price: float,
        exit_time: Optional[datetime] = None,
        exit_reason: str = "manual",
        commission: float = 0.0,
        slippage: float = 0.0,
        notes: str = ""
    ) -> Optional[TradeRecord]:
        """
        Close an existing trade.

        Args:
            trade_id: Trade ID to close
            exit_price: Exit price
            exit_time: Exit timestamp (default: now)
            exit_reason: Reason for exit
            commission: Commission paid
            slippage: Slippage incurred
            notes: Additional notes

        Returns:
            Updated TradeRecord or None if not found
        """
        trade = self.trades.get(trade_id)
        if trade is None:
            return None

        if trade.status != TradeStatus.OPEN:
            return trade

        trade.close(
            exit_price=exit_price,
            exit_time=exit_time,
            exit_reason=exit_reason,
            commission=commission,
            slippage=slippage
        )

        if notes:
            trade.notes = f"{trade.notes}\n{notes}" if trade.notes else notes

        # Update equity curve
        self._update_equity_curve(trade)

        return trade

    def cancel_trade(self, trade_id: str) -> Optional[TradeRecord]:
        """Cancel an open trade"""
        trade = self.trades.get(trade_id)
        if trade and trade.status == TradeStatus.OPEN:
            trade.status = TradeStatus.CANCELLED
        return trade

    def get_trade(self, trade_id: str) -> Optional[TradeRecord]:
        """Get trade by ID"""
        return self.trades.get(trade_id)

    def update_trade(self, trade_id: str, **kwargs) -> Optional[TradeRecord]:
        """Update trade fields"""
        trade = self.trades.get(trade_id)
        if trade is None:
            return None

        for key, value in kwargs.items():
            if hasattr(trade, key):
                setattr(trade, key, value)

        return trade

    def query(self, filter: Optional[TradeFilter] = None) -> List[TradeRecord]:
        """Query trades with optional filter"""
        trades = list(self.trades.values())

        if filter:
            trades = [t for t in trades if filter.matches(t)]

        return sorted(trades, key=lambda t: t.entry_time, reverse=True)

    def get_open_trades(self) -> List[TradeRecord]:
        """Get all open trades"""
        return self.query(TradeFilter(statuses=[TradeStatus.OPEN]))

    def get_closed_trades(self) -> List[TradeRecord]:
        """Get all closed trades"""
        return self.query(TradeFilter(statuses=[TradeStatus.CLOSED]))

    def calculate_stats(self, filter: Optional[TradeFilter] = None) -> TradeStats:
        """Calculate performance statistics"""
        trades = self.get_closed_trades()
        if filter:
            trades = [t for t in trades if filter.matches(t)]

        if not trades:
            return TradeStats()

        stats = TradeStats()
        stats.total_trades = len(trades)

        winners = [t for t in trades if t.is_winner]
        losers = [t for t in trades if t.is_loser]
        breakeven = [t for t in trades if t.pnl == 0]

        stats.winning_trades = len(winners)
        stats.losing_trades = len(losers)
        stats.breakeven_trades = len(breakeven)

        # P&L
        stats.gross_profit = sum(t.pnl for t in winners)
        stats.gross_loss = abs(sum(t.pnl for t in losers))
        stats.net_profit = sum(t.net_pnl for t in trades)
        stats.total_commission = sum(t.commission for t in trades)

        # Ratios
        stats.win_rate = (stats.winning_trades / stats.total_trades) * 100 if stats.total_trades > 0 else 0
        stats.profit_factor = stats.gross_profit / stats.gross_loss if stats.gross_loss > 0 else float('inf')
        stats.avg_win = stats.gross_profit / len(winners) if winners else 0
        stats.avg_loss = stats.gross_loss / len(losers) if losers else 0
        stats.avg_trade = stats.net_profit / stats.total_trades if stats.total_trades > 0 else 0

        # Extremes
        pnls = [t.pnl for t in trades]
        stats.largest_win = max(pnls) if pnls else 0
        stats.largest_loss = min(pnls) if pnls else 0

        # Durations
        win_durations = [t.duration_minutes for t in winners if t.duration_minutes is not None]
        loss_durations = [t.duration_minutes for t in losers if t.duration_minutes is not None]
        stats.avg_win_duration = np.mean(win_durations) if win_durations else 0
        stats.avg_loss_duration = np.mean(loss_durations) if loss_durations else 0

        # Streaks
        stats.max_consecutive_wins, stats.max_consecutive_losses, stats.current_streak = self._calculate_streaks(trades)

        # R-multiple
        r_multiples = [t.r_multiple for t in trades if t.r_multiple is not None]
        stats.avg_r_multiple = np.mean(r_multiples) if r_multiples else None

        # Drawdown
        stats.max_drawdown, stats.max_drawdown_pct = self._calculate_max_drawdown(trades)
        stats.recovery_factor = stats.net_profit / stats.max_drawdown if stats.max_drawdown > 0 else 0

        return stats

    def _calculate_streaks(self, trades: List[TradeRecord]) -> Tuple[int, int, int]:
        """Calculate win/loss streaks"""
        if not trades:
            return 0, 0, 0

        sorted_trades = sorted(trades, key=lambda t: t.entry_time)

        max_wins = 0
        max_losses = 0
        current = 0

        for trade in sorted_trades:
            if trade.is_winner:
                if current >= 0:
                    current += 1
                else:
                    current = 1
                max_wins = max(max_wins, current)
            elif trade.is_loser:
                if current <= 0:
                    current -= 1
                else:
                    current = -1
                max_losses = max(max_losses, abs(current))

        return max_wins, max_losses, current

    def _calculate_max_drawdown(self, trades: List[TradeRecord]) -> Tuple[float, float]:
        """Calculate maximum drawdown"""
        if not trades:
            return 0.0, 0.0

        sorted_trades = sorted(trades, key=lambda t: t.entry_time)

        cumulative = self.initial_capital
        peak = cumulative
        max_dd = 0.0
        max_dd_pct = 0.0

        for trade in sorted_trades:
            cumulative += trade.net_pnl
            if cumulative > peak:
                peak = cumulative
            else:
                dd = peak - cumulative
                dd_pct = (dd / peak) * 100 if peak > 0 else 0
                if dd > max_dd:
                    max_dd = dd
                    max_dd_pct = dd_pct

        return max_dd, max_dd_pct

    def _update_equity_curve(self, trade: TradeRecord):
        """Update equity curve after trade closes"""
        if trade.exit_time and trade.is_closed:
            # Calculate current equity
            closed = self.get_closed_trades()
            equity = self.initial_capital + sum(t.net_pnl for t in closed)
            self.equity_curve.append((trade.exit_time, equity))

    def get_equity_curve(self) -> List[Dict]:
        """Get equity curve data"""
        # Sort and return
        sorted_curve = sorted(self.equity_curve, key=lambda x: x[0])
        return [
            {"timestamp": ts.isoformat(), "equity": round(eq, 2)}
            for ts, eq in sorted_curve
        ]

    def get_daily_pnl(self) -> Dict[str, float]:
        """Get P&L by day"""
        closed = self.get_closed_trades()
        daily = {}

        for trade in closed:
            if trade.exit_time:
                day = trade.exit_time.date().isoformat()
                daily[day] = daily.get(day, 0) + trade.net_pnl

        return {k: round(v, 2) for k, v in sorted(daily.items())}

    def get_by_symbol(self) -> Dict[str, TradeStats]:
        """Get stats grouped by symbol"""
        symbols = set(t.symbol for t in self.trades.values())
        return {
            symbol: self.calculate_stats(TradeFilter(symbols=[symbol]))
            for symbol in symbols
        }

    def get_by_strategy(self) -> Dict[str, TradeStats]:
        """Get stats grouped by strategy"""
        strategies = set(t.strategy for t in self.trades.values())
        return {
            strategy: self.calculate_stats(TradeFilter(strategies=[strategy]))
            for strategy in strategies
        }

    def get_by_exit_reason(self) -> Dict[str, TradeStats]:
        """Get stats grouped by exit reason"""
        reasons = set(
            t.exit_reason for t in self.trades.values()
            if t.exit_reason is not None
        )
        return {
            reason: self.calculate_stats(TradeFilter(exit_reasons=[reason]))
            for reason in reasons
        }

    def export_json(self, filepath: str):
        """Export trades to JSON file"""
        data = {
            "initial_capital": self.initial_capital,
            "trades": [t.to_dict() for t in self.trades.values()],
            "stats": self.calculate_stats().to_dict(),
            "exported_at": datetime.now().isoformat()
        }
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)

    def export_csv(self, filepath: str):
        """Export trades to CSV file"""
        trades = list(self.trades.values())
        if not trades:
            return

        # Get all keys from first trade dict
        sample = trades[0].to_dict()
        headers = list(sample.keys())

        lines = [",".join(headers)]
        for trade in trades:
            d = trade.to_dict()
            row = []
            for h in headers:
                val = d.get(h, "")
                # Handle lists and None
                if val is None:
                    val = ""
                elif isinstance(val, list):
                    val = ";".join(str(v) for v in val)
                else:
                    val = str(val)
                # Escape commas
                if "," in val:
                    val = f'"{val}"'
                row.append(val)
            lines.append(",".join(row))

        with open(filepath, 'w') as f:
            f.write("\n".join(lines))

    def import_json(self, filepath: str):
        """Import trades from JSON file"""
        with open(filepath, 'r') as f:
            data = json.load(f)

        if "initial_capital" in data:
            self.initial_capital = data["initial_capital"]

        for trade_data in data.get("trades", []):
            trade = TradeRecord.from_dict(trade_data)
            self.trades[trade.trade_id] = trade

            # Update ID counter
            try:
                num = int(trade.trade_id[1:])
                self._next_id = max(self._next_id, num + 1)
            except (ValueError, IndexError):
                pass

    def clear(self):
        """Clear all trades"""
        self.trades.clear()
        self.equity_curve.clear()
        self._next_id = 1

    def summary(self) -> Dict:
        """Get journal summary"""
        stats = self.calculate_stats()
        open_trades = self.get_open_trades()
        closed_trades = self.get_closed_trades()

        return {
            "total_trades": len(self.trades),
            "open_trades": len(open_trades),
            "closed_trades": len(closed_trades),
            "initial_capital": self.initial_capital,
            "current_equity": self.initial_capital + stats.net_profit,
            "net_profit": round(stats.net_profit, 2),
            "return_pct": round((stats.net_profit / self.initial_capital) * 100, 2),
            "win_rate": round(stats.win_rate, 1),
            "profit_factor": round(stats.profit_factor, 2) if stats.profit_factor != float('inf') else None,
            "max_drawdown_pct": round(stats.max_drawdown_pct, 2),
            "avg_trade": round(stats.avg_trade, 2),
            "current_streak": stats.current_streak
        }
