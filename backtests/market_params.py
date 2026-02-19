"""
Per-Market Parameter Definitions for Unified Simulation Engine.

Defines MarketParams (optimizable parameters for one market segment),
SimConfig (full simulation configuration), and parameter grids for
staged CPCV optimization.

Architecture:
    SimConfig holds one MarketParams per market category (crypto, us_stock,
    european, asian, emerging, futures, forex, cfd, leveraged). The unified
    engine routes each symbol to its MarketParams via get_params().

    For CPCV: build_market_grid() produces ~1K-5K combos per market.
    Staged optimization runs one market at a time, fixing the rest at
    production defaults. Total combos: ~7K (vs 80K monolithic).

Usage:
    # Production backtest (all params from config.yaml)
    config = SimConfig.from_production("HYBRID")

    # CPCV: override crypto params
    config = base_config.with_market_override("crypto", optimized_crypto)
"""

from __future__ import annotations

import dataclasses
import itertools
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from src.core.symbol_classifier import (
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_leveraged_etf,
)

if TYPE_CHECKING:
    from src.core.trading_config import TradingConfig


# =============================================================================
# Per-Market Parameters
# =============================================================================


@dataclass
class MarketParams:
    """Optimizable parameters for one market segment.

    Each field maps to a production config value. The unified engine
    reads these to configure entry filters, exit logic, and sizing.
    """

    # Entry filters
    min_score: int = 45
    min_rr: float = 1.2
    min_er: float = 0.20
    min_quality: str = "GOOD"

    # Dynamic R:R (HYBRID/MAX only — ignored for CON/SMART/CARVER)
    dynamic_rr: bool = False
    rr_high_vol: float = 2.0
    rr_normal_vol: float = 1.5
    rr_low_vol: float = 1.2

    # Exit parameters
    trail_atr_mult: float = 2.0
    breakeven_pct: float = 1.0
    partial_exit_pct: float = 2.5
    partial_exit_fraction: float = 0.5
    tiered_tier1_pct: float = 1.5

    # Time management
    time_exit_hours: float = 48.0  # Max hold hours (0 = disabled)
    eod_close: bool = True  # Force close before market close

    # Sizing
    position_size_pct: float = 20.0  # Max % of equity per position
    kelly_fraction: float = 0.0  # 0 = disabled, >0 = Kelly sizing

    # Stop/target overrides (0 = use signal's value)
    # The initial stop distance (stop_atr_mult) is set by the signal scorer
    # during precomputation and is NOT the same as trail_atr_mult.
    # Override these to test different stop/target distances.
    stop_atr_override: float = 0.0  # Override signal's stop_atr_mult (0 = use signal)
    target_rr_override: float = 0.0  # Override signal's R:R for target (0 = use signal)

    # Stop ATR minimum floor (v3.56.0)
    # Applied AFTER stop_atr_override (if set). If signal's stop < minimum, widen to minimum.
    # Matches production entry_pipeline.py behavior. 0 = no floor.
    stop_atr_minimum: float = 0.0

    # A2/A3 filters (SMART/MAX/HYBRID-crypto)
    momentum_bars: int = 0  # 0 = disabled
    volume_multiplier: float = 1.3


# =============================================================================
# Simulation Config (all markets + global params)
# =============================================================================


