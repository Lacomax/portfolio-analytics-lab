"""
All configuration dataclass definitions.

78 dataclasses organized by domain, loaded from config.yaml.
"""

from dataclasses import dataclass, field
from pathlib import Path

# =============================================================================
# POSITION & SIZING
# =============================================================================


@dataclass
class PositionConfig:
    max_total: int
    max_stocks: int
    max_crypto: int
    max_position_pct: float
    max_us_stocks: int = 2
    max_international: int = 7
    max_crypto_weekend: int = 0
    max_futures: int = 4
    max_forex: int = 0
    max_cfds: int = 3
    min_position_value: float = 200.0
    commission_threshold_pct: float = 1.5
    min_profit_fee_ratio: float = 3.0
    max_risk_at_stop_pct: float = 5.0


@dataclass(frozen=True)
class AutoBlacklistConfig:
    """Auto-blacklist symbols with poor rolling performance.

    Consolidated in v4.0.0: single definition used by both Config (loader)
    and TradingConfig (core). Frozen because config objects are not mutated
    in runtime; immutability prevents accidental state drift.
    """

    enabled: bool = True
    consecutive_losses: int = 4
    loss_threshold: float = -100.0
    lookback_trades: int = 20
    cooldown_hours: float = 168.0  # 1 week


@dataclass(frozen=True)
class SectorLimitsConfig:
    """Sector and asset-type position limits (CONSERVATIVE portfolio).

    Consolidated in v4.0.0. Defaults added so ad-hoc construction works
    without explicit args (tests/optimizers).
    """

    max_per_sector: int = 2  # Max positions per sector
    max_quantum: int = 0  # Max quantum stocks (DISABLED)
    max_leveraged: int = 1  # Max leveraged ETFs


# =============================================================================
# EXIT & TRAILING
# =============================================================================


@dataclass
class TrailingStopConfig:
    stock: float
    crypto: float
    leveraged: float


@dataclass
class AdaptiveAtrConfig:
    """Adaptive ATR volatility adjustment settings (MED-02)."""

    enabled: bool = True
    recent_window: int = 5
    historical_window: int = 20
    high_vol_ratio: float = 1.5
    high_vol_adjustment: float = 1.3
    low_vol_ratio: float = 0.7
    low_vol_adjustment: float = 0.85


@dataclass(frozen=True)
class ExitConfig:
    """Exit parameters: ATR trailing multipliers, breakeven, tiered trailing.

    Consolidated in v3.132.2: flat trailing fields (was nested under
    `trailing_stop: TrailingStopConfig`). `adaptive_atr` kept as sub-config
    — it is a cohesive feature set with 7 related parameters.
    """

    # ATR trailing multipliers (flat, was nested trailing_stop)
    atr_trail_stock: float = 2.0  # CPCV 2026-02-13 converged
    atr_trail_crypto: float = 2.0  # CPCV 2026-02-13 rerun
    atr_trail_leveraged: float = 3.0
    # Breakeven
    breakeven_pct: float = 1.0  # CPCV 2026-02-13 converged
    breakeven_buffer_multiplier: float = 1.2
    breakeven_ceiling_pct: float = 2.0
    # Tiered trailing
    tiered_enabled: bool = True
    tier1_profit_pct: float = 2.0
    tier1_multiplier: float = 1.2
    tier2_profit_pct: float = 4.0
    tier2_multiplier: float = 0.85
    # Adaptive ATR (sub-config: cohesive feature with 7 params)
    adaptive_atr: AdaptiveAtrConfig = field(default_factory=AdaptiveAtrConfig)


# =============================================================================
# RISK & CIRCUIT BREAKERS
# =============================================================================


@dataclass(frozen=True)
class RiskConfig:
    """Risk management settings (consolidated in v3.132.4).

    Flat structure: min_risk_reward + min_efficiency_ratio are pulled from
    YAML entry.* section because they are cross-cutting filters used by
    risk, entry, and scanner logic. Keeping them in EntryConfig forced
    code to import two configs to apply one threshold.

    Removed (dead code since CooldownConfig took over):
    - cooling_consecutive_losses -> CooldownConfig.consecutive_losses_threshold
    - cooling_period_seconds -> CooldownConfig.cooldown_duration_minutes * 60
    """

    min_risk_reward: float = 1.2  # Cross-cutting; flattened from entry.min_risk_reward
    min_efficiency_ratio: float = 0.2  # Cross-cutting; flattened from entry.min_efficiency_ratio
    correlation_threshold_stock: float = 0.70  # B1: Max correlation between stock positions
    daily_loss_limit_pct: float = -3.0  # B4: Halt trading if daily loss exceeds this
    emergency_drawdown_pct: float = 10.0  # B5: STOP_TRADING if DD exceeds this
    min_correlation_data_points: int = 20  # Min data points for correlation calculation
    min_correlation_combined: int = 10  # Min combined data length for correlation


@dataclass(frozen=True)
class VixThresholdsConfig:
    """VIX-based position sizing thresholds.

    Consolidated in v4.0.0. Single definition; frozen (config not mutated).
    """

    low: float = 15.0  # Below: Complacent market, normal trading
    moderate: float = 20.0  # 15-20: Mild volatility, normal trading
    elevated: float = 25.0  # 20-25: Elevated volatility, reduced sizing
    high: float = 30.0  # Above 30: HIGH FEAR - halt new positions
    panic: float = 35.0  # Above 35: PANIC - exit mode only
    rr_high: float = 25.0  # VIX > this: use rr_high_vol (tighter R:R)
    rr_low: float = 15.0  # VIX < this: use rr_low_vol (relaxed R:R)
    elevated_position_mult: float = 0.50  # Reduce to 50% when VIX > elevated
    high_position_mult: float = 0.25  # Reduce to 25% when VIX > high


