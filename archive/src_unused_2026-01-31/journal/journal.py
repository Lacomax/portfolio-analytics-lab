"""
Trade Journal for tracking and analyzing trading history.

Features:
- Complete trade lifecycle tracking (entry, management, exit)
- Performance analytics (win rate, profit factor, Sharpe)
- Trade tagging and categorization
- Journal entries for trade reasoning
- Export capabilities
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from threading import Lock

import numpy as np


class TradeStatus(Enum):
    """Trade status."""

    PENDING = "pending"
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class TradeSide(Enum):
    """Trade direction."""

    LONG = "long"
    SHORT = "short"


@dataclass
class JournalEntry:
    """A journal entry for trade notes and reasoning."""

    timestamp: datetime
    content: str
    entry_type: str = "note"  # note, entry_reason, exit_reason, lesson
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "content": self.content,
            "entry_type": self.entry_type,
            "metadata": self.metadata,
        }


@dataclass
class Trade:
    """Represents a complete trade."""

    trade_id: str
    symbol: str
    side: TradeSide
    status: TradeStatus = TradeStatus.PENDING

    # Entry
    entry_price: float = 0.0
    entry_quantity: float = 0.0
    entry_time: datetime | None = None
    entry_reason: str = ""

    # Exit
    exit_price: float = 0.0
    exit_quantity: float = 0.0
    exit_time: datetime | None = None
    exit_reason: str = ""

    # Stop/Target
    stop_loss: float | None = None
    take_profit: float | None = None
    trailing_stop: float | None = None

    # Results
    pnl: float = 0.0
    pnl_percent: float = 0.0
    commission: float = 0.0
    slippage: float = 0.0

    # Metadata
    strategy: str = ""
    tags: list[str] = field(default_factory=list)
    journal_entries: list[JournalEntry] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    # Timestamps
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def add_journal_entry(
        self,
        content: str,
        entry_type: str = "note",
        metadata: dict | None = None,
    ):
        """Add a journal entry to this trade."""
        entry = JournalEntry(
            timestamp=datetime.now(),
            content=content,
            entry_type=entry_type,
            metadata=metadata or {},
        )
        self.journal_entries.append(entry)
        self.updated_at = datetime.now()

    def calculate_pnl(self) -> float:
        """Calculate P&L for the trade."""
        if self.status != TradeStatus.CLOSED:
            return 0.0

        if self.side == TradeSide.LONG:
            gross_pnl = (self.exit_price - self.entry_price) * self.exit_quantity
        else:
            gross_pnl = (self.entry_price - self.exit_price) * self.exit_quantity

        net_pnl = gross_pnl - self.commission - self.slippage
        self.pnl = net_pnl

        if self.entry_price > 0:
            if self.side == TradeSide.LONG:
                self.pnl_percent = (
                    (self.exit_price - self.entry_price) / self.entry_price * 100
                )
            else:
                self.pnl_percent = (
                    (self.entry_price - self.exit_price) / self.entry_price * 100
                )

        return self.pnl

    def duration(self) -> timedelta | None:
        """Get trade duration."""
        if self.entry_time and self.exit_time:
            return self.exit_time - self.entry_time
        return None

    def is_winner(self) -> bool:
        """Check if trade was profitable."""
        return self.pnl > 0

    def risk_reward_achieved(self) -> float | None:
        """Calculate achieved risk/reward ratio."""
        if self.stop_loss is None or self.entry_price == 0:
            return None

        risk = abs(self.entry_price - self.stop_loss)
        if risk == 0:
            return None

        if self.side == TradeSide.LONG:
            reward = self.exit_price - self.entry_price
        else:
            reward = self.entry_price - self.exit_price

        return reward / risk

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "trade_id": self.trade_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "status": self.status.value,
            "entry_price": self.entry_price,
            "entry_quantity": self.entry_quantity,
            "entry_time": self.entry_time.isoformat() if self.entry_time else None,
            "entry_reason": self.entry_reason,
            "exit_price": self.exit_price,
            "exit_quantity": self.exit_quantity,
            "exit_time": self.exit_time.isoformat() if self.exit_time else None,
            "exit_reason": self.exit_reason,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "pnl": self.pnl,
            "pnl_percent": self.pnl_percent,
            "commission": self.commission,
            "strategy": self.strategy,
            "tags": self.tags,
            "journal_entries": [e.to_dict() for e in self.journal_entries],
            "duration": str(self.duration()) if self.duration() else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


@dataclass
class TradeStats:
    """Trading statistics."""

    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    break_even_trades: int = 0

    total_pnl: float = 0.0
    gross_profit: float = 0.0
    gross_loss: float = 0.0

    win_rate: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    avg_trade: float = 0.0

    largest_win: float = 0.0
    largest_loss: float = 0.0
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0

    avg_duration: timedelta | None = None
    avg_winner_duration: timedelta | None = None
    avg_loser_duration: timedelta | None = None

    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    max_drawdown: float = 0.0

    expectancy: float = 0.0  # Expected value per trade
    payoff_ratio: float = 0.0  # Avg win / avg loss

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "break_even_trades": self.break_even_trades,
            "total_pnl": self.total_pnl,
            "gross_profit": self.gross_profit,
            "gross_loss": self.gross_loss,
            "win_rate": self.win_rate,
            "profit_factor": self.profit_factor,
            "avg_win": self.avg_win,
            "avg_loss": self.avg_loss,
            "avg_trade": self.avg_trade,
            "largest_win": self.largest_win,
            "largest_loss": self.largest_loss,
            "max_consecutive_wins": self.max_consecutive_wins,
            "max_consecutive_losses": self.max_consecutive_losses,
            "avg_duration": str(self.avg_duration) if self.avg_duration else None,
            "sharpe_ratio": self.sharpe_ratio,
            "sortino_ratio": self.sortino_ratio,
            "max_drawdown": self.max_drawdown,
            "expectancy": self.expectancy,
            "payoff_ratio": self.payoff_ratio,
        }


class TradeJournal:
    """
    Trade Journal for tracking and analyzing trading history.

    Provides comprehensive trade tracking, journaling, and analytics.
    """

    def __init__(
        self,
        initial_capital: float = 100000.0,
        risk_free_rate: float = 0.05,
    ):
        """
        Initialize the trade journal.

        Args:
            initial_capital: Starting capital for return calculations
            risk_free_rate: Annual risk-free rate for Sharpe calculation
        """
        self._initial_capital = initial_capital
        self._current_capital = initial_capital
        self._risk_free_rate = risk_free_rate

        self._trades: dict[str, Trade] = {}
        self._trade_sequence: list[str] = []  # Order of trades
        self._next_id = 1

        self._daily_pnl: dict[date, float] = {}
        self._equity_curve: list[tuple[datetime, float]] = [
            (datetime.now(), initial_capital)
        ]

        self._lock = Lock()
        self._callbacks: list[Callable] = []

    @property
    def initial_capital(self) -> float:
        """Get initial capital."""
        return self._initial_capital

    @property
    def current_capital(self) -> float:
        """Get current capital."""
        return self._current_capital

    def add_callback(self, callback: Callable):
        """Add callback for trade events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, event: str, trade: Trade):
        """Notify callbacks of trade events."""
        for callback in self._callbacks:
            try:
                callback(event, trade)
            except Exception:
                pass

    def _generate_trade_id(self) -> str:
        """Generate unique trade ID."""
        trade_id = f"T{self._next_id:06d}"
        self._next_id += 1
        return trade_id

    def create_trade(
        self,
        symbol: str,
        side: TradeSide,
        entry_price: float = 0.0,
        entry_quantity: float = 0.0,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        strategy: str = "",
        entry_reason: str = "",
        tags: list[str] | None = None,
        trade_id: str | None = None,
    ) -> Trade:
        """
        Create a new trade.

        Args:
            symbol: Trading symbol
            side: Trade direction (long/short)
            entry_price: Entry price
            entry_quantity: Position size
            stop_loss: Stop loss price
            take_profit: Take profit price
            strategy: Strategy name
            entry_reason: Reason for entry
            tags: Trade tags
            trade_id: Optional custom trade ID

        Returns:
            The created Trade object
        """
        with self._lock:
            trade_id = trade_id or self._generate_trade_id()

            if trade_id in self._trades:
                raise ValueError(f"Trade {trade_id} already exists")

            trade = Trade(
                trade_id=trade_id,
                symbol=symbol,
                side=side,
                entry_price=entry_price,
                entry_quantity=entry_quantity,
                stop_loss=stop_loss,
                take_profit=take_profit,
                strategy=strategy,
                entry_reason=entry_reason,
                tags=tags or [],
            )

            self._trades[trade_id] = trade
            self._trade_sequence.append(trade_id)

            self._notify_callbacks("created", trade)
            return trade

    def open_trade(
        self,
        trade_id: str,
        entry_price: float | None = None,
        entry_quantity: float | None = None,
        entry_time: datetime | None = None,
    ) -> Trade:
        """
        Open a pending trade.

        Args:
            trade_id: Trade ID
            entry_price: Entry price (optional override)
            entry_quantity: Entry quantity (optional override)
            entry_time: Entry time

        Returns:
            The updated Trade object
        """
        with self._lock:
            trade = self._trades.get(trade_id)
            if not trade:
                raise ValueError(f"Trade {trade_id} not found")

            if trade.status != TradeStatus.PENDING:
                raise ValueError(f"Trade {trade_id} is not pending")

            if entry_price is not None:
                trade.entry_price = entry_price
            if entry_quantity is not None:
                trade.entry_quantity = entry_quantity

            trade.entry_time = entry_time or datetime.now()
            trade.status = TradeStatus.OPEN
            trade.updated_at = datetime.now()

            self._notify_callbacks("opened", trade)
            return trade

    def close_trade(
        self,
        trade_id: str,
        exit_price: float,
        exit_quantity: float | None = None,
        exit_time: datetime | None = None,
        exit_reason: str = "",
        commission: float = 0.0,
        slippage: float = 0.0,
    ) -> Trade:
        """
        Close an open trade.

        Args:
            trade_id: Trade ID
            exit_price: Exit price
            exit_quantity: Exit quantity (defaults to entry quantity)
            exit_time: Exit time
            exit_reason: Reason for exit
            commission: Commission paid
            slippage: Slippage cost

        Returns:
            The closed Trade object
        """
        with self._lock:
            trade = self._trades.get(trade_id)
            if not trade:
                raise ValueError(f"Trade {trade_id} not found")

            if trade.status != TradeStatus.OPEN:
                raise ValueError(f"Trade {trade_id} is not open")

            trade.exit_price = exit_price
            trade.exit_quantity = (
                exit_quantity if exit_quantity is not None else trade.entry_quantity
            )
            trade.exit_time = exit_time or datetime.now()
            trade.exit_reason = exit_reason
            trade.commission = commission
            trade.slippage = slippage
            trade.status = TradeStatus.CLOSED
            trade.updated_at = datetime.now()

            # Calculate P&L
            pnl = trade.calculate_pnl()

            # Update capital
            self._current_capital += pnl

            # Update daily P&L
            exit_date = trade.exit_time.date()
            self._daily_pnl[exit_date] = self._daily_pnl.get(exit_date, 0.0) + pnl

            # Update equity curve
            self._equity_curve.append((trade.exit_time, self._current_capital))

            self._notify_callbacks("closed", trade)
            return trade

    def cancel_trade(self, trade_id: str, reason: str = "") -> Trade:
        """
        Cancel a pending trade.

        Args:
            trade_id: Trade ID
            reason: Cancellation reason

        Returns:
            The cancelled Trade object
        """
        with self._lock:
            trade = self._trades.get(trade_id)
            if not trade:
                raise ValueError(f"Trade {trade_id} not found")

            if trade.status not in [TradeStatus.PENDING, TradeStatus.OPEN]:
                raise ValueError(f"Trade {trade_id} cannot be cancelled")

            trade.status = TradeStatus.CANCELLED
            trade.exit_reason = reason
            trade.updated_at = datetime.now()

            self._notify_callbacks("cancelled", trade)
            return trade

    def add_journal_entry(
        self,
        trade_id: str,
        content: str,
        entry_type: str = "note",
        metadata: dict | None = None,
    ):
        """Add a journal entry to a trade."""
        trade = self._trades.get(trade_id)
        if not trade:
            raise ValueError(f"Trade {trade_id} not found")

        trade.add_journal_entry(content, entry_type, metadata)

    def update_trade(
        self,
        trade_id: str,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        tags: list[str] | None = None,
        metadata: dict | None = None,
    ) -> Trade:
        """
        Update trade parameters.

        Args:
            trade_id: Trade ID
            stop_loss: New stop loss
            take_profit: New take profit
            tags: New/additional tags
            metadata: Additional metadata

        Returns:
            The updated Trade object
        """
        with self._lock:
            trade = self._trades.get(trade_id)
            if not trade:
                raise ValueError(f"Trade {trade_id} not found")

            if stop_loss is not None:
                trade.stop_loss = stop_loss
            if take_profit is not None:
                trade.take_profit = take_profit
            if tags is not None:
                trade.tags.extend(tags)
            if metadata is not None:
                trade.metadata.update(metadata)

            trade.updated_at = datetime.now()
            return trade

    def get_trade(self, trade_id: str) -> Trade | None:
        """Get a trade by ID."""
        return self._trades.get(trade_id)

    def get_trades(
        self,
        status: TradeStatus | None = None,
        symbol: str | None = None,
        strategy: str | None = None,
        side: TradeSide | None = None,
        tags: list[str] | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        limit: int = 100,
    ) -> list[Trade]:
        """
        Get trades with optional filtering.

        Args:
            status: Filter by status
            symbol: Filter by symbol
            strategy: Filter by strategy
            side: Filter by side
            tags: Filter by tags (any match)
            start_date: Filter by start date
            end_date: Filter by end date
            limit: Maximum trades to return

        Returns:
            List of matching trades
        """
        trades = []

        for trade_id in reversed(self._trade_sequence):
            trade = self._trades[trade_id]

            if status and trade.status != status:
                continue
            if symbol and trade.symbol != symbol:
                continue
            if strategy and trade.strategy != strategy:
                continue
            if side and trade.side != side:
                continue
            if tags and not any(t in trade.tags for t in tags):
                continue
            if start_date:
                trade_date = trade.entry_time or trade.created_at
                if trade_date < start_date:
                    continue
            if end_date:
                trade_date = trade.exit_time or trade.entry_time or trade.created_at
                if trade_date > end_date:
                    continue

            trades.append(trade)

            if len(trades) >= limit:
                break

        return trades

    def get_open_trades(self) -> list[Trade]:
        """Get all open trades."""
        return self.get_trades(status=TradeStatus.OPEN, limit=1000)

    def get_closed_trades(self, limit: int = 100) -> list[Trade]:
        """Get closed trades."""
        return self.get_trades(status=TradeStatus.CLOSED, limit=limit)

    def calculate_stats(
        self,
        trades: list[Trade] | None = None,
    ) -> TradeStats:
        """
        Calculate trading statistics.

        Args:
            trades: Trades to analyze (defaults to all closed trades)

        Returns:
            TradeStats object
        """
        if trades is None:
            trades = self.get_closed_trades(limit=10000)

        if not trades:
            return TradeStats()

        stats = TradeStats()
        stats.total_trades = len(trades)

        wins = []
        losses = []
        durations = []
        winner_durations = []
        loser_durations = []
        pnls = []

        consecutive_wins = 0
        consecutive_losses = 0
        current_streak = 0
        last_was_win = None

        for trade in trades:
            pnl = trade.pnl
            pnls.append(pnl)

            duration = trade.duration()
            if duration:
                durations.append(duration.total_seconds())

            if pnl > 0:
                stats.winning_trades += 1
                wins.append(pnl)
                if duration:
                    winner_durations.append(duration.total_seconds())

                if last_was_win is True:
                    current_streak += 1
                else:
                    current_streak = 1
                last_was_win = True
                consecutive_wins = max(consecutive_wins, current_streak)

            elif pnl < 0:
                stats.losing_trades += 1
                losses.append(pnl)
                if duration:
                    loser_durations.append(duration.total_seconds())

                if last_was_win is False:
                    current_streak += 1
                else:
                    current_streak = 1
                last_was_win = False
                consecutive_losses = max(consecutive_losses, current_streak)

            else:
                stats.break_even_trades += 1
                last_was_win = None
                current_streak = 0

        # Basic stats
        stats.total_pnl = sum(pnls)
        stats.gross_profit = sum(wins) if wins else 0.0
        stats.gross_loss = sum(losses) if losses else 0.0

        stats.win_rate = (
            stats.winning_trades / stats.total_trades if stats.total_trades > 0 else 0.0
        )

        if stats.gross_loss != 0:
            stats.profit_factor = abs(stats.gross_profit / stats.gross_loss)

        stats.avg_win = np.mean(wins) if wins else 0.0
        stats.avg_loss = np.mean(losses) if losses else 0.0
        stats.avg_trade = np.mean(pnls) if pnls else 0.0

        stats.largest_win = max(wins) if wins else 0.0
        stats.largest_loss = min(losses) if losses else 0.0

        stats.max_consecutive_wins = consecutive_wins
        stats.max_consecutive_losses = consecutive_losses

        # Duration stats
        if durations:
            stats.avg_duration = timedelta(seconds=np.mean(durations))
        if winner_durations:
            stats.avg_winner_duration = timedelta(seconds=np.mean(winner_durations))
        if loser_durations:
            stats.avg_loser_duration = timedelta(seconds=np.mean(loser_durations))

        # Risk metrics
        if len(pnls) > 1:
            returns = np.array(pnls) / self._initial_capital * 100  # Convert to %
            stats.sharpe_ratio = self._calculate_sharpe(returns)
            stats.sortino_ratio = self._calculate_sortino(returns)

        stats.max_drawdown = self._calculate_max_drawdown(pnls)

        # Expectancy and payoff
        if stats.avg_loss != 0:
            stats.payoff_ratio = abs(stats.avg_win / stats.avg_loss)

        stats.expectancy = (stats.win_rate * stats.avg_win) + (
            (1 - stats.win_rate) * stats.avg_loss
        )

        return stats

    def _calculate_sharpe(self, returns: np.ndarray) -> float:
        """Calculate Sharpe ratio."""
        if len(returns) < 2:
            return 0.0

        std = np.std(returns)
        if std == 0:
            return 0.0

        mean_return = np.mean(returns)
        # Annualize (assuming daily trades)
        annualized_return = mean_return * 252
        annualized_std = std * np.sqrt(252)

        return (annualized_return - self._risk_free_rate) / annualized_std

    def _calculate_sortino(self, returns: np.ndarray) -> float:
        """Calculate Sortino ratio."""
        if len(returns) < 2:
            return 0.0

        downside_returns = returns[returns < 0]
        if len(downside_returns) == 0:
            return 0.0

        downside_std = np.std(downside_returns)
        if downside_std == 0:
            return 0.0

        mean_return = np.mean(returns)
        annualized_return = mean_return * 252
        annualized_downside_std = downside_std * np.sqrt(252)

        return (annualized_return - self._risk_free_rate) / annualized_downside_std

    def _calculate_max_drawdown(self, pnls: list[float]) -> float:
        """Calculate maximum drawdown."""
        if not pnls:
            return 0.0

        equity = self._initial_capital
        peak = equity
        max_dd = 0.0

        for pnl in pnls:
            equity += pnl
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak if peak > 0 else 0
            max_dd = max(max_dd, dd)

        return max_dd

    def get_equity_curve(self) -> list[tuple[datetime, float]]:
        """Get equity curve data."""
        return self._equity_curve.copy()

    def get_daily_pnl(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> dict[date, float]:
        """Get daily P&L."""
        result = {}
        for d, pnl in self._daily_pnl.items():
            if start_date and d < start_date:
                continue
            if end_date and d > end_date:
                continue
            result[d] = pnl
        return result

    def get_performance_by_symbol(self) -> dict[str, TradeStats]:
        """Get performance statistics by symbol."""
        symbol_trades: dict[str, list[Trade]] = {}

        for trade in self.get_closed_trades(limit=10000):
            if trade.symbol not in symbol_trades:
                symbol_trades[trade.symbol] = []
            symbol_trades[trade.symbol].append(trade)

        return {
            symbol: self.calculate_stats(trades)
            for symbol, trades in symbol_trades.items()
        }

    def get_performance_by_strategy(self) -> dict[str, TradeStats]:
        """Get performance statistics by strategy."""
        strategy_trades: dict[str, list[Trade]] = {}

        for trade in self.get_closed_trades(limit=10000):
            strategy = trade.strategy or "Unknown"
            if strategy not in strategy_trades:
                strategy_trades[strategy] = []
            strategy_trades[strategy].append(trade)

        return {
            strategy: self.calculate_stats(trades)
            for strategy, trades in strategy_trades.items()
        }

    def get_performance_by_day_of_week(self) -> dict[str, TradeStats]:
        """Get performance by day of week."""
        day_trades: dict[str, list[Trade]] = {}
        day_names = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ]

        for trade in self.get_closed_trades(limit=10000):
            if trade.entry_time:
                day = day_names[trade.entry_time.weekday()]
                if day not in day_trades:
                    day_trades[day] = []
                day_trades[day].append(trade)

        return {day: self.calculate_stats(trades) for day, trades in day_trades.items()}

    def get_performance_by_hour(self) -> dict[int, TradeStats]:
        """Get performance by hour of day."""
        hour_trades: dict[int, list[Trade]] = {}

        for trade in self.get_closed_trades(limit=10000):
            if trade.entry_time:
                hour = trade.entry_time.hour
                if hour not in hour_trades:
                    hour_trades[hour] = []
                hour_trades[hour].append(trade)

        return {
            hour: self.calculate_stats(trades) for hour, trades in hour_trades.items()
        }

    def get_performance_by_tag(self) -> dict[str, TradeStats]:
        """Get performance by tag."""
        tag_trades: dict[str, list[Trade]] = {}

        for trade in self.get_closed_trades(limit=10000):
            for tag in trade.tags:
                if tag not in tag_trades:
                    tag_trades[tag] = []
                tag_trades[tag].append(trade)

        return {tag: self.calculate_stats(trades) for tag, trades in tag_trades.items()}

    def export_trades(
        self,
        format: str = "json",
        trades: list[Trade] | None = None,
    ) -> str:
        """
        Export trades to various formats.

        Args:
            format: Export format ("json" or "csv")
            trades: Trades to export (defaults to all)

        Returns:
            Exported data as string
        """
        if trades is None:
            trades = list(self._trades.values())

        if format == "json":
            return json.dumps([t.to_dict() for t in trades], indent=2)

        elif format == "csv":
            if not trades:
                return ""

            headers = [
                "trade_id",
                "symbol",
                "side",
                "status",
                "entry_price",
                "entry_quantity",
                "entry_time",
                "exit_price",
                "exit_quantity",
                "exit_time",
                "pnl",
                "pnl_percent",
                "commission",
                "strategy",
                "tags",
                "entry_reason",
                "exit_reason",
            ]

            lines = [",".join(headers)]
            for trade in trades:
                row = [
                    trade.trade_id,
                    trade.symbol,
                    trade.side.value,
                    trade.status.value,
                    str(trade.entry_price),
                    str(trade.entry_quantity),
                    trade.entry_time.isoformat() if trade.entry_time else "",
                    str(trade.exit_price),
                    str(trade.exit_quantity),
                    trade.exit_time.isoformat() if trade.exit_time else "",
                    str(trade.pnl),
                    str(trade.pnl_percent),
                    str(trade.commission),
                    trade.strategy,
                    ";".join(trade.tags),
                    trade.entry_reason.replace(",", ";"),
                    trade.exit_reason.replace(",", ";"),
                ]
                lines.append(",".join(row))

            return "\n".join(lines)

        else:
            raise ValueError(f"Unknown format: {format}")

    def to_dict(self) -> dict:
        """Convert journal state to dictionary."""
        stats = self.calculate_stats()
        return {
            "initial_capital": self._initial_capital,
            "current_capital": self._current_capital,
            "total_trades": len(self._trades),
            "open_trades": len(self.get_open_trades()),
            "closed_trades": len(self.get_closed_trades(limit=10000)),
            "total_pnl": stats.total_pnl,
            "win_rate": stats.win_rate,
            "profit_factor": stats.profit_factor,
            "sharpe_ratio": stats.sharpe_ratio,
            "max_drawdown": stats.max_drawdown,
        }
