"""
TradingConfig - Single Source of Truth for all trading parameters.

Replaces 100+ module-level globals in paper_trader_v3.py with a single
injectable, frozen dataclass. Two factory methods:

    TradingConfig.from_config_yaml()   - production (reads config.yaml)
    TradingConfig.from_overrides()     - backtests/optimizer (custom values)

Design:
    - Frozen (immutable) to prevent accidental mutation during trading
    - All values are resolved at construction time (no lazy loading)
    - No I/O in the dataclass itself; factories handle file reading
    - Backtests can override any subset of parameters
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Any

from src.config.dataclasses import ScanMarkets
from src.core.commission import CommissionSchedule

if TYPE_CHECKING:
    from src.config import Config


@dataclass(frozen=True)
class USStocksConfig:
    """US stocks stricter entry filters (due to poor 23.5% WR)."""

    min_score: int = 50
    min_efficiency_ratio: float = 0.20
    require_sector_regime: bool = True


@dataclass(frozen=True)
class PositionLimits:
    """Position limits per portfolio."""

    max_total: int = 10
    max_stocks: int = 9
    max_us_stocks: int = 2
    max_international: int = 7
    max_crypto: int = 0
    max_crypto_weekend: int = 0
    max_futures: int = 4
    max_forex: int = 0
    max_cfds: int = 3
    max_position_pct: float = 15.0  # percentage (15 = 15%)
    min_position_value: float = 200.0  # reject positions below this USD value
    commission_threshold_pct: float = 1.5  # skip if round-trip commission > X% of value
    min_profit_fee_ratio: float = 3.0  # skip if expected target profit < Nx round-trip commission
    max_risk_at_stop_pct: float = 5.0  # skip if risk at stop > N% of equity


@dataclass(frozen=True)
class EntryThresholds:
    """Entry score/quality thresholds for a single portfolio."""

    min_quality: str = "GOOD"
    min_score: int = 40


@dataclass(frozen=True)
class ExitConfig:
    """ATR trailing stop multipliers and breakeven settings."""

    # ATR trailing multipliers
    atr_trail_stock: float = 2.0  # CPCV 2026-02-13 converged: majority 3/5 (SMART/CARVER/MAX)
    atr_trail_crypto: float = 2.0  # CPCV 2026-02-13 rerun: 4/5 converge
    atr_trail_leveraged: float = 3.0
    # Breakeven
    breakeven_pct: float = 1.0  # CPCV 2026-02-13 converged: majority 3/5 (SMART/CARVER/MAX)
    breakeven_buffer_multiplier: float = 1.2
    breakeven_ceiling_pct: float = 2.0
    # Tiered trailing
    tiered_enabled: bool = True
    tier1_profit_pct: float = 2.0
    tier1_multiplier: float = 1.2
    tier2_profit_pct: float = 4.0
    tier2_multiplier: float = 0.85


@dataclass(frozen=True)
class MarketExitOverrides:
    """Per-market exit parameter overrides within a portfolio (v3.56.1).

    Used by per-market-per-portfolio config: e.g. HYBRID us_stock breakeven
    differs from HYBRID crypto breakeven.  None = use portfolio-level default.
    """

    breakeven_pct: float | None = None
    stop_atr_minimum: float | None = None
    partial_exit_pct: float | None = None


@dataclass(frozen=True)
class PortfolioExitOverrides:
    """Per-portfolio exit parameter overrides (CPCV 2026-02-13).

    None = use the global ExitConfig default.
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


@dataclass(frozen=True)
class SmartConfig:
    """SMART portfolio specific settings (A1-A5)."""

    partial_exit_pct: float = 1.5  # CPCV 2026-02-18: lowered from 2.5
    momentum_bars: int = 0  # A2: DISABLED
    volume_multiplier: float = 1.3  # A3: Volume filter
    max_hold_hours: int = 720  # A4: Time exit (v3.56.0: was 48)
    min_partial_exit_shares: float = 0.01
    partial_exit_fraction: float = 0.5
    time_exit_min_profit_pct: float = 1.0
    # A5: Dynamic sizing
    dynamic_sizing_enabled: bool = False
    score_size_excellent: int = 80
    score_size_good: int = 60
    score_size_fair: int = 40


@dataclass(frozen=True)
class CarverConfig:
    """CARVER portfolio specific settings (volatility targeting + Kelly)."""

    atr_risk_pct: float = 1.0  # Risk 1% per trade
    atr_multiplier: float = 1.5  # Stop at 1.5x ATR
    max_position_pct: float = 15.0  # Capped same as global (was 20%)
    # Kelly
    kelly_min_trades: int = 20
    kelly_default_fraction: float = 0.02
    kelly_max_fraction: float = 0.10  # CPCV 2026-02-13 rerun: Half-Kelly
    # Transition multipliers
    bull_early_mult: float = 1.0
    bull_established_mult: float = 1.0
    bull_late_mult: float = 0.5
    bear_early_mult: float = 1.0
    bear_established_mult: float = 1.0
    bear_late_mult: float = 0.5
    sideways_mult: float = 0.7
    # Transition detection
    early_transition_days: int = 5
    late_bull_rsi: float = 70.0
    late_bear_rsi: float = 30.0
    late_bull_sma_extension: float = 1.05
    late_bear_sma_extension: float = 0.95


@dataclass(frozen=True)
class CryptoConfig:
    """Crypto-specific filter overrides."""

    max_hold_hours: int = 96
    correlation_threshold: float = 0.90
    min_score: int = 55
    min_rr_ratio: float = 1.1
    momentum_bars: int = 1
    volume_multiplier: float = 1.3
    use_regime_filter: bool = False
    min_efficiency_ratio: float = 0.30


@dataclass(frozen=True)
class CooldownConfig:
    """Smart cooldown system."""

    enabled: bool = True
    consecutive_losses_threshold: int = 3
    min_loss_dollars: float = -3.0
    cooldown_duration_minutes: int = 30
    exclude_breakeven: bool = True
    breakeven_range_low: float = -0.50
    breakeven_range_high: float = 0.50
    loss_window_hours: float = 4.0  # Only count losses within this window


@dataclass(frozen=True)
class HybridCryptoConfig:
    """HYBRID portfolio crypto path: same strategy as MAX crypto.

    Uses identical VIX-based dynamic R:R thresholds as MAX crypto.
    """

    min_score: int = 45  # Staged CPCV 2026-02-15: lowered from 50
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0  # Same as MAX crypto
    rr_normal_vol: float = 1.7  # CPCV 2026-02-14: raised from 1.3
    rr_low_vol: float = 1.2  # Same as MAX crypto


