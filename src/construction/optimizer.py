"""
Portfolio Construction Implementation
=====================================
Advanced portfolio construction and optimization methods.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import pandas as pd
from scipy import optimize

logger = logging.getLogger(__name__)
from scipy.cluster import hierarchy
from scipy.spatial.distance import squareform


class OptimizationMethod(Enum):
    """Portfolio optimization methods."""
    MEAN_VARIANCE = "mean_variance"
    MIN_VARIANCE = "min_variance"
    RISK_PARITY = "risk_parity"
    BLACK_LITTERMAN = "black_litterman"
    HRP = "hrp"  # Hierarchical Risk Parity
    MAX_DIVERSIFICATION = "max_diversification"
    MAX_SHARPE = "max_sharpe"
    EQUAL_WEIGHT = "equal_weight"


@dataclass
class PortfolioConstraints:
    """Constraints for portfolio optimization."""
    min_weight: float = 0.0
    max_weight: float = 1.0
    min_weights: Optional[Dict[str, float]] = None
    max_weights: Optional[Dict[str, float]] = None
    target_return: Optional[float] = None
    target_volatility: Optional[float] = None
    long_only: bool = True
    sector_constraints: Optional[Dict[str, Tuple[float, float]]] = None

    def get_bounds(self, assets: List[str]) -> List[Tuple[float, float]]:
        """Get bounds for each asset.

        Args:
            assets: List of asset names

        Returns:
            List of (min, max) weight tuples
        """
        bounds = []
        for asset in assets:
            min_w = self.min_weights.get(asset, self.min_weight) if self.min_weights else self.min_weight
            max_w = self.max_weights.get(asset, self.max_weight) if self.max_weights else self.max_weight

            if self.long_only:
                min_w = max(0.0, min_w)

            bounds.append((min_w, max_w))
        return bounds


@dataclass
class OptimizationResult:
    """Result of portfolio optimization."""
    weights: Dict[str, float]
    expected_return: float
    volatility: float
    sharpe_ratio: float
    method: OptimizationMethod
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def assets(self) -> List[str]:
        """List of assets in portfolio."""
        return list(self.weights.keys())

    @property
    def num_assets(self) -> int:
        """Number of assets."""
        return len(self.weights)

    @property
    def effective_assets(self) -> int:
        """Number of assets with significant weight (>1%)."""
        return sum(1 for w in self.weights.values() if w > 0.01)

    def get_weights_array(self, assets: Optional[List[str]] = None) -> np.ndarray:
        """Get weights as numpy array.

        Args:
            assets: Optional asset order

        Returns:
            Weights array
        """
        if assets is None:
            assets = self.assets
        return np.array([self.weights.get(a, 0.0) for a in assets])


class MeanVarianceOptimizer:
    """Mean-Variance (Markowitz) portfolio optimization."""

    def __init__(self, risk_free_rate: float = 0.02):
        """Initialize optimizer.

        Args:
            risk_free_rate: Annual risk-free rate
        """
        self.risk_free_rate = risk_free_rate

    def optimize(
        self,
        returns: pd.DataFrame,
        constraints: Optional[PortfolioConstraints] = None,
        target_return: Optional[float] = None
    ) -> OptimizationResult:
        """Find optimal portfolio weights.

        Args:
            returns: DataFrame of asset returns
            constraints: Portfolio constraints
            target_return: Target portfolio return (optional)

        Returns:
            OptimizationResult with optimal weights
        """
        if constraints is None:
            constraints = PortfolioConstraints()

        assets = list(returns.columns)
        n_assets = len(assets)

        # Calculate expected returns and covariance
        mu = returns.mean().values * 252  # Annualized
        cov = returns.cov().values * 252  # Annualized

        # Optimization bounds
        bounds = constraints.get_bounds(assets)

        # Initial guess (equal weight)
        x0 = np.array([1.0 / n_assets] * n_assets)

        # Constraint: weights sum to 1
        eq_constraints = [{'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}]

        # Add target return constraint if specified
        if target_return is not None or constraints.target_return is not None:
            tr = target_return if target_return is not None else constraints.target_return
            eq_constraints.append({
                'type': 'eq',
                'fun': lambda w, tr=tr: np.dot(w, mu) - tr
            })

        # Objective: minimize variance
        def variance(w):
            return w @ cov @ w

        result = optimize.minimize(
            variance,
            x0,
            method='SLSQP',
            bounds=bounds,
            constraints=eq_constraints
        )

        weights = dict(zip(assets, result.x))
        port_return = float(np.dot(result.x, mu))
        port_vol = float(np.sqrt(result.x @ cov @ result.x))
        sharpe = (port_return - self.risk_free_rate) / port_vol if port_vol > 0 else 0.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.MEAN_VARIANCE,
            metadata={'converged': result.success}
        )

    def efficient_frontier(
        self,
        returns: pd.DataFrame,
        n_points: int = 50,
        constraints: Optional[PortfolioConstraints] = None
    ) -> List[OptimizationResult]:
        """Calculate efficient frontier.

        Args:
            returns: DataFrame of asset returns
            n_points: Number of points on the frontier
            constraints: Portfolio constraints

        Returns:
            List of OptimizationResult points on the frontier
        """
        if constraints is None:
            constraints = PortfolioConstraints()

        mu = returns.mean().values * 252
        min_ret = mu.min()
        max_ret = mu.max()

        target_returns = np.linspace(min_ret, max_ret, n_points)
        frontier = []

        for target in target_returns:
            try:
                result = self.optimize(returns, constraints, target_return=target)
                frontier.append(result)
            except Exception:
                continue

        return frontier


class MinVarianceOptimizer:
    """Minimum variance portfolio optimization."""

    def __init__(self):
        """Initialize optimizer."""
        pass

    def optimize(
        self,
        returns: pd.DataFrame,
        constraints: Optional[PortfolioConstraints] = None
    ) -> OptimizationResult:
        """Find minimum variance portfolio.

        Args:
            returns: DataFrame of asset returns
            constraints: Portfolio constraints

        Returns:
            OptimizationResult with optimal weights
        """
        if constraints is None:
            constraints = PortfolioConstraints()

        assets = list(returns.columns)
        n_assets = len(assets)

        cov = returns.cov().values * 252
        mu = returns.mean().values * 252

        bounds = constraints.get_bounds(assets)
        x0 = np.array([1.0 / n_assets] * n_assets)

        def variance(w):
            return w @ cov @ w

        result = optimize.minimize(
            variance,
            x0,
            method='SLSQP',
            bounds=bounds,
            constraints={'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}
        )

        weights = dict(zip(assets, result.x))
        port_return = float(np.dot(result.x, mu))
        port_vol = float(np.sqrt(result.x @ cov @ result.x))
        sharpe = port_return / port_vol if port_vol > 0 else 0.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.MIN_VARIANCE,
            metadata={'converged': result.success}
        )


class RiskParityOptimizer:
    """Risk parity portfolio optimization."""

    def __init__(self):
        """Initialize optimizer."""
        pass

    def optimize(
        self,
        returns: pd.DataFrame,
        risk_budget: Optional[Dict[str, float]] = None
    ) -> OptimizationResult:
        """Find risk parity portfolio.

        Args:
            returns: DataFrame of asset returns
            risk_budget: Optional risk budget per asset (default: equal)

        Returns:
            OptimizationResult with optimal weights
        """
        assets = list(returns.columns)
        n_assets = len(assets)

        cov = returns.cov().values * 252
        mu = returns.mean().values * 252

        if risk_budget is None:
            budget = np.array([1.0 / n_assets] * n_assets)
        else:
            budget = np.array([risk_budget.get(a, 1.0 / n_assets) for a in assets])
            budget = budget / budget.sum()

        x0 = np.array([1.0 / n_assets] * n_assets)

        def risk_contribution_error(w):
            """Objective: minimize difference from target risk contribution."""
            w = np.maximum(w, 1e-10)  # Avoid division by zero
            port_vol = np.sqrt(w @ cov @ w)
            if port_vol < 1e-10:
                return 1e10

            # Marginal risk contribution
            mrc = cov @ w / port_vol
            # Risk contribution
            rc = w * mrc
            # Total risk
            total_rc = np.sum(rc)
            if total_rc < 1e-10:
                return 1e10

            # Relative risk contribution
            rrc = rc / total_rc
            # Error vs target
            return np.sum((rrc - budget) ** 2)

        result = optimize.minimize(
            risk_contribution_error,
            x0,
            method='SLSQP',
            bounds=[(0.001, 1.0)] * n_assets,
            constraints={'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}
        )

        weights = dict(zip(assets, result.x))
        port_return = float(np.dot(result.x, mu))
        port_vol = float(np.sqrt(result.x @ cov @ result.x))
        sharpe = port_return / port_vol if port_vol > 0 else 0.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.RISK_PARITY,
            metadata={'converged': result.success, 'risk_budget': budget.tolist()}
        )


class BlackLittermanModel:
    """Black-Litterman portfolio optimization model."""

    def __init__(
        self,
        risk_free_rate: float = 0.02,
        tau: float = 0.05
    ):
        """Initialize Black-Litterman model.

        Args:
            risk_free_rate: Annual risk-free rate
            tau: Scalar indicating uncertainty in prior (default 0.05)
        """
        self.risk_free_rate = risk_free_rate
        self.tau = tau

    def calculate_implied_returns(
        self,
        returns: pd.DataFrame,
        market_weights: Dict[str, float],
        risk_aversion: float = 2.5
    ) -> pd.Series:
        """Calculate implied equilibrium returns.

        Args:
            returns: DataFrame of asset returns
            market_weights: Market capitalization weights
            risk_aversion: Risk aversion coefficient

        Returns:
            Series of implied returns
        """
        assets = list(returns.columns)
        cov = returns.cov().values * 252

        w_mkt = np.array([market_weights.get(a, 0.0) for a in assets])
        w_mkt = w_mkt / w_mkt.sum()

        pi = risk_aversion * cov @ w_mkt
        return pd.Series(pi, index=assets)

    def optimize(
        self,
        returns: pd.DataFrame,
        market_weights: Dict[str, float],
        views: Optional[List[Tuple[List[str], float, float]]] = None,
        constraints: Optional[PortfolioConstraints] = None
    ) -> OptimizationResult:
        """Optimize using Black-Litterman model.

        Args:
            returns: DataFrame of asset returns
            market_weights: Market capitalization weights
            views: List of (assets, expected_return, confidence) tuples
            constraints: Portfolio constraints

        Returns:
            OptimizationResult with optimal weights
        """
        if constraints is None:
            constraints = PortfolioConstraints()

        assets = list(returns.columns)
        n_assets = len(assets)
        cov = returns.cov().values * 252

        # Calculate implied equilibrium returns
        pi = self.calculate_implied_returns(returns, market_weights).values

        if views is None or len(views) == 0:
            # No views - use implied returns
            bl_returns = pi
        else:
            # Construct P (pick matrix) and Q (expected returns)
            n_views = len(views)
            P = np.zeros((n_views, n_assets))
            Q = np.zeros(n_views)
            omega_diag = []

            for i, (view_assets, view_return, confidence) in enumerate(views):
                Q[i] = view_return

                # Find asset indices
                for va in view_assets:
                    if va in assets:
                        idx = assets.index(va)
                        P[i, idx] = 1.0 / len(view_assets)

                # Omega diagonal (view uncertainty)
                omega_diag.append((1.0 - confidence) / confidence)

            omega = np.diag(omega_diag)

            # Black-Litterman formula
            tau_cov = self.tau * cov
            inv_tau_cov = np.linalg.inv(tau_cov)
            inv_omega = np.linalg.inv(omega)

            # Posterior covariance
            post_cov = np.linalg.inv(inv_tau_cov + P.T @ inv_omega @ P)

            # Posterior expected returns
            bl_returns = post_cov @ (inv_tau_cov @ pi + P.T @ inv_omega @ Q)

        # Now optimize using the BL returns
        bounds = constraints.get_bounds(assets)
        x0 = np.array([1.0 / n_assets] * n_assets)

        def neg_sharpe(w):
            ret = w @ bl_returns
            vol = np.sqrt(w @ cov @ w)
            if vol < 1e-10:
                return 1e10
            return -(ret - self.risk_free_rate) / vol

        result = optimize.minimize(
            neg_sharpe,
            x0,
            method='SLSQP',
            bounds=bounds,
            constraints={'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}
        )

        weights = dict(zip(assets, result.x))
        port_return = float(np.dot(result.x, bl_returns))
        port_vol = float(np.sqrt(result.x @ cov @ result.x))
        sharpe = (port_return - self.risk_free_rate) / port_vol if port_vol > 0 else 0.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.BLACK_LITTERMAN,
            metadata={
                'converged': result.success,
                'bl_returns': bl_returns.tolist(),
                'implied_returns': pi.tolist()
            }
        )


class HierarchicalRiskParity:
    """Hierarchical Risk Parity (HRP) portfolio optimization."""

    def __init__(self):
        """Initialize HRP optimizer."""
        pass

    def _correlation_to_distance(self, corr: np.ndarray) -> np.ndarray:
        """Convert correlation matrix to distance matrix."""
        return np.sqrt(0.5 * (1 - corr))

    def _get_quasi_diag(self, link: np.ndarray) -> List[int]:
        """Get quasi-diagonal ordering from linkage matrix."""
        link = link.astype(int)
        sort_ix = pd.Series([link[-1, 0], link[-1, 1]])
        num_items = link[-1, 3]

        while sort_ix.max() >= num_items:
            sort_ix.index = range(0, sort_ix.shape[0] * 2, 2)
            df0 = sort_ix[sort_ix >= num_items]
            i = df0.index
            j = df0.values - num_items
            sort_ix[i] = link[j, 0]
            df0 = pd.Series(link[j, 1], index=i + 1)
            sort_ix = pd.concat([sort_ix, df0])
            sort_ix = sort_ix.sort_index()
            sort_ix.index = range(sort_ix.shape[0])

        return sort_ix.tolist()

    def _get_rec_bipart(
        self,
        cov: np.ndarray,
        sort_ix: List[int]
    ) -> np.ndarray:
        """Compute HRP allocation through recursive bisection."""
        w = pd.Series(1.0, index=sort_ix)
        c_items = [sort_ix]

        while len(c_items) > 0:
            c_items = [i[j:k] for i in c_items for j, k in ((0, len(i) // 2), (len(i) // 2, len(i))) if len(i) > 1]

            for i in range(0, len(c_items), 2):
                c_items0 = c_items[i]
                c_items1 = c_items[i + 1]

                # Cluster variance
                c_var0 = self._get_cluster_var(cov, c_items0)
                c_var1 = self._get_cluster_var(cov, c_items1)

                alpha = 1 - c_var0 / (c_var0 + c_var1)
                w[c_items0] *= alpha
                w[c_items1] *= 1 - alpha

        return w.values

    def _get_cluster_var(self, cov: np.ndarray, c_items: List[int]) -> float:
        """Calculate cluster variance."""
        cov_slice = cov[np.ix_(c_items, c_items)]
        w = self._get_ivp(cov_slice)
        c_var = w @ cov_slice @ w
        return c_var

    def _get_ivp(self, cov: np.ndarray) -> np.ndarray:
        """Compute inverse-variance portfolio."""
        ivp = 1.0 / np.diag(cov)
        ivp /= ivp.sum()
        return ivp

    def optimize(self, returns: pd.DataFrame) -> OptimizationResult:
        """Find HRP optimal portfolio.

        Args:
            returns: DataFrame of asset returns

        Returns:
            OptimizationResult with optimal weights
        """
        assets = list(returns.columns)
        n_assets = len(assets)

        cov = returns.cov().values * 252
        corr = returns.corr().values
        mu = returns.mean().values * 252

        # Step 1: Tree clustering
        dist = self._correlation_to_distance(corr)
        dist_condensed = squareform(dist, checks=False)
        link = hierarchy.linkage(dist_condensed, method='single')

        # Step 2: Quasi-diagonalization
        sort_ix = self._get_quasi_diag(link)

        # Step 3: Recursive bisection
        weights_array = self._get_rec_bipart(cov, sort_ix)

        # Map back to asset names
        sorted_assets = [assets[i] for i in sort_ix]
        weights = dict(zip(sorted_assets, weights_array))

        # Normalize
        total = sum(weights.values())
        weights = {k: v / total for k, v in weights.items()}

        # Calculate portfolio metrics
        w = np.array([weights[a] for a in assets])
        port_return = float(np.dot(w, mu))
        port_vol = float(np.sqrt(w @ cov @ w))
        sharpe = port_return / port_vol if port_vol > 0 else 0.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.HRP,
            metadata={'sort_order': sorted_assets}
        )


class MaxDiversificationOptimizer:
    """Maximum diversification portfolio optimization."""

    def __init__(self):
        """Initialize optimizer."""
        pass

    def optimize(
        self,
        returns: pd.DataFrame,
        constraints: Optional[PortfolioConstraints] = None
    ) -> OptimizationResult:
        """Find maximum diversification portfolio.

        Args:
            returns: DataFrame of asset returns
            constraints: Portfolio constraints

        Returns:
            OptimizationResult with optimal weights
        """
        if constraints is None:
            constraints = PortfolioConstraints()

        assets = list(returns.columns)
        n_assets = len(assets)

        cov = returns.cov().values * 252
        mu = returns.mean().values * 252
        std = np.sqrt(np.diag(cov))

        bounds = constraints.get_bounds(assets)
        x0 = np.array([1.0 / n_assets] * n_assets)

        def neg_diversification_ratio(w):
            """Negative diversification ratio to minimize."""
            w = np.maximum(w, 1e-10)
            port_vol = np.sqrt(w @ cov @ w)
            if port_vol < 1e-10:
                return 1e10
            weighted_vol = np.sum(w * std)
            return -weighted_vol / port_vol

        result = optimize.minimize(
            neg_diversification_ratio,
            x0,
            method='SLSQP',
            bounds=bounds,
            constraints={'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}
        )

        weights = dict(zip(assets, result.x))
        port_return = float(np.dot(result.x, mu))
        port_vol = float(np.sqrt(result.x @ cov @ result.x))
        sharpe = port_return / port_vol if port_vol > 0 else 0.0

        # Calculate diversification ratio
        weighted_vol = np.sum(result.x * std)
        div_ratio = weighted_vol / port_vol if port_vol > 0 else 1.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.MAX_DIVERSIFICATION,
            metadata={'converged': result.success, 'diversification_ratio': div_ratio}
        )


class PortfolioConstructor:
    """High-level portfolio construction interface."""

    def __init__(self, risk_free_rate: float = 0.02):
        """Initialize portfolio constructor.

        Args:
            risk_free_rate: Annual risk-free rate
        """
        self.risk_free_rate = risk_free_rate
        self._optimizers = {
            OptimizationMethod.MEAN_VARIANCE: MeanVarianceOptimizer(risk_free_rate),
            OptimizationMethod.MIN_VARIANCE: MinVarianceOptimizer(),
            OptimizationMethod.RISK_PARITY: RiskParityOptimizer(),
            OptimizationMethod.HRP: HierarchicalRiskParity(),
            OptimizationMethod.MAX_DIVERSIFICATION: MaxDiversificationOptimizer(),
        }

    def construct(
        self,
        returns: pd.DataFrame,
        method: OptimizationMethod = OptimizationMethod.MEAN_VARIANCE,
        constraints: Optional[PortfolioConstraints] = None,
        **kwargs
    ) -> OptimizationResult:
        """Construct portfolio using specified method.

        Args:
            returns: DataFrame of asset returns
            method: Optimization method to use
            constraints: Portfolio constraints
            **kwargs: Additional method-specific arguments

        Returns:
            OptimizationResult with optimal weights
        """
        if method == OptimizationMethod.EQUAL_WEIGHT:
            return self._equal_weight(returns)

        if method == OptimizationMethod.BLACK_LITTERMAN:
            market_weights = kwargs.get('market_weights', {})
            views = kwargs.get('views', None)
            bl = BlackLittermanModel(self.risk_free_rate)
            return bl.optimize(returns, market_weights, views, constraints)

        if method == OptimizationMethod.MAX_SHARPE:
            return self._max_sharpe(returns, constraints)

        optimizer = self._optimizers.get(method)
        if optimizer is None:
            raise ValueError(f"Unknown optimization method: {method}")

        if hasattr(optimizer, 'optimize'):
            if method in [OptimizationMethod.MEAN_VARIANCE, OptimizationMethod.MIN_VARIANCE,
                         OptimizationMethod.MAX_DIVERSIFICATION]:
                return optimizer.optimize(returns, constraints)
            elif method == OptimizationMethod.RISK_PARITY:
                risk_budget = kwargs.get('risk_budget', None)
                return optimizer.optimize(returns, risk_budget)
            else:
                return optimizer.optimize(returns)

        raise ValueError(f"Optimizer for {method} not properly configured")

    def _equal_weight(self, returns: pd.DataFrame) -> OptimizationResult:
        """Create equal-weighted portfolio."""
        assets = list(returns.columns)
        n_assets = len(assets)

        weights = {a: 1.0 / n_assets for a in assets}

        cov = returns.cov().values * 252
        mu = returns.mean().values * 252
        w = np.array([1.0 / n_assets] * n_assets)

        port_return = float(np.dot(w, mu))
        port_vol = float(np.sqrt(w @ cov @ w))
        sharpe = (port_return - self.risk_free_rate) / port_vol if port_vol > 0 else 0.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.EQUAL_WEIGHT
        )

    def _max_sharpe(
        self,
        returns: pd.DataFrame,
        constraints: Optional[PortfolioConstraints] = None
    ) -> OptimizationResult:
        """Find maximum Sharpe ratio portfolio."""
        if constraints is None:
            constraints = PortfolioConstraints()

        assets = list(returns.columns)
        n_assets = len(assets)

        cov = returns.cov().values * 252
        mu = returns.mean().values * 252

        bounds = constraints.get_bounds(assets)
        x0 = np.array([1.0 / n_assets] * n_assets)

        def neg_sharpe(w):
            ret = w @ mu
            vol = np.sqrt(w @ cov @ w)
            if vol < 1e-10:
                return 1e10
            return -(ret - self.risk_free_rate) / vol

        result = optimize.minimize(
            neg_sharpe,
            x0,
            method='SLSQP',
            bounds=bounds,
            constraints={'type': 'eq', 'fun': lambda w: np.sum(w) - 1.0}
        )

        weights = dict(zip(assets, result.x))
        port_return = float(np.dot(result.x, mu))
        port_vol = float(np.sqrt(result.x @ cov @ result.x))
        sharpe = (port_return - self.risk_free_rate) / port_vol if port_vol > 0 else 0.0

        return OptimizationResult(
            weights=weights,
            expected_return=port_return,
            volatility=port_vol,
            sharpe_ratio=sharpe,
            method=OptimizationMethod.MAX_SHARPE,
            metadata={'converged': result.success}
        )

    def compare_methods(
        self,
        returns: pd.DataFrame,
        methods: Optional[List[OptimizationMethod]] = None,
        constraints: Optional[PortfolioConstraints] = None
    ) -> Dict[OptimizationMethod, OptimizationResult]:
        """Compare multiple optimization methods.

        Args:
            returns: DataFrame of asset returns
            methods: Methods to compare (default: all)
            constraints: Portfolio constraints

        Returns:
            Dictionary of method -> result
        """
        if methods is None:
            methods = [
                OptimizationMethod.EQUAL_WEIGHT,
                OptimizationMethod.MIN_VARIANCE,
                OptimizationMethod.MEAN_VARIANCE,
                OptimizationMethod.RISK_PARITY,
                OptimizationMethod.HRP,
                OptimizationMethod.MAX_DIVERSIFICATION,
                OptimizationMethod.MAX_SHARPE,
            ]

        results = {}
        for method in methods:
            try:
                results[method] = self.construct(returns, method, constraints)
            except Exception as e:
                logger.error(f"Failed to optimize with {method}: {e}")
                continue

        return results