@dataclass
class CircuitBreakerConfig:
    """Unified circuit breaker configuration.

    All values loaded from config.yaml circuit_breakers section.
    Individual toggles allow disabling specific breakers (B4 handles daily per-portfolio).
    """

    enabled: bool
    # Thresholds (required - loaded from YAML)
    daily_loss_pct: float  # -X% daily loss -> halt until next day
    weekly_loss_pct: float  # -X% weekly loss -> halt until Monday
    max_drawdown_pct: float  # -X% from peak -> halt indefinitely
    vix_halt_level: float  # VIX > X -> no new entries
    portfolio_heat_max_pct: float  # Max total risk % if all stops hit
    daily_reset_hour_utc: int  # Hour (UTC) to reset daily tracking
    weekly_reset_day: int  # Day of week to reset weekly (0=Monday)
    persist_state: bool  # Save/restore state to JSON
    # Individual breaker toggles (optional - with defaults)
    # B4 handles daily loss per-portfolio, so we disable here to avoid duplication
    check_daily_loss: bool = False  # Disabled - B4 handles per-portfolio
    check_weekly_loss: bool = False  # Disabled - redundant with B4
    check_max_drawdown: bool = False  # Disabled - B5 handles per-portfolio
    check_vix: bool = True  # Enabled - global VIX halt useful
    check_heat: bool = True  # Enabled - portfolio heat per-portfolio
    # Dynamic VaR-based thresholds (adapts to market volatility)
    dynamic_var_mode: bool = False  # VaR-based dynamic thresholds
    var_confidence: float = 0.95
    var_lookback_days: int = 60
    var_multiplier: float = 2.0


@dataclass(frozen=True)
class CooldownConfig:
    """Smart cooldown system settings (Enhanced B2).

    Consolidated in v3.132.2: single frozen definition. breakeven_range
    (list[float] pair) is now breakeven_range_low / breakeven_range_high
    (two separate floats). YAML key stays `breakeven_range: [low, high]`
    — loader parses the list into the pair at construction time. The
    actual consumer (entry_pipeline.py) always reads .low/.high; the
    list form was vestigial.
    """

    enabled: bool = True
    consecutive_losses_threshold: int = 3
    min_loss_dollars: float = -3.0
    cooldown_duration_minutes: int = 30
    exclude_breakeven: bool = True
    breakeven_range_low: float = -0.50
    breakeven_range_high: float = 0.50
    loss_window_hours: float = 4.0


# =============================================================================
# OVERNIGHT HOLDING
# =============================================================================


@dataclass
class OvernightStockConfig:
    """Overnight holding settings for stocks."""

    hold_monday: bool = True
    hold_tuesday: bool = True
    hold_wednesday: bool = True
    hold_thursday: bool = True
    hold_friday: bool = False  # Never hold over weekend
    friday_close_time: str = "15:30"  # Close all stocks by 3:30 PM ET
    friday_close_minutes_before: int = 30  # Close N min before each market's close
    friday_close_times: dict[str, str] = field(default_factory=lambda: {"default": "15:30"})
    allow_overnight_stocks: bool = True  # Skip EOD close Mon-Thu for stocks
    protective_close_loss_pct: float = -2.0  # Force EOD close if unrealized loss > 2%
    protective_close_vix: float = 30.0  # Force EOD close if VIX > 30


@dataclass
class OvernightCryptoConfig:
    """Overnight holding settings for crypto."""

    ignore_day_of_week: bool = True  # Crypto is 24/7, no day-based rules
    keep_existing_24h_max: bool = True  # Preserve existing 24h max hold time


@dataclass
class OvernightLossVolatilityConfig:
    """Protective close rule: close if losing + high volatility."""

    enabled: bool = False
    min_loss_pct: float = 0.0  # Position must be in loss (P&L < 0%)
    vix_threshold: float = 25.0  # VIX > 25 = high volatility
    atr_percentile: int = 80  # Or ATR > 80th percentile


@dataclass
class OvernightFlatPositionConfig:
    """Protective close rule: close flat positions."""

    enabled: bool = False
    max_movement_pct: float = 0.5  # Position moved < +/-0.5%
    min_hold_hours: int = 4  # After holding 4+ hours


@dataclass
class OvernightProtectiveConfig:
    """Protective close rules for overnight holding."""

    enabled: bool = False
    loss_volatility: OvernightLossVolatilityConfig = field(
        default_factory=OvernightLossVolatilityConfig
    )
    flat_position: OvernightFlatPositionConfig = field(default_factory=OvernightFlatPositionConfig)


@dataclass
class OvernightFinancingConfig:
    """Estimated overnight financing costs (bps per day on notional value).

    IB charges: benchmark rate (~4.3%) + spread (1.5%) = ~5.8% p.a.
    These are display-only estimates — actual IB charges may vary.
    """

    stocks_bps: float = 1.6  # ~5.8% p.a. (benchmark + 1.5%)
    futures_bps: float = 0.0  # No swap (daily settlement)
    forex_bps: float = 1.0  # Average swap estimate
    cfd_bps: float = 1.6  # Same as stocks
    crypto_bps: float = 3.0  # Exchange financing estimate


