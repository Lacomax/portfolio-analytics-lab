"""
Factor Model Implementation
===========================
Multi-factor analysis for portfolio returns and risk attribution.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import pandas as pd
from scipy import stats


class FactorType(Enum):
    """Types of factors for factor models."""
    MARKET = "market"           # Market excess return
    SIZE = "size"               # Small minus Big (SMB)
    VALUE = "value"             # High minus Low (HML)
    MOMENTUM = "momentum"       # Winners minus Losers (WML)
    PROFITABILITY = "profitability"  # Robust minus Weak (RMW)
    INVESTMENT = "investment"   # Conservative minus Aggressive (CMA)
    QUALITY = "quality"         # Quality factor
    VOLATILITY = "volatility"   # Low volatility factor
    LIQUIDITY = "liquidity"     # Liquidity factor
    CUSTOM = "custom"           # User-defined factor


@dataclass
class Factor:
    """Represents a single factor in the model."""
    name: str
    factor_type: FactorType
    returns: pd.Series
    description: str = ""

    @property
    def mean_return(self) -> float:
        """Average factor return."""
        return float(self.returns.mean())

    @property
    def volatility(self) -> float:
        """Factor return volatility."""
        return float(self.returns.std())

    @property
    def sharpe_ratio(self) -> float:
        """Factor Sharpe ratio (assuming 0 risk-free rate)."""
        if self.volatility < 1e-10:
            return 0.0
        return self.mean_return / self.volatility * np.sqrt(252)

    @property
    def t_statistic(self) -> float:
        """T-statistic for factor mean return."""
        if self.volatility == 0 or len(self.returns) == 0:
            return 0.0
        return self.mean_return / (self.volatility / np.sqrt(len(self.returns)))

    def is_significant(self, alpha: float = 0.05) -> bool:
        """Check if factor return is statistically significant."""
        if len(self.returns) < 3:
            return False
        _, p_value = stats.ttest_1samp(self.returns.dropna(), 0)
        return bool(p_value < alpha)


@dataclass
class FactorExposure:
    """Factor exposure (beta) for a portfolio or asset."""
    factor_name: str
    beta: float
    t_statistic: float
    p_value: float
    std_error: float

    @property
    def is_significant(self) -> bool:
        """Check if exposure is statistically significant at 5% level."""
        return self.p_value < 0.05

    def __repr__(self) -> str:
        sig = "*" if self.is_significant else ""
        return f"{self.factor_name}: β={self.beta:.4f}{sig} (t={self.t_statistic:.2f})"


@dataclass
class FactorReturn:
    """Factor return attribution for a single period."""
    date: datetime
    total_return: float
    alpha: float
    factor_contributions: Dict[str, float] = field(default_factory=dict)
    residual: float = 0.0

    @property
    def explained_return(self) -> float:
        """Return explained by factors."""
        return sum(self.factor_contributions.values())

    @property
    def r_squared(self) -> float:
        """Local R-squared for this observation."""
        if self.total_return == 0:
            return 0.0
        explained = self.alpha + self.explained_return
        return 1 - (self.residual ** 2) / (self.total_return ** 2)


class FactorModel:
    """Base class for factor models."""

    def __init__(self, name: str = "FactorModel"):
        """Initialize factor model.

        Args:
            name: Model name for identification
        """
        self.name = name
        self.factors: Dict[str, Factor] = {}
        self.exposures: Dict[str, FactorExposure] = {}
        self.alpha: float = 0.0
        self.alpha_t_stat: float = 0.0
        self.alpha_p_value: float = 1.0
        self.r_squared: float = 0.0
        self.adj_r_squared: float = 0.0
        self.residual_std: float = 0.0
        self._fitted: bool = False

    def add_factor(self, factor: Factor) -> None:
        """Add a factor to the model.

        Args:
            factor: Factor to add
        """
        self.factors[factor.name] = factor
        self._fitted = False

    def remove_factor(self, factor_name: str) -> None:
        """Remove a factor from the model.

        Args:
            factor_name: Name of factor to remove
        """
        if factor_name in self.factors:
            del self.factors[factor_name]
            self._fitted = False

    def fit(self, portfolio_returns: pd.Series) -> 'FactorModel':
        """Fit the factor model to portfolio returns.

        Args:
            portfolio_returns: Time series of portfolio returns

        Returns:
            Self for method chaining
        """
        if not self.factors:
            raise ValueError("No factors added to model")

        # Align all data
        factor_data = pd.DataFrame({
            name: factor.returns for name, factor in self.factors.items()
        })

        # Align portfolio returns with factors
        aligned_data = pd.concat([portfolio_returns, factor_data], axis=1).dropna()
        if len(aligned_data) < 10:
            raise ValueError("Insufficient data for regression (need at least 10 observations)")

        y = aligned_data.iloc[:, 0].values
        X = aligned_data.iloc[:, 1:].values

        # Add constant for alpha
        X_with_const = np.column_stack([np.ones(len(X)), X])

        # OLS regression
        try:
            # Use pseudo-inverse for numerical stability
            coeffs, residuals, rank, s = np.linalg.lstsq(X_with_const, y, rcond=None)
        except np.linalg.LinAlgError:
            raise ValueError("Regression failed - check for multicollinearity")

        # Extract results
        self.alpha = coeffs[0]
        betas = coeffs[1:]

        # Calculate residuals and statistics
        y_pred = X_with_const @ coeffs
        residuals = y - y_pred
        self.residual_std = float(np.std(residuals))

        # R-squared
        ss_res = np.sum(residuals ** 2)
        ss_tot = np.sum((y - np.mean(y)) ** 2)
        self.r_squared = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0

        # Adjusted R-squared
        n = len(y)
        k = len(betas)
        if n - k - 1 > 0:
            self.adj_r_squared = 1 - (1 - self.r_squared) * (n - 1) / (n - k - 1)
        else:
            self.adj_r_squared = self.r_squared

        # Standard errors
        if n - k - 1 > 0:
            mse = ss_res / (n - k - 1)
        else:
            mse = ss_res / max(1, n - 1)

        try:
            var_covar = mse * np.linalg.inv(X_with_const.T @ X_with_const)
            std_errors = np.sqrt(np.diag(var_covar))
        except np.linalg.LinAlgError:
            std_errors = np.ones(len(coeffs)) * np.nan

        # Alpha t-stat and p-value
        if std_errors[0] > 0 and not np.isnan(std_errors[0]):
            self.alpha_t_stat = self.alpha / std_errors[0]
            self.alpha_p_value = 2 * (1 - stats.t.cdf(abs(self.alpha_t_stat), n - k - 1))
        else:
            self.alpha_t_stat = 0.0
            self.alpha_p_value = 1.0

        # Store factor exposures
        self.exposures = {}
        factor_names = list(self.factors.keys())
        for i, name in enumerate(factor_names):
            beta = betas[i]
            std_err = std_errors[i + 1] if i + 1 < len(std_errors) else np.nan

            if std_err > 0 and not np.isnan(std_err):
                t_stat = beta / std_err
                p_value = 2 * (1 - stats.t.cdf(abs(t_stat), n - k - 1))
            else:
                t_stat = 0.0
                p_value = 1.0

            self.exposures[name] = FactorExposure(
                factor_name=name,
                beta=beta,
                t_statistic=t_stat,
                p_value=p_value,
                std_error=std_err if not np.isnan(std_err) else 0.0
            )

        self._fitted = True
        return self

    def predict(self, factor_returns: Optional[pd.DataFrame] = None) -> pd.Series:
        """Predict portfolio returns given factor returns.

        Args:
            factor_returns: DataFrame of factor returns. If None, uses fitted factors.

        Returns:
            Predicted returns series
        """
        if not self._fitted:
            raise ValueError("Model must be fitted before prediction")

        if factor_returns is None:
            factor_returns = pd.DataFrame({
                name: factor.returns for name, factor in self.factors.items()
            })

        predictions = pd.Series(index=factor_returns.index, dtype=float)
        predictions[:] = self.alpha

        for name, exposure in self.exposures.items():
            if name in factor_returns.columns:
                predictions += exposure.beta * factor_returns[name]

        return predictions

    def decompose_returns(self, portfolio_returns: pd.Series) -> List[FactorReturn]:
        """Decompose portfolio returns into factor contributions.

        Args:
            portfolio_returns: Time series of portfolio returns

        Returns:
            List of FactorReturn objects for each period
        """
        if not self._fitted:
            raise ValueError("Model must be fitted before decomposition")

        # Align data
        factor_data = pd.DataFrame({
            name: factor.returns for name, factor in self.factors.items()
        })
        aligned_data = pd.concat([portfolio_returns, factor_data], axis=1).dropna()

        decomposition = []
        for idx in aligned_data.index:
            total_ret = aligned_data.iloc[aligned_data.index.get_loc(idx), 0]

            contributions = {}
            for name, exposure in self.exposures.items():
                factor_ret = aligned_data.loc[idx, name]
                contributions[name] = exposure.beta * factor_ret

            explained = sum(contributions.values())
            residual = total_ret - self.alpha - explained

            decomposition.append(FactorReturn(
                date=idx.to_pydatetime() if hasattr(idx, 'to_pydatetime') else idx,
                total_return=total_ret,
                alpha=self.alpha,
                factor_contributions=contributions,
                residual=residual
            ))

        return decomposition

    def get_factor_contribution_summary(self, portfolio_returns: pd.Series) -> Dict[str, float]:
        """Get summary of factor contributions to total return.

        Args:
            portfolio_returns: Time series of portfolio returns

        Returns:
            Dictionary of average contributions per factor
        """
        decomposition = self.decompose_returns(portfolio_returns)

        summary = {"alpha": self.alpha * len(decomposition)}
        for name in self.exposures.keys():
            summary[name] = sum(d.factor_contributions.get(name, 0) for d in decomposition)
        summary["residual"] = sum(d.residual for d in decomposition)

        return summary


class FamaFrench3Factor(FactorModel):
    """Fama-French 3-factor model (Market, SMB, HML)."""

    def __init__(
        self,
        market_returns: pd.Series,
        smb_returns: pd.Series,
        hml_returns: pd.Series,
        rf_rate: Optional[pd.Series] = None
    ):
        """Initialize Fama-French 3-factor model.

        Args:
            market_returns: Market returns (or excess returns if rf_rate not provided)
            smb_returns: Small minus Big factor returns
            hml_returns: High minus Low factor returns
            rf_rate: Risk-free rate (optional)
        """
        super().__init__(name="Fama-French 3-Factor")

        # Calculate excess market return if rf_rate provided
        if rf_rate is not None:
            aligned = pd.concat([market_returns, rf_rate], axis=1).dropna()
            market_excess = aligned.iloc[:, 0] - aligned.iloc[:, 1]
        else:
            market_excess = market_returns

        self.add_factor(Factor(
            name="MKT",
            factor_type=FactorType.MARKET,
            returns=market_excess,
            description="Market excess return"
        ))

        self.add_factor(Factor(
            name="SMB",
            factor_type=FactorType.SIZE,
            returns=smb_returns,
            description="Small minus Big"
        ))

        self.add_factor(Factor(
            name="HML",
            factor_type=FactorType.VALUE,
            returns=hml_returns,
            description="High minus Low (Book-to-Market)"
        ))


class FamaFrench5Factor(FactorModel):
    """Fama-French 5-factor model (Market, SMB, HML, RMW, CMA)."""

    def __init__(
        self,
        market_returns: pd.Series,
        smb_returns: pd.Series,
        hml_returns: pd.Series,
        rmw_returns: pd.Series,
        cma_returns: pd.Series,
        rf_rate: Optional[pd.Series] = None
    ):
        """Initialize Fama-French 5-factor model.

        Args:
            market_returns: Market returns (or excess returns if rf_rate not provided)
            smb_returns: Small minus Big factor returns
            hml_returns: High minus Low factor returns
            rmw_returns: Robust minus Weak (profitability) factor returns
            cma_returns: Conservative minus Aggressive (investment) factor returns
            rf_rate: Risk-free rate (optional)
        """
        super().__init__(name="Fama-French 5-Factor")

        # Calculate excess market return if rf_rate provided
        if rf_rate is not None:
            aligned = pd.concat([market_returns, rf_rate], axis=1).dropna()
            market_excess = aligned.iloc[:, 0] - aligned.iloc[:, 1]
        else:
            market_excess = market_returns

        self.add_factor(Factor(
            name="MKT",
            factor_type=FactorType.MARKET,
            returns=market_excess,
            description="Market excess return"
        ))

        self.add_factor(Factor(
            name="SMB",
            factor_type=FactorType.SIZE,
            returns=smb_returns,
            description="Small minus Big"
        ))

        self.add_factor(Factor(
            name="HML",
            factor_type=FactorType.VALUE,
            returns=hml_returns,
            description="High minus Low (Book-to-Market)"
        ))

        self.add_factor(Factor(
            name="RMW",
            factor_type=FactorType.PROFITABILITY,
            returns=rmw_returns,
            description="Robust minus Weak (Profitability)"
        ))

        self.add_factor(Factor(
            name="CMA",
            factor_type=FactorType.INVESTMENT,
            returns=cma_returns,
            description="Conservative minus Aggressive (Investment)"
        ))


class CustomFactorModel(FactorModel):
    """Custom factor model with user-defined factors."""

    def __init__(self, name: str = "Custom Factor Model"):
        """Initialize custom factor model.

        Args:
            name: Model name
        """
        super().__init__(name=name)

    def add_custom_factor(
        self,
        name: str,
        returns: pd.Series,
        description: str = "",
        factor_type: FactorType = FactorType.CUSTOM
    ) -> None:
        """Add a custom factor to the model.

        Args:
            name: Factor name
            returns: Factor returns series
            description: Factor description
            factor_type: Type of factor
        """
        self.add_factor(Factor(
            name=name,
            factor_type=factor_type,
            returns=returns,
            description=description
        ))

    @classmethod
    def from_dataframe(
        cls,
        factor_data: pd.DataFrame,
        name: str = "Custom Factor Model"
    ) -> 'CustomFactorModel':
        """Create a custom factor model from a DataFrame.

        Args:
            factor_data: DataFrame with factor returns (columns are factors)
            name: Model name

        Returns:
            CustomFactorModel instance
        """
        model = cls(name=name)
        for col in factor_data.columns:
            model.add_custom_factor(
                name=col,
                returns=factor_data[col],
                description=f"Factor: {col}"
            )
        return model


@dataclass
class FactorRiskAttribution:
    """Risk attribution analysis using factor model."""

    model: FactorModel
    portfolio_returns: pd.Series

    def __post_init__(self):
        """Validate inputs."""
        if not self.model._fitted:
            raise ValueError("Factor model must be fitted before risk attribution")

    @property
    def total_variance(self) -> float:
        """Total portfolio variance."""
        return float(self.portfolio_returns.var())

    @property
    def systematic_variance(self) -> float:
        """Variance explained by factors."""
        factor_data = pd.DataFrame({
            name: factor.returns for name, factor in self.model.factors.items()
        })
        aligned = pd.concat([self.portfolio_returns, factor_data], axis=1).dropna()

        if len(aligned) < 2:
            return 0.0

        # Calculate factor covariance matrix
        factor_cov = aligned.iloc[:, 1:].cov()

        # Get beta vector
        betas = np.array([self.model.exposures[name].beta
                         for name in factor_cov.columns])

        # Systematic variance = beta' * Cov * beta
        systematic_var = betas @ factor_cov.values @ betas
        return float(systematic_var)

    @property
    def idiosyncratic_variance(self) -> float:
        """Residual variance not explained by factors."""
        return max(0.0, self.total_variance - self.systematic_variance)

    @property
    def systematic_risk_pct(self) -> float:
        """Percentage of risk from systematic factors."""
        if self.total_variance == 0:
            return 0.0
        return self.systematic_variance / self.total_variance * 100

    @property
    def idiosyncratic_risk_pct(self) -> float:
        """Percentage of idiosyncratic risk."""
        return 100 - self.systematic_risk_pct

    def get_factor_risk_contributions(self) -> Dict[str, float]:
        """Get each factor's contribution to total risk.

        Returns:
            Dictionary of factor name to risk contribution percentage
        """
        factor_data = pd.DataFrame({
            name: factor.returns for name, factor in self.model.factors.items()
        })
        aligned = pd.concat([self.portfolio_returns, factor_data], axis=1).dropna()

        if len(aligned) < 2:
            return {name: 0.0 for name in self.model.factors.keys()}

        factor_cov = aligned.iloc[:, 1:].cov()
        total_var = self.total_variance

        if total_var == 0:
            return {name: 0.0 for name in self.model.factors.keys()}

        contributions = {}
        factor_names = list(factor_cov.columns)

        for i, name in enumerate(factor_names):
            beta_i = self.model.exposures[name].beta

            # Marginal contribution = beta_i * sum(beta_j * cov_ij)
            marginal = 0.0
            for j, other_name in enumerate(factor_names):
                beta_j = self.model.exposures[other_name].beta
                cov_ij = factor_cov.iloc[i, j]
                marginal += beta_j * cov_ij

            contribution = beta_i * marginal / total_var * 100
            contributions[name] = contribution

        return contributions

    def get_tracking_error(self, benchmark_returns: pd.Series) -> float:
        """Calculate tracking error vs benchmark.

        Args:
            benchmark_returns: Benchmark return series

        Returns:
            Annualized tracking error
        """
        aligned = pd.concat([self.portfolio_returns, benchmark_returns], axis=1).dropna()
        if len(aligned) < 2:
            return 0.0

        tracking_diff = aligned.iloc[:, 0] - aligned.iloc[:, 1]
        return float(tracking_diff.std() * np.sqrt(252))

    def get_information_ratio(self, benchmark_returns: pd.Series) -> float:
        """Calculate information ratio vs benchmark.

        Args:
            benchmark_returns: Benchmark return series

        Returns:
            Information ratio
        """
        aligned = pd.concat([self.portfolio_returns, benchmark_returns], axis=1).dropna()
        if len(aligned) < 2:
            return 0.0

        tracking_diff = aligned.iloc[:, 0] - aligned.iloc[:, 1]
        te = tracking_diff.std()

        if te == 0:
            return 0.0

        excess_return = tracking_diff.mean() * 252
        tracking_error = te * np.sqrt(252)

        return excess_return / tracking_error


class FactorPortfolioOptimizer:
    """Optimize portfolio based on factor exposures."""

    def __init__(self, model: FactorModel):
        """Initialize optimizer.

        Args:
            model: Fitted factor model
        """
        if not model._fitted:
            raise ValueError("Factor model must be fitted")
        self.model = model

    def target_exposure(
        self,
        target_betas: Dict[str, float],
        asset_returns: pd.DataFrame
    ) -> Dict[str, float]:
        """Find weights to achieve target factor exposures.

        Args:
            target_betas: Target beta for each factor
            asset_returns: DataFrame of asset returns

        Returns:
            Dictionary of asset weights
        """
        # Fit factor model to each asset
        asset_betas = {}
        for col in asset_returns.columns:
            asset_model = FactorModel(name=col)
            for factor in self.model.factors.values():
                asset_model.add_factor(factor)

            try:
                asset_model.fit(asset_returns[col])
                asset_betas[col] = {
                    name: exp.beta for name, exp in asset_model.exposures.items()
                }
            except ValueError:
                continue

        if not asset_betas:
            return {}

        # Build exposure matrix
        assets = list(asset_betas.keys())
        factors = list(target_betas.keys())

        B = np.array([
            [asset_betas[a].get(f, 0) for a in assets]
            for f in factors
        ])

        target = np.array([target_betas[f] for f in factors])

        # Solve for weights (minimum norm solution)
        try:
            weights = np.linalg.lstsq(B.T, target, rcond=None)[0]
            # Normalize to sum to 1
            weights = weights / np.sum(np.abs(weights))
        except np.linalg.LinAlgError:
            return {}

        return dict(zip(assets, weights))

    def minimize_factor_exposure(
        self,
        factor_name: str,
        asset_returns: pd.DataFrame,
        constraints: Optional[Dict[str, Tuple[float, float]]] = None
    ) -> Dict[str, float]:
        """Find weights to minimize exposure to a specific factor.

        Args:
            factor_name: Factor to minimize
            asset_returns: DataFrame of asset returns
            constraints: Min/max weight constraints per asset

        Returns:
            Dictionary of asset weights
        """
        if factor_name not in self.model.factors:
            raise ValueError(f"Factor {factor_name} not in model")

        # Get factor betas for each asset
        asset_betas = []
        assets = []

        for col in asset_returns.columns:
            asset_model = FactorModel(name=col)
            for factor in self.model.factors.values():
                asset_model.add_factor(factor)

            try:
                asset_model.fit(asset_returns[col])
                assets.append(col)
                asset_betas.append(asset_model.exposures[factor_name].beta)
            except (ValueError, KeyError):
                continue

        if not assets:
            return {}

        betas = np.array(asset_betas)

        # Simple approach: weight inversely to absolute beta
        abs_betas = np.abs(betas) + 0.01  # Avoid division by zero
        weights = 1 / abs_betas
        weights = weights / np.sum(weights)

        # Apply constraints
        if constraints:
            for i, asset in enumerate(assets):
                if asset in constraints:
                    min_w, max_w = constraints[asset]
                    weights[i] = np.clip(weights[i], min_w, max_w)
            weights = weights / np.sum(weights)

        return dict(zip(assets, weights))

    def factor_neutral_portfolio(
        self,
        asset_returns: pd.DataFrame,
        factors_to_neutralize: Optional[List[str]] = None
    ) -> Dict[str, float]:
        """Create a portfolio with zero exposure to specified factors.

        Args:
            asset_returns: DataFrame of asset returns
            factors_to_neutralize: Factors to neutralize (default: all)

        Returns:
            Dictionary of asset weights
        """
        if factors_to_neutralize is None:
            factors_to_neutralize = list(self.model.factors.keys())

        target_betas = {f: 0.0 for f in factors_to_neutralize}
        return self.target_exposure(target_betas, asset_returns)


@dataclass
class FactorReport:
    """Comprehensive factor analysis report."""

    model: FactorModel
    portfolio_returns: pd.Series
    benchmark_returns: Optional[pd.Series] = None

    def generate(self) -> Dict[str, Any]:
        """Generate comprehensive factor report.

        Returns:
            Dictionary containing all analysis results
        """
        if not self.model._fitted:
            self.model.fit(self.portfolio_returns)

        report = {
            "model_name": self.model.name,
            "analysis_period": {
                "start": self.portfolio_returns.index.min().isoformat() if hasattr(self.portfolio_returns.index.min(), 'isoformat') else str(self.portfolio_returns.index.min()),
                "end": self.portfolio_returns.index.max().isoformat() if hasattr(self.portfolio_returns.index.max(), 'isoformat') else str(self.portfolio_returns.index.max()),
                "observations": len(self.portfolio_returns)
            },
            "model_statistics": {
                "r_squared": self.model.r_squared,
                "adj_r_squared": self.model.adj_r_squared,
                "alpha": self.model.alpha,
                "alpha_annualized": self.model.alpha * 252,
                "alpha_t_statistic": self.model.alpha_t_stat,
                "alpha_p_value": self.model.alpha_p_value,
                "alpha_significant": self.model.alpha_p_value < 0.05,
                "residual_std": self.model.residual_std
            },
            "factor_exposures": {},
            "factor_statistics": {}
        }

        # Factor exposures
        for name, exposure in self.model.exposures.items():
            report["factor_exposures"][name] = {
                "beta": exposure.beta,
                "t_statistic": exposure.t_statistic,
                "p_value": exposure.p_value,
                "significant": exposure.is_significant
            }

        # Factor statistics
        for name, factor in self.model.factors.items():
            report["factor_statistics"][name] = {
                "mean_return": factor.mean_return,
                "volatility": factor.volatility,
                "sharpe_ratio": factor.sharpe_ratio,
                "t_statistic": factor.t_statistic,
                "significant": factor.is_significant()
            }

        # Risk attribution
        try:
            risk_attrib = FactorRiskAttribution(self.model, self.portfolio_returns)
            report["risk_attribution"] = {
                "total_variance": risk_attrib.total_variance,
                "systematic_variance": risk_attrib.systematic_variance,
                "idiosyncratic_variance": risk_attrib.idiosyncratic_variance,
                "systematic_risk_pct": risk_attrib.systematic_risk_pct,
                "idiosyncratic_risk_pct": risk_attrib.idiosyncratic_risk_pct,
                "factor_contributions": risk_attrib.get_factor_risk_contributions()
            }

            if self.benchmark_returns is not None:
                report["risk_attribution"]["tracking_error"] = risk_attrib.get_tracking_error(self.benchmark_returns)
                report["risk_attribution"]["information_ratio"] = risk_attrib.get_information_ratio(self.benchmark_returns)
        except Exception:
            report["risk_attribution"] = None

        # Return contribution summary
        try:
            contributions = self.model.get_factor_contribution_summary(self.portfolio_returns)
            report["return_contributions"] = contributions
        except Exception:
            report["return_contributions"] = None

        return report

    def get_summary_text(self) -> str:
        """Generate human-readable summary text.

        Returns:
            Summary text string
        """
        report = self.generate()

        lines = [
            f"=== {report['model_name']} Analysis ===",
            f"Period: {report['analysis_period']['start']} to {report['analysis_period']['end']}",
            f"Observations: {report['analysis_period']['observations']}",
            "",
            "Model Fit:",
            f"  R-squared: {report['model_statistics']['r_squared']:.4f}",
            f"  Adjusted R-squared: {report['model_statistics']['adj_r_squared']:.4f}",
            "",
            "Alpha Analysis:",
            f"  Alpha (daily): {report['model_statistics']['alpha']:.6f}",
            f"  Alpha (annualized): {report['model_statistics']['alpha_annualized']:.4f}",
            f"  T-statistic: {report['model_statistics']['alpha_t_statistic']:.2f}",
            f"  P-value: {report['model_statistics']['alpha_p_value']:.4f}",
            f"  Significant: {'Yes' if report['model_statistics']['alpha_significant'] else 'No'}",
            "",
            "Factor Exposures:"
        ]

        for name, exp in report['factor_exposures'].items():
            sig_marker = "*" if exp['significant'] else ""
            lines.append(f"  {name}: β={exp['beta']:.4f}{sig_marker} (t={exp['t_statistic']:.2f})")

        if report.get('risk_attribution'):
            lines.extend([
                "",
                "Risk Attribution:",
                f"  Systematic Risk: {report['risk_attribution']['systematic_risk_pct']:.1f}%",
                f"  Idiosyncratic Risk: {report['risk_attribution']['idiosyncratic_risk_pct']:.1f}%"
            ])

            if 'tracking_error' in report['risk_attribution']:
                lines.append(f"  Tracking Error: {report['risk_attribution']['tracking_error']:.4f}")
            if 'information_ratio' in report['risk_attribution']:
                lines.append(f"  Information Ratio: {report['risk_attribution']['information_ratio']:.4f}")

        return "\n".join(lines)