@dataclass
class SimConfig:
    """Full simulation configuration combining all markets.

    Holds one MarketParams per market category plus cross-market
    (global) parameters like circuit breakers and cooldown.
    """

    # Per-market params
    crypto: MarketParams = field(default_factory=MarketParams)
    us_stock: MarketParams = field(default_factory=MarketParams)
    european: MarketParams = field(default_factory=MarketParams)
    asian: MarketParams = field(default_factory=MarketParams)
    emerging: MarketParams = field(default_factory=MarketParams)
    futures: MarketParams = field(default_factory=MarketParams)
    forex: MarketParams = field(default_factory=MarketParams)
    cfd: MarketParams = field(default_factory=MarketParams)
    leveraged: MarketParams = field(default_factory=MarketParams)

    # Cross-market (global) params
    cb_daily_loss_pct: float = -2.0
    cb_weekly_loss_pct: float = -5.0
    cb_max_drawdown_pct: float = -10.0
    cb_max_heat_pct: float = 6.0
    cooldown_loss_count: int = 3
    cooldown_loss_min_usd: float = 3.0
    cooldown_pause_minutes: int = 30
    cooldown_window_hours: float = 4.0

    # Per-symbol reopen cooldown (production: 30 min after closing)
    reopen_cooldown_minutes: float = 30.0

    # Initial capital
    initial_capital: float = 10000.0

    # VIX thresholds for dynamic R:R
    vix_rr_high: float = 25.0
    vix_rr_low: float = 15.0
    vix_panic: float = 35.0

    # Leveraged ETF set (for classification)
    leveraged_etfs: frozenset[str] = field(
        default_factory=lambda: frozenset(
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
    )

    def get_params(self, symbol: str) -> MarketParams:
        """Route symbol to its market params.

        Uses the same classification hierarchy as production's scanner.
        """
        if is_crypto(symbol) or is_crypto_futures(symbol):
            return self.crypto
        if is_futures(symbol):
            return self.futures
        if is_forex(symbol):
            return self.forex
        if is_cfd_index(symbol):
            return self.cfd
        if is_leveraged_etf(symbol, self.leveraged_etfs):
            return self.leveraged
        if is_european(symbol):
            return self.european
        if is_emerging(symbol):
            return self.emerging
        # Asian uses same params as european by default
        from src.core.symbol_classifier import is_asian

        if is_asian(symbol):
            return self.asian
        return self.us_stock

    def get_params_by_name(self, market: str) -> MarketParams:
        """Get MarketParams for a market category by name."""
        return getattr(self, market, self.us_stock)

    def with_market_override(self, market: str, params: MarketParams) -> SimConfig:
        """Create a new SimConfig with one market's params replaced.

        Returns a new instance (SimConfig is immutable by convention).
        """
        return dataclasses.replace(self, **{market: params})

    @classmethod
    def from_production(
        cls,
        portfolio_name: str,
        config: TradingConfig | None = None,
    ) -> SimConfig:
        """Create SimConfig matching production defaults for a portfolio.

        Reads current config.yaml values and maps them to per-market
        MarketParams, respecting per-portfolio overrides.
        """
        if config is None:
            from src.core.trading_config import TradingConfig as TC

            config = TC.from_config_yaml()

        pf = portfolio_name.lower()

        def _get_trail_stock() -> float:
            """Get stock trailing for this portfolio."""
            if pf == "max":
                return config.max_portfolio.trailing_stock
            ov = config.portfolio_exit_overrides.get(pf)
            if ov and ov.trailing_stock is not None:
                return ov.trailing_stock
            return config.exit.atr_trail_stock

        def _get_trail_crypto() -> float:
            """Get crypto trailing for this portfolio."""
            if pf == "max":
                return config.max_portfolio.trailing_crypto
            ov = config.portfolio_exit_overrides.get(pf)
            if ov and ov.trailing_crypto is not None:
                return ov.trailing_crypto
            return config.exit.atr_trail_crypto

        def _get_breakeven() -> float:
            return config.get_breakeven_pct(portfolio_name)

        def _get_tier1() -> float:
            return config.get_tier1_profit_pct(portfolio_name)

        def _get_partial_exit() -> float:
            return config.get_partial_exit_pct(portfolio_name)

        def _get_er_stock() -> float:
            return config.get_er(portfolio_name, False)

        def _get_er_crypto() -> float:
            return config.get_er(portfolio_name, True)

        # Per-market override helpers (v3.56.1)
        def _market_breakeven(market_key: str) -> float:
            """Get breakeven for a specific market, falling back to portfolio default."""
            ov = config.portfolio_exit_overrides.get(pf)
            if ov and ov.market_overrides:
                mkt = ov.market_overrides.get(market_key)
                if mkt and mkt.breakeven_pct is not None:
                    return mkt.breakeven_pct
            return breakeven

        def _market_partial_exit(market_key: str) -> float:
            """Get partial exit for a specific market, falling back to portfolio default."""
            ov = config.portfolio_exit_overrides.get(pf)
            if ov and ov.market_overrides:
                mkt = ov.market_overrides.get(market_key)
                if mkt and mkt.partial_exit_pct is not None:
                    return mkt.partial_exit_pct
            return partial_exit

        def _market_stop_atr_min(market_key: str) -> float:
            """Get stop ATR minimum for a specific market, falling back to portfolio default."""
            ov = config.portfolio_exit_overrides.get(pf)
            if ov and ov.market_overrides:
                mkt = ov.market_overrides.get(market_key)
                if mkt and mkt.stop_atr_minimum is not None:
                    return mkt.stop_atr_minimum
            return stop_atr_min

        # Determine entry thresholds from portfolio
        thresholds = config.get_entry_thresholds(pf)

        trail_stock = _get_trail_stock()
        trail_crypto = _get_trail_crypto()
        breakeven = _get_breakeven()
        tier1 = _get_tier1()
        partial_exit = _get_partial_exit()
        stop_atr_min = config.get_stop_atr_minimum(portfolio_name)
        er_stock = _get_er_stock()
        er_crypto = _get_er_crypto()

        # HYBRID/MAX use dynamic R:R
        use_dynamic_rr = pf in ("hybrid", "max")

        # Crypto params
        crypto_params = MarketParams(
            min_score=(
                config.hybrid_crypto.min_score
                if pf == "hybrid"
                else config.max_portfolio.entry_crypto.min_score
                if pf == "max" and config.max_portfolio.entry_crypto
                else thresholds.min_score
            ),
            min_rr=config.crypto.min_rr_ratio,
            min_er=er_crypto,
            min_quality=thresholds.min_quality,
            dynamic_rr=use_dynamic_rr,
            rr_high_vol=(
                config.hybrid_crypto.rr_high_vol
                if pf == "hybrid"
                else config.max_portfolio.entry_crypto.rr_high_vol
                if pf == "max" and config.max_portfolio.entry_crypto
                else 2.0
            ),
            rr_normal_vol=(
                config.hybrid_crypto.rr_normal_vol
                if pf == "hybrid"
                else config.max_portfolio.entry_crypto.rr_normal_vol
                if pf == "max" and config.max_portfolio.entry_crypto
                else 1.5
            ),
            rr_low_vol=(
                config.hybrid_crypto.rr_low_vol
                if pf == "hybrid"
                else config.max_portfolio.entry_crypto.rr_low_vol
                if pf == "max" and config.max_portfolio.entry_crypto
                else 1.2
            ),
            trail_atr_mult=trail_crypto,
            breakeven_pct=_market_breakeven("crypto"),
            partial_exit_pct=_market_partial_exit("crypto"),
            partial_exit_fraction=config.smart.partial_exit_fraction,
            tiered_tier1_pct=tier1,
            time_exit_hours=config.crypto.max_hold_hours,
            eod_close=False,  # Crypto trades 24/7
            position_size_pct=config.positions.max_position_pct,
            kelly_fraction=0.0,
            momentum_bars=config.crypto.momentum_bars
            if pf in ("smart", "max", "hybrid")
            else 0,
            volume_multiplier=config.crypto.volume_multiplier
            if pf in ("smart", "max", "hybrid")
            else 0.0,
            stop_atr_minimum=_market_stop_atr_min("crypto"),
        )

        # US stock params
        us_stock_params = MarketParams(
            min_score=(
                config.hybrid_stock.min_score
                if pf == "hybrid"
                else config.max_portfolio.entry_stock.min_score
                if pf == "max" and config.max_portfolio.entry_stock
                else thresholds.min_score
            ),
            min_rr=config.risk.min_risk_reward,
            min_er=er_stock,
            min_quality=thresholds.min_quality,
            dynamic_rr=use_dynamic_rr,
            rr_high_vol=(
                config.hybrid_stock.rr_high_vol
                if pf == "hybrid"
                else config.max_portfolio.entry_stock.rr_high_vol
                if pf == "max" and config.max_portfolio.entry_stock
                else 2.0
            ),
            rr_normal_vol=(
                config.hybrid_stock.rr_normal_vol
                if pf == "hybrid"
                else config.max_portfolio.entry_stock.rr_normal_vol
                if pf == "max" and config.max_portfolio.entry_stock
                else 1.5
            ),
            rr_low_vol=(
                config.hybrid_stock.rr_low_vol
                if pf == "hybrid"
                else config.max_portfolio.entry_stock.rr_low_vol
                if pf == "max" and config.max_portfolio.entry_stock
                else 1.2
            ),
            trail_atr_mult=trail_stock,
            breakeven_pct=_market_breakeven("us_stock"),
            partial_exit_pct=_market_partial_exit("us_stock"),
            partial_exit_fraction=config.smart.partial_exit_fraction,
            tiered_tier1_pct=tier1,
            time_exit_hours=config.smart.max_hold_hours
            if pf in ("smart", "hybrid")
            else 0.0,
            eod_close=True,
            position_size_pct=config.positions.max_position_pct,
            kelly_fraction=0.0,
            momentum_bars=config.smart.momentum_bars if pf in ("smart", "max") else 0,
            volume_multiplier=config.smart.volume_multiplier
            if pf in ("smart", "max")
            else 0.0,
            stop_atr_minimum=_market_stop_atr_min("us_stock"),
        )

        # European / Asian / Emerging — same as US stock but with per-market overrides
        intl_params = dataclasses.replace(
            us_stock_params,
            breakeven_pct=_market_breakeven("european"),
            partial_exit_pct=_market_partial_exit("european"),
            stop_atr_minimum=_market_stop_atr_min("european"),
        )

        # Futures params
        futures_params = MarketParams(
            min_score=thresholds.min_score,
            min_rr=config.risk.min_risk_reward,
            min_er=er_stock,
            min_quality=thresholds.min_quality,
            dynamic_rr=use_dynamic_rr,
            rr_high_vol=us_stock_params.rr_high_vol,
            rr_normal_vol=us_stock_params.rr_normal_vol,
            rr_low_vol=us_stock_params.rr_low_vol,
            trail_atr_mult=trail_stock,
            breakeven_pct=_market_breakeven("futures"),
            partial_exit_pct=_market_partial_exit("futures"),
            partial_exit_fraction=config.smart.partial_exit_fraction,
            tiered_tier1_pct=tier1,
            time_exit_hours=config.met_futures.max_hold_hours,
            eod_close=True,
            position_size_pct=config.positions.max_position_pct,
            kelly_fraction=0.0,
            momentum_bars=0,
            volume_multiplier=0.0,
            stop_atr_minimum=_market_stop_atr_min("futures"),
        )

        # Forex params
        forex_params = MarketParams(
            min_score=thresholds.min_score,
            min_rr=config.risk.min_risk_reward,
            min_er=er_stock,
            min_quality=thresholds.min_quality,
            dynamic_rr=use_dynamic_rr,
            rr_high_vol=us_stock_params.rr_high_vol,
            rr_normal_vol=us_stock_params.rr_normal_vol,
            rr_low_vol=us_stock_params.rr_low_vol,
            trail_atr_mult=config.forex.trailing_atr_multiplier,
            breakeven_pct=_market_breakeven("forex"),
            partial_exit_pct=_market_partial_exit("forex"),
            partial_exit_fraction=config.smart.partial_exit_fraction,
            tiered_tier1_pct=tier1,
            time_exit_hours=config.forex.max_hold_hours,
            eod_close=False,  # Forex trades ~24/5
            position_size_pct=config.positions.max_position_pct,
            kelly_fraction=0.0,
            momentum_bars=0,
            volume_multiplier=0.0,
            stop_atr_minimum=_market_stop_atr_min("forex"),
        )

        # CFD params
        cfd_params = MarketParams(
            min_score=thresholds.min_score,
            min_rr=config.risk.min_risk_reward,
            min_er=er_stock,
            min_quality=thresholds.min_quality,
            dynamic_rr=use_dynamic_rr,
            rr_high_vol=us_stock_params.rr_high_vol,
            rr_normal_vol=us_stock_params.rr_normal_vol,
            rr_low_vol=us_stock_params.rr_low_vol,
            trail_atr_mult=config.cfd.trailing_atr_multiplier,
            breakeven_pct=_market_breakeven("cfd"),
            partial_exit_pct=_market_partial_exit("cfd"),
            partial_exit_fraction=config.smart.partial_exit_fraction,
            tiered_tier1_pct=tier1,
            time_exit_hours=config.cfd.max_hold_hours,
            eod_close=True,
            position_size_pct=config.positions.max_position_pct,
            kelly_fraction=0.0,
            momentum_bars=0,
            volume_multiplier=0.0,
            stop_atr_minimum=_market_stop_atr_min("cfd"),
        )

        # Leveraged ETF params
        leveraged_params = MarketParams(
            min_score=thresholds.min_score,
            min_rr=config.risk.min_risk_reward,
            min_er=er_stock,
            min_quality=thresholds.min_quality,
            dynamic_rr=use_dynamic_rr,
            rr_high_vol=us_stock_params.rr_high_vol,
            rr_normal_vol=us_stock_params.rr_normal_vol,
            rr_low_vol=us_stock_params.rr_low_vol,
            trail_atr_mult=config.exit.atr_trail_leveraged,
            breakeven_pct=_market_breakeven("leveraged"),
            partial_exit_pct=_market_partial_exit("leveraged"),
            partial_exit_fraction=config.smart.partial_exit_fraction,
            tiered_tier1_pct=tier1,
            time_exit_hours=0.0,
            eod_close=True,
            position_size_pct=config.positions.max_position_pct,
            kelly_fraction=0.0,
            momentum_bars=config.smart.momentum_bars if pf in ("smart", "max") else 0,
            volume_multiplier=config.smart.volume_multiplier
            if pf in ("smart", "max")
            else 0.0,
            stop_atr_minimum=_market_stop_atr_min("leveraged"),
        )

        return cls(
            crypto=crypto_params,
            us_stock=us_stock_params,
            european=intl_params,
            asian=dataclasses.replace(intl_params),
            emerging=dataclasses.replace(intl_params),
            futures=futures_params,
            forex=forex_params,
            cfd=cfd_params,
            leveraged=leveraged_params,
            cb_daily_loss_pct=-2.0,
            cb_weekly_loss_pct=-5.0,
            # Production has check_max_drawdown=False (disabled in circuit_breaker.py:324).
            # B5 emergency halt (70%) is a separate check not modeled in backtest.
            # Using -99 to match production behavior (no drawdown-based entry blocking).
            cb_max_drawdown_pct=-99.0,
            cb_max_heat_pct=6.0,
            cooldown_loss_count=config.cooldown.consecutive_losses_threshold,
            cooldown_loss_min_usd=abs(config.cooldown.min_loss_dollars),
            cooldown_pause_minutes=config.cooldown.cooldown_duration_minutes,
            cooldown_window_hours=config.cooldown.loss_window_hours,
            initial_capital=config.initial_capital,
            vix_rr_high=config.vix.rr_high,
            vix_rr_low=config.vix.rr_low,
            vix_panic=config.vix.panic,
            leveraged_etfs=config.leveraged_etfs,
        )


# =============================================================================
# Parameter Grids for CPCV Staged Optimization
# =============================================================================


@dataclass
class MarketParamGrid:
    """Grid of values to search for one market.

    Each field is a list of values. The total combos is the product
    of all list lengths.
    """

    min_score: list[int] = field(default_factory=lambda: [45])
    min_rr: list[float] = field(default_factory=lambda: [1.2])
    min_er: list[float] = field(default_factory=lambda: [0.20])
    breakeven_pct: list[float] = field(default_factory=lambda: [1.0])
    partial_exit_pct: list[float] = field(default_factory=lambda: [2.5])
    tiered_tier1_pct: list[float] = field(default_factory=lambda: [1.5])
    time_exit_hours: list[float] = field(default_factory=lambda: [48.0])
    stop_atr_minimum: list[float] = field(default_factory=lambda: [0.0])

    # NOTE: trail_atr_mult removed from grid (v3.56.1).
    # Root cause: for ALL assets where ATR% > breakeven_pct% (i.e. everything),
    # the trailing stop stays clamped at entry_price until tiered trailing kicks in
    # (tier1_multiplier=1.0 at +1.5%). Base trail never affects exit prices.
    # Replaced with stop_atr_minimum which has proven high impact (+$2.9K HYBRID).

    def enumerate(self, base: MarketParams) -> list[MarketParams]:
        """Generate all parameter combinations from this grid.

        Returns list of MarketParams, each with values from one grid point
        and non-grid fields copied from base.
        """
        combos = list(
            itertools.product(
                self.min_score,
                self.min_rr,
                self.min_er,
                self.breakeven_pct,
                self.partial_exit_pct,
                self.tiered_tier1_pct,
                self.time_exit_hours,
                self.stop_atr_minimum,
            )
        )
        results: list[MarketParams] = []
        for score, rr, er, be, pe, tier1, time_h, stop_min in combos:
            results.append(
                dataclasses.replace(
                    base,
                    min_score=score,
                    min_rr=rr,
                    min_er=er,
                    breakeven_pct=be,
                    partial_exit_pct=pe,
                    tiered_tier1_pct=tier1,
                    time_exit_hours=time_h,
                    stop_atr_minimum=stop_min,
                )
            )
        return results

    @property
    def total_combos(self) -> int:
        """Total number of parameter combinations."""
        return (
            len(self.min_score)
            * len(self.min_rr)
            * len(self.min_er)
            * len(self.breakeven_pct)
            * len(self.partial_exit_pct)
            * len(self.tiered_tier1_pct)
            * len(self.time_exit_hours)
            * len(self.stop_atr_minimum)
        )


def build_market_grid(
    market: str, portfolio: str = "HYBRID", staged: bool = False
) -> MarketParamGrid:
    """Build parameter grid for a specific market.

    Args:
        market: Market category name (crypto, us_stock, european, futures, etc.)
        portfolio: Portfolio name for portfolio-specific grid ranges.
        staged: If True, return a smaller grid (~64-128 combos) suitable for
            the unified engine's Python-speed simulation. If False, return
            the full grid (~1K-5K combos) for the vectorized optimizer.
    """
    _ = portfolio  # Reserved for future portfolio-specific grids

    if staged:
        return _build_staged_grid(market)

    if market == "crypto":
        return MarketParamGrid(
            min_score=[35, 40, 45, 50],
            min_rr=[1.1, 1.3, 1.5, 1.7],
            min_er=[0.10, 0.15, 0.20, 0.25],
            breakeven_pct=[0.50, 0.75, 1.0, 1.25],
            partial_exit_pct=[1.5, 2.0, 2.5, 3.0],
            tiered_tier1_pct=[1.0, 1.5, 2.0],
            time_exit_hours=[12, 24, 48],
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "us_stock":
        return MarketParamGrid(
            min_score=[40, 45, 50, 55],
            min_rr=[1.2, 1.5, 1.7, 2.0],
            min_er=[0.15, 0.20, 0.25, 0.30],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.0, 1.5, 2.0],
            tiered_tier1_pct=[1.0, 1.5, 2.0],
            time_exit_hours=[24, 48, 72],
            stop_atr_minimum=[0.0, 3.0, 4.5],
        )
    elif market in ("european", "asian", "emerging"):
        return MarketParamGrid(
            min_score=[40, 45, 50],
            min_rr=[1.2, 1.5, 1.7],
            min_er=[0.15, 0.20, 0.25],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0, 2.5],
            tiered_tier1_pct=[1.0, 1.5, 2.0],
            time_exit_hours=[24, 48, 72],
            stop_atr_minimum=[0.0, 3.0, 4.5],
        )
    elif market == "futures":
        return MarketParamGrid(
            min_score=[40, 45, 50],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.15, 0.20, 0.30],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0, 3.0],
            tiered_tier1_pct=[1.0, 1.5, 2.0],
            time_exit_hours=[24, 48],
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "forex":
        return MarketParamGrid(
            min_score=[40, 45, 50],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.15, 0.20, 0.30],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0, 3.0],
            tiered_tier1_pct=[1.0, 1.5, 2.0],
            time_exit_hours=[24, 48],
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "cfd":
        return MarketParamGrid(
            min_score=[40, 45, 50],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.15, 0.20, 0.25],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0, 2.5],
            tiered_tier1_pct=[1.0, 1.5, 2.0],
            time_exit_hours=[24, 48],
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "leveraged":
        return MarketParamGrid(
            min_score=[40, 45, 50],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.15, 0.20, 0.25],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0, 3.0],
            tiered_tier1_pct=[1.0, 1.5, 2.0],
            time_exit_hours=[0],  # No time exit for leveraged ETFs
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "global":
        # Global params (circuit breakers, cooldown)
        # Not a MarketParamGrid — handled separately in staged CPCV
        return MarketParamGrid()  # Placeholder

    # Default: moderate grid
    return MarketParamGrid(
        min_score=[40, 45, 50],
        min_rr=[1.2, 1.5],
        min_er=[0.15, 0.20],
        breakeven_pct=[0.75, 1.0],
        partial_exit_pct=[2.0, 2.5],
        tiered_tier1_pct=[1.0, 1.5],
        time_exit_hours=[48],
        stop_atr_minimum=[0.0, 4.5],
    )


