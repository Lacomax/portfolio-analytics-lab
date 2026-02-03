"""
Risk Analytics Module
=====================
Portfolio-level risk analysis and performance metrics.

Provides:
- Value at Risk (VaR) - Parametric and Historical
- Sharpe Ratio
- Maximum Drawdown
- Win Rate and Profit Factor
- Risk-adjusted returns
- Position sizing based on Kelly Criterion
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import numpy as np

logger = logging.getLogger(__name__)


class RiskLevel(Enum):
    """Portfolio risk levels"""

    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"


@dataclass
class TradeRecord:
    """Record of a completed trade"""

    symbol: str
    entry_date: datetime
    exit_date: datetime
    entry_price: float
    exit_price: float
    quantity: int
    side: str  # LONG or SHORT
    pnl: float
    return_pct: float

    @property
    def holding_days(self) -> int:
        return (self.exit_date - self.entry_date).days

    @property
    def is_winner(self) -> bool:
        return self.pnl > 0


@dataclass
class RiskMetrics:
    """Portfolio risk metrics"""

    # Return metrics
    total_return: float
    annualized_return: float
    daily_returns_std: float
    annualized_volatility: float

    # Risk metrics
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown: float
    max_drawdown_duration_days: int
    var_95: float
    var_99: float
    cvar_95: float  # Conditional VaR (Expected Shortfall)

    # Trade metrics
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    profit_factor: float
    avg_win: float
    avg_loss: float
    largest_win: float
    largest_loss: float
    avg_holding_days: float

    # Risk-adjusted
    calmar_ratio: float  # Annual return / Max drawdown
    risk_reward_ratio: float

    def to_dict(self) -> dict:
        return {
            "returns": {
                "total_return_pct": round(self.total_return * 100, 2),
                "annualized_return_pct": round(self.annualized_return * 100, 2),
                "volatility_pct": round(self.annualized_volatility * 100, 2),
            },
            "risk": {
                "sharpe_ratio": round(self.sharpe_ratio, 2),
                "sortino_ratio": round(self.sortino_ratio, 2),
                "max_drawdown_pct": round(self.max_drawdown * 100, 2),
                "max_drawdown_days": self.max_drawdown_duration_days,
                "var_95_pct": round(self.var_95 * 100, 2),
                "var_99_pct": round(self.var_99 * 100, 2),
                "cvar_95_pct": round(self.cvar_95 * 100, 2),
                "calmar_ratio": round(self.calmar_ratio, 2),
            },
            "trades": {
                "total": self.total_trades,
                "winners": self.winning_trades,
                "losers": self.losing_trades,
                "win_rate_pct": round(self.win_rate * 100, 1),
                "profit_factor": round(self.profit_factor, 2),
                "avg_win": round(self.avg_win, 2),
                "avg_loss": round(self.avg_loss, 2),
                "largest_win": round(self.largest_win, 2),
                "largest_loss": round(self.largest_loss, 2),
                "avg_holding_days": round(self.avg_holding_days, 1),
                "risk_reward": round(self.risk_reward_ratio, 2),
            },
        }

    def summary(self) -> str:
        """Human-readable summary"""
        return f"""
Risk Analytics Summary
======================
Total Return: {self.total_return*100:.1f}%  |  Annualized: {self.annualized_return*100:.1f}%
Volatility:   {self.annualized_volatility*100:.1f}%  |  Sharpe: {self.sharpe_ratio:.2f}

Max Drawdown: {self.max_drawdown*100:.1f}% ({self.max_drawdown_duration_days} days)
VaR (95%):    {self.var_95*100:.2f}%  |  CVaR: {self.cvar_95*100:.2f}%

