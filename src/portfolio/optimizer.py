"""
Portfolio Optimizer
===================
Modern Portfolio Theory implementations for optimal asset allocation.

Provides:
- Mean-Variance Optimization (Markowitz)
- Maximum Sharpe Ratio
- Minimum Variance Portfolio
- Risk Parity
- Efficient Frontier calculation

Requires scipy for optimization.
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union
from enum import Enum
import logging

try:
    from scipy.optimize import minimize
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False
    minimize = None

logger = logging.getLogger(__name__)


class OptimizationMethod(Enum):
    """Portfolio optimization methods"""
    MAX_SHARPE = "max_sharpe"           # Maximum Sharpe Ratio
    MIN_VARIANCE = "min_variance"       # Minimum Variance
    RISK_PARITY = "risk_parity"         # Equal Risk Contribution
    EQUAL_WEIGHT = "equal_weight"       # Equal Weights
    TARGET_RETURN = "target_return"     # Target Return with Min Variance
    TARGET_RISK = "target_risk"         # Target Risk with Max Return


@dataclass
class PortfolioWeights:
    """Portfolio allocation result"""
    weights: Dict[str, float]
    expected_return: float
    volatility: float
    sharpe_ratio: float
    method: OptimizationMethod
    assets: List[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.assets:
            self.assets = list(self.weights.keys())

    @property
    def weights_array(self) -> np.ndarray:
        """Get weights as numpy array"""
        return np.array([self.weights[a] for a in self.assets])

    def to_dict(self) -> Dict:
        return {
            "weights": {k: round(v, 4) for k, v in self.weights.items()},
            "expected_return_pct": round(self.expected_return * 100, 2),
            "volatility_pct": round(self.volatility * 100, 2),
            "sharpe_ratio": round(self.sharpe_ratio, 3),
            "method": self.method.value
        }

    def summary(self) -> str:
        lines = [
            f"Portfolio Allocation ({self.method.value})",
            "=" * 40,
            f"Expected Return: {self.expected_return*100:.2f}%",
            f"Volatility:      {self.volatility*100:.2f}%",
            f"Sharpe Ratio:    {self.sharpe_ratio:.3f}",
            "",
            "Weights:"
        ]
        for asset, weight in sorted(self.weights.items(), key=lambda x: -x[1]):
            lines.append(f"  {asset}: {weight*100:.1f}%")
        return "\n".join(lines)


@dataclass
class EfficientFrontier:
    """Efficient frontier data"""
    returns: np.ndarray
    volatilities: np.ndarray
    sharpe_ratios: np.ndarray
    weights: List[np.ndarray]
    assets: List[str]

    def get_portfolio_at_return(self, target_return: float) -> Optional[PortfolioWeights]:
        """Get portfolio closest to target return"""
        idx = np.argmin(np.abs(self.returns - target_return))
        return PortfolioWeights(
            weights=dict(zip(self.assets, self.weights[idx])),
            expected_return=self.returns[idx],
            volatility=self.volatilities[idx],
            sharpe_ratio=self.sharpe_ratios[idx],
            method=OptimizationMethod.TARGET_RETURN,
            assets=self.assets
        )

    def get_portfolio_at_risk(self, target_volatility: float) -> Optional[PortfolioWeights]:
        """Get portfolio closest to target volatility"""
        idx = np.argmin(np.abs(self.volatilities - target_volatility))
        return PortfolioWeights(
            weights=dict(zip(self.assets, self.weights[idx])),
            expected_return=self.returns[idx],
            volatility=self.volatilities[idx],
            sharpe_ratio=self.sharpe_ratios[idx],
            method=OptimizationMethod.TARGET_RISK,
            assets=self.assets
        )


class PortfolioOptimizer:
    """
    Portfolio optimizer using Modern Portfolio Theory.

    Usage:
        optimizer = PortfolioOptimizer(returns_df, risk_free_rate=0.05)
        weights = optimizer.optimize(OptimizationMethod.MAX_SHARPE)
    """

    def __init__(
        self,
        returns: Union[np.ndarray, 'pd.DataFrame'],
        risk_free_rate: float = 0.05,
        assets: Optional[List[str]] = None
    ):
        """
        Initialize portfolio optimizer.

        Args:
            returns: Matrix of asset returns (rows=time, cols=assets)
                     Can be numpy array or pandas DataFrame
            risk_free_rate: Annual risk-free rate (default 5%)
            assets: Asset names (required if returns is numpy array)
        """
        # Handle pandas DataFrame
        if hasattr(returns, 'values'):
            self.returns = returns.values
            self.assets = list(returns.columns)
        else:
            self.returns = np.asarray(returns)
            if assets is None:
                self.assets = [f"Asset_{i}" for i in range(self.returns.shape[1])]
            else:
                self.assets = list(assets)

        self.n_assets = len(self.assets)
        self.risk_free_rate = risk_free_rate

        # Daily risk-free rate (assuming 252 trading days)
        self.daily_rf = (1 + risk_free_rate) ** (1/252) - 1

        # Calculate expected returns and covariance
        self.expected_returns = np.mean(self.returns, axis=0) * 252  # Annualized
        cov = np.cov(self.returns.T) * 252  # Annualized

        # Handle single asset case - np.cov returns scalar
        if self.n_assets == 1:
            self.cov_matrix = np.array([[cov]]) if np.isscalar(cov) else cov.reshape(1, 1)
        else:
            self.cov_matrix = cov

        # Ensure covariance matrix is positive definite
        self._ensure_positive_definite()

    def _ensure_positive_definite(self):
        """Ensure covariance matrix is positive definite"""
        # Skip for single asset (1x1 matrix is always valid if positive)
        if self.n_assets == 1:
            if self.cov_matrix[0, 0] <= 0:
                self.cov_matrix[0, 0] = 1e-8
            return

        eigenvalues = np.linalg.eigvalsh(self.cov_matrix)
        if np.min(eigenvalues) < 0:
            # Add small value to diagonal
            self.cov_matrix += np.eye(self.n_assets) * (abs(np.min(eigenvalues)) + 1e-8)

    def _portfolio_return(self, weights: np.ndarray) -> float:
        """Calculate portfolio expected return"""
        return np.dot(weights, self.expected_returns)

    def _portfolio_volatility(self, weights: np.ndarray) -> float:
        """Calculate portfolio volatility"""
        return np.sqrt(np.dot(weights.T, np.dot(self.cov_matrix, weights)))

    def _portfolio_sharpe(self, weights: np.ndarray) -> float:
        """Calculate portfolio Sharpe ratio"""
        ret = self._portfolio_return(weights)
        vol = self._portfolio_volatility(weights)
        if vol == 0:
            return 0
        return (ret - self.risk_free_rate) / vol

    def _neg_sharpe(self, weights: np.ndarray) -> float:
        """Negative Sharpe for minimization"""
        return -self._portfolio_sharpe(weights)

    def optimize(
        self,
        method: OptimizationMethod = OptimizationMethod.MAX_SHARPE,
        target_return: Optional[float] = None,
        target_volatility: Optional[float] = None,
        constraints: Optional[Dict] = None
    ) -> PortfolioWeights:
        """
        Optimize portfolio allocation.

        Args:
            method: Optimization method
            target_return: Target return for TARGET_RETURN method
            target_volatility: Target volatility for TARGET_RISK method
            constraints: Additional constraints (min_weight, max_weight, etc.)

        Returns:
            PortfolioWeights with optimal allocation
        """
        if method == OptimizationMethod.EQUAL_WEIGHT:
            return self._equal_weight()
        elif method == OptimizationMethod.MAX_SHARPE:
            return self._max_sharpe(constraints)
        elif method == OptimizationMethod.MIN_VARIANCE:
            return self._min_variance(constraints)
        elif method == OptimizationMethod.RISK_PARITY:
            return self._risk_parity(constraints)
        elif method == OptimizationMethod.TARGET_RETURN:
            if target_return is None:
                raise ValueError("target_return required for TARGET_RETURN method")
            return self._target_return(target_return, constraints)
        elif method == OptimizationMethod.TARGET_RISK:
            if target_volatility is None:
                raise ValueError("target_volatility required for TARGET_RISK method")
            return self._target_risk(target_volatility, constraints)
        else:
            raise ValueError(f"Unknown method: {method}")

    def _equal_weight(self) -> PortfolioWeights:
        """Equal weight allocation"""
        weights = np.ones(self.n_assets) / self.n_assets

        return PortfolioWeights(
            weights=dict(zip(self.assets, weights)),
            expected_return=self._portfolio_return(weights),
            volatility=self._portfolio_volatility(weights),
            sharpe_ratio=self._portfolio_sharpe(weights),
            method=OptimizationMethod.EQUAL_WEIGHT,
            assets=self.assets
        )

    def _get_constraints_bounds(self, constraints: Optional[Dict]) -> Tuple:
        """Get optimization constraints and bounds"""
        # Default bounds: 0 to 1 for each asset
        min_weight = 0.0
        max_weight = 1.0

        if constraints:
            min_weight = constraints.get("min_weight", 0.0)
            max_weight = constraints.get("max_weight", 1.0)

        bounds = tuple((min_weight, max_weight) for _ in range(self.n_assets))

        # Weights must sum to 1
        eq_constraint = {"type": "eq", "fun": lambda w: np.sum(w) - 1}

        return bounds, [eq_constraint]

    def _max_sharpe(self, constraints: Optional[Dict]) -> PortfolioWeights:
        """Maximum Sharpe ratio portfolio"""
        bounds, cons = self._get_constraints_bounds(constraints)

        # Initial guess: equal weights
        init_weights = np.ones(self.n_assets) / self.n_assets

        result = minimize(
            self._neg_sharpe,
            init_weights,
            method="SLSQP",
            bounds=bounds,
            constraints=cons,
            options={"maxiter": 1000}
        )

        if not result.success:
            logger.warning(f"Optimization did not converge: {result.message}")

        weights = result.x
        weights = np.maximum(weights, 0)  # Ensure non-negative
        weights /= np.sum(weights)  # Normalize

        return PortfolioWeights(
            weights=dict(zip(self.assets, weights)),
            expected_return=self._portfolio_return(weights),
            volatility=self._portfolio_volatility(weights),
            sharpe_ratio=self._portfolio_sharpe(weights),
            method=OptimizationMethod.MAX_SHARPE,
            assets=self.assets
        )

    def _min_variance(self, constraints: Optional[Dict]) -> PortfolioWeights:
        """Minimum variance portfolio"""
        bounds, cons = self._get_constraints_bounds(constraints)

        init_weights = np.ones(self.n_assets) / self.n_assets

        result = minimize(
            lambda w: self._portfolio_volatility(w),
            init_weights,
            method="SLSQP",
            bounds=bounds,
            constraints=cons,
            options={"maxiter": 1000}
        )

        weights = result.x
        weights = np.maximum(weights, 0)
        weights /= np.sum(weights)

        return PortfolioWeights(
            weights=dict(zip(self.assets, weights)),
            expected_return=self._portfolio_return(weights),
            volatility=self._portfolio_volatility(weights),
            sharpe_ratio=self._portfolio_sharpe(weights),
            method=OptimizationMethod.MIN_VARIANCE,
            assets=self.assets
        )

    def _risk_parity(self, constraints: Optional[Dict]) -> PortfolioWeights:
        """
        Risk parity portfolio (equal risk contribution).

        Each asset contributes equally to total portfolio risk.
        """
        def risk_contribution(weights):
            """Calculate risk contribution of each asset"""
            port_vol = self._portfolio_volatility(weights)
            if port_vol == 0:
                return np.zeros(self.n_assets)

            # Marginal risk contribution
            marginal = np.dot(self.cov_matrix, weights) / port_vol
            # Risk contribution = weight * marginal
            return weights * marginal

        def risk_parity_objective(weights):
            """Minimize variance of risk contributions"""
            rc = risk_contribution(weights)
            target = self._portfolio_volatility(weights) / self.n_assets
            return np.sum((rc - target) ** 2)

        bounds, cons = self._get_constraints_bounds(constraints)

        init_weights = np.ones(self.n_assets) / self.n_assets

        result = minimize(
            risk_parity_objective,
            init_weights,
            method="SLSQP",
            bounds=bounds,
            constraints=cons,
            options={"maxiter": 1000}
        )

        weights = result.x
        weights = np.maximum(weights, 0)
        weights /= np.sum(weights)

        return PortfolioWeights(
            weights=dict(zip(self.assets, weights)),
            expected_return=self._portfolio_return(weights),
            volatility=self._portfolio_volatility(weights),
            sharpe_ratio=self._portfolio_sharpe(weights),
            method=OptimizationMethod.RISK_PARITY,
            assets=self.assets
        )

    def _target_return(
        self,
        target: float,
        constraints: Optional[Dict]
    ) -> PortfolioWeights:
        """Minimum variance for target return"""
        bounds, cons = self._get_constraints_bounds(constraints)

        # Add target return constraint
        return_constraint = {
            "type": "eq",
            "fun": lambda w: self._portfolio_return(w) - target
        }
        cons.append(return_constraint)

        init_weights = np.ones(self.n_assets) / self.n_assets

        result = minimize(
            lambda w: self._portfolio_volatility(w),
            init_weights,
            method="SLSQP",
            bounds=bounds,
            constraints=cons,
            options={"maxiter": 1000}
        )

        weights = result.x
        weights = np.maximum(weights, 0)
        weights /= np.sum(weights)

        return PortfolioWeights(
            weights=dict(zip(self.assets, weights)),
            expected_return=self._portfolio_return(weights),
            volatility=self._portfolio_volatility(weights),
            sharpe_ratio=self._portfolio_sharpe(weights),
            method=OptimizationMethod.TARGET_RETURN,
            assets=self.assets
        )

    def _target_risk(
        self,
        target: float,
        constraints: Optional[Dict]
    ) -> PortfolioWeights:
        """Maximum return for target volatility"""
        bounds, cons = self._get_constraints_bounds(constraints)

        # Add target volatility constraint
        vol_constraint = {
            "type": "eq",
            "fun": lambda w: self._portfolio_volatility(w) - target
        }
        cons.append(vol_constraint)

        init_weights = np.ones(self.n_assets) / self.n_assets

        result = minimize(
            lambda w: -self._portfolio_return(w),  # Maximize return
            init_weights,
            method="SLSQP",
            bounds=bounds,
            constraints=cons,
            options={"maxiter": 1000}
        )

        weights = result.x
        weights = np.maximum(weights, 0)
        weights /= np.sum(weights)

        return PortfolioWeights(
            weights=dict(zip(self.assets, weights)),
            expected_return=self._portfolio_return(weights),
            volatility=self._portfolio_volatility(weights),
            sharpe_ratio=self._portfolio_sharpe(weights),
            method=OptimizationMethod.TARGET_RISK,
            assets=self.assets
        )

    def efficient_frontier(
        self,
        n_points: int = 50,
        constraints: Optional[Dict] = None
    ) -> EfficientFrontier:
        """
        Calculate the efficient frontier.

        Args:
            n_points: Number of points on the frontier
            constraints: Optional weight constraints

        Returns:
            EfficientFrontier with returns, volatilities, and weights
        """
        # Find return range
        min_var = self._min_variance(constraints)
        max_sharpe = self._max_sharpe(constraints)

        min_return = min_var.expected_return
        max_return = max(max_sharpe.expected_return, np.max(self.expected_returns))

        # Generate target returns
        target_returns = np.linspace(min_return, max_return, n_points)

        returns = []
        volatilities = []
        sharpes = []
        weights_list = []

        for target in target_returns:
            try:
                portfolio = self._target_return(target, constraints)
                returns.append(portfolio.expected_return)
                volatilities.append(portfolio.volatility)
                sharpes.append(portfolio.sharpe_ratio)
                weights_list.append(portfolio.weights_array)
            except Exception:
                # Skip if optimization fails for this target
                continue

        return EfficientFrontier(
            returns=np.array(returns),
            volatilities=np.array(volatilities),
            sharpe_ratios=np.array(sharpes),
            weights=weights_list,
            assets=self.assets
        )

    def get_asset_statistics(self) -> Dict[str, Dict]:
        """Get individual asset statistics"""
        stats = {}
        for i, asset in enumerate(self.assets):
            vol = np.sqrt(self.cov_matrix[i, i])
            ret = self.expected_returns[i]
            sharpe = (ret - self.risk_free_rate) / vol if vol > 0 else 0

            stats[asset] = {
                "expected_return_pct": round(ret * 100, 2),
                "volatility_pct": round(vol * 100, 2),
                "sharpe_ratio": round(sharpe, 3)
            }
        return stats

    def correlation_matrix(self) -> np.ndarray:
        """Get correlation matrix"""
        std = np.sqrt(np.diag(self.cov_matrix))
        corr = self.cov_matrix / np.outer(std, std)
        return corr

    def compare_methods(
        self,
        constraints: Optional[Dict] = None
    ) -> Dict[str, PortfolioWeights]:
        """Compare all optimization methods"""
        methods = [
            OptimizationMethod.EQUAL_WEIGHT,
            OptimizationMethod.MAX_SHARPE,
            OptimizationMethod.MIN_VARIANCE,
            OptimizationMethod.RISK_PARITY
        ]

        results = {}
        for method in methods:
            try:
                results[method.value] = self.optimize(method, constraints=constraints)
            except Exception as e:
                logger.warning(f"Failed to optimize with {method}: {e}")

        return results
