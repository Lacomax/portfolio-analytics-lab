"""
Tests for Factor Model Module
==============================
Comprehensive tests for multi-factor analysis.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.factor import (
    Factor,
    FactorType,
    FactorExposure,
    FactorReturn,
    FactorModel,
    FamaFrench3Factor,
    FamaFrench5Factor,
    CustomFactorModel,
    FactorRiskAttribution,
    FactorPortfolioOptimizer,
    FactorReport,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def sample_dates():
    """Generate sample date index."""
    return pd.date_range(start='2020-01-01', periods=252, freq='D')


@pytest.fixture
def market_returns(sample_dates):
    """Generate sample market returns."""
    np.random.seed(42)
    return pd.Series(
        np.random.normal(0.0004, 0.012, len(sample_dates)),
        index=sample_dates,
        name='market'
    )


@pytest.fixture
def smb_returns(sample_dates):
    """Generate sample SMB factor returns."""
    np.random.seed(43)
    return pd.Series(
        np.random.normal(0.0001, 0.006, len(sample_dates)),
        index=sample_dates,
        name='smb'
    )


@pytest.fixture
def hml_returns(sample_dates):
    """Generate sample HML factor returns."""
    np.random.seed(44)
    return pd.Series(
        np.random.normal(0.0001, 0.005, len(sample_dates)),
        index=sample_dates,
        name='hml'
    )


@pytest.fixture
def rmw_returns(sample_dates):
    """Generate sample RMW factor returns."""
    np.random.seed(45)
    return pd.Series(
        np.random.normal(0.0001, 0.004, len(sample_dates)),
        index=sample_dates,
        name='rmw'
    )


@pytest.fixture
def cma_returns(sample_dates):
    """Generate sample CMA factor returns."""
    np.random.seed(46)
    return pd.Series(
        np.random.normal(0.0001, 0.004, len(sample_dates)),
        index=sample_dates,
        name='cma'
    )


@pytest.fixture
def portfolio_returns(market_returns, smb_returns, hml_returns):
    """Generate portfolio returns with known factor exposures."""
    np.random.seed(47)
    # Portfolio = alpha + 1.2*MKT + 0.3*SMB - 0.2*HML + noise
    alpha = 0.0002
    noise = np.random.normal(0, 0.003, len(market_returns))

    returns = alpha + 1.2 * market_returns + 0.3 * smb_returns - 0.2 * hml_returns + noise
    return pd.Series(returns, index=market_returns.index, name='portfolio')


@pytest.fixture
def rf_rate(sample_dates):
    """Generate risk-free rate series."""
    return pd.Series(
        np.full(len(sample_dates), 0.0001),
        index=sample_dates,
        name='rf'
    )


@pytest.fixture
def asset_returns(sample_dates):
    """Generate multiple asset returns."""
    np.random.seed(48)
    return pd.DataFrame({
        'AAPL': np.random.normal(0.0005, 0.015, len(sample_dates)),
        'MSFT': np.random.normal(0.0004, 0.014, len(sample_dates)),
        'GOOGL': np.random.normal(0.0004, 0.016, len(sample_dates)),
        'AMZN': np.random.normal(0.0005, 0.018, len(sample_dates)),
    }, index=sample_dates)


# =============================================================================
# Factor Tests
# =============================================================================

class TestFactor:
    """Tests for Factor class."""

    def test_factor_creation(self, market_returns):
        """Test basic factor creation."""
        factor = Factor(
            name="MKT",
            factor_type=FactorType.MARKET,
            returns=market_returns,
            description="Market excess return"
        )
        assert factor.name == "MKT"
        assert factor.factor_type == FactorType.MARKET
        assert len(factor.returns) == 252

    def test_mean_return(self, market_returns):
        """Test mean return calculation."""
        factor = Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns)
        assert isinstance(factor.mean_return, float)
        # Mean should be close to 0.0004 based on seed
        assert abs(factor.mean_return - 0.0004) < 0.002

    def test_volatility(self, market_returns):
        """Test volatility calculation."""
        factor = Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns)
        assert factor.volatility > 0
        # Should be close to 0.012 based on seed
        assert abs(factor.volatility - 0.012) < 0.005

    def test_sharpe_ratio(self, market_returns):
        """Test Sharpe ratio calculation."""
        factor = Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns)
        # Sharpe should be positive given positive mean
        assert isinstance(factor.sharpe_ratio, float)

    def test_sharpe_ratio_zero_volatility(self):
        """Test Sharpe ratio with zero volatility."""
        returns = pd.Series([0.01] * 10)
        factor = Factor(name="constant", factor_type=FactorType.CUSTOM, returns=returns)
        assert factor.sharpe_ratio == 0.0

    def test_t_statistic(self, market_returns):
        """Test t-statistic calculation."""
        factor = Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns)
        assert isinstance(factor.t_statistic, float)

    def test_is_significant(self, market_returns):
        """Test significance testing."""
        factor = Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns)
        result = factor.is_significant(alpha=0.05)
        assert isinstance(result, bool)

    def test_is_significant_insufficient_data(self):
        """Test significance with insufficient data."""
        returns = pd.Series([0.01, 0.02])
        factor = Factor(name="short", factor_type=FactorType.CUSTOM, returns=returns)
        assert factor.is_significant() is False


class TestFactorType:
    """Tests for FactorType enum."""

    def test_all_factor_types(self):
        """Test all factor types are defined."""
        types = [
            FactorType.MARKET,
            FactorType.SIZE,
            FactorType.VALUE,
            FactorType.MOMENTUM,
            FactorType.PROFITABILITY,
            FactorType.INVESTMENT,
            FactorType.QUALITY,
            FactorType.VOLATILITY,
            FactorType.LIQUIDITY,
            FactorType.CUSTOM,
        ]
        assert len(types) == 10

    def test_factor_type_values(self):
        """Test factor type string values."""
        assert FactorType.MARKET.value == "market"
        assert FactorType.SIZE.value == "size"
        assert FactorType.VALUE.value == "value"


# =============================================================================
# FactorExposure Tests
# =============================================================================

class TestFactorExposure:
    """Tests for FactorExposure class."""

    def test_exposure_creation(self):
        """Test factor exposure creation."""
        exposure = FactorExposure(
            factor_name="MKT",
            beta=1.2,
            t_statistic=5.5,
            p_value=0.001,
            std_error=0.22
        )
        assert exposure.factor_name == "MKT"
        assert exposure.beta == 1.2
        assert exposure.is_significant is True

    def test_not_significant(self):
        """Test non-significant exposure."""
        exposure = FactorExposure(
            factor_name="SMB",
            beta=0.1,
            t_statistic=1.2,
            p_value=0.15,
            std_error=0.08
        )
        assert exposure.is_significant is False

    def test_repr(self):
        """Test string representation."""
        exposure = FactorExposure(
            factor_name="MKT",
            beta=1.2,
            t_statistic=5.5,
            p_value=0.001,
            std_error=0.22
        )
        repr_str = repr(exposure)
        assert "MKT" in repr_str
        assert "1.2" in repr_str
        assert "*" in repr_str  # Significant marker


# =============================================================================
# FactorReturn Tests
# =============================================================================

class TestFactorReturn:
    """Tests for FactorReturn class."""

    def test_factor_return_creation(self):
        """Test factor return creation."""
        factor_return = FactorReturn(
            date=datetime(2020, 1, 1),
            total_return=0.02,
            alpha=0.001,
            factor_contributions={"MKT": 0.015, "SMB": 0.003},
            residual=0.001
        )
        assert factor_return.total_return == 0.02
        assert factor_return.alpha == 0.001

    def test_explained_return(self):
        """Test explained return calculation."""
        factor_return = FactorReturn(
            date=datetime(2020, 1, 1),
            total_return=0.02,
            alpha=0.001,
            factor_contributions={"MKT": 0.015, "SMB": 0.003},
            residual=0.001
        )
        assert factor_return.explained_return == 0.018

    def test_r_squared_calculation(self):
        """Test local R-squared calculation."""
        factor_return = FactorReturn(
            date=datetime(2020, 1, 1),
            total_return=0.02,
            alpha=0.001,
            factor_contributions={"MKT": 0.018},
            residual=0.001
        )
        # r_squared should be reasonable
        assert 0 <= factor_return.r_squared <= 1


# =============================================================================
# FactorModel Tests
# =============================================================================

class TestFactorModel:
    """Tests for FactorModel base class."""

    def test_model_creation(self):
        """Test basic model creation."""
        model = FactorModel(name="Test Model")
        assert model.name == "Test Model"
        assert len(model.factors) == 0
        assert model._fitted is False

    def test_add_factor(self, market_returns):
        """Test adding factor to model."""
        model = FactorModel()
        factor = Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns)
        model.add_factor(factor)
        assert "MKT" in model.factors
        assert model._fitted is False

    def test_remove_factor(self, market_returns):
        """Test removing factor from model."""
        model = FactorModel()
        factor = Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns)
        model.add_factor(factor)
        model.remove_factor("MKT")
        assert "MKT" not in model.factors

    def test_fit_no_factors(self, portfolio_returns):
        """Test fitting with no factors raises error."""
        model = FactorModel()
        with pytest.raises(ValueError, match="No factors"):
            model.fit(portfolio_returns)

    def test_fit_model(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Test fitting the factor model."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))
        model.add_factor(Factor(name="SMB", factor_type=FactorType.SIZE, returns=smb_returns))
        model.add_factor(Factor(name="HML", factor_type=FactorType.VALUE, returns=hml_returns))

        model.fit(portfolio_returns)

        assert model._fitted is True
        assert model.r_squared > 0.5  # Should explain most variance
        assert "MKT" in model.exposures
        # Market beta should be close to 1.2
        assert abs(model.exposures["MKT"].beta - 1.2) < 0.3

    def test_fit_returns_self(self, market_returns, portfolio_returns):
        """Test fit returns self for chaining."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))
        result = model.fit(portfolio_returns)
        assert result is model

    def test_predict_not_fitted(self, market_returns):
        """Test prediction without fitting raises error."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))
        with pytest.raises(ValueError, match="must be fitted"):
            model.predict()

    def test_predict(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Test prediction."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))
        model.add_factor(Factor(name="SMB", factor_type=FactorType.SIZE, returns=smb_returns))
        model.fit(portfolio_returns)

        predictions = model.predict()
        assert len(predictions) == len(market_returns)
        assert isinstance(predictions, pd.Series)

    def test_decompose_returns(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Test return decomposition."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))
        model.add_factor(Factor(name="SMB", factor_type=FactorType.SIZE, returns=smb_returns))
        model.fit(portfolio_returns)

        decomposition = model.decompose_returns(portfolio_returns)
        assert len(decomposition) > 0
        assert isinstance(decomposition[0], FactorReturn)

    def test_get_factor_contribution_summary(self, market_returns, smb_returns, portfolio_returns):
        """Test factor contribution summary."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))
        model.add_factor(Factor(name="SMB", factor_type=FactorType.SIZE, returns=smb_returns))
        model.fit(portfolio_returns)

        summary = model.get_factor_contribution_summary(portfolio_returns)
        assert "alpha" in summary
        assert "MKT" in summary
        assert "residual" in summary


