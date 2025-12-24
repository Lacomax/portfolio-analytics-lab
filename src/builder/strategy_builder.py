"""
Strategy Builder - Fluent API for Trading Strategies

Enables declarative composition of trading strategies:
- Entry/exit conditions with multiple indicators
- Filters (time, volatility, trend)
- Position sizing rules
- Risk management
- Backtesting integration

Example:
    strategy = (
        StrategyBuilder("Momentum Breakout")
        .entry_long()
            .when(Indicator.RSI(14) > 50)
            .and_(Indicator.PRICE() > Indicator.SMA(20))
            .and_(Indicator.VOLUME() > Indicator.VOLUME_MA(20))
        .exit_long()
            .when(Indicator.RSI(14) < 30)
            .or_(Indicator.PRICE() < Indicator.SMA(20))
        .filter_time(start_hour=9, end_hour=16)
        .filter_volatility(min_atr=0.5, max_atr=3.0)
        .position_size(SizingMethod.RISK_PERCENT, risk_percent=0.02)
        .risk_manager(stop_loss=0.02, take_profit=0.04)
        .build()
    )
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union, Callable, Any, Tuple
from datetime import datetime, time
from enum import Enum
from abc import ABC, abstractmethod
import copy


class SignalType(Enum):
    """Signal types."""
    LONG = "long"
    SHORT = "short"
    EXIT_LONG = "exit_long"
    EXIT_SHORT = "exit_short"
    NEUTRAL = "neutral"


class IndicatorType(Enum):
    """Built-in indicator types."""
    PRICE = "price"
    OPEN = "open"
    HIGH = "high"
    LOW = "low"
    CLOSE = "close"
    VOLUME = "volume"
    SMA = "sma"
    EMA = "ema"
    RSI = "rsi"
    MACD = "macd"
    MACD_SIGNAL = "macd_signal"
    MACD_HISTOGRAM = "macd_histogram"
    BOLLINGER_UPPER = "bollinger_upper"
    BOLLINGER_MIDDLE = "bollinger_middle"
    BOLLINGER_LOWER = "bollinger_lower"
    ATR = "atr"
    VOLUME_MA = "volume_ma"
    STOCHASTIC_K = "stochastic_k"
    STOCHASTIC_D = "stochastic_d"
    ADX = "adx"
    CCI = "cci"
    WILLIAMS_R = "williams_r"
    ROC = "roc"
    MOMENTUM = "momentum"
    VWAP = "vwap"
    CUSTOM = "custom"


class ComparisonOp(Enum):
    """Comparison operators."""
    GT = ">"
    GTE = ">="
    LT = "<"
    LTE = "<="
    EQ = "=="
    NE = "!="
    CROSSES_ABOVE = "crosses_above"
    CROSSES_BELOW = "crosses_below"


class SizingMethod(Enum):
    """Position sizing methods."""
    FIXED_AMOUNT = "fixed_amount"
    FIXED_SHARES = "fixed_shares"
    RISK_PERCENT = "risk_percent"
    KELLY = "kelly"
    VOLATILITY_ADJUSTED = "volatility_adjusted"
    EQUAL_WEIGHT = "equal_weight"


@dataclass
class Indicator:
    """
    Indicator specification for conditions.

    Factory methods create indicator specs that can be compared.
    """
    indicator_type: IndicatorType
    period: Optional[int] = None
    params: Dict[str, Any] = field(default_factory=dict)
    custom_func: Optional[Callable] = None

    @classmethod
    def PRICE(cls) -> "Indicator":
        """Close price."""
        return cls(IndicatorType.CLOSE)

    @classmethod
    def OPEN(cls) -> "Indicator":
        """Open price."""
        return cls(IndicatorType.OPEN)

    @classmethod
    def HIGH(cls) -> "Indicator":
        """High price."""
        return cls(IndicatorType.HIGH)

    @classmethod
    def LOW(cls) -> "Indicator":
        """Low price."""
        return cls(IndicatorType.LOW)

    @classmethod
    def CLOSE(cls) -> "Indicator":
        """Close price."""
        return cls(IndicatorType.CLOSE)

    @classmethod
    def VOLUME(cls) -> "Indicator":
        """Volume."""
        return cls(IndicatorType.VOLUME)

    @classmethod
    def SMA(cls, period: int) -> "Indicator":
        """Simple Moving Average."""
        return cls(IndicatorType.SMA, period=period)

    @classmethod
    def EMA(cls, period: int) -> "Indicator":
        """Exponential Moving Average."""
        return cls(IndicatorType.EMA, period=period)

    @classmethod
    def RSI(cls, period: int = 14) -> "Indicator":
        """Relative Strength Index."""
        return cls(IndicatorType.RSI, period=period)

    @classmethod
    def MACD(cls, fast: int = 12, slow: int = 26, signal: int = 9) -> "Indicator":
        """MACD line."""
        return cls(IndicatorType.MACD, params={"fast": fast, "slow": slow, "signal": signal})

    @classmethod
    def MACD_SIGNAL(cls, fast: int = 12, slow: int = 26, signal: int = 9) -> "Indicator":
        """MACD signal line."""
        return cls(IndicatorType.MACD_SIGNAL, params={"fast": fast, "slow": slow, "signal": signal})

    @classmethod
    def MACD_HISTOGRAM(cls, fast: int = 12, slow: int = 26, signal: int = 9) -> "Indicator":
        """MACD histogram."""
        return cls(IndicatorType.MACD_HISTOGRAM, params={"fast": fast, "slow": slow, "signal": signal})

    @classmethod
    def BOLLINGER_UPPER(cls, period: int = 20, std: float = 2.0) -> "Indicator":
        """Bollinger upper band."""
        return cls(IndicatorType.BOLLINGER_UPPER, period=period, params={"std": std})

    @classmethod
    def BOLLINGER_MIDDLE(cls, period: int = 20) -> "Indicator":
        """Bollinger middle band (SMA)."""
        return cls(IndicatorType.BOLLINGER_MIDDLE, period=period)

    @classmethod
    def BOLLINGER_LOWER(cls, period: int = 20, std: float = 2.0) -> "Indicator":
        """Bollinger lower band."""
        return cls(IndicatorType.BOLLINGER_LOWER, period=period, params={"std": std})

    @classmethod
    def ATR(cls, period: int = 14) -> "Indicator":
        """Average True Range."""
        return cls(IndicatorType.ATR, period=period)

    @classmethod
    def VOLUME_MA(cls, period: int = 20) -> "Indicator":
        """Volume Moving Average."""
        return cls(IndicatorType.VOLUME_MA, period=period)

    @classmethod
    def STOCHASTIC_K(cls, period: int = 14, smooth: int = 3) -> "Indicator":
        """Stochastic %K."""
        return cls(IndicatorType.STOCHASTIC_K, period=period, params={"smooth": smooth})

    @classmethod
    def STOCHASTIC_D(cls, period: int = 14, smooth: int = 3) -> "Indicator":
        """Stochastic %D."""
        return cls(IndicatorType.STOCHASTIC_D, period=period, params={"smooth": smooth})

    @classmethod
    def ADX(cls, period: int = 14) -> "Indicator":
        """Average Directional Index."""
        return cls(IndicatorType.ADX, period=period)

    @classmethod
    def CCI(cls, period: int = 20) -> "Indicator":
        """Commodity Channel Index."""
        return cls(IndicatorType.CCI, period=period)

    @classmethod
    def WILLIAMS_R(cls, period: int = 14) -> "Indicator":
        """Williams %R."""
        return cls(IndicatorType.WILLIAMS_R, period=period)

    @classmethod
    def ROC(cls, period: int = 12) -> "Indicator":
        """Rate of Change."""
        return cls(IndicatorType.ROC, period=period)

    @classmethod
    def MOMENTUM(cls, period: int = 10) -> "Indicator":
        """Momentum."""
        return cls(IndicatorType.MOMENTUM, period=period)

    @classmethod
    def VWAP(cls) -> "Indicator":
        """Volume Weighted Average Price."""
        return cls(IndicatorType.VWAP)

    @classmethod
    def CUSTOM(cls, func: Callable[[pd.DataFrame], pd.Series], name: str = "custom") -> "Indicator":
        """Custom indicator from function."""
        return cls(IndicatorType.CUSTOM, params={"name": name}, custom_func=func)

    def __gt__(self, other: Union["Indicator", float, int]) -> "Condition":
        return Condition(self, ComparisonOp.GT, other)

    def __ge__(self, other: Union["Indicator", float, int]) -> "Condition":
        return Condition(self, ComparisonOp.GTE, other)

    def __lt__(self, other: Union["Indicator", float, int]) -> "Condition":
        return Condition(self, ComparisonOp.LT, other)

    def __le__(self, other: Union["Indicator", float, int]) -> "Condition":
        return Condition(self, ComparisonOp.LTE, other)

    def __eq__(self, other: Union["Indicator", float, int]) -> "Condition":
        return Condition(self, ComparisonOp.EQ, other)

    def __ne__(self, other: Union["Indicator", float, int]) -> "Condition":
        return Condition(self, ComparisonOp.NE, other)

    def crosses_above(self, other: Union["Indicator", float, int]) -> "Condition":
        """Create crosses above condition."""
        return Condition(self, ComparisonOp.CROSSES_ABOVE, other)

    def crosses_below(self, other: Union["Indicator", float, int]) -> "Condition":
        """Create crosses below condition."""
        return Condition(self, ComparisonOp.CROSSES_BELOW, other)


@dataclass
class Condition:
    """A single condition comparing indicators or values."""
    left: Indicator
    operator: ComparisonOp
    right: Union[Indicator, float, int]

    def to_dict(self) -> Dict:
        """Convert to dictionary representation."""
        right_val = self.right
        if isinstance(right_val, Indicator):
            right_val = {
                "type": right_val.indicator_type.value,
                "period": right_val.period,
                "params": right_val.params,
            }
        return {
            "left": {
                "type": self.left.indicator_type.value,
                "period": self.left.period,
                "params": self.left.params,
            },
            "operator": self.operator.value,
            "right": right_val,
        }


@dataclass
class ConditionGroup:
    """Group of conditions combined with AND/OR logic."""
    conditions: List[Union[Condition, "ConditionGroup"]] = field(default_factory=list)
    logic: str = "AND"  # AND or OR

    def and_(self, condition: Union[Condition, "ConditionGroup"]) -> "ConditionGroup":
        """Add condition with AND logic."""
        new_group = copy.deepcopy(self)
        if new_group.logic == "AND":
            new_group.conditions.append(condition)
        else:
            # Wrap in new AND group
            new_group = ConditionGroup(
                conditions=[new_group, condition],
                logic="AND"
            )
        return new_group

    def or_(self, condition: Union[Condition, "ConditionGroup"]) -> "ConditionGroup":
        """Add condition with OR logic."""
        new_group = copy.deepcopy(self)
        if new_group.logic == "OR":
            new_group.conditions.append(condition)
        else:
            # Wrap in new OR group
            new_group = ConditionGroup(
                conditions=[new_group, condition],
                logic="OR"
            )
        return new_group


@dataclass
class Signal:
    """Trading signal with direction and strength."""
    signal_type: SignalType
    strength: float = 1.0
    timestamp: Optional[datetime] = None
    price: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "type": self.signal_type.value,
            "strength": self.strength,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "price": self.price,
            "metadata": self.metadata,
        }


@dataclass
class TimeFilter:
    """Time-based trading filter."""
    start_hour: int = 9
    start_minute: int = 30
    end_hour: int = 16
    end_minute: int = 0
    trading_days: List[int] = field(default_factory=lambda: [0, 1, 2, 3, 4])  # Mon-Fri
    exclude_dates: List[str] = field(default_factory=list)

    def is_allowed(self, dt: datetime) -> bool:
        """Check if trading is allowed at this time."""
        # Check day of week
        if dt.weekday() not in self.trading_days:
            return False

        # Check excluded dates
        date_str = dt.strftime("%Y-%m-%d")
        if date_str in self.exclude_dates:
            return False

        # Check time range
        current_time = dt.time()
        start_time = time(self.start_hour, self.start_minute)
        end_time = time(self.end_hour, self.end_minute)

        return start_time <= current_time <= end_time


@dataclass
class VolatilityFilter:
    """Volatility-based trading filter."""
    min_atr_percent: Optional[float] = None
    max_atr_percent: Optional[float] = None
    min_volatility: Optional[float] = None
    max_volatility: Optional[float] = None
    lookback_period: int = 20

    def is_allowed(self, atr: float, price: float, volatility: Optional[float] = None) -> bool:
        """Check if volatility conditions are met."""
        if price <= 0:
            return False

        atr_percent = (atr / price) * 100

        if self.min_atr_percent is not None and atr_percent < self.min_atr_percent:
            return False
        if self.max_atr_percent is not None and atr_percent > self.max_atr_percent:
            return False
        if volatility is not None:
            if self.min_volatility is not None and volatility < self.min_volatility:
                return False
            if self.max_volatility is not None and volatility > self.max_volatility:
                return False

        return True


@dataclass
class TrendFilter:
    """Trend-based trading filter."""
    require_uptrend_for_long: bool = True
    require_downtrend_for_short: bool = True
    trend_ma_period: int = 50
    min_trend_strength: float = 0.0

    def is_allowed(self, signal_type: SignalType, price: float, trend_ma: float) -> bool:
        """Check if trend conditions are met."""
        if signal_type == SignalType.LONG and self.require_uptrend_for_long:
            return price > trend_ma
        if signal_type == SignalType.SHORT and self.require_downtrend_for_short:
            return price < trend_ma
        return True


@dataclass
class PositionSizer:
    """Position sizing configuration."""
    method: SizingMethod = SizingMethod.RISK_PERCENT
    fixed_amount: float = 10000.0
    fixed_shares: int = 100
    risk_percent: float = 0.02
    max_position_percent: float = 0.20
    min_position_size: float = 100.0

    def calculate_size(
        self,
        capital: float,
        price: float,
        stop_loss_pct: Optional[float] = None,
        volatility: Optional[float] = None,
    ) -> float:
        """Calculate position size in dollars."""
        if self.method == SizingMethod.FIXED_AMOUNT:
            size = self.fixed_amount
        elif self.method == SizingMethod.FIXED_SHARES:
            size = self.fixed_shares * price
        elif self.method == SizingMethod.RISK_PERCENT:
            if stop_loss_pct and stop_loss_pct > 0:
                risk_amount = capital * self.risk_percent
                size = risk_amount / stop_loss_pct
            else:
                size = capital * self.risk_percent * 10  # Default 10x risk
        elif self.method == SizingMethod.VOLATILITY_ADJUSTED:
            if volatility and volatility > 0:
                target_vol = 0.02  # 2% target volatility
                size = (capital * target_vol) / volatility
            else:
                size = capital * 0.1
        elif self.method == SizingMethod.EQUAL_WEIGHT:
            size = capital * 0.1  # 10% per position
        else:
            size = capital * 0.1

        # Apply constraints
        max_size = capital * self.max_position_percent
        size = min(size, max_size)
        size = max(size, self.min_position_size)

        return size


@dataclass
class RiskManager:
    """Risk management configuration."""
    stop_loss_percent: Optional[float] = 0.02
    take_profit_percent: Optional[float] = 0.04
    trailing_stop_percent: Optional[float] = None
    max_holding_periods: Optional[int] = None
    max_daily_loss_percent: float = 0.05
    max_drawdown_percent: float = 0.10
    max_consecutive_losses: int = 3

    def calculate_stop_price(self, entry_price: float, is_long: bool) -> Optional[float]:
        """Calculate stop loss price."""
        if self.stop_loss_percent is None:
            return None
        if is_long:
            return entry_price * (1 - self.stop_loss_percent)
        else:
            return entry_price * (1 + self.stop_loss_percent)

    def calculate_target_price(self, entry_price: float, is_long: bool) -> Optional[float]:
        """Calculate take profit price."""
        if self.take_profit_percent is None:
            return None
        if is_long:
            return entry_price * (1 + self.take_profit_percent)
        else:
            return entry_price * (1 - self.take_profit_percent)

    def should_stop_trading(
        self,
        daily_pnl_percent: float,
        drawdown_percent: float,
        consecutive_losses: int
    ) -> Tuple[bool, str]:
        """Check if trading should stop."""
        if daily_pnl_percent < -self.max_daily_loss_percent:
            return True, "Max daily loss exceeded"
        if drawdown_percent > self.max_drawdown_percent:
            return True, "Max drawdown exceeded"
        if consecutive_losses >= self.max_consecutive_losses:
            return True, "Max consecutive losses reached"
        return False, ""


@dataclass
class Trade:
    """Represents a completed trade."""
    symbol: str
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    quantity: float
    side: str  # "long" or "short"
    pnl: float
    pnl_percent: float
    exit_reason: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat(),
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "quantity": self.quantity,
            "side": self.side,
            "pnl": self.pnl,
            "pnl_percent": self.pnl_percent,
            "exit_reason": self.exit_reason,
            "metadata": self.metadata,
        }


@dataclass
class StrategyResult:
    """Results from running a strategy."""
    strategy_name: str
    trades: List[Trade]
    signals: List[Signal]
    equity_curve: pd.Series
    total_return: float
    annual_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    profit_factor: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    avg_win: float
    avg_loss: float
    best_trade: float
    worst_trade: float
    avg_holding_period: float

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "strategy_name": self.strategy_name,
            "total_return": self.total_return,
            "annual_return": self.annual_return,
            "sharpe_ratio": self.sharpe_ratio,
            "max_drawdown": self.max_drawdown,
            "win_rate": self.win_rate,
            "profit_factor": self.profit_factor,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "avg_win": self.avg_win,
            "avg_loss": self.avg_loss,
            "best_trade": self.best_trade,
            "worst_trade": self.worst_trade,
            "avg_holding_period": self.avg_holding_period,
        }

    def summary(self) -> str:
        """Generate summary string."""
        return (
            f"Strategy: {self.strategy_name}\n"
            f"Total Return: {self.total_return:.2%}\n"
            f"Annual Return: {self.annual_return:.2%}\n"
            f"Sharpe Ratio: {self.sharpe_ratio:.2f}\n"
            f"Max Drawdown: {self.max_drawdown:.2%}\n"
            f"Win Rate: {self.win_rate:.2%}\n"
            f"Profit Factor: {self.profit_factor:.2f}\n"
            f"Total Trades: {self.total_trades}\n"
        )


class Strategy:
    """
    Complete trading strategy definition.

    Built using StrategyBuilder, contains all rules and can be executed.
    """

    def __init__(
        self,
        name: str,
        entry_long_conditions: Optional[ConditionGroup] = None,
        exit_long_conditions: Optional[ConditionGroup] = None,
        entry_short_conditions: Optional[ConditionGroup] = None,
        exit_short_conditions: Optional[ConditionGroup] = None,
        time_filter: Optional[TimeFilter] = None,
        volatility_filter: Optional[VolatilityFilter] = None,
        trend_filter: Optional[TrendFilter] = None,
        position_sizer: Optional[PositionSizer] = None,
        risk_manager: Optional[RiskManager] = None,
    ):
        self.name = name
        self.entry_long_conditions = entry_long_conditions
        self.exit_long_conditions = exit_long_conditions
        self.entry_short_conditions = entry_short_conditions
        self.exit_short_conditions = exit_short_conditions
        self.time_filter = time_filter
        self.volatility_filter = volatility_filter
        self.trend_filter = trend_filter
        self.position_sizer = position_sizer or PositionSizer()
        self.risk_manager = risk_manager or RiskManager()

        # Indicator cache
        self._indicator_cache: Dict[str, pd.Series] = {}

    def _calculate_indicator(self, indicator: Indicator, df: pd.DataFrame) -> pd.Series:
        """Calculate indicator values."""
        cache_key = f"{indicator.indicator_type.value}_{indicator.period}_{hash(str(indicator.params))}"

        if cache_key in self._indicator_cache:
            return self._indicator_cache[cache_key]

        result = self._compute_indicator(indicator, df)
        self._indicator_cache[cache_key] = result
        return result

    def _compute_indicator(self, indicator: Indicator, df: pd.DataFrame) -> pd.Series:
        """Compute indicator from dataframe."""
        df_lower = df.copy()
        df_lower.columns = df_lower.columns.str.lower()

        if indicator.indicator_type == IndicatorType.CLOSE:
            return df_lower["close"]
        elif indicator.indicator_type == IndicatorType.OPEN:
            return df_lower["open"]
        elif indicator.indicator_type == IndicatorType.HIGH:
            return df_lower["high"]
        elif indicator.indicator_type == IndicatorType.LOW:
            return df_lower["low"]
        elif indicator.indicator_type == IndicatorType.VOLUME:
            return df_lower["volume"]
        elif indicator.indicator_type == IndicatorType.SMA:
            return df_lower["close"].rolling(window=indicator.period).mean()
        elif indicator.indicator_type == IndicatorType.EMA:
            return df_lower["close"].ewm(span=indicator.period, adjust=False).mean()
        elif indicator.indicator_type == IndicatorType.RSI:
            return self._calculate_rsi(df_lower["close"], indicator.period)
        elif indicator.indicator_type == IndicatorType.MACD:
            macd, _, _ = self._calculate_macd(df_lower["close"], indicator.params)
            return macd
        elif indicator.indicator_type == IndicatorType.MACD_SIGNAL:
            _, signal, _ = self._calculate_macd(df_lower["close"], indicator.params)
            return signal
        elif indicator.indicator_type == IndicatorType.MACD_HISTOGRAM:
            _, _, hist = self._calculate_macd(df_lower["close"], indicator.params)
            return hist
        elif indicator.indicator_type == IndicatorType.BOLLINGER_UPPER:
            upper, _, _ = self._calculate_bollinger(
                df_lower["close"], indicator.period, indicator.params.get("std", 2.0)
            )
            return upper
        elif indicator.indicator_type == IndicatorType.BOLLINGER_MIDDLE:
            _, middle, _ = self._calculate_bollinger(df_lower["close"], indicator.period, 2.0)
            return middle
        elif indicator.indicator_type == IndicatorType.BOLLINGER_LOWER:
            _, _, lower = self._calculate_bollinger(
                df_lower["close"], indicator.period, indicator.params.get("std", 2.0)
            )
            return lower
        elif indicator.indicator_type == IndicatorType.ATR:
            return self._calculate_atr(
                df_lower["high"], df_lower["low"], df_lower["close"], indicator.period
            )
        elif indicator.indicator_type == IndicatorType.VOLUME_MA:
            return df_lower["volume"].rolling(window=indicator.period).mean()
        elif indicator.indicator_type == IndicatorType.ROC:
            return df_lower["close"].pct_change(indicator.period) * 100
        elif indicator.indicator_type == IndicatorType.MOMENTUM:
            return df_lower["close"] - df_lower["close"].shift(indicator.period)
        elif indicator.indicator_type == IndicatorType.CUSTOM:
            if indicator.custom_func:
                return indicator.custom_func(df)
            return pd.Series(0, index=df.index)
        else:
            return pd.Series(0, index=df.index)

    def _calculate_rsi(self, prices: pd.Series, period: int) -> pd.Series:
        """Calculate RSI."""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def _calculate_macd(
        self, prices: pd.Series, params: Dict
    ) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate MACD."""
        fast = params.get("fast", 12)
        slow = params.get("slow", 26)
        signal = params.get("signal", 9)

        ema_fast = prices.ewm(span=fast, adjust=False).mean()
        ema_slow = prices.ewm(span=slow, adjust=False).mean()
        macd = ema_fast - ema_slow
        signal_line = macd.ewm(span=signal, adjust=False).mean()
        histogram = macd - signal_line
        return macd, signal_line, histogram

    def _calculate_bollinger(
        self, prices: pd.Series, period: int, std: float
    ) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate Bollinger Bands."""
        middle = prices.rolling(window=period).mean()
        std_dev = prices.rolling(window=period).std()
        upper = middle + (std_dev * std)
        lower = middle - (std_dev * std)
        return upper, middle, lower

    def _calculate_atr(
        self, high: pd.Series, low: pd.Series, close: pd.Series, period: int
    ) -> pd.Series:
        """Calculate ATR."""
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(window=period).mean()

    def _evaluate_condition(self, condition: Condition, df: pd.DataFrame, idx: int) -> bool:
        """Evaluate a single condition at index."""
        left_values = self._calculate_indicator(condition.left, df)
        left_val = left_values.iloc[idx] if idx < len(left_values) else np.nan

        if isinstance(condition.right, Indicator):
            right_values = self._calculate_indicator(condition.right, df)
            right_val = right_values.iloc[idx] if idx < len(right_values) else np.nan
        else:
            right_val = condition.right

        if pd.isna(left_val) or pd.isna(right_val):
            return False

        if condition.operator == ComparisonOp.GT:
            return left_val > right_val
        elif condition.operator == ComparisonOp.GTE:
            return left_val >= right_val
        elif condition.operator == ComparisonOp.LT:
            return left_val < right_val
        elif condition.operator == ComparisonOp.LTE:
            return left_val <= right_val
        elif condition.operator == ComparisonOp.EQ:
            return left_val == right_val
        elif condition.operator == ComparisonOp.NE:
            return left_val != right_val
        elif condition.operator == ComparisonOp.CROSSES_ABOVE:
            if idx == 0:
                return False
            left_prev = left_values.iloc[idx - 1]
            if isinstance(condition.right, Indicator):
                right_prev = right_values.iloc[idx - 1]
            else:
                right_prev = right_val
            return left_prev <= right_prev and left_val > right_val
        elif condition.operator == ComparisonOp.CROSSES_BELOW:
            if idx == 0:
                return False
            left_prev = left_values.iloc[idx - 1]
            if isinstance(condition.right, Indicator):
                right_prev = right_values.iloc[idx - 1]
            else:
                right_prev = right_val
            return left_prev >= right_prev and left_val < right_val

        return False

    def _evaluate_condition_group(
        self, group: ConditionGroup, df: pd.DataFrame, idx: int
    ) -> bool:
        """Evaluate a condition group at index."""
        if not group.conditions:
            return True

        results = []
        for cond in group.conditions:
            if isinstance(cond, Condition):
                results.append(self._evaluate_condition(cond, df, idx))
            elif isinstance(cond, ConditionGroup):
                results.append(self._evaluate_condition_group(cond, df, idx))

        if group.logic == "AND":
            return all(results)
        else:  # OR
            return any(results)

    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate trading signals from data.

        Args:
            df: OHLCV DataFrame

        Returns:
            DataFrame with signal column
        """
        self._indicator_cache.clear()

        signals = pd.Series(0, index=df.index)

        for i in range(len(df)):
            # Check time filter
            if self.time_filter and isinstance(df.index[i], datetime):
                if not self.time_filter.is_allowed(df.index[i]):
                    continue

            # Check entry long
            if self.entry_long_conditions:
                if self._evaluate_condition_group(self.entry_long_conditions, df, i):
                    signals.iloc[i] = 1

            # Check entry short
            if self.entry_short_conditions:
                if self._evaluate_condition_group(self.entry_short_conditions, df, i):
                    signals.iloc[i] = -1

        result = df.copy()
        result["signal"] = signals
        return result

    def run(
        self,
        df: pd.DataFrame,
        initial_capital: float = 100000.0,
        commission: float = 0.001,
    ) -> StrategyResult:
        """
        Run strategy on historical data.

        Args:
            df: OHLCV DataFrame
            initial_capital: Starting capital
            commission: Commission per trade

        Returns:
            StrategyResult with performance metrics
        """
        signals_df = self.generate_signals(df)
        trades = []
        signals_list = []

        capital = initial_capital
        position = 0
        entry_price = 0
        entry_time = None
        equity = [initial_capital]

        # Handle empty dataframe
        if len(df) == 0:
            return StrategyResult(
                strategy_name=self.name,
                trades=[],
                signals=[],
                equity_curve=pd.Series([initial_capital]),
                total_return=0.0,
                annual_return=0.0,
                sharpe_ratio=0.0,
                max_drawdown=0.0,
                win_rate=0.0,
                profit_factor=0.0,
                total_trades=0,
                winning_trades=0,
                losing_trades=0,
                avg_win=0.0,
                avg_loss=0.0,
                best_trade=0.0,
                worst_trade=0.0,
                avg_holding_period=0.0,
            )

        df_lower = df.copy()
        df_lower.columns = df_lower.columns.str.lower()

        for i in range(1, len(signals_df)):
            current_signal = signals_df["signal"].iloc[i]
            current_price = df_lower["close"].iloc[i]
            current_time = df.index[i]

            # Exit logic
            if position != 0:
                should_exit = False
                exit_reason = ""

                # Check exit conditions
                if position > 0 and self.exit_long_conditions:
                    if self._evaluate_condition_group(self.exit_long_conditions, df, i):
                        should_exit = True
                        exit_reason = "Exit signal"
                elif position < 0 and self.exit_short_conditions:
                    if self._evaluate_condition_group(self.exit_short_conditions, df, i):
                        should_exit = True
                        exit_reason = "Exit signal"

                # Check stop loss / take profit
                if not should_exit and position > 0:
                    stop_price = self.risk_manager.calculate_stop_price(entry_price, True)
                    target_price = self.risk_manager.calculate_target_price(entry_price, True)
                    if stop_price and current_price <= stop_price:
                        should_exit = True
                        exit_reason = "Stop loss"
                    elif target_price and current_price >= target_price:
                        should_exit = True
                        exit_reason = "Take profit"

                if not should_exit and position < 0:
                    stop_price = self.risk_manager.calculate_stop_price(entry_price, False)
                    target_price = self.risk_manager.calculate_target_price(entry_price, False)
                    if stop_price and current_price >= stop_price:
                        should_exit = True
                        exit_reason = "Stop loss"
                    elif target_price and current_price <= target_price:
                        should_exit = True
                        exit_reason = "Take profit"

                if should_exit:
                    # Close position
                    if position > 0:
                        pnl = (current_price - entry_price) * abs(position)
                        pnl_pct = (current_price / entry_price) - 1
                    else:
                        pnl = (entry_price - current_price) * abs(position)
                        pnl_pct = (entry_price / current_price) - 1

                    pnl -= abs(position) * current_price * commission

                    trades.append(Trade(
                        symbol="",
                        entry_time=entry_time,
                        exit_time=current_time,
                        entry_price=entry_price,
                        exit_price=current_price,
                        quantity=abs(position),
                        side="long" if position > 0 else "short",
                        pnl=pnl,
                        pnl_percent=pnl_pct,
                        exit_reason=exit_reason,
                    ))

                    capital += pnl
                    position = 0

            # Entry logic
            if position == 0 and current_signal != 0:
                size = self.position_sizer.calculate_size(
                    capital, current_price, self.risk_manager.stop_loss_percent
                )
                shares = size / current_price

                if current_signal > 0:
                    position = shares
                    entry_price = current_price
                    entry_time = current_time
                    capital -= shares * current_price * commission

                    signals_list.append(Signal(
                        signal_type=SignalType.LONG,
                        timestamp=current_time,
                        price=current_price,
                    ))
                elif current_signal < 0:
                    position = -shares
                    entry_price = current_price
                    entry_time = current_time
                    capital -= shares * current_price * commission

                    signals_list.append(Signal(
                        signal_type=SignalType.SHORT,
                        timestamp=current_time,
                        price=current_price,
                    ))

            # Update equity
            if position != 0:
                unrealized = position * (current_price - entry_price)
                equity.append(capital + unrealized + abs(position) * current_price)
            else:
                equity.append(capital)

        # Close any remaining position
        if position != 0:
            current_price = df_lower["close"].iloc[-1]
            if position > 0:
                pnl = (current_price - entry_price) * position
            else:
                pnl = (entry_price - current_price) * abs(position)
            capital += pnl

        # Calculate metrics
        equity_series = pd.Series(equity, index=df.index[:len(equity)])
        returns = equity_series.pct_change().dropna()

        total_return = (equity[-1] / initial_capital) - 1
        n_days = len(df)
        annual_return = (1 + total_return) ** (252 / n_days) - 1 if n_days > 0 else 0

        volatility = returns.std() * np.sqrt(252) if len(returns) > 0 else 0
        sharpe_ratio = annual_return / volatility if volatility > 0 else 0

        running_max = equity_series.cummax()
        drawdown = (equity_series - running_max) / running_max
        max_drawdown = abs(drawdown.min()) if len(drawdown) > 0 else 0

        winning_trades = [t for t in trades if t.pnl > 0]
        losing_trades = [t for t in trades if t.pnl <= 0]
        win_rate = len(winning_trades) / len(trades) if trades else 0

        gross_profits = sum(t.pnl for t in winning_trades)
        gross_losses = abs(sum(t.pnl for t in losing_trades))
        profit_factor = gross_profits / gross_losses if gross_losses > 0 else 0

        avg_win = np.mean([t.pnl for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([t.pnl for t in losing_trades]) if losing_trades else 0

        trade_pnls = [t.pnl for t in trades]
        best_trade = max(trade_pnls) if trade_pnls else 0
        worst_trade = min(trade_pnls) if trade_pnls else 0

        avg_holding = 0
        if trades:
            holding_periods = [(t.exit_time - t.entry_time).total_seconds() / 3600
                              for t in trades if t.exit_time and t.entry_time]
            avg_holding = np.mean(holding_periods) if holding_periods else 0

        return StrategyResult(
            strategy_name=self.name,
            trades=trades,
            signals=signals_list,
            equity_curve=equity_series,
            total_return=total_return,
            annual_return=annual_return,
            sharpe_ratio=sharpe_ratio,
            max_drawdown=max_drawdown,
            win_rate=win_rate,
            profit_factor=profit_factor,
            total_trades=len(trades),
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            avg_win=avg_win,
            avg_loss=avg_loss,
            best_trade=best_trade,
            worst_trade=worst_trade,
            avg_holding_period=avg_holding,
        )


class ConditionBuilder:
    """Helper class for building conditions fluently."""

    def __init__(self, builder: "StrategyBuilder", signal_type: SignalType):
        self.builder = builder
        self.signal_type = signal_type
        self.conditions: Optional[ConditionGroup] = None

    def when(self, condition: Condition) -> "ConditionBuilder":
        """Set initial condition."""
        self.conditions = ConditionGroup(conditions=[condition], logic="AND")
        return self

    def and_(self, condition: Condition) -> "ConditionBuilder":
        """Add AND condition."""
        if self.conditions:
            self.conditions = self.conditions.and_(condition)
        else:
            self.conditions = ConditionGroup(conditions=[condition], logic="AND")
        return self

    def or_(self, condition: Condition) -> "ConditionBuilder":
        """Add OR condition."""
        if self.conditions:
            self.conditions = self.conditions.or_(condition)
        else:
            self.conditions = ConditionGroup(conditions=[condition], logic="OR")
        return self

    def _finish(self) -> "StrategyBuilder":
        """Finish building conditions and return to main builder."""
        if self.signal_type == SignalType.LONG:
            self.builder._entry_long_conditions = self.conditions
        elif self.signal_type == SignalType.SHORT:
            self.builder._entry_short_conditions = self.conditions
        elif self.signal_type == SignalType.EXIT_LONG:
            self.builder._exit_long_conditions = self.conditions
        elif self.signal_type == SignalType.EXIT_SHORT:
            self.builder._exit_short_conditions = self.conditions
        return self.builder

    # Delegate methods back to builder
    def entry_long(self) -> "ConditionBuilder":
        self._finish()
        return self.builder.entry_long()

    def entry_short(self) -> "ConditionBuilder":
        self._finish()
        return self.builder.entry_short()

    def exit_long(self) -> "ConditionBuilder":
        self._finish()
        return self.builder.exit_long()

    def exit_short(self) -> "ConditionBuilder":
        self._finish()
        return self.builder.exit_short()

    def filter_time(self, **kwargs) -> "StrategyBuilder":
        self._finish()
        return self.builder.filter_time(**kwargs)

    def filter_volatility(self, **kwargs) -> "StrategyBuilder":
        self._finish()
        return self.builder.filter_volatility(**kwargs)

    def filter_trend(self, **kwargs) -> "StrategyBuilder":
        self._finish()
        return self.builder.filter_trend(**kwargs)

    def position_size(self, method: SizingMethod, **kwargs) -> "StrategyBuilder":
        self._finish()
        return self.builder.position_size(method, **kwargs)

    def risk_manager(self, **kwargs) -> "StrategyBuilder":
        self._finish()
        return self.builder.risk_manager(**kwargs)

    def build(self) -> Strategy:
        self._finish()
        return self.builder.build()


class StrategyBuilder:
    """
    Fluent builder for trading strategies.

    Example:
        strategy = (
            StrategyBuilder("RSI Mean Reversion")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
                .and_(Indicator.PRICE() > Indicator.SMA(200))
            .exit_long()
                .when(Indicator.RSI(14) > 70)
            .position_size(SizingMethod.RISK_PERCENT, risk_percent=0.01)
            .risk_manager(stop_loss=0.02, take_profit=0.04)
            .build()
        )
    """

    def __init__(self, name: str):
        """
        Initialize strategy builder.

        Args:
            name: Strategy name
        """
        self.name = name
        self._entry_long_conditions: Optional[ConditionGroup] = None
        self._exit_long_conditions: Optional[ConditionGroup] = None
        self._entry_short_conditions: Optional[ConditionGroup] = None
        self._exit_short_conditions: Optional[ConditionGroup] = None
        self._time_filter: Optional[TimeFilter] = None
        self._volatility_filter: Optional[VolatilityFilter] = None
        self._trend_filter: Optional[TrendFilter] = None
        self._position_sizer: Optional[PositionSizer] = None
        self._risk_manager: Optional[RiskManager] = None

    def entry_long(self) -> ConditionBuilder:
        """Start building long entry conditions."""
        return ConditionBuilder(self, SignalType.LONG)

    def exit_long(self) -> ConditionBuilder:
        """Start building long exit conditions."""
        return ConditionBuilder(self, SignalType.EXIT_LONG)

    def entry_short(self) -> ConditionBuilder:
        """Start building short entry conditions."""
        return ConditionBuilder(self, SignalType.SHORT)

    def exit_short(self) -> ConditionBuilder:
        """Start building short exit conditions."""
        return ConditionBuilder(self, SignalType.EXIT_SHORT)

    def filter_time(
        self,
        start_hour: int = 9,
        start_minute: int = 30,
        end_hour: int = 16,
        end_minute: int = 0,
        trading_days: Optional[List[int]] = None,
        exclude_dates: Optional[List[str]] = None,
    ) -> "StrategyBuilder":
        """Add time filter."""
        self._time_filter = TimeFilter(
            start_hour=start_hour,
            start_minute=start_minute,
            end_hour=end_hour,
            end_minute=end_minute,
            trading_days=trading_days or [0, 1, 2, 3, 4],
            exclude_dates=exclude_dates or [],
        )
        return self

    def filter_volatility(
        self,
        min_atr_percent: Optional[float] = None,
        max_atr_percent: Optional[float] = None,
        min_volatility: Optional[float] = None,
        max_volatility: Optional[float] = None,
    ) -> "StrategyBuilder":
        """Add volatility filter."""
        self._volatility_filter = VolatilityFilter(
            min_atr_percent=min_atr_percent,
            max_atr_percent=max_atr_percent,
            min_volatility=min_volatility,
            max_volatility=max_volatility,
        )
        return self

    def filter_trend(
        self,
        require_uptrend_for_long: bool = True,
        require_downtrend_for_short: bool = True,
        trend_ma_period: int = 50,
    ) -> "StrategyBuilder":
        """Add trend filter."""
        self._trend_filter = TrendFilter(
            require_uptrend_for_long=require_uptrend_for_long,
            require_downtrend_for_short=require_downtrend_for_short,
            trend_ma_period=trend_ma_period,
        )
        return self

    def position_size(
        self,
        method: SizingMethod,
        fixed_amount: float = 10000.0,
        fixed_shares: int = 100,
        risk_percent: float = 0.02,
        max_position_percent: float = 0.20,
    ) -> "StrategyBuilder":
        """Configure position sizing."""
        self._position_sizer = PositionSizer(
            method=method,
            fixed_amount=fixed_amount,
            fixed_shares=fixed_shares,
            risk_percent=risk_percent,
            max_position_percent=max_position_percent,
        )
        return self

    def risk_manager(
        self,
        stop_loss: Optional[float] = 0.02,
        take_profit: Optional[float] = 0.04,
        trailing_stop: Optional[float] = None,
        max_holding_periods: Optional[int] = None,
        max_daily_loss: float = 0.05,
        max_drawdown: float = 0.10,
    ) -> "StrategyBuilder":
        """Configure risk management."""
        self._risk_manager = RiskManager(
            stop_loss_percent=stop_loss,
            take_profit_percent=take_profit,
            trailing_stop_percent=trailing_stop,
            max_holding_periods=max_holding_periods,
            max_daily_loss_percent=max_daily_loss,
            max_drawdown_percent=max_drawdown,
        )
        return self

    def build(self) -> Strategy:
        """Build the strategy."""
        return Strategy(
            name=self.name,
            entry_long_conditions=self._entry_long_conditions,
            exit_long_conditions=self._exit_long_conditions,
            entry_short_conditions=self._entry_short_conditions,
            exit_short_conditions=self._exit_short_conditions,
            time_filter=self._time_filter,
            volatility_filter=self._volatility_filter,
            trend_filter=self._trend_filter,
            position_sizer=self._position_sizer,
            risk_manager=self._risk_manager,
        )