@dataclass
class OvernightHoldingConfig:
    """Overnight holding strategy configuration.

    Captures overnight gains while maintaining protective rules:
    - Stocks: Hold Mon-Thu overnight, close Friday only
    - Crypto: Hold indefinitely (24/7 market)
    - Protective rules: Close losing+volatile or flat positions
    """

    enabled: bool = True
    stocks: OvernightStockConfig = field(default_factory=OvernightStockConfig)
    crypto: OvernightCryptoConfig = field(default_factory=OvernightCryptoConfig)
    protective_close: OvernightProtectiveConfig = field(default_factory=OvernightProtectiveConfig)
    # F045: YAML key is `overnight_financing` (see config.yaml); loader.py:780
    # bridges the name. Renaming the dataclass field would break that mapping.
    financing: OvernightFinancingConfig = field(default_factory=OvernightFinancingConfig)


# =============================================================================
# PORTFOLIO-SPECIFIC: SMART
# =============================================================================


@dataclass
class SmartConfig:
    """SMART portfolio settings (A1-A5 advanced trading features)."""

    partial_exit_pct: float = 1.5  # CPCV 2026-02-18: lowered from 2.5
    momentum_bars: int = 0  # A2: DISABLED (late entries miss moves)
    volume_multiplier: float = 1.3  # A3: Volume > N x average
    max_hold_hours: int = 720  # A4: Exit after N hours (v3.56.0: was 48)
    min_partial_exit_shares: float = 0.01  # Minimum shares for partial exits
    partial_exit_fraction: float = 0.5  # Fraction of position to close on partial exit
    time_exit_min_profit_pct: float = 1.0  # Min profit % to hold past max_hold_hours
    dynamic_sizing_enabled: bool = False  # A5: DISABLED (score-size correlation non-linear)
    score_size_excellent: int = 80  # Score >= 80: 100% of base size
    score_size_good: int = 60  # Score >= 60: 75% of base size
    score_size_fair: int = 40  # Score >= 40: 50% of base size


# =============================================================================
# PORTFOLIO-SPECIFIC: CARVER
# =============================================================================


@dataclass
class CarverConfig:
    """CARVER portfolio settings (Volatility Targeting + Kelly + Transitions)."""

    # ATR-based position sizing
    atr_risk_pct: float = 1.0  # Risk 1% of equity per trade
    atr_multiplier: float = 1.5  # Stop at 1.5x ATR distance
    max_position_pct: float = 0.15  # Capped same as global (was 0.2)
    # Half-Kelly criterion
    kelly_min_trades: int = 20  # Minimum trades before using Kelly
    kelly_default_fraction: float = 0.02  # Default 2% if not enough trades
    kelly_max_fraction: float = 0.10  # CPCV 2026-02-13 rerun: Half-Kelly optimal
    # Transition state multipliers
    bull_early_multiplier: float = 1.0
    bull_established_multiplier: float = 1.0
    bull_late_multiplier: float = 0.5
    bear_early_multiplier: float = 1.0
    bear_established_multiplier: float = 1.0
    bear_late_multiplier: float = 0.5
    sideways_multiplier: float = 0.7
    # Transition detection thresholds
    early_transition_days: int = 5
    late_bull_rsi: float = 70.0
    late_bear_rsi: float = 30.0
    late_bull_sma_extension: float = 1.05
    late_bear_sma_extension: float = 0.95


# =============================================================================
# PORTFOLIO-SPECIFIC: MAX (CPCV-optimized)
# =============================================================================


@dataclass(frozen=True)
class MaxEntryConfig:
    """MAX portfolio entry thresholds for a single asset class.

    Consolidated in v4.0.0 from MaxEntryAssetConfig (alias below).
    """

    min_quality: str = "GOOD"
    min_score: int = 45  # Staged CPCV 2026-02-16
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0
    rr_normal_vol: float = 1.7  # CPCV 2026-02-14
    rr_low_vol: float = 1.2
    min_rr_ratio: float = 1.2


# Backward-compat alias (deprecated — use MaxEntryConfig)
MaxEntryAssetConfig = MaxEntryConfig


@dataclass
class MaxTrailingConfig:
    """MAX portfolio trailing stop ATR multipliers."""

    crypto: float = 2.0  # CPCV 2026-02-14: matches global 2.0
    stock: float = 2.5  # CPCV 2026-02-14: widened from 2.0
    leveraged: float = 3.0


@dataclass
class MaxBreakevenConfig:
    """MAX portfolio breakeven thresholds by asset class."""

    crypto_pct: float = 1.25  # Staged CPCV 2026-02-16: raised from 0.75
    stock_pct: float = 0.5  # CPCV 2026-02-16


@dataclass
class MaxPartialExitConfig:
    """MAX portfolio partial exit settings."""

    crypto_pct: float = 1.5  # Staged CPCV 2026-02-16: lowered from 2.0
    stock_pct: float = 2.0  # CPCV 2026-02-13 rerun
    exit_fraction: float = 0.5


@dataclass
class MaxTieredAssetConfig:
    """MAX portfolio tiered trailing for a single asset class."""

    tier1_profit_pct: float = 2.0
    tier1_multiplier: float = 1.2
    tier2_profit_pct: float = 4.0
    tier2_multiplier: float = 0.85


