"""
Risk Dashboard Module for Aggregating Portfolio Risk Metrics.

Features:
- Comprehensive risk metrics aggregation
- Real-time risk level assessment
- Alert generation for risk thresholds
- Performance summary
- Position-level risk breakdown
- Historical risk tracking
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple, Callable
import numpy as np
from threading import Lock


class RiskLevel(Enum):
    """Risk level classification."""
    LOW = "low"
    MODERATE = "moderate"
    ELEVATED = "elevated"
    HIGH = "high"
    CRITICAL = "critical"


class AlertType(Enum):
    """Types of risk alerts."""
    DRAWDOWN = "drawdown"
    VOLATILITY = "volatility"
    CONCENTRATION = "concentration"
    CORRELATION = "correlation"
    LOSS_LIMIT = "loss_limit"
    EXPOSURE = "exposure"
    LIQUIDITY = "liquidity"
    VAR_BREACH = "var_breach"


@dataclass
class RiskAlert:
    """Risk alert notification."""
    alert_type: AlertType
    level: RiskLevel
    message: str
    value: float
    threshold: float
    symbol: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "alert_type": self.alert_type.value,
            "level": self.level.value,
            "message": self.message,
            "value": round(self.value, 4),
            "threshold": round(self.threshold, 4),
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class RiskMetrics:
    """Aggregated risk metrics."""
    # Portfolio-level
    portfolio_value: float
    total_exposure: float
    net_exposure: float  # Long - Short
    cash_ratio: float

    # Volatility
    portfolio_volatility: float
    beta: float
    tracking_error: float

    # Drawdown
    current_drawdown: float
    max_drawdown: float
    drawdown_duration_days: int

    # Value at Risk
    var_95: float
    var_99: float
    expected_shortfall: float

    # Concentration
    largest_position_weight: float
    top5_concentration: float
    herfindahl_index: float

    # Correlation
    avg_correlation: float
    max_correlation: float

    # Performance
    total_return: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float

    # Risk Level
    overall_risk_level: RiskLevel
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "portfolio_value": round(self.portfolio_value, 2),
            "total_exposure": round(self.total_exposure, 2),
            "net_exposure": round(self.net_exposure, 2),
            "cash_ratio": round(self.cash_ratio, 4),
            "portfolio_volatility": round(self.portfolio_volatility, 4),
            "beta": round(self.beta, 4),
            "tracking_error": round(self.tracking_error, 4),
            "current_drawdown": round(self.current_drawdown, 4),
            "max_drawdown": round(self.max_drawdown, 4),
            "drawdown_duration_days": self.drawdown_duration_days,
            "var_95": round(self.var_95, 2),
            "var_99": round(self.var_99, 2),
            "expected_shortfall": round(self.expected_shortfall, 2),
            "largest_position_weight": round(self.largest_position_weight, 4),
            "top5_concentration": round(self.top5_concentration, 4),
            "herfindahl_index": round(self.herfindahl_index, 4),
            "avg_correlation": round(self.avg_correlation, 4),
            "max_correlation": round(self.max_correlation, 4),
            "total_return": round(self.total_return, 4),
            "sharpe_ratio": round(self.sharpe_ratio, 4),
            "sortino_ratio": round(self.sortino_ratio, 4),
            "calmar_ratio": round(self.calmar_ratio, 4),
            "overall_risk_level": self.overall_risk_level.value,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class DashboardConfig:
    """Dashboard configuration."""
    # Thresholds
    drawdown_warning: float = 0.05
    drawdown_critical: float = 0.10
    volatility_warning: float = 0.25
    volatility_critical: float = 0.40
    concentration_warning: float = 0.25
    concentration_critical: float = 0.40
    correlation_warning: float = 0.70
    var_warning_pct: float = 0.02  # 2% of portfolio
    var_critical_pct: float = 0.05  # 5% of portfolio

    # Calculation parameters
    var_confidence: float = 0.95
    lookback_days: int = 252
    risk_free_rate: float = 0.05

    # Update settings
    update_interval_seconds: int = 60


class RiskDashboard:
    """
    Risk Dashboard for aggregating and monitoring portfolio risk.

    Provides comprehensive risk assessment including volatility,
    drawdown, VaR, concentration, and correlation metrics.
    """

    def __init__(
        self,
        config: Optional[DashboardConfig] = None,
    ):
        """
        Initialize the dashboard.

        Args:
            config: Dashboard configuration
        """
        self._config = config or DashboardConfig()

        # Position data
        self._positions: Dict[str, float] = {}  # symbol -> shares
        self._prices: Dict[str, float] = {}
        self._returns: Dict[str, List[float]] = {}

        # Portfolio data
        self._cash: float = 0.0
        self._portfolio_values: List[float] = []
        self._portfolio_returns: List[float] = []
        self._peak_value: float = 0.0

        # Benchmark
        self._benchmark_returns: List[float] = []

        # Alerts
        self._alerts: List[RiskAlert] = []
        self._callbacks: List[Callable] = []

        # History
        self._metrics_history: List[RiskMetrics] = []
        self._last_update: Optional[datetime] = None

        self._lock = Lock()

    def add_callback(self, callback: Callable):
        """Add callback for alerts."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, alert: RiskAlert):
        """Notify callbacks of alert."""
        for callback in self._callbacks:
            try:
                callback(alert)
            except Exception:
                pass

    def update_position(
        self,
        symbol: str,
        shares: float,
        price: Optional[float] = None,
    ):
        """
        Update position data.

        Args:
            symbol: Trading symbol
            shares: Number of shares
            price: Current price
        """
        with self._lock:
            if shares > 0:
                self._positions[symbol] = shares
            else:
                self._positions.pop(symbol, None)

            if price is not None:
                self._prices[symbol] = price

    def update_price(
        self,
        symbol: str,
        price: float,
    ):
        """
        Update price and calculate return.

        Args:
            symbol: Trading symbol
            price: Current price
        """
        with self._lock:
            if symbol not in self._returns:
                self._returns[symbol] = []

            if symbol in self._prices and self._prices[symbol] > 0:
                ret = (price - self._prices[symbol]) / self._prices[symbol]
                self._returns[symbol].append(ret)

                # Trim history
                if len(self._returns[symbol]) > self._config.lookback_days:
                    self._returns[symbol] = self._returns[symbol][-self._config.lookback_days:]

            self._prices[symbol] = price

    def update_prices(self, prices: Dict[str, float]):
        """Update multiple prices."""
        for symbol, price in prices.items():
            self.update_price(symbol, price)

    def set_cash(self, cash: float):
        """Set available cash."""
        self._cash = cash

    def update_benchmark_return(self, ret: float):
        """Add benchmark return."""
        self._benchmark_returns.append(ret)
        if len(self._benchmark_returns) > self._config.lookback_days:
            self._benchmark_returns = self._benchmark_returns[-self._config.lookback_days:]

    def _get_portfolio_value(self) -> float:
        """Calculate total portfolio value."""
        value = self._cash
        for symbol, shares in self._positions.items():
            price = self._prices.get(symbol, 0)
            value += shares * price
        return value

    def _get_position_weights(self) -> Dict[str, float]:
        """Get current position weights."""
        total = self._get_portfolio_value()
        if total == 0:
            return {}

        weights = {}
        for symbol, shares in self._positions.items():
            price = self._prices.get(symbol, 0)
            value = shares * price
            weights[symbol] = value / total

        return weights

    def _calculate_portfolio_return(self) -> float:
        """Calculate latest portfolio return."""
        if not self._portfolio_values or len(self._portfolio_values) < 2:
            return 0.0

        prev = self._portfolio_values[-2]
        curr = self._portfolio_values[-1]

        if prev == 0:
            return 0.0

        return (curr - prev) / prev

    def update_portfolio_value(self):
        """Update portfolio value history."""
        with self._lock:
            value = self._get_portfolio_value()
            self._portfolio_values.append(value)

            # Update peak
            if value > self._peak_value:
                self._peak_value = value

            # Calculate return
            if len(self._portfolio_values) >= 2:
                ret = self._calculate_portfolio_return()
                self._portfolio_returns.append(ret)

            # Trim history
            if len(self._portfolio_values) > self._config.lookback_days:
                self._portfolio_values = self._portfolio_values[-self._config.lookback_days:]
                self._portfolio_returns = self._portfolio_returns[-self._config.lookback_days:]

    def calculate_metrics(self) -> RiskMetrics:
        """
        Calculate comprehensive risk metrics.

        Returns:
            RiskMetrics with all calculated values
        """
        portfolio_value = self._get_portfolio_value()
        weights = self._get_position_weights()

        # Exposure
        total_exposure = sum(abs(w) for w in weights.values()) * portfolio_value
        net_exposure = sum(w for w in weights.values()) * portfolio_value
        cash_ratio = self._cash / portfolio_value if portfolio_value > 0 else 1.0

        # Volatility
        portfolio_volatility = self._calculate_volatility()
        beta = self._calculate_beta()
        tracking_error = self._calculate_tracking_error()

        # Drawdown
        current_dd, max_dd, dd_duration = self._calculate_drawdown()

        # VaR
        var_95, var_99, es = self._calculate_var()

        # Concentration
        largest_weight, top5_conc, hhi = self._calculate_concentration(weights)

        # Correlation
        avg_corr, max_corr = self._calculate_correlation()

        # Performance
        total_return = self._calculate_total_return()
        sharpe = self._calculate_sharpe()
        sortino = self._calculate_sortino()
        calmar = self._calculate_calmar()

        # Overall risk level
        risk_level = self._assess_risk_level(
            current_dd, portfolio_volatility, largest_weight, var_95 / portfolio_value if portfolio_value > 0 else 0
        )

        metrics = RiskMetrics(
            portfolio_value=portfolio_value,
            total_exposure=total_exposure,
            net_exposure=net_exposure,
            cash_ratio=cash_ratio,
            portfolio_volatility=portfolio_volatility,
            beta=beta,
            tracking_error=tracking_error,
            current_drawdown=current_dd,
            max_drawdown=max_dd,
            drawdown_duration_days=dd_duration,
            var_95=var_95,
            var_99=var_99,
            expected_shortfall=es,
            largest_position_weight=largest_weight,
            top5_concentration=top5_conc,
            herfindahl_index=hhi,
            avg_correlation=avg_corr,
            max_correlation=max_corr,
            total_return=total_return,
            sharpe_ratio=sharpe,
            sortino_ratio=sortino,
            calmar_ratio=calmar,
            overall_risk_level=risk_level,
        )

        # Store in history
        self._metrics_history.append(metrics)
        if len(self._metrics_history) > 100:
            self._metrics_history = self._metrics_history[-100:]

        # Check for alerts
        self._check_alerts(metrics)

        self._last_update = datetime.now()

        return metrics

    def _calculate_volatility(self) -> float:
        """Calculate annualized portfolio volatility."""
        if len(self._portfolio_returns) < 5:
            return 0.0

        std = np.std(self._portfolio_returns)
        return float(std * np.sqrt(252))

    def _calculate_beta(self) -> float:
        """Calculate portfolio beta vs benchmark."""
        if len(self._portfolio_returns) < 20 or len(self._benchmark_returns) < 20:
            return 1.0

        min_len = min(len(self._portfolio_returns), len(self._benchmark_returns))
        port_ret = np.array(self._portfolio_returns[-min_len:])
        bench_ret = np.array(self._benchmark_returns[-min_len:])

        cov = np.cov(port_ret, bench_ret)[0, 1]
        var = np.var(bench_ret)

        if var == 0:
            return 1.0

        return float(cov / var)

    def _calculate_tracking_error(self) -> float:
        """Calculate tracking error vs benchmark."""
        if len(self._portfolio_returns) < 20 or len(self._benchmark_returns) < 20:
            return 0.0

        min_len = min(len(self._portfolio_returns), len(self._benchmark_returns))
        port_ret = np.array(self._portfolio_returns[-min_len:])
        bench_ret = np.array(self._benchmark_returns[-min_len:])

        tracking_diff = port_ret - bench_ret
        return float(np.std(tracking_diff) * np.sqrt(252))

    def _calculate_drawdown(self) -> Tuple[float, float, int]:
        """Calculate current and max drawdown."""
        if not self._portfolio_values:
            return 0.0, 0.0, 0

        values = np.array(self._portfolio_values)
        peak = np.maximum.accumulate(values)

        drawdowns = (values - peak) / peak
        drawdowns = np.where(np.isnan(drawdowns), 0, drawdowns)

        current_dd = float(drawdowns[-1]) if len(drawdowns) > 0 else 0.0
        max_dd = float(np.min(drawdowns))

        # Duration
        duration = 0
        for i in range(len(drawdowns) - 1, -1, -1):
            if drawdowns[i] < 0:
                duration += 1
            else:
                break

        return abs(current_dd), abs(max_dd), duration

    def _calculate_var(self) -> Tuple[float, float, float]:
        """Calculate VaR and Expected Shortfall."""
        portfolio_value = self._get_portfolio_value()

        if len(self._portfolio_returns) < 20:
            return 0.0, 0.0, 0.0

        returns = np.array(self._portfolio_returns)

        # Parametric VaR
        mu = np.mean(returns)
        sigma = np.std(returns)

        var_95 = abs(portfolio_value * (mu - 1.645 * sigma))
        var_99 = abs(portfolio_value * (mu - 2.326 * sigma))

        # Expected Shortfall (average of tail losses)
        sorted_returns = np.sort(returns)
        tail_size = int(len(returns) * 0.05)
        if tail_size > 0:
            tail_returns = sorted_returns[:tail_size]
            es = abs(portfolio_value * np.mean(tail_returns))
        else:
            es = var_95

        return float(var_95), float(var_99), float(es)

    def _calculate_concentration(self, weights: Dict[str, float]) -> Tuple[float, float, float]:
        """Calculate concentration metrics."""
        if not weights:
            return 0.0, 0.0, 0.0

        sorted_weights = sorted(weights.values(), reverse=True)

        largest = sorted_weights[0] if sorted_weights else 0.0
        top5 = sum(sorted_weights[:5]) if len(sorted_weights) >= 5 else sum(sorted_weights)

        # Herfindahl-Hirschman Index
        hhi = sum(w ** 2 for w in weights.values())

        return float(largest), float(top5), float(hhi)

    def _calculate_correlation(self) -> Tuple[float, float]:
        """Calculate average and max correlation between positions."""
        symbols = list(self._returns.keys())
        if len(symbols) < 2:
            return 0.0, 0.0

        correlations = []

        for i, s1 in enumerate(symbols):
            for s2 in symbols[i + 1:]:
                r1 = self._returns.get(s1, [])
                r2 = self._returns.get(s2, [])

                if len(r1) < 20 or len(r2) < 20:
                    continue

                min_len = min(len(r1), len(r2))
                arr1 = np.array(r1[-min_len:])
                arr2 = np.array(r2[-min_len:])

                corr = np.corrcoef(arr1, arr2)[0, 1]
                if not np.isnan(corr):
                    correlations.append(corr)

        if not correlations:
            return 0.0, 0.0

        return float(np.mean(correlations)), float(np.max(correlations))

    def _calculate_total_return(self) -> float:
        """Calculate total return."""
        if len(self._portfolio_values) < 2:
            return 0.0

        first = self._portfolio_values[0]
        last = self._portfolio_values[-1]

        if first == 0:
            return 0.0

        return float((last - first) / first)

    def _calculate_sharpe(self) -> float:
        """Calculate Sharpe ratio."""
        if len(self._portfolio_returns) < 20:
            return 0.0

        returns = np.array(self._portfolio_returns)
        excess = returns - self._config.risk_free_rate / 252

        if np.std(excess) == 0:
            return 0.0

        return float(np.mean(excess) / np.std(excess) * np.sqrt(252))

    def _calculate_sortino(self) -> float:
        """Calculate Sortino ratio."""
        if len(self._portfolio_returns) < 20:
            return 0.0

        returns = np.array(self._portfolio_returns)
        excess = returns - self._config.risk_free_rate / 252

        negative_returns = returns[returns < 0]
        if len(negative_returns) == 0 or np.std(negative_returns) == 0:
            return 0.0

        downside_std = np.std(negative_returns)
        return float(np.mean(excess) / downside_std * np.sqrt(252))

    def _calculate_calmar(self) -> float:
        """Calculate Calmar ratio."""
        total_return = self._calculate_total_return()
        _, max_dd, _ = self._calculate_drawdown()

        if max_dd == 0:
            return 0.0

        return float(total_return / max_dd)

    def _assess_risk_level(
        self,
        drawdown: float,
        volatility: float,
        concentration: float,
        var_pct: float,
    ) -> RiskLevel:
        """Assess overall risk level."""
        score = 0

        # Drawdown contribution
        if drawdown >= self._config.drawdown_critical:
            score += 3
        elif drawdown >= self._config.drawdown_warning:
            score += 2

        # Volatility contribution
        if volatility >= self._config.volatility_critical:
            score += 3
        elif volatility >= self._config.volatility_warning:
            score += 2

        # Concentration contribution
        if concentration >= self._config.concentration_critical:
            score += 2
        elif concentration >= self._config.concentration_warning:
            score += 1

        # VaR contribution
        if var_pct >= self._config.var_critical_pct:
            score += 2
        elif var_pct >= self._config.var_warning_pct:
            score += 1

        # Map score to level
        if score >= 8:
            return RiskLevel.CRITICAL
        elif score >= 6:
            return RiskLevel.HIGH
        elif score >= 4:
            return RiskLevel.ELEVATED
        elif score >= 2:
            return RiskLevel.MODERATE
        else:
            return RiskLevel.LOW

    def _check_alerts(self, metrics: RiskMetrics):
        """Check for risk alerts."""
        portfolio_value = metrics.portfolio_value

        # Drawdown alert
        if metrics.current_drawdown >= self._config.drawdown_critical:
            self._create_alert(
                AlertType.DRAWDOWN,
                RiskLevel.CRITICAL,
                f"Critical drawdown: {metrics.current_drawdown:.1%}",
                metrics.current_drawdown,
                self._config.drawdown_critical,
            )
        elif metrics.current_drawdown >= self._config.drawdown_warning:
            self._create_alert(
                AlertType.DRAWDOWN,
                RiskLevel.ELEVATED,
                f"Elevated drawdown: {metrics.current_drawdown:.1%}",
                metrics.current_drawdown,
                self._config.drawdown_warning,
            )

        # Volatility alert
        if metrics.portfolio_volatility >= self._config.volatility_critical:
            self._create_alert(
                AlertType.VOLATILITY,
                RiskLevel.CRITICAL,
                f"Critical volatility: {metrics.portfolio_volatility:.1%}",
                metrics.portfolio_volatility,
                self._config.volatility_critical,
            )
        elif metrics.portfolio_volatility >= self._config.volatility_warning:
            self._create_alert(
                AlertType.VOLATILITY,
                RiskLevel.ELEVATED,
                f"Elevated volatility: {metrics.portfolio_volatility:.1%}",
                metrics.portfolio_volatility,
                self._config.volatility_warning,
            )

        # Concentration alert
        if metrics.largest_position_weight >= self._config.concentration_critical:
            self._create_alert(
                AlertType.CONCENTRATION,
                RiskLevel.HIGH,
                f"High concentration: {metrics.largest_position_weight:.1%} in single position",
                metrics.largest_position_weight,
                self._config.concentration_critical,
            )

        # VaR alert
        var_pct = metrics.var_95 / portfolio_value if portfolio_value > 0 else 0
        if var_pct >= self._config.var_critical_pct:
            self._create_alert(
                AlertType.VAR_BREACH,
                RiskLevel.HIGH,
                f"VaR 95% breach: {var_pct:.1%} of portfolio",
                var_pct,
                self._config.var_critical_pct,
            )

    def _create_alert(
        self,
        alert_type: AlertType,
        level: RiskLevel,
        message: str,
        value: float,
        threshold: float,
        symbol: Optional[str] = None,
    ):
        """Create and store alert."""
        alert = RiskAlert(
            alert_type=alert_type,
            level=level,
            message=message,
            value=value,
            threshold=threshold,
            symbol=symbol,
        )

        self._alerts.append(alert)
        if len(self._alerts) > 100:
            self._alerts = self._alerts[-100:]

        # Notify callbacks
        self._notify_callbacks(alert)

    def get_alerts(
        self,
        level: Optional[RiskLevel] = None,
        limit: int = 20,
    ) -> List[RiskAlert]:
        """Get recent alerts."""
        alerts = self._alerts[-limit:]

        if level:
            alerts = [a for a in alerts if a.level == level]

        return alerts

    def get_active_alerts(self) -> List[RiskAlert]:
        """Get currently active (recent high-severity) alerts."""
        recent = datetime.now() - timedelta(hours=24)
        return [
            a for a in self._alerts
            if a.timestamp > recent and a.level in [RiskLevel.HIGH, RiskLevel.CRITICAL]
        ]

    def get_metrics_history(self, limit: int = 10) -> List[RiskMetrics]:
        """Get historical metrics."""
        return self._metrics_history[-limit:]

    def get_position_risk(self, symbol: str) -> Dict:
        """Get risk metrics for a specific position."""
        if symbol not in self._positions:
            return {}

        shares = self._positions[symbol]
        price = self._prices.get(symbol, 0)
        value = shares * price
        portfolio_value = self._get_portfolio_value()

        weight = value / portfolio_value if portfolio_value > 0 else 0

        # Position volatility
        returns = self._returns.get(symbol, [])
        vol = float(np.std(returns) * np.sqrt(252)) if len(returns) > 5 else 0

        # Position VaR
        if len(returns) > 20:
            mu = np.mean(returns)
            sigma = np.std(returns)
            var_95 = abs(value * (mu - 1.645 * sigma))
        else:
            var_95 = 0

        return {
            "symbol": symbol,
            "shares": shares,
            "price": price,
            "value": round(value, 2),
            "weight": round(weight, 4),
            "volatility": round(vol, 4),
            "var_95": round(var_95, 2),
            "contribution_to_risk": round(weight * vol, 4),
        }

    def get_all_position_risks(self) -> List[Dict]:
        """Get risk metrics for all positions."""
        return [self.get_position_risk(s) for s in self._positions]

    def summary(self) -> Dict:
        """Get dashboard summary."""
        metrics = self.calculate_metrics() if self._positions else None

        return {
            "portfolio_value": round(self._get_portfolio_value(), 2),
            "positions": len(self._positions),
            "cash": round(self._cash, 2),
            "overall_risk_level": metrics.overall_risk_level.value if metrics else "unknown",
            "current_drawdown": round(metrics.current_drawdown, 4) if metrics else 0,
            "portfolio_volatility": round(metrics.portfolio_volatility, 4) if metrics else 0,
            "sharpe_ratio": round(metrics.sharpe_ratio, 4) if metrics else 0,
            "active_alerts": len(self.get_active_alerts()),
            "last_update": self._last_update.isoformat() if self._last_update else None,
        }

    def to_dict(self) -> Dict:
        """Convert dashboard state to dictionary."""
        metrics = None
        if self._positions:
            metrics = self.calculate_metrics()

        return {
            "summary": self.summary(),
            "metrics": metrics.to_dict() if metrics else None,
            "positions": self.get_all_position_risks(),
            "alerts": [a.to_dict() for a in self._alerts[-10:]],
            "config": {
                "drawdown_warning": self._config.drawdown_warning,
                "drawdown_critical": self._config.drawdown_critical,
                "volatility_warning": self._config.volatility_warning,
                "concentration_warning": self._config.concentration_warning,
            },
        }