@dataclass(frozen=True)
class HybridStockConfig:
    """HYBRID portfolio stock path: CARVER filters + dynamic R:R.

    Stocks use CARVER entry filters but with VIX-based dynamic R:R
    instead of the static 1.2 threshold.
    """

    min_score: int = 45  # CPCV 2026-02-11: raised from 40
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0  # VIX > 25
    rr_normal_vol: float = 1.7  # CPCV 2026-02-14: raised from 1.5 (user override from CPCV 1.9)
    rr_low_vol: float = 1.2  # CPCV 2026-02-11: lowered from 1.4


@dataclass(frozen=True)
class MaxEntryConfig:
    """MAX portfolio entry thresholds per asset class."""

    min_quality: str = "GOOD"
    min_score: int = 45  # Staged CPCV 2026-02-16: all markets converge on 45
    # Dynamic R:R based on volatility
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0  # R:R when volatility HIGH
    rr_normal_vol: float = 1.7  # CPCV 2026-02-14: raised from 1.5 (MAX crypto)
    rr_low_vol: float = 1.2  # R:R when volatility LOW
    min_rr_ratio: float = 1.2  # Absolute minimum (fallback)


@dataclass(frozen=True)
class MaxConfig:
    """MAX portfolio specific settings (CPCV-optimized parameters).

    MAX uses differentiated parameters for crypto vs stocks based on
    CPCV optimization with 22 symbols and 10,368 parameter combinations.
    See: docs/CPCV_OPTIMIZATION_RESULTS_2026-01-27.md
    """

    enabled: bool = True

    # Entry thresholds per asset class (default_factory avoids frozen __post_init__)
    entry_crypto: MaxEntryConfig = field(
        default_factory=lambda: MaxEntryConfig(
            min_score=45,  # Staged CPCV 2026-02-16: all markets converge on 45
            rr_high_vol=2.0,
            rr_normal_vol=1.7,  # CPCV 2026-02-14: matches YAML
            rr_low_vol=1.2,
        )
    )
    entry_stock: MaxEntryConfig = field(
        default_factory=lambda: MaxEntryConfig(
            min_score=45,  # Staged CPCV 2026-02-16: all markets converge on 45
            rr_high_vol=2.5,
            rr_normal_vol=1.9,  # Staged CPCV 2026-02-16: confirmed optimal
            rr_low_vol=1.5,
        )
    )

    # Trailing stops (ATR multipliers)
    trailing_crypto: float = 2.0  # CPCV 2026-02-13 rerun: 4/5 converge
    trailing_stock: float = 2.5  # CPCV 2026-02-14: widened from 2.0
    trailing_leveraged: float = 3.0

    # Breakeven thresholds
    breakeven_crypto_pct: float = 1.25  # Staged CPCV 2026-02-16
    breakeven_stock_pct: float = 0.5  # CPCV 2026-02-16: lowered (5/7 markets)

    # Partial exit settings
    partial_exit_crypto_pct: float = 1.5  # Staged CPCV 2026-02-16
    partial_exit_stock_pct: float = 2.0  # CPCV 2026-02-13 converged
    partial_exit_fraction: float = 0.5

    # Time exits
    crypto_max_hold_hours: int = 24
    stock_max_hold_hours: int = 48

    # Sizing (same as CARVER)
    use_carver_sizing: bool = True


@dataclass(frozen=True)
class MetFuturesLimits:
    """CME Micro Ether Futures limits (frozen for trading engine)."""

    enabled: bool = True
    multiplier: float = 0.1  # ETH per contract
    margin_per_contract: float = 500.0  # Approximate initial margin USD
    commission_per_contract: float = 0.25  # Per side commission
    commission_min: float = 0.50  # Minimum commission per order
    roll_days_before_expiry: int = 5  # Auto-roll N days before expiry
    max_hold_hours: int = 720  # Time exit for non-crypto futures (v3.56.0: was 48)


@dataclass(frozen=True)
class ForexLimits:
    """Forex trading limits (frozen for trading engine)."""

    mode: str = "paper"  # "paper" or "live"
    commission_bps: float = 0.20
    commission_min: float = 2.00
    max_hold_hours: int = 720  # v3.56.0: was 48
    trailing_atr_multiplier: float = 2.0


@dataclass(frozen=True)
class CfdLimits:
    """CFD index trading limits (frozen for trading engine)."""

    mode: str = "paper"  # "paper" or "live"
    max_hold_hours: int = 720  # v3.56.0: was 48
    margin_buffer: float = 1.2
    trailing_atr_multiplier: float = 2.0
    max_notional_pct: float = 100.0  # Cap notional at 100% of equity


@dataclass(frozen=True)
class SignalAwareConfig:
    """Signal-aware trailing stop settings (V1 and V2)."""

    # V1: Reset trailing if signal supports
    v1_enabled: bool = False
    v1_max_resets: int = 2
    v1_cooldown_minutes: int = 30
    v1_min_score: int = 20
    # V2: Hold unless opposing signal
    v2_enabled: bool = True
    v2_max_holds: int = 3
    v2_cooldown_minutes: int = 30
    v2_min_opposing_score: int = 25
    # Portfolios that use signal-aware trailing
    portfolios: frozenset[str] = frozenset({"hybrid", "smart", "carver"})


@dataclass(frozen=True)
class RiskConfig:
    """Risk management settings."""

    min_risk_reward: float = 1.2
    min_efficiency_ratio: float = 0.2
    correlation_threshold_stock: float = 0.70
    daily_loss_limit_pct: float = -3.0
    emergency_drawdown_pct: float = 10.0
    min_correlation_data_points: int = 20
    min_correlation_combined: int = 10


@dataclass(frozen=True)
class SectorLimitsConfig:
    """Sector and asset-type position limits (CONSERVATIVE portfolio)."""

    max_per_sector: int = 2  # Max positions per sector
    max_quantum: int = 0  # Max quantum stocks (DISABLED)
    max_leveraged: int = 1  # Max leveraged ETFs


@dataclass(frozen=True)
class VixThresholdsConfig:
    """VIX-based trading thresholds and position multipliers."""

    # VIX level thresholds
    low: float = 15.0  # Below: Complacent market
    moderate: float = 20.0  # 15-20: Mild volatility
    elevated: float = 25.0  # 20-25: Elevated volatility
    high: float = 30.0  # Above 30: HIGH FEAR
    panic: float = 35.0  # Above 35: PANIC - exit only
    # Dynamic R:R VIX thresholds (used by MAX/HYBRID for entry R:R decisions)
    rr_high: float = 25.0  # VIX > this: use rr_high_vol
    rr_low: float = 15.0  # VIX < this: use rr_low_vol
    # Position size multipliers when VIX is elevated/high
    elevated_position_mult: float = 0.50  # 50% size when VIX > elevated
    high_position_mult: float = 0.25  # 25% size when VIX > high


@dataclass(frozen=True)
class AutoBlacklistConfig:
    """Auto-blacklist symbols with poor rolling performance."""

    enabled: bool = True
    consecutive_losses: int = 4
    loss_threshold: float = -100.0
    lookback_trades: int = 20
    cooldown_hours: float = 168.0  # 1 week