@dataclass
class MaxTieredConfig:
    """MAX portfolio tiered trailing settings."""

    enabled: bool = True
    crypto: MaxTieredAssetConfig = field(default_factory=MaxTieredAssetConfig)
    stock: MaxTieredAssetConfig = field(default_factory=MaxTieredAssetConfig)


@dataclass
class MaxSizingConfig:
    """MAX portfolio position sizing settings."""

    use_carver: bool = True
    atr_risk_pct: float = 1.0
    kelly_enabled: bool = True
    kelly_min_trades: int = 20
    kelly_default: float = 0.02
    kelly_max: float = 0.10


@dataclass
class MaxTimeExitsConfig:
    """MAX portfolio time exit settings."""

    crypto_max_hold_hours: int = 24
    stock_max_hold_hours: int = 48


@dataclass(frozen=True)
class MaxConfig:
    """MAX portfolio settings (CPCV-optimized parameters).

    Consolidated in v3.132.4: flat structure. Previously the class held
    7 sub-configs (MaxTrailingConfig, MaxBreakevenConfig, etc.) that were
    not consumed anywhere in production — all callsites read
    config.max_portfolio.<flat-field> via TradingConfig. The sub-configs
    are kept in this module as deprecated DTOs (unreferenced) for one
    release before removal.

    YAML surface unchanged: max.trailing.*, max.breakeven.*,
    max.partial_exit.*, max.time_exits.* continue to be valid keys; the
    loader flattens them into the fields below. Sections max.tiered and
    max.sizing are currently silenced (their values duplicate CarverConfig
    / ExitConfig defaults).
    """

    enabled: bool = True
    # Entry thresholds per asset class
    entry_crypto: MaxEntryConfig = field(
        default_factory=lambda: MaxEntryConfig(
            min_score=45,
            rr_high_vol=2.0,
            rr_normal_vol=1.7,
            rr_low_vol=1.2,
        )
    )
    entry_stock: MaxEntryConfig = field(
        default_factory=lambda: MaxEntryConfig(
            min_score=40,
            rr_high_vol=2.0,
            rr_normal_vol=1.9,
            rr_low_vol=1.5,
            min_rr_ratio=1.5,
        )
    )
    # Trailing stops (ATR multipliers)
    trailing_crypto: float = 2.0
    trailing_stock: float = 2.5
    trailing_leveraged: float = 3.0
    # Breakeven thresholds
    breakeven_crypto_pct: float = 1.25
    breakeven_stock_pct: float = 0.5
    # Partial exit settings
    partial_exit_crypto_pct: float = 1.5
    partial_exit_stock_pct: float = 2.0
    partial_exit_fraction: float = 0.5
    # Time exits
    crypto_max_hold_hours: int = 24
    stock_max_hold_hours: int = 48
    # Sizing
    use_carver_sizing: bool = True


# =============================================================================
# PER-PORTFOLIO EXIT OVERRIDES (CPCV 2026-02-13)
# =============================================================================


@dataclass(frozen=True)
class MarketExitOverrides:
    """Per-market exit parameter overrides within a portfolio (v3.56.1).

    Used by per-market-per-portfolio config: e.g. HYBRID us_stock breakeven
    differs from HYBRID crypto breakeven.  None = use portfolio-level default.

    Consolidated in v4.0.0: single definition; frozen (config not mutated).
    """

    breakeven_pct: float | None = None
    stop_atr_minimum: float | None = None
    partial_exit_pct: float | None = None


@dataclass(frozen=True)
class PortfolioExitOverrides:
    """Per-portfolio exit parameter overrides. None = use global default.

    CPCV optimization finds different optimal trailing/breakeven/tiered
    values per portfolio. This dataclass stores the overrides for portfolios
    that differ from the global ``exit`` settings.

    Consolidated in v4.0.0: single definition; frozen (config not mutated).
    """

    trailing_stock: float | None = None
    trailing_crypto: float | None = None
    breakeven_pct: float | None = None
    tier1_profit_pct: float | None = None
    partial_exit_pct: float | None = None
    er_stock: float | None = None
    er_crypto: float | None = None
    stop_atr_minimum: float | None = None  # Floor on stop ATR mult (v3.56.0)
    max_entries_per_day: int | None = None  # None = no limit
    market_overrides: dict[str, MarketExitOverrides] = field(default_factory=dict)


@dataclass
class ScoreThresholdsConfig:
    """Entry score thresholds per portfolio."""

    conservative_quality: str = "GOOD"
    conservative_score: int = 45  # Staged CPCV 2026-02-16
    hybrid_quality: str = "GOOD"
    hybrid_score: int = 45  # Staged CPCV 2026-02-16
    smart_quality: str = "GOOD"
    smart_score: int = 45  # Staged CPCV 2026-02-16
    carver_quality: str = "GOOD"
    carver_score: int = 45  # Staged CPCV 2026-02-16
    min_risk_reward: float = 1.2
    min_efficiency_ratio: float = 0.2


# =============================================================================
# CRYPTO
# =============================================================================


@dataclass
class CryptoFiltersConfig:
    """Crypto-specific filter overrides."""

    min_score: int = 55
    min_rr_ratio: float = 1.1
    momentum_bars: int = 1
    volume_multiplier: float = 1.3
    use_regime_filter: bool = False
    min_efficiency_ratio: float = 0.30