def _build_staged_grid(market: str) -> MarketParamGrid:
    """Build small grid (~50-200 combos) for staged CPCV optimization.

    Focuses on the 5 highest-impact parameters (min_rr, breakeven,
    partial_exit, time_exit, stop_atr_minimum) with 2-3 values each.
    Low-impact parameters (min_score, min_er, tiered_tier1) are fixed
    at production defaults.

    v3.56.1: Replaced trail_atr_mult (dead parameter — tiered trailing
    overrides base trail for all assets where ATR% > breakeven_pct%)
    with stop_atr_minimum (proven +$2.9K impact for HYBRID).

    time_exit_hours is a search dimension for futures/forex/cfd because
    the backtest showed premature time exits (48h) destroy profits for
    instruments that need longer holding periods (v3.56.0 finding).
    """
    if market == "crypto":
        return MarketParamGrid(
            min_score=[45],
            min_rr=[1.1, 1.5, 1.7],
            min_er=[0.20],
            breakeven_pct=[0.50, 0.75, 1.25],
            partial_exit_pct=[1.5, 2.0, 3.0],
            tiered_tier1_pct=[1.5],
            time_exit_hours=[24, 48],
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "us_stock":
        return MarketParamGrid(
            min_score=[45],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.20],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.0, 1.5, 2.0],
            tiered_tier1_pct=[1.5],
            time_exit_hours=[48, 168],
            stop_atr_minimum=[0.0, 3.0, 4.5],
        )
    elif market in ("european", "asian", "emerging"):
        return MarketParamGrid(
            min_score=[45],
            min_rr=[1.2, 1.5, 1.7],
            min_er=[0.20],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0],
            tiered_tier1_pct=[1.5],
            time_exit_hours=[48, 168],
            stop_atr_minimum=[0.0, 3.0, 4.5],
        )
    elif market == "futures":
        return MarketParamGrid(
            min_score=[45],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.20],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0],
            tiered_tier1_pct=[1.5],
            time_exit_hours=[48, 720],  # No intermediate: 168h was worse than both
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "forex":
        return MarketParamGrid(
            min_score=[45],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.20],
            breakeven_pct=[0.50, 0.75],
            partial_exit_pct=[1.5, 2.0],
            tiered_tier1_pct=[1.5],
            time_exit_hours=[48, 720],  # No intermediate: 168h was worse than both
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "cfd":
        return MarketParamGrid(
            min_score=[45],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.20],
            breakeven_pct=[0.50, 0.75, 1.0],
            partial_exit_pct=[1.5, 2.0],
            tiered_tier1_pct=[1.5],
            time_exit_hours=[48, 720],  # No intermediate: 168h was worse than both
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    elif market == "leveraged":
        return MarketParamGrid(
            min_score=[45],
            min_rr=[1.2, 1.5, 2.0],
            min_er=[0.20],
            breakeven_pct=[0.50, 0.75],
            partial_exit_pct=[1.5, 2.0],
            tiered_tier1_pct=[1.5],
            time_exit_hours=[0],
            stop_atr_minimum=[3.0, 4.5, 6.0],
        )
    # Default
    return MarketParamGrid(
        min_score=[45],
        min_rr=[1.2, 1.5],
        min_er=[0.20],
        breakeven_pct=[0.75, 1.0],
        partial_exit_pct=[2.0],
        tiered_tier1_pct=[1.5],
        time_exit_hours=[48],
        stop_atr_minimum=[0.0, 4.5],
    )


