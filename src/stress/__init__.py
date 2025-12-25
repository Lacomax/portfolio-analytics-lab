"""
Portfolio Stress Testing Module
===============================
Analyze portfolio behavior under extreme market conditions.

Features:
- Historical scenario analysis (2008, COVID, etc.)
- Hypothetical stress scenarios
- Factor-based stress testing
- Reverse stress testing
- VaR and Expected Shortfall under stress
"""

from .tester import (
    StressTester,
    StressScenario,
    ScenarioType,
    StressResult,
    HistoricalScenario,
    HypotheticalScenario,
    FactorShock,
    ReverseStressTest,
    StressTestConfig,
    PortfolioStressReport,
)

__all__ = [
    'StressTester',
    'StressScenario',
    'ScenarioType',
    'StressResult',
    'HistoricalScenario',
    'HypotheticalScenario',
    'FactorShock',
    'ReverseStressTest',
    'StressTestConfig',
    'PortfolioStressReport',
]