@dataclass(frozen=True)
class CryptoConfig:
    """Crypto evaluation settings.

    Consolidated in v3.132.2: flat structure (filters inlined).
    CryptoFiltersConfig kept for YAML-loading helper but no longer a
    sub-config. Production code (entry_filters, backtests) always reads
    the flat fields directly — the nested form was decorative.
    """

    correlation_threshold: float = 0.90
    max_hold_hours: int = 96
    # Filter fields (formerly nested under CryptoFiltersConfig)
    min_score: int = 55
    min_rr_ratio: float = 1.1
    momentum_bars: int = 1
    volume_multiplier: float = 1.3
    use_regime_filter: bool = False
    min_efficiency_ratio: float = 0.30
    priority: list[str] = field(
        default_factory=lambda: [
            "BTC-USD",
            "ETH-USD",
            "SOL-USD",
            "AVAX-USD",
            "LINK-USD",
            "AAVE-USD",
            "LTC-USD",
            "BCH-USD",
            "XRP-USD",
            "ADA-USD",
            "DOGE-USD",
            "SUI-USD",
        ]
    )


@dataclass(frozen=True)
class USStocksConfig:
    """US stocks stricter entry filters (due to poor 23.5% WR).

    Consolidated in v4.0.0 from USStocksEntryConfig (alias below).
    """

    min_score: int = 50
    min_efficiency_ratio: float = 0.20
    require_sector_regime: bool = True


# Backward-compat alias (deprecated — use USStocksConfig)
USStocksEntryConfig = USStocksConfig


# =============================================================================
# FUTURES / FOREX / CFD
# =============================================================================


@dataclass(frozen=True)
class MetFuturesLimits:
    """CME Micro Ether Futures (MET) settings.

    Consolidated in v4.0.0 from MetFuturesConfig (alias below).
    ``max_hold_hours`` carried here (was on parent ``FuturesConfig``)
    so the trading engine can read it directly.
    """

    enabled: bool = True
    multiplier: float = 0.1  # ETH per contract
    margin_per_contract: float = 500.0  # Approximate initial margin USD
    commission_per_contract: float = 0.25  # Per side commission
    commission_min: float = 0.50  # Minimum commission per order
    roll_days_before_expiry: int = 5  # Auto-roll N days before expiry
    max_hold_hours: int = 720  # Time exit for non-crypto futures


# Backward-compat alias (deprecated — use MetFuturesLimits)
MetFuturesConfig = MetFuturesLimits


@dataclass
class FuturesConfig:
    """Futures configuration (all contracts)."""

    mode: str = "paper"  # "paper" or "live"
    max_hold_hours: int = 720  # Time exit for non-crypto futures (v3.56.0: was 48)
    met: MetFuturesConfig = field(default_factory=MetFuturesConfig)


@dataclass(frozen=True)
class ForexLimits:
    """Forex configuration.

    Consolidated in v4.0.0 from ForexConfig (alias below).
    """

    mode: str = "paper"  # "paper" or "live"
    commission_bps: float = 0.20  # Basis points on notional
    commission_min: float = 2.00  # Minimum commission per order ($)
    max_hold_hours: int = 720  # Time exit for forex positions (v3.56.0: was 48)
    trailing_atr_multiplier: float = 2.0  # ATR trailing stop multiplier


# Backward-compat alias (deprecated — use ForexLimits)
ForexConfig = ForexLimits


@dataclass(frozen=True)
class CfdLimits:
    """CFD index configuration.

    Consolidated in v4.0.0 from CfdConfig (alias below).
    """

    mode: str = "paper"  # "paper" or "live"
    max_hold_hours: int = 720  # Time exit for CFD positions (v3.56.0: was 48)
    margin_buffer: float = 1.2  # Buffer multiplier for margin
    trailing_atr_multiplier: float = 2.0  # ATR trailing stop multiplier
    max_notional_pct: float = 100.0  # Cap notional at 100% of equity


# Backward-compat alias (deprecated — use CfdLimits)
CfdConfig = CfdLimits


# =============================================================================
# MARKET DATA
# =============================================================================


@dataclass
class IBKRConfig:
    """Interactive Brokers connection settings."""

    host: str = "127.0.0.1"
    port: int = (
        4002  # 4002=Gateway Paper (default), 4001=Gateway Live, 7497=TWS Paper, 7496=TWS Live
    )
    client_id: int = 1
    timeout: int = 30
    auto_reconnect: bool = True
    max_reconnect_attempts: int = 5
    readonly: bool = False


@dataclass
class RateLimitConfig:
    """Rate limiting settings for API calls."""

    yahoo_max_per_minute: int = 30
    ibkr_max_per_second: int = 50
    backoff_base_seconds: float = 1.0


@dataclass
class DataSourceConfig:
    """Data source configuration with IBKR + Yahoo fallback."""

    primary: str  # 'ibkr', 'yahoo', or 'auto'
    ibkr: IBKRConfig
    fallback_enabled: bool = True
    fallback_log: bool = True
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)


@dataclass
class MarketHoursConfig:
    """Market hours and volatility window settings."""

    us_open: str = "09:30"
    us_close: str = "16:00"
    avoid_opening_minutes: int = 30
    avoid_closing_minutes: int = 30
    eod_close_minutes: int = 15  # Close positions N min before market close
    avoid_lunch_start: str = "12:00"
    avoid_lunch_end: str = "12:45"
    friday_early_close: str = "14:00"


