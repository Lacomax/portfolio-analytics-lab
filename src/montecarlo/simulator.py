"""
Monte Carlo Simulator
=====================
Risk analysis through simulation.

Features:
- VaR and CVaR calculation
- Portfolio return simulation
- Path-dependent metrics
- Stress testing
- Probability of ruin
- Confidence interval estimation
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Callable
import numpy as np


# Helper functions to replace scipy.stats
def _norm_ppf(p: float) -> float:
    """Normal distribution percent point function (inverse CDF)."""
    if p <= 0:
        return float('-inf')
    if p >= 1:
        return float('inf')
    if p == 0.5:
        return 0.0

    # Use symmetry
    if p > 0.5:
        return -_norm_ppf(1 - p)

    # Rational approximation for lower tail
    t = np.sqrt(-2 * np.log(p))
    c0, c1, c2 = 2.515517, 0.802853, 0.010328
    d1, d2, d3 = 1.432788, 0.189269, 0.001308

    return -(t - (c0 + c1 * t + c2 * t * t) / (1 + d1 * t + d2 * t * t + d3 * t * t * t))


def _norm_pdf(x: float) -> float:
    """Normal distribution probability density function."""
    return np.exp(-0.5 * x * x) / np.sqrt(2 * np.pi)


def _skewness(data: np.ndarray) -> float:
    """Calculate skewness of data."""
    n = len(data)
    if n < 3:
        return 0.0
    mean = np.mean(data)
    std = np.std(data)
    if std == 0:
        return 0.0
    return float(np.mean(((data - mean) / std) ** 3))


def _kurtosis(data: np.ndarray) -> float:
    """Calculate excess kurtosis of data."""
    n = len(data)
    if n < 4:
        return 0.0
    mean = np.mean(data)
    std = np.std(data)
    if std == 0:
        return 0.0
    return float(np.mean(((data - mean) / std) ** 4) - 3)


class SimulationMethod(Enum):
    """Simulation method types."""
    HISTORICAL = "historical"      # Historical bootstrap
    PARAMETRIC = "parametric"      # Normal/t-distribution
    GEOMETRIC_BM = "geometric_bm"  # Geometric Brownian motion
    JUMP_DIFFUSION = "jump_diffusion"  # GBM with jumps


@dataclass
class SimulationConfig:
    """Configuration for Monte Carlo simulation."""
    num_simulations: int = 10000
    time_horizon: int = 252  # Trading days (1 year)
    confidence_level: float = 0.95
    method: SimulationMethod = SimulationMethod.PARAMETRIC
    random_seed: Optional[int] = None
    annualization_factor: int = 252

    def to_dict(self) -> Dict:
        return {
            "num_simulations": self.num_simulations,
            "time_horizon": self.time_horizon,
            "confidence_level": self.confidence_level,
            "method": self.method.value,
            "random_seed": self.random_seed,
            "annualization_factor": self.annualization_factor
        }


@dataclass
class RiskMetrics:
    """Risk metrics from simulation."""
    var: float  # Value at Risk
    cvar: float  # Conditional VaR (Expected Shortfall)
    expected_return: float
    volatility: float
    sharpe_ratio: Optional[float]
    max_drawdown_mean: float
    max_drawdown_95: float
    probability_of_loss: float
    probability_of_ruin: float
    best_case: float
    worst_case: float
    median_return: float
    skewness: float
    kurtosis: float
    confidence_level: float

    def to_dict(self) -> Dict:
        return {
            "var": round(self.var * 100, 2),
            "cvar": round(self.cvar * 100, 2),
            "expected_return": round(self.expected_return * 100, 2),
            "volatility": round(self.volatility * 100, 2),
            "sharpe_ratio": round(self.sharpe_ratio, 2) if self.sharpe_ratio else None,
            "max_drawdown_mean": round(self.max_drawdown_mean * 100, 2),
            "max_drawdown_95": round(self.max_drawdown_95 * 100, 2),
            "probability_of_loss": round(self.probability_of_loss * 100, 2),
            "probability_of_ruin": round(self.probability_of_ruin * 100, 4),
            "best_case": round(self.best_case * 100, 2),
            "worst_case": round(self.worst_case * 100, 2),
            "median_return": round(self.median_return * 100, 2),
            "skewness": round(self.skewness, 2),
            "kurtosis": round(self.kurtosis, 2),
            "confidence_level": self.confidence_level
        }


@dataclass
class SimulationPath:
    """Single simulation path result."""
    values: np.ndarray
    returns: np.ndarray
    final_value: float
    total_return: float
    max_drawdown: float
    volatility: float
    sharpe: Optional[float]

    def to_dict(self) -> Dict:
        return {
            "final_value": round(self.final_value, 2),
            "total_return": round(self.total_return * 100, 2),
            "max_drawdown": round(self.max_drawdown * 100, 2),
            "volatility": round(self.volatility * 100, 2),
            "sharpe": round(self.sharpe, 2) if self.sharpe else None
        }


@dataclass
class SimulationResult:
    """Full simulation results."""
    config: SimulationConfig
    risk_metrics: RiskMetrics
    paths: Optional[List[SimulationPath]] = None
    final_values: Optional[np.ndarray] = None
    percentiles: Dict[int, float] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        return {
            "config": self.config.to_dict(),
            "risk_metrics": self.risk_metrics.to_dict(),
            "percentiles": {k: round(v * 100, 2) for k, v in self.percentiles.items()},
            "timestamp": self.timestamp.isoformat(),
            "num_paths": len(self.paths) if self.paths else 0
        }


@dataclass
class StressScenario:
    """Stress test scenario."""
    name: str
    return_shock: float  # e.g., -0.20 for 20% drop
    volatility_multiplier: float = 1.0  # e.g., 2.0 for doubled volatility
    correlation_shock: float = 0.0  # Increase in correlations
    duration_days: int = 1

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "return_shock": round(self.return_shock * 100, 2),
            "volatility_multiplier": self.volatility_multiplier,
            "correlation_shock": self.correlation_shock,
            "duration_days": self.duration_days
        }


class MonteCarloSimulator:
    """
    Monte Carlo simulation for portfolio risk analysis.

    Usage:
        simulator = MonteCarloSimulator()

        # Fit to historical returns
        simulator.fit(historical_returns)

        # Run simulation
        result = simulator.simulate(initial_value=100000)

        # Get VaR
        var = result.risk_metrics.var
    """

    def __init__(
        self,
        config: Optional[SimulationConfig] = None
    ):
        """
        Initialize Monte Carlo simulator.

        Args:
            config: Simulation configuration
        """
        self.config = config or SimulationConfig()

        # Fitted parameters
        self._mean: Optional[float] = None
        self._std: Optional[float] = None
        self._historical_returns: Optional[np.ndarray] = None

        # GBM parameters
        self._mu: float = 0.0  # Drift
        self._sigma: float = 0.0  # Volatility

        # Jump parameters
        self._jump_intensity: float = 0.0
        self._jump_mean: float = 0.0
        self._jump_std: float = 0.0

        # Set random seed if specified
        if self.config.random_seed is not None:
            np.random.seed(self.config.random_seed)

    # ==================== Fitting ====================

    def fit(
        self,
        returns: np.ndarray,
        method: Optional[SimulationMethod] = None
    ):
        """
        Fit simulator to historical returns.

        Args:
            returns: Array of historical returns
            method: Override simulation method
        """
        self._historical_returns = np.asarray(returns)
        method = method or self.config.method

        # Calculate basic statistics
        self._mean = np.mean(returns)
        self._std = np.std(returns)

        if method == SimulationMethod.GEOMETRIC_BM:
            self._fit_gbm(returns)
        elif method == SimulationMethod.JUMP_DIFFUSION:
            self._fit_jump_diffusion(returns)

    def _fit_gbm(self, returns: np.ndarray):
        """Fit Geometric Brownian Motion parameters."""
        dt = 1.0 / self.config.annualization_factor

        # Estimate drift and volatility
        self._sigma = np.std(returns) * np.sqrt(self.config.annualization_factor)
        self._mu = np.mean(returns) * self.config.annualization_factor + 0.5 * self._sigma ** 2

    def _fit_jump_diffusion(self, returns: np.ndarray):
        """Fit jump-diffusion parameters."""
        # First fit base GBM
        self._fit_gbm(returns)

        # Identify jumps as returns beyond 2 std
        threshold = 2 * self._std
        jumps = returns[np.abs(returns - self._mean) > threshold]

        if len(jumps) > 0:
            self._jump_intensity = len(jumps) / len(returns) * self.config.annualization_factor
            self._jump_mean = np.mean(jumps)
            self._jump_std = np.std(jumps) if len(jumps) > 1 else self._std

    # ==================== Simulation ====================

    def simulate(
        self,
        initial_value: float = 100000,
        time_horizon: Optional[int] = None,
        num_simulations: Optional[int] = None
    ) -> SimulationResult:
        """
        Run Monte Carlo simulation.

        Args:
            initial_value: Starting portfolio value
            time_horizon: Number of periods (overrides config)
            num_simulations: Number of paths (overrides config)

        Returns:
            SimulationResult object
        """
        n_sims = num_simulations or self.config.num_simulations
        horizon = time_horizon or self.config.time_horizon

        # Generate paths based on method
        if self.config.method == SimulationMethod.HISTORICAL:
            paths = self._simulate_historical(initial_value, horizon, n_sims)
        elif self.config.method == SimulationMethod.PARAMETRIC:
            paths = self._simulate_parametric(initial_value, horizon, n_sims)
        elif self.config.method == SimulationMethod.GEOMETRIC_BM:
            paths = self._simulate_gbm(initial_value, horizon, n_sims)
        else:  # JUMP_DIFFUSION
            paths = self._simulate_jump_diffusion(initial_value, horizon, n_sims)

        # Calculate metrics
        risk_metrics = self._calculate_risk_metrics(paths, initial_value)
        final_values = np.array([p.final_value for p in paths])

        # Calculate percentiles
        percentiles = {}
        for pct in [1, 5, 10, 25, 50, 75, 90, 95, 99]:
            percentiles[pct] = (np.percentile(final_values, pct) - initial_value) / initial_value

        return SimulationResult(
            config=self.config,
            risk_metrics=risk_metrics,
            paths=paths[:100] if len(paths) > 100 else paths,  # Store first 100 paths
            final_values=final_values,
            percentiles=percentiles
        )

    def _simulate_historical(
        self,
        initial_value: float,
        horizon: int,
        n_sims: int
    ) -> List[SimulationPath]:
        """Historical bootstrap simulation."""
        if self._historical_returns is None:
            raise ValueError("Must fit() with historical data first")

        paths = []
        for _ in range(n_sims):
            # Bootstrap sample returns
            sampled_returns = np.random.choice(
                self._historical_returns,
                size=horizon,
                replace=True
            )

            path = self._create_path(initial_value, sampled_returns)
            paths.append(path)

        return paths

    def _simulate_parametric(
        self,
        initial_value: float,
        horizon: int,
        n_sims: int
    ) -> List[SimulationPath]:
        """Normal distribution simulation."""
        if self._mean is None or self._std is None:
            raise ValueError("Must fit() with historical data first")

        paths = []
        for _ in range(n_sims):
            returns = np.random.normal(self._mean, self._std, horizon)
            path = self._create_path(initial_value, returns)
            paths.append(path)

        return paths

    def _simulate_gbm(
        self,
        initial_value: float,
        horizon: int,
        n_sims: int
    ) -> List[SimulationPath]:
        """Geometric Brownian Motion simulation."""
        dt = 1.0 / self.config.annualization_factor

        paths = []
        for _ in range(n_sims):
            # GBM: dS = mu*S*dt + sigma*S*dW
            z = np.random.standard_normal(horizon)
            returns = (self._mu - 0.5 * self._sigma ** 2) * dt + self._sigma * np.sqrt(dt) * z

            path = self._create_path(initial_value, returns)
            paths.append(path)

        return paths

    def _simulate_jump_diffusion(
        self,
        initial_value: float,
        horizon: int,
        n_sims: int
    ) -> List[SimulationPath]:
        """Jump-diffusion simulation."""
        dt = 1.0 / self.config.annualization_factor

        paths = []
        for _ in range(n_sims):
            # Base GBM
            z = np.random.standard_normal(horizon)
            returns = (self._mu - 0.5 * self._sigma ** 2) * dt + self._sigma * np.sqrt(dt) * z

            # Add jumps
            n_jumps = np.random.poisson(self._jump_intensity * dt, horizon)
            for i in range(horizon):
                if n_jumps[i] > 0:
                    jump = np.random.normal(self._jump_mean, self._jump_std, n_jumps[i]).sum()
                    returns[i] += jump

            path = self._create_path(initial_value, returns)
            paths.append(path)

        return paths

    def _create_path(
        self,
        initial_value: float,
        returns: np.ndarray
    ) -> SimulationPath:
        """Create a simulation path from returns."""
        # Calculate cumulative returns
        cum_returns = np.cumprod(1 + returns)
        values = initial_value * np.concatenate([[1.0], cum_returns])

        # Calculate max drawdown
        running_max = np.maximum.accumulate(values)
        drawdowns = (running_max - values) / running_max
        max_dd = np.max(drawdowns)

        # Calculate volatility
        vol = np.std(returns) * np.sqrt(self.config.annualization_factor)

        # Calculate Sharpe
        mean_return = np.mean(returns) * self.config.annualization_factor
        sharpe = mean_return / vol if vol > 0 else None

        final_value = values[-1]
        total_return = (final_value - initial_value) / initial_value

        return SimulationPath(
            values=values,
            returns=returns,
            final_value=final_value,
            total_return=total_return,
            max_drawdown=max_dd,
            volatility=vol,
            sharpe=sharpe
        )

    def _calculate_risk_metrics(
        self,
        paths: List[SimulationPath],
        initial_value: float
    ) -> RiskMetrics:
        """Calculate risk metrics from simulation paths."""
        total_returns = np.array([p.total_return for p in paths])
        max_drawdowns = np.array([p.max_drawdown for p in paths])
        volatilities = np.array([p.volatility for p in paths])

        # VaR and CVaR
        confidence = self.config.confidence_level
        var = -np.percentile(total_returns, (1 - confidence) * 100)
        cvar_mask = total_returns <= -var
        cvar = -np.mean(total_returns[cvar_mask]) if np.any(cvar_mask) else var

        # Expected return and volatility
        expected_return = np.mean(total_returns)
        avg_volatility = np.mean(volatilities)

        # Sharpe ratio
        sharpes = [p.sharpe for p in paths if p.sharpe is not None]
        sharpe_ratio = np.mean(sharpes) if sharpes else None

        # Probabilities
        prob_loss = np.mean(total_returns < 0)

        # Probability of ruin (losing more than X%)
        ruin_threshold = -0.50  # 50% loss
        prob_ruin = np.mean(total_returns < ruin_threshold)

        # Distribution statistics
        skewness = _skewness(total_returns)
        kurtosis = _kurtosis(total_returns)

        return RiskMetrics(
            var=var,
            cvar=cvar,
            expected_return=expected_return,
            volatility=avg_volatility,
            sharpe_ratio=sharpe_ratio,
            max_drawdown_mean=np.mean(max_drawdowns),
            max_drawdown_95=np.percentile(max_drawdowns, 95),
            probability_of_loss=prob_loss,
            probability_of_ruin=prob_ruin,
            best_case=np.max(total_returns),
            worst_case=np.min(total_returns),
            median_return=np.median(total_returns),
            skewness=skewness,
            kurtosis=kurtosis,
            confidence_level=confidence
        )

    # ==================== VaR Methods ====================

    def calculate_var(
        self,
        portfolio_value: float,
        confidence_level: float = 0.95,
        horizon_days: int = 1
    ) -> Dict:
        """
        Calculate Value at Risk.

        Args:
            portfolio_value: Current portfolio value
            confidence_level: Confidence level (e.g., 0.95)
            horizon_days: Time horizon in days

        Returns:
            Dict with VaR metrics
        """
        result = self.simulate(
            initial_value=portfolio_value,
            time_horizon=horizon_days
        )

        var_pct = result.risk_metrics.var
        var_amount = portfolio_value * var_pct

        return {
            "var_pct": round(var_pct * 100, 2),
            "var_amount": round(var_amount, 2),
            "cvar_pct": round(result.risk_metrics.cvar * 100, 2),
            "cvar_amount": round(portfolio_value * result.risk_metrics.cvar, 2),
            "confidence_level": confidence_level,
            "horizon_days": horizon_days,
            "portfolio_value": portfolio_value
        }

    def calculate_parametric_var(
        self,
        portfolio_value: float,
        confidence_level: float = 0.95,
        horizon_days: int = 1
    ) -> Dict:
        """
        Calculate parametric (delta-normal) VaR.

        Args:
            portfolio_value: Current portfolio value
            confidence_level: Confidence level
            horizon_days: Time horizon

        Returns:
            Dict with VaR metrics
        """
        if self._mean is None or self._std is None:
            raise ValueError("Must fit() first")

        # Scale to horizon
        mean = self._mean * horizon_days
        std = self._std * np.sqrt(horizon_days)

        # Calculate VaR using normal distribution
        z_score = _norm_ppf(1 - confidence_level)
        var_pct = -(mean + z_score * std)
        var_amount = portfolio_value * var_pct

        # CVaR for normal distribution
        pdf_at_var = _norm_pdf(z_score)
        cvar_pct = -(mean - std * pdf_at_var / (1 - confidence_level))
        cvar_amount = portfolio_value * cvar_pct

        return {
            "var_pct": round(var_pct * 100, 2),
            "var_amount": round(var_amount, 2),
            "cvar_pct": round(cvar_pct * 100, 2),
            "cvar_amount": round(cvar_amount, 2),
            "confidence_level": confidence_level,
            "horizon_days": horizon_days,
            "method": "parametric_normal"
        }

    # ==================== Stress Testing ====================

    def stress_test(
        self,
        portfolio_value: float,
        scenarios: Optional[List[StressScenario]] = None
    ) -> List[Dict]:
        """
        Run stress test scenarios.

        Args:
            portfolio_value: Current portfolio value
            scenarios: List of stress scenarios (uses defaults if None)

        Returns:
            List of scenario results
        """
        if scenarios is None:
            scenarios = self._get_default_scenarios()

        results = []
        for scenario in scenarios:
            result = self._apply_scenario(portfolio_value, scenario)
            results.append(result)

        return results

    def _get_default_scenarios(self) -> List[StressScenario]:
        """Get default stress test scenarios."""
        return [
            StressScenario("Market Crash", -0.20, 3.0),
            StressScenario("Flash Crash", -0.10, 5.0, duration_days=1),
            StressScenario("Prolonged Bear", -0.40, 2.0, duration_days=252),
            StressScenario("Black Swan", -0.30, 4.0),
            StressScenario("Mild Correction", -0.10, 1.5),
            StressScenario("2008 Financial Crisis", -0.50, 4.0, duration_days=252),
            StressScenario("COVID Crash 2020", -0.35, 5.0, duration_days=30),
        ]

    def _apply_scenario(
        self,
        portfolio_value: float,
        scenario: StressScenario
    ) -> Dict:
        """Apply a stress scenario."""
        shocked_value = portfolio_value * (1 + scenario.return_shock)
        loss = portfolio_value - shocked_value

        # Simulate recovery
        if self._mean is not None and self._std is not None:
            # How long to recover based on expected returns
            daily_return = self._mean
            if daily_return > 0:
                days_to_recover = int(np.log(1 / (1 + scenario.return_shock)) / np.log(1 + daily_return))
            else:
                days_to_recover = -1  # Never
        else:
            days_to_recover = None

        return {
            "scenario": scenario.name,
            "shocked_value": round(shocked_value, 2),
            "loss": round(loss, 2),
            "loss_pct": round(-scenario.return_shock * 100, 2),
            "volatility_multiplier": scenario.volatility_multiplier,
            "duration_days": scenario.duration_days,
            "estimated_recovery_days": days_to_recover
        }

    # ==================== Probability Analysis ====================

    def probability_of_target(
        self,
        initial_value: float,
        target_return: float,
        time_horizon: Optional[int] = None
    ) -> Dict:
        """
        Calculate probability of achieving target return.

        Args:
            initial_value: Starting value
            target_return: Target return (e.g., 0.10 for 10%)
            time_horizon: Time horizon in days

        Returns:
            Dict with probability and confidence interval
        """
        result = self.simulate(
            initial_value=initial_value,
            time_horizon=time_horizon
        )

        total_returns = np.array([p.total_return for p in result.paths])

        prob_achieve = np.mean(total_returns >= target_return)
        prob_beat = np.mean(total_returns > target_return)

        # Confidence interval on probability
        n = len(total_returns)
        se = np.sqrt(prob_achieve * (1 - prob_achieve) / n)
        ci_lower = max(0, prob_achieve - 1.96 * se)
        ci_upper = min(1, prob_achieve + 1.96 * se)

        return {
            "target_return": round(target_return * 100, 2),
            "probability_achieve": round(prob_achieve * 100, 2),
            "probability_beat": round(prob_beat * 100, 2),
            "confidence_interval_95": [round(ci_lower * 100, 2), round(ci_upper * 100, 2)],
            "simulations": n,
            "time_horizon": time_horizon or self.config.time_horizon
        }

    def probability_of_loss(
        self,
        initial_value: float,
        loss_threshold: float = 0.0,
        time_horizon: Optional[int] = None
    ) -> Dict:
        """
        Calculate probability of loss exceeding threshold.

        Args:
            initial_value: Starting value
            loss_threshold: Loss threshold (e.g., -0.10 for 10% loss)
            time_horizon: Time horizon

        Returns:
            Dict with probability metrics
        """
        result = self.simulate(
            initial_value=initial_value,
            time_horizon=time_horizon
        )

        total_returns = np.array([p.total_return for p in result.paths])

        prob_loss = np.mean(total_returns < loss_threshold)

        return {
            "loss_threshold": round(loss_threshold * 100, 2),
            "probability_of_loss": round(prob_loss * 100, 2),
            "expected_loss_if_loss": round(
                np.mean(total_returns[total_returns < loss_threshold]) * 100, 2
            ) if prob_loss > 0 else 0,
            "simulations": len(total_returns)
        }

    # ==================== Portfolio Simulation ====================

    def simulate_portfolio(
        self,
        weights: np.ndarray,
        returns_matrix: np.ndarray,
        initial_value: float = 100000,
        time_horizon: Optional[int] = None,
        num_simulations: Optional[int] = None
    ) -> SimulationResult:
        """
        Simulate multi-asset portfolio.

        Args:
            weights: Asset weights (sum to 1)
            returns_matrix: Matrix of asset returns (assets x time)
            initial_value: Starting value
            time_horizon: Time horizon
            num_simulations: Number of simulations

        Returns:
            SimulationResult
        """
        n_sims = num_simulations or self.config.num_simulations
        horizon = time_horizon or self.config.time_horizon

        # Calculate portfolio statistics
        n_assets = len(weights)
        mean_returns = np.mean(returns_matrix, axis=1)
        cov_matrix = np.cov(returns_matrix)

        portfolio_mean = np.dot(weights, mean_returns)
        portfolio_var = np.dot(weights, np.dot(cov_matrix, weights))
        portfolio_std = np.sqrt(portfolio_var)

        # Store and simulate
        old_mean, old_std = self._mean, self._std
        self._mean = portfolio_mean
        self._std = portfolio_std

        result = self.simulate(initial_value, horizon, n_sims)

        # Restore
        self._mean, self._std = old_mean, old_std

        return result

    # ==================== Utility ====================

    def get_confidence_interval(
        self,
        result: SimulationResult,
        confidence: float = 0.95
    ) -> Tuple[float, float]:
        """
        Get confidence interval for returns.

        Args:
            result: Simulation result
            confidence: Confidence level

        Returns:
            Tuple of (lower, upper) bounds
        """
        if result.final_values is None:
            raise ValueError("No final values in result")

        alpha = 1 - confidence
        lower = np.percentile(result.final_values, alpha / 2 * 100)
        upper = np.percentile(result.final_values, (1 - alpha / 2) * 100)

        initial = result.final_values.mean() / (1 + result.risk_metrics.expected_return)

        return (
            (lower - initial) / initial,
            (upper - initial) / initial
        )

    def summary(self) -> Dict:
        """Get simulator summary."""
        return {
            "fitted": self._mean is not None,
            "mean_return": round(self._mean * 100, 4) if self._mean else None,
            "volatility": round(self._std * 100, 4) if self._std else None,
            "method": self.config.method.value,
            "num_simulations": self.config.num_simulations,
            "time_horizon": self.config.time_horizon,
            "confidence_level": self.config.confidence_level
        }


def quick_var(
    returns: np.ndarray,
    confidence_level: float = 0.95,
    method: str = "historical"
) -> float:
    """
    Quick VaR calculation without full simulation.

    Args:
        returns: Historical returns
        confidence_level: Confidence level
        method: "historical" or "parametric"

    Returns:
        VaR as positive number
    """
    if method == "historical":
        return -np.percentile(returns, (1 - confidence_level) * 100)
    else:  # parametric
        mean = np.mean(returns)
        std = np.std(returns)
        z_score = _norm_ppf(1 - confidence_level)
        return -(mean + z_score * std)


def quick_cvar(
    returns: np.ndarray,
    confidence_level: float = 0.95
) -> float:
    """
    Quick CVaR (Expected Shortfall) calculation.

    Args:
        returns: Historical returns
        confidence_level: Confidence level

    Returns:
        CVaR as positive number
    """
    var = quick_var(returns, confidence_level, "historical")
    tail_returns = returns[returns <= -var]
    return -np.mean(tail_returns) if len(tail_returns) > 0 else var
