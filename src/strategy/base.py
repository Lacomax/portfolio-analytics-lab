"""
Strategy Base Classes
=====================
Foundation for building trading strategies.

Features:
- Lifecycle hooks (on_bar, on_signal, on_fill)
- Signal generation interface
- Position sizing integration
- Performance tracking
- Regime-aware strategies
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any, Callable
import numpy as np
import pandas as pd


class SignalType(Enum):
    """Signal direction"""
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    EXIT_LONG = "exit_long"
    EXIT_SHORT = "exit_short"
    EXIT_ALL = "exit_all"


class StrategyMode(Enum):
    """Strategy execution mode"""
    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"


@dataclass
class Signal:
    """Trading signal with metadata"""
    signal_type: SignalType
    symbol: str
    strength: float = 1.0  # 0-1 confidence
    price: Optional[float] = None
    quantity: Optional[int] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    timestamp: datetime = field(default_factory=datetime.now)
    reason: str = ""
    metadata: Dict = field(default_factory=dict)

    @property
    def is_entry(self) -> bool:
        return self.signal_type in [SignalType.BUY, SignalType.SELL]

    @property
    def is_exit(self) -> bool:
        return self.signal_type in [
            SignalType.EXIT_LONG, SignalType.EXIT_SHORT, SignalType.EXIT_ALL
        ]

    @property
    def is_long(self) -> bool:
        return self.signal_type == SignalType.BUY

    @property
    def is_short(self) -> bool:
        return self.signal_type == SignalType.SELL

    def to_dict(self) -> Dict:
        return {
            "signal_type": self.signal_type.value,
            "symbol": self.symbol,
            "strength": round(self.strength, 4),
            "price": self.price,
            "quantity": self.quantity,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "timestamp": self.timestamp.isoformat(),
            "reason": self.reason,
            "metadata": self.metadata
        }


@dataclass
class StrategyConfig:
    """Strategy configuration"""
    name: str
    symbols: List[str]
    timeframe: str = "5m"
    max_positions: int = 5
    position_size_pct: float = 0.1  # 10% of portfolio per position
    stop_loss_pct: float = 0.02  # 2% stop loss
    take_profit_pct: float = 0.04  # 4% take profit
    use_trailing_stop: bool = False
    trailing_stop_pct: float = 0.01
    min_signal_strength: float = 0.5
    cooldown_bars: int = 5  # Bars to wait after trade
    regime_filter: bool = False  # Filter signals by regime
    allowed_regimes: List[str] = field(default_factory=lambda: ["uptrend", "downtrend"])
    parameters: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "symbols": self.symbols,
            "timeframe": self.timeframe,
            "max_positions": self.max_positions,
            "position_size_pct": self.position_size_pct,
            "stop_loss_pct": self.stop_loss_pct,
            "take_profit_pct": self.take_profit_pct,
            "min_signal_strength": self.min_signal_strength,
            "regime_filter": self.regime_filter,
            "parameters": self.parameters
        }


@dataclass
class StrategyState:
    """Current strategy state"""
    is_active: bool = True
    current_positions: Dict[str, Dict] = field(default_factory=dict)
    pending_signals: List[Signal] = field(default_factory=list)
    last_signal_time: Dict[str, datetime] = field(default_factory=dict)
    bars_since_trade: Dict[str, int] = field(default_factory=dict)
    current_regime: str = "unknown"

    # Performance tracking
    total_signals: int = 0
    executed_signals: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0

    @property
    def position_count(self) -> int:
        return len(self.current_positions)

    @property
    def win_rate(self) -> float:
        total = self.winning_trades + self.losing_trades
        return self.winning_trades / total if total > 0 else 0.0

    def has_position(self, symbol: str) -> bool:
        return symbol in self.current_positions

    def in_cooldown(self, symbol: str, cooldown_bars: int) -> bool:
        bars = self.bars_since_trade.get(symbol, cooldown_bars + 1)
        return bars < cooldown_bars

    def to_dict(self) -> Dict:
        return {
            "is_active": self.is_active,
            "position_count": self.position_count,
            "current_positions": list(self.current_positions.keys()),
            "pending_signals": len(self.pending_signals),
            "current_regime": self.current_regime,
            "total_signals": self.total_signals,
            "executed_signals": self.executed_signals,
            "win_rate": round(self.win_rate * 100, 1),
            "total_pnl": round(self.total_pnl, 2)
        }


class Strategy(ABC):
    """
    Abstract base class for trading strategies.

    Lifecycle:
    1. initialize() - Called once at start
    2. on_bar() - Called for each new bar
    3. generate_signals() - Produce trading signals
    4. on_signal() - Process signals before execution
    5. on_fill() - Called when trade is executed
    6. on_exit() - Called when position is closed

    Usage:
        class MyStrategy(Strategy):
            def calculate_indicators(self, data):
                # Calculate strategy indicators
                pass

            def generate_signals(self, symbol, data):
                # Generate trading signals
                pass
    """

    def __init__(self, config: StrategyConfig, mode: StrategyMode = StrategyMode.BACKTEST):
        self.config = config
        self.mode = mode
        self.state = StrategyState()
        self._data: Dict[str, pd.DataFrame] = {}
        self._indicators: Dict[str, Dict] = {}
        self._callbacks: Dict[str, List[Callable]] = {
            "on_signal": [],
            "on_fill": [],
            "on_exit": [],
            "on_error": []
        }

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def symbols(self) -> List[str]:
        return self.config.symbols

    @property
    def is_live(self) -> bool:
        return self.mode == StrategyMode.LIVE

    # ==================== Lifecycle Methods ====================

    def initialize(self):
        """
        Called once when strategy starts.
        Override to set up indicators, state, etc.
        """
        pass

    def shutdown(self):
        """Called when strategy stops."""
        self.state.is_active = False

    # ==================== Abstract Methods ====================

    @abstractmethod
    def calculate_indicators(self, symbol: str, data: pd.DataFrame) -> Dict:
        """
        Calculate strategy indicators.

        Args:
            symbol: Trading symbol
            data: OHLCV DataFrame

        Returns:
            Dict of indicator values
        """
        pass

    @abstractmethod
    def generate_signals(self, symbol: str, data: pd.DataFrame) -> Optional[Signal]:
        """
        Generate trading signal for a symbol.

        Args:
            symbol: Trading symbol
            data: OHLCV DataFrame with indicators

        Returns:
            Signal or None
        """
        pass

    # ==================== Bar Processing ====================

    def on_bar(self, symbol: str, bar: Dict):
        """
        Process a new bar.

        Args:
            symbol: Trading symbol
            bar: Bar data dict with OHLCV
        """
        # Update data
        self._update_data(symbol, bar)

        # Increment bars since trade
        if symbol in self.state.bars_since_trade:
            self.state.bars_since_trade[symbol] += 1

        # Calculate indicators
        if symbol in self._data:
            self._indicators[symbol] = self.calculate_indicators(
                symbol, self._data[symbol]
            )

        # Generate signal
        if self._should_generate_signal(symbol):
            signal = self.generate_signals(symbol, self._data.get(symbol))
            if signal:
                self._process_signal(signal)

    def on_bars(self, bars: Dict[str, Dict]):
        """Process multiple bars at once."""
        for symbol, bar in bars.items():
            self.on_bar(symbol, bar)

    def _update_data(self, symbol: str, bar: Dict):
        """Update internal data storage."""
        if symbol not in self._data:
            self._data[symbol] = pd.DataFrame()

        new_row = pd.DataFrame([bar])
        self._data[symbol] = pd.concat(
            [self._data[symbol], new_row],
            ignore_index=True
        ).tail(500)  # Keep last 500 bars

    def _should_generate_signal(self, symbol: str) -> bool:
        """Check if signal generation should proceed."""
        if not self.state.is_active:
            return False

        # Check cooldown
        if self.state.in_cooldown(symbol, self.config.cooldown_bars):
            return False

        # Check data availability
        if symbol not in self._data or len(self._data[symbol]) < 20:
            return False

        return True

    # ==================== Signal Processing ====================

    def _process_signal(self, signal: Signal):
        """Process generated signal."""
        # Validate signal
        if not self._validate_signal(signal):
            return

        # Apply filters
        if not self._apply_filters(signal):
            return

        # Calculate position sizing
        signal = self._apply_position_sizing(signal)

        # Add to pending signals
        self.state.pending_signals.append(signal)
        self.state.total_signals += 1
        self.state.last_signal_time[signal.symbol] = signal.timestamp

        # Call on_signal hook
        self.on_signal(signal)

        # Notify callbacks
        self._notify("on_signal", signal)

    def _validate_signal(self, signal: Signal) -> bool:
        """Validate signal before processing."""
        # Check strength
        if signal.strength < self.config.min_signal_strength:
            return False

        # Check position limits for entries
        if signal.is_entry:
            if self.state.position_count >= self.config.max_positions:
                return False
            if self.state.has_position(signal.symbol):
                return False

        # Check for existing position for exits
        if signal.is_exit:
            if not self.state.has_position(signal.symbol):
                return False

        return True

    def _apply_filters(self, signal: Signal) -> bool:
        """Apply strategy filters."""
        # Regime filter
        if self.config.regime_filter:
            if self.state.current_regime not in self.config.allowed_regimes:
                return False

        return True

    def _apply_position_sizing(self, signal: Signal) -> Signal:
        """Apply position sizing if not already set."""
        if signal.quantity is None and signal.price:
            # Calculate based on config
            # This is a placeholder - real implementation would use portfolio value
            signal.quantity = 100

        # Apply stop loss/take profit if not set
        if signal.is_entry and signal.price:
            if signal.stop_loss is None:
                if signal.is_long:
                    signal.stop_loss = signal.price * (1 - self.config.stop_loss_pct)
                else:
                    signal.stop_loss = signal.price * (1 + self.config.stop_loss_pct)

            if signal.take_profit is None:
                if signal.is_long:
                    signal.take_profit = signal.price * (1 + self.config.take_profit_pct)
                else:
                    signal.take_profit = signal.price * (1 - self.config.take_profit_pct)

        return signal

    def on_signal(self, signal: Signal):
        """
        Hook called when signal is generated.
        Override to add custom logic.
        """
        pass

    # ==================== Trade Execution ====================

    def on_fill(self, symbol: str, fill_price: float, quantity: int, side: str):
        """
        Called when a trade is executed.

        Args:
            symbol: Trading symbol
            fill_price: Execution price
            quantity: Filled quantity
            side: 'buy' or 'sell'
        """
        self.state.executed_signals += 1
        self.state.bars_since_trade[symbol] = 0

        if side == "buy":
            self.state.current_positions[symbol] = {
                "entry_price": fill_price,
                "quantity": quantity,
                "side": "long",
                "entry_time": datetime.now()
            }
        elif side == "sell" and symbol not in self.state.current_positions:
            self.state.current_positions[symbol] = {
                "entry_price": fill_price,
                "quantity": quantity,
                "side": "short",
                "entry_time": datetime.now()
            }

        self._notify("on_fill", symbol, fill_price, quantity, side)

    def on_exit(self, symbol: str, exit_price: float, pnl: float):
        """
        Called when a position is closed.

        Args:
            symbol: Trading symbol
            exit_price: Exit price
            pnl: Realized P&L
        """
        if pnl > 0:
            self.state.winning_trades += 1
        else:
            self.state.losing_trades += 1

        self.state.total_pnl += pnl

        if symbol in self.state.current_positions:
            del self.state.current_positions[symbol]

        self._notify("on_exit", symbol, exit_price, pnl)

    # ==================== Regime Integration ====================

    def update_regime(self, regime: str):
        """Update current market regime."""
        self.state.current_regime = regime

    def get_regime_signals(self) -> Dict[str, SignalType]:
        """
        Get signal direction based on regime.
        Override for regime-aware strategies.
        """
        regime = self.state.current_regime

        if regime in ["strong_uptrend", "uptrend"]:
            return {"bias": SignalType.BUY}
        elif regime in ["strong_downtrend", "downtrend"]:
            return {"bias": SignalType.SELL}
        elif regime == "sideways":
            return {"bias": SignalType.HOLD}
        elif regime == "squeeze":
            return {"bias": SignalType.HOLD, "breakout_ready": True}

        return {"bias": SignalType.HOLD}

    # ==================== Callbacks ====================

    def register_callback(self, event: str, callback: Callable):
        """Register callback for event."""
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _notify(self, event: str, *args, **kwargs):
        """Notify registered callbacks."""
        for callback in self._callbacks.get(event, []):
            try:
                callback(*args, **kwargs)
            except Exception as e:
                self._notify("on_error", e)

    # ==================== Data Access ====================

    def get_data(self, symbol: str) -> Optional[pd.DataFrame]:
        """Get stored data for symbol."""
        return self._data.get(symbol)

    def get_indicators(self, symbol: str) -> Dict:
        """Get calculated indicators for symbol."""
        return self._indicators.get(symbol, {})

    def get_pending_signals(self) -> List[Signal]:
        """Get pending signals."""
        signals = self.state.pending_signals.copy()
        self.state.pending_signals.clear()
        return signals

    # ==================== Utility ====================

    def reset(self):
        """Reset strategy state."""
        self.state = StrategyState()
        self._data.clear()
        self._indicators.clear()

    def summary(self) -> Dict:
        """Get strategy summary."""
        return {
            "name": self.name,
            "mode": self.mode.value,
            "config": self.config.to_dict(),
            "state": self.state.to_dict(),
            "data_symbols": list(self._data.keys())
        }


class TrendFollowingStrategy(Strategy):
    """
    Example trend-following strategy implementation.
    Uses moving average crossover with regime filter.
    """

    def calculate_indicators(self, symbol: str, data: pd.DataFrame) -> Dict:
        if len(data) < 50:
            return {}

        close = data['close'].values

        # Simple moving averages
        sma_fast = self._sma(close, self.config.parameters.get("fast_period", 10))
        sma_slow = self._sma(close, self.config.parameters.get("slow_period", 30))

        # RSI
        rsi = self._rsi(close, 14)

        return {
            "sma_fast": sma_fast,
            "sma_slow": sma_slow,
            "rsi": rsi,
            "trend": "up" if sma_fast > sma_slow else "down"
        }

    def generate_signals(self, symbol: str, data: pd.DataFrame) -> Optional[Signal]:
        indicators = self.get_indicators(symbol)
        if not indicators:
            return None

        sma_fast = indicators.get("sma_fast", 0)
        sma_slow = indicators.get("sma_slow", 0)
        rsi = indicators.get("rsi", 50)
        current_price = data['close'].iloc[-1]

        # Crossover detection
        prev_fast = self._sma(data['close'].values[:-1], self.config.parameters.get("fast_period", 10))
        prev_slow = self._sma(data['close'].values[:-1], self.config.parameters.get("slow_period", 30))

        # Bullish crossover
        if prev_fast <= prev_slow and sma_fast > sma_slow and rsi < 70:
            return Signal(
                signal_type=SignalType.BUY,
                symbol=symbol,
                strength=min(1.0, (sma_fast - sma_slow) / sma_slow * 100),
                price=current_price,
                reason=f"Bullish MA crossover, RSI={rsi:.1f}"
            )

        # Bearish crossover
        if prev_fast >= prev_slow and sma_fast < sma_slow and rsi > 30:
            return Signal(
                signal_type=SignalType.SELL,
                symbol=symbol,
                strength=min(1.0, (sma_slow - sma_fast) / sma_fast * 100),
                price=current_price,
                reason=f"Bearish MA crossover, RSI={rsi:.1f}"
            )

        return None

    def _sma(self, data: np.ndarray, period: int) -> float:
        if len(data) < period:
            return 0.0
        return float(np.mean(data[-period:]))

    def _rsi(self, data: np.ndarray, period: int = 14) -> float:
        if len(data) < period + 1:
            return 50.0

        deltas = np.diff(data[-period-1:])
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)

        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)

        if avg_loss == 0:
            return 100.0

        rs = avg_gain / avg_loss
        return 100 - (100 / (1 + rs))


class MeanReversionStrategy(Strategy):
    """
    Example mean reversion strategy implementation.
    Uses Bollinger Bands for overbought/oversold signals.
    """

    def calculate_indicators(self, symbol: str, data: pd.DataFrame) -> Dict:
        if len(data) < 20:
            return {}

        close = data['close'].values
        period = self.config.parameters.get("bb_period", 20)
        std_dev = self.config.parameters.get("bb_std", 2.0)

        sma = np.mean(close[-period:])
        std = np.std(close[-period:])

        upper = sma + (std * std_dev)
        lower = sma - (std * std_dev)

        return {
            "sma": sma,
            "bb_upper": upper,
            "bb_lower": lower,
            "bb_width": (upper - lower) / sma,
            "position_in_band": (close[-1] - lower) / (upper - lower) if upper != lower else 0.5
        }

    def generate_signals(self, symbol: str, data: pd.DataFrame) -> Optional[Signal]:
        indicators = self.get_indicators(symbol)
        if not indicators:
            return None

        current_price = data['close'].iloc[-1]
        bb_upper = indicators.get("bb_upper", current_price)
        bb_lower = indicators.get("bb_lower", current_price)
        position = indicators.get("position_in_band", 0.5)

        # Oversold - buy signal
        if current_price < bb_lower:
            return Signal(
                signal_type=SignalType.BUY,
                symbol=symbol,
                strength=min(1.0, (bb_lower - current_price) / bb_lower * 10),
                price=current_price,
                reason=f"Price below lower BB, position={position:.2f}"
            )

        # Overbought - sell signal
        if current_price > bb_upper:
            return Signal(
                signal_type=SignalType.SELL,
                symbol=symbol,
                strength=min(1.0, (current_price - bb_upper) / bb_upper * 10),
                price=current_price,
                reason=f"Price above upper BB, position={position:.2f}"
            )

        return None