@dataclass
class CurrencyConfig:
    """Currency conversion rates for international stocks.

    Maps exchange suffix (e.g. '.T', '.L') to USD conversion rate.
    Rates represent: 1 local currency unit = X USD.
    """

    rates: dict[str, float] = field(
        default_factory=lambda: {
            ".T": 0.0067,
            ".HK": 0.128,
            ".L": 0.0127,
            ".PA": 1.08,
            ".DE": 1.08,
            ".MI": 1.08,
            ".MC": 1.08,
            ".AS": 1.08,
            ".SW": 1.12,
            ".SI": 0.74,
            ".NS": 0.012,
            ".KS": 0.00077,
            ".AX": 0.65,
            ".JO": 0.055,
            ".SN": 0.0011,
            ".BA": 0.001,
        }
    )


# =============================================================================
# INDICATORS & SCORING
# =============================================================================


@dataclass
class IndicatorsConfig:
    """Technical indicator settings."""

    # Standard periods
    atr_period: int = 14
    efficiency_ratio_period: int = 10
    rsi_period: int = 14
    sma_fast: int = 20
    sma_medium: int = 50
    sma_slow: int = 200
    volume_avg_bars: int = 21
    min_trend_bars: int = 50
    # EMA periods for unified scorer
    ema_fast: int = 9
    ema_medium: int = 21
    ema_trend: int = 50
    # MACD settings
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    # Bollinger Bands settings
    bollinger_period: int = 20
    bollinger_std: float = 2.0
    # Rate of Change periods
    roc_short: int = 5
    roc_medium: int = 10
    roc_long: int = 20
    # OBV settings
    obv_ema_period: int = 20
    # KAMA settings
    kama_fast: int = 2
    kama_slow: int = 30
    kama_slope_bars: int = 5
    # ADX threshold
    adx_trend_threshold: int = 30


@dataclass
class PerMarketIndicatorParams:
    """Per-market indicator parameter overrides. None = use global default."""

    ema_fast: int | None = None
    ema_medium: int | None = None
    ema_trend: int | None = None
    macd_fast: int | None = None
    macd_slow: int | None = None
    macd_signal: int | None = None
    rsi_period: int | None = None
    bollinger_period: int | None = None
    bollinger_std: float | None = None
    roc_short: int | None = None
    roc_medium: int | None = None
    roc_long: int | None = None
    obv_ema_period: int | None = None
    volume_avg_bars: int | None = None
    er_period: int | None = None
    kama_fast: int | None = None
    kama_slow: int | None = None
    kama_slope_bars: int | None = None


@dataclass
class ScoringWeightsConfig:
    """Score component weights (must sum to 1.0)."""

    trend: float = 0.35
    momentum: float = 0.30
    volatility: float = 0.15
    volume: float = 0.15
    reversion: float = 0.05


@dataclass
class ScoringConfig:
    """Signal scoring configuration."""

    weights_trending: ScoringWeightsConfig = field(default_factory=ScoringWeightsConfig)
    weights_ranging: ScoringWeightsConfig = field(
        default_factory=lambda: ScoringWeightsConfig(
            trend=0.25, momentum=0.25, volatility=0.15, volume=0.15, reversion=0.20
        )
    )
    quality_excellent: int = 60
    quality_good: int = 40
    quality_fair: int = 20


@dataclass
class SignalThresholdsConfig:
    """Signal scoring thresholds (score range -100 to +100)."""

    strong_long: int = 40
    long: int = 15
    neutral_low: int = -14
    short: int = -39
    strong_short: int = -40


# =============================================================================
# REGIME
# =============================================================================


@dataclass
class RegimeConfig:
    """Market regime detection settings."""

    # Cache settings
    global_cache_minutes: int = 5
    sector_cache_minutes: int = 10
    # Data fetching
    spy_data_days: int = 250
    vix_fetch_period: str = "5d"
    btc_volatility_period: str = "30d"
    # Defaults when fetch fails
    default_vix_level: float = 20.0
    default_btc_volatility: float = 3.0
    # Breadth thresholds
    breadth_bull_threshold: int = 60
    breadth_bear_threshold: int = 40
    # BTC volatility thresholds
    btc_volatility_extreme: float = 6.0
    btc_volatility_high: float = 4.0
    btc_volatility_normal: float = 2.0
    # Minimum data rows
    min_btc_data_rows: int = 100
    min_stock_data_rows: int = 200


# =============================================================================
# TELEGRAM
# =============================================================================


@dataclass
class TelegramConfig:
    """Telegram display settings."""

    max_signals_display: int = 10
    trend_indicator_threshold: int = 1
    rate_limit_seconds: int = 2
    drawdown_alert_thresholds: list[int] = field(default_factory=lambda: [2, 5, 10])
    drawdown_check_interval_seconds: int = 900  # 15 minutes
    notification_check_interval_seconds: int = 30
    startup_delay_seconds: int = 3
    daily_summary_hour: int = 18
    max_positions_per_portfolio: int = 5
    max_positions_summary: int = 3
    max_trades_display: int = 8
    # 2026-01-31: Fixed default to match config.yaml (was 5, now 6)
    max_signals_per_market: int = 6
    send_timeout_seconds: int = 10
    # 2026-01-31: Added missing fields from config.yaml
    max_signals_nav: int = 10  # Max signals in nav callback
    max_sectors_display: int = 10  # Max sectors in /sectors command
    file_timeout_seconds: int = 10  # Timeout for file read operations
    drawdown_first_check_seconds: int = 60  # First drawdown check after startup
    notification_first_check_seconds: int = 10  # First notification check after startup
    analysis_days: int = 45  # Days of data for /check analysis
    min_bars_analysis: int = 100  # Minimum bars required for analysis
    # 2026-01-31: Added performance tuning fields
    state_cache_ttl_seconds: int = 5  # State cache freshness
    rate_limit_cleanup_seconds: int = 3600  # Rate limit cache cleanup interval
    button_callback_timeout_seconds: int = 30  # Button callback processing timeout


