#!/usr/bin/env python3
"""
Circuit Breaker Manager
=======================
Unified risk protection system that consolidates all circuit breakers:
- Daily loss limit
- Weekly loss limit
- Max drawdown from peak
- VIX-based halt
- Portfolio heat (total risk if all stops hit)

All thresholds configured in config.yaml under circuit_breakers section.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol, TypedDict

from src.persistence.store import StateStore
from src.risk.var_calculator import (
    calculate_cvar,
    calculate_dynamic_threshold,
    calculate_historical_var,
)
from src.utils.file_io import safe_read_json

# StateStore namespace for circuit-breaker persistence.
_BREAKERS_STORE = StateStore()
_BREAKERS_NAMESPACE = "breakers"
_BREAKERS_SCHEMA_VERSION = 1

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class CircuitBreakerConfigLike(Protocol):
    """F046: Structural protocol for CircuitBreakerManager's config param.

    Matches `src.config.dataclasses.CircuitBreakerConfig` and the test-side
    `MockCircuitBreakerConfig`. Defined as a Protocol (not a concrete import)
    so tests can pass a lightweight mock and production a frozen dataclass
    without a coupling cycle (`src.risk` would otherwise pull `src.config`).
    """

    enabled: bool
    daily_loss_pct: float
    weekly_loss_pct: float
    max_drawdown_pct: float
    vix_halt_level: float
    portfolio_heat_max_pct: float
    daily_reset_hour_utc: int
    weekly_reset_day: int
    persist_state: bool
    check_daily_loss: bool
    check_weekly_loss: bool
    check_max_drawdown: bool
    check_vix: bool
    check_heat: bool


# =============================================================================
# TypedDicts for Type Safety
# =============================================================================


class PositionDict(TypedDict, total=False):
    """
    Position data expected by circuit breaker calculations.

    Used in check_all() and _calculate_portfolio_heat().
    """

    entry_price: float
    stop_loss: float
    trailing_stop: float  # Current effective stop (breakeven/trailing)
    shares: float
    multiplier: float


class CheckResult(TypedDict):
    """Result of an individual circuit breaker check."""

    current: float
    limit: float
    ok: bool


class ChecksDict(TypedDict):
    """All circuit breaker check results."""

    daily_loss: CheckResult
    weekly_loss: CheckResult
    drawdown: CheckResult
    vix: CheckResult
    heat: CheckResult


class EquityTrackingDict(TypedDict):
    """Equity tracking information."""

    day_start: float
    week_start: float
    peak: float
    current: float


class BreakerStatusDict(TypedDict):
    """
    Comprehensive circuit breaker status returned by get_status().

    This TypedDict documents the exact structure of the status dictionary,
    making it easier for callers to work with the return value.
    """

    enabled: bool
    halted: bool
    halt_reason: str
    halted_until: str | None
    checks: ChecksDict
    equity_tracking: EquityTrackingDict
    trip_count: int


class TripHistoryItem(TypedDict):
    """Record of a circuit breaker trip in history."""

    type: str
    value: float
    threshold: float
    timestamp: str
    resume_time: str | None


logger = logging.getLogger(__name__)


class BreakerType(Enum):
    """Types of circuit breakers."""

    DAILY_LOSS = "daily_loss"
    WEEKLY_LOSS = "weekly_loss"
    MAX_DRAWDOWN = "max_drawdown"
    VIX_HALT = "vix_halt"
    PORTFOLIO_HEAT = "portfolio_heat"


class BreakerState(Enum):
    """Circuit breaker states."""

    OK = "ok"  # All clear, trading allowed
    TRIPPED = "tripped"  # Limit exceeded, trading halted


@dataclass
class BreakerTrip:
    """Record of a circuit breaker trip."""

    breaker_type: BreakerType
    value: float
    threshold: float
    timestamp: datetime
    message: str
    resume_time: datetime | None = None


@dataclass
class CircuitBreakerState:
    """Persistent state for circuit breakers."""

    # Equity tracking
    day_start_equity: float = 0.0
    week_start_equity: float = 0.0
    peak_equity: float = 0.0

    # Timestamps for reset logic
    day_start_timestamp: datetime | None = None
    week_start_timestamp: datetime | None = None

    # Current halt status
    halted_until: datetime | None = None
    halt_reason: str = ""
    halt_breaker: str | None = None

    # Trip history (for analytics)
    trip_history: list[TripHistoryItem] = field(default_factory=list)


class CircuitBreakerManager:
    """
    Unified circuit breaker manager.

    Consolidates all risk checks into a single point of control.
    All thresholds loaded from config - no hardcoded values.

    Usage:
        from src.config import get_config
        config = get_config()

        cb = CircuitBreakerManager(
            config=config.circuit_breakers,
            initial_capital=10000,
            state_file=Path("data/circuit_breaker_state.json")
        )

        # Check before any entry
        can_trade, reason = cb.check_all(equity=9800, vix=25.0, positions=positions_dict)
        if not can_trade:
            logger.warning(f"Circuit breaker: {reason}")
    """

    def __init__(
        self,
        config: CircuitBreakerConfigLike,
        initial_capital: float,
        state_file: Path | None = None,
        on_trip: Callable[[BreakerTrip], None] | None = None,
    ) -> None:
        """
        Initialize circuit breaker manager.

        Args:
            config: CircuitBreakerConfig with all thresholds from YAML
            initial_capital: Starting equity for tracking
            state_file: Path to persist state (optional)
            on_trip: Callback when breaker trips (for Telegram alerts)
        """
        self.config = config
        self.state_file = state_file
        self.on_trip = on_trip
        # F009: Store initial_capital as a dedicated field so the peak_equity
        # sanity cap in _load_state references the constant reference point
        # instead of the drifting self.state.peak_equity (which would let the
        # cap grow with the peak itself and admit corrupted values).
        self._initial_capital = initial_capital

        # Initialize or load state
        self.state = CircuitBreakerState(
            day_start_equity=initial_capital,
            week_start_equity=initial_capital,
            peak_equity=initial_capital,
            day_start_timestamp=datetime.now(tz=UTC),
            week_start_timestamp=datetime.now(tz=UTC),
        )

        if config.persist_state and state_file:
            self._load_state()

        # Build status message showing which checks are active
        active_checks = []
        if getattr(config, "check_daily_loss", False):
            active_checks.append(f"daily={config.daily_loss_pct}%")
        if getattr(config, "check_weekly_loss", False):
            active_checks.append(f"weekly={config.weekly_loss_pct}%")
        if getattr(config, "check_max_drawdown", False):
            active_checks.append(f"drawdown={config.max_drawdown_pct}%")
        if getattr(config, "check_vix", True):
            active_checks.append(f"vix>{config.vix_halt_level}")
        if getattr(config, "check_heat", True):
            active_checks.append(f"heat>{config.portfolio_heat_max_pct}%")

        checks_str = ", ".join(active_checks) if active_checks else "none"
        logger.info(f"CircuitBreakerManager initialized: active checks=[{checks_str}]")

    def check_all(
        self,
        equity: float,
        vix: float,
        positions: dict[str, PositionDict],
        current_time: datetime | None = None,
        portfolio_returns: list[float] | None = None,
    ) -> tuple[bool, str]:
        """
        Master check - evaluates all circuit breakers.

        Args:
            equity: Current portfolio equity
            vix: Current VIX level
            positions: Dict of symbol -> PositionDict with entry_price, stop_loss, shares
            current_time: Optional override for current time (for testing)
            portfolio_returns: Optional list of recent portfolio returns for dynamic VaR thresholds

        Returns:
            Tuple of (can_trade: bool, reason: str)
        """
        if not self.config.enabled:
            return True, "Circuit breakers disabled"

        now = current_time or datetime.now(tz=UTC)

        # Check for timed halt expiry
        if self.state.halted_until:
            if now >= self.state.halted_until:
                logger.info(f"Circuit breaker halt expired: {self.state.halt_reason}")
                self._clear_halt()
            else:
                remaining = self.state.halted_until - now
                return (
                    False,
                    f"Halted: {self.state.halt_reason} (resumes in {remaining})",
                )

        # F038: Run the daily/weekly reset BEFORE updating peak_equity so
        # the first check_all after a reset boundary computes daily/weekly
        # loss against the fresh day_start_equity. Previously peak was
        # updated first, which didn't actually corrupt state (peak is
        # reset-independent) but left daily/weekly checks briefly comparing
        # against yesterday's start on the tick that crossed midnight.
        self._check_reset(now, equity)

        # Update peak equity after reset so the value tracks across boundaries.
        self.state.peak_equity = max(self.state.peak_equity, equity)

        # 1. Daily loss check (disabled by default - B4 handles per-portfolio)
        if getattr(self.config, "check_daily_loss", False) and self.state.day_start_equity > 0:
            daily_loss_pct = (
                (self.state.day_start_equity - equity) / self.state.day_start_equity
            ) * 100

            # Dynamic threshold via VaR
            threshold = self.config.daily_loss_pct
            mode = "static"
            if getattr(self.config, "dynamic_var_mode", False) and portfolio_returns:
                threshold, mode = calculate_dynamic_threshold(
                    returns=portfolio_returns,
                    static_threshold=self.config.daily_loss_pct,
                    confidence=getattr(self.config, "var_confidence", 0.95),
                    var_multiplier=getattr(self.config, "var_multiplier", 2.0),
                )
                if mode == "dynamic":
                    logger.info(f"Dynamic daily threshold: {threshold:.2f}% (VaR-based)")

            if daily_loss_pct >= threshold:
                return self._trip_breaker(
                    BreakerType.DAILY_LOSS,
                    daily_loss_pct,
                    threshold,
                    self._get_next_daily_reset(now),
                )

        # 2. Weekly loss check (disabled by default - redundant with B4)
        if getattr(self.config, "check_weekly_loss", False) and self.state.week_start_equity > 0:
            weekly_loss_pct = (
                (self.state.week_start_equity - equity) / self.state.week_start_equity
            ) * 100
            if weekly_loss_pct >= self.config.weekly_loss_pct:
                return self._trip_breaker(
                    BreakerType.WEEKLY_LOSS,
                    weekly_loss_pct,
                    self.config.weekly_loss_pct,
                    self._get_next_weekly_reset(now),
                )

        # 3. Max drawdown check (disabled by default - B5 handles per-portfolio)
        # F008: Reference is initial_capital, NOT peak_equity. A winning streak
        # that lifted peak to 1.5x should NOT trigger halt on a normal drawdown
        # back toward initial (bug #57 pattern, already fixed in paper_trading
        # via get_realized_equity v3.118.0).
        if getattr(self.config, "check_max_drawdown", False) and self._initial_capital > 0:
            drawdown_pct = ((self._initial_capital - equity) / self._initial_capital) * 100
            if drawdown_pct >= self.config.max_drawdown_pct:
                return self._trip_breaker(
                    BreakerType.MAX_DRAWDOWN,
                    drawdown_pct,
                    self.config.max_drawdown_pct,
                    None,  # Manual reset required
                )

        # 4. VIX check (enabled by default - global halt is useful)
        if getattr(self.config, "check_vix", True) and vix >= self.config.vix_halt_level:
            # VIX halt is temporary - rechecked each cycle
            return False, f"VIX halt: {vix:.1f} >= {self.config.vix_halt_level}"

        # 5. Portfolio heat check (enabled by default - calculated per-portfolio)
        if getattr(self.config, "check_heat", True):
            heat = self._calculate_portfolio_heat(equity, positions)
            if heat >= self.config.portfolio_heat_max_pct:
                # Portfolio heat is temporary - no new entries until heat decreases
                return (
                    False,
                    f"Portfolio heat: {heat:.1f}% >= {self.config.portfolio_heat_max_pct}%",
                )

        # Save state after all checks
        if self.config.persist_state:
            self._save_state()

        return True, "OK"

    def _calculate_portfolio_heat(self, equity: float, positions: dict[str, PositionDict]) -> float:
        """
        Calculate total portfolio heat.

        Portfolio Heat = Total $ at risk if ALL stops hit simultaneously.
        Formula: Sum(|entry - effective_stop| * shares * multiplier) / equity * 100

        Uses trailing_stop (current breakeven/trailing level) when available,
        falling back to stop_loss (original entry stop). This ensures that
        positions with breakeven shields show near-zero heat instead of the
        stale initial stop distance.
        """
        if not positions or equity <= 0:
            return 0.0

        total_risk = 0.0
        for pos in positions.values():
            entry_price = pos.get("entry_price", 0)
            # Use trailing_stop (current effective stop) if available
            effective_stop = pos.get("trailing_stop") or pos.get("stop_loss", 0)
            shares = pos.get("shares", 0)

            if entry_price > 0 and effective_stop > 0 and shares > 0:
                risk_per_share = abs(entry_price - effective_stop)
                multiplier = pos.get("multiplier", 1.0)
                total_risk += risk_per_share * shares * float(multiplier)

        return (total_risk / equity) * 100

    def _trip_breaker(
        self,
        breaker_type: BreakerType,
        value: float,
        threshold: float,
        resume_time: datetime | None,
    ) -> tuple[bool, str]:
        """Trip a circuit breaker and record it."""
        message = f"{breaker_type.value}: {value:.2f}% >= {threshold:.1f}%"

        trip = BreakerTrip(
            breaker_type=breaker_type,
            value=value,
            threshold=threshold,
            timestamp=datetime.now(tz=UTC),
            message=message,
            resume_time=resume_time,
        )

        # Set halt
        self.state.halted_until = resume_time
        self.state.halt_reason = message
        self.state.halt_breaker = breaker_type.value

        # Record in history
        trip_record: TripHistoryItem = {
            "type": breaker_type.value,
            "value": value,
            "threshold": threshold,
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "resume_time": resume_time.isoformat() if resume_time else None,
        }
        self.state.trip_history.append(trip_record)

        # Limit history size
        if len(self.state.trip_history) > 100:
            self.state.trip_history = self.state.trip_history[-100:]

        # Save state
        if self.config.persist_state:
            self._save_state()

        # Callback for alerts
        if self.on_trip:
            try:
                self.on_trip(trip)
            except Exception as e:
                logger.error(f"Error in on_trip callback: {e}")

        if resume_time:
            remaining = resume_time - datetime.now(tz=UTC)
            return False, f"{message} (resumes in {remaining})"
        return False, f"{message} (manual reset required)"

    def _clear_halt(self) -> None:
        """Clear the current halt state."""
        self.state.halted_until = None
        self.state.halt_reason = ""
        self.state.halt_breaker = None

    def _check_reset(self, now: datetime, equity: float = 0.0) -> None:
        """Check and perform daily/weekly resets."""
        # Daily reset: at configured hour OR if stale (multi-day outage).
        # Bug fix v3.48.9: after multi-day outage, day_start_equity was stale
        # and daily loss checks compared against old values.
        if self.state.day_start_timestamp:
            reset_hour = self.config.daily_reset_hour_utc
            days_stale = (now.date() - self.state.day_start_timestamp.date()).days
            if days_stale > 0 and (now.hour >= reset_hour or days_stale > 1):
                if days_stale > 1:
                    logger.warning(
                        "Daily reset: stale by %d days (last=%s), forcing reset",
                        days_stale,
                        self.state.day_start_timestamp.date(),
                    )
                else:
                    logger.info(f"Daily reset triggered at {now}, equity=${equity:,.2f}")
                if equity > 0:
                    self.state.day_start_equity = equity
                    self.state.day_start_timestamp = now

        # Weekly reset (on configured day)
        reset_day = self.config.weekly_reset_day
        if self.state.week_start_timestamp and (
            now.weekday() == reset_day and now.date() > self.state.week_start_timestamp.date()
        ):
            week_diff = (now.date() - self.state.week_start_timestamp.date()).days
            if week_diff >= 7:
                logger.info(f"Weekly reset triggered at {now}, equity=${equity:,.2f}")
                if equity > 0:
                    self.state.week_start_equity = equity
                    self.state.week_start_timestamp = now

    def _get_next_daily_reset(self, now: datetime) -> datetime:
        """Calculate next daily reset time."""
        reset_hour = self.config.daily_reset_hour_utc
        tomorrow = now.date() + timedelta(days=1)
        return datetime.combine(tomorrow, datetime.min.time().replace(hour=reset_hour), tzinfo=UTC)

    def _get_next_weekly_reset(self, now: datetime) -> datetime:
        """Calculate next weekly reset time (Monday)."""
        reset_day = self.config.weekly_reset_day
        reset_hour = self.config.daily_reset_hour_utc

        days_until_reset = (reset_day - now.weekday()) % 7
        if days_until_reset == 0:
            days_until_reset = 7  # Next week

        reset_date = now.date() + timedelta(days=days_until_reset)
        return datetime.combine(
            reset_date, datetime.min.time().replace(hour=reset_hour), tzinfo=UTC
        )

    def update_day_start(self, equity: float) -> None:
        """Update day start equity (call at market open)."""
        self.state.day_start_equity = equity
        self.state.day_start_timestamp = datetime.now(tz=UTC)
        logger.info(f"Day start equity updated: ${equity:.2f}")

        if self.config.persist_state:
            self._save_state()

    def update_week_start(self, equity: float) -> None:
        """Update week start equity (call on Monday)."""
        self.state.week_start_equity = equity
        self.state.week_start_timestamp = datetime.now(tz=UTC)
        logger.info(f"Week start equity updated: ${equity:.2f}")

        if self.config.persist_state:
            self._save_state()

    def manual_reset(self, equity: float) -> None:
        """
        Manually reset all circuit breakers.

        Use after max drawdown halt or to clear any halt state. The passed
        equity becomes the new baseline for *all* breakers, including the
        F008 initial_capital reference for max_drawdown — otherwise a post-DD
        reset would immediately re-halt on the next check.
        """
        self.state.day_start_equity = equity
        self.state.week_start_equity = equity
        self.state.peak_equity = equity
        # F008: re-anchor the drawdown baseline so the next check_all at
        # `equity` does not report a drawdown vs the original initial_capital.
        self._initial_capital = equity
        self.state.day_start_timestamp = datetime.now(tz=UTC)
        self.state.week_start_timestamp = datetime.now(tz=UTC)
        self._clear_halt()

        logger.warning(f"Manual circuit breaker reset at equity ${equity:.2f}")

        if self.config.persist_state:
            self._save_state()

    def get_status(
        self, equity: float, vix: float, positions: dict[str, PositionDict]
    ) -> BreakerStatusDict:
        """Get comprehensive circuit breaker status."""
        daily_loss = 0.0
        if self.state.day_start_equity > 0:
            daily_loss = (
                (self.state.day_start_equity - equity) / self.state.day_start_equity
            ) * 100

        weekly_loss = 0.0
        if self.state.week_start_equity > 0:
            weekly_loss = (
                (self.state.week_start_equity - equity) / self.state.week_start_equity
            ) * 100

        drawdown = 0.0
        # F008: same reference semantics as check_all — drawdown vs initial_capital
        if self._initial_capital > 0:
            drawdown = ((self._initial_capital - equity) / self._initial_capital) * 100

        heat = self._calculate_portfolio_heat(equity, positions)

        return {
            "enabled": self.config.enabled,
            "halted": self.state.halted_until is not None,
            "halt_reason": self.state.halt_reason,
            "halted_until": self.state.halted_until.isoformat()
            if self.state.halted_until
            else None,
            "checks": {
                "daily_loss": {
                    "current": round(daily_loss, 2),
                    "limit": self.config.daily_loss_pct,
                    "ok": daily_loss < self.config.daily_loss_pct,
                },
                "weekly_loss": {
                    "current": round(weekly_loss, 2),
                    "limit": self.config.weekly_loss_pct,
                    "ok": weekly_loss < self.config.weekly_loss_pct,
                },
                "drawdown": {
                    "current": round(drawdown, 2),
                    "limit": self.config.max_drawdown_pct,
                    "ok": drawdown < self.config.max_drawdown_pct,
                },
                "vix": {
                    "current": round(vix, 1),
                    "limit": self.config.vix_halt_level,
                    "ok": vix < self.config.vix_halt_level,
                },
                "heat": {
                    "current": round(heat, 2),
                    "limit": self.config.portfolio_heat_max_pct,
                    "ok": heat < self.config.portfolio_heat_max_pct,
                },
            },
            "equity_tracking": {
                "day_start": self.state.day_start_equity,
                "week_start": self.state.week_start_equity,
                "peak": self.state.peak_equity,
                "current": equity,
            },
            "trip_count": len(self.state.trip_history),
        }

    def get_var_metrics(self, portfolio_returns: list[float] | None = None) -> dict[str, Any]:
        """Get VaR/CVaR metrics for display."""
        if not portfolio_returns or len(portfolio_returns) < 10:
            return {"var_95": 0.0, "cvar_95": 0.0, "dynamic_threshold": None}

        confidence = getattr(self.config, "var_confidence", 0.95)
        var = calculate_historical_var(portfolio_returns, confidence)
        cvar = calculate_cvar(portfolio_returns, confidence)

        dynamic_threshold = None
        if getattr(self.config, "dynamic_var_mode", False):
            threshold, mode = calculate_dynamic_threshold(
                portfolio_returns,
                self.config.daily_loss_pct,
                confidence,
                getattr(self.config, "var_multiplier", 2.0),
            )
            dynamic_threshold = {"threshold": threshold, "mode": mode}

        return {
            "var_95": var,
            "cvar_95": cvar,
            "dynamic_threshold": dynamic_threshold,
        }

    def _load_state(self) -> None:
        """Load state via StateStore with one-shot migration from legacy path."""
        if not self.state_file:
            return

        key = self.state_file.stem  # e.g. "circuit_breaker_state" or "circuit_breaker_ib_carver"

        # One-shot migration from legacy data/<key>.json into StateStore.
        if self.state_file.exists():
            try:
                legacy = safe_read_json(self.state_file, timeout=10.0, default=None)
            except Exception as e:
                logger.warning("Legacy circuit breaker file unreadable (%s); skipping.", e)
                legacy = None
            if isinstance(legacy, dict):
                _BREAKERS_STORE.write(
                    _BREAKERS_NAMESPACE, key, legacy, schema_version=_BREAKERS_SCHEMA_VERSION
                )
                try:
                    self.state_file.unlink()
                except OSError as e:
                    logger.warning("Could not remove legacy %s: %s", self.state_file, e)

        try:
            data = _BREAKERS_STORE.read(
                _BREAKERS_NAMESPACE, key, schema_version=_BREAKERS_SCHEMA_VERSION
            )

            if data is None:
                return

            self.state.day_start_equity = data.get("day_start_equity", self.state.day_start_equity)
            self.state.week_start_equity = data.get(
                "week_start_equity", self.state.week_start_equity
            )
            loaded_peak = data.get("peak_equity", self.state.peak_equity)
            # Sanity check: cap peak_equity at 3x initial capital to prevent
            # corrupted values from permanently breaking drawdown calculations.
            # F009: Anchor the cap to self._initial_capital (constant) rather
            # than self.state.peak_equity (drifts with session run-ups).
            max_sane_peak = self._initial_capital * 3
            if loaded_peak > max_sane_peak:
                logger.warning(
                    "peak_equity from disk ($%.2f) exceeds 3x initial ($%.2f) "
                    "— capping to initial. Likely corrupted state file.",
                    loaded_peak,
                    self._initial_capital,
                )
                loaded_peak = self._initial_capital
            self.state.peak_equity = loaded_peak

            if data.get("day_start_timestamp"):
                dt = datetime.fromisoformat(data["day_start_timestamp"])
                self.state.day_start_timestamp = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
            if data.get("week_start_timestamp"):
                dt = datetime.fromisoformat(data["week_start_timestamp"])
                self.state.week_start_timestamp = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
            if data.get("halted_until"):
                dt = datetime.fromisoformat(data["halted_until"])
                self.state.halted_until = dt if dt.tzinfo else dt.replace(tzinfo=UTC)

            self.state.halt_reason = data.get("halt_reason", "")
            self.state.halt_breaker = data.get("halt_breaker")
            self.state.trip_history = data.get("trip_history", [])

            logger.info(f"Circuit breaker state loaded from {self.state_file}")

        except Exception as e:
            logger.warning(f"Failed to load circuit breaker state: {e}")

    def _save_state(self) -> None:
        """Save state via StateStore (atomic + per-file lock)."""
        if not self.state_file:
            return

        key = self.state_file.stem
        try:
            data: dict[str, Any] = {
                "day_start_equity": self.state.day_start_equity,
                "week_start_equity": self.state.week_start_equity,
                "peak_equity": self.state.peak_equity,
                "day_start_timestamp": self.state.day_start_timestamp.isoformat()
                if self.state.day_start_timestamp
                else None,
                "week_start_timestamp": self.state.week_start_timestamp.isoformat()
                if self.state.week_start_timestamp
                else None,
                "halted_until": self.state.halted_until.isoformat()
                if self.state.halted_until
                else None,
                "halt_reason": self.state.halt_reason,
                "halt_breaker": self.state.halt_breaker,
                "trip_history": self.state.trip_history,
                "saved_at": datetime.now(tz=UTC).isoformat(),
            }
            _BREAKERS_STORE.write(
                _BREAKERS_NAMESPACE, key, data, schema_version=_BREAKERS_SCHEMA_VERSION
            )
        except Exception as e:
            logger.error(f"Failed to save circuit breaker state: {e}")


if __name__ == "__main__":
    # Quick test
    from dataclasses import dataclass as dc

    @dc
    class MockConfig:
        enabled: bool = True
        daily_loss_pct: float = 2.0
        weekly_loss_pct: float = 5.0
        max_drawdown_pct: float = 10.0
        vix_halt_level: float = 35.0
        portfolio_heat_max_pct: float = 6.0
        daily_reset_hour_utc: int = 14
        weekly_reset_day: int = 0
        persist_state: bool = False
        # F046: conform to CircuitBreakerConfigLike Protocol
        check_daily_loss: bool = True
        check_weekly_loss: bool = True
        check_max_drawdown: bool = True
        check_vix: bool = True
        check_heat: bool = True

    print("Circuit Breaker Test")
    print("=" * 50)

    cb = CircuitBreakerManager(MockConfig(), initial_capital=10000)

    # Test 1: Normal conditions
    can_trade, reason = cb.check_all(equity=10000, vix=20.0, positions={})
    print(f"1. Normal: can_trade={can_trade}, reason={reason}")

    # Test 2: Daily loss
    can_trade, reason = cb.check_all(equity=9750, vix=20.0, positions={})
    print(f"2. Daily loss -2.5%: can_trade={can_trade}, reason={reason}")

    # Test 3: VIX halt
    cb.manual_reset(10000)
    can_trade, reason = cb.check_all(equity=10000, vix=40.0, positions={})
    print(f"3. VIX 40: can_trade={can_trade}, reason={reason}")

    # Test 4: Portfolio heat
    positions = {
        "AAPL": {"entry_price": 100, "stop_loss": 97, "shares": 50},
        "GOOGL": {"entry_price": 150, "stop_loss": 145.5, "shares": 33},
        "MSFT": {"entry_price": 400, "stop_loss": 388, "shares": 13},
    }
    heat = cb._calculate_portfolio_heat(10000, positions)  # type: ignore[arg-type]
    print(f"4. Portfolio heat: {heat:.2f}%")

    # Test 5: Status
    status = cb.get_status(equity=9800, vix=25.0, positions=positions)  # type: ignore[arg-type]
    print(f"5. Status: {status['checks']}")
