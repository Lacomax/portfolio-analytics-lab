"""
Portfolio Stress Testing Implementation
=======================================
Comprehensive stress testing for portfolio risk analysis.

Implements:
- Historical scenario replay (market crashes, crises)
- Hypothetical stress scenarios (rate shocks, vol spikes)
- Factor-based stress testing
- Reverse stress testing
- Aggregated stress reports
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union, Tuple, Any, Callable
from datetime import datetime, date
from enum import Enum
from abc import ABC, abstractmethod
import logging

logger = logging.getLogger(__name__)


class ScenarioType(Enum):
    """Types of stress scenarios."""
    HISTORICAL = "historical"
    HYPOTHETICAL = "hypothetical"
    FACTOR_SHOCK = "factor_shock"
    REVERSE = "reverse"
    CUSTOM = "custom"


class MarketRegime(Enum):
    """Market regime classifications."""
    NORMAL = "normal"
    STRESSED = "stressed"
    CRISIS = "crisis"
    RECOVERY = "recovery"


@dataclass
class FactorShock:
    """Shock to a specific risk factor."""
    factor_name: str
    shock_magnitude: float  # In percentage points or absolute
    shock_type: str = "relative"  # "relative" or "absolute"
    description: str = ""

    def apply(self, current_value: float) -> float:
        """Apply shock to current value."""
        if self.shock_type == "relative":
            return current_value * (1 + self.shock_magnitude / 100)
        else:
            return current_value + self.shock_magnitude


@dataclass
class StressScenario:
    """Definition of a stress scenario."""
    name: str
    scenario_type: ScenarioType
    description: str
    factor_shocks: Dict[str, float] = field(default_factory=dict)
    duration_days: int = 1
    probability: float = 0.05  # Estimated probability
    severity: str = "moderate"  # "mild", "moderate", "severe", "extreme"

    # Historical scenario dates (if applicable)
    start_date: Optional[date] = None
    end_date: Optional[date] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "type": self.scenario_type.value,
            "description": self.description,
            "factor_shocks": self.factor_shocks,
            "duration_days": self.duration_days,
            "probability": self.probability,
            "severity": self.severity,
        }


@dataclass
class StressResult:
    """Result of a stress test."""
    scenario: StressScenario
    portfolio_loss: float
    portfolio_loss_pct: float
    asset_losses: Dict[str, float]
    var_breach: bool
    expected_shortfall: float
    max_drawdown: float
    recovery_time_days: Optional[int] = None
    regime: MarketRegime = MarketRegime.STRESSED
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def is_severe(self) -> bool:
        """Check if loss exceeds 10%."""
        return abs(self.portfolio_loss_pct) > 10

    @property
    def is_critical(self) -> bool:
        """Check if loss exceeds 20%."""
        return abs(self.portfolio_loss_pct) > 20

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "scenario": self.scenario.name,
            "portfolio_loss": round(self.portfolio_loss, 2),
            "portfolio_loss_pct": round(self.portfolio_loss_pct, 2),
            "var_breach": self.var_breach,
            "expected_shortfall": round(self.expected_shortfall, 2),
            "max_drawdown": round(self.max_drawdown, 2),
            "regime": self.regime.value,
            "is_severe": self.is_severe,
            "is_critical": self.is_critical,
            "top_losers": sorted(
                self.asset_losses.items(),
                key=lambda x: x[1]
            )[:5],
        }


@dataclass
class StressTestConfig:
    """Configuration for stress testing."""
    confidence_level: float = 0.99
    var_horizon_days: int = 10
    include_historical: bool = True
    include_hypothetical: bool = True
    custom_scenarios: List[StressScenario] = field(default_factory=list)
    correlation_stress_factor: float = 1.5  # Correlations increase in stress


class HistoricalScenario:
    """Pre-defined historical stress scenarios."""

    # Major market crashes with approximate factor impacts
    SCENARIOS = {
        "2008_financial_crisis": StressScenario(
            name="2008 Financial Crisis",
            scenario_type=ScenarioType.HISTORICAL,
            description="Global financial crisis triggered by subprime mortgage collapse",
            factor_shocks={
                "equity": -55.0,
                "credit_spread": 400.0,  # bps widening
                "volatility": 150.0,
                "interest_rate": -200.0,  # bps
                "real_estate": -30.0,
                "commodities": -40.0,
            },
            duration_days=365,
            probability=0.02,
            severity="extreme",
            start_date=date(2008, 9, 15),
            end_date=date(2009, 3, 9),
        ),
        "covid_crash_2020": StressScenario(
            name="COVID-19 Crash",
            scenario_type=ScenarioType.HISTORICAL,
            description="Rapid market selloff due to global pandemic",
            factor_shocks={
                "equity": -34.0,
                "credit_spread": 300.0,
                "volatility": 300.0,
                "interest_rate": -150.0,
                "oil": -65.0,
                "travel": -70.0,
            },
            duration_days=33,
            probability=0.02,
            severity="extreme",
            start_date=date(2020, 2, 19),
            end_date=date(2020, 3, 23),
        ),
        "dotcom_crash": StressScenario(
            name="Dot-Com Bubble Burst",
            scenario_type=ScenarioType.HISTORICAL,
            description="Technology sector collapse 2000-2002",
            factor_shocks={
                "equity": -49.0,
                "tech": -78.0,
                "volatility": 80.0,
                "growth_stocks": -60.0,
            },
            duration_days=730,
            probability=0.02,
            severity="extreme",
            start_date=date(2000, 3, 10),
            end_date=date(2002, 10, 9),
        ),
        "black_monday_1987": StressScenario(
            name="Black Monday 1987",
            scenario_type=ScenarioType.HISTORICAL,
            description="Single-day market crash of 22.6%",
            factor_shocks={
                "equity": -22.6,
                "volatility": 200.0,
            },
            duration_days=1,
            probability=0.01,
            severity="extreme",
            start_date=date(1987, 10, 19),
            end_date=date(1987, 10, 19),
        ),
        "2022_rate_shock": StressScenario(
            name="2022 Rate Shock",
            scenario_type=ScenarioType.HISTORICAL,
            description="Aggressive Fed tightening cycle",
            factor_shocks={
                "equity": -25.0,
                "bonds": -15.0,
                "interest_rate": 425.0,  # bps increase
                "growth_stocks": -35.0,
                "crypto": -65.0,
            },
            duration_days=280,
            probability=0.05,
            severity="severe",
            start_date=date(2022, 1, 3),
            end_date=date(2022, 10, 12),
        ),
        "flash_crash_2010": StressScenario(
            name="Flash Crash 2010",
            scenario_type=ScenarioType.HISTORICAL,
            description="Rapid intraday crash and recovery",
            factor_shocks={
                "equity": -9.0,
                "volatility": 100.0,
                "liquidity": -50.0,
            },
            duration_days=1,
            probability=0.03,
            severity="moderate",
            start_date=date(2010, 5, 6),
            end_date=date(2010, 5, 6),
        ),
        "european_debt_crisis": StressScenario(
            name="European Debt Crisis",
            scenario_type=ScenarioType.HISTORICAL,
            description="Sovereign debt crisis in Europe",
            factor_shocks={
                "equity": -22.0,
                "european_equity": -35.0,
                "credit_spread": 200.0,
                "euro": -15.0,
            },
            duration_days=180,
            probability=0.03,
            severity="severe",
            start_date=date(2011, 7, 1),
            end_date=date(2011, 11, 25),
        ),
        "china_crash_2015": StressScenario(
            name="China Market Crash 2015",
            scenario_type=ScenarioType.HISTORICAL,
            description="Chinese equity bubble burst",
            factor_shocks={
                "equity": -12.0,
                "emerging_markets": -20.0,
                "china": -45.0,
                "commodities": -15.0,
            },
            duration_days=60,
            probability=0.03,
            severity="moderate",
            start_date=date(2015, 8, 18),
            end_date=date(2015, 8, 26),
        ),
    }

    @classmethod
    def get_all(cls) -> List[StressScenario]:
        """Get all historical scenarios."""
        return list(cls.SCENARIOS.values())

    @classmethod
    def get(cls, name: str) -> Optional[StressScenario]:
        """Get a specific historical scenario."""
        return cls.SCENARIOS.get(name)

    @classmethod
    def get_by_severity(cls, severity: str) -> List[StressScenario]:
        """Get scenarios by severity level."""
        return [s for s in cls.SCENARIOS.values() if s.severity == severity]


class HypotheticalScenario:
    """Pre-defined hypothetical stress scenarios."""

    SCENARIOS = {
        "rate_shock_300bp": StressScenario(
            name="Rate Shock +300bp",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Sudden 300bp increase in interest rates",
            factor_shocks={
                "interest_rate": 300.0,
                "equity": -15.0,
                "bonds": -20.0,
                "real_estate": -25.0,
                "growth_stocks": -25.0,
            },
            probability=0.05,
            severity="severe",
        ),
        "rate_cut_200bp": StressScenario(
            name="Rate Cut -200bp",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Emergency rate cut of 200bp",
            factor_shocks={
                "interest_rate": -200.0,
                "equity": 5.0,
                "bonds": 10.0,
                "usd": -5.0,
            },
            probability=0.05,
            severity="mild",
        ),
        "volatility_spike": StressScenario(
            name="Volatility Spike",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="VIX spikes to 80+",
            factor_shocks={
                "volatility": 200.0,
                "equity": -20.0,
                "credit_spread": 150.0,
            },
            probability=0.03,
            severity="severe",
        ),
        "tech_sector_crash": StressScenario(
            name="Tech Sector Crash",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Technology sector falls 40%",
            factor_shocks={
                "tech": -40.0,
                "equity": -15.0,
                "growth_stocks": -35.0,
            },
            probability=0.05,
            severity="severe",
        ),
        "oil_shock_up": StressScenario(
            name="Oil Price Shock (+100%)",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Oil prices double due to supply disruption",
            factor_shocks={
                "oil": 100.0,
                "equity": -10.0,
                "inflation": 3.0,
                "transportation": -20.0,
            },
            probability=0.05,
            severity="moderate",
        ),
        "oil_shock_down": StressScenario(
            name="Oil Price Collapse (-50%)",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Oil prices collapse 50%",
            factor_shocks={
                "oil": -50.0,
                "energy_stocks": -40.0,
                "equity": -5.0,
            },
            probability=0.05,
            severity="moderate",
        ),
        "usd_crash": StressScenario(
            name="USD Crash",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="US Dollar depreciates 20%",
            factor_shocks={
                "usd": -20.0,
                "international_equity": 10.0,
                "commodities": 15.0,
                "inflation": 2.0,
            },
            probability=0.03,
            severity="moderate",
        ),
        "credit_crisis": StressScenario(
            name="Credit Crisis",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Credit spreads blow out 500bp",
            factor_shocks={
                "credit_spread": 500.0,
                "high_yield": -25.0,
                "equity": -20.0,
                "financials": -30.0,
            },
            probability=0.03,
            severity="extreme",
        ),
        "stagflation": StressScenario(
            name="Stagflation",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="High inflation with economic stagnation",
            factor_shocks={
                "inflation": 5.0,
                "equity": -25.0,
                "bonds": -15.0,
                "real_estate": -10.0,
                "gold": 20.0,
            },
            probability=0.05,
            severity="severe",
        ),
        "deflation": StressScenario(
            name="Deflationary Shock",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Deflationary spiral",
            factor_shocks={
                "inflation": -3.0,
                "equity": -30.0,
                "commodities": -25.0,
                "bonds": 15.0,
            },
            probability=0.03,
            severity="severe",
        ),
        "geopolitical_crisis": StressScenario(
            name="Geopolitical Crisis",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="Major geopolitical conflict",
            factor_shocks={
                "equity": -15.0,
                "oil": 30.0,
                "gold": 15.0,
                "volatility": 100.0,
                "defense": 10.0,
            },
            probability=0.05,
            severity="moderate",
        ),
        "pandemic_redux": StressScenario(
            name="New Pandemic",
            scenario_type=ScenarioType.HYPOTHETICAL,
            description="New pandemic outbreak",
            factor_shocks={
                "equity": -30.0,
                "travel": -60.0,
                "healthcare": 20.0,
                "tech": 10.0,
                "oil": -40.0,
            },
            probability=0.03,
            severity="extreme",
        ),
    }

    @classmethod
    def get_all(cls) -> List[StressScenario]:
        """Get all hypothetical scenarios."""
        return list(cls.SCENARIOS.values())

    @classmethod
    def get(cls, name: str) -> Optional[StressScenario]:
        """Get a specific hypothetical scenario."""
        return cls.SCENARIOS.get(name)


@dataclass
class ReverseStressTest:
    """Find scenarios that cause a specific loss level."""
    target_loss_pct: float
    found_scenarios: List[StressScenario] = field(default_factory=list)
    min_shock_required: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "target_loss_pct": self.target_loss_pct,
            "scenarios_count": len(self.found_scenarios),
            "scenarios": [s.name for s in self.found_scenarios],
            "min_shocks": self.min_shock_required,
        }


@dataclass
class PortfolioStressReport:
    """Comprehensive stress test report."""
    portfolio_value: float
    test_date: datetime
    results: List[StressResult]
    worst_case: StressResult
    expected_loss: float
    var_99: float
    expected_shortfall: float
    scenarios_breaching_var: int
    reverse_stress: Optional[ReverseStressTest] = None

    def summary(self) -> Dict[str, Any]:
        """Generate summary statistics."""
        losses = [r.portfolio_loss_pct for r in self.results]

        return {
            "portfolio_value": self.portfolio_value,
            "test_date": self.test_date.isoformat(),
            "scenarios_tested": len(self.results),
            "worst_scenario": self.worst_case.scenario.name,
            "worst_loss_pct": round(self.worst_case.portfolio_loss_pct, 2),
            "average_loss_pct": round(np.mean(losses), 2),
            "var_99_pct": round(self.var_99, 2),
            "expected_shortfall_pct": round(self.expected_shortfall, 2),
            "scenarios_breaching_var": self.scenarios_breaching_var,
            "severe_scenarios": len([r for r in self.results if r.is_severe]),
            "critical_scenarios": len([r for r in self.results if r.is_critical]),
        }

    def to_dataframe(self) -> pd.DataFrame:
        """Convert results to DataFrame."""
        data = []
        for r in self.results:
            data.append({
                "scenario": r.scenario.name,
                "type": r.scenario.scenario_type.value,
                "severity": r.scenario.severity,
                "loss_pct": r.portfolio_loss_pct,
                "loss_amount": r.portfolio_loss,
                "var_breach": r.var_breach,
                "max_drawdown": r.max_drawdown,
            })
        return pd.DataFrame(data).sort_values("loss_pct")


class StressTester:
    """
    Portfolio stress testing engine.

    Analyzes portfolio behavior under extreme market conditions
    using historical and hypothetical scenarios.
    """

    def __init__(self, config: Optional[StressTestConfig] = None):
        self.config = config or StressTestConfig()
        self._factor_sensitivities: Dict[str, Dict[str, float]] = {}

    def set_factor_sensitivities(
        self,
        sensitivities: Dict[str, Dict[str, float]]
    ) -> 'StressTester':
        """
        Set factor sensitivities for each asset.

        Args:
            sensitivities: Dict mapping asset to {factor: sensitivity}
                Example: {"AAPL": {"equity": 1.2, "tech": 1.5}}
        """
        self._factor_sensitivities = sensitivities
        return self

    def run_stress_test(
        self,
        portfolio: Dict[str, float],
        scenarios: Optional[List[StressScenario]] = None,
        portfolio_value: Optional[float] = None,
    ) -> PortfolioStressReport:
        """
        Run stress tests on portfolio.

        Args:
            portfolio: Dict mapping asset to weight
            scenarios: List of scenarios (or use defaults)
            portfolio_value: Total portfolio value (default 1M)

        Returns:
            Comprehensive stress test report
        """
        pf_value = portfolio_value or 1_000_000

        # Collect scenarios
        all_scenarios = scenarios or []
        if self.config.include_historical:
            all_scenarios.extend(HistoricalScenario.get_all())
        if self.config.include_hypothetical:
            all_scenarios.extend(HypotheticalScenario.get_all())
        all_scenarios.extend(self.config.custom_scenarios)

        # Run each scenario
        results = []
        for scenario in all_scenarios:
            result = self._run_single_scenario(portfolio, scenario, pf_value)
            results.append(result)

        # Handle empty results
        if not results:
            empty_scenario = StressScenario(
                name="No Scenarios",
                scenario_type=ScenarioType.CUSTOM,
                description="No scenarios were run",
            )
            empty_result = StressResult(
                scenario=empty_scenario,
                portfolio_loss=0.0,
                portfolio_loss_pct=0.0,
                asset_losses={},
                var_breach=False,
                expected_shortfall=0.0,
                max_drawdown=0.0,
            )
            return PortfolioStressReport(
                portfolio_value=pf_value,
                test_date=datetime.now(),
                results=[],
                worst_case=empty_result,
                expected_loss=0.0,
                var_99=0.0,
                expected_shortfall=0.0,
                scenarios_breaching_var=0,
            )

        # Calculate aggregate metrics
        losses = [r.portfolio_loss_pct for r in results]
        var_99 = np.percentile(losses, 1)  # 1st percentile (worst)

        # Expected shortfall (average of worst losses)
        worst_losses = [l for l in losses if l <= var_99]
        es = np.mean(worst_losses) if worst_losses else var_99

        # Find worst case
        worst_case = min(results, key=lambda r: r.portfolio_loss_pct)

        # Count VaR breaches
        var_breaches = sum(1 for r in results if r.var_breach)

        return PortfolioStressReport(
            portfolio_value=pf_value,
            test_date=datetime.now(),
            results=results,
            worst_case=worst_case,
            expected_loss=float(np.mean(losses)),
            var_99=float(var_99),
            expected_shortfall=float(es),
            scenarios_breaching_var=var_breaches,
        )

    def _run_single_scenario(
        self,
        portfolio: Dict[str, float],
        scenario: StressScenario,
        portfolio_value: float
    ) -> StressResult:
        """Run a single stress scenario."""
        asset_losses = {}
        total_loss = 0.0

        for asset, weight in portfolio.items():
            asset_value = portfolio_value * weight
            asset_loss_pct = self._calculate_asset_loss(asset, scenario)
            asset_loss = asset_value * (asset_loss_pct / 100)

            asset_losses[asset] = asset_loss_pct
            total_loss += asset_loss

        loss_pct = (total_loss / portfolio_value) * 100 if portfolio_value > 0 else 0

        # Determine if VaR is breached (using simple 99% VaR approximation)
        var_threshold = self._estimate_var(portfolio, portfolio_value)
        var_breach = abs(total_loss) > abs(var_threshold)

        # Estimate max drawdown based on scenario severity
        severity_dd = {
            "mild": 5.0,
            "moderate": 15.0,
            "severe": 30.0,
            "extreme": 50.0,
        }
        max_dd = severity_dd.get(scenario.severity, 20.0)

        # Determine regime
        if abs(loss_pct) > 20:
            regime = MarketRegime.CRISIS
        elif abs(loss_pct) > 10:
            regime = MarketRegime.STRESSED
        else:
            regime = MarketRegime.NORMAL

        return StressResult(
            scenario=scenario,
            portfolio_loss=total_loss,
            portfolio_loss_pct=loss_pct,
            asset_losses=asset_losses,
            var_breach=var_breach,
            expected_shortfall=loss_pct * 1.2,  # Simplified ES
            max_drawdown=max_dd,
            regime=regime,
        )

    def _calculate_asset_loss(
        self,
        asset: str,
        scenario: StressScenario
    ) -> float:
        """Calculate loss for a single asset under scenario."""
        sensitivities = self._factor_sensitivities.get(asset, {})

        # Default sensitivities if not specified
        if not sensitivities:
            sensitivities = self._default_sensitivities(asset)

        total_impact = 0.0
        for factor, shock in scenario.factor_shocks.items():
            sensitivity = sensitivities.get(factor, 0.0)

            # Apply stress correlation factor
            if self.config.correlation_stress_factor > 1:
                sensitivity *= self.config.correlation_stress_factor

            total_impact += sensitivity * shock / 100

        return total_impact * 100  # Return as percentage

    def _default_sensitivities(self, asset: str) -> Dict[str, float]:
        """Get default factor sensitivities based on asset name."""
        asset_upper = asset.upper()

        # Tech stocks
        if asset_upper in ["AAPL", "MSFT", "GOOGL", "META", "NVDA", "AMD"]:
            return {"equity": 1.2, "tech": 1.5, "growth_stocks": 1.3}

        # Financial stocks
        if asset_upper in ["JPM", "BAC", "GS", "MS", "C", "WFC"]:
            return {"equity": 1.3, "financials": 1.5, "interest_rate": 0.5}

        # Energy stocks
        if asset_upper in ["XOM", "CVX", "COP", "OXY"]:
            return {"equity": 0.8, "oil": 0.7, "energy_stocks": 1.0}

        # ETFs
        if asset_upper == "SPY":
            return {"equity": 1.0}
        if asset_upper == "QQQ":
            return {"equity": 1.1, "tech": 0.8}
        if asset_upper == "TLT":
            return {"bonds": 1.0, "interest_rate": -0.8}

        # Default
        return {"equity": 1.0}

    def _estimate_var(
        self,
        portfolio: Dict[str, float],
        portfolio_value: float
    ) -> float:
        """Estimate 99% VaR for the portfolio."""
        # Simplified VaR estimation
        # In practice, would use historical simulation or parametric VaR
        avg_sensitivity = 1.0
        daily_vol = 0.02  # 2% daily volatility assumption

        horizon_vol = daily_vol * np.sqrt(self.config.var_horizon_days)

        # 99% VaR ~ 2.33 standard deviations
        var = portfolio_value * avg_sensitivity * horizon_vol * 2.33

        return var

    def reverse_stress_test(
        self,
        portfolio: Dict[str, float],
        target_loss_pct: float = 20.0,
        portfolio_value: Optional[float] = None,
    ) -> ReverseStressTest:
        """
        Find scenarios that would cause a specific loss.

        Args:
            portfolio: Portfolio weights
            target_loss_pct: Target loss percentage to find
            portfolio_value: Portfolio value

        Returns:
            ReverseStressTest with scenarios that cause target loss
        """
        pf_value = portfolio_value or 1_000_000

        all_scenarios = (
            HistoricalScenario.get_all() +
            HypotheticalScenario.get_all()
        )

        found_scenarios = []
        min_shocks = {}

        for scenario in all_scenarios:
            result = self._run_single_scenario(portfolio, scenario, pf_value)

            if abs(result.portfolio_loss_pct) >= target_loss_pct:
                found_scenarios.append(scenario)

                # Track minimum shocks needed
                for factor, shock in scenario.factor_shocks.items():
                    if factor not in min_shocks or abs(shock) < abs(min_shocks[factor]):
                        min_shocks[factor] = shock

        return ReverseStressTest(
            target_loss_pct=target_loss_pct,
            found_scenarios=found_scenarios,
            min_shock_required=min_shocks,
        )

    def scenario_analysis(
        self,
        portfolio: Dict[str, float],
        scenario: StressScenario,
        portfolio_value: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Detailed analysis of a single scenario.

        Args:
            portfolio: Portfolio weights
            scenario: Scenario to analyze
            portfolio_value: Portfolio value

        Returns:
            Detailed analysis dict
        """
        pf_value = portfolio_value or 1_000_000
        result = self._run_single_scenario(portfolio, scenario, pf_value)

        # Sort assets by loss
        sorted_losses = sorted(
            result.asset_losses.items(),
            key=lambda x: x[1]
        )

        # Calculate contribution to loss
        total_loss = sum(abs(v) for v in result.asset_losses.values())
        contributions = {}
        if total_loss > 0:
            for asset, loss in result.asset_losses.items():
                contributions[asset] = (abs(loss) / total_loss) * 100

        return {
            "scenario": scenario.name,
            "description": scenario.description,
            "portfolio_loss_pct": round(result.portfolio_loss_pct, 2),
            "portfolio_loss_amount": round(result.portfolio_loss, 2),
            "worst_performers": sorted_losses[:5],
            "best_performers": sorted_losses[-5:][::-1],
            "loss_contributions": contributions,
            "regime": result.regime.value,
            "var_breach": result.var_breach,
            "factor_impacts": scenario.factor_shocks,
        }

    def compare_scenarios(
        self,
        portfolio: Dict[str, float],
        scenario_names: List[str],
        portfolio_value: Optional[float] = None,
    ) -> pd.DataFrame:
        """
        Compare multiple scenarios side by side.

        Args:
            portfolio: Portfolio weights
            scenario_names: List of scenario names to compare
            portfolio_value: Portfolio value

        Returns:
            DataFrame with comparison
        """
        pf_value = portfolio_value or 1_000_000

        data = []
        for name in scenario_names:
            scenario = (
                HistoricalScenario.get(name) or
                HypotheticalScenario.get(name)
            )
            if scenario:
                result = self._run_single_scenario(portfolio, scenario, pf_value)
                data.append({
                    "scenario": name,
                    "type": scenario.scenario_type.value,
                    "loss_pct": result.portfolio_loss_pct,
                    "loss_amount": result.portfolio_loss,
                    "severity": scenario.severity,
                    "probability": scenario.probability,
                    "var_breach": result.var_breach,
                })

        return pd.DataFrame(data).sort_values("loss_pct")

    def sector_stress_analysis(
        self,
        portfolio: Dict[str, float],
        sector_mapping: Dict[str, str],
        portfolio_value: Optional[float] = None,
    ) -> Dict[str, Dict[str, float]]:
        """
        Analyze stress impact by sector.

        Args:
            portfolio: Portfolio weights
            sector_mapping: Dict mapping asset to sector
            portfolio_value: Portfolio value

        Returns:
            Dict mapping scenario to sector losses
        """
        pf_value = portfolio_value or 1_000_000

        scenarios = (
            HistoricalScenario.get_all()[:3] +  # Top 3 historical
            HypotheticalScenario.get_all()[:3]  # Top 3 hypothetical
        )

        sector_results = {}

        for scenario in scenarios:
            result = self._run_single_scenario(portfolio, scenario, pf_value)

            sector_losses: Dict[str, float] = {}
            for asset, loss in result.asset_losses.items():
                sector = sector_mapping.get(asset, "Other")
                if sector not in sector_losses:
                    sector_losses[sector] = 0.0
                sector_losses[sector] += loss

            sector_results[scenario.name] = sector_losses

        return sector_results