# =============================================================================
# INFRASTRUCTURE
# =============================================================================


@dataclass
class TimingConfig:
    scan_interval_seconds: int
    cooldown_minutes: int
    price_cache_seconds: int
    kill_switch_sleep_seconds: int
    emergency_halt_sleep_seconds: int
    config_check_interval_seconds: int = 300  # How often to check for config changes
    # HIGH FIX: Added missing fields from config.yaml
    file_lock_timeout: int = 10  # Timeout for file lock operations
    thread_timeout: int = 10  # Timeout for thread/future operations
    correlation_cache_seconds: int = (
        600  # Cache TTL for correlation calculations (match config.yaml)
    )


@dataclass
class ConstantsConfig:
    trading_days_per_year: int
    # HIGH FIX: Added missing fields from config.yaml
    min_shares: float = 0.01  # Minimum shares for partial exits
    tick_size_default: float = 0.01  # Default tick size (US stocks/crypto)
    tick_size_european: float = 0.001  # Tick size for European stocks
    batch_timeout_seconds: int = 180  # Timeout for batch operations
    health_check_interval_seconds: int = 300  # Interval between health checks


@dataclass
class LoggingConfig:
    """Logging settings."""

    level: str = "INFO"
    file: str = "logs/paper_trader_v4.log"
    format: str = "%(asctime)s [%(levelname)s] %(message)s"
    json_format: bool = False  # Structured JSON logging (machine-parseable)
    max_size_mb: int = 5  # Rotate main log at this size
    backup_count: int = 3  # Number of backup files to keep
    decisions_max_size_mb: int = 10  # Rotate decisions.jsonl at this size
    decisions_backups: int = 3  # Number of decision backups


@dataclass
class DaemonConfig:
    """Daemon watchdog and paper trader settings."""

    check_interval_seconds: int = 30
    heartbeat_timeout_seconds: int = 900  # Must be > scan cycle (~660s)
    restart_delay_seconds: int = 5
    # Paper trader daemon settings
    cleanup_interval_seconds: int = 3600  # Periodic cleanup interval (1 hour)
    cleanup_threshold_hours: int = 24  # Remove data older than this
    scan_interval_seconds: int = 300  # Default scan interval (5 minutes)
    heartbeat_interval_seconds: int = 60  # Heartbeat update interval


@dataclass
class PathsConfig:
    data_dir: Path
    logs_dir: Path
    state_file: Path
    signals_file: Path
    decisions_file: Path
    heartbeat_file: Path
    watchlist_file: Path
    kill_switch_file: Path


@dataclass
class CommissionRates:
    rate_pct: float | None = None
    per_share: float | None = None
    min_usd: float = 1.0
    max_pct: float | None = None
    spread_pct: float = 0.0
    slippage_pct: float = 0.0


# =============================================================================
# IB LIVE V4
# =============================================================================


@dataclass
class IBDataSourceConfig:
    """IB Live data source settings (IB vs Yahoo OHLCV)."""

    prefer_ib: bool = False
    cache_ttl_seconds: int = 300
    ib_timeout_seconds: int = 15
    pacing_limit: int = 55


# =============================================================================
# SIGNAL-AWARE TRAILING (V1 + V2)
# =============================================================================


@dataclass(frozen=True)
class SignalAwareTrailingConfig:
    """Signal-aware trailing stop settings (V1 - disabled by default)."""

    enabled: bool = False
    portfolios: list[str] = field(default_factory=lambda: ["hybrid", "smart", "carver"])
    max_resets_per_position: int = 2
    cooldown_minutes: int = 30
    min_score_for_reset: int = 20


@dataclass(frozen=True)
class SignalAwareTrailingV2Config:
    """Signal-aware trailing V2: exit only if opposing signal exists."""

    enabled: bool = True
    portfolios: list[str] = field(default_factory=lambda: ["hybrid", "smart", "carver"])
    max_holds_per_position: int = 3
    cooldown_minutes: int = 30
    min_opposing_score: int = 25


# =============================================================================
# IB EXECUTOR (v3.103.0 unified executor integration)
# =============================================================================


@dataclass(frozen=True)
class IBExecutorConfig:
    """Configuration for unified IB executor integration."""

    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 7497
    client_id: int = 10
    bracket_order_timeout: int = 30
    contract_cache_ttl: int = 86400
    use_native_trailing: bool = False
    dry_run: bool = False


# =============================================================================
# ENTRY CONFIG
# =============================================================================


@dataclass(frozen=True)
class EntryThresholds:
    """Entry score/quality thresholds for a single portfolio.

    Consolidated in v4.0.0 from EntryPortfolioConfig (alias below).
    F031: defaults aligned with YAML + production 45 (not the looser 40).
    """

    min_quality: str = "GOOD"
    min_score: int = 45