def _safe_pct_convert(value: float) -> float:
    """Convert a percentage value to whole-number form, capped at 100.

    Handles two input conventions from config YAML:
    - Values <= 1.0 are treated as fractions (e.g. 0.15 = 15%) and
      multiplied by 100.
    - Values > 1.0 are treated as already-whole percentages (e.g. 15.0 = 15%)
      and returned as-is.

    In both cases the result is capped at 100.0.
    """
    if value > 1.0:
        # Already a percentage (e.g. 20 meaning 20%), don't multiply
        return min(value, 100.0)
    return min(value * 100, 100.0)


def _classify_market(symbol: str, leveraged_set: frozenset[str] | None = None) -> str:
    """Map symbol to CPCV market category key.

    Used by per-market-per-portfolio overrides (v3.56.1).
    Categories match SimConfig/MarketParams field names.

    Args:
        symbol: Trading symbol.
        leveraged_set: Config's leveraged ETF set. Passed to is_leveraged_etf()
                       so classification matches the config's definition.
    """
    if not symbol:
        return ""
    from src.core.symbol_registry import (
        is_asian,
        is_cfd_index,
        is_crypto,
        is_crypto_futures,
        is_emerging,
        is_european,
        is_forex,
        is_futures,
        is_leveraged_etf,
    )

    if is_crypto(symbol) or is_crypto_futures(symbol):
        return "crypto"
    if is_futures(symbol):
        return "futures"
    if is_forex(symbol):
        return "forex"
    if is_cfd_index(symbol):
        return "cfd"
    if is_leveraged_etf(symbol, leveraged_set):
        return "leveraged"
    if is_european(symbol):
        return "european"
    if is_asian(symbol):
        return "asian"
    if is_emerging(symbol):
        return "emerging"
    return "us_stock"


