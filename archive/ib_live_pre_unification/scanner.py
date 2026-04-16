"""
IB Live V4 Scanner — Signal Scanning + Entry Orchestration
============================================================

Extracted from IBLiveTraderV4 methods (ib_live_v4.py):
  - _update_regime          (line 3159)
  - _check_io_entry_criteria (line 3181)
  - _check_intra_cycle_correlation (line 3309)
  - _can_enter              (line 848)
  - _calculate_shares       (line 901)
  - _scan_and_enter         (line 3385)

Each function takes explicit parameters instead of ``self``, making them
testable without instantiating the full trader class.

Created: 2026-02-11
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol

from src.core.constants import (
    BULL_ETFS,
    INVERSE_ETFS,
    SECTOR_MAP,
)
from src.core.entry_filters import (
    EntryDecision,
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_max,
    can_enter_smart,
)
from src.core.position_sizer import (
    calculate_carver_size,
    calculate_cfd_size,
    calculate_futures_size,
    calculate_smart_size,
    calculate_standard_size,
    get_transition_multiplier,
)
from src.core.symbol_registry import (
    CORRELATED_PAIRS,
    get_market_group,
    get_price_in_usd,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_forex,
    is_futures,
    is_leveraged_etf,
)
from src.indicators.core import atr_scalar, efficiency_ratio_from_df

try:
    from src.signals.validation import validate_signal
except ImportError:
    validate_signal = None  # type: ignore[assignment]

try:
    from src.utils.validation import OHLCVValidator

    _ohlcv_validator = OHLCVValidator()
except ImportError:
    _ohlcv_validator = None  # type: ignore[assignment]


from src.ib_live.constants import (
    BATCH_TIMEOUT,
    MAX_LEVERAGED_ETFS,
    MAX_PER_SECTOR,
    MIN_TREND_BARS,
    REOPEN_COOLDOWN_MINUTES,
)
from src.ib_live.state_manager import build_snapshot

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.core import Trade
    from src.core.trading_config import TradingConfig
    from src.ibkr.position_bridge import IBPositionBridge

logger = logging.getLogger(__name__)

# Per-market scorer cache: market group -> ScorerLike instance
_ib_scorer_cache: dict[str, ScorerLike] = {}

# Entry rejection cache: symbol -> rejection timestamp (epoch seconds).
# Symbols that fail IB contract creation (Error 200) or lot-size validation
# (Error 388) are cached here to avoid re-attempting every 5-min cycle.
# TTL: 24 hours (86400 seconds).
ENTRY_REJECTION_TTL = 86400.0
entry_rejection_cache: dict[str, float] = {}


def fetch_ib_scanner_candidates(
    connector: Any,
    scan_codes: list[str],
    max_candidates: int = 10,
    log: logging.Logger | None = None,
) -> list[str]:
    """Query IB scanner for intraday movers.

    Queries each scan code and returns a deduplicated list of symbols,
    capped at *max_candidates*.  Never raises — returns ``[]`` on failure.
    """
    _log = log or logger
    seen: set[str] = set()
    result: list[str] = []
    for code in scan_codes:
        try:
            symbols = connector.query_scanner(scan_code=code, max_results=max_candidates)
        except Exception:
            _log.warning("[IB_SCANNER] query_scanner(%s) failed", code, exc_info=True)
            continue
        for s in symbols:
            if s not in seen and len(result) < max_candidates:
                seen.add(s)
                result.append(s)
    if result:
        _log.info("[IB_SCANNER] %d candidates: %s", len(result), result[:5])
    return result


def _get_scorer_for_symbol(symbol: str, config: TradingConfig, fallback: ScorerLike) -> ScorerLike:
    """Get or create a scorer with per-market indicator params.

    Caches one scorer per market group (e.g. crypto, us_stock, european)
    so that all symbols in the same market share the same instance.

    Args:
        symbol: Trading symbol to classify.
        config: TradingConfig with per-market indicator overrides.
        fallback: Default scorer to use when no per-market params exist.

    Returns:
        A scorer configured for the symbol's market group.
    """
    market = get_market_group(symbol)
    if market not in _ib_scorer_cache:
        if market == "cfd":
            try:
                from src.signals.cfd_scorer import CfdIndexScorer

                _ib_scorer_cache[market] = CfdIndexScorer()
            except ImportError:
                _ib_scorer_cache[market] = fallback
        elif market == "forex":
            try:
                from src.signals.forex_scorer import ForexScorer

                _ib_scorer_cache[market] = ForexScorer()
            except ImportError:
                _ib_scorer_cache[market] = fallback
        else:
            try:
                indicator_params = config.get_indicator_params(market)
            except (AttributeError, TypeError):
                indicator_params = {}
            if indicator_params:
                try:
                    from src.signals.unified_scorer import UnifiedSignalScorer

                    _ib_scorer_cache[market] = UnifiedSignalScorer.from_params(indicator_params)
                except ImportError:
                    _ib_scorer_cache[market] = fallback
            else:
                _ib_scorer_cache[market] = fallback
    return _ib_scorer_cache[market]


# =========================================================================
# Protocols for duck-typed dependencies
# =========================================================================


class RegimeDetectorLike(Protocol):
    """Protocol for market regime detector (optional dependency)."""

    def get_full_regime(self) -> Any: ...


class PriceFetcherLike(Protocol):
    """Protocol for price fetcher (optional dependency)."""

    def get_price(self, symbol: str) -> float | None: ...


class CircuitBreakerLike(Protocol):
    """Protocol for circuit breaker manager (optional dependency)."""

    def check_all(
        self, equity: float, vix: float, positions: dict[str, Any]
    ) -> tuple[bool, str]: ...


class CalendarLike(Protocol):
    """Protocol for trading calendar (optional dependency)."""

    def should_close_for_eod(self, symbol: str, minutes_before_close: int) -> tuple[bool, str]: ...

    def is_safe_to_trade(self, symbol: str) -> Any: ...

    def is_market_open(self, symbol: str) -> bool: ...


class SectorRegimeLike(Protocol):
    """Protocol for sector regime detector (optional dependency)."""

    def should_trade_with_sector(self, symbol: str, direction: str) -> tuple[bool, Any, str]: ...


class ScorerLike(Protocol):
    """Protocol for signal scorer (optional dependency)."""

    def generate_signal(self, df: Any, symbol: str) -> Any: ...


class DataFetcherLike(Protocol):
    """Protocol for data fetcher (optional dependency)."""

    def fetch(self, symbol: str, period: str, interval: str) -> Any: ...

    def fetch_batch(self, symbols: list[str], interval: str, period: str) -> dict[str, Any]: ...


# =========================================================================
# SCAN CONTEXT — groups the 25+ parameters for scan_and_enter()
# =========================================================================


@dataclass
class ScanContext:
    """Groups all parameters needed by :func:`scan_and_enter`.

    Avoids a 25+ keyword-argument function signature.  The caller
    constructs one ``ScanContext`` and passes it as a single argument.
    """

    # Core dependencies
    scorer: ScorerLike
    data_fetcher: DataFetcherLike
    validated_symbols: dict[str, str]
    config: TradingConfig
    portfolio_name: str

    # Portfolio state
    positions: dict[str, IBPositionBridge]
    trades: list[Trade]
    recently_closed: dict[str, datetime]
    equity: float
    cash: float
    peak_equity: float
    day_start_equity: float
    consecutive_losses: int
    current_regime: str
    current_vix: float
    cooling_until: datetime | None

    # Optional dependencies
    circuit_breaker: CircuitBreakerLike | None = None
    calendar: CalendarLike | None = None
    sector_regime: SectorRegimeLike | None = None

    # Config values
    vix_halt_level: float = 35.0
    eod_close_minutes: int = 15
    crypto_disabled: bool = False

    # Notification + logging callbacks
    notify_fn: Callable[[str], None] | None = None
    log_decision_fn: Callable[[str, str, str], None] | None = None

    # Entry execution callback (avoids circular import)
    execute_entry_fn: Callable[[str, dict[str, Any]], bool] | None = None

    # Concurrency
    fetch_executor: ThreadPoolExecutor | None = None

    # Price fetcher for live price override
    get_current_price_fn: Callable[[str], float | None] | None = None

    # Notification state (for state_updates propagation)
    cb_notified: bool = False
    cooling_notified: bool = False
    leveraged_etfs: set[str] | list[str] | None = None

    # Mid-scan heartbeat callback (scan takes 8-9 min, Bug #108)
    heartbeat_fn: Callable[[], None] | None = None

    # IB Scanner candidates (Phase 4A)
    ib_scanner_candidates: list[str] = field(default_factory=list)

    # Conditional order callback (Phase 4B)
    execute_conditional_fn: Callable[[str, dict[str, Any]], bool] | None = None
    conditional_enabled: bool = False
    conditional_trigger_pct: float = 0.3

    log: logging.Logger | None = None


# =========================================================================
# UPDATE REGIME
# =========================================================================


def update_regime(
    regime_detector: RegimeDetectorLike | None,
    price_fetcher: PriceFetcherLike | None,
    current_regime: str,
    current_vix: float,
    log: logging.Logger | None = None,
) -> tuple[str, float]:
    """Update market regime and VIX (called every ~5min).

    Args:
        regime_detector: MarketRegimeDetector instance (or None).
        price_fetcher: PriceFetcher instance for VIX lookup (or None).
        current_regime: Current regime string (fallback if update fails).
        current_vix: Current VIX value (fallback if update fails).
        log: Logger instance (falls back to module logger).

    Returns:
        Tuple of (regime_str, vix_float) with updated values.
    """
    _log = log or logger
    regime = current_regime
    vix = current_vix

    if regime_detector:
        try:
            regime_state = regime_detector.get_full_regime()
            if regime_state:
                regime = regime_state.trend_regime.value
        except Exception as e:
            _log.warning("Regime update error: %s", e)

    # VIX update via price fetcher
    if price_fetcher:
        try:
            vix_price = price_fetcher.get_price("^VIX")
            if vix_price and vix_price > 0:
                vix = float(vix_price)
        except Exception as e:
            _log.warning("VIX fetch failed (fail-close to 50.0): %s", e)
            vix = 50.0  # Fail-close: assume extreme VIX (above 35 halt threshold)

    return regime, vix


# =========================================================================
# CHECK I/O ENTRY CRITERIA
# =========================================================================


def check_io_entry_criteria(
    signal: dict[str, Any],
    positions: dict[str, IBPositionBridge],
    config: TradingConfig,
    circuit_breaker: CircuitBreakerLike | None,
    calendar: CalendarLike | None,
    sector_regime: SectorRegimeLike | None,
    portfolio_name: str,  # noqa: ARG001
    cooling_until: datetime | None,
    day_start_equity: float,
    equity: float,
    current_vix: float,
    recently_closed: dict[str, datetime],
    vix_halt_level: float,
    eod_close_minutes: int,
    notify_fn: Callable[[str], None] | None = None,
    cb_notified: bool = False,
    cooling_notified: bool = False,
    log: logging.Logger | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """I/O-dependent entry checks (before pure core filter).

    Replicates paper_trader_v4.py's _check_base_entry_criteria():
    circuit breakers, cooling, VIX halt, EOD, cooldown, sector regime,
    calendar safety.

    Args:
        signal: Signal dict with symbol, score, entry_price, stop_loss, etc.
        positions: Current open positions (symbol -> IBPositionBridge).
        config: Frozen TradingConfig.
        circuit_breaker: CircuitBreakerManager instance (or None).
        calendar: TradingCalendar instance (or None).
        sector_regime: SectorRegimeDetector instance (or None).
        portfolio_name: Portfolio name (e.g. "CARVER").
        cooling_until: Datetime when cooling period ends (or None).
        day_start_equity: Equity at start of current trading day.
        equity: Current equity value.
        current_vix: Current VIX level.
        recently_closed: Recently closed symbols (symbol -> close time).
        vix_halt_level: VIX threshold for halting entries.
        eod_close_minutes: Minutes before close to stop entering.
        notify_fn: Optional callback for Telegram notifications.
        cb_notified: Whether circuit breaker was already notified.
        cooling_notified: Whether cooling was already notified.
        log: Logger instance (falls back to module logger).

    Returns:
        Tuple of (can_enter: bool, reason: str, state_updates: dict).
        state_updates may contain keys like 'cb_notified', 'cb_reason',
        'cooling_notified', 'cooling_until', 'consecutive_losses'
        that the caller should apply to its own state.
    """
    _log = log or logger
    symbol = signal.get("symbol", "")
    direction = "long" if signal.get("score", 0) > 0 else "short"
    state_updates: dict[str, Any] = {}

    # Circuit breakers — uses trailing_stop for current risk, not stale
    # original stop_loss.  Existing positions only (no candidate).
    if circuit_breaker:
        try:
            positions_dict = {
                sym: {
                    "entry_price": b.position.entry_price,
                    "stop_loss": b.position.stop_loss,
                    "trailing_stop": b.position.trailing_stop,
                    "shares": b.position.shares,
                    "multiplier": b.position.multiplier,
                }
                for sym, b in positions.items()
            }
            can_trade, cb_reason = circuit_breaker.check_all(
                equity=equity,
                vix=current_vix,
                positions=positions_dict,
            )
            if not can_trade:
                state_updates["cb_reason"] = cb_reason
                if not cb_notified:
                    if notify_fn:
                        notify_fn(f"CIRCUIT BREAKER -- {cb_reason}")
                    state_updates["cb_notified"] = True
                return False, f"Circuit breaker: {cb_reason}", state_updates
            # CB cleared -- notify once on recovery
            if cb_notified:
                if notify_fn:
                    notify_fn("CIRCUIT BREAKER cleared -- trading resumed")
                state_updates["cb_notified"] = False
                state_updates["cb_reason"] = ""
        except Exception as e:
            _log.warning("Circuit breaker check error (fail-close): %s", e)
            return False, "Circuit breaker error (fail-close)", state_updates

    # Daily loss limit (B4: parity with paper trader entry_pipeline). Bug fix v3.48.9.
    if day_start_equity > 0:
        daily_pnl_pct = ((equity - day_start_equity) / day_start_equity) * 100
        if daily_pnl_pct <= config.risk.daily_loss_limit_pct:
            reason = (
                f"Daily loss limit ({daily_pnl_pct:.1f}% <= {config.risk.daily_loss_limit_pct}%)"
            )
            _log.warning("[IB] %s: %s", symbol, reason)
            return False, reason, state_updates

    # Emergency drawdown halt (B5: parity with paper trader). Bug fix v3.48.9.
    if equity > 0 and day_start_equity > 0:
        peak = max(day_start_equity, equity)
        drawdown = ((peak - equity) / peak) * 100
        if drawdown >= config.risk.emergency_drawdown_pct:
            reason = (
                f"Emergency halt (drawdown {drawdown:.1f}% >= "
                f"{config.risk.emergency_drawdown_pct}%)"
            )
            _log.warning("[IB] %s: %s", symbol, reason)
            return False, reason, state_updates

    # Cooling period (smart cooldown: 3 losses > $3 = 30min pause)
    if cooling_until and datetime.now(tz=UTC) < cooling_until:
        remaining = (cooling_until - datetime.now(tz=UTC)).total_seconds() / 60
        if not cooling_notified:
            if notify_fn:
                notify_fn(f"COOLING -- {remaining:.0f}min pause (consecutive losses)")
            state_updates["cooling_notified"] = True
        return False, f"Cooling ({remaining:.0f}min)", state_updates
    if cooling_until:
        # Cooling period expired -- reset state
        state_updates["cooling_until"] = None
        state_updates["consecutive_losses"] = 0
        state_updates["cooling_notified"] = False
        if notify_fn:
            notify_fn("COOLING cleared -- trading resumed")

    # VIX halt
    if current_vix > vix_halt_level:
        return False, f"VIX {current_vix:.0f} > {vix_halt_level}", state_updates

    # EOD check: don't enter near market close
    # Exempt: crypto, crypto futures, CME futures, forex, CFD indices (near-24h markets)
    _eod_exempt = (
        is_crypto(symbol)
        or is_crypto_futures(symbol)
        or is_futures(symbol)
        or is_forex(symbol)
        or is_cfd_index(symbol)
    )
    if not _eod_exempt and calendar:
        try:
            should_close, eod_reason = calendar.should_close_for_eod(
                symbol, minutes_before_close=eod_close_minutes
            )
            if should_close:
                return False, f"EOD: {eod_reason}", state_updates
        except Exception as e:
            _log.warning("EOD check error for %s: %s — REJECTING (fail-close)", symbol, e)
            return False, f"EOD check error: {e}", state_updates

    # Recently closed cooldown
    if symbol in recently_closed:
        closed_time = recently_closed[symbol]
        elapsed = datetime.now(tz=UTC) - closed_time
        if elapsed < timedelta(minutes=REOPEN_COOLDOWN_MINUTES):
            remaining = REOPEN_COOLDOWN_MINUTES - elapsed.total_seconds() / 60
            return False, f"Cooldown ({remaining:.0f}min)", state_updates

    # Sector regime: check sector momentum
    # Exempt: crypto, crypto futures, CME futures, forex, CFD indices
    if not _eod_exempt and sector_regime:
        try:
            can_trade, _, sector_reason = sector_regime.should_trade_with_sector(symbol, direction)
            if not can_trade:
                return False, f"Sector: {sector_reason}", state_updates
        except Exception as e:
            _log.warning(
                "Sector regime check failed for %s: %s — REJECTING (fail-close)", symbol, e
            )
            return False, f"Sector check error: {e}", state_updates

    # Calendar safety: FOMC, CPI, earnings, etc.
    # Exempt: crypto, crypto futures, CME futures, forex, CFD indices
    if not _eod_exempt and calendar:
        try:
            window = calendar.is_safe_to_trade(symbol)
            if hasattr(window, "can_trade") and not window.can_trade:
                return False, f"Calendar: {window.reason}", state_updates
        except Exception as e:
            _log.warning(
                "Calendar safety check failed for %s: %s — REJECTING (fail-close)", symbol, e
            )
            return False, f"Calendar check error: {e}", state_updates

    # Explicit market-open guard (LOW-A8: defense-in-depth)
    # Futures are NOT exempt — is_market_open() handles exchange-specific hours
    # (CME ~23h, CBOT grains restricted, etc.). Only crypto/forex are exempt.
    _market_open_exempt = (
        is_crypto(symbol) or is_crypto_futures(symbol) or is_forex(symbol) or is_cfd_index(symbol)
    )
    if not _market_open_exempt and calendar:
        try:
            if not calendar.is_market_open(symbol):
                return False, f"Market closed for {symbol}", state_updates
        except Exception as e:
            _log.warning("Market open check error for %s: %s — REJECTING (fail-close)", symbol, e)
            return False, f"Market open check error: {e}", state_updates

    return True, "OK", state_updates


# =========================================================================
# CHECK INTRA-CYCLE CORRELATION
# =========================================================================


def check_intra_cycle_correlation(
    symbol: str,
    positions: dict[str, IBPositionBridge],
    cycle_entries: list[str],
    config: TradingConfig,
    data_fetcher: DataFetcherLike | None,
    log: logging.Logger | None = None,
) -> tuple[bool, str]:
    """Check correlation between candidate and existing positions + cycle entries.

    1. Hardcoded CORRELATED_PAIRS check (instant, no I/O) against both
       existing positions and cycle entries.
    2. Statistical correlation check (data fetch) against cycle entries only
       (existing positions were already checked at their own entry time).

    Args:
        symbol: Candidate symbol to check.
        positions: Current open positions (symbol -> IBPositionBridge).
        cycle_entries: Symbols already entered in the current scan cycle.
        config: Frozen TradingConfig (for correlation thresholds).
        data_fetcher: Data fetcher for statistical correlation (or None).
        log: Logger instance (falls back to module logger).

    Returns:
        Tuple of (ok: bool, reason: str). ok=True means no conflict.
    """
    _log = log or logger

    # Build combined list: existing positions + symbols entered this cycle
    symbols_to_check = list(positions.keys()) + list(cycle_entries)
    if not symbols_to_check:
        return True, ""

    # --- Stage 1: Hardcoded CORRELATED_PAIRS (no I/O, always checked) ---
    correlated_peers = CORRELATED_PAIRS.get(symbol, set())
    for peer in correlated_peers:
        if peer in symbols_to_check:
            _log.info("Hardcoded correlation block: %s <-> %s", symbol, peer)
            return False, f"Hardcoded correlation: {symbol} <-> {peer}"

    # --- Stage 2: Statistical correlation (cycle entries only) ---
    if not cycle_entries or not data_fetcher:
        return True, ""

    threshold = (
        config.crypto.correlation_threshold
        if is_crypto(symbol) or is_crypto_futures(symbol)
        else config.risk.correlation_threshold_stock
    )

    try:
        import pandas as pd

        new_data = data_fetcher.fetch(symbol, period="30d", interval="1d")
        if new_data is None or len(new_data) < 20:
            return True, ""  # Can't check, allow

        for other in cycle_entries:
            try:
                other_data = data_fetcher.fetch(other, period="30d", interval="1d")
                if other_data is None or len(other_data) < 20:
                    continue
                combined = pd.DataFrame(
                    {"new": new_data["close"], "other": other_data["close"]}
                ).dropna()
                if len(combined) < 10:
                    continue
                corr = combined["new"].corr(combined["other"])  # pyright: ignore[reportArgumentType]
                if abs(corr) >= threshold:
                    _log.info(
                        "Intra-cycle correlation: %s vs %s = %.2f (threshold %.2f)",
                        symbol,
                        other,
                        corr,
                        threshold,
                    )
                    return False, f"Correlation {symbol} vs {other} = {corr:.2f}"
            except Exception as e:
                _log.debug("Intra-cycle corr error %s vs %s: %s", symbol, other, e)
    except Exception as e:
        _log.debug("Intra-cycle correlation check error: %s", e)

    return True, ""


# =========================================================================
# CAN ENTER (pure core dispatch)
# =========================================================================


def can_enter(
    signal: dict[str, Any],
    portfolio_name: str,
    config: TradingConfig,
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    equity: float,
    cash: float,
    peak_equity: float,
    day_start_equity: float,
    consecutive_losses: int,
    current_regime: str,
    current_vix: float,
    leveraged_etfs: set[str] | list[str] | None = None,
    log: logging.Logger | None = None,
) -> EntryDecision:
    """Dispatch to the appropriate src/core entry filter.

    Passes all I/O-derived context (regime, sector counts, leveraged
    counts) that the pure entry filters need to make decisions.

    Args:
        signal: Signal dict with symbol, score, entry_quality, df, etc.
        portfolio_name: One of CONSERVATIVE/HYBRID/SMART/CARVER/MAX.
        config: Frozen TradingConfig.
        positions: Current open positions (for snapshot building).
        trades: Completed trade history (for snapshot).
        recently_closed: Recently closed symbols (for snapshot).
        equity: Current equity.
        cash: Current cash.
        peak_equity: High-water mark.
        day_start_equity: Equity at start of trading day.
        consecutive_losses: Current consecutive loss count.
        current_regime: Market regime string.
        current_vix: Current VIX level.
        leveraged_etfs: Set of leveraged ETF symbols.
        log: Logger instance (falls back to module logger).

    Returns:
        EntryDecision from src/core entry_filters.
    """
    _log = log or logger

    snapshot = build_snapshot(
        portfolio_name=portfolio_name,
        equity=equity,
        cash=cash,
        positions=positions,
        trades=trades,
        recently_closed=recently_closed,
        peak_equity=peak_equity,
        day_start_equity=day_start_equity,
        consecutive_losses=consecutive_losses,
        leveraged_etfs=leveraged_etfs,
    )

    # Build sector counts from current positions
    sector_counts: dict[str, int] = {}
    for bridge in positions.values():
        sector = SECTOR_MAP.get(bridge.symbol, "other")
        sector_counts[sector] = sector_counts.get(sector, 0) + 1

    leveraged_set = set(leveraged_etfs) if leveraged_etfs else set()
    leveraged_count = sum(
        1 for b in positions.values() if is_leveraged_etf(b.symbol, leveraged_set=leveraged_set)
    )

    common_kw: dict[str, Any] = {
        "current_regime": current_regime,
        "inverse_etfs": frozenset(INVERSE_ETFS),
        "bull_etfs": frozenset(BULL_ETFS),
        "sector_map": SECTOR_MAP,
        "sector_counts": sector_counts,
        "max_per_sector": MAX_PER_SECTOR,
        "max_leveraged": MAX_LEVERAGED_ETFS,
        "leveraged_count": leveraged_count,
    }

    dispatch = {
        "CONSERVATIVE": can_enter_conservative,
        "SMART": can_enter_smart,
        "HYBRID": can_enter_hybrid,
        "CARVER": can_enter_carver,
        "MAX": can_enter_max,
    }
    if portfolio_name not in dispatch:
        return EntryDecision(can_enter=False, reason=f"Unknown portfolio: {portfolio_name}")

    # SMART/HYBRID/MAX need df for A2/A3 momentum/volume checks
    if portfolio_name in ("SMART", "HYBRID", "MAX"):
        common_kw["df"] = signal.get("df")
    # HYBRID and MAX both use VIX-based dynamic R:R thresholds
    if portfolio_name in ("HYBRID", "MAX"):
        common_kw["vix_level"] = current_vix

    # mypy 1.19: needs no-any-return+operator; mypy 1.20: fixed, flags unused-ignore
    return dispatch[portfolio_name](signal, snapshot, config, **common_kw)  # type: ignore[no-any-return, operator, unused-ignore]


# =========================================================================
# CALCULATE SHARES
# =========================================================================


def calculate_shares(
    signal: dict[str, Any],
    equity: float,
    portfolio_name: str,
    config: TradingConfig,
    trades: list[Trade],
    current_regime: str,
    current_vix: float,  # noqa: ARG001
    log: logging.Logger | None = None,
) -> float:
    """Calculate position size using src/core sizer.

    Handles different sizing for futures/CFD/forex/crypto/stocks
    (bug prevention #23, #26, #33).

    Args:
        signal: Signal dict with entry_price/price, atr, symbol.
        equity: Current equity value.
        portfolio_name: One of CONSERVATIVE/HYBRID/SMART/CARVER/MAX.
        config: Frozen TradingConfig.
        trades: Completed trades (for Carver Half-Kelly).
        current_regime: Market regime string (for transition multiplier).
        current_vix: Current VIX (unused here but available for future use).
        log: Logger instance (falls back to module logger).

    Returns:
        Number of shares/contracts (float, >= 0). Caller must round
        appropriately (int for stocks/futures, 8 decimals for crypto).
    """
    _log = log or logger
    entry_price = signal.get("entry_price", signal.get("price", 0))
    atr = signal.get("atr", 0)
    symbol = signal.get("symbol", "")

    # Crypto futures: integer contract sizing
    if is_crypto_futures(symbol):
        return calculate_futures_size(
            equity=equity,
            price=entry_price,
            max_position_pct=config.positions.max_position_pct,
            multiplier=config.met_futures.multiplier,
            margin_per_contract=config.met_futures.margin_per_contract,
        )

    # CFD indices: margin-percentage sizing with notional cap
    if is_cfd_index(symbol):
        from src.core.symbol_registry import get_cfd_spec

        cfd_spec = get_cfd_spec(symbol)
        if cfd_spec and cfd_spec.margin_pct is not None:
            return calculate_cfd_size(
                equity=equity,
                price=entry_price,
                max_position_pct=config.positions.max_position_pct,
                margin_pct=cfd_spec.margin_pct,
                max_notional_pct=config.cfd.max_notional_pct,
            )
        return 0

    # CME futures: margin-based sizing from registry
    if is_futures(symbol) and not is_crypto_futures(symbol):
        from src.core.symbol_registry import get_contract_spec

        fut_spec = get_contract_spec(symbol)
        if (
            fut_spec
            and fut_spec.multiplier is not None
            and fut_spec.margin_per_contract is not None
        ):
            return calculate_futures_size(
                equity=equity,
                price=entry_price,
                max_position_pct=config.positions.max_position_pct,
                multiplier=fut_spec.multiplier,
                margin_per_contract=fut_spec.margin_per_contract,
            )
        return 0

    # Forex: ATR-based pip sizing from registry
    if is_forex(symbol):
        from src.core.position_sizer import calculate_forex_size
        from src.core.symbol_registry import get_forex_spec

        fx_spec = get_forex_spec(symbol)
        if fx_spec and atr > 0 and fx_spec.pip_size is not None and fx_spec.min_lot is not None:
            return calculate_forex_size(
                equity=equity,
                price=entry_price,
                atr=atr,
                pip_size=fx_spec.pip_size,
                min_lot=fx_spec.min_lot,
                symbol=symbol,
            )
        return 0

    if portfolio_name in ("CARVER", "HYBRID"):
        shares = calculate_carver_size(
            equity=equity,
            entry_price=entry_price,
            atr=atr,
            trades_pnl=[t.pnl for t in trades],
            config=config,
            transition_multiplier=get_transition_multiplier(current_regime, config),
        )
    elif portfolio_name == "SMART":
        base = calculate_standard_size(
            equity=equity,
            entry_price=entry_price,
            max_position_pct=config.positions.max_position_pct,
        )
        shares = calculate_smart_size(base, signal.get("score", 0), config)
    elif portfolio_name == "MAX":
        shares = calculate_carver_size(
            equity=equity,
            entry_price=entry_price,
            atr=atr,
            trades_pnl=[t.pnl for t in trades],
            config=config,
            transition_multiplier=get_transition_multiplier(current_regime, config),
        )
    else:
        shares = calculate_standard_size(
            equity=equity,
            entry_price=entry_price,
            max_position_pct=config.positions.max_position_pct,
        )

    return max(shares, 0)


# =========================================================================
# CONDITIONAL ORDER HELPERS (Phase 4B)
# =========================================================================


def _price_too_far(
    signal: dict[str, Any],
    trigger_pct: float,
    get_price_fn: Callable[[str], float | None] | None = None,
) -> bool:
    """Check if current price is too far from signal entry for immediate fill.

    Returns True if price is > trigger_pct% above entry (LONG) or below (SHORT),
    meaning a conditional (limit-with-trigger) order is preferred.
    """
    entry = signal.get("entry_price", 0)
    if not entry or entry <= 0:
        return False
    symbol = signal.get("symbol", "")
    if get_price_fn:
        current = get_price_fn(symbol)
        if current and current > 0:
            pct_diff = abs(current - entry) / entry * 100
            return bool(pct_diff > trigger_pct)
    return False


# =========================================================================
# SCAN AND ENTER (main orchestrator)
# =========================================================================


def scan_and_enter(ctx: ScanContext) -> dict[str, Any]:
    """Scan all validated symbols for signals and attempt entries.

    Replicates paper_trader_v4.py scan_for_signals() pattern:
    1. Group symbols by timeframe
    2. Filter out closed markets (non-crypto)
    3. Batch fetch market data per timeframe (parallel)
    4. Score each symbol via UnifiedSignalScorer
    5. Validate signals, sort by |score|
    6. For each signal: I/O checks -> core filter -> execute entry

    Args:
        ctx: A :class:`ScanContext` grouping all scan parameters.

    Returns:
        Dict with state updates the caller should apply::

            {
                "cycle_entries": list[str],    # symbols entered this cycle
                "cb_notified": bool,           # updated CB notification flag
                "cb_reason": str,              # updated CB reason
                "cooling_notified": bool,      # updated cooling flag
                "cooling_until": datetime|None, # updated cooling deadline
                "consecutive_losses": int,     # updated loss count
            }
    """
    # Unpack ctx into local names for readability (avoids ctx.X everywhere)
    scorer = ctx.scorer
    data_fetcher = ctx.data_fetcher
    validated_symbols = ctx.validated_symbols
    config = ctx.config
    portfolio_name = ctx.portfolio_name
    positions = ctx.positions
    trades = ctx.trades
    recently_closed = ctx.recently_closed
    equity = ctx.equity
    cash = ctx.cash
    peak_equity = ctx.peak_equity
    day_start_equity = ctx.day_start_equity
    consecutive_losses = ctx.consecutive_losses
    current_regime = ctx.current_regime
    current_vix = ctx.current_vix
    cooling_until = ctx.cooling_until
    circuit_breaker = ctx.circuit_breaker
    calendar = ctx.calendar
    sector_regime = ctx.sector_regime
    vix_halt_level = ctx.vix_halt_level
    eod_close_minutes = ctx.eod_close_minutes
    crypto_disabled = ctx.crypto_disabled
    notify_fn = ctx.notify_fn
    log_decision_fn = ctx.log_decision_fn
    execute_entry_fn = ctx.execute_entry_fn
    fetch_executor = ctx.fetch_executor
    get_current_price_fn = ctx.get_current_price_fn
    cb_notified = ctx.cb_notified
    cooling_notified = ctx.cooling_notified
    leveraged_etfs = ctx.leveraged_etfs
    execute_conditional_fn = ctx.execute_conditional_fn
    conditional_enabled = ctx.conditional_enabled
    conditional_trigger_pct = ctx.conditional_trigger_pct
    log = ctx.log

    _log = log or logger

    result: dict[str, Any] = {
        "cycle_entries": [],
        "cb_notified": cb_notified,
        "cb_reason": "",
        "cooling_notified": cooling_notified,
        "cooling_until": cooling_until,
        "consecutive_losses": consecutive_losses,
    }

    # ── Merge IB scanner candidates (Phase 4A) ─────────────────────────
    # Shallow-copy to avoid mutating the persistent registry in ib_live_v4.
    # IB scanner candidates pass through the SAME pipeline: qualify → fetch → score → enter.
    if ctx.ib_scanner_candidates:
        validated_symbols = dict(validated_symbols)  # local copy
        for ib_sym in ctx.ib_scanner_candidates:
            if ib_sym not in validated_symbols:
                validated_symbols[ib_sym] = "1h"  # Default timeframe
                _log.info("[IB_SCANNER] Added candidate: %s", ib_sym)

    symbols = list(validated_symbols.keys())
    if not symbols:
        _log.warning("No validated symbols to scan")
        return result

    # ── Helper to get timeframe for a symbol ──────────────────────────
    from src.utils.timeframe import get_timeframe as _get_timeframe_shared

    def _get_tf(sym: str) -> str:
        return _get_timeframe_shared(sym, validated_symbols)

    # ── Group by timeframe ────────────────────────────────────────────
    by_timeframe: dict[str, list[str]] = {}
    for symbol in symbols:
        tf = _get_tf(symbol)
        by_timeframe.setdefault(tf, []).append(symbol)

    # ── Filter spot crypto if disabled for session ────────────────────
    # (Crypto futures trade on CME, not affected by spot restrictions)
    if crypto_disabled:
        for tf in list(by_timeframe.keys()):
            by_timeframe[tf] = [
                s for s in by_timeframe[tf] if not is_crypto(s) or is_crypto_futures(s)
            ]
            if not by_timeframe[tf]:
                del by_timeframe[tf]

    # ── Filter closed markets (exempt: crypto, forex only) ──
    # Futures are NOT exempt — is_market_open() handles exchange-specific hours
    # (CME/COMEX/NYMEX ~23h pass, CBOT grains rejected during 5h40m gap)
    if calendar:
        for tf in list(by_timeframe.keys()):
            by_timeframe[tf] = [
                s
                for s in by_timeframe[tf]
                if is_crypto(s) or is_crypto_futures(s) or is_forex(s) or calendar.is_market_open(s)
            ]
            if not by_timeframe[tf]:
                del by_timeframe[tf]

    total_symbols = sum(len(v) for v in by_timeframe.values())
    if total_symbols == 0:
        _log.debug("No markets open, skipping scan")
        return result

    # ── Batch fetch & score (parallel per timeframe) ──────────────────
    signals: list[dict[str, Any]] = []
    # ib_async is NOT thread-safe — reqHistoricalData must run on the
    # IB event loop thread.  When the fetcher wraps IB, call directly
    # from the main thread instead of dispatching to a ThreadPoolExecutor.
    use_executor = getattr(data_fetcher, "thread_safe", True)
    executor = fetch_executor or ThreadPoolExecutor(max_workers=4)
    _executor_owned = fetch_executor is None  # Track if we created it
    fetch_tasks: dict[str, tuple[Any, list[str]]] = {}
    fetch_results: dict[str, dict[str, Any]] = {}  # For direct (non-executor) calls
    for tf, tf_symbols in by_timeframe.items():
        period = "60d" if tf in ("4h", "1h") else "5d"
        _log.info("Batch fetching %s symbols (%s)", len(tf_symbols), tf)
        if use_executor:
            future = executor.submit(
                data_fetcher.fetch_batch,
                tf_symbols,
                interval=tf,
                period=period,
            )
            fetch_tasks[tf] = (future, tf_symbols)
        else:
            # Direct call on main thread (required for IB data fetcher)
            try:
                fetch_results[tf] = data_fetcher.fetch_batch(tf_symbols, interval=tf, period=period)
            except Exception as e:
                _log.error("Batch fetch FAILED (%s): %s", tf, e)
                fetch_results[tf] = {}

    # Collect results from executor (if used)
    for tf, (future, _tf_symbols) in fetch_tasks.items():
        try:
            fetch_results[tf] = future.result(timeout=BATCH_TIMEOUT)
        except Exception as e:
            _log.error("Batch fetch FAILED (%s): %s", tf, e)

    # Mid-scan heartbeat: batch fetch done, scoring next (~4-5 min).
    # Without this, heartbeat goes stale and Telegram shows "IB off" (Bug #108).
    if ctx.heartbeat_fn:
        try:
            ctx.heartbeat_fn()
        except Exception:
            _log.debug("batch heartbeat failed", exc_info=True)

    # ── Process fetched data & score ────────────────────────────────
    for tf, tf_symbols in by_timeframe.items():
        batch_data = fetch_results.get(tf, {})
        for sym in tf_symbols:
            try:
                df = batch_data.get(sym)
                if df is None or len(df) < MIN_TREND_BARS:
                    continue

                # Validate OHLCV data quality before scoring
                if _ohlcv_validator is not None:
                    validation = _ohlcv_validator.validate(df, sym)
                    if not validation.is_valid:
                        _log.warning("[OHLCV_REJECT] %s: %s", sym, validation.errors)
                        continue

                market_scorer = _get_scorer_for_symbol(sym, config, scorer)
                signal_obj = market_scorer.generate_signal(df, sym)
                if signal_obj is None or signal_obj.score == 0:
                    continue

                sig = {
                    "symbol": sym,
                    "score": signal_obj.score,
                    "direction": signal_obj.direction,
                    "entry_quality": signal_obj.entry_quality,
                    "entry_price": signal_obj.price,
                    "stop_loss": signal_obj.stop_loss,
                    "target": signal_obj.target,
                    "risk_reward": signal_obj.risk_reward,
                    "efficiency_ratio": efficiency_ratio_from_df(df),
                    "atr": atr_scalar(df),
                    "df": df,  # For A2/A3 momentum/volume checks
                }

                # Convert Yahoo local-currency prices to USD for intl stocks
                # (e.g., .JO=ZAR, .L=GBp, .T=JPY). No-op for US/crypto.
                sig["entry_price"] = get_price_in_usd(float(sig["entry_price"]), sym)
                sig["stop_loss"] = get_price_in_usd(float(sig["stop_loss"]), sym)
                sig["target"] = get_price_in_usd(float(sig["target"]), sym)
                sig["atr"] = get_price_in_usd(float(sig["atr"]), sym)

                # Validate signal integrity
                if validate_signal is not None and not validate_signal(
                    sig, symbol=sym, strict=True, log_rejections=True
                ):
                    continue

                # Capture signal price for TCA (before live price override)
                sig["signal_price"] = sig["entry_price"]

                # Use live price if available (convert to USD like signal prices)
                if get_current_price_fn:
                    price = get_current_price_fn(sym)
                    if price and price > 0:
                        # Already USD from helpers.get_current_price()
                        sig["entry_price"] = price
                signals.append(sig)
            except Exception as e:
                _log.debug("Signal error %s: %s", sym, e)

    # Clean up executor if we created it (always, even on exception)
    if _executor_owned:
        try:
            executor.shutdown(wait=False)
        except Exception:
            logger.debug("Executor shutdown error", exc_info=True)

    # ── Sort by absolute score (strongest first) ──────────────────────
    signals.sort(key=lambda s: abs(s.get("score", 0)), reverse=True)

    _log.info("Scan complete: %s signals from %s symbols", len(signals), total_symbols)

    # ── Attempt entries (with intra-cycle correlation tracking) ────────
    cycle_entries: list[str] = []

    # Track mutable notification state across signal iterations
    _cb_notified = cb_notified
    _cooling_notified = cooling_notified
    _cooling_until = cooling_until
    _consecutive_losses = consecutive_losses

    for sig in signals:
        sym = sig.get("symbol", "")

        # Skip symbols we already hold
        if sym in positions:
            continue

        # Skip symbols recently rejected by IB (Error 200/388) — 24h cooldown
        cached_ts = entry_rejection_cache.get(sym)
        if cached_ts is not None:
            if time.time() - cached_ts < ENTRY_REJECTION_TTL:
                _log.debug(
                    "[REJECT_CACHE] %s: skipping (rejected %.0fh ago, TTL=24h)",
                    sym,
                    (time.time() - cached_ts) / 3600,
                )
                continue
            # TTL expired — remove from cache and allow retry
            del entry_rejection_cache[sym]

        # Stage 1: I/O checks (circuit breakers, calendar, VIX, cooldown)
        ok, reason, state_updates = check_io_entry_criteria(
            signal=sig,
            positions=positions,
            config=config,
            circuit_breaker=circuit_breaker,
            calendar=calendar,
            sector_regime=sector_regime,
            portfolio_name=portfolio_name,
            cooling_until=_cooling_until,
            day_start_equity=day_start_equity,
            equity=equity,
            current_vix=current_vix,
            recently_closed=recently_closed,
            vix_halt_level=vix_halt_level,
            eod_close_minutes=eod_close_minutes,
            notify_fn=notify_fn,
            cb_notified=_cb_notified,
            cooling_notified=_cooling_notified,
            log=_log,
        )
        # Apply state updates from I/O checks
        if "cb_notified" in state_updates:
            _cb_notified = state_updates["cb_notified"]
        if "cb_reason" in state_updates:
            result["cb_reason"] = state_updates["cb_reason"]
        if "cooling_notified" in state_updates:
            _cooling_notified = state_updates["cooling_notified"]
        if "cooling_until" in state_updates:
            _cooling_until = state_updates["cooling_until"]
        if "consecutive_losses" in state_updates:
            _consecutive_losses = state_updates["consecutive_losses"]

        if not ok:
            if log_decision_fn:
                log_decision_fn("SKIP", sym, reason)
            continue

        # Holiday detection: market should be open but no live price available
        # Parity with paper trader entry_pipeline.py:357
        _is_eod_exempt = (
            is_crypto(sym)
            or is_crypto_futures(sym)
            or is_futures(sym)
            or is_forex(sym)
            or is_cfd_index(sym)
        )
        if not _is_eod_exempt and get_current_price_fn:
            _live_price = get_current_price_fn(sym)
            if _live_price is None or _live_price <= 0:
                _log.info("[IB] %s: No live price (market may be on holiday)", sym)
                if log_decision_fn:
                    log_decision_fn("SKIP", sym, "No live price (market may be on holiday)")
                continue

        # Correlation check: hardcoded pairs (vs positions + cycle) + statistical (vs cycle)
        corr_ok, _corr_reason = check_intra_cycle_correlation(
            symbol=sym,
            positions=positions,
            cycle_entries=cycle_entries,
            config=config,
            data_fetcher=data_fetcher,
            log=_log,
        )
        if not corr_ok:
            if log_decision_fn:
                log_decision_fn("SKIP", sym, "Correlation block")
            continue

        # Stage 2: Pure core filter (position limits, quality, R:R, sector)
        decision = can_enter(
            signal=sig,
            portfolio_name=portfolio_name,
            config=config,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            equity=equity,
            cash=cash,
            peak_equity=peak_equity,
            day_start_equity=day_start_equity,
            consecutive_losses=_consecutive_losses,
            current_regime=current_regime,
            current_vix=current_vix,
            leveraged_etfs=leveraged_etfs,
            log=_log,
        )
        if not decision.can_enter:
            if log_decision_fn:
                log_decision_fn("SKIP", sym, decision.reason)
            continue

        # Stage 3: Execute entry (places IB bracket order via callback)
        _log.info(
            "[SIGNAL] %s: score=%s, quality=%s, R:R=%.1f",
            sym,
            sig["score"],
            sig.get("entry_quality"),
            sig.get("risk_reward", 0),
        )

        # Decision: immediate entry or conditional order? (Phase 4B)
        if (
            conditional_enabled
            and execute_conditional_fn
            and _price_too_far(sig, conditional_trigger_pct, get_current_price_fn)
        ):
            placed = execute_conditional_fn(sym, sig)
            if placed:
                _log.info("[CONDITIONAL] %s: pending order placed", sym)
        elif execute_entry_fn:
            success = execute_entry_fn(sym, sig)
            if success:
                cycle_entries.append(sym)
                _log.info("[ENTRY] %s executed successfully", sym)

    # Propagate final state
    result["cycle_entries"] = cycle_entries
    result["cb_notified"] = _cb_notified
    result["cooling_notified"] = _cooling_notified
    result["cooling_until"] = _cooling_until
    result["consecutive_losses"] = _consecutive_losses

    return result
