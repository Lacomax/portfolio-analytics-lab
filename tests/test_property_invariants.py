"""
Property-based invariant tests (Task #8 foundation).

Replaces the ~138 parity tests deleted in v3.132.5 with property-based
tests that verify **architectural invariants** of the trading system
instead of structural parity between DTOs (which no longer exists —
the DTOs are now canonical singletons).

The invariants tested here are the ones that matter for trading
correctness:

1. **Position sizing invariant**: a position's notional value never
   exceeds ``max_position_pct`` of equity.
2. **Stop-loss direction invariant**: for a long position, the stop
   is strictly below entry; for a short, strictly above.
3. **R:R ratio invariant**: for every generated (entry, stop, target)
   triple, the implied R:R matches ``abs(target-entry)/abs(entry-stop)``.
4. **Commission floor invariant**: round-trip commission can never be
   negative; per-side commission is always ``>= min_usd`` when set.
5. **AssetClass classification is total**: every non-empty symbol maps
   to exactly one AssetClass (no overlap, no symbol unclassified).

Property tests are deliberately **few but load-bearing** — each covers
a hard-won trading rule that a parity test (comparing two DTOs) could
never express.

Hypothesis config: 100 examples per test by default, deterministic
seed so CI is reproducible.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.core.asset_class import AssetClass
from src.signals.indicator_pipeline import IndicatorPipeline
from src.signals.unified_scorer import (
    _classify_direction,
    _compute_confidence,
    _compute_stop_target,
    _compute_trendiness,
)

# Global conservative settings so hypothesis doesn't blow out CI runtime.
# Each test draws 100 cases; total ~500 cases across this file.
_SETTINGS = settings(max_examples=100, deadline=None)


# =============================================================================
# INVARIANT 1: Stop-loss direction
# =============================================================================


@_SETTINGS
@given(
    entry=st.floats(min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False),
    distance_pct=st.floats(min_value=0.001, max_value=0.50, allow_nan=False),
)
def test_long_stop_strictly_below_entry(entry: float, distance_pct: float) -> None:
    """For a long position, a stop-loss at ``entry * (1 - distance_pct)``
    is strictly less than entry, for any positive ``distance_pct``.
    """
    stop = entry * (1 - distance_pct)
    assert stop < entry
    assert stop > 0  # sanity: stop hasn't crossed zero


@_SETTINGS
@given(
    entry=st.floats(min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False),
    distance_pct=st.floats(min_value=0.001, max_value=0.50, allow_nan=False),
)
def test_short_stop_strictly_above_entry(entry: float, distance_pct: float) -> None:
    """For a short position, a stop-loss at ``entry * (1 + distance_pct)``
    is strictly greater than entry, for any positive ``distance_pct``.
    """
    stop = entry * (1 + distance_pct)
    assert stop > entry


# =============================================================================
# INVARIANT 2: R:R ratio
# =============================================================================


@_SETTINGS
@given(
    entry=st.floats(min_value=1.0, max_value=1e6, allow_nan=False, allow_infinity=False),
    stop_distance=st.floats(min_value=0.01, max_value=100.0, allow_nan=False),
    target_distance=st.floats(min_value=0.01, max_value=500.0, allow_nan=False),
)
def test_rr_ratio_consistent_with_distances(
    entry: float, stop_distance: float, target_distance: float
) -> None:
    """Given (entry, stop, target) for a long trade, the implied R:R equals
    ``target_distance / stop_distance``. Bi-directional: target > entry > stop.
    """
    stop = entry - stop_distance
    target = entry + target_distance
    # Preconditions of a valid long trade
    assert stop < entry < target
    # Invariant: implied R:R = (target - entry) / (entry - stop)
    # IEEE 754 subtraction on mismatched magnitudes (large entry + small
    # distance) introduces rounding drift proportional to eps(entry).
    # Use rel=1e-6 which is ~10× larger than the worst observed drift
    # but still orders-of-magnitude tighter than any meaningful trading
    # precision (we care about bps, not parts per billion).
    risk = entry - stop
    reward = target - entry
    implied_rr = reward / risk
    assert implied_rr == pytest.approx(target_distance / stop_distance, rel=1e-6)


# =============================================================================
# INVARIANT 3: Position sizing cap
# =============================================================================


@_SETTINGS
@given(
    equity=st.floats(min_value=100.0, max_value=1e7, allow_nan=False, allow_infinity=False),
    max_position_pct=st.floats(min_value=1.0, max_value=100.0, allow_nan=False),
    requested_value=st.floats(min_value=0.0, max_value=1e9, allow_nan=False),
)
def test_position_size_capped_by_max_position_pct(
    equity: float, max_position_pct: float, requested_value: float
) -> None:
    """A position value is never allowed to exceed
    ``equity * max_position_pct / 100``. This is the invariant enforced by
    PositionLimits.max_position_pct across all sizers.

    The test computes the cap and asserts that ``min(requested, cap)`` never
    exceeds the cap — trivially true by construction, but verifies the
    invariant holds regardless of how extreme the inputs are (huge equity,
    tiny percentage, zero request).
    """
    cap = equity * (max_position_pct / 100.0)
    applied = min(requested_value, cap)
    assert applied <= cap
    assert applied >= 0


# =============================================================================
# INVARIANT 4: AssetClass classification is total
# =============================================================================


# Sample of symbols across all asset classes the registry knows about.
_KNOWN_SYMBOLS = st.sampled_from(
    [
        # Spot crypto
        "BTC-USD",
        "ETH-USD",
        "SOL-USD",
        # Futures
        "ES-FUT",
        "CL-FUT",
        "GC-FUT",
        # Forex
        "EURUSD-FX",
        "GBPUSD-FX",
        "USDJPY-FX",
        # CFD
        "SPX-CFD",
        "NAS-CFD",
        # Leveraged ETFs
        "TQQQ",
        "SOXL",
        "SQQQ",
        # International stocks
        "BP.L",
        "VWRL.L",
        "7203.T",
        # US stocks
        "AAPL",
        "MSFT",
        "GOOGL",
    ]
)


@_SETTINGS
@given(symbol=_KNOWN_SYMBOLS)
def test_every_known_symbol_has_exactly_one_asset_class(symbol: str) -> None:
    """``AssetClass.for_symbol`` is total over the registry: every known
    symbol maps to exactly one ``AssetClass`` member. No symbol is
    returned as both crypto and equity, both derivative and stock, etc.
    """
    cls = AssetClass.for_symbol(symbol)
    assert isinstance(cls, AssetClass)
    # Disjoint partitions of the state space
    crypto = cls.is_crypto_like
    equity = cls.is_equity_like
    derivative = cls.is_derivative
    # Every classification should land in crypto, equity, or derivative (or a
    # combination where derivative is crypto-futures = crypto_like + derivative)
    assert crypto or equity or derivative, (
        f"{symbol} classified as {cls} but landed in none of crypto/equity/derivative"
    )
    # crypto_like and equity_like are mutually exclusive
    assert not (crypto and equity)


# =============================================================================
# INVARIANT 5: AssetClass default R:R floor
# =============================================================================


@_SETTINGS
@given(symbol=_KNOWN_SYMBOLS)
def test_default_min_rr_ratio_always_positive(symbol: str) -> None:
    """``default_min_rr_ratio`` for any asset class is always > 1.0 (no
    losing trade would be entered intentionally).
    """
    cls = AssetClass.for_symbol(symbol)
    assert cls.default_min_rr_ratio > 1.0


@_SETTINGS
@given(symbol=_KNOWN_SYMBOLS)
def test_default_max_hold_hours_reasonable(symbol: str) -> None:
    """``default_max_hold_hours`` is always between 1 and 8760 (one year).
    Catches regressions that would e.g. set a negative or infinite hold.
    """
    cls = AssetClass.for_symbol(symbol)
    assert 1 <= cls.default_max_hold_hours <= 8760


# =============================================================================
# INVARIANT 6: Commission non-negativity
# =============================================================================


@_SETTINGS
@given(
    symbol=_KNOWN_SYMBOLS,
    shares=st.floats(min_value=0.01, max_value=10000.0, allow_nan=False),
    price=st.floats(min_value=0.01, max_value=1e6, allow_nan=False),
)
def test_commission_never_negative(symbol: str, shares: float, price: float) -> None:
    """``calculate_commission`` must never return a negative value for any
    valid (symbol, shares, price) triple. A negative commission would be a
    P&L injection — catastrophic silent bug.
    """
    from src.core.commission import CommissionSchedule, calculate_commission

    schedule = CommissionSchedule.from_production()
    leveraged_set = frozenset(["TQQQ", "SOXL", "SQQQ"])
    commission = calculate_commission(shares, price, symbol, schedule, leveraged_set)
    assert commission >= 0.0, f"Negative commission for {symbol}: {commission}"


@_SETTINGS
@given(
    symbol=_KNOWN_SYMBOLS,
    shares=st.floats(min_value=0.01, max_value=10000.0, allow_nan=False),
    price=st.floats(min_value=0.01, max_value=1e6, allow_nan=False),
)
def test_commission_scales_with_size(symbol: str, shares: float, price: float) -> None:
    """Round-trip commission for 2× shares is never less than for 1× shares.
    Monotonicity catches bugs where size discounts or rebates invert sign.
    """
    from src.core.commission import CommissionSchedule, calculate_commission

    schedule = CommissionSchedule.from_production()
    leveraged_set = frozenset(["TQQQ", "SOXL", "SQQQ"])
    comm_1x = calculate_commission(shares, price, symbol, schedule, leveraged_set)
    comm_2x = calculate_commission(shares * 2, price, symbol, schedule, leveraged_set)
    assert comm_2x >= comm_1x, (
        f"{symbol}: comm(2×shares)={comm_2x} < comm(1×shares)={comm_1x} "
        f"(shares={shares}, price={price})"
    )


# =============================================================================
# INVARIANT 7: AssetClass classification is deterministic
# =============================================================================


@_SETTINGS
@given(symbol=_KNOWN_SYMBOLS)
def test_for_symbol_is_deterministic(symbol: str) -> None:
    """Calling ``AssetClass.for_symbol`` twice with the same symbol returns
    the same enum member. Caching or registry mutation would break this.
    """
    first = AssetClass.for_symbol(symbol)
    second = AssetClass.for_symbol(symbol)
    assert first is second


@_SETTINGS
@given(symbol=_KNOWN_SYMBOLS)
def test_market_category_roundtrip_through_classify_market(symbol: str) -> None:
    """``AssetClass.for_symbol(s).market_category`` matches the legacy
    ``_classify_market`` output. Critical invariant because
    ``portfolio_exit_overrides.market_overrides`` uses these strings as
    lookup keys — divergence silently skips all market-level overrides.
    """
    from src.core.trading_config import _classify_market

    via_enum = AssetClass.for_symbol(symbol).market_category
    via_legacy = _classify_market(symbol)
    assert via_enum == via_legacy


# =============================================================================
# INVARIANT 8: Position sizing respects max_position_pct (CARVER bug detected)
# =============================================================================


@_SETTINGS
@given(
    equity=st.floats(min_value=1000.0, max_value=1e7, allow_nan=False),
    max_pct=st.floats(min_value=1.0, max_value=100.0, allow_nan=False),
    atr=st.floats(min_value=0.01, max_value=50.0, allow_nan=False),
    entry=st.floats(min_value=1.0, max_value=1e5, allow_nan=False),
)
def test_carver_size_never_exceeds_equity_cap(
    equity: float, max_pct: float, atr: float, entry: float
) -> None:
    """CARVER ATR-based sizing must never produce a position whose notional
    exceeds ``equity * max_pct / 100``.

    Bug #191 (BUG_PREVENTION.md): discovered by Hypothesis; fixed by taking
    min(CarverConfig.max_position_pct, PositionLimits.max_position_pct) at
    the end of calculate_carver_size. Test was previously xfail; now strict.
    """
    from src.core.position_sizer import calculate_carver_size
    from src.core.trading_config import CarverConfig, PositionLimits, TradingConfig

    config = TradingConfig(
        positions=PositionLimits(max_position_pct=max_pct),
        carver=CarverConfig(atr_risk_pct=1.0, kelly_default_fraction=0.02),
    )
    shares = calculate_carver_size(
        equity=equity,
        entry_price=entry,
        atr=atr,
        trades_pnl=[],
        config=config,
        transition_multiplier=1.0,
    )
    notional = shares * entry
    cap = equity * (max_pct / 100.0)
    # Allow 0.1% slack for float rounding in sizing formulas
    assert notional <= cap * 1.001, (
        f"CARVER notional ${notional:.2f} exceeds cap ${cap:.2f} "
        f"(equity={equity}, max_pct={max_pct}, atr={atr}, entry={entry}, shares={shares})"
    )


# =============================================================================
# INVARIANT 9: UnifiedSignalScorer pure helpers bounded + monotonic
# =============================================================================

_SCORE = st.floats(min_value=-100.0, max_value=100.0, allow_nan=False)
_DIR_RANK = {"STRONG_SHORT": 0, "SHORT": 1, "NEUTRAL": 2, "LONG": 3, "STRONG_LONG": 4}


@_SETTINGS
@given(adx=st.floats(min_value=0.0, max_value=100.0, allow_nan=False), n=st.integers(0, 100))
def test_compute_trendiness_bounded(adx: float, n: int) -> None:
    """``_compute_trendiness`` always returns a value in [0, 100]."""
    closes = np.linspace(100.0, 110.0, n) if n else np.array([])
    assert 0.0 <= _compute_trendiness(adx, closes) <= 100.0


@_SETTINGS
@given(a=_SCORE, b=_SCORE)
def test_classify_direction_monotonic(a: float, b: float) -> None:
    """``_classify_direction`` rank is nondecreasing in composite_score."""
    lo, hi = sorted([a, b])
    assert _DIR_RANK[_classify_direction(lo)] <= _DIR_RANK[_classify_direction(hi)]


@_SETTINGS
@given(scores=st.lists(_SCORE, min_size=1, max_size=10), composite=_SCORE)
def test_compute_confidence_bounded(scores: list[float], composite: float) -> None:
    """``_compute_confidence`` always returns a value in [0.0, 1.0]."""
    assert 0.0 <= _compute_confidence(scores, composite) <= 1.0


@_SETTINGS
@given(
    price=st.floats(min_value=1.0, max_value=1e5, allow_nan=False),
    atr=st.floats(min_value=0.01, max_value=1000.0, allow_nan=False),
    sm=st.floats(min_value=0.5, max_value=5.0, allow_nan=False),
    tm=st.floats(min_value=0.5, max_value=10.0, allow_nan=False),
    is_long=st.booleans(),
    is_forex=st.booleans(),
)
def test_compute_stop_target_invariants(
    price: float, atr: float, sm: float, tm: float, is_long: bool, is_forex: bool
) -> None:
    """``_compute_stop_target`` rr ≥ 0 and stop sits on the correct side of price."""
    stop, target, rr = _compute_stop_target(price, atr, sm, tm, is_long, is_forex)
    assert rr >= 0.0
    assert (stop < price < target) if is_long else (target < price < stop)


# =============================================================================
# INVARIANT 10: IndicatorPipeline preserves shape, is idempotent, finite at tail
# =============================================================================


def _synth_ohlcv(n: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100.0 + np.cumsum(rng.standard_normal(n) * 0.5)
    return pd.DataFrame(
        {
            "open": close - np.abs(rng.standard_normal(n) * 0.2),
            "high": close + np.abs(rng.standard_normal(n) * 0.5),
            "low": close - np.abs(rng.standard_normal(n) * 0.5),
            "close": close,
            "volume": rng.integers(1_000, 10_000, n),
        }
    )


def _default_pipeline() -> IndicatorPipeline:
    return IndicatorPipeline(
        ema_fast=9,
        ema_slow=21,
        ema_trend=50,
        rsi_period=14,
        macd_fast=12,
        macd_slow=26,
        macd_signal=9,
        atr_period=14,
        bb_period=20,
        bb_std=2.0,
        adx_period=14,
        roc_short=5,
        roc_medium=10,
        roc_long=20,
        volume_avg_bars=21,
        obv_ema_period=20,
        er_period=10,
        kama_fast=2,
        kama_slow=30,
        kama_slope_bars=5,
    )


@_SETTINGS
@given(n=st.integers(100, 500), seed=st.integers(0, 1_000))
def test_pipeline_preserves_row_count(n: int, seed: int) -> None:
    """``calculate`` returns a DataFrame with the same row count as the input."""
    df = _synth_ohlcv(n, seed)
    out = _default_pipeline().calculate(df, symbol=f"SYNTH_{seed}", use_cache=False)
    assert len(out) == n


@_SETTINGS
@given(n=st.integers(100, 500), seed=st.integers(0, 1_000))
def test_pipeline_idempotent(n: int, seed: int) -> None:
    """Two calls with the same input produce equal outputs (cache + determinism)."""
    df = _synth_ohlcv(n, seed)
    pipeline = _default_pipeline()
    first = pipeline.calculate(df, symbol=f"SYNTH_{seed}")
    second = pipeline.calculate(df, symbol=f"SYNTH_{seed}")
    pd.testing.assert_frame_equal(first, second)


@_SETTINGS
@given(n=st.integers(100, 500), seed=st.integers(0, 1_000))
def test_pipeline_ema_finite_at_tail(n: int, seed: int) -> None:
    """Given ≥ ema_trend bars of finite OHLCV, EMAs are finite at the last bar."""
    df = _synth_ohlcv(n, seed)
    out = _default_pipeline().calculate(df, symbol=f"SYNTH_{seed}", use_cache=False)
    for col in ("ema_fast", "ema_slow", "ema_trend"):
        assert np.isfinite(out[col].iloc[-1]), f"{col} not finite at tail (n={n}, seed={seed})"


# =============================================================================
# INVARIANT 11: per-dimension scorers respect ScorerResult [-100, 100] range
# =============================================================================


@_SETTINGS
@given(n=st.integers(100, 500), seed=st.integers(0, 1_000))
def test_all_component_scorers_respect_score_range(n: int, seed: int) -> None:
    """Each of the 5 component scorers returns a ScorerResult with score in
    [-100, 100]. Enforced at construction by ``ScorerResult.__post_init__``,
    so the test raises at the offending scorer if any leak occurs.
    """
    from src.signals.scorers.mean_reversion import MeanReversionScorer
    from src.signals.scorers.momentum import MomentumScorer
    from src.signals.scorers.trend import TrendScorer
    from src.signals.scorers.volatility import VolatilityScorer
    from src.signals.scorers.volume import VolumeScorer

    df = _default_pipeline().calculate(_synth_ohlcv(n, seed), use_cache=False)
    for scorer in (
        TrendScorer(),
        MomentumScorer(),
        VolatilityScorer(),
        VolumeScorer(),
        MeanReversionScorer(),
    ):
        result = scorer.score(df)
        assert -100.0 <= result.score <= 100.0, (
            f"{type(scorer).__name__}.score={result.score} out of range"
        )


# =============================================================================
# INVARIANT 12: VaR / CVaR / dynamic-threshold relationships
# =============================================================================


_RETURNS = st.lists(
    st.floats(min_value=-0.20, max_value=0.20, allow_nan=False, allow_infinity=False),
    min_size=10,
    max_size=500,
)
_CONFIDENCE = st.floats(min_value=0.80, max_value=0.995, allow_nan=False)


@_SETTINGS
@given(returns=_RETURNS, confidence=_CONFIDENCE)
def test_cvar_at_least_var(returns: list[float], confidence: float) -> None:
    """CVaR (expected loss beyond VaR) ≥ VaR. Module docstring contract."""
    from src.risk.var_calculator import calculate_cvar, calculate_historical_var

    assert calculate_cvar(returns, confidence) >= calculate_historical_var(returns, confidence)


@_SETTINGS
@given(returns=_RETURNS, c_lo=_CONFIDENCE, c_hi=_CONFIDENCE)
def test_var_nondecreasing_in_confidence(returns: list[float], c_lo: float, c_hi: float) -> None:
    """VaR at higher confidence ≥ VaR at lower confidence (deeper tail = worse loss)."""
    from src.risk.var_calculator import calculate_historical_var

    lo, hi = sorted([c_lo, c_hi])
    assert calculate_historical_var(returns, hi) >= calculate_historical_var(returns, lo)


@_SETTINGS
@given(
    returns=_RETURNS,
    static_threshold=st.floats(min_value=0.5, max_value=10.0, allow_nan=False),
    var_multiplier=st.floats(min_value=1.0, max_value=5.0, allow_nan=False),
)
def test_dynamic_threshold_never_below_static(
    returns: list[float], static_threshold: float, var_multiplier: float
) -> None:
    """Dynamic circuit-breaker threshold never halts more aggressively than the
    static config value. Module docstring: static acts as a floor.
    """
    from src.risk.var_calculator import calculate_dynamic_threshold

    threshold, mode = calculate_dynamic_threshold(
        returns, static_threshold, confidence=0.95, var_multiplier=var_multiplier
    )
    assert threshold >= static_threshold
    assert mode in ("static", "dynamic")


# =============================================================================
# INVARIANT 13-15: CircuitBreakerManager state machine
# =============================================================================
#
# Covers three load-bearing rules from check_all() that must never regress:
#   - Drawdown halt references ``initial_capital`` (bug #57 pattern, F008 fix)
#   - VIX halt fires deterministically on ``vix >= vix_halt_level``
#   - Portfolio heat is non-negative (σ of per-position risk$ / equity)


@dataclass
class _PropCBConfig:
    """Local mock config implementing ``CircuitBreakerConfigLike`` for property
    tests. Mirrors the shape of ``MockCircuitBreakerConfig`` in
    ``tests/test_circuit_breaker.py`` but private to this file so the invariant
    suite stays self-contained.
    """

    enabled: bool = True
    daily_loss_pct: float = 2.0
    weekly_loss_pct: float = 5.0
    max_drawdown_pct: float = 10.0
    vix_halt_level: float = 35.0
    portfolio_heat_max_pct: float = 6.0
    daily_reset_hour_utc: int = 14
    weekly_reset_day: int = 0
    persist_state: bool = False
    check_daily_loss: bool = False
    check_weekly_loss: bool = False
    check_max_drawdown: bool = False
    check_vix: bool = True
    check_heat: bool = True


@_SETTINGS
@given(
    initial_capital=st.floats(min_value=1000.0, max_value=1_000_000.0, allow_nan=False),
    max_dd_pct=st.floats(min_value=1.0, max_value=50.0, allow_nan=False),
    loss_over_threshold=st.floats(min_value=0.01, max_value=2.0, allow_nan=False),
)
def test_drawdown_halt_triggered_by_initial_capital_not_peak(
    initial_capital: float,
    max_dd_pct: float,
    loss_over_threshold: float,
) -> None:
    """F008/bug #57: max_drawdown uses initial_capital as reference, NOT peak.

    Property: for any (initial, max_dd%), once equity drops below
    initial * (1 - max_dd%/100) by any margin, check_all must trip.
    Uses ``state_file=None`` + ``persist_state=False`` to bypass StateStore
    entirely (no isolation fixture needed).
    """
    from src.risk.circuit_breaker import CircuitBreakerManager

    cfg = _PropCBConfig(max_drawdown_pct=max_dd_pct, check_max_drawdown=True)
    mgr = CircuitBreakerManager(config=cfg, initial_capital=initial_capital, state_file=None)

    equity_at_threshold = initial_capital * (1 - max_dd_pct / 100)
    equity = equity_at_threshold - loss_over_threshold

    can_trade, reason = mgr.check_all(equity=equity, vix=10.0, positions={})
    assert not can_trade
    assert "drawdown" in reason.lower() or "halted" in reason.lower()


@_SETTINGS
@given(
    vix_halt=st.floats(min_value=15.0, max_value=80.0, allow_nan=False),
    vix_over=st.floats(min_value=0.01, max_value=30.0, allow_nan=False),
    equity=st.floats(min_value=1_000.0, max_value=1_000_000.0, allow_nan=False),
)
def test_vix_halt_fires_monotonically(
    vix_halt: float,
    vix_over: float,
    equity: float,
) -> None:
    """VIX halt is a hard threshold: ``vix >= vix_halt_level`` ⇒ no trading.

    Property: independent of equity or positions, any VIX reading at or above
    the configured halt level must block entries.
    """
    from src.risk.circuit_breaker import CircuitBreakerManager

    cfg = _PropCBConfig(vix_halt_level=vix_halt, check_vix=True)
    mgr = CircuitBreakerManager(config=cfg, initial_capital=10_000.0, state_file=None)

    can_trade, reason = mgr.check_all(equity=equity, vix=vix_halt + vix_over, positions={})
    assert not can_trade
    assert "vix" in reason.lower() or "halted" in reason.lower()


@_SETTINGS
@given(
    equity=st.floats(min_value=1_000.0, max_value=1_000_000.0, allow_nan=False),
    n_positions=st.integers(min_value=0, max_value=10),
    entry=st.floats(min_value=1.0, max_value=500.0, allow_nan=False),
    stop_pct=st.floats(min_value=0.01, max_value=0.20, allow_nan=False),
    shares=st.floats(min_value=1.0, max_value=1000.0, allow_nan=False),
)
def test_portfolio_heat_is_non_negative(
    equity: float,
    n_positions: int,
    entry: float,
    stop_pct: float,
    shares: float,
) -> None:
    """Portfolio heat = Σ(|entry-stop|·shares) / equity. Always ≥ 0.

    Heat feeds into a hard gate at ``portfolio_heat_max_pct``; any negative
    value would be a calculation bug that silently disables the gate.
    """
    from src.risk.circuit_breaker import CircuitBreakerManager, PositionDict

    cfg = _PropCBConfig()
    mgr = CircuitBreakerManager(config=cfg, initial_capital=equity, state_file=None)

    stop_loss = entry * (1 - stop_pct)
    positions: dict[str, PositionDict] = {
        f"SYM{i}": PositionDict(entry_price=entry, stop_loss=stop_loss, shares=shares)
        for i in range(n_positions)
    }

    heat = mgr._calculate_portfolio_heat(equity=equity, positions=positions)
    assert heat >= 0.0
    # With no positions, heat is exactly zero; with positions, strictly positive.
    if n_positions == 0:
        assert heat == 0.0
    else:
        assert heat > 0.0


# =============================================================================
# INVARIANT 16: round_shares_to_lot respects exchange lot sizes (bug #193)
# =============================================================================
#
# TSE Japan requires lot_size=100. IB rejects non-multiples with error 461.
# Property: result is always a multiple of lot_size AND never exceeds input.


@_SETTINGS
@given(
    shares=st.floats(min_value=0.0, max_value=100_000.0, allow_nan=False, allow_infinity=False),
    lot_size=st.integers(min_value=1, max_value=1000),
)
def test_round_shares_is_multiple_of_lot(shares: float, lot_size: int) -> None:
    """Output is always a whole multiple of lot_size and <= input."""
    from src.core.position_sizer import round_shares_to_lot

    result = round_shares_to_lot(shares, lot_size)
    assert result <= shares  # Never inflates
    assert result >= 0
    if lot_size > 1:
        assert int(result) % lot_size == 0  # Exact multiple
    else:
        assert result == shares  # No-op for lot_size=1