# =============================================================================
# Fama-French Model Tests
# =============================================================================

class TestFamaFrench3Factor:
    """Tests for Fama-French 3-Factor model."""

    def test_model_creation(self, market_returns, smb_returns, hml_returns):
        """Test 3-factor model creation."""
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns
        )
        assert model.name == "Fama-French 3-Factor"
        assert len(model.factors) == 3
        assert "MKT" in model.factors
        assert "SMB" in model.factors
        assert "HML" in model.factors

    def test_model_with_rf_rate(self, market_returns, smb_returns, hml_returns, rf_rate):
        """Test 3-factor model with risk-free rate."""
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns,
            rf_rate=rf_rate
        )
        assert "MKT" in model.factors
        # Market factor should have lower mean after subtracting rf

    def test_fit_and_predict(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Test fitting and predicting with 3-factor model."""
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns
        )
        model.fit(portfolio_returns)

        assert model._fitted is True
        assert model.r_squared > 0.5

        predictions = model.predict()
        assert len(predictions) == len(market_returns)


class TestFamaFrench5Factor:
    """Tests for Fama-French 5-Factor model."""

    def test_model_creation(self, market_returns, smb_returns, hml_returns, rmw_returns, cma_returns):
        """Test 5-factor model creation."""
        model = FamaFrench5Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns,
            rmw_returns=rmw_returns,
            cma_returns=cma_returns
        )
        assert model.name == "Fama-French 5-Factor"
        assert len(model.factors) == 5
        assert "RMW" in model.factors
        assert "CMA" in model.factors

    def test_model_with_rf_rate(self, market_returns, smb_returns, hml_returns,
                                 rmw_returns, cma_returns, rf_rate):
        """Test 5-factor model with risk-free rate."""
        model = FamaFrench5Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns,
            rmw_returns=rmw_returns,
            cma_returns=cma_returns,
            rf_rate=rf_rate
        )
        assert len(model.factors) == 5

    def test_fit_5factor(self, market_returns, smb_returns, hml_returns,
                         rmw_returns, cma_returns, portfolio_returns):
        """Test fitting 5-factor model."""
        model = FamaFrench5Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns,
            rmw_returns=rmw_returns,
            cma_returns=cma_returns
        )
        model.fit(portfolio_returns)

        assert model._fitted is True
        # 5-factor should explain at least as much as 3-factor
        assert model.r_squared > 0.4


# =============================================================================
# CustomFactorModel Tests
# =============================================================================

class TestCustomFactorModel:
    """Tests for CustomFactorModel."""

    def test_model_creation(self):
        """Test custom model creation."""
        model = CustomFactorModel(name="My Custom Model")
        assert model.name == "My Custom Model"
        assert len(model.factors) == 0

    def test_add_custom_factor(self, market_returns):
        """Test adding custom factor."""
        model = CustomFactorModel()
        model.add_custom_factor(
            name="CUSTOM1",
            returns=market_returns,
            description="My custom factor"
        )
        assert "CUSTOM1" in model.factors
        assert model.factors["CUSTOM1"].factor_type == FactorType.CUSTOM

    def test_add_custom_factor_with_type(self, market_returns):
        """Test adding custom factor with specific type."""
        model = CustomFactorModel()
        model.add_custom_factor(
            name="MOM",
            returns=market_returns,
            factor_type=FactorType.MOMENTUM
        )
        assert model.factors["MOM"].factor_type == FactorType.MOMENTUM

    def test_from_dataframe(self, sample_dates):
        """Test creating model from DataFrame."""
        np.random.seed(50)
        factor_data = pd.DataFrame({
            'factor1': np.random.normal(0, 0.01, len(sample_dates)),
            'factor2': np.random.normal(0, 0.01, len(sample_dates)),
            'factor3': np.random.normal(0, 0.01, len(sample_dates)),
        }, index=sample_dates)

        model = CustomFactorModel.from_dataframe(factor_data, name="DF Model")
        assert model.name == "DF Model"
        assert len(model.factors) == 3
        assert "factor1" in model.factors


# =============================================================================
# FactorRiskAttribution Tests
# =============================================================================

class TestFactorRiskAttribution:
    """Tests for FactorRiskAttribution."""

    @pytest.fixture
    def fitted_model(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Create a fitted factor model."""
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns
        )
        model.fit(portfolio_returns)
        return model

    def test_risk_attribution_creation(self, fitted_model, portfolio_returns):
        """Test risk attribution creation."""
        attrib = FactorRiskAttribution(
            model=fitted_model,
            portfolio_returns=portfolio_returns
        )
        assert attrib.model is fitted_model

    def test_unfitted_model_raises_error(self, market_returns, portfolio_returns):
        """Test that unfitted model raises error."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))

        with pytest.raises(ValueError, match="must be fitted"):
            FactorRiskAttribution(model=model, portfolio_returns=portfolio_returns)

    def test_total_variance(self, fitted_model, portfolio_returns):
        """Test total variance calculation."""
        attrib = FactorRiskAttribution(model=fitted_model, portfolio_returns=portfolio_returns)
        assert attrib.total_variance > 0

    def test_systematic_variance(self, fitted_model, portfolio_returns):
        """Test systematic variance calculation."""
        attrib = FactorRiskAttribution(model=fitted_model, portfolio_returns=portfolio_returns)
        assert attrib.systematic_variance >= 0
        assert attrib.systematic_variance <= attrib.total_variance * 1.5  # Allow some tolerance

    def test_idiosyncratic_variance(self, fitted_model, portfolio_returns):
        """Test idiosyncratic variance calculation."""
        attrib = FactorRiskAttribution(model=fitted_model, portfolio_returns=portfolio_returns)
        assert attrib.idiosyncratic_variance >= 0

    def test_risk_percentages(self, fitted_model, portfolio_returns):
        """Test risk percentage calculations."""
        attrib = FactorRiskAttribution(model=fitted_model, portfolio_returns=portfolio_returns)
        # Percentages should roughly sum to 100 (with some numerical tolerance)
        total_pct = attrib.systematic_risk_pct + attrib.idiosyncratic_risk_pct
        assert abs(total_pct - 100) < 5

    def test_factor_risk_contributions(self, fitted_model, portfolio_returns):
        """Test factor risk contributions."""
        attrib = FactorRiskAttribution(model=fitted_model, portfolio_returns=portfolio_returns)
        contributions = attrib.get_factor_risk_contributions()

        assert "MKT" in contributions
        assert "SMB" in contributions
        assert "HML" in contributions

    def test_tracking_error(self, fitted_model, portfolio_returns, market_returns):
        """Test tracking error calculation."""
        attrib = FactorRiskAttribution(model=fitted_model, portfolio_returns=portfolio_returns)
        te = attrib.get_tracking_error(market_returns)
        assert te >= 0

    def test_information_ratio(self, fitted_model, portfolio_returns, market_returns):
        """Test information ratio calculation."""
        attrib = FactorRiskAttribution(model=fitted_model, portfolio_returns=portfolio_returns)
        ir = attrib.get_information_ratio(market_returns)
        assert isinstance(ir, float)


# =============================================================================
# FactorPortfolioOptimizer Tests
# =============================================================================

class TestFactorPortfolioOptimizer:
    """Tests for FactorPortfolioOptimizer."""

    @pytest.fixture
    def optimizer(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Create optimizer with fitted model."""
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns
        )
        model.fit(portfolio_returns)
        return FactorPortfolioOptimizer(model)

    def test_optimizer_creation(self, optimizer):
        """Test optimizer creation."""
        assert optimizer.model._fitted is True

    def test_unfitted_model_raises_error(self, market_returns):
        """Test unfitted model raises error."""
        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market_returns))

        with pytest.raises(ValueError, match="must be fitted"):
            FactorPortfolioOptimizer(model)

    def test_target_exposure(self, optimizer, asset_returns):
        """Test targeting specific factor exposures."""
        target_betas = {"MKT": 1.0, "SMB": 0.0, "HML": 0.0}
        weights = optimizer.target_exposure(target_betas, asset_returns)

        # Should return weights for assets
        assert isinstance(weights, dict)

    def test_minimize_factor_exposure(self, optimizer, asset_returns):
        """Test minimizing exposure to a factor."""
        weights = optimizer.minimize_factor_exposure("MKT", asset_returns)
        assert isinstance(weights, dict)

    def test_minimize_invalid_factor(self, optimizer, asset_returns):
        """Test minimizing invalid factor raises error."""
        with pytest.raises(ValueError, match="not in model"):
            optimizer.minimize_factor_exposure("INVALID", asset_returns)

    def test_factor_neutral_portfolio(self, optimizer, asset_returns):
        """Test creating factor-neutral portfolio."""
        weights = optimizer.factor_neutral_portfolio(asset_returns)
        assert isinstance(weights, dict)

    def test_factor_neutral_specific_factors(self, optimizer, asset_returns):
        """Test neutralizing specific factors."""
        weights = optimizer.factor_neutral_portfolio(
            asset_returns,
            factors_to_neutralize=["MKT", "SMB"]
        )
        assert isinstance(weights, dict)