Trades: {self.total_trades} ({self.winning_trades}W / {self.losing_trades}L)
Win Rate: {self.win_rate*100:.1f}%  |  Profit Factor: {self.profit_factor:.2f}
Avg Win: ${self.avg_win:.0f}  |  Avg Loss: ${self.avg_loss:.0f}
"""


class RiskAnalyzer:
    """
    Portfolio risk analyzer.

    Calculates comprehensive risk metrics from trade history
    and portfolio returns.
    """

    def __init__(self, risk_free_rate: float = 0.05):
        """
        Initialize risk analyzer.

        Args:
            risk_free_rate: Annual risk-free rate (default 5%)
        """
        self.risk_free_rate = risk_free_rate
        self.daily_rf = (1 + risk_free_rate) ** (1 / 252) - 1

    def analyze_trades(self, trades: list[TradeRecord]) -> RiskMetrics:
        """
        Analyze a list of completed trades.

        Args:
            trades: List of TradeRecord objects

        Returns:
            RiskMetrics with comprehensive analysis
        """
        if not trades:
            return self._empty_metrics()

        # Extract returns
        returns = np.array([t.return_pct / 100 for t in trades])
        # NOTE: pnls array removed (was unused dead code)

        # Basic stats
        total_trades = len(trades)
        winners = [t for t in trades if t.is_winner]
        losers = [t for t in trades if not t.is_winner]

        winning_trades = len(winners)
        losing_trades = len(losers)
        win_rate = winning_trades / total_trades if total_trades > 0 else 0

        # P&L stats
        gross_profit = sum(t.pnl for t in winners) if winners else 0
        gross_loss = abs(sum(t.pnl for t in losers)) if losers else 0
        # EC4 FIX (2026-01-20): Cap profit factor immediately to avoid infinity propagation
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 999.99

        avg_win = gross_profit / winning_trades if winning_trades > 0 else 0
        avg_loss = gross_loss / losing_trades if losing_trades > 0 else 0

        largest_win = max((t.pnl for t in winners), default=0)
        largest_loss = abs(min((t.pnl for t in losers), default=0))

        avg_holding = np.mean([t.holding_days for t in trades])

        # Return calculations
        total_return = np.prod(1 + returns) - 1

        # Calculate trading days
        if len(trades) >= 2:
            first_date = min(t.entry_date for t in trades)
            last_date = max(t.exit_date for t in trades)
            trading_days = max((last_date - first_date).days, 1)
            years = trading_days / 365
            # LOW FIX (EC8): Minimum years to avoid extreme annualized returns (1-2 day periods)
            years = max(years, 0.05)  # At least ~18 days for meaningful annualization
        else:
            years = 1

        annualized_return = (1 + total_return) ** (1 / years) - 1 if years > 0 else 0

        # Volatility (annualized)
        daily_std = np.std(returns) if len(returns) > 1 else 0
        annualized_vol = daily_std * np.sqrt(252)

        # Sharpe Ratio
        excess_return = annualized_return - self.risk_free_rate
        sharpe = excess_return / annualized_vol if annualized_vol > 0 else 0

        # Sortino Ratio (proper downside semi-deviation)
        # Downside deviation = sqrt(mean of squared negative deviations from target)
        target = self.daily_rf  # Target return is daily risk-free rate
        downside_deviations = np.array([(min(r - target, 0)) ** 2 for r in returns])
        sum_downside = np.sum(downside_deviations)
        if sum_downside > 0:
            downside_std = np.sqrt(sum_downside / len(downside_deviations))
            annualized_downside = downside_std * np.sqrt(252)
            sortino = (
                excess_return / annualized_downside if annualized_downside > 0 else 0
            )
        else:
            sortino = 10.0  # No downside = excellent Sortino, cap at high value

        # Maximum Drawdown
        max_dd, dd_duration = self._calculate_max_drawdown(returns)

        # Value at Risk
        var_95 = self._calculate_var(returns, 0.95)
        var_99 = self._calculate_var(returns, 0.99)
        cvar_95 = self._calculate_cvar(returns, 0.95)

        # Calmar Ratio
        calmar = annualized_return / abs(max_dd) if max_dd != 0 else 0

        # Risk/Reward
        risk_reward = avg_win / avg_loss if avg_loss > 0 else float("inf")

        return RiskMetrics(
            total_return=total_return,
            annualized_return=annualized_return,
            daily_returns_std=daily_std,
            annualized_volatility=annualized_vol,
            sharpe_ratio=sharpe,
            sortino_ratio=sortino,
            max_drawdown=max_dd,
            max_drawdown_duration_days=dd_duration,
            var_95=var_95,
            var_99=var_99,
            cvar_95=cvar_95,
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            win_rate=win_rate,
            profit_factor=profit_factor if profit_factor != float("inf") else 999.99,
            avg_win=avg_win,
            avg_loss=avg_loss,
            largest_win=largest_win,
            largest_loss=largest_loss,
            avg_holding_days=avg_holding,
            calmar_ratio=calmar,
            risk_reward_ratio=risk_reward if risk_reward != float("inf") else 999.99,
        )

    def analyze_returns(self, daily_returns: np.ndarray) -> RiskMetrics:
        """
        Analyze portfolio from daily returns array.

        Args:
            daily_returns: Array of daily return percentages

        Returns:
            RiskMetrics object
        """
        if len(daily_returns) == 0:
            return self._empty_metrics()

        returns = (
            daily_returns / 100 if np.max(np.abs(daily_returns)) > 1 else daily_returns
        )

        # Cumulative return
        total_return = np.prod(1 + returns) - 1
        years = len(returns) / 252
        # LOW FIX (EC8): Minimum years to avoid extreme annualized returns
        years = max(years, 0.05)  # At least ~13 trading days
        annualized_return = (1 + total_return) ** (1 / years) - 1 if years > 0 else 0

        # Volatility
        daily_std = np.std(returns)
        annualized_vol = daily_std * np.sqrt(252)

        # Sharpe
        excess = annualized_return - self.risk_free_rate
        sharpe = excess / annualized_vol if annualized_vol > 0 else 0

        # Sortino (proper downside semi-deviation)
        # Downside deviation = sqrt(mean of squared negative deviations from target)
        target = self.daily_rf  # Target return is daily risk-free rate
        downside_deviations = np.array([(min(r - target, 0)) ** 2 for r in returns])
        sum_downside = np.sum(downside_deviations)
        if sum_downside > 0:
            downside_std = np.sqrt(sum_downside / len(downside_deviations))
            sortino = excess / (downside_std * np.sqrt(252)) if downside_std > 0 else 0
        else:
            sortino = 10.0  # No downside = excellent Sortino, cap at high value

        # Drawdown
        max_dd, dd_duration = self._calculate_max_drawdown(returns)

        # VaR
        var_95 = self._calculate_var(returns, 0.95)
        var_99 = self._calculate_var(returns, 0.99)
        cvar_95 = self._calculate_cvar(returns, 0.95)

        # Calmar
        calmar = annualized_return / abs(max_dd) if max_dd != 0 else 0

        return RiskMetrics(
            total_return=total_return,
            annualized_return=annualized_return,
            daily_returns_std=daily_std,
            annualized_volatility=annualized_vol,
            sharpe_ratio=sharpe,
            sortino_ratio=sortino,
            max_drawdown=max_dd,
            max_drawdown_duration_days=dd_duration,
            var_95=var_95,
            var_99=var_99,
            cvar_95=cvar_95,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate=0,
            profit_factor=0,
            avg_win=0,
            avg_loss=0,
            largest_win=0,
            largest_loss=0,
            avg_holding_days=0,
            calmar_ratio=calmar,
            risk_reward_ratio=0,
        )

    def _calculate_max_drawdown(self, returns: np.ndarray) -> tuple[float, int]:
        """Calculate maximum drawdown and its duration"""
        if len(returns) == 0:
            return 0, 0

        # Calculate cumulative returns
        cumulative = np.cumprod(1 + returns)
        running_max = np.maximum.accumulate(cumulative)

        # FIX (2026-02-03): Guard against zero values in running_max before division
        if np.any(running_max == 0):
            return 0, 0

        # Drawdown series
        drawdowns = (cumulative - running_max) / running_max

        # LOW FIX (EC3): Check for NaN in drawdowns before min
        if np.any(np.isnan(drawdowns)):
            return 0, 0

        # Max drawdown
        max_dd = np.min(drawdowns)

        # Duration (approximate)
        if max_dd < 0:
            dd_end_idx = np.argmin(drawdowns)
            # Find start of this drawdown
            dd_start_idx = dd_end_idx
            while dd_start_idx > 0 and drawdowns[dd_start_idx - 1] < 0:
                dd_start_idx -= 1
            duration = dd_end_idx - dd_start_idx
        else:
            duration = 0

        return max_dd, duration

    def _calculate_var(self, returns: np.ndarray, confidence: float) -> float:
        """Calculate Value at Risk (Historical)"""
        if len(returns) == 0:
            return 0
        percentile = (1 - confidence) * 100
        return np.percentile(returns, percentile)

    def _calculate_cvar(self, returns: np.ndarray, confidence: float) -> float:
        """Calculate Conditional VaR (Expected Shortfall)"""
        if len(returns) == 0:
            return 0
        var = self._calculate_var(returns, confidence)
        tail_losses = returns[returns <= var]
        return np.mean(tail_losses) if len(tail_losses) > 0 else var

    def _empty_metrics(self) -> RiskMetrics:
        """Return empty metrics"""
        return RiskMetrics(
            total_return=0,
            annualized_return=0,
            daily_returns_std=0,
            annualized_volatility=0,
            sharpe_ratio=0,
            sortino_ratio=0,
            max_drawdown=0,
            max_drawdown_duration_days=0,
            var_95=0,
            var_99=0,
            cvar_95=0,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate=0,
            profit_factor=0,
            avg_win=0,
            avg_loss=0,
            largest_win=0,
            largest_loss=0,
            avg_holding_days=0,
            calmar_ratio=0,
            risk_reward_ratio=0,
        )


class PositionSizer:
    """
    Position sizing calculator.

    Implements:
    - Fixed fractional
    - Kelly Criterion
    - Volatility-based sizing
    """

    def __init__(
        self,
        portfolio_value: float,
        risk_per_trade: float = 0.02,
        max_position_pct: float = 0.20,
    ):
        """
        Initialize position sizer.

        Args:
            portfolio_value: Total portfolio value
            risk_per_trade: Max risk per trade as decimal (default 2%)
            max_position_pct: Max position size as decimal (default 20%)
        """
        self.portfolio_value = portfolio_value
        self.risk_per_trade = risk_per_trade
        self.max_position_pct = max_position_pct

    def fixed_fractional(
        self, entry_price: float, stop_loss_price: float
    ) -> tuple[int, float]:
        """
        Calculate position size using fixed fractional method.

        Risk a fixed percentage of portfolio per trade.

        Args:
            entry_price: Entry price
            stop_loss_price: Stop loss price

        Returns:
            (shares, position_value)
        """
        risk_amount = self.portfolio_value * self.risk_per_trade
        risk_per_share = abs(entry_price - stop_loss_price)

        if risk_per_share <= 0:
            return 0, 0

        shares = int(risk_amount / risk_per_share)

        # Apply max position limit
        max_shares = int((self.portfolio_value * self.max_position_pct) / entry_price)
        shares = min(shares, max_shares)

        position_value = shares * entry_price

        return shares, position_value

    def kelly_criterion(
        self,
        win_rate: float,
        avg_win: float,
        avg_loss: float,
        kelly_fraction: float = 0.25,
    ) -> float:
        """
        Calculate Kelly Criterion position size.

        Uses fractional Kelly (default 25%) for safety.

        Args:
            win_rate: Historical win rate (0-1)
            avg_win: Average winning trade
            avg_loss: Average losing trade
            kelly_fraction: Fraction of Kelly to use (default 0.25)

        Returns:
            Optimal position size as fraction of portfolio
        """
        if avg_loss <= 0 or win_rate <= 0:
            return 0

        # Kelly formula: f = (bp - q) / b
        # where b = avg_win/avg_loss, p = win_rate, q = 1-p
        b = avg_win / avg_loss
        p = win_rate
        q = 1 - p

        kelly = (b * p - q) / b

        # Apply Kelly fraction
        adjusted_kelly = max(0, kelly * kelly_fraction)

        # Cap at max position
        return min(adjusted_kelly, self.max_position_pct)

    def volatility_based(
        self, entry_price: float, atr: float, atr_multiplier: float = 2.0
    ) -> tuple[int, float]:
        """
        Calculate position size based on volatility (ATR).

        Args:
            entry_price: Entry price
            atr: Average True Range
            atr_multiplier: ATR multiplier for stop distance

        Returns:
            (shares, position_value)
        """
        risk_amount = self.portfolio_value * self.risk_per_trade
        risk_per_share = atr * atr_multiplier

        if risk_per_share <= 0:
            return 0, 0

        shares = int(risk_amount / risk_per_share)

        # Apply max position limit
        max_shares = int((self.portfolio_value * self.max_position_pct) / entry_price)
        shares = min(shares, max_shares)

        position_value = shares * entry_price

        return shares, position_value

    def update_portfolio_value(self, new_value: float):
        """Update portfolio value"""
        self.portfolio_value = new_value


class RiskMonitor:
    """
    Real-time risk monitoring.

    Tracks:
    - Daily P&L limits
    - Drawdown alerts
    - Position concentration
    - Correlation risk
    """

    def __init__(
        self,
        portfolio_value: float,
        daily_loss_limit: float = 0.05,
        max_drawdown_alert: float = 0.10,
        concentration_limit: float = 0.25,
    ):
        """
        Initialize risk monitor.

        Args:
            portfolio_value: Starting portfolio value
            daily_loss_limit: Daily loss limit (default 5%)
            max_drawdown_alert: Drawdown alert threshold (default 10%)
            concentration_limit: Max concentration per position (default 25%)
        """
        self.initial_value = portfolio_value
        self.current_value = portfolio_value
        self.high_water_mark = portfolio_value
        self.daily_start_value = portfolio_value

        self.daily_loss_limit = daily_loss_limit
        self.max_drawdown_alert = max_drawdown_alert
        self.concentration_limit = concentration_limit

        self.alerts: list[dict] = []
        self.is_halted = False

    def update(self, current_value: float, positions: dict[str, float] = None):
        """
        Update monitor with current portfolio state.

        Args:
            current_value: Current portfolio value
            positions: Dict of {symbol: position_value}
        """
        self.current_value = current_value

        # Update high water mark
        if current_value > self.high_water_mark:
            self.high_water_mark = current_value

        # Check limits
        self._check_daily_loss()
        self._check_drawdown()

        if positions:
            self._check_concentration(positions)

    def _check_daily_loss(self):
        """Check daily loss limit"""
        if self.daily_start_value <= 0:
            return
        daily_pnl = (
            self.current_value - self.daily_start_value
        ) / self.daily_start_value

        if daily_pnl <= -self.daily_loss_limit:
            self.is_halted = True
            self.alerts.append(
                {
                    "type": "DAILY_LOSS_LIMIT",
                    "timestamp": datetime.now().isoformat(),
                    "message": f"Daily loss limit hit: {daily_pnl*100:.2f}%",
                    "severity": "CRITICAL",
                }
            )

    def _check_drawdown(self):
        """Check drawdown alert"""
        if self.high_water_mark <= 0:
            return
        drawdown = (self.high_water_mark - self.current_value) / self.high_water_mark

        if drawdown >= self.max_drawdown_alert:
            self.alerts.append(
                {
                    "type": "DRAWDOWN_ALERT",
                    "timestamp": datetime.now().isoformat(),
                    "message": f"Drawdown alert: {drawdown*100:.2f}% from high",
                    "severity": "WARNING",
                }
            )

    def _check_concentration(self, positions: dict[str, float]):
        """Check position concentration"""
        if self.current_value <= 0:
            return
        for symbol, value in positions.items():
            concentration = value / self.current_value
            if concentration > self.concentration_limit:
                self.alerts.append(
                    {
                        "type": "CONCENTRATION_ALERT",
                        "timestamp": datetime.now().isoformat(),
                        "message": f"{symbol} concentration: {concentration*100:.1f}%",
                        "severity": "WARNING",
                    }
                )

    def reset_daily(self):
        """Reset for new trading day"""
        self.daily_start_value = self.current_value
        self.is_halted = False
        self.alerts = []

    def get_status(self) -> dict:
        """Get current risk status"""
        daily_pnl = (
            (self.current_value - self.daily_start_value) / self.daily_start_value
            if self.daily_start_value > 0
            else 0.0
        )
        drawdown = (
            (self.high_water_mark - self.current_value) / self.high_water_mark
            if self.high_water_mark > 0
            else 0.0
        )

        return {
            "current_value": round(self.current_value, 2),
            "daily_pnl_pct": round(daily_pnl * 100, 2),
            "drawdown_pct": round(drawdown * 100, 2),
            "high_water_mark": round(self.high_water_mark, 2),
            "is_halted": self.is_halted,
            "alerts_count": len(self.alerts),
            "recent_alerts": self.alerts[-5:] if self.alerts else [],
        }