# =============================================================================
# Global Param Grid (circuit breakers, cooldown)
# =============================================================================


@dataclass
class GlobalParamGrid:
    """Grid of global (cross-market) parameters for CPCV optimization."""

    cb_daily_loss_pct: list[float] = field(default_factory=lambda: [-2.0, -3.0])
    cb_max_drawdown_pct: list[float] = field(default_factory=lambda: [-8.0, -10.0])
    cb_max_heat_pct: list[float] = field(default_factory=lambda: [5.0, 6.0, 8.0])
    cooldown_loss_count: list[int] = field(default_factory=lambda: [2, 3, 4])
    cooldown_pause_minutes: list[int] = field(default_factory=lambda: [15, 30, 60])

    def enumerate(self, base: SimConfig) -> list[SimConfig]:
        """Generate all global parameter combinations."""
        combos = list(
            itertools.product(
                self.cb_daily_loss_pct,
                self.cb_max_drawdown_pct,
                self.cb_max_heat_pct,
                self.cooldown_loss_count,
                self.cooldown_pause_minutes,
            )
        )
        results: list[SimConfig] = []
        for daily, dd, heat, loss_count, pause in combos:
            results.append(
                dataclasses.replace(
                    base,
                    cb_daily_loss_pct=daily,
                    cb_max_drawdown_pct=dd,
                    cb_max_heat_pct=heat,
                    cooldown_loss_count=loss_count,
                    cooldown_pause_minutes=pause,
                )
            )
        return results

    @property
    def total_combos(self) -> int:
        return (
            len(self.cb_daily_loss_pct)
            * len(self.cb_max_drawdown_pct)
            * len(self.cb_max_heat_pct)
            * len(self.cooldown_loss_count)
            * len(self.cooldown_pause_minutes)
        )