@dataclass(frozen=True)
class TradingConfig:
    """
    Complete trading configuration - immutable after construction.

    Contains ALL parameters needed by the trading engine, exit engine,
    entry filters, and position sizers.

    Usage:
        # Production
        config = TradingConfig.from_config_yaml()

        # Backtest with custom ATR trail
        config = TradingConfig.from_overrides(
            exit=ExitConfig(atr_trail_stock=2.0, atr_trail_crypto=1.5)
        )

        # Optimizer sweep
        for trail in [1.0, 1.5, 2.0, 2.5]:
            config = TradingConfig.from_overrides(
                exit=ExitConfig(atr_trail_stock=trail)
            )
    """

    # Sub-configs
    positions: PositionLimits = field(default_factory=PositionLimits)
    exit: ExitConfig = field(default_factory=ExitConfig)
    smart: SmartConfig = field(default_factory=SmartConfig)
    carver: CarverConfig = field(default_factory=CarverConfig)
    max_portfolio: MaxConfig = field(default_factory=MaxConfig)  # MAX portfolio settings
    hybrid_crypto: HybridCryptoConfig = field(
        default_factory=HybridCryptoConfig
    )  # HYBRID crypto path dynamic R:R
    hybrid_stock: HybridStockConfig = field(
        default_factory=HybridStockConfig
    )  # HYBRID stock path dynamic R:R
    crypto: CryptoConfig = field(default_factory=CryptoConfig)
    cooldown: CooldownConfig = field(default_factory=CooldownConfig)
    signal_aware: SignalAwareConfig = field(default_factory=SignalAwareConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    sector_limits: SectorLimitsConfig = field(default_factory=SectorLimitsConfig)
    vix: VixThresholdsConfig = field(default_factory=VixThresholdsConfig)
    commissions: CommissionSchedule = field(default_factory=CommissionSchedule.from_production)
    met_futures: MetFuturesLimits = field(default_factory=MetFuturesLimits)
    forex: ForexLimits = field(default_factory=ForexLimits)
    cfd: CfdLimits = field(default_factory=CfdLimits)
    us_stocks: USStocksConfig = field(default_factory=USStocksConfig)
    futures_mode: str = "paper"  # "paper" or "live"
    scan_markets: ScanMarkets = field(default_factory=ScanMarkets)
    auto_blacklist: AutoBlacklistConfig = field(default_factory=AutoBlacklistConfig)

    # Per-portfolio exit overrides (CPCV 2026-02-13)
    portfolio_exit_overrides: dict[str, PortfolioExitOverrides] = field(default_factory=dict)

    # Entry thresholds per portfolio
    entry_conservative: EntryThresholds = field(
        default_factory=lambda: EntryThresholds(
            min_quality="GOOD", min_score=45
        )  # Staged CPCV 2026-02-16
    )
    entry_hybrid: EntryThresholds = field(
        default_factory=lambda: EntryThresholds(
            min_quality="GOOD", min_score=45
        )  # Staged CPCV 2026-02-16
    )
    entry_smart: EntryThresholds = field(
        default_factory=lambda: EntryThresholds(
            min_quality="GOOD", min_score=45
        )  # Staged CPCV 2026-02-16
    )
    entry_carver: EntryThresholds = field(
        default_factory=lambda: EntryThresholds(
            min_quality="GOOD", min_score=45
        )  # Staged CPCV 2026-02-16
    )
    entry_max: EntryThresholds = field(
        default_factory=lambda: EntryThresholds(
            min_quality="GOOD", min_score=45
        )  # CPCV 2026-02-11: lowered from 45→general, MAX uses per-asset overrides
    )

    # Symbol sets
    leveraged_etfs: frozenset[str] = frozenset(
        {
            "SOXL",
            "SOXS",
            "LABD",
            "LABU",
            "TZA",
            "TQQQ",
            "SQQQ",
            "UVXY",
            "BOIL",
            "JDST",
            "DUST",
        }
    )
    excluded_symbols: frozenset[str] = frozenset(
        {
            "IONQ",
            "RGTI",
            "QBTS",
            "ARQQ",
            "QUBT",  # Quantum
            "DOGE-USD",
            "GALA-USD",
            "ETC-USD",  # Poor crypto
            "BP.L",
            "GSK.L",
            "IAG.L",
            "MKS.L",
            "MRO.L",  # Poor UK stocks
        }
    )

    # Timing
    cooldown_minutes: int = 30  # Reopen cooldown after closing

    # Per-market indicator overrides (from optimizer)
    per_market_indicators: dict[str, dict[str, Any]] = field(default_factory=dict)

    # Constants
    initial_capital: float = 10000.0
    float_epsilon: float = 0.0001

    # IB Executor settings (v3.103.0 unified executor)
    ib_executor_enabled: bool = False
    ib_executor_host: str = "127.0.0.1"
    ib_executor_port: int = 7497
    ib_executor_client_id: int = 10
    ib_executor_bracket_order_timeout: int = 30
    ib_executor_contract_cache_ttl: int = 86400
    ib_executor_use_native_trailing: bool = False
    ib_executor_dry_run: bool = False

    # Per-portfolio executor type (paper | ib | both)
    _portfolio_executors: dict[str, str] = field(default_factory=dict)

    @property
    def commission_threshold_pct(self) -> float:
        """Commission viability threshold (% of position value)."""
        return self.positions.commission_threshold_pct

    def get_executor(self, portfolio_name: str) -> str:
        """Get executor type for portfolio. Returns 'paper', 'ib', or 'both'."""
        return self._portfolio_executors.get(portfolio_name.upper(), "paper")

    def get_entry_thresholds(self, portfolio: str) -> EntryThresholds:
        """Get entry thresholds for a specific portfolio."""
        mapping = {
            "conservative": self.entry_conservative,
            "hybrid": self.entry_hybrid,
            "smart": self.entry_smart,
            "carver": self.entry_carver,
            "max": self.entry_max,
        }
        return mapping.get(portfolio.lower(), self.entry_conservative)

    def get_atr_trail_multiplier(self, symbol: str, portfolio_name: str = "") -> float:
        """Get the base ATR trailing stop multiplier for a symbol.

        Checks per-portfolio overrides (CPCV 2026-02-13), then MAX dedicated
        config, then falls back to global exit settings.

        Args:
            symbol: Trading symbol.
            portfolio_name: Portfolio for per-portfolio overrides. Empty = global.
        """
        from src.core.symbol_registry import (
            is_cfd_index,
            is_crypto,
            is_crypto_futures,
            is_forex,
            is_futures,
            is_leveraged_etf,
        )

        # Leveraged / forex / CFD always use their own (no portfolio override)
        if is_leveraged_etf(symbol, self.leveraged_etfs):
            return self.exit.atr_trail_leveraged
        if is_forex(symbol):
            return self.forex.trailing_atr_multiplier
        if is_cfd_index(symbol):
            return self.cfd.trailing_atr_multiplier

        is_crypto_sym = is_crypto(symbol) or is_crypto_futures(symbol)

        # MAX: use dedicated config (already has per-asset trailing)
        pf = portfolio_name.lower() if portfolio_name else ""
        if pf == "max":
            if is_crypto_sym:
                return self.max_portfolio.trailing_crypto
            return self.max_portfolio.trailing_stock

        # Per-portfolio overrides (CPCV 2026-02-13)
        if pf:
            overrides = self.portfolio_exit_overrides.get(pf)
            if overrides:
                if is_crypto_sym and overrides.trailing_crypto is not None:
                    return overrides.trailing_crypto
                if not is_crypto_sym and overrides.trailing_stock is not None:
                    return overrides.trailing_stock

        # Global defaults
        if is_crypto_sym:
            return self.exit.atr_trail_crypto
        if is_futures(symbol):
            return self.exit.atr_trail_stock
        return self.exit.atr_trail_stock

    def get_breakeven_pct(self, portfolio_name: str = "", symbol: str = "") -> float:
        """Get breakeven profit % for a portfolio.

        Checks per-market override, then per-portfolio, then MAX, then global.
        """
        pf = portfolio_name.lower() if portfolio_name else ""
        if pf == "max":
            # MAX uses per-asset breakeven: crypto vs stock
            from src.core.symbol_registry import is_crypto, is_crypto_futures

            if symbol and (is_crypto(symbol) or is_crypto_futures(symbol)):
                return self.max_portfolio.breakeven_crypto_pct
            if symbol:
                return self.max_portfolio.breakeven_stock_pct
            # No symbol provided: return conservative (lower) value
            return min(
                self.max_portfolio.breakeven_crypto_pct,
                self.max_portfolio.breakeven_stock_pct,
            )
        if pf:
            overrides = self.portfolio_exit_overrides.get(pf)
            if overrides:
                # Per-market override (v3.56.1)
                if symbol and overrides.market_overrides:
                    market = _classify_market(symbol, self.leveraged_etfs)
                    if market:
                        mkt_ov = overrides.market_overrides.get(market)
                        if mkt_ov and mkt_ov.breakeven_pct is not None:
                            return mkt_ov.breakeven_pct
                # Portfolio-level override
                if overrides.breakeven_pct is not None:
                    return overrides.breakeven_pct
        return self.exit.breakeven_pct

    def get_tier1_profit_pct(self, portfolio_name: str = "") -> float:
        """Get tiered trailing tier1 profit threshold for a portfolio.

        Checks per-portfolio overrides, then global.
        """
        pf = portfolio_name.lower() if portfolio_name else ""
        if pf:
            overrides = self.portfolio_exit_overrides.get(pf)
            if overrides and overrides.tier1_profit_pct is not None:
                return overrides.tier1_profit_pct
        return self.exit.tier1_profit_pct

    def get_partial_exit_pct(self, portfolio_name: str = "", symbol: str = "") -> float:
        """Get partial exit profit % threshold for a portfolio.

        Checks per-market override, then per-portfolio, then MAX-specific, then SMART global.
        """
        pf = portfolio_name.lower() if portfolio_name else ""
        if pf == "max":
            # MAX uses per-asset partial exit (handled in exit_engine directly)
            return self.smart.partial_exit_pct  # fallback
        if pf:
            overrides = self.portfolio_exit_overrides.get(pf)
            if overrides:
                # Per-market override (v3.56.1)
                if symbol and overrides.market_overrides:
                    market = _classify_market(symbol, self.leveraged_etfs)
                    if market:
                        mkt_ov = overrides.market_overrides.get(market)
                        if mkt_ov and mkt_ov.partial_exit_pct is not None:
                            return mkt_ov.partial_exit_pct
                # Portfolio-level override
                if overrides.partial_exit_pct is not None:
                    return overrides.partial_exit_pct
        return self.smart.partial_exit_pct

    def get_er(self, portfolio_name: str, is_crypto_symbol: bool) -> float:
        """Get efficiency ratio threshold per portfolio and asset class.

        Checks per-portfolio overrides (er_crypto/er_stock), then global.
        """
        pf = portfolio_name.lower() if portfolio_name else ""
        if pf:
            overrides = self.portfolio_exit_overrides.get(pf)
            if overrides:
                if is_crypto_symbol and overrides.er_crypto is not None:
                    return overrides.er_crypto
                if not is_crypto_symbol and overrides.er_stock is not None:
                    return overrides.er_stock
        # Global fallback
        if is_crypto_symbol:
            return self.crypto.min_efficiency_ratio
        return self.risk.min_efficiency_ratio

    def get_stop_atr_minimum(self, portfolio_name: str, symbol: str = "") -> float:
        """Get minimum stop ATR multiplier (floor) for a portfolio.

        Checks per-market override, then per-portfolio, then returns 0.0.
        """
        pf = portfolio_name.lower() if portfolio_name else ""
        if pf:
            overrides = self.portfolio_exit_overrides.get(pf)
            if overrides:
                # Per-market override (v3.56.1)
                if symbol and overrides.market_overrides:
                    market = _classify_market(symbol, self.leveraged_etfs)
                    if market:
                        mkt_ov = overrides.market_overrides.get(market)
                        if mkt_ov and mkt_ov.stop_atr_minimum is not None:
                            return mkt_ov.stop_atr_minimum
                # Portfolio-level override
                if overrides.stop_atr_minimum is not None:
                    return overrides.stop_atr_minimum
        return 0.0

    def get_max_entries_per_day(self, portfolio_name: str = "") -> int | None:
        """Get max entries per day for portfolio. None = no limit."""
        if portfolio_name:
            overrides = self.portfolio_exit_overrides.get(portfolio_name.lower())
            if overrides and overrides.max_entries_per_day is not None:
                return overrides.max_entries_per_day
        return None

    def get_vix_position_multiplier(self, vix_level: float) -> float:
        """Get position size multiplier based on current VIX level.

        Risk management: Reduce position sizes when market fear is elevated.

        Returns:
            1.0 if VIX <= elevated threshold
            0.50 if VIX > elevated and <= high
            0.25 if VIX > high and <= panic
            0.0 if VIX > panic (halt new entries)
        """
        if vix_level > self.vix.panic:
            return 0.0  # Halt new entries
        if vix_level > self.vix.high:
            return self.vix.high_position_mult
        if vix_level > self.vix.elevated:
            return self.vix.elevated_position_mult
        return 1.0

    def get_indicator_params(self, market: str) -> dict[str, Any]:
        """Return merged indicator params for a market, using per-market overrides."""
        global_params = {
            "ema_fast": 9,
            "ema_medium": 21,
            "ema_trend": 50,
            "macd_fast": 12,
            "macd_slow": 26,
            "macd_signal": 9,
            "rsi_period": 14,
            "bollinger_period": 20,
            "bollinger_std": 2.0,
            "roc_short": 5,
            "roc_medium": 10,
            "roc_long": 20,
            "obv_ema_period": 20,
            "volume_avg_bars": 21,
            "er_period": 10,
            "kama_fast": 2,
            "kama_slow": 30,
            "kama_slope_bars": 5,
        }
        overrides = self.per_market_indicators.get(market, None)
        if overrides is not None:
            from src.config.dataclasses import PerMarketIndicatorParams

            if isinstance(overrides, PerMarketIndicatorParams):
                for field_name in [f.name for f in fields(overrides)]:
                    val = getattr(overrides, field_name)
                    if val is not None:
                        global_params[field_name] = val
            elif isinstance(overrides, dict):
                global_params.update({k: v for k, v in overrides.items() if v is not None})
        return global_params

    @classmethod
    def _from_raw_dict(cls, raw: dict[str, Any]) -> TradingConfig:
        """Build a TradingConfig from a raw YAML dict.

        This is the shared mapping logic used by all factory methods
        that read from config.yaml (directly or via Config instance).

        Args:
            raw: The raw YAML dictionary (Config._raw or loaded directly).

        Returns:
            Frozen TradingConfig with all values resolved.
        """
        # Position limits
        pos_raw = raw.get("positions", {})
        positions = PositionLimits(
            max_total=pos_raw.get("max_total", 10),
            max_stocks=pos_raw.get("max_stocks", 9),
            max_us_stocks=pos_raw.get("max_us_stocks", 2),
            max_international=pos_raw.get("max_international", 7),
            max_crypto=pos_raw.get("max_crypto", 0),
            max_crypto_weekend=pos_raw.get("max_crypto_weekend", 0),
            max_futures=pos_raw.get("max_futures", 4),
            max_forex=pos_raw.get("max_forex", 0),
            max_cfds=pos_raw.get("max_cfds", 3),
            max_position_pct=_safe_pct_convert(pos_raw.get("max_position_pct", 0.15)),
            min_position_value=pos_raw.get("min_position_value", 200.0),
            commission_threshold_pct=pos_raw.get("commission_threshold_pct", 1.5),
            min_profit_fee_ratio=pos_raw.get("min_profit_fee_ratio", 3.0),
            max_risk_at_stop_pct=pos_raw.get("max_risk_at_stop_pct", 5.0),
        )

        # Exit config
        exit_raw = raw.get("exit", {})
        ts_raw = exit_raw.get("trailing_stop", {})
        tiered_raw = ts_raw.get("tiered", {})
        exit_cfg = ExitConfig(
            atr_trail_stock=ts_raw.get("stock", 2.0),  # CPCV 2026-02-13 converged
            atr_trail_crypto=ts_raw.get("crypto", 2.0),  # CPCV 2026-02-13 rerun
            atr_trail_leveraged=ts_raw.get("leveraged", 3.0),
            breakeven_pct=exit_raw.get("breakeven_pct", 1.0),
            breakeven_buffer_multiplier=exit_raw.get("breakeven_buffer_multiplier", 1.2),
            breakeven_ceiling_pct=exit_raw.get("breakeven_ceiling_pct", 2.0),
            tiered_enabled=tiered_raw.get("enabled", True),
            tier1_profit_pct=tiered_raw.get("tier1_profit_pct", 2.0),
            tier1_multiplier=tiered_raw.get("tier1_multiplier", 1.2),
            tier2_profit_pct=tiered_raw.get("tier2_profit_pct", 4.0),
            tier2_multiplier=tiered_raw.get("tier2_multiplier", 0.85),
        )

        # SMART
        smart_raw = raw.get("smart", {})
        smart_cfg = SmartConfig(
            partial_exit_pct=smart_raw.get("partial_exit_pct", 1.5),
            momentum_bars=smart_raw.get("momentum_bars", 0),
            volume_multiplier=smart_raw.get("volume_multiplier", 1.3),
            max_hold_hours=smart_raw.get("max_hold_hours", 720),
            min_partial_exit_shares=smart_raw.get("min_partial_exit_shares", 0.01),
            partial_exit_fraction=smart_raw.get("partial_exit_fraction", 0.5),
            time_exit_min_profit_pct=smart_raw.get("time_exit_min_profit_pct", 1.0),
            dynamic_sizing_enabled=smart_raw.get("dynamic_sizing_enabled", False),
            score_size_excellent=smart_raw.get("score_size_excellent", 80),
            score_size_good=smart_raw.get("score_size_good", 60),
            score_size_fair=smart_raw.get("score_size_fair", 40),
        )

        # CARVER
        carver_raw = raw.get("carver", {})
        carver_cfg = CarverConfig(
            atr_risk_pct=carver_raw.get("atr_risk_pct", 1.0),
            atr_multiplier=carver_raw.get("atr_multiplier", 1.5),
            max_position_pct=_safe_pct_convert(carver_raw.get("max_position_pct", 0.15)),
            kelly_min_trades=carver_raw.get("kelly_min_trades", 20),
            kelly_default_fraction=carver_raw.get("kelly_default_fraction", 0.02),
            kelly_max_fraction=carver_raw.get("kelly_max_fraction", 0.10),
            bull_early_mult=carver_raw.get("bull_early_multiplier", 1.0),
            bull_established_mult=carver_raw.get("bull_established_multiplier", 1.0),
            bull_late_mult=carver_raw.get("bull_late_multiplier", 0.5),
            bear_early_mult=carver_raw.get("bear_early_multiplier", 1.0),
            bear_established_mult=carver_raw.get("bear_established_multiplier", 1.0),
            bear_late_mult=carver_raw.get("bear_late_multiplier", 0.5),
            sideways_mult=carver_raw.get("sideways_multiplier", 0.7),
            early_transition_days=carver_raw.get("early_transition_days", 5),
            late_bull_rsi=carver_raw.get("late_bull_rsi", 70.0),
            late_bear_rsi=carver_raw.get("late_bear_rsi", 30.0),
            late_bull_sma_extension=carver_raw.get("late_bull_sma_extension", 1.05),
            late_bear_sma_extension=carver_raw.get("late_bear_sma_extension", 0.95),
        )

        # Crypto
        crypto_raw = raw.get("crypto", {})
        crypto_filters = crypto_raw.get("filters", {})
        crypto_cfg = CryptoConfig(
            max_hold_hours=crypto_raw.get("max_hold_hours", 96),
            correlation_threshold=crypto_raw.get("correlation_threshold", 0.90),
            min_score=crypto_filters.get("min_score", 55),
            min_rr_ratio=crypto_filters.get("min_rr_ratio", 1.1),
            momentum_bars=crypto_filters.get("momentum_bars", 1),
            volume_multiplier=crypto_filters.get("volume_multiplier", 1.3),
            use_regime_filter=crypto_filters.get("use_regime_filter", False),
            min_efficiency_ratio=crypto_filters.get("min_efficiency_ratio", 0.30),
        )

        # Cooldown
        cd_raw = raw.get("cooldown", {})
        br = cd_raw.get("breakeven_range", [-0.50, 0.50])
        cooldown_cfg = CooldownConfig(
            enabled=cd_raw.get("enabled", True),
            consecutive_losses_threshold=cd_raw.get("consecutive_losses_threshold", 3),
            min_loss_dollars=cd_raw.get("min_loss_dollars", -3.0),
            cooldown_duration_minutes=cd_raw.get("cooldown_duration_minutes", 30),
            exclude_breakeven=cd_raw.get("exclude_breakeven", True),
            breakeven_range_low=br[0] if len(br) >= 2 else -0.50,
            breakeven_range_high=br[1] if len(br) >= 2 else 0.50,
            loss_window_hours=cd_raw.get("loss_window_hours", 4.0),
        )

        # Signal-aware trailing
        sa1 = raw.get("signal_aware_trailing", {})
        sa2 = raw.get("signal_aware_trailing_v2", {})
        signal_aware_cfg = SignalAwareConfig(
            v1_enabled=sa1.get("enabled", False),
            v1_max_resets=sa1.get("max_resets_per_position", 2),
            v1_cooldown_minutes=sa1.get("cooldown_minutes", 30),
            v1_min_score=sa1.get("min_score_for_reset", 20),
            v2_enabled=sa2.get("enabled", True),
            v2_max_holds=sa2.get("max_holds_per_position", 3),
            v2_cooldown_minutes=sa2.get("cooldown_minutes", 30),
            v2_min_opposing_score=sa2.get("min_opposing_score", 25),
            portfolios=frozenset(sa1.get("portfolios", ["hybrid", "smart", "carver"])),
        )

        # Risk
        risk_raw = raw.get("risk", {})
        entry_raw = raw.get("entry", {})
        risk_cfg = RiskConfig(
            min_risk_reward=entry_raw.get("min_risk_reward", 1.2),
            min_efficiency_ratio=entry_raw.get("min_efficiency_ratio", 0.2),
            correlation_threshold_stock=risk_raw.get("correlation_threshold_stock", 0.70),
            daily_loss_limit_pct=risk_raw.get("daily_loss_limit_pct", -3.0),
            emergency_drawdown_pct=risk_raw.get("emergency_drawdown_pct", 10.0),
            min_correlation_data_points=risk_raw.get("min_correlation_data_points", 20),
            min_correlation_combined=risk_raw.get("min_correlation_combined", 10),
        )

        # Sector limits
        sector_raw = raw.get("sector_limits", {})
        sector_cfg = SectorLimitsConfig(
            max_per_sector=sector_raw.get("max_per_sector", 2),
            max_quantum=sector_raw.get("max_quantum", 0),
            max_leveraged=sector_raw.get("max_leveraged", 1),
        )

        # VIX thresholds
        vix_raw = raw.get("vix_thresholds", {})
        vix_cfg = VixThresholdsConfig(
            low=vix_raw.get("low", 15.0),
            moderate=vix_raw.get("moderate", 20.0),
            elevated=vix_raw.get("elevated", 25.0),
            high=vix_raw.get("high", 30.0),
            panic=vix_raw.get("panic", 35.0),
            rr_high=vix_raw.get("rr_high", 25.0),
            rr_low=vix_raw.get("rr_low", 15.0),
            elevated_position_mult=vix_raw.get("elevated_position_mult", 0.50),
            high_position_mult=vix_raw.get("high_position_mult", 0.25),
        )

        # Entry thresholds
        def _et(section: str) -> EntryThresholds:
            d = entry_raw.get(section, {})
            return EntryThresholds(
                min_quality=d.get("min_quality", "GOOD"),
                min_score=d.get("min_score", 45),
            )

        # Commissions
        comm_raw = raw.get("commissions", {})
        commissions = CommissionSchedule.from_config_dict(comm_raw)

        # Symbol sets
        leveraged = frozenset(
            raw.get(
                "leveraged_etfs",
                [
                    "SOXL",
                    "SOXS",
                    "LABD",
                    "LABU",
                    "TZA",
                    "TQQQ",
                    "SQQQ",
                    "UVXY",
                    "BOIL",
                    "JDST",
                    "DUST",
                ],
            )
        )
        excluded_raw = raw.get("excluded_symbols", {})
        excluded = frozenset(
            excluded_raw.get("quantum", [])
            + excluded_raw.get("crypto", [])
            + excluded_raw.get("stocks", [])
        )

        # MAX portfolio
        max_raw = raw.get("max", {})
        max_entry_raw = max_raw.get("entry", {})
        max_crypto_raw = max_entry_raw.get("crypto", {})
        max_stock_raw = max_entry_raw.get("stock", {})
        max_trailing_raw = max_raw.get("trailing", {})
        max_be_raw = max_raw.get("breakeven", {})
        max_pe_raw = max_raw.get("partial_exit", {})

        # Build entry configs: when YAML section is empty, omit the kwarg
        # so MaxConfig's default_factory creates the canonical defaults.
        max_entry_kwargs: dict[str, MaxEntryConfig] = {}
        if max_crypto_raw:
            max_entry_kwargs["entry_crypto"] = MaxEntryConfig(
                min_quality=max_crypto_raw.get("min_quality", "GOOD"),
                min_score=max_crypto_raw.get("min_score", 45),  # Staged CPCV 2026-02-16
                dynamic_rr=max_crypto_raw.get("dynamic_rr", True),
                rr_high_vol=max_crypto_raw.get("rr_high_vol", 2.0),
                rr_normal_vol=max_crypto_raw.get("rr_normal_vol", 1.7),  # CPCV 2026-02-14
                rr_low_vol=max_crypto_raw.get("rr_low_vol", 1.2),
                min_rr_ratio=max_crypto_raw.get("min_rr_ratio", 1.2),
            )
        if max_stock_raw:
            max_entry_kwargs["entry_stock"] = MaxEntryConfig(
                min_quality=max_stock_raw.get("min_quality", "GOOD"),
                min_score=max_stock_raw.get("min_score", 45),  # Staged CPCV 2026-02-16
                dynamic_rr=max_stock_raw.get("dynamic_rr", True),
                rr_high_vol=max_stock_raw.get("rr_high_vol", 2.5),
                rr_normal_vol=max_stock_raw.get("rr_normal_vol", 1.9),  # Staged CPCV 2026-02-16
                rr_low_vol=max_stock_raw.get("rr_low_vol", 1.5),
                min_rr_ratio=max_stock_raw.get("min_rr_ratio", 1.5),
            )

        max_cfg = MaxConfig(
            enabled=max_raw.get("enabled", True),
            **max_entry_kwargs,
            trailing_crypto=max_trailing_raw.get("crypto", 2.0),  # CPCV 2026-02-13 rerun
            trailing_stock=max_trailing_raw.get("stock", 2.5),  # CPCV 2026-02-14: widened from 2.0
            trailing_leveraged=max_trailing_raw.get("leveraged", 3.0),
            breakeven_crypto_pct=max_be_raw.get("crypto_pct", 1.25),  # Staged CPCV 2026-02-16
            breakeven_stock_pct=max_be_raw.get("stock_pct", 0.5),  # CPCV 2026-02-16
            partial_exit_crypto_pct=max_pe_raw.get("crypto_pct", 1.5),  # Staged CPCV 2026-02-16
            partial_exit_stock_pct=max_pe_raw.get("stock_pct", 2.0),  # CPCV 2026-02-13 rerun
            partial_exit_fraction=max_pe_raw.get("exit_fraction", 0.5),
            crypto_max_hold_hours=max_raw.get("time_exits", {}).get("crypto_max_hold_hours", 24),
            stock_max_hold_hours=max_raw.get("time_exits", {}).get("stock_max_hold_hours", 48),
            use_carver_sizing=max_raw.get("sizing", {}).get("use_carver", True),
        )

        # Hybrid crypto path (same as MAX crypto)
        hc_raw = entry_raw.get("hybrid_crypto", {})
        hybrid_crypto_cfg = HybridCryptoConfig(
            min_score=hc_raw.get("min_score", 45),  # Staged CPCV 2026-02-15
            dynamic_rr=hc_raw.get("dynamic_rr", True),
            rr_high_vol=hc_raw.get("rr_high_vol", 2.0),
            rr_normal_vol=hc_raw.get("rr_normal_vol", 1.7),  # CPCV 2026-02-14
            rr_low_vol=hc_raw.get("rr_low_vol", 1.2),
        )

        # Hybrid stock path (CARVER filters + dynamic R:R)
        hs_raw = entry_raw.get("hybrid_stock", {})
        hybrid_stock_cfg = HybridStockConfig(
            min_score=hs_raw.get("min_score", 45),
            dynamic_rr=hs_raw.get("dynamic_rr", True),
            rr_high_vol=hs_raw.get("rr_high_vol", 2.0),
            rr_normal_vol=hs_raw.get("rr_normal_vol", 1.7),  # CPCV 2026-02-14
            rr_low_vol=hs_raw.get("rr_low_vol", 1.2),
        )

        # Futures (MET + all registered contracts)
        futures_raw = raw.get("futures", {})
        met_raw = futures_raw.get("met", {})
        met_futures_cfg = MetFuturesLimits(
            enabled=met_raw.get("enabled", True),
            multiplier=met_raw.get("multiplier", 0.1),
            margin_per_contract=met_raw.get("margin_per_contract", 500.0),
            commission_per_contract=met_raw.get("commission_per_contract", 0.25),
            commission_min=met_raw.get("commission_min", 0.50),
            roll_days_before_expiry=met_raw.get("roll_days_before_expiry", 5),
            max_hold_hours=futures_raw.get("max_hold_hours", 720),
        )
        futures_mode = futures_raw.get("mode", "paper")

        # Forex
        forex_raw = raw.get("forex", {})
        forex_cfg = ForexLimits(
            mode=forex_raw.get("mode", "paper"),
            commission_bps=forex_raw.get("commission_bps", 0.20),
            commission_min=forex_raw.get("commission_min", 2.00),
            max_hold_hours=forex_raw.get("max_hold_hours", 720),
            trailing_atr_multiplier=forex_raw.get("trailing_atr_multiplier", 2.0),
        )

        # CFD indices
        cfd_raw = raw.get("cfd", {})
        cfd_cfg = CfdLimits(
            mode=cfd_raw.get("mode", "paper"),
            max_hold_hours=cfd_raw.get("max_hold_hours", 720),
            margin_buffer=cfd_raw.get("margin_buffer", 1.2),
            trailing_atr_multiplier=cfd_raw.get("trailing_atr_multiplier", 2.0),
            max_notional_pct=cfd_raw.get("max_notional_pct", 100.0),
        )

        # Scan markets
        scan_raw = raw.get("scan_markets", {})
        scan_markets_cfg = ScanMarkets(
            us_stocks=scan_raw.get("us_stocks", True),
            international=scan_raw.get("international", True),
            crypto=scan_raw.get("crypto", False),
            futures=scan_raw.get("futures", True),
            forex=scan_raw.get("forex", True),
            cfd_indices=scan_raw.get("cfd_indices", True),
            leveraged_etfs=scan_raw.get("leveraged_etfs", True),
        )

        # Auto-blacklist
        ab_raw = raw.get("auto_blacklist", {})
        auto_blacklist_cfg = AutoBlacklistConfig(
            enabled=ab_raw.get("enabled", True),
            consecutive_losses=ab_raw.get("consecutive_losses", 4),
            loss_threshold=ab_raw.get("loss_threshold", -100.0),
            lookback_trades=ab_raw.get("lookback_trades", 20),
            cooldown_hours=ab_raw.get("cooldown_hours", 168.0),
        )

        # US stocks stricter filters
        us_stocks_raw = entry_raw.get("us_stocks", {})
        us_stocks_cfg = USStocksConfig(
            min_score=us_stocks_raw.get("min_score", 50),
            min_efficiency_ratio=us_stocks_raw.get("min_efficiency_ratio", 0.20),
            require_sector_regime=us_stocks_raw.get("require_sector_regime", True),
        )

        # Portfolio exit overrides (CPCV 2026-02-13, per-market v3.56.1)
        peo_raw = raw.get("portfolio_exit_overrides", {})
        peo: dict[str, PortfolioExitOverrides] = {}
        for pf_name, pf_vals in peo_raw.items():
            if isinstance(pf_vals, dict):
                # Parse nested market_overrides
                market_ov: dict[str, MarketExitOverrides] = {}
                for mkt_name, mkt_vals in pf_vals.get("market_overrides", {}).items():
                    if isinstance(mkt_vals, dict):
                        market_ov[mkt_name] = MarketExitOverrides(
                            breakeven_pct=mkt_vals.get("breakeven_pct"),
                            stop_atr_minimum=mkt_vals.get("stop_atr_minimum"),
                            partial_exit_pct=mkt_vals.get("partial_exit_pct"),
                        )
                peo[pf_name] = PortfolioExitOverrides(
                    trailing_stock=pf_vals.get("trailing_stock"),
                    trailing_crypto=pf_vals.get("trailing_crypto"),
                    breakeven_pct=pf_vals.get("breakeven_pct"),
                    tier1_profit_pct=pf_vals.get("tier1_profit_pct"),
                    partial_exit_pct=pf_vals.get("partial_exit_pct"),
                    er_stock=pf_vals.get("er_stock"),
                    er_crypto=pf_vals.get("er_crypto"),
                    stop_atr_minimum=pf_vals.get("stop_atr_minimum"),
                    max_entries_per_day=pf_vals.get("max_entries_per_day"),
                    market_overrides=market_ov,
                )

        # Per-market indicator overrides (from optimizer)
        ind_raw = raw.get("indicators", {})
        pm_raw = ind_raw.get("per_market", {})
        per_market_ind: dict[str, dict[str, Any]] = {}
        for mkt, mkt_params in pm_raw.items():
            if isinstance(mkt_params, dict):
                per_market_ind[mkt] = {k: v for k, v in mkt_params.items() if v is not None}

        # Timing and defaults
        timing_raw = raw.get("timing", {})
        defaults_raw = raw.get("defaults", {})

        # IB Executor (v3.103.0)
        ib_exec_raw = raw.get("ib_executor", {})

        # Portfolio executors (paper | ib | both)
        portfolio_executors: dict[str, str] = {}
        for pf_name in ("conservative", "hybrid", "smart", "carver"):
            pf_entry = entry_raw.get(pf_name, {})
            portfolio_executors[pf_name.upper()] = pf_entry.get("executor", "paper")
        # MAX has its own top-level section
        max_executor = max_raw.get("executor", "paper")
        portfolio_executors["MAX"] = max_executor

        return cls(
            positions=positions,
            exit=exit_cfg,
            smart=smart_cfg,
            carver=carver_cfg,
            max_portfolio=max_cfg,
            hybrid_crypto=hybrid_crypto_cfg,
            hybrid_stock=hybrid_stock_cfg,
            crypto=crypto_cfg,
            cooldown=cooldown_cfg,
            signal_aware=signal_aware_cfg,
            risk=risk_cfg,
            sector_limits=sector_cfg,
            vix=vix_cfg,
            commissions=commissions,
            met_futures=met_futures_cfg,
            forex=forex_cfg,
            cfd=cfd_cfg,
            us_stocks=us_stocks_cfg,
            futures_mode=futures_mode,
            scan_markets=scan_markets_cfg,
            auto_blacklist=auto_blacklist_cfg,
            portfolio_exit_overrides=peo,
            entry_conservative=_et("conservative"),
            entry_hybrid=_et("hybrid"),
            entry_smart=_et("smart"),
            entry_carver=_et("carver"),
            entry_max=_et("max"),
            leveraged_etfs=leveraged,
            excluded_symbols=excluded,
            cooldown_minutes=timing_raw.get("cooldown_minutes", 30),
            initial_capital=defaults_raw.get("initial_capital", 10000),
            per_market_indicators=per_market_ind,
            ib_executor_enabled=ib_exec_raw.get("enabled", False),
            ib_executor_host=ib_exec_raw.get("host", "127.0.0.1"),
            ib_executor_port=ib_exec_raw.get("port", 7497),
            ib_executor_client_id=ib_exec_raw.get("client_id", 10),
            ib_executor_bracket_order_timeout=ib_exec_raw.get("bracket_order_timeout", 30),
            ib_executor_contract_cache_ttl=ib_exec_raw.get("contract_cache_ttl", 86400),
            ib_executor_use_native_trailing=ib_exec_raw.get("use_native_trailing", False),
            ib_executor_dry_run=ib_exec_raw.get("dry_run", False),
            _portfolio_executors=portfolio_executors,
        )

    @classmethod
    def from_config_yaml(cls, _config_path: str | None = None) -> TradingConfig:
        """Load TradingConfig from config.yaml via src.config.

        This is the production factory method. It reads the existing
        Config class and maps values to the frozen TradingConfig.

        Args:
            config_path: Optional path to config.yaml. Uses default if None.
        """
        from src.config import get_config

        cfg = get_config()
        return cls._from_raw_dict(cfg._raw)  # pyright: ignore[reportPrivateUsage]

    @classmethod
    def from_config(cls, config: Config) -> TradingConfig:
        """Build a TradingConfig from an existing Config instance.

        Bridge method that allows code using the Config class (src.config)
        to obtain a TradingConfig without re-reading config.yaml from disk.
        This ensures both config systems stay in sync when the same Config
        instance is shared across production code.

        Args:
            config: A loaded Config instance (from src.config).

        Returns:
            Frozen TradingConfig built from the Config's raw YAML data.

        Usage:
            from src.config import get_config
            from src.core.trading_config import TradingConfig

            app_cfg = get_config()
            trading_cfg = TradingConfig.from_config(app_cfg)

        Note:
            The Config type is quoted to avoid a circular import.
            At runtime, any object with a ``_raw`` dict attribute works.
        """
        return cls._from_raw_dict(config._raw)  # pyright: ignore[reportPrivateUsage]

    @classmethod
    def from_overrides(cls, **kwargs: Any) -> TradingConfig:
        """Create TradingConfig with default values, overriding specific fields.

        Convenient for backtests and optimizer parameter sweeps.

        Usage:
            # Override just ATR trail values
            config = TradingConfig.from_overrides(
                exit=ExitConfig(atr_trail_stock=2.0, atr_trail_crypto=1.5)
            )

            # Override position limits
            config = TradingConfig.from_overrides(
                positions=PositionLimits(max_total=5)
            )
        """
        return cls(**kwargs)
