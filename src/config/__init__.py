"""
Configuration package for Trading Bot.

Split from monolithic src/config.py (2,747 LOC) into:
- dataclasses.py: All 78 config dataclass definitions
- validation.py: validate_config() fail-fast validation
- loader.py: Config class with @property methods + PROJECT_ROOT/CONFIG_FILE
- singleton.py: get_config() thread-safe singleton
- exceptions.py: ConfigValidationError

All symbols re-exported here for backward compatibility.
"""

# Constants
# All dataclasses (78 total)
from .dataclasses import (
    AdaptiveAtrConfig,
    # API & Defaults
    ApiConfig,
    AutoBlacklistConfig,
    BacktestConfig,
    # Backtest
    BacktestDecisionLoggingConfig,
    BacktestMonteCarloConfig,
    BacktestSlippageConfig,
    BacktestWalkForwardConfig,
    # Portfolio: CARVER
    CarverConfig,
    CfdConfig,
    CircuitBreakerConfig,
    CommissionRates,
    ConstantsConfig,
    CooldownConfig,
    CryptoConfig,
    # Crypto
    CryptoFiltersConfig,
    CurrencyConfig,
    DaemonConfig,
    DataSourceConfig,
    DefaultsConfig,
    EntryConfig,
    # Entry Config
    EntryPortfolioConfig,
    EntryThresholds,
    ExcludedSymbolsConfig,
    ExitConfig,
    ForexConfig,
    FuturesConfig,
    # Portfolio: HYBRID
    HybridCryptoConfig,
    HybridStockConfig,
    # Market Data & IB
    IBDataSourceConfig,
    IBKRConfig,
    # IB Live V4
    IBLiveV4Config,
    # Indicators & Scoring
    IndicatorsConfig,
    LoggingConfig,
    MarketHoursConfig,
    # Market Priority & Exclusions
    MarketPriorityConfig,
    MaxBreakevenConfig,
    MaxConfig,
    # Portfolio: MAX
    MaxEntryAssetConfig,
    MaxPartialExitConfig,
    MaxSizingConfig,
    MaxTieredAssetConfig,
    MaxTieredConfig,
    MaxTimeExitsConfig,
    MaxTrailingConfig,
    # Futures / Forex / CFD
    MetFuturesConfig,
    OvernightCryptoConfig,
    OvernightFlatPositionConfig,
    OvernightHoldingConfig,
    OvernightLossVolatilityConfig,
    OvernightProtectiveConfig,
    # Overnight Holding
    OvernightStockConfig,
    ParquetCacheConfig,
    ParquetRetentionConfig,
    # Cache
    ParquetStalenessConfig,
    PathsConfig,
    PerMarketIndicatorParams,
    # Per-portfolio exit overrides
    PortfolioExitOverrides,
    # Position & Sizing
    PositionConfig,
    RateLimitConfig,
    # Regime
    RegimeConfig,
    # Risk & Circuit Breakers
    RiskConfig,
    # Scan Markets
    ScanMarkets,
    ScoreThresholdsConfig,
    ScoringConfig,
    ScoringWeightsConfig,
    SectorLimitsConfig,
    # Signal-Aware Trailing
    SignalAwareTrailingConfig,
    SignalAwareTrailingV2Config,
    SignalThresholdsConfig,
    # Portfolio: SMART
    SmartConfig,
    # Telegram
    TelegramConfig,
    # Infrastructure
    TimingConfig,
    # Exit & Trailing
    TrailingStopConfig,
    USStocksEntryConfig,
    VixThresholdsConfig,
)

# Exceptions
from .exceptions import ConfigValidationError

# Core class
from .loader import CONFIG_FILE, PROJECT_ROOT, Config

# Singleton
from .singleton import get_config, reload_config

# Validation
from .validation import validate_config

__all__ = [
    "CONFIG_FILE",
    # Constants
    "PROJECT_ROOT",
    "AdaptiveAtrConfig",
    "ApiConfig",
    # Dataclasses
    "AutoBlacklistConfig",
    "BacktestConfig",
    "BacktestDecisionLoggingConfig",
    "BacktestMonteCarloConfig",
    "BacktestSlippageConfig",
    "BacktestWalkForwardConfig",
    "CarverConfig",
    "CfdConfig",
    "CircuitBreakerConfig",
    "CommissionRates",
    # Core
    "Config",
    "ConfigValidationError",
    "ConstantsConfig",
    "CooldownConfig",
    "CryptoConfig",
    "CryptoFiltersConfig",
    "CurrencyConfig",
    "DaemonConfig",
    "DataSourceConfig",
    "DefaultsConfig",
    "EntryConfig",
    "EntryPortfolioConfig",
    "EntryThresholds",
    "ExcludedSymbolsConfig",
    "ExitConfig",
    "ForexConfig",
    "FuturesConfig",
    "HybridCryptoConfig",
    "HybridStockConfig",
    "IBDataSourceConfig",
    "IBKRConfig",
    "IBLiveV4Config",
    "IndicatorsConfig",
    "LoggingConfig",
    "MarketHoursConfig",
    "MarketPriorityConfig",
    "MaxBreakevenConfig",
    "MaxConfig",
    "MaxEntryAssetConfig",
    "MaxPartialExitConfig",
    "MaxSizingConfig",
    "MaxTieredAssetConfig",
    "MaxTieredConfig",
    "MaxTimeExitsConfig",
    "MaxTrailingConfig",
    "MetFuturesConfig",
    "OvernightCryptoConfig",
    "OvernightFlatPositionConfig",
    "OvernightHoldingConfig",
    "OvernightLossVolatilityConfig",
    "OvernightProtectiveConfig",
    "OvernightStockConfig",
    "ParquetCacheConfig",
    "ParquetRetentionConfig",
    "ParquetStalenessConfig",
    "PathsConfig",
    "PerMarketIndicatorParams",
    "PortfolioExitOverrides",
    "PositionConfig",
    "RateLimitConfig",
    "RegimeConfig",
    "RiskConfig",
    "ScanMarkets",
    "ScoreThresholdsConfig",
    "ScoringConfig",
    "ScoringWeightsConfig",
    "SectorLimitsConfig",
    "SignalAwareTrailingConfig",
    "SignalAwareTrailingV2Config",
    "SignalThresholdsConfig",
    "SmartConfig",
    "TelegramConfig",
    "TimingConfig",
    "TrailingStopConfig",
    "USStocksEntryConfig",
    "VixThresholdsConfig",
    "get_config",
    "reload_config",
    "validate_config",
]