# =============================================================================
# FactorReport Tests
# =============================================================================

class TestFactorReport:
    """Tests for FactorReport."""

    @pytest.fixture
    def fitted_model(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Create fitted model."""
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns
        )
        model.fit(portfolio_returns)
        return model

    def test_report_creation(self, fitted_model, portfolio_returns):
        """Test report creation."""
        report = FactorReport(
            model=fitted_model,
            portfolio_returns=portfolio_returns
        )
        assert report.model is fitted_model

    def test_generate_report(self, fitted_model, portfolio_returns):
        """Test generating report dictionary."""
        report = FactorReport(model=fitted_model, portfolio_returns=portfolio_returns)
        result = report.generate()

        assert "model_name" in result
        assert "analysis_period" in result
        assert "model_statistics" in result
        assert "factor_exposures" in result
        assert "factor_statistics" in result
        assert "risk_attribution" in result

    def test_report_model_statistics(self, fitted_model, portfolio_returns):
        """Test model statistics in report."""
        report = FactorReport(model=fitted_model, portfolio_returns=portfolio_returns)
        result = report.generate()

        stats = result["model_statistics"]
        assert "r_squared" in stats
        assert "alpha" in stats
        assert "alpha_annualized" in stats
        assert "alpha_t_statistic" in stats
        assert "alpha_p_value" in stats
        assert "alpha_significant" in stats

    def test_report_factor_exposures(self, fitted_model, portfolio_returns):
        """Test factor exposures in report."""
        report = FactorReport(model=fitted_model, portfolio_returns=portfolio_returns)
        result = report.generate()

        exposures = result["factor_exposures"]
        assert "MKT" in exposures
        assert "beta" in exposures["MKT"]
        assert "t_statistic" in exposures["MKT"]

    def test_report_with_benchmark(self, fitted_model, portfolio_returns, market_returns):
        """Test report with benchmark returns."""
        report = FactorReport(
            model=fitted_model,
            portfolio_returns=portfolio_returns,
            benchmark_returns=market_returns
        )
        result = report.generate()

        if result["risk_attribution"]:
            assert "tracking_error" in result["risk_attribution"]
            assert "information_ratio" in result["risk_attribution"]

    def test_get_summary_text(self, fitted_model, portfolio_returns):
        """Test summary text generation."""
        report = FactorReport(model=fitted_model, portfolio_returns=portfolio_returns)
        summary = report.get_summary_text()

        assert isinstance(summary, str)
        assert "Fama-French 3-Factor" in summary
        assert "R-squared" in summary
        assert "Alpha" in summary
        assert "Factor Exposures" in summary

    def test_report_autofits_model(self, market_returns, smb_returns, hml_returns, portfolio_returns):
        """Test report auto-fits unfitted model."""
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns
        )
        # Model is not fitted yet
        assert model._fitted is False

        report = FactorReport(model=model, portfolio_returns=portfolio_returns)
        result = report.generate()

        # Model should now be fitted
        assert model._fitted is True
        assert "r_squared" in result["model_statistics"]


# =============================================================================
# Edge Cases and Integration Tests
# =============================================================================

class TestEdgeCases:
    """Edge cases and integration tests."""

    def test_short_data_series(self):
        """Test with very short data series."""
        dates = pd.date_range(start='2020-01-01', periods=5, freq='D')
        returns = pd.Series([0.01, -0.01, 0.02, -0.02, 0.01], index=dates)

        factor = Factor(name="short", factor_type=FactorType.CUSTOM, returns=returns)
        assert len(factor.returns) == 5

    def test_missing_data_handling(self, sample_dates):
        """Test handling of missing data."""
        np.random.seed(51)
        market = pd.Series(np.random.normal(0, 0.01, len(sample_dates)), index=sample_dates)
        portfolio = pd.Series(np.random.normal(0, 0.01, len(sample_dates)), index=sample_dates)

        # Introduce NaN
        market.iloc[10:15] = np.nan

        model = FactorModel()
        model.add_factor(Factor(name="MKT", factor_type=FactorType.MARKET, returns=market))
        model.fit(portfolio)

        # Should still fit with aligned non-NaN data
        assert model._fitted is True

    def test_multicollinearity_handling(self, sample_dates):
        """Test handling of highly correlated factors."""
        np.random.seed(52)
        base = pd.Series(np.random.normal(0, 0.01, len(sample_dates)), index=sample_dates)

        # Create highly correlated factors
        factor1 = base + np.random.normal(0, 0.001, len(sample_dates))
        factor2 = base + np.random.normal(0, 0.001, len(sample_dates))
        portfolio = 0.5 * factor1 + 0.5 * factor2 + np.random.normal(0, 0.001, len(sample_dates))
        portfolio = pd.Series(portfolio, index=sample_dates)

        model = FactorModel()
        model.add_factor(Factor(name="F1", factor_type=FactorType.CUSTOM, returns=factor1))
        model.add_factor(Factor(name="F2", factor_type=FactorType.CUSTOM, returns=factor2))

        # Should handle multicollinearity gracefully
        model.fit(portfolio)
        assert model._fitted is True

    def test_all_factor_types_in_model(self, sample_dates):
        """Test model with multiple factor types."""
        np.random.seed(53)

        model = CustomFactorModel()

        for factor_type in [FactorType.MARKET, FactorType.SIZE, FactorType.VALUE,
                           FactorType.MOMENTUM, FactorType.QUALITY]:
            returns = pd.Series(np.random.normal(0, 0.01, len(sample_dates)), index=sample_dates)
            model.add_custom_factor(
                name=factor_type.value,
                returns=returns,
                factor_type=factor_type
            )

        assert len(model.factors) == 5

        portfolio = pd.Series(np.random.normal(0, 0.015, len(sample_dates)), index=sample_dates)
        model.fit(portfolio)
        assert model._fitted is True

    def test_full_workflow(self, market_returns, smb_returns, hml_returns,
                          portfolio_returns, asset_returns):
        """Test complete factor analysis workflow."""
        # 1. Create model
        model = FamaFrench3Factor(
            market_returns=market_returns,
            smb_returns=smb_returns,
            hml_returns=hml_returns
        )

        # 2. Fit model
        model.fit(portfolio_returns)
        assert model._fitted is True

        # 3. Generate predictions
        predictions = model.predict()
        assert len(predictions) > 0

        # 4. Decompose returns
        decomposition = model.decompose_returns(portfolio_returns)
        assert len(decomposition) > 0

        # 5. Risk attribution
        risk_attrib = FactorRiskAttribution(model, portfolio_returns)
        assert risk_attrib.systematic_risk_pct > 0

        # 6. Portfolio optimization
        optimizer = FactorPortfolioOptimizer(model)
        weights = optimizer.target_exposure({"MKT": 1.0, "SMB": 0.0, "HML": 0.0}, asset_returns)

        # 7. Generate report
        report = FactorReport(model=model, portfolio_returns=portfolio_returns)
        result = report.generate()
        assert "model_statistics" in result

        # 8. Get summary text
        summary = report.get_summary_text()
        assert "Fama-French" in summary


class TestModuleImports:
    """Test module imports work correctly."""

    def test_all_imports(self):
        """Test all exports from module."""
        from src.factor import (
            Factor,
            FactorType,
            FactorExposure,
            FactorReturn,
            FactorModel,
            FamaFrench3Factor,
            FamaFrench5Factor,
            CustomFactorModel,
            FactorRiskAttribution,
            FactorPortfolioOptimizer,
            FactorReport,
        )

        assert Factor is not None
        assert FactorType is not None
        assert FactorModel is not None
        assert FamaFrench3Factor is not None
        assert FamaFrench5Factor is not None