# Backward-compat alias (deprecated — use EntryThresholds)
EntryPortfolioConfig = EntryThresholds


@dataclass(frozen=True)
class EntryConfig:
    """Consolidated entry configuration for all portfolios.

    Groups per-portfolio thresholds, hybrid crypto/stock dynamic R:R,
    US stocks stricter filters, and common filters.
    """

    conservative: EntryPortfolioConfig = field(
        default_factory=lambda: EntryPortfolioConfig(min_score=45)  # Staged CPCV 2026-02-16
    )
    hybrid: EntryPortfolioConfig = field(
        default_factory=lambda: EntryPortfolioConfig(min_score=45)  # Staged CPCV 2026-02-16
    )
    smart: EntryPortfolioConfig = field(
        default_factory=lambda: EntryPortfolioConfig(min_score=45)  # Staged CPCV 2026-02-16
    )
    carver: EntryPortfolioConfig = field(
        default_factory=lambda: EntryPortfolioConfig(min_score=45)  # Staged CPCV 2026-02-16
    )
    us_stocks: USStocksEntryConfig = field(default_factory=USStocksEntryConfig)
    min_risk_reward: float = 1.2
    min_efficiency_ratio: float = 0.2


# =============================================================================
# MARKET PRIORITY & EXCLUSIONS
# =============================================================================


@dataclass(frozen=True)
class MarketPriorityConfig:
    """Market scanning priority order based on performance analysis."""

    order: list[str] = field(
        default_factory=lambda: ["international", "leveraged", "crypto", "us_stocks"]
    )


@dataclass(frozen=True)
class ExcludedSymbolsConfig:
    """Symbols excluded from trading based on backtest results."""

    quantum: list[str] = field(default_factory=lambda: ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"])
    crypto: list[str] = field(default_factory=lambda: ["DOGE-USD", "GALA-USD", "ETC-USD"])
    stocks: list[str] = field(default_factory=lambda: ["BP.L", "GSK.L", "IAG.L", "MKS.L", "MRO.L"])

    @property
    def all_excluded(self) -> list[str]:
        """Return all excluded symbols as a flat list."""
        return list(self.quantum) + list(self.crypto) + list(self.stocks)


# =============================================================================
# BACKTEST
# =============================================================================


@dataclass(frozen=True)
class BacktestDecisionLoggingConfig:
    """Backtest decision logging settings."""

    enabled: bool = True
    output_dir: str = "backtests/logs"
    max_size_mb: int = 100


@dataclass(frozen=True)
class BacktestSlippageConfig:
    """Non-linear slippage model for backtests."""

    model: str = "non_linear"
    base_pct: float = 0.0002
    impact_multiplier: float = 0.1
    size_threshold: float = 0.01
    crypto_penalty: float = 0.0002
    leveraged_penalty: float = 0.0001
    max_slippage_pct: float = 0.01


@dataclass(frozen=True)
class BacktestMonteCarloConfig:
    """Monte Carlo risk analysis settings for backtests."""

    enabled: bool = True
    num_simulations: int = 5000
    confidence_level: float = 0.95
    min_trades_required: int = 10


@dataclass(frozen=True)
class BacktestWalkForwardConfig:
    """Walk-forward validation settings for backtests."""

    enabled: bool = False
    train_months: int = 3
    test_months: int = 1
    step_months: int = 1
    min_train_trades: int = 20
    min_test_trades: int = 10
    max_overfitting_pct: int = 20


@dataclass(frozen=True)
class BacktestConfig:
    """Backtest engine settings."""

    initial_capital: float = 10000.0
    position_size_pct: float = 0.20
    max_positions: int = 5
    stop_loss_pct: float = 0.08
    take_profit_pct: float = 0.15
    max_bars_held: int = 50
    use_percentage_commission: bool = True
    commission_pct: float = 0.0014
    slippage_pct: float = 0.0002
    pyramiding: int = 1
    decision_logging: BacktestDecisionLoggingConfig = field(
        default_factory=BacktestDecisionLoggingConfig
    )
    slippage: BacktestSlippageConfig = field(default_factory=BacktestSlippageConfig)
    monte_carlo: BacktestMonteCarloConfig = field(default_factory=BacktestMonteCarloConfig)
    walk_forward: BacktestWalkForwardConfig = field(default_factory=BacktestWalkForwardConfig)


# =============================================================================
# API & DEFAULTS
# =============================================================================


@dataclass
class ApiConfig:
    """REST API server settings."""

    port: int = 8080
    host: str = "127.0.0.1"
    rate_limit_requests: int = 100
    rate_limit_window_seconds: int = 60
    max_request_size_mb: int = 10
    request_timeout_seconds: int = 30
    simulation_initial_capital: float = 10000.0
    simulation_commission_pct: float = 0.0014
    simulation_slippage_pct: float = 0.0002


@dataclass(frozen=True)
class DefaultsConfig:
    """Default values for the trading bot."""

    initial_capital: float = 10000.0
    sector_move_threshold: float = 1.5
    sector_exit_min_profit_pct: float = 2.0


# =============================================================================
# SCAN MARKETS
# =============================================================================


@dataclass
class ScanMarkets:
    """Which markets to scan for signals."""

    us_stocks: bool = True
    international: bool = True
    crypto: bool = False
    futures: bool = True
    forex: bool = True
    cfd_indices: bool = True
    leveraged_etfs: bool = True
