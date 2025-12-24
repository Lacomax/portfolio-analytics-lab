"""
Backtester Engine for Strategy Backtesting.

Features:
- Event-driven backtesting
- Multiple asset support
- Slippage and commission modeling
- Position and P&L tracking
- Detailed trade logging
- Performance metrics calculation
- Walk-forward and out-of-sample testing
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Callable, Any, Union
import numpy as np
from threading import Lock
from collections import defaultdict


class OrderType(Enum):
    """Order types."""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class OrderSide(Enum):
    """Order sides."""
    BUY = "buy"
    SELL = "sell"


class FillModel(Enum):
    """Fill/slippage models."""
    ZERO = "zero"  # No slippage
    FIXED = "fixed"  # Fixed slippage per share
    PERCENTAGE = "percentage"  # Percentage of price
    VOLUME_BASED = "volume_based"  # Based on order size vs volume
    SPREAD = "spread"  # Based on bid-ask spread


class CommissionModel(Enum):
    """Commission models."""
    ZERO = "zero"
    FIXED_PER_TRADE = "fixed_per_trade"
    PER_SHARE = "per_share"
    PERCENTAGE = "percentage"
    TIERED = "tiered"


@dataclass
class DataFeed:
    """
    Data feed for backtesting.

    Represents OHLCV data for a single symbol.
    """
    symbol: str
    timestamps: List[datetime]
    opens: List[float]
    highs: List[float]
    lows: List[float]
    closes: List[float]
    volumes: List[float]
    extra: Optional[Dict[str, List[float]]] = None  # Additional data like bid/ask

    def __len__(self):
        return len(self.timestamps)

    def get_bar(self, idx: int) -> Dict:
        """Get bar at index."""
        if idx < 0 or idx >= len(self.timestamps):
            return {}

        bar = {
            "timestamp": self.timestamps[idx],
            "open": self.opens[idx],
            "high": self.highs[idx],
            "low": self.lows[idx],
            "close": self.closes[idx],
            "volume": self.volumes[idx],
        }

        if self.extra:
            for key, values in self.extra.items():
                if idx < len(values):
                    bar[key] = values[idx]

        return bar

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "num_bars": len(self),
            "start": self.timestamps[0].isoformat() if self.timestamps else None,
            "end": self.timestamps[-1].isoformat() if self.timestamps else None,
        }


@dataclass
class Trade:
    """Represents a completed trade."""
    trade_id: int
    symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    exit_price: float
    entry_time: datetime
    exit_time: datetime
    pnl: float
    pnl_pct: float
    commission: float
    slippage: float
    holding_bars: int
    entry_reason: Optional[str] = None
    exit_reason: Optional[str] = None
    metadata: Optional[Dict] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "trade_id": self.trade_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "quantity": self.quantity,
            "entry_price": round(self.entry_price, 4),
            "exit_price": round(self.exit_price, 4),
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat(),
            "pnl": round(self.pnl, 2),
            "pnl_pct": round(self.pnl_pct, 4),
            "commission": round(self.commission, 2),
            "slippage": round(self.slippage, 4),
            "holding_bars": self.holding_bars,
            "entry_reason": self.entry_reason,
            "exit_reason": self.exit_reason,
        }


@dataclass
class Position:
    """Represents an open position."""
    symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    entry_time: datetime
    entry_bar: int
    current_price: float
    unrealized_pnl: float
    entry_reason: Optional[str] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "side": self.side.value,
            "quantity": self.quantity,
            "entry_price": round(self.entry_price, 4),
            "current_price": round(self.current_price, 4),
            "unrealized_pnl": round(self.unrealized_pnl, 2),
            "entry_time": self.entry_time.isoformat(),
        }


@dataclass
class Order:
    """Represents an order."""
    order_id: int
    symbol: str
    order_type: OrderType
    side: OrderSide
    quantity: float
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    created_time: Optional[datetime] = None
    reason: Optional[str] = None


@dataclass
class EquityCurve:
    """Equity curve data."""
    timestamps: List[datetime]
    equity: List[float]
    cash: List[float]
    positions_value: List[float]
    drawdown: List[float]
    drawdown_pct: List[float]

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "start_equity": self.equity[0] if self.equity else 0,
            "end_equity": self.equity[-1] if self.equity else 0,
            "max_equity": max(self.equity) if self.equity else 0,
            "min_equity": min(self.equity) if self.equity else 0,
            "max_drawdown": min(self.drawdown) if self.drawdown else 0,
            "max_drawdown_pct": min(self.drawdown_pct) if self.drawdown_pct else 0,
            "num_bars": len(self.timestamps),
        }


@dataclass
class BacktestConfig:
    """Backtest configuration."""
    # Capital
    initial_capital: float = 100000.0
    currency: str = "USD"

    # Slippage
    fill_model: FillModel = FillModel.FIXED
    slippage_fixed: float = 0.01  # Per share
    slippage_pct: float = 0.0005  # 0.05%
    slippage_volume_impact: float = 0.1  # Impact factor

    # Commissions
    commission_model: CommissionModel = CommissionModel.PER_SHARE
    commission_fixed: float = 1.0  # Per trade
    commission_per_share: float = 0.005
    commission_pct: float = 0.001  # 0.1%
    commission_min: float = 1.0  # Minimum per trade

    # Position limits
    max_positions: int = 10
    max_position_size: float = 0.20  # 20% of portfolio
    allow_shorting: bool = True

    # Risk
    use_stop_loss: bool = False
    default_stop_loss_pct: float = 0.05
    use_take_profit: bool = False
    default_take_profit_pct: float = 0.10

    # Margin (for shorting)
    margin_requirement: float = 0.50  # 50%
    margin_interest_rate: float = 0.05  # Annual


@dataclass
class BacktestResult:
    """Complete backtest results."""
    # Overview
    start_date: datetime
    end_date: datetime
    initial_capital: float
    final_equity: float
    total_return: float
    total_return_pct: float

    # Trade statistics
    num_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win: float
    avg_loss: float
    largest_win: float
    largest_loss: float
    profit_factor: float
    avg_trade_pnl: float

    # Performance metrics
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown: float
    max_drawdown_pct: float
    avg_drawdown: float

    # Time metrics
    avg_holding_bars: float
    max_holding_bars: int
    time_in_market_pct: float

    # Details
    trades: List[Trade]
    equity_curve: EquityCurve
    total_commission: float
    total_slippage: float

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "overview": {
                "start_date": self.start_date.isoformat(),
                "end_date": self.end_date.isoformat(),
                "initial_capital": self.initial_capital,
                "final_equity": round(self.final_equity, 2),
                "total_return": round(self.total_return, 2),
                "total_return_pct": round(self.total_return_pct, 4),
            },
            "trades": {
                "num_trades": self.num_trades,
                "winning_trades": self.winning_trades,
                "losing_trades": self.losing_trades,
                "win_rate": round(self.win_rate, 4),
                "avg_win": round(self.avg_win, 2),
                "avg_loss": round(self.avg_loss, 2),
                "largest_win": round(self.largest_win, 2),
                "largest_loss": round(self.largest_loss, 2),
                "profit_factor": round(self.profit_factor, 4),
            },
            "performance": {
                "sharpe_ratio": round(self.sharpe_ratio, 4),
                "sortino_ratio": round(self.sortino_ratio, 4),
                "calmar_ratio": round(self.calmar_ratio, 4),
                "max_drawdown": round(self.max_drawdown, 2),
                "max_drawdown_pct": round(self.max_drawdown_pct, 4),
            },
            "costs": {
                "total_commission": round(self.total_commission, 2),
                "total_slippage": round(self.total_slippage, 4),
            },
        }


class BacktesterEngine:
    """
    Event-driven backtesting engine.

    Supports multiple assets, slippage/commission modeling,
    and detailed performance tracking.
    """

    def __init__(
        self,
        config: Optional[BacktestConfig] = None,
    ):
        """
        Initialize the backtester.

        Args:
            config: Backtest configuration
        """
        self._config = config or BacktestConfig()
        self._data_feeds: Dict[str, DataFeed] = {}
        self._strategy: Optional[Callable] = None
        self._positions: Dict[str, Position] = {}
        self._pending_orders: List[Order] = []
        self._trades: List[Trade] = []
        self._equity_history: List[Tuple[datetime, float, float, float]] = []
        self._cash: float = self._config.initial_capital
        self._current_bar: int = 0
        self._order_id: int = 0
        self._trade_id: int = 0
        self._callbacks: List[Callable] = []
        self._lock = Lock()
        self._bar_data: Dict[str, Dict] = {}

    def add_callback(self, callback: Callable):
        """Add callback for backtest events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, event: str, data: Dict):
        """Notify callbacks."""
        for callback in self._callbacks:
            try:
                callback(event, data)
            except Exception:
                pass

    def add_data(
        self,
        symbol: str,
        timestamps: List[datetime],
        opens: List[float],
        highs: List[float],
        lows: List[float],
        closes: List[float],
        volumes: List[float],
        extra: Optional[Dict[str, List[float]]] = None,
    ):
        """
        Add data feed for a symbol.

        Args:
            symbol: Symbol identifier
            timestamps: List of bar timestamps
            opens: Open prices
            highs: High prices
            lows: Low prices
            closes: Close prices
            volumes: Volume data
            extra: Additional data (bid, ask, etc.)
        """
        self._data_feeds[symbol] = DataFeed(
            symbol=symbol,
            timestamps=timestamps,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            volumes=volumes,
            extra=extra,
        )

    def add_data_feed(self, feed: DataFeed):
        """Add a DataFeed object."""
        self._data_feeds[feed.symbol] = feed

    def remove_data(self, symbol: str):
        """Remove data feed."""
        self._data_feeds.pop(symbol, None)

    def get_data(self, symbol: str) -> Optional[DataFeed]:
        """Get data feed for symbol."""
        return self._data_feeds.get(symbol)

    def set_strategy(self, strategy: Callable):
        """
        Set the strategy function.

        Strategy function signature:
            def strategy(engine: BacktesterEngine, bar_data: Dict[str, Dict]) -> None

        The strategy should call engine.buy() or engine.sell() to place orders.
        """
        self._strategy = strategy

    def run(
        self,
        start_bar: int = 0,
        end_bar: Optional[int] = None,
    ) -> BacktestResult:
        """
        Run the backtest.

        Args:
            start_bar: Starting bar index
            end_bar: Ending bar index (None = end of data)

        Returns:
            BacktestResult with all metrics and trades
        """
        if not self._data_feeds:
            raise ValueError("No data feeds added")

        if not self._strategy:
            raise ValueError("No strategy set")

        # Reset state
        self._reset()

        # Determine bar range
        max_bars = max(len(feed) for feed in self._data_feeds.values())
        end_bar = end_bar or max_bars

        # Main backtest loop
        for bar in range(start_bar, end_bar):
            self._current_bar = bar
            self._bar_data = self._get_bar_data(bar)

            if not self._bar_data:
                continue

            # Update positions with current prices
            self._update_positions()

            # Check stop losses and take profits
            self._check_exits()

            # Process pending orders
            self._process_orders()

            # Call strategy
            try:
                self._strategy(self, self._bar_data)
            except Exception as e:
                self._notify_callbacks("strategy_error", {"bar": bar, "error": str(e)})

            # Record equity
            self._record_equity()

        # Close all positions at end
        self._close_all_positions("end_of_backtest")

        # Calculate results
        return self._calculate_results()

    def _reset(self):
        """Reset backtest state."""
        self._positions.clear()
        self._pending_orders.clear()
        self._trades.clear()
        self._equity_history.clear()
        self._cash = self._config.initial_capital
        self._current_bar = 0
        self._order_id = 0
        self._trade_id = 0
        self._bar_data.clear()

    def _get_bar_data(self, bar: int) -> Dict[str, Dict]:
        """Get bar data for all symbols."""
        bar_data = {}
        for symbol, feed in self._data_feeds.items():
            if bar < len(feed):
                bar_data[symbol] = feed.get_bar(bar)
        return bar_data

    def _update_positions(self):
        """Update positions with current prices."""
        for symbol, position in self._positions.items():
            if symbol in self._bar_data:
                current_price = self._bar_data[symbol]["close"]
                position.current_price = current_price

                if position.side == OrderSide.BUY:
                    position.unrealized_pnl = (current_price - position.entry_price) * position.quantity
                else:
                    position.unrealized_pnl = (position.entry_price - current_price) * position.quantity

    def _check_exits(self):
        """Check stop loss and take profit."""
        symbols_to_close = []

        for symbol, position in self._positions.items():
            if symbol not in self._bar_data:
                continue

            bar = self._bar_data[symbol]
            low = bar["low"]
            high = bar["high"]

            # Check stop loss
            if position.stop_loss:
                if position.side == OrderSide.BUY and low <= position.stop_loss:
                    symbols_to_close.append((symbol, position.stop_loss, "stop_loss"))
                elif position.side == OrderSide.SELL and high >= position.stop_loss:
                    symbols_to_close.append((symbol, position.stop_loss, "stop_loss"))

            # Check take profit
            if position.take_profit:
                if position.side == OrderSide.BUY and high >= position.take_profit:
                    symbols_to_close.append((symbol, position.take_profit, "take_profit"))
                elif position.side == OrderSide.SELL and low <= position.take_profit:
                    symbols_to_close.append((symbol, position.take_profit, "take_profit"))

        # Close positions
        for symbol, price, reason in symbols_to_close:
            self._close_position(symbol, price, reason)

    def _process_orders(self):
        """Process pending orders."""
        filled_orders = []

        for order in self._pending_orders:
            if order.symbol not in self._bar_data:
                continue

            bar = self._bar_data[order.symbol]
            fill_price = None

            if order.order_type == OrderType.MARKET:
                fill_price = bar["open"]

            elif order.order_type == OrderType.LIMIT:
                if order.side == OrderSide.BUY:
                    if bar["low"] <= order.limit_price:
                        fill_price = min(order.limit_price, bar["open"])
                else:
                    if bar["high"] >= order.limit_price:
                        fill_price = max(order.limit_price, bar["open"])

            elif order.order_type == OrderType.STOP:
                if order.side == OrderSide.BUY:
                    if bar["high"] >= order.stop_price:
                        fill_price = max(order.stop_price, bar["open"])
                else:
                    if bar["low"] <= order.stop_price:
                        fill_price = min(order.stop_price, bar["open"])

            if fill_price is not None:
                self._fill_order(order, fill_price, bar)
                filled_orders.append(order)

        # Remove filled orders
        for order in filled_orders:
            self._pending_orders.remove(order)

    def _fill_order(self, order: Order, fill_price: float, bar: Dict):
        """Fill an order."""
        # Apply slippage
        slippage = self._calculate_slippage(order, fill_price, bar)
        if order.side == OrderSide.BUY:
            adjusted_price = fill_price + slippage
        else:
            adjusted_price = fill_price - slippage

        # Calculate commission
        commission = self._calculate_commission(order, adjusted_price)

        # Check if this closes an existing position
        if order.symbol in self._positions:
            position = self._positions[order.symbol]
            if position.side != order.side:
                # Closing position
                self._close_position(order.symbol, adjusted_price, order.reason, commission, slippage)
                return

        # Opening new position
        cost = adjusted_price * order.quantity + commission

        if order.side == OrderSide.BUY:
            if cost > self._cash:
                self._notify_callbacks("order_rejected", {"reason": "insufficient_cash", "order": order})
                return
            self._cash -= cost
        else:
            if not self._config.allow_shorting:
                self._notify_callbacks("order_rejected", {"reason": "shorting_not_allowed", "order": order})
                return
            # For shorts, receive cash
            self._cash += (adjusted_price * order.quantity) - commission

        # Check position limits
        if len(self._positions) >= self._config.max_positions:
            self._notify_callbacks("order_rejected", {"reason": "max_positions", "order": order})
            return

        # Create position
        stop_loss = None
        take_profit = None

        if self._config.use_stop_loss:
            if order.side == OrderSide.BUY:
                stop_loss = adjusted_price * (1 - self._config.default_stop_loss_pct)
            else:
                stop_loss = adjusted_price * (1 + self._config.default_stop_loss_pct)

        if self._config.use_take_profit:
            if order.side == OrderSide.BUY:
                take_profit = adjusted_price * (1 + self._config.default_take_profit_pct)
            else:
                take_profit = adjusted_price * (1 - self._config.default_take_profit_pct)

        position = Position(
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            entry_price=adjusted_price,
            entry_time=bar["timestamp"],
            entry_bar=self._current_bar,
            current_price=adjusted_price,
            unrealized_pnl=0,
            entry_reason=order.reason,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )

        self._positions[order.symbol] = position
        self._notify_callbacks("position_opened", position.to_dict())

    def _close_position(
        self,
        symbol: str,
        exit_price: float,
        reason: str,
        commission: float = 0,
        slippage: float = 0,
    ):
        """Close a position."""
        if symbol not in self._positions:
            return

        position = self._positions[symbol]

        if commission == 0:
            # Calculate commission for closing order
            class FakeOrder:
                pass
            order = FakeOrder()
            order.quantity = position.quantity
            order.side = OrderSide.SELL if position.side == OrderSide.BUY else OrderSide.BUY
            commission = self._calculate_commission(order, exit_price)

        # Calculate P&L
        if position.side == OrderSide.BUY:
            pnl = (exit_price - position.entry_price) * position.quantity - commission
            pnl_pct = (exit_price - position.entry_price) / position.entry_price
        else:
            pnl = (position.entry_price - exit_price) * position.quantity - commission
            pnl_pct = (position.entry_price - exit_price) / position.entry_price

        # Get current bar data
        bar = self._bar_data.get(symbol, {})
        exit_time = bar.get("timestamp", position.entry_time)

        # Create trade record
        self._trade_id += 1
        trade = Trade(
            trade_id=self._trade_id,
            symbol=symbol,
            side=position.side,
            quantity=position.quantity,
            entry_price=position.entry_price,
            exit_price=exit_price,
            entry_time=position.entry_time,
            exit_time=exit_time,
            pnl=pnl,
            pnl_pct=pnl_pct,
            commission=commission,
            slippage=slippage,
            holding_bars=self._current_bar - position.entry_bar,
            entry_reason=position.entry_reason,
            exit_reason=reason,
        )

        self._trades.append(trade)

        # Update cash
        if position.side == OrderSide.BUY:
            self._cash += exit_price * position.quantity - commission
        else:
            # Close short: return shares
            self._cash -= exit_price * position.quantity + commission

        # Remove position
        del self._positions[symbol]

        self._notify_callbacks("position_closed", trade.to_dict())

    def _close_all_positions(self, reason: str):
        """Close all open positions."""
        symbols = list(self._positions.keys())
        for symbol in symbols:
            if symbol in self._bar_data:
                exit_price = self._bar_data[symbol]["close"]
                self._close_position(symbol, exit_price, reason)

    def _calculate_slippage(self, order: Order, price: float, bar: Dict) -> float:
        """Calculate slippage."""
        if self._config.fill_model == FillModel.ZERO:
            return 0

        elif self._config.fill_model == FillModel.FIXED:
            return self._config.slippage_fixed

        elif self._config.fill_model == FillModel.PERCENTAGE:
            return price * self._config.slippage_pct

        elif self._config.fill_model == FillModel.VOLUME_BASED:
            volume = bar.get("volume", 1)
            if volume > 0:
                participation = order.quantity / volume
                return price * self._config.slippage_volume_impact * participation
            return 0

        elif self._config.fill_model == FillModel.SPREAD:
            bid = bar.get("bid", price * 0.9999)
            ask = bar.get("ask", price * 1.0001)
            spread = ask - bid
            return spread / 2

        return 0

    def _calculate_commission(self, order, price: float) -> float:
        """Calculate commission."""
        if self._config.commission_model == CommissionModel.ZERO:
            return 0

        elif self._config.commission_model == CommissionModel.FIXED_PER_TRADE:
            return self._config.commission_fixed

        elif self._config.commission_model == CommissionModel.PER_SHARE:
            return max(
                order.quantity * self._config.commission_per_share,
                self._config.commission_min,
            )

        elif self._config.commission_model == CommissionModel.PERCENTAGE:
            return max(
                order.quantity * price * self._config.commission_pct,
                self._config.commission_min,
            )

        return 0

    def _record_equity(self):
        """Record equity for current bar."""
        positions_value = sum(
            p.quantity * p.current_price
            if p.side == OrderSide.BUY
            else p.quantity * (2 * p.entry_price - p.current_price)
            for p in self._positions.values()
        )

        equity = self._cash + positions_value

        # Get timestamp from any symbol
        timestamp = datetime.now()
        for symbol, bar in self._bar_data.items():
            if "timestamp" in bar:
                timestamp = bar["timestamp"]
                break

        self._equity_history.append((timestamp, equity, self._cash, positions_value))

    def _calculate_results(self) -> BacktestResult:
        """Calculate backtest results."""
        if not self._equity_history:
            raise ValueError("No equity history")

        # Extract equity curve
        timestamps = [e[0] for e in self._equity_history]
        equity = [e[1] for e in self._equity_history]
        cash = [e[2] for e in self._equity_history]
        positions_value = [e[3] for e in self._equity_history]

        # Calculate drawdown
        peak = equity[0]
        drawdown = []
        drawdown_pct = []

        for e in equity:
            peak = max(peak, e)
            dd = e - peak
            drawdown.append(dd)
            drawdown_pct.append(dd / peak if peak > 0 else 0)

        equity_curve = EquityCurve(
            timestamps=timestamps,
            equity=equity,
            cash=cash,
            positions_value=positions_value,
            drawdown=drawdown,
            drawdown_pct=drawdown_pct,
        )

        # Trade statistics
        num_trades = len(self._trades)
        winning_trades = [t for t in self._trades if t.pnl > 0]
        losing_trades = [t for t in self._trades if t.pnl <= 0]

        win_rate = len(winning_trades) / num_trades if num_trades > 0 else 0
        avg_win = np.mean([t.pnl for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([t.pnl for t in losing_trades]) if losing_trades else 0
        largest_win = max([t.pnl for t in self._trades]) if self._trades else 0
        largest_loss = min([t.pnl for t in self._trades]) if self._trades else 0

        gross_profit = sum(t.pnl for t in winning_trades)
        gross_loss = abs(sum(t.pnl for t in losing_trades))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        avg_trade_pnl = np.mean([t.pnl for t in self._trades]) if self._trades else 0
        avg_holding_bars = np.mean([t.holding_bars for t in self._trades]) if self._trades else 0
        max_holding_bars = max([t.holding_bars for t in self._trades]) if self._trades else 0

        # Time in market
        bars_in_market = sum(t.holding_bars for t in self._trades)
        total_bars = len(equity)
        time_in_market_pct = bars_in_market / total_bars if total_bars > 0 else 0

        # Performance metrics
        returns = np.diff(equity) / np.array(equity[:-1]) if len(equity) > 1 else [0]
        sharpe_ratio = self._calculate_sharpe(returns)
        sortino_ratio = self._calculate_sortino(returns)
        calmar_ratio = self._calculate_calmar(equity, drawdown_pct)

        max_drawdown = min(drawdown)
        max_drawdown_pct = min(drawdown_pct)
        avg_drawdown = np.mean([d for d in drawdown if d < 0]) if any(d < 0 for d in drawdown) else 0

        # Costs
        total_commission = sum(t.commission for t in self._trades)
        total_slippage = sum(t.slippage for t in self._trades)

        # Returns
        total_return = equity[-1] - equity[0]
        total_return_pct = total_return / equity[0] if equity[0] > 0 else 0

        return BacktestResult(
            start_date=timestamps[0],
            end_date=timestamps[-1],
            initial_capital=self._config.initial_capital,
            final_equity=equity[-1],
            total_return=total_return,
            total_return_pct=total_return_pct,
            num_trades=num_trades,
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            win_rate=win_rate,
            avg_win=avg_win,
            avg_loss=avg_loss,
            largest_win=largest_win,
            largest_loss=largest_loss,
            profit_factor=profit_factor,
            avg_trade_pnl=avg_trade_pnl,
            sharpe_ratio=sharpe_ratio,
            sortino_ratio=sortino_ratio,
            calmar_ratio=calmar_ratio,
            max_drawdown=max_drawdown,
            max_drawdown_pct=max_drawdown_pct,
            avg_drawdown=avg_drawdown,
            avg_holding_bars=avg_holding_bars,
            max_holding_bars=max_holding_bars,
            time_in_market_pct=time_in_market_pct,
            trades=self._trades,
            equity_curve=equity_curve,
            total_commission=total_commission,
            total_slippage=total_slippage,
        )

    def _calculate_sharpe(self, returns: np.ndarray, risk_free_rate: float = 0.02) -> float:
        """Calculate Sharpe ratio."""
        if len(returns) < 2:
            return 0

        excess_returns = returns - risk_free_rate / 252
        std = np.std(excess_returns)

        if std == 0:
            return 0

        return float(np.mean(excess_returns) / std * np.sqrt(252))

    def _calculate_sortino(self, returns: np.ndarray, risk_free_rate: float = 0.02) -> float:
        """Calculate Sortino ratio."""
        if len(returns) < 2:
            return 0

        excess_returns = returns - risk_free_rate / 252
        downside = returns[returns < 0]

        if len(downside) == 0:
            return float('inf')

        downside_std = np.std(downside)
        if downside_std == 0:
            return 0

        return float(np.mean(excess_returns) / downside_std * np.sqrt(252))

    def _calculate_calmar(self, equity: List[float], drawdown_pct: List[float]) -> float:
        """Calculate Calmar ratio."""
        if len(equity) < 2:
            return 0

        total_return = (equity[-1] / equity[0]) - 1
        max_dd = abs(min(drawdown_pct))

        if max_dd == 0:
            return float('inf')

        return float(total_return / max_dd)

    # ==========================================================================
    # Trading API (called by strategies)
    # ==========================================================================

    def buy(
        self,
        symbol: str,
        quantity: float,
        order_type: OrderType = OrderType.MARKET,
        limit_price: Optional[float] = None,
        stop_price: Optional[float] = None,
        reason: Optional[str] = None,
    ) -> int:
        """
        Place a buy order.

        Args:
            symbol: Symbol to buy
            quantity: Number of shares
            order_type: Order type
            limit_price: Limit price for limit orders
            stop_price: Stop price for stop orders
            reason: Reason for trade

        Returns:
            Order ID
        """
        return self._place_order(
            symbol, OrderSide.BUY, quantity, order_type,
            limit_price, stop_price, reason
        )

    def sell(
        self,
        symbol: str,
        quantity: float,
        order_type: OrderType = OrderType.MARKET,
        limit_price: Optional[float] = None,
        stop_price: Optional[float] = None,
        reason: Optional[str] = None,
    ) -> int:
        """
        Place a sell order.

        Args:
            symbol: Symbol to sell
            quantity: Number of shares
            order_type: Order type
            limit_price: Limit price for limit orders
            stop_price: Stop price for stop orders
            reason: Reason for trade

        Returns:
            Order ID
        """
        return self._place_order(
            symbol, OrderSide.SELL, quantity, order_type,
            limit_price, stop_price, reason
        )

    def close(self, symbol: str, reason: Optional[str] = None):
        """Close position in a symbol."""
        if symbol in self._positions:
            position = self._positions[symbol]
            if position.side == OrderSide.BUY:
                self.sell(symbol, position.quantity, reason=reason or "close")
            else:
                self.buy(symbol, position.quantity, reason=reason or "close")

    def close_all(self, reason: Optional[str] = None):
        """Close all positions."""
        for symbol in list(self._positions.keys()):
            self.close(symbol, reason)

    def _place_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        order_type: OrderType,
        limit_price: Optional[float],
        stop_price: Optional[float],
        reason: Optional[str],
    ) -> int:
        """Place an order."""
        self._order_id += 1

        order = Order(
            order_id=self._order_id,
            symbol=symbol,
            order_type=order_type,
            side=side,
            quantity=quantity,
            limit_price=limit_price,
            stop_price=stop_price,
            reason=reason,
        )

        self._pending_orders.append(order)

        return self._order_id

    # ==========================================================================
    # Information API (called by strategies)
    # ==========================================================================

    def get_position(self, symbol: str) -> Optional[Position]:
        """Get position for a symbol."""
        return self._positions.get(symbol)

    def get_positions(self) -> Dict[str, Position]:
        """Get all positions."""
        return self._positions.copy()

    def get_cash(self) -> float:
        """Get current cash."""
        return self._cash

    def get_equity(self) -> float:
        """Get current equity."""
        positions_value = sum(
            p.quantity * p.current_price
            if p.side == OrderSide.BUY
            else p.quantity * (2 * p.entry_price - p.current_price)
            for p in self._positions.values()
        )
        return self._cash + positions_value

    def get_bar_data(self) -> Dict[str, Dict]:
        """Get current bar data."""
        return self._bar_data.copy()

    def get_current_bar(self) -> int:
        """Get current bar index."""
        return self._current_bar

    def get_trades(self) -> List[Trade]:
        """Get completed trades."""
        return self._trades.copy()

    def get_history(
        self,
        symbol: str,
        field: str = "close",
        lookback: int = 20,
    ) -> List[float]:
        """
        Get historical data.

        Args:
            symbol: Symbol
            field: Field name (open, high, low, close, volume)
            lookback: Number of bars to look back

        Returns:
            List of values
        """
        if symbol not in self._data_feeds:
            return []

        feed = self._data_feeds[symbol]
        start = max(0, self._current_bar - lookback + 1)
        end = self._current_bar + 1

        if field == "open":
            return feed.opens[start:end]
        elif field == "high":
            return feed.highs[start:end]
        elif field == "low":
            return feed.lows[start:end]
        elif field == "close":
            return feed.closes[start:end]
        elif field == "volume":
            return feed.volumes[start:end]
        elif feed.extra and field in feed.extra:
            return feed.extra[field][start:end]

        return []

    def summary(self) -> Dict:
        """Get backtest summary."""
        return {
            "data_feeds": {s: f.to_dict() for s, f in self._data_feeds.items()},
            "config": {
                "initial_capital": self._config.initial_capital,
                "fill_model": self._config.fill_model.value,
                "commission_model": self._config.commission_model.value,
            },
            "state": {
                "current_bar": self._current_bar,
                "cash": self._cash,
                "num_positions": len(self._positions),
                "num_trades": len(self._trades),
            },
        }
