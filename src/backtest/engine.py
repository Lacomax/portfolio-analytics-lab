"""
Backtesting Engine
==================
Test trading strategies against historical data.

Features:
- Signal-based strategy testing
- Position management with stop-loss and take-profit
- Commission and slippage modeling
- Performance metrics calculation
- Integration with risk analytics
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

from src.config import get_config

logger = logging.getLogger(__name__)

# Load from config.yaml (backtest section)
_cfg = get_config()
_backtest_cfg = _cfg._raw.get("backtest", {})


class TradeType(Enum):
    """Trade types"""

    LONG = "LONG"
    SHORT = "SHORT"


class ExitReason(Enum):
    """Exit reasons"""

    SIGNAL = "signal"  # Strategy signal to exit
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"
    TIME_STOP = "time_stop"
    END_OF_DATA = "end_of_data"


@dataclass
class Trade:
    """A completed trade"""

    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    trade_type: TradeType
    quantity: int
    pnl: float
    return_pct: float
    exit_reason: ExitReason
    bars_held: int
    commission: float = 0.0
    slippage: float = 0.0
    metadata: Dict = field(default_factory=dict)

    @property
    def is_winner(self) -> bool:
        return self.pnl > 0

    @property
    def gross_pnl(self) -> float:
        """P&L before commissions"""
        return self.pnl + self.commission

    def to_dict(self) -> Dict:
        return {
            "entry_time": self.entry_time.isoformat()
            if isinstance(self.entry_time, datetime)
            else str(self.entry_time),
            "exit_time": self.exit_time.isoformat()
            if isinstance(self.exit_time, datetime)
            else str(self.exit_time),
            "entry_price": round(self.entry_price, 2),
            "exit_price": round(self.exit_price, 2),
            "type": self.trade_type.value,
            "quantity": self.quantity,
            "pnl": round(self.pnl, 2),
            "return_pct": round(self.return_pct, 2),
            "exit_reason": self.exit_reason.value,
            "bars_held": self.bars_held,
            "is_winner": self.is_winner,
        }


@dataclass
class BacktestConfig:
    """Configuration for backtesting - loads defaults from config.yaml"""

    initial_capital: float = _backtest_cfg.get("initial_capital", 10000.0)
    position_size_pct: float = _backtest_cfg.get("position_size_pct", 0.20)
    max_positions: int = _backtest_cfg.get("max_positions", 5)
    stop_loss_pct: float = _backtest_cfg.get("stop_loss_pct", 0.08)
    take_profit_pct: float = _backtest_cfg.get("take_profit_pct", 0.15)
    max_bars_held: int = _backtest_cfg.get("max_bars_held", 50)
    # Commission: use percentage if configured, otherwise flat fee
    commission_per_trade: float = (
        _backtest_cfg.get("commission_pct", 0.0014)
        if _backtest_cfg.get("use_percentage_commission", True)
        else 1.0
    )
    slippage_pct: float = _backtest_cfg.get("slippage_pct", 0.0002)
    allow_shorting: bool = True
    pyramiding: int = _backtest_cfg.get("pyramiding", 1)


@dataclass
class Position:
    """An open position"""

    entry_bar: int
    entry_time: datetime
    entry_price: float
    trade_type: TradeType
    quantity: int
    stop_loss: float
    take_profit: float


@dataclass
class BacktestResult:
    """Results from a backtest"""

    # Basic stats
    initial_capital: float
    final_capital: float
    total_return: float
    total_return_pct: float
    num_trades: int

    # Trade stats
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win: float
    avg_loss: float
    largest_win: float
    largest_loss: float
    profit_factor: float

    # Risk metrics
    max_drawdown: float
    max_drawdown_pct: float
    avg_bars_held: float
    sharpe_ratio: float

    # Time stats
    start_date: datetime
    end_date: datetime
    trading_days: int

    # Detailed data
    trades: List[Trade]
    equity_curve: List[float]
    drawdown_curve: List[float]

    def to_dict(self) -> Dict:
        return {
            "performance": {
                "initial_capital": self.initial_capital,
                "final_capital": round(self.final_capital, 2),
                "total_return": round(self.total_return, 2),
                "total_return_pct": round(self.total_return_pct, 2),
                "sharpe_ratio": round(self.sharpe_ratio, 2),
            },
            "trades": {
                "total": self.num_trades,
                "winners": self.winning_trades,
                "losers": self.losing_trades,
                "win_rate_pct": round(self.win_rate * 100, 1),
                "profit_factor": round(self.profit_factor, 2),
                "avg_win": round(self.avg_win, 2),
                "avg_loss": round(self.avg_loss, 2),
                "largest_win": round(self.largest_win, 2),
                "largest_loss": round(self.largest_loss, 2),
                "avg_bars_held": round(self.avg_bars_held, 1),
            },
            "risk": {
                "max_drawdown": round(self.max_drawdown, 2),
                "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            },
            "period": {
                "start": self.start_date.isoformat()
                if isinstance(self.start_date, datetime)
                else str(self.start_date),
                "end": self.end_date.isoformat()
                if isinstance(self.end_date, datetime)
                else str(self.end_date),
                "trading_days": self.trading_days,
            },
        }

    def summary(self) -> str:
        """Human-readable summary"""
        return f"""
Backtest Summary
================
Period: {self.start_date} to {self.end_date} ({self.trading_days} days)

Performance:
  Initial Capital: ${self.initial_capital:,.2f}
  Final Capital:   ${self.final_capital:,.2f}
  Total Return:    ${self.total_return:,.2f} ({self.total_return_pct:.1f}%)
  Sharpe Ratio:    {self.sharpe_ratio:.2f}

Trades:
  Total:       {self.num_trades}
  Win Rate:    {self.win_rate*100:.1f}% ({self.winning_trades}W / {self.losing_trades}L)
  Profit Factor: {self.profit_factor:.2f}
  Avg Win:     ${self.avg_win:,.2f}
  Avg Loss:    ${self.avg_loss:,.2f}
  Avg Bars:    {self.avg_bars_held:.1f}

Risk:
  Max Drawdown: ${self.max_drawdown:,.2f} ({self.max_drawdown_pct:.1f}%)
"""


class BacktestEngine:
    """
    Backtesting engine for trading strategies.

    Usage:
        engine = BacktestEngine(config)
        result = engine.run(data, strategy)
    """

    def __init__(self, config: Optional[BacktestConfig] = None):
        """
        Initialize backtest engine.

        Args:
            config: Backtest configuration
        """
        self.config = config or BacktestConfig()
        self.reset()

    def reset(self):
        """Reset engine state"""
        self.capital = self.config.initial_capital
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.equity_curve: List[float] = []
        self.drawdown_curve: List[float] = []
        self.peak_equity = self.config.initial_capital

    def run(
        self,
        data: pd.DataFrame,
        signal_generator: Callable[[pd.DataFrame], pd.DataFrame],
        signal_column: str = "signal",
    ) -> BacktestResult:
        """
        Run backtest on historical data.

        Args:
            data: DataFrame with columns [time, open, high, low, close, volume]
            signal_generator: Function that adds signal column to dataframe
            signal_column: Name of signal column (default "signal")

        Returns:
            BacktestResult with performance metrics
        """
        self.reset()

        # Validate data
        required_cols = ["time", "open", "high", "low", "close"]
        for col in required_cols:
            if col not in data.columns:
                raise ValueError(f"Missing required column: {col}")

        # Generate signals
        df = signal_generator(data.copy())

        if signal_column not in df.columns:
            raise ValueError(
                f"Signal column '{signal_column}' not found after applying strategy"
            )

        # Run simulation
        for bar_idx in range(len(df)):
            bar = df.iloc[bar_idx]
            bar_time = bar["time"]
            bar["open"]
            bar_high = bar["high"]
            bar_low = bar["low"]
            bar_close = bar["close"]
            signal = bar.get(signal_column, 0)

            # Check existing positions
            self._check_positions(bar_idx, bar_time, bar_high, bar_low, bar_close)

            # Process new signals
            if signal != 0 and len(self.positions) < self.config.max_positions:
                self._process_signal(bar_idx, bar_time, bar_close, signal)

            # Record equity
            self._update_equity(bar_close)

        # Close remaining positions at end
        if self.positions:
            final_bar = df.iloc[-1]
            for symbol in list(self.positions.keys()):
                self._close_position(
                    symbol,
                    len(df) - 1,
                    final_bar["time"],
                    final_bar["close"],
                    ExitReason.END_OF_DATA,
                )

        # Calculate results
        return self._calculate_results(df)

    def _process_signal(
        self, bar_idx: int, bar_time: datetime, price: float, signal: int
    ):
        """Process a trading signal"""
        # Determine trade type
        if signal > 0:
            trade_type = TradeType.LONG
        elif signal < 0 and self.config.allow_shorting:
            trade_type = TradeType.SHORT
        else:
            return

        # Calculate position size
        position_value = self.capital * self.config.position_size_pct
        quantity = int(position_value / price)

        if quantity <= 0:
            return

        # Apply slippage
        slippage = price * self.config.slippage_pct
        if trade_type == TradeType.LONG:
            entry_price = price + slippage
        else:
            entry_price = price - slippage

        # Calculate stop loss and take profit
        if trade_type == TradeType.LONG:
            stop_loss = entry_price * (1 - self.config.stop_loss_pct)
            take_profit = entry_price * (1 + self.config.take_profit_pct)
        else:
            stop_loss = entry_price * (1 + self.config.stop_loss_pct)
            take_profit = entry_price * (1 - self.config.take_profit_pct)

        # Create position
        symbol = f"pos_{len(self.trades) + len(self.positions)}"
        self.positions[symbol] = Position(
            entry_bar=bar_idx,
            entry_time=bar_time,
            entry_price=entry_price,
            trade_type=trade_type,
            quantity=quantity,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )

        # Deduct commission
        self.capital -= self.config.commission_per_trade

        logger.debug(f"Opened {trade_type.value} position at {entry_price:.2f}")

    def _check_positions(
        self,
        bar_idx: int,
        bar_time: datetime,
        bar_high: float,
        bar_low: float,
        bar_close: float,
    ):
        """Check positions for exits"""
        for symbol in list(self.positions.keys()):
            pos = self.positions[symbol]

            # Check time stop
            bars_held = bar_idx - pos.entry_bar
            if bars_held >= self.config.max_bars_held:
                self._close_position(
                    symbol, bar_idx, bar_time, bar_close, ExitReason.TIME_STOP
                )
                continue

            # Check stop loss and take profit
            if pos.trade_type == TradeType.LONG:
                # Stop loss hit
                if bar_low <= pos.stop_loss:
                    self._close_position(
                        symbol, bar_idx, bar_time, pos.stop_loss, ExitReason.STOP_LOSS
                    )
                    continue
                # Take profit hit
                if bar_high >= pos.take_profit:
                    self._close_position(
                        symbol,
                        bar_idx,
                        bar_time,
                        pos.take_profit,
                        ExitReason.TAKE_PROFIT,
                    )
                    continue
            else:  # SHORT
                # Stop loss hit
                if bar_high >= pos.stop_loss:
                    self._close_position(
                        symbol, bar_idx, bar_time, pos.stop_loss, ExitReason.STOP_LOSS
                    )
                    continue
                # Take profit hit
                if bar_low <= pos.take_profit:
                    self._close_position(
                        symbol,
                        bar_idx,
                        bar_time,
                        pos.take_profit,
                        ExitReason.TAKE_PROFIT,
                    )
                    continue

    def _close_position(
        self,
        symbol: str,
        bar_idx: int,
        bar_time: datetime,
        exit_price: float,
        exit_reason: ExitReason,
    ):
        """Close a position"""
        if symbol not in self.positions:
            return

        pos = self.positions[symbol]

        # Apply slippage on exit
        slippage = exit_price * self.config.slippage_pct
        if pos.trade_type == TradeType.LONG:
            exit_price -= slippage
        else:
            exit_price += slippage

        # Calculate P&L
        if pos.trade_type == TradeType.LONG:
            gross_pnl = (exit_price - pos.entry_price) * pos.quantity
        else:
            gross_pnl = (pos.entry_price - exit_price) * pos.quantity

        commission = self.config.commission_per_trade * 2  # Entry + exit
        slippage_cost = slippage * pos.quantity * 2
        net_pnl = gross_pnl - commission

        return_pct = (exit_price - pos.entry_price) / pos.entry_price * 100
        if pos.trade_type == TradeType.SHORT:
            return_pct = -return_pct

        # Record trade
        trade = Trade(
            entry_time=pos.entry_time,
            exit_time=bar_time,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            trade_type=pos.trade_type,
            quantity=pos.quantity,
            pnl=net_pnl,
            return_pct=return_pct,
            exit_reason=exit_reason,
            bars_held=bar_idx - pos.entry_bar,
            commission=commission,
            slippage=slippage_cost,
        )
        self.trades.append(trade)

        # Update capital
        self.capital += net_pnl

        # Remove position
        del self.positions[symbol]

        logger.debug(
            f"Closed {pos.trade_type.value} at {exit_price:.2f}, P&L: ${net_pnl:.2f}"
        )

    def _update_equity(self, current_price: float):
        """Update equity curve"""
        # Calculate unrealized P&L
        unrealized = 0
        for pos in self.positions.values():
            if pos.trade_type == TradeType.LONG:
                unrealized += (current_price - pos.entry_price) * pos.quantity
            else:
                unrealized += (pos.entry_price - current_price) * pos.quantity

        current_equity = self.capital + unrealized
        self.equity_curve.append(current_equity)

        # Update peak and drawdown
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity

        drawdown = self.peak_equity - current_equity
        self.drawdown_curve.append(drawdown)

    def _calculate_results(self, df: pd.DataFrame) -> BacktestResult:
        """Calculate backtest results"""
        # Basic stats
        initial = self.config.initial_capital
        final = self.capital
        total_return = final - initial
        total_return_pct = (total_return / initial) * 100 if initial > 0 else 0

        # Trade stats
        num_trades = len(self.trades)
        if num_trades == 0:
            return self._empty_result(df)

        winners = [t for t in self.trades if t.is_winner]
        losers = [t for t in self.trades if not t.is_winner]

        winning_trades = len(winners)
        losing_trades = len(losers)
        win_rate = winning_trades / num_trades

        gross_profit = sum(t.pnl for t in winners) if winners else 0
        gross_loss = abs(sum(t.pnl for t in losers)) if losers else 0

        avg_win = gross_profit / winning_trades if winning_trades > 0 else 0
        avg_loss = gross_loss / losing_trades if losing_trades > 0 else 0

        largest_win = max((t.pnl for t in winners), default=0)
        largest_loss = abs(min((t.pnl for t in losers), default=0))

        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")
        if profit_factor == float("inf"):
            profit_factor = 999.99

        avg_bars = np.mean([t.bars_held for t in self.trades])

        # Risk metrics
        max_drawdown = max(self.drawdown_curve) if self.drawdown_curve else 0
        max_drawdown_pct = (
            (max_drawdown / self.peak_equity * 100) if self.peak_equity > 0 else 0
        )

        # Sharpe ratio
        if len(self.equity_curve) > 1:
            equity_array = np.array(self.equity_curve)
            returns = np.diff(equity_array) / equity_array[:-1]
            if len(returns) > 0 and np.std(returns) > 0:
                sharpe = (np.mean(returns) / np.std(returns)) * np.sqrt(252)
            else:
                sharpe = 0
        else:
            sharpe = 0

        # Time stats
        start_date = df.iloc[0]["time"]
        end_date = df.iloc[-1]["time"]

        if isinstance(start_date, datetime) and isinstance(end_date, datetime):
            trading_days = (end_date - start_date).days
        else:
            trading_days = len(df)

        return BacktestResult(
            initial_capital=initial,
            final_capital=final,
            total_return=total_return,
            total_return_pct=total_return_pct,
            num_trades=num_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            win_rate=win_rate,
            avg_win=avg_win,
            avg_loss=avg_loss,
            largest_win=largest_win,
            largest_loss=largest_loss,
            profit_factor=profit_factor,
            max_drawdown=max_drawdown,
            max_drawdown_pct=max_drawdown_pct,
            avg_bars_held=avg_bars,
            sharpe_ratio=sharpe,
            start_date=start_date,
            end_date=end_date,
            trading_days=trading_days,
            trades=self.trades,
            equity_curve=self.equity_curve,
            drawdown_curve=self.drawdown_curve,
        )

    def _empty_result(self, df: pd.DataFrame) -> BacktestResult:
        """Return empty result when no trades"""
        start_date = df.iloc[0]["time"]
        end_date = df.iloc[-1]["time"]

        return BacktestResult(
            initial_capital=self.config.initial_capital,
            final_capital=self.capital,
            total_return=0,
            total_return_pct=0,
            num_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate=0,
            avg_win=0,
            avg_loss=0,
            largest_win=0,
            largest_loss=0,
            profit_factor=0,
            max_drawdown=0,
            max_drawdown_pct=0,
            avg_bars_held=0,
            sharpe_ratio=0,
            start_date=start_date,
            end_date=end_date,
            trading_days=len(df),
            trades=[],
            equity_curve=self.equity_curve,
            drawdown_curve=self.drawdown_curve,
        )

    def run_multiple(
        self,
        data: pd.DataFrame,
        strategies: Dict[str, Callable],
        signal_column: str = "signal",
    ) -> Dict[str, BacktestResult]:
        """
        Run backtest for multiple strategies.

        Args:
            data: Historical data
            strategies: Dict of {name: signal_generator}
            signal_column: Name of signal column

        Returns:
            Dict of {name: BacktestResult}
        """
        results = {}

        for name, strategy in strategies.items():
            logger.info(f"Running backtest for {name}")
            try:
                results[name] = self.run(data, strategy, signal_column)
            except Exception as e:
                logger.error(f"Error running {name}: {e}")

        return results

    def compare_strategies(self, results: Dict[str, BacktestResult]) -> pd.DataFrame:
        """
        Compare multiple strategy results.

        Args:
            results: Dict of {name: BacktestResult}

        Returns:
            DataFrame with comparison metrics
        """
        comparison = []

        for name, result in results.items():
            comparison.append(
                {
                    "strategy": name,
                    "return_pct": result.total_return_pct,
                    "sharpe": result.sharpe_ratio,
                    "win_rate": result.win_rate * 100,
                    "profit_factor": result.profit_factor,
                    "max_dd_pct": result.max_drawdown_pct,
                    "trades": result.num_trades,
                    "avg_trade": result.total_return / result.num_trades
                    if result.num_trades > 0
                    else 0,
                }
            )

        return pd.DataFrame(comparison).sort_values("sharpe", ascending=False)
